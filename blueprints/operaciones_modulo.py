"""Módulo Operaciones: vista, avance de casos y reporte fotográfico."""
import io
import json
import os
import uuid
import zipfile

from flask import Blueprint, abort, current_app, jsonify, render_template, request, send_file, session, url_for
from werkzeug.utils import secure_filename

from db import db
from models import NucleusHistory
from services import get_menu_proyectos, login_required
from services import operaciones_modulo as op
from services.utilidades import audit_user

bp = Blueprint('operaciones_modulo', __name__)

EXT_FOTOS = {'.jpg', '.jpeg', '.png', '.webp'}
ROLES_TODO = ('zeno', 'suport')


def _rol():
    return str(session.get('rol') or '').strip().lower()


def _modulo_actual():
    return 'documentacion' if request.path.startswith(('/documentacion', '/api/documentacion')) else 'operaciones'


def _nombre_modulo():
    return 'Documentacion' if _modulo_actual() == 'documentacion' else 'Operaciones'


def _acceso(permitir_cualquiera=False):
    menu = get_menu_proyectos(session.get('user_id'), session.get('rol'))
    if _rol() in ROLES_TODO:
        return menu
    nombres = {'Operaciones', 'Documentacion'} if permitir_cualquiera else {_nombre_modulo()}
    if not any(p.nombre in nombres for p in menu):
        abort(403)
    return menu


def _puede_gestionar():
    return _rol() not in ('demo', 'contrata')


def _usuario():
    return audit_user() or str(session.get('username') or 'Desconocido')


def _carpeta_fotos(fila_id):
    ruta = os.path.join(current_app.config['EVIDENCIA_DIR'], 'operaciones', str(fila_id))
    os.makedirs(ruta, exist_ok=True)
    return ruta


@bp.get('/operaciones/')
@login_required
def pagina():
    menu = _acceso()
    if (request.args.get('vista') or '').strip().lower() == 'dash':
        from services import dash_modulos
        return render_template('modulo_dashboard.html', datos=dash_modulos.datos_modulo('operaciones'),
                               modo_actual='dash', gestion_url=url_for('operaciones_modulo.pagina'),
                               dash_url=url_for('operaciones_modulo.pagina', vista='dash'), proyectos_list=menu)
    return render_template(
        'operaciones.html', pestanas=op.PESTANAS, puede_gestionar=_puede_gestionar(),
        proyectos_list=menu, modulo='operaciones', titulo_vista='Operaciones',
    )


@bp.get('/documentacion/')
@login_required
def pagina_documentacion():
    menu = _acceso()
    if (request.args.get('vista') or '').strip().lower() == 'dash':
        from services import dash_modulos
        return render_template('modulo_dashboard.html', datos=dash_modulos.datos_modulo('documentacion'),
                               modo_actual='dash', gestion_url=url_for('operaciones_modulo.pagina_documentacion'),
                               dash_url=url_for('operaciones_modulo.pagina_documentacion', vista='dash'), proyectos_list=menu)
    return render_template(
        'operaciones.html', pestanas=op.PESTANAS_DOCUMENTACION, puede_gestionar=_puede_gestionar(),
        proyectos_list=menu, modulo='documentacion', titulo_vista='Documentación',
    )


def _supervisores_por_proyecto():
    from blueprints.cot_new import SUPERVISORES, SUPERVISORES_CLIENTE
    general = list(dict.fromkeys(SUPERVISORES))
    salida = {'': general, 'OTROS': general}
    for familia in ('CLARO', 'ENTEL', 'INTEGRATEL', 'PEXT'):
        nombres = set(general) | set(SUPERVISORES_CLIENTE.get(familia, ()))
        salida[familia] = sorted(nombres, key=str.casefold)
    return salida


@bp.get('/api/operaciones/lista')
@bp.get('/api/documentacion/lista')
@login_required
def lista():
    _acceso()
    from services import regularizacion as reg
    return jsonify(casos=op.listar_operaciones(_modulo_actual()), supervisores=_supervisores_por_proyecto(),
                   estatus=op.estatus_catalogo(), regularizacion=reg.activo('Operaciones'))


@bp.get('/api/operaciones/estatus')
@bp.get('/api/documentacion/estatus')
@login_required
def estatus_lista():
    _acceso()
    return jsonify(estatus=op.estatus_catalogo())


@bp.post('/api/operaciones/estatus')
@bp.post('/api/documentacion/estatus')
@login_required
def estatus_guardar():
    _acceso()
    if not _puede_gestionar():
        return jsonify(error='Tu rol no permite gestionar Operaciones.'), 403
    datos = request.get_json(silent=True) or {}
    try:
        estatus = op.guardar_estatus_catalogo(datos.get('estatus'))
    except ValueError as exc:
        return jsonify(error=str(exc)), 400
    return jsonify(success=True, estatus=estatus)


@bp.post('/api/operaciones/exportar')
@bp.post('/api/documentacion/exportar')
@login_required
def exportar():
    _acceso()
    modulo = _modulo_actual()
    ids = request.get_json(silent=True)
    if ids is not None and (not isinstance(ids, list) or not 1 <= len(ids) <= 10000
                            or any(type(i) is not int for i in ids)):
        return jsonify(error='Selecciona casos válidos para exportar.'), 400
    casos = op.listar_operaciones(modulo)
    if ids is not None:
        elegidos = set(ids)
        casos = [c for c in casos if c['id'] in elegidos]
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill
    libro = Workbook()
    hoja = libro.active
    hoja.title = 'Documentación' if modulo == 'documentacion' else 'Operaciones'
    cabecera = ['N.° cotización', 'Cliente', 'Nombre cliente', 'Site', 'N.° Ticket', 'Descripción', 'Supervisor',
                'Tipo de gasto', '¿Es refacturable?', 'Interacción', 'Sub total + FEE', 'Aprobado cliente', 'Etapa', 'Estado',
                'Fecha programada', 'Fecha fin programada', 'Responsable', 'Inicio de ejecución', 'Fin de ejecución', 'Comentarios',
                'Fotos del reporte', 'Fecha del reporte', 'Comentario del reporte']
    hoja.append(cabecera)
    for celda in hoja[1]:
        celda.font = Font(bold=True, color='FFFFFF')
        celda.fill = PatternFill('solid', fgColor='173E76')
    for c in casos:
        r = c.get('reporte') if isinstance(c.get('reporte'), dict) else {}
        fotos = r.get('fotos') if isinstance(r.get('fotos'), list) else []
        refact = c.get('refacturable')
        hoja.append([
            c.get('cotizacion'), c.get('cliente'), c.get('cliente_nombre'), c.get('site'), c.get('wo'),
            c.get('motivo'), c.get('supervisor'), c.get('tipo_gasto'),
            'Sí' if refact is True else ('No' if refact is False else '-'), c.get('interaccion'),
            float(c.get('monto') or 0), c.get('fecha_aprobacion'), op.TEXTO_ESTADO.get(c.get('estado'), c.get('estado')),
            c.get('estado_texto'), c.get('fecha_programada'), c.get('fecha_fin_programada'), c.get('responsable'),
            c.get('fecha_inicio'), c.get('fecha_fin'), c.get('observacion'), len(fotos),
            r.get('fecha') or '', r.get('comentario') or '',
        ])
    for columna, ancho in zip('ABCDEFGHIJKLMNOPQRSTUVW',
                              (18, 12, 24, 24, 18, 36, 24, 18, 16, 14, 14, 18, 20, 18, 16, 18, 22, 18, 18, 28, 14, 16, 34)):
        hoja.column_dimensions[columna].width = ancho
    hoja.freeze_panes = 'A2'
    salida = io.BytesIO()
    libro.save(salida)
    salida.seek(0)
    return send_file(salida, as_attachment=True,
                     download_name='Documentacion.xlsx' if modulo == 'documentacion' else 'Operaciones.xlsx',
                     mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')


@bp.post('/api/operaciones/<path:key>/accion')
@bp.post('/api/documentacion/<path:key>/accion')
@login_required
def accion(key):
    _acceso()
    if not _puede_gestionar():
        return jsonify(error='Tu rol no permite gestionar Operaciones.'), 403
    entrada = request.get_json(silent=True) or {}
    try:
        caso = op.accion_operacion(key, str(entrada.get('accion') or ''), entrada, _usuario())
    except ValueError as exc:
        return jsonify(error=str(exc)), 409
    return jsonify(success=True, caso=caso)


@bp.post('/api/operaciones/<path:key>/extorno')
@bp.post('/api/documentacion/<path:key>/extorno')
@login_required
def extorno(key):
    _acceso()
    if not _puede_gestionar():
        return jsonify(error='Tu rol no permite gestionar Operaciones.'), 403
    try:
        _, fila, _ = op._fila(key)
    except ValueError as exc:
        return jsonify(error=str(exc)), 404
    archivo = request.files.get('foto')
    if not archivo or not archivo.filename:
        return jsonify(error='Adjunta la captura del depósito de extorno.'), 400
    ext = os.path.splitext(secure_filename(archivo.filename))[1].lower()
    if ext not in EXT_FOTOS:
        return jsonify(error='Solo se aceptan fotos JPG, PNG o WEBP.'), 400
    carpeta = _carpeta_fotos(fila.id)
    nombre = 'extorno_' + uuid.uuid4().hex + ext
    archivo.save(os.path.join(carpeta, nombre))
    url = '/api/operaciones/foto/%d/%s' % (fila.id, nombre)
    try:
        caso = op.guardar_extorno(key, request.form.get('monto'), request.form.get('comentario'), url, _usuario())
    except ValueError as exc:
        return jsonify(error=str(exc)), 409
    return jsonify(success=True, caso=caso)


@bp.post('/api/operaciones/<path:key>/comprobante')
@bp.post('/api/documentacion/<path:key>/comprobante')
@login_required
def comprobante(key):
    _acceso()
    if not _puede_gestionar():
        return jsonify(error='Tu rol no permite gestionar Operaciones.'), 403
    try:
        _, fila, _ = op._fila(key)
    except ValueError as exc:
        return jsonify(error=str(exc)), 404
    archivo = request.files.get('foto')
    if not archivo or not archivo.filename:
        return jsonify(error='Adjunta la foto del comprobante.'), 400
    ext = os.path.splitext(secure_filename(archivo.filename))[1].lower()
    if ext not in EXT_FOTOS:
        return jsonify(error='Solo se aceptan fotos JPG, PNG o WEBP.'), 400
    carpeta = _carpeta_fotos(fila.id)
    nombre = 'comprobante_' + uuid.uuid4().hex + ext
    archivo.save(os.path.join(carpeta, nombre))
    url = '/api/operaciones/foto/%d/%s' % (fila.id, nombre)
    try:
        caso = op.guardar_comprobante(key, url, _usuario())
    except ValueError as exc:
        return jsonify(error=str(exc)), 409
    return jsonify(success=True, caso=caso, url=url)


@bp.get('/api/operaciones/<path:key>/facturas')
@bp.get('/api/documentacion/<path:key>/facturas')
@login_required
def facturas_zip(key):
    _acceso()
    try:
        _, _, datos = op._fila(key)
    except ValueError as exc:
        return jsonify(error=str(exc)), 404
    from blueprints.refacturable import _expediente_copiar, _expediente_extension, _expediente_fuente
    from models import Proyecto
    registros = datos.get('_PROVEEDOR_REGISTROS') if isinstance(datos.get('_PROVEEDOR_REGISTROS'), list) else []
    urls = [u for r in registros if isinstance(r, dict)
            for u in (r.get('urls') if isinstance(r.get('urls'), list) else [r.get('url')]) if u]
    urls = list(dict.fromkeys(urls or [u for u in (datos.get('_PROVEEDOR_FACTURAS') or []) if isinstance(u, str) and u]))
    if not urls:
        return jsonify(error='Este caso no tiene facturas subidas.'), 404
    proyecto = Proyecto.query.filter_by(nombre='Cotizaciones').first()
    salida = io.BytesIO()
    estado = [0]
    try:
        with zipfile.ZipFile(salida, 'w', zipfile.ZIP_DEFLATED) as zf:
            for n, url in enumerate(urls, 1):
                try:
                    fuente = _expediente_fuente(url, 'cotizacion/correo', proyecto)
                except Exception:
                    continue
                try:
                    _expediente_copiar(zf, fuente, 'factura_%02d%s' % (n, _expediente_extension(url, '.pdf')),
                                       estado, 250 * 1024 * 1024)
                except OverflowError:
                    return jsonify(error='Las facturas superan el tamaño máximo de descarga.'), 413
                except Exception:
                    continue
                finally:
                    fuente.close()
    except OverflowError:
        return jsonify(error='Las facturas superan el tamaño máximo de descarga.'), 413
    salida.seek(0)
    return send_file(salida, as_attachment=True, download_name='Facturas_%s.zip' % secure_filename(key),
                     mimetype='application/zip')


@bp.post('/api/operaciones/<path:key>/reporte')
@bp.post('/api/documentacion/<path:key>/reporte')
@login_required
def reporte(key):
    _acceso()
    if not _puede_gestionar():
        return jsonify(error='Tu rol no permite gestionar Operaciones.'), 403
    fila = None
    try:
        _, fila, _ = op._fila(key)
    except ValueError as exc:
        return jsonify(error=str(exc)), 404
    archivos = request.files.getlist('fotos')
    archivos = [a for a in archivos if a and a.filename]
    if not archivos:
        return jsonify(error='Adjunta al menos una foto del reporte.'), 400
    if len(archivos) > 20:
        return jsonify(error='Puedes subir hasta 20 fotos por reporte.'), 400
    carpeta = _carpeta_fotos(fila.id)
    urls = []
    for archivo in archivos:
        ext = os.path.splitext(secure_filename(archivo.filename))[1].lower()
        if ext not in EXT_FOTOS:
            return jsonify(error='Solo se aceptan fotos JPG, PNG o WEBP.'), 400
        nombre = uuid.uuid4().hex + ext
        archivo.save(os.path.join(carpeta, nombre))
        urls.append('/api/operaciones/foto/%d/%s' % (fila.id, nombre))
    try:
        caso = op.guardar_reporte(key, request.form.get('fecha'), request.form.get('comentario'),
                                  urls, _usuario())
    except ValueError as exc:
        return jsonify(error=str(exc)), 409
    return jsonify(success=True, caso=caso)


@bp.get('/api/operaciones/foto/<int:fila_id>/<path:nombre>')
@bp.get('/api/documentacion/foto/<int:fila_id>/<path:nombre>')
@login_required
def foto(fila_id, nombre):
    _acceso(permitir_cualquiera=True)
    nombre = secure_filename(nombre)
    ruta = os.path.join(current_app.config['EVIDENCIA_DIR'], 'operaciones', str(fila_id), nombre)
    if not nombre or not os.path.isfile(ruta):
        abort(404)
    return send_file(ruta)
