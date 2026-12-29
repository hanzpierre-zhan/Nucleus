import os

import pytest
playwright_api=pytest.importorskip('playwright.sync_api')
from test_e2e_navegador import servidor


def test_cabeceras_comparten_orden_y_posicion(app,auth_client,servidor):
    cookie=auth_client.get_cookie('session')
    with playwright_api.sync_playwright() as p:
        browser=p.chromium.launch(channel=os.getenv('NUCLEUS_TEST_BROWSER_CHANNEL') or None)
        try:
            context=browser.new_context(viewport={'width':1352,'height':900})
            context.add_cookies([{'name':'session','value':cookie.value,'domain':'127.0.0.1','path':'/'}])
            page=context.new_page();errors=[];positions=[]
            page.route('**/api/perfil-personal', lambda route: route.fulfill(
                json={'perfil': {'fecha_nacimiento': '1980-01-01'}, 'cumpleanos': []}))
            page.on('pageerror',lambda e:errors.append(str(e)))
            for path in ['/analytics/entel','/analytics/claro','/analytics/integratel','/analytics/pext',
                         '/analytics/liquidaciones']:
                page.goto(servidor+path,wait_until='networkidle')
                assert page.locator('.dashboard-header').count()==1
                if path == '/analytics/liquidaciones':
                    assert page.locator('.dashboard-switch-bar > .dash-switch').count()==1
                    assert page.locator('.dashboard-switch-bar + .dashboard-header').count()==1
                    assert page.locator('.dash-switch [aria-current="page"]').count()==1
                    assert page.locator('.dash-switch [aria-current="page"]').get_attribute('href')==path
                    assert page.locator('.dash-switch a').count()==2
                    gestion = page.get_by_role('group', name='Gestión')
                    assert [t.strip() for t in gestion.get_by_role('link').all_text_contents()] == ['Liquidaciones', 'Cotizaciones']
                    assert gestion.get_by_role('link').count() == 2
                    assert page.locator('.dash-switch-label').count()==0
                else:
                    assert page.locator('.dor-barra-flm').count()==1
                    assert page.locator('.dashboard-switch-bar').count()==0
                    assert page.locator('#flm-selector-vista [aria-current="page"]').count()==1
                    assert 'Dash' in page.locator('#flm-selector-vista [aria-current="page"]').inner_text()
                if path in ('/analytics/entel','/analytics/integratel','/analytics/pext'):
                    assert page.locator('.di-story').count()==0
                if path in ('/analytics/claro','/analytics/entel','/analytics/integratel','/analytics/pext'):
                    # Operación diaria CM: periodo por días y SLA por día.
                    assert page.locator('[data-dias]').all_text_contents()==['7 días','15 días','30 días','45 días']
                    page.get_by_role('button', name='30 días').click()
                    assert page.locator('[data-dias="30"]').get_attribute('aria-pressed')=='true'
                    assert page.locator('#dor-sla').count()==1
                assert page.locator('.dashboard-header .di-eyebrow,.dashboard-header .re-key').count()==0
                if path != '/analytics/liquidaciones':
                    positions.append(page.locator('.dor-barra-flm').bounding_box())
                assert page.locator('.di-page').evaluate('(e)=>e.scrollWidth<=e.clientWidth+1')
            assert max(pos['x'] for pos in positions)-min(pos['x'] for pos in positions)<1
            assert max(pos['y'] for pos in positions)-min(pos['y'] for pos in positions)<1
            assert not errors,errors
        finally:
            browser.close()
