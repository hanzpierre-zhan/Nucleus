"""Caja Chica: portal del técnico (/mobile/caja-chica) y gestión (/caja-chica)."""
import io
import json
import mimetypes
import re
from collections import defaultdict
from decimal import Decimal

try:
    from botocore.exceptions import BotoCoreError, ClientError
except ImportError:
    class _BotocoreNoDisponible(Exception):
        pass

    BotoCoreError = ClientError = _BotocoreNoDisponible
from flask import (Blueprint, Response, abort, current_app, g, jsonify, redirect, render_template,
                   request, send_file, session, url_for)
from sqlalchemy.orm import selectinload

from db import db
from functools import wraps

from models import AppConfig, CajaChicaItem, CajaChicaSolicitud, NucleusData, Proyecto, Usuario
from services import audit_user, get_menu_proyectos, login_required
from services import caja_chica as cc
from services import caja_chica_reglas as reglas
from services.formularios_prueba import importe
from services.recursos_flm import familia
from services.alcance_proyectos import _valor
from services.rendicion_presupuesto_cotizacion import cantidad_items, proyecto as proyecto_cotizacion, suma_valores_unitarios
from blueprints.formularios_prueba import (BANCOS, CATALOGO_GASTOS, PROYECTOS, comprobar_csrf,
                                           csrf, responsables_por_proyecto, tecnico)

bp = Blueprint('caja_chica', __name__)
ROLES_TODO = ('zeno', 'suport', 'admin')
ROLES_ELIMINAR = ('zeno', 'admin')
# Conceptos de gasto: todos los ven; solo zeno y suport los editan.
ROLES_EDITAR_CATALOGO = ('zeno', 'suport')
CLAVE_CATALOGO = 'catalogo_gastos'
CLAVE_COLUMNAS = 'orden_columnas'  # orden de columnas de la tabla, igual para todos
# Los asignados de Caja Chica (depositantes) también piden, con sus propios proyectos y aprobados por ellos mismos.
PROYECTOS_ASIGNADO = ('CAJA CHICA', 'COMPRAS')
TODOS_PROYECTOS = PROYECTOS + PROYECTOS_ASIGNADO


def _config_catalogo():
    modulo = Proyecto.query.filter_by(nombre=cc.MODULO).first()
    return modulo, AppConfig.query.filter_by(proyecto_id=modulo.id, clave=CLAVE_CATALOGO).first() if modulo else None


def _config_columnas():
    modulo = Proyecto.query.filter_by(nombre=cc.MODULO).first()
    return modulo, AppConfig.query.filter_by(proyecto_id=modulo.id, clave=CLAVE_COLUMNAS).first() if modulo else None


def _orden_columnas():
    try:
        config = _config_columnas()[1]
        orden = json.loads(config.valor) if config else []
    except (ValueError, TypeError):
        orden = []
    return [str(c) for c in orden if isinstance(c, str)] if isinstance(orden, list) else []


def _catalogo(config):
    if config:
        catalogo = cc.catalogo_por_proyecto(json.loads(config.valor), TODOS_PROYECTOS)
    else:
        catalogo = [
            {'nombre': nombre, 'descripcion': descripcion,
             'correo': dict.fromkeys(TODOS_PROYECTOS, False), 'cotizacion': dict.fromkeys(TODOS_PROYECTOS, False),
             'proyectos': {p: regla.get(p, '') if isinstance(regla, dict) else regla for p in PROYECTOS}}
            for _, _, nombre, regla, descripcion in CATALOGO_GASTOS
        ]
    # Caja Chica y Compras aún sin configurar: todos los conceptos disponibles como Gasto Cobra.
    for fila in catalogo:
        reglas_fila = fila.setdefault('proyectos', {})
        for p in PROYECTOS_ASIGNADO:
            reglas_fila.setdefault(p, 'Gasto Cobra')
    return catalogo


ROLES_SOLICITAR = ('zeno', 'suport')  # además de los depositantes, pueden agregar solicitudes


def _puede_solicitar(uid=None):
    """Depositante de Caja Chica, o usuario zeno / suport."""
    uid = session.get('user_id') if uid is None else uid
    if not uid:
        return False
    if uid in cc.depositantes():
        return True
    usuario = db.session.get(Usuario, uid)
    return bool(usuario) and str(usuario.rol or '').strip().lower() in ROLES_SOLICITAR


def _puede_oficina():
    """Roles habilitados para solicitar y rendir desde PC (todos menos contrata; demo es solo lectura)."""
    uid = session.get('user_id')
    if not uid:
        return False
    rol = str(session.get('rol') or '').strip().lower()
    if rol in ('demo', 'contrata', 'eliminado'):
        return False
    if uid in cc.depositantes() or rol in ('zeno', 'suport', 'admin'):
        return True
    return any(p.nombre == cc.MODULO for p in get_menu_proyectos(uid, rol))


def _datos_oficina():
    uid = session.get('user_id')
    usuario = db.session.get(Usuario, uid)
    nombre = ' '.join(str((usuario.nombre if usuario else '') or (usuario.username if usuario else '') or 'Oficina').upper().split())
    documento = f'USR-{uid}'
    return {'id': -int(uid), 'documento': documento, 'nombre': nombre,
            'proyecto': 'CAJA CHICA', 'supervisor': '', 'asignado': True}


def _listar_tecnicos_dataper(q=''):
    """Técnicos activos de Dataper para que el gestor pueda pedir a nombre de ellos."""
    from services.formularios_prueba import documento as normalizar_documento, valor
    from services.personal import nombre_completo
    dataper = Proyecto.query.filter_by(nombre='Dataper').first()
    if not dataper:
        return []
    q = str(q or '').strip().casefold()
    vistos, resultado = set(), []
    filas = (NucleusData.query.filter_by(proyecto_id=dataper.id)
             .with_entities(NucleusData.data_json).all())
    for (crudo,) in filas:
        try:
            datos = json.loads(crudo or '{}')
        except ValueError:
            continue
        if not isinstance(datos, dict):
            continue
        estado = str(valor(datos, 'ESTADO')).strip().upper()
        if estado and estado != 'ACTIVO':
            continue
        doc = normalizar_documento(valor(datos, 'DOCUMENTO'))
        nombre = ' '.join((nombre_completo(datos) or str(valor(datos, 'TECNICO'))).split()).upper()
        if not doc or not nombre:
            continue
        if q and q not in doc.casefold() and q not in nombre.casefold():
            continue
        clave = (doc, nombre)
        if clave in vistos:
            continue
        vistos.add(clave)
        resultado.append({'documento': doc, 'nombre': nombre,
                          'proyecto': familia(str(valor(datos, 'PROYECTO'))),
                          'supervisor': str(valor(datos, 'SUPERVISOR')).strip()})
    resultado.sort(key=lambda p: (p['nombre'], p['documento']))
    return resultado[:25]


def _usuarios_cc():
    """Usuarios de Nucleus con acceso al módulo Caja Chica, distintos al usuario actual."""
    uid = session.get('user_id')
    resultado = []
    for usuario in Usuario.query.order_by(Usuario.nombre, Usuario.username).all():
        if usuario.id == uid:
            continue
        if not any(p.nombre == cc.MODULO for p in get_menu_proyectos(usuario.id, usuario.rol)):
            continue
        resultado.append({'id': usuario.id, 'username': usuario.username,
                          'nombre': ' '.join(str(usuario.nombre or usuario.username).split()),
                          'rol': usuario.rol})
    return resultado


def _asignado():
    """Asignado de Caja Chica que entró a pedir desde Nucleus (no usa DNI: se identifica con su usuario)."""
    uid = session.get('cc_asignado')
    if not uid or session.get('user_id') != uid or not _puede_solicitar(uid):
        return None
    usuario = db.session.get(Usuario, uid)
    if not usuario:
        return None
    nombre = ' '.join(str(usuario.nombre or usuario.username).upper().split())
    return {'id': -uid, 'documento': f'USR-{uid}', 'nombre': nombre, 'proyecto': 'CAJA CHICA', 'supervisor': '', 'asignado': True}


def tecnico_cc(fn):
    """Portal de Caja Chica: el técnico (DNI) o el asignado de Caja Chica (usuario de Nucleus)."""
    @wraps(fn)
    def wrapped(*args, **kwargs):
        asignado = _asignado()
        if asignado:
            g.tecnico = asignado
            return fn(*args, **kwargs)
        return tecnico(fn)(*args, **kwargs)
    return wrapped


def _proyectos_de(persona):
    return PROYECTOS_ASIGNADO if persona.get('asignado') else PROYECTOS


def _error(exc):
    return jsonify(error=str(exc)), 400


# ── Portal del técnico ─────────────────────────────────────────────────────

@bp.get('/mobile/caja-chica/inicio')
def inicio_tecnico():
    if _asignado():
        return redirect(url_for('caja_chica.portal'))
    if not session.get('form_documento') or session.get('form_debe_cambiar'):
        return redirect(url_for('form_pruebas.inicio'))
    return render_template('caja_chica_inicio_tecnico.html', prueba=False)


@bp.get('/mobile/caja-chica')
def portal():
    if _asignado():
        return render_template('caja_chica_tecnico.html', csrf=csrf(), bancos=BANCOS, proyectos=PROYECTOS_ASIGNADO, asignado=True)
    if not session.get('form_documento') or session.get('form_debe_cambiar'):
        return redirect(url_for('form_pruebas.inicio'))
    return render_template('caja_chica_tecnico.html', csrf=csrf(), bancos=BANCOS, proyectos=PROYECTOS)


@bp.get('/caja-chica/solicitar')
@login_required
def solicitar_asignado():
    """Botón + de la web (y del móvil): el asignado de Caja Chica (o zeno / suport) abre el formulario del técnico."""
    if not _puede_solicitar():
        abort(403)
    session['cc_asignado'] = session['user_id']
    if request.args.get('ver') == 'mis':
        return redirect(url_for('caja_chica.portal'))
    return redirect(url_for('caja_chica.portal', solicitar=1))


@bp.get('/mobile/caja-chica/datos')
@tecnico_cc
def portal_datos():
    from blueprints.asistencia_movil import asistencia_pendiente
    if g.tecnico.get('asignado'):
        solicitudes = (CajaChicaSolicitud.query.filter_by(documento=g.tecnico['documento'])
                       .filter(CajaChicaSolicitud.estado.notin_((*cc.ESTADOS_FINALES, 'ELIMINADO')))
                       .options(selectinload(CajaChicaSolicitud.items)).order_by(CajaChicaSolicitud.id.desc()).all())
        return jsonify(personal=g.tecnico, proyecto=PROYECTOS_ASIGNADO[0], proyectos=list(PROYECTOS_ASIGNADO), asignado=True,
                       catalogo=_catalogo(_config_catalogo()[1]), asistencia_pendiente=False, responsables={},
                       cuenta_devolucion=cc.CUENTA_DEVOLUCION, restricciones={}, solicitudes=[cc.a_dict(s) for s in solicitudes])
    solicitudes = (CajaChicaSolicitud.query.filter_by(documento=g.tecnico['documento'])
                   .filter(CajaChicaSolicitud.estado.notin_((*cc.ESTADOS_FINALES, 'ELIMINADO')))
                   .options(selectinload(CajaChicaSolicitud.items))
                   .order_by(CajaChicaSolicitud.id.desc()).all())
    return jsonify(personal=g.tecnico, proyecto=familia(g.tecnico['proyecto']), catalogo=_catalogo(_config_catalogo()[1]),
                   asistencia_pendiente=asistencia_pendiente(g.tecnico['documento']),
                   responsables=responsables_por_proyecto(), cuenta_devolucion=cc.CUENTA_DEVOLUCION,
                   restricciones=reglas.estado(g.tecnico['documento'], familia(g.tecnico['proyecto'])),
                   solicitudes=[cc.a_dict(s) for s in solicitudes])


@bp.post('/mobile/caja-chica/solicitar')
@tecnico_cc
def portal_solicitar():
    comprobar_csrf()
    try:
        datos, formulario = _datos_portal()
        if g.tecnico.get('asignado'):
            # El asignado de Caja Chica se aprueba a sí mismo: pasa directo a Por depositar.
            sol = cc.crear(g.tecnico, datos, _catalogo(_config_catalogo()[1]), PROYECTOS_ASIGNADO, BANCOS, importe, formulario)
            cc.autoaprobar(sol, g.tecnico['nombre'])
        else:
            sol = cc.crear(g.tecnico, datos, _catalogo(_config_catalogo()[1]), PROYECTOS, BANCOS, importe, formulario,
                           revisar=lambda conceptos: reglas.exigir_para_solicitar(g.tecnico['documento'], datos['proyecto'], conceptos))
    except ValueError as exc:
        db.session.rollback()
        return _error(exc)
    return jsonify(success=True, solicitud=cc.a_dict(sol))


@bp.post('/mobile/caja-chica/<int:sid>/reenviar')
@tecnico_cc
def portal_reenviar(sid):
    comprobar_csrf()
    sol = _propia(sid)
    try:
        datos, formulario = _datos_portal()
        cc.reenviar(sol, g.tecnico, datos, _catalogo(_config_catalogo()[1]), _proyectos_de(g.tecnico), BANCOS, importe, formulario)
        if g.tecnico.get('asignado'):
            cc.autoaprobar(sol, g.tecnico['nombre'])
    except ValueError as exc:
        db.session.rollback()
        return _error(exc)
    return jsonify(success=True, solicitud=cc.a_dict(sol))


def _datos_portal():
    datos = request.get_json(silent=True)
    if not isinstance(datos, dict):
        raise ValueError('Los datos de la solicitud no son válidos.')
    cuenta = str(datos.get('cuenta') or '').strip()
    if not re.fullmatch(r'[0-9]{13,14}|[0-9]{20}', cuenta):
        raise ValueError('Ingresa el número de cuenta (13 o 14 dígitos) o el CCI (20 dígitos).')
    datos['cuenta'] = cuenta
    if g.tecnico.get('asignado'):
        # El asignado elige Caja Chica o Compras y se aprueba a sí mismo.
        if datos.get('proyecto') not in PROYECTOS_ASIGNADO:
            raise ValueError('Selecciona Caja Chica o Compras.')
        datos['responsable_validacion'] = ''
        formulario = cc.datos_formulario(datos, '', {})
        formulario.update(responsable_validacion=g.tecnico['nombre'], responsable_validacion_id=str(-g.tecnico['id']),
                          site=cc.NO_APLICA, wo=cc.NO_APLICA)
        return datos, formulario
    # El proyecto no lo elige el técnico: es el que tiene en Dataper.
    proyecto = familia(g.tecnico.get('proyecto', ''))
    if proyecto not in PROYECTOS:
        raise ValueError('Tu proyecto en Dataper no es válido. Pide a tu gestor que lo corrija.')
    datos['proyecto'] = proyecto
    responsables = responsables_por_proyecto().get(proyecto, {}) if datos.get('responsable_validacion') else {}
    return datos, cc.datos_formulario(datos, g.tecnico.get('supervisor', ''), responsables)


def _propia(sid, bloquear=False):
    if bloquear:
        # Serializa el uso del saldo tanto en SQLite como en PostgreSQL.
        CajaChicaSolicitud.query.filter_by(id=sid, documento=g.tecnico['documento']).update(
            {CajaChicaSolicitud.estado: CajaChicaSolicitud.estado}, synchronize_session=False)
    sol = db.session.get(CajaChicaSolicitud, sid)
    if not sol or sol.estado == 'ELIMINADO' or sol.documento != g.tecnico['documento']:
        abort(404)
    return sol


def _procesar_rendicion(sol, item, documento, sid):
    try:
        forma, archivos = request.form, request.files
        validos = lambda lista: [a for a in lista if a and a.filename]
        if 'comp_ruc' in forma:
            campos = [forma.getlist(c) for c in ('comp_ruc', 'comp_numero', 'comp_monto', 'comp_razon')]
            if len({len(c) for c in campos[:3]}) != 1 or not len(campos[0]):
                raise ValueError('Los datos de los comprobantes no son válidos.')
            crudos = [{'ruc': r, 'comprobante': n, 'monto': m, 'razon_social': (campos[3][i] if i < len(campos[3]) else '')}
                      for i, (r, n, m) in enumerate(zip(*campos[:3]))]
            fotos_comp = [validos(archivos.getlist('comp_foto_%d' % i)) for i in range(len(crudos))]
        else:
            # Formulario anterior (un comprobante con todas sus fotos).
            crudos = [{'ruc': forma.get('ruc'), 'comprobante': forma.get('comprobante'),
                       'monto': forma.get('monto_gastado'), 'razon_social': forma.get('razon_social')}]
            fotos_comp = [validos(archivos.getlist('fotos'))]
        evidencias = validos(archivos.getlist('evidencia'))
        comprobantes = cc.preparar_rendicion(sol, item, documento, crudos, importe)
        for n, fotos in enumerate(fotos_comp, 1):
            pre = 'Comprobante %d: ' % n if len(fotos_comp) > 1 else ''
            if not fotos:
                raise ValueError(pre + 'adjunta la foto de la boleta o factura.')
            if cc.MAX_FOTOS is not None and len(fotos) > cc.MAX_FOTOS:
                raise ValueError(pre + 'adjunta como máximo %d fotos.' % cc.MAX_FOTOS)
        if not evidencias:
            raise ValueError('Adjunta la foto de la evidencia del gasto.')
        try:
            for comprobante, fotos in zip(comprobantes, fotos_comp):
                comprobante['fotos'] = [cc.guardar_foto(sol, a) for a in fotos]
            fotos_evidencia = [cc.guardar_foto(sol, a) for a in evidencias]
        except (BotoCoreError, ClientError, OSError):
            current_app.logger.exception('Caja Chica: error al almacenar fotos de la solicitud %s', sid)
            db.session.rollback()
            return jsonify(error='El servidor no pudo guardar las fotos. La rendición no se registró.'), 503
        cc.rendir_item(sol, item, documento, comprobantes, fotos_evidencia)
    except ValueError as exc:
        db.session.rollback()
        return _error(exc)
    return None


@bp.post('/mobile/caja-chica/<int:sid>/item/<int:iid>/rendir')
@tecnico_cc
def portal_rendir(sid, iid):
    comprobar_csrf()
    sol = _propia(sid, bloquear=True)
    item = db.session.get(CajaChicaItem, iid)
    if not item or item.solicitud_id != sol.id:
        abort(404)
    fallo = _procesar_rendicion(sol, item, g.tecnico['documento'], sid)
    if fallo:
        return fallo
    return jsonify(success=True, solicitud=cc.a_dict(sol))


@bp.get('/api/caja-chica/oficina/tecnicos')
@login_required
def oficina_tecnicos():
    if not _puede_oficina():
        abort(403)
    return jsonify(tecnicos=_listar_tecnicos_dataper(request.args.get('q')))


@bp.get('/api/caja-chica/oficina/usuarios')
@login_required
def oficina_usuarios():
    if not _puede_oficina():
        abort(403)
    return jsonify(usuarios=_usuarios_cc())


@bp.post('/api/caja-chica/oficina/solicitar')
@login_required
def oficina_solicitar():
    comprobar_csrf()
    if not _puede_oficina():
        abort(403)
    datos = request.get_json(silent=True)
    if not isinstance(datos, dict):
        return _error(ValueError('Los datos de la solicitud no son válidos.'))
    actual = _datos_oficina()
    tecnico = actual
    supervisor = ''
    creado_por = None
    autoaprobar = True
    try:
        para = str(datos.get('para') or 'mi').strip().lower()
        if para == 'tecnico':
            from services.formularios_prueba import buscar_personal
            persona = buscar_personal(datos.get('persona_documento'))
            if not persona:
                raise ValueError('Selecciona un técnico activo de Dataper.')
            tecnico = {'id': persona['id'], 'documento': persona['documento'], 'nombre': persona['nombre'],
                       'proyecto': familia(persona.get('proyecto', '')), 'supervisor': persona.get('supervisor', ''),
                       'asignado': False}
            supervisor = persona.get('supervisor', '')
            creado_por = actual['nombre']
            autoaprobar = False
        elif para == 'usuario':
            try:
                destino_id = int(datos.get('usuario_id') or 0)
            except (TypeError, ValueError):
                destino_id = 0
            destino = db.session.get(Usuario, destino_id)
            if not destino or destino.id == session.get('user_id'):
                raise ValueError('Selecciona otro usuario de Nucleus.')
            if not any(p.nombre == cc.MODULO for p in get_menu_proyectos(destino.id, destino.rol)):
                raise ValueError('Ese usuario no tiene acceso a Caja Chica.')
            nombre = ' '.join(str(destino.nombre or destino.username).upper().split())
            tecnico = {'id': -int(destino.id), 'documento': f'USR-{destino.id}', 'nombre': nombre,
                       'proyecto': 'CAJA CHICA', 'supervisor': '', 'asignado': True}
            creado_por = actual['nombre']
            autoaprobar = True
        elif para not in ('mi', ''):
            raise ValueError('Selecciona para quién es la solicitud.')
        proyecto = str(datos.get('proyecto') or '').strip()
        if proyecto not in _proyectos_oficina():
            raise ValueError('Selecciona un proyecto asignado.')
        cuenta = re.sub(r'\s', '', str(datos.get('cuenta') or ''))
        if not re.fullmatch(r'[0-9]{13,14}|[0-9]{20}', cuenta):
            raise ValueError('Ingresa el número de cuenta (13 o 14 dígitos) o el CCI (20 dígitos).')
        datos['proyecto'] = proyecto
        datos['cuenta'] = cuenta
        datos.pop('supervisor', None)
        if proyecto in cc.PROYECTOS_SIN_SITE:
            datos.pop('site', None)
            datos.pop('wo', None)
            formulario = cc.datos_formulario(datos, '', {})
            formulario.update(responsable_validacion=tecnico['nombre'], responsable_validacion_id=tecnico['documento'],
                              site=cc.NO_APLICA, wo=cc.NO_APLICA)
        else:
            responsable_id = str(datos.get('responsable_validacion') or '').strip()
            responsables = responsables_por_proyecto().get(proyecto, {}) if responsable_id else {}
            formulario = cc.datos_formulario(datos, supervisor, responsables)
        sol = cc.crear(tecnico, datos, _catalogo(_config_catalogo()[1]), _proyectos_oficina(), BANCOS, importe,
                       formulario, creado_por=creado_por)
        if autoaprobar:
            cc.autoaprobar(sol, actual['nombre'] if para == 'usuario' else tecnico['nombre'])
    except ValueError as exc:
        db.session.rollback()
        return _error(exc)
    return jsonify(success=True, solicitud=_marcar_regularizable(cc.a_dict(sol, gestion=True), sol))


@bp.post('/api/caja-chica/<int:sid>/oficina/item/<int:iid>/rendir')
@login_required
def oficina_rendir(sid, iid):
    comprobar_csrf()
    sol = db.session.get(CajaChicaSolicitud, sid)
    if not sol or sol.estado == 'ELIMINADO':
        abort(404)
    propia = _puede_oficina() and sol.documento == _datos_oficina()['documento']
    if not propia:
        # El gestor (o quien administra Caja Chica) puede rendir por el técnico dentro de su alcance.
        rol = str(session.get('rol') or '').strip().lower()
        if rol in ('demo', 'contrata'):
            abort(403)
        if not _en_alcance(sol, _alcance()):
            abort(403)
    item = db.session.get(CajaChicaItem, iid)
    if not item or item.solicitud_id != sol.id:
        abort(404)
    fallo = _procesar_rendicion(sol, item, sol.documento, sid)
    if fallo:
        return fallo
    return jsonify(success=True, solicitud=_marcar_regularizable(cc.a_dict(sol, gestion=True), sol))


@bp.post('/mobile/caja-chica/<int:sid>/item/<int:iid>/devolver')
@tecnico_cc
def portal_devolver_item(sid, iid):
    """Ítem que el técnico no usó o no puede sustentar: su monto pasa a la devolución."""
    comprobar_csrf()
    sol = _propia(sid)
    item = db.session.get(CajaChicaItem, iid)
    if not item or item.solicitud_id != sol.id:
        abort(404)
    try:
        cc.devolver_item(sol, item, g.tecnico['documento'])
    except ValueError as exc:
        db.session.rollback()
        return _error(exc)
    return jsonify(success=True, solicitud=cc.a_dict(sol))


@bp.post('/mobile/caja-chica/<int:sid>/item/<int:iid>/deshacer')
@tecnico_cc
def portal_deshacer_devolucion(sid, iid):
    comprobar_csrf()
    sol = _propia(sid)
    item = db.session.get(CajaChicaItem, iid)
    if not item or item.solicitud_id != sol.id:
        abort(404)
    try:
        cc.deshacer_devolucion_item(sol, item, g.tecnico['documento'])
    except ValueError as exc:
        db.session.rollback()
        return _error(exc)
    return jsonify(success=True, solicitud=cc.a_dict(sol))


@bp.post('/mobile/caja-chica/<int:sid>/devolucion')
@tecnico_cc
def portal_devolucion(sid):
    comprobar_csrf()
    sol = _propia(sid, bloquear=True)
    try:
        archivo = request.files.get('foto')
        if not archivo or not archivo.filename:
            raise ValueError('Adjunta la foto del depósito de devolución.')
        cc.devolver(sol, g.tecnico['documento'], request.form.get('monto'), cc.guardar_foto(sol, archivo), importe)
    except ValueError as exc:
        db.session.rollback()
        return _error(exc)
    return jsonify(success=True, solicitud=cc.a_dict(sol))


@bp.get('/api/caja-chica/deposito/<int:sid>/<nombre>')
@login_required
def foto_deposito_cotizacion(sid, nombre):
    """Muestra el voucher de depósito de una solicitud vinculada a Cotizaciones u Operaciones."""
    from services.utilidades import puede_cotizaciones
    sol = db.session.get(CajaChicaSolicitud, sid)
    if not sol or sol.estado == 'ELIMINADO' or sol.deposito_foto != nombre:
        abort(404)
    menu = get_menu_proyectos(session.get('user_id'), session.get('rol'))
    permitido = (puede_cotizaciones(session.get('user_id'), session.get('rol'), session.get('current_proyecto_nombre'))
                 or any(p.nombre == cc.MODULO for p in menu))
    if not permitido:
        abort(403)
    try:
        contenido = cc.leer_foto(sol, nombre)
    except Exception:
        current_app.logger.exception('Caja Chica: no se pudo leer la foto %s de la solicitud %s', nombre, sid)
        abort(404)
    respuesta = Response(contenido, mimetype=mimetypes.guess_type(nombre)[0] or 'image/jpeg')
    respuesta.headers['Cache-Control'] = 'private, max-age=3600'
    return respuesta


@bp.get('/mobile/caja-chica/foto/<int:sid>/<nombre>')
def foto(sid, nombre):
    """El técnico ve sus fotos; la gestión, las de su alcance."""
    sol = db.session.get(CajaChicaSolicitud, sid)
    if not sol or sol.estado == 'ELIMINADO':
        abort(404)
    if nombre not in cc.fotos_de(sol) and not (nombre.startswith('ren~') and session.get('user_id')
                                               and any(f.get('nombre') == nombre for f in cc.fotos_rendicion(sol))):
        abort(404)
    if session.get('form_documento'):
        if session['form_documento'] != sol.documento:
            abort(404)
    elif not session.get('user_id') or not _en_alcance(sol, _alcance()):
        abort(404)
    if nombre.startswith('ren~'):
        # Solicitudes migradas desde Rendición: la foto sigue guardada donde la dejó Rendición.
        from blueprints.rendicion import _servir_foto_rendicion
        _, pid, clave, archivo = (nombre.split('~', 3) + ['', '', ''])[:4]
        if not pid.isdigit() or not clave or not archivo:
            abort(404)
        return _servir_foto_rendicion(int(pid), clave, archivo)
    try:
        contenido = cc.leer_foto(sol, nombre)
    except Exception:
        # Queda en el registro del servidor por qué no se pudo leer (p. ej. B2 sin acceso o archivo inexistente).
        current_app.logger.exception('Caja Chica: no se pudo leer la foto %s de la solicitud %s', nombre, sid)
        abort(404)
    respuesta = Response(contenido, mimetype=mimetypes.guess_type(nombre)[0] or 'image/jpeg')
    respuesta.headers['Cache-Control'] = 'private, max-age=3600'
    return respuesta


# ── Gestión en Nucleus ─────────────────────────────────────────────────────

def _alcance():
    """None = todos los proyectos; si no, las familias FLM asignadas al usuario."""
    rol = str(session.get('rol') or '').strip().lower()
    menu = get_menu_proyectos(session.get('user_id'), rol)
    if not any(p.nombre == cc.MODULO for p in menu):
        abort(403)
    if rol in ROLES_TODO:
        return None
    alcance = {familia(p.nombre) for p in menu} - {''}
    if session.get('user_id') in cc.depositantes():
        alcance |= set(PROYECTOS_ASIGNADO)  # el asignado ve lo que pide para Caja Chica y Compras
    return alcance


def _en_alcance(sol, alcance):
    return alcance is None or sol.proyecto in alcance


@bp.get('/api/caja-chica/cotizaciones')
@login_required
def gestion_cotizaciones():
    alcance = _alcance()
    acumulados = defaultdict(Decimal)
    solicitud_id = request.args.get('solicitud', type=int)
    if solicitud_id is not None:
        solicitud = db.session.get(CajaChicaSolicitud, solicitud_id)
        if not solicitud or solicitud.estado == 'ELIMINADO' or not _en_alcance(solicitud, alcance):
            abort(404)
        activas = CajaChicaSolicitud.query.filter(
            CajaChicaSolicitud.id != solicitud_id,
            CajaChicaSolicitud.estado.notin_(('ANULADO', 'ELIMINADO', 'RECHAZADO')),
        )
        if alcance is not None:
            activas = activas.filter(CajaChicaSolicitud.proyecto.in_(alcance))
        for total, historial in activas.with_entities(CajaChicaSolicitud.total, CajaChicaSolicitud.historial):
            revision = cc.revision_guardada(json.loads(historial or '[]'))
            codigo = str(revision.get('cotizacion') or '').strip().upper()
            if codigo:
                acumulados[codigo] += total
    modulo = Proyecto.query.filter_by(nombre='Cotizaciones').first()
    if not modulo:
        return jsonify(cotizaciones=[])
    raw = NucleusData.data_json
    filas = NucleusData.query.filter_by(proyecto_id=modulo.id).with_entities(
        NucleusData.key_value, _valor(raw, 'N° COTIZACION'), _valor(raw, 'ESTADO COTIZACION'),
        _valor(raw, 'ITEMS_JSON'), _valor(raw, 'CLIENTE'), _valor(raw, 'Nombre del proyecto'), _valor(raw, 'PROYECTO'),
        _valor(raw, 'SUB TOTAL + FEE'), _valor(raw, 'ADJUNTO CORREO CLIENTE'),
    ).order_by(NucleusData.id.desc())
    cotizaciones = []
    for clave, numero, estado, items, cliente, nombre, proyecto, subtotal, correo in filas:
        familia_cot = proyecto_cotizacion({'CLIENTE': cliente, 'Nombre del proyecto': nombre, 'PROYECTO': proyecto})
        if alcance is not None and familia_cot not in alcance:
            continue
        codigo = str(numero or clave or '').strip()
        if codigo:
            cotizaciones.append({'numero': codigo, 'estado': str(estado or '').strip(), 'proyecto': familia_cot,
                                 'monto': suma_valores_unitarios(items), 'items': cantidad_items(items),
                                 'otras_solicitudes': str(acumulados[codigo.upper()]),
                                 # Solo se acepta si el cliente ya la aprobó y tiene su correo adjunto.
                                 'aprobada': str(estado or '').strip().lower() in ('aprobado', 'sustentar', 'atendido', 'validado'),
                                 'correo': bool(str(correo or '').strip())})
    return jsonify(cotizaciones=cotizaciones)


@bp.get('/api/caja-chica/cotizacion-cliente')
@login_required
def gestion_cotizacion_cliente():
    """Correo de aprobación del cliente de una cotización (lo ve la revisión en los conceptos refacturables)."""
    _alcance()
    datos = cc.cotizacion_cliente(request.args.get('numero'))
    return jsonify(cotizacion=datos)


def _proyectos_oficina():
    """Proyectos asignados en el menú del usuario, más Caja Chica y Compras para solicitudes de oficina."""
    rol = str(session.get('rol') or '').strip().lower()
    menu = get_menu_proyectos(session.get('user_id'), rol)
    familias = {familia(p.nombre) for p in menu} - {''}
    if rol == 'zeno':
        familias = set(PROYECTOS)
    return [p for p in PROYECTOS if p in familias] + list(PROYECTOS_ASIGNADO)


@bp.get('/caja-chica/')
@login_required
def gestion():
    alcance = _alcance()
    if (request.args.get('vista') or '').strip().lower() == 'dash':
        from services import dash_modulos
        return render_template('modulo_dashboard.html',
                               datos=dash_modulos.datos_modulo('caja_chica', proyectos=alcance),
                               modo_actual='dash',
                               gestion_url=url_for('caja_chica.gestion'),
                               dash_url=url_for('caja_chica.gestion', vista='dash'),
                               proyectos_list=get_menu_proyectos(session.get('user_id'), session.get('rol')))
    es_asignado = _puede_solicitar()  # muestra el botón + para agregar solicitudes
    es_oficina = _puede_oficina()
    datos_oficina = _datos_oficina() if es_oficina else None
    return render_template('caja_chica.html',
                           csrf=csrf(), es_asignado=es_asignado, es_oficina=es_oficina,
                           proyectos_oficina=_proyectos_oficina() if es_oficina else [],
                           responsables_oficina=responsables_por_proyecto(),
                           oficina_nombre=(datos_oficina['nombre'] if datos_oficina else ''),
                           catalogo=_catalogo(_config_catalogo()[1]), bancos=BANCOS,
                           proyectos=TODOS_PROYECTOS if alcance is None or es_asignado else PROYECTOS,
                           puede_gestionar=str(session.get('rol') or '').lower() not in ('demo', 'contrata'),
                           puede_eliminar=str(session.get('rol') or '').lower() in ROLES_ELIMINAR,
                           administra_catalogo=session.get('rol', '').lower() in ROLES_EDITAR_CATALOGO,
                           ve_catalogo=str(session.get('rol') or '').lower() not in ('demo', 'contrata'),
                           orden_columnas=_orden_columnas(),
                           proyectos_list=get_menu_proyectos(session.get('user_id'), session.get('rol')))


@bp.post('/api/caja-chica/columnas')
@login_required
def gestion_columnas():
    """Guarda el orden de columnas de la tabla; lo ven todos los usuarios."""
    if str(session.get('rol') or '').strip().lower() not in ROLES_TODO:
        abort(403)
    comprobar_csrf()
    columnas = (request.get_json(silent=True) or {}).get('columnas')
    if not isinstance(columnas, list) or not all(isinstance(c, str) and re.fullmatch(r'[a-z_]{1,40}', c) for c in columnas):
        return _error(ValueError('Orden de columnas no válido.'))
    modulo, config = _config_columnas()
    if not modulo:
        return _error(ValueError('No existe el módulo de Caja Chica.'))
    if not config:
        config = AppConfig(proyecto_id=modulo.id, clave=CLAVE_COLUMNAS)
        db.session.add(config)
    config.valor = json.dumps(list(dict.fromkeys(columnas)))
    db.session.commit()
    return jsonify(success=True)


@bp.get('/caja-chica/movil')
@login_required
def gestion_movil():
    """Versión de celular del depositante: lista Por depositar y depósito con captura (mismo flujo)."""
    _alcance()
    rol = str(session.get('rol') or '').lower()
    if rol in ('demo', 'contrata') or (session.get('user_id') not in cc.depositantes() and rol not in ROLES_TODO):
        abort(403)
    return render_template('caja_chica_movil.html', usuario=session.get('username') or '',
                           es_asignado=_puede_solicitar())


@bp.route('/caja-chica/catalogo', methods=['GET', 'POST'])
@login_required
def gestion_catalogo():
    _alcance()
    rol = str(session.get('rol') or '').strip().lower()
    if rol in ('demo', 'contrata'):
        abort(403)
    # Conceptos de gasto: también los edita el usuario de Caja Chica (depositante).
    puede_editar = rol in ROLES_EDITAR_CATALOGO or session.get('user_id') in cc.depositantes()
    modulo, config = _config_catalogo()
    if request.method == 'POST':
        if not puede_editar:
            abort(403)
        comprobar_csrf()
        try:
            catalogo = cc.normalizar_catalogo(request.get_json(silent=True), TODOS_PROYECTOS)
        except ValueError as exc:
            return _error(exc)
        if not config:
            config = AppConfig(proyecto_id=modulo.id, clave=CLAVE_CATALOGO)
            db.session.add(config)
        config.valor = json.dumps(catalogo, ensure_ascii=False)
        db.session.commit()
        return jsonify(success=True)
    return render_template('caja_chica_catalogo.html', catalogo=_catalogo(config), csrf=csrf(), puede_editar=puede_editar,
                           proyectos=('ENTEL', 'CLARO', 'PEXT', 'INTEGRATEL', *PROYECTOS_ASIGNADO),
                           proyectos_list=get_menu_proyectos(session.get('user_id'), session.get('rol')))


@bp.get('/api/caja-chica/resumen')
@login_required
def gestion_resumen():
    """Contador del menú lateral: solicitudes que esperan validación (en el alcance del usuario)."""
    alcance = _alcance()
    consulta = CajaChicaSolicitud.query.filter_by(estado='PENDIENTE')
    if alcance is not None:
        consulta = consulta.filter(CajaChicaSolicitud.proyecto.in_(alcance or {''}))
    return jsonify(por_validar=consulta.count())


def _marcar_regularizable(datos, sol, modo=None):
    """Indica si la solicitud se puede regularizar (rango 01/11–15/12/2026)."""
    from services import regularizacion as reg
    if modo is None:
        modo = reg.activo('Caja Chica')
    fecha = cc.fecha_creacion_peru(sol)
    datos['regularizable'] = bool(modo and fecha and reg.INICIO <= fecha <= reg.FIN)
    return datos


@bp.get('/api/caja-chica/solicitudes')
@login_required
def gestion_lista():
    from services import regularizacion as reg
    alcance = _alcance()
    modo_regularizacion = reg.activo('Caja Chica')
    # Los ítems se precargan en una sola consulta: sin esto, cada solicitud pide los suyos y la lista no termina de cargar.
    consulta = (CajaChicaSolicitud.query.filter(CajaChicaSolicitud.estado != 'ELIMINADO')
                .options(selectinload(CajaChicaSolicitud.items)).order_by(CajaChicaSolicitud.id.desc()))
    if alcance is not None:
        consulta = consulta.filter(CajaChicaSolicitud.proyecto.in_(alcance or {''}))
    filas = consulta.limit(5000).all()
    dataper = cc.dataper_por_documento(s.documento for s in filas)
    tiempos_historicos = cc.tiempos_respuesta_historicos(filas)
    solicitudes = []
    for s in filas:
        datos = cc.a_dict(s, gestion=True)
        datos['tiempo_respuesta_historico'] = tiempos_historicos.get((s.codigo or '').upper(), '')
        info = dataper.get(re.sub(r'[\s.\-]', '', s.documento or '').upper(), {})
        datos['dataper'] = bool(info.get('registrado'))
        datos['supervisor'] = info.get('supervisor') or datos['formulario'].get('supervisor') or ''
        _marcar_regularizable(datos, s, modo_regularizacion)
        solicitudes.append(datos)
    return jsonify(solicitudes=solicitudes, regularizacion=modo_regularizacion)


def _transito_cotizaciones(alcance):
    """Cotizaciones en Caja Chica → Tránsito (depositadas, pendientes de derivar a Proveedor)."""
    from services import flujo_cotizacion as flujo
    from blueprints.cot_new import _filas
    _, filas = _filas()
    salida = []
    for fila in filas:
        if not fila.get('en_transito_caja'):
            continue
        if alcance is not None and fila.get('familia') not in alcance:
            continue
        salida.append(fila)
    return salida


@bp.get('/api/caja-chica/transito')
@login_required
def gestion_transito_lista():
    alcance = _alcance()
    return jsonify(transito=_transito_cotizaciones(alcance))


@bp.post('/api/caja-chica/transito/<path:key>/derivar')
@login_required
def gestion_transito_derivar(key):
    """Deriva una cotización de Caja Chica → Tránsito al módulo Proveedor."""
    from services import flujo_cotizacion as flujo
    from blueprints.cot_new import _guardar
    from models import NucleusData
    if str(session.get('rol') or '').lower() in ('demo', 'contrata'):
        return jsonify(error='Tu rol no permite derivar cotizaciones.'), 403
    alcance = _alcance()
    proyecto = Proyecto.query.filter_by(nombre='Cotizaciones').first()
    fila = (NucleusData.query.filter_by(proyecto_id=proyecto.id, key_value=str(key or '').strip())
            .with_for_update().first()) if proyecto else None
    if not fila:
        abort(404)
    datos = json.loads(fila.data_json or '{}')
    if not flujo.caja_chica_transito(datos):
        return jsonify(error='La cotización no está en Tránsito.'), 409
    from services.recursos_flm import familia
    if alcance is not None and familia(datos.get('CLIENTE') or datos.get('PROYECTO FLM') or '') not in alcance:
        abort(404)
    usuario = audit_user() or 'Desconocido'
    datos['_TRANSITO_A_PROVEEDOR'] = '1'
    datos['_PROVEEDOR_PARALELO'] = True
    _guardar(fila, datos, 'derivar_proveedor', usuario, 'Caja Chica Tránsito -> Proveedor')
    return jsonify(success=True, key=key)


@bp.post('/api/caja-chica/transito/exportar')
@login_required
def gestion_transito_exportar():
    alcance = _alcance()
    claves = request.get_json(silent=True)
    if not isinstance(claves, list) or not 1 <= len(claves) <= 5000:
        return jsonify(error='Selecciona casos válidos para exportar.'), 400
    filas = [f for f in _transito_cotizaciones(alcance) if f.get('key') in set(claves)]
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill
    libro = Workbook()
    hoja = libro.active
    hoja.title = 'Tránsito'
    cabecera = ['N.° cotización', 'Cliente', 'Site', 'N.° Ticket', 'Descripción', 'Supervisor',
                'Sub total + FEE', 'Monto Tránsito', 'Monto pagado', 'Provisión (20 %)', 'Fecha pago',
                'Estado', 'Falta WO / site']
    hoja.append(cabecera)
    for celda in hoja[1]:
        celda.font = Font(bold=True, color='FFFFFF')
        celda.fill = PatternFill('solid', fgColor='0891B2')
    for f in filas:
        hoja.append([f.get('N° COTIZACION') or f.get('key'), f.get('CLIENTE'), f.get('NOMBRE SITE'),
                     f.get('NUMERO WO'), f.get('MOTIVO') or f.get('OBJETIVO'), f.get('SUPERVISOR'),
                     float(f.get('monto') or 0), f.get('MONTO TRANSITO'), f.get('MONTO PAGADO'),
                     f.get('PROVISION'), f.get('FECHA PAGO'), f.get('ESTADO COTIZACION'),
                     'Sí' if 'pendientes' in (f.get('pestanas') or []) else 'No'])
    from openpyxl.utils import get_column_letter
    for n, _ in enumerate(cabecera, 1):
        hoja.column_dimensions[get_column_letter(n)].width = 18
    hoja.freeze_panes = 'A2'
    import io
    salida = io.BytesIO(); libro.save(salida); salida.seek(0)
    return send_file(salida, as_attachment=True, download_name='Caja-Chica-Transito.xlsx',
                     mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')


@bp.get('/api/caja-chica/<int:sid>/correo-validacion')
@login_required
def gestion_correo(sid):
    alcance = _alcance()
    sol = db.session.get(CajaChicaSolicitud, sid)
    if not sol or sol.estado == 'ELIMINADO' or not _en_alcance(sol, alcance):
        abort(404)
    nombre = cc.a_dict(sol, gestion=True)['revision'].get('archivo')
    if not nombre:
        abort(404)
    try:
        contenido = cc.leer_foto(sol, nombre)
    except Exception:
        # Queda en el registro del servidor por qué no se pudo leer (p. ej. B2 sin acceso o archivo inexistente).
        current_app.logger.exception('Caja Chica: no se pudo leer la foto %s de la solicitud %s', nombre, sid)
        abort(404)
    respuesta = send_file(io.BytesIO(contenido), as_attachment=True, max_age=0,
                          download_name='correo-validacion' + nombre[nombre.rfind('.'):],
                          mimetype='application/octet-stream')
    respuesta.headers['Cache-Control'] = 'private, no-store'
    return respuesta


@bp.get('/api/caja-chica/<int:sid>/fotos-origen')
@login_required
def gestion_fotos_origen(sid):
    """Solicitudes migradas desde Rendición: fotos que quedaron en el registro original."""
    alcance = _alcance()
    sol = db.session.get(CajaChicaSolicitud, sid)
    if not sol or sol.estado == 'ELIMINADO' or not _en_alcance(sol, alcance):
        abort(404)
    fotos = [{'etiqueta': f['etiqueta'],
              'url': f.get('url') or url_for('caja_chica.foto', sid=sid, nombre=f['nombre'])}
             for f in cc.fotos_rendicion(sol)]
    return jsonify(fotos=fotos)


@bp.post('/api/caja-chica/exportar')
@login_required
def gestion_exportar():
    alcance = _alcance()
    comprobar_csrf()
    ids = request.get_json(silent=True)
    if (not isinstance(ids, list) or not 1 <= len(ids) <= 5000
            or any(type(i) is not int or not 0 < i <= 2147483647 for i in ids)):
        return _error('Selecciona solicitudes válidas para exportar.')
    consulta = (CajaChicaSolicitud.query.filter(CajaChicaSolicitud.id.in_(ids), CajaChicaSolicitud.estado != 'ELIMINADO')
                .options(selectinload(CajaChicaSolicitud.items)))
    if alcance is not None:
        consulta = consulta.filter(CajaChicaSolicitud.proyecto.in_(alcance))
    filas = {s.id: s for s in consulta.all()}
    if set(ids) != filas.keys():
        abort(404)
    archivo = cc.exportar_excel((filas[i] for i in dict.fromkeys(ids)),
                                cc.dataper_por_documento(s.documento for s in filas.values()))
    return send_file(archivo, as_attachment=True, download_name='Caja-Chica.xlsx',
                     mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')


@bp.post('/api/caja-chica/<int:sid>/<accion>')
@login_required
def gestion_accion(sid, accion):
    rol = str(session.get('rol') or '').lower()
    if rol in ('demo', 'contrata') or (accion == 'eliminar' and rol not in ROLES_ELIMINAR):
        return jsonify(error='Tu rol no permite gestionar Caja Chica.'), 403
    if accion == 'tecnico' and rol not in ROLES_TODO:
        return jsonify(error='Solo un administrador corrige el DNI del técnico.'), 403
    if accion in ('eliminar', 'editar', 'documentos', 'cm_site', 'tecnico'):
        comprobar_csrf()
    alcance = _alcance()
    sol = db.session.get(CajaChicaSolicitud, sid)
    if not sol or sol.estado == 'ELIMINADO' or not _en_alcance(sol, alcance):
        abort(404)
    if cc.es_historico_entel(sol):
        return _error('El histórico importado es de solo lectura.')
    datos = request.form if request.files else (request.get_json(silent=True) or {})
    usuario = audit_user() or 'Desconocido'
    try:
        if accion == 'validar':
            cc.validar(sol, usuario, datos.get('tiempo'))
        elif accion == 'documentos':
            cc.guardar_documentos_revision(sol, usuario, request.form.get('cotizacion'), request.files.get('correo'),
                                           request.form.get('tiempo'))
        elif accion == 'editar':
            try:
                cambios = json.loads(request.form.get('datos', ''))
            except ValueError:
                raise ValueError('Los datos de la solicitud no son válidos.') from None
            if not isinstance(cambios, dict):
                raise ValueError('Los datos de la solicitud no son válidos.')
            if alcance is not None and cambios.get('proyecto') not in alcance:
                abort(403)
            cc.editar_revision(sol, usuario, cambios, request.files.get('correo'),
                               _catalogo(_config_catalogo()[1]), TODOS_PROYECTOS, BANCOS, importe)
        elif accion == 'eliminar':
            cc.eliminar([sol], usuario)
            return jsonify(success=True)
        elif accion == 'cm_site':
            cc.completar_datos(sol, usuario, datos.get('wo'), datos.get('site'))
        elif accion == 'rechazar':
            cc.rechazar(sol, usuario, datos.get('motivo'))
        elif accion == 'anular':
            cc.anular(sol, usuario, datos.get('motivo'))
        elif accion == 'depositar':
            archivo = request.files.get('foto')
            if not archivo or not archivo.filename:
                raise ValueError('Adjunta la foto del depósito.')
            if sol.estado != 'VALIDADO':
                raise ValueError('Solo se deposita una solicitud validada.')
            cc.depositar(sol, usuario, datos.get('monto'), cc.guardar_foto(sol, archivo), importe, datos.get('comentario'))
        elif accion == 'revisar_item':
            item = db.session.get(CajaChicaItem, int(datos.get('item') or 0))
            if not item or item.solicitud_id != sol.id:
                abort(404)
            cc.revisar_item(sol, item, usuario, datos.get('aprobar') is True, datos.get('motivo') or '')
        elif accion == 'corregir_monto':
            item = db.session.get(CajaChicaItem, int(datos.get('item') or 0))
            if not item or item.solicitud_id != sol.id:
                abort(404)
            cc.corregir_monto(sol, item, usuario, datos.get('montos'), importe, datos.get('motivo'))
        elif accion == 'tecnico':
            cc.corregir_tecnico(sol, usuario, datos.get('documento'))
        elif accion == 'archivar':
            cc.archivar(sol, usuario)
        elif accion == 'rechazar_sustentada':
            cc.rechazar_sustentada(sol, usuario, datos.get('motivo'))
        elif accion == 'devolucion':
            cc.confirmar_devolucion(sol, usuario, datos.get('aceptar') is True, datos.get('motivo') or '')
        else:
            abort(404)
    except ValueError as exc:
        db.session.rollback()
        return _error(exc)
    return jsonify(success=True, solicitud=_marcar_regularizable(cc.a_dict(sol, gestion=True), sol))


@bp.post('/api/caja-chica/eliminar')
@login_required
def gestion_eliminar():
    if str(session.get('rol') or '').lower() not in ROLES_ELIMINAR:
        abort(403)
    _alcance()
    comprobar_csrf()
    ids = request.get_json(silent=True)
    if (not isinstance(ids, list) or not 1 <= len(ids) <= 1000
            or any(type(i) is not int or not 0 < i <= 2147483647 for i in ids)):
        return _error('Selecciona solicitudes válidas para eliminar.')
    filas = (CajaChicaSolicitud.query.filter(CajaChicaSolicitud.id.in_(ids),
                                           CajaChicaSolicitud.estado != 'ELIMINADO',
                                           ~CajaChicaSolicitud.codigo.like('COB-H-%'))
             .order_by(CajaChicaSolicitud.id).with_for_update().all())
    if len(filas) != len(set(ids)):
        abort(404)
    cc.eliminar(filas, audit_user() or 'Desconocido')
    return jsonify(success=True)
