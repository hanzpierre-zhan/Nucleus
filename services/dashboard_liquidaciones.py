"""Seguimiento de cobros por período de producción en Liquidaciones."""
from collections import Counter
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
    for valor in (fila.get('periodo_ejecucion'), fila.get('fecha_fin'), fila.get('fecha_inicio')):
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
    }


def indicadores(registros, mes=None, proyecto='', etapa='', pagina=1, hoy=None):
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
    casos = [_caso(fila, periodo, nombre) for fila, periodo, nombre in del_mes
             if not proyecto or nombre == proyecto]
    totales = {clave: {'n': 0, 'monto': Decimal('0')} for clave in ETAPAS}
    motivos = Counter()
    for caso in casos:
        grupo = totales[caso['etapa']]
        grupo['n'] += 1
        grupo['monto'] += caso['monto'] if caso['monto'] is not None else Decimal('0')
        if caso['etapa'] == 'pendiente':
            motivos.update(caso['faltantes'])
    etapa = etapa if etapa in ETAPAS else ''
    detalle = [caso for caso in casos if not etapa or caso['etapa'] == etapa]
    por_pagina = 25
    paginas = max(1, (len(detalle) + por_pagina - 1) // por_pagina)
    pagina = max(1, min(pagina, paginas))
    inicio = (pagina - 1) * por_pagina
    return {
        'mes': mes, 'mes_actual': actual, 'meses': opciones, 'proyecto': proyecto,
        'proyectos': proyectos, 'etapa': etapa, 'etapas': ETAPAS, 'totales': totales,
        'motivos': motivos.most_common(),
        'sin_monto': sum(caso['monto'] is None for caso in casos),
        'detalle': detalle[inicio:inicio + por_pagina],
        'cantidad': len(detalle), 'pagina': pagina, 'paginas': paginas,
    }
