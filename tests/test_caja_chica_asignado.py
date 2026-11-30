"""Caja Chica: el asignado (depositante) también pide, con proyecto Caja Chica o Compras, y se aprueba a sí mismo."""
import re

import pytest

from db import db
from models import CajaChicaSolicitud


@pytest.fixture
def asignado(app, auth_client):
    from services import caja_chica as cc
    with auth_client.session_transaction() as s:
        uid = s['user_id']
    with app.app_context():
        cc.marcar_depositante(uid, True)
        db.session.commit()
    yield auth_client, uid
    with app.app_context():
        cc.marcar_depositante(uid, False)
        CajaChicaSolicitud.query.filter_by(documento=f'USR-{uid}').delete()
        db.session.execute(db.text('DELETE FROM caja_chica_items WHERE solicitud_id NOT IN (SELECT id FROM caja_chica_solicitudes)'))
        db.session.commit()
    with auth_client.session_transaction() as s:
        s.pop('cc_asignado', None)


def test_boton_mas_solo_para_asignados(app, auth_client, cambiar_rol):
    # Zeno y suport también pueden pedir (ver test_caja_chica_solicitar_roles); otro rol sin marca de depositante no.
    cambiar_rol(auth_client, 'supervisor')
    html = auth_client.get('/caja-chica/').get_data(as_text=True)
    assert 'id="cc-solicitar"' not in html
    assert auth_client.get('/caja-chica/solicitar').status_code == 403


def test_asignado_pide_compras_y_queda_aprobado(app, asignado):
    cli, uid = asignado
    assert 'id="cc-solicitar"' in cli.get('/caja-chica/').get_data(as_text=True)
    r = cli.get('/caja-chica/solicitar')
    assert r.status_code == 302 and '/form-pruebas/caja-chica?solicitar=1' in r.headers['Location']
    pagina = cli.get('/form-pruebas/caja-chica').get_data(as_text=True)
    assert 'Datos del solicitante' in pagina and 'value="COMPRAS"' in pagina and 'value="CLARO"' not in pagina
    token = re.search(r'id="csrf" type="hidden" value="([^"]+)"', pagina).group(1)
    datos = cli.get('/form-pruebas/caja-chica/datos').json
    assert datos['asignado'] is True and datos['proyectos'] == ['CAJA CHICA', 'COMPRAS']
    concepto = next(c['nombre'] for c in datos['catalogo'] if c['proyectos'].get('COMPRAS'))
    cuerpo = {'motivo': 'Útiles de oficina', 'banco': 'BCP', 'cuenta': '00123456789012345678',
              'items': [{'tipo_gasto': concepto, 'monto': '120'}]}
    # Un proyecto FLM no se acepta para el asignado.
    r = cli.post('/form-pruebas/caja-chica/solicitar', headers={'X-CSRF-Token': token}, json=dict(cuerpo, proyecto='CLARO'))
    assert r.status_code == 400 and 'Caja Chica o Compras' in r.json['error']
    r = cli.post('/form-pruebas/caja-chica/solicitar', headers={'X-CSRF-Token': token}, json=dict(cuerpo, proyecto='COMPRAS'))
    assert r.status_code == 200, r.json
    sol = r.json['solicitud']
    assert sol['proyecto'] == 'COMPRAS' and sol['estado'] == 'VALIDADO'
    assert sol['formulario']['site'] == 'NO APLICA' and sol['formulario']['wo'] == 'NO APLICA'  # no va a un site
    with app.app_context():
        guardada = db.session.get(CajaChicaSolicitud, sol['id'])
        assert guardada.documento == f'USR-{uid}' and guardada.validado_por == guardada.tecnico
    # Aparece en sus solicitudes del portal.
    assert any(s['id'] == sol['id'] for s in cli.get('/form-pruebas/caja-chica/datos').json['solicitudes'])
