"""Integración Cotizaciones -> Caja Chica: al aprobar Caja Chica/Tránsito viaja a Depósito y al pagar libera Operaciones."""
import io
import json

from PIL import Image

from db import db
from models import CajaChicaItem, CajaChicaSolicitud, NucleusData, NucleusHistory, Proyecto
from services.operaciones_modulo import estado_operacion


def _foto():
    b = io.BytesIO(); Image.new('RGB', (20, 20), (30, 120, 60)).save(b, 'PNG'); b.seek(0)
    return (b, 'voucher.png')


def _datos_cc(supervisor):
    return {'supervisor': supervisor, 'documento': '45678912', 'banco': 'BCP',
            'cuenta': '12345678901234567890', 'titular': 'Titular Prueba',
            'tipo_billetera': 'No aplica', 'numero_billetera': ''}


def _archivar_solicitud(app, auth_client, sid):
    """Deja la solicitud lista y la archiva por el endpoint de Caja Chica."""
    with app.app_context():
        sol = db.session.get(CajaChicaSolicitud, sid)
        for item in sol.items:
            item.estado = 'APROBADO'
            item.monto_gastado = item.monto
            item.evidencia = 'evidencia.png'
        sol.estado = 'SUSTENTO'
        db.session.commit()
    r = auth_client.post('/api/caja-chica/%d/archivar' % sid)
    assert r.status_code == 200, r.json
    return r


def test_cotizacion_caja_chica_viaja_a_deposito_y_al_pagar_libera_operaciones(app, auth_client):
    key = 'TEST-CC-INT-A'
    with app.app_context():
        cot = Proyecto.query.filter_by(nombre='Cotizaciones').one()
        fila = NucleusData(proyecto_id=cot.id, key_value=key, data_json=json.dumps({
            'N° COTIZACION': key, 'CLIENTE': 'CLARO', 'NOMBRE CLIENTE': 'Cliente Demo',
            'ESTADO COTIZACION': 'En Aprobación', 'NUMERO WO': 'CM-20261212-00000001',
            'NOMBRE SITE': 'SITE PRUEBA', 'MOTIVO': 'Servicio de prueba', 'TIPO DE GASTO': 'Refacturable',
            'TIPO DE COTIZACION': 'Acarreo', 'SUB TOTAL + FEE': '2400.00', 'ITEMS_JSON': '[]',
        }))
        db.session.add(fila); db.session.commit()
        cot_id, fila_id = cot.id, fila.id
    sid = None
    try:
        auth_client.get('/switch_project/%s' % cot_id)
        r = auth_client.post('/api/cotizacion/accion', headers={'X-Nucleus-Vista': 'cot-new'}, json={
            'key': key, 'accion': 'conformar_aprobacion', 'tipo_gasto_aprobacion': 'Caja Chica',
            'caja_chica': _datos_cc('Supervisor Prueba'), 'fecha_aprobacion': '2026-12-12 10:00:00',
        })
        assert r.status_code == 200, r.json
        creado = r.json['caja_chica']
        assert creado and creado['codigo'] and creado['codigo'].startswith('REF-') and creado['id']
        sid = creado['id']
        with app.app_context():
            sol = db.session.get(CajaChicaSolicitud, sid)
            assert sol.estado == 'VALIDADO' and sol.proyecto == 'CLARO' and sol.tecnico == 'Supervisor Prueba'
            assert str(sol.total) == '2400.00' and sol.banco == 'BCP' and sol.cuenta == '12345678901234567890'
            assert sol.items and sol.items[0].tipo_gasto == 'Acarreo' and str(sol.items[0].monto) == '2400.00'
            d = json.loads(db.session.get(NucleusData, fila_id).data_json)
            assert d['_CAJA_CHICA_SOLICITUD']['id'] == sid
        # En Caja Chica aparece en la etapa Depósito (por depositar)
        lista = auth_client.get('/api/caja-chica/solicitudes').json['solicitudes']
        encontrada = next(x for x in lista if x['id'] == sid)
        assert encontrada['estado'] == 'VALIDADO' and encontrada['etapas'] == ['deposito']
        # Confirmar depósito con voucher
        rd = auth_client.post('/api/caja-chica/%d/depositar' % sid, data={'monto': '2400.00', 'foto': _foto()})
        assert rd.status_code == 200, rd.json
        assert rd.json['solicitud']['estado'] == 'DEPOSITADO'
        with app.app_context():
            d = json.loads(db.session.get(NucleusData, fila_id).data_json)
            assert d['FECHA PAGO'] and d['FOTO PAGO'].startswith('/api/caja-chica/deposito/%d/' % sid)
            assert d['MONTO PAGADO'] == '2400.00' and d['PAGADO POR'] == 'zeno'
            assert d['OP_ESTADO'] == 'pdt_programar' and estado_operacion(d) == 'pdt_programar'
            from blueprints.cot_new import pestana_de
            assert d['ESTADO COTIZACION'] == 'Atendido' and pestana_de(d) == 'atendido'
            assert d['_CAJA_CHICA_SOLICITUD']['estado'] == 'DEPOSITADO'
            assert any(e.get('accion') == 'depositar caja chica' for e in d.get('_MOVIMIENTOS_PAGO', []))
            foto = auth_client.get(d['FOTO PAGO'])
            assert foto.status_code == 200 and len(foto.data) > 0
        # Al archivar en Caja Chica, recien pasa a Atendido en Cotizaciones.
        _archivar_solicitud(app, auth_client, sid)
        with app.app_context():
            d = json.loads(db.session.get(NucleusData, fila_id).data_json)
            from blueprints.cot_new import pestana_de
            assert d['ESTADO COTIZACION'] == 'Atendido' and pestana_de(d) == 'atendido'
            assert d['FECHA ATENCION'] and d['ATENDIDO POR']
            assert d['_CAJA_CHICA_SOLICITUD']['estado'] == 'ARCHIVADO'
            assert any(e.get('accion') == 'archivar caja chica' for e in d.get('_MOVIMIENTOS_PAGO', []))
        # Si se rechaza la archivada, vuelve a Caja chica (deja de estar Atendido).
        r = auth_client.post('/api/caja-chica/%d/rechazar_sustentada' % sid, json={'motivo': 'Revisar boleta'})
        assert r.status_code == 200, r.json
        with app.app_context():
            d = json.loads(db.session.get(NucleusData, fila_id).data_json)
            from blueprints.cot_new import pestana_de
            assert d['ESTADO COTIZACION'] == 'Atendido' and pestana_de(d) == 'atendido'
            assert d['_CAJA_CHICA_SOLICITUD']['estado'] == 'DEPOSITADO'
    finally:
        with app.app_context():
            if sid:
                CajaChicaItem.query.filter_by(solicitud_id=sid).delete(synchronize_session=False)
                CajaChicaSolicitud.query.filter_by(id=sid).delete(synchronize_session=False)
            NucleusData.query.filter_by(id=fila_id).delete(synchronize_session=False)
            NucleusHistory.query.filter_by(key_value=key).delete(synchronize_session=False)
            db.session.commit()


def test_cotizacion_transito_deposita_monto_transito_y_sigue_a_transito(app, auth_client):
    key = 'TEST-CC-INT-T'
    with app.app_context():
        cot = Proyecto.query.filter_by(nombre='Cotizaciones').one()
        fila = NucleusData(proyecto_id=cot.id, key_value=key, data_json=json.dumps({
            'N° COTIZACION': key, 'CLIENTE': 'ENTEL', 'NOMBRE CLIENTE': 'Cliente Demo',
            'ESTADO COTIZACION': 'En Aprobación', 'NUMERO WO': 'CM-20261212-00000002',
            'NOMBRE SITE': 'SITE TRANSITO', 'MOTIVO': 'Servicio transito', 'TIPO DE GASTO': 'Refacturable',
            'TIPO DE COTIZACION': 'Acarreo', 'SUB TOTAL + FEE': '2400.00', 'ITEMS_JSON': '[]',
        }))
        db.session.add(fila); db.session.commit()
        cot_id, fila_id = cot.id, fila.id
    sid = None
    try:
        auth_client.get('/switch_project/%s' % cot_id)
        r = auth_client.post('/api/cotizacion/accion', headers={'X-Nucleus-Vista': 'cot-new'}, json={
            'key': key, 'accion': 'conformar_aprobacion', 'tipo_gasto_aprobacion': 'Tránsito',
            'monto_transito': '800', 'caja_chica': _datos_cc('Supervisor Transito'),
            'fecha_aprobacion': '2026-12-12 10:00:00',
        })
        assert r.status_code == 200, r.json
        sid = r.json['caja_chica']['id']
        with app.app_context():
            sol = db.session.get(CajaChicaSolicitud, sid)
            assert str(sol.total) == '800.00' and sol.estado == 'VALIDADO' and sol.proyecto == 'ENTEL'
        rd = auth_client.post('/api/caja-chica/%d/depositar' % sid, data={'monto': '800.00', 'foto': _foto()})
        assert rd.status_code == 200, rd.json
        with app.app_context():
            d = json.loads(db.session.get(NucleusData, fila_id).data_json)
            assert d['MONTO PAGADO'] == '800.00' and str(d['PROVISION']) == '160.00'
            assert d['OP_ESTADO'] == 'pdt_programar' and estado_operacion(d) == 'pdt_programar'
            assert d['ESTADO COTIZACION'] == 'Aprobado'
            from blueprints.cot_new import pestana_de
            assert pestana_de(d) == 'transito'
        # Transito sale de Caja Chica al depositar y sigue en Transito (o pasa a Proveedor / se anula).
        _archivar_solicitud(app, auth_client, sid)
        with app.app_context():
            d = json.loads(db.session.get(NucleusData, fila_id).data_json)
            from blueprints.cot_new import pestana_de
            assert d['ESTADO COTIZACION'] == 'Aprobado' and pestana_de(d) == 'transito'
            assert d['_CAJA_CHICA_SOLICITUD']['estado'] == 'ARCHIVADO'
    finally:
        with app.app_context():
            if sid:
                CajaChicaItem.query.filter_by(solicitud_id=sid).delete(synchronize_session=False)
                CajaChicaSolicitud.query.filter_by(id=sid).delete(synchronize_session=False)
            NucleusData.query.filter_by(id=fila_id).delete(synchronize_session=False)
            NucleusHistory.query.filter_by(key_value=key).delete(synchronize_session=False)
            db.session.commit()
