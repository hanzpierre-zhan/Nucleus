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
    assert pagina.status_code == 302 and pagina.headers['Location'].endswith('/?vista=sla')
    principal = auth_client.get('/?vista=tickets', follow_redirects=True)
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
                pagina.goto(f'http://127.0.0.1:{servidor.server_port}/flm-excel/claro/?vista=tickets')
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
    assert pagina.status_code == 200 and 'data-k="k1"' in pagina.get_data(as_text=True)
    html = auth_client.get('/?vista=tickets').get_data(as_text=True)
    assert 'CM-EXCEL-UNICO' in html and 'flm-excel-config' in html
    assert '"solo_lectura": true' in html and '"grupo_excel": true' in html
    # Operación FLM (grupo original) sigue usando la base de datos, no el Excel.
    auth_client.get('/switch_project/%s?next=/' % pid)
    operacion = auth_client.get('/?vista=tickets').get_data(as_text=True)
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


def test_flm_excel_sla_lee_del_excel_en_el_grupo_flm(app, auth_client, monkeypatch, tmp_path):
    libro = Workbook()
    hoja = libro.active
    hoja.append(['Ticket Id', 'Task Type', 'Task Status', 'Site Name', 'Dispatch Time', 'Arrive Time',
                 'SLA Hour', 'Complete Time', 'SLA Status'])
    hoja.append(['CM-SLA-EXCEL', 'CM', 'completed', 'Site SLA', '2026-12-20 10:00:00', '',
                 '60', '2026-12-20 10:30:00', 'normal'])
    libro.save(tmp_path / 'WOs All Claro.xlsx')
    monkeypatch.setitem(app.config, 'FLM_EXCEL_DIR', str(tmp_path))

    pagina = auth_client.get('/flm-excel/claro/', follow_redirects=True)
    assert pagina.status_code == 200
    sla_pagina = auth_client.get('/?vista=sla')
    assert sla_pagina.status_code == 200 and 'sla-config' in sla_pagina.get_data(as_text=True)
    datos = auth_client.get('/api/sla/CLARO')
    assert datos.status_code == 200
    assert datos.json['actualizado']
    casos = {c['ticket']: c for c in datos.json['casos']}
    assert 'CM-SLA-EXCEL' in casos and casos['CM-SLA-EXCEL']['cerrado'] is True
    assert casos['CM-SLA-EXCEL']['sla_status'] == 'normal'


def test_flm_excel_guarda_columnas_manuales_y_conserva_vinculos(app, auth_client, monkeypatch, tmp_path):
    import json

    from db import db
    from models import AppConfig, FlmManual, NucleusData, Proyecto

    libro = Workbook()
    hoja = libro.active
    hoja.append(['Ticket Id', 'Task Type', 'Task Status', 'Site Name'])
    hoja.append(['CM-MANUAL-1', 'CM', 'completed', 'Site Manual'])
    libro.save(tmp_path / 'WOs All Claro.xlsx')
    monkeypatch.setitem(app.config, 'FLM_EXCEL_DIR', str(tmp_path))

    with app.app_context():
        claro = Proyecto.query.filter_by(nombre='FLM - CLARO').one()
        cotizaciones = Proyecto.query.filter_by(nombre='Cotizaciones').first()
        assert cotizaciones is not None
        claro_id, cot_id = claro.id, cotizaciones.id
        cfg = AppConfig.query.filter_by(proyecto_id=claro_id, clave='manual_columns').first()
        previo = cfg.valor if cfg else None
        columnas = json.loads(previo) if previo else []
        columnas.extend([
            {'nombre': 'SERVICIO PRUEBA', 'tipo': 'lista', 'opciones': ['PREVENTIVO', 'CORRECTIVO']},
            {'nombre': 'OBSERVACION PRUEBA', 'tipo': 'texto', 'opciones': []},
        ])
        if cfg:
            cfg.valor = json.dumps(columnas)
        else:
            db.session.add(AppConfig(proyecto_id=claro_id, clave='manual_columns', valor=json.dumps(columnas)))
        fila_cot = NucleusData(
            proyecto_id=cot_id, key_value='COT-MANUAL-1',
            data_json=json.dumps({'N° COTIZACION': 'COT-MANUAL-1', 'CLIENTE': 'CLARO', 'NUMERO WO': 'CM-MANUAL-1'}))
        db.session.add(fila_cot)
        db.session.commit()
        fila_cot_id = fila_cot.id

    try:
        html = auth_client.get('/flm-excel/claro/?vista=tickets', follow_redirects=True).get_data(as_text=True)
        assert 'CM-MANUAL-1' in html
        assert '_fv_tiene_cotizacion' in html
        assert 'data-filtros-flm="cotizacion' in html

        guardar = auth_client.post('/api/rows/update', json={
            'key': 'CM-MANUAL-1', 'field': 'SERVICIO PRUEBA', 'value': 'PREVENTIVO'})
        assert guardar.status_code == 200 and guardar.json['success']
        malo = auth_client.post('/api/rows/update', json={
            'key': 'CM-MANUAL-1', 'field': 'SERVICIO PRUEBA', 'value': 'NO EXISTE'})
        assert malo.status_code == 400
        importado = auth_client.post('/api/rows/update', json={
            'key': 'CM-MANUAL-1', 'field': 'Task Status', 'value': 'completed'})
        assert importado.status_code == 403

        resolver = auth_client.get('/api/wo/resolver?wo=CM-MANUAL-1')
        assert resolver.status_code == 200 and resolver.json.get('excel') is True
        dashboard = auth_client.get('/analytics/claro')
        assert dashboard.status_code == 200 and 'CM-MANUAL-1' in dashboard.get_data(as_text=True)

        html2 = auth_client.get('/flm-excel/claro/?vista=tickets', follow_redirects=True).get_data(as_text=True)
        assert 'PREVENTIVO' in html2
        with app.app_context():
            manual = FlmManual.query.filter_by(proyecto_id=claro_id, key_value='CM-MANUAL-1').one()
            assert json.loads(manual.data_json) == {'SERVICIO PRUEBA': 'PREVENTIVO'}
            assert NucleusData.query.filter_by(proyecto_id=claro_id, key_value='CM-MANUAL-1').first() is None
    finally:
        with app.app_context():
            FlmManual.query.filter_by(proyecto_id=claro_id).delete()
            NucleusData.query.filter_by(id=fila_cot_id).delete()
            cfg = AppConfig.query.filter_by(proyecto_id=claro_id, clave='manual_columns').first()
            if previo is None:
                if cfg:
                    db.session.delete(cfg)
            else:
                cfg.valor = previo
            db.session.commit()

def test_flm_excel_entel_lee_columnas_nuevas_y_mas_de_150_columnas(app, auth_client, monkeypatch, tmp_path):
    libro = Workbook()
    hoja = libro.active
    base = ['Ticket ID', 'Ticket Status', 'CorrectiveMaintenance.TaskStatus(schedule )', 'Operate Phase',
            'Fault Level(create)', 'dispatch_time', 'SubmitTime(complete)',
            'Total SLA Pause Duration', 'SLA Status', 'Site Name(create)', 'fm_office', 'assign_to_fme',
            'Task Category(create)', 'Current Phase.1']
    extras = ['Extra %03d' % n for n in range(200)]
    hoja.append(base + extras)
    hoja.append(['CM-ENTEL-NUEVO', 'Completed', 'closed', 'close', 'Alta', '2026-12-28 09:00:00',
                 '2026-12-28 12:00:00', '1800', 'normal', '0133603_SITE', 'CUSCO', 'RONY CURASMA',
                 'Energía & Clima', 'abierta'] + ['x'] * 200)
    libro.save(tmp_path / 'WOs All Entel.xlsx')
    monkeypatch.setitem(app.config, 'FLM_EXCEL_DIR', str(tmp_path))
    with app.app_context():
        for clave in ('flm_excel_operacion', 'flm_excel_onedrive'):
            app.extensions.pop(clave, None)

    respuesta = auth_client.get('/flm-excel/entel/datos')
    assert respuesta.status_code == 200
    assert respuesta.json['total'] == 1
    assert len(respuesta.json['columnas']) == len(base) + 200
    assert 'Current Phase_1' in respuesta.json['columnas']
    assert 'CorrectiveMaintenance_TaskStatus(schedule )' in respuesta.json['columnas']
    assert respuesta.json['filas'][0][0] == 'CM-ENTEL-NUEVO'

    html = auth_client.get('/flm-excel/entel/?vista=tickets', follow_redirects=True).get_data(as_text=True)
    assert 'CM-ENTEL-NUEVO' in html
    import json
    import re
    columnas_html = json.loads(re.search(r'const rawCols = \((\[.*?\])\)\.filter', html, re.S).group(1))
    assert 'CorrectiveMaintenance_TaskStatus(schedule )' in columnas_html
    assert 'Operate Phase' in columnas_html and 'Site Name(create)' in columnas_html
    assert 'Estado de la tarea (WO State)' not in columnas_html


def test_navegador_flm_excel_entel_ignora_layout_antiguo_y_muestra_columnas_nuevas(app, auth_client, monkeypatch, tmp_path):
    import json
    import os
    from threading import Thread
    import pytest
    from werkzeug.serving import make_server
    from db import db
    from models import AppConfig, Proyecto

    pw = pytest.importorskip('playwright.sync_api')
    libro = Workbook()
    hoja = libro.active
    hoja.append(['Ticket ID', 'Ticket Status', 'CorrectiveMaintenance.TaskStatus(schedule )', 'Operate Phase',
                 'Fault Level(create)', 'dispatch_time', 'SubmitTime(complete)',
                 'Total SLA Pause Duration', 'SLA Status', 'Site Name(create)', 'fm_office', 'assign_to_fme',
                 'Task Category(create)', 'Current Phase.1'])
    hoja.append(['CM-ENTEL-VISIBLE', 'Completed', 'closed', 'close', 'Alta', '2026-12-28 09:00:00',
                 '2026-12-28 12:00:00', '1800', 'normal', '0133603_SITIO', 'CUSCO_REGIÓN SUR',
                 'RONY CURASMA', 'Energía & Clima', 'fase'])
    hoja.append(['PM-ENTEL-FALLBACK', 'Running', '', 'arrive', 'Media', '2026-12-28 10:00:00', '', '',
                 'normal', '0133603_SITIO', 'CUSCO_REGIÓN SUR', 'RONY CURASMA', 'Energía & Clima', 'fase'])
    libro.save(tmp_path / 'WOs All Entel.xlsx')
    monkeypatch.setitem(app.config, 'FLM_EXCEL_DIR', str(tmp_path))
    with app.app_context():
        entel_id = Proyecto.query.filter_by(nombre='FLM - ENTEL').one().id
        cfg = AppConfig.query.filter_by(proyecto_id=entel_id, clave='column_layout__flm_compacta').first()
        previo = cfg.valor if cfg else None
        valor = json.dumps([
            {'field': '_fv_acciones', 'visible': True}, {'field': '_fv_sla_cobra', 'visible': True},
            {'field': '_key', 'visible': True}, {'field': 'Tipo WO', 'visible': False},
            {'field': 'Estado de la tarea (WO State)', 'visible': True}, {'field': 'Tipo tarea', 'visible': True},
            {'field': 'Nombre de Site', 'visible': True}, {'field': 'Departamento', 'visible': True},
            {'field': 'Fault Level', 'visible': True},
        ])
        if cfg:
            cfg.valor = valor
        else:
            db.session.add(AppConfig(proyecto_id=entel_id, clave='column_layout__flm_compacta', valor=valor))
        db.session.commit()
        for clave in ('flm_excel_operacion', 'flm_excel_onedrive'):
            app.extensions.pop(clave, None)
    servidor = make_server('127.0.0.1', 0, app, threaded=True)
    hilo = Thread(target=servidor.serve_forever, daemon=True)
    hilo.start()
    try:
        with pw.sync_playwright() as motor:
            navegador = motor.chromium.launch(channel=os.environ.get('NUCLEUS_TEST_BROWSER_CHANNEL') or None)
            try:
                contexto = navegador.new_context(viewport={'width': 1700, 'height': 1000})
                contexto.add_cookies([{'name': 'session', 'value': auth_client.get_cookie('session').value,
                                       'domain': '127.0.0.1', 'path': '/'}])
                pagina = contexto.new_page()
                errores = []
                pagina.on('pageerror', lambda e: errores.append(str(e)))
                pagina.route('**/api/perfil-personal', lambda route: route.fulfill(
                    json={'perfil': {'fecha_nacimiento': '1980-01-01'}, 'cumpleanos': []}))
                pagina.goto(f'http://127.0.0.1:{servidor.server_port}/flm-excel/entel/?vista=tickets', wait_until='networkidle')
                pw.expect(pagina.locator('#data-grid span.wo-link', has_text='CM-ENTEL-VISIBLE')).to_be_visible()
                pw.expect(pagina.locator('#data-grid span.wo-link', has_text='PM-ENTEL-FALLBACK')).to_be_visible()
                for titulo in ('CorrectiveMaintenance.TaskStatus', 'Site Name(create)', 'fm_office',
                               'assign_to_fme', 'Task Category(create)', 'Fault Level(create)', 'SLA Cobra'):
                    assert pagina.locator('#data-grid .tabulator-col:visible .tabulator-col-title',
                                          has_text=titulo).count() >= 1, titulo
                assert pagina.locator('#data-grid .tabulator-col:visible .tabulator-col-title',
                                      has_text='Ticket Status').count() == 0
                assert pagina.locator('#data-grid .tabulator-col:visible .tabulator-col-title',
                                      has_text='Estado de la tarea (WO State)').count() == 0
                # Las pestañas usan CorrectiveMaintenance.TaskStatus(schedule ) y, si está vacío, Operate Phase.
                pw.expect(pagina.locator('.fv-gestion .cc-tab', has_text='closed')).to_be_visible()
                pw.expect(pagina.locator('.fv-gestion .cc-tab', has_text='arrive')).to_be_visible()
                assert pagina.locator('.fv-gestion .cc-tab', has_text='Running').count() == 0
                assert not errores
            finally:
                navegador.close()
    finally:
        servidor.shutdown()
        hilo.join(timeout=5)
        with app.app_context():
            cfg = AppConfig.query.filter_by(proyecto_id=entel_id, clave='column_layout__flm_compacta').first()
            if previo is None:
                if cfg:
                    db.session.delete(cfg)
            else:
                cfg.valor = previo
            db.session.commit()

def test_flm_excel_si_el_enlace_falla_busca_el_excel_en_onedrive(app, auth_client, monkeypatch):
    from io import BytesIO
    from services import flm_excel

    libro = Workbook()
    libro.active.append(['Ticket ID', 'Task Status'])
    libro.active.append(['CM-BUSCADO', 'completed'])
    archivo = BytesIO()
    libro.save(archivo)
    llamadas = []

    def graph(ruta):
        llamadas.append(ruta)
        if ruta.startswith('/shares/u!'):
            raise OSError('El enlace ya no da acceso al archivo.')
        if '/search(' in ruta:
            return {'value': [
                {'id': 'backup', 'name': 'WOs All Claro.xlsx', 'parentReference': {'path': '/drive/root:/Backup'},
                 'lastModifiedDateTime': '2026-12-28T10:00:00Z'},
                {'id': 'entel', 'name': 'WOs All Entel.xlsx',
                 'parentReference': {'path': '/drive/root:/Bot/Entel/Etl'},
                 'eTag': 'v-entel', 'lastModifiedDateTime': '2026-12-28T12:00:00Z',
                 '@microsoft.graph.downloadUrl': 'https://archivos.example/entel'},
            ]}
        raise AssertionError(ruta)

    monkeypatch.setitem(app.config, 'FLM_EXCEL_DIR', '')
    monkeypatch.setattr(flm_excel, 'consultar_onedrive', graph)
    monkeypatch.setattr(flm_excel, '_archivo_local_sincronizado', lambda operador: None)
    monkeypatch.setattr(flm_excel, 'urlopen', lambda *args, **kwargs: BytesIO(archivo.getvalue()))
    with app.app_context():
        for clave in ('flm_excel_operacion', 'flm_excel_onedrive', 'flm_carpeta_compartida', 'flm_enlace_cache'):
            app.extensions.pop(clave, None)
    auth_client.post('/api/flm-excel/enlace', json={
        'operador': 'entel',
        'enlace': 'https://cobraperusa-my.sharepoint.com/:x:/g/personal/hanz/WOs',
    })
    try:
        respuesta = auth_client.get('/flm-excel/entel/datos')
        assert respuesta.status_code == 200
        assert respuesta.json['filas'][0][0] == 'CM-BUSCADO'
        assert any('/me/drive/root/search(' in ruta and 'WOs%20All%20Entel.xlsx' in ruta for ruta in llamadas)
    finally:
        auth_client.post('/api/flm-excel/enlace', json={'operador': 'entel', 'enlace': ''})
        from models import AppConfig
        from db import db
        with app.app_context():
            AppConfig.query.filter_by(clave='flm_excel_onedrive_link').delete()
            db.session.commit()

def test_flm_enlace_directo_va_antes_que_copia_local_bloqueada(app, auth_client, monkeypatch):
    from services import flm_excel
    def bloqueado(operador):
        raise AssertionError('no debe intentar la copia local si el enlace directo responde')
    def directo(operador, enlace):
        return ('v-directo', '', lambda: (['Ticket Id', 'Task Status'], [('CM-DIRECTO', 'completed')]))
    monkeypatch.setitem(app.config, 'FLM_EXCEL_DIR', '')
    monkeypatch.setattr(flm_excel, '_metadatos_carpeta_compartida',
                        lambda enlace, nombre: (_ for _ in ()).throw(OSError('sin Graph')))
    monkeypatch.setattr(flm_excel, '_archivo_local_sincronizado', bloqueado)
    monkeypatch.setattr(flm_excel, '_fuente_enlace_directo', directo)
    auth_client.post('/api/flm-excel/enlace', json={
        'operador': 'integratel',
        'enlace': 'https://cobraperusa-my.sharepoint.com/:x:/g/personal/hanz/WOs',
    })
    try:
        with app.app_context():
            for clave in ('flm_excel_operacion', 'flm_excel_onedrive', 'flm_carpeta_compartida', 'flm_enlace_cache'):
                app.extensions.pop(clave, None)
        respuesta = auth_client.get('/flm-excel/integratel/datos')
        assert respuesta.status_code == 200
        assert respuesta.json['filas'][0][0] == 'CM-DIRECTO'
    finally:
        auth_client.post('/api/flm-excel/enlace', json={'operador': 'integratel', 'enlace': ''})
        from models import AppConfig
        from db import db
        with app.app_context():
            AppConfig.query.filter_by(clave='flm_excel_onedrive_link').delete()
            db.session.commit()
