"""Seguimiento de cobros por período de producción en Liquidaciones."""
from collections import Counter, defaultdict
from datetime import date
from decimal import Decimal, InvalidOperation

from services.utilidades import ahora_peru

ETAPAS = {
    'tramite': 'En trámite de cobro',
    'listo': 'Listo para presentar',
    'pendiente': 'Falta preparar',
}
MESES = ('enero', 'febrero', 'marzo', 'abril', 'mayo', 'junio',
         'julio', 'agosto', 'septiembre', 'octubre', 'noviembre', 'diciembre')
DOCUMENTOS = {
    'sustento': 'Reporte fotográfico',
    'factura': 'Factura',
    'correo': 'Correo de validación',
    'cotizacion': 'Cotización',
}
ESTADOS_EN_TRAMITE = {'en revisión', 'en revision', 'aprobado', 'con po'}
COTIZACIONES_FUERA = {'cancelado', 'cancelada', 'anulado', 'anulada', 'rechazado', 'rechazada'}


def periodo_produccion(fila):
    for valor in (fila.get('mes_cierre'), fila.get('periodo_ejecucion'), fila.get('fecha_fin'), fila.get('fecha_inicio')):
        texto = str(valor or '')[:7]
        if len(texto) != 7:
            continue
        try:
            return date.fromisoformat(texto + '-01').isoformat()[:7]
        except ValueError:
            continue
    return ''


def _monto(fila):
    for campo in ('monto_cobra', 'monto_hw'):
        try:
            importe = Decimal(str(fila.get(campo)))
            if importe.is_finite() and importe >= 0:
                return importe
        except InvalidOperation:
            continue
    return None


def _texto(valor):
    return str(valor or '').strip()


def _caso(fila, periodo, proyecto):
    estado = str(fila.get('estado_liquidacion') or 'Pendiente')
    clave = estado.strip().casefold()
    expense = str(fila.get('numero_expense') or '').strip()
    documentos = fila.get('documentos') or {}
    faltantes = [nombre for campo, nombre in DOCUMENTOS.items() if documentos.get(campo) == 'Pendiente']
    if not fila.get('aprobada_cliente'):
        faltantes.insert(0, 'Aprobación del cliente')
    if clave in ('observado', 'rechazado'):
        faltantes.insert(0, 'Levantar observación' if clave == 'observado' else 'Revisar rechazo')
    if expense and clave in ESTADOS_EN_TRAMITE:
        etapa = 'tramite'
        siguiente = 'Dar seguimiento al cobro'
    elif faltantes:
        etapa = 'pendiente'
        siguiente = ', '.join(faltantes)
    else:
        etapa = 'listo'
        siguiente = 'Presentar el expediente' if expense else 'Registrar N.º Expense'
    return {
        'cotizacion': fila.get('cotizacion') or '',
        'proyecto': proyecto,
        'periodo': periodo,
        'estado': estado,
        'expense': expense,
        'monto': _monto(fila),
        'etapa': etapa,
        'siguiente': siguiente,
        'faltantes': faltantes,
        'tipo': _texto(fila.get('tipo')),
        'subtipo': _texto(fila.get('subtipo')),
        'modulo': _texto(fila.get('modulo_nombre') or fila.get('modulo_actual') or fila.get('modulo')),
    }


def _fecha_dia(fila, mes):
    """Fecha del caso dentro del mes elegido (para el desglose diario)."""
    if not mes or mes == 'sin-periodo' or len(mes) != 7:
        return None
    for campo in ('fecha_fin', 'fecha_inicio', 'fecha_ejecucion'):
        texto = _texto(fila.get(campo))
        if len(texto) < 10:
            continue
        try:
            fecha = date.fromisoformat(texto[:10])
        except ValueError:
            continue
        if fecha.isoformat()[:7] == mes:
            return fecha
    return None


def _desglose_diario(casos_filtrados, mes):
    """Matriz día × cliente: cantidad y monto de los casos del mes."""
    clientes = sorted({caso['proyecto'] for caso, _ in casos_filtrados})
    por_dia = defaultdict(lambda: {'n': 0, 'monto': Decimal('0'), 'clientes': {}})
    for caso, fecha in casos_filtrados:
        clave = fecha.isoformat() if fecha else 'sin-fecha'
        grupo = por_dia[clave]
        grupo['n'] += 1
        monto = caso['monto'] if caso['monto'] is not None else Decimal('0')
        grupo['monto'] += monto
        celda = grupo['clientes'].setdefault(caso['proyecto'], {'n': 0, 'monto': Decimal('0')})
        celda['n'] += 1
        celda['monto'] += monto

    filas = []
    for clave in sorted(por_dia, key=lambda k: (k == 'sin-fecha', k)):
        grupo = por_dia[clave]
        if clave == 'sin-fecha':
            etiqueta = 'Sin fecha'
            fecha_txt = ''
        else:
            fecha = date.fromisoformat(clave)
            etiqueta = fecha.strftime('%d/%m')
            fecha_txt = clave
        por_cliente = {}
        for cliente in clientes:
            celda = grupo['clientes'].get(cliente)
            por_cliente[cliente] = celda or {'n': 0, 'monto': Decimal('0')}
        filas.append({'dia': clave, 'fecha': fecha_txt, 'etiqueta': etiqueta,
                      'n': grupo['n'], 'monto': grupo['monto'], 'por_cliente': por_cliente})
    total_cliente = {}
    for cliente in clientes:
        n = sum(fila['por_cliente'][cliente]['n'] for fila in filas)
        monto = sum((fila['por_cliente'][cliente]['monto'] for fila in filas), Decimal('0'))
        total_cliente[cliente] = {'n': n, 'monto': monto}
    return {
        'clientes': clientes,
        'filas': filas,
        'por_cliente': total_cliente,
        'total': {'n': sum(f['n'] for f in filas),
                  'monto': sum((f['monto'] for f in filas), Decimal('0'))},
    }


def indicadores(registros, mes=None, proyecto='', etapa='', pagina=1, hoy=None,
                casuistica='', subtipo='', estado='', cotizacion=''):
    actual = (hoy or ahora_peru().date()).strftime('%Y-%m')
    fuentes = [(fila, periodo_produccion(fila), fila.get('nombre_proyecto') or 'Sin proyecto')
               for fila in registros
               if str(fila.get('estado_cotizacion') or '').strip().casefold() not in COTIZACIONES_FUERA]
    meses = {periodo for _, periodo, _ in fuentes if periodo}
    meses.add(actual)
    mes = mes if mes in meses or mes == 'sin-periodo' else actual
    opciones = [(valor, f'{MESES[int(valor[5:]) - 1].capitalize()} {valor[:4]}')
                for valor in sorted(meses, reverse=True)]
    if any(not periodo for _, periodo, _ in fuentes) or mes == 'sin-periodo':
        opciones.append(('sin-periodo', 'Sin período de producción'))

    del_mes = [(fila, periodo, nombre) for fila, periodo, nombre in fuentes
               if (periodo or 'sin-periodo') == mes]
    proyectos = sorted({nombre for _, _, nombre in del_mes})
    proyecto = proyecto if proyecto in proyectos else ''
    casuisticas = sorted({_texto(fila.get('tipo')) for fila, _, _ in del_mes if _texto(fila.get('tipo'))})
    subtipos = sorted({_texto(fila.get('subtipo')) for fila, _, _ in del_mes if _texto(fila.get('subtipo'))})
    estados = sorted({str(fila.get('estado_liquidacion') or 'Pendiente').strip() for fila, _, _ in del_mes})
    cotizaciones = sorted({_texto(fila.get('cotizacion')) for fila, _, _ in del_mes if _texto(fila.get('cotizacion'))})
    casuistica = casuistica if casuistica in casuisticas else ''
    subtipo = subtipo if subtipo in subtipos else ''
    estado_filtro = estado if estado in estados else ''
    cotizacion = cotizacion if cotizacion in cotizaciones else ''

    base = []
    for fila, periodo, nombre in del_mes:
        if proyecto and nombre != proyecto:
            continue
        if casuistica and _texto(fila.get('tipo')) != casuistica:
            continue
        if subtipo and _texto(fila.get('subtipo')) != subtipo:
            continue
        if cotizacion and _texto(fila.get('cotizacion')) != cotizacion:
            continue
        caso = _caso(fila, periodo, nombre)
        if estado_filtro and caso['estado'] != estado_filtro:
            continue
        base.append((caso, _fecha_dia(fila, mes)))

    totales = {clave: {'n': 0, 'monto': Decimal('0')} for clave in ETAPAS}
    motivos = Counter()
    for caso, _fecha in base:
        grupo = totales[caso['etapa']]
        grupo['n'] += 1
        grupo['monto'] += caso['monto'] if caso['monto'] is not None else Decimal('0')
        if caso['etapa'] == 'pendiente':
            motivos.update(caso['faltantes'])
    etapa = etapa if etapa in ETAPAS else ''
    filtrados = [(caso, fecha) for caso, fecha in base if not etapa or caso['etapa'] == etapa]
    detalle = [caso for caso, _fecha in filtrados]
    por_pagina = 25
    paginas = max(1, (len(detalle) + por_pagina - 1) // por_pagina)
    pagina = max(1, min(pagina, paginas))
    inicio = (pagina - 1) * por_pagina
    diario = _desglose_diario(filtrados, mes)

    def monto_de(caso):
        return float(caso['monto']) if caso['monto'] is not None else 0.0

    def agrupar(clave_de):
        grupos = {}
        for caso, _fecha in filtrados:
            nombre = clave_de(caso) or 'Sin dato'
            grupo = grupos.setdefault(nombre, {'nombre': nombre, 'n': 0, 'monto': 0.0})
            grupo['n'] += 1
            grupo['monto'] += monto_de(caso)
        return sorted(grupos.values(), key=lambda x: (-x['monto'], -x['n'], x['nombre']))

    clientes_det = {}
    for caso, _fecha in filtrados:
        nombre = caso['proyecto']
        grupo = clientes_det.setdefault(nombre, {
            'nombre': nombre, 'n': 0, 'monto': 0.0,
            'etapas': {clave: {'n': 0, 'monto': 0.0} for clave in ETAPAS},
        })
        grupo['n'] += 1
        grupo['monto'] += monto_de(caso)
        sub = grupo['etapas'][caso['etapa']]
        sub['n'] += 1
        sub['monto'] += monto_de(caso)
    por_cliente = sorted(clientes_det.values(),
                         key=lambda x: (-x['monto'], -x['n'], x['nombre']))
    por_casuistica = agrupar(lambda c: c['tipo'])
    por_subtipo = agrupar(lambda c: c['subtipo'])
    por_estado = agrupar(lambda c: c['estado'])
    faltantes = Counter()
    for caso, _fecha in filtrados:
        if caso['etapa'] == 'pendiente':
            faltantes.update(caso['faltantes'])
    diario_json = {
        'clientes': diario['clientes'],
        'filas': [{
            'dia': f['dia'], 'fecha': f['fecha'], 'etiqueta': f['etiqueta'],
            'n': f['n'], 'monto': float(f['monto']),
            'por_cliente': {c: {'n': v['n'], 'monto': float(v['monto'])}
                            for c, v in f['por_cliente'].items()},
        } for f in diario['filas']],
        'por_cliente': {c: {'n': v['n'], 'monto': float(v['monto'])}
                        for c, v in diario['por_cliente'].items()},
        'total': {'n': diario['total']['n'], 'monto': float(diario['total']['monto'])},
    }
    dias_con_dato = [f for f in diario_json['filas'] if f['dia'] != 'sin-fecha']
    top_dia = max(dias_con_dato, key=lambda f: (f['monto'], f['n'])) if dias_con_dato else None
    total_grafico = {'n': sum(v['n'] for v in totales.values()),
                     'monto': float(sum((v['monto'] for v in totales.values()), Decimal('0')))}
    resumen = {
        'total': total_grafico,
        'por_etapa': {clave: {'nombre': ETAPAS[clave], 'n': totales[clave]['n'],
                              'monto': float(totales[clave]['monto'])} for clave in ETAPAS},
        'top_cliente': por_cliente[0] if por_cliente else None,
        'top_casuistica': por_casuistica[0] if por_casuistica else None,
        'top_dia': top_dia,
        'promedio_dia': (sum(f['monto'] for f in dias_con_dato) / len(dias_con_dato)
                         if dias_con_dato else 0.0),
    }
    graficos = {
        'mes': mes,
        'hoy': (hoy or ahora_peru().date()).isoformat(),
        'etapa': etapa,
        'diario': diario_json,
        'etapas': [{'clave': clave, 'nombre': ETAPAS[clave],
                    'n': totales[clave]['n'], 'monto': float(totales[clave]['monto'])}
                   for clave in ETAPAS],
        'por_cliente': por_cliente,
        'por_casuistica': por_casuistica,
        'por_subtipo': por_subtipo,
        'por_estado': por_estado,
        'motivos': [{'nombre': nombre, 'n': n} for nombre, n in faltantes.most_common()],
    }
    return {
        'mes': mes, 'mes_actual': actual, 'meses': opciones, 'proyecto': proyecto,
        'proyectos': proyectos, 'etapa': etapa, 'etapas': ETAPAS, 'totales': totales,
        'motivos': motivos.most_common(),
        'sin_monto': sum(caso['monto'] is None for caso, _fecha in base),
        'detalle': detalle[inicio:inicio + por_pagina],
        'cantidad': len(detalle), 'pagina': pagina, 'paginas': paginas,
        'casuistica': casuistica, 'casuisticas': casuisticas,
        'subtipo': subtipo, 'subtipos': subtipos,
        'estado': estado_filtro, 'estados': estados,
        'cotizacion': cotizacion, 'cotizaciones': cotizaciones,
        'total': {'n': sum(v['n'] for v in totales.values()),
                  'monto': sum((v['monto'] for v in totales.values()), Decimal('0'))},
        'diario': diario,
        'resumen': resumen,
        'graficos': graficos,
    }
