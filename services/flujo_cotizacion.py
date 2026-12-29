"""Flujo de la cotización entre módulos: Cotizaciones, Proveedor, Compras,
Caja Chica, Operaciones y Documentación.

La fila siempre vive en el módulo Cotizaciones (NucleusData) y cada módulo
muestra las mismas filas según su etapa. Aquí se centraliza el cálculo para
que todas las vistas, exportaciones y Liquidaciones usen la misma regla.
"""
from db import db
from models import Proyecto

MODULOS_NUEVOS = (
    ('Proveedor', 'fa-file-invoice'),
    ('Compras', 'fa-cart-shopping'),
    ('Documentacion', 'fa-folder-open'),
)

CANCELADOS = ('cancelado', 'cancelada', 'anulado', 'anulada', 'rechazado', 'rechazada')
APROBADOS_LEGADO = ('aprobado', 'sustentar', 'atendido', 'validado')


def instalar():
    """Crea los módulos nuevos (solo el acceso/menú; los datos siguen en Cotizaciones)."""
    agregado = False
    for nombre, icono in MODULOS_NUEVOS:
        if not Proyecto.query.filter_by(nombre=nombre).first():
            db.session.add(Proyecto(nombre=nombre, icono=icono))
            agregado = True
    if agregado:
        db.session.commit()


def _texto(valor):
    return str(valor or '').strip()


def _casefold(valor):
    return _texto(valor).casefold()


def esta_cancelada(datos):
    estado = _casefold((datos or {}).get('ESTADO COTIZACION'))
    return estado in CANCELADOS


def en_compras(datos):
    return _texto((datos or {}).get('_EN_COMPRAS')) in ('1', 'true', 'True')


def tipo_atencion(datos):
    """Caja Chica, Proveedor o Tránsito; '' si aún no se decide."""
    t = _casefold((datos or {}).get('TIPO GASTO APROBACION'))
    return {'caja chica': 'Caja Chica', 'proveedor': 'Proveedor',
            'transito': 'Tránsito', 'tránsito': 'Tránsito'}.get(t, '')


def es_proveedor(datos):
    return tipo_atencion(datos) == 'Proveedor' or (
        tipo_atencion(datos) == 'Tránsito' and bool((datos or {}).get('_TRANSITO_A_PROVEEDOR')))


def _aprobada_cliente(datos):
    from services import operaciones_modulo as opmod
    return opmod.aprobada_cliente(datos)


def _servicio_completo(datos):
    from services import operaciones_modulo as opmod
    return opmod.servicio_completo(datos)


def etapa_cotizacion(datos):
    """Etapa dentro del módulo Cotizaciones.
    'registro' | 'cliente' | 'aprobados' | 'cancelado' | None (ya salió del módulo)."""
    datos = datos or {}
    estado = _casefold(datos.get('ESTADO COTIZACION'))
    if estado in CANCELADOS:
        if en_compras(datos) or es_proveedor(datos) or tipo_atencion(datos) in ('Caja Chica', 'Tránsito'):
            return None
        return 'cancelado'
    if estado in ('pdt. cotización', 'pdt. cotizacion', 'pendiente', 'en proceso', 'observado', 'rechazado', ''):
        return 'registro'
    if estado in ('en aprobación', 'en aprobacion', 'cotizado'):
        return 'cliente'
    if not _aprobada_cliente(datos):
        return 'registro'
    if en_compras(datos):
        return None
    if tipo_atencion(datos) in ('Caja Chica', 'Proveedor', 'Tránsito'):
        return None
    if datos.get('_TRANSITO_A_PROVEEDOR'):
        return None
    return 'aprobados'


def pestana_proveedor(datos):
    """Pestaña del módulo Proveedor: proveedor | oc | atendido | cancelado | None."""
    datos = datos or {}
    if not es_proveedor(datos):
        return None
    if esta_cancelada(datos):
        return 'cancelado'
    if _casefold(datos.get('ESTADO COTIZACION')) in ('atendido', 'validado') or _servicio_completo(datos):
        return 'atendido'
    pago = bool(_texto(datos.get('FECHA PAGO')))
    from services import operaciones_modulo as opmod
    if not pago:
        return 'proveedor'
    if not opmod.documentos_proveedor(datos):
        return 'oc'
    return 'atendido'


def pestana_compras(datos):
    """Pestaña del módulo Compras: compras | cancelado | None."""
    datos = datos or {}
    if not en_compras(datos):
        return None
    return 'cancelado' if esta_cancelada(datos) else 'compras'


def caja_chica_transito(datos):
    """True si la cotización está en Caja Chica → pestaña Tránsito (esperando derivar a Proveedor)."""
    datos = datos or {}
    return (tipo_atencion(datos) == 'Tránsito' and bool(_texto(datos.get('FECHA PAGO')))
            and not datos.get('_TRANSITO_A_PROVEEDOR') and not en_compras(datos)
            and not esta_cancelada(datos))


def modulo_actual(datos):
    """Módulo/etapa visible para Liquidaciones y reportes."""
    datos = datos or {}
    if esta_cancelada(datos):
        if en_compras(datos):
            return 'Compras'
        if es_proveedor(datos):
            return 'Proveedor'
        if tipo_atencion(datos) in ('Caja Chica', 'Tránsito'):
            return 'Caja Chica'
        return 'Cotizaciones'
    if en_compras(datos):
        return 'Compras'
    etapa = etapa_cotizacion(datos)
    if etapa:
        return 'Cotizaciones'
    op_estado = _texto(datos.get('OP_ESTADO'))
    if op_estado in ('culminado', 'documentado'):
        return 'Documentacion'
    if op_estado in ('pdt_programar', 'en_ejecucion', 'extorno'):
        return 'Operaciones'
    if es_proveedor(datos):
        return 'Proveedor'
    if tipo_atencion(datos) in ('Caja Chica', 'Tránsito'):
        return 'Caja Chica'
    return 'Operaciones' if datos.get('OP_ESTADO') else 'Cotizaciones'


def nombre_modulo(datos):
    return {'Cotizaciones': 'Cotizaciones', 'Proveedor': 'Proveedor', 'Compras': 'Compras',
            'Caja Chica': 'Caja Chica', 'Operaciones': 'Operaciones',
            'Documentacion': 'Documentación'}.get(modulo_actual(datos), modulo_actual(datos))
