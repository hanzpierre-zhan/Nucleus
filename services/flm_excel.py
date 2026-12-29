"""Lectura paginada y en memoria de los Excel del ETL de FLM."""
from base64 import urlsafe_b64encode
from datetime import datetime, timezone
from functools import lru_cache
from io import BytesIO
from os import environ, fstat
from pathlib import Path
from threading import Lock
from time import monotonic
from unicodedata import normalize
from http.cookiejar import CookieJar
from urllib.parse import quote, urlsplit
from urllib.request import HTTPCookieProcessor, Request, build_opener, urlopen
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
CLAVE_ENLACE = 'flm_excel_onedrive_link'
LIMITE = 30 * 1024 * 1024
LIMITE_COLUMNAS = 500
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
            if (hoja.max_row or 0) > 30001 or (hoja.max_column or 0) > LIMITE_COLUMNAS:
                raise ValueError('El Excel supera el límite de 30,000 filas o %d columnas.' % LIMITE_COLUMNAS)
            filas = hoja.iter_rows(values_only=True, max_col=min(hoja.max_column or LIMITE_COLUMNAS, LIMITE_COLUMNAS))
            # Tabulator interpreta el punto como acceso anidado: se sanea igual que en las importaciones.
            columnas = [_celda(c).strip().replace('.', '_') for c in next(filas, ())]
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
        raise ValueError('El enlace debe ser HTTPS de OneDrive o SharePoint.')
    firma = urlsafe_b64encode(enlace.encode()).decode().rstrip('=')
    cache = current_app.extensions.setdefault('flm_carpeta_compartida', {})
    if cache.get('firma') != firma:
        item = consultar_onedrive(
            '/shares/u!' + firma + '/driveItem?$select=id,name,parentReference,folder,file,eTag,lastModifiedDateTime,@microsoft.graph.downloadUrl'
        )
        if isinstance(item.get('file'), dict):
            # Enlace directo al archivo Excel del proyecto.
            nombre_item = str(item.get('name') or '').strip()
            if nombre_item and nombre_item.casefold() != nombre.casefold():
                raise ValueError('El enlace es del archivo %s; para este proyecto usa %s.' % (nombre_item, nombre))
            cache.update(firma=firma, archivo=item)
            return item
        drive = (item.get('parentReference') or {}).get('driveId')
        if not isinstance(item.get('folder'), dict) or not drive or not item.get('id'):
            raise ValueError('El enlace debe ser de la carpeta compartida o del archivo Excel del proyecto.')
        cache.update(firma=firma, drive=drive, carpeta=item['id'])
    if cache.get('archivo') is not None:
        item = cache['archivo']
        nombre_item = str(item.get('name') or '').strip()
        if nombre_item and nombre_item.casefold() != nombre.casefold():
            raise ValueError('El enlace es del archivo %s; para este proyecto usa %s.' % (nombre_item, nombre))
        return item
    ruta = '/drives/' + quote(cache['drive'], safe='') + '/items/' + quote(cache['carpeta'], safe='')
    return consultar_onedrive(ruta + ':/' + quote(nombre, safe='') + '?$select=eTag,lastModifiedDateTime,@microsoft.graph.downloadUrl')


def _metadatos_por_nombre(operador, nombre):
    """Si el enlace guardado quedó obsoleto, busca el Excel en el OneDrive autenticado."""
    recurso = ('/me/drive/root/search(q=\'' + quote(nombre, safe='') + '\')'
               '?$select=id,name,parentReference,file,eTag,lastModifiedDateTime,@microsoft.graph.downloadUrl')
    respuesta = consultar_onedrive(recurso)
    items = respuesta.get('value') if isinstance(respuesta, dict) else None
    if not isinstance(items, list):
        raise OSError('OneDrive no devolvió resultados de búsqueda.')
    candidatos = []
    for item in items:
        if not isinstance(item, dict) or str(item.get('name') or '').strip().casefold() != nombre.casefold():
            continue
        ruta = str((item.get('parentReference') or {}).get('path') or '').casefold()
        puntos = 0
        if '/etl' in ruta:
            puntos += 4
        if operador in ruta:
            puntos += 2
        if 'backup' in ruta or 'respaldo' in ruta:
            puntos -= 4
        candidatos.append((puntos, str(item.get('lastModifiedDateTime') or ''), item))
    if not candidatos:
        raise OSError('No se encontró el Excel de %s en OneDrive.' % operador)
    candidatos.sort(key=lambda c: (c[0], c[1]), reverse=True)
    item = candidatos[0][2]
    if not item.get('eTag') or not str(item.get('@microsoft.graph.downloadUrl') or '').startswith('https://'):
        item_id = str(item.get('id') or '').strip()
        if not item_id:
            raise OSError('OneDrive no devolvió el archivo Excel.')
        item = consultar_onedrive('/me/drive/items/' + quote(item_id, safe='')
                                  + '?$select=eTag,lastModifiedDateTime,@microsoft.graph.downloadUrl')
    return item


PROYECTOS_FLM = {
    'claro': 'FLM - CLARO',
    'entel': 'FLM - ENTEL',
    'integratel': 'FLM - INTEGRATEL',
    'pext': 'FLM - PEXT',
}


def _proyecto_enlace(operador):
    from models import Proyecto
    nombre = PROYECTOS_FLM.get(operador)
    return Proyecto.query.filter_by(nombre=nombre).first() if nombre else None


def enlace_guardado(operador):
    from models import AppConfig
    proyecto = _proyecto_enlace(operador)
    if proyecto is None:
        return ''
    cfg = AppConfig.query.filter_by(proyecto_id=proyecto.id, clave=CLAVE_ENLACE).first()
    return (cfg.valor or '').strip() if cfg else ''


def enlace_actual(operador):
    cache = current_app.extensions.setdefault('flm_enlace_cache', {})
    if operador not in cache:
        cache[operador] = enlace_guardado(operador)
    guardado = cache[operador]
    if guardado:
        return guardado
    return str(current_app.config.get('FLM_EXCEL_ONEDRIVE_LINK') or '').strip()


def guardar_enlace(operador, enlace):
    operador = str(operador or '').strip().lower()
    if operador not in ARCHIVOS:
        raise ValueError('Proyecto FLM no válido.')
    enlace = str(enlace or '').strip()
    if enlace:
        direccion = urlsplit(enlace)
        host = direccion.hostname or ''
        if direccion.scheme != 'https' or not (
                host.endswith('.sharepoint.com') or host in ('onedrive.live.com', '1drv.ms')):
            raise ValueError('Pega un enlace HTTPS compartido de OneDrive o SharePoint.')
    from db import db
    from models import AppConfig
    proyecto = _proyecto_enlace(operador)
    if proyecto is None:
        raise ValueError('No se encontró el proyecto FLM para guardar el enlace.')
    cfg = AppConfig.query.filter_by(proyecto_id=proyecto.id, clave=CLAVE_ENLACE).first()
    if cfg is None:
        cfg = AppConfig(proyecto_id=proyecto.id, clave=CLAVE_ENLACE, valor='')
        db.session.add(cfg)
    cfg.valor = enlace
    db.session.commit()
    for clave in ('flm_carpeta_compartida', 'flm_excel_onedrive', 'flm_excel_operacion', 'flm_enlace_cache',
                  'flm_fuente_vigente'):
        current_app.extensions.pop(clave, None)
    return enlace


def modo_operacion(operador):
    """Indica si la vista de operación debe leer este Excel en lugar de Neon."""
    if operador not in ARCHIVOS:
        return False
    local = current_app.config.get('FLM_EXCEL_DIR')
    if local:
        return (Path(local) / ARCHIVOS[operador]).is_file()
    return bool(enlace_actual(operador) or current_app.config.get('FLM_EXCEL_ONEDRIVE_DIR'))


def _campo_clave(operador, columnas):
    preferidos = {'claro': ('ticket id',), 'integratel': ('task id',),
                  'entel': ('numero de wo',), 'pext': ('numero de wo',)}
    genericos = ('numero de wo', 'ticket id', 'task id', 'ticket id(create)', 'task id(create)')
    normalizadas = [(col, _normalizar(col)) for col in columnas]
    for buscado in preferidos.get(operador, ()) + genericos:
        for col, clave in normalizadas:
            if clave == buscado:
                return col
    for col, clave in normalizadas:
        if 'wo' in clave.split() or 'ticket id' in clave or 'task id' in clave:
            return col
    return columnas[0] if columnas else ''


def filas_operacion(operador):
    """Filas del Excel listas para la tabla de Operación FLM (en memoria, sin Neon)."""
    cache = current_app.extensions.setdefault('flm_excel_operacion', {})
    anterior = cache.get(operador)
    local = current_app.config.get('FLM_EXCEL_DIR')
    # Fuera de disco local se reutiliza la última lectura unos segundos: abrir SLA no
    # debe volver a consultar OneDrive/Graph en cada petición.
    if anterior and not local and len(anterior) > 4 and monotonic() - anterior[4] < 60:
        return anterior[1], anterior[2], anterior[3]
    version, _actualizado, leer = fuente_vigente(operador)
    columnas, filas = leer()
    if anterior and anterior[0] == version:
        cache[operador] = (version, anterior[1], anterior[2], anterior[3], monotonic())
        return anterior[1], anterior[2], anterior[3]
    campo = _campo_clave(operador, columnas)
    indice = columnas.index(campo) if campo in columnas else 0
    resultado, vistos = [], set()
    for fila in filas:
        if indice >= len(fila):
            continue
        clave = str(fila[indice] or '').strip()
        if not clave or clave in vistos:
            continue
        vistos.add(clave)
        # Solo se envían celdas con dato: el Excel de Entel trae cientos de columnas
        # y muchas quedan vacías; la lista completa de columnas se conserva aparte.
        datos = {}
        for i, col in enumerate(columnas):
            if not col:
                continue
            valor = str(fila[i] if i < len(fila) else '')
            if valor:
                datos[col] = valor
        datos['_key'] = clave
        resultado.append(datos)
    cache[operador] = (version, resultado, columnas, campo, monotonic())
    return resultado, columnas, campo


def filas_si_activo(nombre_proyecto):
    """Filas del Excel solo para el grupo FLM (modo OneDrive); None para Operación FLM."""
    from flask import session
    nombre = str(nombre_proyecto or '').strip()
    if not nombre.upper().startswith('FLM - '):
        return None
    operador = nombre[6:].strip().lower()
    if operador not in ARCHIVOS:
        return None
    if not modo_operacion(operador):
        # En el proyecto abierto desde el grupo FLM no se cae a Neon si falta el enlace.
        return [] if session.get('flm_vista_excel') == operador else None
    if session.get('flm_vista_excel') != operador and not session.get('flm_modo_excel'):
        return None
    try:
        return filas_operacion(operador)[0]
    except Exception:
        current_app.logger.warning('No se pudo leer el Excel FLM de %s', operador, exc_info=True)
        return []


def actualizado_si_activo(nombre_proyecto):
    """Fecha/hora de modificación del Excel cuando el grupo FLM está leyendo ese archivo."""
    from flask import session
    nombre = str(nombre_proyecto or '').strip()
    if not nombre.upper().startswith('FLM - '):
        return ''
    operador = nombre[6:].strip().lower()
    if operador not in ARCHIVOS:
        return ''
    if not modo_operacion(operador):
        return ''
    if session.get('flm_vista_excel') != operador and not session.get('flm_modo_excel'):
        return ''
    try:
        return str(fuente_vigente(operador)[1] or '')
    except Exception:
        current_app.logger.warning('No se pudo obtener la fecha del Excel FLM de %s', operador, exc_info=True)
        return ''


def _archivo_local_sincronizado(operador):
    """Copia local de OneDrive en Windows (para equipos sin credenciales Graph)."""
    nombre = ARCHIVOS.get(operador)
    if not nombre:
        return None
    raiz = (environ.get('OneDriveCommercial') or environ.get('OneDrive') or '').strip()
    if not raiz or not Path(raiz).is_dir():
        return None
    subcarpetas = {
        'claro': ('Bot/Claro/Etl', 'Proyect/Bot/ETL'),
        'entel': ('Bot/Entel/Etl', 'Proyect/Bot/ETL'),
        'integratel': ('Bot/Integratel/Etl', 'Proyect/Bot/ETL'),
        'pext': ('Bot/Pext/Etl', 'Proyect/Bot/ETL'),
    }.get(operador, ())
    for relativa in subcarpetas:
        archivo = Path(raiz) / relativa / nombre
        if archivo.is_file():
            return archivo
    return None


def _fuente_local(operador, archivo):
    marca = archivo.stat()
    version = (marca.st_mtime_ns, marca.st_size)
    actualizado = datetime.fromtimestamp(marca.st_mtime, timezone.utc).isoformat()

    def leer_local():
        with _BLOQUEOS_EXCEL[operador]:
            return _leer_local(archivo, version)

    return str(version), actualizado, leer_local


def _fuente_enlace_directo(operador, enlace):
    """Descarga un Excel compartido por su enlace directo, sin depender de Graph.

    Los enlaces personales de SharePoint/OneDrive (:x:) permiten descargar el
    archivo con ?download=1. Se usa cuando el token de Graph falla o no existe.
    """
    if ':x:' not in enlace:
        raise OSError('El enlace compartido no es un archivo Excel directo.')

    def abrir(url, metodo):
        abridor = build_opener(HTTPCookieProcessor(CookieJar()))
        return abridor.open(Request(url, method=metodo), timeout=25)

    url = enlace + ('&' if '?' in enlace else '?') + 'download=1'
    try:
        with abrir(url, 'HEAD') as respuesta:
            cabeceras = respuesta.headers
            tipo = str(cabeceras.get('Content-Type') or '').lower()
            if 'spreadsheet' not in tipo and 'excel' not in tipo and 'octet-stream' not in tipo:
                raise OSError('El enlace compartido no devolvió un Excel.')
            version = str(cabeceras.get('ETag') or '').strip()
            actualizado = str(cabeceras.get('Last-Modified') or '').strip()
            if not version:
                version = '%s|%s' % (actualizado, cabeceras.get('Content-Length') or '')
    except OSError:
        raise
    except Exception as error:
        raise OSError('No se pudo consultar el enlace compartido de OneDrive.') from error
    if not version.strip('|'):
        raise OSError('OneDrive no devolvió una versión del Excel.')

    def leer_remoto():
        with _BLOQUEOS_EXCEL[operador]:
            cache = current_app.extensions.setdefault('flm_excel_onedrive', {})
            anterior = cache.get(operador)
            if anterior and anterior[:2] == (enlace, version):
                return anterior[2]
            try:
                with abrir(url, 'GET') as fuente:
                    datos = _leer(fuente)
            except OSError:
                raise OSError('No se pudo descargar el Excel desde OneDrive.') from None
            cache[operador] = (enlace, version, datos)
            return datos

    return version, actualizado, leer_remoto


def _resolver_fuente_vigente(operador):
    nombre = ARCHIVOS[operador]
    local = current_app.config.get('FLM_EXCEL_DIR')
    remoto = current_app.config.get('FLM_EXCEL_ONEDRIVE_DIR')
    enlace = enlace_actual(operador)
    if local or not (remoto or enlace):
        carpeta = Path(local) if local else Path(current_app.root_path).parent / 'Bot' / 'ETL' / 'FLM' / 'Proyectos'
        archivo = carpeta / nombre
        return _fuente_local(operador, archivo)
    if enlace:
        try:
            meta = _metadatos_carpeta_compartida(enlace, nombre)
        except (OSError, ValueError) as error_enlace:
            # 1) El enlace directo :x: no necesita Graph y suele ser la vía más rápida.
            if ':x:' in enlace:
                try:
                    return _fuente_enlace_directo(operador, enlace)
                except OSError:
                    pass
            # 2) Si el enlace guardado quedó obsoleto se busca el Excel actual en OneDrive.
            try:
                meta = _metadatos_por_nombre(operador, nombre)
            except Exception:
                # 3) Último recurso en Windows: copia local sincronizada (si no está bloqueada).
                archivo = _archivo_local_sincronizado(operador)
                if archivo is not None:
                    try:
                        return _fuente_local(operador, archivo)
                    except OSError:
                        pass
                raise error_enlace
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


_TTL_FUENTE_VIGENTE = 120.0


def fuente_vigente(operador):
    """Resuelve la fuente del Excel reutilizando la última consulta remota unos segundos."""
    if current_app.config.get('FLM_EXCEL_DIR'):
        return _resolver_fuente_vigente(operador)
    enlace = enlace_actual(operador)
    remoto = current_app.config.get('FLM_EXCEL_ONEDRIVE_DIR')
    if not (remoto or enlace):
        return _resolver_fuente_vigente(operador)
    cache = current_app.extensions.setdefault('flm_fuente_vigente', {})
    clave = (operador, enlace or '', remoto or '')
    prev = cache.get(clave)
    ahora = monotonic()
    if prev and ahora - prev[0] < _TTL_FUENTE_VIGENTE:
        return prev[1], prev[2], prev[3]
    res = _resolver_fuente_vigente(operador)
    cache[clave] = (ahora, res[0], res[1], res[2])
    return res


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
