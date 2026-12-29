import json
import os
import re
import tempfile
import zipfile
from datetime import datetime
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from urllib.parse import urlsplit, unquote
from flask import Blueprint, render_template, session, jsonify, abort, request, send_file, current_app
from werkzeug.utils import secure_filename
from services.utilidades import login_required, get_menu_proyectos, puede_cotizaciones, audit_user
from services.identidades import nombre_usuario
from db import db
from models import Proyecto, NucleusData, RefacturableDetalle

bp = Blueprint('refacturable', __name__, url_prefix='/refacturable')


def _autorizar():
    if not puede_cotizaciones(session.get('user_id'), session.get('rol'), session.get('current_proyecto_nombre')):
        abort(403)


# Estados que NO entran a Liquidaciones: la cotización fue cancelada o
# rechazada, así que ya no hay nada que cobrar.
_ESTADOS_FUERA = ('cancelado', 'cancelada', 'anulado', 'anulada', 'rechazado', 'rechazada')


def _aprobada(datos):
    estado = str(datos.get('ESTADO COTIZACION') or '').strip().lower()
    return estado in ('aprobado', 'atendido', 'validado') or (
        bool(datos.get('FECHA APROBACION')) and estado not in _ESTADOS_FUERA)


def _ingresada(datos):
    """Un caso entra a Liquidaciones desde que se registra/genera la cotización,
    esté o no aprobada por el cliente (así se ve lo pendiente de cobrar). Solo
    quedan fuera los casos cancelados o rechazados."""
    if bool(datos.get('_LIQUIDACION_INGRESO')):
        return True
    estado = str(datos.get('ESTADO COTIZACION') or '').strip().lower()
    return estado not in _ESTADOS_FUERA



def _datos_fuente(cot_datos, fuente, cache=None):
    """Datos de una fuente de WO (una fila real o un sustento adicional).

    El sustento adicional ya vive dentro de `cot_datos` (la cotización parseada),
    así que se lee directo en lugar de serializarlo y volver a parsearlo.
    """
    from services.sustento import SustentoAdicional
    if isinstance(fuente, SustentoAdicional):
        return (cot_datos.get('_SUSTENTOS_ADICIONALES') or {}).get(fuente.wo, {})
    if cache is not None:
        if fuente.id not in cache:
            cache[fuente.id] = json.loads(fuente.data_json or '{}')
        return cache[fuente.id]
    return json.loads(fuente.data_json or '{}')


def _documentos(datos, obras, cache=None):
    from blueprints.cotizacion import _split_wos, _leer_evidencia_wo
    wos=_split_wos(datos.get('NUMERO WO'))
    if wos and any(_datos_fuente(datos, obras[w.lower()][1], cache).get('_COT_EVIDENCIA_MIGRADA') for w in wos if w.lower() in obras):
        datos={c:v for c,v in datos.items() if not c.startswith(('_EVIDENCIA_','_BITACORA_'))}
    fotos = {fase: [] for fase in ('inicio', 'proceso', 'cierre')}
    comentarios = {fase: str(datos.get('_BITACORA_' + fase.upper()) or '') for fase in fotos}
    for fase in fotos:
        valor = datos.get('_EVIDENCIA_' + fase.upper()) or []
        try:
            valor = json.loads(valor) if isinstance(valor, str) else valor
        except (ValueError, TypeError):
            valor = []
        fotos[fase] = [url for url in valor if isinstance(url, str)] if isinstance(valor, list) else []
    proyectos, estados = set(), []
    for wo in _split_wos(datos.get('NUMERO WO')):
        resultado = obras.get(str(wo).strip().lower())
        if not resultado:
            continue
        proyecto, fila = resultado
        for nombre in ('ENTEL', 'CLARO', 'INTEGRATEL'):
            if nombre in proyecto.nombre.upper():
                proyectos.add(nombre)
        try:
            origen = _datos_fuente(datos, fila, cache)
        except (ValueError, TypeError):
            origen = {}
        estado = str(origen.get('ESTADO DE EJECUCION') or origen.get('ESTADO EJECUCION') or 'Pendiente').strip()
        estados.append(estado if estado in ESTATUS else 'Pendiente')
        f, b = _leer_evidencia_wo(fila, datos=origen)
        for fase in fotos:
            fotos[fase] = list(dict.fromkeys(fotos[fase] + f[fase]))
            if b[fase] and b[fase] not in comentarios[fase]:
                comentarios[fase] += ('\n' if comentarios[fase] else '') + b[fase]
    proyecto = ', '.join(sorted(proyectos)) or str(datos.get('CLIENTE') or datos.get('PROYECTO') or '').upper()
    estado = 'Pendiente' if not estados or 'Pendiente' in estados else ('Stand by' if 'Stand by' in estados else 'Culminado')
    return fotos, comentarios, proyecto, estado


def _url_documento(valor):
    url = str(valor or '').strip()
    return url if url.startswith('/api/cotizacion/correo/') else ''


def _nombre_documento(valor, guardado=''):
    """Nombre visible del adjunto.

    Se usa el nombre original que se guardó al subirlo (``guardado``). Los
    adjuntos antiguos no lo tienen: solo existe el nombre técnico con el que se
    archivaron (por ejemplo ``correo_aprob_<código>.msg``), así que se devuelve
    ese para que la columna nunca quede vacía si hay archivo.
    """
    nombre = str(guardado or '').strip()
    if nombre:
        return nombre
    url = _url_documento(valor).split('?', 1)[0].rstrip('/')
    return url.rsplit('/', 1)[-1] if url else ''


def _registros(origen_ids=None, resumen=False, fuentes_control=None):
    from blueprints.cotizacion import _documentos_proveedor
    from blueprints.cotizacion import _PROYECTOS_WO_SUSTENTO, _split_wos
    from services.recursos_flm import familia as _familia
    from services.sustento import SustentoAdicional
    from services.cotizacion_ficha import fuente as fuente_ficha
    from models import LiquidacionNumero
    from services.liquidacion_numero import numero_liquidacion
    from sqlalchemy import func as _func

    # 1) Cotizaciones ingresadas y sus WO declarados (una sola lectura).
    consulta = (db.session.query(NucleusData, RefacturableDetalle, LiquidacionNumero, Proyecto)
                .join(Proyecto, Proyecto.id == NucleusData.proyecto_id)
                .outerjoin(RefacturableDetalle, RefacturableDetalle.origen_id == NucleusData.id)
                .outerjoin(LiquidacionNumero, LiquidacionNumero.origen_id == NucleusData.id)
                .filter(Proyecto.nombre == 'Cotizaciones'))
    if origen_ids is not None:
        consulta = consulta.filter(NucleusData.id.in_(origen_ids))
    filas = consulta.order_by(NucleusData.id).all()
    if not filas:
        return []
    proyecto = filas[0][3]
    casos = []
    wos_buscados = set()
    detalles, numeros, cache = {}, {}, {}
    for registro, detalle, numero, _proyecto in filas:
        try:
            datos = json.loads(registro.data_json)
        except (ValueError, TypeError):
            continue
        if _ingresada(datos):
            cache[registro.id] = datos
            if fuentes_control is not None:
                auditoria = (detalle.actualizado_por, detalle.actualizado_en) if detalle else ('', None)
                fuentes_control[registro.id] = (datos, auditoria)
            if detalle is not None:
                detalles[registro.id] = json.loads(detalle.data_json or '{}')
            if numero is not None:
                numeros[registro.id] = f'C-{numero.id:08d}'
            casos.append((registro, datos))
            for wo in _split_wos(datos.get('NUMERO WO')):
                if wo.strip():
                    wos_buscados.add(fuente_ficha(datos, wo).strip().lower())

    # 2) Filas de WO necesarias en UNA consulta. Antes se consultaba la base por
    #    cada WO de cada registro (N+1), lo que volvía la carga muy lenta.
    obras = {}
    if wos_buscados:
        consulta = (db.session.query(NucleusData, Proyecto)
            .join(Proyecto, Proyecto.id == NucleusData.proyecto_id)
            .filter(Proyecto.nombre.in_(_PROYECTOS_WO_SUSTENTO),
            _func.lower(NucleusData.key_value).in_(list(wos_buscados))))
        for fila, proyecto_obra in consulta.all():
            obras.setdefault(str(fila.key_value).strip().lower(), []).append((proyecto_obra, fila))
        for lista in obras.values():
            lista.sort(key=lambda par: par[0].id)

    nuevos = False
    for registro, _datos in casos:
        if registro.id not in numeros:
            numeros[registro.id] = numero_liquidacion(registro.id)
            nuevos = True
    registros = []
    for registro, datos in reversed(casos):
        seguimiento = detalles.get(registro.id, {})
        wos = _split_wos(datos.get('NUMERO WO'))
        adicionales = datos.get('_SUSTENTOS_ADICIONALES') or {}
        fam = _familia(datos.get('CLIENTE'))
        obras_registro = {}
        for wo in wos:
            clave = wo.lower()
            original = fuente_ficha(datos, wo)
            if not original:
                obras_registro[clave] = (proyecto, registro)
                continue
            if original.strip().casefold() in adicionales:
                obras_registro[clave] = (proyecto, SustentoAdicional(registro, original))
                continue
            elegido = None
            for par in obras.get(original.lower(), ()):
                if not fam or _familia(par[0].nombre) == fam:
                    elegido = par
                    break
            obras_registro[clave] = elegido or (proyecto, SustentoAdicional(registro, original))
        trabajos = [_datos_fuente(datos, obras_registro[w.lower()][1], cache) for w in wos]
        inicios = [str(w.get('INICIO EJECUCION'))[:10] for w in trabajos if w.get('INICIO EJECUCION')]
        finales = [str(w.get('FIN EJECUCION'))[:10] for w in trabajos if w.get('FIN EJECUCION')]
        monto_hw = _monto(datos.get('SUB TOTAL + FEE'))
        monto_cobra = _monto(seguimiento.get('monto_cobra'))
        margen = monto_cobra - monto_hw if monto_cobra is not None and monto_hw is not None else None
        fotos, comentarios, nombre_proyecto, ejecucion = _documentos(datos, obras_registro, cache)
        respaldo = {
            'sustento': any(fotos.values()) and (bool(datos.get('_SUSTENTO_VALIDADO')) or str(datos.get('ESTADO COTIZACION') or '').lower() == 'atendido'),
            'factura': bool(_url_documento(datos.get('ADJUNTO FACTURA PROVEEDOR'))),
            'correo': bool(_url_documento(datos.get('ADJUNTO CORREO CLIENTE'))),
            'cotizacion': str(datos.get('GENERADA') or '') == '1',
        }
        documentos = {nombre: ('No aplica' if seguimiento.get('no_aplica_' + nombre) == '1' else ('Completo' if completo else 'Pendiente')) for nombre, completo in respaldo.items()}
        aplicables = [estado for estado in documentos.values() if estado != 'No aplica']
        avance = round(100 * sum(estado == 'Completo' for estado in aplicables) / len(aplicables)) if aplicables else 100
        from services import flujo_cotizacion as flujo
        registros.append({
            **seguimiento,
            'id': registro.id,
            'cotizacion': datos.get('N° COTIZACION') or registro.key_value,
            'estado_cotizacion': datos.get('ESTADO COTIZACION') or '',
            'modulo_actual': flujo.modulo_actual(datos),
            'modulo_nombre': flujo.nombre_modulo(datos),
            'aprobada_cliente': _aprobada(datos),
            'tipo_gasto': datos.get('TIPO GASTO APROBACION') or '',
            'gestor': datos.get('SOLICITADO POR') or datos.get('GESTOR') or '',
            'correlativo': numeros[registro.id],
            'fecha_inicio': min(inicios) if inicios else str(datos.get('INICIO EJECUCION') or datos.get('OP_FECHA_PROGRAMADA')
                                                              or datos.get('FECHA INICIO OBRA') or '').strip()[:10],
            'fecha_fin': max(finales) if finales else str(datos.get('FIN EJECUCION') or datos.get('OP_FECHA_FIN')
                                                          or datos.get('FECHA FIN OBRA') or '').strip()[:10],
            'estatus': ejecucion,
            'nombre_proyecto': nombre_proyecto,
            'factura_proveedor': _url_documento(datos.get('ADJUNTO FACTURA PROVEEDOR')),
            'facturas_proveedor': [u for u in _documentos_proveedor(datos,'FACTURA') if _url_documento(u)],
            'ocs_proveedor': [u for u in _documentos_proveedor(datos,'OC') if _url_documento(u)],
            'correo_cliente': _url_documento(datos.get('ADJUNTO CORREO CLIENTE')),
            'nombre_correo': _nombre_documento(datos.get('ADJUNTO CORREO CLIENTE'),
                                               datos.get('NOMBRE CORREO CLIENTE')),
            'cotizacion_generada': respaldo['cotizacion'],
            'documentos': documentos,
            'avance': avance,
            'fotos': fotos,
            'comentarios': comentarios,
            'fases_fotograficas': sum(bool(archivos) for archivos in fotos.values()),
            'monto_factura_proveedor': _importe(_monto(datos.get('SUBTOTAL FACTURA PROVEEDOR'))),
            'estado_liquidacion': seguimiento.get('estado_liquidacion') or seguimiento.get('estado_expense') or 'Pendiente',
            'numero_wo': datos.get('NUMERO WO') or '',
            'sub_total': _importe(_sub_total_sin_fee(datos)),
            'monto_hw': _importe(monto_hw),
            'monto_cobra': _importe(monto_cobra),
            'margen': _importe(margen),
        })
        if resumen:
            registros[-1]['tiene_sustento'] = any(fotos.values())
            registros[-1].pop('fotos')
            registros[-1].pop('comentarios')
    # Confirmar al final evita expirar los objetos y volver a consultar cada fila
    # mientras se construye la respuesta cuando faltaban números históricos.
    if nuevos:
        db.session.commit()
    return registros


@bp.route('/')
@login_required
def index():
    return control()


@bp.route('/api/registros')
@login_required
def registros():
    _autorizar()
    return jsonify({'registros': _registros(resumen=request.args.get('resumen') == '1')})


# ── Vista Control (Excel de refacturables): primera versión paralela ──
# No cambia la tabla actual de Liquidaciones. Solo muestra otra forma de leer
# los mismos casos, con los nombres y columnas del Excel de control.

_PROYECTO_POR_FAMILIA = {
    'CLARO': 'FLM - CLARO',
    'ENTEL': 'FLM - ENTEL',
    'INTEGRATEL': 'FLM - INTEGRATEL',
    'PEXT': 'FLM - PEXT',
}

# Campo de FM Office según cómo lo guarda cada FLM (el CM asociado vive en ese proyecto).
_OFICINA_POR_PROYECTO = {
    'FLM - CLARO': ('FM Office', 'FM  Office Site', 'FM Office Site'),
    'FLM - ENTEL': ('fm_office', 'FM Office', 'Departamento'),
    'FLM - INTEGRATEL': ('Fm Office', 'FM Office', 'Region'),
    'FLM - PEXT': ('Departamento',),
}


def _tickets(datos):
    """CM/PM/PLM válidos declarados en la cotización."""
    from blueprints.cotizacion import _split_wos
    fuera = {'pendiente', 'no aplica', 'no tiene', 'sin wo', 'sin ticket'}
    return [str(wo).strip() for wo in _split_wos(datos.get('NUMERO WO'))
            if str(wo or '').strip() and str(wo).strip().lower() not in fuera]


def _site_id(datos):
    codigo = str(datos.get('CODIGO SITE') or '').strip()
    if codigo:
        return codigo
    # En registros históricos el código viene dentro de NOMBRE SITE ("10936_10936_CANCHAPILCA").
    site = str(datos.get('NOMBRE SITE') or '').strip()
    return site.split('_', 1)[0] if site else ''


def _fm_offices(casos):
    """FM Office de cada caso: se busca su CM en el proyecto FLM que corresponde."""
    from models import NucleusData, Proyecto
    from sqlalchemy import func as _func
    busqueda = {}
    for caso in casos:
        proyecto = _PROYECTO_POR_FAMILIA.get(caso['familia'])
        if not proyecto:
            continue
        for codigo in caso['tickets']:
            busqueda.setdefault(proyecto, set()).add(codigo.lower())
    if not busqueda:
        return {}
    ids = {p.nombre: p.id for p in Proyecto.query.filter(Proyecto.nombre.in_(list(busqueda))).all()}
    resultado = {}
    for nombre, codigos in busqueda.items():
        pid = ids.get(nombre)
        if not pid:
            continue
        claves = sorted(codigos)
        for inicio in range(0, len(claves), 900):
            lote = claves[inicio:inicio + 900]
            filas = (NucleusData.query
                     .filter(NucleusData.proyecto_id == pid,
                             _func.lower(NucleusData.key_value).in_(lote))
                     .with_entities(NucleusData.key_value, NucleusData.data_json))
            for clave, crudo in filas:
                try:
                    ticket = json.loads(crudo or '{}')
                except (ValueError, TypeError):
                    continue
                oficina = ''
                for campo in _OFICINA_POR_PROYECTO.get(nombre, ()):
                    oficina = str(ticket.get(campo) or '').strip()
                    if oficina:
                        break
                if oficina:
                    resultado[(nombre, str(clave).strip().lower())] = oficina
    return resultado


def _ordenes_control(datos):
    registros = datos.get('_PROVEEDOR_REGISTROS')
    ordenes = [str(r.get('oc') or '').strip() for r in registros if isinstance(r, dict)] if isinstance(registros, list) else []
    if not any(ordenes):
        ordenes = re.split(r'[,;\n]+', str(datos.get('NUMERO OC PROVEEDOR') or ''))
    return list(dict.fromkeys(n.strip() for n in ordenes if n.strip()))


def _facturas_control(datos):
    registros = datos.get('_PROVEEDOR_REGISTROS')
    facturas = [str(r.get('factura') or '').strip() for r in registros if isinstance(r, dict)] if isinstance(registros, list) else []
    if not any(facturas):
        facturas = re.split(r'[,;\n]+', str(datos.get('NUMERO FACTURA PROVEEDOR') or ''))
    return list(dict.fromkeys(n.strip() for n in facturas if n.strip()))


def _fee_control(datos, subtotal, total):
    try:
        items = json.loads(datos.get('ITEMS_JSON') or '[]')
    except (TypeError, ValueError):
        items = []
    if isinstance(items, list) and items:
        tasas = {_monto(str(item.get('fee', '')).rstrip('%')) if isinstance(item, dict) else None
                 for item in items}
        if len(tasas) == 1 and None not in tasas:
            return tasas.pop()
    return (total - subtotal) * 100 / subtotal if total is not None and subtotal else None


def _control_registros(origen_ids=None):
    """Casos de Liquidaciones con los campos y nombres del Excel de control."""
    from services.rendicion_presupuesto_cotizacion import proyecto as familia_cot
    from services.cotizacion_conceptos import clasificar
    from services.dashboard_liquidaciones import periodo_produccion
    from blueprints.cot_new import _depositos_caja_chica

    fuentes = {}
    base = _registros(origen_ids=origen_ids, resumen=True, fuentes_control=fuentes)
    if not base:
        return []
    casos = {}
    for r in base:
        datos, _ = fuentes[r['id']]
        familia = familia_cot(datos) or str(datos.get('CLIENTE') or r.get('nombre_proyecto') or '').strip().upper()
        casos[r['id']] = {'familia': familia, 'tickets': _tickets(datos)}
    oficinas = _fm_offices(casos.values())
    depositos = _depositos_caja_chica()

    filas = []
    for r in base:
        datos, (actualizado_por, actualizado_en) = fuentes[r['id']]
        familia = casos[r['id']]['familia']
        tickets = casos[r['id']]['tickets']
        ticket = str(datos.get('NUMERO WO') or '').strip() if tickets else ''
        proyecto_flm = _PROYECTO_POR_FAMILIA.get(familia)
        oficina = next((oficinas.get((proyecto_flm, t.lower())) for t in tickets
                        if oficinas.get((proyecto_flm, t.lower()))), '')
        tipo, subtipo = clasificar(datos)
        sub_total = _monto(r.get('sub_total'))
        total = _monto(r.get('monto_hw'))
        ordenes = _ordenes_control(datos)
        numeros_factura = _facturas_control(datos)
        registros_factura = [r for r in (datos.get('_PROVEEDOR_REGISTROS') or []) if isinstance(r, dict)] if isinstance(datos.get('_PROVEEDOR_REGISTROS'), list) else []
        facturas_detalle = [{'factura': str(r.get('factura') or '').strip(), 'oc': str(r.get('oc') or '').strip(),
                             'subtotal': _importe(_monto(r.get('subtotal'))), 'adjunto': _url_documento(r.get('url'))}
                            for r in registros_factura]
        if not facturas_detalle:
            facturas_detalle = [{'factura': n, 'oc': '', 'subtotal': '', 'adjunto': ''} for n in numeros_factura]
        subtotales = [_monto(r.get('subtotal')) for r in registros_factura]
        if any(s is not None for s in subtotales):
            total_facturado = _importe(sum((s for s in subtotales if s is not None), Decimal('0')))
        else:
            total_facturado = r.get('monto_factura_proveedor') or ''
        subtotal_por_oc = {}
        for f in registros_factura:
            oc_registro = str(f.get('oc') or '').strip()
            if oc_registro and _monto(f.get('subtotal')) is not None:
                subtotal_por_oc[oc_registro] = subtotal_por_oc.get(oc_registro, Decimal('0')) + _monto(f.get('subtotal'))
        montos_oc = {**(r.get('montos_oc') or {}), **(datos.get('_PROVEEDOR_MONTOS_OC') or {})}
        detalle_oc = [{'numero': n, 'monto': _importe(_monto(montos_oc.get(n))),
                       'monto_facturado': _importe(subtotal_por_oc.get(n)),
                       'adjuntos': [f['adjunto'] for f in facturas_detalle if f['oc'] == n and f['adjunto']]}
                      for n in ordenes]
        importes_oc = [_monto(oc['monto']) for oc in detalle_oc]
        costo_oc = (sum(importes_oc, Decimal('0'))
                    if importes_oc and all(m is not None for m in importes_oc)
                    else _monto(r.get('total_oc')))
        facturado = (sum((s for s in subtotales if s is not None), Decimal('0')) if any(s is not None for s in subtotales)
                     else _monto(r.get('monto_factura_proveedor')))
        diferencia_oc = sub_total - facturado if sub_total is not None and facturado is not None else None
        estado_oc = ('Pendiente' if not ordenes
                     else 'Observado' if diferencia_oc is not None and diferencia_oc < 0
                     else 'Cargada')
        fee = _fee_control(datos, sub_total, total)
        fecha_ejecucion = str(r.get('fecha_fin') or r.get('fecha_inicio') or '').strip()
        fotos = r['fases_fotograficas']
        reporte = ('Completo' if fotos == 3 or (fotos and datos.get('_SUSTENTO_VALIDADO'))
                   else 'Parcial' if fotos else 'Pendiente')
        adjunto = r['correo_cliente']
        nombre_adjunto = urlsplit(adjunto).path.rsplit('/', 1)[-1]
        asuntos = datos.get('_ADJUNTOS_ASUNTOS') or {}
        vinculadas = depositos.get(str(r['cotizacion']).strip().upper(), [])
        from services.operaciones_modulo import bitacora_operacion, estatus_operacion
        correos_ppto = (1 if r.get('correo_cliente') else 0) + sum(
            1 for e in (datos.get('_EVIDENCIAS_LIQUIDACION') or [])
            if isinstance(e, dict) and _expediente_extension(str(e.get('url') or ''), '') in ('.msg', '.eml'))
        comprobantes = sum(1 for f in facturas_detalle if f['adjunto'])
        reporte_presente = bool(fotos or datos.get('_SUSTENTO_PDF'))
        entregados = [1 if reporte_presente else 0, 1 if comprobantes else 0, 1 if r.get('cotizacion_generada') else 0,
                      1 if correos_ppto else 0]
        filas.append({
            'id': r['id'],
            'expense': r.get('numero_expense') or '',
            'anexo': r.get('codigo_ajb_ejb') or '',
            'numero_factura': ', '.join(numeros_factura),
            'total_facturado': total_facturado,
            'facturas_detalle': facturas_detalle,
            'po': ', '.join(ordenes),
            'detalle_oc': detalle_oc,
            'archivos_oc': r['ocs_proveedor'],
            'archivos_factura': r['facturas_proveedor'],
            'detalle_wo': [{'numero': t, 'fm_office': oficinas.get((proyecto_flm, t.lower()), '')} for t in tickets],
            'caja_chica': len(vinculadas),
            'monto_caja_chica': _importe(sum((_monto(d['monto']) or Decimal('0') for d in vinculadas), Decimal('0'))),
            'solicitudes_caja_chica': vinculadas,
            'correo_adjunto': adjunto,
            'correo_leer_asunto': bool(adjunto and nombre_adjunto not in asuntos
                                      and _expediente_extension(adjunto, '') in ('.eml', '.msg')),
            'cotizacion_generada': r['cotizacion_generada'],
            'gestor_hw': str(datos.get('NOMBRE CLIENTE') or '').strip(),
            'site_id': _site_id(datos),
            'site': str(datos.get('NOMBRE SITE') or r.get('site') or '').strip(),
            'fm_office': oficina or str(datos.get('FM OFFICE') or datos.get('FM Office') or '').strip(),
            'region': str(datos.get('REGION') or datos.get('DEPARTAMENTO') or '').strip(),
            'tipo': tipo,
            'subtipo': subtipo,
            'descripcion': str(datos.get('MOTIVO') or datos.get('OBJETIVO') or r.get('objetivo') or '').strip(),
            'fecha_ejecucion': fecha_ejecucion,
            'inicio_ejecucion': r.get('fecha_inicio') or '',
            'fin_ejecucion': r.get('fecha_fin') or '',
            'periodo': periodo_produccion(r),
            'condicion': 'Factura',
            'lpus': '',
            'cotizaciones_asociadas': 0,
            'total_oc': _importe(costo_oc),
            'valor_faltante': _importe(diferencia_oc),
            'estado_oc': estado_oc,
            'facturas': _importe(sub_total),
            'fee': _importe(fee),
            'total_fee': _importe(total),
            'reporte_fotografico': reporte,
            'reporte_si': 1 if reporte_presente else 0,
            'comprobante': comprobantes,
            'cotizacion': 1 if r.get('cotizacion_generada') else 0,
            'correo_ppto': correos_ppto,
            'correo_reporte': 1 if datos.get('ADJUNTO CORREO VALIDACION REPORTE') else 0,
            'documentacion': round(sum(entregados) * 100 / len(entregados)),
            'responsable': str(datos.get('OP_RESPONSABLE') or '').strip(),
            'gestor_culmino': nombre_usuario(datos.get('OP_CULMINADO_POR') or ''),
            'estatus_op': estatus_operacion(datos),
            'bitacora': ' | '.join(' · '.join(x for x in (e['fecha'], e['accion'], e['usuario'], e['detalle']) if x)
                                   for e in bitacora_operacion(datos)),
            'aplicabilidad': {campo: '1' if estado == 'No aplica' else '0'
                              for campo, estado in r['documentos'].items()},
            'status': r.get('estado_liquidacion') or 'Pendiente',
            'cliente': proyecto_flm or str(datos.get('CLIENTE') or familia or '').strip(),
            'repositorio': r.get('correlativo') or '',
            'mes': r.get('mes_cierre') or '',
            'ultimo_cambio_por': nombre_usuario(actualizado_por or ''),
            'ultimo_cambio': actualizado_en.strftime('%Y-%m-%d %H:%M') if actualizado_en else '',
            'creado_por': nombre_usuario(str(datos.get('COTIZADO POR') or datos.get('SOLICITADO POR') or '').strip()),
            'fecha_creacion': str(datos.get('FECHA') or '').replace('T', ' ')[:16],
            'modulo': r.get('modulo_nombre') or r.get('modulo_actual') or '',
            'ticket': ticket,
            'presupuesto': str(datos.get('N° COTIZACION') or r.get('cotizacion') or '').strip(),
            'correo_asunto': asuntos.get(nombre_adjunto, ''),
            'documentador': nombre_usuario(datos.get('DOCUMENTADOR RESPONSABLE') or datos.get('ATENDIDO POR') or ''),
            'observaciones': r.get('observacion') or '',
            'estado_correo': r.get('estado_correo') or 'Pendiente',
        })
    return filas


@bp.route('/control')
@login_required
def control():
    """Vista de Liquidaciones con las columnas del Excel de control."""
    _autorizar()
    return render_template('liquidaciones_control.html',
                           proyectos_list=get_menu_proyectos(session.get('user_id'), session.get('rol')))


@bp.route('/api/control/registros')
@login_required
def control_registros():
    _autorizar()
    return jsonify({'registros': _control_registros(), 'estados': ESTADOS_EXPENSE, 'estados_correo': ESTADOS_CORREO})


@bp.route('/api/control/asunto/<int:origen_id>')
@login_required
def control_asunto(origen_id):
    _autorizar()
    from services.correo_asunto import leer_asunto

    proyecto = Proyecto.query.filter_by(nombre='Cotizaciones').first()
    origen = db.session.get(NucleusData, origen_id)
    if not origen or not proyecto or origen.proyecto_id != proyecto.id:
        abort(404)
    datos = json.loads(origen.data_json or '{}')
    if not _ingresada(datos):
        abort(404)
    adjunto = _url_documento(datos.get('ADJUNTO CORREO CLIENTE'))
    extension = _expediente_extension(adjunto, '')
    if extension not in ('.eml', '.msg'):
        return jsonify(error='El adjunto no contiene un correo MSG o EML.'), 422
    try:
        with _expediente_fuente(adjunto, 'cotizacion/correo', proyecto) as fuente:
            asunto = leer_asunto(fuente, extension)
    except ValueError as error:
        return jsonify(error=str(error)), 422
    except Exception:
        current_app.logger.warning('No se pudo leer el correo de liquidación %s', origen_id, exc_info=True)
        return jsonify(error='No se pudo leer el asunto del correo adjunto.'), 422
    return jsonify(asunto=asunto)


@bp.route('/api/registros/<int:origen_id>/sustento')
@login_required
def sustento(origen_id):
    _autorizar()
    filas = _registros(origen_ids=[origen_id])
    if not filas:
        abort(404)
    fila = filas[0]
    from blueprints.cotizacion import _resolver_sustento_cot, _leer_evidencia_wo, _split_wos
    from services.sustento import efectivos
    from services.cotizacion_ficha import ficha as ficha_sustento, items_cotizacion, usa_ficha
    from services.lpu import listado
    origen = db.session.get(NucleusData, origen_id)
    try:
        datos = json.loads(origen.data_json or '{}') if origen else {}
    except (TypeError, ValueError):
        datos = {}
    claves_wo = _split_wos(datos.get('NUMERO WO'))
    wos_detalle = []
    for wo in (claves_wo or ['']):
        try:
            resolved = _resolver_sustento_cot(origen, wo, datos)
        except Exception:
            resolved = None
        if not resolved:
            wos_detalle.append({'wo': wo, 'encontrado': False})
            continue
        proyecto_wo, row_wo = resolved
        try:
            wf_data = json.loads(row_wo.data_json or '{}')
            if not isinstance(wf_data, dict):
                wf_data = {}
            wf_data = efectivos(datos, wf_data, len(claves_wo) <= 1)
            wf_data['_SUSTENTO_MANUAL'] = ficha_sustento(datos, wo)
            wf_data['_key'] = row_wo.key_value
            fotos_wo, bit_wo = _leer_evidencia_wo(row_wo, wf_data)
        except Exception:
            wf_data, fotos_wo, bit_wo = {'_SUSTENTO_MANUAL': {}}, {}, {}
        wos_detalle.append({'wo': wo, 'encontrado': True, 'proyecto_id': getattr(proyecto_wo, 'id', None),
                            'proyecto_nombre': getattr(proyecto_wo, 'nombre', ''), 'wo_data': wf_data,
                            'fotos_urls': fotos_wo, 'bitacoras': bit_wo})
    try:
        items_tabla = json.loads(datos.get('ITEMS_JSON') or '[]')
    except (TypeError, ValueError):
        items_tabla = []
    if not isinstance(items_tabla, list):
        items_tabla = []
    return jsonify({'registro': {
        **{campo: fila[campo] for campo in ('id', 'cotizacion', 'fecha_inicio', 'fecha_fin', 'fotos', 'comentarios')},
        'key': getattr(origen, 'key_value', '') if origen else '',
        'items': items_cotizacion(datos),
        'items_tabla': [i for i in items_tabla if isinstance(i, dict)],
        'lpu': listado() if usa_ficha(datos) else [],
        'wos': wos_detalle,
        'cotizacion_data': datos,
    }})


def _fotos_sustento(datos):
    """Todas las evidencias del sustento.

    Las fotos se guardan por tipo de gasto en claves ``SUSTENTO_FOTO <TIPO>``
    (texto con la URL), en ``_SUSTENTO_FOTOS_FORM`` (JSON) y, en registros
    nuevos, en ``FOTOS SUSTENTO`` (lista JSON). Se juntan todas sin repetir.
    """
    urls = []

    def agregar(valor):
        if isinstance(valor, str):
            texto = valor.strip()
            if not texto:
                return
            if texto[:1] in '[{':
                try:
                    agregar(json.loads(texto))
                except (ValueError, TypeError):
                    urls.append(texto)
                return
            urls.append(texto)
        elif isinstance(valor, list):
            for item in valor:
                agregar(item)
        elif isinstance(valor, dict):
            for item in valor.values():
                agregar(item)

    agregar(datos.get('FOTOS SUSTENTO'))
    agregar(datos.get('_SUSTENTO_FOTOS_FORM'))
    for clave, valor in datos.items():
        if str(clave).upper().startswith('SUSTENTO_FOTO'):
            agregar(valor)
    limpias = []
    for url in urls:
        if url not in limpias:
            limpias.append(url)
    return limpias


def _rendiciones():
    """Casos de Rendición con presupuesto GASTO COBRA que ya tienen depósito.

    Un caso entra a esta pestaña en el momento en que se registra el depósito
    (la acción 'depositar' guarda CODIGO DEPOSITO y ESTADO='DEPOSITADO'). Desde
    ahí viaja en paralelo con sus evidencias: foto del depósito, fotos de
    sustento y comentarios.
    """
    from services.rendicion_estados import estado_de, etapa_de

    proyecto = Proyecto.query.filter_by(nombre='Rendicion').first()
    if not proyecto:
        return []
    casos = []
    for fila in NucleusData.query.filter_by(proyecto_id=proyecto.id).order_by(NucleusData.id.desc()).all():
        try:
            datos = json.loads(fila.data_json or '{}')
        except (ValueError, TypeError):
            continue
        if str(datos.get('Tipo de presupuesto') or '').strip().upper() != 'GASTO COBRA':
            continue
        codigo = str(datos.get('CODIGO DEPOSITO') or '').strip()
        if not codigo:
            continue
        monto = _monto(datos.get('MONTO PAGO'))
        if monto is None:
            monto = _monto(datos.get('Monto total del depósito'))
        casos.append({
            'id': fila.id,
            'key': fila.key_value,
            'codigo': codigo,
            'estado': estado_de(datos),
            'etapa': etapa_de(datos),
            'fecha_pago': str(datos.get('FECHA PAGO') or '').replace('T', ' ')[:16],
            'monto': _importe(monto),
            'depositado_por': str(datos.get('DEPOSITADO POR') or ''),
            'tipo_presupuesto': str(datos.get('Tipo de presupuesto') or ''),
            # En liquidación estos casos se cobran al cliente como refacturables.
            'tipo_liquidacion': 'REFACTURABLE',
            'tipo_gasto': str(datos.get('Tipo de gasto') or ''),
            'motivo': str(datos.get('Motivo de la solicitud') or ''),
            'nombre_proyecto': str(datos.get('Nombre del proyecto') or ''),
            'site': str(datos.get('Nombre de site') or ''),
            'tecnico': str(datos.get('Técnico beneficiario') or ''),
            'documento': str(datos.get('Documento del beneficiario') or ''),
            'cm': str(datos.get('Número CM / PM / PLM') or ''),
            'foto_pago': str(datos.get('FOTO PAGO') or ''),
            'fotos': _fotos_sustento(datos),
            'comentario': str(datos.get('COMENTARIOS SUSTENTO') or ''),
            'fecha_sustento': str(datos.get('FECHA SUSTENTO') or ''),
        })
    return casos


@bp.route('/api/rendiciones')
@login_required
def rendiciones():
    _autorizar()
    return jsonify({'registros': _rendiciones()})


CAMPOS_MANUALES = {
    'monto_cobra', 'numero_expense',
    'estado_expense', 'observacion', 'mes_cierre', 'numero_po', 'codigo_ajb_ejb', 'estado_liquidacion',
    'periodo_ejecucion', 'total_oc', 'estado_correo', 'monto_por_oc',
    'no_aplica_sustento', 'no_aplica_factura', 'no_aplica_correo', 'no_aplica_cotizacion',
}
ESTATUS = ('Pendiente', 'Stand by', 'Culminado')
ESTADOS_CORREO = ('Pendiente', 'Aprobado', 'Observado')
ESTADOS_EXPENSE = ('En borrador', 'En revisión', 'Observado', 'Rechazado', 'Aprobado', 'Pendiente', 'Con PO')


def _monto(valor):
    if valor is None or str(valor).strip() == '':
        return None
    texto = re.sub(r'^(S/\.?|PEN)\s*', '', str(valor).strip(), flags=re.I).replace(' ', '')
    if ',' in texto and '.' in texto:
        texto = texto.replace(',', '') if texto.rfind('.') > texto.rfind(',') else texto.replace('.', '').replace(',', '.')
    elif ',' in texto:
        texto = texto.replace(',', '.')
    try:
        importe = Decimal(texto)
        if not importe.is_finite() or abs(importe) > Decimal('999999999999'):
            return None
        return importe.quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)
    except InvalidOperation:
        return None


def _importe(valor):
    return format(valor, '.2f') if valor is not None else ''


def _sub_total_sin_fee(datos):
    """Suma el valor de los ítems antes del FEE, con respaldo para ítems históricos.

    Las cotizaciones generadas guardan sus ítems en ITEMS_JSON. Las que no los
    tienen (registros históricos importados) devuelven None: no se inventa un
    importe que el usuario no registró.
    """
    try:
        items = json.loads(datos.get('ITEMS_JSON') or '[]')
    except (ValueError, TypeError):
        return None
    if not isinstance(items, list):
        return None
    total = Decimal('0')
    hay = False
    for item in items:
        if not isinstance(item, dict):
            continue
        base = _monto(item.get('valor_final'))
        if base is not None:
            total += base
            hay = True
            continue
        cantidad = _monto(item.get('cantidad'))
        unitario = _monto(item.get('valor_unitario_final'))
        if unitario is None:
            unitario = _monto(item.get('valor_unitario'))
        if cantidad is None or unitario is None:
            continue
        total += cantidad * unitario
        hay = True
    return total.quantize(Decimal('0.01'), rounding=ROUND_HALF_UP) if hay else None


@bp.route('/api/registros/<int:origen_id>', methods=['PATCH'])
@login_required
def guardar(origen_id):
    _autorizar()
    origen = db.session.get(NucleusData, origen_id)
    proyecto = Proyecto.query.filter_by(nombre='Cotizaciones').first()
    if not origen or not proyecto or origen.proyecto_id != proyecto.id:
        return jsonify({'error': 'Cotización no encontrada.'}), 404
    datos_origen = json.loads(origen.data_json)
    if not _ingresada(datos_origen):
        return jsonify({'error': 'La cotización fue cancelada o rechazada; ya no se edita en Liquidaciones.'}), 409
    cambios = request.get_json(silent=True)
    if not isinstance(cambios, dict) or not cambios or set(cambios) - CAMPOS_MANUALES:
        return jsonify({'error': 'Solo puedes editar los campos manuales de Liquidaciones.'}), 400
    nuevos = {}
    for campo, valor in cambios.items():
        if campo == 'monto_por_oc':
            if not isinstance(valor, dict) or not isinstance(valor.get('numero'), str):
                return jsonify({'error': 'El número de OC es inválido.'}), 400
            monto_enviado = valor.get('monto')
            texto_monto = str(monto_enviado if monto_enviado is not None else '').strip()
            importe_oc = _monto(texto_monto)
            if texto_monto and (importe_oc is None or importe_oc < 0):
                return jsonify({'error': 'El importe de la OC debe ser mayor o igual a cero.'}), 400
            nuevos[campo] = (valor['numero'], _importe(importe_oc))
            continue
        if not isinstance(valor, (str, int, float)) and valor is not None:
            return jsonify({'error': 'Valor de campo inválido.'}), 400
        valor = str(valor if valor is not None else '').strip()
        if len(valor) > (4000 if campo == 'observacion' else 200):
            return jsonify({'error': 'El texto supera el tamaño permitido.'}), 400
        if campo in ('monto_cobra', 'total_oc') and valor:
            numero = _monto(valor)
            if numero is None or numero < 0:
                return jsonify({'error': 'El monto debe ser un importe válido mayor o igual a cero.'}), 400
            valor = _importe(numero)
        if campo == 'estatus' and valor and valor not in ESTATUS:
            return jsonify({'error': 'Estatus inválido.'}), 400
        if campo in ('estado_expense', 'estado_liquidacion') and valor and valor not in ESTADOS_EXPENSE:
            return jsonify({'error': 'Estado Expense inválido.'}), 400
        if campo in ('fecha_fin', 'mes_cierre', 'periodo_ejecucion') and valor:
            formato = '%Y-%m-%d' if campo == 'fecha_fin' else '%Y-%m'
            try:
                datetime.strptime(valor, formato)
            except ValueError:
                return jsonify({'error': 'Fecha inválida.'}), 400
        if campo == 'estado_correo' and valor and valor not in ESTADOS_CORREO:
            return jsonify({'error': 'Estado de correo inválido.'}), 400
        if campo.startswith('no_aplica_') and valor not in ('', '0', '1'):
            return jsonify({'error': 'La opción No aplica es inválida.'}), 400
        nuevos[campo] = valor
    detalle = db.session.get(RefacturableDetalle, origen_id)
    if not detalle:
        detalle = RefacturableDetalle(origen_id=origen_id)
        db.session.add(detalle)
    seguimiento = json.loads(detalle.data_json or '{}')
    monto_por_oc = nuevos.pop('monto_por_oc', None)
    if monto_por_oc:
        numero, importe_oc = monto_por_oc
        ordenes = _ordenes_control(datos_origen)
        if numero not in ordenes:
            return jsonify({'error': 'La OC no está vinculada a esta liquidación.'}), 400
        seguimiento.setdefault('montos_oc', {})[numero] = importe_oc
    seguimiento.update(nuevos)
    detalle.data_json = json.dumps(seguimiento, ensure_ascii=False)
    detalle.actualizado_por = '' if session.get('silent_mode') else str(session.get('username') or session.get('user_id') or '')
    detalle.actualizado_en = datetime.utcnow()
    db.session.commit()
    if request.args.get('control') == '1':
        return jsonify(registro=_control_registros(origen_ids=[origen_id])[0])
    return jsonify({'registro': _registros(origen_ids=[origen_id],
                                           resumen=request.args.get('resumen') == '1')[0]})

@bp.route('/api/registros/<int:origen_id>/pdf')
@login_required
def descargar_pdf(origen_id):
    _autorizar()
    origen = db.session.get(NucleusData, origen_id)
    proyecto = Proyecto.query.filter_by(nombre='Cotizaciones').first()
    if not origen or not proyecto or origen.proyecto_id != proyecto.id:
        abort(404)
    datos = json.loads(origen.data_json or '{}')
    if not _ingresada(datos) or str(datos.get('GENERADA') or '') != '1':
        abort(409)
    from blueprints.cotizacion import _cotizacion_registro_pdf_response
    return _cotizacion_registro_pdf_response(origen)

def _expediente_nombre(valor, defecto=''):
    """Nombre seguro para dentro del ZIP, conservando tildes y espacios."""
    nombre = str(valor or '').replace('\\', '/').rsplit('/', 1)[-1]
    nombre = ''.join(c for c in nombre if ord(c) >= 32 and ord(c) != 127)
    nombre = nombre.replace('/', '-').replace('\\', '-').strip(' .')
    return nombre[:180] or defecto


def _expediente_extension(url, defecto):
    nombre = unquote(urlsplit(str(url or '')).path).rsplit('/', 1)[-1]
    extension = os.path.splitext(nombre)[1].lower()
    return extension if re.fullmatch(r'\.[a-z0-9]{1,8}', extension or '') else defecto


def _expediente_fuente(url, tipo, proyecto):
    from services.apoyo import evidencia_folder, evidencia_usa_b2, b2_cliente
    from blueprints.cotizacion import _cot_folder
    partes = urlsplit(str(url or ''))
    ruta = unquote(partes.path)
    patron = r'/api/(evidencia/foto|cotizacion/correo)/(\d+)/([^/]+)/([^/]+)'
    match = re.fullmatch(patron, ruta)
    if partes.scheme or partes.netloc or not match or match[1] != tipo:
        raise ValueError('Referencia no válida')
    pid, key, nombre = int(match[2]), match[3], match[4]
    if any(x in key or x in nombre for x in ('..', '\\', '\x00')):
        raise ValueError('Referencia no válida')
    if tipo == 'cotizacion/correo' and pid != proyecto.id:
        raise ValueError('Proyecto no válido')
    if evidencia_usa_b2():
        return b2_cliente().get_object(Bucket=current_app.config['B2_BUCKET'], Key=f'{key}/{nombre}')['Body']
    folder = evidencia_folder(pid, key) if tipo == 'evidencia/foto' else _cot_folder(pid, key)
    return open(os.path.join(folder, nombre), 'rb')


def _expediente_copiar(zf, fuente, destino, estado, limite):
    try:
        with zf.open(destino, 'w') as salida:
            while True:
                bloque = fuente.read(65536)
                if not bloque:
                    break
                estado[0] += len(bloque)
                if estado[0] > limite:
                    raise OverflowError('El expediente supera el tamaño máximo')
                salida.write(bloque)
    finally:
        fuente.close()


def _reporte_fotografico(zf, row, estado, limite):
    fotos = row.get('fotos') or {}
    comentarios = row.get('comentarios') or {}
    for fase in ('inicio', 'proceso', 'cierre'):
        for indice, url in enumerate(fotos.get(fase) or [], 1):
            try:
                fuente = _expediente_fuente(url, 'evidencia/foto', None)
                extension = _expediente_extension(url, '.jpg')
                _expediente_copiar(zf, fuente, f'{fase}_{indice:03d}{extension}', estado, limite)
            except OverflowError:
                raise
            except Exception:
                continue
    texto = '\n'.join(f'{fase.capitalize()}: {comentarios.get(fase)}'
                      for fase in ('inicio', 'proceso', 'cierre') if comentarios.get(fase))
    if texto:
        zf.writestr('Comentarios.txt', texto.encode('utf-8'))
    return bool(zf.namelist())


def _expediente_sustento(zf, row, prefijo, estado, limite):
    temporal = tempfile.TemporaryFile()
    try:
        with zipfile.ZipFile(temporal, 'w', zipfile.ZIP_DEFLATED) as interno:
            if not _reporte_fotografico(interno, row, estado, limite):
                return False
        temporal.seek(0)
        with zf.open(f'{prefijo}01_Sustento_de_obra.zip', 'w') as salida:
            while True:
                bloque = temporal.read(65536)
                if not bloque:
                    break
                salida.write(bloque)
        return True
    finally:
        temporal.close()


def _expediente_depositos(zf, datos, prefijo, estado, limite):
    """06: captura del pago registrado en Cotizaciones; 07: fotos de los depósitos de Caja Chica vinculados."""
    from models import CajaChicaSolicitud
    from blueprints.cot_new import _depositos_caja_chica
    from services import caja_chica as cc
    escritos = 0
    if datos.get('FOTO PAGO'):
        try:
            fuente = _expediente_fuente(datos['FOTO PAGO'], 'cotizacion/correo', Proyecto.query.filter_by(nombre='Cotizaciones').first())
            _expediente_copiar(zf, fuente, f'{prefijo}06_Captura_del_pago{_expediente_extension(datos["FOTO PAGO"], ".jpg")}', estado, limite)
            escritos += 1
        except OverflowError:
            raise
        except Exception:
            pass
    for d in _depositos_caja_chica().get(str(datos.get('N° COTIZACION') or '').strip().upper(), []):
        sol = db.session.get(CajaChicaSolicitud, d['id'])
        if not sol or not sol.deposito_foto or sol.deposito_foto.startswith('ren~'):
            continue
        try:
            contenido = cc.leer_foto(sol, sol.deposito_foto)
        except Exception:
            continue
        estado[0] += len(contenido)
        if estado[0] > limite:
            raise OverflowError('El expediente supera el tamaño máximo')
        zf.writestr(f'{prefijo}07_Deposito_Caja_Chica_{secure_filename(sol.codigo or str(sol.id))}{os.path.splitext(sol.deposito_foto)[1].lower()}', contenido)
        escritos += 1
    return escritos


def _expediente_escribir(zf, row, datos, origen, prefijo, estado, limite, incluir_depositos=True):
    """Escribe los 4 documentos del caso, sin subcarpetas."""
    from blueprints.cotizacion import _cotizacion_registro_pdf_response
    documentos = 0
    if _expediente_sustento(zf, row, prefijo, estado, limite):
        documentos += 1
    facturas=list(dict.fromkeys(([row['factura_proveedor']] if row.get('factura_proveedor') else [])+row.get('facturas_proveedor',[])))
    adjuntos=[('02_Factura_del_proveedor'+('' if i==0 else '_'+str(i+1)),url) for i,url in enumerate(facturas)]
    adjuntos.extend(('05_OC_del_proveedor_'+str(i+1),url) for i,url in enumerate(row.get('ocs_proveedor',[])))
    for etiqueta,url in adjuntos:
        try:
            fuente = _expediente_fuente(url, 'cotizacion/correo', Proyecto.query.filter_by(nombre='Cotizaciones').first())
            extension = _expediente_extension(url, '.pdf')
            _expediente_copiar(zf, fuente, f'{prefijo}{etiqueta}{extension}', estado, limite)
            documentos += 1
        except OverflowError:
            raise
        except Exception:
            pass
    if row.get('correo_cliente'):
        try:
            fuente = _expediente_fuente(row['correo_cliente'], 'cotizacion/correo', Proyecto.query.filter_by(nombre='Cotizaciones').first())
            nombre = str(row.get('nombre_correo') or '').strip()
            if not nombre:
                nombre = unquote(urlsplit(str(row['correo_cliente'])).path).rsplit('/', 1)[-1]
            asunto = os.path.splitext(_expediente_nombre(nombre))[0]
            extension = _expediente_extension(row['correo_cliente'], '.msg')
            destino = f'{prefijo}03_Correo_del_cliente - {asunto}{extension}' if asunto else f'{prefijo}03_Correo_del_cliente{extension}'
            _expediente_copiar(zf, fuente, destino, estado, limite)
            documentos += 1
        except OverflowError:
            raise
        except Exception:
            pass
    if incluir_depositos:
        documentos += _expediente_depositos(zf, datos, prefijo, estado, limite)
    adicionales = datos.get('_EVIDENCIAS_LIQUIDACION') or []
    if adicionales:
        proyecto = db.session.get(Proyecto, origen.proyecto_id)
        for i, adjunto in enumerate(adicionales, 1):
            url = adjunto['url']
            nombre = _expediente_nombre(adjunto.get('nombre'), 'Evidencia' + _expediente_extension(url, '.pdf'))
            fuente = _expediente_fuente(url, 'cotizacion/correo', proyecto)
            _expediente_copiar(zf, fuente, f'{prefijo}08_Evidencia_adicional_{i:02d}_{nombre}', estado, limite)
            documentos += 1
    if str(datos.get('GENERADA') or '') == '1':
        pdf = _cotizacion_registro_pdf_response(origen)
        if pdf.status_code != 200:
            raise ValueError('No se pudo generar la cotización')
        zf.writestr(f'{prefijo}04_Cotizacion_generada.pdf', pdf.get_data())
        documentos += 1
    return documentos


@bp.route('/api/registros/<int:origen_id>/expediente')
@login_required
def descargar_expediente(origen_id):
    """Expediente de los respaldos vinculados, sin consultar URLs externas."""
    _autorizar()
    origen = db.session.get(NucleusData, origen_id)
    proyecto = Proyecto.query.filter_by(nombre='Cotizaciones').first()
    if not origen or not proyecto or origen.proyecto_id != proyecto.id:
        abort(404)
    datos = json.loads(origen.data_json or '{}')
    if not _ingresada(datos):
        abort(409)
    row = next(iter(_registros(origen_ids=[origen_id])), None)
    if not row:
        abort(404)
    numero = secure_filename(row['correlativo']) or f'caso_{origen_id}'
    archivo = tempfile.TemporaryFile()
    estado = [0]
    solo_reporte = request.args.get('documentos') == 'reporte'
    try:
        with zipfile.ZipFile(archivo, 'w', zipfile.ZIP_DEFLATED) as zf:
            if solo_reporte:
                documentos = _reporte_fotografico(zf, row, estado, 250 * 1024 * 1024)
            else:
                documentos = _expediente_escribir(zf, row, datos, origen, '', estado, 250 * 1024 * 1024)
        if not documentos:
            raise ValueError('El expediente no tiene documentos disponibles')
        archivo.seek(0)
        return send_file(archivo, mimetype='application/zip', as_attachment=True,
                         download_name=f'{numero}-reporte-fotografico.zip' if solo_reporte else f'{numero}.zip', max_age=0)
    except OverflowError:
        archivo.close()
        return jsonify({'error': 'El expediente supera 250 MiB. Descarga los respaldos individualmente.'}), 413
    except Exception:
        archivo.close()
        current_app.logger.exception('No se pudo preparar el expediente %s', origen_id)
        return jsonify({'error': 'No se pudo preparar el expediente. Intenta nuevamente.'}), 500


@bp.route('/api/registros/expedientes', methods=['POST'])
@login_required
def descargar_expedientes():
    """Une varios expedientes en un solo ZIP, con una carpeta por caso."""
    _autorizar()
    datos_peticion = request.get_json(silent=True) or {}
    ids = datos_peticion.get('ids')
    if not isinstance(ids, list) or not ids:
        return jsonify({'error': 'Selecciona al menos un expediente.'}), 400
    seleccionados, vistos = [], set()
    for valor in ids:
        try:
            identificador = int(valor)
        except (TypeError, ValueError):
            continue
        if identificador not in vistos:
            vistos.add(identificador)
            seleccionados.append(identificador)
    if not seleccionados:
        return jsonify({'error': 'Selecciona al menos un expediente válido.'}), 400
    proyecto = Proyecto.query.filter_by(nombre='Cotizaciones').first()
    if not proyecto:
        abort(404)
    filas = {r['id']: r for r in _registros(origen_ids=seleccionados)}
    archivo = tempfile.TemporaryFile()
    estado = [0]
    escritos = 0
    carpetas = set()
    try:
        with zipfile.ZipFile(archivo, 'w', zipfile.ZIP_DEFLATED) as zf:
            for identificador in seleccionados:
                row = filas.get(identificador)
                if not row:
                    continue
                origen = db.session.get(NucleusData, identificador)
                if not origen or origen.proyecto_id != proyecto.id:
                    continue
                datos = json.loads(origen.data_json or '{}')
                if not _ingresada(datos):
                    continue
                carpeta = secure_filename(row['correlativo']) or f'caso_{identificador}'
                base, sufijo = carpeta, 2
                while carpeta in carpetas:
                    carpeta = f'{base}_{sufijo}'
                    sufijo += 1
                carpetas.add(carpeta)
                _expediente_escribir(zf, row, datos, origen, f'{carpeta}/', estado, 500 * 1024 * 1024,
                                     incluir_depositos=request.args.get('documentos') != 'liquidacion')
                escritos += 1
        if not escritos:
            raise ValueError('No hay expedientes disponibles para descargar')
        archivo.seek(0)
        return send_file(archivo, mimetype='application/zip', as_attachment=True,
                         download_name=f'Expedientes_{escritos}.zip', max_age=0)
    except OverflowError:
        archivo.close()
        return jsonify({'error': 'La descarga supera 500 MiB. Selecciona menos expedientes.'}), 413
    except Exception:
        archivo.close()
        current_app.logger.exception('No se pudieron preparar los expedientes seleccionados')
        return jsonify({'error': 'No se pudieron preparar los expedientes seleccionados.'}), 500


# ── Liquidaciones (vista nueva): casos con todas sus evidencias, ordenadas y descargables ──

def _generada(datos):
    """Entra desde que se genera la cotización (o ya pasó al cliente o después)."""
    from blueprints.cot_new import pestana_de
    return str(datos.get('GENERADA') or '') == '1' or pestana_de(datos) in ('cliente', 'aprobados', 'sustentar', 'atendido', 'compras', 'proveedor', 'oc', 'cajachica', 'transito')


@bp.route('/api/v2/cotizaciones')
@login_required
def v2_cotizaciones():
    """Una fila por cotización generada: estados, fechas y evidencias (con su enlace de descarga)."""
    _autorizar()
    from blueprints import cot_new
    from services.rendicion_presupuesto_cotizacion import monto_cotizacion, proyecto as familia_cot
    proyecto = Proyecto.query.filter_by(nombre='Cotizaciones').first()
    if not proyecto:
        return jsonify(cotizaciones=[])
    datos_por_id = {}
    for rid, crudo in (NucleusData.query.filter_by(proyecto_id=proyecto.id)
                       .with_entities(NucleusData.id, NucleusData.data_json)):
        try:
            datos = json.loads(crudo or '{}')
        except ValueError:
            continue
        if _ingresada(datos) and _generada(datos):
            datos_por_id[rid] = datos
    nombres = {p[0]: p[1] for p in cot_new.PESTANAS}
    filas = []
    for r in _registros(origen_ids=list(datos_por_id), resumen=True):
        datos = datos_por_id.get(r['id'])
        if datos is None:
            continue
        pestanas = cot_new.pestanas_de(datos)
        facturas = r.get('facturas_proveedor') or ([r['factura_proveedor']] if r.get('factura_proveedor') else [])
        ocs = r.get('ocs_proveedor') or []
        aplica_proveedor = cot_new.tipo_atencion(datos) in ('Proveedor', 'Tránsito') or bool(facturas or ocs)
        factura_oc = ('No aplica' if not aplica_proveedor or r['documentos'].get('factura') == 'No aplica'
                      else 'Completo' if facturas and ocs else 'Pendiente')
        evidencias = {
            'cotizacion': r['documentos'].get('cotizacion'), 'correo': r['documentos'].get('correo'),
            'sustento': r['documentos'].get('sustento'),
            'factura': factura_oc,
        }
        aplicables = [estado for estado in evidencias.values() if estado != 'No aplica']
        avance = round(100 * aplicables.count('Completo') / len(aplicables)) if aplicables else 100
        filas.append({
            'id': r['id'], 'correlativo': r['correlativo'], 'cotizacion': r['cotizacion'],
            'cliente': familia_cot(datos) or str(datos.get('CLIENTE') or r.get('nombre_proyecto') or '').strip().upper(),
            'site': datos.get('NOMBRE SITE') or '', 'wo': datos.get('NUMERO WO') or '',
            'objetivo': datos.get('OBJETIVO') or datos.get('MOTIVO') or '', 'supervisor': datos.get('SUPERVISOR') or '',
            'pestana': nombres.get(pestanas[0], pestanas[0]), 'pestana_clave': pestanas[0],
            'modulo': r.get('modulo_nombre') or r.get('modulo_actual') or '',
            'interaccion': cot_new.tipo_atencion(datos), 'estado_pago': cot_new.estado_pago(datos),
            'tipo_presupuesto': str(datos.get('TIPO DE GASTO') or '').strip(),
            'estado_operativo': cot_new.estado_operativo(datos), 'estatus': r.get('estatus') or '',
            'inicio_ejecucion': r.get('fecha_inicio') or '', 'fin_ejecucion': r.get('fecha_fin') or '',
            'monto': monto_cotizacion(datos.get('SUB TOTAL + FEE'), datos.get('ITEMS_JSON')) or '0.00',
            'subtotal_sin_fee': r.get('sub_total') or '',
            'fechas': {'solicitud': datos.get('FECHA') or '', 'cotizada': datos.get('FECHA COTIZADO') or datos.get('FECHA') or '', 'enviada': datos.get('FECHA ENVIO CLIENTE') or '',
                       'aprobada': datos.get('FECHA APROBACION') or '', 'pagada': datos.get('FECHA PAGO') or '',
                       'facturas': datos.get('FECHA FACTURA PROVEEDOR') or '', 'atendida': datos.get('FECHA ATENCION') or ''},
            'correo_cliente': r.get('correo_cliente') or '', 'nombre_correo': r.get('nombre_correo') or '',
            'numero_factura_proveedor': datos.get('NUMERO FACTURA PROVEEDOR') or '',
            'numero_oc_proveedor': datos.get('NUMERO OC PROVEEDOR') or '',
            'monto_factura_proveedor': r.get('monto_factura_proveedor') or '',
            'facturas': facturas, 'ocs': ocs, 'generada': bool(r.get('cotizacion_generada')),
            'tiene_sustento': bool(r.get('tiene_sustento')),
            'evidencias_adicionales': datos.get('_EVIDENCIAS_LIQUIDACION') or [],
            'evidencias': evidencias, 'avance': avance,
            'seguimiento': {k: r.get(k) or '' for k in ('codigo_ajb_ejb', 'numero_expense', 'estado_liquidacion', 'mes_cierre', 'numero_po', 'observacion')},
        })
    return jsonify(cotizaciones=filas)


def _cc_url(sol, nombre):
    return '/mobile/caja-chica/foto/%d/%s' % (sol.id, nombre) if nombre else ''


def _cc_caso(sol):
    """Solicitud de Caja Chica con sus montos y evidencias (enlaces de descarga)."""
    from services import caja_chica as cc
    datos = cc.a_dict(sol, gestion=True)
    rendidos = [i for i in sol.items if i.estado in ('APROBADO', 'EN_REVISION')]
    gastado = sum((i.monto_gastado or Decimal('0') for i in rendidos), Decimal('0'))
    boletas, evidencias = [], []
    for item in datos['items']:
        for n, nombre in enumerate(item.get('fotos') or [], 1):
            boletas.append({'url': _cc_url(sol, nombre), 'titulo': '%s · boleta %d' % (item['tipo_gasto'], n)})
        for n, nombre in enumerate(item.get('evidencias') or [], 1):
            evidencias.append({'url': _cc_url(sol, nombre), 'titulo': '%s · evidencia %d' % (item['tipo_gasto'], n)})
    tipos = sorted({('Refacturable' if 'refact' in str(i.get('tipo_presupuesto') or '').lower() else 'Gasto Cobra') for i in datos['items']})
    correo = (datos.get('revision') or {}).get('archivo')
    return {
        'id': sol.id, 'codigo': sol.codigo, 'tecnico': sol.tecnico, 'documento': sol.documento, 'proyecto': sol.proyecto,
        'cotizacion': (datos.get('revision') or {}).get('cotizacion') or '', 'site': datos['formulario'].get('site') or '',
        'wo': datos['formulario'].get('wo') or '', 'motivo': sol.motivo or '', 'tipos': tipos,
        'estado': ' · '.join(nombre for clave, nombre in cc.PESTANAS.items() if clave in datos['etapas'])
                  or cc.ESTADO_SOLICITUD.get(sol.estado, sol.estado),
        'estado_clave': sol.estado,
        'creado': datos['creado'], 'depositado_en': datos['depositado_en'], 'total': datos['total'],
        'depositado': datos['deposito_monto'], 'gastado': cc.dinero(gastado),
        'devuelto': datos['devolucion_monto'] or '', 'por_rendir': cc.dinero(cc.montos_etapa(sol).get('por_rendir', Decimal('0'))) if sol.estado in ('DEPOSITADO', 'POR_DEVOLVER') else '0.00',
        'deposito': {'url': _cc_url(sol, sol.deposito_foto), 'titulo': 'Depósito ' + (sol.codigo or '')} if sol.deposito_foto else None,
        'devolucion': {'url': _cc_url(sol, sol.devolucion_foto), 'titulo': 'Devolución ' + (sol.codigo or '')} if sol.devolucion_foto else None,
        'correo': {'url': '/api/caja-chica/%d/correo-validacion' % sol.id, 'titulo': 'Correo de validación'} if correo else None,
        'boletas': boletas, 'evidencias': evidencias, 'comentario_deposito': datos.get('deposito_comentario') or '',
        'items': [{'concepto': i['tipo_gasto'], 'tipo': i.get('tipo_presupuesto') or '', 'monto': i['monto'], 'gastado': i['monto_gastado'],
                   'estado': cc.ESTADO_RENDICION.get(i['estado'], i['estado']), 'comprobante': i.get('comprobante') or ''} for i in datos['items']],
    }


@bp.route('/api/v2/caja-chica')
@login_required
def v2_caja_chica():
    """Una fila por solicitud de Caja Chica (sin anuladas ni eliminadas) con todas sus evidencias."""
    _autorizar()
    from sqlalchemy.orm import selectinload
    from models import CajaChicaSolicitud
    solicitudes = (CajaChicaSolicitud.query.filter(CajaChicaSolicitud.estado.notin_(('ANULADO', 'ELIMINADO')))
                   .options(selectinload(CajaChicaSolicitud.items)).order_by(CajaChicaSolicitud.id.desc()).all())
    return jsonify(solicitudes=[_cc_caso(s) for s in solicitudes])


def _cc_expediente_escribir(zf, sol, prefijo, estado, limite):
    """Expediente de una solicitud de Caja Chica: depósito, boletas, evidencias, devolución, correo y resumen."""
    from services import caja_chica as cc
    caso = _cc_caso(sol)
    escritos = 0

    def agregar(nombre_archivo, destino):
        nonlocal escritos
        if not nombre_archivo or nombre_archivo.startswith('ren~'):
            return
        try:
            contenido = cc.leer_foto(sol, nombre_archivo)
        except Exception:
            return
        estado[0] += len(contenido)
        if estado[0] > limite:
            raise OverflowError('El expediente supera el tamaño máximo')
        zf.writestr(prefijo + destino + os.path.splitext(nombre_archivo)[1].lower(), contenido)
        escritos += 1

    agregar(sol.deposito_foto, '01_Deposito')
    for item in sol.items:
        base = _expediente_nombre('%02d_%s' % (item.numero, item.tipo_gasto), 'item')
        for n, nombre in enumerate(json.loads(item.fotos or '[]'), 1):
            agregar(nombre, '02_Boletas/%s_boleta_%d' % (base, n))
        for n, nombre in enumerate(json.loads(item.evidencias or 'null') or ([item.evidencia] if item.evidencia else []), 1):
            agregar(nombre, '03_Evidencias/%s_evidencia_%d' % (base, n))
    agregar(sol.devolucion_foto, '04_Devolucion')
    correo = (cc.a_dict(sol, gestion=True).get('revision') or {}).get('archivo')
    agregar(correo, '05_Correo_de_validacion')
    lineas = ['Solicitud: %s' % caso['codigo'], 'Técnico: %s (%s)' % (caso['tecnico'], caso['documento']),
              'Proyecto: %s · Cotización: %s' % (caso['proyecto'], caso['cotizacion'] or '—'),
              'Site: %s · CM/PM/PLM: %s' % (caso['site'] or '—', caso['wo'] or '—'), 'Estado: %s' % caso['estado'],
              'Solicitado: S/ %s · Depositado: S/ %s · Gastado: S/ %s · Devuelto: S/ %s' % (caso['total'], caso['depositado'] or '0.00', caso['gastado'], caso['devuelto'] or '0.00'),
              'Comentario del depósito: %s' % (caso['comentario_deposito'] or '—'), '', 'Conceptos:']
    lineas += ['- %s (%s): solicitado S/ %s · gastado S/ %s · %s · %s' % (i['concepto'], i['tipo'] or '—', i['monto'], i['gastado'] or '0.00', i['estado'], i['comprobante'] or 'sin comprobante')
               for i in caso['items']]
    zf.writestr(prefijo + '00_Resumen.txt', '\n'.join(lineas).encode('utf-8'))
    return escritos


@bp.route('/api/v2/caja-chica/expedientes', methods=['POST'])
@login_required
def v2_caja_chica_expedientes():
    """ZIP con una carpeta por solicitud de Caja Chica elegida."""
    _autorizar()
    from models import CajaChicaSolicitud
    ids = (request.get_json(silent=True) or {}).get('ids')
    if not isinstance(ids, list) or not ids or len(ids) > 500 or any(type(i) is not int for i in ids):
        return jsonify(error='Selecciona solicitudes válidas.'), 400
    archivo = tempfile.TemporaryFile()
    estado, escritas = [0], 0
    try:
        with zipfile.ZipFile(archivo, 'w', zipfile.ZIP_DEFLATED) as zf:
            for sid in dict.fromkeys(ids):
                sol = db.session.get(CajaChicaSolicitud, sid)
                if not sol or sol.estado == 'ELIMINADO':
                    continue
                _cc_expediente_escribir(zf, sol, (secure_filename(sol.codigo or '') or 'solicitud_%d' % sid) + ('/' if len(ids) > 1 else '/'), estado, 500 * 1024 * 1024)
                escritas += 1
        if not escritas:
            raise ValueError('Sin solicitudes')
        archivo.seek(0)
        nombre = 'Expediente_%s.zip' % (secure_filename(db.session.get(CajaChicaSolicitud, ids[0]).codigo) if escritas == 1 else '%d_solicitudes' % escritas)
        return send_file(archivo, mimetype='application/zip', as_attachment=True, download_name=nombre, max_age=0)
    except OverflowError:
        archivo.close()
        return jsonify(error='La descarga supera 500 MiB. Elige menos solicitudes.'), 413
    except Exception:
        archivo.close()
        current_app.logger.exception('No se pudo preparar el expediente de Caja Chica')
        return jsonify(error='No se pudo preparar el expediente.'), 500


# Catálogo LPU: gestión disponible a quienes tienen acceso al módulo.
@bp.route('/lpu')
@login_required
def lpu_pagina():
    _autorizar()
    return render_template('lpu.html',proyectos_list=get_menu_proyectos(session.get('user_id'),session.get('rol')))


@bp.route('/api/lpu',methods=['GET','POST'])
@login_required
def lpu_registros():
    _autorizar()
    from services.lpu import listado,validar,serialize
    from models import LpuRegistro
    if request.method=='GET':return jsonify(registros=listado())
    try:datos=validar(request.get_json(silent=True))
    except ValueError as error:return jsonify(error=str(error)),400
    if LpuRegistro.query.filter_by(code=datos['code']).first():return jsonify(error='Ese código ya existe.'),409
    row=LpuRegistro(**datos,actualizado_por=audit_user() or '');db.session.add(row)
    from sqlalchemy.exc import IntegrityError
    try:db.session.commit()
    except IntegrityError:db.session.rollback();return jsonify(error='Ese código ya existe.'),409
    return jsonify(registro=serialize(row)),201


@bp.route('/api/lpu/<int:registro_id>',methods=['PATCH','DELETE'])
@login_required
def lpu_editar(registro_id):
    _autorizar()
    from models import LpuRegistro
    from services.lpu import validar,serialize
    row=db.session.get(LpuRegistro,registro_id)
    if not row:return jsonify(error='Registro LPU no encontrado.'),404
    if request.method=='DELETE':db.session.delete(row);db.session.commit();return jsonify(success=True)
    try:datos=validar(request.get_json(silent=True),parcial=True)
    except ValueError as error:return jsonify(error=str(error)),400
    for field,value in datos.items():setattr(row,field,value)
    row.actualizado_por=audit_user() or ''
    from sqlalchemy.exc import IntegrityError
    try:db.session.commit()
    except IntegrityError:db.session.rollback();return jsonify(error='Ese código ya existe.'),409
    return jsonify(registro=serialize(row))


@bp.route('/api/lpu/importar',methods=['POST'])
@login_required
def lpu_importar():
    _autorizar()
    from services.lpu import leer_excel
    from models import LpuRegistro
    archivo=request.files.get('archivo')
    if not archivo or not archivo.filename.lower().endswith('.xlsx'):return jsonify(error='Selecciona un archivo .xlsx.'),400
    content=archivo.read(20*1024*1024+1)
    if len(content)>20*1024*1024:return jsonify(error='El archivo supera 20 MB.'),400
    try:items=leer_excel(content)
    except ValueError as error:return jsonify(error=str(error)),400
    except Exception:return jsonify(error='No se pudo leer el Excel. Usa la plantilla LPU.'),400
    existing={r.code:r for r in LpuRegistro.query.all()};creados=actualizados=0
    for item in items:
        row=existing.get(item['code'])
        if row:actualizados+=1
        else:row=LpuRegistro();db.session.add(row);creados+=1
        for field,value in item.items():setattr(row,field,value)
        row.actualizado_por=audit_user() or ''
    from sqlalchemy.exc import IntegrityError
    try:db.session.commit()
    except IntegrityError:db.session.rollback();return jsonify(error='Otro usuario modificó un código. Reintenta la importación.'),409
    return jsonify(success=True,creados=creados,actualizados=actualizados)


@bp.route('/api/lpu/plantilla')
@bp.route('/api/lpu/exportar')
@login_required
def lpu_excel():
    _autorizar()
    from flask import send_file
    from services.lpu import excel
    plantilla=request.path.endswith('/plantilla')
    return send_file(excel(plantilla),as_attachment=True,download_name='Plantilla_LPU.xlsx' if plantilla else 'LPU.xlsx',mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
