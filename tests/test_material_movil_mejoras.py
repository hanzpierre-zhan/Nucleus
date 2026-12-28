"""Material móvil: desplegables de site/WO, tema oscuro y opción de liquidar sin stock."""
import io
import json
import time

import pytest
from PIL import Image

from test_e2e_navegador import servidor  # noqa: F401  (fixture del servidor local)

from db import db
from models import AppConfig, MaterialMovimiento, NucleusData, Proyecto
from services import material as mat


def _foto():
    salida = io.BytesIO()
    Image.new('RGB', (20, 20), (30, 120, 60)).save(salida, 'PNG')
    salida.seek(0)
    return salida


def _limpiar_config(app):
    with app.app_context():
        proyecto = Proyecto.query.filter_by(nombre='Material').first()
        if proyecto:
            AppConfig.query.filter_by(proyecto_id=proyecto.id,
                                      clave=mat.CLAVE_LIQUIDAR_SIN_STOCK).delete(synchronize_session=False)
            db.session.commit()


def _crear_tecnico_movil(app, documento='99112233', proyecto='ENTEL'):
    with app.app_context():
        dataper = Proyecto.query.filter_by(nombre='Dataper').one()
        fila = NucleusData(proyecto_id=dataper.id, key_value='MAT-MOVIL-TEST-' + documento,
                           data_json=json.dumps({'DOCUMENTO': documento, 'TECNICO': 'TECNICO MATERIAL',
                                                 'ESTADO': 'ACTIVO', 'PROYECTO': proyecto,
                                                 'SUPERVISOR': 'SUPERVISOR MATERIAL'}))
        db.session.add(fila)
        db.session.commit()
        return fila.id, fila.key_value


def _sesion_movil(app, documento, personal_id):
    cliente = app.test_client()
    with cliente.session_transaction() as sesion:
        sesion.update(form_documento=documento, form_personal_id=personal_id,
                      form_debe_cambiar=False, form_login_at=time.time(), form_csrf='tok-material')
    return cliente


def _csrf(client):
    with client.session_transaction() as sesion:
        return sesion.get('material_csrf')


def test_switch_liquidar_sin_stock_activado_por_defecto_y_se_guarda(app, auth_client):
    _limpiar_config(app)
    try:
        respuesta = auth_client.get('/material/')
        html = respuesta.get_data(as_text=True)
        assert 'data-mat-sin-stock' in html
        assert 'aria-checked="true"' in html
        assert 'Liquidar sin stock' in html

        token = _csrf(auth_client)
        r = auth_client.post('/api/material/liquidacion-sin-stock',
                             headers={'X-CSRF-Token': token}, json={'activo': False})
        assert r.status_code == 200 and r.json == {'success': True, 'activo': False}
        with app.app_context():
            assert mat.permitir_liquidar_sin_stock() is False
        html = auth_client.get('/material/').get_data(as_text=True)
        assert 'aria-checked="false"' in html
    finally:
        _limpiar_config(app)


def test_movil_permite_liquidar_material_sin_stock_y_despues_lo_bloquea(app):
    _limpiar_config(app)
    documento = '99112233'
    personal_id, clave_dataper = _crear_tecnico_movil(app, documento)
    movil = _sesion_movil(app, documento, personal_id)
    try:
        pagina = movil.get('/mobile/material/liquidacion')
        html = pagina.get_data(as_text=True)
        assert pagina.status_code == 200
        assert 'id="mat-movil-site"' in html and 'data-mat-combo' in html and 'data-combo-lista' in html
        assert 'id="mat-movil-ticket"' in html
        assert 'MAT200' in html

        # Sin stock asignado, con el interruptor activado se puede liquidar.
        r = movil.post('/mobile/material', headers={'X-Ubicacion': '-12.0464,-77.0428,12'}, data={
            'csrf': 'tok-material', 'fecha': '2026-12-28', 'tipo_mtto': 'CM',
            'site': 'SITE MATERIAL', 'ticket': 'CM-20261228-00000099',
            'items': json.dumps([{'material': 'MAT200', 'cantidad': '2'}]),
            'foto_0': (_foto(), 'foto.png'),
        }, content_type='multipart/form-data')
        assert r.status_code == 200 and r.json['success'], r.json

        # Con el interruptor apagado, el mismo material exige stock.
        with app.app_context():
            mat.configurar_liquidar_sin_stock(False)
        html = movil.get('/mobile/material/liquidacion').get_data(as_text=True)
        assert 'MAT200' not in html
        r = movil.post('/mobile/material', headers={'X-Ubicacion': '-12.0464,-77.0428,12'}, data={
            'csrf': 'tok-material', 'fecha': '2026-12-28', 'tipo_mtto': 'CM',
            'site': 'SITE MATERIAL', 'ticket': 'CM-20261228-00000099',
            'items': json.dumps([{'material': 'MAT200', 'cantidad': '2'}]),
            'foto_0': (_foto(), 'foto.png'),
        }, content_type='multipart/form-data')
        assert r.status_code == 400 and 'No tienes stock suficiente' in r.json['error']
    finally:
        _limpiar_config(app)
        with app.app_context():
            MaterialMovimiento.query.filter_by(tecnico_documento=documento).delete(synchronize_session=False)
            NucleusData.query.filter_by(key_value=clave_dataper).delete(synchronize_session=False)
            db.session.commit()


def test_movil_sites_y_tickets_del_proyecto(app):
    documento = '99112244'
    personal_id, clave_dataper = _crear_tecnico_movil(app, documento)
    claves_extra = ['SITE-MAT-MOVIL-TEST', 'WO-MAT-MOVIL-TEST']
    with app.app_context():
        sites = Proyecto.query.filter_by(nombre='SITE').one()
        entel = Proyecto.query.filter_by(nombre='FLM - ENTEL').one()
        db.session.add_all([
            NucleusData(proyecto_id=sites.id, key_value=claves_extra[0], data_json=json.dumps({
                'Site': 'SITE-MAT-MOVIL-TEST', 'Nombre': 'SITE MOVIL PRUEBA',
                'Código': 'SM-99', 'Proyecto': 'FLM - ENTEL'})),
            NucleusData(proyecto_id=entel.id, key_value=claves_extra[1], data_json=json.dumps({
                'Número de WO': 'CM-20261228-00000099', 'Código Site': 'SM-99',
                'Nombre de Site': 'SITE MOVIL PRUEBA'})),
        ])
        db.session.commit()
    movil = _sesion_movil(app, documento, personal_id)
    try:
        sitios = movil.get('/mobile/material/sites?q=SITE%20MOVIL%20PRUEBA').json['sitios']
        assert 'SITE MOVIL PRUEBA' in sitios
        tickets = movil.get('/mobile/material/tickets?site=SITE MOVIL PRUEBA').json['tickets']
        assert 'CM-20261228-00000099' in tickets
    finally:
        with app.app_context():
            NucleusData.query.filter(NucleusData.key_value.in_(claves_extra + [clave_dataper])).delete(
                synchronize_session=False)
            db.session.commit()


def test_switch_web_cambia_por_interfaz(app, auth_client, servidor):
    pw = pytest.importorskip('playwright.sync_api')
    _limpiar_config(app)
    auth_client.get('/material/')
    cookie = auth_client.get_cookie('session')
    with pw.sync_playwright() as p:
        browser = p.chromium.launch()
        try:
            context = browser.new_context(viewport={'width': 1280, 'height': 800})
            context.add_cookies([{'name': 'session', 'value': cookie.value, 'domain': '127.0.0.1', 'path': '/'}])
            page = context.new_page()
            errors = []
            page.on('pageerror', lambda error: errors.append(str(error)))
            page.goto(servidor + '/material/', wait_until='networkidle')
            boton = page.locator('[data-mat-sin-stock]')
            pw.expect(boton).to_have_attribute('aria-checked', 'true')
            page.locator('.mat-menu > summary').click()
            boton.click()
            pw.expect(boton).to_have_attribute('aria-checked', 'false')
            with app.app_context():
                assert mat.permitir_liquidar_sin_stock() is False
            assert not errors, errors
        finally:
            browser.close()
            _limpiar_config(app)


def test_movil_material_tema_oscuro_y_desplegables_site_ticket(app, servidor):
    pw = pytest.importorskip('playwright.sync_api')
    documento = '99112255'
    personal_id, clave_dataper = _crear_tecnico_movil(app, documento)
    claves_extra = ['SITE-MAT-MOVIL-UI', 'WO-MAT-MOVIL-UI']
    with app.app_context():
        sites = Proyecto.query.filter_by(nombre='SITE').one()
        entel = Proyecto.query.filter_by(nombre='FLM - ENTEL').one()
        db.session.add_all([
            NucleusData(proyecto_id=sites.id, key_value=claves_extra[0], data_json=json.dumps({
                'Site': 'SITE-MAT-MOVIL-UI', 'Nombre': 'SITE MOVIL PRUEBA',
                'Código': 'SM-98', 'Proyecto': 'FLM - ENTEL'})),
            NucleusData(proyecto_id=entel.id, key_value=claves_extra[1], data_json=json.dumps({
                'Número de WO': 'CM-20261228-00000098', 'Código Site': 'SM-98',
                'Nombre de Site': 'SITE MOVIL PRUEBA'})),
        ])
        db.session.commit()
    cliente = _sesion_movil(app, documento, personal_id)
    cookie = cliente.get_cookie('session')
    with pw.sync_playwright() as p:
        browser = p.chromium.launch()
        try:
            context = browser.new_context(viewport={'width': 390, 'height': 844},
                                          geolocation={'latitude': -12.0464, 'longitude': -77.0428},
                                          permissions=['geolocation'])
            context.add_cookies([{'name': 'session', 'value': cookie.value, 'domain': '127.0.0.1', 'path': '/'}])
            context.add_init_script("try { localStorage.setItem('nucleus-theme', 'dark'); } catch (_) {}")
            page = context.new_page()
            errors = []
            page.on('pageerror', lambda error: errors.append(str(error)))
            page.goto(servidor + '/mobile/material/liquidacion', wait_until='networkidle')
            assert page.locator('html').get_attribute('data-theme') == 'dark'
            item = page.locator('.mat-movil-item').first
            assert item.evaluate('(e) => getComputedStyle(e).backgroundColor') == 'rgb(37, 37, 37)'
            assert item.locator('.mat-movil-datos > div').first.evaluate(
                '(e) => getComputedStyle(e).backgroundColor') == 'rgb(34, 34, 34)'

            page.locator('#mat-movil-site').fill('SITE MOVIL PRUEBA')
            opcion_site = page.locator('[data-mat-combo]').first.locator('[data-combo-lista] button').filter(
                has_text='SITE MOVIL PRUEBA')
            pw.expect(opcion_site).to_be_visible()
            opcion_site.click()
            pw.expect(page.locator('#mat-movil-site')).to_have_value('SITE MOVIL PRUEBA')

            page.locator('#mat-movil-ticket').fill('CM-20261228')
            opcion_ticket = page.locator('[data-mat-combo]').nth(1).locator('[data-combo-lista] button').filter(
                has_text='CM-20261228-00000098')
            pw.expect(opcion_ticket).to_be_visible()
            opcion_ticket.click()
            pw.expect(page.locator('#mat-movil-ticket')).to_have_value('CM-20261228-00000098')
            assert not errors, errors
        finally:
            browser.close()
            with app.app_context():
                NucleusData.query.filter(NucleusData.key_value.in_(claves_extra + [clave_dataper])).delete(
                    synchronize_session=False)
                db.session.commit()
