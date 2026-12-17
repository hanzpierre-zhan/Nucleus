"""Modo regularización por módulo para casos antiguos (01/11/2026 al 15/12/2026).

Permite que los responsables de Cotizaciones y Operaciones llenen su información aunque
la etapa anterior no esté cerrada. Los casos nuevos (desde 16/12/2026) no se tocan.
"""
from datetime import date, datetime

from db import db
from models import AppConfig, Proyecto

INICIO = date(2026, 11, 1)
FIN = date(2026, 12, 15)
MODULOS = ('Cotizaciones', 'Operaciones')
ROLES_ADMIN = ('zeno', 'suport', 'admin')
CLAVE = 'modo_regularizacion'


def _proyecto(nombre):
    return Proyecto.query.filter_by(nombre=str(nombre or '').strip()).first()


def activo(nombre):
    proyecto = _proyecto(nombre)
    if not proyecto:
        return False
    cfg = AppConfig.query.filter_by(proyecto_id=proyecto.id, clave=CLAVE).first()
    return bool(cfg and str(cfg.valor or '').strip() == '1')


def activar(nombre, valor):
    proyecto = _proyecto(nombre)
    if not proyecto:
        raise ValueError('No existe el módulo %s.' % nombre)
    cfg = AppConfig.query.filter_by(proyecto_id=proyecto.id, clave=CLAVE).first()
    if cfg is None:
        cfg = AppConfig(proyecto_id=proyecto.id, clave=CLAVE, valor='0')
        db.session.add(cfg)
    cfg.valor = '1' if valor else '0'
    db.session.commit()
    return bool(valor)


def fecha_valor(valor):
    if isinstance(valor, datetime):
        return valor.date()
    if isinstance(valor, date):
        return valor
    texto = str(valor or '').strip()
    if not texto:
        return None
    for formato, largo in (('%Y-%m-%d', 10), ('%d/%m/%Y', 10), ('%Y/%m/%d', 10)):
        try:
            return datetime.strptime(texto[:largo], formato).date()
        except ValueError:
            continue
    return None


def en_rango(valor):
    fecha = fecha_valor(valor)
    return bool(fecha and INICIO <= fecha <= FIN)


def regularizable(nombre, fecha):
    return activo(nombre) and en_rango(fecha)


def fecha_cotizacion(datos):
    datos = datos if isinstance(datos, dict) else {}
    return datos.get('FECHA') or datos.get('FECHA COTIZADO') or datos.get('FECHA APROBACION')


def fecha_operacion(datos):
    datos = datos if isinstance(datos, dict) else {}
    return datos.get('FECHA APROBACION') or datos.get('FECHA')


def liberar_casos_operaciones(usuario='Desconocido', limite_inicio=None, limite_fin=None):
    """Al activar el modo en Operaciones, los casos antiguos en Pdt. de Presupuesto pasan a Pdt. Programar."""
    from models import NucleusData, NucleusHistory
    from services import operaciones_modulo as op
    from services.utilidades import safe_json_dumps
    modulo = Proyecto.query.filter_by(nombre='Cotizaciones').first()
    if not modulo:
        return 0
    desde = limite_inicio or INICIO
    hasta = limite_fin or FIN
    def en_rango_limites(valor):
        fecha = fecha_valor(valor)
        return bool(fecha and desde <= fecha <= hasta)
    liberados = 0
    for fila in NucleusData.query.filter_by(proyecto_id=modulo.id).all():
        try:
            import json
            datos = json.loads(fila.data_json or '{}')
        except (TypeError, ValueError):
            continue
        if not en_rango_limites(fecha_operacion(datos)):
            continue
        if op.estado_operacion(datos) != 'pdt_presupuesto':
            continue
        momento = op.ahora()
        datos['OP_ESTADO'] = 'pdt_programar'
        datos['OP_ACTUALIZADO'] = momento
        datos['OP_USUARIO'] = usuario
        datos.setdefault('_MOVIMIENTOS_OPERACION', []).append(
            {'accion': 'regularizacion: pasa a Pdt. Programar', 'por': usuario, 'fecha': momento})
        db.session.add(NucleusHistory(proyecto_id=modulo.id, key_value=fila.key_value, data_json=fila.data_json))
        fila.data_json = safe_json_dumps(datos)
        liberados += 1
    if liberados:
        db.session.commit()
    return liberados
