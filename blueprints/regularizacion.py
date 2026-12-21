"""Modo regularizacion por modulo: activar/desactivar desde la tuerca de cada modulo."""
from flask import Blueprint, abort, jsonify, request, session

from db import db
from models import AppConfig, Proyecto
from services import login_required
from services.utilidades import audit_user, get_menu_proyectos, puede_cotizaciones
from services import regularizacion as reg

bp = Blueprint('regularizacion', __name__)


def _rol():
    return str(session.get('rol') or '').strip().lower()


def _puede_cambiar(modulo):
    rol = _rol()
    if rol in ('demo', 'contrata'):
        return False
    user_id = session.get('user_id')
    if modulo == 'Cotizaciones':
        if rol in reg.ROLES_ADMIN:
            return True
        return bool(puede_cotizaciones(user_id, rol, session.get('current_proyecto_nombre')))
    if modulo in ('Operaciones', 'Caja Chica'):
        if rol in reg.ROLES_ADMIN:
            return True
        return any(str(getattr(p, 'nombre', '') or '').strip() == modulo
                   for p in (get_menu_proyectos(user_id, rol) or []))
    return False


@bp.get('/api/regularizacion/<modulo>')
@login_required
def estado(modulo):
    if modulo not in reg.MODULOS:
        abort(404)
    return jsonify(modulo=modulo, activo=reg.activo(modulo), inicio=reg.INICIO.isoformat(),
                   fin=reg.FIN.isoformat(), puede_cambiar=_puede_cambiar(modulo))


@bp.post('/api/regularizacion/<modulo>')
@login_required
def cambiar(modulo):
    if modulo not in reg.MODULOS:
        abort(404)
    if not _puede_cambiar(modulo):
        return jsonify(error='Tu rol no permite activar o desactivar el modo regularizacion.'), 403
    datos = request.get_json(silent=True) or {}
    valor = bool(datos.get('activo'))
    reg.activar(modulo, valor)
    liberados = 0
    if modulo == 'Operaciones' and valor:
        liberados = reg.liberar_casos_operaciones(audit_user() or session.get('username') or 'Desconocido')
    return jsonify(success=True, modulo=modulo, activo=valor, liberados=liberados,
                   inicio=reg.INICIO.isoformat(), fin=reg.FIN.isoformat())
