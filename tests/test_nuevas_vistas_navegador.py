import json
from pathlib import Path
import re
import pytest
pw=pytest.importorskip('playwright.sync_api')
from test_e2e_navegador import servidor
from test_sustento_por_wo import caso
from test_sustento_flujo_completo import _prep
from test_cotizacion_proveedor import cotizacion
from db import db
from models import NucleusData,Proyecto


def browser_page(auth_client,p,servidor):
    browser=p.chromium.launch();context=browser.new_context(viewport={'width':1352,'height':950})
    cookie=auth_client.get_cookie('session');context.add_cookies([{'name':'session','value':cookie.value,'domain':'127.0.0.1','path':'/'}])
    page=context.new_page();page.set_default_timeout(7000);page.goto(servidor+'/',wait_until='networkidle');return browser,page


def test_aviso_movil_y_flotante_web(app, auth_client, servidor, monkeypatch):
    from datetime import datetime, timedelta
    from services import avisos

    ahora = datetime.now(avisos.LIMA)
    monkeypatch.setattr(avisos, 'PREDETERMINADO', {
        **avisos.PREDETERMINADO, 'inicio': (ahora - timedelta(hours=1)).strftime('%Y-%m-%dT%H:%M'),
        'fin': (ahora + timedelta(hours=1)).strftime('%Y-%m-%dT%H:%M'),
    })
    listado = avisos.listado
    monkeypatch.setattr(avisos, 'listado', lambda: [
        *listado(),
        {**avisos.PREDETERMINADO, 'clave': 'aviso_nucleus_segundo', 'titulo': 'Segundo aviso'},
    ])
    monkeypatch.setitem(app.config, 'FORM_PRUEBAS_ENABLED', True)
    movil = app.test_client()
    with movil.session_transaction() as sesion:
        sesion.update(form_documento='00000001', form_personal_id=1, form_login_at=ahora.timestamp())
    with pw.sync_playwright() as p:
        try:
            navegador = p.chromium.launch()
        except pw.Error:
            navegador = p.chromium.launch(channel='chrome')
        try:
            for cliente, ruta, es_movil in ((movil, '/mobile/', True), (auth_client, '/inicio', False)):
                contexto = navegador.new_context(viewport={'width': 390 if es_movil else 1280, 'height': 850})
                contexto.add_cookies([{'name': 'session', 'value': cliente.get_cookie('session').value, 'url': servidor}])
                pagina = contexto.new_page()
                pagina.route('**/mobile/datos', lambda r: r.fulfill(json={}))
                pagina.route('**/api/perfil-personal', lambda r: r.fulfill(
                    json={'perfil': {'fecha_nacimiento': '1990-02-01'}, 'cumpleanos': []}))
                pagina.goto(servidor + ruta, wait_until='domcontentloaded')
                if es_movil:
                    aviso = pagina.get_by_role('dialog', name='Cierre de rendiciones')
                    pw.expect(aviso).to_be_visible()
                    aviso.get_by_role('button', name='Cerrar y entrar').click()
                    pw.expect(aviso).to_be_hidden()
                    segundo = pagina.get_by_role('dialog', name='Segundo aviso')
                    pw.expect(segundo).to_be_visible()
                    segundo.get_by_role('button', name='Cerrar y entrar').click()
                    pagina.reload(wait_until='domcontentloaded')
                    pw.expect(aviso).to_be_hidden()
                else:
                    flotante = pagina.locator('.aviso-nucleus-flotante').filter(has_text='Cierre de rendiciones')
                    pw.expect(flotante).to_be_visible()
                    pw.expect(flotante).to_have_css('bottom', '18px')
                    pw.expect(flotante).to_have_css('width', '424px')
                    pw.expect(pagina.locator('script[src*="sla-alertas.js"]')).to_have_count(0)
                    flotante.get_by_role('button', name='Cerrar aviso').click()
                    pw.expect(flotante).to_be_hidden()
                    segundo = pagina.locator('.aviso-nucleus-flotante').filter(has_text='Segundo aviso')
                    pw.expect(segundo).to_be_visible()
                    pw.expect(pagina.locator('#aviso-inicio')).to_be_visible()
                    pagina.goto(servidor + '/configuracion/avisos', wait_until='domcontentloaded')
                    pagina.get_by_role('link', name='Nuevo aviso').click()
                    previa = pagina.get_by_role('region', name='Vista previa móvil')
                    pagina.get_by_label('Título', exact=True).fill('Aviso de prueba en vivo')
                    pagina.get_by_label('Mensaje', exact=True).fill('Contenido actualizado')
                    formulario = pagina.get_by_role('dialog', name='Nuevo aviso')
                    pw.expect(formulario.get_by_label('Título')).to_have_value('Aviso de prueba en vivo')
                    pw.expect(formulario.get_by_label('Mensaje')).to_have_value('Contenido actualizado')
                    pagina.get_by_role('checkbox', name='Móvil', exact=True).uncheck()
                    pw.expect(formulario.get_by_role('checkbox', name='Móvil')).not_to_be_checked()
                contexto.close()
        finally:
            navegador.close()


def test_cotizaciones_reune_borradores_y_aprobaciones(auth_client, servidor):
    filas = [
        {'id': 901, 'key': 'QA-BORRADOR', 'pestanas': ['registro', 'pendientes'], 'items': [], 'monto': '0',
         'ESTADO COTIZACION': 'Pdt. Cotización'},
        {'id': 902, 'key': 'QA-CLIENTE', 'pestanas': ['cliente'], 'items': [], 'monto': '100',
         'ESTADO COTIZACION': 'En Aprobación', 'GENERADA': '1'},
    ]
    with pw.sync_playwright() as p:
        try:
            navegador = p.chromium.launch()
        except pw.Error:
            navegador = p.chromium.launch(channel='chrome')
        try:
            contexto = navegador.new_context(viewport={'width': 1400, 'height': 900})
            cookie = auth_client.get_cookie('session')
            contexto.add_cookies([{'name': 'session', 'value': cookie.value, 'url': servidor}])
            pagina = contexto.new_page()
            pagina.route('**/api/perfil-personal', lambda ruta: ruta.fulfill(
                json={'perfil': {'fecha_nacimiento': '1990-02-01'}, 'cumpleanos': []}))
            pagina.route('**/api/cot-new/lista', lambda ruta: ruta.fulfill(json={'cotizaciones': filas}))
            pagina.goto(servidor + '/cot-new/', wait_until='domcontentloaded')
            borrador = pagina.get_by_role('link', name='QA-BORRADOR')
            cliente = pagina.get_by_role('link', name='QA-CLIENTE')
            pw.expect(borrador).to_be_visible()
            pw.expect(cliente).to_have_count(0)
            pw.expect(pagina.locator('#cn-etapas')).to_have_count(0)
            pw.expect(pagina.get_by_role('button', name='Devolver a borrador')).to_have_count(0)
            # En Cotizaciones, Acciones ya permite agregar CM / Site sin activar el filtro.
            fila_borrador = borrador.locator('xpath=ancestor::*[contains(@class,"cc-fila")][1]')
            fila_borrador.get_by_role('button', name='Acciones', exact=True).click()
            pw.expect(pagina.get_by_role('menuitem', name='Agregar CM / Site', exact=True)).to_be_visible()
            pagina.keyboard.press('Escape')
            # Pdt. Aprobación reúne los casos que esperan aprobación del cliente.
            pagina.locator('.cn-tab[data-tab="aprobacion"]').click()
            pw.expect(cliente).to_be_visible()
            pw.expect(borrador).to_have_count(0)
            fila_cliente = cliente.locator('xpath=ancestor::*[contains(@class,"cc-fila")][1]')
            fila_cliente.get_by_role('button', name='Acciones', exact=True).click()
            for titulo in ('Aprobar', 'Anular', 'Agregar CM / Site'):
                pw.expect(pagina.get_by_role('menuitem', name=titulo, exact=True)).to_be_visible()
            pagina.keyboard.press('Escape')
            pagina.locator('.cn-tab[data-tab="cotizaciones"]').click()
            pw.expect(pagina.get_by_role('tab', name='WO / Site pendiente')).to_have_count(0)
            pendientes = pagina.get_by_role('button', name='WO / Site pendiente')
            pendientes.click()
            pw.expect(borrador).to_be_visible()
            pw.expect(cliente).to_have_count(0)
            fila_borrador = borrador.locator('xpath=ancestor::*[contains(@class,"cc-fila")][1]')
            fila_borrador.get_by_role('button', name='Acciones', exact=True).click()
            pw.expect(pagina.get_by_role('menuitem', name='Agregar CM / Site', exact=True)).to_be_visible()
            pagina.keyboard.press('Escape')
            pendientes.click()
            pw.expect(borrador).to_be_visible()
            pagina.get_by_role('button', name='Nueva Cotización', exact=True).click()
            pw.expect(pagina.get_by_label('Solicitante', exact=True)).to_have_value('')
            pw.expect(pagina.get_by_role('button', name='Guardar borrador')).to_be_visible()
            pw.expect(pagina.get_by_role('button', name='Continuar a ítems')).to_be_visible()
            solicitudes = [
                {'id': 901, 'codigo': 'QA-CC-PENDIENTE', 'proyecto': 'CLARO', 'estado': 'PENDIENTE',
                 'etapas': ['validacion', 'pendientes'], 'faltan': ['CM'], 'formulario': {'site': 'SITE QA'}, 'items': [], 'total': 100},
                {'id': 902, 'codigo': 'QA-CC-COMPLETA', 'proyecto': 'CLARO', 'estado': 'PENDIENTE',
                 'etapas': ['validacion'], 'formulario': {'site': 'SITE QA', 'wo': 'CM-QA'}, 'items': [], 'total': 100},
            ]
            pagina.route('**/api/caja-chica/solicitudes', lambda ruta: ruta.fulfill(json={'solicitudes': solicitudes}))
            pagina.goto(servidor + '/caja-chica/', wait_until='domcontentloaded')
            pw.expect(pagina.get_by_role('tab', name='CM / Site pendiente')).to_have_count(0)
            completa = pagina.get_by_text('QA-CC-COMPLETA', exact=True)
            pw.expect(completa).to_be_visible()
            pendientes = pagina.get_by_role('button', name='CM / Site pendiente')
            pendientes.click()
            pw.expect(completa).to_have_count(0)
            pw.expect(pagina.get_by_text('QA-CC-PENDIENTE', exact=True)).to_be_visible()
            pw.expect(pagina.get_by_role('button', name='Completar CM / Site')).to_be_visible()
            pendientes.click()
            pw.expect(completa).to_be_visible()
        finally:
            navegador.close()


def test_abastecimiento_prueba_abre_como_celular(auth_client, servidor):
    with pw.sync_playwright() as p:
        opciones_camara = ['--use-fake-device-for-media-stream', '--use-fake-ui-for-media-stream']
        try:
            navegador = p.chromium.launch(args=opciones_camara)
        except pw.Error:
            navegador = p.chromium.launch(channel='chrome', args=opciones_camara)
        try:
            contexto = navegador.new_context(viewport={'width': 1280, 'height': 900}, permissions=['camera'])
            cookie = auth_client.get_cookie('session')
            contexto.add_cookies([{'name': 'session', 'value': cookie.value, 'url': servidor}])
            pagina = contexto.new_page()
            pagina.route('**/api/perfil-personal', lambda ruta: ruta.fulfill(
                json={'perfil': {'fecha_nacimiento': '1990-02-01'}, 'cumpleanos': []}))
            pagina.route('**/abastecimiento/catalogos?*ticket=CM*', lambda ruta: ruta.fulfill(
                json={'tickets': ['CM-20261124-00000018']}))
            pagina.goto(servidor + '/abastecimiento/', wait_until='domcontentloaded')
            validacion = pagina.get_by_role('link', name='Validación')
            qr = pagina.get_by_role('link', name='Generación QR')
            pw.expect(validacion).to_have_css('text-decoration-line', 'none')
            assert validacion.evaluate("e => getComputedStyle(e).getPropertyValue('--cc-color')") != qr.evaluate(
                "e => getComputedStyle(e).getPropertyValue('--cc-color')")
            assert pagina.locator('[data-ab-buscar]').count() == 1
            assert pagina.locator('#ab-abrir-prueba').count() == 0
            movil_ctx = navegador.new_context(viewport={'width': 390, 'height': 844}, permissions=['camera'])
            movil_ctx.add_cookies([{'name': 'session', 'value': cookie.value, 'url': servidor}])
            movil = movil_ctx.new_page()
            movil.route('**/api/perfil-personal', lambda ruta: ruta.fulfill(
                json={'perfil': {'fecha_nacimiento': '1990-02-01'}, 'cumpleanos': []}))
            movil.route('**/abastecimiento/catalogos?*ticket=CM*', lambda ruta: ruta.fulfill(
                json={'tickets': ['CM-20261124-00000018']}))
            movil.goto(servidor + '/abastecimiento/prueba/', wait_until='domcontentloaded')
            pantalla = movil
            pw.expect(pantalla.get_by_text('TOTAL POR RENDIR')).to_be_visible()
            pantalla.locator('.mobile-ajustes summary').press('Enter')
            pantalla.get_by_role('link', name='Editar perfil').press('Enter')
            foto_perfil = pantalla.get_by_role('button', name='Foto frontal de perfil')
            pw.expect(foto_perfil).to_have_attribute('data-camara', 'user')
            foto_perfil.press('Enter')
            camara_perfil = pantalla.get_by_role('dialog', name='Foto frontal de perfil')
            disparador_perfil = camara_perfil.get_by_role('button', name='Tomar foto')
            pw.expect(disparador_perfil).to_be_enabled()
            disparador_perfil.press('Enter')
            camara_perfil.get_by_role('button', name='Enviar').press('Enter')
            assert pantalla.locator('input[name="foto"]').evaluate('(input) => input.files[0].type') == 'image/jpeg'
            pantalla.get_by_role('button', name='Quitar foto').press('Enter')
            assert pantalla.locator('input[name="foto"]').evaluate('(input) => input.files.length') == 0
            pantalla.get_by_role('link', name='Volver al inicio').press('Enter')
            pantalla.get_by_role('link', name='Asistencia').press('Enter')
            pw.expect(pantalla.get_by_role('heading', name='Asistencia')).to_be_visible()
            pantalla.get_by_role('link', name='Volver a Nucleus').press('Enter')
            pantalla.get_by_role('link', name='Abastecimiento').press('Enter')
            pw.expect(pantalla.get_by_role('heading', name='Abastecimiento')).to_be_visible()
            pw.expect(pantalla.get_by_text('Modo de prueba · Técnico simulado')).to_have_count(0)
            pantalla.get_by_role('link', name='Bandeja').press('Enter')
            pw.expect(pantalla.get_by_role('heading', name='Mis pedidos')).to_be_visible()
            pw.expect(pantalla.get_by_role('navigation', name='Opciones de Abastecimiento')).to_have_count(0)
            pantalla.get_by_role('link', name='Volver a Abastecimiento').press('Enter')
            pantalla.get_by_role('link', name='Solicitar').press('Enter')
            pw.expect(pantalla.get_by_role('heading', name='Solicitar combustible')).to_be_visible()
            pantalla.locator('input[name="cm"]').fill('cm-20261124')
            pw.expect(pantalla.locator('datalist option[value="CM-20261124-00000018"]')).to_have_count(1)
            pw.expect(pantalla.get_by_label('Galones solicitados')).to_have_attribute('step', '0.1')
            assert pantalla.get_by_label('Código único del site').count() == 0
            pw.expect(pantalla.get_by_role('button', name='Tablero del vehículo antes del llenado')).to_be_visible()
            pantalla.get_by_label('Tipo de pedido').select_option('generador', timeout=5000)
            pw.expect(pantalla.get_by_label('Generador registrado')).to_be_visible()
            pw.expect(pantalla.get_by_role('button', name='Medidor del generador antes del llenado')).to_be_visible()
            campo_foto = pantalla.locator('[data-foto-unidad="generador"]')
            campo_foto.get_by_role('button', name='Medidor del generador antes del llenado').press('Enter')
            camara = pantalla.get_by_role('dialog', name='Medidor del generador antes del llenado')
            pw.expect(camara.locator('video')).to_be_visible()
            pw.expect(camara.get_by_role('button', name='Tomar foto')).to_be_enabled()
            medidas = camara.evaluate("(e) => [e.clientWidth, e.clientHeight, innerWidth, innerHeight]")
            assert abs(medidas[0] - medidas[2]) <= 1 and abs(medidas[1] - medidas[3]) <= 1, medidas
            pw.expect(camara.get_by_role('button', name='Volver')).to_be_visible()
            camara.get_by_role('button', name='Tomar foto').press('Enter')
            pw.expect(camara.get_by_role('img', name='Vista previa de la captura')).to_be_visible()
            camara.get_by_role('button', name='Rechazar').press('Enter')
            pw.expect(camara.get_by_role('button', name='Tomar foto')).to_be_visible()
            camara.get_by_role('button', name='Tomar foto').press('Enter')
            camara.get_by_role('button', name='Enviar').press('Enter')
            previa = campo_foto.get_by_role('img')
            pw.expect(previa).to_be_visible()
            campo_foto.get_by_role('button', name='Quitar foto').press('Enter')
            pw.expect(campo_foto.locator('img')).to_be_hidden()

            movil_ctx.close()
            pagina.get_by_role('link', name=re.compile(r'^Generadores \d+$')).click()
            pagina.wait_for_load_state('domcontentloaded')
            pw.expect(pagina.locator('#ab-form-generador')).to_have_count(0)
            pagina.locator('.ab-catalogo-manual > summary').click()
            pagina.get_by_role('button', name='Ordenar QR asignado').click()
            pw.expect(pagina.locator('th[data-columna="1"]')).to_have_attribute('aria-sort', 'ascending')
            pagina.get_by_role('button', name='Filtrar Zona').click()
            filtro = pagina.get_by_role('dialog', name='Filtrar Zona')
            pw.expect(filtro).to_be_visible()
            filtro.get_by_role('button', name='Limpiar').click()
            pagina.get_by_role('searchbox', name='Buscar en QR asignado').fill('QR-QUE-NO-EXISTE-9922')
            pw.expect(pagina.locator('[data-sin-resultados]')).to_be_visible()
            pagina.get_by_role('link', name='Registrar generador').click()
            pw.expect(pagina.locator('#ab-form-generador')).to_be_visible()
        finally:
            navegador.close()


def test_cerrar_guarda_textos_y_fallo_no_los_descarta(app,auth_client,servidor,caso):
    from test_cotizacion_ficha_navegador import _marcar_atendido, _abrir_ficha
    _prep(app, caso, 'WO-SUST-1')
    _marcar_atendido(app, caso)
    auth_client.get('/switch_project/%s' % caso['cot'])
    with pw.sync_playwright() as p:
        browser, page = browser_page(auth_client, p, servidor)
        try:
            page.evaluate("localStorage.setItem('cn-tab','atendido')")
            page.reload(wait_until='networkidle')
            codigo = page.locator('a.cc-codigo-link', has_text='COT-SUST-TEST')
            modal = page.get_by_role('dialog', name=re.compile(r'^Ficha de sustento'))
            campo = modal.get_by_label('Antecedentes')
            cerrar = modal.get_by_role('button', name='Cerrar detalle')
            codigo.click()
            _abrir_ficha(page)
            campo.fill('Texto conservado al cerrar')
            cerrar.click()
            pw.expect(modal).to_be_hidden()
            codigo.click()
            _abrir_ficha(page)
            pw.expect(campo).to_have_value('Texto conservado al cerrar')
            campo.fill('NO DESCARTAR')
            page.route('**/api/cotizacion/sustento/wo', lambda route: route.fulfill(
                status=503, json={'error': 'Error temporal'},
            ))
            cerrar.click()
            pw.expect(modal.get_by_text('Error temporal')).to_be_visible()
            pw.expect(campo).to_have_value('NO DESCARTAR')
        finally:
            browser.close()


def test_proveedor_seleccion_multiple_y_reabrir(app,auth_client,servidor,cotizacion):
    pid, key = cotizacion
    auth_client.get('/switch_project/%s' % pid)
    aprobado = auth_client.post('/api/cotizacion/accion', json={
        'key': key, 'accion': 'conformar_aprobacion', 'tipo_gasto_aprobacion': 'Proveedor',
    })
    assert aprobado.status_code == 200, aprobado.json
    with app.app_context():
        fila = NucleusData.query.filter_by(proyecto_id=pid, key_value=key).one()
        datos = json.loads(fila.data_json)
        datos['FECHA PAGO'] = '2026-12-10'
        datos['N° COTIZACION'] = key
        datos['CLIENTE'] = 'CLARO'
        datos['FECHA'] = '2026-12-10'
        fila.data_json = json.dumps(datos)
        db.session.commit()
        from blueprints.cot_new import pestana_de
        assert pestana_de(datos) == 'oc', datos
    with pw.sync_playwright() as p:
        browser, page = browser_page(auth_client, p, servidor)
        try:
            page.evaluate("localStorage.setItem('cn-tab','oc')")
            page.goto(servidor + '/cot-new/', wait_until='networkidle')
            codigo = page.locator('a.cc-codigo-link', has_text=key)
            dialogo = page.locator('#cc-solicitud-dialogo')
            codigo.click()
            dialogo.get_by_role('button', name='Acciones', exact=True).click()
            dialogo.get_by_role('menuitem', name='Factura', exact=True).click()
            modal = page.get_by_role('dialog', name='Factura y OC · ' + key)
            for i, (factura, oc, subtotal) in enumerate([('F-1', 'OC-1', '100'), ('F-2', 'OC-2', '23.50')]):
                if i:
                    modal.get_by_role('button', name='Agregar factura').click()
                fila = modal.locator('.cn-factura').nth(i)
                fila.get_by_label('N.º factura').fill(factura)
                fila.get_by_label('N.º OC').fill(oc)
                fila.get_by_label('Subtotal (S/)').fill(subtotal)
                fila.locator('input[type=file]').set_input_files({
                    'name': f'factura-{i}.pdf', 'mimeType': 'application/pdf', 'buffer': b'%PDF test',
                })
                pw.expect(fila).to_contain_text(f'factura-{i}.pdf')
            pw.expect(modal.get_by_text('S/ 123.50', exact=True)).to_be_visible()
            dialogo.locator('#cn-dialogo-acciones').get_by_role('button', name='Guardar factura y OC', exact=True).click()
            pw.expect(modal).to_be_hidden()
            with app.app_context():
                fila = NucleusData.query.filter_by(proyecto_id=pid, key_value=key).one()
                registros = json.loads(fila.data_json)['_PROVEEDOR_REGISTROS']
                assert [r['factura'] for r in registros] == ['F-1', 'F-2']
        finally:
            browser.close()


def test_claro_graficos_filtros_y_movil(app,auth_client,servidor,tmp_path):
    ids=[]
    with app.app_context():
        pid=Proyecto.query.filter_by(nombre='FLM - CLARO').one().id
        for n in range(36):
            d = {
                'Ticket Id': f'CM-DASH-{n}', 'Task Type': 'CM', 'Task Status': 'completed',
                'Create Time': '2030-01-10 08:00:00', 'Dispatch Time': '2030-01-10 09:00:00',
                'Complete Time': '2030-01-10 20:00:00', 'SLA Status': 'normal',
                'FM Office': 'QA CENTRO' if n % 2 else 'QA SUR',
                'Assign To FME Full Name': f'Técnico {n % 3}',
            }
            row=NucleusData(proyecto_id=pid,key_value=d['Ticket Id'],data_json=json.dumps(d));db.session.add(row);db.session.flush();ids.append(row.id)
        db.session.commit()
    try:
        with pw.sync_playwright() as p:
            browser,page=browser_page(auth_client,p,servidor)
            try:
                errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
                page.goto(servidor+'/analytics/claro',wait_until='networkidle')
                pw.expect(page.get_by_role('img', name='Cumplimiento de SLA por día')).to_be_visible()
                flujo = page.locator('.dor-kpi').filter(has=page.get_by_role('heading', name='Flujo del periodo'))
                despachados = flujo.locator('.dor-triple > div').filter(has_text='Despachados')
                pw.expect(despachados).to_contain_text('36')
                oficina = page.locator('#dor-oficina')
                oficina.get_by_role('button', name='Todas').click()
                oficina.get_by_role('checkbox', name='QA CENTRO', exact=True).check()
                pw.expect(despachados).to_contain_text('18')
                page.get_by_role('button', name='7 días').click()
                pw.expect(despachados).to_contain_text('18')
                page.get_by_role('button', name='Limpiar filtros').click()
                pw.expect(despachados).to_contain_text('36')
                for width in (1352,390):
                    page.set_viewport_size({'width':width,'height':950});page.evaluate('document.body.classList.add("dark-mode")')
                    assert page.locator('.dor-page').evaluate('(e)=>e.scrollWidth<=e.clientWidth+1')
                    page.screenshot(path=str(tmp_path/f'claro-{width}.png'),full_page=True)
                assert not errors,errors
            finally:browser.close()
    finally:
        with app.app_context():NucleusData.query.filter(NucleusData.id.in_(ids)).delete(synchronize_session=False);db.session.commit()


def test_material_y_dataper_formularios(auth_client, servidor):
    auth_client.post('/api/perfil-personal', json=dict(primer_nombre='Ana', segundo_nombre='',
        apellido_paterno='Pérez', apellido_materno='Rojas', fecha_nacimiento='1990-01-02'))
    with pw.sync_playwright() as p:
        browser, page = browser_page(auth_client, p, servidor)
        try:
            def cargar_personal(route):
                respuesta = route.fetch()
                datos = respuesta.json()
                datos['filas'].insert(0, {'id': 12345, 'key': '99999999', 'pestana': 'CLARO',
                    'datos': {'DOCUMENTO': '99999999', 'TECNICO': 'Persona de prueba', 'PROYECTO': 'FLM - CLARO',
                              'ESTADO': 'CESADO', 'CARGO': 'Técnico de mantenimiento'},
                    'foto_perfil': '/static/test-avatar.svg'})
                route.fulfill(response=respuesta, json=datos)

            page.route('**/api/vista/dataper/lista', cargar_personal)
            page.route('**/static/test-avatar.svg', lambda route: route.fulfill(
                status=200, content_type='image/svg+xml',
                body='<svg xmlns="http://www.w3.org/2000/svg" width="40" height="40"><rect width="40" height="40" fill="#38bdf8"/></svg>'))
            for slug in ('material', 'dataper'):
                with page.expect_response(lambda r: r.url.endswith(f'/api/vista/{slug}/lista')):
                    page.goto(f'{servidor}/vista/{slug}/')
                page.locator('#vn-nuevo').click()
                dialogo = page.locator('#cc-solicitud-dialogo')
                pw.expect(dialogo).to_be_visible()
                if slug == 'material':
                    for campo in ('COD_MATERIAL', 'DESCRIPCION_MATERIAL', 'PROYECTO', 'UM', 'TIPO'):
                        pw.expect(dialogo.locator(f'[data-campo="{campo}"]')).to_have_count(1)
                    dialogo.get_by_role('button', name='Conector RJ45 categoría 6', exact=False).click()
                    pw.expect(dialogo.locator('[data-campo="DESCRIPCION_MATERIAL"]')).to_have_value('Conector RJ45 categoría 6')
                    pw.expect(dialogo.locator('[data-campo="PROYECTO"]')).to_have_value('FLM - CLARO')
                    pw.expect(dialogo.locator('[data-campo="COD_MATERIAL"]')).to_have_value('')
                else:
                    for titulo in ('Identificación', 'Datos de trabajo', 'Contacto', 'Ubicación'):
                        pw.expect(dialogo.get_by_role('heading', name=titulo, exact=True)).to_be_visible()
                    pw.expect(dialogo.locator('[data-campo="DOCUMENTO"]')).to_have_count(1)
                    page.set_viewport_size({'width': 390, 'height': 780})
                    assert dialogo.evaluate('(e) => e.scrollWidth <= e.clientWidth + 1')
                    dialogo.get_by_role('button', name='Cerrar', exact=True).click()
                    page.set_viewport_size({'width': 1280, 'height': 800})
                    switch_estado = page.locator('#vn-estado-switch')
                    assert switch_estado.get_attribute('aria-checked') == 'true'
                    pw.expect(switch_estado).to_contain_text('Activo')
                    fila = page.locator('.vn-fila-cesada').filter(has_text='99999999')
                    pw.expect(fila).to_have_count(0)
                    switch_estado.click()
                    assert switch_estado.get_attribute('aria-checked') == 'false'
                    pw.expect(switch_estado).to_contain_text('Cesado')
                    pw.expect(fila).to_be_visible()
                    for oscuro in (False, True):
                        page.evaluate('(oscuro) => document.body.classList.toggle("dark-mode", oscuro)', oscuro)
                        colores = fila.evaluate('''fila => [fila, ...fila.querySelectorAll('.cc-seleccion, .cc-col-acciones')]
                            .map(celda => getComputedStyle(celda).backgroundColor)''')
                        assert len(colores) == 3 and len(set(colores)) == 1
                    assert fila.evaluate('e => getComputedStyle(e).borderBottomColor') == 'rgb(56, 59, 69)'
                    avatar = fila.locator('.vn-avatar')
                    pw.expect(avatar.locator('img')).to_be_visible()
                    assert avatar.evaluate('''e => {
                      const s = getComputedStyle(e), r = e.getBoundingClientRect();
                      return r.width === r.height && s.borderRadius === '50%' && s.overflow === 'hidden'
                        && getComputedStyle(e.querySelector('img')).clipPath === 'circle(50%)';
                    }''')
                    pw.expect(fila.locator('.vn-cargo')).to_contain_text('TÉCNICO DE MANTENIMIENTO')
                    estilo_fila = fila.evaluate('''e => {
                      const s = getComputedStyle(e);
                      return {font: parseFloat(s.fontSize), alto: parseFloat(s.minHeight),
                        interlineado: parseFloat(s.lineHeight), relleno: parseFloat(s.paddingTop)};
                    }''')
                    assert estilo_fila['font'] >= 12 and estilo_fila['alto'] <= 44
                    assert estilo_fila['interlineado'] < 17 and estilo_fila['relleno'] <= 6
                    page.get_by_role('button', name='Acciones de Persona de prueba', exact=True).click()
                    assert page.locator('.vn-menu-acciones').bounding_box()['width'] < 180
                    menuitems = page.get_by_role('menuitem').all_text_contents()
                    assert [x.strip() for x in menuitems] == ['Editar', 'Reactivar', 'Resetear']
                    page.get_by_role('menuitem', name='Editar', exact=True).click()
                    pw.expect(dialogo.get_by_role('heading', name='Identificación', exact=True)).to_be_visible()
                    pw.expect(dialogo.locator('[data-campo="DOCUMENTO"]')).to_have_value('99999999')
        finally:
            browser.close()
