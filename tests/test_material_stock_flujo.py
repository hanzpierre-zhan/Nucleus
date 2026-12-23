"""Flujo completo de Material: ingreso → entrega/mini-stock → pedido → liquidación y validación."""
import io
import json
import time

from PIL import Image

from db import db
from models import MaterialMovimiento, NucleusData, Proyecto


def _foto():
    salida = io.BytesIO()
    Image.new('RGB', (20, 20), (30, 120, 60)).save(salida, 'PNG')
    salida.seek(0)
    return salida


def _csrf(client):
    with client.session_transaction() as s:
        return s.get('material_csrf')


def test_editar_y_eliminar_ingreso_material(app, auth_client):
    from services import material as mat

    auth_client.get('/material/?tab=stock')
    r = auth_client.post('/material/guardar', data={
        'csrf': _csrf(auth_client), 'accion': 'stock', 'fecha': '2026-12-20',
        'guia': 'G-EDIT', 'oc': 'OC-EDIT',
        'materiales': json.dumps([{'material': 'MAT060', 'cantidad': '5'}]),
    })
    assert r.status_code == 302
    with app.app_context():
        fila = MaterialMovimiento.query.filter_by(
            tipo='INGRESO', material_codigo='MAT060', guia='G-EDIT').one()
        ident = fila.id
    try:
        # Eliminar el ingreso.
        r = auth_client.post(f'/material/ingreso/{ident}/eliminar', data={'csrf': _csrf(auth_client)})
        assert r.status_code == 302
        with app.app_context():
            assert db.session.get(MaterialMovimiento, ident) is None

        # Ingreso ya entregado: no se puede eliminar.
        auth_client.post('/material/guardar', data={
            'csrf': _csrf(auth_client), 'accion': 'stock', 'fecha': '2026-12-20',
            'guia': 'G-LOCK', 'oc': 'OC-LOCK',
            'materiales': json.dumps([{'material': 'MAT061', 'cantidad': '5'}]),
        })
        with app.app_context():
            fila = MaterialMovimiento.query.filter_by(
                tipo='INGRESO', material_codigo='MAT061', guia='G-LOCK').one()
            ident2 = fila.id
            dataper = Proyecto.query.filter_by(nombre='Dataper').one()
            db.session.add(NucleusData(proyecto_id=dataper.id, key_value='MAT-EDIT-TEC',
                                       data_json=json.dumps({'DOCUMENTO': '99887755', 'TECNICO': 'TEC EDIT',
                                                             'ESTADO': 'ACTIVO', 'PROYECTO': 'ENTEL'})))
            db.session.commit()
        r = auth_client.post('/material/guardar', data={
            'csrf': _csrf(auth_client), 'accion': 'entrega', 'fecha': '2026-12-20',
            'tecnico': '99887755',
            'materiales': json.dumps([{'material': 'MAT061', 'cantidad': '4'}]),
        })
        assert r.status_code == 302
        r = auth_client.post(f'/material/ingreso/{ident2}/eliminar', data={'csrf': _csrf(auth_client)})
        assert r.status_code == 302 and 'error=' in r.headers['Location']
        with app.app_context():
            assert db.session.get(MaterialMovimiento, ident2) is not None
    finally:
        with app.app_context():
            MaterialMovimiento.query.filter(
                (MaterialMovimiento.material_codigo.in_(['MAT060', 'MAT061'])) |
                (MaterialMovimiento.tecnico_documento == '99887755')).delete(synchronize_session=False)
            db.session.query(NucleusData).filter(NucleusData.key_value == 'MAT-EDIT-TEC').delete(synchronize_session=False)
            db.session.commit()


def test_flujo_completo_material(app, auth_client):
    from services import material as mat
    from services import formularios_prueba as piloto

    documento = '99887766'
    with app.app_context():
        dataper = Proyecto.query.filter_by(nombre='Dataper').one()
        persona = NucleusData(proyecto_id=dataper.id, key_value='MAT-FLOW-TEC',
                              data_json=json.dumps({'DOCUMENTO': documento, 'TECNICO': 'TECNICO FLUJO',
                                                    'ESTADO': 'ACTIVO', 'PROYECTO': 'ENTEL'}))
        db.session.add(persona)
        db.session.commit()
        persona_id = persona.id
    movil = app.test_client()
    try:
        auth_client.get('/material/?tab=stock')
        r = auth_client.post('/material/guardar', data={
            'csrf': _csrf(auth_client), 'accion': 'stock', 'fecha': '2026-12-20',
            'guia': 'G-FLOW', 'oc': 'OC-FLOW',
            'materiales': json.dumps([{'material': 'MAT050', 'cantidad': '10'}]),
        })
        assert r.status_code == 302
        with app.app_context():
            saldo = next(s for s in mat.stock_almacen() if s['codigo'] == 'MAT050')
            assert saldo['ingresado'] >= 10 and saldo['disponible'] >= 10

        # Asignar 4 unidades al técnico (pasa a su mini-stock).
        r = auth_client.post('/material/guardar', data={
            'csrf': _csrf(auth_client), 'accion': 'entrega', 'fecha': '2026-12-20',
            'tecnico': documento, 'nota': 'Trabajo en site',
            'materiales': json.dumps([{'material': 'MAT050', 'cantidad': '4'}]),
        })
        assert r.status_code == 302
        with app.app_context():
            saldo = next(s for s in mat.stock_almacen() if s['codigo'] == 'MAT050')
            mini = next(s for s in mat.stock_tecnico(documento) if s['codigo'] == 'MAT050')
            assert saldo['entregado'] >= 4
            assert mini['entregado'] == 4 and mini['disponible'] == 4

        # El técnico entra al portal mobile (mini-stock).
        with movil.session_transaction() as s:
            s.update(form_documento=documento, form_personal_id=persona_id,
                     form_debe_cambiar=False, form_login_at=time.time(), form_csrf='tok-flow')
        assert movil.get('/mobile/material/liquidacion').status_code == 200
        pag = movil.get('/mobile/material/stock')
        assert pag.status_code == 200 and b'MAT050' in pag.data and b'Disponible' in pag.data

        # No puede liquidar más de lo que tiene en su mini-stock.
        exceso = movil.post('/mobile/material', headers={'X-Ubicacion': '-12.0464,-77.0428,12'}, data={
            'csrf': 'tok-flow', 'fecha': '2026-12-20', 'tipo_mtto': 'CM', 'site': 'SITE-FLOW',
            'items': json.dumps([{'material': 'MAT050', 'cantidad': '5'}]),
            'foto_0': (_foto(), 'foto.png'),
        }, content_type='multipart/form-data')
        assert exceso.status_code == 400 and 'No tienes stock suficiente' in exceso.json['error']

        r = movil.post('/mobile/material', headers={'X-Ubicacion': '-12.0464,-77.0428,12'}, data={
            'csrf': 'tok-flow', 'fecha': '2026-12-20', 'tipo_mtto': 'CM', 'site': 'SITE-FLOW',
            'items': json.dumps([{'material': 'MAT050', 'cantidad': '2'}]),
            'foto_0': (_foto(), 'foto.png'),
        }, content_type='multipart/form-data')
        assert r.status_code == 200 and r.json['success'], r.json
        with app.app_context():
            mini = next(s for s in mat.stock_tecnico(documento) if s['codigo'] == 'MAT050')
            assert mini['en_bandeja'] == 2 and mini['disponible'] == 2
            fila = MaterialMovimiento.query.filter_by(tipo='LIQUIDACION', tecnico_documento=documento).order_by(
                MaterialMovimiento.id.desc()).first()
            fila_id = fila.id
            assert fila.estado == 'BANDEJA' and fila.material_codigo == 'MAT050'

        # La gestora rechaza y devuelve saldo al mini-stock.
        r = auth_client.post('/material/rechazar', data={
            'csrf': _csrf(auth_client), 'ids': str(fila_id), 'motivo': 'Foto no corresponde al site'})
        assert r.status_code == 302
        with app.app_context():
            fila = db.session.get(MaterialMovimiento, fila_id)
            assert fila.estado == 'RECHAZADO' and 'Foto' in fila.nota
            mini = next(s for s in mat.stock_tecnico(documento) if s['codigo'] == 'MAT050')
            assert mini['disponible'] == 4 and mini['en_bandeja'] == 0

        # Técnico vuelve a liquidar 2 y la gestora valida.
        r = movil.post('/mobile/material', headers={'X-Ubicacion': '-12.0464,-77.0428,12'}, data={
            'csrf': 'tok-flow', 'fecha': '2026-12-21', 'tipo_mtto': 'CM', 'site': 'SITE-FLOW',
            'items': json.dumps([{'material': 'MAT050', 'cantidad': '2'}]),
            'foto_0': (_foto(), 'foto.png'),
        }, content_type='multipart/form-data')
        assert r.status_code == 200 and r.json['success'], r.json
        with app.app_context():
            fila_id = MaterialMovimiento.query.filter_by(
                tipo='LIQUIDACION', tecnico_documento=documento, estado='BANDEJA').order_by(
                MaterialMovimiento.id.desc()).first().id
        r = auth_client.post('/material/validar', data={'csrf': _csrf(auth_client), 'ids': str(fila_id)})
        assert r.status_code == 302
        with app.app_context():
            assert db.session.get(MaterialMovimiento, fila_id).estado == 'LIQUIDADO'
            mini = next(s for s in mat.stock_tecnico(documento) if s['codigo'] == 'MAT050')
            assert mini['liquidado'] == 2 and mini['disponible'] == 2

        # Pedido de material del técnico → entregado por la gestora.
        r = movil.post('/mobile/material/pedido', headers={'X-Ubicacion': '-12.0464,-77.0428,12'}, data={
            'csrf': 'tok-flow', 'fecha': '2026-12-21', 'site': 'SITE-FLOW', 'nota': 'Falta repuesto',
            'items': json.dumps([{'material': 'MAT050', 'cantidad': '3'}]),
        })
        assert r.status_code == 200 and r.json['success'], r.json
        with app.app_context():
            pedido_id = MaterialMovimiento.query.filter_by(
                tipo='PEDIDO', tecnico_documento=documento, estado='PENDIENTE').first().id
            antes = next(s for s in mat.stock_almacen() if s['codigo'] == 'MAT050')['disponible']
        r = auth_client.post('/material/pedido/entregar', data={
            'csrf': _csrf(auth_client), 'ids': str(pedido_id)})
        assert r.status_code == 302
        with app.app_context():
            pedido = db.session.get(MaterialMovimiento, pedido_id)
            assert pedido.estado == 'ENTREGADO'
            mini = next(s for s in mat.stock_tecnico(documento) if s['codigo'] == 'MAT050')
            assert mini['entregado'] == 7 and mini['disponible'] == 5
            despues = next(s for s in mat.stock_almacen() if s['codigo'] == 'MAT050')['disponible']
            assert despues == antes - 3
            # Todas las pestañas responden para la gestora.
            for tab in ('bandeja', 'liquidado', 'stock', 'entregas', 'pedidos'):
                assert auth_client.get('/material/?tab=' + tab).status_code == 200
    finally:
        with app.app_context():
            MaterialMovimiento.query.filter(
                (MaterialMovimiento.tecnico_documento == documento) |
                (MaterialMovimiento.guia == 'G-FLOW') |
                (MaterialMovimiento.material_codigo == 'MAT050')).delete(synchronize_session=False)
            NucleusData.query.filter_by(id=persona_id).delete(synchronize_session=False)
            db.session.commit()
