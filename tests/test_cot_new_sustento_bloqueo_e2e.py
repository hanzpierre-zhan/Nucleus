# -*- coding: utf-8 -*-
"""Ficha de sustento aprobada: explica el bloqueo y el admin puede devolverla.

Reproduce el caso reportado: una cotización ya aprobada abría la ficha en solo
lectura, sin botones para agregar fotos de Antes/Durante/Después.
"""
import json

import pytest

playwright_api = pytest.importorskip('playwright.sync_api')
from test_e2e_navegador import servidor  # noqa: E402,F401
from test_sustento_por_wo import caso  # noqa: E402,F401
from test_sustento_flujo_completo import _prep  # noqa: E402


def _aprobar(app, auth_client, caso):
    _prep(app, caso, 'WO-SUST-1')
    auth_client.get('/switch_project/%s' % caso['cot'])
    assert auth_client.post('/api/cotizacion/sustento/guardar',
                            json={'key': 'COT-SUST-TEST', 'wo': 'WO-SUST-1'}).status_code == 200
    assert auth_client.post('/api/cotizacion/accion',
                            json={'key': 'COT-SUST-TEST', 'accion': 'aprobar_sustento'}).status_code == 200


def test_ficha_aprobada_avisa_y_admin_puede_devolver(app, auth_client, servidor, caso):
    _aprobar(app, auth_client, caso)
    cookie = auth_client.get_cookie('session')
    with playwright_api.sync_playwright() as p:
        browser = p.chromium.launch()
        try:
            context = browser.new_context(viewport={'width': 1500, 'height': 1000})
            context.add_cookies([{'name': 'session', 'value': cookie.value, 'domain': '127.0.0.1', 'path': '/'}])
            page = context.new_page(); errores = []
            page.on('pageerror', lambda e: errores.append(str(e)))
            page.goto(servidor + '/cot-new/', wait_until='networkidle')
            page.evaluate("localStorage.setItem('cn-tab','atendido')")
            page.reload(wait_until='networkidle')
            page.evaluate("document.querySelectorAll('dialog.perfil-dialog[open]').forEach(d => d.close())")
            page.locator('a.cc-codigo-link', has_text='COT-SUST-TEST').click()
            page.locator('#cn-dialogo-acciones button[aria-label^="Ficha de sustento"]').click()
            aviso = page.locator('.cc-ficha p.cc-nota', has_text='ya fue aprobado')
            playwright_api.expect(aviso).to_be_visible()
            assert page.locator('.cn-op-agregar').count() == 0  # sin botones para subir fotos
            boton = page.get_by_role('button', name='Devolver a Sustentar')
            playwright_api.expect(boton).to_be_visible()
            boton.click()
            page.locator('#nucleus-dialog-ok').click()
            playwright_api.expect(page.locator('#nucleus-dialog-message')).to_contain_text('volvió a Sustentar')
            page.locator('#nucleus-dialog-ok').click()
            # Ya en Sustentar: la ficha vuelve a ofrecer las tres zonas de fotos.
            page.evaluate("localStorage.setItem('cn-tab','sustentar')")
            page.reload(wait_until='networkidle')
            page.evaluate("document.querySelectorAll('dialog.perfil-dialog[open]').forEach(d => d.close())")
            page.locator('a.cc-codigo-link', has_text='COT-SUST-TEST').click()
            page.locator('#cn-dialogo-acciones button[aria-label^="Ficha de sustento"]').click()
            playwright_api.expect(page.locator('.cn-op-agregar')).to_have_count(6)
            assert not errores, errores
        finally:
            browser.close()
    estado = auth_client.get('/api/cotizacion/sustento?key=COT-SUST-TEST').json
    assert estado['sustento_aprobado'] is False
    assert not estado['wos'][0]['bloqueado']
    with app.app_context():
        from db import db
        from models import NucleusData
        fila = NucleusData.query.filter_by(proyecto_id=caso['cot'], key_value='COT-SUST-TEST').one()
        datos = json.loads(fila.data_json)
        assert not datos.get('_SUSTENTO_APROBADO')
