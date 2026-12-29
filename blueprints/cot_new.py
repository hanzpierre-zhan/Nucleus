"""Cot_New: vista de Cotizaciones con el diseño de Caja Chica (pestañas, tuerca, tabla y detalle).

Lee las mismas filas del módulo Cotizaciones (NucleusData); no duplica datos. Las acciones
que ya existen se reutilizan desde /api/cotizacion/accion.
"""
import io
import json
import re
import unicodedata
from datetime import timedelta
from decimal import Decimal, InvalidOperation

from flask import Blueprint, abort, jsonify, render_template, request, send_file, session, url_for

from db import db
from models import CajaChicaSolicitud, HistorialCambios, NucleusData, Proyecto
from services import get_menu_proyectos, login_required
from services.cotizacion_conceptos import CATALOGO, SUBTIPO, TIPO, clasificar
from services.utilidades import puede_cotizaciones
from services import flujo_cotizacion as flujo

bp = Blueprint('cot_new', __name__)

# Pestañas en el orden del flujo: (clave, nombre, icono, color)
PESTANAS = (
    ('registro', 'Cotización', 'fa-pen-to-square', '#64748b'),
    ('cliente', 'Pdt. Aprobación', 'fa-user-check', '#f08a1c'),
    ('aprobados', 'Aprobados', 'fa-circle-check', '#16a34a'),
    ('cajachica', 'Caja chica', 'fa-wallet', '#16a34a'),
    ('transito', 'Tránsito', 'fa-shoe-prints', '#0891b2'),
    ('proveedor', 'Proveedor', 'fa-file-invoice', '#7c3aed'),
    ('oc', 'OC', 'fa-file-circle-check', '#0e7490'),
    ('compras', 'Compras', 'fa-cart-shopping', '#0891b2'),
    ('atendido', 'Atendido', 'fa-circle-check', '#16a34a'),
    ('cancelado', 'Anulado', 'fa-ban', '#94a3b8'),
)
SIN_DATO = {'', '-', '--', '—', 'NO TIENE', 'NO APLICA', 'N/A', 'NA', 'PENDIENTE', 'SIN WO', 'SIN SITE',
            'CM PENDIENTE', 'SITE PENDIENTE', 'POR DEFINIR'}
ESTADO_PESTANA = {
    'pdt. cotización': 'registro', 'pdt. cotizacion': 'registro',
    'en aprobación': 'cliente', 'en aprobacion': 'cliente', 'cotizado': 'cliente',
    'atendido': 'atendido', 'validado': 'atendido',
    'cancelado': 'cancelado', 'anulado': 'cancelado', 'anulada': 'cancelado',
}
# Campos que viajan a la pantalla (sin fotos, sustentos ni historial pesado).
CAMPOS = ('N° ORDEN', 'N° COTIZACION', 'FECHA', 'CLIENTE', 'NOMBRE CLIENTE', 'SUPERVISOR', 'NOMBRE SITE', 'NUMERO WO', 'MOTIVO',
          'OBJETIVO', 'DEPARTAMENTO', 'TIPO DE GASTO', 'TIPO DE COTIZACION', 'SUB TOTAL + FEE', 'ESTADO COTIZACION',
          'GESTOR', 'SOLICITADO POR', 'COTIZADO POR', 'FECHA COTIZADO', 'FECHA ENVIO CLIENTE', 'FECHA APROBACION',
          'TIPO GASTO APROBACION', 'NOMBRE DE PROVEEDOR', 'NUMERO FACTURA PROVEEDOR', 'NUMERO OC PROVEEDOR',
          'SUBTOTAL FACTURA PROVEEDOR', 'MOTIVO RECHAZO', 'FECHA RECHAZO', 'MOTIVO CANCELACION', 'FECHA CANCELACION',
          'CODIGO INTERNO', 'COMENTARIO APROBACION', 'ITEMS_JSON', 'ADJUNTO CORREO CLIENTE', 'NOMBRE CORREO CLIENTE',
          'ADJUNTO COTIZACION PROVEEDOR', 'ADJUNTO FACTURA PROVEEDOR', '_PROVEEDOR_REGISTROS', '_PROVEEDOR_MONTOS_OC', '_SUSTENTO_APROBADO',
          'OBSERVACION SUSTENTO', 'FECHA ATENCION', 'GENERADA', 'TIPO DE CONCEPTO', 'PROYECTO FLM', 'CODIGO SITE',
          'DISTRITO', 'PROVINCIA', 'REGION', 'COTIZADOR', 'COTIZADOR USUARIO', 'FECHA PAGO', 'FOTO PAGO', '_FOTOS_PAGO', 'PAGADO POR',
          'MONTO PAGADO', '_PAGO_PENDIENTE', '_TRANSITO_A_PROVEEDOR', 'MONTO TRANSITO', 'PROVISION',
          'FECHA FACTURA PROVEEDOR')


def _tiene_modulo(nombre):
    rol = str(session.get('rol') or '').strip().lower()
    if rol in ('zeno', 'suport'):
        return True
    if str(session.get('current_proyecto_nombre') or '').strip() == nombre:
        return True
    try:
        menu = get_menu_proyectos(session.get('user_id'), rol) or []
    except Exception:
        menu = []
    return any(str(getattr(p, 'nombre', '') or '').strip() == nombre for p in menu)


def _puede_flujo():
    return (puede_cotizaciones(session.get('user_id'), session.get('rol'), session.get('current_proyecto_nombre'))
            or any(_tiene_modulo(n) for n in ('Cotizaciones', 'Proveedor', 'Compras', 'Caja Chica', 'Operaciones', 'Documentacion')))


def _proyecto():
    modulo = Proyecto.query.filter_by(nombre='Cotizaciones').first()
    if not modulo:
        abort(404)
    if not _puede_flujo():
        abort(403)
    return modulo


def en_compras(datos):
    """True si la cotización se movió manualmente a la pestaña Compras."""
    return str((datos or {}).get('_EN_COMPRAS') or '').strip() in ('1', 'true', 'True')


def pestana_de(datos):
    if en_compras(datos):
        return 'compras'
    estado = str(datos.get('ESTADO COTIZACION') or '').strip().lower()
    if estado in ESTADO_PESTANA and ESTADO_PESTANA[estado] in ('registro', 'cliente', 'cancelado', 'atendido'):
        return ESTADO_PESTANA[estado]
    if estado in ('pdt. cotización', 'pdt. cotizacion', 'en aprobación', 'en aprobacion', 'cotizado',
                  'cancelado', 'anulado', 'anulada', 'atendido', 'validado'):
        return ESTADO_PESTANA.get(estado, 'registro')
    from services import operaciones_modulo as opmod
    if not opmod.aprobada_cliente(datos):
        return 'registro'
    if not tipo_atencion(datos) and not datos.get('_TRANSITO_A_PROVEEDOR') and str(datos.get('ESTADO COTIZACION') or '').strip().casefold() not in ('atendido', 'validado'):
        return 'aprobados'
    if opmod.servicio_completo(datos):
        return 'atendido'
    tipo = tipo_atencion(datos)
    if tipo == 'Proveedor':
        if not str(datos.get('FECHA PAGO') or '').strip():
            return 'proveedor'
        return 'oc'
    if tipo == 'Tránsito':
        if not str(datos.get('FECHA PAGO') or '').strip():
            return 'cajachica'
        if datos.get('_TRANSITO_A_PROVEEDOR'):
            return 'proveedor'
        return 'transito'
    if not tipo:
        return 'atendido'
    return 'cajachica'


def tipo_atencion(datos):
    """Caja Chica, Proveedor o Tránsito (cómo se atiende la cotización aprobada)."""
    return flujo.tipo_atencion(datos)


def documentos_proveedor(datos):
    """Factura, OC, subtotal y archivo de la factura completos."""
    try:
        subtotal_ok = Decimal(str(datos.get('SUBTOTAL FACTURA PROVEEDOR') or '').strip()) >= 0
    except InvalidOperation:
        subtotal_ok = False
    return subtotal_ok and all(str(datos.get(c) or '').strip() for c in
                               ('NUMERO FACTURA PROVEEDOR', 'NUMERO OC PROVEEDOR', 'ADJUNTO FACTURA PROVEEDOR'))


def por_pagar(datos):
    """Cotización aprobada que aún espera depósito/voucher u OC del proveedor."""
    return pestana_de(datos) in ('cajachica', 'proveedor', 'transito') and not str(datos.get('FECHA PAGO') or '').strip()


def en_proveedor(datos):
    """La cotización está en la pestaña Proveedor (pendiente de depósito o factura/OC)."""
    return pestana_de(datos) == 'proveedor'


def aprobada(datos):
    """Ya la aprobó el cliente (desde ahí corren el estado de pago y el operativo)."""
    from services import operaciones_modulo as opmod
    return opmod.aprobada_cliente(datos)


def estado_pago(datos):
    """Pendiente Depósito, Depositado Caja Chica, Depositado Proveedor, Depositado sin proveedor o Facturado Proveedor."""
    if not aprobada(datos):
        return ''
    tipo = tipo_atencion(datos)
    if not tipo:
        return ''
    if tipo in ('Proveedor', 'Tránsito') and documentos_proveedor(datos):
        return 'Facturado Proveedor'
    if not str(datos.get('FECHA PAGO') or '').strip():
        return 'Pendiente Depósito'
    if tipo == 'Proveedor':
        return 'Depositado Proveedor'
    return 'Depositado sin proveedor' if tipo == 'Tránsito' else 'Depositado Caja Chica'


def estado_operativo(datos):
    """Pdt. ejecutar, En ejecución, Ejecutado en campo (fechas de la ficha) o Sustentado (pasó a Atendido)."""
    if not aprobada(datos):
        return ''
    if pestana_de(datos) == 'atendido':
        return 'Sustentado'
    import re
    wos = [w.strip().casefold() for w in re.split(r'[,;|\n]+', str(datos.get('NUMERO WO') or '')) if w.strip()]
    ejecucion = datos.get('_EJECUCION_WO') if isinstance(datos.get('_EJECUCION_WO'), dict) else {}
    if len(wos) <= 1:
        unica = ejecucion.get(wos[0], {}) if wos else {}
        fechas = [{'inicio': str(datos.get('INICIO EJECUCION') or unica.get('inicio') or '').strip(),
                   'fin': str(datos.get('FIN EJECUCION') or unica.get('fin') or '').strip()}]
    else:
        fechas = [ejecucion.get(w, {}) for w in wos]
    if not any(f.get('inicio') or f.get('fin') for f in fechas):
        # Fechas puestas en Operaciones: fecha de programación y fecha de culminación.
        fechas = [{'inicio': str(datos.get('OP_FECHA_PROGRAMADA') or '').strip(),
                   'fin': str(datos.get('OP_FECHA_FIN') or '').strip()}]
    if all(f.get('fin') for f in fechas):
        return 'Ejecutado en campo'
    if any(f.get('inicio') or f.get('fin') for f in fechas):
        return 'En ejecución'
    return 'Pdt. ejecutar'


def falta_wo_site(datos):
    """Falta el N.º WO o el nombre del site (vacío o 'NO TIENE', 'PENDIENTE', etc.)."""
    vacio = lambda campo: str(datos.get(campo) or '').strip().upper() in SIN_DATO
    return pestana_de(datos) != 'cancelado' and (vacio('NUMERO WO') or vacio('NOMBRE SITE'))


def pestanas_de(datos):
    """Cada caso está en una sola etapa: cliente, Caja chica, Tránsito, Proveedor o Atendido.
    La etapa Operaciones vive ahora en su propio módulo."""
    base = pestana_de(datos)
    if base in ('cancelado', 'compras'):
        return [base]
    pestanas = [base]
    if falta_wo_site(datos):
        pestanas.append('pendientes')
    return pestanas


def etapa_regularizacion(datos):
    """Etapa pendiente de un caso regularizable, calculada por sus datos (no por el ESTADO).
    Caja Chica: al depositar pasa a Atendido. Tránsito: Caja Chica (sin depósito) -> Tránsito
    (depositado) -> Proveedor -> OC -> Atendido."""
    if en_compras(datos):
        return 'compras'
    tipo = tipo_atencion(datos)
    pago = bool(str(datos.get('FECHA PAGO') or '').strip())
    a_proveedor = bool(datos.get('_TRANSITO_A_PROVEEDOR'))
    if tipo == 'Proveedor':
        if not pago:
            return 'proveedor'
        return 'atendido' if documentos_proveedor(datos) else 'oc'
    if tipo == 'Tránsito':
        if not pago:
            return 'cajachica'
        if not a_proveedor:
            return 'transito'
        return 'atendido' if documentos_proveedor(datos) else 'proveedor'
    if tipo == 'Caja Chica':
        return 'atendido' if pago else 'cajachica'
    return 'atendido'


def etapas_regularizacion(datos):
    """Pestañas donde se ve un caso regularizable: su etapa pendiente y las siguientes
    de su flujo. Al regularizar y avanzar deja de mostrarse en las anteriores."""
    if en_compras(datos):
        return ['compras']
    pendiente = etapa_regularizacion(datos)
    tipo = tipo_atencion(datos)
    flujos = {
        'Caja Chica': ('cajachica', 'atendido'),
        'Tránsito': ('cajachica', 'transito', 'proveedor', 'oc', 'atendido'),
        'Proveedor': ('proveedor', 'oc', 'atendido'),
    }
    flujo = flujos.get(tipo, ('atendido',))
    if pendiente not in flujo:
        return [pendiente]
    return list(flujo[flujo.index(pendiente):])


def _monto(datos):
    from services.rendicion_presupuesto_cotizacion import monto_cotizacion
    return monto_cotizacion(datos.get('SUB TOTAL + FEE'), datos.get('ITEMS_JSON'))


def _depositos_caja_chica():
    """Solicitudes de Caja Chica vigentes por N.º de cotización: código de depósito y monto."""
    from models import CajaChicaSolicitud
    from services.caja_chica import ESTADO_SOLICITUD, revision_guardada
    indice = {}
    vigentes = (CajaChicaSolicitud.query
                .filter(CajaChicaSolicitud.estado.notin_(('ANULADO', 'ELIMINADO', 'RECHAZADO')))
                .with_entities(CajaChicaSolicitud.id, CajaChicaSolicitud.codigo, CajaChicaSolicitud.total,
                               CajaChicaSolicitud.tecnico, CajaChicaSolicitud.estado, CajaChicaSolicitud.historial,
                               CajaChicaSolicitud.deposito_foto)
                .order_by(CajaChicaSolicitud.id))
    for sid, codigo, total, tecnico, estado, historial, foto in vigentes:
        try:
            cotizacion = str(revision_guardada(json.loads(historial or '[]')).get('cotizacion') or '').strip().upper()
        except (TypeError, ValueError):
            continue
        if cotizacion and codigo:
            indice.setdefault(cotizacion, []).append({'id': sid, 'codigo': codigo, 'monto': '%.2f' % (total or 0),
                                                      'tecnico': tecnico or '', 'estado': ESTADO_SOLICITUD.get(estado, estado),
                                                              # Foto del depósito de Caja Chica (cuando ya se depositó).
                                                              'foto': '/mobile/caja-chica/foto/%d/%s' % (sid, foto) if foto else ''})
    return indice


def _filas():
    modulo = _proyecto()
    from services import regularizacion as reg
    modo_regularizacion = reg.activo('Cotizaciones')
    depositos = _depositos_caja_chica()
    from services.cotizacion_transito import indice_transito
    from services.rendicion_presupuesto_cotizacion import proyecto as familia_cotizacion
    transito = indice_transito()
    filas = []
    for rid, key, crudo in (NucleusData.query.filter_by(proyecto_id=modulo.id)
                            .with_entities(NucleusData.id, NucleusData.key_value, NucleusData.data_json)
                            .order_by(NucleusData.id.desc())):
        try:
            datos = json.loads(crudo or '{}')
        except ValueError:
            continue
        fila = {c: datos.get(c, '') for c in CAMPOS}
        try:
            fila['items'] = json.loads(datos.get('ITEMS_JSON') or '[]')
        except (TypeError, ValueError):
            fila['items'] = []
        fila.pop('ITEMS_JSON', None)
        fila['concepto_tipo'], fila['concepto_subtipo'] = clasificar(datos, fila['items'])
        pestanas = pestanas_de(datos)
        regularizable = reg.regularizable_cotizacion(datos, modo_regularizacion) and not en_compras(datos)
        if regularizable:
            # En modo regularización se ve en su etapa pendiente y en las siguientes de su flujo.
            pestanas = etapas_regularizacion(datos)
            if falta_wo_site(datos):
                pestanas.append('pendientes')
        fila.update(estado_pago=estado_pago(datos), estado_operativo=estado_operativo(datos),
                    documentos_ok=documentos_proveedor(datos),
                    anterior_noviembre=reg.anterior_a_noviembre(reg.fecha_cotizacion(datos)))
        inicio, fin = fechas_ejecucion(datos)
        pestana_cot = flujo.etapa_cotizacion(datos)
        pestana_prov = flujo.pestana_proveedor(datos)
        pestana_compra = flujo.pestana_compras(datos)
        fila.update(id=rid, key=key, pestanas=pestanas, monto=_monto(datos) or '0.00',
                    inicio_ejecucion=inicio, fin_ejecucion=fin,
                    familia=familia_cotizacion(datos) or str(datos.get('CLIENTE') or '').strip().upper(),
                    transito=transito.get(key),
                    vinculo_cc=datos.get('_CAJA_CHICA_SOLICITUD') if isinstance(datos.get('_CAJA_CHICA_SOLICITUD'), dict) else None,
                    regularizable=regularizable,
                    pestana_cot=pestana_cot, pestana_proveedor=pestana_prov, pestana_compras=pestana_compra,
                    modulo_actual=flujo.modulo_actual(datos), modulo_nombre=flujo.nombre_modulo(datos),
                    en_transito_caja=flujo.caja_chica_transito(datos),
                    depositos_cc=depositos.get(str(datos.get('N° COTIZACION') or key or '').strip().upper(), []))
        fila['SUPERVISOR'] = supervisor_homologado(fila['SUPERVISOR'], fila['familia'])
        filas.append(fila)
    return modulo, filas


def fechas_ejecucion(datos):
    """Primera fecha de inicio y última de fin entre los tickets de la cotización."""
    import re
    from services.dashboard_integratel import fecha

    tickets = {w.strip().casefold() for w in re.split(r'[,;|\n]+', str(datos.get('NUMERO WO') or '')) if w.strip()}
    guardadas = datos.get('_EJECUCION_WO')
    por_ticket = [v for k, v in guardadas.items() if isinstance(v, dict)
                  and str(k).strip().casefold() in tickets] if isinstance(guardadas, dict) else []
    resultado = []
    for campo, directo, programada, historico, extremo in (
        ('inicio', 'INICIO EJECUCION', 'OP_FECHA_PROGRAMADA', 'FECHA INICIO OBRA', min),
        ('fin', 'FIN EJECUCION', 'OP_FECHA_FIN', 'FECHA FIN OBRA', max),
    ):
        fechas = [f for registro in por_ticket if (f := fecha(registro.get(campo)))]
        valor = (extremo(fechas) if fechas else fecha(datos.get(directo))
                 or fecha(datos.get(programada)) or fecha(datos.get(historico)))
        resultado.append(valor.isoformat() if valor else '')
    return tuple(resultado)


def _proyectos_flm_permitidos():
    """Proyectos FLM asignados al usuario (zeno y vistas globales conservan todos)."""
    from services.alcance_proyectos import contexto
    alcance = contexto()
    if alcance is None:
        return list(PROYECTOS_FLM)
    familias = alcance.get('familias') or set()
    return [p for p in PROYECTOS_FLM if p.replace('FLM - ', '') in familias]


def _contexto_pagina():
    from services.cotizacion_solicitantes import solicitantes
    from blueprints.formularios_prueba import BANCOS
    from models import Usuario as UsuarioWeb
    proyectos_flm = _proyectos_flm_permitidos()
    responsables_todos = []
    for uid, nombre, username, rol in (UsuarioWeb.query.with_entities(
            UsuarioWeb.id, UsuarioWeb.nombre, UsuarioWeb.username, UsuarioWeb.rol).all()):
        if str(rol or '').strip().lower() == 'eliminado':
            continue
        etiqueta = (str(nombre or '').strip() or str(username or '').strip())
        if etiqueta:
            responsables_todos.append([uid, etiqueta])
    responsables_todos.sort(key=lambda x: x[1].casefold())
    return dict(tipos_concepto=list(CATALOGO), subtipos_concepto=CATALOGO, solicitantes=solicitantes(),
                nombres_cliente=NOMBRES_CLIENTE, supervisores=SUPERVISORES, supervisores_cliente=SUPERVISORES_CLIENTE,
                bancos=list(BANCOS), responsables=responsables_todos, proyectos_flm=proyectos_flm,
                proyecto_inicial='FLM - PEXT' if proyectos_flm == ['FLM - PEXT'] else '')


def _render_vista(modulo):
    modulo_row = _proyecto()
    rol = str(session.get('rol') or '').strip().lower()
    if modulo == 'cotizaciones':
        pestanas_vista = (
            ('cotizaciones', 'Cotización', 'fa-file-invoice', '#2563eb'),
            ('aprobacion', 'Pdt. Aprobación', 'fa-hourglass-half', '#f08a1c'),
            ('aprobados', 'Aprobados', 'fa-circle-check', '#16a34a'),
            ('cancelado', 'Anulado', 'fa-ban', '#94a3b8'),
        )
        grupos = (('Cotización', ('cotizaciones', 'aprobacion', 'aprobados')), ('Cierre', ('cancelado',)))
        titulo = 'Cotizaciones'
    elif modulo == 'proveedor':
        pestanas_vista = (
            ('proveedor', 'Proveedor', 'fa-file-invoice', '#7c3aed'),
            ('oc', 'OC', 'fa-file-circle-check', '#0e7490'),
            ('atendido', 'Atendido', 'fa-circle-check', '#16a34a'),
            ('cancelado', 'Anulado', 'fa-ban', '#94a3b8'),
        )
        grupos = (('Proveedor', ('proveedor', 'oc', 'atendido')), ('Cierre', ('cancelado',)))
        titulo = 'Proveedor'
    else:
        pestanas_vista = (
            ('compras', 'Compras', 'fa-cart-shopping', '#0891b2'),
            ('cancelado', 'Anulado', 'fa-ban', '#94a3b8'),
        )
        grupos = (('Compras', ('compras',)), ('Cierre', ('cancelado',)))
        titulo = 'Compras'
    por_clave = {p[0]: p for p in pestanas_vista}
    grupos_vista = tuple((nombre, [por_clave[k] for k in claves]) for nombre, claves in grupos)
    ctx = _contexto_pagina()
    ctx.update(pestanas=pestanas_vista, pestanas_grupos=grupos_vista, proyecto_id=modulo_row.id,
               modulo=modulo, titulo_vista=titulo,
               puede_gestionar=rol not in ('demo', 'contrata'),
               puede_eliminar=rol in ROLES_ELIMINAR and modulo == 'cotizaciones',
               puede_admin_campos=rol in ('zeno', 'suport') and modulo == 'cotizaciones',
               puede_reabrir_sustento=rol in ('zeno', 'suport', 'admin'),
               proyectos_list=get_menu_proyectos(session.get('user_id'), session.get('rol')))
    gestion_url = url_for(request.endpoint)
    dash_url = url_for(request.endpoint, vista='dash')
    if (request.args.get('vista') or '').strip().lower() == 'dash':
        from services import dash_modulos
        return render_template('modulo_dashboard.html', datos=dash_modulos.datos_modulo(modulo),
                               modo_actual='dash', gestion_url=gestion_url, dash_url=dash_url,
                               proyectos_list=ctx['proyectos_list'])
    ctx.update(gestion_url=gestion_url, dash_url=dash_url, modo_actual='gestion')
    return render_template('cot_new.html', **ctx)


@bp.get('/cot-new/')
@login_required
def pagina():
    if not (puede_cotizaciones(session.get('user_id'), session.get('rol'), session.get('current_proyecto_nombre'))
            or _tiene_modulo('Cotizaciones')):
        abort(403)
    return _render_vista('cotizaciones')


@bp.get('/proveedor/')
@login_required
def pagina_proveedor():
    if not _tiene_modulo('Proveedor'):
        abort(403)
    return _render_vista('proveedor')


@bp.get('/compras/')
@login_required
def pagina_compras():
    if not _tiene_modulo('Compras'):
        abort(403)
    return _render_vista('compras')


@bp.get('/api/cot-new/lista')
@login_required
def lista():
    modulo_vista = str(request.args.get('modulo') or '').strip().lower()
    if modulo_vista in ('proveedor', 'compras') and not _tiene_modulo(modulo_vista.capitalize()):
        abort(403)
    if not modulo_vista and not (puede_cotizaciones(session.get('user_id'), session.get('rol'), session.get('current_proyecto_nombre'))
                                 or _tiene_modulo('Cotizaciones')):
        abort(403)
    _, filas = _filas()
    if modulo_vista:
        campo = {'cotizaciones': 'pestana_cot', 'proveedor': 'pestana_proveedor',
                 'compras': 'pestana_compras'}.get(modulo_vista)
        if campo:
            salida = []
            for fila in filas:
                etapa = fila.get(campo)
                if not etapa:
                    continue
                fila = dict(fila)
                pendientes = 'pendientes' in (fila.get('pestanas') or []) and modulo_vista != 'compras' and etapa != 'cancelado'
                fila['pestanas'] = [etapa] + (['pendientes'] if pendientes else [])
                salida.append(fila)
            filas = salida
    from services import regularizacion as reg
    return jsonify(cotizaciones=filas, usuarios=_nombres_usuarios(), regularizacion=reg.activo('Cotizaciones'))


def _nombres_usuarios():
    """Usuario de Nucleus → nombre completo, para mostrar nombres legibles en vez del usuario."""
    from models import Usuario
    return {u.lower(): n.strip() for u, n in Usuario.query.with_entities(Usuario.username, Usuario.nombre) if u and (n or '').strip()}


# ── Edición de cualquier campo (solo zeno y suport): para corregir casos especiales ──
ROLES_ADMIN_CAMPOS = ('zeno', 'suport')
# La llave y lo interno (fotos, sustento, enlaces con Caja Chica, etc.) no se tocan desde aquí.
CAMPOS_NO_EDITABLES = {'N° COTIZACION', '_key'}


def _es_admin_campos():
    return str(session.get('rol') or '').lower() in ROLES_ADMIN_CAMPOS


def _campo_editable(campo, valor):
    return (campo not in CAMPOS_NO_EDITABLES and not str(campo).startswith('_')
            and not isinstance(valor, (dict, list)) and str(campo).strip() != '')


def _opciones_estado_cotizacion(modulo):
    """Opciones configuradas para el desplegable ESTADO COTIZACION (columnas manuales)."""
    from models import AppConfig
    config = AppConfig.query.filter_by(proyecto_id=modulo.id, clave='manual_columns').first()
    try:
        columnas = json.loads(config.valor or '[]') if config else []
    except (TypeError, ValueError):
        return []
    for columna in columnas if isinstance(columnas, list) else []:
        if (isinstance(columna, dict)
                and str(columna.get('nombre') or '').strip().upper() == 'ESTADO COTIZACION'
                and str(columna.get('tipo') or '').strip().lower() == 'lista'):
            return [str(opcion).strip() for opcion in (columna.get('opciones') or [])
                    if str(opcion).strip()]
    return []


@bp.get('/api/cot-new/admin-campos')
@login_required
def admin_campos():
    """Todos los campos editables de una cotización (texto plano), para la ventana de administrador."""
    if not _es_admin_campos():
        return jsonify(error='Solo zeno y suport pueden editar todos los campos.'), 403
    modulo = _proyecto()
    fila = NucleusData.query.filter_by(proyecto_id=modulo.id, key_value=str(request.args.get('key') or '').strip()).first()
    if not fila:
        return jsonify(error='Cotización no encontrada.'), 404
    datos = json.loads(fila.data_json or '{}')
    campos = [{'campo': k, 'valor': '' if v is None else str(v)} for k, v in datos.items() if _campo_editable(k, v)]
    opciones_estado = _opciones_estado_cotizacion(modulo)
    if opciones_estado:
        for campo in campos:
            if campo['campo'] == 'ESTADO COTIZACION':
                campo['opciones'] = opciones_estado
    return jsonify(key=fila.key_value, campos=sorted(campos, key=lambda x: x['campo'].casefold()))


@bp.post('/api/cot-new/admin-editar')
@login_required
def admin_editar():
    """Guarda los campos cambiados por zeno/suport: deja copia del registro y una línea por campo en el historial."""
    if not _es_admin_campos():
        return jsonify(error='Solo zeno y suport pueden editar todos los campos.'), 403
    from datetime import datetime
    from models import HistorialCambios, NucleusHistory
    entrada = request.get_json(silent=True) or {}
    cambios = entrada.get('cambios') or {}
    if not isinstance(cambios, dict) or not cambios:
        return jsonify(error='No hay cambios para guardar.'), 400
    modulo, fila, datos = _fila_cotizacion(entrada.get('key'))
    aplicados = {}
    for campo, valor in cambios.items():
        campo = str(campo)
        if not _campo_editable(campo, datos.get(campo, '')):
            return jsonify(error='El campo «%s» no se puede editar aquí.' % campo), 400
        nuevo = '' if valor is None else str(valor)
        anterior = '' if datos.get(campo) is None else str(datos.get(campo))
        if nuevo != anterior:
            aplicados[campo] = (anterior, nuevo)
    if not aplicados:
        return jsonify(error='Los valores son iguales a los guardados.'), 400
    db.session.add(NucleusHistory(proyecto_id=modulo.id, key_value=fila.key_value, data_json=fila.data_json))
    usuario = _usuario()
    for campo, (anterior, nuevo) in aplicados.items():
        datos[campo] = nuevo
        db.session.add(HistorialCambios(proyecto_id=modulo.id, usuario_id=session.get('user_id'), username=usuario,
                                        key_value=fila.key_value, campo_modificado=campo, valor_anterior=anterior,
                                        valor_nuevo=nuevo, fecha=datetime.utcnow()))
    fila.data_json = json.dumps(datos, ensure_ascii=False)
    db.session.commit()
    return jsonify(success=True, cambiados=len(aplicados))


@bp.get('/api/cot-new/detalle')
@login_required
def detalle_cotizacion():
    """Ficha completa para consulta: todos los campos, cambios, movimientos y Caja Chica vinculada.

    La lista solo lleva los campos de la tabla; este endpoint se llama al abrir el detalle
    (botón Ver detalle / ojo en Atendido) para no engordar /api/cot-new/lista.
    """
    modulo = _proyecto()
    key = str(request.args.get('key') or '').strip()
    if not key:
        return jsonify(error='Falta la clave de la cotización.'), 400
    fila = NucleusData.query.filter_by(proyecto_id=modulo.id, key_value=key).first()
    if not fila:
        return jsonify(error='Cotización no encontrada.'), 404
    try:
        datos = json.loads(fila.data_json or '{}')
    except (TypeError, ValueError):
        datos = {}
    if not isinstance(datos, dict):
        datos = {}

    cambios = []
    for cambio in (HistorialCambios.query
                   .filter_by(proyecto_id=modulo.id, key_value=key)
                   .order_by(HistorialCambios.id.asc())):
        fecha = cambio.fecha - timedelta(hours=5) if cambio.fecha else None
        cambios.append({
            'id': cambio.id,
            'fecha': fecha.strftime('%Y-%m-%d %H:%M:%S') if fecha else '',
            'usuario': cambio.username or '',
            'campo': cambio.campo_modificado or '',
            'anterior': cambio.valor_anterior or '',
            'nuevo': cambio.valor_nuevo or '',
        })

    caja_chica = None
    vinculo = datos.get('_CAJA_CHICA_SOLICITUD')
    if isinstance(vinculo, dict) and vinculo.get('id'):
        solicitud = db.session.get(CajaChicaSolicitud, vinculo['id'])
        if solicitud and solicitud.estado != 'ELIMINADO':
            from services import caja_chica as cc
            try:
                caja_chica = cc.a_dict(solicitud, gestion=True)
            except Exception:
                caja_chica = {'id': solicitud.id, 'codigo': solicitud.codigo, 'estado': solicitud.estado,
                              'total': str(solicitud.total or 0), 'tecnico': solicitud.tecnico or '',
                              'proyecto': solicitud.proyecto or ''}

    return jsonify(key=fila.key_value, id=fila.id, datos=datos,
                   historial_cambios=cambios, caja_chica=caja_chica)


@bp.post('/api/cot-new/exportar')
@login_required
def exportar():
    """Excel de las cotizaciones elegidas (la pestaña o todo), según su módulo."""
    entrada = request.get_json(silent=True)
    modulo_vista = ''
    if isinstance(entrada, dict):
        ids = entrada.get('ids')
        modulo_vista = str(entrada.get('modulo') or '').strip().lower()
    else:
        ids = entrada
    if not isinstance(ids, list) or not 1 <= len(ids) <= 10000 or any(type(i) is not int for i in ids):
        return jsonify(error='Selecciona cotizaciones válidas para exportar.'), 400
    if modulo_vista in ('proveedor', 'compras') and not _tiene_modulo(modulo_vista.capitalize()):
        abort(403)
    _, filas = _filas()
    por_id = {f['id']: f for f in filas}
    elegidas = [por_id[i] for i in dict.fromkeys(ids) if i in por_id]
    if modulo_vista in ('proveedor', 'compras'):
        archivo = _armar_excel_modulo(elegidas, modulo_vista, _nombres_usuarios())
        nombre = 'Proveedor.xlsx' if modulo_vista == 'proveedor' else 'Compras.xlsx'
    else:
        archivo = armar_excel(elegidas, _nombres_usuarios())
        nombre = 'Cotizaciones.xlsx'
    return send_file(archivo, as_attachment=True, download_name=nombre,
                     mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')


def _fecha_excel(valor):
    """Texto de fecha → datetime real (para que Excel la agrupe por año/mes/día). Si no se reconoce, queda el texto."""
    from datetime import date, datetime
    if isinstance(valor, datetime):
        return valor
    if isinstance(valor, date):
        return datetime(valor.year, valor.month, valor.day)
    texto = str(valor or '').strip().replace('T', ' ')
    if not texto:
        return None
    for formato, largo in (('%Y-%m-%d %H:%M:%S', 19), ('%Y-%m-%d %H:%M', 16), ('%Y-%m-%d', 10),
                           ('%d/%m/%Y %H:%M:%S', 19), ('%d/%m/%Y %H:%M', 16), ('%d/%m/%Y', 10)):
        try:
            return datetime.strptime(texto[:largo], formato)
        except ValueError:
            continue
    return texto


# Columnas del Excel en el orden del flujo: (bloque, color del encabezado, columnas).
BLOQUES_EXCEL = (
    ('Cotización', '173E76', ('N.º cotización', 'Fecha cotización', 'Proyecto', 'Cliente', 'Supervisor', 'Site',
                              'Número de Ticket', 'Descripción', 'Estado cotización', 'Solicitante', 'Cotizador',
                              'Tipo de gasto', 'Tipo de concepto', 'Subtipo de concepto', 'Fecha aprobación', 'Subtotal sin FEE', 'Sub total + FEE')),
    ('Caja chica / Proveedor', '166534', ('Tipo gasto aprobación', 'Estado de pago', 'Fecha pago',
                                          'Monto pagado', 'Monto Tránsito', 'Provisión (20 %)', 'Depósitos Caja Chica',
                                          'Acumulado Caja Chica', 'Fecha facturas proveedor')),
    ('Operaciones', '1D4ED8', ('Estado operativo', 'Inicio de ejecución', 'Fin de ejecución', 'Falta WO / site')),
)
COLUMNAS_FECHA = ('Fecha cotización', 'Fecha aprobación', 'Fecha pago', 'Fecha facturas proveedor', 'Inicio de ejecución', 'Fin de ejecución')
# Proyecto como se nombra en el menú: FLM Claro, FLM Entel...
PROYECTO_EXCEL = {'CLARO': 'FLM Claro', 'ENTEL': 'FLM Entel', 'INTEGRATEL': 'FLM Integratel', 'PEXT': 'FLM PEXT'}
def proyecto_excel(fila):
    familia = str(fila.get('familia') or fila.get('CLIENTE') or '').strip().upper()
    return PROYECTO_EXCEL.get(familia) or ('FLM ' + familia.title() if familia else None)


def interaccion_excel(fila):
    """El tipo se declara al aprobar. Señala los aprobados históricos sin dato."""
    etapa = (fila.get('pestanas') or [pestana_de(fila)])[0]
    if etapa in ('sustentar', 'atendido', 'compras'):
        return tipo_atencion(fila) or 'Sin registrar'
    return None


COLUMNAS_SOLES = ('Subtotal sin FEE', 'Sub total + FEE', 'Monto pagado', 'Monto Tránsito', 'Provisión (20 %)', 'Acumulado Caja Chica')
PAGO_EXCEL = {'Pendiente Depósito': 'Pendiente', 'Depositado Caja Chica': 'Depositado',
              'Depositado sin proveedor': 'Depositado', 'Facturado Proveedor': 'Facturado'}


def armar_excel(filas, usuarios=None):
    """Hoja "Cotizaciones": una fila por cotización, con las columnas en el orden del flujo
    (Cotización → Caja chica / Proveedor → Operaciones). Hoja "Descripciones": el detalle de cada
    cotización con sus montos, que suman lo mismo que la primera hoja. Listas para filtros y tablas dinámicas."""
    from openpyxl import Workbook
    from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    from openpyxl.utils import get_column_letter
    usuarios = usuarios or {}
    nombre = lambda u: usuarios.get(str(u or '').strip().lower(), str(u or '').strip())
    alias_cotizadores = {alias.lower(): usuario for alias, usuario in COTIZADORES}

    def nombre_cotizador(fila):
        autor = str(fila.get('COTIZADO POR') or '').strip()
        return usuarios.get(alias_cotizadores.get(autor.lower())) or nombre(autor)

    def dinero(v):
        try:
            return Decimal(str(v or '0').replace(',', '').replace('S/', '').strip() or '0').quantize(Decimal('0.01'))
        except (InvalidOperation, ValueError):
            return Decimal('0.00')
    monto = lambda v: dinero(v) if str(v or '').strip() else None

    def base_item(item):
        cantidad = monto(item.get('cantidad'))
        inicial = monto(item.get('valor_unitario'))
        final = monto(item.get('valor_unitario_final'))
        if final is None:
            final = inicial
        valor_final = monto(item.get('valor_final'))
        if valor_final is None and final is not None:
            valor_final = ((cantidad if cantidad is not None else 1) * final).quantize(Decimal('0.01'))
        return inicial, final, valor_final

    libro = Workbook()
    hoja = libro.active
    hoja.title = 'Cotizaciones'
    cabecera = [c for _, _, columnas in BLOQUES_EXCEL for c in columnas]
    hoja.append(cabecera)
    linea = Border(bottom=Side(style='thin', color='E2E8F0'))
    for fila in filas:
        depositos = fila.get('depositos_cc') or []
        bases = []
        for item in fila.get('items') or []:
            if not isinstance(item, dict):
                continue
            _, _, base = base_item(item)
            if base is not None or any(str(item.get(k) or '').strip() for k in ('texto', 'descripcion', 'valor_total')):
                bases.append(base)
        subtotal = sum(bases, Decimal('0.00')) if bases and all(v is not None for v in bases) else None
        tipo, subtipo = clasificar(fila, fila.get('items'))
        datos = {
            'N.º cotización': fila.get('N° COTIZACION') or fila.get('key'), 'Fecha cotización': fila.get('FECHA'),
            'Proyecto': proyecto_excel(fila), 'Cliente': fila.get('NOMBRE CLIENTE'),
            'Supervisor': fila.get('SUPERVISOR'), 'Site': fila.get('NOMBRE SITE'), 'Número de Ticket': fila.get('NUMERO WO'),
            'Descripción': fila.get('MOTIVO') or fila.get('OBJETIVO'), 'Estado cotización': fila.get('ESTADO COTIZACION'),
            'Solicitante': nombre(fila.get('SOLICITADO POR') or fila.get('GESTOR')),
            'Cotizador': nombre_cotizador(fila),
            'Tipo de gasto': fila.get('TIPO DE GASTO'), 'Fecha aprobación': fila.get('FECHA APROBACION'),
            'Tipo de concepto': tipo, 'Subtipo de concepto': subtipo,
            'Subtotal sin FEE': subtotal, 'Sub total + FEE': dinero(fila.get('monto')),
            'Tipo gasto aprobación': interaccion_excel(fila), 'Estado de pago': PAGO_EXCEL.get(fila.get('estado_pago'), fila.get('estado_pago')),
            'Fecha pago': fila.get('FECHA PAGO'),
            'Monto pagado': monto(fila.get('MONTO PAGADO')), 'Monto Tránsito': monto(fila.get('MONTO TRANSITO')),
            'Provisión (20 %)': monto(fila.get('PROVISION')),
            'Depósitos Caja Chica': ', '.join(d.get('codigo', '') for d in depositos),
            'Acumulado Caja Chica': sum((dinero(d.get('monto')) for d in depositos), Decimal('0.00')) if depositos else None,
            'Fecha facturas proveedor': fila.get('FECHA FACTURA PROVEEDOR'),
            'Estado operativo': fila.get('estado_operativo'), 'Inicio de ejecución': fila.get('inicio_ejecucion'),
            'Fin de ejecución': fila.get('fin_ejecucion'), 'Falta WO / site': 'Sí' if 'pendientes' in fila['pestanas'] else 'No',
        }
        for c in COLUMNAS_FECHA:
            datos[c] = _fecha_excel(datos[c])
        # Celdas vacías como vacías de verdad (None): un texto '' en una columna de fecha impide agruparla.
        hoja.append([(ILLEGAL_CHARACTERS_RE.sub('', v) or None) if isinstance(v, str) else v for v in (datos[c] for c in cabecera)])
        for n, columna in enumerate(cabecera, 1):
            celda, valor = hoja.cell(hoja.max_row, n), datos[columna]
            celda.border = linea
            if columna in COLUMNAS_SOLES and valor is not None:
                celda.number_format = '"S/" #,##0.00'
            elif columna in COLUMNAS_FECHA and valor is not None and not isinstance(valor, str):
                celda.number_format = 'dd/mm/yyyy hh:mm' if (valor.hour or valor.minute) else 'dd/mm/yyyy'

    # Encabezado con el color de su bloque; fila de títulos fija y filtros en todas las columnas.
    color = {c: tono for _, tono, columnas in BLOQUES_EXCEL for c in columnas}
    anchos = {'Descripción': 45, 'Número de Ticket': 22, 'Depósitos Caja Chica': 24}
    for n, columna in enumerate(cabecera, 1):
        titulo = hoja.cell(1, n)
        titulo.font = Font(bold=True, color='FFFFFF')
        titulo.fill = PatternFill('solid', fgColor=color[columna])
        titulo.alignment = Alignment(horizontal='center', vertical='center', wrap_text=True)
        largo = max([len(str(c.value or '')) for c in hoja[get_column_letter(n)][1:]] or [0])
        hoja.column_dimensions[get_column_letter(n)].width = anchos.get(columna) or min(40, max(12, largo + 2, len(columna) + 2))
    hoja.row_dimensions[1].height = 32
    hoja.freeze_panes = 'B2'
    hoja.auto_filter.ref = hoja.dimensions

    # Hoja 'Descripciones': el detalle de cada cotización, igual que en su ficha (una o varias filas por cotización).
    # Por cotización, 'Valor final' suma su Sub total, 'FEE' su FEE y 'Sub total + FEE' su total: ni más ni menos.
    desc = libro.create_sheet('Descripciones')
    cab_desc = ['N.º cotización', '#', 'Tipo', 'Descripción', 'Und', 'Cant.', 'V. unit. inicial', '% Terc.', 'V. tercerizado',
                'V. unit. final', 'Valor final', 'FEE %', 'FEE', 'Sub total + FEE', 'Comentarios']
    soles_desc = {'V. unit. inicial', 'V. tercerizado', 'V. unit. final', 'Valor final', 'FEE', 'Sub total + FEE'}
    desc.append(cab_desc)

    def numero(v):
        texto = str(v or '').replace(',', '').replace('%', '').strip()
        try:
            d = Decimal(texto) if texto else None
        except InvalidOperation:
            return texto
        if d is None or not d.is_finite():
            return texto or None
        return d if d != d.to_integral_value() else int(d)

    for fila in filas:
        n = 0
        for item in fila.get('items') or []:
            if not isinstance(item, dict):
                continue
            texto = str(item.get('texto') or item.get('descripcion') or '').strip()
            inicial, final, valor_final = base_item(item)
            total = monto(item.get('valor_total'))
            if total is None and valor_final is not None:
                total = (valor_final * (1 + dinero(item.get('fee')) / 100)).quantize(Decimal('0.01'))
            if not texto and not total:
                continue  # fila vacía del editor: no suma nada
            n += 1
            fee = total - valor_final if total is not None and valor_final is not None else None
            valores = [fila.get('N° COTIZACION') or fila.get('key'), n, item.get('tipo'), texto, item.get('und'),
                       numero(item.get('cantidad')), inicial, numero(item.get('tercerizado')), monto(item.get('valor_tercerizado')),
                       final, valor_final, numero(item.get('fee')), fee, total, item.get('comentarios')]
            desc.append([(ILLEGAL_CHARACTERS_RE.sub('', v) or None) if isinstance(v, str) else v for v in valores])
            for k, columna in enumerate(cab_desc, 1):
                celda = desc.cell(desc.max_row, k)
                celda.border = linea
                if columna in soles_desc and celda.value is not None:
                    celda.number_format = '"S/" #,##0.00'
    anchos_desc = {'N.º cotización': 20, '#': 6, 'Tipo': 16, 'Descripción': 55, 'Und': 8, 'Cant.': 8, '% Terc.': 9,
                   'FEE %': 8, 'Comentarios': 40}
    for k, columna in enumerate(cab_desc, 1):
        titulo = desc.cell(1, k)
        titulo.font = Font(bold=True, color='FFFFFF')
        titulo.fill = PatternFill('solid', fgColor='173E76')
        titulo.alignment = Alignment(horizontal='center', vertical='center', wrap_text=True)
        desc.column_dimensions[get_column_letter(k)].width = anchos_desc.get(columna, 15)
    desc.row_dimensions[1].height = 32
    desc.freeze_panes = 'B2'
    desc.auto_filter.ref = desc.dimensions
    archivo = io.BytesIO()
    libro.save(archivo)
    archivo.seek(0)
    return archivo


def _armar_excel_modulo(filas, modulo, usuarios=None):
    """Excel propio de Proveedor o Compras, con las columnas de su avance."""
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill
    usuarios = usuarios or {}
    nombre = lambda u: usuarios.get(str(u or '').strip().lower(), str(u or '').strip())
    libro = Workbook()
    hoja = libro.active
    hoja.title = 'Proveedor' if modulo == 'proveedor' else 'Compras'
    if modulo == 'proveedor':
        cabecera = ['N.° cotización', 'Cliente', 'Proyecto', 'Site', 'N.° Ticket', 'Descripción', 'Supervisor',
                    'Tipo de gasto', 'Sub total + FEE', 'Estado', 'Etapa', 'Fecha aprobación', 'Fecha pago',
                    'Monto pagado', 'Proveedor', 'N.° factura', 'N.° OC', 'Subtotal factura', 'Fecha factura proveedor',
                    'Documentos proveedor', 'Falta WO / site']
    else:
        cabecera = ['N.° cotización', 'Cliente', 'Proyecto', 'Site', 'N.° Ticket', 'Descripción', 'Supervisor',
                    'Tipo de gasto', 'Sub total + FEE', 'Estado', 'Etapa', 'Fecha aprobación', 'Motivo anulación',
                    'Fecha anulación']
    hoja.append(cabecera)
    for celda in hoja[1]:
        celda.font = Font(bold=True, color='FFFFFF')
        celda.fill = PatternFill('solid', fgColor='7C3AED' if modulo == 'proveedor' else '0891B2')
    etapas = {'proveedor': 'Proveedor', 'oc': 'OC', 'atendido': 'Atendido', 'cancelado': 'Anulado',
              'compras': 'Compras'}
    for fila in filas:
        etapa = fila.get('pestana_proveedor' if modulo == 'proveedor' else 'pestana_compras') or (fila.get('pestanas') or [''])[0]
        comun = [fila.get('N° COTIZACION') or fila.get('key'), fila.get('CLIENTE'), proyecto_excel(fila),
                 fila.get('NOMBRE SITE'), fila.get('NUMERO WO'), fila.get('MOTIVO') or fila.get('OBJETIVO'),
                 fila.get('SUPERVISOR'), fila.get('TIPO DE GASTO'),
                 float(fila.get('monto') or 0), fila.get('ESTADO COTIZACION'), etapas.get(etapa, etapa),
                 fila.get('FECHA APROBACION')]
        if modulo == 'proveedor':
            fila_excel = comun + [fila.get('FECHA PAGO'), fila.get('MONTO PAGADO'), fila.get('NOMBRE DE PROVEEDOR'),
                                  fila.get('NUMERO FACTURA PROVEEDOR'), fila.get('NUMERO OC PROVEEDOR'),
                                  fila.get('SUBTOTAL FACTURA PROVEEDOR'), fila.get('FECHA FACTURA PROVEEDOR'),
                                  'Completo' if fila.get('documentos_ok') else 'Pendiente',
                                  'Sí' if fila.get('pestanas') and 'pendientes' in fila.get('pestanas') else 'No']
        else:
            fila_excel = comun + [fila.get('MOTIVO CANCELACION'), fila.get('FECHA CANCELACION')]
        hoja.append(fila_excel)
    for n, _ in enumerate(cabecera, 1):
        from openpyxl.utils import get_column_letter
        hoja.column_dimensions[get_column_letter(n)].width = 20
    hoja.freeze_panes = 'A2'
    hoja.auto_filter.ref = hoja.dimensions
    archivo = io.BytesIO()
    libro.save(archivo)
    archivo.seek(0)
    return archivo


def _fijar_cotizaciones():
    """Crear y generar reutilizan los servicios de Cotizaciones, que trabajan sobre el módulo de la sesión."""
    modulo = _proyecto()
    session.pop('flm_resource_context', None)
    session['current_proyecto_id'], session['current_proyecto_nombre'] = int(modulo.id), modulo.nombre


@bp.post('/api/cot-new/agregar')
@login_required
def agregar():
    """Nueva cotización: mismo alta de Cotizaciones (numeración, GESTOR y validaciones)."""
    _fijar_cotizaciones()
    campos = (request.get_json(silent=True) or {}).get('data') or {}
    if isinstance(campos, dict) and (TIPO in campos or SUBTIPO in campos):
        if campos.get(SUBTIPO) not in CATALOGO.get(str(campos.get(TIPO)), ()):
            return jsonify(error='Selecciona un tipo y un subtipo de concepto válidos.'), 400
    from blueprints.rows import api_rows_add
    return api_rows_add()


ROLES_ELIMINAR = ('zeno', 'suport', 'supervisor')  # los mismos que en Cotizaciones (clásico)


@bp.post('/api/cot-new/eliminar')
@login_required
def eliminar():
    """Elimina las cotizaciones marcadas: mismo borrado de Cotizaciones (con respaldo en el historial)."""
    if str(session.get('rol') or '').strip().lower() not in ROLES_ELIMINAR:
        return jsonify(error='Solo administradores y supervisores pueden eliminar cotizaciones.'), 403
    _fijar_cotizaciones()
    from blueprints.rows import api_rows_delete
    return api_rows_delete()


@bp.post('/api/cot-new/guardar')
@login_required
def guardar():
    """Editor: guarda motivo, objetivo, FEE e ítems de una cotización ya registrada."""
    _fijar_cotizaciones()
    from blueprints.rows import api_rows_bulk_update
    datos = request.get_json(silent=True) or {}
    campos = datos.get('data') or {}
    if TIPO in campos or SUBTIPO in campos:
        if campos.get(SUBTIPO) not in CATALOGO.get(str(campos.get(TIPO)), ()):
            return jsonify(error='Selecciona un tipo y un subtipo de concepto válidos.'), 400
        campos['TIPO DE COTIZACION'] = campos[TIPO]
    permitidos = ('MOTIVO', 'OBJETIVO', 'SUPERVISOR', 'NUMERO WO', 'NOMBRE SITE', 'ITEMS_JSON', 'SUB TOTAL + FEE',
                  'TIEMPO DE ENTREGA', 'LUGAR DE ENTREGA', 'VALIDEZ DE LA OFERTA', 'CONDICIONES GENERALES',
                  TIPO, SUBTIPO, 'TIPO DE COTIZACION')
    return api_rows_bulk_update({'key': datos.get('key'), 'data': {k: v for k, v in campos.items() if k in permitidos}})


def _fila_cotizacion(key):
    modulo = _proyecto()
    fila = (NucleusData.query.filter_by(proyecto_id=modulo.id, key_value=str(key or '').strip())
            .with_for_update().first())
    if not fila:
        abort(404)
    return modulo, fila, json.loads(fila.data_json or '{}')


def _guardar(fila, datos, accion, usuario, detalle=''):
    """Guarda con historial y anota el movimiento; devuelve la fecha y hora de Perú."""
    from datetime import datetime, timedelta
    from models import NucleusHistory
    db.session.add(NucleusHistory(proyecto_id=fila.proyecto_id, key_value=fila.key_value, data_json=fila.data_json))
    ahora = (datetime.utcnow() - timedelta(hours=5)).strftime('%Y-%m-%d %H:%M:%S')
    datos.setdefault('_MOVIMIENTOS_PAGO', []).append({'accion': accion, 'por': usuario, 'fecha': ahora, 'detalle': detalle})
    if accion == 'pagar':
        datos['FECHA PAGO'] = ahora
        from services.operaciones_modulo import marcar_atendido_si_listo
        marcar_atendido_si_listo(datos, usuario, ahora)
    fila.data_json = json.dumps(datos, ensure_ascii=False)
    db.session.commit()
    return ahora


def _puede_mover():
    return str(session.get('rol') or '').strip().lower() not in ('demo', 'contrata')


def _usuario():
    from services.utilidades import audit_user
    return audit_user() or 'Desconocido'


@bp.post('/api/cot-new/pagar')
@login_required
def pagar():
    """Registra el pago (foto; fecha y hora automáticas): sale de Caja chica o Proveedor (ya está en Operaciones).
    En Proveedor el voucher de depósito se carga antes de Factura y OC."""
    if not _puede_mover():
        return jsonify(error='No tienes permisos para registrar pagos.'), 403
    entrada = request.get_json(silent=True) or {}
    modulo, fila, datos = _fila_cotizacion(entrada.get('key'))
    from services import regularizacion as reg
    regular = reg.regularizable_cotizacion(datos)
    if tipo_atencion(datos) not in ('Caja Chica', 'Proveedor', 'Tránsito') or (not regular and not aprobada(datos)):
        return jsonify(error='Esta cotización no está pendiente de pago.'), 409
    if not regular and str(datos.get('FECHA PAGO') or '').strip():
        return jsonify(error='El depósito/pago de esta cotización ya está registrado.'), 409
    from werkzeug.utils import secure_filename
    prefijo = '/api/cotizacion/correo/%d/%s/pago_' % (modulo.id, secure_filename(fila.key_value))
    recibidas = entrada.get('fotos')
    fotos = [str(u or '').strip() for u in recibidas if str(u or '').strip()] if isinstance(recibidas, list) else []
    foto = str(entrada.get('foto') or '').strip()
    if foto and foto not in fotos:
        fotos.insert(0, foto)
    if not fotos:
        return jsonify(error='Adjunta la foto del pago.'), 400
    if any(not u.startswith(prefijo) or any(c in u for c in '<>"\'\\') for u in fotos):
        return jsonify(error='Adjunta la foto del pago.'), 400
    foto = fotos[0]
    usuario = _usuario()
    datos.pop('_PAGO_PENDIENTE', None)
    from blueprints.refacturable import _monto as _monto_entrada, _importe
    monto_depositado = None
    if str(entrada.get('monto') or '').strip():
        monto_depositado = _monto_entrada(entrada.get('monto'))
        if monto_depositado is None or monto_depositado <= 0:
            return jsonify(error='Escribe el monto pagado (mayor a 0).'), 400
    datos.update({'FOTO PAGO': foto, '_FOTOS_PAGO': fotos, 'PAGADO POR': usuario, 'MONTO PAGADO': _monto(datos) or ''})
    if monto_depositado is not None:
        datos['MONTO PAGADO'] = _importe(monto_depositado)
        if tipo_atencion(datos) == 'Tránsito':
            datos['MONTO TRANSITO'] = _importe(monto_depositado)
    if tipo_atencion(datos) == 'Tránsito':
        # Se paga lo definido para Tránsito; la provisión (20 % de ese monto) pasa luego a proveedor.
        from services.cotizacion_transito import monto_transito, provision
        monto = monto_transito(datos.get('MONTO TRANSITO'))
        if monto is None and regular:
            monto = monto_transito(_monto(datos))
            if monto is not None:
                datos['MONTO TRANSITO'] = monto
        if monto is None:
            return jsonify(error='Falta el monto a depositar para Tránsito.'), 409
        datos.update({'MONTO PAGADO': monto, 'PROVISION': provision(monto)})
    _guardar(fila, datos, 'pagar', usuario, foto)
    return jsonify(success=True, pestanas=pestanas_de(datos))


CAMPOS_REGRESO_COTIZACION = (
    'FECHA APROBACION', 'APROBADO POR', 'COMENTARIO APROBACION', 'TIPO GASTO APROBACION',
    '_PAGO_PENDIENTE', 'FECHA PAGO', 'FOTO PAGO', '_FOTOS_PAGO', 'PAGADO POR', 'MONTO PAGADO',
    'MONTO TRANSITO', 'PROVISION', '_TRANSITO_A_PROVEEDOR', '_PROVEEDOR_PARALELO', '_CAJA_CHICA_SOLICITUD',
    'FECHA ATENCION', 'ATENDIDO POR', '_SUSTENTO_APROBADO', 'FECHA APROBACION SUSTENTO', 'SUSTENTO APROBADO POR',
    '_EN_COMPRAS',
)


@bp.post('/api/cot-new/regresar-cotizacion')
@login_required
def regresar_cotizacion():
    """Devuelve una cotización a la pestaña Cotizaciones (estado En Aprobación) limpiando el flujo posterior."""
    if not _puede_mover():
        return jsonify(error='No tienes permisos para regresar cotizaciones.'), 403
    entrada = request.get_json(silent=True) or {}
    _, fila, datos = _fila_cotizacion(entrada.get('key'))
    if en_compras(datos):
        return jsonify(error='La cotización está en Compras: quítala de Compras para devolverla a su flujo.'), 409
    if pestana_de(datos) in ('registro', 'cliente'):
        return jsonify(error='La cotización ya está en Cotizaciones.'), 409
    if pestana_de(datos) == 'cancelado':
        return jsonify(error='Una cotización anulada no se puede regresar a Cotizaciones.'), 409
    for campo in CAMPOS_REGRESO_COTIZACION:
        datos.pop(campo, None)
    datos['ESTADO COTIZACION'] = 'En Aprobación'
    _guardar(fila, datos, 'regresar_cotizacion', _usuario(), 'vuelve a Cotizaciones')
    return jsonify(success=True, pestanas=pestanas_de(datos))


# Cambios permitidos entre bandejas: (desde, hacia).
MOVIMIENTOS = {('cajachica', 'transito'), ('cajachica', 'proveedor'), ('proveedor', 'cajachica'),
               ('oc', 'cajachica'), ('transito', 'proveedor'), ('transito', 'cajachica'), ('proveedor', 'oc')}


@bp.post('/api/cot-new/mover')
@login_required
def mover():
    """Pasa la cotización entre Caja chica, Proveedor y Tránsito."""
    if not _puede_mover():
        return jsonify(error='No tienes permisos para mover cotizaciones.'), 403
    entrada = request.get_json(silent=True) or {}
    _, fila, datos = _fila_cotizacion(entrada.get('key'))
    from services import regularizacion as reg
    regular = reg.regularizable_cotizacion(datos)
    desde, hacia = str(entrada.get('desde') or ''), str(entrada.get('hacia') or '')
    permitidos_desde = set(pestanas_de(datos))
    if datos.get('_TRANSITO_A_PROVEEDOR') and str(datos.get('FECHA PAGO') or '').strip():
        permitidos_desde |= {'proveedor', 'oc'}
    if (desde, hacia) not in MOVIMIENTOS or (not regular and desde not in permitidos_desde):
        return jsonify(error='Ese cambio no aplica a esta cotización.'), 409
    if desde == 'transito' and hacia == 'proveedor':
        datos['_TRANSITO_A_PROVEEDOR'] = '1'
        datos['_PROVEEDOR_PARALELO'] = True
    elif desde == 'transito' and hacia == 'cajachica':
        # No se encontró proveedor: vuelve a Caja Chica (si ya está pagada, queda completa).
        datos['TIPO GASTO APROBACION'] = 'Caja Chica'
        datos['_PROVEEDOR_PARALELO'] = False
        datos.pop('_TRANSITO_A_PROVEEDOR', None)
    elif desde == 'proveedor' and hacia == 'oc':
        if not datos.get('_TRANSITO_A_PROVEEDOR') or not str(datos.get('FECHA PAGO') or '').strip():
            return jsonify(error='Solo una cotización de Tránsito ya pagada puede pasar de Proveedor a OC.'), 409
        datos['TIPO GASTO APROBACION'] = 'Proveedor'
        datos['_PROVEEDOR_PARALELO'] = True
    elif desde in ('proveedor', 'oc') and not por_pagar(datos):
        # Ya pagada (viene de Tránsito u OC): no se encontró proveedor y queda como Caja chica.
        datos['TIPO GASTO APROBACION'] = 'Caja Chica'
        datos['_PROVEEDOR_PARALELO'] = False
        datos.pop('_TRANSITO_A_PROVEEDOR', None)
    else:
        nuevo = {'transito': 'Tránsito', 'proveedor': 'Proveedor', 'cajachica': 'Caja Chica'}[hacia]
        if nuevo == tipo_atencion(datos):
            return jsonify(error='Ya está como ' + nuevo + '.'), 409
        if nuevo == 'Tránsito':
            from services.cotizacion_transito import monto_transito
            monto = monto_transito(entrada.get('monto_transito'))
            if monto is None:
                return jsonify(error='Escribe el monto a depositar para Tránsito (mayor a 0).'), 400
            datos['MONTO TRANSITO'] = monto
        else:
            datos.pop('MONTO TRANSITO', None)
        datos['TIPO GASTO APROBACION'] = nuevo
        datos['_PROVEEDOR_PARALELO'] = nuevo == 'Proveedor'
    if hacia == 'cajachica':
        try:
            _crear_solicitud_caja_chica(datos, fila, fila.key_value, None, _usuario())
        except ValueError as error:
            db.session.rollback()
            return jsonify(error=str(error)), 400
    _guardar(fila, datos, 'mover', _usuario(), desde + ' -> ' + hacia)
    return jsonify(success=True, pestanas=pestanas_de(datos))


@bp.post('/api/cot-new/mover-compras')
@login_required
def mover_compras():
    """Mueve la cotización a la pestaña Compras o la quita de allí para volver a su flujo."""
    if not _puede_mover():
        return jsonify(error='No tienes permisos para mover cotizaciones.'), 403
    entrada = request.get_json(silent=True) or {}
    _, fila, datos = _fila_cotizacion(entrada.get('key'))
    activo = entrada.get('activo', True) is not False
    if pestana_de(datos) == 'cancelado':
        return jsonify(error='Una cotización anulada no se puede mover a Compras.'), 409
    if activo:
        if en_compras(datos):
            return jsonify(error='La cotización ya está en Compras.'), 409
        datos['_EN_COMPRAS'] = '1'
        _guardar(fila, datos, 'mover_compras', _usuario(), 'mover a Compras')
    else:
        if not en_compras(datos):
            return jsonify(error='La cotización no está en Compras.'), 409
        datos.pop('_EN_COMPRAS', None)
        _guardar(fila, datos, 'quitar_compras', _usuario(), 'quitar de Compras')
    return jsonify(success=True, pestanas=pestanas_de(datos))


def _crear_solicitud_caja_chica(row, fila, key, datos_caja, usuario):
    """Crea la solicitud REF- en Caja Chica (etapa Depósito) si aún no existe."""
    existente = row.get('_CAJA_CHICA_SOLICITUD')
    if isinstance(existente, dict) and existente.get('id'):
        return existente
    from services import caja_chica as cc
    from services.rendicion_presupuesto_cotizacion import monto_cotizacion
    from services.recursos_flm import familia
    cliente = familia(row.get('CLIENTE') or row.get('Nombre del proyecto') or '')
    tipo = tipo_atencion(row)
    if isinstance(datos_caja, dict) and datos_caja:
        total = row.get('MONTO TRANSITO') if tipo == 'Tránsito' else monto_cotizacion(row.get('SUB TOTAL + FEE'), row.get('ITEMS_JSON'))
        solicitud = cc.preparar_desde_cotizacion(
            key, row.get('N° COTIZACION') or key, cliente,
            row.get('MOTIVO') or row.get('OBJETIVO') or '',
            row.get('NOMBRE SITE') or '', row.get('NUMERO WO') or '', total,
            row.get('TIPO DE GASTO') or 'Gasto Cobra',
            row.get('TIPO DE COTIZACION') or row.get('TIPO DE CONCEPTO') or ('Cotización ' + tipo),
            datos_caja, usuario)
    else:
        solicitud = cc.preparar_regularizacion_desde_cotizacion(key, row, usuario)
    db.session.flush()
    row['_CAJA_CHICA_SOLICITUD'] = {'id': solicitud.id, 'codigo': solicitud.codigo}
    return row['_CAJA_CHICA_SOLICITUD']


@bp.post('/api/cot-new/enrutar')
@login_required
def enrutar():
    """Desde Cotizaciones → Aprobados envía el caso a Proveedor, Caja Chica, Tránsito o Compras."""
    if not _puede_mover():
        return jsonify(error='No tienes permisos para mover cotizaciones.'), 403
    entrada = request.get_json(silent=True) or {}
    destino = str(entrada.get('destino') or '').strip().lower()
    if destino not in ('proveedor', 'cajachica', 'transito', 'compras'):
        return jsonify(error='Selecciona un destino válido.'), 400
    _, fila, datos = _fila_cotizacion(entrada.get('key'))
    if flujo.esta_cancelada(datos):
        return jsonify(error='Una cotización anulada no se puede derivar.'), 409
    from services import regularizacion as reg
    regular = reg.regularizable_cotizacion(datos)
    if not regular and flujo.etapa_cotizacion(datos) != 'aprobados':
        return jsonify(error='La cotización debe estar en la pestaña Aprobados.'), 409
    usuario = _usuario()
    if destino == 'proveedor':
        datos['TIPO GASTO APROBACION'] = 'Proveedor'
        datos['_PROVEEDOR_PARALELO'] = True
        datos['_PAGO_PENDIENTE'] = '1'
        datos.pop('_EN_COMPRAS', None)
        datos.pop('_TRANSITO_A_PROVEEDOR', None)
        datos.pop('MONTO TRANSITO', None)
    elif destino == 'compras':
        datos['_EN_COMPRAS'] = '1'
    elif destino == 'cajachica':
        datos['TIPO GASTO APROBACION'] = 'Caja Chica'
        datos['_PROVEEDOR_PARALELO'] = False
        datos['_PAGO_PENDIENTE'] = '1'
        datos.pop('MONTO TRANSITO', None)
        try:
            _crear_solicitud_caja_chica(datos, fila, fila.key_value, entrada.get('caja_chica'), usuario)
        except ValueError as error:
            db.session.rollback()
            return jsonify(error=str(error)), 400
    else:
        from services.cotizacion_transito import monto_transito
        monto = monto_transito(entrada.get('monto_transito'))
        if monto is None:
            return jsonify(error='Escribe el monto a depositar para Tránsito (mayor a 0).'), 400
        datos['TIPO GASTO APROBACION'] = 'Tránsito'
        datos['MONTO TRANSITO'] = monto
        datos['_PROVEEDOR_PARALELO'] = False
        datos['_PAGO_PENDIENTE'] = '1'
        try:
            _crear_solicitud_caja_chica(datos, fila, fila.key_value, entrada.get('caja_chica'), usuario)
        except ValueError as error:
            db.session.rollback()
            return jsonify(error=str(error)), 400
    _guardar(fila, datos, 'enrutar', usuario, destino)
    return jsonify(success=True, pestanas=pestanas_de(datos), modulo=flujo.modulo_actual(datos),
                   pestana=flujo.pestana_proveedor(datos) or flujo.pestana_compras(datos) or flujo.etapa_cotizacion(datos),
                   caja_chica=datos.get('_CAJA_CHICA_SOLICITUD') or None)


@bp.post('/api/cot-new/generar')
@login_required
def generar():
    """Marca la cotización como generada y devuelve su PDF (mismo servicio de Cotizaciones)."""
    _fijar_cotizaciones()
    from blueprints.cotizacion import api_cotizacion_registro_generar
    return api_cotizacion_registro_generar()


@bp.post('/api/cot-new/pdf')
@login_required
def descargar_pdf():
    """Descarga el PDF de la cotización usando el servicio existente."""
    _fijar_cotizaciones()
    from blueprints.cotizacion import api_cotizacion_registro_pdf
    return api_cotizacion_registro_pdf()


@bp.get('/api/cot-new/<path:key>/facturas')
@login_required
def facturas_zip(key):
    """Descarga en ZIP las facturas del proveedor adjuntas a la cotización."""
    import zipfile
    from werkzeug.utils import secure_filename
    modulo = _proyecto()
    fila = NucleusData.query.filter_by(proyecto_id=modulo.id, key_value=str(key or '').strip()).first()
    if not fila:
        return jsonify(error='Cotización no encontrada.'), 404
    try:
        datos = json.loads(fila.data_json or '{}')
    except ValueError:
        datos = {}
    registros = datos.get('_PROVEEDOR_REGISTROS') if isinstance(datos.get('_PROVEEDOR_REGISTROS'), list) else []
    urls = [u for r in registros if isinstance(r, dict)
            for u in (r.get('urls') if isinstance(r.get('urls'), list) else [r.get('url')]) if u]
    urls = list(dict.fromkeys(urls or [u for u in (datos.get('_PROVEEDOR_FACTURAS') or []) if isinstance(u, str) and u]))
    adjunto = str(datos.get('ADJUNTO FACTURA PROVEEDOR') or '').strip()
    if adjunto and adjunto not in urls:
        urls.insert(0, adjunto)
    if not urls:
        return jsonify(error='Este caso no tiene facturas subidas.'), 404
    from blueprints.refacturable import _expediente_copiar, _expediente_extension, _expediente_fuente
    salida, estado = io.BytesIO(), [0]
    try:
        with zipfile.ZipFile(salida, 'w', zipfile.ZIP_DEFLATED) as zf:
            for n, url in enumerate(urls, 1):
                try:
                    fuente = _expediente_fuente(url, 'cotizacion/correo', modulo)
                except Exception:
                    continue
                try:
                    _expediente_copiar(zf, fuente, 'factura_%02d%s' % (n, _expediente_extension(url, '.pdf')),
                                       estado, 250 * 1024 * 1024)
                except OverflowError:
                    return jsonify(error='Las facturas superan el tamaño máximo de descarga.'), 413
                except Exception:
                    continue
                finally:
                    fuente.close()
    except OverflowError:
        return jsonify(error='Las facturas superan el tamaño máximo de descarga.'), 413
    salida.seek(0)
    return send_file(salida, as_attachment=True, download_name='Facturas_%s.zip' % secure_filename(key),
                     mimetype='application/zip')


# ── Nuevo registro: proyecto FLM, site registrado (con sus datos) y WO registrados ──
PROYECTOS_FLM = ('FLM - CLARO', 'FLM - ENTEL', 'FLM - INTEGRATEL', 'FLM - PEXT')
# PEXT no tiene sites propios en la base de sites: usa los de Entel (por confirmar con el usuario).
SITES_DE = {'FLM - PEXT': 'FLM - ENTEL'}
CAMPOS_SITE_WO = ('Site Name', 'Site ID', 'Nombre de Site', 'Código Site', 'Site Id', 'Site Id Name', 'Site')
# Cotizadores que se asignan al registrar (nombre y usuario de Nucleus, como figuran en Usuarios).
COTIZADORES = (('Luciano Aracca', 'laracca'), ('Diego Rodriguez', 'drodriguez'), ('Ricardo Huaman', 'rhuaman'), ('Edwin Lopez', 'elopez'))
# Supervisores (lista de Cotizaciones, con el nombre homologado: Nombre Apellido).
SUPERVISORES = (
    'Jordan Anibal Gonzales Caceres', 'Dennis Giovanni Quispe Castro', 'Jesus Alfredo Sotelo Torres',
    'Roberto Encarnacion Vega', 'Eloy Huancapaza Condori', 'Dennis Junior Unton Soncco',
    'Edwin Harold Lopez Vargas', 'Oscar Gonza Aleman',
)
# Supervisores que solo aparecen en las cotizaciones de ese cliente (además de la lista general).
SUPERVISORES_CLIENTE = {
    'INTEGRATEL': ('Juan Carlos Espilco Canales', 'Victor Manuel Caro Ojeda', 'Gary William Arenas Bazan'),
    'CLARO': ('Gerardo Garcia Pasache', 'Jordan Rodrigo Huamani Lazo', 'Sebastian Ascayo Vianny Becquer', 'Jhorvin Lara Mendoza'),
}


def _palabras_supervisor(nombre):
    plano = unicodedata.normalize('NFKD', str(nombre or '').casefold())
    plano = ''.join(c for c in plano if not unicodedata.combining(c))
    return tuple(re.findall(r'[a-z0-9]+', plano))


def supervisor_homologado(valor, familia):
    """Usa el catálogo de Cotizaciones para mostrar el mismo nombre en tabla y filtros."""
    original = str(valor or '').strip()
    palabras = _palabras_supervisor(original)
    if original.upper() in SIN_DATO or ' '.join(palabras).removeprefix('flm ') in ('claro', 'entel', 'integratel', 'pext'):
        return ''
    candidatos = (*SUPERVISORES_CLIENTE.get(familia, ()), *SUPERVISORES)
    coincidencias = [nombre for nombre in candidatos if _palabras_supervisor(nombre) == palabras]
    if not coincidencias and len(palabras) >= 2:
        coincidencias = [nombre for nombre in candidatos if set(palabras).issubset(_palabras_supervisor(nombre))]
    return coincidencias[0] if len(coincidencias) == 1 else original


# Contactos del cliente que se eligen al registrar la cotización, según el proyecto.
NOMBRES_CLIENTE = {
    'ENTEL': ('George McCloun', 'Sergio Huaman', 'Even Junior Vivar'),
    'PEXT': ('Marco Gomez',),
    'INTEGRATEL': ('Daivis Mendoza',),
    'CLARO': ('Percy Rodriguez', 'Carlos Ocana', 'Giancarlo Saldarriaga', 'Giancarlo Costa', 'Ernesto Rojas'),
}


def _site(datos):
    return {'site': str(datos.get('Site') or datos.get('Nombre del sitio | Site name') or '').strip(),
            'nombre': str(datos.get('Nombre del sitio | Site name') or '').strip(),
            'codigo': str(datos.get('Código del sitio | Site ID') or '').strip(),
            'distrito': str(datos.get('Distrito | District') or '').strip(),
            'provincia': str(datos.get('Provincia | Provincia') or '').strip(),
            'region': str(datos.get('Region | Region') or '').strip()}


@bp.get('/api/cot-new/sites')
@login_required
def sites():
    """Sites registrados del proyecto, buscando por nombre o código (máximo 30)."""
    _proyecto()
    from services.alcance_proyectos import _valor
    permitidos = _proyectos_flm_permitidos()
    proyecto = request.args.get('proyecto', '')
    if proyecto and proyecto not in permitidos:
        return jsonify(error='Elige un proyecto FLM.'), 400
    modulo = Proyecto.query.filter_by(nombre='SITE').first()
    if not modulo:
        return jsonify(sites=[])
    texto = str(request.args.get('q') or '').strip()
    raw = NucleusData.data_json
    proyecto_site = _valor(raw, 'Proyecto')
    consulta = NucleusData.query.filter(NucleusData.proyecto_id == modulo.id)
    if proyecto:
        consulta = consulta.filter(proyecto_site == SITES_DE.get(proyecto, proyecto))
    elif texto:
        consulta = consulta.filter(proyecto_site.in_(list(dict.fromkeys(SITES_DE.get(p, p) for p in permitidos))))
    else:
        return jsonify(sites=[])
    if texto:
        from sqlalchemy import or_
        codigo = _valor(raw, 'Código del sitio | Site ID')
        nombre = _valor(raw, 'Nombre del sitio | Site name')
        codigo_buscado = (texto.lstrip('0') or texto) if texto.isdigit() else texto
        consulta = consulta.filter(or_(codigo.icontains(codigo_buscado, autoescape=True),
                                        nombre.icontains(texto, autoescape=True),
                                        NucleusData.key_value.icontains(texto, autoescape=True)))
        consulta = consulta.order_by((codigo == codigo_buscado).desc())
    resultado = []
    for llave, crudo in consulta.with_entities(NucleusData.key_value, NucleusData.data_json).order_by(NucleusData.key_value).limit(30):
        try:
            datos = json.loads(crudo or '{}')
            site = _site(datos)
            resultado.append({**site, 'site': site['site'] or llave, 'proyecto': datos.get('Proyecto', '')})
        except ValueError:
            continue
    return jsonify(sites=resultado)


@bp.get('/api/cot-new/wos')
@login_required
def wos():
    """WO registrados en el FLM del proyecto para ese site (por código o nombre del site)."""
    _proyecto()
    proyecto = request.args.get('proyecto', '')
    if proyecto not in _proyectos_flm_permitidos():
        return jsonify(error='Elige un proyecto FLM.'), 400
    claves = [c for c in (str(request.args.get('codigo') or '').strip(), str(request.args.get('nombre') or '').strip()) if c]
    modulo = Proyecto.query.filter_by(nombre=proyecto).first()
    texto = str(request.args.get('q') or '').strip().replace('%', '')
    if modulo and (texto or not claves):
        # Búsqueda por número (o, sin texto ni site, los WO más recientes del proyecto).
        consulta = NucleusData.query.filter(NucleusData.proyecto_id == modulo.id, ~NucleusData.key_value.like('WO-TEMP-%'))
        if texto:
            consulta = consulta.filter(NucleusData.key_value.ilike('%' + texto + '%'))
        encontrados = consulta.with_entities(NucleusData.key_value).order_by(NucleusData.id.desc()).limit(25)
        return jsonify(wos=[k for (k,) in encontrados])
    if not modulo or not claves:
        return jsonify(wos=[])
    from sqlalchemy import or_
    consulta = (NucleusData.query.filter(NucleusData.proyecto_id == modulo.id,
                                         or_(*[NucleusData.data_json.ilike('%' + c.replace('%', '') + '%') for c in claves]))
                .with_entities(NucleusData.key_value, NucleusData.data_json).order_by(NucleusData.id.desc()).limit(300))
    buscadas = {c.upper() for c in claves}
    resultado = []
    for key, crudo in consulta:
        try:
            datos = json.loads(crudo or '{}')
        except ValueError:
            continue
        valores = {str(datos.get(c) or '').strip().upper() for c in CAMPOS_SITE_WO}
        if valores & buscadas or any(b in v for b in buscadas for v in valores if v):
            if not str(key).startswith('WO-TEMP-'):
                resultado.append(str(key))
    return jsonify(wos=list(dict.fromkeys(resultado))[:60])
