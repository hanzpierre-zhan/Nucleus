"""Contexto explícito de los catálogos de cada FLM, sin duplicar sus datos."""
import json
import re
from services.normalizacion import normalizar
from flask import session
from sqlalchemy import func
from db import db
from models import Proyecto,NucleusData
from services.utilidades import get_menu_proyectos

FLM_NOMBRES=('FLM - ENTEL','FLM - INTEGRATEL','FLM - CLARO','FLM - PEXT')


def familia(nombre):
    n=normalizar(nombre)
    if n in ('flm','flmentel','entel'): return 'ENTEL'
    if n in ('pext','flmpext','entelpext','flmentelpext'): return 'PEXT'
    if n in ('flmclaro','claro'): return 'CLARO'
    if n in ('flmintegratel','integratel'): return 'INTEGRATEL'
    return ''


def vinculos_tickets(nombre, tickets, ver_cotizaciones, ver_caja):
    """Devuelve solo las referencias de los tickets visibles en este FLM."""
    from models import CajaChicaSolicitud
    from services.caja_chica import revision_guardada
    from services.rendicion_presupuesto_cotizacion import proyecto as familia_cotizacion

    def codigos(valor):
        return {part.strip().upper() for part in re.split(r'[,;|/\r\n]+', str(valor or '')) if part.strip()}

    actual = familia(nombre)
    cotizaciones, caja, por_cotizacion = set(), set(), {}
    if not tickets or not actual:
        return cotizaciones, caja
    if ver_cotizaciones:
        filas = (db.session.query(NucleusData.key_value, NucleusData.data_json)
                 .join(Proyecto, Proyecto.id == NucleusData.proyecto_id)
                 .filter(Proyecto.nombre == 'Cotizaciones'))
        for clave, crudo in filas:
            try:
                registro = json.loads(crudo or '{}')
            except ValueError:
                continue
            if not isinstance(registro, dict) or (familia(registro.get('PROYECTO FLM')) or familia_cotizacion(registro)) != actual:
                continue
            vinculados = codigos(registro.get('NUMERO WO')) & tickets
            cotizaciones.update(vinculados)
            numero = str(registro.get('N° COTIZACION') or clave or '').strip().upper()
            if numero and vinculados:
                por_cotizacion.setdefault(numero, set()).update(vinculados)
    if ver_caja:
        historial = db.session.query(CajaChicaSolicitud.historial).filter(
            func.upper(CajaChicaSolicitud.proyecto).in_((actual, nombre)),
            CajaChicaSolicitud.estado != 'ELIMINADO',
        )
        for (crudo,) in historial:
            try:
                eventos = json.loads(crudo or '[]')
            except ValueError:
                continue
            if not isinstance(eventos, list):
                continue
            eventos = [e for e in eventos if isinstance(e, dict)]
            formulario = next((e['formulario'] for e in reversed(eventos) if 'formulario' in e), {}) or {}
            if isinstance(formulario, dict):
                caja.update(codigos(formulario.get('wo')) & tickets)
            revision = revision_guardada(eventos) or {}
            if isinstance(revision, dict):
                caja.update(por_cotizacion.get(str(revision.get('cotizacion') or '').strip().upper(), ()))
    return cotizaciones, caja

def contexto_recursos():
    ctx=session.get('flm_resource_context')
    if not isinstance(ctx,dict) or ctx.get('catalogo_id')!=session.get('current_proyecto_id'): return None
    origen=db.session.get(Proyecto,ctx.get('flm_id'))
    if not origen or origen.nombre not in FLM_NOMBRES: return None
    if not any(p.id==origen.id for p in get_menu_proyectos(session.get('user_id'),session.get('rol'))): return None
    return {**ctx,'flm_nombre':origen.nombre,'familia':familia(origen.nombre)}

def familias_permitidas():
    return {familia(p.nombre) for p in get_menu_proyectos(session.get('user_id'),session.get('rol')) if familia(p.nombre)}

def filtrar_catalogo(datos):
    ctx=contexto_recursos()
    familias={ctx['familia']} if ctx else familias_permitidas()
    filtrados = [d for d in datos if familia(d.get('PROYECTO') or d.get('Proyecto')) in familias]
    return [{**d, ('Proyecto' if 'Proyecto' in d else 'PROYECTO'): ctx['flm_nombre']} for d in filtrados] if ctx else filtrados

def validar_fila_catalogo(datos):
    return familia(datos.get('PROYECTO') or datos.get('Proyecto')) in ({contexto_recursos()['familia']} if contexto_recursos() else familias_permitidas())
