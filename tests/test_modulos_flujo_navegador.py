import json

import pytest

from db import db
from models import CajaChicaSolicitud, NucleusData, Proyecto

pw = pytest.importorskip('playwright.sync_api')
from test_e2e_navegador import servidor  # noqa: E402


def _fila(app, key, datos):
    with app.app_context():
        pid = Proyecto.query.filter_by(nombre='Cotizaciones').one().id
        f = NucleusData(proyecto_id=pid, key_value=key, data_json=json.dumps({
            'N° COTIZACION': key, 'CLIENTE': 'CLARO', 'NOMBRE CLIENTE': 'Cliente Demo',
            'ESTADO COTIZACION': 'Aprobado', 'NUMERO WO': 'CM-20261228-00000001',
            'NOMBRE SITE': 'SITE DEMO', 'MOTIVO': 'Servicio de prueba', 'TIPO DE GASTO': 'Refacturable',
            'SUPERVISOR': 'Supervisor Demo', 'SUB TOTAL + FEE': '100.00', 'ITEMS_JSON': '[]',
            'FECHA APROBACION': '2026-12-28 10:00:00', **datos}))
        db.session.add(f); db.session.commit()
        return f.id


def test_smoke_ui_modulos(app, auth_client, servidor):
    claves = {
        'QA-UI-COT': {'ESTADO COTIZACION': 'Aprobado'},
        'QA-UI-PROV': {'ESTADO COTIZACION': 'Aprobado', 'TIPO GASTO APROBACION': 'Proveedor', 'FECHA PAGO': '2026-12-28 11:00:00'},
        'QA-UI-VOUCHER': {'ESTADO COTIZACION': 'Aprobado', 'TIPO GASTO APROBACION': 'Proveedor'},
        'QA-UI-TRA': {'ESTADO COTIZACION': 'Aprobado', 'TIPO GASTO APROBACION': 'Tránsito', 'FECHA PAGO': '2026-12-28 11:00:00', 'MONTO TRANSITO': '50.00'},
        'QA-UI-DOC': {'ESTADO COTIZACION': 'Atendido', 'TIPO GASTO APROBACION': 'Caja Chica', 'OP_ESTADO': 'culminado'},
        'QA-UI-ATENDIDO': {
            'ESTADO COTIZACION': 'Atendido', 'TIPO GASTO APROBACION': 'Proveedor', 'FECHA PAGO': '2026-12-28 11:00:00',
            'MONTO PAGADO': '100.00', 'NOMBRE DE PROVEEDOR': 'Proveedor QA', 'NUMERO FACTURA PROVEEDOR': 'F-QA',
            'NUMERO OC PROVEEDOR': 'OC-QA', 'SUBTOTAL FACTURA PROVEEDOR': '100.00', 'FECHA FACTURA PROVEEDOR': '2026-12-28 12:00:00',
            '_MOVIMIENTOS_PAGO': [{'accion': 'pagar QA', 'por': 'tester', 'fecha': '2026-12-28 11:00:00', 'detalle': 'Voucher QA'}],
            '_PROVEEDOR_REGISTROS': [{'factura': 'F-QA', 'oc': 'OC-QA', 'subtotal': '100.00',
                                      'url': '/api/cotizacion/correo/8/QA-UI-ATENDIDO/factura.pdf'}],
        },
    }
    for k, d in claves.items():
        _fila(app, k, d)
    try:
        with pw.sync_playwright() as play:
            navegador = play.chromium.launch()
            contexto = navegador.new_context(viewport={'width': 1600, 'height': 1000})
            contexto.add_cookies([{'name': 'session', 'value': auth_client.get_cookie('session').value,
                                   'domain': '127.0.0.1', 'path': '/'}])
            pagina = contexto.new_page()
            errores = []
            pagina.on('pageerror', lambda e: errores.append(str(e)))
            pagina.route('**/api/perfil-personal', lambda ruta: ruta.fulfill(
                json={'perfil': {'fecha_nacimiento': '1990-01-01'}, 'cumpleanos': []}))
            pagina.goto(servidor + '/cot-new/', wait_until='networkidle')
            pagina.locator('.cn-tab[data-tab="aprobados"]').click()
            pagina.locator('#cc-buscar').fill('QA-UI-COT')
            pw.expect(pagina.locator('#cn-lista a.cc-codigo-link', has_text='QA-UI-COT')).to_be_visible()
            pagina.locator('#cn-lista a.cc-codigo-link', has_text='QA-UI-COT').click()
            dialogo = pagina.locator('#cc-solicitud-dialogo[open]')
            dialogo.get_by_role('button', name='Acciones', exact=True).click()
            # En Aprobados ya no se enruta desde Cotizaciones: solo queda Anular (y Editar CM / Site).
            for titulo in ('A Proveedor', 'A Caja Chica', 'A Tránsito', 'A Compras'):
                pw.expect(dialogo.get_by_role('menuitem', name=titulo, exact=True)).to_have_count(0)
            pw.expect(dialogo.get_by_role('menuitem', name='Anular', exact=True)).to_be_visible()
            pagina.keyboard.press('Escape')

            pagina.goto(servidor + '/proveedor/', wait_until='networkidle')
            pagina.locator('.cn-tab[data-tab="proveedor"]').click()
            pagina.locator('#cc-buscar').fill('QA-UI-VOUCHER')
            enlace_prov = pagina.locator('#cn-lista a.cc-codigo-link', has_text='QA-UI-VOUCHER')
            pw.expect(enlace_prov).to_be_visible()
            enlace_prov.click()
            dialogo = pagina.locator('#cc-solicitud-dialogo[open]')
            dialogo.get_by_role('button', name='Acciones', exact=True).click()
            for titulo in ('Cargar voucher', 'Mover a Caja Chica', 'Mover a Compras'):
                pw.expect(dialogo.get_by_role('menuitem', name=titulo, exact=True)).to_be_visible()
            pw.expect(dialogo.get_by_role('menuitem', name='Regresar a Cotizaciones', exact=True)).to_have_count(0)
            pagina.keyboard.press('Escape')

            pagina.locator('.cn-tab[data-tab="oc"]').click()
            pagina.locator('#cc-buscar').fill('QA-UI-PROV')
            pw.expect(pagina.locator('#cn-lista a.cc-codigo-link', has_text='QA-UI-PROV')).to_be_visible()
            pagina.locator('.cn-tab[data-tab="proveedor"]').click()
            pagina.locator('#cc-buscar').fill('QA-UI-PROV')
            pw.expect(pagina.locator('#cn-lista a.cc-codigo-link', has_text='QA-UI-PROV')).to_have_count(0)

            pagina.goto(servidor + '/caja-chica/', wait_until='networkidle')
            pagina.locator('.cc-tab[data-tab="transito"]').click()
            pagina.locator('#cc-buscar').fill('QA-UI-TRA')
            fila_tra = pagina.locator('#cc-lista .cc-fila-solicitud', has_text='QA-UI-TRA')
            pw.expect(fila_tra.locator('a.cc-codigo-link', has_text='QA-UI-TRA')).to_be_visible()
            fila_tra.get_by_role('button', name='Acciones', exact=True).click()
            menu_tra = pagina.locator('.cn-menu')
            for titulo in ('Derivar a Proveedor', 'Derivar a Compras', 'Anular'):
                pw.expect(menu_tra.get_by_role('menuitem', name=titulo, exact=True)).to_be_visible()
            pagina.keyboard.press('Escape')

            pagina.goto(servidor + '/documentacion/', wait_until='networkidle')
            pagina.locator('#cc-buscar').fill('QA-UI-DOC')
            pw.expect(pagina.locator('#op-lista a.cc-codigo-link', has_text='QA-UI-DOC')).to_be_visible()

            # Ojo en Atendido: muestra detalle completo, historial, movimientos y todos los datos.
            pagina.goto(servidor + '/proveedor/', wait_until='networkidle')
            pagina.locator('.cn-tab[data-tab="atendido"]').click()
            pagina.locator('#cc-buscar').fill('QA-UI-ATENDIDO')
            fila_atendido = pagina.locator('#cn-lista .cc-fila-solicitud', has_text='QA-UI-ATENDIDO')
            pw.expect(fila_atendido).to_be_visible()
            fila_atendido.get_by_role('button', name='Ver detalle', exact=True).click()
            dialogo = pagina.locator('#cc-solicitud-dialogo[open]')
            pw.expect(dialogo.get_by_text('Historial y movimientos', exact=True)).to_be_visible()
            pw.expect(dialogo.get_by_text('Movimientos registrados', exact=False)).to_be_visible()
            pw.expect(dialogo.get_by_text('pagar QA', exact=False).first).to_be_visible()
            pw.expect(dialogo.get_by_text('Voucher QA', exact=False).first).to_be_visible()
            pw.expect(dialogo.get_by_text('Todos los datos', exact=False)).to_be_visible()
            pw.expect(dialogo.get_by_text('NOMBRE DE PROVEEDOR', exact=True)).to_be_visible()
            pw.expect(dialogo.get_by_text('Archivos y enlaces', exact=False)).to_be_visible()
            pw.expect(dialogo.get_by_role('link', name='Factura F-QA · OC OC-QA · S/ 100.00')).to_be_visible()
            assert not errores, errores
            navegador.close()
    finally:
        with app.app_context():
            pid = Proyecto.query.filter_by(nombre='Cotizaciones').one().id
            NucleusData.query.filter(NucleusData.proyecto_id == pid, NucleusData.key_value.in_(list(claves))).delete(synchronize_session=False)
            db.session.commit()
