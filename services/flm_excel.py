"""Lectura paginada y en memoria de los Excel del ETL de FLM."""
from base64 import urlsafe_b64encode
from datetime import datetime, timezone
from functools import lru_cache
from io import BytesIO
from os import fstat
from pathlib import Path
from threading import Lock
from unicodedata import normalize
from urllib.parse import quote, urlsplit
from urllib.request import urlopen
from xml.etree.ElementTree import ParseError
from zipfile import BadZipFile, ZipFile

from flask import current_app
from openpyxl import load_workbook
from openpyxl.utils.exceptions import InvalidFileException

from services.abastecimiento_portatiles import _celda, consultar_onedrive, metadatos_excel_onedrive

ARCHIVOS = {
    'claro': 'WOs All Claro.xlsx',
    'entel': 'WOs All Entel.xlsx',
    'integratel': 'WOs All Integratel.xlsx',
    'pext': 'WOs All Pext.xlsx',
}
LIMITE = 30 * 1024 * 1024
POR_PAGINA = 50
_BLOQUEOS_EXCEL = {operador: Lock() for operador in ARCHIVOS}


class RestriccionExcelIncompatible(Exception):
    pass


def _leer(fuente):
    contenido = fuente.read(LIMITE + 1)
    if len(contenido) > LIMITE:
        raise ValueError('El Excel supera el límite de 30 MB.')
    try:
        with ZipFile(BytesIO(contenido)) as zip_excel:
            if sum(e.file_size for e in zip_excel.infolist()) > 160 * 1024 * 1024:
                raise ValueError('El contenido del Excel supera el tamaño permitido.')
        libro = load_workbook(BytesIO(contenido), read_only=True, data_only=True, keep_links=False)
        try:
            hoja = libro.worksheets[0]
            if (hoja.max_row or 0) > 30001 or (hoja.max_column or 0) > 150:
                raise ValueError('El Excel supera el límite de 30,000 filas o 150 columnas.')
            filas = hoja.iter_rows(values_only=True, max_col=min(hoja.max_column or 150, 150))
            columnas = [_celda(c).strip() for c in next(filas, ())]
            if not any(c.casefold() in ('ticket id', 'task id', 'número de wo') for c in columnas):
                raise ValueError('El Excel no contiene la columna identificadora de los tickets.')
            datos = []
            for numero, fila in enumerate(filas, 1):
                if numero > 30000:
                    raise ValueError('El Excel supera el límite de 30,000 filas.')
                if any(c is not None for c in fila):
                    datos.append(tuple(_celda(c) for c in fila))
            return columnas, datos
        finally:
            libro.close()
    except (BadZipFile, InvalidFileException, KeyError, ParseError, IndexError) as exc:
        raise ValueError('No se pudo leer el Excel del proyecto.') from exc


@lru_cache(maxsize=4)
def _leer_local(archivo, version):
    with archivo.open('rb') as fuente:
        marca = fstat(fuente.fileno())
        if (marca.st_mtime_ns, marca.st_size) != version:
            raise OSError('El ETL está reemplazando el archivo.')
        datos = _leer(fuente)
        marca = fstat(fuente.fileno())
        if (marca.st_mtime_ns, marca.st_size) != version:
            raise OSError('El ETL está reemplazando el archivo.')
        return datos


def _metadatos_carpeta_compartida(enlace, nombre):
    direccion = urlsplit(enlace)
    host = direccion.hostname or ''
    if direccion.scheme != 'https' or not (
            host.endswith('.sharepoint.com') or host in ('onedrive.live.com', '1drv.ms')):
        raise ValueError('La carpeta debe tener un enlace HTTPS de OneDrive o SharePoint.')
    firma = urlsafe_b64encode(enlace.encode()).decode().rstrip('=')
    cache = current_app.extensions.setdefault('flm_carpeta_compartida', {})
    if cache.get('firma') != firma:
        carpeta = consultar_onedrive('/shares/u!' + firma + '/driveItem?$select=id,parentReference,folder')
        drive = (carpeta.get('parentReference') or {}).get('driveId')
        if not isinstance(carpeta.get('folder'), dict) or not drive or not carpeta.get('id'):
            raise ValueError('El enlace debe corresponder a la carpeta que contiene los cuatro Excel.')
        cache.update(firma=firma, drive=drive, carpeta=carpeta['id'])
    ruta = '/drives/' + quote(cache['drive'], safe='') + '/items/' + quote(cache['carpeta'], safe='')
    return consultar_onedrive(ruta + ':/' + quote(nombre, safe='') + '?$select=eTag,lastModifiedDateTime,@microsoft.graph.downloadUrl')


def fuente_vigente(operador):
    nombre = ARCHIVOS[operador]
    local = current_app.config.get('FLM_EXCEL_DIR')
    remoto = current_app.config.get('FLM_EXCEL_ONEDRIVE_DIR')
    enlace = current_app.config.get('FLM_EXCEL_ONEDRIVE_LINK', '').strip()
    if local or not (remoto or enlace):
        carpeta = Path(local) if local else Path(current_app.root_path).parent / 'Bot' / 'ETL' / 'FLM' / 'Proyectos'
        archivo = carpeta / nombre
        marca = archivo.stat()
        version = (marca.st_mtime_ns, marca.st_size)
        actualizado = datetime.fromtimestamp(marca.st_mtime, timezone.utc).isoformat()
        def leer_local():
            with _BLOQUEOS_EXCEL[operador]:
                return _leer_local(archivo, version)

        return str(version), actualizado, leer_local
    if enlace:
        meta = _metadatos_carpeta_compartida(enlace, nombre)
        origen = enlace
    else:
        origen = remoto.rstrip('/') + '/' + nombre
        meta = metadatos_excel_onedrive(origen)
    url = meta.get('@microsoft.graph.downloadUrl', '')
    version = meta.get('eTag')
    if not version or not url.startswith('https://'):
        raise OSError('OneDrive no devolvió una versión del Excel.')

    def leer_remoto():
        with _BLOQUEOS_EXCEL[operador]:
            cache = current_app.extensions.setdefault('flm_excel_onedrive', {})
            anterior = cache.get(operador)
            if anterior and anterior[:2] == (origen, version):
                return anterior[2]
            try:
                with urlopen(url, timeout=15) as fuente:
                    datos = _leer(fuente)
            except OSError:
                # Los enlaces de descarga de Graph incluyen acceso temporal.
                raise OSError('No se pudo descargar el Excel desde OneDrive.') from None
            cache[operador] = (origen, version, datos)
            return datos

    return version, meta.get('lastModifiedDateTime', ''), leer_remoto


def _normalizar(texto):
    return ''.join(c for c in normalize('NFKD', texto).casefold() if not 0x300 <= ord(c) <= 0x36f).strip()


def pagina_excel(datos, restricciones, consulta, pagina):
    columnas, filas = datos
    indices = {}
    ambiguas = set()
    for i, nombre in enumerate(columnas):
        clave = nombre.replace('.', '_').strip().upper()
        if clave in indices:
            ambiguas.add(clave)
        indices[clave] = i
    filtros = []
    for campo, valores in restricciones.items():
        if valores:
            clave = campo.replace('.', '_').strip().upper()
            indice = indices.get(clave)
            if indice is None or clave in ambiguas:
                raise RestriccionExcelIncompatible
            permitidos = valores if isinstance(valores, list) else [valores]
            filtros.append((indice, {str(v).strip().upper() for v in permitidos}))
    q = _normalizar(consulta)
    if filtros or q:
        filas = [fila for fila in filas if all(fila[i].strip().upper() in valores for i, valores in filtros)
                 and (not q or q in _normalizar(' '.join(fila)))]
    total = len(filas)
    paginas = max(1, (total + POR_PAGINA - 1) // POR_PAGINA)
    pagina = min(max(pagina, 1), paginas)
    inicio = (pagina - 1) * POR_PAGINA
    return dict(columnas=columnas, filas=filas[inicio:inicio + POR_PAGINA], total=total,
                pagina=pagina, paginas=paginas, inicio=inicio)
