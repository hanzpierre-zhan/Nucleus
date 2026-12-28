"""Cálculo común de SLA de FLM (Claro, Integratel y Entel).

Reglas acordadas con el usuario:
- Claro: CM desde Dispatch Time; PM desde Arrive Time; termina en Complete Time;
  objetivo SLA Hour; la pausa sale de Require Finish Time. PLM se omite.
- Integratel: CM desde Fault First Occur Time (luego Createtime/Dispatch); PM
  desde Dispatch Time (luego Createtime); termina en First Complete Time
  (luego Complete Time); CM objetivo Sla con pausas; PM plazo Require Finish
  Time. PLM se omite.
- Entel: desde dispatch_time hasta Closure Time; se compara con SLA Target
  Time (que ya incluye la pausa). Si falta el target se usa el objetivo por
  Fault Level. PLM se omite.
"""
import re
from datetime import datetime, timedelta
from unicodedata import normalize

PAUSAS_INTEGRATEL = ('First', 'Second', 'Third', 'Fourth', 'Fifth')
OBJETIVO_ENTEL_HORAS = {
    'critica': 4, 'critical': 4, 'alta': 4, 'major': 4, 'media': 6,
    'baja': 48, 'minor': 48, 'calidad': 720,
}


def _plano(texto):
    return ''.join(c for c in normalize('NFD', str(texto or '').casefold())
                   if not 0x300 <= ord(c) <= 0x36f).strip()


def _texto(datos, *campos):
    for campo in campos:
        valor = (datos or {}).get(campo)
        if valor is None:
            continue
        texto = str(valor).strip()
        if texto:
            return texto
    return ''


def _fecha(valor):
    if isinstance(valor, datetime):
        return valor.replace(tzinfo=None)
    texto = str(valor or '').strip().replace('T', ' ')
    if not texto:
        return None
    for formato, largo in (('%Y-%m-%d %H:%M:%S', 19), ('%Y-%m-%d %H:%M', 16), ('%Y-%m-%d', 10),
                           ('%d/%m/%Y %H:%M:%S', 19), ('%d/%m/%Y %H:%M', 16), ('%d/%m/%Y', 10)):
        try:
            return datetime.strptime(texto[:largo], formato)
        except ValueError:
            continue
    return None


def _fmt(valor):
    return valor.strftime('%Y-%m-%d %H:%M:%S') if valor else ''


def _minutos(valor):
    try:
        n = float(str(valor or '').strip().replace(',', '.'))
    except (TypeError, ValueError):
        return None
    return int(n) if n > 0 else (n if n == 0 else None)


def _tipo(datos, clave=''):
    tipo = str((datos or {}).get('Task Type') or '').strip().upper()
    if tipo in ('CM', 'PM', 'PLM'):
        return tipo
    texto = str(clave or _texto(datos, 'Ticket Id', 'Task Id', 'Ticket ID', 'Ticket Id', 'Número de WO',
                                'Numero de WO', 'Número de WO', 'NÚMERO DE WO', '_key') or '').upper()
    match = re.match(r'(CM|PLM|PM)\b|^(CM|PLM|PM)-', texto)
    return (match.group(1) or match.group(2)) if match else ''


def _pausas_integratel(datos, hasta):
    total = 0.0
    for nombre in PAUSAS_INTEGRATEL:
        pausa = _fecha(_texto(datos, nombre + ' Pause Time'))
        if not pausa or pausa >= hasta:
            continue
        reanuda = _fecha(_texto(datos, nombre + ' Resume Time'))
        fin = reanuda if reanuda and reanuda < hasta else hasta
        if fin > pausa:
            total += (fin - pausa).total_seconds() / 60
    return total


def _pausa_entel(datos):
    try:
        segundos = float(str(_texto(datos, 'Total SLA Pause Duration') or '0').replace(',', '.'))
    except ValueError:
        return 0.0
    return max(0.0, segundos) / 60


def _meta_entel(nivel, horas):
    if horas is None:
        return nivel or ''
    if horas >= 720:
        tiempo = ('%g' % (horas / 24)) + ' días'
    else:
        tiempo = ('%g' % horas) + ' h'
    return ((nivel or 'PM') + ' · ' + tiempo).strip()


def _claro(datos, clave, ahora):
    estado = _texto(datos, 'Task Status')
    if 'cancel' in estado.casefold():
        return None
    tipo = _tipo(datos, clave)
    if not tipo or tipo == 'PLM':
        return None
    inicio_raw = _texto(datos, 'Dispatch Time') if tipo == 'CM' else _texto(datos, 'Arrive Time')
    cerrado = estado.casefold() in ('completed', 'closed')
    fin_raw = (_texto(datos, 'Complete Time') or (_texto(datos, 'FECHA CAMBIO ESTADO') if cerrado else '')) if cerrado else ''
    inicio, fin = _fecha(inicio_raw), _fecha(fin_raw)
    sla_hour_raw = _texto(datos, 'SLA Hour')
    objetivo = _minutos(sla_hour_raw)
    requisito = _fecha(_texto(datos, 'Require Finish Time'))
    pausa = 0.0
    if requisito and inicio and objetivo:
        pausa = max(0.0, (requisito - inicio).total_seconds() / 60 - objetivo)
    calculado = ''
    if cerrado and fin:
        if requisito:
            calculado = 'normal' if fin <= requisito else 'sla_violation'
        elif objetivo and inicio:
            neto = (fin - inicio).total_seconds() / 60 - pausa
            calculado = 'normal' if neto <= objetivo else 'sla_violation'
    elif not cerrado and objetivo and inicio:
        # Abierto: si ya pasó su SLA se muestra como incumplimiento, no como el
        # "normal" antiguo que suele quedar en el archivo hasta que se cierra.
        neto = (ahora - inicio).total_seconds() / 60 - pausa
        calculado = 'normal' if neto <= objetivo else 'sla_violation'
    original = _texto(datos, 'SLA Status')
    return {
        'tipo': tipo, 'estado_ticket': estado, 'cerrado': cerrado,
        'inicio': _fmt(inicio) or inicio_raw[:19], 'fin': _fmt(fin) if cerrado else '',
        'objetivo': objetivo, 'pausa': round(pausa, 1),
        'sla_hour': sla_hour_raw, 'sla_status_original': original,
        'sla_status': calculado or (original.lower() if cerrado else ''),
        'sla_cobra': calculado if cerrado else '',
        'prioridad': _texto(datos, 'Fault Level label', 'Fault Level'),
    }


def _integratel(datos, clave, ahora):
    estado = _texto(datos, 'Task Status')
    if 'cancel' in estado.casefold():
        return None
    tipo = _tipo(datos, clave)
    if not tipo or tipo == 'PLM':
        return None
    if tipo == 'CM':
        inicio_raw = (_texto(datos, 'Fault First Occur Time') or _texto(datos, 'Createtime', 'Create Time')
                      or _texto(datos, 'Dispatch Time'))
    else:
        inicio_raw = _texto(datos, 'Dispatch Time') or _texto(datos, 'Createtime', 'Create Time')
    first_raw = _texto(datos, 'First Complete Time')
    cerrado = estado.casefold() in ('completed', 'closed') or bool(first_raw)
    fin_raw = (_texto(datos, 'First Complete Time') or _texto(datos, 'Complete Time')) if cerrado else ''
    inicio, fin = _fecha(inicio_raw), _fecha(fin_raw)
    sla_hour_raw = _texto(datos, 'Sla', 'SLA Hour')
    requisito_raw = _texto(datos, 'Require Finish Time')
    requisito = _fecha(requisito_raw)
    if tipo == 'CM':
        objetivo = _minutos(_texto(datos, 'Sla'))
        pausa = _pausas_integratel(datos, fin or ahora)
        meta = _texto(datos, 'Sla')
    else:
        objetivo = (max(1, round((requisito - inicio).total_seconds() / 60))
                    if requisito and inicio else None)
        pausa = 0.0
        meta = ('Require Finish Time ' + requisito_raw[:16]) if requisito_raw else ''
    calculado = ''
    if cerrado and objetivo:
        if tipo == 'PM' and requisito and fin:
            calculado = 'normal' if fin <= requisito else 'sla_violation'
        elif inicio and fin:
            neto = (fin - inicio).total_seconds() / 60 - pausa
            calculado = 'normal' if neto <= objetivo else 'sla_violation'
    elif not cerrado and objetivo and inicio:
        neto = (ahora - inicio).total_seconds() / 60 - pausa
        calculado = 'normal' if neto <= objetivo else 'sla_violation'
    original = _texto(datos, 'Sla Status', 'SLA Status')
    return {
        'tipo': tipo, 'estado_ticket': estado, 'cerrado': cerrado,
        'inicio': _fmt(inicio) or inicio_raw[:19], 'fin': _fmt(fin) if cerrado else '',
        'objetivo': objetivo, 'pausa': round(pausa, 1),
        'sla_hour': meta, 'sla_status_original': original,
        'sla_status': calculado or (original.lower() if cerrado else ''),
        'sla_cobra': calculado if cerrado else '',
        'prioridad': _texto(datos, 'Site Priority'),
    }


def _entel(datos, clave, ahora):
    estado = _texto(datos, 'Ticket Status', 'Estado de la tarea (WO State)',
                    'CorrectiveMaintenance_TaskStatus(schedule )')
    if 'cancel' in estado.casefold():
        return None
    tipo = _tipo(datos, clave)
    if not tipo or tipo == 'PLM':
        return None
    inicio_raw = _texto(datos, 'dispatch_time', 'Fecha de creación (WO Creation date)')
    cerrado = bool(re.search(r'complet|close', estado.casefold()))
    cierre_raw = _texto(datos, 'Closure Time')
    fin_raw = (cierre_raw or _texto(datos, 'SubmitTime(complete)', 'complete_time',
                                     'Fecha y hora de WO a estado complete', 'Fecha y hora de WO a estado close',
                                     'Hora de Cierre del TT')) if cerrado else ''
    inicio, fin = _fecha(inicio_raw), _fecha(fin_raw)
    pausa = _pausa_entel(datos)
    objetivo_raw = _texto(datos, 'SLA Target Time')
    target = _fecha(objetivo_raw)
    nivel = _texto(datos, 'Fault Level(create)', 'Fault Level')
    if target and inicio:
        minutos = (target - inicio).total_seconds() / 60 - pausa
        objetivo = round(max(1.0, minutos), 1)
        if objetivo == int(objetivo):
            objetivo = int(objetivo)
        horas = round(objetivo / 60, 1)
    else:
        horas = OBJETIVO_ENTEL_HORAS.get(_plano(nivel))
        objetivo = horas * 60 if horas else None
    calculado = ''
    if cerrado and fin:
        if target:
            calculado = 'normal' if fin <= target else 'sla_violation'
        elif objetivo and inicio:
            neto = (fin - inicio).total_seconds() / 60 - pausa
            calculado = 'normal' if neto <= objetivo else 'sla_violation'
    elif not cerrado and objetivo and inicio:
        if target:
            calculado = 'normal' if ahora <= target else 'sla_violation'
        else:
            neto = (ahora - inicio).total_seconds() / 60 - pausa
            calculado = 'normal' if neto <= objetivo else 'sla_violation'
    original = _texto(datos, 'SLA Status')
    return {
        'tipo': tipo, 'estado_ticket': estado, 'cerrado': cerrado,
        'inicio': _fmt(inicio) or inicio_raw[:19], 'fin': _fmt(fin) if cerrado else '',
        'objetivo': objetivo, 'pausa': round(pausa, 1),
        'sla_hour': _meta_entel(nivel, horas), 'sla_status_original': original,
        'sla_status': calculado or (original.lower() if cerrado else ''),
        'sla_cobra': calculado if cerrado else '',
        'prioridad': nivel,
    }


def calcular(operador, datos, clave='', ahora=None):
    """Calcula el SLA de un ticket. Devuelve None si es PLM o cancelado."""
    ahora = ahora or (datetime.utcnow() - timedelta(hours=5))
    nombre = str(operador or '').upper().replace('FLM - ', '').strip()
    if nombre == 'CLARO':
        return _claro(datos, clave, ahora)
    if nombre == 'INTEGRATEL':
        return _integratel(datos, clave, ahora)
    if nombre == 'ENTEL':
        return _entel(datos, clave, ahora)
    return None
