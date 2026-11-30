"""Un administrador devuelve a Sustentar una cotización con el sustento ya aprobado."""
import json
from db import db
from models import NucleusData
from test_sustento_por_wo import caso  # noqa: F401
from test_sustento_flujo_completo import _prep


def _accion(c, accion, **extra):
    return c.post('/api/cotizacion/accion', json={'key': 'COT-SUST-TEST', 'accion': accion, **extra})


def _aprobar(app, c, caso, wos):
    _prep(app, caso, wos); c.get('/switch_project/%s' % caso['cot'])
    wo = wos.split(',')[0].strip()
    assert c.post('/api/cotizacion/sustento/guardar', json={'key': 'COT-SUST-TEST', 'wo': wo,
                  'evidencia': {'_BITACORA_INICIO': 'Hecho'}}).status_code == 200
    r = _accion(c, 'aprobar_sustento'); assert r.status_code == 200, r.json
    assert _accion(c, 'revertir').status_code == 403  # aprobado: bloqueado
    return wo


def test_admin_reabre_sustento_aprobado_y_vuelve_a_editarse(app, auth_client, caso):
    for wos in ('WO-SUST-1', 'WO-NO-FLM'):
        wo = _aprobar(app, auth_client, caso, wos)
        r = _accion(auth_client, 'reabrir_sustento')
        assert r.status_code == 200, r.json
        assert r.json['pestania'] == 'sustentar'
        assert not r.json['newData'].get('_SUSTENTO_APROBADO')
        with app.app_context():
            wo_flm = json.loads(db.session.get(NucleusData, caso['ids'][0]).data_json)
            assert not wo_flm.get('_SUSTENTO_APROBADO_COT')
        # El sustento se puede editar y conserva lo que tenía
        r = auth_client.post('/api/cotizacion/sustento/wo', json={'key': 'COT-SUST-TEST', 'wo': wo,
                             'evidencia': {'_BITACORA_INICIO': 'Corregido'}})
        assert r.status_code == 200, r.json
        assert r.json['wo_data']['_BITACORA_INICIO'] == 'Corregido'


def test_solo_admin_y_solo_desde_atendido(app, auth_client, caso):
    from flask import session
    _prep(app, caso, 'WO-SUST-1'); auth_client.get('/switch_project/%s' % caso['cot'])
    r = _accion(auth_client, 'reabrir_sustento')  # está en Sustentar
    assert r.status_code == 409
    from blueprints.cotizacion import _reabrir_sustento
    with app.test_request_context():
        session['rol'] = 'gestor'
        assert _reabrir_sustento(None, None, {})[1] == 403


def test_bloqueo_explica_motivo_y_admin_repone_en_sustentar(app, auth_client, caso):
    """La ficha avisa por qué está en solo lectura y el admin la repara."""
    _aprobar(app, auth_client, caso, 'WO-SUST-1')
    g = auth_client.get('/api/cotizacion/sustento?key=COT-SUST-TEST').json
    assert g['sustento_aprobado'] is True
    assert g['wos'][0]['bloqueo']['motivo'] == 'aprobado'
    # Estado inconsistente: en Sustentar pero con la marca de aprobado.
    with app.app_context():
        fila = NucleusData.query.filter_by(proyecto_id=caso['cot'], key_value='COT-SUST-TEST').one()
        d = json.loads(fila.data_json); d['ESTADO COTIZACION'] = 'Aprobado'
        fila.data_json = json.dumps(d); db.session.commit()
    r = _accion(auth_client, 'reabrir_sustento')
    assert r.status_code == 200, r.json
    assert not r.json['newData'].get('_SUSTENTO_APROBADO')
    g = auth_client.get('/api/cotizacion/sustento?key=COT-SUST-TEST').json
    assert g['sustento_aprobado'] is False and not g['wos'][0]['bloqueado']


def test_otra_cotizacion_aprobada_no_bloquea_mis_fotos(app, auth_client, caso):
    """Un WO aprobado en otra cotización se puede sustentar aparte."""
    from test_sustento_por_wo import foto
    from test_sustento_flujo_completo import ITEMS
    _aprobar(app, auth_client, caso, 'WO-SUST-1')
    with app.app_context():
        otra = NucleusData(proyecto_id=caso['cot'], key_value='COT-SUST-B',
                           data_json=json.dumps({'CLIENTE': 'CLARO', 'ESTADO COTIZACION': 'Aprobado',
                                                 'NUMERO WO': 'WO-SUST-1', 'ITEMS_JSON': ITEMS}))
        db.session.add(otra); db.session.commit(); otra_id = otra.id
    try:
        auth_client.get('/switch_project/%s' % caso['cot'])
        g = auth_client.get('/api/cotizacion/sustento?key=COT-SUST-B').json
        assert g['wos'][0]['bloqueado'] is False
        assert g['wos'][0]['bloqueo'] == {'motivo': 'otra_cotizacion', 'cotizacion': 'COT-SUST-TEST'}
        item = g['items'][0]['key']
        r = auth_client.post('/api/cotizacion/sustento/item-foto', data={'key': 'COT-SUST-B', 'wo': 'WO-SUST-1',
                             'item_key': item, 'phase': 'before', 'foto': (foto(), 'b.png')})
        assert r.status_code == 200, r.json
        assert len(r.json['photos']) == 1
        r = auth_client.post('/api/cotizacion/sustento/wo', json={'key': 'COT-SUST-B', 'wo': 'WO-SUST-1',
                             'evidencia': {'_BITACORA_INICIO': 'Texto de la 539'}})
        assert r.status_code == 200, r.json
        # La cotización que aprobó el WO sigue aprobada y bloqueada.
        aprobada = auth_client.get('/api/cotizacion/sustento?key=COT-SUST-TEST').json
        assert aprobada['sustento_aprobado'] is True and aprobada['wos'][0]['bloqueado'] is True
    finally:
        with app.app_context():
            db.session.delete(db.session.get(NucleusData, otra_id)); db.session.commit()


