import pytest
from openpyxl import Workbook

pw = pytest.importorskip('playwright.sync_api')
from test_e2e_navegador import servidor  # noqa: E402


FILAS = {
    'CLARO': [
        {'Ticket Id': 'PM-ALFA-1', 'Task Type': 'PM', 'Task Status': 'Dispatch',
         'Site Name': 'SITE-ALFA', 'FM Office': 'OF-UNO', 'Assign To FME Full Name': 'TEC UNO',
         'Task Category': 'CAT-A', 'Fault Level': 'Alta', 'Arrive Time': '2026-12-27 09:00:00', 'SLA Hour': '240'},
        {'Ticket Id': 'CM-BETA-2', 'Task Type': 'CM', 'Task Status': 'Accept',
         'Site Name': 'SITE-BETA', 'FM Office': 'OF-DOS', 'Assign To FME Full Name': 'TEC DOS',
         'Task Category': 'CAT-B', 'Fault Level': 'Media', 'Dispatch Time': '2026-12-28 09:00:00', 'SLA Hour': '240'},
        {'Ticket Id': 'CM-ALFA-3', 'Task Type': 'CM', 'Task Status': 'completed',
         'Site Name': 'SITE-ALFA', 'FM Office': 'OF-UNO', 'Assign To FME Full Name': 'TEC UNO',
         'Task Category': 'CAT-A', 'Fault Level': 'Alta', 'Dispatch Time': '2026-12-26 09:00:00',
         'Complete Time': '2026-12-26 10:00:00', 'SLA Hour': '240', 'SLA Status': 'normal'},
    ],
    'ENTEL': [
        {'Número de WO': 'PM-ALFA-1', 'Task Type': 'PM', 'CorrectiveMaintenance_TaskStatus(schedule )': 'Dispatch',
         'Site Name(create)': 'SITE-ALFA', 'fm_office': 'OF-UNO', 'assign_to_fme': 'TEC UNO',
         'Task Category(create)': 'CAT-A', 'Fault Level(create)': 'Alta', 'dispatch_time': '2026-12-27 09:00:00',
         'SubmitTime(complete)': '2026-12-27 10:00:00', 'SLA Status': 'normal'},
        {'Número de WO': 'CM-BETA-2', 'Task Type': 'CM', 'CorrectiveMaintenance_TaskStatus(schedule )': 'Accept',
         'Site Name(create)': 'SITE-BETA', 'fm_office': 'OF-DOS', 'assign_to_fme': 'TEC DOS',
         'Task Category(create)': 'CAT-B', 'Fault Level(create)': 'Media', 'dispatch_time': '2026-12-28 09:00:00'},
        {'Número de WO': 'CM-ALFA-3', 'Task Type': 'CM', 'CorrectiveMaintenance_TaskStatus(schedule )': 'complete',
         'Site Name(create)': 'SITE-ALFA', 'fm_office': 'OF-UNO', 'assign_to_fme': 'TEC UNO',
         'Task Category(create)': 'CAT-A', 'Fault Level(create)': 'Alta', 'dispatch_time': '2026-12-26 09:00:00',
         'SubmitTime(complete)': '2026-12-26 10:00:00', 'SLA Status': 'normal'},
    ],
    'INTEGRATEL': [
        {'Task Id': 'PM-ALFA-1', 'Task Type': 'PM', 'Task Status': 'Dispatch',
         'Site Id Name': 'SITE-ALFA', 'Fm Office': 'OF-UNO', 'Assign To Fme': 'TEC1',
         'Assign To Fme Full Name': 'TEC UNO', 'Task Category': 'CAT-A', 'Dispatch Time': '2026-12-27 09:00:00',
         'Require Finish Time': '2026-12-27 13:00:00', 'Sla': '240'},
        {'Task Id': 'CM-BETA-2', 'Task Type': 'CM', 'Task Status': 'Accept',
         'Site Id Name': 'SITE-BETA', 'Fm Office': 'OF-DOS', 'Assign To Fme': 'TEC2',
         'Assign To Fme Full Name': 'TEC DOS', 'Task Category': 'CAT-B', 'Dispatch Time': '2026-12-28 09:00:00',
         'Sla': '240'},
        {'Task Id': 'CM-ALFA-3', 'Task Type': 'CM', 'Task Status': 'completed',
         'Site Id Name': 'SITE-ALFA', 'Fm Office': 'OF-UNO', 'Assign To Fme': 'TEC1',
         'Assign To Fme Full Name': 'TEC UNO', 'Task Category': 'CAT-A', 'Dispatch Time': '2026-12-26 09:00:00',
         'First Complete Time': '2026-12-26 10:00:00', 'Sla': '240', 'Sla Status': 'normal'},
    ],
    'PEXT': [
        {'Número de WO': 'PM-ALFA-1', 'Tipo tarea': 'PM', 'Ticket Status': 'Dispatch',
         'Nombre de Site': 'SITE-ALFA', 'Departamento': 'OF-UNO', 'Nombre de personal FLM asignado': 'TEC UNO',
         'Task Category': 'CAT-A', 'Fecha de creación (WO Creation date)': '2026-12-27 09:00:00'},
        {'Número de WO': 'CM-BETA-2', 'Tipo tarea': 'CM', 'Ticket Status': 'Accept',
         'Nombre de Site': 'SITE-BETA', 'Departamento': 'OF-DOS', 'Nombre de personal FLM asignado': 'TEC DOS',
         'Task Category': 'CAT-B', 'Fecha de creación (WO Creation date)': '2026-12-28 09:00:00'},
        {'Número de WO': 'CM-ALFA-3', 'Tipo tarea': 'CM', 'Ticket Status': 'completed',
         'Nombre de Site': 'SITE-ALFA', 'Departamento': 'OF-UNO', 'Nombre de personal FLM asignado': 'TEC UNO',
         'Task Category': 'CAT-A', 'Fecha de creación (WO Creation date)': '2026-12-26 09:00:00'},
    ],
}

ARCHIVO = {
    'CLARO': 'WOs All Claro.xlsx', 'ENTEL': 'WOs All Entel.xlsx',
    'INTEGRATEL': 'WOs All Integratel.xlsx', 'PEXT': 'WOs All Pext.xlsx',
}
SITIO = {'CLARO': 'Site Name', 'ENTEL': 'Site Name(create)', 'INTEGRATEL': 'Site Id Name', 'PEXT': 'Nombre de Site'}


@pytest.mark.parametrize('grupo', ['CLARO', 'ENTEL', 'INTEGRATEL', 'PEXT'])
def test_flm_tickets_filtra_todos_los_grupos(app, auth_client, servidor, monkeypatch, tmp_path, grupo):
    libro = Workbook()
    hoja = libro.active
    filas = FILAS[grupo]
    columnas = []
    for fila in filas:
        for columna in fila:
            if columna not in columnas:
                columnas.append(columna)
    hoja.append(columnas)
    for fila in filas:
        hoja.append([fila.get(columna, '') for columna in columnas])
    libro.save(tmp_path / ARCHIVO[grupo])
    monkeypatch.setitem(app.config, 'FLM_EXCEL_DIR', str(tmp_path))
    auth_client.get(f'/flm-excel/{grupo.lower()}/?vista=tickets')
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
        pagina.goto(servidor + '/?vista=tickets', wait_until='networkidle')
        # Limpiar filtros recordados de ejecuciones previas de la prueba.
        pagina.evaluate("localStorage.removeItem('fv-estado:%s')", 'FLM - ' + grupo)
        pagina.evaluate("localStorage.removeItem('fv-tipo:%s')", 'FLM - ' + grupo)
        pagina.reload(wait_until='networkidle')
        filas_dom = pagina.locator('.tabulator-row')
        por_texto = lambda texto: filas_dom.filter(has_text=texto)
        pw.expect(por_texto('PM-ALFA-1')).to_be_visible()
        # Buscador superior.
        buscar = pagina.locator('.fv-gestion #cc-buscar')
        buscar.fill('BETA')
        pw.expect(por_texto('CM-BETA-2')).to_be_visible()
        pw.expect(por_texto('PM-ALFA-1')).to_have_count(0)
        buscar.fill('')
        pw.expect(por_texto('PM-ALFA-1')).to_be_visible()
        # Pestaña por estado real.
        pestanas = pagina.locator('.fv-gestion .cc-tab')
        pestanas.filter(has_text='Dispatch').click()
        pw.expect(por_texto('PM-ALFA-1')).to_be_visible()
        pw.expect(por_texto('CM-BETA-2')).to_have_count(0)
        pestanas.filter(has_text='Todos').click()
        pw.expect(por_texto('CM-BETA-2')).to_be_visible()
        # Filtro por columna (site).
        campo_sitio = pagina.locator(f'.tabulator-col[tabulator-field="{SITIO[grupo]}"] .tabulator-header-filter input')
        campo_sitio.fill('')
        campo_sitio.press_sequentially('SITE-ALFA')
        pw.expect(por_texto('PM-ALFA-1')).to_be_visible()
        pw.expect(por_texto('CM-BETA-2')).to_have_count(0)
        campo_sitio.fill('')
        campo_sitio.press('Backspace')
        pw.expect(por_texto('CM-BETA-2')).to_be_visible()
        # Filtro de información del ticket (tuerca).
        pagina.locator('#btn-module-settings').click()
        pagina.locator('.fv-menu-item', has_text='Con información').click()
        pw.expect(por_texto('PM-ALFA-1')).to_have_count(0)
        pagina.locator('.fv-menu-item', has_text='Sin información').click()
        pw.expect(por_texto('PM-ALFA-1')).to_be_visible()
        pagina.locator('.fv-menu-item', has_text='Sin información').click()
        pw.expect(por_texto('PM-ALFA-1')).to_be_visible()
        assert not errores, errores
        navegador.close()
