import pytest

pw = pytest.importorskip('playwright.sync_api')
from test_e2e_navegador import servidor  # noqa: E402


@pytest.mark.parametrize('ruta,boton,texto,clave', [
    ('/cot-new/', '#cn-ajustes-btn', '#cn-anteriores-txt', 'cn-ocultar-anteriores'),
    ('/operaciones/', '#op-ajustes-btn', '#op-anteriores-txt', 'op-ocultar-anteriores'),
    ('/caja-chica/', '#cc-ajustes-btn', '#cc-anteriores-txt', 'cc-ocultar-anteriores'),
])
def test_tuerca_permite_ocultar_y_mostrar_casos_anteriores_a_noviembre(
        app, auth_client, servidor, ruta, boton, texto, clave):
    with pw.sync_playwright() as play:
        navegador = play.chromium.launch()
        contexto = navegador.new_context(viewport={'width': 1600, 'height': 1000})
        contexto.add_cookies([{'name': 'session', 'value': auth_client.get_cookie('session').value,
                               'domain': '127.0.0.1', 'path': '/'}])
        pagina = contexto.new_page()
        errores = []
        pagina.on('pageerror', lambda e: errores.append(str(e)))
        pagina.route('**/api/perfil-personal', lambda consulta: consulta.fulfill(
            json={'perfil': {'fecha_nacimiento': '1990-01-01'}, 'cumpleanos': []}))
        pagina.goto(servidor + ruta)
        pagina.wait_for_load_state('networkidle')
        pagina.locator(boton).click()
        etiqueta = pagina.locator(texto)
        pw.expect(etiqueta).to_have_text('Ocultar casos anteriores a noviembre')
        etiqueta.click()
        pw.expect(pagina.locator('#nucleus-dialog-ok')).to_be_visible()
        pagina.locator('#nucleus-dialog-ok').click()
        assert pagina.evaluate('(k) => localStorage.getItem(k)', clave) == '1'
        pagina.locator(boton).click()
        pw.expect(pagina.locator(texto)).to_have_text('Mostrar casos anteriores a noviembre')
        assert not errores, errores
        navegador.close()
