"""Cotizaciones: pestaña Compras para consolidar cotizaciones movidas manualmente."""
import json

from db import db
from models import NucleusData, Proyecto


def _crear(proyecto_id, key, datos):
    fila = NucleusData(proyecto_id=proyecto_id, key_value=key, data_json=json.dumps(datos, ensure_ascii=False))
    db.session.add(fila)
    db.session.commit()
    return fila.id


def test_pestana_compras_se_muestra_y_se_mueve_sin_tocar_el_flujo(app, auth_client):
    with app.app_context():
        pid = Proyecto.query.filter_by(nombre='Cotizaciones').one().id
        fid = _crear(pid, 'CN-COMPRAS-TEST', {
            'N° COTIZACION': 'CL-2026-12-990001', 'CLIENTE': 'CLARO',
            'ESTADO COTIZACION': 'Aprobado', 'TIPO GASTO APROBACION': 'Caja Chica',
            'FECHA APROBACION': '2026-12-20 10:00:00', 'SUB TOTAL + FEE': '100.00',
            'ITEMS_JSON': '[]', 'NUMERO WO': 'CM-20261220-00000001', 'NOMBRE SITE': 'SITE PRUEBA',
        })
    try:
        html = auth_client.get('/cot-new/').get_data(as_text=True)
        assert 'data-tab="compras"' in html and 'Compras' in html

        r = auth_client.post('/api/cot-new/mover-compras', json={'key': 'CN-COMPRAS-TEST', 'activo': True})
        assert r.status_code == 200, r.json
        assert r.json['pestanas'][0] == 'compras'
        fila = next(c for c in auth_client.get('/api/cot-new/lista').json['cotizaciones']
                    if c['id'] == fid)
        assert fila['pestanas'][0] == 'compras'
        assert 'cajachica' not in fila['pestanas']
        with app.app_context():
            datos = json.loads(db.session.get(NucleusData, fid).data_json)
            assert datos['_EN_COMPRAS'] == '1'
            assert datos['TIPO GASTO APROBACION'] == 'Caja Chica'
            assert datos['ESTADO COTIZACION'] == 'Aprobado'
            assert any(m.get('accion') == 'mover_compras' for m in datos.get('_MOVIMIENTOS_PAGO', []))

        assert auth_client.post('/api/cot-new/mover-compras',
                                json={'key': 'CN-COMPRAS-TEST', 'activo': True}).status_code == 409

        r = auth_client.post('/api/cot-new/mover-compras', json={'key': 'CN-COMPRAS-TEST', 'activo': False})
        assert r.status_code == 200, r.json
        assert r.json['pestanas'][0] == 'cajachica'
        with app.app_context():
            datos = json.loads(db.session.get(NucleusData, fid).data_json)
            assert '_EN_COMPRAS' not in datos
            assert datos['_MOVIMIENTOS_PAGO'][-1]['accion'] == 'quitar_compras'
    finally:
        with app.app_context():
            NucleusData.query.filter_by(id=fid).delete(synchronize_session=False)
            db.session.commit()


def test_regularizacion_no_devuelve_compras_a_otras_pestanas(app, auth_client):
    from services import regularizacion as reg
    with app.app_context():
        pid = Proyecto.query.filter_by(nombre='Cotizaciones').one().id
        fid = _crear(pid, 'CN-COMPRAS-REG', {
            'N° COTIZACION': 'CL-2026-11-990002', 'CLIENTE': 'CLARO',
            'FECHA': '2026-11-20', 'ESTADO COTIZACION': 'Aprobado',
            'TIPO GASTO APROBACION': 'Caja Chica', 'FECHA APROBACION': '2026-11-21 10:00:00',
            'SUB TOTAL + FEE': '50.00', 'ITEMS_JSON': '[]',
            'NUMERO WO': 'CM-20261120-00000002', 'NOMBRE SITE': 'SITE PRUEBA',
        })
        reg.activar('Cotizaciones', True)
    try:
        r = auth_client.post('/api/cot-new/mover-compras', json={'key': 'CN-COMPRAS-REG', 'activo': True})
        assert r.status_code == 200, r.json
        fila = next(c for c in auth_client.get('/api/cot-new/lista').json['cotizaciones'] if c['id'] == fid)
        assert fila['pestanas'] == ['compras']
        assert fila['regularizable'] is False
    finally:
        with app.app_context():
            reg.activar('Cotizaciones', False)
            NucleusData.query.filter_by(id=fid).delete(synchronize_session=False)
            db.session.commit()


def test_compras_sin_wo_site_solo_aparece_en_compras_y_no_vuelve_por_regresar(app, auth_client):
    with app.app_context():
        pid = Proyecto.query.filter_by(nombre='Cotizaciones').one().id
        fid = _crear(pid, 'CN-COMPRAS-SINWO', {
            'N° COTIZACION': 'CL-2026-12-990004', 'CLIENTE': 'CLARO',
            'ESTADO COTIZACION': 'Aprobado', 'TIPO GASTO APROBACION': 'Caja Chica',
            'FECHA APROBACION': '2026-12-20 10:00:00', 'SUB TOTAL + FEE': '80.00', 'ITEMS_JSON': '[]',
        })
    try:
        r = auth_client.post('/api/cot-new/mover-compras', json={'key': 'CN-COMPRAS-SINWO', 'activo': True})
        assert r.status_code == 200, r.json
        assert r.json['pestanas'] == ['compras']
        fila = next(c for c in auth_client.get('/api/cot-new/lista').json['cotizaciones'] if c['id'] == fid)
        assert fila['pestanas'] == ['compras']
        r = auth_client.post('/api/cot-new/regresar-cotizacion', json={'key': 'CN-COMPRAS-SINWO'})
        assert r.status_code == 409
    finally:
        with app.app_context():
            NucleusData.query.filter_by(id=fid).delete(synchronize_session=False)
            db.session.commit()


def test_cotizacion_anulada_no_se_mueve_a_compras(app, auth_client):
    with app.app_context():
        pid = Proyecto.query.filter_by(nombre='Cotizaciones').one().id
        fid = _crear(pid, 'CN-COMPRAS-ANUL', {
            'N° COTIZACION': 'CL-2026-12-990003', 'CLIENTE': 'CLARO',
            'ESTADO COTIZACION': 'Anulado', 'SUB TOTAL + FEE': '10.00', 'ITEMS_JSON': '[]',
        })
    try:
        r = auth_client.post('/api/cot-new/mover-compras', json={'key': 'CN-COMPRAS-ANUL', 'activo': True})
        assert r.status_code == 409
    finally:
        with app.app_context():
            NucleusData.query.filter_by(id=fid).delete(synchronize_session=False)
            db.session.commit()
