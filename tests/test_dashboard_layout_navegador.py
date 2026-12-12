"""Contratos de legibilidad comunes con datos aislados y cifras largas."""
import pytest

playwright_api = pytest.importorskip('playwright.sync_api')
from test_e2e_navegador import servidor  # noqa: F401


@pytest.mark.parametrize('modo', ['produccion', 'cobranza'])
def test_modulos_comparten_acabado_y_grilla(app, auth_client, servidor, modo, tmp_path):
    cookie = auth_client.get_cookie('session')
    with playwright_api.sync_playwright() as p:
        browser = p.chromium.launch()
        try:
            context = browser.new_context(viewport={'width': 1352, 'height': 674})
            context.add_cookies([{'name': 'session', 'value': cookie.value, 'domain': '127.0.0.1', 'path': '/'}])
            page = context.new_page(); errors = []
            page.on('pageerror', lambda e: errors.append(str(e)))
            page.goto(servidor + ('/analytics/entel' if modo == 'produccion' else '/analytics/cobranza'), wait_until='networkidle')
            assert page.locator('link[href*="dashboard-layout.css"]').count() == 0
            assert page.locator('script[src*="dashboard-graficos.js"]').count() == 0
            if modo == 'produccion':
                fila_sla = page.locator('.dor-fila-sla')
                assert len(fila_sla.evaluate('(e) => getComputedStyle(e).gridTemplateColumns').split()) == 2
                assert fila_sla.locator('.dor-card').count() == 2
                assert page.locator('.dor-kpis .dor-kpi').count() == 6
            else:
                assert len(page.locator('.di-charts').evaluate('(e) => getComputedStyle(e).gridTemplateColumns').split()) == 4
                assert page.locator('.di-charts .di-card').first.evaluate('(e) => parseFloat(getComputedStyle(e).height)') <= 310
            folder = tmp_path
            page.screenshot(path=str(folder / (modo + '-restaurado-1352x674.png')))
            assert not errors, errors
        finally:
            browser.close()
