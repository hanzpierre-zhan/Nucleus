from openpyxl import Workbook

from services.flm_excel import pagina_excel


def test_flm_excel_lee_cambios_pagina_y_busca_sin_importar(app, auth_client, monkeypatch, tmp_path):
    archivo = tmp_path / 'WOs All Claro.xlsx'

    def guardar(ultimo):
        libro = Workbook()
        hoja = libro.active
        hoja.append(['Ticket Id', 'Site Name'])
        for n in range(50):
            hoja.append([f'CM-{n:03}', 'Site'])
        hoja.append([ultimo, 'Estación'])
        libro.save(archivo)

    guardar('CM-ANTES')
    monkeypatch.setitem(app.config, 'FLM_EXCEL_DIR', str(tmp_path))
    pagina = auth_client.get('/flm-excel/claro/')
    assert pagina.status_code == 302 and pagina.headers['Location'].endswith('/')
    principal = auth_client.get(pagina.headers['Location'], follow_redirects=True)
    assert principal.status_code == 200 and b'flm-excel-config' in principal.data

    ruta = '/flm-excel/claro/datos'
    primero = auth_client.get(ruta)
    assert primero.status_code == 200
    assert primero.json['total'] == 51 and len(primero.json['filas']) == 50
    assert auth_client.get(ruta + '?pagina=2').json['filas'] == [['CM-ANTES', 'Estación']]
    assert auth_client.get(ruta + '?q=estacion').json['total'] == 1
    etag = primero.headers['ETag']
    assert auth_client.get(ruta, headers={'If-None-Match': etag}).status_code == 304

    guardar('CM-DESPUES-123')
    nuevo = auth_client.get(ruta, headers={'If-None-Match': etag})
    assert nuevo.status_code == 200 and nuevo.headers['ETag'] != etag
    assert auth_client.get(ruta + '?pagina=2').json['filas'][0][0] == 'CM-DESPUES-123'
    assert auth_client.get('/flm-excel/otro/datos').status_code == 404


def test_flm_excel_respeta_restricciones_antes_de_buscar():
    datos = (['Ticket Id', 'FM Office'], [('CM-A', 'Lima'), ('CM-B', 'Cusco')])
    assert pagina_excel(datos, {'FM Office': ['LIMA']}, '', 1)['filas'] == [('CM-A', 'Lima')]
    assert pagina_excel(datos, {'FM Office': ['LIMA']}, 'CM-B', 1)['total'] == 0


def test_flm_usa_una_carpeta_compartida_para_los_cuatro_excel(app, auth_client, monkeypatch):
    from io import BytesIO
    from services import flm_excel

    libro = Workbook()
    libro.active.append(['Ticket Id', 'Site Name'])
    libro.active.append(['CM-COMPARTIDO', 'Estación'])
    archivo = BytesIO()
    libro.save(archivo)
    llamadas = []

    def graph(ruta):
        llamadas.append(ruta)
        if ruta.startswith('/shares/u!'):
            return {'folder': {}, 'id': 'carpeta', 'parentReference': {'driveId': 'unidad'}}
        return {'eTag': 'v1', '@microsoft.graph.downloadUrl': 'https://archivos.example/temporal'}

    monkeypatch.setitem(app.config, 'FLM_EXCEL_DIR', '')
    monkeypatch.setitem(app.config, 'FLM_EXCEL_ONEDRIVE_LINK', 'https://empresa.sharepoint.com/:f:/g/carpeta')
    monkeypatch.setattr(flm_excel, 'consultar_onedrive', graph)
    monkeypatch.setattr(flm_excel, 'urlopen', lambda *args, **kwargs: BytesIO(archivo.getvalue()))

    for operador in ('claro', 'entel', 'integratel', 'pext'):
        respuesta = auth_client.get(f'/flm-excel/{operador}/datos')
        assert respuesta.status_code == 200
        assert respuesta.json['filas'][0][0] == 'CM-COMPARTIDO'
    assert sum(ruta.startswith('/shares/u!') for ruta in llamadas) == 1
    assert all(f'/drives/unidad/items/carpeta:/WOs%20All%20{operador}.xlsx' in ruta
               for operador, ruta in zip(('Claro', 'Entel', 'Integratel', 'Pext'), llamadas[1:]))


def test_navegador_flm_excel_muestra_operacion_y_enlace(app, auth_client, monkeypatch, tmp_path):
    import os
    from threading import Thread

    import pytest
    from werkzeug.serving import make_server

    pw = pytest.importorskip('playwright.sync_api')
    libro = Workbook()
    libro.active.append(['Ticket Id', 'Task Type', 'Task Status', 'Site Name'])
    libro.active.append(['CM-VISIBLE', 'CM', 'completed', 'Estación'])
    libro.save(tmp_path / 'WOs All Claro.xlsx')
    monkeypatch.setitem(app.config, 'FLM_EXCEL_DIR', str(tmp_path))
    servidor = make_server('127.0.0.1', 0, app, threaded=True)
    hilo = Thread(target=servidor.serve_forever, daemon=True)
    hilo.start()
    try:
        with pw.sync_playwright() as motor:
            navegador = motor.chromium.launch(channel=os.environ.get('NUCLEUS_TEST_BROWSER_CHANNEL') or None)
            try:
                contexto = navegador.new_context()
                contexto.add_cookies([{'name': 'session', 'value': auth_client.get_cookie('session').value,
                                       'domain': '127.0.0.1', 'path': '/'}])
                pagina = contexto.new_page()
                pagina.route('**/api/perfil-personal', lambda route: route.fulfill(
                    json={'perfil': {'fecha_nacimiento': '1980-01-01'}, 'cumpleanos': []}))
                pagina.goto(f'http://127.0.0.1:{servidor.server_port}/flm-excel/claro/')
                pw.expect(pagina.get_by_text('CM-VISIBLE')).to_be_visible()
                pagina.click('#btn-module-settings')
                enlace = pagina.locator('#fv-abrir-enlace')
                pw.expect(enlace).to_be_visible(timeout=10000)
                enlace.click()
                pw.expect(pagina.get_by_role('heading', name='Enlace')).to_be_visible()
                pw.expect(pagina.locator('#fv-enlace-onedrive')).to_be_visible()
            finally:
                navegador.close()
    finally:
        servidor.shutdown()
        hilo.join(timeout=5)


def test_flm_operacion_lee_desde_excel_y_guarda_enlace(app, auth_client, monkeypatch, tmp_path):
    from models import AppConfig, Proyecto
    from db import db

    libro = Workbook()
    hoja = libro.active
    hoja.append(['Ticket Id', 'Task Type', 'Task Status', 'Site Name'])
    hoja.append(['CM-EXCEL-UNICO', 'CM', 'completed', 'Site Excel'])
    libro.save(tmp_path / 'WOs All Claro.xlsx')
    monkeypatch.setitem(app.config, 'FLM_EXCEL_DIR', str(tmp_path))
    with app.app_context():
        pid = Proyecto.query.filter_by(nombre='FLM - CLARO').one().id
    pagina = auth_client.get('/flm-excel/claro/', follow_redirects=True)
    html = pagina.get_data(as_text=True)
    assert pagina.status_code == 200
    assert 'CM-EXCEL-UNICO' in html and 'flm-excel-config' in html
    assert '"solo_lectura": true' in html and '"grupo_excel": true' in html
    # Operación FLM (grupo original) sigue usando la base de datos, no el Excel.
    auth_client.get('/switch_project/%s?next=/' % pid)
    operacion = auth_client.get('/').get_data(as_text=True)
    assert 'CM-EXCEL-UNICO' not in operacion and '"grupo_excel": false' in operacion
    try:
        malo = auth_client.post('/api/flm-excel/enlace', json={'operador': 'claro', 'enlace': 'http://malo'})
        assert malo.status_code == 400
        bueno = auth_client.post('/api/flm-excel/enlace',
                                 json={'operador': 'claro', 'enlace': 'https://empresa.sharepoint.com/:f:/g/carpeta'})
        assert bueno.status_code == 200 and bueno.json['ok']
        with app.app_context():
            claro = Proyecto.query.filter_by(nombre='FLM - CLARO').one()
            entel = Proyecto.query.filter_by(nombre='FLM - ENTEL').one()
            cfg = AppConfig.query.filter_by(proyecto_id=claro.id, clave='flm_excel_onedrive_link').first()
            assert cfg.valor == 'https://empresa.sharepoint.com/:f:/g/carpeta'
            assert AppConfig.query.filter_by(proyecto_id=entel.id, clave='flm_excel_onedrive_link').first() is None
    finally:
        auth_client.post('/api/flm-excel/enlace', json={'operador': 'claro', 'enlace': ''})
        with app.app_context():
            AppConfig.query.filter_by(clave='flm_excel_onedrive_link').delete()
            db.session.commit()


def test_flm_acepta_enlace_directo_al_archivo_excel(app, auth_client, monkeypatch):
    from io import BytesIO
    from services import flm_excel

    libro = Workbook()
    libro.active.append(['Ticket Id', 'Task Status'])
    libro.active.append(['CM-ARCHIVO-DIRECTO', 'completed'])
    archivo = BytesIO()
    libro.save(archivo)
    llamadas = []

    def graph(ruta):
        llamadas.append(ruta)
        if ruta.startswith('/shares/u!'):
            return {'file': {}, 'name': 'WOs All Claro.xlsx', 'eTag': 'v2',
                    '@microsoft.graph.downloadUrl': 'https://archivos.example/directo'}
        raise AssertionError(ruta)

    monkeypatch.setitem(app.config, 'FLM_EXCEL_DIR', '')
    monkeypatch.setitem(app.config, 'FLM_EXCEL_ONEDRIVE_LINK', '')
    monkeypatch.setattr(flm_excel, 'consultar_onedrive', graph)
    monkeypatch.setattr(flm_excel, 'urlopen', lambda *args, **kwargs: BytesIO(archivo.getvalue()))
    auth_client.post('/api/flm-excel/enlace', json={
        'operador': 'claro',
        'enlace': 'https://cobraperusa-my.sharepoint.com/:x:/g/personal/hanz/WOs',
    })
    try:
        respuesta = auth_client.get('/flm-excel/claro/datos')
        assert respuesta.status_code == 200
        assert respuesta.json['filas'][0][0] == 'CM-ARCHIVO-DIRECTO'
        assert sum(ruta.startswith('/shares/u!') for ruta in llamadas) == 1
    finally:
        auth_client.post('/api/flm-excel/enlace', json={'operador': 'claro', 'enlace': ''})
