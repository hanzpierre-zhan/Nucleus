import json
import re

import pytest

from db import db
from models import AppConfig, NucleusData, Proyecto

pw = pytest.importorskip('playwright.sync_api')
from test_e2e_navegador import servidor  # noqa: E402


OPCIONES = ['Pdt. Cotización', 'Cotizado', 'En Aprobación', 'Atendido', 'En proceso',
            'Observado', 'Rechazado', 'Validado', 'Cancelado']


def test_editar_campos_estado_es_desplegable_y_mueve_de_pestana(app, auth_client, servidor):
    clave = 'QA-ESTADO-SELECT'
    with app.app_context():
        proyecto = Proyecto.query.filter_by(nombre='Cotizaciones').one()
        pid = proyecto.id
        config = AppConfig.query.filter_by(proyecto_id=proyecto.id, clave='manual_columns').first()
        previo = config.valor if config else None
        columnas = json.loads(previo or '[]')
        columnas = [c for c in columnas if str(c.get('nombre', '')).strip().upper() != 'ESTADO COTIZACION']
        columnas.append({'nombre': 'ESTADO COTIZACION', 'tipo': 'lista', 'opciones': OPCIONES})
        if config is None:
            config = AppConfig(proyecto_id=proyecto.id, clave='manual_columns')
            db.session.add(config)
        config.valor = json.dumps(columnas)
        fila = NucleusData(proyecto_id=proyecto.id, key_value=clave, data_json=json.dumps({
            'N° COTIZACION': clave, 'CLIENTE': 'CLARO', 'PROYECTO FLM': 'FLM - CLARO',
            'ESTADO COTIZACION': 'Atendido', 'NUMERO WO': 'QA-WO', 'NOMBRE SITE': 'QA-SITE',
            'MOTIVO': 'Prueba', 'ITEMS_JSON': '[]', 'FECHA APROBACION': '2026-12-18 15:32:06',
        }, ensure_ascii=False))
        db.session.add(fila)
        db.session.commit()
        rid = fila.id
    try:
        with pw.sync_playwright() as play:
            navegador = play.chromium.launch()
            contexto = navegador.new_context()
            contexto.add_cookies([{'name': 'session', 'value': auth_client.get_cookie('session').value,
                                   'domain': '127.0.0.1', 'path': '/'}])
            pagina = contexto.new_page()
            pagina.route('**/api/perfil-personal', lambda ruta: ruta.fulfill(
                json={'perfil': {'fecha_nacimiento': '1990-01-01'}, 'cumpleanos': []}))
            pagina.goto(servidor + '/cot-new/')
            pagina.locator('.cn-tab[data-tab="atendido"]').click()
            pagina.locator('#cc-buscar').fill(clave)
            pagina.locator('#cn-lista a.cc-codigo-link', has_text=clave).click()
            dialogo = pagina.locator('#cc-solicitud-dialogo[open]')
            dialogo.get_by_role('button', name='Acciones', exact=True).click()
            dialogo.get_by_role('menuitem', name='Campos', exact=True).click()
            selector = pagina.locator('dialog[open] select[aria-label="ESTADO COTIZACION"]')
            pw.expect(selector).to_be_visible()
            assert selector.locator('option').all_text_contents() == OPCIONES
            assert selector.input_value() == 'Atendido'
            selector.select_option('En Aprobación')
            pw.expect(pagina.get_by_text('Cambios a guardar (1)', exact=True)).to_be_visible()
            pagina.get_by_role('button', name='Guardar cambios', exact=True).click()
            ok = pagina.locator('#nucleus-dialog-ok')
            pw.expect(ok).to_be_visible()
            ok.click()
            pw.expect(pagina.get_by_text('1 campo(s) actualizados en ' + clave + '.', exact=True)).to_be_visible()
            ok.click()
            # Ya no está en Atendido; sí aparece en Cotizaciones con el nuevo estado.
            pw.expect(pagina.locator('#cn-lista a.cc-codigo-link', has_text=clave)).to_have_count(0)
            pagina.locator('.cn-tab[data-tab="cotizaciones"]').click()
            pw.expect(pagina.locator('#cn-lista a.cc-codigo-link', has_text=clave)).to_be_visible()
            assert re.search(r'\bEn Aprobación\b', pagina.locator('#cn-lista').inner_text())
            navegador.close()
        with app.app_context():
            assert json.loads(db.session.get(NucleusData, rid).data_json)['ESTADO COTIZACION'] == 'En Aprobación'
    finally:
        with app.app_context():
            config = AppConfig.query.filter_by(proyecto_id=pid, clave='manual_columns').first()
            if config is not None:
                if previo is None:
                    db.session.delete(config)
                else:
                    config.valor = previo
            fila = db.session.get(NucleusData, rid)
            if fila is not None:
                db.session.delete(fila)
            db.session.commit()
