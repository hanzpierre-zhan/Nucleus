"""Datos para los dashboards dedicados de cada módulo del grupo Gestión."""
import json
from collections import Counter, defaultdict
from decimal import Decimal

PALETA = ['#2563eb', '#f08a1c', '#16a34a', '#7c3aed', '#0891b2',
          '#dc2626', '#64748b', '#ca8a04', '#0e7490', '#be185d']


def _num(valor):
    try:
        if isinstance(valor, Decimal):
            return float(valor)
        return float(str(valor or '0').replace(',', '').strip())
    except (TypeError, ValueError):
        return 0.0


def _soles(valor):
    return 'S/ {:,.2f}'.format(_num(valor))


def _kpi(label, valor, detalle='', icono='fa-chart-simple', color=None):
    return {'label': label, 'valor': str(valor), 'detalle': detalle,
            'icono': icono, 'color': color or PALETA[0]}


def _bloque_dona(titulo, detalle, items):
    items = [i for i in items if i.get('valor', 0) > 0]
    total = sum(i['valor'] for i in items)
    acum = 0.0
    segmentos = []
    for idx, item in enumerate(items):
        color = item.get('color') or PALETA[idx % len(PALETA)]
        item['color'] = color
        item['pct'] = round(item['valor'] / total * 100, 1) if total else 0.0
        ini = acum / total * 100 if total else 0
        acum += item['valor']
        fin = acum / total * 100 if total else 0
        segmentos.append('%s %.2f%% %.2f%%' % (color, ini, fin))
    gradiente = 'conic-gradient(' + ', '.join(segmentos) + ')' if segmentos else 'conic-gradient(#e5e7eb 0% 100%)'
    return {'titulo': titulo, 'detalle': detalle, 'tipo': 'dona', 'items': items,
            'gradiente': gradiente, 'total': total}


def _bloque_barras(titulo, detalle, items):
    items = [i for i in items if i.get('valor', 0) > 0]
    maximo = max((i['valor'] for i in items), default=0)
    for idx, item in enumerate(items):
        item['color'] = item.get('color') or PALETA[idx % len(PALETA)]
        item['pct'] = round(item['valor'] / maximo * 100, 1) if maximo else 0
    return {'titulo': titulo, 'detalle': detalle, 'tipo': 'barras', 'items': items, 'maximo': maximo}


def _agrupar(filas, campo, monto='monto'):
    conteo = Counter()
    montos = defaultdict(float)
    for fila in filas:
        clave = str(fila.get(campo) or '').strip() or 'Sin dato'
        conteo[clave] += 1
        montos[clave] += _num(fila.get(monto))
    return sorted(((k, conteo[k], montos[k]) for k in conteo), key=lambda x: (-x[1], x[0]))


def _bloque_por_grupo(titulo, detalle, filas, campo):
    items = [{'label': nombre, 'valor': n, 'texto': '%d · %s' % (n, _soles(monto))}
             for nombre, n, monto in _agrupar(filas, campo)[:10]]
    return _bloque_barras(titulo, detalle, items)


def _datos_cotizaciones():
    from blueprints.cot_new import _filas
    _, filas = _filas()
    etapas = [('registro', 'Cotización', '#f08a1c'), ('cliente', 'Pdt. Aprobación', '#f59e0b'),
              ('aprobados', 'Aprobadas', '#16a34a'), ('cancelado', 'Anuladas', '#94a3b8')]
    mapa = {c: (n, color) for c, n, color in etapas}
    filas = [f for f in filas if f.get('pestana_cot') in mapa]
    conteo = Counter(f.get('pestana_cot') for f in filas)
    montos = defaultdict(float)
    for f in filas:
        montos[f.get('pestana_cot')] += _num(f.get('monto'))
    total = len(filas)
    monto_total = sum(_num(f.get('monto')) for f in filas)
    aprobadas = conteo.get('aprobados', 0)
    pct_aprob = round(aprobadas * 100 / total, 1) if total else 0
    pendientes_ws = sum(1 for f in filas if 'pendientes' in (f.get('pestanas') or []))
    kpis = [
        _kpi('Total cotizaciones', total, _soles(monto_total), 'fa-file-invoice-dollar', '#2563eb'),
        _kpi('Aprobadas', aprobadas, '%s%% del total · %s' % (pct_aprob, _soles(montos.get('aprobados'))),
             'fa-circle-check', '#16a34a'),
        _kpi('Pdt. aprobación', conteo.get('cliente', 0), _soles(montos.get('cliente')),
             'fa-hourglass-half', '#f59e0b'),
        _kpi('En registro', conteo.get('registro', 0), _soles(montos.get('registro')),
             'fa-pen-to-square', '#f08a1c'),
        _kpi('Anuladas', conteo.get('cancelado', 0), _soles(montos.get('cancelado')),
             'fa-ban', '#94a3b8'),
        _kpi('Pendientes WO / Site', pendientes_ws, 'requieren completar datos', 'fa-triangle-exclamation', '#dc2626'),
    ]
    dona = _bloque_dona('Cotizaciones por etapa', 'Distribución del módulo Cotizaciones',
                        [{'label': mapa[c][0], 'valor': conteo.get(c, 0), 'color': mapa[c][1],
                          'texto': '%d · %s' % (conteo.get(c, 0), _soles(montos.get(c)))} for c, _, _ in etapas])
    monto_barras = _bloque_barras('Monto por etapa', 'Importe cotizado según la etapa actual',
                                  [{'label': mapa[c][0], 'valor': montos.get(c, 0), 'color': mapa[c][1],
                                    'texto': _soles(montos.get(c))} for c, _, _ in etapas])
    return {
        'modulo': 'cotizaciones', 'titulo': 'Dash de Cotizaciones',
        'subtitulo': 'Cotizaciones registradas, aprobadas, pendientes y anuladas.',
        'icono': 'fa-file-invoice-dollar', 'kpis': kpis,
        'bloques': [dona, monto_barras, _bloque_por_grupo('Cotizaciones por cliente', 'Cuántas hay por cliente / proyecto', filas, 'familia')],
    }


def _filas_proveedor():
    from blueprints.cot_new import _filas
    _, filas = _filas()
    etapas = {'proveedor', 'oc', 'atendido', 'cancelado'}
    return [f for f in filas if f.get('pestana_proveedor') in etapas]


def _datos_proveedor():
    filas = _filas_proveedor()
    etapas = [('proveedor', 'Pendiente', '#f08a1c'), ('oc', 'OC / factura', '#0e7490'),
              ('atendido', 'Atendido', '#16a34a'), ('cancelado', 'Anulado', '#94a3b8')]
    mapa = {c: (n, color) for c, n, color in etapas}
    conteo = Counter(f.get('pestana_proveedor') for f in filas)
    montos = defaultdict(float)
    for f in filas:
        montos[f.get('pestana_proveedor')] += _num(f.get('monto'))
    con_voucher = [f for f in filas if str(f.get('FECHA PAGO') or '').strip()]
    con_oc = [f for f in filas if str(f.get('NUMERO OC PROVEEDOR') or '').strip()]
    con_factura = [f for f in filas if str(f.get('NUMERO FACTURA PROVEEDOR') or '').strip()]
    docs_ok = [f for f in filas if f.get('documentos_ok')]
    total = len(filas)
    monto_total = sum(_num(f.get('monto')) for f in filas)
    pendientes = conteo.get('proveedor', 0)
    kpis = [
        _kpi('Total proveedor', total, _soles(monto_total), 'fa-file-invoice', '#7c3aed'),
        _kpi('Pendientes', pendientes, _soles(montos.get('proveedor')), 'fa-hourglass-half', '#f08a1c'),
        _kpi('Con voucher', len(con_voucher), _soles(sum(_num(f.get('monto')) for f in con_voucher)),
             'fa-money-check-dollar', '#2563eb'),
        _kpi('Con OC', len(con_oc), 'orden de compra registrada', 'fa-file-circle-check', '#0e7490'),
        _kpi('Con factura', len(con_factura), 'factura del proveedor registrada', 'fa-file-invoice-dollar', '#0891b2'),
        _kpi('Atendidos', conteo.get('atendido', 0), '%d con documentos completos' % len(docs_ok),
             'fa-circle-check', '#16a34a'),
    ]
    dona = _bloque_dona('Proveedor por etapa', 'Estado actual de los casos de Proveedor',
                        [{'label': mapa[c][0], 'valor': conteo.get(c, 0), 'color': mapa[c][1],
                          'texto': '%d · %s' % (conteo.get(c, 0), _soles(montos.get(c)))} for c, _, _ in etapas])
    docs = _bloque_barras('Documentos del proveedor', 'Cuántos casos tienen cada documento',
                          [{'label': 'Pendiente de pago', 'valor': pendientes, 'color': '#f08a1c', 'texto': str(pendientes)},
                           {'label': 'Con voucher', 'valor': len(con_voucher), 'color': '#2563eb', 'texto': str(len(con_voucher))},
                           {'label': 'Con OC', 'valor': len(con_oc), 'color': '#0e7490', 'texto': str(len(con_oc))},
                           {'label': 'Con factura', 'valor': len(con_factura), 'color': '#0891b2', 'texto': str(len(con_factura))},
                           {'label': 'Documentos completos', 'valor': len(docs_ok), 'color': '#16a34a', 'texto': str(len(docs_ok))}])
    return {
        'modulo': 'proveedor', 'titulo': 'Dash de Proveedor',
        'subtitulo': 'Casos del proveedor: pendientes, con voucher, con OC y atendidos.',
        'icono': 'fa-file-invoice', 'kpis': kpis,
        'bloques': [dona, docs, _bloque_por_grupo('Proveedor por cliente', 'Cuántos casos hay por cliente / proyecto', filas, 'familia')],
    }


def _datos_compras():
    from blueprints.cot_new import _filas
    _, filas = _filas()
    filas = [f for f in filas if f.get('pestana_compras') in ('compras', 'cancelado')]
    activas = [f for f in filas if f.get('pestana_compras') == 'compras']
    anuladas = [f for f in filas if f.get('pestana_compras') == 'cancelado']
    total = len(filas)
    monto_total = sum(_num(f.get('monto')) for f in filas)
    monto_activo = sum(_num(f.get('monto')) for f in activas)
    kpis = [
        _kpi('Total compras', total, _soles(monto_total), 'fa-cart-shopping', '#0891b2'),
        _kpi('Activas', len(activas), _soles(monto_activo), 'fa-boxes-packing', '#16a34a'),
        _kpi('Anuladas', len(anuladas), _soles(sum(_num(f.get('monto')) for f in anuladas)),
             'fa-ban', '#94a3b8'),
        _kpi('Ticket promedio', _soles(monto_activo / len(activas) if activas else 0), 'por compra activa',
             'fa-calculator', '#2563eb'),
    ]
    dona = _bloque_dona('Compras por estado', 'Casos que están en el módulo Compras',
                        [{'label': 'Activas', 'valor': len(activas), 'color': '#0891b2', 'texto': str(len(activas))},
                         {'label': 'Anuladas', 'valor': len(anuladas), 'color': '#94a3b8', 'texto': str(len(anuladas))}])
    return {
        'modulo': 'compras', 'titulo': 'Dash de Compras',
        'subtitulo': 'Compras activas, anuladas y su importe.',
        'icono': 'fa-cart-shopping', 'kpis': kpis,
        'bloques': [dona, _bloque_por_grupo('Compras por cliente', 'Cuántas compras hay por cliente / proyecto', filas, 'familia')],
    }


def datos_caja_chica(proyectos=None):
    from sqlalchemy.orm import selectinload
    from models import CajaChicaSolicitud
    from services import caja_chica as cc
    consulta = (CajaChicaSolicitud.query
                .options(selectinload(CajaChicaSolicitud.items))
                .filter(CajaChicaSolicitud.estado != 'ELIMINADO'))
    if proyectos is not None:
        consulta = consulta.filter(CajaChicaSolicitud.proyecto.in_(list(proyectos) or ['']))
    solicitudes = consulta.all()
    etapas = [('validacion', 'Validación', '#3b82f6'), ('deposito', 'Depósito', '#16a34a'),
              ('por_rendir', 'Por rendir', '#f08a1c'), ('revision', 'Revisión', '#eab308'),
              ('sustento', 'Sustentado', '#7c3aed'), ('archivado', 'Archivado', '#0891b2'),
              ('anuladas', 'Anuladas', '#64748b')]
    mapa = {c: (n, color) for c, n, color in etapas}
    conteo = Counter()
    montos = defaultdict(float)
    for sol in solicitudes:
        try:
            por_etapa = cc.montos_etapa(sol)
        except Exception:
            por_etapa = {}
        if not por_etapa:
            por_etapa = {'anuladas' if sol.estado == 'ANULADO' else 'validacion': sol.total}
        for clave, monto in por_etapa.items():
            if clave in mapa:
                conteo[clave] += 1
                montos[clave] += _num(monto)
    total = len(solicitudes)
    monto_total = sum(_num(s.total) for s in solicitudes)
    origen = Counter('Oficina' if str(s.documento or '').startswith('USR-') else 'Campo' for s in solicitudes)
    kpis = [
        _kpi('Total solicitudes', total, _soles(monto_total), 'fa-cash-register', '#2563eb'),
        _kpi('Por validar', conteo.get('validacion', 0), _soles(montos.get('validacion')),
             'fa-clipboard-check', '#3b82f6'),
        _kpi('En depósito', conteo.get('deposito', 0), _soles(montos.get('deposito')),
             'fa-building-columns', '#16a34a'),
        _kpi('Por rendir', conteo.get('por_rendir', 0), _soles(montos.get('por_rendir')),
             'fa-receipt', '#f08a1c'),
        _kpi('Archivadas', conteo.get('archivado', 0), _soles(montos.get('archivado')),
             'fa-box-archive', '#0891b2'),
        _kpi('Anuladas', conteo.get('anuladas', 0), _soles(montos.get('anuladas')),
             'fa-ban', '#64748b'),
    ]
    dona = _bloque_dona('Solicitudes por etapa', 'Distribución de Caja Chica según la etapa actual',
                        [{'label': mapa[c][0], 'valor': conteo.get(c, 0), 'color': mapa[c][1],
                          'texto': '%d · %s' % (conteo.get(c, 0), _soles(montos.get(c)))} for c, _, _ in etapas])
    montos_barras = _bloque_barras('Monto por etapa', 'Importe solicitado en cada etapa',
                                   [{'label': mapa[c][0], 'valor': montos.get(c, 0), 'color': mapa[c][1],
                                     'texto': _soles(montos.get(c))} for c, _, _ in etapas])
    por_proyecto = _bloque_barras('Solicitudes por proyecto', 'Cuántas solicitudes hay por proyecto',
                                  [{'label': nombre, 'valor': n, 'texto': '%d · %s' % (n, _soles(monto))}
                                   for nombre, n, monto in
                                   sorted(_agrupar([{'proyecto': s.proyecto, 'monto': s.total} for s in solicitudes], 'proyecto'),
                                          key=lambda x: (-x[1], x[0]))[:10]])
    origen_bloque = _bloque_barras('Origen de la solicitud', 'Solicitudes creadas en campo u oficina',
                                   [{'label': k, 'valor': v, 'texto': str(v)} for k, v in origen.most_common()])
    return {
        'modulo': 'caja_chica', 'titulo': 'Dash de Caja Chica',
        'subtitulo': 'Solicitudes, montos y avance por etapa de Caja Chica.',
        'icono': 'fa-cash-register', 'kpis': kpis,
        'bloques': [dona, montos_barras, por_proyecto, origen_bloque],
    }


def _datos_operaciones_generico(modulo):
    from services import operaciones_modulo as op
    if modulo == 'documentacion':
        filas = op.listar_operaciones('documentacion')
        estados = [
            ('en_proceso', 'En proceso', '#2563eb', {'pdt_programar', 'en_ejecucion'}),
            ('por_documentar', 'Por documentar', '#0891b2', {'culminado'}),
            ('documentado', 'Documentado', '#16a34a', {'documentado'}),
        ]
        def clave_etapa(estado):
            for clave, _, _, estados_set in estados:
                if estado in estados_set:
                    return clave
            return ''
        titulo = 'Dash de Documentación'
        subtitulo = 'Casos en proceso, por documentar y ya documentados.'
        icono = 'fa-folder-open'
    else:
        filas = op.listar_operaciones('operaciones')
        estados = [
            ('pdt_programar', 'Pdt. Programar', '#f08a1c', {'pdt_programar'}),
            ('en_ejecucion', 'En ejecución', '#2563eb', {'en_ejecucion'}),
            ('culminado', 'Culminado', '#0891b2', {'culminado'}),
            ('documentado', 'Documentado', '#16a34a', {'documentado'}),
            ('extorno', 'Extorno', '#b91c1c', {'extorno'}),
        ]
        def clave_etapa(estado):
            for clave, _, _, estados_set in estados:
                if estado in estados_set:
                    return clave
            return ''
        titulo = 'Dash de Operaciones'
        subtitulo = 'Casos aprobados por etapa operativa y su importe.'
        icono = 'fa-screwdriver-wrench'
    mapa = {c: (n, color) for c, n, color, _ in estados}
    conteo = Counter()
    montos = defaultdict(float)
    filas_por_grupo = []
    for fila in filas:
        clave = clave_etapa(fila.get('estado') or '')
        if clave not in mapa:
            continue
        conteo[clave] += 1
        monto = _num(fila.get('monto'))
        montos[clave] += monto
        filas_por_grupo.append({'familia': fila.get('cliente') or fila.get('cliente_nombre') or 'Sin dato', 'monto': monto})
    total = sum(conteo.values())
    monto_total = sum(montos.values())
    if modulo == 'documentacion':
        kpis = [
            _kpi('Total casos', total, _soles(monto_total), icono, '#2563eb'),
            _kpi('En proceso', conteo.get('en_proceso', 0), _soles(montos.get('en_proceso')),
                 'fa-person-digging', '#2563eb'),
            _kpi('Por documentar', conteo.get('por_documentar', 0), _soles(montos.get('por_documentar')),
                 'fa-file-pen', '#0891b2'),
            _kpi('Documentado', conteo.get('documentado', 0), _soles(montos.get('documentado')),
                 'fa-file-image', '#16a34a'),
        ]
    else:
        kpis = [
            _kpi('Total casos', total, _soles(monto_total), icono, '#2563eb'),
            _kpi('Pdt. programar', conteo.get('pdt_programar', 0), _soles(montos.get('pdt_programar')),
                 'fa-calendar-plus', '#f08a1c'),
            _kpi('En ejecución', conteo.get('en_ejecucion', 0), _soles(montos.get('en_ejecucion')),
                 'fa-person-digging', '#2563eb'),
            _kpi('Culminados', conteo.get('culminado', 0), _soles(montos.get('culminado')),
                 'fa-flag-checkered', '#0891b2'),
            _kpi('Documentados', conteo.get('documentado', 0), _soles(montos.get('documentado')),
                 'fa-file-image', '#16a34a'),
            _kpi('Extorno', conteo.get('extorno', 0), _soles(montos.get('extorno')),
                 'fa-rotate-left', '#b91c1c'),
        ]
    dona = _bloque_dona('Casos por etapa', 'Distribución según el estado actual',
                        [{'label': mapa[c][0], 'valor': conteo.get(c, 0), 'color': mapa[c][1],
                          'texto': '%d · %s' % (conteo.get(c, 0), _soles(montos.get(c)))} for c, _, _, _ in estados])
    montos_barras = _bloque_barras('Monto por etapa', 'Importe de los casos en cada etapa',
                                   [{'label': mapa[c][0], 'valor': montos.get(c, 0), 'color': mapa[c][1],
                                     'texto': _soles(montos.get(c))} for c, _, _, _ in estados])
    return {
        'modulo': modulo, 'titulo': titulo, 'subtitulo': subtitulo, 'icono': icono,
        'kpis': kpis,
        'bloques': [dona, montos_barras,
                    _bloque_por_grupo('Casos por cliente', 'Cuántos casos hay por cliente / proyecto', filas_por_grupo, 'familia')],
    }


def datos_flm(operador, nombre_proyecto=''):
    """Dashboard del proyecto FLM (Claro, Entel, Integratel o PEXT)."""
    from services.flm_excel import filas_si_activo
    operador = str(operador or '').strip().lower()
    nombre_proyecto = str(nombre_proyecto or ('FLM - ' + operador.upper())).strip()
    filas = filas_si_activo(nombre_proyecto)
    if not filas:
        from models import NucleusData, Proyecto
        proyecto = Proyecto.query.filter_by(nombre=nombre_proyecto).first()
        filas = []
        if proyecto:
            for key, crudo in (NucleusData.query.filter_by(proyecto_id=proyecto.id)
                               .with_entities(NucleusData.key_value, NucleusData.data_json)
                               .order_by(NucleusData.id.desc()).limit(5000)):
                try:
                    datos = json.loads(crudo or '{}')
                except (TypeError, ValueError):
                    continue
                if isinstance(datos, dict):
                    datos.setdefault('_key', key)
                    filas.append(datos)
    filas = [f for f in (filas or []) if isinstance(f, dict)]
    def campo(d, *nombres):
        for nombre in nombres:
            valor = str(d.get(nombre) or '').strip()
            if valor:
                return valor
        return ''
    estados = Counter()
    tipos = Counter()
    oficinas = Counter()
    tecnicos = Counter()
    sitios = set()
    for fila in filas:
        estado = campo(fila, 'Task Status', 'Ticket Status', 'Estado de la tarea (WO State)',
                       'Estado de la tarea', 'CorrectiveMaintenance_TaskStatus(schedule )',
                       'estado_ticket', 'Estado') or 'Sin estado'
        estados[estado] += 1
        tipos[campo(fila, 'Task Type', 'Tipo tarea', 'Tipo WO', 'tipo') or 'Sin tipo'] += 1
        oficinas[campo(fila, 'FM  Office Site', 'FM Office Site', 'Fm Office', 'fm_office',
                       'Departamento', 'DEPARTAMENTO', 'Region') or 'Sin oficina'] += 1
        tecnicos[campo(fila, 'Assign To FME Full Name', 'Assign To Fme Full Name', 'assign_to_fme',
                       'Nombre de personal FLM asignado', 'TECNICO ASIGNADO', 'Técnico') or 'Sin técnico'] += 1
        sitio = campo(fila, 'Site Name', 'Site Name(create)', 'Site Name(create_site_name)',
                      'Site Id Name', 'Nombre de Site', 'Site ID', 'site')
        if sitio:
            sitios.add(sitio)
    total = len(filas)
    cerrados = sum(n for estado, n in estados.items()
                   if any(x in estado.casefold() for x in ('closed', 'complete', 'cerrad', 'atendid', 'resuelt')))
    cancelados = sum(n for estado, n in estados.items()
                     if any(x in estado.casefold() for x in ('cancel', 'anulad', 'rechaz')))
    abiertos = max(0, total - cerrados - cancelados)
    kpis = [
        _kpi('Total tickets', total, '%d sitios distintos' % len(sitios), 'fa-ticket', '#2563eb'),
        _kpi('Abiertos', abiertos, 'en proceso o pendientes', 'fa-folder-open', '#f08a1c'),
        _kpi('Completados', cerrados, 'cerrados o atendidos', 'fa-circle-check', '#16a34a'),
        _kpi('Cancelados', cancelados, 'anulados o rechazados', 'fa-ban', '#94a3b8'),
        _kpi('Tipos de tarea', len(tipos), 'categorías registradas', 'fa-tags', '#7c3aed'),
        _kpi('Técnicos', len([t for t in tecnicos if t != 'Sin técnico']), 'con tickets asignados', 'fa-user-gear', '#0891b2'),
    ]
    def items_barras(conteo, color_base=None):
        return [{'label': nombre, 'valor': n, 'texto': str(n)}
                for nombre, n in sorted(conteo.items(), key=lambda x: (-x[1], x[0]))[:10]]
    estados_items = [{'label': nombre, 'valor': n, 'texto': str(n),
                      'color': PALETA[idx % len(PALETA)]}
                     for idx, (nombre, n) in enumerate(sorted(estados.items(), key=lambda x: (-x[1], x[0]))[:8])]
    bloques = [
        _bloque_dona('Tickets por estado', 'Distribución de los tickets del periodo', estados_items),
        _bloque_barras('Tickets por tipo de tarea', 'Cuántos tickets hay por tipo', items_barras(tipos)),
        _bloque_barras('Tickets por oficina', 'Cuántos tickets hay por oficina / región', items_barras(oficinas)),
        _bloque_barras('Tickets por técnico', 'Carga de trabajo por técnico', items_barras(tecnicos)),
    ]
    return {
        'modulo': 'flm-' + operador,
        'titulo': 'Dash FLM · ' + operador.upper().replace('PEXT', 'PEXT'),
        'subtitulo': 'Operación diaria CM · tickets, estados, tipos y carga por técnico.',
        'icono': 'fa-tower-cell', 'kpis': kpis, 'bloques': bloques,
    }


def datos_modulo(modulo, **kwargs):
    if modulo == 'cotizaciones':
        return _datos_cotizaciones()
    if modulo == 'proveedor':
        return _datos_proveedor()
    if modulo == 'compras':
        return _datos_compras()
    if modulo == 'caja_chica':
        return datos_caja_chica(**kwargs)
    if modulo in ('operaciones', 'documentacion'):
        return _datos_operaciones_generico(modulo)
    raise ValueError('Módulo sin dashboard: %s' % modulo)
