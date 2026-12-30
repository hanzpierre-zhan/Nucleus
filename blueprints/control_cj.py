# -*- coding: utf-8 -*-
"""Control CJ: registro manual de ingresos y egresos de dinero."""
import re
from datetime import datetime
from decimal import Decimal, InvalidOperation

from flask import Blueprint, abort, jsonify, render_template, request, session

from db import db
from models import AppConfig, CajaChicaSolicitud, ControlCJMovimiento, Proyecto
from services import get_menu_proyectos, login_required
from blueprints.formularios_prueba import comprobar_csrf, csrf

bp = Blueprint('control_cj', __name__)

CATEGORIAS = {
    'Ingreso': ['Reposición de caja', 'Aporte de caja', 'Devolución de efectivo', 'Reembolso', 'Otros ingresos'],
    'Egreso': ['Movilidad', 'Alimentación', 'Materiales', 'Útiles de oficina', 'Servicios', 'Viáticos', 'Otros egresos'],
}
MEDIOS = ['Efectivo', 'Transferencia', 'Yape / Plin', 'Tarjeta', 'Cheque', 'Otro']
PROYECTOS = ['General', 'Claro', 'Entel', 'Integratel', 'PEXT']
ROLES_SIN_EDICION = ('demo', 'contrata')


def _rol():
    return str(session.get('rol') or '').strip().lower()


def _puede_editar():
    return _rol() not in ROLES_SIN_EDICION


def _serializar(m):
    return {
        'id': m.id, 'fecha': m.fecha or '', 'tipo': m.tipo or '', 'concepto': m.concepto or '',
        'categoria': m.categoria or '', 'proyecto': m.proyecto or 'General', 'responsable': m.responsable or '',
        'medio_pago': m.medio_pago or '', 'comprobante': m.comprobante or '',
        'monto': float(m.monto or 0), 'observacion': m.observacion or '',
        'creado': m.creado.isoformat(timespec='minutes') if m.creado else '',
        'creado_por': m.creado_por or '',
    }


def _siguiente_codigo_ingreso():
    """Correlativo ING global, guardado con el contador atómico de Caja Chica."""
    modulo = Proyecto.query.filter_by(nombre='Caja Chica').first()
    if not modulo:
        raise RuntimeError('No se encontró la configuración de Caja Chica.')
    clave = 'control_cj_ultimo_ingreso'
    contador = AppConfig.query.filter_by(proyecto_id=modulo.id, clave=clave).first()
    if contador:
        inicial = contador.valor
    else:
        codigos = ControlCJMovimiento.query.filter(
            ControlCJMovimiento.tipo == 'Ingreso', ControlCJMovimiento.comprobante.like('ING-%')
        ).with_entities(ControlCJMovimiento.comprobante).all()
        numeros = [int(m[0][4:]) for m in codigos if re.fullmatch(r'ING-\d+', m[0] or '')]
        inicial = str(max(numeros, default=0) + 1)
    from services.caja_chica import _siguiente_codigo
    return _siguiente_codigo(clave=clave, inicial=inicial, prefijo='ING')


def _sincronizar_depositos_caja_chica():
    """Asegura que los depósitos COB/REF existentes figuren como egresos."""
    from datetime import timedelta
    from decimal import Decimal
    from services.recursos_flm import familia as familia_proyecto

    existentes = {
        m.comprobante for m in ControlCJMovimiento.query.filter_by(tipo='Egreso')
        .with_entities(ControlCJMovimiento.comprobante).all()
    }
    cambios = False
    nombres = {'CLARO': 'Claro', 'ENTEL': 'Entel', 'INTEGRATEL': 'Integratel', 'PEXT': 'PEXT'}
    solicitudes = CajaChicaSolicitud.query.filter(CajaChicaSolicitud.depositado_en.isnot(None)).all()
    for sol in solicitudes:
        codigo = str(sol.codigo or '')
        if not (codigo.startswith('COB-') or codigo.startswith('REF-')) or codigo in existentes:
            continue
        proyecto = nombres.get(familia_proyecto(sol.proyecto), 'General')
        db.session.add(ControlCJMovimiento(
            fecha=(sol.depositado_en - timedelta(hours=5)).strftime('%Y-%m-%d'),
            tipo='Egreso', concepto='Depósito Caja Chica ' + codigo, categoria='Caja Chica',
            proyecto=proyecto, responsable=sol.tecnico or '', medio_pago='Transferencia',
            comprobante=codigo, monto=Decimal(str(sol.deposito_monto or sol.total or 0)),
            observacion='Depósito registrado por %s' % (sol.depositado_por or ''),
            creado_por=sol.depositado_por or '',
        ))
        existentes.add(codigo)
        cambios = True
    if cambios:
        db.session.commit()


def _datos():
    data = request.get_json(silent=True) or {}
    texto = lambda k, maxlen=300: str(data.get(k) or '').strip()[:maxlen]
    fecha = texto('fecha', 10)
    if not re.fullmatch(r'\d{4}-\d{2}-\d{2}', fecha):
        raise ValueError('La fecha no es válida.')
    try:
        datetime.strptime(fecha, '%Y-%m-%d')
    except ValueError:
        raise ValueError('La fecha no es válida.')
    tipo = texto('tipo', 10).capitalize()
    if tipo not in CATEGORIAS:
        raise ValueError('El tipo debe ser Ingreso o Egreso.')
    concepto = texto('concepto')
    if not concepto:
        raise ValueError('El concepto es obligatorio.')
    categoria = texto('categoria', 80) or CATEGORIAS[tipo][0]
    proyecto = texto('proyecto', 40) or 'General'
    if proyecto not in PROYECTOS:
        proyecto = 'General'
    medio = texto('medio_pago', 60) or 'Efectivo'
    if medio not in MEDIOS:
        medio = 'Otro'
    try:
        monto = Decimal(str(data.get('monto') or 0)).quantize(Decimal('0.01'))
    except (InvalidOperation, ValueError, TypeError):
        raise ValueError('El monto no es válido.')
    if monto <= 0:
        raise ValueError('El monto debe ser mayor a cero.')
    if monto > Decimal('999999999.99'):
        raise ValueError('El monto es demasiado alto.')
    return {
        'fecha': fecha, 'tipo': tipo, 'concepto': concepto, 'categoria': categoria,
        'proyecto': proyecto, 'responsable': texto('responsable', 150), 'medio_pago': medio,
        'comprobante': texto('comprobante', 80), 'monto': monto, 'observacion': texto('observacion', 2000),
    }


@bp.get('/control-cj/')
@login_required
def gestion():
    return render_template(
        'control_cj.html', csrf=csrf(), puede_editar=_puede_editar(),
        categorias=CATEGORIAS, medios=MEDIOS, proyectos=PROYECTOS,
        usuario=session.get('nombre') or session.get('username') or '',
        proyectos_list=get_menu_proyectos(session.get('user_id'), session.get('rol')),
    )


@bp.get('/api/control-cj')
@login_required
def listar():
    _sincronizar_depositos_caja_chica()
    filas = ControlCJMovimiento.query.order_by(ControlCJMovimiento.fecha.desc(), ControlCJMovimiento.id.desc()).all()
    return jsonify(movimientos=[_serializar(m) for m in filas])


@bp.post('/api/control-cj/guardar')
@login_required
def guardar():
    if not _puede_editar():
        abort(403, 'No tienes permiso para editar Control CJ.')
    comprobar_csrf()
    try:
        datos = _datos()
    except ValueError as exc:
        return jsonify(error=str(exc)), 400
    data = request.get_json(silent=True) or {}
    mov = None
    if data.get('id'):
        mov = db.session.get(ControlCJMovimiento, int(data['id']))
        if not mov:
            return jsonify(error='El movimiento ya no existe.'), 404
        mov.actualizado = datetime.utcnow()
    else:
        mov = ControlCJMovimiento(creado_por=session.get('username') or '')
    if datos['tipo'] == 'Ingreso':
        codigo_existente = str(mov.comprobante or '') if mov and mov.tipo == 'Ingreso' else ''
        datos['comprobante'] = codigo_existente if re.fullmatch(r'ING-\d{5,}', codigo_existente) else _siguiente_codigo_ingreso()
    elif mov and mov.tipo == 'Ingreso' and re.fullmatch(r'ING-\d{5,}', str(mov.comprobante or '')):
        datos['comprobante'] = ''
    for clave, valor in datos.items():
        setattr(mov, clave, valor)
    db.session.add(mov)
    db.session.commit()
    return jsonify(ok=True, movimiento=_serializar(mov))


@bp.post('/api/control-cj/<int:mid>/eliminar')
@login_required
def eliminar(mid):
    if not _puede_editar():
        abort(403, 'No tienes permiso para eliminar movimientos de Control CJ.')
    comprobar_csrf()
    mov = db.session.get(ControlCJMovimiento, mid)
    if not mov:
        return jsonify(error='El movimiento ya no existe.'), 404
    db.session.delete(mov)
    db.session.commit()
    return jsonify(ok=True)
