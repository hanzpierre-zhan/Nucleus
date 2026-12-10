# -*- coding: utf-8 -*-
"""Unitarios de `config._normalizar_db_url` (resolución de la cadena de conexión).

Capa 1 de la estrategia (`docs/estrategia_testing.md` §3.5). Es la función que
decide la conexión a la base: un fallo aquí impide arrancar.
"""
import pytest

from config import _normalizar_db_url


@pytest.mark.parametrize('url, esperado', [
    # normal
    (None, None),
    ('', ''),
    ('sqlite:///x.db', 'sqlite:///x.db'),
    ('postgres://u:p@h/db', 'postgresql+psycopg2://u:p@h/db?sslmode=require'),
    ('postgresql://h/db', 'postgresql+psycopg2://h/db?sslmode=require'),
    # ya trae sslmode: no se duplica
    ('postgresql://h/db?sslmode=require',
     'postgresql+psycopg2://h/db?sslmode=require'),
    # channel_binding se elimina
    ('postgresql://h/db?channel_binding=require',
     'postgresql+psycopg2://h/db?sslmode=require'),
    ('postgresql://h/db?sslmode=require&channel_binding=require',
     'postgresql+psycopg2://h/db?sslmode=require'),
])
def test_normaliza_url(url, esperado):
    assert _normalizar_db_url(url) == esperado


@pytest.mark.parametrize('consulta, esperado', [
    ('channel_binding=require&sslmode=require', 'sslmode=require'),
    ('channel_binding=require&application_name=Nucleus%20Web', 'application_name=Nucleus%20Web&sslmode=require'),
    ('application_name=sslmode%3Ddisable', 'application_name=sslmode%3Ddisable&sslmode=require'),
])
def test_channel_binding_no_rompe_la_conexion_con_neon(consulta, esperado):
    assert _normalizar_db_url('postgresql://h/db?' + consulta) == 'postgresql+psycopg2://h/db?' + esperado
