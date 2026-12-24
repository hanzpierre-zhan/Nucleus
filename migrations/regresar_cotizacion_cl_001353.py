"""Devuelve una vez la cotización CL-2026-12-001353 a la pestaña Cotizaciones.

Es idempotente: si ya está en Cotizaciones, anulada o no existe, no hace nada.
"""
import json
from datetime import datetime, timedelta

from db import db
from models import NucleusData, NucleusHistory, Proyecto

CLAVE = 'CL-2026-12-001353'


def instalar():
    from blueprints.cot_new import CAMPOS_REGRESO_COTIZACION, pestana_de
    modulo = Proyecto.query.filter_by(nombre='Cotizaciones').first()
    if not modulo:
        return False
    fila = NucleusData.query.filter_by(proyecto_id=modulo.id, key_value=CLAVE).first()
    if not fila:
        return False
    try:
        datos = json.loads(fila.data_json or '{}')
    except (TypeError, ValueError):
        return False
    if not isinstance(datos, dict) or pestana_de(datos) in ('registro', 'cliente', 'cancelado'):
        return False
    for campo in CAMPOS_REGRESO_COTIZACION:
        datos.pop(campo, None)
    datos['ESTADO COTIZACION'] = 'En Aprobación'
    ahora = (datetime.utcnow() - timedelta(hours=5)).strftime('%Y-%m-%d %H:%M:%S')
    db.session.add(NucleusHistory(proyecto_id=fila.proyecto_id, key_value=fila.key_value, data_json=fila.data_json))
    datos.setdefault('_MOVIMIENTOS_PAGO', []).append({
        'accion': 'regresar_cotizacion', 'por': 'Sistema', 'fecha': ahora, 'detalle': 'vuelve a Cotizaciones'})
    fila.data_json = json.dumps(datos, ensure_ascii=False)
    db.session.commit()
    return True
