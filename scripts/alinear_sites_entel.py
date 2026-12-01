# -*- coding: utf-8 -*-
"""Alinea el maestro SITE con los registros de FLM-ENTEL: antepone el 0 inicial.

Los registros que llegan de OWS guardan el site como ``0134024_AQ_Jaqui``
(``Site ID(create)`` / ``Site Name(create)``), mientras que el maestro SITE
tiene ``134024_AQ_Jaqui``. Al no coincidir el texto, el site no cruza con su
WO (alcance por proyecto, ficha, reportes).

Se corrige el maestro: a la fila cuyo ``Site`` es igual al nombre del registro
sin sus ceros iniciales se le antepone un ``0`` en ``Site`` y en
``Código del sitio | Site ID``. Solo se toca una fila cuando la coincidencia
es exacta y única; lo demás se informa y no se modifica.

Uso:
    python scripts/alinear_sites_entel.py                 # simulación (no escribe)
    python scripts/alinear_sites_entel.py --aplicar       # aplica y guarda respaldo
    python scripts/alinear_sites_entel.py --revertir backups/archivo.json

Contra producción basta exportar DATABASE_URL antes de ejecutarlo.
"""
import argparse
import json
import re
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app import create_app  # noqa: E402
from db import db  # noqa: E402
from models import NucleusData, Proyecto  # noqa: E402

MAESTRO = 'SITE'
CLIENTE = 'FLM - ENTEL'
CAMPO_NOMBRE = 'Site Name(create)'
CAMPO_CODIGO = 'Código del sitio | Site ID'
CAMPO_SITE = 'Site'
CARPETA_RESPALDO = Path(__file__).resolve().parent.parent / 'backups'


def cerrar_ceros(valor):
    """'0134024_AQ_Jaqui' -> '134024_AQ_Jaqui'."""
    return re.sub(r'^0+(?=\d)', '', str(valor or '').strip())


def texto(valor):
    return str(valor or '').strip()


def leer(proyecto):
    filas = NucleusData.query.filter_by(proyecto_id=proyecto.id).all()
    return [(fila.id, texto(fila.key_value), json.loads(fila.data_json or '{}')) for fila in filas]


def calcular():
    """Devuelve (cambios, ya_alineados, sin_maestro) sin escribir nada."""
    maestro_proy = Proyecto.query.filter_by(nombre=MAESTRO).one()
    cliente_proy = Proyecto.query.filter_by(nombre=CLIENTE).one()
    sitios = leer(maestro_proy)
    por_clave = {clave: (fila_id, datos) for fila_id, clave, datos in sitios}
    cambios, ya_alineados, sin_maestro = {}, set(), {}
    for _, _, datos in leer(cliente_proy):
        nombre = texto(datos.get(CAMPO_NOMBRE))
        if not nombre:
            continue
        if nombre in por_clave:  # el maestro ya tiene el nombre tal cual
            ya_alineados.add(nombre)
            continue
        base = cerrar_ceros(nombre)
        if base not in por_clave:
            sin_maestro.setdefault(base, (texto(datos.get('Site ID(create)')), nombre))
            continue
        fila_id, sitio = por_clave[base]
        clave = texto(sitio.get(CAMPO_SITE))
        if clave.startswith('0'):
            ya_alineados.add(clave)
            continue
        nueva = '0' + clave
        if nueva in por_clave:  # ya existe otra fila con el código corregido
            continue
        codigo = texto(sitio.get(CAMPO_CODIGO))
        cambios[fila_id] = {
            'id': fila_id, 'clave': clave, 'nueva_clave': nueva,
            'codigo': codigo, 'nuevo_codigo': ('0' + codigo) if codigo else '',
            'site_id_registro': texto(datos.get(CAMPO_NOMBRE)),
            'cliente': texto(datos.get('Ticket ID')) or texto(datos.get('Número de WO')),
        }
    return cambios, ya_alineados, sin_maestro


def aplicar(cambios):
    if not cambios:
        return None
    CARPETA_RESPALDO.mkdir(parents=True, exist_ok=True)
    marca = datetime.now().strftime('%Y%m%d_%H%M%S')
    respaldo = CARPETA_RESPALDO / ('sites_ceros_entel_%s.json' % marca)
    filas = {fila.id: fila for fila in NucleusData.query.filter(NucleusData.id.in_(list(cambios))).all()}
    guardado = []
    for fila_id, plan in cambios.items():
        fila = filas[fila_id]
        guardado.append({'id': fila_id, 'key_value': fila.key_value, 'data_json': fila.data_json,
                         'nueva_clave': plan['nueva_clave']})
    respaldo.write_text(json.dumps(guardado, ensure_ascii=False, indent=1), encoding='utf-8')
    for fila_id, plan in cambios.items():
        fila = filas[fila_id]
        datos = json.loads(fila.data_json or '{}')
        datos[CAMPO_SITE] = plan['nueva_clave']
        if plan['nuevo_codigo']:
            datos[CAMPO_CODIGO] = plan['nuevo_codigo']
        fila.key_value = plan['nueva_clave']
        fila.data_json = json.dumps(datos, ensure_ascii=False)
    db.session.commit()
    return respaldo


def revertir(ruta):
    guardado = json.loads(Path(ruta).read_text(encoding='utf-8'))
    for item in guardado:
        fila = db.session.get(NucleusData, item['id'])
        if fila is None:
            raise SystemExit('No existe la fila %s; no se revierte nada.' % item['id'])
        fila.key_value = item['key_value']
        fila.data_json = item['data_json']
    db.session.commit()
    print('Revertidas %d filas desde %s' % (len(guardado), ruta))


def main():
    parser = argparse.ArgumentParser(description='Antepone el 0 inicial a los site de FLM-ENTEL en el maestro SITE.')
    parser.add_argument('--aplicar', action='store_true', help='Guarda los cambios (por defecto solo simula).')
    parser.add_argument('--revertir', metavar='ARCHIVO', help='Deshace un respaldo guardado por este script.')
    args = parser.parse_args()

    aplicacion = create_app()
    with aplicacion.app_context():
        if args.revertir:
            revertir(args.revertir)
            return
        cambios, ya_alineados, sin_maestro = calcular()
        print('Maestro SITE vs registros de %s' % CLIENTE)
        print('  filas a corregir (anteponer 0): %d' % len(cambios))
        print('  filas ya alineadas            : %d' % len(ya_alineados))
        print('  site de %s sin fila en el maestro: %d' % (CLIENTE, len(sin_maestro)))
        if cambios:
            print('\n  primeras 10 correcciones:')
            for plan in list(cambios.values())[:10]:
                print('    %-45s -> %s' % (plan['clave'], plan['nueva_clave']))
        if sin_maestro:
            ruta = CARPETA_RESPALDO / 'sites_entel_sin_maestro.txt'
            CARPETA_RESPALDO.mkdir(parents=True, exist_ok=True)
            ruta.write_text('\n'.join('%s\t%s' % (codigo, nombre) for codigo, nombre in sorted(sin_maestro.values())),
                            encoding='utf-8')
            print('  lista de los que no están en el maestro: %s' % ruta)
        if not args.aplicar:
            print('\nSimulación: no se escribió nada. Usa --aplicar para corregir el maestro.')
            return
        respaldo = aplicar(cambios)
        print('\nAplicado. Respaldo: %s' % respaldo)


if __name__ == '__main__':
    main()
