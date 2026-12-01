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
- Cuadrilla: la pareja titular / junior sale de la asistencia de cuadrilla del día.
- Site 06:00–09:00: el site del primer ticket que el técnico atendió hoy (llegada o despacho de hoy).
- Backlog por estado (todos los abiertos de la zona): En cola (despachado sin aceptar), Aceptado,
  En ruta (Depart Time), En atención (Arrive Time o inprocess) y En pausa (Suspend State = suspend).
"""
import json
import re
import unicodedata
from collections import Counter
from datetime import datetime, timedelta

ABIERTOS = ('dispatched', 'accepted', 'inprocess')
CERRADOS = ('completed', 'closed')
HORAS_LENTO = 4
HORAS_LIMITE = 24
DIAS_RECIENTES = 30
DIAS_ACTIVIDAD = 90  # la pestaña Actividad permite elegir fechas dentro de este rango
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
    """Personal de campo: técnico junior o especialista en Dataper; si Dataper no reconoce el cargo
    (queda en blanco), también cuenta si el texto guardado es de campo (TL, Junior, Specialist…)."""
    from services.personal import CARGOS_ASISTENCIA, cargo_homologado
    oficial = cargo_homologado(cargo)
    if oficial:
        return oficial in CARGOS_ASISTENCIA
    c = plano(cargo)
    return any(p in c for p in ('TECNICO', 'JUNIOR', 'ESPECIALISTA', 'SPECIALIST', 'JEFE DE CUADRILLA')) or c.startswith('TL ')


def cargo_grupo(cargo, en_dataper=True):
    """El mismo cargo que muestra Dataper (sus 5 cargos oficiales); si no es uno de ellos, 'Sin cargo en Dataper'."""
    if not en_dataper:
        return 'No figura en Dataper'
    from services.personal import cargo_homologado
    oficial = cargo_homologado(cargo)
    return {'TÉCNICO JUNIOR': 'Técnico junior', 'TÉCNICO ESPECIALISTA': 'Técnico especialista', 'SUPERVISOR': 'Supervisor',
            'PERSONAL EXTERNO': 'Personal externo', 'ADMINISTRATIVO': 'Administrativo'}.get(oficial, 'Sin cargo en Dataper')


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
                         'departamento': str(datos.get('DEPARTAMENTO') or '').strip().title(),
                         'supervisor': ' '.join(str(datos.get('SUPERVISOR') or '').split()).title(),
                         'contrata': ' '.join(str(datos.get('CONTRATA') or '').split()).upper(),
                         'corto': nombre_corto(datos, nombre)})
    return personas


def nombre_corto(datos, nombre):
    """'FRANCIS ANDRES CUMPA DIAZ' → 'Francis A. Cumpa' (con las partes de Dataper; si faltan, el nombre tal cual)."""
    primero = str(datos.get('PRIMER NOMBRE') or '').strip().title()
    segundo = str(datos.get('SEGUNDO NOMBRE') or '').strip()
    paterno = str(datos.get('APELLIDO PATERNO') or '').strip().title()
    if primero and paterno:
        return ' '.join(x for x in (primero, segundo[:1].upper() + '.' if segundo else '', paterno) if x)
    return ' '.join(str(nombre).split()).title()


def categoria_backlog(ticket):
    estado = str(ticket.get('Task Status') or '').strip().lower()
    if str(ticket.get('Suspend State') or '').strip().lower() == 'suspend':
        return 'EN PAUSA'
    if str(ticket.get('Arrive Time') or '').strip() or estado == 'inprocess':
        return 'EN ATENCIÓN'
    if str(ticket.get('Depart Time') or '').strip():
        return 'EN RUTA'
    return 'ACEPTADO' if estado == 'accepted' else 'EN COLA'


CATEGORIAS_BACKLOG = ('EN COLA', 'ACEPTADO', 'EN RUTA', 'EN ATENCIÓN', 'EN PAUSA')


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


# Columnas de cada proyecto (se toma la primera que tenga dato) → nombre común que usa Seguimiento.
COLUMNAS = {
    'FLM - CLARO': {
        'Assign To FME Full Name': ('Assign To FME Full Name',), 'Task Status': ('Task Status',), 'Dispatch Time': ('Dispatch Time',),
        'Create Time': ('Create Time',), 'Arrive Time': ('Arrive Time',), 'Depart Time': ('Depart Time',), 'Complete Time': ('Complete Time',),
        'FM  Office Site': ('FM  Office Site', 'FM Office Site', 'FM Office'), 'Site Name': ('Site Name', 'Site ID'), 'Ticket Id': ('Ticket Id',),
        'Task Type': ('Task Type',), 'Platform Affected': ('Platform Affected',), 'Suspend State': ('Suspend State',),
    },
    'FLM - INTEGRATEL': {
        'Assign To FME Full Name': ('Assign To Fme Full Name',), 'Task Status': ('Task Status',), 'Dispatch Time': ('Dispatch Time',),
        'Create Time': ('Createtime', 'Create Time'), 'Arrive Time': ('Arrive Time',), 'Depart Time': ('Depart Time',),
        'Complete Time': ('First Complete Time', 'Complete Time'), 'FM  Office Site': ('Fm Office',), 'Site Name': ('Site Id Name', 'Site Id'),
        'Ticket Id': ('Task Id',), 'Task Type': ('Task Type',), 'Platform Affected': ('Com Fault Speciality',), 'Suspend State': ('Suspend State',),
    },
    'FLM - ENTEL': {
        'Assign To FME Full Name': ('assign_to_fme', 'Nombre de personal FLM asignado'), 'Task Status': ('Ticket Status', 'Estado de la tarea (WO State)'),
        'Dispatch Time': ('dispatch_time', 'Fecha de creación (WO Creation date)'), 'Create Time': ('CreateTime(create)', 'Fecha de creación (WO Creation date)'), 'Arrive Time': ('arrive_time',),
        'Depart Time': ('depart_time',), 'Complete Time': ('SubmitTime(complete)', 'complete_time', 'Fecha y hora de WO a estado complete', 'Fecha y hora de WO a estado close', 'Hora de Cierre del TT'),
        'FM  Office Site': ('fm_office', 'Departamento'), 'Site Name': ('Site Name(create)', 'Nombre de Site'), 'Ticket Id': ('Task ID(create)', 'id', 'Ticket ID', 'Número de WO'),
        'Task Type': (), 'Platform Affected': ('Alarm Name(create)', 'Alarma'), 'Suspend State': ('SLA Suspend State', 'Estado suspendido'),
    },
    'FLM - PEXT': {
        'Assign To FME Full Name': ('Nombre de personal FLM asignado', 'TECNICO ASIGNADO'), 'Task Status': ('Estado de la tarea (WO State)', 'Estado de la tarea'),
        'Dispatch Time': ('_fecha_dispatched', 'FECHA DE ASIGNACIÓN', 'Fecha de creación (WO Creation date)', 'Fecha de creacion'),
        'Create Time': ('Fecha de creación (WO Creation date)', 'Fecha de creacion'), 'Arrive Time': (), 'Depart Time': (),
        'Complete Time': ('Fecha y hora de WO a estado complete', 'Fecha y hora de WO a estado close'), 'FM  Office Site': ('Departamento',),
        'Site Name': ('Nombre de Site', 'Código Site'), 'Ticket Id': ('Número de WO', 'Numero de WO'), 'Task Type': (),
        'Platform Affected': ('Alarma',), 'Suspend State': ('Estado suspendido',),
    },
}


def a_comun(fila, proyecto):
    """Fila del proyecto → columnas comunes (las de Claro). Pausa: 'suspend' si el proyecto la marca (suspend / yes)."""
    columnas = COLUMNAS.get(proyecto.upper(), COLUMNAS['FLM - CLARO'])
    comun = {}
    for nombre, origenes in columnas.items():
        comun[nombre] = next((str(fila[o]).strip() for o in origenes if str(fila.get(o) or '').strip()), '')
    if comun['Suspend State'].lower() in ('yes', 'si', 'sí', 'true'):
        comun['Suspend State'] = 'suspend'
    if comun['Task Status'].lower() in ('canceled', 'cancelled', 'rejected'):
        comun['Task Status'] = 'canceled'
    comun['_key'] = fila.get('_key', '')
    if not comun['Ticket Id']:
        comun['Ticket Id'] = str(fila.get('_key') or '')
    return comun


def indicadores(tickets, dataper, proyecto='FLM - CLARO', mapeo=None, ahora=None, cuadrillas=()):
    """Arma el tablero: una fila por técnico (o cuadrilla), alertas, backlog por zona y nombres sin cruzar."""
    ahora = ahora or ahora_peru()
    hoy = ahora.date()
    desde = ahora - timedelta(days=DIAS_RECIENTES)
    desde_actividad = datetime.combine(hoy - timedelta(days=DIAS_ACTIVIDAD - 1), datetime.min.time())
    personas = personas_dataper(dataper)
    cruce = Cruce(personas, mapeo)

    filas = {}  # documento o "?nombre" → fila
    backlog = {}  # zona → estado → [sites]

    def fila_de(persona, nombre_ticket=''):
        clave = persona['documento'] if persona else '?' + plano(nombre_ticket)
        if clave not in filas:
            filas[clave] = {
                'documento': persona['documento'] if persona else '',
                'nombre': persona['nombre'] if persona else ' '.join(str(nombre_ticket).upper().split()),
                'cargo': persona['cargo'] if persona else '',
                'en_dataper': bool(persona), 'nombre_ticket': '' if persona else plano(nombre_ticket),
                'zona': '', '_zona_fecha': None, 'departamento': persona['departamento'] if persona else '',
                'corto': persona['corto'] if persona else ' '.join(str(nombre_ticket).split()).title(),
                'supervisor': (persona['supervisor'] if persona else '') or 'Sin supervisor',
                'contrata': (persona['contrata'] if persona else '') or 'Sin contrata', 'acompanante': '',
                'abiertos': [], 'hoy': 0, '_ultimo_cierre': None, 'recientes': 0, '_hoy': [],
                '_dias': Counter(), '_dias_completed': Counter(), '_dias_otros': Counter(), '_oficinas': Counter(),
            }
        return filas[clave]

    for persona in personas:
        if persona['proyecto'].upper() == proyecto.upper() and es_tecnico(persona['cargo']):
            fila_de(persona)

    for t in tickets:
        t = a_comun(t, proyecto)
        nombre = str(t.get('Assign To FME Full Name') or '').strip()
        if not nombre:
            continue
        estado = str(t.get('Task Status') or '').strip().lower()
        inicio = fecha(t.get('Dispatch Time')) or fecha(t.get('Create Time'))
        cierre = fecha(t.get('Complete Time')) if estado in CERRADOS else None
        abierto = estado in ABIERTOS
        dia_actividad = (cierre if estado == 'completed' else (cierre or inicio))
        reciente = abierto or (inicio and inicio >= desde) or (dia_actividad and dia_actividad >= desde_actividad)
        if not reciente:
            continue
        persona, fuera = cruce.buscar(nombre)
        if fuera:
            continue
        oficina = str(t.get('FM  Office Site') or t.get('FM Office Site') or '').strip()
        site = str(t.get('Site Name') or t.get('Site ID') or '')
        if abierto:
            horas_t = (ahora - inicio).total_seconds() / 3600 if inicio else None
            (backlog.setdefault(zona(oficina) or 'Sin zona', {}).setdefault(categoria_backlog(t), [])
             .append({'site': site, 'ticket': str(t.get('Ticket Id') or ''), 'horas': horas_t}))
        llegada = fecha(t.get('Arrive Time'))
        for momento in (llegada, inicio):
            if momento and momento.date() == hoy:
                filas_hoy = (momento, site)
                break
        else:
            filas_hoy = None
        if persona is None and not abierto and not (inicio and inicio >= desde) and not (dia_actividad and dia_actividad >= desde_actividad):
            continue
        f = fila_de(persona, nombre)
        f['recientes'] += 1
        if filas_hoy:
            f['_hoy'].append(filas_hoy)
        cuando = inicio or cierre
        if oficina:
            f['_oficinas'][oficina] += 1
        if oficina and cuando and (f['_zona_fecha'] is None or cuando > f['_zona_fecha']):
            f['zona'], f['_zona_fecha'] = zona(oficina), cuando
        if abierto:
            horas = (ahora - inicio).total_seconds() / 3600 if inicio else None
            f['abiertos'].append({'ticket': str(t.get('Ticket Id') or t.get('_key') or ''), 'site': str(t.get('Site Name') or t.get('Site ID') or ''),
                                  'tipo': str(t.get('Task Type') or ''), 'estado': _estado(t), 'horas': horas,
                                  'suspendido': str(t.get('Suspend State') or '').strip().lower() == 'suspend',
                                  'plataforma': str(t.get('Platform Affected') or '').strip(), '_inicio': inicio})
        if dia_actividad and dia_actividad >= desde_actividad:
            contador = '_dias_completed' if estado == 'completed' else '_dias_otros'
            f[contador][dia_actividad.date().isoformat()] += 1
        if cierre:
            if cierre >= desde_actividad:
                f['_dias'][cierre.date().isoformat()] += 1
            if cierre.date() == hoy:
                f['hoy'] += 1
            if f['_ultimo_cierre'] is None or cierre > f['_ultimo_cierre']:
                f['_ultimo_cierre'] = cierre

    # Actividad: cada persona por separado (sin juntar la cuadrilla), tickets cerrados por día.
    actividad = []
    for f in filas.values():
        oficina = f['_oficinas'].most_common(1)[0][0] if f['_oficinas'] else ''
        actividad.append({'nombre': f['nombre'], 'cargo': cargo_grupo(f['cargo'], f['en_dataper']), 'en_dataper': f['en_dataper'],
                          'oficina': oficina.upper() or f['departamento'].upper() or 'SIN ZONA',
                          'zona': zona(oficina) or f['departamento'] or 'Sin zona',
                          'dias': dict(f['_dias']), 'dias_completed': dict(f['_dias_completed']),
                          'dias_otros': dict(f['_dias_otros'])})
    actividad.sort(key=lambda a: (a['zona'], a['nombre']))
    dias = [(hoy - timedelta(days=n)).isoformat() for n in range(DIAS_ACTIVIDAD - 1, -1, -1)]

    resultado = []
    for f in filas.values():
        for campo in ('_dias', '_dias_completed', '_dias_otros', '_oficinas'):
            f.pop(campo)
        abiertos = sorted(f.pop('abiertos'), key=lambda a: a['_inicio'] or datetime.min, reverse=True)
        actual = abiertos[0] if abiertos else None
        horas_max = max((a['horas'] for a in abiertos if a['horas'] is not None), default=None)
        ultimo = f.pop('_ultimo_cierre')
        f.pop('_zona_fecha')
        primeros = sorted(f.pop('_hoy'))
        f['site_inicio'] = primeros[0][1] if primeros else ''
        f['zona'] = f['zona'] or f['departamento'] or 'Sin zona'
        if actual:
            f.update(estado=actual['estado'], ticket=actual['ticket'], site=actual['site'], tipo=actual['tipo'], plataforma=actual['plataforma'],
                     suspendido=actual['suspendido'], horas=actual['horas'], tiempo=_duracion(actual['horas']),
                     abiertos=len(abiertos), horas_max=horas_max, tiempo_max=_duracion(horas_max))
        else:
            libre = (ahora - ultimo).total_seconds() / 3600 if ultimo else None
            f.update(estado='Disponible', ticket='', site='', tipo='', plataforma='', suspendido=False, horas=None, tiempo='',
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
        f['cargo_grupo'] = cargo_grupo(f['cargo'], f['en_dataper'])
        resultado.append(f)

    # Cuadrillas del día: el junior va en la misma fila que su titular (si el junior no tiene tickets propios).
    por_doc = {f['documento']: f for f in resultado if f['documento']}
    quitar = set()
    for c in cuadrillas:
        titular, junior = por_doc.get(str(c.get('documento') or '')), por_doc.get(str(c.get('junior_documento') or ''))
        if titular and junior and junior is not titular and not junior['ticket']:
            titular['acompanante'] = junior['corto']
            titular['hoy'] += junior['hoy']
            quitar.add(id(junior))
        elif titular and not junior and c.get('junior_nombre'):
            titular['acompanante'] = ' '.join(str(c['junior_nombre']).split()).title()
    resultado = [f for f in resultado if id(f) not in quitar]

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
        'hora': ahora.strftime('%H:%M'),
        'actividad': actividad, 'dias': dias,
        'backlog': backlog,
        'categorias': list(CATEGORIAS_BACKLOG),
    }


def cargar_mapeo(valor):
    try:
        datos = json.loads(valor or '{}')
    except (ValueError, TypeError):
        return {}
    return {plano(k): str(v) for k, v in datos.items() if plano(k) and v} if isinstance(datos, dict) else {}
