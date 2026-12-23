"""Regularización: cotizaciones antiguas (01/11–15/12) pasan a Depósito en Caja Chica."""
import io
import json
from datetime import datetime

from PIL import Image

from db import db
from models import CajaChicaItem, CajaChicaSolicitud, NucleusData, NucleusHistory, Proyecto
from services import caja_chica as cc
from services import regularizacion as reg


def _foto():
    b = io.BytesIO(); Image.new('RGB', (20, 20), (30, 120, 60)).save(b, 'PNG'); b.seek(0)
    return (b, 'voucher.png')


def _crear_cotizacion(pid, key, datos):
    fila = NucleusData(proyecto_id=pid, key_value=key, data_json=json.dumps(datos, ensure_ascii=False))
    db.session.add(fila); db.session.commit()
    return fila.id


def test_regularizacion_envia_antiguas_a_caja_chica_y_cierra_al_depositar(app, auth_client):
    with app.app_context():
        cot = Proyecto.query.filter_by(nombre='Cotizaciones').one()
        ids = {}
        for key, fecha, tipo, estado, extra in (
            ('TEST-REGC-OLD', '2026-11-20', 'Caja Chica', 'Aprobado', {}),
            ('TEST-REGC-TRA', '2026-12-10', 'Tránsito', 'Aprobado', {'MONTO TRANSITO': '800.00'}),
            ('TEST-REGC-PRE', '2026-10-30', 'Caja Chica', 'Aprobado', {}),
            ('TEST-REGC-PAY', '2026-11-20', 'Caja Chica', 'Aprobado', {'FECHA PAGO': '2026-11-21 10:00:00'}),
            ('TEST-REGC-NOA', '2026-11-25', 'Caja Chica', 'En Aprobaci?n', {'FECHA APROBACION': ''}),
        ):
            d = {
                'N° COTIZACION': key, 'FECHA': fecha, 'CLIENTE': 'CLARO', 'NOMBRE CLIENTE': 'Cliente Demo',
                'NOMBRE SITE': 'SITE REG', 'NUMERO WO': 'CM-20261120-00000001', 'MOTIVO': 'Servicio antiguo',
                'TIPO DE GASTO': 'Refacturable', 'TIPO DE COTIZACION': 'Acarreo', 'ESTADO COTIZACION': estado,
                'TIPO GASTO APROBACION': tipo, 'FECHA APROBACION': '2026-11-21 09:00:00',
                'SUB TOTAL + FEE': '945.00', 'ITEMS_JSON': '[]', **extra,
            }
            ids[key] = _crear_cotizacion(cot.id, key, d)
        resultado = reg.enviar_cotizaciones_a_caja_chica(usuario='zeno')
        assert resultado['creados'] == 2 and not resultado['errores'], resultado
        # segunda pasada no duplica
        otra = reg.enviar_cotizaciones_a_caja_chica(usuario='zeno')
        assert otra['creados'] == 0, otra
        sids = []
        for key in ('TEST-REGC-OLD', 'TEST-REGC-TRA'):
            d = json.loads(db.session.get(NucleusData, ids[key]).data_json)
            vinculo = d.get('_CAJA_CHICA_SOLICITUD')
            assert vinculo and vinculo.get('id') and vinculo.get('codigo')
            sol = db.session.get(CajaChicaSolicitud, vinculo['id'])
            sids.append(sol.id)
            assert sol.estado == 'VALIDADO' and sol.proyecto == 'CLARO'
            assert sol.items and sol.items[0].monto > 0
            if key == 'TEST-REGC-TRA':
                assert str(sol.total) == '800.00'
        for key in ('TEST-REGC-PRE', 'TEST-REGC-PAY', 'TEST-REGC-NOA'):
            d = json.loads(db.session.get(NucleusData, ids[key]).data_json)
            assert not d.get('_CAJA_CHICA_SOLICITUD')
        cot_id = cot.id
    try:
        auth_client.get('/switch_project/%s' % cot_id)
        sid = sids[0]
        rd = auth_client.post('/api/caja-chica/%d/depositar' % sid,
                              data={'monto': '945.00', 'foto': _foto()})
        assert rd.status_code == 200, rd.json
        with app.app_context():
            sol = db.session.get(CajaChicaSolicitud, sid)
            assert sol.estado == 'ARCHIVADO'
            d = json.loads(db.session.get(NucleusData, ids['TEST-REGC-OLD']).data_json)
            assert d['FECHA PAGO'] and d['FOTO PAGO'].startswith('/api/caja-chica/deposito/%d/' % sid)
            assert d['OP_ESTADO'] == 'pdt_programar'
            from blueprints.cot_new import pestana_de
            assert d['ESTADO COTIZACION'] == 'Atendido' and pestana_de(d) == 'atendido'
            assert d['_CAJA_CHICA_SOLICITUD']['estado'] == 'ARCHIVADO'
    finally:
        with app.app_context():
            for sid in sids or []:
                CajaChicaItem.query.filter_by(solicitud_id=sid).delete(synchronize_session=False)
                CajaChicaSolicitud.query.filter_by(id=sid).delete(synchronize_session=False)
            # limpiar tambien solicitudes creadas por la segunda pasada si el test falló antes
            CajaChicaSolicitud.query.filter(CajaChicaSolicitud.historial.like('%TEST-REGC-%')).delete(synchronize_session=False)
            NucleusData.query.filter(NucleusData.id.in_(list(ids.values()))).delete(synchronize_session=False)
            NucleusHistory.query.filter(NucleusHistory.key_value.like('TEST-REGC-%')).delete(synchronize_session=False)
            db.session.commit()


def test_regularizacion_vincula_solicitud_existente_con_foto_y_avanza(app):
    """Si Caja Chica ya tenía una solicitud con foto de depósito, al vincularla en
    regularización la cotización copia el pago y avanza a Atendido (o Tránsito)."""
    with app.app_context():
        cot = Proyecto.query.filter_by(nombre='Cotizaciones').one()
        key = 'TEST-REGLINK-EXIST'
        datos = {
            'N° COTIZACION': key, 'FECHA': '2026-11-20', 'CLIENTE': 'CLARO', 'NOMBRE CLIENTE': 'Cliente Demo',
            'NOMBRE SITE': 'SITE VINCULADO', 'NUMERO WO': 'CM-20261120-00000002', 'MOTIVO': 'Servicio ya depositado',
            'TIPO DE GASTO': 'Gasto Cobra', 'TIPO DE COTIZACION': 'Acarreo', 'ESTADO COTIZACION': 'Aprobado',
            'TIPO GASTO APROBACION': 'Caja Chica', 'FECHA APROBACION': '2026-11-21 09:00:00',
            'SUB TOTAL + FEE': '100.00', 'ITEMS_JSON': '[]',
        }
        rid = _crear_cotizacion(cot.id, key, datos)
        sol = cc.preparar_regularizacion_desde_cotizacion(key, datos, 'Regularizacion')
        sol.estado = 'ARCHIVADO'
        sol.depositado_en = datetime(2026, 11, 22, 15, 30)
        sol.archivado_en = datetime(2026, 11, 22, 16, 0)
        sol.deposito_monto = sol.total
        sol.deposito_foto = 'foto-deposito.jpg'
        sol.depositado_por = 'zeno'
        db.session.add(sol)
        db.session.commit()
        sid = sol.id
    try:
        resultado = reg.enviar_cotizaciones_a_caja_chica(usuario='zeno')
        assert resultado['vinculados'] >= 1 and not resultado['errores'], resultado
        with app.app_context():
            guardado = json.loads(db.session.get(NucleusData, rid).data_json)
            assert guardado.get('FECHA PAGO') == '2026-11-22 10:30:00'
            assert guardado.get('FOTO PAGO', '').endswith('/api/caja-chica/deposito/%d/foto-deposito.jpg' % sid)
            assert guardado['ESTADO COTIZACION'] == 'Atendido'
            assert guardado['_CAJA_CHICA_SOLICITUD']['id'] == sid
            assert guardado['_CAJA_CHICA_SOLICITUD']['estado'] == 'ARCHIVADO'
            assert any(m.get('accion') == 'depositar caja chica' for m in guardado.get('_MOVIMIENTOS_PAGO', []))
    finally:
        with app.app_context():
            CajaChicaItem.query.filter_by(solicitud_id=sid).delete(synchronize_session=False)
            CajaChicaSolicitud.query.filter_by(id=sid).delete(synchronize_session=False)
            NucleusData.query.filter_by(id=rid).delete(synchronize_session=False)
            NucleusHistory.query.filter_by(key_value=key).delete(synchronize_session=False)
            db.session.commit()
