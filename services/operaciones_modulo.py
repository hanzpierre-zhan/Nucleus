"""Módulo Operaciones: casos de cotizaciones aprobadas por el cliente.

El caso vive en la misma fila de Cotizaciones (NucleusData) y aquí se guarda su avance
operativo en los campos OP_*. No se duplican datos.
"""
import json
import re
from datetime import datetime, timedelta
from decimal import Decimal, InvalidOperation

from db import db
from models import NucleusData, NucleusHistory, Proyecto

MODULO = 'Operaciones'
ICONO = 'fa-screwdriver-wrench'

PESTANAS = (
    ('pdt_programar', 'Pdt. Programar', 'fa-calendar-plus', '#f08a1c'),
    ('en_ejecucion', 'En Ejecución', 'fa-person-digging', '#2563eb'),
    ('culminados', 'Culminados', 'fa-flag-checkered', '#16a34a'),
    ('extorno', 'Extorno', 'fa-rotate-left', '#b91c1c'),
)
PESTANAS_DOCUMENTACION = (
    ('en_proceso', 'En proceso', 'fa-person-digging', '#2563eb'),
    ('por_documentar', 'Por documentar', 'fa-file-pen', '#0891b2'),
    ('documentado', 'Documentado', 'fa-file-image', '#16a34a'),
)
ESTADOS = ('pdt_presupuesto', 'pdt_programar', 'en_ejecucion', 'culminado', 'documentado', 'extorno')
TEXTO_ESTADO = {
    'pdt_presupuesto': 'Pdt. de Presupuesto',
    'pdt_programar': 'Sin Ejecución',
    'culminado': 'Culminado',
    'documentado': 'Documentado',
    'extorno': 'Anulado',
}
ESTATUS_DEFAULT = (
    {'clave': 'programado_sin_ejecucion', 'nombre': 'Programado sin ejecución',
     'criterio': 'Caso con fecha de programación registrada; aún sin ejecución.'},
    {'clave': 'reprogramado_sin_ejecucion', 'nombre': 'Reprogramado sin ejecución',
     'criterio': 'Caso reprogramado con nueva fecha de inicio; pendiente de ejecución.'},
    {'clave': 'incidencia_clima', 'nombre': 'Incidencia por clima',
     'criterio': 'Ejecución detenida o postergada por condiciones climáticas.'},
    {'clave': 'incidencia_acceso', 'nombre': 'Incidencia por acceso al site',
     'criterio': 'No se pudo ingresar al site por permisos, llaves o coordinación de acceso.'},
    {'clave': 'incidencia_material', 'nombre': 'Incidencia por falta de material',
     'criterio': 'Falta de materiales o repuestos para continuar con la ejecución.'},
    {'clave': 'incidencia_personal', 'nombre': 'Incidencia por falta de personal',
     'criterio': 'Cuadrilla incompleta o ausencia del responsable asignado.'},
    {'clave': 'incidencia_cliente', 'nombre': 'Incidencia por coordinación con cliente',
     'criterio': 'Pendiente autorización o coordinación con el cliente.'},
    {'clave': 'incidencia_otro', 'nombre': 'Incidencia por otro motivo',
     'criterio': 'Otra restricción durante la ejecución (detallar en comentarios).'},
    {'clave': 'pendiente_evidencia', 'nombre': 'Pendiente de evidencia',
     'criterio': 'Ejecución culminada; falta cargar el reporte fotográfico.'},
    {'clave': 'conforme', 'nombre': 'Conforme',
     'criterio': 'Reporte fotográfico registrado y caso documentado.'},
    {'clave': 'pendiente_devolucion', 'nombre': 'Pendiente de devolución',
     'criterio': 'Caso anulado en Operaciones; falta registrar el depósito de devolución.'},
    {'clave': 'devolucion', 'nombre': 'Devolución',
     'criterio': 'Depósito de devolución registrado; extorno completado.'},
)
CLAVE_ESTATUS = 'operaciones_estatus_criterios'


def instalar():
    if not Proyecto.query.filter_by(nombre=MODULO).first():
        db.session.add(Proyecto(nombre=MODULO, icono=ICONO))
        db.session.commit()
    from services.flujo_cotizacion import instalar as instalar_flujo
    instalar_flujo()


def ahora():
    return (datetime.utcnow() - timedelta(hours=5)).strftime('%Y-%m-%d %H:%M:%S')


def _fecha_hora_ejecucion(valor):
    """Fecha de Operaciones (YYYY-MM-DD) en formato de la ficha (YYYY-MM-DD HH:MM:SS)."""
    texto = str(valor or '').strip().replace('T', ' ')
    if len(texto) == 10:
        texto += ' 00:00:00'
    return texto


def _guardar_fecha_ejecucion(datos, campo, valor):
    """Copia la fecha de programación / culminación al detalle por WO y a la ficha."""
    if campo == 'inicio':
        datos['INICIO EJECUCION'] = valor
        datos['FECHA INICIO OBRA'] = valor[:10]
    else:
        datos['FIN EJECUCION'] = valor
        datos['FECHA FIN OBRA'] = valor[:10]
    ejecucion = datos.get('_EJECUCION_WO')
    if not isinstance(ejecucion, dict):
        ejecucion = {}
    for wo in (x.strip() for x in re.split(r'[,;|\n]+', str(datos.get('NUMERO WO') or '')) if x.strip()):
        registro = ejecucion.get(wo.casefold())
        if not isinstance(registro, dict):
            registro = {}
        registro[campo] = valor
        ejecucion[wo.casefold()] = registro
    if ejecucion:
        datos['_EJECUCION_WO'] = ejecucion


def proyecto_cotizaciones():
    return Proyecto.query.filter_by(nombre='Cotizaciones').first()


def estatus_catalogo():
    from models import AppConfig
    modulo = Proyecto.query.filter_by(nombre=MODULO).first()
    if modulo:
        cfg = AppConfig.query.filter_by(proyecto_id=modulo.id, clave=CLAVE_ESTATUS).first()
        if cfg:
            try:
                datos = json.loads(cfg.valor or '[]')
                if isinstance(datos, list):
                    return [{'clave': str(x.get('clave') or '').strip(), 'nombre': str(x.get('nombre') or '').strip(),
                             'criterio': str(x.get('criterio') or '').strip()}
                            for x in datos if isinstance(x, dict)]
            except (TypeError, ValueError):
                pass
    return [dict(x) for x in ESTATUS_DEFAULT]


def guardar_estatus_catalogo(lista):
    from models import AppConfig
    if not isinstance(lista, list) or len(lista) > 100:
        raise ValueError('La tabla de estatus admite hasta 100 registros.')
    limpios = []
    vistos = set()
    for n, fila in enumerate(lista, 1):
        if not isinstance(fila, dict):
            raise ValueError('Registro de estatus inválido.')
        nombre = str(fila.get('nombre') or '').strip()[:120]
        criterio = str(fila.get('criterio') or '').strip()[:800]
        clave = str(fila.get('clave') or '').strip()[:80]
        if not nombre or not criterio:
            raise ValueError('Completa el nombre y el criterio del estatus %d.' % n)
        if not clave:
            base = re.sub(r'[^a-z0-9]+', '_', nombre.casefold()).strip('_') or ('estatus_%d' % n)
            clave = base[:60]
            sufijo = 2
            while clave in vistos:
                clave = (base[:55] + '_' + str(sufijo)); sufijo += 1
        if clave in vistos:
            raise ValueError('La clave del estatus se repite.')
        vistos.add(clave)
        limpios.append({'clave': clave, 'nombre': nombre, 'criterio': criterio})
    modulo = Proyecto.query.filter_by(nombre=MODULO).first()
    if not modulo:
        raise ValueError('No existe el módulo Operaciones.')
    cfg = AppConfig.query.filter_by(proyecto_id=modulo.id, clave=CLAVE_ESTATUS).first()
    if cfg is None:
        cfg = AppConfig(proyecto_id=modulo.id, clave=CLAVE_ESTATUS)
        db.session.add(cfg)
    cfg.valor = json.dumps(limpios, ensure_ascii=False)
    db.session.commit()
    return limpios


def tipo_atencion(datos):
    t = str(datos.get('TIPO GASTO APROBACION') or '').strip().casefold()
    return {'caja chica': 'Caja Chica', 'proveedor': 'Proveedor',
            'transito': 'Tránsito', 'tránsito': 'Tránsito'}.get(t, '')


def tipo_gasto_cotizacion(datos):
    return str(datos.get('TIPO DE GASTO') or datos.get('TIPO GASTO') or '').strip()


def es_refacturable(datos):
    """True si la cotización es Refacturable, False si es Gasto Cobra, None si no tiene dato."""
    tipo = tipo_gasto_cotizacion(datos).casefold()
    if 'refact' in tipo:
        return True
    if 'cobra' in tipo:
        return False
    return None


def documentos_proveedor(datos):
    try:
        subtotal_ok = Decimal(str(datos.get('SUBTOTAL FACTURA PROVEEDOR') or '').strip()) >= 0
    except InvalidOperation:
        subtotal_ok = False
    return subtotal_ok and all(str(datos.get(c) or '').strip() for c in
                               ('NUMERO FACTURA PROVEEDOR', 'NUMERO OC PROVEEDOR', 'ADJUNTO FACTURA PROVEEDOR'))


def aprobada_cliente(datos):
    estado = str(datos.get('ESTADO COTIZACION') or '').strip().casefold()
    if estado in ('pdt. cotización', 'pdt. cotizacion', 'en aprobación', 'en aprobacion',
                  'cancelado', 'cancelada', 'anulado', 'anulada', 'rechazado', 'rechazada'):
        return False
    if datos.get('MOTIVO CANCELACION') and estado in ('cancelado', 'anulado', 'anulada'):
        return False
    return bool(str(datos.get('FECHA APROBACION') or '').strip()) or estado in (
        'aprobado', 'sustentar', 'atendido', 'validado')


def _vinculo_caja_chica(datos):
    vinculo = datos.get('_CAJA_CHICA_SOLICITUD')
    return vinculo if isinstance(vinculo, dict) and vinculo.get('id') else {}


def servicio_completo(datos):
    """True cuando Cotizaciones ya terminó el depósito/OC y debe pasar a Atendido.
    Caja Chica pasa a Atendido al confirmar el depósito.
    Tránsito sigue a Proveedor, luego OC y finalmente Atendido."""
    if not aprobada_cliente(datos):
        return False
    estado = str(datos.get('ESTADO COTIZACION') or '').strip().casefold()
    if estado in ('atendido', 'validado'):
        return True
    tipo = tipo_atencion(datos)
    pago = bool(str(datos.get('FECHA PAGO') or '').strip())
    if tipo == 'Caja Chica':
        return pago
    if tipo == 'Proveedor':
        return pago and documentos_proveedor(datos)
    if tipo == 'Tránsito':
        return bool(datos.get('_TRANSITO_A_PROVEEDOR')) and pago and documentos_proveedor(datos)
    return False


def deposito_realizado(datos):
    """Operaciones pasa de Pdt. de Presupuesto a Pdt. Programar cuando ya hay depósito:
    Caja Chica/Tránsito (pago registrado) o Proveedor (voucher de depósito cargado)."""
    if not aprobada_cliente(datos):
        return False
    estado = str(datos.get('ESTADO COTIZACION') or '').strip().casefold()
    if estado in ('atendido', 'validado'):
        return True
    return bool(str(datos.get('FECHA PAGO') or '').strip())


def marcar_atendido_si_listo(datos, usuario, fecha=None):
    """Pasa ESTADO COTIZACION a Atendido cuando ya están depósito/OC completos."""
    estado = str(datos.get('ESTADO COTIZACION') or '').strip().casefold()
    if estado in ('atendido', 'validado', 'cancelado', 'anulado', 'anulada'):
        return False
    if not servicio_completo(datos):
        return False
    momento = fecha or ahora()
    datos['ESTADO COTIZACION'] = 'Atendido'
    datos.setdefault('FECHA ATENCION', momento)
    datos['ATENDIDO POR'] = usuario
    return True


def falta_wo_site(datos):
    sin_dato = {'', '-', '--', 'NO TIENE', 'NO APLICA', 'N/A', 'NA', 'PENDIENTE', 'SIN WO', 'SIN SITE',
                'CM PENDIENTE', 'SITE PENDIENTE', 'POR DEFINIR'}
    return (str(datos.get('NUMERO WO') or '').strip().upper() in sin_dato
            or str(datos.get('NOMBRE SITE') or '').strip().upper() in sin_dato)


def estado_operacion(datos):
    guardado = str(datos.get('OP_ESTADO') or '').strip()
    if guardado in ESTADOS:
        return guardado
    return 'pdt_programar' if deposito_realizado(datos) else 'pdt_presupuesto'


def subestado_operacion(datos, estado=None):
    return ''


def estado_texto(datos):
    estado = estado_operacion(datos)
    if estado == 'en_ejecucion':
        return 'En Ejecución'
    if estado == 'extorno':
        return 'Extornado' if str(datos.get('OP_EXTORNO_ESTADO') or '').strip().lower() == 'extornado' else 'Anulado'
    return TEXTO_ESTADO.get(estado, estado)


def estatus_operacion(datos):
    """Estatus de negocio: sub-estado dentro de la pestaña (no es el estado de operación)."""
    guardado = str(datos.get('OP_ESTATUS') or '').strip()
    if guardado:
        return guardado
    estado = estado_operacion(datos)
    if estado == 'en_ejecucion':
        return ('Reprogramado sin ejecución' if isinstance(datos.get('OP_REPROGRAMACIONES'), list)
                and datos.get('OP_REPROGRAMACIONES') else 'Programado sin ejecución')
    if estado == 'culminado':
        return 'Pendiente de evidencia'
    if estado == 'documentado':
        return 'Conforme'
    if estado == 'extorno':
        return ('Devolución' if str(datos.get('OP_EXTORNO_ESTADO') or '').strip().lower() == 'extornado'
                else 'Pendiente de devolución')
    return ''


def fotos_deposito(datos):
    urls = datos.get('_FOTOS_PAGO')
    if isinstance(urls, list):
        urls = [str(u or '').strip() for u in urls if str(u or '').strip()]
        if urls:
            return list(dict.fromkeys(urls))
    url = foto_deposito(datos)
    return [url] if url else []


def foto_deposito(datos):
    url = str(datos.get('FOTO PAGO') or '').strip()
    if url:
        return url
    vinculo = datos.get('_CAJA_CHICA_SOLICITUD') if isinstance(datos.get('_CAJA_CHICA_SOLICITUD'), dict) else {}
    return str(vinculo.get('foto') or '').strip()


def _monto(datos):
    from services.rendicion_presupuesto_cotizacion import monto_cotizacion
    return monto_cotizacion(datos.get('SUB TOTAL + FEE'), datos.get('ITEMS_JSON'))


def _familia(datos):
    from services.rendicion_presupuesto_cotizacion import proyecto as familia_cotizacion
    return familia_cotizacion(datos) or str(datos.get('CLIENTE') or '').strip().upper()


def _evento(fecha, accion, usuario, detalle=''):
    return {'fecha': str(fecha or '').strip(), 'accion': accion,
            'usuario': str(usuario or '').strip(), 'detalle': str(detalle or '').strip()}


def bitacora_operacion(datos):
    """Trayectoria operativa del caso ordenada por fecha."""
    eventos = []
    for ev in (datos.get('OP_BITACORA_MANUAL') if isinstance(datos.get('OP_BITACORA_MANUAL'), list) else []):
        if isinstance(ev, dict):
            eventos.append(_evento(ev.get('fecha'), ev.get('accion') or 'Bitácora',
                                   ev.get('usuario') or '', ev.get('detalle') or ''))
    fa = str(datos.get('FECHA APROBACION') or '').strip()
    if fa:
        tipo = tipo_atencion(datos)
        eventos.append(_evento(fa, 'Cotización aprobada por el cliente', 'Cliente',
                               ('Tipo de atención: ' + tipo) if tipo else ''))
    fp = str(datos.get('FECHA PAGO') or '').strip()
    if fp:
        tipo = tipo_atencion(datos)
        monto = str(datos.get('MONTO PAGADO') or '').strip()
        detalle = ' · '.join(x for x in (tipo, ('Monto pagado: S/ ' + monto) if monto else '') if x)
        eventos.append(_evento(fp, 'Depósito / pago registrado', str(datos.get('PAGADO POR') or ''), detalle))
    fp_prog = str(datos.get('OP_FECHA_PROGRAMADA') or '').strip()
    if fp_prog or str(datos.get('OP_PROGRAMADO_EN') or '').strip():
        fecha_evento = str(datos.get('OP_PROGRAMADO_EN') or fp_prog).strip()
        detalle = 'Inicio programado: %s · Responsable: %s' % (fp_prog or '-', str(datos.get('OP_RESPONSABLE') or '-').strip())
        comentario = str(datos.get('OP_OBSERVACION') or '').strip()
        if comentario:
            detalle += ' · Comentario: ' + comentario
        eventos.append(_evento(fecha_evento, 'Programación de ejecución',
                               str(datos.get('OP_PROGRAMADO_POR') or datos.get('OP_USUARIO') or ''), detalle))
    for r in (datos.get('OP_REPROGRAMACIONES') if isinstance(datos.get('OP_REPROGRAMACIONES'), list) else []):
        if not isinstance(r, dict):
            continue
        detalle = 'Inicio: %s → %s · Casuística / restricción: %s' % (
            str(r.get('fecha_anterior') or '-').strip(), str(r.get('fecha_nueva') or '-').strip(),
            str(r.get('casuistica') or '-').strip())
        if str(r.get('comentario') or '').strip():
            detalle += ' · Comentario: ' + str(r.get('comentario')).strip()
        eventos.append(_evento(r.get('fecha') or r.get('fecha_nueva'), 'Reprogramación',
                               r.get('por') or '', detalle))
    if str(datos.get('OP_FECHA_FIN') or '').strip() or str(datos.get('OP_CULMINADO_EN') or '').strip():
        fecha_evento = str(datos.get('OP_CULMINADO_EN') or datos.get('OP_FECHA_FIN') or '').strip()
        eventos.append(_evento(fecha_evento, 'Ejecución culminada',
                               str(datos.get('OP_CULMINADO_POR') or '').strip(),
                               'Fin de ejecución: ' + str(datos.get('OP_FECHA_FIN') or '-').strip()))
    reporte = datos.get('OP_REPORTE') if isinstance(datos.get('OP_REPORTE'), dict) else {}
    if reporte:
        fotos = reporte.get('fotos') if isinstance(reporte.get('fotos'), list) else []
        detalle = '%d foto(s) del reporte' % len(fotos)
        if str(reporte.get('comentario') or '').strip():
            detalle += ' · ' + str(reporte.get('comentario')).strip()
        eventos.append(_evento(reporte.get('registrado_en') or reporte.get('fecha'),
                               'Reporte fotográfico registrado', reporte.get('usuario') or '', detalle))
    if str(datos.get('OP_ANULADO_EN') or '').strip():
        eventos.append(_evento(datos.get('OP_ANULADO_EN'), 'Caso anulado',
                               str(datos.get('OP_ANULADO_POR') or '').strip(),
                               'Motivo: ' + str(datos.get('OP_MOTIVO_ANULACION') or '-').strip()))
    if str(datos.get('OP_EXTORNO_FECHA') or '').strip():
        detalle = 'Monto extornado: S/ ' + str(datos.get('OP_EXTORNO_MONTO') or '0.00').strip()
        if str(datos.get('OP_EXTORNO_COMENTARIO') or '').strip():
            detalle += ' · ' + str(datos.get('OP_EXTORNO_COMENTARIO')).strip()
        eventos.append(_evento(datos.get('OP_EXTORNO_FECHA'), 'Extorno registrado',
                               str(datos.get('OP_EXTORNO_USUARIO') or '').strip(), detalle))
    eventos.sort(key=lambda e: str(e.get('fecha') or ''))
    return eventos


def _urls_evidencia(valor):
    if isinstance(valor, str):
        try:
            valor = json.loads(valor) if valor.strip() else []
        except (TypeError, ValueError):
            return []
    if not isinstance(valor, list):
        return []
    return [str(u).strip() for u in valor if isinstance(u, str) and str(u).strip()]


def fotos_ficha_sustento(datos):
    """Todas las fotos guardadas del sustento: ficha por WO, adicionales y evidencias antiguas."""
    urls = []
    fichas = datos.get('_SUSTENTO_FICHAS') if isinstance(datos.get('_SUSTENTO_FICHAS'), dict) else {}
    for ficha_wo in fichas.values():
        if not isinstance(ficha_wo, dict):
            continue
        if ficha_wo.get('location_picture'):
            urls.append(str(ficha_wo['location_picture']).strip())
        for grupo in (ficha_wo.get('item_photos') or {}).values():
            if isinstance(grupo, list):
                for foto in grupo:
                    if isinstance(foto, dict) and foto.get('url'):
                        urls.append(str(foto['url']).strip())
    for extra in (datos.get('_SUSTENTOS_ADICIONALES') or {}).values():
        if isinstance(extra, dict):
            for campo in ('_EVIDENCIA_INICIO', '_EVIDENCIA_PROCESO', '_EVIDENCIA_CIERRE'):
                urls.extend(_urls_evidencia(extra.get(campo)))
    for campo in ('_EVIDENCIA_INICIO', '_EVIDENCIA_PROCESO', '_EVIDENCIA_CIERRE'):
        urls.extend(_urls_evidencia(datos.get(campo)))
    return list(dict.fromkeys(u for u in urls if u))


def _tiene_ficha_sustento(datos, estado=''):
    if str(datos.get('_SUSTENTO_PDF') or '').strip():
        return True
    for campo in ('_SUSTENTO_FICHAS', '_SUSTENTOS_ADICIONALES'):
        valor = datos.get(campo)
        if isinstance(valor, dict) and valor:
            return True
    reporte = datos.get('OP_REPORTE') if isinstance(datos.get('OP_REPORTE'), dict) else {}
    if reporte.get('fotos') or reporte.get('pdf'):
        return True
    if any(datos.get(c) for c in ('_EVIDENCIA_INICIO', '_EVIDENCIA_PROCESO', '_EVIDENCIA_CIERRE')):
        return True
    return estado == 'documentado'


def _tiene_facturas_adjuntas(datos):
    registros = datos.get('_PROVEEDOR_REGISTROS') if isinstance(datos.get('_PROVEEDOR_REGISTROS'), list) else []
    urls = [str(u).strip() for r in registros if isinstance(r, dict)
            for u in (r.get('urls') if isinstance(r.get('urls'), list) else [r.get('url')]) if str(u or '').strip()]
    if not urls:
        urls = [str(u).strip() for u in (datos.get('_PROVEEDOR_FACTURAS') or []) if isinstance(u, str) and str(u).strip()]
    return bool(urls)


def fila_operacion(rid, key, datos):
    from services import regularizacion as reg
    estado = estado_operacion(datos)
    reporte = datos.get('OP_REPORTE') if isinstance(datos.get('OP_REPORTE'), dict) else {}
    if estado == 'documentado':
        fotos_previas = [str(u).strip() for u in (reporte.get('fotos') or []) if str(u or '').strip()] if isinstance(reporte.get('fotos'), list) else []
        fotos_todas = list(dict.fromkeys([*fotos_previas, *fotos_ficha_sustento(datos)]))
        if fotos_todas or reporte:
            reporte = {**reporte, 'fotos': fotos_todas}
    return {
        'id': rid, 'key': key,
        'anterior_noviembre': reg.anterior_a_noviembre(reg.fecha_operacion(datos)),
        'cotizacion': str(datos.get('N° COTIZACION') or key or '').strip(),
        'cliente': _familia(datos),
        'cliente_nombre': str(datos.get('NOMBRE CLIENTE') or datos.get('CLIENTE') or '').strip(),
        'supervisor': str(datos.get('SUPERVISOR') or '').strip(),
        'site': str(datos.get('NOMBRE SITE') or '').strip(),
        'wo': str(datos.get('NUMERO WO') or '').strip(),
        'motivo': str(datos.get('MOTIVO') or datos.get('OBJETIVO') or '').strip(),
        'objetivo': str(datos.get('OBJETIVO') or '').strip(),
        'departamento': str(datos.get('DEPARTAMENTO') or '').strip(),
        'tipo_gasto': tipo_gasto_cotizacion(datos),
        'refacturable': es_refacturable(datos),
        'interaccion': tipo_atencion(datos),
        'monto': str(_monto(datos) or '0.00'),
        'fecha_cotizacion': str(datos.get('FECHA') or '').strip(),
        'fecha_aprobacion': str(datos.get('FECHA APROBACION') or '').strip(),
        'fecha_pago': str(datos.get('FECHA PAGO') or '').strip(),
        'foto_pago': foto_deposito(datos),
        'fotos_pago': fotos_deposito(datos),
        'monto_pagado': str(datos.get('MONTO PAGADO') or '').strip(),
        'proveedor': str(datos.get('NOMBRE DE PROVEEDOR') or '').strip(),
        'factura': str(datos.get('NUMERO FACTURA PROVEEDOR') or '').strip(),
        'oc': str(datos.get('NUMERO OC PROVEEDOR') or '').strip(),
        'subtotal_proveedor': str(datos.get('SUBTOTAL FACTURA PROVEEDOR') or '').strip(),
        'estado': estado,
        'estado_texto': estado_texto(datos),
        'regularizable': False,
        'estatus': estatus_operacion(datos),
        'subestado': subestado_operacion(datos, estado),
        'pestanas': [estado],
        'pendiente_wo_site': falta_wo_site(datos),
        'fecha_programada': str(datos.get('OP_FECHA_PROGRAMADA') or datos.get('INICIO EJECUCION') or datos.get('FECHA INICIO OBRA') or '').strip(),
        'fecha_fin_programada': str(datos.get('OP_FECHA_FIN_PROGRAMADA') or '').strip(),
        'responsable': str(datos.get('OP_RESPONSABLE') or '').strip(),
        'observacion': str(datos.get('OP_OBSERVACION') or '').strip(),
        'casuistica': str(datos.get('OP_CASUISTICA') or '').strip(),
        'reprogramaciones': datos.get('OP_REPROGRAMACIONES') if isinstance(datos.get('OP_REPROGRAMACIONES'), list) else [],
        'fecha_inicio': str(datos.get('OP_FECHA_INICIO') or '').strip(),
        'fecha_fin': str(datos.get('OP_FECHA_FIN') or datos.get('FIN EJECUCION') or datos.get('FECHA FIN OBRA') or '').strip(),
        'motivo_anulacion': str(datos.get('OP_MOTIVO_ANULACION') or '').strip(),
        'anulado_en': str(datos.get('OP_ANULADO_EN') or '').strip(),
        'anulado_por': str(datos.get('OP_ANULADO_POR') or '').strip(),
        'extorno_estado': str(datos.get('OP_EXTORNO_ESTADO') or ('Pendiente' if estado == 'extorno' else '')).strip(),
        'extorno_monto': str(datos.get('OP_EXTORNO_MONTO') or '').strip(),
        'extorno_fecha': str(datos.get('OP_EXTORNO_FECHA') or '').strip(),
        'extorno_foto': str(datos.get('OP_EXTORNO_FOTO') or '').strip(),
        'extorno_comentario': str(datos.get('OP_EXTORNO_COMENTARIO') or '').strip(),
        'comprobante_foto': str(datos.get('OP_COMPROBANTE_FOTO') or '').strip(),
        'correo_cliente': (lambda u: u if u.startswith('/api/cotizacion/correo/') else '')(str(datos.get('ADJUNTO CORREO CLIENTE') or '').strip()),
        'nombre_correo': str(datos.get('NOMBRE CORREO CLIENTE') or '').strip(),
        'tiene_facturas': _tiene_facturas_adjuntas(datos),
        'tiene_ficha': _tiene_ficha_sustento(datos, estado),
        'bitacora': bitacora_operacion(datos),
        'reporte': reporte,
        'actualizado': str(datos.get('OP_ACTUALIZADO') or '').strip(),
    }


def listar_operaciones(modulo_vista='operaciones'):
    modulo = proyecto_cotizaciones()
    if not modulo:
        return []
    from services import regularizacion as reg
    modo_regularizacion = reg.activo('Operaciones')
    estados = ('pdt_programar', 'en_ejecucion', 'culminado', 'documentado') if modulo_vista == 'documentacion' else (
        'pdt_programar', 'en_ejecucion', 'extorno', 'culminado', 'documentado')
    filas = []
    for rid, key, crudo in (NucleusData.query.filter_by(proyecto_id=modulo.id)
                            .with_entities(NucleusData.id, NucleusData.key_value, NucleusData.data_json)
                            .order_by(NucleusData.id.desc())):
        try:
            datos = json.loads(crudo or '{}')
        except (TypeError, ValueError):
            continue
        if not isinstance(datos, dict) or not aprobada_cliente(datos):
            continue
        fila = fila_operacion(rid, key, datos)
        if fila.get('estado') not in estados:
            continue
        fila['regularizable'] = bool(modo_regularizacion and modulo_vista != 'documentacion' and (reg.en_rango(reg.fecha_operacion(datos)) or reg.excepcion_operacion(datos)))
        filas.append(fila)
    return filas


def _fila(key):
    modulo = proyecto_cotizaciones()
    if not modulo:
        raise ValueError('No existe el módulo Cotizaciones.')
    fila = (NucleusData.query.filter_by(proyecto_id=modulo.id, key_value=str(key or '').strip())
            .with_for_update().first())
    if not fila:
        raise ValueError('Cotización no encontrada.')
    datos = json.loads(fila.data_json or '{}')
    if not aprobada_cliente(datos):
        raise ValueError('La cotización no está aprobada por el cliente.')
    return modulo, fila, datos


def _guardar(fila, datos, usuario, accion):
    momento = ahora()
    db.session.add(NucleusHistory(proyecto_id=fila.proyecto_id, key_value=fila.key_value,
                                  data_json=fila.data_json))
    datos['OP_ACTUALIZADO'] = momento
    datos['OP_USUARIO'] = usuario
    datos.setdefault('_MOVIMIENTOS_OPERACION', []).append(
        {'accion': accion, 'por': usuario, 'fecha': momento})
    fila.data_json = json.dumps(datos, ensure_ascii=False)
    db.session.commit()
    return momento


def accion_operacion(key, accion, datos_entrada=None, usuario='Desconocido'):
    entrada = datos_entrada if isinstance(datos_entrada, dict) else {}
    modulo, fila, datos = _fila(key)
    estado = estado_operacion(datos)
    momento = ahora()
    from services import regularizacion as reg
    regular = reg.regularizable_operacion(datos)
    if accion == 'programar':
        if estado != 'pdt_programar' and not regular:
            raise ValueError('Solo se programa un caso en Pdt. Programar / Sin Ejecución.')
        fecha_inicio = str(entrada.get('fecha_inicio') or entrada.get('fecha_programada') or '').strip()
        try:
            datetime.strptime(fecha_inicio, '%Y-%m-%d')
        except ValueError:
            raise ValueError('Escribe una fecha de inicio válida.')
        responsable = str(entrada.get('responsable') or '').strip()[:150]
        if not responsable:
            raise ValueError('Selecciona el responsable.')
        comentario = entrada.get('comentario')
        if comentario is None:
            comentario = entrada.get('observacion') or ''
        datos.pop('OP_FECHA_FIN_PROGRAMADA', None)
        datos.update({
            'OP_ESTADO': 'en_ejecucion', 'OP_SUBESTADO': '',
            'OP_ESTATUS': 'Programado sin ejecución',
            'OP_FECHA_PROGRAMADA': fecha_inicio,
            'OP_PROGRAMADO_EN': momento, 'OP_PROGRAMADO_POR': usuario,
            'OP_RESPONSABLE': responsable,
            'OP_OBSERVACION': str(comentario).strip()[:1000],
        })
        _guardar_fecha_ejecucion(datos, 'inicio', _fecha_hora_ejecucion(fecha_inicio))
    elif accion == 'reprogramar':
        if estado != 'en_ejecucion' and not regular:
            raise ValueError('Solo se reprograma un caso en En Ejecución.')
        fecha_inicio = str(entrada.get('fecha_inicio') or entrada.get('fecha_programada') or '').strip()
        try:
            datetime.strptime(fecha_inicio, '%Y-%m-%d')
        except ValueError:
            raise ValueError('Escribe una nueva fecha programada válida.')
        casuistica = str(entrada.get('casuistica') or '').strip()[:300]
        if not casuistica:
            raise ValueError('Escribe la casuística o restricción.')
        comentario = str(entrada.get('comentario') or entrada.get('observacion') or '').strip()[:1000]
        anterior = str(datos.get('OP_FECHA_PROGRAMADA') or '').strip()
        datos.setdefault('OP_REPROGRAMACIONES', []).append({
            'fecha_anterior': anterior, 'fecha_nueva': fecha_inicio,
            'casuistica': casuistica, 'comentario': comentario,
            'por': usuario, 'fecha': momento,
        })
        datos.pop('OP_FECHA_FIN_PROGRAMADA', None)
        datos.update({'OP_FECHA_PROGRAMADA': fecha_inicio, 'OP_CASUISTICA': casuistica,
                      'OP_ESTATUS': casuistica, 'OP_OBSERVACION': comentario})
        _guardar_fecha_ejecucion(datos, 'inicio', _fecha_hora_ejecucion(fecha_inicio))
    elif accion == 'editar_wo_site':
        if estado not in ('pdt_programar', 'en_ejecucion') and not regular:
            raise ValueError('Solo se edita el WO y el site en Pdt. Programar o En Ejecución.')
        wo = str(entrada.get('wo') or '').strip()[:100]
        site = str(entrada.get('site') or '').strip()[:150]
        anterior = 'WO: %s · Site: %s' % (str(datos.get('NUMERO WO') or '-').strip() or '-',
                                          str(datos.get('NOMBRE SITE') or '-').strip() or '-')
        datos['NUMERO WO'] = wo
        datos['NOMBRE SITE'] = site
        datos.setdefault('OP_BITACORA_MANUAL', []).append({
            'fecha': momento, 'accion': 'WO / site editado', 'usuario': usuario,
            'detalle': anterior + ' → WO: %s · Site: %s' % (wo or '-', site or '-'),
        })
    elif accion == 'culminar':
        if estado != 'en_ejecucion' and not regular:
            raise ValueError('Solo se culmina un caso en ejecución.')
        fecha_fin = str(entrada.get('fecha_fin') or '').strip()
        try:
            datetime.strptime(fecha_fin, '%Y-%m-%d')
        except ValueError:
            raise ValueError('Escribe la fecha de fin de la ejecución.')
        inicio = str(datos.get('OP_FECHA_PROGRAMADA') or '').strip()[:10]
        if inicio and fecha_fin < inicio:
            raise ValueError('La fecha de fin no puede ser anterior a la fecha programada.')
        datos.update({'OP_ESTADO': 'culminado', 'OP_SUBESTADO': '', 'OP_FECHA_FIN': fecha_fin,
                      'OP_ESTATUS': 'Pendiente de evidencia',
                      'OP_CULMINADO_EN': momento, 'OP_CULMINADO_POR': usuario})
        _guardar_fecha_ejecucion(datos, 'fin', _fecha_hora_ejecucion(fecha_fin))
    elif accion == 'actualizar_estatus':
        if estado not in ('en_ejecucion', 'culminado') and not regular:
            raise ValueError('Solo se puede registrar bitácora en En Ejecución o Culminado.')
        estatus = str(entrada.get('estatus') or '').strip()[:120]
        if not estatus:
            raise ValueError('Selecciona el estatus.')
        comentario = str(entrada.get('comentario') or '').strip()[:1000]
        if not comentario and estatus == estatus_operacion(datos):
            raise ValueError('Escribe la bitácora o cambia el estatus.')
        detalle = 'Estatus: ' + estatus + ((' · ' + comentario) if comentario else '')
        datos.setdefault('OP_BITACORA_MANUAL', []).append({
            'fecha': momento, 'accion': 'Bitácora / cambio de estatus',
            'usuario': usuario, 'detalle': detalle,
        })
        datos['OP_ESTATUS'] = estatus
        if comentario:
            datos['OP_OBSERVACION'] = comentario
    elif accion == 'anular':
        if estado not in ('pdt_programar', 'en_ejecucion', 'culminado') and not regular:
            raise ValueError('No se puede anular un caso en esta etapa.')
        motivo = str(entrada.get('motivo') or entrada.get('comentario') or '').strip()[:1000]
        if not motivo:
            raise ValueError('Escribe el motivo de anulación.')
        datos.update({
            'OP_ESTADO': 'extorno', 'OP_ESTADO_ANTERIOR': estado,
            'OP_MOTIVO_ANULACION': motivo, 'OP_ANULADO_EN': momento, 'OP_ANULADO_POR': usuario,
            'OP_EXTORNO_ESTADO': 'Pendiente', 'OP_ESTATUS': 'Pendiente de devolución',
        })
    elif accion == 'iniciar':
        if estado != 'en_ejecucion':
            raise ValueError('Solo se inicia un caso en ejecución.')
        datos.update({'OP_ESTADO': 'en_ejecucion', 'OP_SUBESTADO': '',
                      'OP_FECHA_INICIO': str(datos.get('OP_FECHA_INICIO') or '').strip() or momento})
    else:
        raise ValueError('Acción no válida.')
    _guardar(fila, datos, usuario, accion)
    return fila_operacion(fila.id, fila.key_value, datos)


def guardar_extorno(key, monto, comentario, foto_url, usuario='Desconocido'):
    modulo, fila, datos = _fila(key)
    if estado_operacion(datos) != 'extorno':
        raise ValueError('El caso no está en la pestaña Extorno.')
    if str(datos.get('OP_EXTORNO_ESTADO') or '').strip().lower() == 'extornado':
        raise ValueError('El extorno de este caso ya fue registrado.')
    if not str(foto_url or '').strip():
        raise ValueError('Adjunta la captura del depósito de extorno.')
    texto = str(monto if monto is not None else '').strip().replace(',', '.')
    try:
        valor = Decimal(texto)
    except (InvalidOperation, ValueError):
        raise ValueError('Escribe un monto de extorno válido.')
    if valor < 0:
        raise ValueError('El monto de extorno no puede ser negativo.')
    datos.update({
        'OP_EXTORNO_ESTADO': 'Extornado', 'OP_ESTATUS': 'Devolución',
        'OP_EXTORNO_MONTO': str(valor.quantize(Decimal('0.01'))),
        'OP_EXTORNO_FECHA': ahora(),
        'OP_EXTORNO_FOTO': str(foto_url).strip(),
        'OP_EXTORNO_COMENTARIO': str(comentario or '').strip()[:1000],
        'OP_EXTORNO_USUARIO': usuario,
    })
    _guardar(fila, datos, usuario, 'extornar')
    return fila_operacion(fila.id, fila.key_value, datos)


def guardar_comprobante(key, foto_url, usuario='Desconocido'):
    modulo, fila, datos = _fila(key)
    from services import regularizacion as reg
    regular = reg.regularizable_operacion(datos)
    if estado_operacion(datos) not in ('en_ejecucion', 'culminado', 'documentado') and not regular:
        raise ValueError('El comprobante solo se adjunta en casos en ejecución, culminados o documentados.')
    if not str(foto_url or '').strip():
        raise ValueError('Adjunta la foto del comprobante.')
    datos['OP_COMPROBANTE_FOTO'] = str(foto_url).strip()
    _guardar(fila, datos, usuario, 'comprobante')
    return fila_operacion(fila.id, fila.key_value, datos)


def guardar_reporte(key, fecha, comentario, fotos_urls, usuario='Desconocido'):
    modulo, fila, datos = _fila(key)
    from services import regularizacion as reg
    regular = reg.regularizable_operacion(datos)
    if estado_operacion(datos) != 'culminado' and not regular:
        raise ValueError('El reporte fotográfico solo aplica a un caso en Culminado.')
    if not fotos_urls:
        raise ValueError('Adjunta al menos una foto del reporte.')
    fecha = str(fecha or '').strip()
    try:
        datetime.strptime(fecha, '%Y-%m-%d')
    except ValueError:
        raise ValueError('Escribe una fecha válida para el reporte.')
    momento = ahora()
    anterior = datos.get('OP_REPORTE') if isinstance(datos.get('OP_REPORTE'), dict) else {}
    fotos_previas = anterior.get('fotos') if isinstance(anterior.get('fotos'), list) else []
    fotos = list(dict.fromkeys(
        [str(u).strip() for u in (*fotos_previas, *fotos_urls) if str(u or '').strip()]
    ))
    reporte = dict(anterior)
    reporte.update({
        'fecha': fecha,
        'comentario': str(comentario or '').strip()[:1500],
        'fotos': fotos,
        'registrado_en': momento,
        'usuario': usuario,
    })
    datos.update({'OP_ESTADO': 'documentado', 'OP_ESTATUS': 'Conforme', 'OP_REPORTE': reporte})
    _guardar(fila, datos, usuario, 'documentar')
    return fila_operacion(fila.id, fila.key_value, datos)
