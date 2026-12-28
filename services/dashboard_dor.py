"""Operación diaria CM (Claro, Integratel, Entel y PEXT): datos por ticket para el dashboard tipo "Daily Operation Report".

El servidor solo arma una fila liviana por ticket CM; los cálculos por día (SLA, backlog,
flujo, cierre desde el despacho, eficiencia, tiempos y causa raíz) se hacen en el navegador
para que los filtros respondan al instante.
"""
import re

from services.dashboard_claro import region
from services.dashboard_integratel import instante, normalizar
from services.sla_calculo import calcular as calcular_sla

_CERRADO = ('completed', 'closed', 'complete', 'close')
_CANCELADO = ('canceled', 'cancelled')

# Línea base del backlog por región (nivel aceptable de tickets abiertos al cierre del día).
LINEA_BASE = {'LIMA': 10, 'CENTRO': 24}
# Objetivo de Entel (horas) por Fault Level, igual que blueprints/sla.py (OBJETIVO_ENTEL).
OBJETIVO_ENTEL_HORAS = {'critica': 4, 'critical': 4, 'alta': 4, 'major': 4, 'media': 6, 'baja': 48, 'minor': 48, 'calidad': 720}
META_SLA = 95
META_EFICIENCIA = 2

# Familias de causa raíz (Root Cause de Claro). El orden importa: gana la primera que coincide.
FAMILIAS = (
    ('Sin causa registrada', r'^$|^DEFAULT ROOT CAUSE$'),
    ('Visita trunca', r'VISITA TRUNCA'),
    ('Falsa alarma o sin falla', r'FALSA ALARMA|ALARMA CLAREADA|NO REFLEJA ALARMA|PRUEBAS'),
    ('Baterías y autonomía', r'BATERIA|AUTONOMIA'),
    ('Corte de energía comercial', r'CORTE MAYOR|CORTE ENERGIA|^LMT$|NODO AFECTADO'),
    ('Grupo electrógeno', r'COMBUSTIBLE|ALTERNADOR|RADIADOR|ARRANCADOR|CONTROL GE|GRUPO'),
    ('Aire acondicionado', r'EVAPORADOR|COMPRESOR|AIRE|CONDENSADORA|VENTILADOR'),
    ('Transmisión y fibra', r'^DWDM|^MW-|^DEFINITIVA|^PROVISIONAL|JUMPER|TRANSCEIVER|CONECTOR|HERMETIZADO|FIBRA|EMPALME'),
    ('Radio y equipos de red', r'^RRU$|^BBU$|CONFIGURACION|ANTENA|TARJETA'),
    ('Equipos de energía', r'BREAKER|BREACKER|RECTIFICADOR|CONDENSADOR|CONTACTOR|VOLTAJE|UNIDAD CONTROL|^AVR$|CONTROL TTA|CESE AUTOMATICO'),
    ('Terceros, seguridad e infraestructura', r'TERCEROS|PROPIETARIO|PUERTA|ROBO|VANDALISMO|SEGURIDAD'),
)
_FAMILIAS_RE = [(nombre, re.compile(patron)) for nombre, patron in FAMILIAS]


def familia(causa):
    texto = re.sub(r'\s+', ' ', normalizar_texto(causa))
    for nombre, patron in _FAMILIAS_RE:
        if patron.search(texto):
            return nombre
    return 'Otras causas'


def normalizar_texto(valor):
    import unicodedata
    texto = unicodedata.normalize('NFKD', str(valor or '')).encode('ascii', 'ignore').decode()
    return texto.strip().upper()


def ultima_importacion(proyecto_id):
    """Fecha y hora (Perú) de la última importación del proyecto: el corte de los datos.

    Se guarda en AppConfig 'ultima_importacion' en cada importación; para lo importado antes
    de este cambio se usa el último registro del historial hecho por la importación."""
    import json
    from datetime import datetime, timedelta
    from sqlalchemy import func
    from models import AppConfig, HistorialCambios
    fecha, usuario = None, ''
    cfg = AppConfig.query.filter_by(proyecto_id=proyecto_id, clave='ultima_importacion').first()
    if cfg and cfg.valor:
        try:
            dato = json.loads(cfg.valor)
            fecha, usuario = datetime.fromisoformat(dato.get('fecha')), dato.get('usuario') or ''
        except (ValueError, TypeError):
            fecha = None
    if fecha is None:
        fecha = HistorialCambios.query.with_entities(func.max(HistorialCambios.fecha)).filter_by(proyecto_id=proyecto_id, username='IMPORT').scalar()
    if fecha is None:
        return None
    lima = fecha - timedelta(hours=5)  # se guarda en UTC
    return {'texto': lima.strftime('%d/%m/%Y %H:%M'), 'usuario': usuario}


# Columnas de cada proyecto (se toma la primera que tenga dato). El técnico es siempre el NOMBRE completo.
CAMPOS = {
    'CLARO': {
        'titulo': 'FLM - Claro', 'id': ('Ticket Id',), 'tipo': ('Task Type',), 'estado': ('Task Status',),
        'creado': ('Create Time',), 'despacho': ('Dispatch Time',), 'llegada': ('Arrive Time',), 'cierre': ('Complete Time',),
        'cancelacion': ('Cancel Time', '_fecha_cancel_reject', 'FECHA CAMBIO ESTADO'),
        'sla': ('SLA Status',), 'oficina': ('FM Office', 'FM  Office Site'), 'contrata': ('FME Contractor',),
        'tecnico': ('Assign To FME Full Name',), 'rm': (), 'site': ('Site ID', 'Site Name'),
        'causa': ('Root Cause',), 'familia': None, 'parada': ('Suspend State', 'suspend'),
        'etiquetas': {'oficina': 'FM Office', 'rm': '', 'causa': 'Root Cause', 'familia': 'familias de causa (agrupadas desde Root Cause)'},
    },
    'INTEGRATEL': {
        'titulo': 'FLM - Integratel', 'id': ('Task Id',), 'tipo': ('Task Type',), 'estado': ('Task Status',),
        'creado': ('Createtime', 'Create Time'), 'despacho': ('Dispatch Time',), 'llegada': ('Arrive Time',),
        # El SLA termina en el primer cierre (si lo reabren no cuenta).
        'cierre': ('First Complete Time', 'Complete Time'), 'cancelacion': ('Cancel Time', 'FECHA CAMBIO ESTADO'),
        'sla': ('Sla Status', 'SLA Status'), 'oficina': ('Fm Office',), 'contrata': ('FME contrator', 'Company Supply'),
        'tecnico': ('Assign To Fme Full Name',), 'rm': (), 'site': ('Site Id', 'Site Id Name'),
        'causa': ('Com Fault Cause',), 'familia': ('Com Fault Speciality',), 'parada': ('Suspend State', 'suspend'),
        'etiquetas': {'oficina': 'Fm Office', 'rm': '', 'causa': 'Com Fault Cause', 'familia': 'especialidad de la falla (Com Fault Speciality)'},
    },
    'ENTEL': {
        # Primero las columnas en inglés (export por Ticket ID) y luego las del formato en
        # español (WOs All Entel.xlsx, clave Número de WO): sirve para registros de ambos.
        'titulo': 'FLM - Entel', 'id': ('Task ID(create)', 'id', 'Ticket ID', 'Número de WO'), 'tipo': (),
        'estado': ('Ticket Status', 'Estado de la tarea (WO State)'),
        'creado': ('CreateTime(create)', 'Fecha de creación (WO Creation date)'),
        'despacho': ('dispatch_time', 'Fecha de creación (WO Creation date)'), 'llegada': ('arrive_time',),
        # El cierre oficial de Entel es Closure Time; se conservan los respaldos antiguos.
        'cierre': ('Closure Time', 'SubmitTime(complete)', 'complete_time', 'Fecha y hora de WO a estado complete',
                   'Fecha y hora de WO a estado close', 'Hora de Cierre del TT'),
        'cancelacion': ('Cancel Time', 'Fecha y hora de cancelación de WO', 'FECHA CAMBIO ESTADO'), 'sla': ('SLA Status',),
        'oficina': ('fm_office', 'Departamento'), 'contrata': ('Contractor', 'CONTRATA'),
        'tecnico': ('assign_to_fme', 'Nombre de personal FLM asignado', 'TECNICO ASIGNADO'), 'rm': ('Region Manager(create)', 'O&M asignado'),
        'site': ('Site ID(create)', 'Código Site', 'Nombre de Site'),
        'causa': ('Task Subcategory(create)', 'Causa raíz'), 'familia': ('Task Category(create)', 'Tipo tarea'),
        'parada': (('SLA Paused', 'yes'), ('Estado suspendido', 'yes')), 'objetivo_nivel': ('Fault Level(create)', 'Fault Level'),
        'etiquetas': {'oficina': 'FM Office', 'rm': 'Regional Manager', 'causa': 'Task Subcategory', 'familia': 'categoría de la tarea (Task Category)'},
    },
    'PEXT': {
        'titulo': 'FLM - PEXT', 'id': ('Número de WO', 'Numero de WO'), 'tipo': (), 'estado': ('Estado de la tarea (WO State)', 'Estado de la tarea'),
        'creado': ('Fecha de creación (WO Creation date)', 'Fecha de creacion'), 'despacho': ('Fecha de creación (WO Creation date)', 'Fecha de creacion'),
        'llegada': (), 'cierre': ('Fecha y hora de WO a estado complete', 'Fecha y hora de WO a estado close'),
        'cancelacion': ('Fecha y hora de cancelación de WO', 'FECHA CAMBIO ESTADO'), 'sla': (), 'oficina': ('Departamento',),
        'contrata': ('CONTRATA',), 'tecnico': ('Nombre de personal FLM asignado', 'TECNICO ASIGNADO'), 'rm': ('O&M asignado',),
        'site': ('Código Site', 'Nombre de Site'), 'causa': ('Causa raíz', 'Causa raiz'), 'familia': ('Tipo tarea',),
        'parada': ('Estado suspendido', 'yes'), 'objetivo_horas': ('Hrs Respuesta',),
        'etiquetas': {'oficina': 'Departamento', 'rm': 'O&M asignado', 'causa': 'Causa raíz', 'familia': 'tipo de tarea'},
    },
}


def _region(operador, oficina):
    texto = normalizar_texto(oficina)
    if operador == 'PEXT':  # por departamento: Lima/Callao y el resto
        return 'LIMA' if texto in ('LIMA', 'CALLAO') else 'PROVINCIAS' if texto else 'Sin región'
    return region(oficina)


def _horas(texto):
    m = re.search(r'(\d+(?:[.,]\d+)?)', str(texto or ''))
    return float(m[1].replace(',', '.')) if m else None


def indicadores(registros, operador='CLARO', dataper=None):
    """dataper (solo Claro): filas de Dataper para saber el supervisor de cada técnico y la plantilla."""
    cfg = CAMPOS[operador]
    rows = []
    claro = operador == 'CLARO'
    cruce, plantilla, supervisores = None, 0, {}
    if claro and dataper is not None:
        from services.operaciones import Cruce, es_tecnico, personas_dataper
        filas_dp = list(dataper)
        personas = personas_dataper(filas_dp)
        cruce = Cruce(personas, {})
        supervisores = {str(d.get('DOCUMENTO') or d.get('_key') or '').strip(): ' '.join(str(d.get('SUPERVISOR') or '').upper().split()) for d in filas_dp}
        plantilla = sum(1 for p in personas if p['proyecto'].upper() == 'FLM - CLARO' and es_tecnico(p['cargo']))
    cache_sup = {}

    def supervisor_de(tecnico):
        if cruce is None or not tecnico or tecnico == 'Sin técnico':
            return ''
        if tecnico not in cache_sup:
            persona, _ = cruce.buscar(tecnico)
            cache_sup[tecnico] = (supervisores.get(persona['documento']) or 'Sin supervisor') if persona else 'No está en Dataper'
        return cache_sup[tecnico]
    for raw in registros:
        d = {normalizar(k): v for k, v in raw.items()}

        def text(clave):
            return next((str(d[normalizar(k)]).strip() for k in cfg.get(clave) or () if str(d.get(normalizar(k)) or '').strip()), '')

        ticket = text('id')
        tipo = (text('tipo') or ticket.split('-')[0]).upper()
        if not ticket or tipo != 'CM':
            continue
        estado = text('estado').casefold()
        cancelado = estado in _CANCELADO or estado == 'cancel'
        primer_cierre = operador == 'INTEGRATEL' and bool(str(d.get(normalizar('First Complete Time')) or '').strip())
        creado, despacho = instante(text('creado')), instante(text('despacho'))
        sla_txt = text('sla')
        sla = True if sla_txt.casefold() == 'normal' else False if sla_txt.casefold() in ('sla_violation', 'milestone_broken') else None
        calculo = None
        if operador in ('CLARO', 'INTEGRATEL', 'ENTEL') and not cancelado:
            calculo = calcular_sla(operador, raw, ticket)
            if calculo:
                sla_txt = str(calculo.get('sla_status') or sla_txt)
                sla = True if sla_txt.casefold() == 'normal' else False if sla_txt.casefold() in ('sla_violation', 'milestone_broken') else sla
        completado = ((calculo['cerrado'] if calculo else (estado in _CERRADO or primer_cierre))) and not cancelado
        cierre = instante(calculo['fin']) if calculo and completado and calculo.get('fin') else (
            instante(text('cierre')) if completado and operador == 'PEXT' else None)
        if operador == 'PEXT' and completado and creado and cierre:
            # PEXT no trae SLA Status: cumple si se completó dentro de las horas de respuesta (Hrs Respuesta).
            objetivo = _horas(text('objetivo_horas'))
            if objetivo:
                from datetime import datetime
                usado = (datetime.fromisoformat(cierre) - datetime.fromisoformat(creado)).total_seconds() / 3600
                sla, sla_txt = usado <= objetivo, ('normal' if usado <= objetivo else 'sla_violation')
        oficina = text('oficina') or 'Sin oficina'
        causa = text('causa')
        # 'parada' es (campo, valor) o, para Entel, varias opciones ((campo, valor), ...).
        paradas = cfg['parada'] if isinstance(cfg['parada'][0], tuple) else (cfg['parada'],)
        en_parada = any(str(d.get(normalizar(c)) or '').strip().casefold() == v for c, v in paradas)
        fam = (text('familia') or 'Sin dato') if cfg['familia'] else familia(causa)
        rows.append({
            'id': ticket, 'site': text('site'),
            'oficina': oficina, 'region': _region(operador, oficina), 'contrata': text('contrata') or 'Sin contrata',
            'tecnico': text('tecnico') or 'Sin técnico', 'rm': text('rm'),
            'estado': estado, 'completado': completado, 'cancelado': cancelado,
            'creado': creado, 'despacho': despacho, 'llegada': instante(text('llegada')), 'cierre': cierre,
            # Si no trae fecha de cancelación se usa la del despacho para ubicarla en el tiempo.
            'cancelacion': (instante(text('cancelacion')) or despacho) if cancelado else None,
            'sla': sla, 'sla_texto': sla_txt,
            'parada': en_parada,
            'causa': causa or '(sin causa)', 'familia': fam,
        })
        if claro:
            # Detalle extra de Claro: zona (de la FM Office), supervisor del técnico (Dataper),
            # ticket hijo (nace de otro CM: associateorderid CM-…) y parada retirada (Suspend State recover).
            from services.operaciones import zona as zona_de
            asociado = str(d.get(normalizar('associateorderid')) or '').strip().upper()
            rows[-1].update(zona=zona_de(oficina) or 'Sin zona', supervisor=supervisor_de(rows[-1]['tecnico']),
                            hijo=asociado.startswith('CM-'),
                            recover=str(d.get(normalizar('Suspend State')) or '').strip().casefold() == 'recover')
    fechas = [r[k][:10] for r in rows for k in ('creado', 'despacho', 'cierre') if r[k]]
    return {'rows': rows, 'total': len(rows), 'hasta': max(fechas, default=''), 'operador': operador, 'titulo': cfg['titulo'],
            'etiquetas': cfg['etiquetas'], 'con_rm': any(r['rm'] for r in rows), 'con_sla': any(r['sla'] is not None for r in rows),
            'linea_base': LINEA_BASE if operador == 'CLARO' else {}, 'meta_sla': META_SLA, 'meta_eficiencia': META_EFICIENCIA,
            'resumen_familias': operador == 'CLARO', 'detalle_claro': claro, 'plantilla': plantilla}
