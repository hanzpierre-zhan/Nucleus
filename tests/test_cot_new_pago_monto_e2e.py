import io
import json

import pytest
from PIL import Image

from db import db
from models import NucleusData, Proyecto

pw = pytest.importorskip('playwright.sync_api')
from test_e2e_navegador import servidor  # noqa: E402


def _png():
    archivo = io.BytesIO()
    Image.new('RGB', (16, 16), 'blue').save(archivo, format='PNG')
    return archivo.getvalue()


@pytest.mark.parametrize('tipo,tab,accion,confirmar', [
    ('Caja Chica', 'cajachica', 'Registrar pago', 'Confirmar pago'),
    ('Proveedor', 'proveedor', 'Cargar voucher', 'Confirmar depósito'),
])
def test_pago_tiene_un_solo_monto_editable(app, auth_client, servidor, tipo, tab, accion, confirmar):
    clave = 'QA-PAGO-MONTO-' + tipo.split()[0].upper()
    with app.app_context():
        proyecto = Proyecto.query.filter_by(nombre='Cotizaciones').one()
        pid = proyecto.id
        db.session.add(NucleusData(proyecto_id=pid, key_value=clave, data_json=json.dumps({
            'N° COTIZACION': clave, 'CLIENTE': 'CLARO', 'PROYECTO FLM': 'FLM - CLARO',
            'ESTADO COTIZACION': 'Aprobado', 'TIPO GASTO APROBACION': tipo, '_PAGO_PENDIENTE': '1',
            'NUMERO WO': 'QA-WO', 'NOMBRE SITE': 'QA-SITE', 'MOTIVO': 'Prueba de pago',
            'FECHA': '2026-12-18 10:00', 'SUB TOTAL + FEE': '100.80', 'ITEMS_JSON': '[]',
            'FECHA APROBACION': '2026-12-18 10:00:00',
        })))
        db.session.commit()
    prefijo_foto = '/api/cotizacion/correo/%d/%s/pago_' % (pid, clave)
    try:
        with pw.sync_playwright() as play:
            navegador = play.chromium.launch()
            contexto = navegador.new_context(viewport={'width': 1600, 'height': 1000})
            contexto.add_cookies([{'name': 'session', 'value': auth_client.get_cookie('session').value,
                                   'domain': '127.0.0.1', 'path': '/'}])
            pagina = contexto.new_page()
            pagina.route('**/api/perfil-personal', lambda ruta: ruta.fulfill(
                json={'perfil': {'fecha_nacimiento': '1990-01-01'}, 'cumpleanos': []}))
            pagina.goto(servidor + '/cot-new/')
            pagina.locator('.cn-tab[data-tab="%s"]' % tab).click()
            pagina.locator('#cc-buscar').fill(clave)
            pagina.locator('#cn-lista a.cc-codigo-link', has_text=clave).click()
            dialogo = pagina.locator('#cc-solicitud-dialogo[open]')
            dialogo.get_by_role('button', name='Entregables', exact=True).click()
            menu = dialogo.locator('.cn-menu')
            for titulo, habilitado in (('Cotización', True), ('Correo', False), ('Facturas', False)):
                item = menu.get_by_role('menuitem', name=titulo, exact=True)
                pw.expect(item).to_be_visible()
                if habilitado:
                    pw.expect(item).to_be_enabled()
                else:
                    pw.expect(item).to_be_disabled()
            dialogo.get_by_role('button', name='Entregables', exact=True).click()
            pw.expect(dialogo.locator('.cn-menu')).to_have_count(0)
            dialogo.get_by_role('button', name='Acciones', exact=True).click()
            pw.expect(dialogo.get_by_role('menuitem', name='Regresar a Cotizaciones', exact=True)).to_have_count(0)
            if tab == 'cajachica':
                pw.expect(dialogo.get_by_role('menuitem', name='A Proveedor', exact=True)).to_be_visible()
            dialogo.get_by_role('button', name='Acciones', exact=True).click()
            pw.expect(dialogo.locator('.cn-menu')).to_have_count(0)
            dialogo.get_by_role('button', name='Acciones', exact=True).click()
            dialogo.get_by_role('menuitem', name=accion, exact=True).click()
            rotulo = 'Monto pagado (S/)'
            monto = dialogo.get_by_label(rotulo, exact=True)
            pw.expect(monto).to_be_visible()
            assert monto.input_value() == ''
            pw.expect(dialogo.locator('input[type="text"]')).to_have_count(1)
            pw.expect(dialogo.get_by_text('Monto a depositar (S/)', exact=True)).to_have_count(0)
            # El monto se escribe según la captura del depósito (puede ser distinto al subtotal + FEE).
            monto.fill('50')
            monto.blur()
            dialogo.locator('input[type="file"]').set_input_files([
                {'name': 'pago_prueba_1.png', 'mimeType': 'image/png', 'buffer': _png()},
                {'name': 'pago_prueba_2.png', 'mimeType': 'image/png', 'buffer': _png()},
            ])
            with pagina.expect_response(lambda r: '/api/cot-new/pagar' in r.url and r.request.method == 'POST') as resp:
                dialogo.get_by_role('button', name=confirmar, exact=True).click()
            assert resp.value.ok, resp.value.text()
            assert resp.value.request.post_data_json['monto'] == '50'
            urls = resp.value.request.post_data_json['fotos']
            assert len(urls) == 2 and len(set(urls)) == 2
            assert all(url.startswith(prefijo_foto) and url.split('?')[0].endswith('.png') for url in urls)
            ok = pagina.locator('#nucleus-dialog-ok')
            pw.expect(ok).to_be_visible()
            ok.click()
            navegador.close()
        with app.app_context():
            datos = json.loads(NucleusData.query.filter_by(proyecto_id=pid, key_value=clave).one().data_json)
            assert datos['MONTO PAGADO'] == '50.00'
            assert datos['FOTO PAGO'] == urls[0]
            assert datos['_FOTOS_PAGO'] == urls
            assert datos['FECHA PAGO']
        assert auth_client.get(urls[0]).status_code == 200
        assert auth_client.get(urls[1]).status_code == 200
    finally:
        with app.app_context():
            NucleusData.query.filter_by(proyecto_id=pid, key_value=clave).delete()
            db.session.commit()
