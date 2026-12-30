import pytest

playwright_api = pytest.importorskip('playwright.sync_api')
from test_e2e_navegador import servidor


def test_orden_de_columnas_se_conserva_entre_etapas_y_al_recargar(auth_client, servidor):
    cookie = auth_client.get_cookie('session')
    with playwright_api.sync_playwright() as p:
        browser = p.chromium.launch()
        try:
            context = browser.new_context()
            context.add_cookies([{'name': 'session', 'value': cookie.value,
                                  'domain': '127.0.0.1', 'path': '/'}])
            page = context.new_page()
            page.goto(servidor + '/cot-new/', wait_until='networkidle')
            proveedor = page.locator('[role=tab][data-tab=proveedor]')
            atendido = page.locator('[role=tab][data-tab=atendido]')
            encabezados = page.locator('.cc-th-fila .cc-th-nombre')
            proveedor.click()

            def orden():
                return encabezados.all_text_contents()

            origen, destino = 'Cliente', 'N.º cotización'
            assert orden().index(origen) > orden().index(destino)
            cabecera_origen = page.locator('.cc-th-fila').filter(has_text=origen)
            cabecera_destino = page.locator('.cc-th').filter(has=page.get_by_text(destino, exact=True))
            cabecera_origen.drag_to(cabecera_destino, target_position={'x': 4, 'y': 8})
            assert orden().index(origen) < orden().index(destino)
            atendido.click()
            assert orden().index(origen) < orden().index(destino)
            playwright_api.expect(atendido).to_have_attribute('aria-selected', 'true')
            page.reload(wait_until='networkidle')
            playwright_api.expect(atendido).to_have_attribute('aria-selected', 'true')
            assert orden().index(origen) < orden().index(destino)
            proveedor.click()
            playwright_api.expect(proveedor).to_have_attribute('aria-selected', 'true')
            assert orden().index(origen) < orden().index(destino)
        finally:
            browser.close()
