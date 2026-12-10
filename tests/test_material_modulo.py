# -*- coding: utf-8 -*-
"""Módulo Material: catálogo MP, bandeja, liquidados, requerimientos e ingresos."""
from db import db
from models import MaterialMovimiento, NucleusData, Proyecto


def _csrf(client):
    with client.session_transaction() as sesion:
        return sesion.get('material_csrf')


def _tecnico_prueba(app):
    """Técnico ACTIVO de Dataper para registrar movimientos en las pruebas."""
    import json

    proyecto = Proyecto.query.filter_by(nombre='Dataper').first()
    fila = NucleusData(proyecto_id=proyecto.id, key_value='MAT-TEST-1',
                       data_json=json.dumps({'TECNICO': 'TECNICO PRUEBA', 'DOCUMENTO': '99999999',
                                             'ESTADO': 'ACTIVO', 'PROYECTO': 'ENTEL'}))
    db.session.add(fila)
    db.session.commit()
    return '99999999'


def test_catalogo_material_se_carga_al_arrancar(app):
    with app.app_context():
        proyecto = Proyecto.query.filter_by(nombre='Material').first()
        assert proyecto is not None
        codigos = {fila.key_value for fila in NucleusData.query.filter_by(proyecto_id=proyecto.id)}
        assert {'MAT001', 'MAT002', 'MAT200'} <= codigos
        assert len(codigos) >= 200


def test_pagina_material_muestra_las_pestanas(app, auth_client):
    respuesta = auth_client.get('/material/')
    assert respuesta.status_code == 200
    texto = respuesta.data.decode('utf-8')
    for nombre in ('Bandeja', 'Liquidado', 'Requerimiento', 'Ingreso'):
        assert nombre in texto
    assert 'Declarar material' in texto


def test_ingreso_material_acepta_tecnico_libre(app, auth_client):
    auth_client.get('/material/?tab=ingreso')
    respuesta = auth_client.post('/material/guardar', data={
        'csrf': _csrf(auth_client), 'accion': 'ingreso', 'fecha': '2026-12-10',
        'guia': 'G-100', 'oc': 'OC-100', 'tecnico_nombre': 'ALMACEN01',
        'material': 'MAT001', 'cantidad': '2',
    })
    assert respuesta.status_code == 302
    with app.app_context():
        fila = MaterialMovimiento.query.filter_by(guia='G-100').first()
        assert fila is not None
        assert fila.tipo == 'INGRESO'
        assert fila.estado == 'REGISTRADO'
        assert fila.tecnico_nombre == 'ALMACEN01'
        assert fila.material_codigo == 'MAT001'
        assert fila.cantidad == 2


def test_liquidacion_sin_foto_no_se_guarda(app, auth_client):
    auth_client.get('/material/?tab=bandeja')
    with app.app_context():
        antes = MaterialMovimiento.query.filter_by(tipo='LIQUIDACION').count()
    respuesta = auth_client.post('/material/guardar', data={
        'csrf': _csrf(auth_client), 'accion': 'liquidacion', 'fecha': '2026-12-10',
        'tipo_mtto': 'CM', 'site': 'SITE-PRUEBA', 'tecnico': 'no-existe',
        'material': 'MAT001', 'cantidad': '1',
    })
    assert respuesta.status_code == 302
    with app.app_context():
        assert MaterialMovimiento.query.filter_by(tipo='LIQUIDACION').count() == antes


def test_requerimiento_entra_pendiente_y_se_atiende(app, auth_client):
    with app.app_context():
        documento = _tecnico_prueba(app)
    auth_client.get('/material/?tab=requerimiento')
    respuesta = auth_client.post('/material/guardar', data={
        'csrf': _csrf(auth_client), 'accion': 'requerimiento', 'fecha': '2026-12-10',
        'tipo_mtto': 'PM', 'site': 'SITE-REQ', 'tecnico': documento,
        'material': 'MAT002', 'cantidad': '3',
    })
    assert respuesta.status_code == 302
    with app.app_context():
        fila = MaterialMovimiento.query.filter_by(site='SITE-REQ').first()
        assert fila is not None and fila.tipo == 'REQUERIMIENTO' and fila.estado == 'PENDIENTE'
        ident = fila.id
    respuesta = auth_client.post('/material/atender', data={'csrf': _csrf(auth_client), 'ids': str(ident)})
    assert respuesta.status_code == 302
    with app.app_context():
        assert db.session.get(MaterialMovimiento, ident).estado == 'ATENDIDO'


def test_bandeja_pasa_a_liquidado_y_vuelve(app, auth_client):
    from datetime import date

    with app.app_context():
        fila = MaterialMovimiento(tipo='LIQUIDACION', fecha=date(2026, 12, 10), proyecto='ENTEL',
                                 tipo_mtto='CM', site='SITE-VAL', tecnico_nombre='TECNICO PRUEBA',
                                 tecnico_documento='99999999', material_codigo='MAT003',
                                 material_descripcion='Pintura', unidad='PZA', cantidad=1,
                                 estado='BANDEJA')
        db.session.add(fila)
        db.session.commit()
        ident = fila.id
    auth_client.get('/material/?tab=bandeja')
    respuesta = auth_client.post('/material/validar', data={'csrf': _csrf(auth_client), 'ids': str(ident)})
    assert respuesta.status_code == 302
    with app.app_context():
        fila = db.session.get(MaterialMovimiento, ident)
        assert fila.estado == 'LIQUIDADO'
        assert fila.validado_por
    respuesta = auth_client.post('/material/devolver', data={'csrf': _csrf(auth_client), 'ids': str(ident)})
    assert respuesta.status_code == 302
    with app.app_context():
        assert db.session.get(MaterialMovimiento, ident).estado == 'BANDEJA'


def test_declarar_material_lo_agrega_al_catalogo(app, auth_client):
    auth_client.get('/material/')
    respuesta = auth_client.post('/material/guardar', data={
        'csrf': _csrf(auth_client), 'accion': 'declarar', 'tab': 'bandeja',
        'codigo': 'MATTEST1', 'descripcion': 'Material de prueba automatizada',
        'tipo': 'Consumible', 'unidad': 'UND', 'proyecto': 'FLM - ENTEL',
    })
    assert respuesta.status_code == 302
    with app.app_context():
        proyecto = Proyecto.query.filter_by(nombre='Material').first()
        fila = NucleusData.query.filter_by(proyecto_id=proyecto.id, key_value='MATTEST1').first()
        assert fila is not None
