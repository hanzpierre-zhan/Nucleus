# -*- coding: utf-8 -*-
"""Regulariza en Neon los casos del Excel de Refacturables para Liquidaciones.

Reglas (según el Excel visible `Expenses`):
  * Completa monto (`SUB TOTAL + FEE`) con "Total + FEE (5%)" para todas las
    filas que existen en Neon. Crea en Neon las filas que faltan (mismas claves,
    excepto una clave duplicada en Excel a la que se le agrega sufijo -2).
  * `mes_cierre` = "Período de ejecución" (202610M -> 2026-10).
  * `TIPO DE GASTO` = Refacturable para todas las cotizaciones del Excel.
  * "Reporte fotográfico" > 0  -> Operaciones `OP_ESTADO = culminado`
    (salvo casos ya Documentado, Extorno, cancelados o anulados).
  * "Comprobante" > 0 -> Liquidaciones `estado_liquidacion = Con PO` (salvo que
    ya esté Aprobado/Con PO).
  * "Correo de validación de PPTO" > 0 -> el cliente ya validó: aprueba casos
    En Aprobación y, si estaban en Pdt. de Presupuesto, los pasa a Pdt. Programar.
  * CL-2026-12-001130 -> aprobado y `OP_ESTADO = culminado` en Operaciones.
  * Lo que no está en Excel (OC, factura, adjuntos) no se inventa.

Plan B:
  * Sin --apply solo simula.
  * Con --apply guarda respaldo JSON y aplica todo en una transacción con FOR UPDATE.
  * Cada `nucleus_data` modificado guarda su copia anterior en `nucleus_history`.
  * --rollback <respaldo.json> restaura datos, detalle y elimina lo creado.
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
ROLES_MSG = 'Regularizacion Excel Liquidaciones'
FUERA = {'cancelado', 'cancelada', 'anulado', 'anulada', 'rechazado', 'rechazada'}
APROBADAS = {'aprobado', 'aprobada', 'atendido', 'validado'}
CULMINADO_DESDE = {'', 'pdt_presupuesto', 'pdt_programar', 'en_ejecucion'}
EXTRA_OPERACION = {'CL-2026-12-001130': 'culminado'}
SENT = {'NO TIENE', 'PENDIENTE', 'NO APLICA', 'SIN WO', 'SIN TICKET', '-', 'NA', 'N/A', '--',
        'NONE', 'NULL'}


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


def num(v):
    if v is None:
        return None
    if isinstance(v, (int, float)):
        return float(v)
    s = str(v).replace('S/', '').replace(' ', '').replace(',', '').strip()
    if not s:
        return None
    try:
        return float(s)
    except ValueError:
        return None


def fecha_texto(v, con_hora=True):
    if isinstance(v, datetime):
        return v.strftime('%Y-%m-%d %H:%M:%S') if con_hora else v.strftime('%Y-%m-%d')
    s = str(v or '').strip().replace('T', ' ')
    if len(s) >= 19:
        return s[:19]
    if len(s) >= 16:
        return s[:16] + ':00' if con_hora else s[:10]
    if len(s) >= 10:
        return (s[:10] + ' 00:00:00') if con_hora else s[:10]
    return ''


def solo_fecha(v):
    s = fecha_texto(v, con_hora=False)
    try:
        datetime.strptime(s[:10], '%Y-%m-%d')
        return s[:10]
    except ValueError:
        return ''


def periodos_excel(valor):
    m = re.match(r'^(\d{4})(\d{2})M?$', str(valor or '').strip().upper())
    if not m or not (1 <= int(m.group(2)) <= 12):
        return ''
    return '%s-%s' % (m.group(1), m.group(2))


def estado_liq_excel(valor):
    s = str(valor or '').strip()
    low = s.casefold()
    if low in ('borrador', 'en borrador'):
        return 'En borrador'
    if low in ('en revisión', 'en revision', 'en revisión'):
        return 'En revisión'
    if low in ('pendiente',):
        return 'Pendiente'
    if low in ('aprobado',):
        return 'Aprobado'
    if low in ('con po', 'con po'):
        return 'Con PO'
    return s


def leer_excel(ruta):
    import openpyxl
    wb = openpyxl.load_workbook(str(ruta), data_only=True, read_only=True)
    ws = wb['Expenses']
    rows = list(ws.iter_rows(min_row=5, values_only=True))
    cab = [str(x).strip() if x is not None else '' for x in rows[0]]
    casos = []
    # Hoja3 (export anterior de Nucleus) ayuda con fechas de aprobación/estado.
    h3 = {}
    if 'Hoja3' in wb.sheetnames:
        w3 = wb['Hoja3']
        r3 = list(w3.iter_rows(min_row=1, max_row=2, values_only=True))
        if len(r3) >= 2:
            c3 = [str(x).strip() if x is not None else '' for x in r3[1]]
            for row in w3.iter_rows(min_row=3, values_only=True):
                if not any(v not in (None, '') for v in row):
                    continue
                d3 = dict(zip(c3, row))
                k = str(d3.get('N.º cotización') or '').strip().upper()
                if k and k not in h3:
                    h3[k] = d3
    for n, r in enumerate(rows[1:], start=6):
        if not any(v not in (None, '') for v in r):
            continue
        d = dict(zip(cab, r))
        d['_fila'] = n
        d['_mes'] = periodos_excel(d.get('Período de ejecución'))
        d['_total'] = num(d.get('Total + FEE (5%)'))
        k = str(clean(d.get('Presupuesto o cotización')) or '').strip().upper()
        d['_h3'] = h3.get(k, {})
        casos.append(d)
    wb.close()
    return casos


def cargar_neon(conn, readonly=True):
    conn.set_session(readonly=readonly, autocommit=readonly)
    cur = conn.cursor(cursor_factory=RealDictCursor)
    cur.execute("SELECT id, nombre FROM proyectos")
    proyectos = {r['nombre']: r['id'] for r in cur.fetchall()}
    pid = proyectos.get('Cotizaciones')
    if not pid:
        raise SystemExit('No existe el proyecto Cotizaciones.')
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
    return pid, proyectos, filas, detalle


def match_excel(casos, filas):
    bynorm = defaultdict(dict)
    for rid, kv, d in filas:
        for k in (norm(d.get('N° COTIZACION')), norm(kv)):
            if k:
                bynorm[k][rid] = (rid, kv, d)
    alias = {}
    for c in casos:
        k = norm(clean(c.get('Presupuesto o cotización')))
        if k in bynorm or not k:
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
    resultado = {}
    usados = defaultdict(list)
    por_clave = defaultdict(list)
    for c in casos:
        k = norm(clean(c.get('Presupuesto o cotización')))
        if k:
            por_clave[k].append(c)
    duplicadas = {k for k, lista in por_clave.items() if len(lista) > 1}
    for c in casos:
        k = norm(clean(c.get('Presupuesto o cotización')))
        if k in duplicadas:
            continue  # se resuelven abajo, en orden de fila, contra claves ...-2, ...-3
        hits = list((bynorm.get(k) or {}).values())
        if len(hits) == 1:
            resultado[c['_fila']] = ('existente', *hits[0], 'exacta')
        elif not hits and c['_fila'] in alias:
            resultado[c['_fila']] = ('existente', *alias[c['_fila']], 'alias')
        else:
            resultado[c['_fila']] = ('nuevo', None, None, None, 'nuevo')
    for k, lista in por_clave.items():
        if k not in duplicadas:
            continue
        candidatos = {}
        pat = re.compile(r'^' + re.escape(k) + r'(?:-(\d+))?$')
        for rid, kv, d in filas:
            for cand in (norm(kv), norm(d.get('N° COTIZACION'))):
                m = pat.match(cand or '')
                if m:
                    orden = int(m.group(1) or 1)
                    candidatos.setdefault(rid, (orden, rid, kv, d))
        ordenados = sorted(candidatos.values(), key=lambda x: (x[0], x[1]))
        for c, rec in zip(sorted(lista, key=lambda x: x['_fila']), ordenados):
            _orden, rid, kv, d = rec
            resultado[c['_fila']] = ('existente', rid, kv, d, 'exacta_duplicada')
        for c in lista:
            if c['_fila'] not in resultado:
                resultado[c['_fila']] = ('nuevo', None, None, None, 'nuevo')
    for c in casos:
        reg = resultado[c['_fila']]
        if reg[0] == 'existente':
            usados[reg[1]].append(c['_fila'])
    return resultado, {k: v for k, v in usados.items() if len(v) > 1}, alias, bynorm


def nuevo_item(c):
    total = c['_total'] or 0.0
    subtotal = round(total / 1.05, 2) if total else 0.0
    return [{
        'tipo': 'REEMBOLSABLE',
        'texto': clean(c.get('Descripción')) or ('Regularizacion ' + clean(c.get('Presupuesto o cotización'))),
        'und': 'UND',
        'cantidad': '1',
        'valor_unitario': ('%.2f' % subtotal),
        'valor_total': ('%.2f' % total),
        'comentarios': 'Regularizado desde Excel',
    }]


def construir_plan(casos, matches, filas, detalle, pid, ahora):
    por_rid = {rid: d for rid, _kv, d in filas}
    kv_por_rid = {rid: kv for rid, kv, _d in filas}
    claves_existentes = {str(kv or '').strip().upper() for _rid, kv, _d in filas}
    acciones = Counter()
    updates_data = {}   # rid -> {changes, original, key, motivo}
    updates_det = {}    # rid -> {changes, es_nuevo, original, actualizado_por, actualizado_en}
    creates = []
    omitidos = Counter()
    por_excel = {}

    def set_data(rid, campo, valor, motivo):
        d = por_rid.get(rid)
        if d is None:
            return
        actual = d.get(campo)
        if str(actual if actual is not None else '').strip() == str(valor if valor is not None else '').strip():
            return
        # Si ambos son numéricos y equivalentes, no cambiar.
        if isinstance(valor, str) and isinstance(actual, str) and valor.strip() == actual.strip():
            return
        reg = updates_data.setdefault(rid, {'changes': {}, 'motivo': []})
        reg['changes'][campo] = valor
        if motivo not in reg['motivo']:
            reg['motivo'].append(motivo)

    def set_det(rid, campo, valor, motivo):
        info = detalle.get(rid)
        dbase = info['data'] if info else {}
        actual = dbase.get(campo)
        if str(actual if actual is not None else '').strip() == str(valor if valor is not None else '').strip():
            return
        reg = updates_det.setdefault(rid, {
            'changes': {}, 'es_nuevo': info is None,
            'original': info['data'] if info else {},
            'actualizado_por': info['actualizado_por'] if info else None,
            'actualizado_en': info['actualizado_en'] if info else None,
            'motivo': [],
        })
        reg['changes'][campo] = valor
        if motivo not in reg['motivo']:
            reg['motivo'].append(motivo)

    for c in casos:
        tipo, rid, kv, d, via = matches[c['_fila']]
        key_excel = clean(c.get('Presupuesto o cotización'))
        por_excel[c['_fila']] = {'key': key_excel, 'via': via, 'rid': rid,
                                 'proyecto': clean(c.get('Proyecto')),
                                 'familia': 'ENTEL' if 'ENTEL' in str(c.get('Proyecto') or '').upper()
                                 else ('INTEGRATEL' if 'INTEGRATEL' in str(c.get('Proyecto') or '').upper()
                                       else ('CLARO' if 'CLARO' in str(c.get('Proyecto') or '').upper() else '')),
                                 'periodo': c['_mes'], 'total': c['_total'] or 0.0}
        if tipo == 'nuevo':
            omitidos['creado'] += 1
            key = key_excel or ('SIN-KEY-%s' % c['_fila'])
            base_key = key
            n = 2
            while key.strip().upper() in claves_existentes:
                key = '%s-%d' % (base_key, n)
                n += 1
            claves_existentes.add(key.strip().upper())
            fecha = fecha_texto(c.get('Fecha de ejecución'))
            fecha_dia = solo_fecha(c.get('Fecha de ejecución'))
            h3 = c.get('_h3') or {}
            fecha_aprob = fecha_texto(h3.get('Fecha aprobación')) or fecha
            rep = num(c.get('Reporte fotográfico')) or 0
            comp = num(c.get('Comprobante')) or 0
            cppe = num(c.get('Correo de validación de PPTO')) or 0
            estado_liq = 'Con PO' if comp > 0 else estado_liq_excel(c.get('Estado de liquidación'))
            region = clean(c.get('Región'))
            tipo_cot = clean(c.get('Tipo de cotización'))
            subtipo = clean(c.get('Subtipo de cotización'))
            data = {
                'N° COTIZACION': key,
                'FECHA': fecha,
                'CLIENTE': por_excel[c['_fila']]['familia'] or clean(c.get('Proyecto')),
                'Nombre del proyecto': clean(c.get('Proyecto')),
                'PROYECTO': clean(c.get('Proyecto')),
                'NOMBRE CLIENTE': clean(c.get('Nombre del cliente')),
                'CODIGO SITE': clean(c.get('Código site')),
                'NOMBRE SITE': clean(c.get('Nombre site')),
                'DEPARTAMENTO': region,
                'REGION': region,
                'MOTIVO': clean(c.get('Descripción')),
                'OBJETIVO': clean(c.get('Descripción')),
                'NUMERO WO': clean(c.get('N.º de WO')),
                'TIPO DE GASTO': 'Refacturable',
                'TIPO DE COTIZACION': tipo_cot,
                'TIPO DE CONCEPTO': tipo_cot,
                'SUBTIPO DE CONCEPTO': subtipo,
                'SUB TOTAL + FEE': '%.2f' % (c['_total'] or 0.0),
                'ITEMS_JSON': json.dumps(nuevo_item(c), ensure_ascii=False),
                'GENERADA': '1',
                'ESTADO COTIZACION': 'Aprobado' if cppe > 0 and estado_liq_excel(c.get('Estado de liquidación')).casefold() not in FUERA else 'Aprobado',
                'FECHA APROBACION': fecha_aprob,
                'DOCUMENTADOR RESPONSABLE': clean(c.get('Documentador Responsable')),
                'OP_ESTADO': 'culminado' if rep > 0 else ('pdt_programar' if cppe > 0 else 'pdt_presupuesto'),
                'OP_SUBESTADO': '',
                'OP_ESTATUS': 'Pendiente de evidencia' if rep > 0 else '',
                'OP_ACTUALIZADO': ahora.strftime('%Y-%m-%d %H:%M:%S'),
                'OP_USUARIO': ROLES_MSG,
            }
            if fecha_dia:
                data.update({
                    'OP_FECHA_PROGRAMADA': fecha_dia,
                    'OP_FECHA_FIN': fecha_dia,
                    'INICIO EJECUCION': fecha_dia + ' 00:00:00',
                    'FIN EJECUCION': fecha_dia + ' 00:00:00',
                    'FECHA INICIO OBRA': fecha_dia,
                    'FECHA FIN OBRA': fecha_dia,
                    'OP_CULMINADO_EN': fecha or ahora.strftime('%Y-%m-%d %H:%M:%S'),
                    'OP_CULMINADO_POR': ROLES_MSG,
                })
            det = {
                'estado_liquidacion': estado_liq or 'Pendiente',
                'numero_expense': clean(c.get('N.º Expense')),
                'codigo_ajb_ejb': clean(c.get('Código AJB/EJB')),
                'observacion': clean(c.get('Observaciones')),
                'mes_cierre': c['_mes'],
            }
            creates.append({'fila': c['_fila'], 'key_value': key, 'key_excel': key_excel,
                            'data': data, 'det': det, 'motivo': ['crear faltante']})
            acciones['crear'] += 1
            continue

        # Existente
        estado_cot = str(d.get('ESTADO COTIZACION') or '').strip()
        estado_low = estado_cot.casefold()
        cancelado = estado_low in FUERA
        rep = num(c.get('Reporte fotográfico')) or 0
        comp = num(c.get('Comprobante')) or 0
        cppe = num(c.get('Correo de validación de PPTO')) or 0
        cot = num(c.get('Cotización')) or 0
        if str(d.get('TIPO DE GASTO') or d.get('TIPO GASTO') or '').strip() != 'Refacturable':
            set_data(rid, 'TIPO DE GASTO', 'Refacturable', 'refacturable')
            acciones['refacturable'] += 1
        total = c['_total']
        if total is not None:
            actual = num(d.get('SUB TOTAL + FEE'))
            if actual is None or abs(actual - total) > 0.009:
                set_data(rid, 'SUB TOTAL + FEE', '%.2f' % total, 'monto')
                acciones['monto'] += 1
        if c['_mes']:
            set_det(rid, 'mes_cierre', c['_mes'], 'mes_cierre')
        if cppe > 0 and not cancelado:
            if estado_low not in APROBADAS:
                set_data(rid, 'ESTADO COTIZACION', 'Aprobado', 'aprobacion')
                if not str(d.get('FECHA APROBACION') or '').strip():
                    set_data(rid, 'FECHA APROBACION',
                             fecha_texto(c.get('Fecha de ejecución')) or ahora.strftime('%Y-%m-%d %H:%M:%S'),
                             'aprobacion')
                acciones['aprobar'] += 1
                estado_cot = 'Aprobado'

        # Estado operativo / reglas de imagen
        if not cancelado:
            op = str(d.get('OP_ESTADO') or '').strip()
            if op not in ('extorno', 'documentado'):
                if rep > 0:
                    if op != 'culminado':
                        set_data(rid, 'OP_ESTADO', 'culminado', 'reporte_culminado')
                        acciones['culminar'] += 1
                    set_data(rid, 'OP_SUBESTADO', '', 'reporte_culminado')
                    if not str(d.get('OP_ESTATUS') or '').strip() or \
                            str(d.get('OP_ESTATUS') or '').strip().lower() in ('programado sin ejecución', 'reprogramado sin ejecución'):
                        set_data(rid, 'OP_ESTATUS', 'Pendiente de evidencia', 'reporte_culminado')
                    fecha_dia = solo_fecha(c.get('Fecha de ejecución'))
                    if fecha_dia and not str(d.get('OP_FECHA_FIN') or '').strip():
                        set_data(rid, 'OP_FECHA_FIN', fecha_dia, 'reporte_culminado')
                    if not str(d.get('OP_CULMINADO_EN') or '').strip():
                        set_data(rid, 'OP_CULMINADO_EN', ahora.strftime('%Y-%m-%d %H:%M:%S'), 'reporte_culminado')
                elif cppe > 0:
                    if not op:
                        efectivo = 'pdt_programar' if str(d.get('FECHA PAGO') or '').strip() else 'pdt_presupuesto'
                    else:
                        efectivo = op
                    if efectivo == 'pdt_presupuesto':
                        set_data(rid, 'OP_ESTADO', 'pdt_programar', 'validacion_cliente')
                        acciones['pdt_programar'] += 1
            if comp > 0:
                info = detalle.get(rid) or {}
                est_liq = str(info.get('data', {}).get('estado_liquidacion') or '').strip()
                if est_liq not in ('Con PO', 'Aprobado'):
                    set_det(rid, 'estado_liquidacion', 'Con PO', 'comprobante_oc')
                    acciones['con_po'] += 1

        # Casos especiales indicados por el usuario
        if str(key_excel or '').strip().upper() in EXTRA_OPERACION:
            if estado_low not in APROBADAS:
                set_data(rid, 'ESTADO COTIZACION', 'Aprobado', 'pedido_usuario')
                if not str(d.get('FECHA APROBACION') or '').strip():
                    set_data(rid, 'FECHA APROBACION', ahora.strftime('%Y-%m-%d %H:%M:%S'), 'pedido_usuario')
            op = str(d.get('OP_ESTADO') or '').strip()
            if op != EXTRA_OPERACION[str(key_excel or '').strip().upper()]:
                set_data(rid, 'OP_ESTADO', EXTRA_OPERACION[str(key_excel or '').strip().upper()], 'pedido_usuario')
                acciones['culminar_usuario'] += 1
            set_data(rid, 'OP_SUBESTADO', '', 'pedido_usuario')
            if not str(d.get('OP_CULMINADO_EN') or '').strip():
                set_data(rid, 'OP_CULMINADO_EN', ahora.strftime('%Y-%m-%d %H:%M:%S'), 'pedido_usuario')

    # Caso especial que puede no estar en el Excel
    for key, destino in EXTRA_OPERACION.items():
        hit = None
        for rid, kv, d in filas:
            if norm(kv) == norm(key) or norm(d.get('N° COTIZACION')) == norm(key):
                hit = (rid, kv, d)
                break
        if not hit:
            continue
        rid, kv, d = hit
        estado_low = str(d.get('ESTADO COTIZACION') or '').strip().casefold()
        if estado_low not in APROBADAS and estado_low not in FUERA:
            set_data(rid, 'ESTADO COTIZACION', 'Aprobado', 'pedido_usuario')
            if not str(d.get('FECHA APROBACION') or '').strip():
                set_data(rid, 'FECHA APROBACION', ahora.strftime('%Y-%m-%d %H:%M:%S'), 'pedido_usuario')
        if str(d.get('OP_ESTADO') or '').strip() != destino:
            set_data(rid, 'OP_ESTADO', destino, 'pedido_usuario')
            acciones['culminar_usuario'] += 1
        set_data(rid, 'OP_SUBESTADO', '', 'pedido_usuario')
        set_data(rid, 'OP_ESTATUS', 'Pendiente de evidencia', 'pedido_usuario')
        if not str(d.get('OP_CULMINADO_EN') or '').strip():
            set_data(rid, 'OP_CULMINADO_EN', ahora.strftime('%Y-%m-%d %H:%M:%S'), 'pedido_usuario')
        if str(d.get('TIPO DE GASTO') or '').strip() != 'Refacturable':
            set_data(rid, 'TIPO DE GASTO', 'Refacturable', 'pedido_usuario')

    # Detalle: lo que nunca tuvo seguimiento se crea para que entre a Liquidaciones.
    for c in casos:
        tipo, rid, kv, d, via = matches[c['_fila']]
        if tipo == 'existente' and rid not in detalle and rid not in updates_det:
            set_det(rid, 'estado_liquidacion', estado_liq_excel(c.get('Estado de liquidación')) or 'Pendiente',
                    'crear_detalle')
            if c['_mes']:
                set_det(rid, 'mes_cierre', c['_mes'], 'crear_detalle')

    return updates_data, updates_det, creates, acciones, omitidos, por_excel


def resumen_plan(casos, por_excel, updates_data, updates_det, creates, acciones, omitidos, filas, detalle):
    print('Filas Excel:', len(casos))
    print('Existentes:', sum(1 for v in por_excel.values() if v['via'] != 'nuevo'),
          '| Nuevas a crear:', len(creates))
    print('nucleus_data a modificar:', len(updates_data), '| refacturable_detalle a modificar/crear:', len(updates_det))
    print('Acciones:', dict(acciones))
    print('Omitidos/creados:', dict(omitidos))
    campos = Counter()
    for reg in updates_data.values():
        for c in reg['changes']:
            campos[('data', c)] += 1
    for reg in updates_det.values():
        for c in reg['changes']:
            campos[('det', c)] += 1
    for (scope, campo), n in sorted(campos.items()):
        print('  %-4s %-28s %d' % (scope, campo, n))
    if creates:
        print('Nuevas claves:', [x['key_value'] for x in creates])

    # Totales por proyecto y período: Excel vs Neon con los cambios propuestos.
    ex_tot = defaultdict(lambda: [0, 0.0])
    for c in casos:
        pe = por_excel[c['_fila']]
        k = (pe['proyecto'], pe['periodo'])
        ex_tot[k][0] += 1
        ex_tot[k][1] += c['_total'] or 0.0
    print('\nTotales Excel por proyecto y período:')
    for (proy, per), (n, m) in sorted(ex_tot.items()):
        print('  %-16s %-8s %3d  S/ %12.2f' % (proy, per, n, m))


def aplicar(url, pid, casos, por_excel, matches, filas, detalle, updates_data, updates_det,
           creates, backup_dir):
    ahora = datetime.now(timezone.utc).replace(tzinfo=None)
    backup_dir.mkdir(parents=True, exist_ok=True)
    ruta = backup_dir / ('regularizacion_liquidaciones_%s.json' % datetime.now().strftime('%Y%m%dT%H%M%S'))
    conn = psycopg2.connect(url, connect_timeout=20)
    try:
        conn.autocommit = False
        cur = conn.cursor(cursor_factory=RealDictCursor)
        cur.execute("SET LOCAL lock_timeout='15s'")
        cur.execute("SET LOCAL statement_timeout='180s'")

        backup_data = []
        backup_det = []
        backup_creates = []
        historial_ids = []

        # Bloquear y verificar los existentes
        for rid, reg in updates_data.items():
            cur.execute("SELECT data_json FROM nucleus_data WHERE id=%s AND proyecto_id=%s FOR UPDATE", (rid, pid))
            r = cur.fetchone()
            if not r:
                raise RuntimeError('No existe nucleus_data id=%s' % rid)
            original = r['data_json']
            d_orig = json.loads(original or '{}')
            esperado = next(d for rid2, _kv, d in filas if rid2 == rid)
            if d_orig != esperado:
                raise RuntimeError('Cambió nucleus_data id=%s; vuelve a ejecutar el dry-run.' % rid)
            d_nuevo = dict(d_orig)
            d_nuevo.update(reg['changes'])
            backup_data.append({
                'id': rid, 'key_value': next(kv for rid2, kv, _d in filas if rid2 == rid),
                'changes': reg['changes'], 'motivo': reg['motivo'],
                'data_json_original': original,
                'data_json_nuevo': json.dumps(d_nuevo, ensure_ascii=False),
            })
        for rid in updates_det:
            reg = updates_det[rid]
            cur.execute("SELECT data_json, actualizado_por, actualizado_en FROM refacturable_detalle "
                        "WHERE origen_id=%s FOR UPDATE", (rid,))
            r = cur.fetchone()
            if reg['es_nuevo']:
                if r:
                    raise RuntimeError('Ya existe refacturable_detalle para %s; vuelve a ejecutar el dry-run.' % rid)
                d_orig = {}
                original = None
                act_por = None
                act_en = None
            else:
                if not r:
                    raise RuntimeError('Desapareció refacturable_detalle de %s' % rid)
                original = r['data_json']
                d_orig = json.loads(original or '{}')
                if d_orig != reg['original']:
                    raise RuntimeError('Cambió refacturable_detalle de %s; vuelve a ejecutar el dry-run.' % rid)
                act_por = r['actualizado_por']
                act_en = r['actualizado_en']
            d_nuevo = dict(d_orig)
            d_nuevo.update(reg['changes'])
            backup_det.append({
                'origen_id': rid, 'es_nuevo': reg['es_nuevo'], 'changes': reg['changes'],
                'motivo': reg['motivo'],
                'data_json_original': original,
                'data_json_nuevo': json.dumps(d_nuevo, ensure_ascii=False),
                'actualizado_por_original': act_por,
                'actualizado_en_original': act_en.isoformat() if act_en else None,
            })

        # Crear filas nuevas (nucleus_data + detalle)
        for c in creates:
            cur.execute(
                "INSERT INTO nucleus_data (proyecto_id, key_value, data_json) VALUES (%s, %s, %s) RETURNING id",
                (pid, c['key_value'], json.dumps(c['data'], ensure_ascii=False)))
            new_id = cur.fetchone()['id']
            c['_nuevo_id'] = new_id
            backup_creates.append(c)
            cur.execute(
                "INSERT INTO refacturable_detalle (origen_id, data_json, actualizado_por, actualizado_en) "
                "VALUES (%s, %s, %s, %s)",
                (new_id, json.dumps(c['det'], ensure_ascii=False), ROLES_MSG, ahora))

        # Aplicar actualizaciones de nucleus_data con historial
        for x in backup_data:
            cur.execute(
                "INSERT INTO nucleus_history (proyecto_id, key_value, data_json, fecha_consolidado) "
                "VALUES (%s, %s, %s, %s) RETURNING id",
                (pid, x['key_value'], x['data_json_original'], ahora))
            hid = cur.fetchone()['id']
            historial_ids.append(hid)
            cur.execute("UPDATE nucleus_data SET data_json=%s WHERE id=%s", (x['data_json_nuevo'], x['id']))

        # Aplicar detalle
        for x in backup_det:
            if x['es_nuevo']:
                cur.execute(
                    "INSERT INTO refacturable_detalle (origen_id, data_json, actualizado_por, actualizado_en) "
                    "VALUES (%s, %s, %s, %s)",
                    (x['origen_id'], x['data_json_nuevo'], ROLES_MSG, ahora))
            else:
                cur.execute(
                    "UPDATE refacturable_detalle SET data_json=%s, actualizado_por=%s, actualizado_en=%s "
                    "WHERE origen_id=%s",
                    (x['data_json_nuevo'], ROLES_MSG, ahora, x['origen_id']))

        backup = {
            'generado': ahora.isoformat(),
            'host': host_seguro(url),
            'proyecto_id': pid,
            'actualizado_por': ROLES_MSG,
            'nucleus_history_ids': historial_ids,
            'nucleus_data': backup_data,
            'refacturable_detalle': backup_det,
            'creados': backup_creates,
        }
        ruta.write_text(json.dumps(backup, ensure_ascii=False, indent=1), encoding='utf-8')
        conn.commit()
        cur.close()
        return ruta, len(backup_data), len(backup_det), len(backup_creates), len(historial_ids)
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
        rest_d = rest_det = borr_n = borr_det = 0
        for x in data.get('nucleus_data', []):
            rid = x['id']
            cur.execute("SELECT data_json FROM nucleus_data WHERE id=%s FOR UPDATE", (rid,))
            r = cur.fetchone()
            if not r:
                continue
            if r['data_json'] == x['data_json_original']:
                continue
            if r['data_json'] != x.get('data_json_nuevo') and not force:
                raise RuntimeError('nucleus_data id=%s cambió después; usa --force.' % rid)
            cur.execute("UPDATE nucleus_data SET data_json=%s WHERE id=%s", (x['data_json_original'], rid))
            rest_d += 1
        for x in data.get('refacturable_detalle', []):
            rid = x['origen_id']
            cur.execute("SELECT data_json FROM refacturable_detalle WHERE origen_id=%s FOR UPDATE", (rid,))
            r = cur.fetchone()
            if x.get('es_nuevo'):
                if r:
                    cur.execute("DELETE FROM refacturable_detalle WHERE origen_id=%s", (rid,))
                    borr_det += 1
                continue
            if not r:
                continue
            if r['data_json'] == x['data_json_original']:
                continue
            if r['data_json'] != x.get('data_json_nuevo') and not force:
                raise RuntimeError('refacturable_detalle origen_id=%s cambió después; usa --force.' % rid)
            cur.execute(
                "UPDATE refacturable_detalle SET data_json=%s, actualizado_por=%s, actualizado_en=%s "
                "WHERE origen_id=%s",
                (x['data_json_original'], x.get('actualizado_por_original'),
                 x.get('actualizado_en_original'), rid))
            rest_det += 1
        for x in data.get('creados', []):
            rid = x.get('_nuevo_id')
            if not rid:
                continue
            cur.execute("SELECT key_value FROM nucleus_data WHERE id=%s FOR UPDATE", (rid,))
            if cur.fetchone():
                cur.execute("DELETE FROM refacturable_detalle WHERE origen_id=%s", (rid,))
                cur.execute("DELETE FROM nucleus_data WHERE id=%s", (rid,))
                borr_n += 1
        for hid in data.get('nucleus_history_ids', []):
            cur.execute("DELETE FROM nucleus_history WHERE id=%s", (hid,))
        conn.commit()
        cur.close()
        print('Rollback aplicado: nucleus_data restaurados=%d, detalle restaurados=%d, nuevos borrados=%d, detalle nuevos borrados=%d' % (
            rest_d, rest_det, borr_n, borr_det))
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
        pid, proyectos, filas, detalle = cargar_neon(conn, readonly=True)
        matches, duplicados, _alias, _bynorm = match_excel(casos, filas)
        if duplicados:
            print('AVISO: varias filas Excel apuntan al mismo registro Neon:', duplicados)
        ahora = datetime.now(timezone.utc).replace(tzinfo=None)
        upd_data, upd_det, creates, acciones, omitidos, por_excel = construir_plan(
            casos, matches, filas, detalle, pid, ahora)
        resumen_plan(casos, por_excel, upd_data, upd_det, creates, acciones, omitidos, filas, detalle)
        if not args.apply:
            print('\nDRY-RUN: no se escribió nada. Usa --apply para aplicar.')
            return
        ruta, nd, ndet, ncre, nhist = aplicar(
            url, pid, casos, por_excel, matches, filas, detalle, upd_data, upd_det, creates,
            Path(args.backup_dir))
        print('\nAPLICADO. data=%d, detalle=%d, creados=%d, historial=%d' % (nd, ndet, ncre, nhist))
        print('Respaldo:', ruta)
        print('Rollback: python scripts/regularizar_excel_liquidaciones_neon.py --url "$DATABASE_URL" --rollback "%s"' % ruta)
    finally:
        try:
            conn.close()
        except Exception:
            pass


if __name__ == '__main__':
    main()
