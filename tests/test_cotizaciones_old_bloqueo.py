"""Switch de Cotizaciones old: solo lectura para el módulo anterior; la vista nueva sigue trabajando."""
from models import Proyecto


def _activar(cliente, bloquear):
    r = cliente.post('/api/cotizacion/modulo-old', json={'bloquear': bloquear})
    assert r.status_code == 200 and r.json['bloqueado'] is bloquear


def test_switch_bloquea_old_pero_no_la_vista_nueva(app, auth_client):
    with app.app_context():
        pid = Proyecto.query.filter_by(nombre='Cotizaciones').one().id
    auth_client.get('/switch_project/%d?next=/' % pid)
    _activar(auth_client, True)
    try:
        # Desde el módulo old: acciones y edición de filas quedan bloqueadas.
        r = auth_client.post('/api/cotizacion/accion', json={'key': 'X', 'accion': 'enviar'})
        assert r.status_code == 423 and 'solo lectura' in r.json['error']
        assert auth_client.post('/api/rows/add', json={}).status_code == 423
        # La misma llamada desde Cotizaciones (Cot_New) pasa el bloqueo (responde su propia validación).
        r = auth_client.post('/api/cotizacion/accion', json={'key': 'X', 'accion': 'enviar'}, headers={'X-Nucleus-Vista': 'cot-new'})
        assert r.status_code != 423
        # La pantalla de Cotizaciones old ya no existe, ni su enlace en el menú.
        pagina = auth_client.get('/')
        assert pagina.status_code == 302 and pagina.headers['Location'].endswith('/cot-new/')
        menu = auth_client.get('/cot-new/').data.decode()
        assert 'Cotizaciones old' not in menu and 'Cot_New' not in menu
    finally:
        _activar(auth_client, False)
    r = auth_client.post('/api/cotizacion/accion', json={'key': 'X', 'accion': 'enviar'})
    assert r.status_code != 423


def test_bloqueo_old_cubre_importar_y_opciones(app, auth_client):
    with app.app_context():
        pid = Proyecto.query.filter_by(nombre='Cotizaciones').one().id
    auth_client.get('/switch_project/%d?next=/' % pid)
    _activar(auth_client, True)
    try:
        assert auth_client.post('/api/import/process', data={}).status_code == 423
        assert auth_client.post('/api/master/manual_columns/options', json={}).status_code == 423
        assert auth_client.post('/api/rows/delete', json={}).status_code == 423
        # Desde la vista nueva, la importación no se bloquea por el switch.
        assert auth_client.post('/api/import/process', data={}, headers={'X-Nucleus-Vista': 'cot-new'}).status_code != 423
    finally:
        _activar(auth_client, False)
