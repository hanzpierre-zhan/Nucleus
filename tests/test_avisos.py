from datetime import datetime, timedelta
from urllib.parse import parse_qs, urlsplit

from db import db
from services import avisos


def test_aviso_configurable_por_canal_y_vencimiento(app, auth_client, monkeypatch):
    monkeypatch.setitem(app.config, 'FORM_PRUEBAS_ENABLED', True)
    ahora = datetime.now(avisos.LIMA)
    fecha = lambda d: d.strftime('%Y-%m-%dT%H:%M')
    url = '/configuracion/avisos'
    pagina = auth_client.get(url)
    assert pagina.status_code == 200
    with auth_client.session_transaction() as sesion:
        csrf = sesion['aviso_nucleus_csrf']
    datos = {'csrf': csrf, 'titulo': 'Aviso de prueba', 'mensaje': 'Mensaje de prueba',
             'inicio': fecha(ahora - timedelta(hours=1)), 'fin': fecha(ahora + timedelta(hours=1)),
             'activo': 'on', 'movil': 'on'}
    clave_nueva = None
    try:
        assert auth_client.post(url, data={**datos, 'csrf': 'incorrecto'}).status_code == 400
        assert auth_client.post(url, data={**datos, 'fin': datos['inicio']}).status_code == 400
        assert auth_client.post(url, data=datos).status_code == 302
        assert b'Aviso de prueba' not in auth_client.get('/inicio').data
        movil = app.test_client()
        assert b'Cerrar y entrar' not in movil.get('/mobile/').data
        with movil.session_transaction() as sesion:
            sesion.update(form_documento='00000001', form_personal_id=1, form_login_at=ahora.timestamp())
        assert b'Cerrar y entrar' in movil.get('/mobile/').data
        assert auth_client.post(url, data={**datos, 'web': 'on'}).status_code == 302
        inicio = auth_client.get('/inicio').data
        assert b'id="aviso-inicio"' in inicio and b'aviso-nucleus-flotante' in inicio
        nuevo = auth_client.post(url + '?aviso=nuevo', data={**datos, 'titulo': 'Segundo aviso', 'web': 'on'})
        assert nuevo.status_code == 302
        with app.test_request_context():
            clave_nueva = next(a['clave'] for a in avisos.listado() if a['titulo'] == 'Segundo aviso')
        for pagina in (auth_client.get('/inicio'), movil.get('/mobile/')):
            assert b'Aviso de prueba' in pagina.data
            assert b'Segundo aviso' in pagina.data
        assert auth_client.post(url + '?aviso=' + clave_nueva,
                                data={**datos, 'titulo': 'Segundo aviso editado'}).status_code == 302
        assert b'Aviso de prueba' in auth_client.get('/inicio').data
        assert b'Segundo aviso editado' not in auth_client.get('/inicio').data
        assert b'Segundo aviso editado' in movil.get('/mobile/').data
        with app.test_request_context():
            assert len(avisos.vigentes('web', ahora)) == 1
            assert avisos.vigentes('web', avisos._fecha(datos['fin'])) == []
    finally:
        with app.app_context():
            for clave in (avisos.CLAVE, clave_nueva):
                if clave and (fila := avisos.registro(clave)):
                    db.session.delete(fila)
            db.session.commit()


def test_eliminar_aviso_requiere_csrf_y_borra_registro(app, auth_client):
    ahora = datetime.now(avisos.LIMA)
    fecha = lambda d: d.strftime('%Y-%m-%dT%H:%M')
    url = '/configuracion/avisos'
    auth_client.get(url)
    with auth_client.session_transaction() as sesion:
        csrf = sesion['aviso_nucleus_csrf']
    datos = {'csrf': csrf, 'titulo': 'Aviso temporal', 'mensaje': 'Se elimina en la prueba',
             'inicio': fecha(ahora - timedelta(hours=1)), 'fin': fecha(ahora + timedelta(hours=1)),
             'activo': 'on', 'web': 'on'}
    alta = auth_client.post(url + '?aviso=nuevo', data=datos)
    assert alta.status_code == 302
    with app.test_request_context():
        clave = next(a['clave'] for a in avisos.listado() if a['titulo'] == 'Aviso temporal')
    try:
        assert auth_client.post(url + '/eliminar',
                                data={'csrf': 'incorrecto', 'aviso': clave}).status_code == 400
        assert auth_client.post(url + '/eliminar',
                                data={'csrf': csrf, 'aviso': avisos.CLAVE}).status_code == 400
        assert auth_client.post(url + '/eliminar',
                                data={'csrf': csrf, 'aviso': clave}).status_code == 302
        with app.app_context():
            assert avisos.registro(clave) is None
    finally:
        with app.app_context():
            if fila := avisos.registro(clave):
                db.session.delete(fila)
            db.session.commit()
