# -*- coding: utf-8 -*-
"""Sincroniza `mes_cierre` de Liquidaciones con el "Período de ejecución" del Excel.

Regla:
  * Toma las filas del Excel cuyo "Período de ejecución" tiene formato YYYYMMM
    (por ejemplo 202610M) y lo convierte a YYYY-MM (2026-10).
  * Busca el caso en Neon (Cotizaciones) por N.º de cotización / key_value o el
    mismo alias por mención en MOTIVO/OBJETIVO/OBSERVACION que usó el script de
    regularización jul-oct.
  * Actualiza `refacturable_detalle.data_json -> mes_cierre` para que coincida
    con el período del Excel, aunque ya tuviera otro valor.
  * Omite cancelados/anulados/rechazados, Gasto Cobra, En Aprobación y casos sin
    `refacturable_detalle`. Informa todo lo omitido.

Plan B:
  * Sin --apply solo simula (no escribe nada).
  * Con --apply guarda un respaldo JSON completo antes de modificar y aplica
    todo en una sola transacción con bloqueo FOR UPDATE.
  * --rollback <respaldo.json> restaura exactamente los valores originales.
"""
import argparse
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

EXCEL = Path(r'C:\Users\Hanz\Desktop\Control General - Refacturables (2) - RESPALDO 20261221_124816.xlsx')
ROLES_MSG = 'Sincronizacion Mes de Cierre'
FUERA = {'cancelado', 'cancelada', 'anulado', 'anulada', 'rechazado', 'rechazada'}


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


def norm(v):
    return re.sub(r'\s+', '', str(v or '').strip().upper())


def limpiar(v):
    return '' if v is None else str(v).strip()


def nname(v):
    s = unicodedata.normalize('NFKD', str(v or '')).encode('ascii', 'ignore').decode().lower()
    return re.sub(r'\s+', ' ', s).strip()


def periodos_excel(valor):
    m = re.match(r'^(\d{4})(\d{2})M?$', str(valor or '').strip().upper())
    if not m or not (1 <= int(m.group(2)) <= 12):
        return ''
    return f'{m.group(1)}-{m.group(2)}'


def leer_excel(ruta):
    import openpyxl
    wb = openpyxl.load_workbook(str(ruta), data_only=True, read_only=True)
    ws = wb['Expenses']
    rows = list(ws.iter_rows(min_row=5, values_only=True))
    cab = [str(x).strip() if x is not None else '' for x in rows[0]]
    casos = []
    for n, r in enumerate(rows[1:], start=6):
        if not any(v not in (None, '') for v in r):
            continue
        d = dict(zip(cab, r))
        d['_fila'] = n
        d['_mes'] = periodos_excel(d.get('Período de ejecución'))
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
    cur.close()
    return pid, filas, detalle


def calcular_cambios(casos, filas, detalle):
    bynorm = defaultdict(dict)
    for rid, kv, d in filas:
        for k in (norm(d.get('N° COTIZACION')), norm(kv)):
            if k:
                bynorm[k][rid] = (rid, kv, d)
    alias = {}
    for c in casos:
        k = norm(limpiar(c.get('Presupuesto o cotización')))
        if k in bynorm or not k:
            continue
        rk = limpiar(c.get('Presupuesto o cotización'))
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
    sin_periodo = 0
    for c in casos:
        if not c['_mes']:
            sin_periodo += 1
            continue
        fila = c['_fila']
        key = limpiar(c.get('Presupuesto o cotización'))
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
        if ec.lower() in FUERA:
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
        if rid in vistos:
            if vistos[rid]['mes'] != c['_mes']:
                choques.append({'fila': fila, 'key': key, 'origen_id': rid,
                                'antes': vistos[rid]['mes'], 'ahora': c['_mes']})
            continue
        vistos[rid] = {'mes': c['_mes'], 'fila': fila, 'key': key}
        anterior = info['data'].get('mes_cierre')
        if str(anterior or '').strip() == c['_mes']:
            saltos['ya_coincide'] += 1
            continue
        cambios.append({
            'fila': fila, 'key': key, 'via': via, 'origen_id': rid, 'neon_key': kv,
            'mes': c['_mes'], 'anterior': anterior,
            'tipo': 'llena' if not str(anterior or '').strip() else 'corrige',
        })
    return cambios, saltos, choques, sin_periodo


def resumen(cambios, saltos, choques, sin_periodo):
    print('Filas Excel sin período válido:', sin_periodo)
    print('Cambios propuestos:', len(cambios))
    print('  Llena vacíos:', sum(1 for x in cambios if x['tipo'] == 'llena'))
    print('  Corrige existentes:', sum(1 for x in cambios if x['tipo'] == 'corrige'))
    print('Omitidos:', dict(saltos))
    if choques:
        print('Conflictos (misma cotización con períodos distintos; no se aplican):', len(choques))
        for x in choques[:20]:
            print(' ', x)
    if cambios:
        print('\nMuestra de cambios:')
        for x in cambios[:25]:
            print('  fila %-4s %-24s %s -> %s (%s)' % (
                x['fila'], x['key'], x['anterior'] or '(vacío)', x['mes'], x['via']))
        if len(cambios) > 25:
            print('  ... y %d más' % (len(cambios) - 25))
        por_mes = Counter(x['mes'] for x in cambios)
        print('\nCambios por mes:', dict(sorted(por_mes.items())))


def aplicar(url, cambios, backup_dir):
    ahora = datetime.now(timezone.utc).replace(tzinfo=None)
    backup_dir.mkdir(parents=True, exist_ok=True)
    ruta_backup = backup_dir / ('mes_cierre_%s.json' % datetime.now().strftime('%Y%m%dT%H%M%S'))
    conn = psycopg2.connect(url, connect_timeout=20)
    try:
        conn.autocommit = False
        cur = conn.cursor(cursor_factory=RealDictCursor)
        orig_d = {}
        for it in cambios:
            rid = it['origen_id']
            if rid in orig_d:
                continue
            cur.execute("SELECT data_json, actualizado_por, actualizado_en FROM refacturable_detalle "
                        "WHERE origen_id = %s FOR UPDATE", (rid,))
            r = cur.fetchone()
            if not r:
                raise RuntimeError('No existe refacturable_detalle origen_id=%s' % rid)
            actual = r['data_json']
            d_actual = json.loads(actual or '{}')
            d_nuevo = dict(d_actual)
            orig_d[rid] = {
                'origen_id': rid,
                'data_json_original': actual,
                'actualizado_por_original': r['actualizado_por'],
                'actualizado_en_original': r['actualizado_en'].isoformat() if r['actualizado_en'] else None,
            }
        for it in cambios:
            rid = it['origen_id']
            d_nuevo = json.loads(orig_d[rid]['data_json_original'] or '{}')
            d_nuevo['mes_cierre'] = it['mes']
            orig_d[rid]['data_json_nuevo'] = json.dumps(d_nuevo, ensure_ascii=False)
        backup = {
            'generado': ahora.isoformat(),
            'host': host_seguro(url),
            'actualizado_por': ROLES_MSG,
            'cambios': cambios,
            'refacturable_detalle': list(orig_d.values()),
        }
        ruta_backup.write_text(json.dumps(backup, ensure_ascii=False, indent=1), encoding='utf-8')
        for x in orig_d.values():
            cur.execute(
                "UPDATE refacturable_detalle SET data_json = %s, actualizado_por = %s, actualizado_en = %s "
                "WHERE origen_id = %s",
                (x['data_json_nuevo'], ROLES_MSG, ahora, x['origen_id']))
        conn.commit()
        cur.close()
        return ruta_backup, len(orig_d)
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
        restaurados = 0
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
            restaurados += 1
        conn.commit()
        cur.close()
        print('Rollback aplicado: refacturable_detalle=%d' % restaurados)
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
    casos = leer_excel(EXCEL)
    conn = psycopg2.connect(url, connect_timeout=20)
    try:
        pid, filas, detalle = cargar_neon(conn, readonly=True)
        cambios, saltos, choques, sin_periodo = calcular_cambios(casos, filas, detalle)
        resumen(cambios, saltos, choques, sin_periodo)
        if not args.apply:
            print('\nDRY-RUN: no se escribió nada. Usa --apply para aplicar.')
            return
        if choques:
            raise SystemExit('Hay conflictos de período para una misma cotización; revísalos antes de aplicar.')
        if not cambios:
            print('Nada que actualizar en Neon.')
            return
        ruta, n = aplicar(url, cambios, Path(args.backup_dir))
        print('\nAPLICADO. Respaldos refacturable_detalle:', n)
        print('Respaldo:', ruta)
        print('Rollback: python scripts/sincronizar_mes_cierre_excel_neon.py --url "$DATABASE_URL" --rollback "%s"' % ruta)
    finally:
        try:
            conn.close()
        except Exception:
            pass


if __name__ == '__main__':
    main()
