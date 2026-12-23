import json
import pytest
from db import db
from models import Proyecto, NucleusData, RefacturableDetalle

@pytest.fixture
def liquidacion(app):
    with app.app_context():
        cot = Proyecto.query.filter_by(nombre='Cotizaciones').one()
        flm = Proyecto.query.filter_by(nombre='FLM - CLARO').one()
        wo = NucleusData(proyecto_id=flm.id, key_value='LIQ-WO-TEST', data_json=json.dumps({'ESTADO DE EJECUCION':'Culminado','_EVIDENCIA_INICIO':json.dumps(['/static/inicio.jpg']),'_BITACORA_INICIO':'Trabajo iniciado'}))
        fila = NucleusData(proyecto_id=cot.id, key_value='LIQ-COT-TEST',data_json=json.dumps({'ESTADO COTIZACION':'Atendido','SOLICITADO POR':'solicitante','GESTOR':'otro','NUMERO WO':'LIQ-WO-TEST','SUB TOTAL + FEE':'210.00','SUBTOTAL FACTURA PROVEEDOR':'120.50','GENERADA':'1','FECHA INICIO OBRA':'2026-10-01','FECHA FIN OBRA':'2026-10-09','ADJUNTO FACTURA PROVEEDOR':'/api/cotizacion/correo/1/test/factura.pdf','ADJUNTO CORREO CLIENTE':'/api/cotizacion/correo/1/test/correo.msg'}))
        db.session.add_all([wo,fila]);db.session.commit();ids=(fila.id,wo.id)
    yield ids[0]
    with app.app_context():
        RefacturableDetalle.query.filter_by(origen_id=ids[0]).delete()
        NucleusData.query.filter(NucleusData.id.in_(ids)).delete(synchronize_session=False);db.session.commit()


def obtener(client, id):
    r=client.get('/liquidaciones/api/registros');assert r.status_code==200
    return next(row for row in r.json['registros'] if row['id']==id)


def test_liquidacion_fuentes_documentos_y_avance(app,auth_client,liquidacion):
    row=obtener(auth_client,liquidacion)
    assert row['gestor']=='solicitante'
    assert row['nombre_proyecto']=='CLARO'
    assert row['estatus']=='Culminado'
    assert row['fecha_inicio']=='2026-10-01' and row['fecha_fin']=='2026-10-09'
    assert row['monto_hw']=='210.00' and row['monto_factura_proveedor']=='120.50'
    assert row['avance']==100
    assert row['fotos']['inicio']==['/static/inicio.jpg']
    assert row['comentarios']['inicio']=='Trabajo iniciado'
    with app.app_context():
        fila=db.session.get(NucleusData,liquidacion);d=json.loads(fila.data_json);d.pop('ADJUNTO FACTURA PROVEEDOR');fila.data_json=json.dumps(d);db.session.commit()
    assert obtener(auth_client,liquidacion)['avance']==75
    r=auth_client.patch('/liquidaciones/api/registros/%s'%liquidacion,json={'no_aplica_factura':'1','codigo_ajb_ejb':'AJB-123','mes_cierre':'2026-10','estado_liquidacion':'En revisión'})
    assert r.status_code==200
    assert r.json['registro']['avance']==100
    assert r.json['registro']['documentos']['factura']=='No aplica'
    assert r.json['registro']['codigo_ajb_ejb']=='AJB-123'
    assert r.json['registro']['correlativo']==row['correlativo']

@pytest.mark.parametrize('cambios',[{'fecha_inicio':'2026-10-01'},{'fecha_fin':'2026-10-09'},{'estatus':'Culminado'},{'no_aplica_factura':'si'},{'estado_liquidacion':'inventado'},{'mes_cierre':'2026-13'}])
def test_liquidaciones_rechaza_edicion_derivada_o_invalida(auth_client,liquidacion,cambios):
    assert auth_client.patch('/liquidaciones/api/registros/%s'%liquidacion,json=cambios).status_code==400


def test_fechas_en_sustento_validacion_y_persistencia(app,auth_client,liquidacion):
    bad=auth_client.post('/api/cotizacion/sustento/guardar',json={'key':'LIQ-COT-TEST','fecha_inicio':'2026-10-09','fecha_fin':'2026-10-01'})
    assert bad.status_code==400
    good=auth_client.post('/api/cotizacion/sustento/guardar',json={'key':'LIQ-COT-TEST','fecha_inicio':'2026-10-02','fecha_fin':'2026-10-08','bitacoras':{'cierre':'Obra concluida'}})
    assert good.status_code==200,good.json
    row=obtener(auth_client,liquidacion)
    assert row['fecha_inicio']=='2026-10-02' and row['fecha_fin']=='2026-10-08'
    assert 'Obra concluida' in row['comentarios']['cierre']


def test_nombre_liquidaciones_y_compatibilidad(auth_client):
    for ruta in ('/liquidaciones/','/refacturable/'):
        r=auth_client.get(ruta);assert r.status_code==200
        assert b'Liquidaciones' in r.data and b'liquidaciones_control.js' in r.data
    # La vista anterior ya no existe.
    assert auth_client.get('/liquidaciones/clasico').status_code==404


def test_v2_cotizaciones_y_caja_chica(auth_client, liquidacion):
    r=auth_client.get('/liquidaciones/api/v2/cotizaciones');assert r.status_code==200
    fila=next((c for c in r.json['cotizaciones'] if c['id']==liquidacion),None)
    assert fila and set(fila['evidencias'])=={'cotizacion','correo','factura','sustento'}
    assert fila['evidencias']['cotizacion']=='Completo' and fila['correlativo'].startswith('C-')
    assert fila['evidencias']['factura']=='Pendiente' and fila['avance']==75
    r=auth_client.get('/liquidaciones/api/v2/caja-chica');assert r.status_code==200 and isinstance(r.json['solicitudes'],list)
    assert auth_client.post('/liquidaciones/api/v2/caja-chica/expedientes',json={'ids':'x'}).status_code==400


def test_descarga_cotizacion_generada(auth_client, liquidacion):
    response=auth_client.get('/liquidaciones/api/registros/%s/pdf'%liquidacion)
    assert response.status_code==200
    assert response.mimetype=='application/pdf'
    assert response.data.startswith(b'%PDF')


def test_evidencia_adicional_se_guarda_y_sale_en_zip(auth_client, liquidacion, monkeypatch, tmp_path):
    import io
    import zipfile
    from blueprints import cotizacion
    from services import apoyo

    monkeypatch.setattr(apoyo, 'disco_efimero_sin_b2', lambda: False)
    monkeypatch.setattr(apoyo, 'evidencia_usa_b2', lambda: False)
    monkeypatch.setattr(cotizacion, 'evidencia_usa_b2', lambda: False)
    monkeypatch.setattr(cotizacion, '_cot_folder', lambda *_: str(tmp_path))
    contenido = b'%PDF-1.4 evidencia de prueba'
    subida = auth_client.post('/api/cotizacion/subir_evidencia_liquidacion', data={
        'origen_id': str(liquidacion), 'adjunto': (io.BytesIO(contenido), 'Acta.pdf'),
    })
    assert subida.status_code == 200, subida.json
    filas = auth_client.get('/liquidaciones/api/v2/cotizaciones').json['cotizaciones']
    fila = next(c for c in filas if c['id'] == liquidacion)
    assert fila['evidencias_adicionales'] == [{'url': subida.json['url'], 'nombre': 'Acta.pdf'}]
    respuesta = auth_client.post('/liquidaciones/api/registros/expedientes?documentos=liquidacion',
                                  json={'ids': [liquidacion]})
    assert respuesta.status_code == 200
    with zipfile.ZipFile(io.BytesIO(respuesta.data)) as archivo:
        nombre = next(n for n in archivo.namelist() if n.endswith('/08_Evidencia_adicional_01_Acta.pdf'))
        assert archivo.read(nombre) == contenido


def test_resumen_conserva_importes_documentos_y_datos_manuales(auth_client, liquidacion):
    completo = obtener(auth_client, liquidacion)
    response = auth_client.get('/liquidaciones/api/registros?resumen=1')
    assert response.status_code == 200
    resumen = next(r for r in response.json['registros'] if r['id'] == liquidacion)
    assert resumen.pop('tiene_sustento') is True
    assert resumen == {k: v for k, v in completo.items() if k not in ('fotos', 'comentarios')}
    assert len(response.data) < len(auth_client.get('/liquidaciones/api/registros').data)


def test_sustento_bajo_demanda_lee_cambios_recientes(app, auth_client, liquidacion):
    ruta = f'/liquidaciones/api/registros/{liquidacion}/sustento'
    response = auth_client.get(ruta)
    assert response.status_code == 200
    assert response.json['registro']['fotos']['inicio'] == ['/static/inicio.jpg']
    with app.app_context():
        wo = NucleusData.query.filter_by(key_value='LIQ-WO-TEST').one()
        datos = json.loads(wo.data_json)
        datos['_BITACORA_INICIO'] = 'Actualizado después de abrir el listado'
        wo.data_json = json.dumps(datos)
        db.session.commit()
    assert auth_client.get(ruta).json['registro']['comentarios']['inicio'] == datos['_BITACORA_INICIO']
    assert auth_client.get('/liquidaciones/api/registros/999999999/sustento').status_code == 404


def test_listado_consultas_acotadas_y_fuentes_parseadas_una_vez(app, auth_client, liquidacion, monkeypatch):
    from sqlalchemy import event
    from blueprints.refacturable import _registros

    obtener(auth_client, liquidacion)  # La numeración histórica ya está asignada.
    with app.app_context():
        raw_wo = NucleusData.query.filter_by(key_value='LIQ-WO-TEST').one().data_json
        lecturas, consultas = [], []
        original = json.loads

        def leer(valor, *args, **kwargs):
            if valor == raw_wo:
                lecturas.append(valor)
            return original(valor, *args, **kwargs)

        def registrar(_conn, _cursor, statement, _params, _context, _many):
            consultas.append(statement)

        monkeypatch.setattr(json, 'loads', leer)
        event.listen(db.engine, 'before_cursor_execute', registrar)
        try:
            registros = _registros(origen_ids=[liquidacion])
        finally:
            event.remove(db.engine, 'before_cursor_execute', registrar)
        assert [r['id'] for r in registros] == [liquidacion]
        assert registros[0]['avance'] == 100
        assert len(consultas) == 2
        assert len(lecturas) == 1


def test_guardar_caso_no_procesa_seguimientos_ajenos(app, auth_client, liquidacion):
    with app.app_context():
        cot = Proyecto.query.filter_by(nombre='Cotizaciones').one()
        ajeno = NucleusData(proyecto_id=cot.id, key_value='LIQ-AJENO-INVALIDO', data_json='{}')
        db.session.add(ajeno)
        db.session.flush()
        ajeno_id = ajeno.id
        db.session.add(RefacturableDetalle(origen_id=ajeno_id, data_json='{invalido'))
        db.session.commit()
    try:
        response = auth_client.patch(f'/liquidaciones/api/registros/{liquidacion}?resumen=1',
                                     json={'observacion': 'Guardado sin recorrer otros casos'})
        assert response.status_code == 200
        registro = response.json['registro']
        assert registro['observacion'] == 'Guardado sin recorrer otros casos'
        assert registro['tiene_sustento'] is True
        assert 'fotos' not in registro
    finally:
        with app.app_context():
            RefacturableDetalle.query.filter_by(origen_id=ajeno_id).delete()
            NucleusData.query.filter_by(id=ajeno_id).delete()
            db.session.commit()


def test_navegador_carga_ligera_sustento_y_recuperacion(app, auth_client, liquidacion):
    import os
    import threading
    from werkzeug.serving import make_server
    playwright = pytest.importorskip('playwright.sync_api')

    servidor = make_server('127.0.0.1', 0, app, threaded=True)
    hilo = threading.Thread(target=servidor.serve_forever, daemon=True)
    hilo.start()
    try:
        with playwright.sync_playwright() as p:
            navegador = p.chromium.launch(headless=True, channel=os.getenv('NUCLEUS_TEST_BROWSER_CHANNEL') or None)
            try:
                contexto = navegador.new_context()
                contexto.add_cookies([{'name': 'session', 'value': auth_client.get_cookie('session').value,
                                       'domain': '127.0.0.1', 'path': '/'}])
                pagina = contexto.new_page()
                errores, consultas = [], []
                pagina.route('**/api/perfil-personal', lambda route: route.fulfill(
                    json={'perfil': {'fecha_nacimiento': '1980-01-01'}, 'cumpleanos': []}))
                pagina.on('pageerror', lambda error: errores.append(str(error)))
                pagina.on('request', lambda req: consultas.append(req.url))
                pagina.goto(f'http://127.0.0.1:{servidor.server_port}/liquidaciones/',
                             wait_until='networkidle')
                produccion = pagina.get_by_role('combobox', name='Mes y año de producción')
                # Por defecto abre en el mes actual; el caso de prueba es de octubre.
                playwright.expect(produccion).to_have_value('2026-12')
                produccion.select_option('2026-10')
                fila = pagina.locator('#lqc-tabla tbody tr', has_text='LIQ-COT-TEST')
                playwright.expect(fila).to_be_attached()
                playwright.expect(pagina.get_by_role('heading', name='Control de refacturables')).to_have_count(0)
                assert sum('/api/control/registros' in url for url in consultas) == 1
                assert not any('/sustento' in url or '/api/rendiciones' in url for url in consultas)
                playwright.expect(pagina.get_by_role('columnheader', name='Contrata')).to_have_count(0)
                fijas = pagina.locator('#lqc-tabla thead .lqc-fija')
                assert [celda.strip() for celda in fijas.locator('.cc-th-nombre').all_text_contents()] == [
                    'N.º de cotización', 'N.º Expense', 'Código AJB/EJB']
                posiciones = fijas.evaluate_all('(celdas) => celdas.map(c => c.getBoundingClientRect().left)')
                banda_ident = pagina.locator('#lqc-tabla thead tr.lqc-grupos th.lqc-grupo-fijo')
                posicion_banda = banda_ident.evaluate('(celda) => celda.getBoundingClientRect().left')
                pagina.locator('.lqc-tabla-caja').evaluate('(tabla) => tabla.scrollLeft = 1000')
                assert fijas.evaluate_all('(celdas) => celdas.map(c => c.getBoundingClientRect().left)') == posiciones
                assert banda_ident.evaluate('(celda) => celda.getBoundingClientRect().left') == posicion_banda
                playwright.expect(fila.get_by_role('button', name='Agregar OC')).to_have_count(0)

                fila.get_by_role('button', name='LIQ-WO-TEST').click()
                dialogo = pagina.get_by_role('dialog', name='N.º de WO', exact=False)
                playwright.expect(dialogo).to_contain_text('LIQ-WO-TEST')
                dialogo.get_by_role('button', name='Cerrar').click()

                patron = f'**/api/registros/{liquidacion}/sustento'
                pagina.route(patron, lambda route: route.fulfill(
                    status=503, content_type='application/json', body='{"error":"Sustento temporalmente no disponible"}'))
                fila.get_by_role('button', name='Parcial', exact=True).click()
                detalle = pagina.locator('#lqc-detalle-contenido')
                playwright.expect(detalle).to_contain_text('No se pudo cargar el reporte fotográfico.')
                pagina.locator('#cc-solicitud-dialogo').get_by_role('button', name='Cerrar').click()
                pagina.unroute(patron)
                fila.get_by_role('button', name='Parcial', exact=True).click()
                playwright.expect(detalle).to_contain_text('Trabajo iniciado')
                pagina.locator('#cc-solicitud-dialogo').get_by_role('button', name='Cerrar').click()

                desplegable = fila.get_by_role('combobox', name='Estado de liquidación', exact=False)
                with pagina.expect_response(lambda respuesta: '?control=1' in respuesta.url and respuesta.ok):
                    desplegable.select_option('En revisión')
                playwright.expect(desplegable).to_have_value('En revisión')
                playwright.expect(desplegable).to_have_class('lqc-editor lqc-pendiente')
                # El detalle se abre desde Repositorio y las descargas viven en Entregables (columna Acciones).
                playwright.expect(fila.locator('td.lqc-codigo')).to_contain_text('LIQ-COT-TEST')
                playwright.expect(fila.locator('a.lqc-repo-descargar')).to_have_count(0)
                playwright.expect(fila.locator('.lqc-repo-caja')).to_have_count(0)
                entregables = fila.locator('td.lqc-col-acciones').get_by_role('button', name='Entregables', exact=True)
                playwright.expect(entregables).to_be_visible()
                entregables.click()
                menu = pagina.locator('.lqc-menu-descarga')
                playwright.expect(menu.get_by_role('menuitem', name='Expediente', exact=True)).to_have_attribute(
                    'href', f'/liquidaciones/api/registros/{liquidacion}/expediente')
                entregables.click()
                playwright.expect(menu).to_have_count(0)

                # Simula un volumen mayor sin insertar registros de negocio.
                datos = auth_client.get('/liquidaciones/api/control/registros').json
                modelo = next(r for r in datos['registros'] if r['id'] == liquidacion)
                datos['registros'] = [
                    {**modelo, 'id': n, 'presupuesto': f'CASO-CARGA-{n:04}',
                     'periodo': '2026-11' if n <= 1199 else '2026-12'}
                    for n in range(1, 1201)
                ]
                pagina.route('**/api/control/registros', lambda route: route.fulfill(json=datos))
                pagina.reload(wait_until='domcontentloaded')
                filas = pagina.locator('#lqc-tabla tbody tr')
                # Sin período en la URL, vuelve al mes actual: en diciembre solo queda el caso 1200.
                playwright.expect(produccion).to_have_value('2026-12')
                playwright.expect(filas).to_have_count(1)
                playwright.expect(filas.first).to_contain_text('CASO-CARGA-1200')
                playwright.expect(pagina.locator('#lqc-kpi-documentacion')).to_have_text(
                    str(modelo['documentacion']) + ' %')
                produccion.select_option('')
                playwright.expect(filas).to_have_count(50)
                playwright.expect(pagina.locator('#lqc-pagina')).to_have_text('1–50 de 1200')
                pagina.get_by_role('button', name='Siguiente').click()
                playwright.expect(filas.first).to_contain_text('CASO-CARGA-0051')
                pagina.get_by_role('searchbox', name='Buscar', exact=True).fill('CASO-CARGA-1200')
                playwright.expect(filas).to_have_count(1)
                playwright.expect(filas.first).to_contain_text('CASO-CARGA-1200')
                pagina.get_by_role('searchbox', name='Buscar', exact=True).fill('')
                produccion.select_option('2026-12')
                playwright.expect(filas).to_have_count(1)
                playwright.expect(filas.first).to_contain_text('CASO-CARGA-1200')
                produccion.select_option('2026-11')
                playwright.expect(pagina.locator('#lqc-pagina')).to_have_text('1–50 de 1199')
                assert errores == []
            finally:
                navegador.close()
    finally:
        servidor.shutdown()
        hilo.join(timeout=5)
        servidor.server_close()


def test_control_de_refacturables(auth_client, liquidacion):
    pagina = auth_client.get('/liquidaciones/control')
    assert pagina.status_code == 200
    assert b'id="lqc-columnas"' in pagina.data
    respuesta = auth_client.get('/liquidaciones/api/control/registros')
    assert respuesta.status_code == 200
    fila = next(r for r in respuesta.json['registros'] if r['id'] == liquidacion)
    assert fila['cliente'] == 'FLM - CLARO'
    assert fila['estado_correo'] in ('Pendiente', 'Aprobado', 'Observado')
    assert 'cooperador' not in fila
    assert fila['condicion'] == 'Factura'
    assert fila['cotizaciones_asociadas'] == 0
    assert fila['lpus'] == ''
    assert fila['po'] == '' and fila['detalle_oc'] == []
    assert fila['total_oc'] == ''
    assert fila['valor_faltante'] == ''
    assert 'En revisión' in respuesta.json['estados']


def test_control_suma_oc_y_conserva_estados_editados(app, auth_client, liquidacion):
    from models import CajaChicaSolicitud

    with app.app_context():
        fila = db.session.get(NucleusData, liquidacion)
        datos = json.loads(fila.data_json)
        datos.update({'ITEMS_JSON': json.dumps([{'valor_final': '200'}]),
                      'NUMERO OC PROVEEDOR': 'OC-ANTIGUA',
                      '_PROVEEDOR_REGISTROS': [{'oc': 'OC-1', 'subtotal': '100'}, {'oc': 'OC-2', 'subtotal': '80'}, {'oc': 'OC-1'}]})
        fila.data_json = json.dumps(datos)
        solicitud = CajaChicaSolicitud(codigo='COB-LIQ-TEST', documento='00000000', tecnico='Prueba',
                                       proyecto='CLARO', motivo='Prueba', banco='BCP', cuenta='0000',
                                       total=45, historial=json.dumps([{'revision': {'cotizacion': 'LIQ-COT-TEST'}}]))
        db.session.add(solicitud)
        db.session.commit()
        sid = solicitud.id

    def control():
        datos = auth_client.get('/liquidaciones/api/control/registros').json
        return next(fila for fila in datos['registros'] if fila['id'] == liquidacion)

    ruta = f'/liquidaciones/api/registros/{liquidacion}'
    try:
        assert auth_client.patch(ruta, json={'estado_correo': 'Observado', 'periodo_ejecucion': '2026-11',
                                              'numero_po': 'PO-MANUAL',
                                              'monto_por_oc': {'numero': 'OC-1', 'monto': '100'}}).status_code == 200
        assert control()['total_oc'] == ''
        assert auth_client.patch(ruta, json={'monto_por_oc': {'numero': 'OC-2', 'monto': '80'}}).status_code == 200
        assert auth_client.patch(ruta, json={'monto_por_oc': {'numero': 'OC-3', 'monto': '90'}}).status_code == 400
        fila = control()
        assert fila['po'] == 'OC-1, OC-2' and len(fila['detalle_oc']) == 2
        assert fila['total_oc'] == '180.00' and fila['valor_faltante'] == '20.00'
        assert fila['fee'] == '5.00' and fila['total_fee'] == '210.00'
        assert fila['estado_correo'] == 'Observado' and fila['periodo'] == '2026-11'
        assert fila['caja_chica'] == 1 and fila['monto_caja_chica'] == '45.00'
        assert fila['solicitudes_caja_chica'][0]['codigo'] == 'COB-LIQ-TEST'
        assert fila['reporte_fotografico'] == 'Parcial'
    finally:
        with app.app_context():
            db.session.delete(db.session.get(CajaChicaSolicitud, sid))
            db.session.commit()


def test_asunto_control_lee_el_encabezado_del_correo(auth_client, liquidacion, app, monkeypatch):
    from io import BytesIO
    from blueprints import refacturable

    with app.app_context():
        fila = db.session.get(NucleusData, liquidacion)
        datos = json.loads(fila.data_json)
        datos['ADJUNTO CORREO CLIENTE'] = '/api/cotizacion/correo/1/test/otro-nombre.eml'
        fila.data_json = json.dumps(datos)
        db.session.commit()
    monkeypatch.setattr(refacturable, '_expediente_fuente', lambda *args: BytesIO(
        b'Subject: =?utf-8?q?Validaci=C3=B3n_del_presupuesto?=\r\n\r\nContenido'))
    respuesta = auth_client.get(f'/liquidaciones/api/control/asunto/{liquidacion}')
    assert respuesta.status_code == 200
    assert respuesta.json['asunto'] == 'Validación del presupuesto'
