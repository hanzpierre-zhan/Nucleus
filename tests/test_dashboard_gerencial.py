import json
from datetime import datetime

from db import db
from models import AccesoProyecto, NucleusData, Proyecto, RefacturableDetalle
from services.dashboard_gerencial import resumen


def test_analytics_abre_gerencial(auth_client):
    # Desde el 27/11/2026 /analytics abre el dashboard de Cotizaciones; Gerencial sigue en su ruta.
    assert auth_client.get('/analytics', follow_redirects=True).request.path == '/analytics/cotizaciones'
    response = auth_client.get('/analytics/gerencial')
    # Vista nueva: operación FLM, plata en la calle y alertas; la anterior sigue en ?vista=clasica.
    assert 'Alertas para gestionar hoy' in response.text and 'vista=clasica' in response.text
    response = auth_client.get('/analytics/gerencial?vista=clasica')
    assert 'Total depositado' in response.text
    assert 'Falta rendir' in response.text
    assert 'Evolución de depósitos' in response.text
    assert 'Montos por proyecto' in response.text
    assert 'id="dg-desde"' in response.text
    assert 'id="dg-hasta"' in response.text
    assert 'value="semana" selected' in response.text


def test_supervisor_abre_gerencial_con_piloto_activo(app, auth_client, cambiar_rol, monkeypatch):
    monkeypatch.setitem(app.config, 'FORM_PRUEBAS_ENABLED', True)
    cambiar_rol(auth_client, 'supervisor')
    respuesta = auth_client.get('/analytics/gerencial')
    assert respuesta.status_code == 200
    # Las solicitudes del portal llegan a Caja Chica: ya no hay bandeja "Validación · Pruebas".
    assert 'Validación · Pruebas' not in respuesta.text


def test_gerencial_cruza_carteras_y_respeta_restricciones(app, auth_client):
    with auth_client.session_transaction() as session:
        usuario = session['user_id']
    with app.app_context():
        proyectos = Proyecto.query.filter(Proyecto.nombre.in_(['FLM - ENTEL', 'Rendicion', 'Cotizaciones'])).all()
        ids = {p.nombre: p.id for p in proyectos}
        rows = [
            ('FLM - ENTEL', 'GER-LIMA', {'Departamento': 'LIMA', 'Operate Phase': 'dispatch', 'FECHA CREACION': '2026-10-01'}),
            ('FLM - ENTEL', 'GER-ICA', {'Departamento': 'ICA', 'Operate Phase': 'dispatch', 'FECHA CREACION': '2026-10-02'}),
            ('Rendicion', 'GER-DEP', {'ESTADO': 'DEPOSITADO', 'FECHA PAGO': '2026-10-10 11:00:00',
                                      'MONTO PAGO': '80.00', 'Nombre del proyecto': 'FLM - ENTEL',
                                      'Tipo de presupuesto': 'REFACTURABLE', 'N° COTIZACION': 'GER-COBRA'}),
            ('Cotizaciones', 'GER-COBRA', {'ESTADO COTIZACION': 'Aprobado', 'SUB TOTAL + FEE': '400', 'CLIENTE': 'ENTEL'}),
            ('Cotizaciones', 'GER-EST', {'ESTADO COTIZACION': 'Aprobado', 'SUB TOTAL + FEE': '110', 'CLIENTE': 'ENTEL',
                                        'TIPO DE GASTO': 'REFACTURABLE', 'TIPO GASTO APROBACION': 'Proveedor',
                                        'SUBTOTAL FACTURA PROVEEDOR': '100'}),
            ('Cotizaciones', 'GER-APR', {'ESTADO COTIZACION': 'Cotizado', 'SUB TOTAL + FEE': '70', 'CLIENTE': 'ENTEL'}),
        ]
        for nombre, key, data in rows:
            db.session.add(NucleusData(proyecto_id=ids[nombre], key_value=key, data_json=json.dumps(data)))
        origen = NucleusData.query.filter_by(key_value='GER-COBRA').one()
        detalle = RefacturableDetalle(origen_id=origen.id, data_json=json.dumps({
            'monto_cobra': '520', 'estado_liquidacion': 'Observado',
        }))
        db.session.add(detalle)
        acceso = AccesoProyecto.query.filter_by(usuario_id=usuario, proyecto_id=ids['FLM - ENTEL']).first()
        nuevo = acceso is None
        if nuevo:
            acceso = AccesoProyecto(usuario_id=usuario, proyecto_id=ids['FLM - ENTEL'])
            db.session.add(acceso)
        anterior = acceso.restricciones
        acceso.restricciones = json.dumps({'Departamento': ['LIMA']})
        db.session.commit()
        try:
            ahora = datetime(2026, 10, 13, 12)
            completo = resumen(proyectos, usuario, 'zeno', ahora)
            assert any(f['fecha'] == '2026-10-10' and f['proyecto'] == 'ENTEL'
                       and f.get('depositado', 0) >= 80 and f.get('depositos', 0) >= 1
                       for f in completo['actividad'])
            limitado = resumen([p for p in proyectos if p.nombre == 'FLM - ENTEL'], usuario, 'supervisor', ahora)
            assert completo['operaciones'][0]['antiguas'] >= 2
            assert any(a['titulo'] == 'Depósitos con más de 24 h sin sustento' and a['monto'] >= 80
                       for a in completo['alertas'])
            assert limitado['operaciones'][0]['antiguas'] < completo['operaciones'][0]['antiguas']
            assert all(a['url'] != '/analytics/rendicion' for a in limitado['alertas'])
            importes = completo['finanzas']['ENTEL']
            assert importes['por_cobrar_registrado'] == 520
            assert importes['estimado'] == 110
            assert importes['en_aprobacion'] == 70
            assert importes['sin_sustento'] == 80
            assert importes['sin_sustento_vencido'] == 80
            assert completo['depositos']['Refacturable']['por_rendir'] == 80
            assert completo['depositos_por_fecha']['2026-10-10']['Refacturable'] == 80
            assert completo['refacturables_caja'][0]['cotizacion'] == 'GER-COBRA'
            assert completo['refacturables_proveedor'][0]['monto'] == 100
            montos_entel = [a['monto'] for a in completo['impactos'] if a['grupo'] == 'ENTEL']
            assert montos_entel[0] == 520
            assert montos_entel == sorted(montos_entel, reverse=True)
            assert not limitado['finanzas']
        finally:
            db.session.delete(detalle)
            db.session.flush()
            NucleusData.query.filter(NucleusData.key_value.in_([key for _, key, _ in rows])).delete(synchronize_session=False)
            if nuevo:
                db.session.delete(acceso)
            else:
                acceso.restricciones = anterior
            db.session.commit()



def test_gerencial_nuevo_periodos(auth_client):
    for periodo in ('mes', 'anterior', '7', 'hoy', 'otro'):
        r = auth_client.get('/analytics/gerencial?periodo=' + periodo)
        assert r.status_code == 200 and 'dg2-page' in r.text


def test_rango_de_periodos():
    from datetime import date
    from services.dashboard_gerencial_v2 import rango
    hoy = date(2026, 11, 18)
    assert rango('mes', hoy) == (date(2026, 11, 1), hoy)
    assert rango('anterior', hoy) == (date(2026, 10, 1), date(2026, 10, 31))
    assert rango('7', hoy) == (date(2026, 11, 12), hoy)
    assert rango('hoy', hoy) == (hoy, hoy)
