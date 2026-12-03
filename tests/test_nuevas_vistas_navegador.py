import json
from pathlib import Path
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
    page=context.new_page();page.goto(servidor+'/',wait_until='networkidle');return browser,page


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
                    previa = pagina.get_by_role('region', name='Vista previa móvil')
                    pagina.get_by_label('Título', exact=True).fill('Aviso de prueba en vivo')
                    pagina.get_by_label('Mensaje', exact=True).fill('Contenido actualizado')
                    pw.expect(previa.get_by_role('heading', name='Aviso de prueba en vivo')).to_be_visible()
                    pw.expect(previa.get_by_text('Contenido actualizado')).to_be_visible()
                    previa.get_by_role('button', name='Cerrar y entrar').click()
                    pw.expect(previa.get_by_text('Contenido actualizado')).to_be_hidden()
                    previa.get_by_role('button', name='Volver a mostrar aviso').click()
                    pw.expect(previa.get_by_text('Contenido actualizado')).to_be_visible()
                    pagina.get_by_role('checkbox', name='Móvil', exact=True).uncheck()
                    pw.expect(previa.get_by_text('Móvil está desactivado para este aviso.')).to_be_visible()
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
            pw.expect(cliente).to_be_visible()
            pw.expect(pagina.locator('#cn-etapas')).to_have_count(0)
            pw.expect(pagina.get_by_role('button', name='Devolver a borrador')).to_have_count(0)
            fila_cliente = cliente.locator('xpath=ancestor::*[contains(@class,"cc-fila")][1]')
            for titulo in ('Registrar aprobación del cliente', 'Anular'):
                pw.expect(fila_cliente.get_by_role('button', name=titulo)).to_be_visible()
            pw.expect(pagina.get_by_role('tab', name='WO / Site pendiente')).to_have_count(0)
            pendientes = pagina.get_by_role('button', name='WO / Site pendiente')
            pendientes.click()
            pw.expect(borrador).to_be_visible()
            pw.expect(cliente).to_have_count(0)
            pw.expect(pagina.get_by_role('button', name='Completar WO y site')).to_be_visible()
            pendientes.click()
            pw.expect(cliente).to_be_visible()
            pagina.get_by_role('button', name='Nuevo registro').click()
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
            assert pagina.locator('#ab-abrir-prueba .fa-mobile-screen-button').count() == 1
            pagina.get_by_role('link', name='Registrar pedido de prueba').click()
            modal = pagina.get_by_role('dialog', name='Nucleus Mobile · Vista del técnico')
            pw.expect(modal).to_be_visible()
            pantalla = modal.frame_locator('iframe')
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
            pw.expect(pantalla.get_by_role('heading', name='Asistencia de hoy')).to_be_visible()
            pw.expect(pantalla.get_by_text('La marcación no se guarda.', exact=False)).to_be_visible()
            pantalla.get_by_role('link', name='Volver', exact=True).press('Enter')
            pantalla.get_by_role('link', name='Abastecimiento').press('Enter')
            pw.expect(pantalla.get_by_role('heading', name='Abastecimiento')).to_be_visible()
            pw.expect(pantalla.get_by_text('Modo de prueba · Técnico simulado')).to_have_count(0)
            assert modal.bounding_box()['width'] <= 420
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

            modal.get_by_role('button', name='Cerrar vista de prueba').click()
            pw.expect(modal).to_be_hidden()
            pagina.get_by_role('link', name='Generadores').click()
            pagina.wait_for_load_state('domcontentloaded')
            pw.expect(pagina.locator('#ab-form-generador')).to_have_count(0)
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
    _prep(app,caso,'WO-SUST-1');auth_client.get('/switch_project/%s'%caso['cot'])
    with pw.sync_playwright() as p:
        browser,page=browser_page(auth_client,p,servidor)
        try:
            page.evaluate("cotAbrirModalSustento('COT-SUST-TEST')")
            pw.expect(page.locator('#cot-ficha-expense')).to_be_visible()
            page.locator('#cot-ficha-expense').fill('EXP-CIERRE')
            page.locator('#evidencia-bitacora-inicio').fill('Texto conservado al cerrar')
            page.evaluate('cerrarWoModal()')
            pw.expect(page.locator('#modal-wo')).to_be_hidden()
            page.evaluate("cotAbrirModalSustento('COT-SUST-TEST')")
            pw.expect(page.locator('#cot-ficha-expense')).to_have_value('EXP-CIERRE')
            pw.expect(page.locator('#evidencia-bitacora-inicio')).to_have_value('Texto conservado al cerrar')
            page.locator('#cot-ficha-expense').fill('NO DESCARTAR')
            page.route('**/api/cotizacion/sustento/wo',lambda route:route.fulfill(status=503,content_type='application/json',body='{"error":"Error temporal"}'))
            page.evaluate('cerrarWoModal()')
            pw.expect(page.locator('#modal-wo')).to_be_visible()
            pw.expect(page.locator('#cot-ficha-expense')).to_have_value('NO DESCARTAR')
        finally:browser.close()


def test_proveedor_seleccion_multiple_y_reabrir(auth_client,servidor,cotizacion):
    pid,key=cotizacion;auth_client.post('/api/cotizacion/accion',json={'key':key,'accion':'conformar_aprobacion'});auth_client.get('/switch_project/%s'%pid)
    with pw.sync_playwright() as p:
        browser,page=browser_page(auth_client,p,servidor)
        try:
            page.evaluate("cotAbrirProveedor('TEST-PROVEEDOR')")
            # Una fila por factura; las órdenes de compra ya no se adjuntan aquí.
            for i,(factura,oc,subtotal) in enumerate([('F-1','OC-1','100'),('F-2','OC-2','23.50')]):
                if i:page.locator('#cot-prov-agregar').click()
                page.locator(f'#cot-prov-factura-{i}').fill(factura);page.locator(f'#cot-prov-oc-{i}').fill(oc);page.locator(f'#cot-prov-subtotal-{i}').fill(subtotal)
                with page.expect_file_chooser() as elegir:
                    page.locator('.cot-prov-fila').nth(i).locator('.cot-prov-subir').click()
                elegir.value.set_files({'name':f'factura-{i}.pdf','mimeType':'application/pdf','buffer':b'%PDF test'})
                pw.expect(page.locator('.cot-prov-fila').nth(i).locator('.cot-prov-doc')).to_have_count(1)
            pw.expect(page.locator('#cot-prov-total')).to_have_text('S/ 123.50')
            page.locator('#cot-proveedor-guardar').click()
            pw.expect(page.locator('#cot-proveedor-modal')).to_be_hidden()
            page.evaluate("cotAbrirProveedor('TEST-PROVEEDOR')")
            pw.expect(page.locator('.cot-prov-fila .cot-prov-doc')).to_have_count(2)
        finally:browser.close()


def test_claro_graficos_filtros_y_movil(app,auth_client,servidor,tmp_path):
    ids=[]
    with app.app_context():
        pid=Proyecto.query.filter_by(nombre='FLM - CLARO').one().id
        for n in range(36):
            d={'Ticket Id':'CM-DASH-'+str(n),'Task Type':'CM' if n%2 else 'PM','Task Status':'completed' if n%4 else 'inprocess','Create Time':f'2026-10-{n%28+1:02d} 08:00:00','Complete Time':f'2026-10-{n%28+2:02d} 20:00:00','Dispatch Time':f'2026-10-{n%28+1:02d} 09:00:00','SLA Status':'normal' if n%3 else 'sla_violation','FM Office':'CENTRO' if n%2 else 'SUR','Assign To FME Full Name':'Técnico '+str(n%3)}
            row=NucleusData(proyecto_id=pid,key_value=d['Ticket Id'],data_json=json.dumps(d));db.session.add(row);db.session.flush();ids.append(row.id)
        db.session.commit()
    try:
        with pw.sync_playwright() as p:
            browser,page=browser_page(auth_client,p,servidor)
            try:
                errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
                page.goto(servidor+'/analytics/claro',wait_until='networkidle')
                assert page.locator('canvas').count()==3
                assert page.locator('#cl-creados').inner_text()=='36'
                assert page.locator('#cl-despachados').inner_text()=='36'
                assert page.locator('#cl-cancelados').inner_text()=='0'
                page.locator('#cl-zona').select_option('CENTRO');pw.expect(page.locator('#cl-creados')).to_have_text('18')
                page.locator('[data-scale=semana]').click();page.locator('#cl-limpiar').click()
                page.locator('[data-scale=dia]').click()
                for width in (1352,390):
                    page.set_viewport_size({'width':width,'height':950});page.evaluate('document.body.classList.add("dark-mode")')
                    assert page.locator('.dc-page').evaluate('(e)=>e.scrollWidth<=e.clientWidth+1')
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
                              'ESTADO': 'CESADO'}})
                route.fulfill(response=respuesta, json=datos)

            page.route('**/api/vista/dataper/lista', cargar_personal)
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
                    fila = page.locator('.vn-fila-cesada').filter(has_text='99999999')
                    pw.expect(fila).to_be_visible()
                    for oscuro in (False, True):
                        page.evaluate('(oscuro) => document.body.classList.toggle("dark-mode", oscuro)', oscuro)
                        colores = fila.evaluate('''fila => [fila, ...fila.querySelectorAll('.cc-seleccion, .cc-col-acciones')]
                            .map(celda => getComputedStyle(celda).backgroundColor)''')
                        assert len(colores) == 3 and len(set(colores)) == 1
                    page.get_by_role('button', name='Ver y editar', exact=True).first.click()
                    pw.expect(dialogo.get_by_role('heading', name='Identificación', exact=True)).to_be_visible()
                    pw.expect(dialogo.locator('[data-campo="DOCUMENTO"]')).to_have_value('99999999')
        finally:
            browser.close()
