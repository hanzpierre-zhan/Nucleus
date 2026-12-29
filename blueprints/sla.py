"""SLA: cumplimiento de los tickets FLM (CM, PM y PLM) por proyecto.

Reglas:
- CM cuenta desde Dispatch Time; PM y PLM desde Arrive Time.
- Abierto: se calcula contra la hora actual. Cerrado (Task Status completed o closed): termina en la fecha y
  hora en que cambió a completed (Complete Time; si falta, FECHA CAMBIO ESTADO).
- Canceled no se mide.
- Objetivo: SLA Hour (minutos). Resultado de un cerrado: SLA Status ("normal" cumple; "sla_violation" no).
- Abiertos: vencido, por vencer (queda ≤ 25 % del objetivo o ≤ 60 min) o en plazo.
- Técnico de Claro: Assign To FME Full Name (código Assign To FME).
- Parada de reloj: Require Finish Time = inicio + SLA Hour + pausa; se descuenta en los abiertos.

Entel (KPI OM Sitios):
- Desde dispatch_time hasta SubmitTime(complete) (o complete_time), menos Total SLA Pause Duration (segundos).
- Objetivo según Fault Level: Crítica/Critical 4 h · Alta/Major 4 h · Media 6 h · Baja/Minor 48 h · Calidad 30 días.
- Cumplimiento según SLA Status; "SLA Cobra" es el cálculo propio para contrastarlo.
- Técnico: assign_to_fme.
- Formato en español (WOs All Entel.xlsx, clave Número de WO): Fecha de creación → Fecha y hora de WO
  a estado complete (o close); estado en Estado de la tarea (WO State); técnico Nombre de personal FLM asignado.

Integratel (coincide con su "Sla Status" en el 99 % de los CM):
- CM: Dispatch Time → First Complete Time (primer cierre: si lo rechazan y se reabre, eso no cuenta),
  menos las pausas (First…Fifth Pause Time → Resume Time). Objetivo: Sla (minutos).
- PM / PLM no traen Sla: límite Require Finish Time (objetivo = Require Finish Time − Dispatch Time).
- Técnico: Assign To Fme.
"""
import json
import re

from flask import Blueprint, abort, current_app, jsonify, render_template, session
from sqlalchemy import case, cast, func, literal, or_
from sqlalchemy.dialects.postgresql import JSONB

from db import db
from models import NucleusData, Proyecto
from services import get_menu_proyectos, login_required
from services.sla_calculo import calcular as _calcular_sla

bp = Blueprint('sla', __name__)

PROYECTOS = (('CLARO', 'FLM - CLARO', 'Claro', '#dc2626'), ('ENTEL', 'FLM - ENTEL', 'Entel', '#1d4ed8'),
             ('INTEGRATEL', 'FLM - INTEGRATEL', 'Integratel', '#16a34a'), ('PEXT', 'FLM - PEXT', 'PEXT', '#ea580c'))
# Proyectos con criterios de SLA definidos (los demás se muestran como "por definir").
CON_CRITERIOS = {'CLARO', 'ENTEL', 'INTEGRATEL'}
POR_VENCER_PORCENTAJE = 0.25
POR_VENCER_MINUTOS = 60


def _permitidos():
    """Proyectos FLM que el usuario puede ver (los mismos de su menú)."""
    menu = {p.nombre for p in get_menu_proyectos(session.get('user_id'), session.get('rol'))}
    return [p for p in PROYECTOS if p[1] in menu]


def _tipo(datos, clave):
    tipo = str(datos.get('Task Type') or '').strip().upper()
    if tipo in ('CM', 'PM', 'PLM'):
        return tipo
    m = re.match(r'(CM|PLM|PM)\b|^(CM|PLM|PM)-', str(clave or '').upper())
    return (m.group(1) or m.group(2)) if m else ''


def _minutos(valor):
    try:
        n = float(str(valor or '').strip())
    except ValueError:
        return None
    return int(n) if n > 0 else None


# Objetivo de Entel en horas según Fault Level (llaves en minúscula y sin tilde).
OBJETIVO_ENTEL = {'critica': 4, 'critical': 4, 'alta': 4, 'major': 4, 'media': 6, 'baja': 48, 'minor': 48, 'calidad': 720}


def _plano(texto):
    import unicodedata
    return ''.join(c for c in unicodedata.normalize('NFD', str(texto or '')) if unicodedata.category(c) != 'Mn').strip().lower()


def _fecha(texto):
    from datetime import datetime
    try:
        return datetime.strptime(str(texto or '').strip()[:19].replace('T', ' '), '%Y-%m-%d %H:%M:%S')
    except ValueError:
        return None


def _primero(d, *campos):
    """Primer campo con dato (inglés del export por Ticket ID o español de WOs All Entel.xlsx)."""
    return next((str(d.get(c)).strip() for c in campos if str(d.get(c) or '').strip()), '')


def _caso_entel(d, clave, ahora=None):
    """Un ticket de Entel: dispatch_time → Closure Time contra SLA Target Time (PLM omitido)."""
    base = _calcular_sla('ENTEL', d, clave, ahora)
    if not base:
        return None
    tecnico = _primero(d, 'assign_to_fme', 'Nombre de personal FLM asignado', 'TECNICO ASIGNADO')
    return {
        'ticket': _primero(d, 'Ticket ID', 'Número de WO') or clave, 'tipo': base['tipo'],
        'site': _primero(d, 'Site Name(create)', 'Nombre de Site'),
        'tecnico': tecnico, 'tecnico_nombre': '', 'fme': tecnico, 'estado_ticket': base['estado_ticket'],
        'fm_office': _fm_office(d),
        'inicio': base['inicio'], 'fin': base['fin'], 'cerrado': base['cerrado'],
        'creado': _primero(d, 'CreateTime(create)', 'Fecha de creación (WO Creation date)')[:19],
        'dispatch': base['inicio'], 'arrive': str(d.get('arrive_time') or '').strip()[:19],
        'sla_hour': base['sla_hour'], 'categoria': _primero(d, 'Task Category(create)', 'Category'),
        'sla_status_original': base['sla_status_original'], 'objetivo': base['objetivo'],
        'sla_status': base['sla_status'], 'prioridad': base['prioridad'],
        'pausa': base['pausa'], 'sla_cobra': base['sla_cobra'],
    }


PAUSAS_INTEGRATEL = ('First', 'Second', 'Third', 'Fourth', 'Fifth')


def _fm_office(d):
    """Oficina/zona que atiende: Claro 'FM Office', Integratel 'Fm Office', Entel 'fm_office'; PEXT no la trae (usa Departamento)."""
    for campo in ('FM Office', 'Fm Office', 'fm_office', 'FM  Office Site', 'Departamento'):
        v = str(d.get(campo) or '').strip()
        if v:
            return v
    return ''


def _caso_integratel(d, clave, ahora):
    """Un ticket de Integratel (CM: Fault First Occur → First Complete; PM: Dispatch → Require Finish; PLM omitido)."""
    base = _calcular_sla('INTEGRATEL', d, clave, ahora)
    if not base:
        return None
    try:
        rechazos = int(float(str(d.get('Reject Counter') or '0').strip() or 0))
    except ValueError:
        rechazos = 0
    return {
        'ticket': str(d.get('Task Id') or clave), 'tipo': base['tipo'],
        'site': str(d.get('Site Id Name') or d.get('Site Id') or ''),
        'fm_office': _fm_office(d),
        'tecnico': str(d.get('Assign To Fme') or '').strip(),
        'tecnico_nombre': str(d.get('Assign To Fme Full Name') or '').strip().title(),
        'fme': str(d.get('Assign To Fme Full Name') or '').strip(),
        'estado_ticket': base['estado_ticket'], 'inicio': base['inicio'], 'fin': base['fin'],
        'cerrado': base['cerrado'], 'creado': _primero(d, 'Createtime', 'Create Time')[:19],
        'dispatch': base['inicio'], 'arrive': str(d.get('Arrive Time') or '').strip()[:19],
        'sla_hour': base['sla_hour'], 'categoria': str(d.get('Task Category') or '').strip(),
        'sla_status_original': base['sla_status_original'], 'objetivo': base['objetivo'],
        'sla_status': base['sla_status'], 'prioridad': base['prioridad'],
        'pausa': base['pausa'], 'sla_cobra': base['sla_cobra'], 'rechazos': rechazos,
    }


def _caso_pext(d, clave):
    """PEXT aún no tiene criterios de SLA; se usa solo para listar abiertos (K3)."""
    estado = _primero(d, 'Estado de la tarea (WO State)', 'Estado de la tarea')
    if 'cancel' in estado.lower():
        return None
    tipo = _tipo(d, clave)
    if not tipo or tipo == 'PLM':
        return None
    creado = _primero(d, 'Fecha de creación (WO Creation date)', 'Fecha de creacion')[:19]
    cerrado = bool(re.search(r'complet|close', estado.lower()))
    fin = _primero(d, 'Fecha y hora de WO a estado complete', 'Fecha y hora de WO a estado close')[:19] if cerrado else ''
    tecnico = _primero(d, 'Nombre de personal FLM asignado', 'TECNICO ASIGNADO')
    return {
        'ticket': _primero(d, 'Número de WO', 'Numero de WO') or clave, 'tipo': tipo,
        'site': _primero(d, 'Nombre de Site', 'Código Site'),
        'tecnico': tecnico, 'tecnico_nombre': '', 'fme': tecnico, 'estado_ticket': estado,
        'fm_office': _fm_office(d), 'creado': creado, 'inicio': creado, 'fin': fin,
        'cerrado': cerrado, 'dispatch': creado, 'arrive': '',
        'sla_hour': '', 'categoria': _primero(d, 'Tipo tarea', 'Category'),
        'sla_status_original': '', 'objetivo': None, 'sla_status': '',
        'prioridad': _primero(d, 'Fault Level', 'Prioridad del Site'), 'pausa': 0, 'sla_cobra': '',
    }


def _pausa_claro(inicio, limite, objetivo):
    ini, fin = _fecha(inicio), _fecha(limite)
    if not (ini and fin and objetivo):
        return 0
    return round(max(0.0, (fin - ini).total_seconds() / 60 - objetivo), 1)


_NOMBRES_CLARO = ('Create Operator ID', 'Create Operator', 'Assign To FME', 'Assign To FME Full Name')
_CAMPOS_ALERTAS = {
    'FLM - CLARO': (*_NOMBRES_CLARO, 'Task Status', 'Task Type', 'Ticket Id', 'Site Name', 'Dispatch Time',
                    'Arrive Time', 'Schedule Operator', 'SLA Hour', 'Require Finish Time', 'Task Category'),
    'FLM - ENTEL': ('Ticket Status', 'Estado de la tarea (WO State)', 'CorrectiveMaintenance_TaskStatus(schedule )',
                    'Operate Phase', 'Fault Level(create)', 'Fault Level', 'SLA Target Time', 'Closure Time',
                    'SLA Status', 'SubmitTime(complete)', 'complete_time',
                    'dispatch_time', 'Fecha de creación (WO Creation date)', 'Total SLA Pause Duration', 'Task Type',
                    'Ticket ID', 'Número de WO', 'Site Name(create)', 'Nombre de Site', 'assign_to_fme',
                    'Nombre de personal FLM asignado', 'TECNICO ASIGNADO', 'Task Category(create)', 'Category'),
    'FLM - INTEGRATEL': ('Task Status', 'Task Type', 'Task Id', 'Site Id Name', 'Site Id', 'Dispatch Time',
                         'Fault First Occur Time', 'Createtime', 'First Complete Time', 'Complete Time',
                         'Require Finish Time', 'Sla', 'Sla Status', 'SLA Status', 'Assign To Fme',
                         'Assign To Fme Full Name', 'Task Category', 'Reject Counter', 'Site Priority',
                         *(f'{n} {tipo} Time' for n in PAUSAS_INTEGRATEL for tipo in ('Pause', 'Resume'))),
}


def _filas_alertas(proyecto):
    """Trae campos de SLA abiertos y los nombres históricos que usa Claro."""
    crudo = NucleusData.data_json
    if db.session.get_bind().dialect.name == 'postgresql':
        version = db.session.connection().dialect.server_version_info
        if version < (16,):
            return NucleusData.query.filter_by(proyecto_id=proyecto.id).with_entities(NucleusData.key_value, crudo)
        documento = cast(case((func.pg_input_is_valid(crudo, 'jsonb'), crudo), else_='{}'), JSONB)
        campo = lambda clave: documento[clave].astext
        objeto = func.jsonb_build_object
    else:
        documento = case((func.json_valid(crudo) == 1, crudo), else_='{}')
        campo = lambda clave: func.json_extract(documento, f'$."{clave}"')
        objeto = func.json_object

    def limpio(clave):
        return func.trim(func.coalesce(campo(clave), ''), ' \t\n\r\v\f')

    estado = limpio('Task Status')
    nombre = proyecto.nombre
    if nombre == 'FLM - ENTEL':
        estado = func.coalesce(func.nullif(limpio('Ticket Status'), ''), limpio('Estado de la tarea (WO State)'))
        cerrado = or_(func.lower(estado).contains('complet'), func.lower(estado).contains('close'))
    else:
        cerrado = func.lower(estado).in_(('completed', 'closed'))
        if nombre == 'FLM - INTEGRATEL':
            cerrado = or_(cerrado, limpio('First Complete Time') != '')
    descartado = or_(cerrado, func.lower(estado).contains('cancel'))
    campos = _CAMPOS_ALERTAS[nombre]

    def proyeccion(claves):
        return objeto(*(parte for clave in claves for parte in (literal(clave), campo(clave))))

    consulta = NucleusData.query.filter_by(proyecto_id=proyecto.id)
    if nombre == 'FLM - CLARO':
        # Los tickets históricos pueden ser la única fuente del nombre de un técnico activo.
        datos = case((descartado, proyeccion(_NOMBRES_CLARO)), else_=proyeccion(campos))
        clave = case((descartado, None), else_=NucleusData.key_value)
    else:
        consulta = consulta.filter(~descartado)
        datos, clave = proyeccion(campos), NucleusData.key_value
    return consulta.with_entities(clave, datos)


def casos(proyecto, ahora=None, solo_alertas=False):
    """Casos del proyecto con lo necesario para el SLA (sin cancelados)."""
    from services.flm_excel import filas_si_activo
    filas_excel = filas_si_activo(proyecto.nombre)
    if filas_excel is not None:
        filas = ((d.get('_key'), d) for d in filas_excel)
    else:
        filas = (NucleusData.query.filter_by(proyecto_id=proyecto.id)
                 .with_entities(NucleusData.key_value, NucleusData.data_json))
        if solo_alertas:
            filas = _filas_alertas(proyecto)
    nombres, salida = {}, []
    es_entel = proyecto.nombre == 'FLM - ENTEL'
    es_integratel = proyecto.nombre == 'FLM - INTEGRATEL'
    es_pext = proyecto.nombre == 'FLM - PEXT'
    from datetime import datetime, timedelta
    ahora = ahora or (datetime.utcnow() - timedelta(hours=5))  # hora de Perú, como vienen las fechas
    cantidad, bytes_datos = 0, 0
    for clave, crudo in filas:
        if solo_alertas:
            cantidad += 1
            bytes_datos += len((crudo if isinstance(crudo, str) else json.dumps(crudo, ensure_ascii=False)).encode('utf-8'))
        try:
            d = crudo if isinstance(crudo, dict) else json.loads(crudo or '{}')
        except ValueError:
            continue
        if es_entel or es_integratel or es_pext:
            caso = (_caso_entel(d, clave, ahora) if es_entel else
                    _caso_integratel(d, clave, ahora) if es_integratel else _caso_pext(d, clave))
            if caso:
                salida.append(caso)
            continue
        # Nombre de cada código de técnico, tomado de las columnas que traen ambos.
        for codigo, nombre in ((d.get('Create Operator ID'), d.get('Create Operator')),
                               (d.get('Assign To FME'), d.get('Assign To FME Full Name'))):
            codigo, nombre = str(codigo or '').strip(), str(nombre or '').strip()
            if re.fullmatch(r'[A-Z]\d{5,}', codigo) and nombre and not re.fullmatch(r'[A-Z]\d{5,}', nombre):
                nombres.setdefault(codigo, nombre.title())
        if solo_alertas and clave is None:
            continue
        base = _calcular_sla('CLARO', d, clave, ahora)
        if not base:
            continue
        salida.append({
            'ticket': str(d.get('Ticket Id') or clave), 'tipo': base['tipo'], 'site': str(d.get('Site Name') or ''),
            'tecnico': str(d.get('Assign To FME') or d.get('Schedule Operator') or '').strip(),
            'tecnico_nombre': str(d.get('Assign To FME Full Name') or '').strip(),
            'estado_ticket': base['estado_ticket'], 'fm_office': _fm_office(d),
            'fme': str(d.get('Assign To FME Full Name') or '').strip(),
            'creado': str(d.get('Create Time') or '').strip()[:19],
            'inicio': base['inicio'], 'fin': base['fin'], 'cerrado': base['cerrado'],
            'dispatch': str(d.get('Dispatch Time') or '').strip()[:19], 'arrive': str(d.get('Arrive Time') or '').strip()[:19],
            'sla_hour': base['sla_hour'], 'categoria': str(d.get('Task Category') or '').strip(),
            'sla_status_original': base['sla_status_original'], 'objetivo': base['objetivo'],
            'sla_status': base['sla_status'], 'prioridad': base['prioridad'], 'pausa': base['pausa'],
        })
    for c in salida:
        c['tecnico_nombre'] = c.get('tecnico_nombre') or nombres.get(c['tecnico'], '')
    if solo_alertas:
        current_app.logger.info('SLA alertas: proyecto=%s filas=%d bytes_json=%d', proyecto.nombre, cantidad, bytes_datos)
    return salida


@bp.get('/sla/')
@login_required
def pagina():
    permitidos = _permitidos()
    if not permitidos:
        abort(403)
    return render_template('sla.html', proyectos=permitidos, con_criterios=sorted(CON_CRITERIOS),
                           proyectos_list=get_menu_proyectos(session.get('user_id'), session.get('rol')),
                           por_vencer={'porcentaje': POR_VENCER_PORCENTAJE, 'minutos': POR_VENCER_MINUTOS})


def renderizar_proyecto(clave, proyecto_id):
    """SLA de un solo proyecto, dentro del proyecto FLM (Tickets · Cuadrillas · Actividad · SLA)."""
    permitidos = [p for p in _permitidos() if p[0] == clave]
    if not permitidos:
        abort(403)
    return render_template('sla.html', proyectos=permitidos, con_criterios=sorted(CON_CRITERIOS),
                           proyectos_list=get_menu_proyectos(session.get('user_id'), session.get('rol')),
                           por_vencer={'porcentaje': POR_VENCER_PORCENTAJE, 'minutos': POR_VENCER_MINUTOS},
                           vista_operativa='sla', proyecto_vista_id=proyecto_id)


@bp.get('/api/sla/<familia>')
@login_required
def datos(familia):
    from services.flm_excel import actualizado_si_activo
    proyecto = next((p for p in _permitidos() if p[0] == familia.upper()), None)
    if not proyecto:
        abort(404)
    actualizado = actualizado_si_activo(proyecto[1])
    if proyecto[0] not in CON_CRITERIOS:
        modulo = Proyecto.query.filter_by(nombre=proyecto[1]).first()
        return jsonify(casos=casos(modulo) if modulo else [], pendiente=True, actualizado=actualizado)
    modulo = Proyecto.query.filter_by(nombre=proyecto[1]).first()
    if not modulo:
        return jsonify(casos=[], actualizado=actualizado)
    return jsonify(casos=casos(modulo), actualizado=actualizado)


# ── Alertas: casos por vencer, para avisar en todas las pantallas ──
_CACHE_ALERTAS = {}


def por_vencer(modulo, ahora=None):
    """Casos abiertos con poco tiempo (≤ 25 % del objetivo o ≤ 60 min), del más urgente al menos urgente."""
    from datetime import datetime, timedelta
    ahora = ahora or (datetime.utcnow() - timedelta(hours=5))  # hora de Perú, como vienen las fechas
    salida = []
    for c in casos(modulo, ahora=ahora, solo_alertas=True):
        if c['cerrado'] or not c['objetivo'] or not c['inicio']:
            continue
        try:
            inicio = datetime.strptime(c['inicio'][:19], '%Y-%m-%d %H:%M:%S')
        except ValueError:
            continue
        resto = c['objetivo'] - ((ahora - inicio).total_seconds() / 60 - c.get('pausa', 0))
        if 0 <= resto and (resto <= c['objetivo'] * POR_VENCER_PORCENTAJE or resto <= POR_VENCER_MINUTOS):
            salida.append({'ticket': c['ticket'], 'tipo': c['tipo'], 'site': c['site'], 'categoria': c.get('categoria', ''),
                           'tecnico': c['tecnico'], 'tecnico_nombre': c['tecnico_nombre'], 'resto': round(resto)})
    return sorted(salida, key=lambda x: x['resto'])


@bp.get('/api/sla/alertas')
@login_required
def alertas():
    """Casos por vencer de los proyectos FLM (con criterios) que el usuario puede ver. Se recalcula cada minuto."""
    import time
    resultado = []
    for clave, nombre_modulo, nombre, _color in _permitidos():
        if clave not in CON_CRITERIOS:
            continue
        guardado = _CACHE_ALERTAS.get(clave)
        if not guardado or time.time() - guardado[0] > 60:
            modulo = Proyecto.query.filter_by(nombre=nombre_modulo).first()
            guardado = (time.time(), por_vencer(modulo) if modulo else [])
            _CACHE_ALERTAS[clave] = guardado
        resultado += [{**c, 'proyecto': nombre} for c in guardado[1]]
    return jsonify(alertas=sorted(resultado, key=lambda x: x['resto']))
