def test_analytics_abre_gerencial(auth_client):
    # Desde el 27/11/2026 /analytics abre el dashboard de Cotizaciones; Gerencial sigue en su ruta.
    assert auth_client.get('/analytics', follow_redirects=True).request.path == '/analytics/cotizaciones'
    response = auth_client.get('/analytics/gerencial')
    # Solo queda la vista nueva: la versión anterior ya no existe.
    assert 'Alertas para gestionar hoy' in response.text and 'vista=clasica' not in response.text
    assert 'dg2-page' in auth_client.get('/analytics/gerencial?vista=clasica').text


def test_supervisor_abre_gerencial_con_piloto_activo(app, auth_client, cambiar_rol, monkeypatch):
    monkeypatch.setitem(app.config, 'FORM_PRUEBAS_ENABLED', True)
    cambiar_rol(auth_client, 'supervisor')
    respuesta = auth_client.get('/analytics/gerencial')
    assert respuesta.status_code == 200
    # Las solicitudes del portal llegan a Caja Chica: ya no hay bandeja "Validación · Pruebas".
    assert 'Validación · Pruebas' not in respuesta.text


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
