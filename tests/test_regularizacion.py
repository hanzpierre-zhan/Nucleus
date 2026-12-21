"""Modo regularización por módulo: desbloquea casos del 01/11/2026 al 15/12/2026 y no toca casos nuevos."""
import json

from db import db
from models import AppConfig, NucleusData, Proyecto
from services import regularizacion as reg


def _crear_cotizacion(pid, key, datos):
    fila = NucleusData(proyecto_id=pid, key_value=key, data_json=json.dumps(datos, ensure_ascii=False))
    db.session.add(fila); db.session.commit()
    return fila.id


def test_modo_regularizacion_por_modulo_y_limites(app, auth_client, cambiar_rol):
    try:
        with app.app_context():
            assert reg.activo('Cotizaciones') is False
            assert reg.en_rango('2026-11-01') and reg.en_rango('2026-12-15')
            assert not reg.en_rango('2026-10-31') and not reg.en_rango('2026-12-16')
        h = {'X-Nucleus-Vista': 'cot-new'}
        r = auth_client.post('/api/regularizacion/Cotizaciones', headers=h, json={'activo': True})
        assert r.status_code == 200 and r.json['activo'] is True
        with app.app_context():
            assert reg.activo('Cotizaciones') is True
        r = auth_client.post('/api/regularizacion/Operaciones', headers=h, json={'activo': True})
        assert r.status_code == 200 and r.json['activo'] is True
        with app.app_context():
            assert reg.activo('Operaciones') is True
        # Solo administradores pueden activar
        cambiar_rol(auth_client, 'contrata')
        r = auth_client.post('/api/regularizacion/Cotizaciones', headers=h, json={'activo': True})
        assert r.status_code == 403
    finally:
        with app.app_context():
            reg.activar('Cotizaciones', False)
            reg.activar('Operaciones', False)


def test_cotizaciones_regularizacion_permite_pago_y_aprobar_caso_antiguo(app, auth_client):
    with app.app_context():
        pid = Proyecto.query.filter_by(nombre='Cotizaciones').one().id
        rid_old = _crear_cotizacion(pid, 'TEST-REG-OLD', {
            'FECHA': '2026-11-20', 'N° COTIZACION': 'TEST-REG-OLD', 'CLIENTE': 'CLARO',
            'ESTADO COTIZACION': 'En Aprobación', 'TIPO GASTO APROBACION': 'Caja Chica',
            'NUMERO WO': 'CM-20261120-00000001', 'NOMBRE SITE': 'SITE REG', 'SUB TOTAL + FEE': '100.00', 'ITEMS_JSON': '[]'})
        rid_new = _crear_cotizacion(pid, 'TEST-REG-NEW', {
            'FECHA': '2026-12-16', 'N° COTIZACION': 'TEST-REG-NEW', 'CLIENTE': 'CLARO',
            'ESTADO COTIZACION': 'Aprobado', 'TIPO GASTO APROBACION': 'Caja Chica',
            'NUMERO WO': 'CM-20261216-00000001', 'NOMBRE SITE': 'SITE NEW', 'SUB TOTAL + FEE': '100.00', 'ITEMS_JSON': '[]'})
        rid_no = _crear_cotizacion(pid, 'TEST-REG-NOAP', {
            'FECHA': '2026-11-25', 'N? COTIZACION': 'TEST-REG-NOAP', 'CLIENTE': 'CLARO',
            'ESTADO COTIZACION': 'En Aprobaci?n', 'TIPO GASTO APROBACION': 'Caja Chica',
            'NUMERO WO': 'CM-20261125-00000001', 'NOMBRE SITE': 'SITE NOAP', 'SUB TOTAL + FEE': '100.00', 'ITEMS_JSON': '[]'})
        reg.activar('Cotizaciones', True)
        pid_cot = pid
    try:
        auth_client.get('/switch_project/%s' % pid_cot)
        # Con regularización: caso antiguo puede aprobarse aunque no esté en pestaña Cliente
        r = auth_client.post('/api/cotizacion/accion', headers={'X-Nucleus-Vista': 'cot-new'}, json={
            'key': 'TEST-REG-OLD', 'accion': 'conformar_aprobacion', 'tipo_gasto_aprobacion': 'Caja Chica',
            'fecha_aprobacion': '2026-11-21 10:00:00'})
        assert r.status_code == 200, r.json
        # Puede registrarse pago/voucher aunque no tenga el estado normal de la pestaña
        r = auth_client.post('/api/cot-new/pagar', headers={'X-Nucleus-Vista': 'cot-new'}, json={
            'key': 'TEST-REG-OLD', 'foto': '/api/cotizacion/correo/%d/TEST-REG-OLD/pago_test.jpg' % pid_cot})
        assert r.status_code == 200, r.json
        with app.app_context():
            d = json.loads(db.session.get(NucleusData, rid_old).data_json)
            assert d.get('FECHA PAGO') and d.get('FOTO PAGO', '').endswith('pago_test.jpg')
            # Caso nuevo queda fuera de regularización
            dn = json.loads(db.session.get(NucleusData, rid_new).data_json)
            assert reg.regularizable('Cotizaciones', reg.fecha_cotizacion(dn)) is False
        # Caso nuevo no puede aprobarse fuera de Cliente ni pagarse sin flujo normal
        r = auth_client.post('/api/cotizacion/accion', headers={'X-Nucleus-Vista': 'cot-new'}, json={
            'key': 'TEST-REG-NEW', 'accion': 'conformar_aprobacion', 'tipo_gasto_aprobacion': 'Caja Chica'})
        assert r.status_code == 409
        lista = auth_client.get('/api/cot-new/lista').json
        assert lista.get('regularizacion') is True
        por_key = {x['key']: x for x in lista['cotizaciones']}
        assert por_key['TEST-REG-OLD']['regularizable'] is True
        assert por_key['TEST-REG-NEW']['regularizable'] is False
        # Caso antiguo sin aprobaci?n del cliente no es regularizable ni puede pagarse sin flujo normal
        assert por_key['TEST-REG-NOAP']['regularizable'] is False
        r = auth_client.post('/api/cot-new/pagar', headers={'X-Nucleus-Vista': 'cot-new'}, json={
            'key': 'TEST-REG-NOAP', 'foto': '/api/cotizacion/correo/%d/TEST-REG-NOAP/pago_test.jpg' % pid_cot})
        assert r.status_code == 409, r.json
    finally:
        with app.app_context():
            reg.activar('Cotizaciones', False)
            NucleusData.query.filter(NucleusData.id.in_([rid_old, rid_new, rid_no])).delete(synchronize_session=False)
            db.session.commit()


def test_operaciones_regularizacion_libera_a_programar_y_permite_ficha(app, auth_client):
    with app.app_context():
        pid = Proyecto.query.filter_by(nombre='Cotizaciones').one().id
        texto = '{"FECHA": "2026-11-20", "FECHA APROBACION": "2026-11-21 10:00:00", "N° COTIZACION": "TEST-REG-OP", "CLIENTE": "CLARO", "ESTADO COTIZACION": "Aprobado", "TIPO GASTO APROBACION": "Caja Chica", "NUMERO WO": "WO-REG", "NOMBRE SITE": "SITE REG", "SUB TOTAL + FEE": "100.00", "ITEMS_JSON": "[]", "_SUSTENTO_FICHAS": {"wo-reg": {"wo": "WO-REG", "location_picture": "/foto-reg.jpg", "item_photos": {}}}}'
        fila = NucleusData(proyecto_id=pid, key_value='TEST-REG-OP', data_json=texto)
        db.session.add(fila); db.session.commit(); rid = fila.id
    try:
        auth_client.get('/switch_project/%s' % pid)
        r = auth_client.post('/api/regularizacion/Operaciones', headers={'X-Nucleus-Vista': 'cot-new'}, json={'activo': True})
        assert r.status_code == 200 and r.json['activo'] is True and r.json.get('liberados', 0) >= 1, r.json
        with app.app_context():
            d = json.loads(db.session.get(NucleusData, rid).data_json)
            assert d.get('OP_ESTADO') == 'pdt_programar'
        # En modo regularización la ficha se puede editar desde cualquier etapa del caso antiguo
        r = auth_client.post('/api/cotizacion/sustento/guardar', headers={
            'X-Nucleus-Vista': 'cot-new', 'X-Nucleus-Operaciones': '1'}, json={
            'key': 'TEST-REG-OP', 'wo': 'WO-REG', 'evidencia': {}, 'manual': {'region': 'LIMA'}, 'operaciones': True})
        assert r.status_code == 200, r.json
        d = r.json['newData']
        assert d['OP_ESTADO'] == 'documentado' and d['_SUSTENTO_FICHAS']['wo-reg']['location_picture'] == '/foto-reg.jpg'
        lista = auth_client.get('/api/operaciones/lista').json
        assert lista.get('regularizacion') is True
        caso = next(x for x in lista['casos'] if x['key'] == 'TEST-REG-OP')
        assert caso['regularizable'] is True
    finally:
        with app.app_context():
            reg.activar('Operaciones', False)
            NucleusData.query.filter_by(id=rid).delete(synchronize_session=False)
            db.session.commit()


def test_casos_hw_extra_salen_de_pdt_presupuesto_y_quedan_regularizables(app):
    from services import operaciones_modulo as op
    with app.app_context():
        pid = Proyecto.query.filter_by(nombre='Cotizaciones').one().id
        datos = {
            'FECHA': '2026-09-15', 'FECHA APROBACION': '2026-09-16 10:00:00',
            'N° COTIZACION': 'HW-2026-0000212', 'CLIENTE': 'CLARO', 'ESTADO COTIZACION': 'Aprobado',
            'TIPO GASTO APROBACION': 'Caja Chica', 'NUMERO WO': 'WO-HW', 'NOMBRE SITE': 'SITE HW',
            'SUB TOTAL + FEE': '100.00', 'ITEMS_JSON': '[]',
        }
        fila = NucleusData(proyecto_id=pid, key_value='TEST-REG-HW', data_json=json.dumps(datos))
        db.session.add(fila); db.session.commit(); rid = fila.id
    try:
        with app.app_context():
            assert op.estado_operacion(datos) == 'pdt_presupuesto'
            reg.activar('Operaciones', True)
            assert reg.liberar_casos_operaciones('Test', solo_excepcion=True) == 1
            guardado = json.loads(db.session.get(NucleusData, rid).data_json)
            assert guardado['OP_ESTADO'] == 'pdt_programar'
            assert any(m.get('accion') == 'regularizacion: pasa a Pdt. Programar'
                       for m in guardado.get('_MOVIMIENTOS_OPERACION', []))
            caso = next(x for x in op.listar_operaciones() if x['key'] == 'TEST-REG-HW')
            assert caso['estado'] == 'pdt_programar' and caso['regularizable'] is True
            # Repetir no duplica movimientos.
            assert reg.liberar_casos_operaciones('Test', solo_excepcion=True) == 0
    finally:
        with app.app_context():
            reg.activar('Operaciones', False)
            NucleusData.query.filter_by(id=rid).delete(synchronize_session=False)
            db.session.commit()
