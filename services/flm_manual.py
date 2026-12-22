"""Columnas manuales de FLM cuando los tickets vienen del Excel compartido.

El Excel es la fuente de solo lectura. Los valores que se escriben en las
columnas manuales se guardan aquí en Neon (una fila por ticket editado), no en
una copia completa de todos los tickets.
"""
import json
from datetime import datetime

from flask import session

from db import db
from models import AppConfig, FlmManual
from services.recursos_flm import FLM_NOMBRES


def vista_excel(nombre_proyecto):
    """True cuando el proyecto FLM se abrió desde el grupo FLM (fuente Excel)."""
    nombre = str(nombre_proyecto or '').strip()
    if nombre not in FLM_NOMBRES:
        return False
    operador = nombre.removeprefix('FLM - ').strip().lower()
    return bool(operador) and session.get('flm_vista_excel') == operador


def columnas(proyecto_id):
    """Definiciones de columnas manuales configuradas para el proyecto."""
    cfg = AppConfig.query.filter_by(proyecto_id=proyecto_id, clave='manual_columns').first()
    try:
        lista = json.loads(cfg.valor) if cfg and cfg.valor else []
    except (TypeError, ValueError):
        lista = []
    if not isinstance(lista, list):
        return {}
    return {
        str(c.get('nombre') or '').strip(): c
        for c in lista
        if isinstance(c, dict) and str(c.get('nombre') or '').strip()
    }


def valores(proyecto_id):
    """{clave_ticket: {columna_manual: valor}} guardado en Neon."""
    salida = {}
    filas = db.session.query(FlmManual.key_value, FlmManual.data_json).filter_by(proyecto_id=proyecto_id)
    for clave, crudo in filas:
        try:
            datos = json.loads(crudo or '{}')
        except (TypeError, ValueError):
            continue
        if isinstance(datos, dict):
            salida[str(clave).strip()] = datos
    return salida


def guardar(proyecto_id, key, campo, valor, usuario=''):
    """Guarda (o limpia) una columna manual para un ticket. Devuelve sus valores."""
    campo = str(campo or '').strip()
    definicion = columnas(proyecto_id).get(campo)
    if definicion is None:
        raise ValueError('Esa columna no es manual; los datos del Excel son de solo lectura.')
    texto = '' if valor is None else str(valor).strip()
    if str(definicion.get('tipo') or '').strip().lower() == 'lista':
        opciones = [str(o).strip() for o in (definicion.get('opciones') or []) if str(o).strip()]
        if texto and opciones and texto not in opciones:
            raise ValueError('Valor no permitido para %s.' % campo)
    clave = str(key or '').strip()
    if not clave:
        raise ValueError('Falta el ticket.')
    fila = FlmManual.query.filter_by(proyecto_id=proyecto_id, key_value=clave).first()
    datos = {}
    if fila:
        try:
            datos = json.loads(fila.data_json or '{}')
        except (TypeError, ValueError):
            datos = {}
        if not isinstance(datos, dict):
            datos = {}
    if texto:
        datos[campo] = texto
    else:
        datos.pop(campo, None)
    if not datos:
        if fila:
            db.session.delete(fila)
            db.session.commit()
        return {}
    if fila is None:
        fila = FlmManual(proyecto_id=proyecto_id, key_value=clave)
        db.session.add(fila)
    fila.data_json = json.dumps(datos, ensure_ascii=False)
    fila.actualizado_por = str(usuario or '')
    fila.actualizado_en = datetime.utcnow()
    db.session.commit()
    return datos
