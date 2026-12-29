"""Flujo separado por módulos: Cotizaciones, Proveedor, Compras, Caja Chica Tránsito y Documentación."""
import io
import json
from datetime import datetime
from decimal import Decimal

from openpyxl import load_workbook

from db import db
from models import CajaChicaItem, CajaChicaSolicitud, HistorialCambios, NucleusData, Proyecto


def _cot(app, key, datos=None):
    with app.app_context():
        pid = Proyecto.query.filter_by(nombre='Cotizaciones').one().id
        fila = NucleusData(proyecto_id=pid, key_value=key, data_json=json.dumps({
            'N° COTIZACION': key, 'CLIENTE': 'CLARO', 'NOMBRE CLIENTE': 'Cliente Demo',
            'ESTADO COTIZACION': 'En Aprobación', 'NUMERO WO': 'CM-20261228-00000001',
            'NOMBRE SITE': 'SITE DEMO', 'MOTIVO': 'Servicio de prueba', 'TIPO DE GASTO': 'Refacturable',
            'SUPERVISOR': 'Supervisor Demo', 'SUB TOTAL + FEE': '100.00', 'ITEMS_JSON': '[]',
            **(datos or {}),
        }))
        db.session.add(fila); db.session.commit()
        return fila.id


def _borrar(app, key):
    with app.app_context():
        pid = Proyecto.query.filter_by(nombre='Cotizaciones').one().id
        NucleusData.query.filter_by(proyecto_id=pid, key_value=key).delete()
        db.session.commit()


def _cot_row(app, key):
    with app.app_context():
        pid = Proyecto.query.filter_by(nombre='Cotizaciones').one().id
        return json.loads(NucleusData.query.filter_by(proyecto_id=pid, key_value=key).one().data_json)


def test_paginas_y_modulos_nuevos(app, auth_client):
    for ruta, texto in (('/cot-new/', 'Cotización'), ('/proveedor/', 'Proveedor'),
                        ('/compras/', 'Compras'), ('/documentacion/', 'Documentación'),
                        ('/caja-chica/', 'Tránsito')):
        r = auth_client.get(ruta)
        assert r.status_code == 200, (ruta, r.status_code)
        assert texto.encode() in r.data
    caja = auth_client.get('/caja-chica/').data
    assert b'data-tab="transito"' in caja and b'data-tab="compras"' not in caja
    operaciones = auth_client.get('/operaciones/').data
    assert b'data-tab="culminados"' in operaciones and 'Culminados'.encode() in operaciones
    sla = auth_client.get('/sla/').data
    assert 'K1 · Indicadores de PM'.encode() in sla and 'K2 · Indicadores de CM'.encode() in sla


def test_cotizacion_aprobados_y_derivar_proveedor(app, auth_client):
    key = 'QA-FLUJO-PROV'
    fid = _cot(app, key)
    try:
        r = auth_client.post('/api/cotizacion/accion', headers={'X-Nucleus-Vista': 'cot-new'}, json={
            'key': key, 'accion': 'conformar_aprobacion', 'fecha_aprobacion': '2026-12-28 10:00:00'})
        assert r.status_code == 200, r.json
        assert r.json['newData']['ESTADO COTIZACION'] == 'Aprobado'
        assert not r.json['newData'].get('TIPO GASTO APROBACION')
        lista = auth_client.get('/api/cot-new/lista?modulo=cotizaciones').json['cotizaciones']
        fila = next(f for f in lista if f['key'] == key)
        assert fila['pestana_cot'] == 'aprobados' and fila['pestanas'][0] == 'aprobados'
        r = auth_client.post('/api/cot-new/enrutar', json={'key': key, 'destino': 'proveedor'})
        assert r.status_code == 200, r.json
        assert _cot_row(app, key)['TIPO GASTO APROBACION'] == 'Proveedor'
        lista = auth_client.get('/api/cot-new/lista?modulo=proveedor').json['cotizaciones']
        fila = next(f for f in lista if f['key'] == key)
        assert fila['pestanas'][0] == 'proveedor'
        lista = auth_client.get('/api/cot-new/lista?modulo=cotizaciones').json['cotizaciones']
        assert not any(f['key'] == key for f in lista)
        # Exportación propia del módulo Proveedor
        r = auth_client.post('/api/cot-new/exportar', json={'ids': [fid], 'modulo': 'proveedor'})
        assert r.status_code == 200
        libro = load_workbook(io.BytesIO(r.data))
        assert libro.sheetnames == ['Proveedor']
        assert 'N.° factura' in [c.value for c in libro['Proveedor'][1]]
    finally:
        _borrar(app, key)


def test_derivar_compras_y_anulado(app, auth_client):
    key = 'QA-FLUJO-COMP'
    _cot(app, key, {'ESTADO COTIZACION': 'Aprobado', '_FECHA_APROBADA': '1', 'FECHA APROBACION': '2026-12-28 10:00:00'})
    try:
        r = auth_client.post('/api/cot-new/enrutar', json={'key': key, 'destino': 'compras'})
        assert r.status_code == 200, r.json
        lista = auth_client.get('/api/cot-new/lista?modulo=compras').json['cotizaciones']
        fila = next(f for f in lista if f['key'] == key)
        assert fila['pestanas'][0] == 'compras'
        r = auth_client.post('/api/cotizacion/accion', headers={'X-Nucleus-Vista': 'cot-new'}, json={
            'key': key, 'accion': 'cancelar', 'motivo': 'Prueba de anulación'})
        assert r.status_code == 200, r.json
        lista = auth_client.get('/api/cot-new/lista?modulo=compras').json['cotizaciones']
        fila = next(f for f in lista if f['key'] == key)
        assert fila['pestanas'][0] == 'cancelado'
        r = auth_client.post('/api/cot-new/exportar', json={'ids': [fila['id']], 'modulo': 'compras'})
        assert r.status_code == 200
        assert load_workbook(io.BytesIO(r.data)).sheetnames == ['Compras']
    finally:
        _borrar(app, key)


def test_derivar_caja_chica_crea_ref_y_transito_deriva_a_proveedor(app, auth_client):
    key = 'QA-FLUJO-CC'
    _cot(app, key, {'ESTADO COTIZACION': 'Aprobado', 'FECHA APROBACION': '2026-12-28 10:00:00'})
    sid = None
    try:
        r = auth_client.post('/api/cot-new/enrutar', json={'key': key, 'destino': 'cajachica'})
        assert r.status_code == 200, r.json
        sid = r.json['caja_chica']['id']
        assert r.json['caja_chica']['codigo'].startswith('REF-')
        with app.app_context():
            sol = db.session.get(CajaChicaSolicitud, sid)
            assert sol.estado == 'VALIDADO' and sol.codigo.startswith('REF-')
        # Simula depósito: la cotización queda pagada y en Tránsito de Caja Chica.
        with app.app_context():
            pid = Proyecto.query.filter_by(nombre='Cotizaciones').one().id
            fila = NucleusData.query.filter_by(proyecto_id=pid, key_value=key).one()
            datos = json.loads(fila.data_json)
            datos.update({'FECHA PAGO': '2026-12-28 12:00:00', 'TIPO GASTO APROBACION': 'Tránsito',
                          'MONTO TRANSITO': '100.00', 'ESTADO COTIZACION': 'Aprobado'})
            fila.data_json = json.dumps(datos); db.session.commit()
        lista = auth_client.get('/api/caja-chica/transito').json['transito']
        assert any(c['key'] == key for c in lista)
        r = auth_client.post('/api/caja-chica/transito/%s/derivar' % key)
        assert r.status_code == 200, r.json
        lista = auth_client.get('/api/cot-new/lista?modulo=proveedor').json['cotizaciones']
        assert any(f['key'] == key and f['pestanas'][0] == 'oc' for f in lista)
    finally:
        with app.app_context():
            if sid:
                CajaChicaItem.query.filter_by(solicitud_id=sid).delete(synchronize_session=False)
                CajaChicaSolicitud.query.filter_by(id=sid).delete(synchronize_session=False)
                db.session.commit()
        _borrar(app, key)


def test_operaciones_y_documentacion_separados(app, auth_client):
    clave_op = 'QA-OP-EJEC'
    clave_doc = 'QA-DOC-DOC'
    _cot(app, clave_op, {'ESTADO COTIZACION': 'Atendido', 'TIPO GASTO APROBACION': 'Caja Chica',
                         'FECHA APROBACION': '2026-12-28 10:00:00', 'OP_ESTADO': 'en_ejecucion'})
    _cot(app, clave_doc, {'ESTADO COTIZACION': 'Atendido', 'TIPO GASTO APROBACION': 'Caja Chica',
                          'FECHA APROBACION': '2026-12-28 10:00:00', 'OP_ESTADO': 'culminado'})
    try:
        op = auth_client.get('/api/operaciones/lista').json['casos']
        doc = auth_client.get('/api/documentacion/lista').json['casos']
        assert any(c['key'] == clave_op for c in op)
        assert any(c['key'] == clave_doc for c in op)  # Operaciones → bandeja Culminados
        assert any(c['key'] == clave_doc for c in doc)
        # Documentación conserva el diseño completo (todas las etapas).
        assert any(c['key'] == clave_op for c in doc)
    finally:
        _borrar(app, clave_op); _borrar(app, clave_doc)

def test_detalle_completo_incluye_datos_historial_movimientos_y_caja_chica(app, auth_client):
    key = 'QA-DETALLE-COMPLETO'
    _cot(app, key, {
        'ESTADO COTIZACION': 'Atendido', 'TIPO GASTO APROBACION': 'Proveedor',
        'FECHA APROBACION': '2026-12-28 10:00:00', 'FECHA PAGO': '2026-12-28 11:00:00',
        'MONTO PAGADO': '100.00', 'NOMBRE DE PROVEEDOR': 'Proveedor QA',
        'NUMERO FACTURA PROVEEDOR': 'F-001', 'NUMERO OC PROVEEDOR': 'OC-001',
        '_MOVIMIENTOS_PAGO': [{'accion': 'pagar', 'por': 'tester', 'fecha': '2026-12-28 11:00:00', 'detalle': 'Pago de prueba'}],
        '_MOVIMIENTOS_OPERACION': [{'accion': 'culminar', 'por': 'tester', 'fecha': '2026-12-28 12:00:00'}],
        '_PROVEEDOR_REGISTROS': [{'factura': 'F-001', 'oc': 'OC-001', 'subtotal': '100.00', 'url': '/api/cotizacion/correo/8/' + key + '/factura.pdf'}],
    })
    with app.app_context():
        pid = Proyecto.query.filter_by(nombre='Cotizaciones').one().id
        sol = CajaChicaSolicitud(codigo='QA-CC-DETALLE', documento='12345678', tecnico='Tecnico QA',
                                 proyecto='CLARO', motivo='Prueba', banco='BCP', cuenta='001',
                                 estado='VALIDADO', total=Decimal('100.00'),
                                 historial=json.dumps([{'accion': 'solicitar', 'usuario': 'Tecnico QA', 'fecha': '2026-12-28T09:00', 'estado': 'PENDIENTE'}]))
        db.session.add(sol)
        db.session.flush()
        fila = NucleusData.query.filter_by(proyecto_id=pid, key_value=key).one()
        datos = json.loads(fila.data_json)
        datos['_CAJA_CHICA_SOLICITUD'] = {'id': sol.id, 'codigo': sol.codigo}
        fila.data_json = json.dumps(datos)
        db.session.add(HistorialCambios(proyecto_id=pid, username='tester', key_value=key, campo_modificado='MOTIVO',
                                        valor_anterior='Antes', valor_nuevo='Despues', fecha=datetime(2026, 12, 28, 15, 0)))
        db.session.commit()
        sol_id = sol.id
    try:
        r = auth_client.get('/api/cot-new/detalle?key=' + key)
        assert r.status_code == 200, r.data
        j = r.get_json()
        assert j['key'] == key and len(j['datos']) > 15
        assert j['datos']['_MOVIMIENTOS_PAGO'][0]['accion'] == 'pagar'
        assert j['datos']['_MOVIMIENTOS_OPERACION'][0]['accion'] == 'culminar'
        assert j['datos']['NOMBRE DE PROVEEDOR'] == 'Proveedor QA'
        assert j['historial_cambios'][0]['campo'] == 'MOTIVO'
        assert j['historial_cambios'][0]['anterior'] == 'Antes' and j['historial_cambios'][0]['nuevo'] == 'Despues'
        assert j['historial_cambios'][0]['fecha'] == '2026-12-28 10:00:00'
        assert j['caja_chica']['codigo'] == 'QA-CC-DETALLE'
        assert j['caja_chica']['estado'] == 'VALIDADO'
        assert j['caja_chica']['historial'][0]['accion'] == 'solicitar'
        assert auth_client.get('/api/cot-new/detalle?key=NO-EXISTE').status_code == 404
        assert auth_client.get('/api/cot-new/detalle').status_code == 400
    finally:
        with app.app_context():
            HistorialCambios.query.filter_by(key_value=key).delete()
            CajaChicaSolicitud.query.filter_by(id=sol_id).delete()
            db.session.commit()
        _borrar(app, key)
