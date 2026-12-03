# -*- coding: utf-8 -*-
"""Avisos: enlaces clicables y publicación del aviso de seguridad 9112."""
from datetime import datetime

from db import db
from models import TokenStore
from migrations import aviso_seguridad_9112 as campana
from services import avisos


def test_enlazar_escapa_html_y_convierte_enlaces():
    salida = avisos.enlazar('Mira <b>esto</b> en https://forms.cloud.microsoft/r/484HJ1igiP y ya.')
    assert '&lt;b&gt;esto&lt;/b&gt;' in salida
    assert ('<a href="https://forms.cloud.microsoft/r/484HJ1igiP" target="_blank" '
            'rel="noopener noreferrer">https://forms.cloud.microsoft/r/484HJ1igiP</a>') in salida


def test_aviso_de_seguridad_se_publica_una_sola_vez_y_queda_vigente(app, auth_client):
    try:
        with app.app_context():
            assert campana.aplicar() is True
            assert campana.aplicar() is False  # idempotente: no duplica el aviso
            fila = TokenStore.query.filter_by(clave=campana.CLAVE).one()
            guardado = avisos.configuracion(fila)
            assert guardado['titulo'] == campana.TITULO
            assert '484HJ1igiP' in guardado['mensaje'] and guardado['web'] and guardado['movil']
        with app.test_request_context():
            vigentes = avisos.vigentes('web', datetime(2026, 12, 3, 10, 0, tzinfo=avisos.LIMA))
            assert any(aviso['clave'] == campana.CLAVE for aviso in vigentes)
        # En Inicio se ve el mensaje con el enlace clicable; la fecha de vencimiento no se muestra.
        inicio = auth_client.get('/inicio').data
        assert b'href="https://forms.cloud.microsoft/r/484HJ1igiP"' in inicio
        assert b'31/12/2026' not in inicio
    finally:
        with app.app_context():
            fila = TokenStore.query.filter_by(clave=campana.CLAVE).first()
            if fila:
                db.session.delete(fila)
                db.session.commit()
