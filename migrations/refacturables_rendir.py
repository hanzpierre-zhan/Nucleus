"""Pasa a 'Por rendir' los refacturables que la regla anterior dejó vacíos en revisión.

Antes, al depositar, todo concepto Refacturable pasaba solo a 'En revisión' por
el monto solicitado (sin boleta). Ahora el refacturable también se rinde, así que
esos ítems vacíos deben volver a 'Por rendir' para que el técnico los sustente.

No toca montos, totales ni el depósito: solo el estado del ítem vacío y, si
corresponde, su historial. Los ítems con datos de rendición o ya aprobados no se
mueven, y las solicitudes cerradas (por devolver, sustentadas o archivadas)
tampoco, para no cambiar cifras ya reportadas.
"""
import json
from datetime import datetime

from db import db
from models import AppConfig, CajaChicaSolicitud, Proyecto

CLAVE = 'refacturables_a_rendir'


def _vacia_json(valor):
    """True si el campo JSON no guarda nada (None, '', [], '[]')."""
    if valor in (None, ''):
        return True
    try:
        return not json.loads(valor) if isinstance(valor, str) else not valor
    except (TypeError, ValueError):
        return False


def _vacío_en_revision(sol, item):
    """Ítem que la regla anterior cerró solo, sin que el técnico haya rendido nada."""
    from services import caja_chica as cc

    if item.estado != 'EN_REVISION' or item.rendido_en is not None:
        return False
    if item.revisado_por not in (None, cc.REFACTURABLE_AUTO):
        return False
    if item.comprobante or item.ruc or item.razon_social:
        return False
    if not all(_vacia_json(valor) for valor in (item.fotos, item.evidencias, item.comprobantes)):
        return False
    return cc.es_refacturable(sol, item)


def aplicar():
    """Mueve los ítems vacíos. Devuelve la lista de cambios (vacía si no había)."""
    from services import caja_chica as cc
    from sqlalchemy.orm import selectinload

    modulo = Proyecto.query.filter_by(nombre=cc.MODULO).with_for_update().first()
    if not modulo:
        return []
    if AppConfig.query.filter_by(proyecto_id=modulo.id, clave=CLAVE).first():
        return []
    solicitudes = (CajaChicaSolicitud.query
                   .filter(CajaChicaSolicitud.estado == 'DEPOSITADO')
                   .options(selectinload(CajaChicaSolicitud.items)).all())
    movidos = []
    for sol in solicitudes:
        for item in sol.items:
            if not _vacío_en_revision(sol, item):
                continue
            item.estado = 'POR_RENDIR'
            item.revisado_por = item.revisado_en = item.motivo_rechazo = None
            cc._historial(sol, 'refacturable vacío: vuelve a por rendir', 'Sistema',
                          'Regla anterior: el refacturable no se rendía')
            movidos.append({'solicitud': sol.codigo, 'item': item.numero, 'monto': cc.dinero(item.monto)})
    db.session.add(AppConfig(proyecto_id=modulo.id, clave=CLAVE, valor=json.dumps(
        {'fecha': datetime.utcnow().isoformat(timespec='seconds'), 'movidos': len(movidos), 'detalle': movidos[:200]},
        ensure_ascii=False)))
    try:
        db.session.commit()
    except Exception:
        # Otro worker del despliegue guardó el marcador al mismo tiempo.
        db.session.rollback()
        return []
    return movidos


def instalar():
    """Al publicar: solo en la base real (Postgres). Los tests lo llaman a `aplicar()`."""
    if db.engine.dialect.name != 'postgresql':
        return []
    return aplicar()
