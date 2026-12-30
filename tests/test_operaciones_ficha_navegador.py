import json

import pytest

pw = pytest.importorskip('playwright.sync_api')
from test_e2e_navegador import servidor  # noqa: E402, F401
from db import db
from models import NucleusData, Proyecto, NucleusHistory


def test_guardar_y_documentar_ficha_operaciones(app, auth_client, servidor):
    clave = 'COT-OP-BOTONES'
    with app.app_context():
        proyecto = Proyecto.query.filter_by(nombre='Cotizaciones').one()
        fila = NucleusData(proyecto_id=proyecto.id, key_value=clave, data_json=json.dumps({
            'N° COTIZACION': clave, 'CLIENTE': 'CLARO', 'ESTADO COTIZACION': 'Atendido',
            'OP_ESTADO': 'culminado', 'OP_FECHA_FIN': '2026-12-12',
            '_EVIDENCIA_INICIO': json.dumps(['/foto-prueba.jpg']),
        }))
        db.session.add(fila); db.session.commit()
        rid = fila.id
    try:
        auth_client.get('/operaciones/')
        cookie = auth_client.get_cookie('session')
        with pw.sync_playwright() as play:
            browser = play.chromium.launch()
            try:
                context = browser.new_context()
                context.add_cookies([{'name': 'session', 'value': cookie.value, 'domain': '127.0.0.1', 'path': '/'}])
                page = context.new_page()
                page.goto(servidor + '/operaciones/')
                page.locator('[data-tab="culminado"]').click()
                page.locator('a.cc-codigo-link', has_text=clave).click()
                page.locator('#cn-dialogo-acciones').get_by_role('button', name='Acciones').click()
                page.get_by_role('menuitem', name='Abrir ficha').click()
                with page.expect_response('**/api/cotizacion/sustento/wo') as guardado:
                    page.locator('#cn-dialogo-acciones').get_by_role('button', name='Guardar', exact=True).click()
                assert guardado.value.ok
                pw.expect(page.get_by_text('Sustento guardado.', exact=True)).to_be_visible()
                page.locator('#cn-dialogo-acciones').get_by_role('button', name='Enviar a Documentado').click()
                with page.expect_response('**/api/cotizacion/sustento/guardar') as enviado:
                    page.locator('#nucleus-dialog-ok').click()
                assert enviado.value.ok
                with app.app_context():
                    datos = json.loads(db.session.get(NucleusData, rid).data_json)
                    assert datos['OP_ESTADO'] == 'documentado'
            finally:
                browser.close()
    finally:
        with app.app_context():
            NucleusData.query.filter_by(id=rid).delete(synchronize_session=False)
            NucleusHistory.query.filter_by(key_value=clave).delete(synchronize_session=False)
            db.session.commit()
