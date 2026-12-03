# -*- coding: utf-8 -*-
"""Avisos: enlaces clicables y publicación del aviso de seguridad 9112."""
import json
from datetime import datetime

from db import db
from models import TokenStore
from migrations import aviso_seguridad_9112 as campana
from services import avisos

BASE = {'titulo': 'Prueba', 'mensaje': 'Mensaje', 'inicio': '2026-11-30T00:00', 'fin': '2026-12-31T23:59',
        'movil': True, 'web': True, 'activo': True}


def test_enlazar_escapa_html_y_convierte_enlaces():
    salida = avisos.enlazar('Mira <b>esto</b> en https://forms.cloud.microsoft/r/484HJ1igiP y ya.')
    assert '&lt;b&gt;esto&lt;/b&gt;' in salida
    assert ('<a href="https://forms.cloud.microsoft/r/484HJ1igiP" target="_blank" '
            'rel="noopener noreferrer">https://forms.cloud.microsoft/r/484HJ1igiP</a>') in salida


def test_vence_texto_muestra_la_hora_solo_si_se_pide(app):
    claves = ['aviso_nucleus_' + 'a' * 32, 'aviso_nucleus_' + 'b' * 32]
    try:
        with app.app_context():
            db.session.add_all([
                TokenStore(clave=claves[0], valor=json.dumps({**BASE, 'mostrar_hora': True})),
                TokenStore(clave=claves[1], valor=json.dumps({**BASE, 'mostrar_hora': False})),
            ])
            db.session.commit()
        with app.test_request_context():
            vigentes = {aviso['clave']: aviso
                        for aviso in avisos.vigentes('web', datetime(2026, 12, 3, 10, 0, tzinfo=avisos.LIMA))}
        assert vigentes[claves[0]]['vence_texto'].endswith('h (Perú)')
        assert vigentes[claves[1]]['vence_texto'] == '31/12/2026'
    finally:
        with app.app_context():
            for clave in claves:
                fila = TokenStore.query.filter_by(clave=clave).first()
                if fila:
                    db.session.delete(fila)
            db.session.commit()


def test_aviso_de_seguridad_se_publica_una_sola_vez_y_queda_vigente(app, auth_client):
    try:
        with app.app_context():
            assert campana.aplicar() is True
            assert campana.aplicar() is False  # idempotente: no duplica el aviso
            fila = TokenStore.query.filter_by(clave=campana.CLAVE).one()
            guardado = avisos.configuracion(fila)
            assert guardado['titulo'] == campana.TITULO
            assert '484HJ1igiP' in guardado['mensaje'] and guardado['web'] and guardado['movil']
            assert guardado['mostrar_hora'] is False
        with app.test_request_context():
            vigentes = avisos.vigentes('web', datetime(2026, 12, 3, 10, 0, tzinfo=avisos.LIMA))
            aviso = next(aviso for aviso in vigentes if aviso['clave'] == campana.CLAVE)
            assert aviso['vence_texto'] == '31/12/2026'  # sin hora
        # En Inicio el enlace del formulario queda clicable.
        inicio = auth_client.get('/inicio').data
        assert b'href="https://forms.cloud.microsoft/r/484HJ1igiP"' in inicio
    finally:
        with app.app_context():
            fila = TokenStore.query.filter_by(clave=campana.CLAVE).first()
            if fila:
                db.session.delete(fila)
                db.session.commit()
