"""Crea registros DEMO en cada pestaña de los módulos del flujo de Cotizaciones.

Uso local:
    python scripts/sembrar_demo_modulos.py

Los registros usan claves que empiezan con DEMO- y se pueden borrar con:
    python scripts/sembrar_demo_modulos.py --limpiar
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app import app
from db import db
from models import NucleusData, Proyecto

PREFIJO = 'DEMO-FLUJO-'


def _item(texto, cantidad='1', unitario='100.00', fee='5'):
    base = float(cantidad) * float(unitario)
    total = round(base * (1 + float(fee) / 100), 2)
    return {
        'tipo': 'REEMBOLSABLE', 'texto': texto, 'und': 'UND', 'cantidad': cantidad,
        'valor_unitario': unitario, 'tercerizado': '0', 'valor_tercerizado': '0.00',
        'valor_unitario_final': unitario, 'valor_final': f'{base:.2f}', 'fee': fee,
        'valor_total': f'{total:.2f}', 'comentarios': 'Registro de prueba DEMO',
    }


def _cotizacion(clave, cliente, estado, **extra):
    familia = cliente
    proyecto = 'FLM - ' + familia
    items = [_item('Servicio de prueba DEMO ' + clave[-3:], '1', '120.00')]
    base = {
        'N° COTIZACION': clave, 'FECHA': '2026-12-29 09:00', 'CLIENTE': familia,
        'PROYECTO FLM': proyecto, 'NOMBRE CLIENTE': 'Cliente Demo ' + familia,
        'NOMBRE SITE': 'SITE_DEMO_' + clave[-3:], 'CODIGO SITE': 'SIT-' + clave[-3:],
        'DISTRITO': 'Lima', 'PROVINCIA': 'Lima', 'REGION': 'Lima', 'DEPARTAMENTO': 'Lima',
        'NUMERO WO': 'CM-20261229-0000' + clave[-3:], 'MOTIVO': 'Servicio integral de prueba DEMO',
        'OBJETIVO': 'Servicio integral de prueba DEMO', 'SUPERVISOR': 'Supervisor Demo',
        'TIPO DE GASTO': 'Refacturable', 'TIPO DE CONCEPTO': 'SERVICIOS', 'SUBTIPO DE CONCEPTO': 'MANTENIMIENTO',
        'TIPO DE COTIZACION': 'SERVICIOS', 'SOLICITADO POR': 'laracca', 'GESTOR': 'laracca',
        'COTIZADO POR': 'laracca', 'GENERADA': '1', 'ITEMS_JSON': json.dumps(items),
        'SUB TOTAL + FEE': '126.00', 'ESTADO COTIZACION': estado,
        'BANCO': '', 'TIPO DE ATENCION': '',
    }
    base.update(extra)
    return base


def _operacion(clave, cliente, estado_op, **extra):
    datos = _cotizacion(clave, cliente, 'Aprobado', **{
        'FECHA APROBACION': '2026-12-29 10:00:00', 'APROBADO POR': 'laracca',
        'TIPO GASTO APROBACION': 'Caja Chica', 'FECHA PAGO': '2026-12-29 11:00:00',
        'MONTO PAGADO': '126.00', 'PAGADO POR': 'laracca', 'OP_ESTADO': estado_op,
    })
    datos.update(extra)
    return datos


def registros_demo():
    return {
        # Cotizaciones: una por pestaña
        'DEMO-FLUJO-COT-001': _cotizacion('DEMO-FLUJO-COT-001', 'CLARO', 'Pdt. Cotización', GENERADA='0'),
        'DEMO-FLUJO-COT-002': _cotizacion('DEMO-FLUJO-COT-002', 'ENTEL', 'En Aprobación',
                                    **{'FECHA COTIZADO': '2026-12-29 09:30:00', 'FECHA ENVIO CLIENTE': '2026-12-29 09:31:00',
                                       'COTIZADO POR': 'laracca', 'ENVIADO POR': 'laracca'}),
        'DEMO-FLUJO-COT-003': _cotizacion('DEMO-FLUJO-COT-003', 'INTEGRATEL', 'Aprobado',
                                    **{'FECHA ENVIO CLIENTE': '2026-12-29 09:31:00', 'FECHA APROBACION': '2026-12-29 10:00:00',
                                       'APROBADO POR': 'laracca'}),
        'DEMO-FLUJO-COT-004': _cotizacion('DEMO-FLUJO-COT-004', 'PEXT', 'Cancelado',
                                    **{'MOTIVO CANCELACION': 'Anulación de prueba DEMO',
                                       'FECHA CANCELACION': '2026-12-29 10:15:00'}),
        # Proveedor: Proveedor, OC, Atendido, Anulado
        'DEMO-FLUJO-PROV-001': _cotizacion('DEMO-FLUJO-PROV-001', 'CLARO', 'Aprobado',
                                     **{'FECHA APROBACION': '2026-12-29 10:00:00', 'APROBADO POR': 'laracca',
                                        'TIPO GASTO APROBACION': 'Proveedor', '_PROVEEDOR_PARALELO': True,
                                        '_PAGO_PENDIENTE': '1', 'NOMBRE DE PROVEEDOR': 'Proveedor Demo SAC'}),
        'DEMO-FLUJO-PROV-002': _cotizacion('DEMO-FLUJO-PROV-002', 'ENTEL', 'Aprobado',
                                     **{'FECHA APROBACION': '2026-12-29 10:00:00', 'APROBADO POR': 'laracca',
                                        'TIPO GASTO APROBACION': 'Proveedor', '_PROVEEDOR_PARALELO': True,
                                        'FECHA PAGO': '2026-12-29 11:00:00', 'MONTO PAGADO': '126.00',
                                        'PAGADO POR': 'laracca', 'NOMBRE DE PROVEEDOR': 'Proveedor Demo SAC'}),
        'DEMO-FLUJO-PROV-003': _cotizacion('DEMO-FLUJO-PROV-003', 'INTEGRATEL', 'Atendido',
                                     **{'FECHA APROBACION': '2026-12-29 10:00:00', 'APROBADO POR': 'laracca',
                                        'TIPO GASTO APROBACION': 'Proveedor', '_PROVEEDOR_PARALELO': True,
                                        'FECHA PAGO': '2026-12-29 11:00:00', 'MONTO PAGADO': '126.00',
                                        'PAGADO POR': 'laracca', 'NOMBRE DE PROVEEDOR': 'Proveedor Demo SAC',
                                        'NUMERO FACTURA PROVEEDOR': 'F-DEMO-001', 'NUMERO OC PROVEEDOR': 'OC-DEMO-001',
                                        'SUBTOTAL FACTURA PROVEEDOR': '120.00',
                                        'FECHA FACTURA PROVEEDOR': '2026-12-29 12:00:00'}),
        'DEMO-FLUJO-PROV-004': _cotizacion('DEMO-FLUJO-PROV-004', 'PEXT', 'Cancelado',
                                     **{'FECHA APROBACION': '2026-12-29 10:00:00', 'APROBADO POR': 'laracca',
                                        'TIPO GASTO APROBACION': 'Proveedor', 'MOTIVO CANCELACION': 'Anulación de prueba DEMO',
                                        'FECHA CANCELACION': '2026-12-29 10:20:00'}),
        # Compras: Compras y Anulado
        'DEMO-FLUJO-COMP-001': _cotizacion('DEMO-FLUJO-COMP-001', 'CLARO', 'Aprobado',
                                     **{'FECHA APROBACION': '2026-12-29 10:00:00', 'APROBADO POR': 'laracca',
                                        '_EN_COMPRAS': '1'}),
        'DEMO-FLUJO-COMP-002': _cotizacion('DEMO-FLUJO-COMP-002', 'ENTEL', 'Cancelado',
                                     **{'_EN_COMPRAS': '1', 'MOTIVO CANCELACION': 'Anulación de prueba DEMO',
                                        'FECHA CANCELACION': '2026-12-29 10:25:00'}),
        # Caja Chica: Tránsito (esperando derivar a Proveedor)
        'DEMO-FLUJO-TRA-001': _cotizacion('DEMO-FLUJO-TRA-001', 'CLARO', 'Aprobado',
                                    **{'FECHA APROBACION': '2026-12-29 10:00:00', 'APROBADO POR': 'laracca',
                                       'TIPO GASTO APROBACION': 'Tránsito', 'MONTO TRANSITO': '250.00',
                                       'FECHA PAGO': '2026-12-29 11:00:00', 'MONTO PAGADO': '250.00',
                                       'PROVISION': '50.00', 'PAGADO POR': 'laracca'}),
        # Operaciones y Documentación
        'DEMO-FLUJO-OP-001': _operacion('DEMO-FLUJO-OP-001', 'CLARO', 'pdt_programar'),
        'DEMO-FLUJO-OP-002': _operacion('DEMO-FLUJO-OP-002', 'ENTEL', 'en_ejecucion', **{
            'OP_FECHA_PROGRAMADA': '2026-12-29', 'OP_RESPONSABLE': 'Supervisor Demo',
            'OP_ESTATUS': 'Programado sin ejecución'}),
        'DEMO-FLUJO-OP-003': _operacion('DEMO-FLUJO-OP-003', 'INTEGRATEL', 'extorno', **{
            'OP_MOTIVO_ANULACION': 'Anulación de prueba DEMO', 'OP_ANULADO_EN': '2026-12-29 12:00:00',
            'OP_ANULADO_POR': 'laracca', 'OP_EXTORNO_ESTADO': 'Pendiente', 'OP_EXTORNO_MONTO': '126.00'}),
        'DEMO-FLUJO-OP-004': _operacion('DEMO-FLUJO-OP-004', 'PEXT', 'culminado', **{
            'OP_FECHA_PROGRAMADA': '2026-12-28', 'OP_RESPONSABLE': 'Supervisor Demo',
            'OP_FECHA_FIN': '2026-12-28 17:00:00',
            'FIN EJECUCION': '2026-12-28 17:00:00', 'OP_ESTATUS': 'Pendiente de evidencia'}),
        'DEMO-FLUJO-DOC-001': _operacion('DEMO-FLUJO-DOC-001', 'CLARO', 'documentado', **{
            'OP_FECHA_PROGRAMADA': '2026-12-27', 'OP_RESPONSABLE': 'Supervisor Demo',
            'OP_FECHA_FIN': '2026-12-27 17:00:00', 'FIN EJECUCION': '2026-12-27 17:00:00',
            'OP_ESTATUS': 'Conforme', 'OP_REPORTE': {'fecha': '2026-12-27', 'comentario': 'Reporte DEMO', 'fotos': []}}),
    }


def main():
    limpiar = '--limpiar' in sys.argv
    with app.app_context():
        modulo = Proyecto.query.filter_by(nombre='Cotizaciones').first()
        if not modulo:
            print('No existe el módulo Cotizaciones.')
            return
        existentes = NucleusData.query.filter_by(proyecto_id=modulo.id).filter(
            NucleusData.key_value.like(PREFIJO + '%')).all()
        for fila in existentes:
            db.session.delete(fila)
        db.session.commit()
        if limpiar:
            print('Registros DEMO eliminados:', len(existentes))
            return
        for clave, datos in registros_demo().items():
            db.session.add(NucleusData(proyecto_id=modulo.id, key_value=clave,
                                       data_json=json.dumps(datos, ensure_ascii=False)))
        db.session.commit()
        print('Registros DEMO creados:', len(registros_demo()))


if __name__ == '__main__':
    main()
