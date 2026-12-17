# -*- coding: utf-8 -*-
"""Consolida los casos antiguos de Cotizaciones (antes del 01/11/2026) y
prepara la activación del modo regularización en Neon.

Qué hace:
  * Cierra como histórico (`_CIERRE_HISTORICO`, `ESTADO COTIZACION=Atendido`)
    los casos aprobados de Caja Chica / Tránsito anteriores a noviembre que
    siguen pendientes en Caja chica o Tránsito y no tienen solicitud vinculada.
  * Con --activar-regularizacion deja `modo_regularizacion=1` en Cotizaciones
    y Operaciones (para trabajo en paralelo del 01/11 al 15/12).
  * No toca casos de noviembre/diciembre ya migrados ni casos desde el 16/12.

Plan B:
  * Antes de escribir guarda un respaldo JSON con las filas originales, los
    ids de historial creados y la configuración anterior.
  * Sin --apply solo simula (dry-run).
  * --rollback <respaldo.json> revierte exactamente lo aplicado; si una fila
    cambió después, se detiene salvo --force.

Uso:
  python scripts/consolidar_regularizacion_neon.py --url "$DATABASE_URL"
  python scripts/consolidar_regularizacion_neon.py --url "$DATABASE_URL" --apply
  python scripts/consolidar_regularizacion_neon.py --url "$DATABASE_URL" --apply --activar-regularizacion
  python scripts/consolidar_regularizacion_neon.py --url "$DATABASE_URL" --rollback backups/neon_regularizacion/archivo.json
"""
import argparse
import hashlib
import json
import os
import re
import sys
from collections import Counter
from datetime import date, datetime, timedelta
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

import psycopg2
from psycopg2.extras import RealDictCursor

BASE_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BASE_DIR))

INICIO = date(2026, 11, 1)
CLAVE_REG = 'modo_regularizacion'
ROLES_MSG = 'Regularizacion'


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
    parts = urlsplit(u)
    q = [(k, v) for k, v in parse_qsl(parts.query) if k != 'channel_binding']
    if not any(k == 'sslmode' for k, _ in q):
        q.append(('sslmode', 'require'))
    return urlunsplit((parts.scheme, parts.netloc, parts.path, urlencode(q), ''))


def host_seguro(url):
    parts = urlsplit(url)
    host = parts.hostname or ''
    return host


def fecha_valor(v):
    if isinstance(v, datetime):
        return v.date()
    if isinstance(v, date):
        return v
    texto = str(v or '').strip()
    if not texto:
        return None
    for fmt, largo in (('%Y-%m-%d', 10), ('%d/%m/%Y', 10), ('%Y/%m/%d', 10)):
        try:
            return datetime.strptime(texto[:largo], fmt).date()
        except ValueError:
            pass
    return None


def fecha_cotizacion(d):
    return d.get('FECHA') or d.get('FECHA COTIZADO') or d.get('FECHA APROBACION')


def aprobada_cliente(d):
    estado = str(d.get('ESTADO COTIZACION') or '').strip().casefold()
    if estado in ('pdt. cotización', 'pdt. cotizacion', 'en aprobación', 'en aprobacion',
                  'cancelado', 'cancelada', 'anulado', 'anulada', 'rechazado', 'rechazada'):
        return False
    if d.get('MOTIVO CANCELACION') and estado in ('cancelado', 'anulado', 'anulada'):
        return False
    return bool(str(d.get('FECHA APROBACION') or '').strip()) or estado in (
        'aprobado', 'sustentar', 'atendido', 'validado')


def tipo_atencion(d):
    t = str(d.get('TIPO GASTO APROBACION') or '').strip().casefold()
    return {'caja chica': 'Caja Chica', 'proveedor': 'Proveedor',
            'transito': 'Tránsito', 'tránsito': 'Tránsito'}.get(t, '')


def objetivo_historico(d):
    """Devuelve la pestaña pendiente ('cajachica'/'transito') si debe cerrarse."""
    estado = str(d.get('ESTADO COTIZACION') or '').strip().casefold()
    if estado in ('atendido', 'validado', 'cancelado', 'anulado', 'anulada',
                  'pdt. cotización', 'pdt. cotizacion', 'en aprobación', 'en aprobacion', 'cotizado'):
        return None
    if d.get('_CIERRE_HISTORICO'):
        return None
    f = fecha_valor(fecha_cotizacion(d))
    if not f or f >= INICIO:
        return None
    if not aprobada_cliente(d):
        return None
    tipo = tipo_atencion(d)
    if tipo not in ('Caja Chica', 'Tránsito'):
        return None
    vinculo = d.get('_CAJA_CHICA_SOLICITUD')
    if isinstance(vinculo, dict) and vinculo.get('id'):
        return None
    pago = bool(str(d.get('FECHA PAGO') or '').strip())
    if tipo == 'Caja Chica':
        # El flujo legado con pago directo ya lo muestra en Atendido.
        return None if pago else 'cajachica'
    if not pago:
        return 'cajachica'
    if not d.get('_TRANSITO_A_PROVEEDOR'):
        return 'transito'
    return None


def leer(url):
    con = psycopg2.connect(url, connect_timeout=20)
    try:
        cur = con.cursor(cursor_factory=RealDictCursor)
        cur.execute("select id, nombre from proyectos order by id")
        proyectos = {str(r['nombre'] or '').strip(): r['id'] for r in cur.fetchall()}
        filas = []
        if 'Cotizaciones' in proyectos:
            cur.execute("select id, key_value, data_json from nucleus_data where proyecto_id=%s order by id",
                        (proyectos['Cotizaciones'],))
            for r in cur.fetchall():
                try:
                    d = json.loads(r['data_json'] or '{}')
                except (TypeError, ValueError):
                    continue
                if isinstance(d, dict):
                    tab = objetivo_historico(d)
                    if tab:
                        filas.append({'id': r['id'], 'key_value': r['key_value'],
                                      'data_json': r['data_json'], 'tab': tab,
                                      'tipo': tipo_atencion(d),
                                      'fecha': str(fecha_cotizacion(d) or '')[:10]})
        cur.execute("select proyecto_id, clave, valor from app_config where clave=%s", (CLAVE_REG,))
        configs = {r['proyecto_id']: r['valor'] for r in cur.fetchall()}
        return proyectos, filas, configs
    finally:
        con.close()


def plan_regularizacion(proyectos, configs):
    cambios = []
    for nombre in ('Cotizaciones', 'Operaciones'):
        pid = proyectos.get(nombre)
        if not pid:
            continue
        actual = configs.get(pid)
        if str(actual or '').strip() != '1':
            cambios.append({'proyecto': nombre, 'proyecto_id': pid, 'valor_anterior': actual})
    return cambios


def dry_run(url, activar):
    proyectos, filas, configs = leer(url)
    resumen = {
        'modo': 'simulacion',
        'host': host_seguro(url),
        'cerrar_historico': len(filas),
        'por_tipo': dict(Counter(f['tipo'] for f in filas)),
        'por_pestana': dict(Counter(f['tab'] for f in filas)),
        'por_mes': dict(sorted(Counter(f['fecha'][:7] for f in filas).items())),
        'regularizacion_actual': {n: configs.get(proyectos.get(n)) for n in ('Cotizaciones', 'Operaciones')},
    }
    if activar:
        resumen['activar_regularizacion'] = plan_regularizacion(proyectos, configs)
    return resumen, proyectos, filas, configs


def aplicar(url, activar, backup_dir, usuario):
    backup_dir = Path(backup_dir)
    backup_dir.mkdir(parents=True, exist_ok=True)
    ahora = datetime.utcnow() - timedelta(hours=5)
    fecha_txt = ahora.strftime('%Y-%m-%d %H:%M:%S')
    stamp = datetime.utcnow().strftime('%Y%m%dT%H%M%SZ')
    url = normalizar_url(url)
    con = psycopg2.connect(url, connect_timeout=20)
    con.autocommit = False
    try:
        cur = con.cursor(cursor_factory=RealDictCursor)
        cur.execute("SET LOCAL lock_timeout='10s'")
        cur.execute("SET LOCAL statement_timeout='120s'")
        cur.execute("select id, nombre from proyectos order by id")
        proyectos = {str(r['nombre'] or '').strip(): r['id'] for r in cur.fetchall()}
        if 'Cotizaciones' not in proyectos:
            raise RuntimeError('No existe el módulo Cotizaciones.')
        cot_id = proyectos['Cotizaciones']
        cur.execute("LOCK TABLE nucleus_data IN SHARE ROW EXCLUSIVE MODE")
        cur.execute("select id, key_value, data_json from nucleus_data where proyecto_id=%s order by id for update",
                    (cot_id,))
        filas = []
        cambios = []
        for r in cur.fetchall():
            try:
                d = json.loads(r['data_json'] or '{}')
            except (TypeError, ValueError):
                continue
            if not isinstance(d, dict):
                continue
            tab = objetivo_historico(d)
            if not tab:
                continue
            anterior = r['data_json']
            nuevo = dict(d)
            nuevo['_CIERRE_HISTORICO'] = {
                'fecha': fecha_txt, 'usuario': usuario,
                'motivo': 'Cierre histórico: caso anterior al 01/11/2026 sin movimiento',
                'estado_anterior': str(d.get('ESTADO COTIZACION') or ''),
                'pestana_anterior': tab,
            }
            nuevo['ESTADO COTIZACION'] = 'Atendido'
            if not str(nuevo.get('FECHA ATENCION') or '').strip():
                nuevo['FECHA ATENCION'] = fecha_txt
            if not str(nuevo.get('ATENDIDO POR') or '').strip():
                nuevo['ATENDIDO POR'] = usuario
            movimientos = nuevo.get('_MOVIMIENTOS_PAGO')
            if not isinstance(movimientos, list):
                movimientos = []
            movimientos.append({'accion': 'cierre historico', 'por': usuario, 'fecha': fecha_txt,
                                'detalle': 'Caso anterior al 01/11/2026 sin movimiento'})
            nuevo['_MOVIMIENTOS_PAGO'] = movimientos
            data_nuevo = json.dumps(nuevo, ensure_ascii=False)
            filas.append({'id': r['id'], 'key_value': r['key_value'], 'pestana_anterior': tab,
                          'tipo': tipo_atencion(d), 'data_json_anterior': anterior,
                          'data_json_nuevo': data_nuevo})
        config_backup = []
        if activar:
            cur.execute("LOCK TABLE app_config IN SHARE ROW EXCLUSIVE MODE")
            for nombre in ('Cotizaciones', 'Operaciones'):
                pid = proyectos.get(nombre)
                if not pid:
                    continue
                cur.execute("select id, valor from app_config where proyecto_id=%s and clave=%s for update",
                            (pid, CLAVE_REG))
                row = cur.fetchone()
                if row:
                    if str(row['valor'] or '').strip() == '1':
                        continue
                    config_backup.append({'nombre': nombre, 'proyecto_id': pid, 'id': row['id'],
                                          'existia': True, 'valor_anterior': row['valor']})
                    cur.execute("update app_config set valor='1' where id=%s", (row['id'],))
                else:
                    cur.execute("insert into app_config (proyecto_id, clave, valor) values (%s, %s, '1') returning id",
                                (pid, CLAVE_REG))
                    nuevo_id = cur.fetchone()['id']
                    config_backup.append({'nombre': nombre, 'proyecto_id': pid, 'id': nuevo_id,
                                          'existia': False, 'valor_anterior': None})
        backup = {
            'version': 1, 'creado': datetime.utcnow().isoformat() + 'Z', 'usuario': usuario,
            'host': host_seguro(url), 'fecha_aplicacion': fecha_txt,
            'app_config': config_backup, 'filas': filas,
        }
        backup_path = backup_dir / ('regularizacion_neon_' + stamp + '.json')
        for f in filas:
            cur.execute("update nucleus_data set data_json=%s where id=%s", (f['data_json_nuevo'], f['id']))
            cur.execute("insert into nucleus_history (proyecto_id, key_value, data_json) values (%s, %s, %s) returning id",
                        (cot_id, f['key_value'], f['data_json_anterior']))
            f['historial_id'] = cur.fetchone()['id']
        backup_path.write_text(json.dumps(backup, ensure_ascii=False), encoding='utf-8')
        sha = hashlib.sha256(backup_path.read_bytes()).hexdigest()
        con.commit()
        resumen = {
            'modo': 'aplicado', 'host': host_seguro(url), 'fecha': fecha_txt,
            'cerrar_historico': len(filas),
            'por_tipo': dict(Counter(f['tipo'] for f in filas)),
            'por_pestana': dict(Counter(f['pestana_anterior'] for f in filas)),
            'app_config_cambios': len(config_backup),
            'backup': str(backup_path), 'backup_sha256': sha,
        }
        return resumen
    except Exception:
        con.rollback()
        raise
    finally:
        con.close()


def rollback(url, backup_path, force=False):
    backup = json.loads(Path(backup_path).read_text(encoding='utf-8'))
    url = normalizar_url(url)
    con = psycopg2.connect(url, connect_timeout=20)
    con.autocommit = False
    try:
        cur = con.cursor(cursor_factory=RealDictCursor)
        cur.execute("SET LOCAL lock_timeout='10s'")
        cur.execute("LOCK TABLE nucleus_data IN SHARE ROW EXCLUSIVE MODE")
        conflictos = []
        for f in backup.get('filas', []):
            cur.execute("select data_json from nucleus_data where id=%s for update", (f['id'],))
            row = cur.fetchone()
            if not row:
                conflictos.append(f['id'])
                continue
            if row['data_json'] != f.get('data_json_nuevo') and not force:
                conflictos.append(f['id'])
        if conflictos and not force:
            raise RuntimeError('Rollback detenido: %d fila(s) cambiaron después de la aplicación.' % len(conflictos))
        cur.execute("select id from proyectos where nombre='Cotizaciones'")
        pid = cur.fetchone()['id']
        for f in backup.get('filas', []):
            cur.execute("update nucleus_data set data_json=%s where id=%s", (f['data_json_anterior'], f['id']))
            hid = f.get('historial_id')
            if hid:
                cur.execute("delete from nucleus_history where id=%s", (hid,))
        for c in backup.get('app_config', []):
            if c.get('existia'):
                cur.execute("update app_config set valor=%s where id=%s", (c.get('valor_anterior'), c['id']))
            else:
                cur.execute("delete from app_config where id=%s", (c['id'],))
        con.commit()
        return {'modo': 'rollback', 'host': host_seguro(url),
                'filas_restauradas': len(backup.get('filas', [])),
                'config_restaurada': len(backup.get('app_config', [])),
                'backup': str(backup_path)}
    except Exception:
        con.rollback()
        raise
    finally:
        con.close()


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--url', default=os.environ.get('DATABASE_URL', ''))
    ap.add_argument('--backup-dir', default=str(BASE_DIR / 'backups' / 'neon_regularizacion'))
    ap.add_argument('--usuario', default=ROLES_MSG)
    ap.add_argument('--apply', action='store_true')
    ap.add_argument('--activar-regularizacion', action='store_true')
    ap.add_argument('--rollback', default='')
    ap.add_argument('--force', action='store_true')
    args = ap.parse_args()
    if args.rollback:
        res = rollback(normalizar_url(args.url), args.rollback, force=args.force)
    elif args.apply:
        res = aplicar(normalizar_url(args.url), args.activar_regularizacion, args.backup_dir, args.usuario)
    else:
        res = dry_run(normalizar_url(args.url), args.activar_regularizacion)[0]
    print(json.dumps(res, ensure_ascii=True, indent=2))


if __name__ == '__main__':
    main()
