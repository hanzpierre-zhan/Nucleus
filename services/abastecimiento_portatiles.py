"""Lectura en vivo del Excel de Generadores portátiles del ETL."""
import json
from base64 import urlsafe_b64encode
from datetime import date, datetime, timezone
from hashlib import sha256
from io import BytesIO
from os import environ, fstat
from pathlib import Path
from threading import Lock
from time import monotonic
from urllib.parse import quote, urlsplit
from urllib.request import Request, urlopen
from xml.etree.ElementTree import ParseError
from zipfile import BadZipFile, ZipFile

from flask import current_app
from openpyxl import load_workbook
from openpyxl.utils.exceptions import InvalidFileException

LIMITE = 10 * 1024 * 1024
_BLOQUEO_TOKEN = Lock()
ARCHIVO = 'Generadores Portatiles.xlsx'
CLAVE_ENLACES = 'generadores_enlaces'
PROYECTOS = {
    'claro': ('Claro', 'FLM - Claro', 'Claro'),
    'entel': ('Entel', 'FLM - Entel', 'Entel'),
    'integratel': ('Integratel', 'FLM - Integratel', 'Integratel'),
    'pext': ('PEXT', 'FLM - Pext', 'Pext'),
}


def consultar_onedrive(recurso):
    from services.apoyo import OD_GRAPH_BASE, onedrive_access_token

    with _BLOQUEO_TOKEN:
        ahora = monotonic()
        vence, token = current_app.extensions.get('token_excel_etl', (0, None))
        if token is None or ahora >= vence:
            token = onedrive_access_token()
            if not token:
                raise FileNotFoundError
            current_app.extensions['token_excel_etl'] = (ahora + 600, token)
    request = Request(OD_GRAPH_BASE + recurso, headers={'Authorization': 'Bearer ' + token})
    try:
        with urlopen(request, timeout=10) as respuesta:
            datos = json.load(respuesta)
            if not isinstance(datos, dict):
                raise ValueError('Respuesta inesperada de OneDrive')
            return datos
    except (OSError, ValueError) as error:
        # El recurso de Graph puede contener un enlace compartido codificado.
        if getattr(error, 'code', None) == 401:
            with _BLOQUEO_TOKEN:
                if current_app.extensions.get('token_excel_etl', (0, None))[1] == token:
                    current_app.extensions.pop('token_excel_etl', None)
        raise OSError('OneDrive no respondió con acceso al archivo solicitado.') from None


def metadatos_excel_onedrive(ruta):
    ruta = quote(ruta.strip('/'), safe='/')
    return consultar_onedrive('/me/drive/root:/' + ruta + '?$select=eTag,lastModifiedDateTime,@microsoft.graph.downloadUrl')


def _proyecto_abastecimiento():
    from models import Proyecto
    return Proyecto.query.filter_by(nombre='Abastecimiento').first()


def enlaces_guardados():
    cache = current_app.extensions.setdefault('ab_generadores_enlaces_cache', {})
    if 'valor' not in cache:
        from models import AppConfig
        proyecto = _proyecto_abastecimiento()
        valor = {}
        if proyecto is not None:
            cfg = AppConfig.query.filter_by(proyecto_id=proyecto.id, clave=CLAVE_ENLACES).first()
            if cfg and cfg.valor:
                try:
                    valor = json.loads(cfg.valor)
                except (TypeError, ValueError):
                    valor = {}
        base = valor if isinstance(valor, dict) else {}
        cache['valor'] = {clave: str(base.get(clave) or '').strip() for clave in PROYECTOS}
    return dict(cache['valor'])


def _validar_enlace(enlace):
    direccion = urlsplit(enlace)
    host = direccion.hostname or ''
    if direccion.scheme != 'https' or not (
            host.endswith('.sharepoint.com') or host in ('onedrive.live.com', '1drv.ms')):
        raise ValueError('Pega un enlace HTTPS compartido de OneDrive o SharePoint.')


def guardar_enlaces(enlaces):
    if not isinstance(enlaces, dict):
        raise ValueError('Enlaces inválidos.')
    actuales = enlaces_guardados()
    for clave in PROYECTOS:
        if clave not in enlaces:
            continue
        valor = str(enlaces.get(clave) or '').strip()
        if valor:
            _validar_enlace(valor)
        actuales[clave] = valor
    from db import db
    from models import AppConfig
    proyecto = _proyecto_abastecimiento()
    if proyecto is None:
        raise ValueError('No se encontró el proyecto Abastecimiento para guardar los enlaces.')
    cfg = AppConfig.query.filter_by(proyecto_id=proyecto.id, clave=CLAVE_ENLACES).first()
    if cfg is None:
        cfg = AppConfig(proyecto_id=proyecto.id, clave=CLAVE_ENLACES, valor='')
        db.session.add(cfg)
    cfg.valor = json.dumps(actuales, ensure_ascii=False)
    db.session.commit()
    for clave in ('ab_generadores_enlaces_cache', 'ab_generadores_compartido'):
        current_app.extensions.pop(clave, None)
    return actuales


def _metadatos_enlace_compartido(enlace, operador):
    _validar_enlace(enlace)
    firma = urlsafe_b64encode(enlace.encode()).decode().rstrip('=')
    clave_cache = firma + '|' + operador
    cache = current_app.extensions.setdefault('ab_generadores_compartido', {})
    if clave_cache in cache:
        return cache[clave_cache]
    item = consultar_onedrive(
        '/shares/u!' + firma + '/driveItem?$select=id,name,parentReference,folder,file,eTag,lastModifiedDateTime,@microsoft.graph.downloadUrl'
    )
    if isinstance(item.get('file'), dict):
        cache[clave_cache] = item
        return item
    drive = (item.get('parentReference') or {}).get('driveId')
    if not isinstance(item.get('folder'), dict) or not drive or not item.get('id'):
        raise ValueError('El enlace debe ser de la carpeta compartida o del archivo Excel.')
    ruta = '/drives/' + quote(drive, safe='') + '/items/' + quote(item['id'], safe='')
    meta = consultar_onedrive(ruta + ':/' + quote(ARCHIVO, safe='') + '?$select=eTag,lastModifiedDateTime,@microsoft.graph.downloadUrl')
    cache[clave_cache] = meta
    return meta


def _archivo_local(operador):
    if operador not in PROYECTOS:
        return None
    _etiqueta, carpeta_proyecto, subcarpeta = PROYECTOS[operador]
    candidatos = []
    raiz = (environ.get('OneDriveCommercial') or environ.get('OneDrive') or '').strip()
    if raiz and Path(raiz).is_dir():
        candidatos.append(Path(raiz) / 'Bot' / subcarpeta / 'Etl' / ARCHIVO)
        candidatos.append(Path(raiz) / 'Proyect' / 'Bot' / 'ETL' / 'Abastecimiento' / carpeta_proyecto / ARCHIVO)
    candidatos.append(Path(current_app.root_path).parent / 'Bot' / 'ETL' / 'Abastecimiento' / carpeta_proyecto / ARCHIVO)
    for archivo in candidatos:
        if archivo.is_file():
            return archivo
    return None


def _leer_local(archivo, etiquetas, sufijo='local'):
    with archivo.open('rb') as fuente:
        estado = fstat(fuente.fileno())
        etiqueta = f'{sufijo}-{estado.st_mtime_ns}-{estado.st_size}'
        if etiquetas.contains(etiqueta):
            return etiqueta, None
        actualizado = datetime.fromtimestamp(estado.st_mtime, timezone.utc).isoformat()
        datos = leer_excel(fuente)
    datos['actualizado'] = actualizado
    return etiqueta, datos


def _leer_remoto(meta):
    descarga = meta.get('@microsoft.graph.downloadUrl', '')
    if not descarga.startswith('https://') or not meta.get('eTag'):
        raise OSError('OneDrive no devolvió la versión o el archivo.')
    etiqueta = sha256(meta['eTag'].encode()).hexdigest()
    actualizado = meta.get('lastModifiedDateTime', '')
    try:
        with urlopen(descarga, timeout=10) as fuente:
            datos = leer_excel(fuente)
    except OSError:
        raise OSError('No se pudo descargar el Excel desde OneDrive.') from None
    datos['actualizado'] = actualizado
    return etiqueta, datos


def excel_vigente(etiquetas, operador='claro'):
    operador = str(operador or 'claro').strip().lower()
    if operador not in PROYECTOS:
        raise FileNotFoundError
    local = current_app.config.get('ABASTECIMIENTO_GENERADORES_EXCEL') if operador == 'claro' else ''
    if local:
        return _leer_local(Path(local), etiquetas, 'local')
    enlace = enlaces_guardados().get(operador, '')
    if enlace:
        try:
            meta = _metadatos_enlace_compartido(enlace, operador)
        except FileNotFoundError:
            archivo = _archivo_local(operador)
            if archivo is None:
                raise
            return _leer_local(archivo, etiquetas, 'local')
        etiqueta = sha256(meta.get('eTag', '').encode()).hexdigest()
        if etiquetas.contains(etiqueta):
            return etiqueta, None
        return _leer_remoto(meta)
    remoto = current_app.config.get('ABASTECIMIENTO_GENERADORES_ONEDRIVE_PATH') if operador == 'claro' else ''
    if remoto:
        meta = metadatos_excel_onedrive(remoto)
        etiqueta = sha256(meta.get('eTag', '').encode()).hexdigest()
        if etiquetas.contains(etiqueta):
            return etiqueta, None
        return _leer_remoto(meta)
    raise FileNotFoundError


def _celda(valor):
    if isinstance(valor, datetime):
        return valor.isoformat(sep=' ', timespec='minutes')
    if isinstance(valor, date):
        return valor.isoformat()
    return str(valor) if valor is not None else ''


def leer_excel(fuente):
    contenido = fuente.read(LIMITE + 1)
    if len(contenido) > LIMITE:
        raise ValueError('El Excel de Generadores portátiles supera el límite de 10 MB.')
    try:
        with ZipFile(BytesIO(contenido)) as archivo:
            if sum(e.file_size for e in archivo.infolist()) > 80 * 1024 * 1024:
                raise ValueError('El contenido del Excel supera el tamaño permitido.')
        libro = load_workbook(BytesIO(contenido), read_only=True, data_only=True, keep_links=False)
        try:
            hoja = libro.worksheets[0]
            if (hoja.max_row or 0) > 5001 or (hoja.max_column or 0) > 100:
                raise ValueError('El Excel supera el límite de 5,000 filas o 100 columnas.')
            filas = hoja.iter_rows(values_only=True, max_col=min(hoja.max_column or 100, 100))
            columnas = [_celda(v).strip() for v in next(filas, ())]
            if not {'generador', 'site'} <= {col.casefold() for col in columnas}:
                raise ValueError('El Excel debe contener las columnas Generador y Site.')
            datos = []
            for numero, fila in enumerate(filas, 1):
                if numero > 5000:
                    raise ValueError('El Excel supera el límite de 5,000 filas.')
                if any(v is not None for v in fila):
                    datos.append([_celda(v) for v in fila])
            return {'columnas': columnas, 'filas': datos}
        finally:
            libro.close()
    except (BadZipFile, InvalidFileException, KeyError, ParseError, IndexError) as exc:
        raise ValueError('No se pudo leer el Excel de Generadores portátiles.') from exc
