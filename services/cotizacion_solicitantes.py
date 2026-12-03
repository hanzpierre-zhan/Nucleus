"""Personas que pueden figurar como solicitantes de una cotización."""
import json
import re
import unicodedata
from collections import defaultdict

from models import NucleusData, Proyecto
from services.perfil_dataper import es_supervisor
from services.personal import nombre_completo
from services.usuarios import usuarios_activos


ROLES_ADMINISTRATIVOS = {'zeno', 'suport', 'admin', 'gestor', 'administrativo'}


def _clave(nombre):
    texto = unicodedata.normalize('NFKD', nombre.casefold())
    texto = ''.join(letra for letra in texto if not unicodedata.combining(letra))
    return tuple(sorted(re.findall(r'[a-z0-9]+', texto)))


def solicitantes():
    cuentas = usuarios_activos().all()
    por_nombre = defaultdict(list)
    opciones = {}
    for cuenta in cuentas:
        nombre = (cuenta.nombre or '').strip()
        if nombre:
            por_nombre[_clave(nombre)].append(cuenta)
        rol = str(cuenta.rol or '').strip().lower()
        if rol in ROLES_ADMINISTRATIVOS or rol == 'supervisor':
            opciones[cuenta.username] = nombre or cuenta.username

    fichas = (NucleusData.query.join(Proyecto, Proyecto.id == NucleusData.proyecto_id)
              .filter(Proyecto.nombre == 'Dataper').with_entities(NucleusData.data_json))
    nombres_dataper = set()
    for (crudo,) in fichas:
        try:
            datos = json.loads(crudo or '{}')
        except ValueError:
            continue
        if not isinstance(datos, dict) or not es_supervisor(datos):
            continue
        if str(datos.get('ESTADO') or '').strip().upper() == 'CESADO':
            continue
        nombre = nombre_completo(datos) or str(datos.get('TECNICO') or '').strip()
        clave = _clave(nombre)
        if not clave or clave in nombres_dataper:
            continue
        nombres_dataper.add(clave)
        coincidencias = por_nombre[clave]
        if len(coincidencias) == 1:
            cuenta = coincidencias[0]
            opciones[cuenta.username] = cuenta.nombre.strip()
        elif not coincidencias:
            opciones[nombre] = nombre
    return dict(sorted(opciones.items(), key=lambda persona: persona[1].casefold()))
