import json
import pytest
playwright_api=pytest.importorskip('playwright.sync_api')
from test_e2e_navegador import servidor
from test_sustento_por_wo import caso,foto
from db import db
from models import NucleusData


def _abrir_ficha(page):
    page.locator('#cn-dialogo-acciones').get_by_role('button', name='Acciones', exact=True).click()
    page.get_by_role('menuitem', name='Sustento', exact=True).click()
    page.locator('#cn-dialogo-acciones').get_by_role('button', name='Ver ficha de sustento completa').click()


def _marcar_atendido(app, caso):
    with app.app_context():
        fila = db.session.get(NucleusData, caso['ids'][2])
        datos = json.loads(fila.data_json)
        datos['ESTADO COTIZACION'] = 'Atendido'
        fila.data_json = json.dumps(datos)
        db.session.commit()


def test_muestra_fotos_de_item_retirado_y_guardar_sin_editar_no_borra(app,auth_client,servidor,caso):
    from services.cotizacion_ficha import items_cotizacion
    with app.app_context():
        row=db.session.get(NucleusData,caso['ids'][2]);d=json.loads(row.data_json)
        d['NUMERO WO']=''
        d['ITEMS_JSON']=json.dumps([{'tipo':'REEMBOLSABLE','texto':'Ítem vigente','und':'UND'}])
        item=items_cotizacion(d)[0]['key']
        d['_SUSTENTO_FICHAS']={'':{'item_photos':{item:[{'url':'/vigente.jpg','phase':'before'}],
            'retirado':[{'url':'/retirada.jpg','phase':'after'}]}}}
        d['_BITACORA_INICIO']='Descripción conservada'
        d['INICIO EJECUCION']='2026-10-20 08:30:00'
        row.data_json=json.dumps(d);db.session.commit()
    _marcar_atendido(app, caso)
    auth_client.get('/switch_project/%s'%caso['cot']);cookie=auth_client.get_cookie('session')
    with playwright_api.sync_playwright() as p:
        browser=p.chromium.launch()
        try:
            context=browser.new_context(viewport={'width':1600,'height':1100})
            context.add_cookies([{'name':'session','value':cookie.value,'domain':'127.0.0.1','path':'/'}])
            page = context.new_page()
            page.goto(servidor + '/cot-new/', wait_until='networkidle')
            page.evaluate("localStorage.setItem('cn-tab','atendido')")
            page.reload(wait_until='networkidle')
            codigo = page.locator('a.cc-codigo-link', has_text='COT-SUST-TEST')
            codigo.click()
            _abrir_ficha(page)
            playwright_api.expect(page.locator('.cn-op-item summary')).to_contain_text('1 foto')
            anteriores = page.locator('section.cn-op-fase').filter(
                has=page.get_by_role('heading', name='Evidencias de ítems modificados o retirados'))
            playwright_api.expect(anteriores.get_by_role('link')).to_have_attribute('href', servidor + '/retirada.jpg')
            playwright_api.expect(anteriores.get_by_role('button')).to_have_count(0)
            with page.expect_request('**/api/cotizacion/sustento/wo') as req:
                page.locator('#cc-solicitud-contenido').get_by_role('button', name='Guardar', exact=True).click()
            assert req.value.post_data_json['evidencia'] == {}
            playwright_api.expect(page.get_by_text('Sustento guardado.', exact=True)).to_be_visible()
            page.get_by_role('button', name='Cerrar detalle').click()
            codigo.click()
            _abrir_ficha(page)
            playwright_api.expect(anteriores.get_by_role('link')).to_be_visible()
            playwright_api.expect(page.get_by_label('Antecedentes')).to_have_value('Descripción conservada')
            playwright_api.expect(page.get_by_label('Fecha de inicio')).to_have_value('2026-10-20T08:30')
        finally:browser.close()


def test_enviar_atendido_conserva_fotos_y_sale_de_sustentar(app,auth_client,servidor,caso):
    from test_sustento_por_wo import cargar
    _marcar_atendido(app, caso)
    auth_client.get('/switch_project/%s'%caso['cot'])
    upload=cargar(auth_client,caso)
    assert upload.status_code==200,upload.json
    with app.app_context():
        before={rid:json.loads(db.session.get(NucleusData,rid).data_json) for rid in caso['ids']}
    cookie=auth_client.get_cookie('session')
    with playwright_api.sync_playwright() as p:
        browser=p.chromium.launch()
        try:
            context=browser.new_context(viewport={'width':1600,'height':1000})
            context.add_cookies([{'name':'session','value':cookie.value,'domain':'127.0.0.1','path':'/'}])
            page = context.new_page()
            page.goto(servidor + '/cot-new/', wait_until='networkidle')
            page.evaluate("localStorage.setItem('cn-tab', 'atendido')")
            page.reload(wait_until='networkidle')
            codigo = page.locator('a.cc-codigo-link', has_text='COT-SUST-TEST')
            codigo.click()
            page.locator('#cn-dialogo-acciones').get_by_role('button', name='Acciones', exact=True).click()
            page.get_by_role('menuitem', name='Sustento', exact=True).click()
            with page.expect_response('**/api/cotizacion/accion') as response:
                page.locator('#cn-dialogo-acciones').get_by_role('button', name='Aprobar sustento', exact=True).click()
            assert response.value.ok
            playwright_api.expect(codigo).to_be_visible()
        finally:browser.close()
    with app.app_context():
        for rid in caso['ids']:
            after=json.loads(db.session.get(NucleusData,rid).data_json)
            for campo,valor in before[rid].items():
                if campo.startswith(('_EVIDENCIA_','_SUSTENTO_ITEMS','_BITACORA_')):
                    assert after[campo]==valor
    assert auth_client.get(upload.json['url']).status_code==200


def test_ficha_ampliada_guarda_y_restaura_modal(app,auth_client,servidor,caso,monkeypatch,tmp_path):
    import blueprints.cotizacion as cot
    monkeypatch.setattr(cot,'evidencia_usa_b2',lambda:False)
    monkeypatch.setattr(cot,'_ubicacion_folder',lambda cid:str(tmp_path/str(cid)))
    with app.app_context():
        fila=db.session.get(NucleusData,caso['ids'][2]);d=json.loads(fila.data_json);d.update({'ITEMS_JSON':json.dumps([{'correlativo':'1','texto':'Compra de cable AWS 2x12 (100 metros)','tipo':'REEMBOLSABLE','und':'UI','cantidad':'1'},{'correlativo':'2','texto':'Acarreo de cable de ida y vuelta al sitio','tipo':'REEMBOLSABLE','und':'UI','cantidad':'2'},{'correlativo':'3','texto':'Pago por derecho de consumo de energía','tipo':'REEMBOLSABLE','und':'UI','cantidad':'1'}]),'NOMBRE SITE':'013304_CS_Ollantaytambo','CODIGO SITE':'013304','REGION':'Cusco','DISTRITO':'Ollantaytambo','PROVINCIA':'Urubamba'});fila.data_json=json.dumps(d);db.session.commit()
    _marcar_atendido(app, caso)
    auth_client.get('/switch_project/%s'%caso['cot']);cookie=auth_client.get_cookie('session')
    with playwright_api.sync_playwright() as p:
        browser=p.chromium.launch()
        try:
            context=browser.new_context(viewport={'width':1600,'height':1100})
            context.add_cookies([{'name':'session','value':cookie.value,'domain':'127.0.0.1','path':'/'}])
            page = context.new_page()
            errores = []
            page.on('pageerror', lambda e: errores.append(str(e)))
            page.goto(servidor + '/cot-new/', wait_until='networkidle')
            page.evaluate("localStorage.setItem('cn-tab','atendido')")
            page.reload(wait_until='networkidle')
            codigo = page.locator('a.cc-codigo-link', has_text='COT-SUST-TEST')
            codigo.click()
            _abrir_ficha(page)
            ficha = page.locator('.cn-operaciones')
            playwright_api.expect(ficha.get_by_label('N.º WO')).to_have_value('WO-SUST-1')
            playwright_api.expect(ficha.get_by_label('N.º presupuesto')).to_be_disabled()
            playwright_api.expect(ficha.get_by_label('Código del sitio')).to_have_value('013304')
            playwright_api.expect(ficha.locator('.cn-op-item')).to_have_count(3)
            ficha.get_by_label('AJB / EJB').fill('AJB-2026-045')
            ficha.get_by_label('Expense').fill('EXP-2026-028')
            ficha.get_by_label('Responsable del trabajo').fill('Responsable de prueba')
            ficha.get_by_label('Nombre del sitio').fill('Sitio manual prueba')
            ficha.get_by_label('Código del sitio').fill('MANUAL-001')
            ficha.get_by_label('Antecedentes').fill('Se identificaron fallas de energía.')
            ficha.locator('.cn-op-ubicacion input').set_input_files({
                'name': 'ubicacion.png', 'mimeType': 'image/png', 'buffer': foto().read(),
            })
            playwright_api.expect(ficha.get_by_alt_text('Ubicación del sitio')).to_be_visible()
            item = ficha.locator('.cn-op-item').first
            item.get_by_label('Código único').select_option('8828126700')
            playwright_api.expect(item.get_by_label('Unidad')).to_have_value('DAY')
            item.get_by_label('LPU description (Eng)').fill('Purchase of cable')
            item.get_by_label('Descripción de la actividad').fill('Cable delivery and installation')
            item.get_by_label('Comentario').fill('Revisar con el supervisor')
            for fase, cantidad in [('Antes', 3), ('Durante', 1), ('Después', 1)]:
                zona = item.locator('.cn-op-fase').filter(has=page.get_by_text(fase, exact=True))
                zona.locator('input[multiple]').set_input_files([
                    {'name': f'{fase}-{i}.png', 'mimeType': 'image/png', 'buffer': foto().read()}
                    for i in range(cantidad)
                ])
                playwright_api.expect(zona.locator('figure img')).to_have_count(cantidad)
            with page.expect_download() as descarga:
                page.locator('#cc-solicitud-contenido').get_by_role('button', name='Generar expediente (Excel)', exact=True).click()
            from openpyxl import load_workbook
            archivo = tmp_path / descarga.value.suggested_filename
            descarga.value.save_as(archivo)
            reporte = load_workbook(archivo)
            assert reporte['Información general']['K5'].value == 'Responsable de prueba'
            assert reporte['Carátula']['E45'].value == 'COT-SUST-TEST'
            assert len(reporte['Partidas']._images) == 5
            page.get_by_role('button', name='Cerrar detalle').click()
            codigo.click()
            _abrir_ficha(page)
            playwright_api.expect(ficha.get_by_label('Expense')).to_have_value('EXP-2026-028')
            playwright_api.expect(ficha.get_by_label('Código del sitio')).to_have_value('MANUAL-001')
            playwright_api.expect(item.get_by_label('Comentario')).to_have_value('Revisar con el supervisor')
            playwright_api.expect(item.locator('figure img')).to_have_count(5)
            for ancho in (1600, 390):
                page.set_viewport_size({'width': ancho, 'height': 844})
                medidas = ficha.evaluate('(e) => [e.scrollWidth, e.clientWidth]')
                assert medidas[0] <= medidas[1] + 1, ficha.evaluate('''e => {
                  const borde = e.getBoundingClientRect().right;
                  return [...e.querySelectorAll('*')].filter(n => n.getBoundingClientRect().right > borde + 1)
                    .slice(0, 20).map(n => [n.tagName, n.className.baseVal || n.className, n.getBoundingClientRect().width]);
                }''')
                page.screenshot(path=str(tmp_path / f'ficha-{ancho}.png'))
            assert not errores, errores
        finally:
            browser.close()
