"""Nucleus Mobile: quien no tiene cargo en Dataper ve una ventana para elegirlo, que nunca lo deja trabado."""
import json
import re

import pytest

from db import db
from models import ClaveTecnico, NucleusData, Proyecto

DOC = '55556666'


@pytest.fixture
def sin_cargo(app, monkeypatch, tmp_path):
    from werkzeug.security import generate_password_hash
    monkeypatch.setitem(app.config, 'FORM_PRUEBAS_DIR', str(tmp_path / 'formularios'))
    monkeypatch.setitem(app.config, 'FORM_PRUEBAS_ENABLED', True)
    with app.app_context():
        pid = Proyecto.query.filter_by(nombre='Dataper').one().id
        fila = NucleusData(proyecto_id=pid, key_value=DOC, data_json=json.dumps(
            {'DOCUMENTO': DOC, 'TECNICO': 'PERSONA SIN CARGO', 'ESTADO': 'ACTIVO', 'PROYECTO': 'FLM - ENTEL', 'CARGO': 'ENCARGADO'}))
        db.session.add_all([fila, ClaveTecnico(documento=DOC, clave_hash=generate_password_hash('Clave-123'))])
        db.session.commit()
        rid = fila.id
    cliente = app.test_client()
    token = re.search(rb'id="csrf" type="hidden" value="([^"]+)"', cliente.get('/form-pruebas/').data).group(1).decode()
    assert cliente.post('/form-pruebas/ingresar', json={'documento': DOC, 'clave': 'Clave-123'}, headers={'X-CSRF-Token': token}).status_code == 200
    with cliente.session_transaction() as s:
        token = s['form_csrf']
    yield cliente, {'X-CSRF-Token': token}, rid
    with app.app_context():
        NucleusData.query.filter_by(id=rid).delete()
        ClaveTecnico.query.filter_by(documento=DOC).delete()
        db.session.commit()


def test_ventana_de_cargo_mas_tarde_y_guardar(app, sin_cargo):
    cli, h, rid = sin_cargo
    assert b'id="cargo-movil"' in cli.get('/form-pruebas/').data
    # "Más tarde": no vuelve a salir en esta sesión y no pide ubicación.
    assert cli.post('/form-pruebas/cargo', json={'mas_tarde': True}, headers=h).status_code == 200
    assert b'id="cargo-movil"' not in cli.get('/form-pruebas/').data
    # Solo cargos de la lista (Supervisor lo asigna la gestión).
    r = cli.post('/form-pruebas/cargo', json={'cargo': 'SUPERVISOR'}, headers=h)
    assert r.status_code == 400 and 'lista' in r.json['error']
    assert cli.post('/form-pruebas/cargo', json={'cargo': 'TÉCNICO JUNIOR'}, headers=h).status_code == 200
    with app.app_context():
        assert json.loads(db.session.get(NucleusData, rid).data_json)['CARGO'] == 'TÉCNICO JUNIOR'


def test_con_cargo_no_sale_la_ventana(app, sin_cargo):
    cli, h, rid = sin_cargo
    with app.app_context():
        fila = db.session.get(NucleusData, rid)
        datos = json.loads(fila.data_json); datos['CARGO'] = 'ADMINISTRATIVO'; fila.data_json = json.dumps(datos)
        db.session.commit()
    assert b'id="cargo-movil"' not in cli.get('/form-pruebas/').data
