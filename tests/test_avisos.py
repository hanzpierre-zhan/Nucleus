from datetime import datetime, timedelta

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
    try:
        assert auth_client.post(url, data={**datos, 'csrf': 'incorrecto'}).status_code == 400
        assert auth_client.post(url, data={**datos, 'fin': datos['inicio']}).status_code == 400
        assert auth_client.post(url, data=datos).status_code == 302
        assert b'Aviso de prueba' not in auth_client.get('/inicio').data
        movil = app.test_client()
        assert b'Cerrar y entrar' not in movil.get('/form-pruebas/').data
        with movil.session_transaction() as sesion:
            sesion.update(form_documento='00000001', form_personal_id=1, form_login_at=ahora.timestamp())
        assert b'Cerrar y entrar' in movil.get('/form-pruebas/').data
        assert auth_client.post(url, data={**datos, 'web': 'on'}).status_code == 302
        inicio = auth_client.get('/inicio').data
        assert b'id="aviso-inicio"' in inicio and b'aviso-nucleus-flotante' in inicio
        with app.test_request_context():
            assert avisos.vigente('web', ahora) is not None
            assert avisos.vigente('web', avisos._fecha(datos['fin'])) is None
    finally:
        with app.app_context():
            fila = avisos.registro()
            if fila:
                db.session.delete(fila)
                db.session.commit()
