"""Vistas nuevas (en prueba) con el diseño de Caja Chica: Dataper, Material, Sites, Combustible y Usuarios.

Leen los mismos datos de cada módulo; para editar reutilizan /api/rows/* (con todas sus validaciones),
por eso al abrir la vista se fija el módulo en la sesión, igual que /switch_project.
"""
import io
import json
from hashlib import sha256
from decimal import Decimal, InvalidOperation

from flask import Blueprint, Response, abort, current_app, jsonify, redirect, render_template, request, send_file, session, url_for

from models import AccesoProyecto, AppConfig, NucleusData, Proyecto
from services import get_menu_proyectos, login_required
from services.asistencia_movil import leer_foto, nombre_foto_perfil
from services.recursos_flm import familia

bp = Blueprint('vistas_nuevas', __name__)
ROLES_TODO = ('zeno', 'suport', 'admin')
FAMILIAS = (('ENTEL', 'Entel', '#2563eb'), ('CLARO', 'Claro', '#dc2626'), ('INTEGRATEL', 'Integratel', '#16a34a'),
            ('PEXT', 'PEXT', '#f08a1c'))

# slug: (proyecto, título, icono, campo de pestaña, pestañas, campo clave visible, campo a sumar, unidad)
MODULOS = {
    'dataper': ('Dataper', 'Dataper', 'fa-users', 'PROYECTO', 'familias', 'DOCUMENTO', None, ''),
    'material': ('Material', 'Material', 'fa-boxes-stacked', 'PROYECTO', 'familias', 'COD_MATERIAL', None, ''),
    'sites': ('SITE', 'Sites', 'fa-location-dot', 'Proyecto', 'familias', 'Código del sitio | Site ID', None, ''),
    'combustible': ('Combustible', 'Combustible', 'fa-gas-pump', 'MOVIMIENTO',
                    (('INGRESO', 'Ingreso', '#16a34a'), ('GASTO', 'Gasto', '#dc2626')), 'ID DE REPORTE', 'GALONES', 'gal'),
}


def _rol():
    return str(session.get('rol') or '').strip().lower()


@bp.get('/abastecimiento/')
@login_required
def abastecimiento():
    from blueprints.abastecimiento import gestion
    return gestion()


def _acceso_flm_excel(operador):
    from services.flm_excel import ARCHIVOS

    if operador not in ARCHIVOS:
        abort(404)
    menu = get_menu_proyectos(session['user_id'], session['rol'])
    proyecto = next((p for p in menu if p.nombre == 'FLM - ' + operador.upper()), None)
    if proyecto is None:
        abort(403)
    if _rol() == 'zeno':
        return menu, proyecto, {}
    acceso = AccesoProyecto.query.filter_by(usuario_id=session['user_id'], proyecto_id=proyecto.id).first()
    if not acceso:
        abort(403)
    try:
        restricciones = json.loads(acceso.restricciones or '{}')
    except (ValueError, TypeError):
        abort(403)
    if not isinstance(restricciones, dict):
        abort(403)
    return menu, proyecto, restricciones


@bp.post('/api/flm-excel/enlace')
@login_required
def flm_excel_enlace():
    if _rol() not in ('zeno', 'suport', 'admin'):
        return jsonify(error='No tienes permiso para configurar el enlace de FLM.'), 403
    from services.flm_excel import guardar_enlace
    datos = request.get_json(silent=True) or {}
    try:
        enlace = guardar_enlace(datos.get('operador', ''), datos.get('enlace', ''))
    except ValueError as exc:
        return jsonify(error=str(exc)), 400
    return jsonify(ok=True, enlace=enlace)


@bp.get('/flm-excel/<operador>/')
@login_required
def flm_excel(operador):
    from services.flm_excel import ARCHIVOS

    if operador not in ARCHIVOS:
        abort(404)
    _menu, proyecto, _ = _acceso_flm_excel(operador)
    # Misma vista de Operación FLM, pero el grupo FLM carga del Excel compartido.
    session.pop('flm_resource_context', None)
    session['flm_vista_excel'] = operador
    session['flm_modo_excel'] = True
    session['current_proyecto_id'] = int(proyecto.id)
    session['current_proyecto_nombre'] = proyecto.nombre
    wo = str(request.args.get('wo') or '').strip()
    # Al entrar desde el grupo FLM se abre SLA por defecto (PEXT abre Tickets; también enlaces directos a una WO).
    destino = {'vista': request.args.get('vista') or ('tickets' if (wo or operador == 'pext') else 'sla')}
    if wo:
        destino['wo'] = wo
    return redirect(url_for('pages.index', **destino))


@bp.get('/flm-excel/<operador>/datos')
@login_required
def flm_excel_datos(operador):
    from services.flm_excel import RestriccionExcelIncompatible, fuente_vigente, pagina_excel

    _, _, restricciones = _acceso_flm_excel(operador)
    q = request.args.get('q', '').strip()[:150]
    pagina = request.args.get('pagina', 1, type=int)
    try:
        version, actualizado, leer = fuente_vigente(operador)
        etiqueta = sha256(json.dumps([operador, version, restricciones, q, pagina], sort_keys=True).encode()).hexdigest()
        if request.if_none_match.contains(etiqueta):
            respuesta = Response(status=304)
        else:
            datos = pagina_excel(leer(), restricciones, q, pagina)
            respuesta = jsonify(**datos, actualizado=actualizado)
    except RestriccionExcelIncompatible:
        return jsonify(error='El Excel no contiene una columna requerida por tus permisos.'), 403
    except FileNotFoundError:
        return jsonify(error='El servidor todavía no tiene acceso al Excel de este proyecto.'), 503
    except ValueError as exc:
        return jsonify(error=str(exc)), 422
    except OSError:
        current_app.logger.warning('No se pudo leer el Excel FLM de %s', operador, exc_info=True)
        return jsonify(error='No se pudo leer el Excel. Se volverá a consultar.'), 503
    respuesta.set_etag(etiqueta)
    respuesta.cache_control.private = True
    respuesta.cache_control.no_cache = True
    return respuesta


def _modulo(slug):
    if slug not in MODULOS:
        abort(404)
    nombre = MODULOS[slug][0]
    proyecto = next((p for p in get_menu_proyectos(session.get('user_id'), session.get('rol')) if p.nombre == nombre), None)
    if proyecto is None:
        abort(403)
    return proyecto


def _pestanas(slug):
    definicion = MODULOS[slug][4]
    return FAMILIAS if definicion == 'familias' else definicion


def _clave_pestana(slug, datos):
    campo = MODULOS[slug][3]
    valor = str(datos.get(campo) or '').strip()
    return (familia(valor) or 'OTROS') if MODULOS[slug][4] == 'familias' else (valor.upper() or 'OTROS')


def _columnas(proyecto, filas):
    """Orden y visibilidad del layout guardado del módulo; si no hay, los campos más usados."""
    cfg = AppConfig.query.filter_by(proyecto_id=proyecto.id, clave='column_layout').first()
    try:
        layout = json.loads(cfg.valor) if cfg and cfg.valor else []
    except ValueError:
        layout = []
    visibles = [c['field'] for c in layout if isinstance(c, dict) and c.get('field') and c.get('visible') is not False
                and not str(c['field']).startswith('_')]
    conteo = {}
    for f in filas[:500]:
        for k in f['datos']:
            if not str(k).startswith('_') and k not in ('EDITADO POR', 'undefined'):
                conteo[k] = conteo.get(k, 0) + 1
    if visibles:
        return [c for c in visibles if c in conteo] or list(conteo)
    return sorted(conteo, key=lambda k: -conteo[k])


def _listas(slug):
    """Campos que se eligen de una lista en la ventana de edición."""
    if slug == 'material':
        from services.personal import proyectos_permitidos
        from migrations.material_catalogo import CATALOGO
        unidades = sorted({unidad for _, _, _, unidad in CATALOGO}, key=str.casefold)
        tipos = sorted({tipo for _, _, tipo, _ in CATALOGO})
        return {'PROYECTO': proyectos_permitidos(), 'UM': unidades, 'TIPO': tipos}
    if slug != 'dataper':
        return {}
    from services.personal import CARGOS_DATAPER, DEPARTAMENTOS, proyectos_permitidos
    return {'ESTADO': ['ACTIVO', 'CESADO'], 'PROYECTO': proyectos_permitidos(),
            'DEPARTAMENTO': DEPARTAMENTOS, 'CARGO': CARGOS_DATAPER}


@bp.get('/vista/<slug>/')
@login_required
def pagina(slug):
    proyecto = _modulo(slug)
    # Las ediciones usan /api/rows/*, que trabajan sobre el módulo de la sesión (igual que /switch_project).
    session.pop('flm_resource_context', None)
    session['current_proyecto_id'], session['current_proyecto_nombre'] = int(proyecto.id), proyecto.nombre
    _, titulo, icono, _, _, clave, suma, unidad = MODULOS[slug]
    rol = _rol()
    menu = get_menu_proyectos(session.get('user_id'), session.get('rol'))
    extras = [('Generadores', url_for('vistas_nuevas.abastecimiento', estado='generadores'), 'fa-bolt')
              for p in menu if slug == 'combustible' and p.nombre == 'Abastecimiento']
    return render_template('vista_nueva.html', slug=slug, titulo=titulo, icono=icono, proyecto_id=proyecto.id,
                           pestanas=_pestanas(slug), campo_clave=clave, unidad=unidad, suma=suma or '',
                           puede_editar=rol not in ('demo', 'contrata') and (slug != 'sites' or rol in ('zeno', 'suport', 'supervisor')),
                           puede_clave=slug == 'dataper' and rol not in ('demo', 'contrata'), proyectos=None,
                           extras=extras, listas=_listas(slug), proyectos_list=menu)


@bp.get('/api/vista/<slug>/lista')
@login_required
def lista(slug):
    proyecto = _modulo(slug)
    permitidas = None
    if _rol() not in ROLES_TODO and MODULOS[slug][4] == 'familias':
        from services.recursos_flm import familias_permitidas
        permitidas = familias_permitidas()
    filas = []
    for rid, key, crudo in (NucleusData.query.filter_by(proyecto_id=proyecto.id)
                            .with_entities(NucleusData.id, NucleusData.key_value, NucleusData.data_json)
                            .order_by(NucleusData.id.desc())):
        try:
            datos = json.loads(crudo or '{}')
        except ValueError:
            continue
        if slug == 'dataper':
            from services.personal import presentar_ficha
            datos = presentar_ficha(datos)
        pestana = _clave_pestana(slug, datos)
        if permitidas is not None and pestana not in permitidas:
            continue
        visibles = {k: v for k, v in datos.items() if not str(k).startswith('_') and not isinstance(v, (dict, list))}
        clave = MODULOS[slug][5]
        if not str(visibles.get(clave) or '').strip():
            visibles[clave] = key  # la clave del registro (p. ej. DOCUMENTO en Dataper) siempre se ve
        fila = {'id': rid, 'key': key, 'pestana': pestana, 'datos': visibles}
        if slug == 'dataper' and nombre_foto_perfil(datos):
            fila['foto_perfil'] = url_for('vistas_nuevas.foto_perfil_dataper', rid=rid)
        filas.append(fila)
    columnas = _columnas(proyecto, filas)
    if slug == 'material':
        principales = ['COD_MATERIAL', 'DESCRIPCION_MATERIAL', 'PROYECTO', 'UM', 'TIPO']
        columnas = principales + [c for c in columnas if c not in principales]
    if slug == 'dataper':
        from services.personal import FICHA_PERSONAL, resolver_supervisores
        resolver = resolver_supervisores(f['datos'] for f in filas)
        for fila in filas:
            datos = fila['datos']
            datos['SUPERVISOR'] = resolver(datos.get('SUPERVISOR', ''))
        principales = ['TECNICO', *FICHA_PERSONAL, 'SUPERVISOR']
        columnas = principales + [c for c in columnas if c not in principales]
    clave = MODULOS[slug][5]
    # La columna clave va siempre primero, aunque el diseño guardado del módulo la tenga oculta.
    columnas = [clave] + [c for c in columnas if c != clave]
    return jsonify(columnas=columnas, filas=filas)


@bp.get('/api/vista/dataper/<int:rid>/foto-perfil')
@login_required
def foto_perfil_dataper(rid):
    proyecto = _modulo('dataper')
    fila = NucleusData.query.filter_by(proyecto_id=proyecto.id, id=rid).first_or_404()
    from services.perfil_dataper import leer
    from services.recursos_flm import familias_permitidas
    datos = leer(fila)
    if _rol() not in ROLES_TODO and _clave_pestana('dataper', datos) not in familias_permitidas():
        abort(404)
    nombre = nombre_foto_perfil(datos)
    if not nombre:
        abort(404)
    try:
        contenido = leer_foto(nombre)
    except Exception:
        abort(404)
    return Response(contenido, mimetype='image/jpeg', headers={
        'Cache-Control': 'no-store, private', 'X-Content-Type-Options': 'nosniff',
    })


def _fijar_modulo(slug):
    """Las ediciones reutilizan /api/rows/*, que trabaja sobre el módulo de la sesión: se fija aquí
    para que dos vistas abiertas a la vez no guarden en el módulo equivocado."""
    proyecto = _modulo(slug)
    session.pop('flm_resource_context', None)
    session['current_proyecto_id'], session['current_proyecto_nombre'] = int(proyecto.id), proyecto.nombre


@bp.post('/api/vista/<slug>/actualizar')
@login_required
def actualizar(slug):
    _fijar_modulo(slug)
    from blueprints.rows import api_rows_update
    return api_rows_update()


@bp.post('/api/vista/<slug>/agregar')
@login_required
def agregar(slug):
    _fijar_modulo(slug)
    from blueprints.rows import api_rows_add
    return api_rows_add()


@bp.post('/api/vista/dataper/eliminar')
@login_required
def eliminar_dataper():
    if _rol() not in ('zeno', 'suport', 'supervisor'):
        abort(403)
    _fijar_modulo('dataper')
    from blueprints.rows import api_rows_delete
    return api_rows_delete()


@bp.post('/api/vista/<slug>/exportar')
@login_required
def exportar(slug):
    from openpyxl import Workbook
    from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
    from openpyxl.styles import Font, PatternFill
    from openpyxl.utils import get_column_letter
    datos = request.get_json(silent=True) or {}
    ids, columnas = datos.get('ids'), datos.get('columnas')
    if (not isinstance(ids, list) or not 1 <= len(ids) <= 50000 or any(type(i) is not int for i in ids)
            or not isinstance(columnas, list) or not all(isinstance(c, str) for c in columnas)):
        return jsonify(error='Selecciona registros válidos para exportar.'), 400
    proyecto = _modulo(slug)
    elegidos = set(ids)
    resolver = None
    if slug == 'dataper' and 'SUPERVISOR' in columnas:
        from services.personal import resolver_supervisores
        padron = NucleusData.query.filter_by(proyecto_id=proyecto.id).with_entities(NucleusData.data_json)
        resolver = resolver_supervisores(json.loads(crudo or '{}') for crudo, in padron)
    libro = Workbook()
    hoja = libro.active
    hoja.title = MODULOS[slug][1][:30]
    hoja.append(['ID', *columnas])
    for rid, key, crudo in (NucleusData.query.filter(NucleusData.proyecto_id == proyecto.id, NucleusData.id.in_(elegidos))
                            .with_entities(NucleusData.id, NucleusData.key_value, NucleusData.data_json)):
        fila = json.loads(crudo or '{}')
        if slug == 'dataper':
            from services.personal import presentar_ficha
            fila = presentar_ficha(fila)
            if resolver:
                fila['SUPERVISOR'] = resolver(fila.get('SUPERVISOR', ''))
        valores = [key, *(fila.get(c, '') for c in columnas)]
        if slug == 'dataper':
            valores = [str(v).upper() if v is not None else '' for v in valores]
        hoja.append([ILLEGAL_CHARACTERS_RE.sub('', str(v)) if v not in (None, '') else '' for v in valores])
        if slug == 'dataper':
            for celda in hoja[hoja.max_row]:
                celda.data_type = 's'
    hoja.freeze_panes = 'A2'
    hoja.auto_filter.ref = hoja.dimensions
    for columna in hoja.columns:
        titulo = columna[0]
        titulo.font = Font(bold=True, color='FFFFFF')
        titulo.fill = PatternFill('solid', fgColor='166534')
        hoja.column_dimensions[get_column_letter(titulo.column)].width = min(40, max(10, *(len(str(c.value or '')) + 2 for c in columna[:300])))
    archivo = io.BytesIO()
    libro.save(archivo)
    archivo.seek(0)
    return send_file(archivo, as_attachment=True, download_name=MODULOS[slug][1] + '.xlsx',
                     mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')


# ── Usuarios ────────────────────────────────────────────────────────────────

ROLES_USUARIO = (('zeno', 'Zeno', '#7c3aed'), ('suport', 'Suport', '#2563eb'), ('admin', 'Admin', '#0891b2'),
                 ('supervisor', 'Supervisor', '#16a34a'), ('gestor', 'Gestor', '#f08a1c'), ('contrata', 'Contrata', '#a14a08'),
                 ('demo', 'Demo', '#94a3b8'))


def _solo_admin():
    if _rol() not in ('zeno', 'suport'):
        abort(403)


@bp.get('/vista/usuarios/')
@login_required
def usuarios():
    _solo_admin()
    vigentes = ('FLM - ENTEL', 'FLM - INTEGRATEL', 'FLM - CLARO', 'FLM - PEXT', 'SITE',
                'Dataper', 'Caja Chica', 'Cotizaciones', 'Proveedor', 'Compras', 'Operaciones',
                'Documentacion', 'Liquidaciones', 'Material', 'Abastecimiento')
    proyectos = Proyecto.query.filter(Proyecto.nombre.in_(vigentes)).order_by(Proyecto.id).all()
    return render_template('vista_nueva.html', slug='usuarios', titulo='Usuarios', icono='fa-user', proyecto_id=0,
                           pestanas=ROLES_USUARIO, campo_clave='Usuario', unidad='', suma='', puede_editar=True,
                           puede_clave=False, proyectos=[{'id': p.id, 'nombre': 'Site' if p.nombre == 'SITE' else p.nombre} for p in proyectos],
                           proyectos_list=get_menu_proyectos(session.get('user_id'), session.get('rol')))


@bp.get('/api/vista/usuarios/lista')
@login_required
def usuarios_lista():
    _solo_admin()
    from services.usuarios import usuarios_activos
    accesos = {}
    for a in AccesoProyecto.query.all():
        accesos.setdefault(a.usuario_id, []).append(a.proyecto_id)
    from services.caja_chica import depositantes
    marcados = depositantes()
    from services.perfil_personal import datos_perfil
    return jsonify(usuarios=[{'id': u.id, 'nombre': u.nombre or '', 'username': u.username, 'rol': u.rol or '',
                              **datos_perfil(u),
                              'proyectos': accesos.get(u.id, []), 'depositante': u.id in marcados}
                             for u in usuarios_activos().all()])


@bp.post('/api/vista/usuarios/depositante')
@login_required
def usuarios_depositante():
    """Marca al usuario como depositante de Caja Chica en el celular."""
    _solo_admin()
    from models import Usuario
    from services.caja_chica import marcar_depositante
    datos = request.get_json(silent=True) or {}
    uid = datos.get('id')
    from db import db
    if type(uid) is not int or not db.session.get(Usuario, uid):
        return jsonify(error='Usuario no válido.'), 400
    marcar_depositante(uid, datos.get('activo') is True)
    return jsonify(success=True)
