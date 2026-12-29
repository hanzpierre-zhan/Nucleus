# -*- coding: utf-8 -*-
import os, io, re, json, time, glob, zipfile, gzip, mimetypes, tempfile
BASE_DIR = os.path.abspath(os.path.dirname(os.path.dirname(__file__)))
from datetime import datetime, timedelta
from collections import Counter
from flask import (Blueprint, request, jsonify, session, redirect, url_for,
                   render_template, current_app, make_response,
                   send_from_directory, send_file, Response, abort)
from werkzeug.security import generate_password_hash, check_password_hash
from werkzeug.utils import secure_filename
from werkzeug.http import dump_options_header
from sqlalchemy import func
from sqlalchemy.exc import SQLAlchemyError
from itsdangerous import BadSignature, URLSafeTimedSerializer
from perezoso import pd
from PIL import Image, ImageOps
try:
    from pillow_heif import register_heif_opener
    register_heif_opener()
except ImportError:
    pass
from db import db
from models import (Usuario, Proyecto, AppConfig, TokenStore, NucleusData,
                    NucleusHistory, FiltroMaestro, TablaMaestra,
                    ReglaEstadoManual, AccesoProyecto, KpiConfig,
                    HistorialCambios, Tecnico, Cotizacion)
from services import (
    login_required,
    ahora_peru,
    safe_json_dumps,
    audit_user,
    puede_cotizaciones,
    _flm_hermano_id,
    evidencia_usa_b2,
    b2_cliente,
    _evidencia_aprobacion_bloquea,
    _parse_fecha_registro,
    _generar_pdf_cotizacion,
    _generar_pdf_cotizacion_cobra,
    _obtener_registro_cotizacion,
    _cotizacion_registro_pdf_response,
)
from services.sustento import bloqueado, bloqueado_para_cot, efectivos, CAMPOS


bp = Blueprint('cotizacion', __name__)


def _puede_cotizaciones():
    """True si el usuario puede usar Cotizaciones o los módulos Proveedor/Compras."""
    rol = str(session.get('rol') or '').strip().lower()
    if puede_cotizaciones(session.get('user_id'), rol, session.get('current_proyecto_nombre')):
        return True
    if rol in ('zeno', 'suport'):
        return True
    modulos = ('Cotizaciones', 'Proveedor', 'Compras', 'Caja Chica', 'Operaciones', 'Documentacion')
    try:
        from services.utilidades import get_menu_proyectos
        menu = get_menu_proyectos(session.get('user_id'), rol) or []
        if any(str(getattr(p, 'nombre', '') or '').strip() in modulos for p in menu):
            return True
    except Exception:
        pass
    return str(session.get('current_proyecto_nombre') or '').strip() in modulos


def _split_wos(valor):
    """NUMERO WO admite 0, 1 o varios WO declarados.

    Se guardan en una sola cadena separados por coma (también se aceptan
    punto y coma, '|' o salto de línea al pegar varios de golpe).
    Devuelve la lista normalizada, vacía si no hay ninguno.
    """
    texto = str(valor or '').strip()
    if not texto:
        return []
    return [w.strip() for w in re.split(r'[,;\n\r|]+', texto) if w.strip()]



@bp.route('/api/cotizacion/estado', methods=['GET'])
@login_required
def api_cotizacion_estado():
    """Devuelve si la cotización de este ticket ya fue generada (bloqueada)."""
    pid = session.get('current_proyecto_id')
    key = request.args.get('key', '').strip()
    if not pid or not key:
        return jsonify({'bloqueada': False})
    cot = Cotizacion.query.filter_by(proyecto_id=pid, key_value=key).first()
    if cot:
        return jsonify({
            'bloqueada': cot.bloqueada,
            'numero': cot.numero,
            'nota': cot.nota,
            'cotizado_por': cot.cotizado_por,
            'revisado_por': cot.revisado_por,
            'fecha': (cot.fecha_generacion - timedelta(hours=5)).strftime('%d/%m/%Y') if cot.fecha_generacion else ''
        })
    return jsonify({'bloqueada': False})


@bp.route('/api/cotizacion/lista', methods=['GET'])
@login_required
def api_cotizacion_lista():
    """Devuelve todas las cotizaciones del ticket (puede haber varias)."""
    pid = session.get('current_proyecto_id')
    key = request.args.get('key', '').strip()
    if not pid or not key:
        return jsonify({'lista': []})
    # FLM <-> FLM - ENTEL: las cotizaciones del CM se muestran desde ambos proyectos,
    # sin importar en cuál fueron creadas.
    pids = [pid]
    her = _flm_hermano_id(pid)
    if her is not None:
        pids.append(her)
    cots = Cotizacion.query.filter(
        Cotizacion.proyecto_id.in_(pids), Cotizacion.key_value == key
    ).order_by(Cotizacion.id.asc()).all()
    lista = [{
        'id': c.id,
        'numero': c.numero,
        'nota': c.nota,
        'cotizado_por': c.cotizado_por,
        'revisado_por': c.revisado_por,
        'fecha': (c.fecha_generacion - timedelta(hours=5)).strftime('%d/%m/%Y') if c.fecha_generacion else '',
        'bloqueada': c.bloqueada,
        'gastos': json.loads(c.gastos_json or '[]'),
        'mano_obra': json.loads(c.mano_obra_json or '[]'),
        'formato': c.formato or '',
        'site': c.site or '',
        'supervisor': c.supervisor or '',
        'objetivo': c.nota or '',
        'items': json.loads(c.items_json or '[]'),
    } for c in cots]
    return jsonify({'lista': lista})


@bp.route('/api/cotizacion/descargar', methods=['GET'])
@login_required
def api_cotizacion_descargar():
    """Descarga una cotización guardada sin regenerarla ni cambiar su auditoría.

    El formato pertenece al documento (Cobra o Huawei), no al nombre actual
    del proyecto. Esto conserva las cotizaciones históricas de PEXT.
    """
    pid = session.get('current_proyecto_id')
    key = request.args.get('key', '').strip()
    cid = request.args.get('cotizacion_id', type=int)
    if not pid or not key or cid is None:
        return jsonify({'error': 'Selecciona una cotización guardada.'}), 400
    cot = Cotizacion.query.filter_by(id=cid, proyecto_id=pid, key_value=key).first()
    if cot is None:
        return jsonify({'error': 'Cotización no encontrada.'}), 404
    try:
        if str(cot.formato or '').strip().lower() == 'cobra':
            items = json.loads(cot.items_json or '[]')
            if not isinstance(items, list) or any(not isinstance(i, dict) for i in items):
                raise ValueError('Ítems inválidos')
            pdf = _generar_pdf_cotizacion_cobra(
                numero=cot.numero, site=cot.site or '', supervisor=cot.supervisor or '',
                objetivo=cot.nota or '', ticket=cot.key_value,
                elaborado_por=cot.cotizado_por or '', items=items,
                fecha=cot.fecha_generacion)
        else:
            gastos = json.loads(cot.gastos_json or '[]')
            mano_obra = json.loads(cot.mano_obra_json or '[]')
            if any(not isinstance(items, list) or any(not isinstance(i, dict) for i in items)
                   for items in (gastos, mano_obra)):
                raise ValueError('Detalle de cotización inválido')
            pdf = _generar_pdf_cotizacion(
                numero=cot.numero, nota=cot.nota or '', ticket=cot.key_value,
                cotizado_por=cot.cotizado_por or '', revisado_por=cot.revisado_por or '',
                fecha=cot.fecha_generacion.strftime('%d/%m/%Y') if cot.fecha_generacion else '',
                gastos=gastos, mano_obra=mano_obra)
    except (ValueError, TypeError):
        return jsonify({'error': 'El detalle guardado de la cotización necesita revisión.'}), 400
    resp = make_response(pdf)
    resp.headers['Content-Type'] = 'application/pdf'
    resp.headers['Content-Disposition'] = 'attachment; filename="Cotizacion_%s.pdf"' % (
        secure_filename(cot.numero or str(cot.id)))
    return resp


@bp.route('/api/cotizacion/registro', methods=['GET'])
@login_required
def api_cotizacion_registro():
    """Cotizaciones registradas en el módulo 'Cotizaciones' asociadas a un WO
    de FLM (match por NUMERO WO). Se muestran en la pestaña Cotización del WO."""
    key = request.args.get('key', '').strip()
    if not key:
        return jsonify({'lista': []})
    cot_proy = Proyecto.query.filter_by(nombre='Cotizaciones').first()
    if not cot_proy:
        return jsonify({'lista': []})
    klow = key.lower()
    lista = []
    regs = NucleusData.query.filter_by(proyecto_id=cot_proy.id).order_by(NucleusData.id.asc()).all()
    for r in regs:
        try:
            d = json.loads(r.data_json)
        except Exception:
            continue
        # Un registro puede declarar varios WO: se asocia a CADA uno de ellos,
        # para que la misma cotización (una sola) se vea en la pestaña Cotización
        # de todos los WO que cubre.
        wos = _split_wos(d.get('NUMERO WO', ''))
        if klow not in [w.lower() for w in wos]:
            continue
        try:
            items = json.loads(d.get('ITEMS_JSON') or '[]')
        except Exception:
            items = []
        lista.append({
            'id': 'R' + str(r.id),
            'numero': str(d.get('N° COTIZACION', '') or ''),
            'fecha': str(d.get('FECHA', '') or ''),
            'formato': 'cobra',
            'site': str(d.get('SITE', '') or ''),
            'supervisor': str(d.get('SUPERVISOR', '') or ''),
            'objetivo': str(d.get('OBJETIVO', '') or ''),
            'ticket': str(d.get('TICKET', '') or ''),
            'gestor': str(d.get('GESTOR', '') or ''),
            'generada': str(d.get('GENERADA', '') or ''),
            'sub_total': str(d.get('SUB TOTAL + FEE', '') or ''),
            # Todos los WO declarados por la cotización (no solo el coincidente)
            'wos': ', '.join(wos),
            'items': items,
        })
    return jsonify({'lista': lista})


@bp.route('/api/cotizacion/descargar_registro', methods=['POST'])
@login_required
def api_cotizacion_descargar_registro():
    """Descarga el PDF de una cotización registrada en el módulo 'Cotizaciones'."""
    data = request.json or {}
    rid_raw = str(data.get('registro_id', '')).lstrip('R')
    try:
        rid = int(rid_raw)
    except (ValueError, TypeError):
        return jsonify({'error': 'Registro inválido'}), 400
    cot_proy = Proyecto.query.filter_by(nombre='Cotizaciones').first()
    if not cot_proy:
        return jsonify({'error': 'Módulo Cotizaciones no existe'}), 404
    rec = NucleusData.query.filter_by(id=rid, proyecto_id=cot_proy.id).first()
    if not rec:
        return jsonify({'error': 'Cotización no encontrada'}), 404
    try:
        d = json.loads(rec.data_json)
    except Exception:
        d = {}
    try:
        items = json.loads(d.get('ITEMS_JSON') or '[]')
    except Exception:
        items = []
    numero = str(d.get('N° COTIZACION', '') or '')
    try:
        pdf_bytes = _generar_pdf_cotizacion_cobra(
            numero=numero,
            site=str(d.get('SITE', '') or ''),
            supervisor=str(d.get('SUPERVISOR', '') or ''),
            objetivo=str(d.get('OBJETIVO', '') or ''),
            ticket=str(d.get('TICKET', '') or ''),
            elaborado_por=str(d.get('GESTOR', '') or ''),
            items=items,
            # FECHA registrada de la cotización (no la fecha de descarga)
            fecha=d.get('FECHA')
        )
    except Exception as e:
        return jsonify({'error': f'Error al generar PDF: {str(e)}'}), 500
    from flask import make_response
    resp = make_response(pdf_bytes)
    safe_num = numero.replace('/', '-').replace(' ', '_') or 'cotizacion'
    resp.headers['Content-Type'] = 'application/pdf'
    resp.headers['Content-Disposition'] = f'attachment; filename=Cotizacion_{safe_num}.pdf'
    return resp


@bp.route('/api/cotizacion/descargar_lote', methods=['POST'])
@login_required
def api_cotizacion_descargar_lote():
    """Descarga un ZIP con los PDFs de las cotizaciones GENERADAS cuyo campo
    FECHA cae dentro del rango [desde, hasta] (fechas 'YYYY-MM-DD').
    Límite: rango máximo 366 días y 200 cotizaciones por lote."""
    if not _puede_cotizaciones():
        return jsonify({'error': 'No tienes el módulo Cotizaciones en tu perfil.'}), 403
    data = request.json or {}
    desde_s = str(data.get('desde', '') or '').strip()
    hasta_s = str(data.get('hasta', '') or '').strip()
    try:
        desde_d = datetime.strptime(desde_s, '%Y-%m-%d').date()
        hasta_d = datetime.strptime(hasta_s, '%Y-%m-%d').date()
    except ValueError:
        return jsonify({'error': 'Rango de fechas inválido.'}), 400
    if desde_d > hasta_d:
        return jsonify({'error': 'La fecha "desde" no puede ser mayor que "hasta".'}), 400
    if (hasta_d - desde_d).days > 366:
        return jsonify({'error': 'El rango máximo es 366 días. Acorte las fechas.'}), 400
    cot_proy = Proyecto.query.filter_by(nombre='Cotizaciones').first()
    if not cot_proy:
        return jsonify({'error': 'Módulo Cotizaciones no existe'}), 404
    seleccion = []
    for rec in NucleusData.query.filter_by(proyecto_id=cot_proy.id).order_by(NucleusData.id.asc()).all():
        try:
            d = json.loads(rec.data_json)
        except Exception:
            continue
        if str(d.get('GENERADA', '') or '') != '1':
            continue
        fdt = _parse_fecha_registro(d.get('FECHA'))
        if fdt is None:
            continue
        if not (desde_d <= fdt.date() <= hasta_d):
            continue
        seleccion.append((rec, d))
    if not seleccion:
        return jsonify({'error': 'No hay cotizaciones generadas en ese rango de fechas.'}), 404
    MAX_LOTE = 200
    if len(seleccion) > MAX_LOTE:
        return jsonify({'error': f'Son {len(seleccion)} cotizaciones; el máximo por lote es {MAX_LOTE}. Acorte el rango.'}), 400
    zbuf = io.BytesIO()
    usados = set()
    try:
        with zipfile.ZipFile(zbuf, 'w', zipfile.ZIP_DEFLATED) as zf:
            for rec, d in seleccion:
                try:
                    items = json.loads(d.get('ITEMS_JSON') or '[]')
                except Exception:
                    items = []
                numero = str(d.get('N° COTIZACION', '') or rec.key_value or '').strip() or ('registro_%d' % rec.id)
                # El registro puede declarar varios WO: el PDF los lista. Si la
                # cadena es larga se muestra el primero con el conteo para no
                # desbordar el campo "ticket".
                _wos_pdf = _split_wos(d.get('NUMERO WO', ''))
                numero_wo = ', '.join(_wos_pdf)
                if len(numero_wo) > 60 and len(_wos_pdf) > 1:
                    numero_wo = f'{_wos_pdf[0]} (+{len(_wos_pdf) - 1} WOs)'
                pdf_bytes = _generar_pdf_cotizacion_cobra(
                    numero=numero,
                    site=str(d.get('SITE', '') or d.get('NOMBRE SITE', '') or ''),
                    supervisor=str(d.get('SUPERVISOR', '') or ''),
                    objetivo=str(d.get('OBJETIVO', '') or ''),
                    ticket=numero_wo if numero_wo else 'CM-PENDIENTE',
                    elaborado_por=str(d.get('GESTOR', '') or audit_user()),
                    items=items,
                    # FECHA registrada de cada cotización (no la fecha de descarga)
                    fecha=d.get('FECHA')
                )
                safe = re.sub(r'[^\w\-.]+', '_', numero).strip('_') or ('registro_%d' % rec.id)
                nombre = f'Cotizacion_{safe}.pdf'
                k = 2
                while nombre in usados:
                    nombre = f'Cotizacion_{safe}_{k}.pdf'
                    k += 1
                usados.add(nombre)
                zf.writestr(nombre, pdf_bytes)
    except Exception as e:
        return jsonify({'error': f'Error al generar el lote: {str(e)}'}), 500
    from flask import make_response
    resp = make_response(zbuf.getvalue())
    resp.headers['Content-Type'] = 'application/zip'
    resp.headers['Content-Disposition'] = (
        f"attachment; filename=Cotizaciones_{desde_s.replace('-', '')}_{hasta_s.replace('-', '')}.zip")
    return resp


@bp.route('/api/cotizacion/next_seq', methods=['GET', 'POST'])
@login_required
def api_cotizacion_next_seq():
    cot_proy = Proyecto.query.filter_by(nombre='Cotizaciones').first()
    if not cot_proy:
        return jsonify({'error': 'Módulo Cotizaciones no existe'}), 404
    if request.method == 'GET':
        from services.cotizacion_numeracion import siguiente
        fecha = ahora_peru()
        val = siguiente(cot_proy.id, fecha.year)
        response = jsonify({'next': val, 'year': fecha.year, 'month': fecha.month})
        response.headers['Cache-Control'] = 'no-store'
        return response
    if session.get('rol') not in ('zeno', 'suport'):
        return jsonify({'error': 'Solo el admin puede configurar el correlativo'}), 403
    data = request.json or {}
    try:
        nxt = int(data.get('next', 0))
        if nxt < 1 or nxt > 9999999:
            raise ValueError
    except Exception:
        return jsonify({'error': 'Valor inválido (1-9999999)'}), 400
    from services.cotizacion_numeracion import bloquear_config, siguiente
    cfg = bloquear_config(cot_proy.id)
    minimo = siguiente(cot_proy.id, ahora_peru().year)
    if nxt < minimo:
        db.session.rollback()
        return jsonify({'error': f'El siguiente correlativo no puede ser menor que {minimo}.', 'minimum': minimo}), 400
    cfg.valor = str(nxt)
    db.session.commit()
    return jsonify({'success': True, 'next': nxt})


@bp.route('/api/cotizacion/previsualizar', methods=['POST'])
@login_required
def api_cotizacion_previsualizar():
    """Genera PDF de previsualización sin guardar ni consumir correlativo."""
    data = request.json or {}
    numero = str(data.get('numero', '') or '').strip()
    site = str(data.get('site', '') or data.get('nombre site', '') or '').strip()
    supervisor = str(data.get('supervisor', '') or '').strip()
    objetivo = str(data.get('objetivo', '') or str(data.get('nota', '') or '')).strip()
    ticket = str(data.get('ticket', '') or str(data.get('numero_wo', '') or '')).strip()
    if not ticket:
        ticket = 'CM-PENDIENTE'
    items = data.get('items', [])
    # Fecha del formulario (FECHA Y HORA); si no viene, el PDF usa la actual
    fecha_form = data.get('fecha') or ''
    # Validación mínima igual que generar
    if not numero:
        return jsonify({'error': 'Falta N° Cotización'}), 400
    try:
        pdf_bytes = _generar_pdf_cotizacion_cobra(
            numero=numero,
            site=site,
            supervisor=supervisor,
            objetivo=objetivo,
            ticket=ticket,
            elaborado_por=str(audit_user() or ''),
            items=items,
            fecha=fecha_form or None
        )
    except Exception as e:
        return jsonify({'error': f'Error al generar PDF: {str(e)}'}), 500
    from flask import make_response
    resp = make_response(pdf_bytes)
    resp.headers['Content-Type'] = 'application/pdf'
    resp.headers['Content-Disposition'] = f'inline; filename=Preview_{numero.replace("/", "-")}.pdf'
    return resp


@bp.route('/api/cotizacion/registro_pdf', methods=['POST'])
@login_required
def api_cotizacion_registro_pdf():
    """Descarga directa del PDF desde la tabla del módulo Cotizaciones."""
    rec, _proy, err = _obtener_registro_cotizacion()
    if err:
        return err
    try:
        return _cotizacion_registro_pdf_response(rec)
    except Exception as e:
        return jsonify({'error': f'Error al generar PDF: {str(e)}'}), 500


@bp.route('/api/cotizacion/registro_generar', methods=['POST'])
@login_required
def api_cotizacion_registro_generar():
    """Marca la cotización como GENERADA (bloquea edición para gestores) y devuelve el PDF."""
    rec, _proy, err = _obtener_registro_cotizacion()
    if err:
        return err
    try:
        d = json.loads(rec.data_json)
    except Exception:
        d = {}
    d['GENERADA'] = '1'
    if _cot_pestania(d) == 'registro' or not d.get('COTIZADO POR'):
        d['COTIZADO POR'] = session.get('username') or audit_user()
    rec.data_json = json.dumps(d, ensure_ascii=False)
    try:
        respuesta = _cotizacion_registro_pdf_response(rec)
    except Exception as e:
        db.session.rollback()
        return jsonify({'error': f'Error al generar PDF: {str(e)}'}), 500
    if respuesta.status_code < 400:
        db.session.commit()
    else:
        db.session.rollback()
    return respuesta


@bp.route('/api/cotizacion/desbloquear', methods=['POST'])
@login_required
def api_cotizacion_desbloquear():
    """Solo admin puede desbloquear una cotización para permitir edición."""
    if session.get('rol') not in ('zeno', 'suport'):
        return jsonify({'error': 'Solo admin puede desbloquear cotizaciones.'}), 403
    pid = session.get('current_proyecto_id')
    data = request.json or {}
    key = data.get('key', '').strip()
    cid = data.get('cotizacion_id')
    if not pid or not key:
        return jsonify({'error': 'Datos incompletos'}), 400
    query = Cotizacion.query.filter_by(proyecto_id=pid, key_value=key)
    if cid:
        query = query.filter_by(id=cid)
    cot = query.first()
    if not cot:
        return jsonify({'error': 'Cotización no encontrada'}), 404
    cot.bloqueada = False
    db.session.commit()
    return jsonify({'success': True})


@bp.route('/api/cotizacion/eliminar', methods=['POST'])
@login_required
def api_cotizacion_eliminar():
    """Solo admin puede eliminar una cotización."""
    if session.get('rol') not in ('zeno', 'suport', 'supervisor'):
        return jsonify({'error': 'Solo administradores y supervisores pueden eliminar cotizaciones.'}), 403
    pid = session.get('current_proyecto_id')
    data = request.json or {}
    key = data.get('key', '').strip()
    cid = data.get('cotizacion_id')
    if not pid or not key or not cid:
        return jsonify({'error': 'Datos incompletos'}), 400
    cot = Cotizacion.query.filter_by(proyecto_id=pid, key_value=key, id=cid).first()
    if not cot:
        return jsonify({'error': 'Cotización no encontrada'}), 404
    db.session.delete(cot)
    db.session.commit()
    return jsonify({'success': True})


@bp.route('/api/cotizacion/generar', methods=['POST'])
@login_required
def api_cotizacion_generar():
    """
    Guarda la cotización en BD (bloqueándola) y devuelve un PDF listo para descargar.
    Cada generación crea una NUEVA cotización para el ticket (puede haber varias).
    Datos del cliente fijos: HUAWEI DEL PERU, RUC 20507646728, etc.
    """
    pid = session.get('current_proyecto_id')
    user_rol = str(session.get('rol') or '').strip().lower()
    data = request.json or {}
    key = data.get('key', '').strip()
    if not pid or not key:
        return jsonify({'error': 'Datos incompletos'}), 400

    # Admin puede regenerar una cotización existente desbloqueada (opcional: cotizacion_id)
    cid = data.get('cotizacion_id')
    cot_existente = None
    if cid:
        cot_existente = Cotizacion.query.filter_by(proyecto_id=pid, key_value=key, id=cid).first()
        if cot_existente and user_rol not in ('zeno', 'suport'):
            # Mientras la cotización espera la conformidad del cliente puede
            # regenerarse. El bloqueo definitivo empieza con la aprobación.
            _rec = NucleusData.query.filter_by(proyecto_id=pid, key_value=key).first()
            try:
                _d_est = json.loads(_rec.data_json or '{}') if _rec else {}
            except Exception:
                _d_est = {}
            _estado = str(_d_est.get('ESTADO COTIZACION', '') or '').strip()
            _aprobada = (_estado in ('Aprobado', 'Atendido', 'Validado', 'Cancelado')
                         or bool(str(_d_est.get('FECHA APROBACION', '') or '').strip()))
            if _aprobada:
                return jsonify({'error': 'La cotización ya fue aprobada y está bloqueada. Solo admin puede modificarla.'}), 403

    numero = data.get('numero', '').strip()
    nota = data.get('nota', '').strip()
    gastos = data.get('gastos', [])
    mano_obra = data.get('mano_obra', [])

    # Formato Cobra (FLM): items unicos con TIPO/UND/FEE
    formato = str(data.get('formato', '') or '').strip().lower()
    site = str(data.get('site', '') or data.get('nombre site', '') or data.get('NOMBRE SITE', '') or '').strip()
    supervisor = str(data.get('supervisor', '') or '').strip()
    objetivo = str(data.get('objetivo', '') or '').strip()
    items_cobra = data.get('items', [])
    if formato == 'cobra':
        nota = objetivo

    # Obtener nombre del gestor actual como "Cotizado por" y "Revisado por"
    usuario = db.session.get(Usuario, session.get('user_id'))
    nombre_gestor = '' if session.get('silent_mode') else ((usuario.nombre or usuario.username) if usuario else (audit_user() or ''))

    # Guardar en BD (nueva fila si no se pasa cotizacion_id, o regenerar esa)
    if cot_existente:
        cot_existente.numero = numero
        cot_existente.nota = nota
        cot_existente.cotizado_por = nombre_gestor
        cot_existente.revisado_por = nombre_gestor
        cot_existente.gastos_json = json.dumps(gastos, ensure_ascii=False)
        cot_existente.mano_obra_json = json.dumps(mano_obra, ensure_ascii=False)
        cot_existente.fecha_generacion = datetime.utcnow()
        cot_existente.bloqueada = True
        if formato == 'cobra':
            cot_existente.formato = 'cobra'
            cot_existente.site = site
            cot_existente.supervisor = supervisor
            cot_existente.items_json = json.dumps(items_cobra, ensure_ascii=False)
        db.session.commit()
    else:
        cot_existente = Cotizacion(
            proyecto_id=pid,
            key_value=key,
            numero=numero,
            nota=nota,
            cotizado_por=nombre_gestor,
            revisado_por=nombre_gestor,
            gastos_json=json.dumps(gastos, ensure_ascii=False),
            mano_obra_json=json.dumps(mano_obra, ensure_ascii=False),
            fecha_generacion=datetime.utcnow(),
            bloqueada=True,
            formato='cobra' if formato == 'cobra' else '',
            site=site,
            supervisor=supervisor,
            items_json=json.dumps(items_cobra, ensure_ascii=False) if formato == 'cobra' else '[]'
        )
        db.session.add(cot_existente)
        db.session.commit()

    # Actualizar también los campos en NucleusData para que quede persistido
    rec = NucleusData.query.filter_by(proyecto_id=pid, key_value=key).first()
    if rec:
        d = json.loads(rec.data_json)
        if formato == 'cobra':
            d['COTIZACION_ITEMS'] = json.dumps(items_cobra, ensure_ascii=False)
        else:
            d['COTIZACION_GASTOS'] = json.dumps(gastos, ensure_ascii=False)
            d['COTIZACION_MANO_OBRA'] = json.dumps(mano_obra, ensure_ascii=False)
        d['COTIZACION_NOTA'] = nota
        d['COTIZACION_NUMERO'] = numero
        d['COTIZACION_BLOQUEADA'] = '1'
        rec.data_json = json.dumps(d, ensure_ascii=False)
        db.session.commit()

    # Generar PDF
    try:
        if formato == 'cobra':
            pdf_bytes = _generar_pdf_cotizacion_cobra(
                numero=numero,
                site=site,
                supervisor=supervisor,
                objetivo=objetivo,
                ticket=key,
                elaborado_por=nombre_gestor,
                items=items_cobra
            )
        else:
            pdf_bytes = _generar_pdf_cotizacion(
                numero=numero,
                nota=nota,
                ticket=key,
                cotizado_por=nombre_gestor,
                revisado_por=nombre_gestor,
                fecha=ahora_peru().strftime('%d/%m/%Y'),
                gastos=gastos,
                mano_obra=mano_obra
            )
    except Exception as e:
        return jsonify({'error': f'Error al generar PDF: {str(e)}'}), 500

    from flask import make_response
    resp = make_response(pdf_bytes)
    safe_num = numero.replace('/', '-').replace(' ', '_')
    resp.headers['Content-Type'] = 'application/pdf'
    resp.headers['Content-Disposition'] = f'attachment; filename=Cotizacion_{safe_num}.pdf'
    return resp


@bp.route('/api/cotizacion/items_template', methods=['GET'])
@login_required
def api_cotizacion_items_template():
    """Genera y descarga una plantilla Excel con las columnas de items de cotización formato Cobra."""
    import io as _io
    # Columnas exactas solicitadas
    cols = ['CORRELATIVO', 'TIPO', 'TEXTO EXPLICATIVO', 'UND', 'CANTIDAD', 'VALOR UNITARIO', 'FEE %', 'VALOR TOTAL', 'COMENTARIOS']
    tipos_validos = ['REEMBOLSABLE', 'LPU', 'GASTO COBRA']
    und_validos = ['Glb', 'Und', 'm', 'm2', 'Hr', 'Día', 'Mes', 'Viaje', 'Km']
    ejemplo = {
        'CORRELATIVO': 1,
        'TIPO': 'LPU',
        'TEXTO EXPLICATIVO': 'Descripción del trabajo realizado',
        'UND': 'Glb',
        'CANTIDAD': 1,
        'VALOR UNITARIO': 100.00,
        'FEE %': 0,
        'VALOR TOTAL': 100.00,
        'COMENTARIOS': 'Comentario opcional',
    }
    buf = _io.BytesIO()
    with pd.ExcelWriter(buf, engine='openpyxl') as writer:
        df = pd.DataFrame([ejemplo], columns=cols)
        df.to_excel(writer, index=False, sheet_name='Items')
        ws = writer.sheets['Items']
        ws.freeze_panes = 'A2'
        ws.auto_filter.ref = ws.dimensions
        try:
            from openpyxl.styles import PatternFill, Font, Alignment
            from openpyxl.utils import get_column_letter
            from openpyxl.worksheet.datavalidation import DataValidation
            hdr_fill = PatternFill(start_color='1A73E8', end_color='1A73E8', fill_type='solid')
            hdr_font = Font(bold=True, color='FFFFFF', size=10)
            for idx, col_name in enumerate(cols, 1):
                cell = ws.cell(row=1, column=idx)
                cell.fill = hdr_fill
                cell.font = hdr_font
                cell.alignment = Alignment(horizontal='center', vertical='center', wrap_text=True)
            # Validación de TIPO (col B)
            dv_tipo = DataValidation(type='list', formula1='"' + ','.join(tipos_validos) + '"', allow_blank=True, showErrorMessage=True)
            dv_tipo.error = 'Elige REEMBOLSABLE, LPU o GASTO COBRA'
            dv_tipo.errorTitle = 'Tipo inválido'
            ws.add_data_validation(dv_tipo)
            dv_tipo.add('B2:B1000')
            # Validación de UND (col D)
            dv_und = DataValidation(type='list', formula1='"' + ','.join(und_validos) + '"', allow_blank=True, showErrorMessage=False)
            ws.add_data_validation(dv_und)
            dv_und.add('D2:D1000')
            # Ancho de columnas: CORRELATIVO | TIPO | TEXTO EXPLICATIVO | UND | CANTIDAD | VALOR UNITARIO | FEE % | VALOR TOTAL | COMENTARIOS
            anchos = [14, 16, 48, 12, 12, 18, 10, 16, 36]
            for idx, ancho in enumerate(anchos, 1):
                ws.column_dimensions[get_column_letter(idx)].width = ancho
        except Exception:
            pass
    buf.seek(0)
    resp = make_response(buf.read())
    resp.headers['Content-Type'] = 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
    resp.headers['Content-Disposition'] = 'attachment; filename=Plantilla_Items_Cotizacion.xlsx'
    return resp


@bp.route('/api/cotizacion/items_import', methods=['POST'])
@login_required
def api_cotizacion_items_import():
    """Recibe un Excel con items de cotización y devuelve la lista parseada como JSON."""
    f = request.files.get('file')
    if not f:
        return jsonify({'error': 'No se recibió archivo'}), 400
    fname = (f.filename or '').lower()
    try:
        if fname.endswith('.csv'):
            import io as _io
            raw = f.read()
            # Intentar UTF-8 primero, luego latin-1 como fallback
            for enc in ('utf-8-sig', 'utf-8', 'latin-1', 'cp1252'):
                try:
                    df = pd.read_csv(_io.BytesIO(raw), encoding=enc, dtype=str)
                    break
                except UnicodeDecodeError:
                    continue
            else:
                df = pd.read_csv(_io.BytesIO(raw), encoding='latin-1', dtype=str)
        else:
            import io as _io
            df = pd.read_excel(_io.BytesIO(f.read()), dtype=str)
    except Exception as e:
        return jsonify({'error': f'No se pudo leer el archivo: {str(e)}'}), 400

    df.columns = [str(c).strip().upper() for c in df.columns]
    df = df.where(pd.notna(df), '')

    # Mapas de sinónimos de columnas
    MAP = {
        'correlativo': ['CORRELATIVO', 'CORR', 'N° ITEM', 'N°ITEM', 'ITEM'],
        'TIPO': ['TIPO'],
        'texto': ['TEXTO EXPLICATIVO', 'TEXTO', 'DESCRIPCION', 'DESCRIPCIÓN', 'DETALLE'],
        'und': ['UND', 'UNIDAD', 'UNID'],
        'cantidad': ['CANTIDAD', 'CANT'],
        'valor_unitario': ['VALOR UNITARIO', 'VALOR_UNITARIO', 'V. UNITARIO', 'PRECIO', 'PRECIO UNITARIO'],
        'fee': ['FEE %', 'FEE', 'FEE%', 'FEE PORCENTAJE'],
        'comentarios': ['COMENTARIOS', 'COMENTARIO', 'NOTAS', 'NOTA'],
    }

    def _col(synonyms):
        for s in synonyms:
            if s.upper() in df.columns:
                return s.upper()
        return None

    col_corr = _col(MAP['correlativo'])
    col_tipo = _col(MAP['TIPO'])
    col_texto = _col(MAP['texto'])
    col_und = _col(MAP['und'])
    col_cant = _col(MAP['cantidad'])
    col_vu = _col(MAP['valor_unitario'])
    col_fee = _col(MAP['fee'])
    col_com = _col(MAP['comentarios'])

    items = []
    for _, row in df.iterrows():
        texto = str(row[col_texto] if col_texto else '').strip()
        cant_raw = str(row[col_cant] if col_cant else '').strip()
        vu_raw = str(row[col_vu] if col_vu else '').strip()
        # Saltar filas completamente vacías
        if not texto and not cant_raw and not vu_raw:
            continue
        tipo_raw = str(row[col_tipo] if col_tipo else '').strip().upper()
        tipo = tipo_raw if tipo_raw in ('REEMBOLSABLE', 'LPU', 'GASTO COBRA') else ''
        und = str(row[col_und] if col_und else '').strip()
        comentarios = str(row[col_com] if col_com else '').strip()
        try:
            cant = float(cant_raw.replace(',', '.')) if cant_raw else None
        except (ValueError, TypeError):
            cant = None
        try:
            vu = float(vu_raw.replace(',', '.')) if vu_raw else None
        except (ValueError, TypeError):
            vu = None
        # FEE: leer desde columna si existe; fallback automático por tipo
        fee_raw = str(row[col_fee] if col_fee else '').strip() if col_fee else ''
        try:
            fee = float(fee_raw.replace(',', '.').replace('%', '')) if fee_raw else None
        except (ValueError, TypeError):
            fee = None
        if fee is None:
            fee = 5 if tipo == 'REEMBOLSABLE' else 0
        vt = None
        if cant is not None and vu is not None:
            vt = round(cant * vu * (1 + fee / 100), 2)
        corr_raw = str(row[col_corr] if col_corr else '').strip()
        item = {
            'correlativo': corr_raw,
            'tipo': tipo,
            'texto': texto,
            'und': und,
            'cantidad': str(cant) if cant is not None else '',
            'valor_unitario': str(vu) if vu is not None else '',
            'fee': str(int(fee)) if fee == int(fee) else str(fee),
            'valor_total': str(vt) if vt is not None else '',
            'comentarios': comentarios,
        }
        items.append(item)
    if not items:
        return jsonify({'error': 'No se encontraron filas con datos. Usa la plantilla descargable como referencia.'}), 400
    return jsonify({'items': items, 'total': len(items)})


# ─────────────────────────────────────────────────────────────────────────────
# Flujo de estados del módulo Cotizaciones (4 pestañas):
#   1. Registro (Pdt. Cotización) -> al "Generar" viaja a ->
#   2. Cliente (En Aprobación) -> Aprobado -> 3. Atendido
#                              -> Rechazado (con motivo) -> vuelve a 1. Registro
#                              -> Cancelado (con motivo) -> 4. Anulado
#   Desde 1. Registro también se puede Rechazar (queda en Registro con motivo)
#   o Cancelar de plano (-> 4).
# El estado vive en la columna ESTADO COTIZACION (misma que se edita en línea).
# ─────────────────────────────────────────────────────────────────────────────
ESTADO_NUEVO = 'Pdt. Cotización'
ESTADO_COTIZADO = 'Cotizado'
ESTADO_APROBACION = 'En Aprobación'
ESTADO_SUSTENTO = 'Aprobado'
ESTADO_ATENDIDO = 'Atendido'
ESTADO_CANCELADO = 'Cancelado'

def _avisar_cambio_estado(proyecto_id, key, anterior, row, usuario):
    nuevo = _cot_estado_guardado(row)
    if nuevo == anterior:
        return
    from blueprints.rendicion import _crear_aviso
    colores = {'En Aprobación': '#FF9500', 'Aprobado': '#173E76',
               'Cotizado': '#173E76', 'Atendido': '#34C759', 'Validado': '#34C759',
               'Observado': '#FF9500', 'Rechazado': '#FF3B30', 'Cancelado': '#FF3B30'}
    site = str(row.get('NOMBRE SITE') or row.get('SITE') or row.get('NOMBRE DE SITE') or '').strip()
    texto = '%s cambió la cotización %s de %s a %s%s' % (
        usuario, key, anterior or 'Registro', nuevo,
        (' — ' + site) if site else '')
    _crear_aviso(proyecto_id, 'cotizacion_estado', texto,
                 colores.get(nuevo, '#173E76'), usuario)

ESTADOS_FLUJO = (ESTADO_NUEVO, ESTADO_COTIZADO, ESTADO_APROBACION, ESTADO_SUSTENTO, ESTADO_ATENDIDO)

# Estados viejos que la columna ya usa (siguen siendo válidos para no romper
# filas existentes ni la edición en línea validada por rows.py).
ESTADOS_LEGADO = ('En proceso', 'Observado', 'Rechazado', 'Validado', 'Cancelado')

# A qué pestaña cae cada valor guardado. Lo que no esté listado cae en la
# pestaña 1 (Registro) para que ninguna fila desaparezca de la vista.
#   - 'Validado' (viejo) -> Atendido
#   - 'Observado'/'Rechazado'/'En proceso' -> Registro
MAPA_PESTANIA = {
    ESTADO_ATENDIDO.lower(): 'atendido',
    'validado': 'atendido',
    # La pestaña intermedia "Cotización" se eliminó: lo generado (incluso el
    # estado legado 'Cotizado') se muestra directamente en la pestaña Cliente.
    ESTADO_COTIZADO.lower(): 'cliente',
    ESTADO_APROBACION.lower(): 'cliente',
    'en aprobacion': 'cliente',
    ESTADO_SUSTENTO.lower(): 'sustentar',
    'aprobado': 'sustentar',
    ESTADO_CANCELADO.lower(): 'cancelado',
    'anulado': 'cancelado',
    'anulada': 'cancelado',
}


def _cot_estado_guardado(row):
    """Valor crudo guardado en la columna ESTADO COTIZACION."""
    return str((row or {}).get('ESTADO COTIZACION') or '').strip()


def _cot_pestania(row):
    """Pestaña (1..4) a la que pertenece la fila según su estado."""
    v = _cot_estado_guardado(row).lower()
    return MAPA_PESTANIA.get(v, 'registro')


def _cot_proyecto():
    return Proyecto.query.filter_by(nombre='Cotizaciones').first()


# Cotizaciones old: un switch la deja en solo lectura (nadie agrega ni cambia estados).
# La vista nueva (Cot_New) usa los mismos servicios y se identifica con X-Nucleus-Vista.
CLAVE_BLOQUEO_OLD = 'modulo_old_bloqueado'
ROLES_BLOQUEO_OLD = ('zeno', 'suport', 'admin')


def cotizaciones_old_bloqueado():
    proy = _cot_proyecto()
    if not proy:
        return False
    fila = AppConfig.query.filter_by(proyecto_id=proy.id, clave=CLAVE_BLOQUEO_OLD).first()
    return bool(fila and fila.valor == '1')


@bp.app_context_processor
def _contexto_bloqueo_old():
    return {'cotizaciones_old_bloqueado': cotizaciones_old_bloqueado}


@bp.before_app_request
def _bloquear_cotizaciones_old():
    if request.method not in ('POST', 'PUT', 'PATCH', 'DELETE'):
        return None
    if request.headers.get('X-Nucleus-Vista') == 'cot-new' or request.path == '/api/cotizacion/modulo-old':
        return None
    ruta = request.path
    # Descargas y vistas previas siguen permitidas (solo leen).
    if any(p in ruta for p in ('descargar', 'previsualizar', 'registro_pdf', '/lista')):
        return None
    en_cotizaciones = (session.get('current_proyecto_nombre') or '').strip().lower() == 'cotizaciones'
    del_old = ruta.startswith('/api/cotizacion/') or ruta.startswith('/api/cotizaciones/') or ruta.startswith('/api/admin/cotizacion/') or (
        en_cotizaciones and ruta.startswith(('/api/rows/', '/api/import/', '/api/master/', '/api/evidencia/subir',
                                             '/api/evidencia/eliminar', '/api/config/cotizacion')))
    if del_old and session.get('user_id') and cotizaciones_old_bloqueado():
        return jsonify(error='Cotizaciones old está desactivado (solo lectura). Trabaja desde Cotizaciones.'), 423
    return None


@bp.route('/api/cotizacion/modulo-old', methods=['POST'])
@login_required
def api_cotizacion_modulo_old():
    if str(session.get('rol') or '').lower() not in ROLES_BLOQUEO_OLD:
        return jsonify(error='Solo un administrador activa o desactiva el módulo.'), 403
    proy = _cot_proyecto()
    if not proy:
        return jsonify(error='Módulo Cotizaciones no existe.'), 404
    bloquear = bool((request.get_json(silent=True) or {}).get('bloquear'))
    fila = AppConfig.query.filter_by(proyecto_id=proy.id, clave=CLAVE_BLOQUEO_OLD).first()
    if not fila:
        fila = AppConfig(proyecto_id=proy.id, clave=CLAVE_BLOQUEO_OLD, valor='0')
        db.session.add(fila)
    fila.valor = '1' if bloquear else '0'
    db.session.commit()
    current_app.logger.info('Cotizaciones old %s por %s', 'desactivado' if bloquear else 'activado', session.get('username'))
    return jsonify(success=True, bloqueado=bloquear)


def _cot_en_proveedor(row):
    tipo = str(row.get('TIPO GASTO APROBACION') or '').strip().casefold()
    if tipo == 'proveedor' and _cot_pestania(row) in ('sustentar', 'atendido'):
        return True
    return bool(row.get('_TRANSITO_A_PROVEEDOR')) and _cot_pestania(row) in ('sustentar', 'atendido')


def _cot_puede_gestionar():
    return _puede_cotizaciones()


def _cot_folder(pid, key):
    BASE = os.path.abspath(os.path.dirname(os.path.dirname(__file__)))
    return os.path.join(BASE, 'static', 'evidencia', str(pid),
                        secure_filename(str(key)))


EXT_CORREO_OK = ('.pdf', '.msg', '.eml', '.doc', '.docx',
                 '.jpg', '.jpeg', '.png', '.webp')

# Formato libre: solo se bloquean tipos que podrían ejecutarse/interpretarse
# al servirse desde el servidor (HTML/SVG/JS = XSS same-origin; binarios = RCE).
EXT_CORREO_BLOQUEADAS = ('.html', '.htm', '.shtml', '.svg', '.js', '.jse',
                         '.vbs', '.vbe', '.wsf', '.wsh', '.exe', '.bat', '.cmd',
                         '.com', '.msi', '.ps1', '.psm1', '.php', '.php3',
                         '.phtml', '.sh', '.bash', '.jar', '.app', '.scr')


@bp.errorhandler(413)
def _cot_error_413(e):
    """MAX_CONTENT_LENGTH superado: responde JSON (no HTML) para que el
    frontend pueda mostrar el motivo real en vez de 'Error de red al subir.'."""
    limite_mb = int((current_app.config.get('MAX_CONTENT_LENGTH') or 0) // (1024 * 1024))
    return jsonify({'error': f'El archivo supera el tamaño máximo permitido ({limite_mb} MB).'}), 413


def _detalle_error(error):
    """Motivo corto del fallo de base de datos, para mostrarlo y poder corregirlo."""
    original = getattr(error, 'orig', error)
    texto = str(original).strip()
    return '%s: %s' % (type(original).__name__, (texto.splitlines()[0] if texto else '')[:180])


def _registrar_en_liquidaciones(origen_id, usuario):
    """Número y seguimiento de Liquidaciones de una cotización aprobada.

    Va en su propia transacción: un problema en Liquidaciones no puede impedir
    que la aprobación (decisión del cliente) quede guardada.
    """
    from models import RefacturableDetalle
    from services.liquidacion_numero import numero_liquidacion
    numero_liquidacion(origen_id)
    detalle = db.session.get(RefacturableDetalle, origen_id)
    if detalle is None:
        db.session.add(RefacturableDetalle(
            origen_id=origen_id,
            data_json=safe_json_dumps({'estado_liquidacion': 'Pendiente'}),
            actualizado_por=usuario, actualizado_en=datetime.utcnow()))
    db.session.commit()


@bp.route('/api/cotizacion/accion', methods=['POST'])
@login_required
def api_cotizacion_accion():
    """Mueve la cotización por el flujo de 4 pestañas.

    acciones:
      generar              Pdt. Cotización -> En Aprobación (viaja a Cliente)
      conformar_aprobacion En Aprobación   -> Atendido (fecha + correo .msg + comentario)
      rechazar             Cliente/Registro -> Pdt. Cotización (fecha + motivo)
      cancelar             Cliente/Registro -> Cancelado (fecha + motivo)
      revertir             un paso atrás (solo admin)
      cambiar_tipo_gasto   Caja chica <-> Proveedor en cotizaciones aprobadas
                           (entra/sale de la pestaña Proveedor)
    """
    if not _cot_puede_gestionar():
        return jsonify({'error': 'No tienes permisos para gestionar cotizaciones.'}), 403
    proy = _cot_proyecto()
    if not proy:
        return jsonify({'error': 'Módulo Cotizaciones no existe.'}), 404

    data = request.get_json(silent=True) or {}
    key = str(data.get('key') or '').strip()
    accion = str(data.get('accion') or '').strip().lower()
    if accion == 'rechazar_registro':  # alias legado del frontend
        accion = 'rechazar'
    if accion == 'aprobar':
        accion = 'conformar_aprobacion'
    if not key or accion not in ('generar', 'enviar', 'conformar_aprobacion', 'cambiar_tipo_gasto',
                                 'pasar_atendido', 'revertir', 'rechazar', 'cancelar', 'aprobar_sustento', 'rechazar_sustento',
                                 'reabrir_sustento'):
        return jsonify({'error': 'Datos incompletos o acción no válida.'}), 400

    fila = NucleusData.query.filter_by(proyecto_id=proy.id, key_value=key).first()
    if not fila:
        return jsonify({'error': 'La cotización no existe.'}), 404
    try:
        row = json.loads(fila.data_json or '{}')
    except Exception:
        row = {}

    if accion == 'reabrir_sustento':
        return _reabrir_sustento(proy, fila, row)
    regular = _cot_regularizable(row)
    if bloqueado(row) and not regular:
        return jsonify({'error':'El sustento ya fue aprobado y no puede devolverse ni modificarse.'}),403
    pestania = _cot_pestania(row)
    estado_anterior = _cot_estado_guardado(row)
    ahora = datetime.utcnow().strftime('%Y-%m-%d %H:%M:%S')
    usuario = audit_user() or 'Desconocido'
    registrar_liquidacion = False

    if accion == 'generar':
        # Se genera la cotización (PDF) y viaja DIRECTO a la pestaña Cliente
        # (queda a la espera de la conformidad del cliente). Idempotente: si ya
        # está en Cliente con cotización generada, no falla.
        if pestania == 'cliente':
            return jsonify({'success': True,
                            'estado': row.get('ESTADO COTIZACION'),
                            'pestania': 'cliente',
                            'newData': row})
        if pestania != 'registro' and not regular:
            return jsonify({'error': 'Solo se puede generar una cotización que esté en "Pdt. Cotización".'}), 409
        row['ESTADO COTIZACION'] = ESTADO_APROBACION
        row['FECHA COTIZADO'] = ahora
        row['COTIZADO POR'] = session.get('username') or usuario
        row['FECHA ENVIO CLIENTE'] = ahora
        row['ENVIADO POR'] = usuario

    elif accion == 'enviar':
        # Compatibilidad: si la fila quedó en estado legado 'Cotizado', enviarla
        # la lleva a Cliente igual que "generar".
        if pestania == 'cliente':
            return jsonify({'success': True,
                            'estado': row.get('ESTADO COTIZACION'),
                            'pestania': 'cliente',
                            'newData': row})
        return jsonify({'error': 'Ya no hay "Enviar": al generar, la cotización viaja directo a Cliente.'}), 409

    elif accion == 'conformar_aprobacion':
        if pestania != 'cliente' and not regular:
            return jsonify({'error': 'La aprobación solo aplica a una cotización "En Aprobación" (pestaña Cliente).'}), 409
        if 'tipo_gasto_aprobacion' in data:
            tipo_gasto = str(data.get('tipo_gasto_aprobacion') or '').strip()
            tipo_gasto = {'caja chica': 'Caja Chica', 'proveedor': 'Proveedor', 'transito': 'Tránsito',
                          'tránsito': 'Tránsito'}.get(tipo_gasto.casefold(), tipo_gasto)
            if tipo_gasto not in ('Caja Chica', 'Proveedor', 'Tránsito'):
                return jsonify({'error': 'Selecciona Caja Chica, Proveedor o Tránsito para aprobar.'}), 400
        else:
            existente = str(row.get('TIPO GASTO APROBACION') or '').strip()
            tipo_gasto = {'caja chica': 'Caja Chica', 'proveedor': 'Proveedor', 'transito': 'Tránsito',
                          'tránsito': 'Tránsito'}.get(existente.casefold(), existente)
            if tipo_gasto not in ('Caja Chica', 'Proveedor', 'Tránsito'):
                tipo_gasto = ''
        if tipo_gasto:
            row['TIPO GASTO APROBACION'] = tipo_gasto
            row['_PROVEEDOR_PARALELO'] = tipo_gasto == 'Proveedor'
            row['_PAGO_PENDIENTE'] = '1'
            if tipo_gasto == 'Tránsito':
                from services.cotizacion_transito import monto_transito
                monto = monto_transito(data.get('monto_transito'))
                if monto is None:
                    return jsonify({'error': 'Escribe el monto a depositar para Tránsito (mayor a 0).'}), 400
                row['MONTO TRANSITO'] = monto
            else:
                row.pop('MONTO TRANSITO', None)
        else:
            # Aprobación del cliente: queda en la pestaña Aprobados para que
            # el cotizador decida luego a qué módulo pasa.
            row.pop('TIPO GASTO APROBACION', None)
            row.pop('_PAGO_PENDIENTE', None)
            row.pop('_PROVEEDOR_PARALELO', None)
            row.pop('MONTO TRANSITO', None)
        row['ESTADO COTIZACION'] = ESTADO_SUSTENTO
        datos_caja = data.get('caja_chica') if isinstance(data.get('caja_chica'), dict) else None
        if tipo_gasto in ('Caja Chica', 'Tránsito') and datos_caja and not row.get('_CAJA_CHICA_SOLICITUD'):
            from services.caja_chica import preparar_desde_cotizacion
            from services.rendicion_presupuesto_cotizacion import monto_cotizacion
            from services.recursos_flm import familia
            if tipo_gasto == 'Tránsito':
                total_caja = row.get('MONTO TRANSITO')
            else:
                total_caja = monto_cotizacion(row.get('SUB TOTAL + FEE'), row.get('ITEMS_JSON'))
            try:
                solicitud_caja = preparar_desde_cotizacion(
                    key, row.get('N° COTIZACION') or key,
                    familia(row.get('CLIENTE') or row.get('Nombre del proyecto') or ''),
                    row.get('MOTIVO') or row.get('OBJETIVO') or '',
                    row.get('NOMBRE SITE') or '', row.get('NUMERO WO') or '',
                    total_caja, row.get('TIPO DE GASTO') or 'Gasto Cobra',
                    row.get('TIPO DE COTIZACION') or row.get('TIPO DE CONCEPTO') or ('Cotización ' + tipo_gasto),
                    datos_caja, usuario)
                db.session.flush()
            except ValueError as error:
                db.session.rollback()
                return jsonify({'error': str(error)}), 400
            row['_CAJA_CHICA_SOLICITUD'] = {'id': solicitud_caja.id, 'codigo': solicitud_caja.codigo}
        row['FECHA APROBACION'] = str(data.get('fecha_aprobacion') or '').strip() or ahora
        row['APROBADO POR'] = usuario
        row['COMENTARIO APROBACION'] = str(data.get('comentario') or '').strip()
        row['NOMBRE DE PROVEEDOR'] = str(data.get('nombre_proveedor', row.get('NOMBRE DE PROVEEDOR')) or '').strip()
        row['NOMBRE CLIENTE'] = str(data.get('nombre_cliente', row.get('NOMBRE CLIENTE')) or '').strip()
        proveedor_adjunto = str(data.get('adjunto_cotizacion_proveedor') or '').strip()
        if proveedor_adjunto:
            prefijo = '/api/cotizacion/correo/%d/%s/cotizacion_proveedor_' % (proy.id, secure_filename(key))
            if not proveedor_adjunto.startswith(prefijo) or any(c in proveedor_adjunto for c in ('<', '>', '"', "'", '\\')):
                return jsonify({'error': 'El adjunto del proveedor no corresponde a esta cotización.'}), 400
            row['ADJUNTO COTIZACION PROVEEDOR'] = proveedor_adjunto
        adj = str(data.get('adjunto_correo') or '').strip()
        recibo = data.get('recibo_correo')
        if recibo:
            if not isinstance(recibo, str):
                return jsonify(error='La confirmación del adjunto no es válida.'), 400
            try:
                correo = _firma_correo().loads(recibo, max_age=3600)
            except (BadSignature, TypeError):
                return jsonify(error='La confirmación del adjunto venció o no es válida. Vuelve a cargar el correo.'), 400
            if correo['id'] != fila.id or correo['url'] != adj:
                return jsonify(error='El correo adjunto no corresponde a esta cotización.'), 400
            _guardar_metadato_adjunto(row, '_ADJUNTOS_NOMBRES', correo['archivo'], correo['nombre'])
            if correo['asunto'] is not None:
                _guardar_metadato_adjunto(row, '_ADJUNTOS_ASUNTOS', correo['archivo'], correo['asunto'])
        if adj:
            row['ADJUNTO CORREO CLIENTE'] = adj
            nombre_adj = _nombre_adjunto_original(row, adj) or _limpiar_nombre_adjunto(data.get('nombre_correo'))
            if nombre_adj:
                row['NOMBRE CORREO CLIENTE'] = nombre_adj
        # La aprobación registra el ingreso a Liquidaciones.
        # Se conserva para seguir el caso aunque después se revierta o cancele.
        # El número y el seguimiento se guardan después de confirmar la
        # aprobación: si Liquidaciones falla, la aprobación no se pierde y el
        # arranque/numeración histórica vuelve a intentarlo.
        row.setdefault('_LIQUIDACION_INGRESO', ahora)
        registrar_liquidacion = True

    elif accion in ('aprobar_sustento','rechazar_sustento'):
        if pestania != 'atendido' and not regular:
            return jsonify({'error':'La revisión del sustento solo aplica en Atendido.'}),409
        if accion == 'aprobar_sustento':
            destinos=[]
            for wo in (_split_wos(row.get('NUMERO WO')) or ['']):
                destino=_resolver_sustento_cot(fila,wo,row)
                if not destino:return jsonify({'error':'No se encontró el WO '+wo}),409
                destinos.append(destino)
            row['_SUSTENTO_APROBADO']='1'
            row['SUSTENTO APROBADO POR']=usuario
            row['FECHA APROBACION SUSTENTO']=ahora
            for proyecto, registro in destinos:
                detalle=json.loads(registro.data_json or '{}')
                detalle['_SUSTENTO_APROBADO_COT']=str(fila.id)
                registro.data_json=safe_json_dumps(detalle)
            adicionales=json.loads(fila.data_json or '{}').get('_SUSTENTOS_ADICIONALES')
            if adicionales:row['_SUSTENTOS_ADICIONALES']=adicionales
        else:
            row['ESTADO COTIZACION']=ESTADO_SUSTENTO
            row['OBSERVACION SUSTENTO']=str(data.get('motivo') or '').strip()
            row['SUSTENTO RECHAZADO POR']=usuario
            row['FECHA RECHAZO SUSTENTO']=ahora
            row.pop('_SUSTENTO_VALIDADO',None)

    elif accion == 'pasar_atendido':
        if pestania != 'sustentar' and not regular:
            return jsonify({'error': 'Solo se puede pasar a Atendido desde la pestaña Sustentar.'}), 409
        row['ESTADO COTIZACION'] = ESTADO_ATENDIDO
        row['FECHA ATENCION'] = ahora
        row['ATENDIDO POR'] = usuario

    elif accion == 'rechazar':
        # El cliente observa/rechaza y la solicitud regresa a Pdt. Cotización
        # (pestaña 1) para que quien la pidió la corrija y reenvíe. También
        # sirve en Registro: el pedido queda rechazado con su motivo.
        if pestania not in ('registro', 'cliente') and not regular:
            return jsonify({'error': 'Solo se puede rechazar desde Registro o Cliente.'}), 409
        motivo = str(data.get('motivo') or data.get('motivo_rechazo') or '').strip()
        if not motivo:
            return jsonify({'error': 'El motivo del rechazo es obligatorio.'}), 400
        row['ESTADO COTIZACION'] = ESTADO_NUEVO
        row['FECHA RECHAZO'] = str(data.get('fecha_rechazo') or '').strip() or ahora
        row['RECHAZADO POR'] = usuario
        row['MOTIVO RECHAZO'] = motivo
        # Deja registrada la última decisión del cliente sin necesidad de columna
        comentarios = str(row.get('OBSERVACIONES', '') or '').strip()
        nota = '[Rechazo %s · %s] %s' % (row['FECHA RECHAZO'], usuario, motivo)
        row['OBSERVACIONES'] = (nota if not comentarios else (comentarios + '\n' + nota))[:2000]

    elif accion == 'cancelar':
        # Cancelado de plano: ya no sigue el flujo, va a la pestaña
        # Anulado (historial).
        if pestania == 'cancelado' or (pestania == 'atendido' and not regular):
            return jsonify({'error': 'No se puede cancelar una cotización atendida o ya cancelada.'}), 409
        motivo = str(data.get('motivo') or data.get('motivo_cancel') or '').strip()
        if not motivo:
            return jsonify({'error': 'El motivo de la cancelación es obligatorio.'}), 400
        row['ESTADO COTIZACION'] = ESTADO_CANCELADO
        row['FECHA CANCELACION'] = str(data.get('fecha_cancelacion') or '').strip() or ahora
        row['CANCELADO POR'] = usuario
        row['MOTIVO CANCELACION'] = motivo
        comentarios = str(row.get('OBSERVACIONES', '') or '').strip()
        nota = '[Cancelación %s · %s] %s' % (row['FECHA CANCELACION'], usuario, motivo)
        row['OBSERVACIONES'] = (nota if not comentarios else (comentarios + '\n' + nota))[:2000]

    elif accion == 'revertir':
        rol = str(session.get('rol') or '').strip().lower()
        if rol not in ('zeno', 'suport', 'admin'):
            return jsonify({'error': 'No tienes permisos para revertir estados.'}), 403
        if pestania == 'cliente':
            row['ESTADO COTIZACION'] = ESTADO_NUEVO
        elif pestania == 'atendido':
            row['ESTADO COTIZACION'] = ESTADO_SUSTENTO
        elif pestania == 'sustentar':
            row['ESTADO COTIZACION'] = ESTADO_APROBACION
        elif pestania == 'cancelado':
            row['ESTADO COTIZACION'] = ESTADO_NUEVO
        else:
            return jsonify({'error': 'No se puede revertir desde "Pdt. Cotización".'}), 400

    elif accion == 'cambiar_tipo_gasto':
        # Mueve la cotización entre Caja chica y Proveedor después de la
        # aprobación. La pestaña Proveedor es una vista derivada de
        # TIPO GASTO APROBACION, así que cambiar el campo "mueve" el caso.
        if pestania not in ('sustentar', 'atendido') and not regular:
            return jsonify({'error': 'El tipo de gasto solo se puede cambiar en cotizaciones aprobadas (Pdt. Sustento o Atendido).'}), 409
        tipo_gasto = str(data.get('tipo_gasto_aprobacion') or '').strip()
        tipo_gasto = {'caja chica': 'Caja Chica', 'proveedor': 'Proveedor'}.get(tipo_gasto.casefold(), tipo_gasto)
        if tipo_gasto not in ('Caja Chica', 'Proveedor'):
            return jsonify({'error': 'El tipo de gasto debe ser Caja Chica o Proveedor.'}), 400
        if tipo_gasto == 'Caja Chica':
            from services.cotizacion_transito import enviar
            try:
                enviar(fila, row, usuario, ahora)
            except ValueError as error:
                return jsonify(error=str(error)), 409
        anterior = str(row.get('TIPO GASTO APROBACION') or '').strip() or '(sin definir)'
        if tipo_gasto != anterior:
            row['TIPO GASTO APROBACION'] = tipo_gasto
            row['_PROVEEDOR_PARALELO'] = tipo_gasto == 'Proveedor'
            row['_TIPO_GASTO_MODIFICADO'] = {'anterior': anterior, 'nuevo': tipo_gasto, 'por': usuario, 'fecha': ahora}

    fila_id = fila.id
    fila.data_json = safe_json_dumps(row)
    ultimo_error = None
    from sqlalchemy.exc import InterfaceError, OperationalError, TimeoutError as TimeoutBaseDatos
    for intento in range(2):
        try:
            db.session.commit()
            ultimo_error = None
            break
        except (OperationalError, InterfaceError, TimeoutBaseDatos) as error:
            # Corte momentáneo con la base remota (Neon): se reintenta una vez
            # con la misma información antes de avisar al usuario.
            db.session.rollback()
            ultimo_error = error
            if intento == 1:
                break
            try:
                fila = db.session.get(NucleusData, fila_id)
            except SQLAlchemyError:
                fila = None
            if fila is None:
                break
            fila.data_json = safe_json_dumps(row)
        except SQLAlchemyError as error:
            db.session.rollback()
            ultimo_error = error
            break
    if ultimo_error is not None:
        db.session.rollback()
        current_app.logger.error('No se pudo guardar la acción %s de la cotización %s: %s',
                                 accion, key, _detalle_error(ultimo_error), exc_info=ultimo_error)
        # Se muestra el motivo real a quien gestiona cotizaciones: permite
        # corregir el dato o avisar del corte sin tener que adivinar.
        return jsonify(error='No se pudo confirmar el guardado en la base de datos (%s). '
                             'Revisa el estado de la cotización antes de reintentar.'
                             % _detalle_error(ultimo_error)), 503
    if registrar_liquidacion:
        try:
            _registrar_en_liquidaciones(fila_id, usuario)
        except SQLAlchemyError:
            # La aprobación ya quedó guardada; la numeración histórica del
            # arranque vuelve a intentar el registro en Liquidaciones.
            db.session.rollback()
            current_app.logger.exception('La cotización %s se aprobó, pero no se pudo registrar en Liquidaciones', key)
    _avisar_cambio_estado(proy.id, key, estado_anterior, row, usuario)
    from services.cotizacion_transito import indice_transito
    try:
        row['_COTIZACION_TRANSITO'] = indice_transito().get(key)
    except SQLAlchemyError:
        # La acción se confirmó antes de consultar esta información auxiliar.
        db.session.rollback()
        current_app.logger.exception('No se pudo consultar Tránsito tras guardar la cotización %s', key)
    return jsonify({'success': True,
                    'estado': row.get('ESTADO COTIZACION'),
                    'pestania': _cot_pestania(row),
                    'caja_chica': row.get('_CAJA_CHICA_SOLICITUD') or None,
                    'newData': row})


@bp.route('/api/cotizacion/proveedor', methods=['POST'])
@login_required
def api_cotizacion_proveedor():
    if not _cot_puede_gestionar():
        return jsonify({'error': 'No tienes permisos para gestionar cotizaciones.'}), 403
    proy = _cot_proyecto()
    if not proy:
        return jsonify({'error': 'Módulo Cotizaciones no existe.'}), 404
    data = request.get_json(silent=True) or {}
    key = str(data.get('key') or '').strip()
    fila = NucleusData.query.filter_by(proyecto_id=proy.id, key_value=key).with_for_update().first()
    if not fila:
        return jsonify({'error': 'La cotización no existe.'}), 404
    row = json.loads(fila.data_json or '{}')
    if not _cot_en_proveedor(row) and not _cot_regularizable(row):
        return jsonify({'error': 'La cotización debe estar aprobada por el cliente.'}), 409
    if 'registros' in data:
        error = _guardar_registros_proveedor(proy, key, row, data.get('registros'), data.get('montos_oc'))
        if error:
            return jsonify({'error': error}), 400
        _marcar_fecha_factura(row)
        _cerrar_cotizacion_si_lista(row)
        db.session.add(NucleusHistory(proyecto_id=proy.id, key_value=key, data_json=fila.data_json))
        fila.data_json = safe_json_dumps(row)
        db.session.commit()
        return jsonify({'success': True, 'newData': row})
    numero = str(data.get('numero_factura') or '').strip()
    oc = str(data.get('numero_oc') or '').strip()
    adjunto = str(data.get('factura_proveedor') or '').strip()
    facturas = _documentos_proveedor(row, 'FACTURA')
    ocs = _documentos_proveedor(row, 'OC')
    for campo, valores, tipo in [('facturas_proveedor',facturas,'factura'),('ocs_proveedor',ocs,'oc')]:
        recibidos=data.get(campo,[])
        if not isinstance(recibidos,list) or any(not isinstance(u,str) for u in recibidos):
            return jsonify(error='Lista de adjuntos inválida.'),400
        prefijo_doc='/api/cotizacion/correo/%d/%s/%s_proveedor_'%(proy.id,secure_filename(key),tipo)
        if any(not u.startswith(prefijo_doc) or any(c in u for c in ('<','>','"',"'",'\\')) for u in recibidos):
            return jsonify(error='Un adjunto no corresponde a esta cotización.'),400
        valores.extend(u for u in recibidos if u not in valores)
    if not adjunto and facturas:adjunto=facturas[0]
    if not numero or not oc or not adjunto:
        return jsonify({'error': 'Adjunta la factura e ingresa el número de factura y el número de OC.'}), 400
    prefijo = '/api/cotizacion/correo/%d/%s/factura_proveedor_' % (proy.id, secure_filename(key))
    if not adjunto.startswith(prefijo) or any(c in adjunto for c in ('<', '>', '"', "'", '\\')):
        return jsonify({'error': 'La factura no corresponde a esta cotización.'}), 400
    subtotal = data.get('subtotal_factura', row.get('SUBTOTAL FACTURA PROVEEDOR'))
    if subtotal is None or str(subtotal).strip() == '':
        return jsonify({'error': 'Ingresa el subtotal de la factura del proveedor.'}), 400
    if subtotal is not None:
        from blueprints.refacturable import _monto, _importe
        importe = _monto(subtotal)
        if importe is None or importe < 0:
            return jsonify({'error': 'Ingresa un subtotal de factura válido, mayor o igual a cero.'}), 400
        row['SUBTOTAL FACTURA PROVEEDOR'] = _importe(importe)
    row.update({'NUMERO FACTURA PROVEEDOR': numero, 'NUMERO OC PROVEEDOR': oc,
                'ADJUNTO FACTURA PROVEEDOR': adjunto, '_PROVEEDOR_PARALELO': True})
    if adjunto not in facturas:facturas.append(adjunto)
    row['_PROVEEDOR_FACTURAS']=facturas
    row['_PROVEEDOR_OCS']=ocs
    if ocs:row['ADJUNTO OC PROVEEDOR']=ocs[0]
    _marcar_fecha_factura(row)
    _cerrar_cotizacion_si_lista(row)
    db.session.add(NucleusHistory(proyecto_id=proy.id,key_value=key,data_json=fila.data_json))
    fila.data_json = safe_json_dumps(row)
    db.session.commit()
    return jsonify({'success': True, 'newData': row})


def _marcar_fecha_factura(row):
    """SLA de Proveedor: la primera vez que quedan completas las facturas se guarda la fecha y hora (Perú)."""
    from blueprints.cot_new import documentos_proveedor
    if documentos_proveedor(row) and not row.get('FECHA FACTURA PROVEEDOR'):
        row['FECHA FACTURA PROVEEDOR'] = (datetime.utcnow() - timedelta(hours=5)).strftime('%Y-%m-%d %H:%M:%S')


def _cerrar_cotizacion_si_lista(row):
    """Cuando Proveedor ya tiene depósito + factura/OC completos, Cotizaciones pasa a Atendido."""
    from services.operaciones_modulo import marcar_atendido_si_listo
    from services.utilidades import audit_user
    usuario = audit_user() or str(session.get('username') or 'Desconocido')
    momento = (datetime.utcnow() - timedelta(hours=5)).strftime('%Y-%m-%d %H:%M:%S')
    marcar_atendido_si_listo(row, usuario, momento)


def _guardar_registros_proveedor(proy, key, row, registros, montos_oc=None):
    """Una fila por factura: número, OC, subtotal y su archivo.

    Los campos de siempre (NUMERO FACTURA/OC, SUBTOTAL, ADJUNTO) se derivan de
    la lista para que liquidaciones y dashboards sigan funcionando igual.
    """
    from decimal import Decimal
    from blueprints.refacturable import _monto, _importe
    if not isinstance(registros, list) or not registros:
        return 'Agrega al menos un registro de factura.'
    prefijo = '/api/cotizacion/correo/%d/%s/factura_proveedor_' % (proy.id, secure_filename(key))
    limpios = []
    for n, registro in enumerate(registros, 1):
        if not isinstance(registro, dict):
            return 'Registro de factura inválido.'
        factura = str(registro.get('factura') or '').strip()[:100]
        oc = str(registro.get('oc') or '').strip()[:100]
        url = str(registro.get('url') or '').strip()
        urls = registro.get('urls')
        if isinstance(urls, list):
            urls = [str(u or '').strip() for u in urls if str(u or '').strip()]
        else:
            urls = []
        if url and url not in urls:
            urls.insert(0, url)
        importe = _monto(registro.get('subtotal'))
        if not factura or not oc:
            return 'Registro %d: ingresa el número de factura y el número de OC.' % n
        if importe is None or importe < 0:
            return 'Registro %d: ingresa un subtotal válido, mayor o igual a cero.' % n
        if not urls:
            return 'Registro %d: adjunta la factura del proveedor.' % n
        if any(not u.startswith(prefijo) or any(c in u for c in ('<', '>', '"', "'", '\\')) for u in urls):
            return 'Registro %d: la factura no corresponde a esta cotización.' % n
        limpios.append({'factura': factura, 'oc': oc, 'subtotal': _importe(importe),
                        'url': urls[0], 'urls': urls})
    if montos_oc is not None:
        ordenes = {r['oc'] for r in limpios}
        if not isinstance(montos_oc, dict) or set(montos_oc) - ordenes:
            return 'Los importes deben corresponder a las OC ingresadas.'
        importes_oc = {}
        for numero, valor in montos_oc.items():
            if valor is None or str(valor).strip() == '':
                continue
            monto = _monto(valor)
            if monto is None or monto < 0:
                return 'Ingresa un importe sin IGV válido para la OC %s.' % numero
            importes_oc[numero] = _importe(monto)
        row['_PROVEEDOR_MONTOS_OC'] = importes_oc
    total = sum((_monto(r['subtotal']) for r in limpios), Decimal('0'))
    row.update({
        '_PROVEEDOR_REGISTROS': limpios,
        'NUMERO FACTURA PROVEEDOR': ', '.join(dict.fromkeys(r['factura'] for r in limpios)),
        'NUMERO OC PROVEEDOR': ', '.join(dict.fromkeys(r['oc'] for r in limpios)),
        'SUBTOTAL FACTURA PROVEEDOR': _importe(total),
        'ADJUNTO FACTURA PROVEEDOR': limpios[0]['url'],
        '_PROVEEDOR_FACTURAS': list(dict.fromkeys(u for r in limpios for u in r['urls'])),
        '_PROVEEDOR_PARALELO': True,
    })
    return None


def _documentos_proveedor(datos, tipo):
    campo='_PROVEEDOR_FACTURAS' if tipo=='FACTURA' else '_PROVEEDOR_OCS'
    items=datos.get(campo,[])
    items=items if isinstance(items,list) else []
    legado=datos.get('ADJUNTO '+tipo+' PROVEEDOR')
    return list(dict.fromkeys(([legado] if isinstance(legado,str) and legado else [])+[u for u in items if isinstance(u,str) and u]))


def _limpiar_nombre_adjunto(valor):
    """Nombre de presentación, separado de la clave técnica de almacenamiento."""
    nombre = str(valor or '').replace('\\', '/').rsplit('/', 1)[-1]
    return ''.join(c for c in nombre if ord(c) >= 32 and ord(c) != 127).strip()[:255]


def _firma_correo():
    return URLSafeTimedSerializer(current_app.secret_key, salt='cotizacion-correo-aprobacion')


def _guardar_metadato_adjunto(datos, campo, archivo, valor):
    actual = datos.get(campo)
    if not isinstance(actual, dict):
        actual = {}
        datos[campo] = actual
    actual[archivo] = valor


def _nombre_adjunto_original(datos, url):
    nombre = str(url or '').split('?', 1)[0].rsplit('/', 1)[-1]
    nombres = datos.get('_ADJUNTOS_NOMBRES')
    original = nombres.get(nombre) if isinstance(nombres, dict) else ''
    if not original and nombre == str(datos.get('ADJUNTO CORREO CLIENTE') or '').split('?', 1)[0].rsplit('/', 1)[-1]:
        original = datos.get('NOMBRE CORREO CLIENTE')
    return _limpiar_nombre_adjunto(original)


@bp.route('/api/cotizacion/subir_correo', methods=['POST'])
@bp.route('/api/cotizacion/subir_cotizacion_proveedor', methods=['POST'])
@bp.route('/api/cotizacion/subir_factura_proveedor', methods=['POST'])
@bp.route('/api/cotizacion/subir_oc_proveedor', methods=['POST'])
@bp.route('/api/cotizacion/subir_pago', methods=['POST'])
@bp.route('/api/cotizacion/subir_sustento_pdf', methods=['POST'])
@bp.route('/api/cotizacion/subir_evidencia_liquidacion', methods=['POST'])
@login_required
def api_cotizacion_subir_correo():
    """Sube la evidencia del correo del cliente (.msg/.pdf/captura) y devuelve su URL."""
    if not _cot_puede_gestionar():
        return jsonify({'error': 'No tienes permisos para subir adjuntos.'}), 403
    from services.apoyo import disco_efimero_sin_b2
    if disco_efimero_sin_b2():
        return jsonify(error='Configura el almacenamiento persistente antes de subir documentos.'),503
    proy = _cot_proyecto()
    if not proy:
        return jsonify({'error': 'Módulo Cotizaciones no existe.'}), 404

    key = (request.form.get('key') or '').strip()
    file = request.files.get('adjunto')
    es_adicional = request.path.endswith('/subir_evidencia_liquidacion')
    es_correo_aprobacion = request.path.endswith('/subir_correo') and request.form.get('para_aprobacion') == '1'
    if not key and not es_adicional:
        return jsonify({'error': 'Falta la clave del registro.'}), 400
    if file is None or not file.filename:
        return jsonify({'error': 'No se recibió ningún archivo.'}), 400
    ext = os.path.splitext(file.filename)[1].lower()
    es_factura = request.path.endswith('/subir_factura_proveedor')
    es_oc = request.path.endswith('/subir_oc_proveedor')
    es_proveedor = es_factura or es_oc or request.path.endswith('/subir_cotizacion_proveedor')
    es_pago = request.path.endswith('/subir_pago')
    es_sustento_pdf = request.path.endswith('/subir_sustento_pdf')
    if es_sustento_pdf and ext not in ('.pdf', '.xls', '.xlsx'):
        return jsonify({'error': 'Adjunta la ficha de sustento en PDF o Excel.'}), 400
    if es_adicional and ext not in ('.pdf', '.doc', '.docx', '.xls', '.xlsx', '.jpg', '.jpeg', '.png', '.webp', '.msg', '.eml'):
        return jsonify(error='Adjunta un PDF, correo, Word, Excel o imagen.'), 400
    if es_pago and ext not in ('.jpg', '.jpeg', '.png', '.webp'):
        return jsonify({'error': 'Adjunta la captura del depósito (JPG, PNG o WEBP).'}), 400
    if es_proveedor and ext not in ('.pdf', '.doc', '.docx', '.xls', '.xlsx', '.jpg', '.jpeg', '.png', '.webp'):
        return jsonify({'error': 'Adjunta un PDF, documento Word, Excel o imagen.'}), 400
    if ext in EXT_CORREO_BLOQUEADAS:
        return jsonify({'error': 'Formato no permitido (%s). Usa .msg, .pdf, .doc, JPG, PNG o WEBP.' % ext}), 400

    consulta = NucleusData.query.filter_by(proyecto_id=proy.id)
    if es_adicional:
        origen_id = request.form.get('origen_id', type=int)
        if origen_id is None or not 0 < origen_id <= 2147483647:
            return jsonify(error='Selecciona una cotización válida.'), 400
        fila = consulta.filter_by(id=origen_id).first()
    else:
        fila = consulta.filter_by(key_value=key).first()
    if not fila:
        return jsonify({'error': 'La cotización no existe.'}), 404
    key = secure_filename(fila.key_value)
    import uuid
    nombre = '%s_%s%s' % ('sustento_pdf' if es_sustento_pdf else 'evidencia_liquidacion' if es_adicional else 'pago' if es_pago else 'factura_proveedor' if es_factura else 'oc_proveedor' if es_oc else 'cotizacion_proveedor' if es_proveedor else 'correo_aprob', uuid.uuid4().hex, ext)
    ruta_tmp = None
    try:
        try:
            fd, ruta_tmp = tempfile.mkstemp(suffix=ext)
            os.close(fd)
            file.save(ruta_tmp)
            if evidencia_usa_b2():
                b2_cliente().upload_file(ruta_tmp, current_app.config['B2_BUCKET'],
                                         '%s/%s' % (key, nombre))
            else:
                folder = _cot_folder(proy.id, key)
                os.makedirs(folder, exist_ok=True)
                with open(os.path.join(folder, nombre), 'wb') as fh, \
                     open(ruta_tmp, 'rb') as src:
                    fh.write(src.read())
        except Exception:
            current_app.logger.exception('No se pudo guardar un adjunto de la cotización %s', key)
            return jsonify(error='El servidor no pudo guardar el archivo adjunto.'), 503
        url = '/api/cotizacion/correo/%d/%s/%s?v=%d' % (
            proy.id, key, nombre, int(time.time()))
        original = _limpiar_nombre_adjunto(file.filename)
        asunto = None
        if not (es_adicional or es_proveedor or es_pago) and ext in ('.msg', '.eml'):
            try:
                from services.correo_asunto import leer_asunto
                with open(ruta_tmp, 'rb') as mensaje:
                    asunto = leer_asunto(mensaje, ext)
            except Exception:
                current_app.logger.warning('No se pudo leer el asunto del correo de cotización %s', fila.id, exc_info=True)
        if es_correo_aprobacion:
            recibo = _firma_correo().dumps({'id': fila.id, 'url': url, 'archivo': nombre,
                                           'nombre': original, 'asunto': asunto})
            return jsonify(success=True, url=url, nombre=original, recibo=recibo)
        fila = NucleusData.query.filter_by(id=fila.id).populate_existing().with_for_update().one_or_none()
        if fila is None:
            return jsonify(error='La cotización ya no está disponible.'), 404
        datos = json.loads(fila.data_json or '{}')
        _guardar_metadato_adjunto(datos, '_ADJUNTOS_NOMBRES', nombre, original)
        if es_sustento_pdf:
            datos['_SUSTENTO_PDF'] = url
        if asunto is not None:
            _guardar_metadato_adjunto(datos, '_ADJUNTOS_ASUNTOS', nombre, asunto)
        if es_adicional:
            datos.setdefault('_EVIDENCIAS_LIQUIDACION', []).append({'url': url, 'nombre': original})
            db.session.add(NucleusHistory(proyecto_id=proy.id, key_value=fila.key_value, data_json=fila.data_json))
        if es_factura or es_oc:
            tipo='FACTURA' if es_factura else 'OC'
            documentos=_documentos_proveedor(datos,tipo)
            documentos.append(url)
            datos['_PROVEEDOR_FACTURAS' if es_factura else '_PROVEEDOR_OCS']=documentos
            datos.setdefault('ADJUNTO '+tipo+' PROVEEDOR',url)
            db.session.add(NucleusHistory(proyecto_id=proy.id,key_value=fila.key_value,data_json=fila.data_json))
        fila.data_json = safe_json_dumps(datos)
        db.session.commit()
        if es_adicional:
            return jsonify(success=True, url=url, nombre=original)
        return jsonify({'success': True, 'url': url, 'nombre': original, 'newData': datos})
    except SQLAlchemyError:
        db.session.rollback()
        current_app.logger.exception('No se pudo registrar el adjunto de la cotización %s', key)
        return jsonify(error='El archivo se guardó, pero no se pudo vincular a la cotización.'), 503
    finally:
        if ruta_tmp and os.path.exists(ruta_tmp):
            try:
                os.remove(ruta_tmp)
            except Exception:
                pass


@bp.route('/api/cotizacion/adjunto/eliminar', methods=['POST'])
@login_required
def api_cotizacion_adjunto_eliminar():
    """Quita un adjunto cargado por error y borra su archivo almacenado."""
    if not _cot_puede_gestionar():
        return jsonify({'error': 'No tienes permisos para eliminar adjuntos.'}), 403
    proy = _cot_proyecto()
    if not proy:
        return jsonify({'error': 'Módulo Cotizaciones no existe.'}), 404
    data = request.get_json(silent=True) or {}
    key = str(data.get('key') or '').strip()
    campo = str(data.get('campo') or '').strip().upper()
    campos = ('ADJUNTO CORREO CLIENTE', 'ADJUNTO COTIZACION PROVEEDOR', 'ADJUNTO FACTURA PROVEEDOR', 'ADJUNTO OC PROVEEDOR')
    if not key or campo not in campos:
        return jsonify({'error': 'Datos incompletos o adjunto no válido.'}), 400
    fila = NucleusData.query.filter_by(proyecto_id=proy.id, key_value=key).with_for_update().first()
    if not fila:
        return jsonify({'error': 'La cotización no existe.'}), 404
    row = json.loads(fila.data_json or '{}')
    if bloqueado(row):
        return jsonify({'error': 'El sustento ya fue aprobado y sus adjuntos no pueden modificarse.'}), 403
    tipo='FACTURA' if campo=='ADJUNTO FACTURA PROVEEDOR' else 'OC' if campo=='ADJUNTO OC PROVEEDOR' else None
    documentos=_documentos_proveedor(row,tipo) if tipo else []
    url = str(data.get('url') or row.get(campo) or '').strip()
    if tipo and url and url not in documentos:return jsonify(error='El adjunto no pertenece a este registro.'),400
    if not url:
        return jsonify({'success': True, 'newData': row})
    prefijo = '/api/cotizacion/correo/%d/%s/' % (proy.id, secure_filename(key))
    nombre = os.path.basename(url.split('?', 1)[0])
    if not url.startswith(prefijo) or not nombre or secure_filename(nombre) != nombre:
        return jsonify({'error': 'El adjunto no corresponde a esta cotización.'}), 400
    try:
        if evidencia_usa_b2():
            b2_cliente().delete_object(Bucket=current_app.config['B2_BUCKET'],
                                       Key='%s/%s' % (secure_filename(key), nombre))
        else:
            ruta = os.path.join(_cot_folder(proy.id, secure_filename(key)), nombre)
            if os.path.isfile(ruta):
                os.remove(ruta)
    except Exception:
        current_app.logger.exception('adjunto_eliminar: no se pudo borrar el archivo')
    row.pop(campo, None)
    if tipo:
        documentos=[u for u in documentos if u!=url]
        row['_PROVEEDOR_FACTURAS' if tipo=='FACTURA' else '_PROVEEDOR_OCS']=documentos
        if documentos:row[campo]=documentos[0]
    if campo == 'ADJUNTO CORREO CLIENTE':
        row.pop('NOMBRE CORREO CLIENTE', None)
    nombres = row.get('_ADJUNTOS_NOMBRES')
    if isinstance(nombres, dict):
        nombres.pop(nombre, None)
    fila.data_json = safe_json_dumps(row)
    db.session.commit()
    return jsonify({'success': True, 'newData': row})


@bp.route('/api/cotizacion/correo/<int:pid>/<path:key>/<path:nombre>')
@login_required
def api_cotizacion_correo(pid, key, nombre):
    """Sirve la evidencia del correo del cliente."""
    from services.alcance_proyectos import comprobar_archivo
    comprobar_archivo(pid, key)
    if not _cot_puede_gestionar():
        return jsonify({'error': 'No autorizado.'}), 403
    proy = _cot_proyecto()
    if not proy or int(pid) != int(proy.id):
        return jsonify({'error': 'No encontrado'}), 404
    nombre = os.path.basename(secure_filename(nombre))
    fila = NucleusData.query.filter_by(proyecto_id=pid, key_value=key).first()
    datos = json.loads(fila.data_json or '{}') if fila else {}
    original = _nombre_adjunto_original(datos, nombre) or nombre
    if evidencia_usa_b2():
        try:
            obj = b2_cliente().get_object(Bucket=current_app.config['B2_BUCKET'],
                                          Key='%s/%s' % (key, nombre))
            resp = Response(obj['Body'].read(),
                            mimetype=mimetypes.guess_type(nombre)[0] or 'application/octet-stream')
            resp.headers['Cache-Control'] = 'private, max-age=604800, immutable'
            from urllib.parse import quote
            resp.headers['Content-Disposition'] = dump_options_header('attachment', {'filename': secure_filename(original) or nombre}) + "; filename*=UTF-8''" + quote(original, safe='')
            return resp
        except Exception as error:
            from services.apoyo import comprobar_error_b2
            comprobar_error_b2(error)
            return jsonify({'error': 'No encontrado'}), 404
    folder = _cot_folder(pid, key)
    ruta = os.path.join(folder, nombre)
    if not os.path.exists(ruta):
        return jsonify({'error': 'No encontrado'}), 404
    return send_from_directory(folder, nombre, max_age=604800, as_attachment=True, download_name=original)

@bp.route('/api/cotizacion/migrar_antiguos', methods=['POST'])
@login_required
def api_cotizacion_migrar_antiguos():
    """Solo Zeno/Suport: Migra los registros antiguos (Ej: En proceso) a 'En Aprobación' (2. Cliente)."""
    if session.get('rol') not in ('zeno', 'suport'):
        return jsonify({'error': 'Solo administradores pueden migrar datos.'}), 403
    proy = _cot_proyecto()
    if not proy:
        return jsonify({'error': 'No existe el proyecto Cotizaciones.'}), 404
        
    try:
        recs = NucleusData.query.filter_by(proyecto_id=proy.id).all()
        count = 0
        for rec in recs:
            try:
                d = json.loads(rec.data_json)
                est = str(d.get('ESTADO COTIZACION', '') or '').strip()
                est_b = est.lower()
                
                # Excluir los estados que YA están mapeados a otras pestañas correctamente:
                # Pdt. Cotización (1), Atendido/Validado (3), Anulado (4), y los que ya están en 2.
                if est_b not in ('pdt. cotización', 'pdt. cotizacion', 'atendido', 'validado', 
                               'cancelado', 'anulado', 'en aprobación', 'en aprobacion', 'cotizado'):
                    d['ESTADO COTIZACION'] = 'En Aprobación'
                    rec.data_json = json.dumps(d, ensure_ascii=False)
                    count += 1
            except Exception:
                continue
        db.session.commit()
        return jsonify({'success': True, 'migrados': count})
    except Exception as e:
        db.session.rollback()
        return jsonify({'error': str(e)}), 500


# ---------------------------------------------------------------------------
# Sustento (evidencia fotográfica ligada a la fila de Cotización → su WO)
# ---------------------------------------------------------------------------

_PROYECTOS_WO_SUSTENTO = ('FLM', 'FLM - ENTEL', 'PEXT', 'FLM - INTEGRATEL', 'FLM - CLARO', 'FLM - PEXT')


def _resolver_wo_sustento(wo, cliente=None):
    """Busca la fila de un WO en los proyectos tipo WO. Devuelve (Proyecto, fila) o None."""
    wo = str(wo or '').strip()
    if not wo:
        return None
    from services.entel_old import NOMBRE as BACKUP_ENTEL
    proys = Proyecto.query.filter(Proyecto.nombre.in_(_PROYECTOS_WO_SUSTENTO + (BACKUP_ENTEL,))).all()
    from services.recursos_flm import familia
    coincidencias, respaldo = [], []
    for p in proys:
        es_backup = p.nombre == BACKUP_ENTEL
        if familia(cliente) and ('ENTEL' if es_backup else familia(p.nombre)) != familia(cliente):
            continue
        fila = NucleusData.query.filter(NucleusData.proyecto_id == p.id, func.lower(NucleusData.key_value) == wo.lower()).first()
        if fila:
            (respaldo if es_backup else coincidencias).append((p, fila))
    # El backup de Entel solo se usa si el WO ya no está en ningún proyecto FLM.
    coincidencias = coincidencias or respaldo
    return coincidencias[0] if len(coincidencias) == 1 else None


def _leer_evidencia_wo(fila, datos=None):
    """Devuelve (fotos, bitacoras) con claves inicio/proceso/cierre desde la fila del WO."""
    try:
        d = json.loads(fila.data_json) if datos is None else datos
    except Exception:
        d = {}
    fotos, bit = {}, {}
    for t in ('INICIO', 'PROCESO', 'CIERRE'):
        try:
            arr = json.loads(d.get('_EVIDENCIA_' + t) or '[]')
        except Exception:
            arr = []
        fotos[t.lower()] = [u for u in arr if u] if isinstance(arr, list) else []
        bit[t.lower()] = str(d.get('_BITACORA_' + t) or '')
    return fotos, bit


def _motivo_bloqueo_sustento(cot_data, registro, cot_id=None):
    """Explica por qué la ficha de sustento se abre en solo lectura.

    Sin este detalle la pantalla no muestra el botón de subir fotos y el usuario
    no sabe si el bloqueo es de su cotización, de otra cotización o del FLM.
    """
    if str((cot_data or {}).get('_SUSTENTO_APROBADO') or '').strip() == '1':
        return {'motivo': 'aprobado', 'cotizacion': ''}
    try:
        detalle = json.loads(registro.data_json or '{}') if registro is not None else {}
    except Exception:
        detalle = {}
    if not isinstance(detalle, dict):
        detalle = {}
    if str(detalle.get('_SUSTENTO_APROBADO') or '').strip() not in ('', '0'):
        return {'motivo': 'wo_aprobado', 'cotizacion': ''}
    aprobado_cot = str(detalle.get('_SUSTENTO_APROBADO_COT') or '').strip()
    if aprobado_cot:
        clave = ''
        try:
            otra = db.session.get(NucleusData, int(aprobado_cot))
            clave = otra.key_value if otra else ''
        except (TypeError, ValueError):
            pass
        motivo = 'aprobado' if cot_id is not None and str(aprobado_cot) == str(cot_id) else 'otra_cotizacion'
        return {'motivo': motivo, 'cotizacion': clave}
    if (str(detalle.get('_ENVIADO_APROBACION') or '').strip() == '1'
            and str(session.get('rol') or '').strip().lower() == 'contrata'):
        return {'motivo': 'enviado_aprobacion', 'cotizacion': ''}
    return {'motivo': '', 'cotizacion': ''}


def _reabrir_sustento(proy, fila, row):
    """Admin: devuelve una cotización a Sustentar y desbloquea su sustento.

    Es la única salida de un sustento ya aprobado; queda respaldo e historial.
    También repara el caso que quedó en Sustentar pero con la marca de aprobado.
    """
    if str(session.get('rol') or '').strip().lower() not in ('zeno', 'suport', 'admin'):
        return jsonify({'error': 'Solo un administrador puede devolver un sustento a Sustentar.'}), 403
    pestania = _cot_pestania(row)
    if pestania not in ('atendido', 'sustentar'):
        return jsonify({'error': 'Solo se puede devolver a Sustentar una cotización en Atendido o en Sustentar.'}), 409
    if pestania == 'sustentar' and not bloqueado(row):
        return jsonify({'error': 'Esta cotización ya está en Sustentar y su sustento no está bloqueado.'}), 409
    ahora = datetime.utcnow().strftime('%Y-%m-%d %H:%M:%S')
    usuario = audit_user() or 'Desconocido'
    anterior = _cot_estado_guardado(row)
    db.session.add(NucleusHistory(proyecto_id=proy.id, key_value=fila.key_value, data_json=fila.data_json))
    # Quitar la marca de aprobación de cada WO que este sustento bloqueó.
    for adicional in (row.get('_SUSTENTOS_ADICIONALES') or {}).values():
        if isinstance(adicional, dict) and str(adicional.get('_SUSTENTO_APROBADO_COT') or '') == str(fila.id):
            adicional.pop('_SUSTENTO_APROBADO_COT', None)
    for wo in (_split_wos(row.get('NUMERO WO')) or ['']):
        destino = _resolver_sustento_cot(fila, wo, row)
        # Los sustentos adicionales viven dentro de `row` y ya se limpiaron arriba.
        if not destino or not isinstance(destino[1], NucleusData) or destino[1].id == fila.id:
            continue
        registro = destino[1]
        detalle = json.loads(registro.data_json or '{}')
        if str(detalle.get('_SUSTENTO_APROBADO_COT') or '') == str(fila.id):
            db.session.add(NucleusHistory(proyecto_id=destino[0].id, key_value=registro.key_value, data_json=registro.data_json))
            detalle.pop('_SUSTENTO_APROBADO_COT', None)
            registro.data_json = safe_json_dumps(detalle)
    row.pop('_SUSTENTO_APROBADO', None)
    row.pop('_SUSTENTO_VALIDADO', None)
    row['ESTADO COTIZACION'] = ESTADO_SUSTENTO
    row['SUSTENTO REABIERTO POR'] = usuario
    row['FECHA REAPERTURA SUSTENTO'] = ahora
    fila.data_json = safe_json_dumps(row)
    db.session.commit()
    _avisar_cambio_estado(proy.id, fila.key_value, anterior, row, usuario)
    return jsonify({'success': True, 'estado': row.get('ESTADO COTIZACION'),
                    'pestania': _cot_pestania(row), 'newData': row})


def _resolver_sustento_cot(cot,wo,datos):
    from services.sustento import SustentoAdicional
    from services.cotizacion_ficha import fuente
    # Una cotización sin WO guarda la evidencia en su propia fila. No usar el
    # mapeo de orígenes cuando el código llega vacío (si no, se deriva a una
    # ficha adicional y se puede pisar el JSON de la cotización).
    wo = fuente(datos, wo) if str(wo or '').strip() else ''
    if not wo: return _cot_proyecto(), cot
    # Si ya se sustentó como adicional, conserva esa fuente al aparecer luego en FLM.
    if wo.strip().casefold() not in datos.get('_SUSTENTOS_ADICIONALES',{}):
        origen=_resolver_wo_sustento(wo,datos.get('CLIENTE'))
        if origen:return origen
    return _cot_proyecto(),SustentoAdicional(cot,wo)


def _cot_regularizable(datos):
    from services import regularizacion as reg
    return reg.regularizable_cotizacion(datos)


def _operaciones_culminado(datos):
    """Ficha editable desde Operaciones y Documentación mientras el caso esté en el flujo operativo."""
    if request.headers.get('X-Nucleus-Operaciones') != '1':
        return False
    from services.operaciones_modulo import estado_operacion
    if estado_operacion(datos) in ('pdt_programar', 'en_ejecucion', 'culminado', 'documentado'):
        return True
    from services import regularizacion as reg
    return reg.regularizable_operacion(datos)


@bp.route('/api/cotizacion/sustento', methods=['GET'])
@login_required
def api_cotizacion_sustento():
    """Estado del sustento: WO resuelto, fotos por tipo y bitácoras del WO."""
    if not _puede_cotizaciones():
        return jsonify({'error': 'No tienes permisos para ver el sustento.'}), 403
    key = (request.args.get('key') or '').strip()
    if not key:
        return jsonify({'error': 'Falta la clave del registro.'}), 400
    proy = _cot_proyecto()
    if not proy:
        return jsonify({'error': 'Módulo Cotizaciones no existe.'}), 404
    fila = NucleusData.query.filter_by(proyecto_id=proy.id, key_value=key).first()
    if not fila:
        return jsonify({'error': 'Registro no encontrado.'}), 404
    try:
        d = json.loads(fila.data_json)
    except Exception:
        d = {}
    wos = _split_wos(d.get('NUMERO WO'))
    info, total = [], 0
    for wo in (wos or ['']):
        r = _resolver_sustento_cot(fila,wo,d)
        if not r:
            info.append({'wo': wo, 'encontrado': False})
            continue
        p, wf = r
        fotos, bit = _leer_evidencia_wo(wf)
        n = sum(len(v) for v in fotos.values())
        total += n
        try:
            bloqueado = bool(_evidencia_aprobacion_bloquea(p.id, wf.key_value, fila.id))
        except Exception:
            bloqueado = False
        try:
            wf_data = json.loads(wf.data_json)
            wf_data = efectivos(d,wf_data,len(wos)==1)
            from services.cotizacion_ficha import ficha
            wf_data['_SUSTENTO_MANUAL'] = ficha(d, wo)
            wf_data['_key'] = wf.key_value
            fotos = {t.lower(): json.loads(wf_data.get('_EVIDENCIA_'+t) or '[]') for t in ('INICIO','PROCESO','CIERRE')}
            bit = {t.lower(): str(wf_data.get('_BITACORA_'+t) or '') for t in ('INICIO','PROCESO','CIERRE')}
            manual = wf_data['_SUSTENTO_MANUAL']
            fotos_items = sum(bool(f.get('url')) for grupo in manual.get('item_photos',{}).values()
                              for f in grupo if isinstance(f,dict))
            fotos_ubicacion = int(bool(manual.get('location_picture')))
            total += sum(sum(bool(u) for u in arr) for arr in fotos.values()) + fotos_items + fotos_ubicacion - n
            bloqueado = bloqueado or str(d.get('_SUSTENTO_APROBADO') or '') == '1'
            bloqueo = _motivo_bloqueo_sustento(d, wf, fila.id)
            if _operaciones_culminado(d):
                bloqueado = False
                bloqueo = {'motivo': '', 'cotizacion': ''}
        except Exception:
            current_app.logger.exception('No se pudo leer el sustento de %s, WO %s', key, wo)
            return jsonify(error='No se pudo cargar el sustento completo. No se modificó ningún dato; vuelve a intentarlo.'),503
        info.append({
            'wo': wo, 'encontrado': True,
            'proyecto_id': p.id, 'proyecto_nombre': p.nombre,
            'fotos': {k: sum(bool(u) for u in v) for k, v in fotos.items()},
            'fotos_urls': fotos, 'bitacoras': bit,
            'bloqueado': bloqueado, 'bloqueo': bloqueo,
            'wo_data': wf_data
        })
    from services.cotizacion_ficha import items_cotizacion,usa_ficha
    from services.lpu import listado
    aprobado_resp = str(d.get('_SUSTENTO_APROBADO') or '') == '1' and not _operaciones_culminado(d)
    return jsonify({'success': True, 'wos': info, 'items':items_cotizacion(d), 'lpu':listado() if usa_ficha(d) else [], 'total_fotos': total,
                    'estado': d.get('ESTADO COTIZACION'), 'pestania': _cot_pestania(d),
                    'sin_wo': not wos, 'cotizacion_data': d, 'sustento_aprobado': aprobado_resp})


def _urls_fotos_evidencia(valor):
    if isinstance(valor, str):
        try:
            valor = json.loads(valor) if valor.strip() else []
        except (ValueError, TypeError):
            return []
    if not isinstance(valor, list):
        return []
    return [str(u).strip() for u in valor if isinstance(u, str) and str(u).strip()]


def _fotos_totales_sustento(cot, d, nuevo, claves):
    """Reúne todas las fotos del caso (ficha, evidencias por WO, reporte y comprobantes)
    para que al documentar nunca se pierda una foto ya guardada."""
    urls = []
    reporte = d.get('OP_REPORTE') if isinstance(d.get('OP_REPORTE'), dict) else {}
    if isinstance(reporte.get('fotos'), list):
        urls.extend(str(u).strip() for u in reporte['fotos'] if str(u or '').strip())
    def agregar_fichas(fichas):
        if not isinstance(fichas, dict):
            return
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
    agregar_fichas(d.get('_SUSTENTO_FICHAS'))
    for extra in (d.get('_SUSTENTOS_ADICIONALES') or {}).values():
        if isinstance(extra, dict):
            for campo in ('_EVIDENCIA_INICIO', '_EVIDENCIA_PROCESO', '_EVIDENCIA_CIERRE'):
                urls.extend(_urls_fotos_evidencia(extra.get(campo)))
    for campo in ('_EVIDENCIA_INICIO', '_EVIDENCIA_PROCESO', '_EVIDENCIA_CIERRE'):
        urls.extend(_urls_fotos_evidencia(nuevo.get(campo)))
        urls.extend(_urls_fotos_evidencia(d.get(campo)))
    for wo in (claves or ['']):
        try:
            resultado = _resolver_sustento_cot(cot, wo, d)
            if not resultado:
                continue
            _, registro = resultado
            datos_registro = json.loads(registro.data_json or '{}')
            for campo in ('_EVIDENCIA_INICIO', '_EVIDENCIA_PROCESO', '_EVIDENCIA_CIERRE'):
                urls.extend(_urls_fotos_evidencia(datos_registro.get(campo)))
            ficha_registro = datos_registro.get('_SUSTENTO_FICHAS') if isinstance(datos_registro.get('_SUSTENTO_FICHAS'), dict) else {}
            agregar_fichas(ficha_registro)
        except Exception:
            continue
    for url in (d.get('_FOTOS_PAGO') if isinstance(d.get('_FOTOS_PAGO'), list) else []):
        if str(url or '').strip():
            urls.append(str(url).strip())
    for url in (d.get('OP_COMPROBANTE_FOTO'), d.get('FOTO PAGO')):
        if str(url or '').strip():
            urls.append(str(url).strip())
    return list(dict.fromkeys(u for u in urls if u))


def _guardar_sustento(datos, finalizar=False):
    if not _puede_cotizaciones():
        return jsonify({'error':'No tienes permisos para guardar el sustento.'}),403
    p=_cot_proyecto()
    key=str(datos.get('key') or '').strip()
    cot=NucleusData.query.filter_by(proyecto_id=p.id,key_value=key).with_for_update().first() if p else None
    if not cot:return jsonify({'error':'Cotización no encontrada.'}),404
    d=json.loads(cot.data_json or '{}')
    operaciones_modo = bool(datos.get('operaciones')) or request.headers.get('X-Nucleus-Operaciones') == '1'
    operaciones_culminado = False
    estado_operativo = ''
    if operaciones_modo:
        from services.operaciones_modulo import estado_operacion
        estado_operativo = estado_operacion(d)
        if estado_operativo not in ('pdt_programar', 'en_ejecucion', 'culminado', 'documentado'):
            from services import regularizacion as reg
            if not reg.regularizable_operacion(d):
                return jsonify({'error':'La ficha de sustento solo se edita mientras el caso está en el flujo operativo.'}),409
        if finalizar and estado_operativo not in ('culminado', 'documentado'):
            from services import regularizacion as reg
            if not reg.regularizable_operacion(d):
                return jsonify({'error':'La ficha solo se puede enviar a Documentado cuando el caso está Culminado.'}),409
        operaciones_culminado = True
    if bloqueado(d) and not operaciones_culminado:
        return jsonify({'error':'El sustento aprobado no puede modificarse.'}),403
    respaldo_cot = cot.data_json
    if _cot_pestania(d) not in ('sustentar','atendido') and not operaciones_culminado:
        return jsonify({'error':'La cotización debe estar en Sustentar o Atendido.'}),409
    claves=_split_wos(d.get('NUMERO WO'))
    wo=str(datos.get('wo') or '').strip()
    if not wo and len(claves)==1:wo=claves[0]
    if claves and not wo:return jsonify({'error':'Selecciona el WO cuyo sustento deseas guardar.'}),400
    if wo and wo.casefold() not in [c.casefold() for c in claves]:
        return jsonify({'error':'El WO no pertenece a esta cotización.'}),400
    from services.cotizacion_ficha import validar as validar_ficha, guardar as guardar_ficha, solo_cambios
    manual = None
    if 'manual' in datos:
        try: manual = validar_ficha(d, wo, claves, solo_cambios(d, wo, datos['manual'], datos.get('base_manual')))
        except ValueError as error: return jsonify({'error':str(error)}),400
    resultado=_resolver_sustento_cot(cot,wo,d)
    if not resultado:return jsonify({'error':'Primero registra este WO en el FLM correspondiente.'}),409
    proyecto,fila=resultado
    if isinstance(fila, NucleusData) and fila.id != cot.id:
        fila = NucleusData.query.filter_by(id=fila.id).populate_existing().with_for_update().one()
    from services.cotizacion_ficha import usa_ficha
    if manual is not None and not usa_ficha(d,proyecto.nombre):return jsonify(error='FLM - PEXT conserva el formulario de sustento anterior.'),400
    actual=json.loads(fila.data_json or '{}')
    if not operaciones_culminado and (bloqueado_para_cot(actual, cot.id) or _evidencia_aprobacion_bloquea(proyecto.id,fila.key_value,cot.id)):return jsonify({'error':'El sustento de este WO ya fue aprobado o está bloqueado para tu rol.'}),403
    nuevo=efectivos(d,actual,len(claves)==1)
    cambios=datos.get('evidencia') or {}
    if not isinstance(cambios,dict) or set(cambios)-set(CAMPOS):
        return jsonify({'error':'Solo se pueden guardar fotos, bitácoras y fechas del sustento.'}),400
    # Incorporar los aliases antes de comprobar concurrencia o vaciados.
    cambios = dict(cambios)
    bit = datos.get('bitacoras') or {}
    if not isinstance(bit, dict):return jsonify(error='Bitácoras inválidas.'),400
    for tipo in ('inicio','proceso','cierre'):
        if tipo in bit:cambios['_BITACORA_'+tipo.upper()] = str(bit[tipo] or '')
    for entrada,campo in [('fecha_inicio','INICIO EJECUCION'),('fecha_fin','FIN EJECUCION')]:
        if entrada in datos:cambios[campo] = str(datos[entrada] or '')
    from services.sustento import conflicto_guardado
    conflicto = conflicto_guardado(nuevo, cambios, datos.get('base_evidencia'))
    if conflicto:return jsonify(error=conflicto,codigo='SUSTENTO_DESACTUALIZADO'),409
    for campo,valor in cambios.items():
        if campo.startswith('_EVIDENCIA_'):
            try: arr=json.loads(valor) if isinstance(valor,str) and valor else (valor or [])
            except (ValueError,TypeError):return jsonify({'error':'Fotos inválidas.'}),400
            if not isinstance(arr,list) or any(not isinstance(u,str) for u in arr):
                return jsonify({'error':'Fotos inválidas.'}),400
            anteriores=json.loads(nuevo.get(campo) or '[]')
            prefijo='/api/evidencia/foto/%s/%s/'%(proyecto.id,secure_filename(fila.key_value))
            if any(u and not u.startswith(prefijo) and u not in anteriores for u in arr):
                return jsonify({'error':'Una foto no corresponde a este WO.'}),400
            nuevo[campo]=safe_json_dumps(arr)
        else:nuevo[campo]=str(valor or '')
    bit=datos.get('bitacoras') or {}
    if not isinstance(bit,dict):return jsonify({'error':'Bitácoras inválidas.'}),400
    for t in ('inicio','proceso','cierre'):
        if t in bit:nuevo['_BITACORA_'+t.upper()]=str(bit[t] or '')
    for entrada,campo in [('fecha_inicio','INICIO EJECUCION'),('fecha_fin','FIN EJECUCION')]:
        if entrada in datos:nuevo[campo]=str(datos[entrada] or '')
    from blueprints.rows import _error_fechas_ejecucion
    error=_error_fechas_ejecucion(nuevo)
    if error:return jsonify({'error':error}),400
    nuevo['_COT_EVIDENCIA_MIGRADA']='1'
    if isinstance(fila, NucleusData) and fila.id != cot.id and nuevo != actual:
        db.session.add(NucleusHistory(proyecto_id=proyecto.id,key_value=fila.key_value,data_json=fila.data_json))
    fila.data_json=safe_json_dumps(nuevo)
    if wo and proyecto.id==p.id:
        d=json.loads(cot.data_json or '{}')
    anterior=_cot_estado_guardado(d)
    if not wo and isinstance(fila, NucleusData) and fila.id == cot.id:
        d=nuevo
    if len(claves)<=1:
        # Con un solo WO la cotización conserva también la fecha/hora completa:
        # es el respaldo del reporte si el WO deja de tenerla (sync, reimport…).
        for campo,nombre in (('INICIO EJECUCION','FECHA INICIO OBRA'),('FIN EJECUCION','FECHA FIN OBRA')):
            valor=str(nuevo.get(campo) or '').strip()
            d[campo]=valor
            d[nombre]=valor[:10]
        # Las mismas fechas son la fecha de programación y la fecha de culminación
        # que se ven en Operaciones y en Liquidaciones Control.
        d['OP_FECHA_PROGRAMADA']=str(nuevo.get('INICIO EJECUCION') or '').strip()[:10]
        d['OP_FECHA_FIN']=str(nuevo.get('FIN EJECUCION') or '').strip()[:10]
    wo_definida = guardar_ficha(d, wo, claves, manual) if manual is not None else wo
    if manual is not None: nuevo['_SUSTENTO_MANUAL'] = manual
    if wo_definida:
        ejecucion = d.setdefault('_EJECUCION_WO', {})
        if wo_definida.casefold() != wo.casefold(): ejecucion.pop(wo.casefold(), None)
        ejecucion[wo_definida.casefold()] = {'inicio': str(nuevo.get('INICIO EJECUCION') or '').strip(),
                                             'fin': str(nuevo.get('FIN EJECUCION') or '').strip()}
    # Las fechas de la ficha también actualizan la programación / culminación de Operaciones.
    from blueprints.cot_new import fechas_ejecucion as _fechas_ejecucion
    _inicio, _fin = _fechas_ejecucion(d)
    if _inicio:
        d['OP_FECHA_PROGRAMADA'] = str(_inicio)[:10]
    if _fin:
        d['OP_FECHA_FIN'] = str(_fin)[:10]
    if cambios or finalizar:
        usuario = audit_user()
        if usuario:
            d['DOCUMENTADOR RESPONSABLE'] = usuario
    if finalizar:
        if operaciones_modo:
            from services.operaciones_modulo import ahora as op_ahora
            fotos_sustento = _fotos_totales_sustento(cot, d, nuevo, claves)
            pdf_sustento = str(d.get('_SUSTENTO_PDF') or '') if datos.get('modo_pdf') else ''
            if datos.get('modo_pdf') and not pdf_sustento:
                db.session.rollback()
                return jsonify({'error':'Adjunta la ficha de sustento (PDF o Excel) antes de documentar.'}),409
            if not fotos_sustento and not pdf_sustento:
                db.session.rollback()
                return jsonify({'error':'Adjunta al menos una foto en la ficha de sustento antes de documentar.'}),409
            d['_SUSTENTO_MODO'] = 'pdf' if datos.get('modo_pdf') else 'ficha'
            momento_op = op_ahora()
            usuario_op = audit_user() or ''
            reporte_anterior = d.get('OP_REPORTE') if isinstance(d.get('OP_REPORTE'), dict) else {}
            reporte_nuevo = dict(reporte_anterior)
            reporte_nuevo.update({
                'fecha': str(nuevo.get('FIN EJECUCION') or reporte_anterior.get('fecha') or '').strip()[:10] or momento_op[:10],
                'comentario': str(nuevo.get('_BITACORA_CIERRE') or reporte_anterior.get('comentario') or '').strip()[:1500],
                'fotos': fotos_sustento, 'registrado_en': momento_op, 'usuario': usuario_op,
                'pdf': pdf_sustento,
            })
            d['OP_ESTADO']='documentado'
            d['OP_ESTATUS']='Conforme'
            d['OP_DOCUMENTADO_EN']=momento_op
            d['OP_DOCUMENTADO_POR']=usuario_op
            d['OP_ACTUALIZADO']=momento_op
            d['OP_USUARIO']=usuario_op
            d['OP_REPORTE']=reporte_nuevo
            d.setdefault('_MOVIMIENTOS_OPERACION', []).append({'accion': 'documentar', 'por': usuario_op, 'fecha': momento_op})
            d['DOCUMENTADOR RESPONSABLE']=usuario_op
        else:
            d['ESTADO COTIZACION']='Atendido'
            d['_SUSTENTO_VALIDADO']=datetime.utcnow().strftime('%Y-%m-%d %H:%M:%S')
            d['ATENDIDO POR']=audit_user() or ''
    cot.data_json=safe_json_dumps(d)
    if cot.data_json != respaldo_cot:
        db.session.add(NucleusHistory(proyecto_id=p.id,key_value=cot.key_value,data_json=respaldo_cot))
    db.session.commit()
    if finalizar and not operaciones_modo:_avisar_cambio_estado(p.id,key,anterior,d,audit_user() or '')
    return jsonify({'success':True,'newData':d,'wo_data':nuevo,'wo':wo_definida,'estado':d.get('ESTADO COTIZACION'),'pestania':_cot_pestania(d),'guardados':1,'errores':[]})


@bp.route('/api/cotizacion/sustento/wo',methods=['POST'])
@login_required
def api_sustento_wo_guardar():
    return _guardar_sustento(request.get_json(silent=True) or {})


@bp.route('/api/cotizacion/sustento/guardar',methods=['POST'])
@login_required
def api_cotizacion_sustento_guardar():
    return _guardar_sustento(request.get_json(silent=True) or {},finalizar=True)


@bp.route('/api/cotizacion/sustento/sites')
@login_required
def sustento_catalogo_sites():
    if not _puede_cotizaciones():return jsonify(error='Sin permisos.'),403
    from services.cotizacion_ficha import sitios
    return jsonify(sites=sitios(request.args.get('q',''),request.args.get('field',''),request.args.get('proyecto','')))


def _ubicacion_folder(cot_id):
    return os.path.join(current_app.config.get('EVIDENCIA_DIR') or os.path.join(BASE_DIR,'static','evidencia'), 'cot_ubicacion', str(cot_id))


@bp.route('/api/cotizacion/sustento/ubicacion', methods=['POST'])
@login_required
def sustento_ubicacion_subir(item=False):
    if not _puede_cotizaciones():return jsonify(error='Sin permisos.'),403
    p=_cot_proyecto()
    cot=NucleusData.query.filter_by(proyecto_id=p.id,key_value=request.form.get('key','')).with_for_update().first() if p else None
    if not cot:return jsonify(error='Cotización no encontrada.'),404
    d=json.loads(cot.data_json or '{}');wo=request.form.get('wo','').strip()
    op_culm = _operaciones_culminado(d)
    if not op_culm and (bloqueado(d) or _cot_pestania(d) not in ('sustentar','atendido')):return jsonify(error='Este sustento no permite cambios.'),403
    if wo.casefold() not in [c.casefold() for c in (_split_wos(d.get('NUMERO WO')) or [''])]:return jsonify(error='WO no pertenece a esta cotización.'),400
    origen,registro=_resolver_sustento_cot(cot,wo,d)
    from services.cotizacion_ficha import usa_ficha
    if not usa_ficha(d,origen.nombre):return jsonify(error='FLM - PEXT conserva el formulario de sustento anterior.'),400
    if not op_culm and (bloqueado_para_cot(json.loads(registro.data_json or '{}'), cot.id) or _evidencia_aprobacion_bloquea(origen.id,registro.key_value,cot.id)):return jsonify(error='El sustento está aprobado o bloqueado.'),403
    item_key=request.form.get('item_key','')
    photo_index=None
    phase=request.form.get('phase','before')
    if item:
        if phase not in ('before','during','after'):return jsonify(error='Etapa de foto inválida.'),400
        from services.cotizacion_ficha import items_cotizacion
        if item_key not in {i['key'] for i in items_cotizacion(d)}:return jsonify(error='El ítem no pertenece a esta cotización.'),400
        anteriores=d.get('_SUSTENTO_FICHAS',{}).get(wo.casefold(),{}).get('item_photos',{}).get(item_key,[])
        if request.form.get('photo_index') is not None:
            try:photo_index=int(request.form['photo_index'])
            except (TypeError,ValueError):return jsonify(error='Foto inválida.'),400
            if photo_index<0 or photo_index>=len(anteriores):return jsonify(error='Foto no encontrada.'),400
    archivo=request.files.get('foto')
    if not archivo:return jsonify(error='Selecciona una imagen.'),400
    from services.apoyo import disco_efimero_sin_b2
    if disco_efimero_sin_b2():
        current_app.logger.error('Fotos de sustento rechazadas: falta configurar B2_BUCKET/B2_KEY_ID/B2_APP_KEY.')
        return jsonify(error='El almacenamiento de fotos no está configurado; la foto se perdería. Avisa al administrador.'),503
    contenido=archivo.read(20*1024*1024+1)
    if len(contenido)>20*1024*1024:return jsonify(error='La imagen supera los 20 MB.'),400
    from uuid import uuid4
    nombre=uuid4().hex+'.jpg';folder=_ubicacion_folder(cot.id);os.makedirs(folder,exist_ok=True)
    ruta=os.path.join(folder,nombre)
    try:
        with Image.open(io.BytesIO(contenido)) as imagen:
            imagen=ImageOps.exif_transpose(imagen).convert('RGB');imagen.thumbnail((2400,2400));imagen.save(ruta,'JPEG',quality=88)
    except Exception:
        return jsonify(error='El archivo no es una imagen válida.'),400
    if evidencia_usa_b2():
        try:b2_cliente().upload_file(ruta,current_app.config['B2_BUCKET'],f'cot_ubicacion/{cot.id}/{nombre}')
        except Exception:
            os.remove(ruta);return jsonify(error='No se pudo guardar la foto. Reintenta.'),503
    url=f'/api/cotizacion/sustento/{"foto" if item else "ubicacion"}/{cot.id}/{nombre}'
    db.session.add(NucleusHistory(proyecto_id=p.id,key_value=cot.key_value,data_json=cot.data_json))
    ficha=d.setdefault('_SUSTENTO_FICHAS',{}).setdefault(wo.casefold(),{})
    if item:
        fotos=ficha.setdefault('item_photos',{}).setdefault(item_key,[])
        adjunto={'url':url,'nombre':secure_filename(archivo.filename or 'foto.jpg'),'phase':phase}
        if photo_index is None:fotos.append(adjunto)
        else:fotos[photo_index]=adjunto
    else:ficha['location_picture']=url
    cot.data_json=safe_json_dumps(d);db.session.commit()
    return jsonify(success=True,url=url,photos=ficha.get('item_photos',{}).get(item_key,[]))


@bp.route('/api/cotizacion/sustento/pdf/eliminar', methods=['POST'])
@login_required
def sustento_pdf_eliminar():
    """Quita la ficha en PDF adjuntada por error (el archivo queda guardado, pero deja de contar)."""
    if not _puede_cotizaciones(): return jsonify(error='Sin permisos.'),403
    p=_cot_proyecto()
    datos=request.get_json(silent=True) or {}
    cot=NucleusData.query.filter_by(proyecto_id=p.id,key_value=str(datos.get('key') or '').strip()).with_for_update().first() if p else None
    if not cot: return jsonify(error='Cotización no encontrada.'),404
    d=json.loads(cot.data_json or '{}')
    if not d.get('_SUSTENTO_PDF'): return jsonify(error='No hay PDF adjunto.'),404
    if str(d.get('OP_ESTADO') or '').strip() == 'documentado': return jsonify(error='El caso ya está documentado; no se puede quitar el PDF.'),409
    db.session.add(NucleusHistory(proyecto_id=p.id,key_value=cot.key_value,data_json=cot.data_json))
    d.pop('_SUSTENTO_PDF',None); d.pop('_SUSTENTO_MODO',None)
    cot.data_json=safe_json_dumps(d)
    db.session.commit()
    return jsonify(success=True,newData=d)


@bp.route('/api/cotizacion/sustento/foto/eliminar', methods=['POST'])
@login_required
def sustento_foto_eliminar():
    """Elimina una foto de ubicación o de un ítem del sustento."""
    if not _puede_cotizaciones(): return jsonify(error='Sin permisos.'),403
    p=_cot_proyecto()
    datos=request.get_json(silent=True) or {}
    cot=NucleusData.query.filter_by(proyecto_id=p.id,key_value=str(datos.get('key') or '').strip()).with_for_update().first() if p else None
    if not cot:return jsonify(error='Cotización no encontrada.'),404
    d=json.loads(cot.data_json or '{}');wo=str(datos.get('wo') or '').strip()
    op_culm = _operaciones_culminado(d)
    if not op_culm and (bloqueado(d) or _cot_pestania(d) not in ('sustentar','atendido')):return jsonify(error='Este sustento no permite cambios.'),403
    if wo.casefold() not in [c.casefold() for c in (_split_wos(d.get('NUMERO WO')) or [''])]:return jsonify(error='WO no pertenece a esta cotización.'),400
    origen,registro=_resolver_sustento_cot(cot,wo,d)
    if not origen:return jsonify(error='Primero registra este WO en el FLM correspondiente.'),409
    from services.cotizacion_ficha import usa_ficha
    if not usa_ficha(d,origen.nombre):return jsonify(error='FLM - PEXT conserva el formulario de sustento anterior.'),400
    if not op_culm and (bloqueado_para_cot(json.loads(registro.data_json or '{}'), cot.id) or _evidencia_aprobacion_bloquea(origen.id,registro.key_value,cot.id)):return jsonify(error='El sustento está aprobado o bloqueado.'),403
    item_key=str(datos.get('item_key') or '').strip()
    url=str(datos.get('url') or '').strip()
    db.session.add(NucleusHistory(proyecto_id=p.id,key_value=cot.key_value,data_json=cot.data_json))
    ficha=d.get('_SUSTENTO_FICHAS',{}).get(wo.casefold(),{})
    if item_key:
        from services.cotizacion_ficha import items_cotizacion
        if item_key not in {i['key'] for i in items_cotizacion(d)}:return jsonify(error='El ítem no pertenece a esta cotización.'),400
        fotos=ficha.get('item_photos',{}).get(item_key,[])
        indice=next((i for i,foto in enumerate(fotos) if isinstance(foto,dict) and foto.get('url')==url),None)
        if indice is None:return jsonify(error='Foto no encontrada.'),404
        fotos.pop(indice)
        if not fotos:ficha.get('item_photos',{}).pop(item_key,None)
    else:
        if not url or ficha.get('location_picture')!=url:return jsonify(error='Foto no encontrada.'),404
        ficha.pop('location_picture',None)
    nombre=os.path.basename(url.split('?',1)[0])
    prefijo='/api/cotizacion/sustento/%s/%s/'%('foto' if item_key else 'ubicacion',cot.id)
    if not url.startswith(prefijo) or not nombre or secure_filename(nombre)!=nombre:
        return jsonify(error='La foto no corresponde a esta cotización.'),400
    # El archivo se conserva para poder recuperarlo; solo se quita de la ficha.
    cot.data_json=safe_json_dumps(d);db.session.commit()
    return jsonify(success=True,photos=ficha.get('item_photos',{}).get(item_key,[]) if item_key else [])


@bp.route('/api/cotizacion/sustento/foto/<int:cot_id>/<nombre>')
@bp.route('/api/cotizacion/sustento/ubicacion/<int:cot_id>/<nombre>')
@login_required
def sustento_ubicacion_ver(cot_id,nombre):
    if not _puede_cotizaciones():return jsonify(error='Sin permisos.'),403
    p=_cot_proyecto();cot=NucleusData.query.filter_by(id=cot_id,proyecto_id=p.id).first() if p else None
    if not cot or secure_filename(nombre)!=nombre:return jsonify(error='Foto no encontrada.'),404
    url=request.path
    fichas=json.loads(cot.data_json or '{}').get('_SUSTENTO_FICHAS',{})
    referencias=[f.get('location_picture') for f in fichas.values()]
    referencias.extend(foto.get('url') for f in fichas.values() for grupo in f.get('item_photos',{}).values() for foto in grupo if isinstance(foto,dict))
    if url not in referencias:return jsonify(error='Foto no encontrada.'),404
    if evidencia_usa_b2():
        try:
            objeto=b2_cliente().get_object(Bucket=current_app.config['B2_BUCKET'],Key=f'cot_ubicacion/{cot_id}/{nombre}')
            return send_file(io.BytesIO(objeto['Body'].read()),mimetype='image/jpeg')
        except Exception:
            if not os.path.isfile(os.path.join(_ubicacion_folder(cot_id),nombre)):return jsonify(error='Foto temporalmente no disponible.'),503
    return send_from_directory(_ubicacion_folder(cot_id),nombre)


@bp.route('/api/cotizacion/sustento/item-foto',methods=['POST'])
@login_required
def sustento_item_foto_subir():
    return sustento_ubicacion_subir(item=True)


@bp.route('/api/cotizacion/sustento/responsables',methods=['GET','PATCH'])
@login_required
def sustento_responsables():
    if not _puede_cotizaciones():return jsonify(error='Sin permisos.'),403
    proyecto=_cot_proyecto()
    if not proyecto:return jsonify(error='Cotizaciones no existe.'),404
    config=AppConfig.query.filter_by(proyecto_id=proyecto.id,clave='cot_work_responsibles').first()
    if request.method=='GET':return jsonify(opciones=json.loads(config.valor) if config else [])
    if session.get('rol') not in ('zeno','suport','supervisor'):return jsonify(error='No tienes permisos para administrar opciones.'),403
    values=(request.get_json(silent=True) or {}).get('opciones')
    if not isinstance(values,list) or len(values)>500 or any(not isinstance(v,str) or not v.strip() or len(v)>200 for v in values):
        return jsonify(error='Ingresa nombres válidos, de hasta 200 caracteres.'),400
    values=list(dict.fromkeys(v.strip() for v in values))
    if not config:
        config=AppConfig(proyecto_id=proyecto.id,clave='cot_work_responsibles');db.session.add(config)
    config.valor=json.dumps(values,ensure_ascii=False);db.session.commit()
    return jsonify(opciones=values)


@bp.route('/api/cotizacion/sustento/expediente')
@login_required
def sustento_expediente():
    if not _puede_cotizaciones():return jsonify(error='Sin permisos.'),403
    proyecto=_cot_proyecto()
    cot=NucleusData.query.filter_by(proyecto_id=proyecto.id,key_value=request.args.get('key','')).first() if proyecto else None
    if not cot:return jsonify(error='Cotización no encontrada.'),404
    datos=json.loads(cot.data_json or '{}');wo=request.args.get('wo','').strip()
    if wo.casefold() not in [v.casefold() for v in (_split_wos(datos.get('NUMERO WO')) or [''])]:
        return jsonify(error='WO no pertenece a esta cotización.'),400
    from services.cotizacion_ficha import usa_ficha,ficha
    if not usa_ficha(datos):return jsonify(error='Este expediente no aplica a FLM - PEXT.'),400
    origen,registro=_resolver_sustento_cot(cot,wo,datos)
    from services.sustento import efectivos
    evidencia=efectivos(datos,json.loads(registro.data_json or '{}'),len(_split_wos(datos.get('NUMERO WO')))<=1)
    def read_photo(url):
        match=re.fullmatch(r'/api/cotizacion/sustento/(?:foto|ubicacion)/'+str(cot.id)+r'/([a-f0-9]{32}\.jpg)',str(url))
        if not match:raise ValueError('Una foto tiene una referencia inválida. Revisa los adjuntos del sustento.')
        name=match.group(1);path=os.path.join(_ubicacion_folder(cot.id),name)
        if os.path.isfile(path):
            with open(path,'rb') as source:return source.read()
        if evidencia_usa_b2():
            try:return b2_cliente().get_object(Bucket=current_app.config['B2_BUCKET'],Key=f'cot_ubicacion/{cot.id}/{name}')['Body'].read()
            except Exception:pass
        raise ValueError('No se pudo recuperar una foto. Reintenta antes de generar el expediente.')
    from services.cotizacion_expediente import generar
    datos['_key']=cot.key_value
    try:output=generar(datos,ficha(datos,wo),evidencia,wo,read_photo,ahora_peru())
    except (ValueError,OSError) as error:return jsonify(error=str(error)),400
    filename=secure_filename('Expediente_'+str(datos.get('N° COTIZACION') or cot.key_value)+'_'+(wo or 'sin_WO'))+'.xlsx'
    response=send_file(output,as_attachment=True,download_name=filename,mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
    response.headers['Cache-Control']='private, no-store'
    return response
