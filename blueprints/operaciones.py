"""Analytics › Seguimiento (antes "Operaciones"): cuadrillas y actividad de los técnicos de cada proyecto FLM."""
import json
import secrets

from flask import Blueprint, abort, jsonify, redirect, render_template, request, session, url_for

from db import db
from models import AccesoProyecto, AppConfig, NucleusData, Proyecto
from services import get_menu_proyectos, login_required
from services.operaciones import FUERA, cargar_mapeo, indicadores, plano
from services.utilidades import apply_data_restrictions, get_session_info

bp = Blueprint('operaciones', __name__)

PROYECTO = 'FLM - CLARO'
# clave en la URL → (proyecto, nombre corto, color)
PROYECTOS = {'claro': ('FLM - CLARO', 'Claro', '#dc2626'), 'entel': ('FLM - ENTEL', 'Entel', '#1d4ed8'),
             'integratel': ('FLM - INTEGRATEL', 'Integratel', '#16a34a'), 'pext': ('FLM - PEXT', 'PEXT', '#ea580c')}
CLAVE_MAPEO = 'operaciones_mapeo'


def _disponibles():
    """Claves de los proyectos FLM que el usuario puede ver."""
    user_id, user_rol, _ = get_session_info()
    if user_rol in ('contrata', 'gestor'):
        return []
    nombres = {p.nombre.strip().upper() for p in get_menu_proyectos(user_id, user_rol)}
    return [clave for clave, (nombre, _, _) in PROYECTOS.items() if nombre in nombres]


def _proyecto_y_restricciones(clave='claro'):
    """Proyecto FLM elegido si el usuario tiene acceso; si no, None."""
    user_id, user_rol, _ = get_session_info()
    if user_rol in ('contrata', 'gestor') or clave not in PROYECTOS:
        return None, None
    nombre = PROYECTOS[clave][0]
    proyectos = get_menu_proyectos(user_id, user_rol)
    proy = next((p for p in proyectos if p.nombre.strip().upper() == nombre), None)
    if proy is None:
        return None, None
    restricciones = {}
    if user_rol != 'zeno':
        acceso = AccesoProyecto.query.filter_by(usuario_id=user_id, proyecto_id=proy.id).first()
        if not acceso:
            return None, None
        try:
            restricciones = json.loads(acceso.restricciones or '{}')
        except (ValueError, TypeError):
            return None, None
    return proy, restricciones


def _filas(proyecto_id, restricciones=None):
    for fila in NucleusData.query.with_entities(NucleusData.key_value, NucleusData.data_json).filter_by(proyecto_id=proyecto_id).yield_per(500):
        try:
            datos = json.loads(fila.data_json)
        except (ValueError, TypeError):
            continue
        if isinstance(datos, dict):
            datos['_key'] = fila.key_value
            if restricciones is None or apply_data_restrictions([datos], restricciones):
                yield datos


def _config(proyecto_id):
    return AppConfig.query.filter_by(proyecto_id=proyecto_id, clave=CLAVE_MAPEO).first()


def _csrf():
    if not session.get('operaciones_csrf'):
        session['operaciones_csrf'] = secrets.token_urlsafe(32)
    return session['operaciones_csrf']


@bp.route('/analytics/operaciones')
@login_required
def antes():
    return redirect(url_for('operaciones.tablero'))


@bp.route('/seguimiento')
@login_required
def tablero():
    disponibles = _disponibles()
    clave = request.args.get('p', '').lower()
    if clave not in disponibles:
        clave = 'claro' if 'claro' in disponibles else (disponibles[0] if disponibles else '')
    proy, restricciones = _proyecto_y_restricciones(clave)
    if proy is None:
        return redirect(url_for('pages.analytics'))
    return renderizar_tablero(proy, restricciones, clave, disponibles)


def renderizar_tablero(proy, restricciones, clave, disponibles=(), vista_operativa=''):
    nombre_proyecto = PROYECTOS[clave][0]
    dataper = Proyecto.query.filter_by(nombre='Dataper').first()
    cfg = _config(proy.id)
    mapeo = cargar_mapeo(cfg.valor if cfg else '')
    from models import AsistenciaCuadrilla
    from services.operaciones import ahora_peru
    cuadrillas = [{'documento': c.documento, 'junior_documento': c.junior_documento, 'junior_nombre': c.junior_nombre}
                  for c in AsistenciaCuadrilla.query.filter_by(fecha=ahora_peru().date(), proyecto=nombre_proyecto).all()]
    from services.flm_excel import filas_si_activo
    filas_excel = filas_si_activo(nombre_proyecto)
    if filas_excel is not None:
        tickets = (d for d in filas_excel
                   if restricciones is None or apply_data_restrictions([d], restricciones))
    else:
        tickets = _filas(proy.id, restricciones)
    datos = indicadores(tickets, _filas(dataper.id) if dataper else (), nombre_proyecto, mapeo, cuadrillas=cuadrillas)
    datos['clave'] = clave
    nombres = {p['documento']: p['nombre'] for p in datos['personas']}
    datos['mapeados'] = sorted(({'nombre': k, 'documento': v, 'persona': nombres.get(v, '')}
                                for k, v in mapeo.items() if v != FUERA), key=lambda m: m['nombre'])
    datos['ocultos'] = sorted(k for k, v in mapeo.items() if v == FUERA)
    from services.dashboard_dor import ultima_importacion
    user_id, user_rol, _ = get_session_info()
    return render_template('seguimiento_flm.html', dashboard=datos, ultima_import=ultima_importacion(proy.id),
                           proyectos_flm=[(c, PROYECTOS[c][1], PROYECTOS[c][2], c in disponibles) for c in PROYECTOS], clave=clave,
                           csrf=_csrf(), proyectos_list=get_menu_proyectos(user_id, user_rol), proyecto_nombre=proy.nombre,
                           vista_operativa=vista_operativa, proyecto_operativo_id=proy.id)


@bp.route('/seguimiento/mapeo', methods=['POST'])
@login_required
def guardar_mapeo():
    """La gestora indica a qué persona de Dataper corresponde un nombre del ticket (o que no es nuestro)."""
    recibido = request.headers.get('X-CSRF-Token', '')
    if not session.get('operaciones_csrf') or not secrets.compare_digest(recibido, session['operaciones_csrf']):
        abort(403)
    cuerpo = request.get_json(silent=True) or {}
    proy, _ = _proyecto_y_restricciones(str(cuerpo.get('proyecto') or 'claro').lower())
    if proy is None:
        abort(403)
    nombre = plano(cuerpo.get('nombre'))
    documento = str(cuerpo.get('documento') or '').strip()
    if not nombre:
        return jsonify({'error': 'Falta el nombre del ticket.'}), 400
    if documento and documento != FUERA:
        dataper = Proyecto.query.filter_by(nombre='Dataper').first()
        existe = dataper and any(str(d.get('DOCUMENTO') or d.get('_key') or '').strip() == documento
                                 and plano(d.get('ESTADO')) == 'ACTIVO' for d in _filas(dataper.id))
        if not existe:
            return jsonify({'error': 'Esa persona no está activa en Dataper.'}), 400
    cfg = _config(proy.id)
    mapeo = cargar_mapeo(cfg.valor if cfg else '')
    if documento:
        mapeo[nombre] = documento
    else:
        mapeo.pop(nombre, None)
    if cfg is None:
        cfg = AppConfig(proyecto_id=proy.id, clave=CLAVE_MAPEO, valor='{}')
        db.session.add(cfg)
    cfg.valor = json.dumps(mapeo, ensure_ascii=False)
    db.session.commit()
    return jsonify({'ok': True})
