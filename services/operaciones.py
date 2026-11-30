"""Operaciones: qué hace cada técnico ahora (FLM Claro).

Objetivo: que nadie se quede sin ticket y que ningún ticket se quede abierto demasiado tiempo.

Reglas:
- Técnicos: Dataper ACTIVO del proyecto, con cargo de técnico. Se cruzan con los tickets por las
  palabras del nombre (sin importar el orden ni las tildes) y, si no, por el mapeo que guarda la gestora.
- Abierto: Task Status dispatched, accepted o inprocess. El tiempo se cuenta desde Dispatch Time
  (si falta, Create Time) hasta ahora.
- Estado del ticket actual (el último despachado): Asignado, Aceptado, En ruta (Depart Time) o En sitio (Arrive Time).
- Alertas: sin ticket abierto = Sin trabajo; ticket abierto ≥ 24 h = +24 h; ≥ 4 h = Lento.
- Atendidos hoy: completed o closed con Complete Time de hoy (hora de Perú).
"""
import json
import re
import unicodedata
from datetime import datetime, timedelta

ABIERTOS = ('dispatched', 'accepted', 'inprocess')
CERRADOS = ('completed', 'closed')
HORAS_LENTO = 4
HORAS_LIMITE = 24
DIAS_RECIENTES = 30
FUERA = '__fuera__'  # mapeo: "no es personal nuestro", no se muestra


def plano(texto):
    """'Pérez  Díaz, Juan' → 'PEREZ DIAZ JUAN'."""
    texto = unicodedata.normalize('NFD', str(texto or '')).encode('ascii', 'ignore').decode()
    return re.sub(r'\s+', ' ', re.sub(r'[^A-Za-z ]', ' ', texto)).strip().upper()


def palabras(texto):
    return frozenset(plano(texto).split())


def fecha(texto):
    texto = str(texto or '').strip()[:19]
    for formato in ('%Y-%m-%d %H:%M:%S', '%Y-%m-%d %H:%M', '%Y-%m-%d', '%d/%m/%Y %H:%M:%S', '%d/%m/%Y %H:%M'):
        try:
            return datetime.strptime(texto, formato)
        except ValueError:
            continue
    return None


def ahora_peru():
    return datetime.utcnow() - timedelta(hours=5)


def es_tecnico(cargo):
    return 'TECNICO' in plano(cargo)


def zona(oficina):
    """'HUAWEI CENTRO AYACUCHO' → 'Ayacucho'; 'LIMA OESTE CLARO' → 'Lima Oeste'."""
    texto = plano(oficina)
    for quitar in ('HUAWEI', 'CENTRO', 'CLARO', 'CICSA'):
        texto = re.sub(rf'\b{quitar}\b', ' ', texto)
    return ' '.join(texto.split()).title()


class Cruce:
    """Busca la persona de Dataper que corresponde al nombre que viene en el ticket."""

    def __init__(self, personas, mapeo):
        self.personas = personas
        self.por_documento = {p['documento']: p for p in personas}
        self.mapeo = mapeo or {}
        self.exacto = {}
        for p in personas:
            self.exacto.setdefault(p['palabras'], []).append(p)

    def buscar(self, nombre):
        """Devuelve (persona | None, fuera_de_dataper: bool)."""
        clave = plano(nombre)
        mapeado = self.mapeo.get(clave)
        if mapeado == FUERA:
            return None, True
        if mapeado and mapeado in self.por_documento:
            return self.por_documento[mapeado], False
        tokens = palabras(nombre)
        if not tokens:
            return None, False
        candidatos = self.exacto.get(tokens, [])
        if len(candidatos) == 1:
            return candidatos[0], False
        if len(tokens) >= 2:
            # "CARLOS VELAZCO" → "CARLOS ANDRES VELAZCO CABRERA" (si es el único que contiene esas palabras).
            candidatos = [p for p in self.personas if tokens <= p['palabras']]
            if len(candidatos) == 1:
                return candidatos[0], False
            # Al revés: el ticket trae un nombre de más ("… RHAY LEONCIO FRANCISCO" ↔ "RHAY LEONCIO FUENTES ASCENCIO").
            candidatos = [p for p in self.personas if len(p['palabras']) >= 3 and p['palabras'] <= tokens]
            if len(candidatos) == 1:
                return candidatos[0], False
        return None, False


def personas_dataper(filas):
    """Dataper ACTIVO → lista de personas con nombre, cargo, documento y proyecto."""
    personas = []
    for datos in filas:
        if plano(datos.get('ESTADO')) != 'ACTIVO':
            continue
        nombre = str(datos.get('TECNICO') or '').strip()
        documento = str(datos.get('DOCUMENTO') or datos.get('_key') or '').strip()
        if not nombre or not documento:
            continue
        personas.append({'documento': documento, 'nombre': ' '.join(nombre.upper().split()), 'palabras': palabras(nombre),
                         'cargo': str(datos.get('CARGO') or '').strip(), 'proyecto': str(datos.get('PROYECTO') or '').strip(),
                         'departamento': str(datos.get('DEPARTAMENTO') or '').strip().title()})
    return personas


def _duracion(horas):
    if horas is None:
        return ''
    minutos = max(int(horas * 60), 0)
    dias, minutos = divmod(minutos, 1440)
    h, m = divmod(minutos, 60)
    if dias:
        return f'{dias} d {h} h'
    return f'{h} h {m:02d} m' if h else f'{m} m'


def _estado(ticket):
    estado = str(ticket.get('Task Status') or '').strip().lower()
    if str(ticket.get('Arrive Time') or '').strip():
        return 'En sitio'
    if str(ticket.get('Depart Time') or '').strip():
        return 'En ruta'
    return 'Aceptado' if estado == 'accepted' else ('En sitio' if estado == 'inprocess' else 'Asignado')


def indicadores(tickets, dataper, proyecto='FLM - CLARO', mapeo=None, ahora=None):
    """Arma el tablero: una fila por técnico, alertas, resumen y nombres sin cruzar."""
    ahora = ahora or ahora_peru()
    hoy = ahora.date()
    desde = ahora - timedelta(days=DIAS_RECIENTES)
    personas = personas_dataper(dataper)
    cruce = Cruce(personas, mapeo)

    filas = {}  # documento o "?nombre" → fila

    def fila_de(persona, nombre_ticket=''):
        clave = persona['documento'] if persona else '?' + plano(nombre_ticket)
        if clave not in filas:
            filas[clave] = {
                'documento': persona['documento'] if persona else '',
                'nombre': persona['nombre'] if persona else ' '.join(str(nombre_ticket).upper().split()),
                'cargo': persona['cargo'] if persona else '',
                'en_dataper': bool(persona), 'nombre_ticket': '' if persona else plano(nombre_ticket),
                'zona': '', '_zona_fecha': None, 'departamento': persona['departamento'] if persona else '',
                'abiertos': [], 'hoy': 0, '_ultimo_cierre': None, 'recientes': 0,
            }
        return filas[clave]

    for persona in personas:
        if persona['proyecto'].upper() == proyecto.upper() and es_tecnico(persona['cargo']):
            fila_de(persona)

    for t in tickets:
        nombre = str(t.get('Assign To FME Full Name') or '').strip()
        if not nombre:
            continue
        estado = str(t.get('Task Status') or '').strip().lower()
        inicio = fecha(t.get('Dispatch Time')) or fecha(t.get('Create Time'))
        cierre = fecha(t.get('Complete Time')) if estado in CERRADOS else None
        abierto = estado in ABIERTOS
        reciente = abierto or (inicio and inicio >= desde) or (cierre and cierre >= desde)
        if not reciente:
            continue
        persona, fuera = cruce.buscar(nombre)
        if fuera:
            continue
        if persona is None and not abierto and not (inicio and inicio >= desde):
            continue
        f = fila_de(persona, nombre)
        f['recientes'] += 1
        cuando = inicio or cierre
        oficina = str(t.get('FM  Office Site') or t.get('FM Office Site') or '').strip()
        if oficina and cuando and (f['_zona_fecha'] is None or cuando > f['_zona_fecha']):
            f['zona'], f['_zona_fecha'] = zona(oficina), cuando
        if abierto:
            horas = (ahora - inicio).total_seconds() / 3600 if inicio else None
            f['abiertos'].append({'ticket': str(t.get('Ticket Id') or t.get('_key') or ''), 'site': str(t.get('Site Name') or t.get('Site ID') or ''),
                                  'tipo': str(t.get('Task Type') or ''), 'estado': _estado(t), 'horas': horas,
                                  'suspendido': str(t.get('Suspend State') or '').strip().lower() == 'suspend',
                                  '_inicio': inicio})
        if cierre:
            if cierre.date() == hoy:
                f['hoy'] += 1
            if f['_ultimo_cierre'] is None or cierre > f['_ultimo_cierre']:
                f['_ultimo_cierre'] = cierre

    resultado = []
    for f in filas.values():
        abiertos = sorted(f.pop('abiertos'), key=lambda a: a['_inicio'] or datetime.min, reverse=True)
        actual = abiertos[0] if abiertos else None
        horas_max = max((a['horas'] for a in abiertos if a['horas'] is not None), default=None)
        ultimo = f.pop('_ultimo_cierre')
        f.pop('_zona_fecha')
        f['zona'] = f['zona'] or f['departamento'] or 'Sin zona'
        if actual:
            f.update(estado=actual['estado'], ticket=actual['ticket'], site=actual['site'], tipo=actual['tipo'],
                     suspendido=actual['suspendido'], horas=actual['horas'], tiempo=_duracion(actual['horas']),
                     abiertos=len(abiertos), horas_max=horas_max, tiempo_max=_duracion(horas_max))
        else:
            libre = (ahora - ultimo).total_seconds() / 3600 if ultimo else None
            f.update(estado='Sin ticket', ticket='', site='', tipo='', suspendido=False, horas=None, tiempo='',
                     abiertos=0, horas_max=None, tiempo_max='', libre=_duracion(libre) if libre is not None else '')
        if not actual:
            f['alerta'] = 'Sin trabajo'
        elif horas_max is not None and horas_max >= HORAS_LIMITE:
            f['alerta'] = '+24 h'
        elif horas_max is not None and horas_max >= HORAS_LENTO:
            f['alerta'] = 'Lento'
        else:
            f['alerta'] = ''
        f['ultimo_cierre'] = ultimo.strftime('%d/%m %H:%M') if ultimo else ''
        resultado.append(f)

    prioridad = {'Sin trabajo': 0, '+24 h': 1, 'Lento': 2, '': 3}
    resultado.sort(key=lambda f: (f['zona'], prioridad[f['alerta']], -(f['horas_max'] or 0), f['nombre']))

    sin_cruzar = sorted({f['nombre_ticket'] for f in resultado if not f['en_dataper']})
    opciones = sorted(({'documento': p['documento'], 'nombre': p['nombre'], 'cargo': p['cargo'], 'proyecto': p['proyecto']}
                       for p in personas), key=lambda p: p['nombre'])
    return {
        'proyecto': proyecto,
        'corte': ahora.strftime('%d/%m/%Y %H:%M'),
        'filas': resultado,
        'sin_cruzar': sin_cruzar,
        'personas': opciones,
        'umbral': {'lento': HORAS_LENTO, 'limite': HORAS_LIMITE},
    }


def cargar_mapeo(valor):
    try:
        datos = json.loads(valor or '{}')
    except (ValueError, TypeError):
        return {}
    return {plano(k): str(v) for k, v in datos.items() if plano(k) and v} if isinstance(datos, dict) else {}
