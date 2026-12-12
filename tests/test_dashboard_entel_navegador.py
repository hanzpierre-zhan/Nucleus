"""Carga real del dashboard Entel al entrar desde otro proyecto."""
import json
import pytest
playwright_api = pytest.importorskip('playwright.sync_api')
from test_e2e_navegador import servidor
from db import db
from models import Proyecto, NucleusData


def test_entel_dibuja_datos_desde_otro_modulo(app, auth_client, servidor, tmp_path):
    with app.app_context():
        entel = Proyecto.query.filter_by(nombre='FLM - ENTEL').one().id
        otro = Proyecto.query.filter_by(nombre='FLM - INTEGRATEL').one().id
        fila = NucleusData(proyecto_id=entel, key_value='CM-ENTEL-BROWSER', data_json=json.dumps({
            'Ticket ID': 'CM-ENTEL-BROWSER', 'Ticket Status': 'close',
            'CreateTime(create)': '2030-01-10 08:00:00', 'dispatch_time': '2030-01-10 09:00:00',
            'complete_time': '2030-01-10 10:00:00', 'fm_office': 'LIMA',
            'Site ID(create)': 'SITE ENTEL QA', 'SLA Status': 'normal',
        }))
        db.session.add(fila)
        db.session.commit()
        fid = fila.id
    try:
        auth_client.get(f'/switch_project/{otro}')
        cookie = auth_client.get_cookie('session')
        with playwright_api.sync_playwright() as p:
            browser=p.chromium.launch()
            try:
                context=browser.new_context()
                context.add_cookies([{'name':'session','value':cookie.value,'domain':'127.0.0.1','path':'/'}])
                page=context.new_page(); errors=[]
                page.on('pageerror', lambda e: errors.append(str(e)))
                page.goto(servidor+'/analytics/entel',wait_until='networkidle')
                sla = page.locator('.dor-kpi').filter(
                    has=page.get_by_role('heading', name='Cumplimiento de SLA'))
                playwright_api.expect(sla).to_contain_text('1 de 1 dentro del SLA')
                playwright_api.expect(page.get_by_role('img', name='Cumplimiento de SLA por día')).to_be_visible()
                sla.click()
                page.get_by_role('button', name='Abrir detalle').click()
                playwright_api.expect(page.locator('#dor-detalle-filas')).to_contain_text('CM-ENTEL-BROWSER')
                playwright_api.expect(page.locator('#dor-detalle-filas')).to_contain_text('SITE ENTEL QA')
                for dark in (False,True):
                    page.evaluate('(dark)=>document.body.classList.toggle("dark-mode",dark)',dark)
                    for width in (1352,390):
                        page.set_viewport_size({'width':width,'height':900})
                        page.evaluate('() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)))')
                        page.screenshot(path=str(tmp_path/f'entel-{dark}-{width}.png'),full_page=True,animations='disabled')
                        assert page.locator('.di-page').evaluate('(e)=>e.scrollWidth<=e.clientWidth+1')
                assert not errors, errors
            finally:
                browser.close()
    finally:
        with app.app_context():
            NucleusData.query.filter(NucleusData.id.in_([fid])).delete(synchronize_session=False); db.session.commit()
