"""Dashboard de Cotizaciones: el refacturable (lo que se cobrará al cliente), contado como una historia.

Cuánto aprobaron los clientes, de qué proyecto viene, cómo se atiende (caja chica, tránsito o
proveedor), cuánto ya está pagado y ejecutado (listo para cobrar) y qué falta. La pantalla
suma y filtra; aquí solo se arma una fila liviana por cotización.
"""
import json

PROYECTOS = ('CLARO', 'ENTEL', 'INTEGRATEL', 'PEXT')
APROBADAS = {'aprobado', 'atendido', 'validado'}
POR_APROBAR = {'en aprobación', 'en aprobacion', 'cotizado'}


def _tipo_gasto(datos):
    """R = refacturable (se cobra al cliente), G = gasto Cobra, S = sin tipo de gasto."""
    t = str(datos.get('TIPO DE GASTO') or '').strip().casefold()
    return 'R' if t == 'refacturable' else 'G' if t == 'gasto cobra' else 'S'


def _monto(datos):
    from services.rendicion_presupuesto_cotizacion import monto_cotizacion
    try:
        return round(float(monto_cotizacion(datos.get('SUB TOTAL + FEE'), datos.get('ITEMS_JSON')) or 0), 2)
    except (TypeError, ValueError):
        return 0.0


def fila(datos):
    """Fila del dashboard o None si no está aprobada ni esperando al cliente."""
    from blueprints.cot_new import estado_operativo, estado_pago, por_pagar, tipo_atencion
    from services.operaciones_modulo import foto_deposito
    estado = str(datos.get('ESTADO COTIZACION') or '').strip().casefold()
    base = {'n': str(datos.get('N° COTIZACION') or datos.get('_key') or ''),
            'c': str(datos.get('CLIENTE') or '').strip().upper() or 'SIN PROYECTO',
            'g': _tipo_gasto(datos), 'm': _monto(datos)}
    if estado in POR_APROBAR:
        return dict(base, x='espera')
    if estado not in APROBADAS:
        return None
    atencion = {'Caja Chica': 'C', 'Tránsito': 'T', 'Proveedor': 'P'}.get(tipo_atencion(datos), '')
    return dict(base, x='aprobada', d=str(datos.get('FECHA APROBACION') or '')[:10], a=atencion,
                p=0 if por_pagar(datos) else 1,
                e=1 if estado_operativo(datos) in ('Ejecutado en campo', 'Sustentado') else 0,
                v=1 if str(foto_deposito(datos) or '').strip() else 0,
                ep=estado_pago(datos) or '',
                fp=str(datos.get('FECHA PAGO') or '')[:10])


def filas_cotizaciones(proyecto_id):
    """Filas de todas las cotizaciones del módulo (lectura en bloques)."""
    from models import NucleusData
    consulta = (NucleusData.query.with_entities(NucleusData.key_value, NucleusData.data_json)
                .filter_by(proyecto_id=proyecto_id).yield_per(500))
    for key, crudo in consulta:
        try:
            datos = json.loads(crudo or '{}')
        except (TypeError, ValueError):
            continue
        if isinstance(datos, dict):
            datos['_key'] = key
            f = fila(datos)
            if f:
                yield f


def indicadores(filas, hoy=None):
    from services.operaciones import ahora_peru
    filas = list(filas)
    return {'hoy': (hoy or ahora_peru().date()).isoformat(), 'proyectos': list(PROYECTOS),
            'aprobadas': [f for f in filas if f['x'] == 'aprobada' and f.get('d')],
            'espera': [f for f in filas if f['x'] == 'espera']}
