import json

from db import db
from models import NucleusData, Proyecto


def test_regresar_cotizacion_limpia_flujo_y_vuelve_a_cotizaciones(app, auth_client):
    with app.app_context():
        pid = Proyecto.query.filter_by(nombre='Cotizaciones').one().id
        db.session.add(NucleusData(proyecto_id=pid, key_value='CL-2026-12-001353', data_json=json.dumps({
            'N° COTIZACION': 'CL-2026-12-001353', 'CLIENTE': 'CLARO',
            'ESTADO COTIZACION': 'Aprobado', 'TIPO GASTO APROBACION': 'Proveedor',
            'FECHA APROBACION': '2026-12-24 10:00:00', 'APROBADO POR': 'Prueba',
            'TIPO DE COTIZACION': 'ACARREO', 'SUB TOTAL + FEE': '100.00',
            'ITEMS_JSON': '[]', 'NUMERO WO': 'CM-20261224-00000001', 'NOMBRE SITE': 'SITE PRUEBA',
            'FECHA PAGO': '2026-12-24 11:00:00', 'FOTO PAGO': '/pago.jpg',
            '_FOTOS_PAGO': ['/pago.jpg'], 'PAGADO POR': 'Prueba', 'MONTO PAGADO': '100.00',
            '_PAGO_PENDIENTE': '1', '_PROVEEDOR_PARALELO': True,
            '_CAJA_CHICA_SOLICITUD': {'id': 99, 'codigo': 'CC-0099'},
        })))
        db.session.commit()
    try:
        r = auth_client.post('/api/cot-new/regresar-cotizacion', json={'key': 'CL-2026-12-001353'})
        assert r.status_code == 200, r.json
        fila = next(c for c in auth_client.get('/api/cot-new/lista').json['cotizaciones']
                    if c['key'] == 'CL-2026-12-001353')
        assert fila['pestanas'][0] == 'cliente'
        assert fila['ESTADO COTIZACION'] == 'En Aprobación'
        with app.app_context():
            datos = json.loads(NucleusData.query.filter_by(proyecto_id=pid, key_value='CL-2026-12-001353').one().data_json)
            assert datos['ESTADO COTIZACION'] == 'En Aprobación'
            for campo in ('FECHA APROBACION', 'TIPO GASTO APROBACION', 'FECHA PAGO', 'FOTO PAGO', '_FOTOS_PAGO',
                          'PAGADO POR', 'MONTO PAGADO', '_PAGO_PENDIENTE', '_PROVEEDOR_PARALELO', '_CAJA_CHICA_SOLICITUD'):
                assert campo not in datos
            assert any(m.get('accion') == 'regresar_cotizacion' for m in datos.get('_MOVIMIENTOS_PAGO', []))
        # Ya en Cotizaciones no requiere otro regreso.
        assert auth_client.post('/api/cot-new/regresar-cotizacion',
                                json={'key': 'CL-2026-12-001353'}).status_code == 409
    finally:
        with app.app_context():
            NucleusData.query.filter_by(proyecto_id=pid, key_value='CL-2026-12-001353').delete()
            db.session.commit()


def test_migracion_devuelve_caso_indicado_una_sola_vez(app):
    with app.app_context():
        pid = Proyecto.query.filter_by(nombre='Cotizaciones').one().id
        db.session.add(NucleusData(proyecto_id=pid, key_value='CL-2026-12-001353', data_json=json.dumps({
            'N° COTIZACION': 'CL-2026-12-001353', 'CLIENTE': 'CLARO', 'ESTADO COTIZACION': 'Aprobado',
            'TIPO GASTO APROBACION': 'Caja Chica', 'FECHA APROBACION': '2026-12-24 10:00:00',
            'SUB TOTAL + FEE': '100.00', 'ITEMS_JSON': '[]',
        })))
        db.session.commit()
    try:
        with app.app_context():
            from migrations.regresar_cotizacion_cl_001353 import instalar
            assert instalar() is True
            assert instalar() is False
            datos = json.loads(NucleusData.query.filter_by(proyecto_id=pid, key_value='CL-2026-12-001353').one().data_json)
            assert datos['ESTADO COTIZACION'] == 'En Aprobación' and 'TIPO GASTO APROBACION' not in datos
            assert datos['_MOVIMIENTOS_PAGO'][-1]['accion'] == 'regresar_cotizacion'
    finally:
        with app.app_context():
            NucleusData.query.filter_by(proyecto_id=pid, key_value='CL-2026-12-001353').delete()
            db.session.commit()
