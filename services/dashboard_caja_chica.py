"""Dashboard de Caja Chica contado como historia (/analytics/rendicion).

El foco es el refacturable (lo que cobraremos al cliente): cuánto se pidió, de qué proyecto y en qué
concepto, en qué paso está (validar, depositar, rendir, revisar, sustentado) y qué falta.
Una fila por solicitud con sus ítems agrupados; los gráficos los arma static/js/dashboard-caja-chica.js.
"""
from collections import defaultdict
from datetime import date, datetime, time, timedelta
import re

from sqlalchemy.orm import selectinload

from models import CajaChicaSolicitud
from services.caja_chica import PESTANAS, es_refacturable, pestana_item

PROYECTOS = ('CLARO', 'ENTEL', 'INTEGRATEL', 'PEXT')
# Pestaña de Caja chica → paso del dashboard. V por validar, D por depositar, P por rendir,
# R en revisión, S sustentado (listo para cobrar; incluye archivado) y X anulada (no suma).
ETAPA = {PESTANAS['validacion']: 'V', PESTANAS['deposito']: 'D', PESTANAS['por_rendir']: 'P',
         PESTANAS['revision']: 'R', PESTANAS['sustento']: 'S', PESTANAS['archivado']: 'S',
         PESTANAS['anuladas']: 'X'}
_SUFIJO = re.compile(r'\s*-\s*(refacturable|gasto cobra|costo cobra)\s*$', re.I)


def concepto(tipo_gasto):
    """'Viáticos - Refacturable' y 'Viáticos - Gasto Cobra' son el mismo concepto: Viáticos."""
    return _SUFIJO.sub('', str(tipo_gasto or '').strip()) or 'Sin concepto'


def fila(sol):
    """Una solicitud: día (hora Perú), proyecto e ítems agrupados en [tipo, concepto, etapa, monto].

    Tipo: 'R' refacturable, 'G' gasto Cobra (según el tipo de presupuesto guardado al solicitar)."""
    grupos = defaultdict(float)
    for item in sol.items:
        tipo = 'R' if es_refacturable(sol, item) else 'G'
        grupos[(tipo, concepto(item.tipo_gasto), ETAPA.get(pestana_item(sol, item), 'V'))] += float(item.monto or 0)
    if not grupos or sol.creado is None:
        return None
    return {'c': str(sol.proyecto or '').strip().upper() or 'SIN PROYECTO',
            'd': (sol.creado - timedelta(hours=5)).date().isoformat(),
            'i': [[t, k, e, round(m, 2)] for (t, k, e), m in grupos.items()]}


def desde_de(hoy):
    """Primer día del mismo mes del año anterior: alcanza para elegir mes y comparar con el anterior."""
    return date(hoy.year - 1, hoy.month, 1)


def filas_caja_chica(desde):
    """Solicitudes desde la fecha dada (hora Perú). Vista global: todos los proyectos."""
    inicio = datetime.combine(desde, time()) + timedelta(hours=5)
    consulta = (CajaChicaSolicitud.query
                .filter(CajaChicaSolicitud.estado != 'ELIMINADO', CajaChicaSolicitud.creado >= inicio)
                .options(selectinload(CajaChicaSolicitud.items)))
    for sol in consulta.order_by(CajaChicaSolicitud.id).yield_per(500):
        dato = fila(sol)
        if dato:
            yield dato


def indicadores(filas, hoy):
    return {'hoy': hoy.isoformat(), 'proyectos': list(PROYECTOS), 'solicitudes': list(filas)}
