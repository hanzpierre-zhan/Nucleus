"""Modo regularización por módulo: activar/desactivar desde la tuerca de cada módulo."""
from flask import Blueprint, abort, jsonify, request, session

from db import db
from models import AppConfig, Proyecto
from services import login_required
from services.utilidades import audit_user
from services import regularizacion as reg

bp = Blueprint('regularizacion', __name__)


def _rol():
    return str(session.get('rol') or '').strip().lower()


@bp.get('/api/regularizacion/<modulo>')
@login_required
def estado(modulo):
    if modulo not in reg.MODULOS:
        abort(404)
    return jsonify(modulo=modulo, activo=reg.activo(modulo), inicio=reg.INICIO.isoformat(),
                   fin=reg.FIN.isoformat(), puede_cambiar=_rol() in reg.ROLES_ADMIN)


@bp.post('/api/regularizacion/<modulo>')
@login_required
def cambiar(modulo):
    if modulo not in reg.MODULOS:
        abort(404)
    if _rol() not in reg.ROLES_ADMIN:
        return jsonify(error='Solo un administrador activa o desactiva el modo regularización.'), 403
    datos = request.get_json(silent=True) or {}
    valor = bool(datos.get('activo'))
    reg.activar(modulo, valor)
    liberados = 0
    if modulo == 'Operaciones' and valor:
        liberados = reg.liberar_casos_operaciones(audit_user() or session.get('username') or 'Desconocido')
    return jsonify(success=True, modulo=modulo, activo=valor, liberados=liberados,
                   inicio=reg.INICIO.isoformat(), fin=reg.FIN.isoformat())
