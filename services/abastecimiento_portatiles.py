"""Lectura en vivo del Excel de Generadores portátiles del ETL."""
import json
from datetime import date, datetime, timezone
from hashlib import sha256
from io import BytesIO
from os import fstat
from pathlib import Path
from threading import Lock
from time import monotonic
from urllib.parse import quote
from urllib.request import Request, urlopen
from xml.etree.ElementTree import ParseError
from zipfile import BadZipFile, ZipFile

from flask import current_app
from openpyxl import load_workbook
from openpyxl.utils.exceptions import InvalidFileException

LIMITE = 10 * 1024 * 1024
_BLOQUEO_TOKEN = Lock()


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


def excel_vigente(etiquetas):
    local = current_app.config.get('ABASTECIMIENTO_GENERADORES_EXCEL')
    if local or not current_app.config.get('ABASTECIMIENTO_GENERADORES_ONEDRIVE_PATH'):
        archivo = Path(local) if local else (Path(current_app.root_path).parent / 'Bot' / 'ETL' /
                                             'Abastecimiento' / 'FLM - Claro' / 'Generadores Portatiles.xlsx')
        with archivo.open('rb') as fuente:
            estado = fstat(fuente.fileno())
            etiqueta = f'local-{estado.st_mtime_ns}-{estado.st_size}'
            if etiquetas.contains(etiqueta):
                return etiqueta, None
            actualizado = datetime.fromtimestamp(estado.st_mtime, timezone.utc).isoformat()
            datos = leer_excel(fuente)
    else:
        meta = metadatos_excel_onedrive(current_app.config['ABASTECIMIENTO_GENERADORES_ONEDRIVE_PATH'])
        descarga = meta.get('@microsoft.graph.downloadUrl', '')
        if not descarga.startswith('https://') or not meta.get('eTag'):
            raise OSError('OneDrive no devolvió la versión o el archivo.')
        etiqueta = sha256(meta['eTag'].encode()).hexdigest()
        if etiquetas.contains(etiqueta):
            return etiqueta, None
        actualizado = meta.get('lastModifiedDateTime', '')
        try:
            with urlopen(descarga, timeout=10) as fuente:
                datos = leer_excel(fuente)
        except OSError:
            raise OSError('No se pudo descargar el Excel desde OneDrive.') from None
    datos['actualizado'] = actualizado
    return etiqueta, datos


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
