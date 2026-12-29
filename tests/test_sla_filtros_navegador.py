import json

import pytest

from db import db
from models import NucleusData, Proyecto

pw = pytest.importorskip('playwright.sync_api')
from test_e2e_navegador import servidor  # noqa: E402


def test_sla_filtros_reflejan_lista_y_estado_del_ticket(app, auth_client, servidor):
    claves = []
    with app.app_context():
        pid = Proyecto.query.filter_by(nombre='FLM - CLARO').one().id
        filas = [
            ('PM-FILTRO-1', {'Ticket Id': 'PM-FILTRO-1', 'Task Type': 'PM', 'Task Status': 'Dispatch',
                             'Arrive Time': '2026-12-28 09:00:00', 'SLA Hour': '240'}),
            ('PM-FILTRO-2', {'Ticket Id': 'PM-FILTRO-2', 'Task Type': 'PM', 'Task Status': 'Accept',
                             'Arrive Time': '2026-11-20 09:00:00', 'SLA Hour': '240'}),
        ]
        for clave, datos in filas:
            db.session.add(NucleusData(proyecto_id=pid, key_value=clave, data_json=json.dumps(datos)))
            claves.append(clave)
        db.session.commit()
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
            pagina.goto(servidor + '/sla/', wait_until='networkidle')
            pagina.locator('.sla-proyecto[data-proyecto="CLARO"]').click()
            pagina.locator('.sla-k[data-k="k1"]').click()
            pagina.locator('#sla-filtros-btn').click()
            tickets = pagina.locator('#sla-lista .sla-ticket')
            pw.expect(tickets.filter(has_text='PM-FILTRO-1')).to_be_visible()
            # La columna Estado muestra el estado real del ticket.
            pw.expect(pagina.locator('#sla-lista .sla-fila', has_text='PM-FILTRO-1').locator('.sla-wo-estado')).to_have_text('Dispatch')
            # El filtro de mes ahora también aplica a los casos abiertos.
            pw.expect(tickets.filter(has_text='PM-FILTRO-2')).to_have_count(0)
            pagina.locator('#sla-f-mes').fill('2026-11')
            pagina.locator('#sla-f-mes').dispatch_event('change')
            pw.expect(tickets.filter(has_text='PM-FILTRO-2')).to_be_visible()
            pw.expect(tickets.filter(has_text='PM-FILTRO-1')).to_have_count(0)
            pagina.locator('#sla-f-mes').fill('2026-12')
            pagina.locator('#sla-f-mes').dispatch_event('change')
            # El filtro Estado muestra los estados reales del ticket (Dispatch, Accept, ...).
            pagina.locator('#sla-f-estado').click()
            pop = pagina.locator('.sla-multi-pop')
            pw.expect(pop.get_by_text('Dispatch', exact=True)).to_be_visible()
            pw.expect(pop.get_by_text('Accept', exact=True)).to_be_visible()
            pop.locator('.sla-pop-op', has_text='Dispatch').locator('input').check()
            pagina.keyboard.press('Escape')
            pw.expect(tickets.filter(has_text='PM-FILTRO-1')).to_be_visible()
            pw.expect(tickets.filter(has_text='PM-FILTRO-2')).to_have_count(0)
            pagina.locator('#sla-f-estado').click()
            pop = pagina.locator('.sla-multi-pop')
            pop.locator('.sla-pop-op', has_text='Dispatch').locator('input').uncheck()
            pop.locator('.sla-pop-op', has_text='Accept').locator('input').check()
            pagina.keyboard.press('Escape')
            pagina.locator('#sla-f-mes').fill('2026-11')
            pagina.locator('#sla-f-mes').dispatch_event('change')
            pw.expect(tickets.filter(has_text='PM-FILTRO-2')).to_be_visible()
            pagina.locator('#sla-f-mes').fill('2026-12')
            pagina.locator('#sla-f-mes').dispatch_event('change')
            # K3 incluye abiertos del mes actual y de meses anteriores.
            pagina.locator('.sla-k[data-k="k3"]').click()
            pw.expect(tickets.filter(has_text='PM-FILTRO-1')).to_be_visible()
            pw.expect(tickets.filter(has_text='PM-FILTRO-2')).to_be_visible()
            assert not errores, errores
            navegador.close()
    finally:
        with app.app_context():
            NucleusData.query.filter(NucleusData.key_value.in_(claves)).delete(synchronize_session=False)
            db.session.commit()


def test_sla_filtra_en_todos_los_grupos_flm(app, auth_client, servidor):
    datos = {
        'FLM - ENTEL': (
            ('PM-ENT-1', {'Ticket ID': 'PM-ENT-1', 'Task Type': 'PM', 'Ticket Status': 'Dispatch',
                          'dispatch_time': '2026-12-28 09:00:00', 'SLA Target Time': '2026-12-28 13:00:00',
                          'Fault Level(create)': 'Alta', 'Site Name(create)': 'SITE-ENT-A', 'fm_office': 'OF-ENT-A',
                          'assign_to_fme': 'TEC-ENT-A', 'Task Category(create)': 'CAT-ENT-A'}),
            ('PM-ENT-2', {'Ticket ID': 'PM-ENT-2', 'Task Type': 'PM', 'Ticket Status': 'Accept',
                          'dispatch_time': '2026-12-28 10:00:00', 'SLA Target Time': '2026-12-28 14:00:00',
                          'Fault Level(create)': 'Alta', 'Site Name(create)': 'SITE-ENT-B', 'fm_office': 'OF-ENT-B',
                          'assign_to_fme': 'TEC-ENT-B', 'Task Category(create)': 'CAT-ENT-B'}),
        ),
        'FLM - INTEGRATEL': (
            ('PM-INT-1', {'Task Id': 'PM-INT-1', 'Task Type': 'PM', 'Task Status': 'Dispatch',
                          'Dispatch Time': '2026-12-28 09:00:00', 'Require Finish Time': '2026-12-29 09:00:00',
                          'Site Id Name': 'SITE-INT-A', 'Fm Office': 'OF-INT-A', 'Assign To Fme': 'TEC-INT-A',
                          'Assign To Fme Full Name': 'TEC INT A', 'Task Category': 'CAT-INT-A'}),
            ('PM-INT-2', {'Task Id': 'PM-INT-2', 'Task Type': 'PM', 'Task Status': 'Accept',
                          'Dispatch Time': '2026-12-28 10:00:00', 'Require Finish Time': '2026-12-29 10:00:00',
                          'Site Id Name': 'SITE-INT-B', 'Fm Office': 'OF-INT-B', 'Assign To Fme': 'TEC-INT-B',
                          'Assign To Fme Full Name': 'TEC INT B', 'Task Category': 'CAT-INT-B'}),
        ),
        'FLM - PEXT': (
            ('PM-PEX-1', {'Número de WO': 'PM-PEX-1', 'Tipo tarea': 'PM', 'Estado de la tarea (WO State)': 'Dispatch',
                          'Fecha de creación (WO Creation date)': '2026-12-28 09:00:00', 'Nombre de Site': 'SITE-PEX-A',
                          'Departamento': 'OF-PEX-A', 'Nombre de personal FLM asignado': 'TEC-PEX-A',
                          'Task Category': 'CAT-PEX-A'}),
            ('PM-PEX-2', {'Número de WO': 'PM-PEX-2', 'Tipo tarea': 'PM', 'Estado de la tarea (WO State)': 'Accept',
                          'Fecha de creación (WO Creation date)': '2026-12-28 10:00:00', 'Nombre de Site': 'SITE-PEX-B',
                          'Departamento': 'OF-PEX-B', 'Nombre de personal FLM asignado': 'TEC-PEX-B',
                          'Task Category': 'CAT-PEX-B'}),
        ),
    }
    with app.app_context():
        for nombre, filas in datos.items():
            pid = Proyecto.query.filter_by(nombre=nombre).one().id
            for clave, valores in filas:
                db.session.add(NucleusData(proyecto_id=pid, key_value=clave, data_json=json.dumps(valores)))
        db.session.commit()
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
            pagina.goto(servidor + '/sla/', wait_until='networkidle')
            for proyecto, k, visible, oculto in (
                ('ENTEL', 'k1', 'PM-ENT-1', 'PM-ENT-2'),
                ('INTEGRATEL', 'k1', 'PM-INT-1', 'PM-INT-2'),
                ('PEXT', 'k3', 'PM-PEX-1', 'PM-PEX-2'),
            ):
                pagina.locator(f'.sla-proyecto[data-proyecto="{proyecto}"]').click()
                pagina.locator(f'.sla-k[data-k="{k}"]').click()
                tickets = pagina.locator('#sla-lista .sla-ticket')
                pw.expect(tickets.filter(has_text=visible)).to_be_visible()
                pw.expect(tickets.filter(has_text=oculto)).to_be_visible()
                pagina.locator('#sla-filtros-btn').click()
                pagina.locator('#sla-f-estado').click()
                pop = pagina.locator('.sla-multi-pop')
                pop.locator('.sla-pop-op', has_text='Dispatch').locator('input').check()
                pagina.keyboard.press('Escape')
                pw.expect(tickets.filter(has_text=visible)).to_be_visible()
                pw.expect(tickets.filter(has_text=oculto)).to_have_count(0)
                pagina.locator('#sla-f-limpiar').click()
                pw.expect(tickets.filter(has_text=oculto)).to_be_visible()
                pagina.locator('#sla-filtros-btn').click()
            assert not errores, errores
            navegador.close()
    finally:
        with app.app_context():
            for nombre, filas in datos.items():
                pid = Proyecto.query.filter_by(nombre=nombre).one().id
                NucleusData.query.filter_by(proyecto_id=pid).filter(
                    NucleusData.key_value.in_([clave for clave, _ in filas])).delete(synchronize_session=False)
            db.session.commit()
