"""Navegador: mover cotización a Compras desde Acciones y quitarla de Compras."""
import json
import re

import pytest

from db import db
from models import NucleusData, Proyecto

pw = pytest.importorskip('playwright.sync_api')
from test_e2e_navegador import servidor  # noqa: E402


def test_mover_y_quitar_de_compras_desde_acciones(app, auth_client, servidor):
    clave = 'QA-COMPRAS-UI'
    with app.app_context():
        pid = Proyecto.query.filter_by(nombre='Cotizaciones').one().id
        db.session.add(NucleusData(proyecto_id=pid, key_value=clave, data_json=json.dumps({
            'N° COTIZACION': clave, 'CLIENTE': 'CLARO', 'PROYECTO FLM': 'FLM - CLARO',
            'ESTADO COTIZACION': 'Aprobado', 'TIPO GASTO APROBACION': 'Caja Chica',
            'NUMERO WO': 'QA-WO-COMPRAS', 'NOMBRE SITE': 'QA-SITE-COMPRAS',
            'FECHA': '2026-12-18 10:00', 'FECHA APROBACION': '2026-12-18 10:00:00',
            'SUB TOTAL + FEE': '123.45', 'ITEMS_JSON': '[]', '_PAGO_PENDIENTE': '1',
        })))
        db.session.commit()
    try:
        with pw.sync_playwright() as play:
            navegador = play.chromium.launch()
            contexto = navegador.new_context(viewport={'width': 1600, 'height': 1000})
            contexto.add_cookies([{'name': 'session', 'value': auth_client.get_cookie('session').value,
                                   'domain': '127.0.0.1', 'path': '/'}])
            pagina = contexto.new_page()
            pagina.goto(servidor + '/cot-new/', wait_until='networkidle')
            pagina.locator('.cn-tab[data-tab="cajachica"]').click()
            pagina.locator('#cc-buscar').fill(clave)
            enlace = pagina.locator('#cn-lista a.cc-codigo-link', has_text=clave)
            pw.expect(enlace).to_be_visible()

            enlace.click()
            dialogo = pagina.locator('#cc-solicitud-dialogo[open]')
            dialogo.get_by_role('button', name='Acciones', exact=True).click()
            pw.expect(dialogo.get_by_role('menuitem', name='Mover a Compras', exact=True)).to_be_visible()
            dialogo.get_by_role('menuitem', name='Mover a Compras', exact=True).click()
            with pagina.expect_response(lambda r: '/api/cot-new/mover-compras' in r.url
                                        and r.request.method == 'POST') as resp:
                pagina.locator('#nucleus-dialog-ok').click()
            assert resp.value.ok
            assert resp.value.request.post_data_json == {'key': clave, 'activo': True}
            pagina.locator('#nucleus-dialog-ok').click()  # cierra aviso de éxito

            pw.expect(pagina.locator('.cn-tab[data-tab="compras"]')).to_have_class(re.compile(r'\bactiva\b'))
            # Ya no aparece en Caja chica y sí en Compras.
            pagina.locator('.cn-tab[data-tab="cajachica"]').click()
            pw.expect(enlace).to_have_count(0)
            pagina.locator('.cn-tab[data-tab="compras"]').click()
            pw.expect(enlace).to_be_visible()

            enlace.click()
            dialogo = pagina.locator('#cc-solicitud-dialogo[open]')
            dialogo.get_by_role('button', name='Acciones', exact=True).click()
            pdialogo = dialogo
            pw.expect(pdialogo.get_by_role('menuitem', name='Quitar de Compras', exact=True)).to_be_visible()
            pw.expect(pdialogo.get_by_role('menuitem', name='Regresar a Cotizaciones', exact=True)).to_have_count(0)
            pdialogo.get_by_role('menuitem', name='Quitar de Compras', exact=True).click()
            with pagina.expect_response(lambda r: '/api/cot-new/mover-compras' in r.url
                                        and r.request.method == 'POST') as resp2:
                pagina.locator('#nucleus-dialog-ok').click()
            assert resp2.value.ok
            assert resp2.value.request.post_data_json == {'key': clave, 'activo': False}
            pagina.locator('#nucleus-dialog-ok').click()

            pw.expect(enlace).to_have_count(0)
            pagina.locator('.cn-tab[data-tab="cajachica"]').click()
            pw.expect(enlace).to_be_visible()
            navegador.close()
    finally:
        with app.app_context():
            NucleusData.query.filter_by(proyecto_id=pid, key_value=clave).delete()
            db.session.commit()
