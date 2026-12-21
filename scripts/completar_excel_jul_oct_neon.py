# -*- coding: utf-8 -*-
"""Completa en Neon los datos vacíos de Cotizaciones (jul–oct) usando el Excel.

Reglas (solo rellena, nunca sobrescribe un valor existente):
  * Solo filas del Excel con período de ejecución 202607M..202610M (jul–oct).
  * Solo casos que existen en Neon (clave exacta o alias regularizado), están
    aprobados/atendidos y tienen seguimiento en `refacturable_detalle`.
  * No toca cancelados, Gasto Cobra, En Aprobación ni casos sin seguimiento.
  * Rellena:
      - `refacturable_detalle`: numero_expense, codigo_ajb_ejb, observacion.
      - `nucleus_data`: DOCUMENTADOR RESPONSABLE, TIPO DE GASTO, NUMERO WO,
        NOMBRE SITE, NOMBRE CLIENTE, REGION + DEPARTAMENTO, MOTIVO.
      - CODIGO SITE solo cuando el código del Excel coincide con el prefijo del
        NOMBRE SITE (evita códigos inconsistentes).
  * Los valores distintos que ya existen en Neon (WO, Documentador, Expense,
    AJB, site) se dejan como están y se informan.

Plan B:
  * Sin --apply solo simula.
  * Con --apply guarda un respaldo JSON completo antes de modificar y aplica
    todo en una sola transacción con bloqueo por fila (FOR UPDATE).
  * Cada `nucleus_data` modificado guarda su copia anterior en `nucleus_history`.
  * --rollback <respaldo.json> restaura exactamente los valores originales.
"""
import argparse
import hashlib
import json
import os
import re
import sys
import unicodedata
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

import psycopg2
from psycopg2.extras import RealDictCursor

BASE_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BASE_DIR))

EXCEL = Path(r'C:\Users\Hanz\Desktop\Control General - Refacturables (2).xlsx')
PERIODOS = ('202607M', '202608M', '202609M', '202610M')
SENT = {'NO TIENE', 'PENDIENTE', 'NO APLICA', 'SIN WO', 'SIN TICKET', '-', 'NA', 'N/A', '--',
        'NONE', 'NULL'}
ROLES_MSG = 'Regularizacion Jul-Oct'


def normalizar_url(url):
    u = str(url or '').strip()
    if not u:
        raise SystemExit('Falta DATABASE_URL o --url.')
    if u.startswith('postgresql+psycopg2://'):
        u = 'postgresql://' + u[len('postgresql+psycopg2://'):]
    elif u.startswith('postgres://'):
        u = 'postgresql://' + u[len('postgres://'):]
    if u.startswith('sqlite'):
        raise SystemExit('Este script opera solo sobre PostgreSQL/Neon.')
    return u


def host_seguro(url):
    from urllib.parse import urlsplit
    return urlsplit(url).hostname or ''


def clean(v):
    s = '' if v is None else str(v).strip()
    return '' if s.upper() in SENT else s


def norm(v):
    return re.sub(r'\s+', '', str(v or '').strip().upper())


def nname(v):
    s = unicodedata.normalize('NFKD', str(v or '')).encode('ascii', 'ignore').decode().lower()
    return re.sub(r'\s+', ' ', s).strip()


def leer_excel():
    import openpyxl
    wb = openpyxl.load_workbook(str(EXCEL), data_only=True, read_only=True)
    ws = wb['Expenses']
    rows = list(ws.iter_rows(min_row=5, values_only=True))
    cab = [str(x).strip() if x is not None else '' for x in rows[0]]
    casos = []
    for n, r in enumerate(rows[1:], start=6):
        if not any(v not in (None, '') for v in r):
            continue
        d = dict(zip(cab, r))
        d['_fila'] = n
        if str(d.get('Período de ejecución') or '').strip() in PERIODOS:
            casos.append(d)
    wb.close()
    return casos


def cargar_neon(conn, readonly=True):
    conn.set_session(readonly=readonly, autocommit=readonly)
    cur = conn.cursor(cursor_factory=RealDictCursor)
    cur.execute("SELECT id FROM proyectos WHERE nombre = 'Cotizaciones'")
    pid = cur.fetchone()['id']
    cur.execute("SELECT id, key_value, data_json FROM nucleus_data WHERE proyecto_id = %s", (pid,))
    filas = []
    for r in cur.fetchall():
        try:
            datos = json.loads(r['data_json'] or '{}')
        except (TypeError, ValueError):
            continue
        if isinstance(datos, dict):
            filas.append((r['id'], r['key_value'], datos))
    cur.execute("SELECT origen_id, data_json, actualizado_por, actualizado_en FROM refacturable_detalle")
    detalle = {}
    for r in cur.fetchall():
        try:
            datos = json.loads(r['data_json'] or '{}')
        except (TypeError, ValueError):
            datos = {}
        detalle[r['origen_id']] = {'data': datos, 'actualizado_por': r['actualizado_por'],
                                   'actualizado_en': r['actualizado_en']}
    cur.execute("SELECT username, nombre FROM usuarios")
    usuarios = {str(r['username'] or '').strip(): str(r['nombre'] or '').strip() for r in cur.fetchall()}
    cur.close()
    return pid, filas, detalle, usuarios


def usuario_para(nombre, usuarios):
    s = str(nombre or '').strip()
    if not s:
        return ''
    if s in usuarios:
        return s
    t = nname(s)
    for u, n in usuarios.items():
        if nname(n) == t or nname(u) == t:
            return u
    for u, n in usuarios.items():
        if t and (nname(n).startswith(t + ' ') or nname(u).startswith(t)):
            return u
    return s


def calcular_cambios(casos, filas, detalle, usuarios):
    bynorm = defaultdict(dict)
    for rid, kv, d in filas:
        for k in (norm(d.get('N° COTIZACION')), norm(kv)):
            if k:
                bynorm[k][rid] = (rid, kv, d)
    alias = {}
    for c in casos:
        k = norm(clean(c.get('Presupuesto o cotización')))
        if k in bynorm:
            continue
        rk = clean(c.get('Presupuesto o cotización'))
        if not rk:
            continue
        pat = re.compile(r'(?<![A-Z0-9-])' + re.escape(rk.upper()) + r'(?![A-Z0-9-])')
        hits = []
        for rid, kv, d in filas:
            txt = (str(d.get('MOTIVO') or '') + ' ' + str(d.get('OBJETIVO') or '') + ' '
                   + str(d.get('OBSERVACION') or '')).upper()
            if pat.search(txt):
                hits.append((rid, kv, d))
        if len(hits) == 1:
            alias[c['_fila']] = hits[0]

    saltos = Counter()
    cambios = []
    vistos = {}
    choques = []
    por_rid = defaultdict(list)

    def agregar(c, rid, kv, d, dd, via, scope, campo, valor, anterior):
        sig = (rid, scope, campo)
        valor_txt = str(valor).strip()
        if sig in vistos:
            if str(vistos[sig][1]).strip() != valor_txt:
                choques.append({'fila': c['_fila'], 'key': clean(c.get('Presupuesto o cotización')),
                                'campo': campo, 'antes': vistos[sig][1], 'ahora': valor_txt})
            return
        vistos[sig] = valor_txt
        item = {'fila': c['_fila'], 'key': clean(c.get('Presupuesto o cotización')), 'via': via,
                'origen_id': rid, 'neon_key': kv, 'scope': scope, 'campo': campo,
                'valor': valor_txt, 'anterior': anterior}
        cambios.append(item)
        por_rid[rid].append(item)

    for c in casos:
        fila = c['_fila']
        key = clean(c.get('Presupuesto o cotización'))
        matches = list((bynorm.get(norm(key)) or {}).values())
        matched = None
        via = ''
        if len(matches) == 1:
            matched, via = matches[0], 'exacta'
        elif not matches and fila in alias:
            matched, via = alias[fila], 'alias'
        if not matched:
            saltos['no_existe'] += 1
            continue
        rid, kv, d = matched
        info = detalle.get(rid)
        ec = str(d.get('ESTADO COTIZACION') or '').strip()
        tg = str(d.get('TIPO DE GASTO') or d.get('TIPO GASTO') or '').strip()
        if ec.lower() in ('cancelado', 'cancelada', 'anulado', 'anulada', 'rechazado', 'rechazada'):
            saltos['cancelado'] += 1
            continue
        if tg == 'Gasto Cobra':
            saltos['gasto_cobra'] += 1
            continue
        if ec == 'En Aprobación':
            saltos['en_aprobacion'] += 1
            continue
        if info is None:
            saltos['sin_refacturable_detalle'] += 1
            continue
        dd = info['data']

        ex = clean(c.get('N.º Expense'))
        if ex and not clean(dd.get('numero_expense')):
            agregar(c, rid, kv, d, dd, via, 'det', 'numero_expense', ex, dd.get('numero_expense'))
        ex = clean(c.get('Código AJB/EJB'))
        if ex and not clean(dd.get('codigo_ajb_ejb')):
            agregar(c, rid, kv, d, dd, via, 'det', 'codigo_ajb_ejb', ex, dd.get('codigo_ajb_ejb'))
        ex = clean(c.get('Observaciones'))
        if ex and not clean(dd.get('observacion')):
            agregar(c, rid, kv, d, dd, via, 'det', 'observacion', ex, dd.get('observacion'))

        ex = clean(c.get('Documentador Responsable'))
        ne_doc = str(d.get('DOCUMENTADOR RESPONSABLE') or '').strip()
        ne_aten = str(d.get('ATENDIDO POR') or '').strip()
        if ex and not ne_doc and not ne_aten:
            agregar(c, rid, kv, d, dd, via, 'data', 'DOCUMENTADOR RESPONSABLE',
                    usuario_para(ex, usuarios), d.get('DOCUMENTADOR RESPONSABLE'))
        if not tg:
            agregar(c, rid, kv, d, dd, via, 'data', 'TIPO DE GASTO', 'Refacturable', d.get('TIPO DE GASTO'))
        ex = clean(c.get('N.º de WO'))
        if ex and not clean(d.get('NUMERO WO')):
            agregar(c, rid, kv, d, dd, via, 'data', 'NUMERO WO', ex, d.get('NUMERO WO'))
        ex = clean(c.get('Nombre site'))
        if ex and not str(d.get('NOMBRE SITE') or '').strip():
            agregar(c, rid, kv, d, dd, via, 'data', 'NOMBRE SITE', ex, d.get('NOMBRE SITE'))
        ex_code = clean(c.get('Código site'))
        ne_code = str(d.get('CODIGO SITE') or '').strip()
        if ex_code and not ne_code:
            sitio = str(d.get('NOMBRE SITE') or '')
            prefijo = sitio.split('_', 1)[0] if '_' in sitio else ''
            if prefijo and prefijo.lstrip('0') == ex_code.lstrip('0'):
                agregar(c, rid, kv, d, dd, via, 'data', 'CODIGO SITE',
                        prefijo, d.get('CODIGO SITE'))
            else:
                saltos['codigo_site_dudoso'] += 1
        ex = clean(c.get('Nombre del cliente'))
        if ex and not str(d.get('NOMBRE CLIENTE') or '').strip():
            agregar(c, rid, kv, d, dd, via, 'data', 'NOMBRE CLIENTE', ex, d.get('NOMBRE CLIENTE'))
        ex = clean(c.get('Región'))
        if ex and not str(d.get('REGION') or '').strip() and not str(d.get('DEPARTAMENTO') or '').strip():
            agregar(c, rid, kv, d, dd, via, 'data', 'DEPARTAMENTO', ex, d.get('DEPARTAMENTO'))
            agregar(c, rid, kv, d, dd, via, 'data', 'REGION', ex, d.get('REGION'))
        ex = clean(c.get('Descripción'))
        if ex and not str(d.get('MOTIVO') or '').strip() and not str(d.get('OBJETIVO') or '').strip():
            agregar(c, rid, kv, d, dd, via, 'data', 'MOTIVO', ex, d.get('MOTIVO'))

    return cambios, por_rid, saltos, choques


def nuevo_detalle(dd, items):
    limpio = dict(dd)
    for it in items:
        limpio[it['campo']] = it['valor']
    return limpio


def nuevo_datos(d, items):
    limpio = dict(d)
    for it in items:
        limpio[it['campo']] = it['valor']
    return limpio


def resumen_cambios(cambios, saltos, choques):
    por_campo = Counter((x['scope'], x['campo']) for x in cambios)
    rid_data = {x['origen_id'] for x in cambios if x['scope'] == 'data'}
    rid_det = {x['origen_id'] for x in cambios if x['scope'] == 'det'}
    print('Casos jul-oct leídos del Excel:', len({x['fila'] for x in cambios}) if cambios else 0)
    print('Cambios propuestos:', len(cambios), '| filas nucleus_data:', len(rid_data),
          '| filas refacturable_detalle:', len(rid_det))
    for (scope, campo), n in sorted(por_campo.items()):
        print('  %-5s %-28s %d' % (scope, campo, n))
    print('Omitidos:', dict(saltos))
    if choques:
        print('Choques entre filas del Excel (no se aplican):', len(choques))
        for x in choques[:20]:
            print(' ', x)
    return por_campo


def aplicar(url, pid, cambios, por_rid, filas, detalle, backup_dir):
    ahora = datetime.now(timezone.utc).replace(tzinfo=None)
    stamp = datetime.now().strftime('%Y%m%dT%H%M%S')
    backup_dir.mkdir(parents=True, exist_ok=True)
    ruta_backup = backup_dir / ('completar_jul_oct_%s.json' % stamp)
    conn = psycopg2.connect(url, connect_timeout=20)
    try:
        conn.autocommit = False
        cur = conn.cursor(cursor_factory=RealDictCursor)
        # Bloquear las filas afectadas y verificar que no cambiaron desde el dry-run.
        ids = sorted(por_rid)
        cur.execute("SELECT id, proyecto_id, key_value, data_json FROM nucleus_data WHERE id = ANY(%s) FOR UPDATE", (ids,))
        actuales_n = {r['id']: r for r in cur.fetchall()}
        cur.execute("SELECT origen_id, data_json, actualizado_por, actualizado_en FROM refacturable_detalle WHERE origen_id = ANY(%s) FOR UPDATE", (ids,))
        actuales_d = {r['origen_id']: r for r in cur.fetchall()}

        orig_n = {rid: {'id': rid, 'key_value': kv, 'data_json': None, 'data_json_nuevo': None}
                  for rid, kv, _d in filas if rid in ids}
        orig_d = {rid: {'origen_id': rid, 'data_json_original': None, 'data_json_nuevo': None,
                        'actualizado_por_original': None, 'actualizado_en_original': None}
                  for rid in ids if rid in detalle}

        cambios_por_rid = defaultdict(list)
        for it in cambios:
            cambios_por_rid[it['origen_id']].append(it)

        for rid in ids:
            items = cambios_por_rid[rid]
            # Datos originales del dry-run deben coincidir con los actuales (bloqueados).
            guardado = detalle.get(rid)
            if any(x['scope'] == 'det' for x in items):
                if rid not in actuales_d or guardado is None:
                    raise RuntimeError('Cambió refacturable_detalle de %s; vuelve a ejecutar el dry-run.' % rid)
                d_actual = json.loads(actuales_d[rid]['data_json'] or '{}')
                if d_actual != guardado['data']:
                    raise RuntimeError('Cambió refacturable_detalle de %s; vuelve a ejecutar el dry-run.' % rid)
                d_nuevo = nuevo_detalle(d_actual, items)
                orig_d[rid]['data_json_original'] = actuales_d[rid]['data_json']
                orig_d[rid]['data_json_nuevo'] = json.dumps(d_nuevo, ensure_ascii=False)
                orig_d[rid]['actualizado_por_original'] = actuales_d[rid]['actualizado_por']
                orig_d[rid]['actualizado_en_original'] = (actuales_d[rid]['actualizado_en'].isoformat()
                                                          if actuales_d[rid]['actualizado_en'] else None)
            if any(x['scope'] == 'data' for x in items):
                if rid not in actuales_n:
                    raise RuntimeError('Cambió nucleus_data de %s; vuelve a ejecutar el dry-run.' % rid)
                d_actual = json.loads(actuales_n[rid]['data_json'] or '{}')
                d_esperado = next(d for rid2, _kv, d in filas if rid2 == rid)
                if d_actual != d_esperado:
                    raise RuntimeError('Cambió nucleus_data de %s; vuelve a ejecutar el dry-run.' % rid)
                d_nuevo = nuevo_datos(d_actual, items)
                orig_n[rid]['data_json'] = actuales_n[rid]['data_json']
                orig_n[rid]['data_json_nuevo'] = json.dumps(d_nuevo, ensure_ascii=False)

        backup = {
            'generado': ahora.isoformat(),
            'host': host_seguro(url),
            'proyecto_id': pid,
            'actualizado_por': ROLES_MSG,
            'cambios': cambios,
            'nucleus_data': [x for x in orig_n.values() if x['data_json'] is not None],
            'refacturable_detalle': [x for x in orig_d.values() if x['data_json_original'] is not None],
        }
        ruta_backup.write_text(json.dumps(backup, ensure_ascii=False, indent=1), encoding='utf-8')

        # Aplicar cambios en una sola transacción.
        historial = 0
        for rid, items in cambios_por_rid.items():
            datos_items = [x for x in items if x['scope'] == 'data']
            det_items = [x for x in items if x['scope'] == 'det']
            if datos_items:
                d_actual = json.loads(actuales_n[rid]['data_json'] or '{}')
                d_nuevo = nuevo_datos(d_actual, datos_items)
                cur.execute(
                    "INSERT INTO nucleus_history (proyecto_id, key_value, data_json, fecha_consolidado) VALUES (%s, %s, %s, %s)",
                    (pid, actuales_n[rid]['key_value'], actuales_n[rid]['data_json'],
                     datetime.utcnow()))
                historial += 1
                cur.execute("UPDATE nucleus_data SET data_json = %s WHERE id = %s",
                            (json.dumps(d_nuevo, ensure_ascii=False), rid))
            if det_items:
                d_actual = json.loads(actuales_d[rid]['data_json'] or '{}')
                d_nuevo = nuevo_detalle(d_actual, det_items)
                cur.execute(
                    "UPDATE refacturable_detalle SET data_json = %s, actualizado_por = %s, actualizado_en = %s "
                    "WHERE origen_id = %s",
                    (json.dumps(d_nuevo, ensure_ascii=False), ROLES_MSG, ahora, rid))
        conn.commit()
        cur.close()
        return ruta_backup, historial
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def rollback(url, ruta, force=False):
    data = json.loads(Path(ruta).read_text(encoding='utf-8'))
    conn = psycopg2.connect(url, connect_timeout=20)
    try:
        conn.autocommit = False
        cur = conn.cursor(cursor_factory=RealDictCursor)
        restaurados_n = restaurados_d = 0
        for x in data.get('nucleus_data', []):
            rid = x['id']
            original = x['data_json']
            esperado = x.get('data_json_nuevo')
            cur.execute("SELECT data_json FROM nucleus_data WHERE id = %s FOR UPDATE", (rid,))
            r = cur.fetchone()
            if not r:
                raise RuntimeError('No existe nucleus_data id=%s' % rid)
            actual = r['data_json']
            if actual == original:
                continue
            if actual != esperado and not force:
                raise RuntimeError('nucleus_data id=%s cambió después de la actualización; usa --force para restaurar.' % rid)
            cur.execute("UPDATE nucleus_data SET data_json = %s WHERE id = %s", (original, rid))
            restaurados_n += 1
        for x in data.get('refacturable_detalle', []):
            rid = x['origen_id']
            original = x['data_json_original']
            esperado = x.get('data_json_nuevo')
            cur.execute("SELECT data_json FROM refacturable_detalle WHERE origen_id = %s FOR UPDATE", (rid,))
            r = cur.fetchone()
            if not r:
                continue
            actual = r['data_json']
            if actual == original:
                continue
            if actual != esperado and not force:
                raise RuntimeError('refacturable_detalle origen_id=%s cambió después de la actualización; usa --force para restaurar.' % rid)
            cur.execute(
                "UPDATE refacturable_detalle SET data_json = %s, actualizado_por = %s, actualizado_en = %s "
                "WHERE origen_id = %s",
                (original, x.get('actualizado_por_original'), x.get('actualizado_en_original'), rid))
            restaurados_d += 1
        conn.commit()
        cur.close()
        print('Rollback aplicado: nucleus_data=%d, refacturable_detalle=%d' % (restaurados_n, restaurados_d))
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def main():
    global EXCEL
    ap = argparse.ArgumentParser()
    ap.add_argument('--url', default=os.environ.get('DATABASE_URL', ''))
    ap.add_argument('--apply', action='store_true')
    ap.add_argument('--rollback', default='')
    ap.add_argument('--force', action='store_true')
    ap.add_argument('--backup-dir', default=str(BASE_DIR / 'backups' / 'regularizacion_jul_oct'))
    ap.add_argument('--excel', default=str(EXCEL))
    args = ap.parse_args()
    url = normalizar_url(args.url)
    if args.rollback:
        rollback(url, args.rollback, force=args.force)
        return
    EXCEL = Path(args.excel)
    casos = leer_excel()
    conn = psycopg2.connect(url, connect_timeout=20)
    try:
        pid, filas, detalle, usuarios = cargar_neon(conn, readonly=True)
        cambios, por_rid, saltos, choques = calcular_cambios(casos, filas, detalle, usuarios)
        resumen_cambios(cambios, saltos, choques)
        if not args.apply:
            print('\nDRY-RUN: no se escribió nada. Usa --apply para aplicar.')
            return
        if choques:
            raise SystemExit('Hay valores distintos entre filas del Excel; revísalos antes de aplicar.')
        if not cambios:
            print('Nada que actualizar en Neon.')
            return
        ruta, historial = aplicar(url, pid, cambios, por_rid, filas, detalle, Path(args.backup_dir))
        print('\nAPLICADO. Respaldo:', ruta)
        print('Historial creado en nucleus_history:', historial)
        print('Rollback: python scripts/completar_excel_jul_oct_neon.py --url "$DATABASE_URL" --rollback "%s"' % ruta)
    finally:
        try:
            conn.close()
        except Exception:
            pass


if __name__ == '__main__':
    main()
