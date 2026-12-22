# -*- coding: utf-8 -*-
import os, io, re, json, time, glob, zipfile, gzip, mimetypes, tempfile
BASE_DIR = os.path.abspath(os.path.dirname(os.path.dirname(__file__)))
from datetime import datetime, timedelta
from uuid import uuid4
from collections import Counter
from flask import (Blueprint, request, jsonify, session, redirect, url_for,
                   render_template, current_app, make_response,
                   send_from_directory, send_file, Response, abort)
from werkzeug.security import generate_password_hash, check_password_hash
from werkzeug.utils import secure_filename
from sqlalchemy import func
from sqlalchemy.exc import IntegrityError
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
    inject_kpis,
    audit_user,
    _parse_galones,
    _combustible_fecha_norm,
    _combustible_fecha_ord,
    _combustible_filas_gen,
    _combustible_chequear,
    _combustible_validar_gasto,
    _flm_registro_hermano,
    _flm_sync_campos,
)
from services.sustento import cambio_bloqueado
from services.recursos_flm import contexto_recursos, validar_fila_catalogo, familia


bp = Blueprint('rows', __name__)


def _error_estado_cotizacion(row_dict, updates):
    """El estado avanza con /api/cotizacion/accion, que exige correo, sustento, etc.

    Por la edición de filas solo un administrador puede corregirlo; si no,
    cualquiera saltaría el flujo poniendo "Atendido" o "Aprobado" a mano.
    """
    if session.get('current_proyecto_nombre') != 'Cotizaciones' or 'ESTADO COTIZACION' not in updates:
        return None
    actual = str(row_dict.get('ESTADO COTIZACION') or '').strip()
    nuevo = str(updates.get('ESTADO COTIZACION') or '').strip()
    if nuevo == actual or session.get('rol') in ('zeno', 'suport'):
        return None
    return 'El estado de la cotización se cambia con los botones del flujo.'


def _error_fechas_ejecucion(datos):
    fechas = []
    for campo in ('INICIO EJECUCION', 'FIN EJECUCION'):
        valor = str(datos.get(campo) or '').strip()
        try:
            fechas.append(datetime.fromisoformat(valor) if valor else None)
        except ValueError:
            return 'La fecha de ejecución no es válida.'
    if all(fechas):
        try:
            if fechas[1] < fechas[0]:
                return 'El fin de ejecución no puede ser anterior al inicio.'
        except TypeError:
            return 'Las fechas deben utilizar el mismo formato horario.'
    return None




def _documento_dataper_ocupado(pid, doc, excluir_id=None):
    """Nombre de otra persona de Dataper con ese documento (clave o campo DOCUMENTO), o None."""
    from services.formularios_prueba import documento, valor
    doc = documento(doc)
    if not doc:
        return None
    candidatos = NucleusData.query.filter(NucleusData.proyecto_id == pid,
                                          (NucleusData.key_value.contains(doc)) | (NucleusData.data_json.contains(doc)))
    for otro in candidatos:
        if otro.id == excluir_id:
            continue
        try:
            datos = json.loads(otro.data_json or '{}')
        except ValueError:
            datos = {}
        if doc in (documento(otro.key_value), documento(valor(datos, 'DOCUMENTO'))):
            return str(valor(datos, 'TECNICO') or otro.key_value).strip()
    return None


def _cambiar_documento_dataper(dataper, record, fila, key, nuevo):
    """Cambia el documento y la clave juntos (la clave es la que usa el ingreso del técnico)."""
    ocupado = _documento_dataper_ocupado(dataper.id, nuevo, excluir_id=record.id)
    if ocupado:
        return jsonify({'error': 'Ya existe otra persona con el documento %s (%s).' % (nuevo, ocupado)}), 400
    if NucleusData.query.filter(NucleusData.proyecto_id == dataper.id, NucleusData.key_value == nuevo,
                                NucleusData.id != record.id).first():
        return jsonify({'error': 'Ya existe otra persona con el documento %s.' % nuevo}), 400
    pk = AppConfig.query.filter_by(proyecto_id=dataper.id, clave='primary_key').first()
    campo = pk.valor if pk and pk.valor else 'DOCUMENTO'
    fila[campo] = nuevo
    record.key_value, record.data_json = nuevo, json.dumps(fila, ensure_ascii=False)
    # La clave del portal era del documento mal escrito: con el nuevo vuelve a ser el documento.
    from services import claves_tecnico
    from services.formularios_prueba import documento
    claves_tecnico.restablecer(documento(key))
    NucleusHistory.query.filter_by(proyecto_id=dataper.id, key_value=key).update({'key_value': nuevo})
    db.session.add(HistorialCambios(proyecto_id=dataper.id, usuario_id=session.get('user_id'),
                                    username=audit_user(), key_value=nuevo, campo_modificado=campo,
                                    valor_anterior=key, valor_nuevo=nuevo))
    db.session.commit()
    return jsonify({'success': True, 'key': nuevo})


@bp.route('/api/dataper/documento', methods=['POST'])
@login_required
def api_dataper_cambiar_documento():
    """Personal administrativo (no Contrata) corrige el documento de un registro de Dataper."""
    rol = str(session.get('rol') or '').strip().lower()
    if rol in ('demo', 'contrata'):
        return jsonify({'error': 'Tu rol no permite editar Dataper.'}), 403
    from services.utilidades import get_menu_proyectos
    dataper = next((p for p in get_menu_proyectos(session.get('user_id'), rol) if p.nombre == 'Dataper'), None)
    if dataper is None:
        return jsonify({'error': 'No tienes acceso a Dataper.'}), 403
    datos = request.get_json(silent=True) or {}
    key = str(datos.get('key') or '').strip()
    nuevo = str(datos.get('nuevo') or '').strip().upper()
    if not re.fullmatch(r'[0-9A-Z]{6,15}', nuevo):
        return jsonify({'error': 'El documento debe tener de 6 a 15 letras o números, sin espacios.'}), 400
    record = NucleusData.query.filter_by(proyecto_id=dataper.id, key_value=key).first() if key else None
    if not record:
        return jsonify({'error': 'Personal no encontrado en Dataper.'}), 404
    fila = json.loads(record.data_json)
    if contexto_recursos() and not validar_fila_catalogo(fila):
        return jsonify({'error': 'El registro pertenece a otro FLM.'}), 403
    if nuevo == key:
        return jsonify({'success': True, 'key': key})
    return _cambiar_documento_dataper(dataper, record, fila, key, nuevo)


@bp.route('/api/dataper/clave/restablecer', methods=['POST'])
@login_required
def api_dataper_restablecer_clave():
    """Personal administrativo con Dataper: la clave del portal vuelve al documento."""
    rol = str(session.get('rol') or '').strip().lower()
    if rol in ('demo', 'contrata'):
        return jsonify({'error': 'Tu rol no permite restablecer claves.'}), 403
    from services.utilidades import get_menu_proyectos
    dataper = next((p for p in get_menu_proyectos(session.get('user_id'), rol) if p.nombre == 'Dataper'), None)
    if dataper is None:
        return jsonify({'error': 'No tienes acceso a Dataper.'}), 403
    key = str((request.get_json(silent=True) or {}).get('key') or '').strip()
    if not key or not NucleusData.query.filter_by(proyecto_id=dataper.id, key_value=key).first():
        return jsonify({'error': 'Personal no encontrado en Dataper.'}), 404
    from services import claves_tecnico
    from services.formularios_prueba import documento
    claves_tecnico.restablecer(documento(key))
    db.session.add(HistorialCambios(proyecto_id=dataper.id, usuario_id=session.get('user_id'),
                                    username=audit_user(), key_value=key, campo_modificado='CLAVE PORTAL',
                                    valor_anterior='', valor_nuevo='Restablecida al documento'))
    db.session.commit()
    return jsonify({'success': True})


@bp.route('/api/rows/update', methods=['POST'])
@login_required
def api_rows_update():
    pid = session.get('current_proyecto_id')
    if session.get('rol') == 'demo':
        return jsonify({'error': 'Rol DEMO no tiene permisos para actualizar datos.'}), 403
    # SITE: solo supervisor/admin puede editar
    _proy_chk = db.session.get(Proyecto, pid)
    if _proy_chk and _proy_chk.nombre.strip() == 'SITE' and session.get('rol') not in ('zeno', 'suport', 'supervisor'):
        return jsonify({'error': 'Solo supervisor o admin puede editar sites.'}), 403
    try:
        data = request.json
        key_val = data.get('key')
        field = data.get('field')
        value = data.get('value')
        contexto = contexto_recursos()
        if contexto and session.get('current_proyecto_nombre') in ('Dataper', 'Material') and field == 'PROYECTO' and familia(value) != contexto['familia']:
            return jsonify({'error': 'El proyecto se asigna desde el FLM de origen.'}), 400
        if not all([key_val, field]): return jsonify({'error': 'Missing data'}), 400
        if _proy_chk and _proy_chk.nombre:
            from services.flm_manual import vista_excel as _flm_vista_excel, columnas as _flm_columnas, guardar as _flm_guardar
            if _flm_vista_excel(_proy_chk.nombre):
                if str(field).strip() not in _flm_columnas(pid):
                    return jsonify({'error': 'En la vista FLM los datos del Excel son de solo lectura; solo puedes editar columnas manuales.'}), 403
                try:
                    _flm_guardar(pid, key_val, field, value, audit_user())
                except ValueError as error:
                    return jsonify({'error': str(error)}), 400
                return jsonify({'success': True})
        record = NucleusData.query.filter_by(proyecto_id=pid, key_value=str(key_val)).first()
        if not record: return jsonify({'error': 'Record not found'}), 404
        row_dict = json.loads(record.data_json)
        if session.get('current_proyecto_nombre') in ('Material','SITE','Generadores'):
            from services.proyectos_catalogo import validar as validar_proyecto
            try: value = validar_proyecto({field:value}).get(field,value)
            except ValueError as error: return jsonify(error=str(error)),400

        if session.get('current_proyecto_nombre') == 'Dataper':
            if session.get('rol') == 'contrata':
                return jsonify({'error': 'El rol Contrata no puede editar Dataper.'}), 403
            from services.personal import validar as validar_personal
            try: value = validar_personal({field:value}).get(field,value)
            except ValueError as error: return jsonify(error=str(error)),400
            # El documento es la clave del ingreso del técnico: cambia junto con la clave.
            pk_dp = AppConfig.query.filter_by(proyecto_id=pid, clave='primary_key').first()
            if field == (pk_dp.valor if pk_dp and pk_dp.valor else 'DOCUMENTO'):
                nuevo_doc = str(value or '').strip().upper()
                if not re.fullmatch(r'[0-9A-Z]{6,15}', nuevo_doc):
                    return jsonify({'error': 'El documento debe tener de 6 a 15 letras o números, sin espacios.'}), 400
                if contexto and not validar_fila_catalogo(row_dict):
                    return jsonify({'error': 'El registro pertenece a otro FLM.'}), 403
                if nuevo_doc == record.key_value:
                    row_dict[field] = nuevo_doc
                    record.data_json = json.dumps(row_dict, ensure_ascii=False)
                    db.session.commit()
                    return jsonify({'success': True, 'newData': row_dict, 'key': nuevo_doc})
                respuesta = _cambiar_documento_dataper(db.session.get(Proyecto, pid), record, row_dict, record.key_value, nuevo_doc)
                if isinstance(respuesta, tuple):
                    return respuesta
                return jsonify({'success': True, 'newData': row_dict, 'key': nuevo_doc, 'nueva_clave': True})

        from services.rendicion_validadores import error_edicion
        error = error_edicion(pid, row_dict, {field: value}, session.get('rol'))
        if error:
            return jsonify({'error': error}), 403
        if cambio_bloqueado(row_dict,{field:value}):
            return jsonify({'error':'El sustento aprobado no puede modificarse.'}),403
        error_estado = _error_estado_cotizacion(row_dict, {field: value})
        if error_estado: return jsonify({'error': error_estado}), 403
        if field in ('INICIO EJECUCION', 'FIN EJECUCION'):
            error_fechas = _error_fechas_ejecucion({**row_dict, field: value})
            if error_fechas: return jsonify({'error': error_fechas}), 400
        contexto = contexto_recursos()
        if contexto and session.get('current_proyecto_nombre') in ('Dataper', 'Material'):
            if not validar_fila_catalogo(row_dict):
                return jsonify({'error': 'El registro pertenece a otro FLM.'}), 403


        # PEXT: fila finalizada → solo zeno/suport/supervisor pueden editar
        _proy_upd = db.session.get(Proyecto, pid)
        _proy_upd_nombre = _proy_upd.nombre.strip() if _proy_upd and _proy_upd.nombre else ''
        if (_proy_upd_nombre in ('PEXT', 'FLM - PEXT', 'FLM', 'FLM - ENTEL')
                and str(row_dict.get('CATEGORY', '')).strip() == 'O&M PEXT'
                and str(row_dict.get('_FINALIZADO', '')).strip() == '1'
                and session.get('rol') not in ('zeno', 'suport', 'supervisor')):
            return jsonify({'error': 'Este WO est\u00e1 finalizado y no puede editarse. Contacta al supervisor o administrador.'}), 403

        
        if field == 'CODIGO INTERNO' and row_dict.get(field):
            return jsonify({'error': 'El código interno es permanente y no se puede cambiar.'}), 400

        # N° ORDEN correlativo: no editable una vez asignado
        if field == 'N° ORDEN':
            cur_ord = str(row_dict.get('N° ORDEN', '') or '').strip()
            if session.get('current_proyecto_nombre') == 'Cotizaciones' and str(value).strip() != cur_ord:
                return jsonify({'error': 'La orden de cotización se asigna automáticamente y no se puede editar.'}), 400
            if cur_ord and str(value).strip() != cur_ord and session.get('rol') not in ('zeno', 'suport'):
                return jsonify({'error': 'El N° de orden es correlativo automático y no se puede editar.'}), 403
        # Combustible: el gestor solo puede completar información pendiente (campos
        # vacíos); los campos ya registrados solo los edita el admin.
        proy_obj = db.session.get(Proyecto, pid)
        proy_nombre = proy_obj.nombre.strip() if proy_obj and proy_obj.nombre else ''
        if proy_nombre == 'Combustible':
            valor_actual = str(row_dict.get(field, '') or '').strip()
            if session.get('rol') not in ('zeno', 'suport') and valor_actual:
                return jsonify({'error': f'El campo {field} ya está registrado. Solo el administrador puede editarlo.'}), 403
            if field == 'GESTOR':
                return jsonify({'error': 'El campo GESTOR no se puede editar. Es quien registró el movimiento.'}), 400
            # WO NUMBER libre: acepta cualquier código (vacío = CM PENDIENTE).
            if field in ('MOVIMIENTO', 'GALONES', 'QR ASIGNADO', 'FECHA'):
                if field == 'FECHA':
                    # Normalizar formato para que el orden cronológico no se rompa
                    value = _combustible_fecha_norm(value)
                old_gen = str(row_dict.get('QR ASIGNADO', '')).strip()
                new_gen = str(value if field == 'QR ASIGNADO' else row_dict.get('QR ASIGNADO', '')).strip()
                new_mov = str(value if field == 'MOVIMIENTO' else row_dict.get('MOVIMIENTO', '')).strip().upper()
                new_gal = _parse_galones(value if field == 'GALONES' else row_dict.get('GALONES'))
                new_fec = _combustible_fecha_norm(value if field == 'FECHA' else row_dict.get('FECHA', ''))
                nuevo = {'key': str(key_val), 'fecha': new_fec, 'mov': new_mov, 'gal': new_gal}
                # Simulación cronológica: el cambio no puede dejar en negativo
                # ni el generador origen (si el QR cambia o el INGRESO se reduce)
                # ni el generador destino.
                gens_chequear = {old_gen, new_gen} - {''}
                for _g in gens_chequear:
                    _filas = [f for f in _combustible_filas_gen(pid, _g)
                              if str(f.get('key')) != str(key_val)]
                    if _g == new_gen and new_gen:
                        _filas.append(dict(nuevo))
                        _filas.sort(key=lambda f: (_combustible_fecha_ord(f['fecha']), str(f.get('key') or '')))
                    _ok, _info = _combustible_chequear(_filas)
                    if not _ok:
                        return jsonify({'error': (
                            'No hay saldo disponible para este cambio. '
                            f"QR {_g}: al {_info.get('fecha', '')} el saldo quedaría en "
                            f"{_info.get('saldo', 0):g} galones. "
                            'Revise el INGRESO correspondiente antes de editar.')}), 400

        # Cotizaciones: GESTOR y la llave (N° COTIZACION) no se editan; una vez
        # GENERADA, solo el admin puede corregir, salvo NUMERO WO cuando está en CM-PENDIENTE.
        if proy_nombre == 'Cotizaciones':
            if field == 'SOLICITADO POR':
                return jsonify({'error': 'El solicitante es el usuario que creó la cotización y no se puede editar.'}), 400
            if field == 'GESTOR':
                valor_gestor = str(row_dict.get('GESTOR', '') or '').strip()
                if valor_gestor and str(value).strip() != valor_gestor and session.get('rol') not in ('zeno', 'suport'):
                    return jsonify({'error': 'El campo GESTOR no se puede editar. Es quien registró la cotización.'}), 400
                elif not valor_gestor:
                    pass
                else:
                    return jsonify({'success': True})
            if field == 'N° COTIZACION':
                if str(value).strip() != str(row_dict.get(field) or key_val).strip():
                    return jsonify({'error': 'El N° de cotización es la llave del registro y no se puede editar.'}), 400
                else:
                    return jsonify({'success': True})
            # La cotización puede corregirse mientras espera la conformidad del
            # cliente (En Aprobación), aunque ya se haya generado el PDF. El
            # bloqueo definitivo empieza con la APROBACIÓN: desde ese momento
            # solo el administrador puede modificarla.
            # El bloqueo aplica solo a cambios REALES: reenviar un valor igual al
            # guardado (p. ej. la cadena campo por campo del modal) no se bloquea.
            _est_cot = str(row_dict.get('ESTADO COTIZACION', '') or '').strip()
            _liberada = _est_cot in ('Observado', 'Rechazado')
            _aprobada = (_est_cot in ('Aprobado', 'Atendido', 'Validado', 'Cancelado')
                         or bool(str(row_dict.get('FECHA APROBACION', '') or '').strip()))
            _ant = row_dict.get(field)
            _valor_igual = str(_ant if _ant is not None else '') == str(value if value is not None else '')
            if field == 'ESTADO COTIZACION':
                # Aprobación: la mueve cualquiera con el módulo Cotizaciones, aunque
                # la cotización ya esté GENERADA/bloqueada. Solo se valida que el
                # estado pertenezca a la lista configurada del proyecto.
                try:
                    _mc_coti = AppConfig.query.filter_by(proyecto_id=pid, clave='manual_columns').first()
                    _cols_coti = json.loads(_mc_coti.valor) if _mc_coti else []
                    _def_coti = next((c for c in _cols_coti
                                      if str(c.get('nombre', '') or '').strip() == 'ESTADO COTIZACION'), None)
                    if _def_coti and str(_def_coti.get('tipo', '')) == 'lista':
                        _opc = [str(o).strip() for o in (_def_coti.get('opciones') or [])]
                        _val_est = str(value if value is not None else '').strip()
                        if _opc and _val_est not in _opc:
                            return jsonify({'error': 'Estado de cotización inválido: ' + _val_est}), 400
                except Exception:
                    pass
                # Sale de la corrección (Observado/Rechazado -> otro estado): la
                # cotización se REABRE. Si no, al cambiar el estado primero (el
                # modal lo envía primero), todos los demás campos de ese mismo
                # guardado caían en el bloqueo por GENERADA y no se podía guardar
                # ni regenerar. Se vuelve a bloquear al volver a generar el PDF.
                _nuevo_est = str(value if value is not None else '').strip()
                if _liberada and _nuevo_est != _est_cot:
                    row_dict['GENERADA'] = ''
            elif (session.get('rol') not in ('zeno', 'suport')
                    and _aprobada and not _valor_igual):
                if field == 'NUMERO WO' and not str(row_dict.get('NUMERO WO', '') or '').strip():
                    pass
                else:
                    return jsonify({'error': 'Esta cotización ya fue APROBADA y está bloqueada. Solo el administrador puede editarla.'}), 403
        
        # Guardar en el historial de cambios (solo si el valor realmente cambió)
        valor_anterior = row_dict.get(field, '')
        if str(valor_anterior) != str(value):
            historial = HistorialCambios(
                proyecto_id=pid,
                usuario_id=session.get('user_id'),
                username=audit_user(),
                key_value=str(key_val),
                campo_modificado=field,
                valor_anterior=str(valor_anterior),
                valor_nuevo=str(value)
            )
            db.session.add(historial)
            if str(field).strip() == 'Estado de la tarea (WO State)':
                row_dict['FECHA CAMBIO ESTADO'] = datetime.utcnow().strftime('%Y-%m-%d %H:%M:%S')
        
        row_dict[field] = value
        if session.get('current_proyecto_nombre') == 'Dataper':
            from services.personal import con_nombre
            con_nombre(row_dict)
        row_dict['_ultimo_usuario_manual'] = audit_user()
        row_dict['_fecha_ultima_act_manual'] = datetime.utcnow().strftime('%Y-%m-%d %H:%M:%S')
        row_dict['EDITADO POR'] = audit_user()
        # FLM/PEXT: GESTOR = quien presiona Guardar; el admin no cuenta.
        if proy_nombre in ('FLM', 'FLM - ENTEL', 'PEXT', 'FLM - PEXT') and session.get('rol') not in ('zeno', 'suport'):
            row_dict['GESTOR'] = audit_user()
        
        # --- Instant Logic: Re-apply TablaMaestra rules for this row ---
        tablas = TablaMaestra.query.filter_by(proyecto_id=pid).all()
        for t in tablas:
            t_cols = [c.strip() for c in t.columna_criterio.split(',')]
            t_vals = [v.strip() for v in t.valor_criterio.split(',')]
            
            match = True
            for c, v in zip(t_cols, t_vals):
                if str(row_dict.get(c, '')) != v:
                    match = False
                    break
            if match:
                row_dict[t.nueva_columna] = t.nuevo_valor

        # --- Re-apply Reglas de Estado Manual ---
        reglas_manuales = ReglaEstadoManual.query.filter_by(proyecto_id=pid).all()
        for r in reglas_manuales:
            r_cols = [c.strip() for c in r.columna_criterio.split(',')]
            r_vals = [v.strip() for v in r.valor_criterio.split(',')]
            
            match = True
            for c, v in zip(r_cols, r_vals):
                if str(row_dict.get(c, '')) != v:
                    match = False
                    break
            if match:
                row_dict[r.columna_manual] = r.nuevo_valor

        record.data_json = safe_json_dumps(row_dict)
        # FLM <-> FLM - ENTEL: propaga el campo editado al CM espejo del otro proyecto.
        _sync_metas = {
            '_ultimo_usuario_manual': row_dict.get('_ultimo_usuario_manual'),
            '_fecha_ultima_act_manual': row_dict.get('_fecha_ultima_act_manual'),
            'EDITADO POR': row_dict.get('EDITADO POR'),
            'FECHA CAMBIO ESTADO': row_dict.get('FECHA CAMBIO ESTADO'),
            'GESTOR': row_dict.get('GESTOR'),
        }
        _flm_sync_campos(pid, key_val, {field: value}, _sync_metas)
        db.session.commit()
        
        # Inject KPI calculations for instant feedback
        rows_injected, _ = inject_kpis(pid, [row_dict])
        final_row = rows_injected[0]
        
        # Update schema if new tracking columns
        config_schema = AppConfig.query.filter_by(proyecto_id=pid, clave='app_schema').first()
        if config_schema:
            schema_cols = set(json.loads(config_schema.valor))
            nuevas_cols = {'_ultimo_usuario_manual', '_fecha_ultima_act_manual', 'EDITADO POR'}
            if not nuevas_cols.issubset(schema_cols):
                updated_schema = list(schema_cols.union(nuevas_cols))
                config_schema.valor = safe_json_dumps(updated_schema)
                db.session.commit()
        
        return jsonify({'success': True, 'newData': final_row})
    except Exception as e:
        db.session.rollback()
        return jsonify({'error': str(e)}), 500


@bp.route('/api/rows/edit_key', methods=['POST'])
@login_required
def api_rows_edit_key():

    
    pid = session.get('current_proyecto_id')
    data = request.json
    old_key = str(data.get('old_key', '')).strip()
    new_key = str(data.get('new_key', '')).strip()
    
    if not old_key or not new_key:
        return jsonify({'error': 'Faltan datos.'}), 400
        
    if NucleusData.query.filter_by(proyecto_id=pid, key_value=new_key).first():
        return jsonify({'error': 'El nuevo código/WO ya existe.'}), 400
        
    try:
        rec = NucleusData.query.filter_by(proyecto_id=pid, key_value=old_key).first()
        if not rec:
            return jsonify({'error': 'Registro no encontrado.'}), 404
            
        detalle_actual = json.loads(rec.data_json or '{}')
        if contexto_recursos() and session.get('current_proyecto_nombre') in ('Dataper', 'Material') and not validar_fila_catalogo(detalle_actual):
            return jsonify({'error': 'El registro pertenece a otro FLM.'}), 403
        proyecto_actual = db.session.get(Proyecto, pid)
        if proyecto_actual and proyecto_actual.nombre == 'Cotizaciones':
            return jsonify({'error': 'La clave de una cotización es permanente; conserva sus documentos y referencias.'}), 400
        asignar_pendiente = bool(proyecto_actual and proyecto_actual.nombre in ('FLM - CLARO', 'FLM - PEXT', 'FLM - INTEGRATEL') and detalle_actual.get('_WO_PENDIENTE'))
        if session.get('rol') != 'zeno' and not (asignar_pendiente and session.get('rol') in ('suport', 'admin', 'supervisor', 'gestor')):
            return jsonify({'error': 'No tienes permisos para cambiar este WO.'}), 403
        rec.key_value = new_key
        
        d = json.loads(rec.data_json)
        # Actualizar dentro del JSON si la clave vieja coincide
        for k, v in d.items():
            if k != 'CODIGO INTERNO' and str(v).strip() == old_key:
                d[k] = new_key
        if asignar_pendiente:
            cfg_pk = AppConfig.query.filter_by(proyecto_id=pid, clave='primary_key').first()
            d[cfg_pk.valor if cfg_pk and cfg_pk.valor else 'Número de WO'] = new_key
            d['_WO_PENDIENTE'] = False
        rec.data_json = json.dumps(d, ensure_ascii=False)
        
        NucleusHistory.query.filter_by(proyecto_id=pid, key_value=old_key).update({'key_value': new_key})
        HistorialCambios.query.filter_by(proyecto_id=pid, key_value=old_key).update({'key_value': new_key})
        Cotizacion.query.filter_by(proyecto_id=pid, key_value=old_key).update({'key_value': new_key})

        # FLM <-> FLM - ENTEL: renombrar el mismo CM en el proyecto hermano para
        # no perder el vínculo de sincronización entre ambos.
        _rec_her = _flm_registro_hermano(pid, old_key)
        if _rec_her is not None:
            _rec_her.key_value = new_key
            try:
                _d_her = json.loads(_rec_her.data_json)
            except Exception:
                _d_her = {}
            for k, v in _d_her.items():
                if str(v).strip() == old_key:
                    _d_her[k] = new_key
            _rec_her.data_json = json.dumps(_d_her, ensure_ascii=False)
            NucleusHistory.query.filter_by(proyecto_id=_rec_her.proyecto_id, key_value=old_key).update({'key_value': new_key})
            HistorialCambios.query.filter_by(proyecto_id=_rec_her.proyecto_id, key_value=old_key).update({'key_value': new_key})
            Cotizacion.query.filter_by(proyecto_id=_rec_her.proyecto_id, key_value=old_key).update({'key_value': new_key})
        
        db.session.commit()
        return jsonify({'success': True, 'new_key': new_key})
    except Exception as e:
        db.session.rollback()
        return jsonify({'error': str(e)}), 500


@bp.route('/api/rows/add', methods=['POST'])
@login_required
def api_rows_add():
    pid = session.get('current_proyecto_id')
    _proy_chk = db.session.get(Proyecto, pid)
    proy_nombre_chk = _proy_chk.nombre.strip() if _proy_chk and _proy_chk.nombre else ''

    if session.get('rol') == 'contrata' and proy_nombre_chk != 'Cotizaciones':
        return jsonify({'error': 'El rol Contrata no puede añadir nuevos registros.'}), 403
    
    if proy_nombre_chk == 'SITE' and session.get('rol') not in ('zeno', 'suport', 'supervisor'):
        return jsonify({'error': 'Solo supervisor o admin puede añadir sites.'}), 403
    try:
        data = request.json
        key_val = str(data.get('key', '')).strip()
        wo_solicitado = key_val
        permite_pendiente = proy_nombre_chk in ('FLM - CLARO', 'FLM - PEXT', 'FLM - INTEGRATEL')
        wo_pendiente = permite_pendiente and not key_val
        if wo_pendiente:
            key_val = 'WO-TEMP-' + uuid4().hex
        
        # Auto-generate key if none provided (proyecto sin clave primaria definida)
        if not key_val and proy_nombre_chk == 'Generadores':
            # El máximo de las filas visibles no es un ID global: otra cuenta
            # puede tener ese número en un proyecto distinto. Tampoco es seguro
            # ante dos altas simultáneas. El QR sigue siendo el dato del equipo.
            key_val = 'GEN-' + uuid4().hex
        if proy_nombre_chk == 'Cotizaciones':
            # El número que trae el formulario puede haber quedado obsoleto.
            # Se valida/asigna dentro de la transacción global de Cotizaciones.
            key_val = ''
        elif not key_val:
            existing = NucleusData.query.filter_by(proyecto_id=pid).all()
            nums = []
            for rec in existing:
                try:
                    nums.append(int(float(rec.key_value)))
                except (ValueError, TypeError):
                    pass
            key_val = str(max(nums) + 1) if nums else '1'
        else:
            # Check duplicate
            exists = NucleusData.query.filter_by(proyecto_id=pid, key_value=key_val).first()
            if exists: return jsonify({'error': f'El registro con ID {key_val} ya existe.'}), 400
        
        # Create record (with optional full data)
        row_data = data.get('data') or {}
        if not isinstance(row_data, dict):
            row_data = {}
        contexto = contexto_recursos()
        if contexto and session.get('current_proyecto_nombre') in ('Dataper', 'Material'):
            row_data['PROYECTO'] = contexto['flm_nombre']

        if proy_nombre_chk == 'Dataper':
            from services.personal import validar as validar_personal
            try: row_data = validar_personal(row_data, nuevo=True)
            except ValueError as error: return jsonify(error=str(error)),400
            from services.personal import con_nombre
            con_nombre(row_data)
            from services.formularios_prueba import documento as _doc_dp
            doc_nuevo = _doc_dp(row_data.get('DOCUMENTO') or key_val)
            ocupado = _documento_dataper_ocupado(pid, doc_nuevo)
            if ocupado:
                return jsonify({'error': 'Ya existe otra persona con el documento %s (%s).' % (doc_nuevo, ocupado)}), 400

        if proy_nombre_chk in ('Material','SITE','Generadores'):
            from services.proyectos_catalogo import validar as validar_proyecto
            try: row_data = validar_proyecto(row_data,nuevo=True)
            except ValueError as error: return jsonify(error=str(error)),400

        # Combustible: forzar GESTOR = usuario que registra y validar saldo en GASTO.
        proy_obj = db.session.get(Proyecto, pid)
        proy_nombre = proy_obj.nombre.strip() if proy_obj and proy_obj.nombre else ''
        if session.get('rol') == 'contrata' and proy_nombre in ('FLM', 'FLM - ENTEL', 'FLM - CLARO', 'FLM - PEXT', 'FLM - INTEGRATEL', 'PEXT'):
            return jsonify({'error': 'El rol Contrata no puede crear WOs nuevos: solo completa la información de los existentes.'}), 403
        if proy_nombre == 'Combustible':
            row_data['GESTOR'] = audit_user()
            mov = str(row_data.get('MOVIMIENTO', '')).strip().upper()
            gen = str(row_data.get('QR ASIGNADO', '')).strip()
            gal = row_data.get('GALONES')
            if mov == 'GASTO':
                try:
                    gal_n = float(str(gal or '').replace(',', '.').strip())
                except (ValueError, TypeError):
                    return jsonify({'error': 'Ingrese la cantidad de GALONES.'}), 400
                if not gen:
                    return jsonify({'error': 'Seleccione el QR ASIGNADO.'}), 400
                # Validación cronológica: el gasto no puede dejar en negativo
                # ningún punto del historial del generador (ni siquiera con
                # fecha anterior a otros movimientos ya registrados).
                row_data['FECHA'] = _combustible_fecha_norm(row_data.get('FECHA', ''))
                ok_g, info_g = _combustible_validar_gasto(
                    pid, gen, row_data.get('FECHA', ''), gal_n)
                if not ok_g:
                    return jsonify({'error': (
                        'No hay saldo disponible para este gasto. '
                        f"QR {gen}: al {info_g.get('fecha', '')} el saldo quedaría en "
                        f"{info_g.get('saldo', 0):g} galones. Se intentó gastar: {gal_n:g}. "
                        'Registre primero el INGRESO correspondiente.')}), 400

        # Cotizaciones: GESTOR automático y N° COTIZACION maleable (solo se fija al generar)
        if proy_nombre == 'Cotizaciones':
            solicitante = str(row_data.get('SOLICITADO POR') or '').strip()
            if solicitante:
                from services.cotizacion_solicitantes import solicitantes
                if solicitante not in solicitantes():
                    return jsonify(error='Selecciona un solicitante de la lista.'), 400
            row_data['SOLICITADO POR'] = solicitante or audit_user()
            import re
            row_data['GESTOR'] = audit_user()
            if not str(row_data.get('CLIENTE', '') or '').strip():
                row_data['CLIENTE'] = 'ENTEL'
            fecha_numero = ahora_peru()
            cliente = str(row_data['CLIENTE']).strip().upper()
            prefijo_coti = {'ENTEL':'EN', 'CLARO':'CL', 'INTEGRATEL':'IN', 'PEXT':'PX'}.get(cliente)
            if not prefijo_coti:
                return jsonify({'error':'Proyecto de cotización inválido.'}), 400
            row_data['CLIENTE'] = cliente
            from services.cotizacion_numeracion import crear, NumeroNoDisponible, NumeracionOcupada
            modo = data.get('numeracion_modo', 'automatico')
            if modo not in ('automatico', 'manual'):
                return jsonify(error='Modo de numeración inválido.'), 400
            try:
                return jsonify(crear(pid, prefijo_coti, fecha_numero, row_data, manual=modo == 'manual'))
            except NumeroNoDisponible as error:
                db.session.rollback()
                return jsonify(error=str(error), code='COTIZACION_NUMERO_NO_DISPONIBLE',
                               suggested=error.sugerido, datos_conservados=True), 409
            except NumeracionOcupada as error:
                return jsonify(error=str(error), code='COTIZACION_NUMERACION_OCUPADA', datos_conservados=True), 503

        # Cotizaciones reserva su orden dentro del mismo bloqueo de numeración.
        if proy_nombre == 'Combustible':
            max_ord = 0
            for rec in NucleusData.query.filter_by(proyecto_id=pid).all():
                try:
                    d2 = json.loads(rec.data_json)
                    v = str(d2.get('N° ORDEN', '') or '').strip()
                    if v.isdigit() and int(v) > max_ord:
                        max_ord = int(v)
                except Exception:
                    continue
            row_data['N° ORDEN'] = str(max_ord + 1)

        # Alta manual de WO (FLM/PEXT) por el gestor: exige el CM, fija CATEGORY,
        # aplica TablaMaestra (ej: Hrs Respuesta según Fault Level) y deja rastro
        # en historial + esquema para que el WO se consolide en tabla/KPIs.
        if proy_nombre in ('FLM', 'FLM - ENTEL', 'FLM - CLARO', 'FLM - PEXT', 'FLM - INTEGRATEL', 'PEXT'):
            if not key_val:
                return jsonify({'error': 'Ingrese el Número de WO (ej: CM-20260719-00000014).'}), 400
            if not str(row_data.get('CATEGORY', '') or '').strip():
                row_data['CATEGORY'] = 'O&M CRM' if proy_nombre in ('FLM', 'FLM - ENTEL', 'FLM - CLARO', 'FLM - INTEGRATEL') else 'O&M PEXT'
            pk_cfg = AppConfig.query.filter_by(proyecto_id=pid, clave='primary_key').first()
            pk_col = str(pk_cfg.valor or '').strip() if pk_cfg else ''
            if pk_col:
                row_data[pk_col] = key_val
            row_data['_ultimo_usuario_manual'] = audit_user()
            row_data['_fecha_ultima_act_manual'] = datetime.utcnow().strftime('%Y-%m-%d %H:%M:%S')
            row_data['EDITADO POR'] = audit_user()
            # FLM/PEXT: GESTOR = quien registra/edita; el admin no cuenta.
            if proy_nombre in ('FLM', 'FLM - ENTEL', 'FLM - CLARO', 'FLM - PEXT', 'FLM - INTEGRATEL', 'PEXT') and session.get('rol') not in ('zeno', 'suport'):
                row_data['GESTOR'] = audit_user()
            for t in TablaMaestra.query.filter_by(proyecto_id=pid).all():
                t_cols = [c.strip() for c in t.columna_criterio.split(',')]
                t_vals = [v.strip() for v in t.valor_criterio.split(',')]
                if all(str(row_data.get(c, '')) == v for c, v in zip(t_cols, t_vals)):
                    row_data[t.nueva_columna] = t.nuevo_valor

        # Proyectos manuales (Material, Dataper, SITE, Generadores, etc.): la PK debe quedar
        # también dentro del JSON, no solo como key_value. /api/wo/meta y otros lectores
        # hacen d.get('COD_MATERIAL') — si no está, el desplegable sale sin [código].
        if proy_nombre not in ('FLM', 'FLM - ENTEL', 'FLM - CLARO', 'FLM - PEXT', 'FLM - INTEGRATEL', 'PEXT'):
            try:
                _pk_cfg2 = AppConfig.query.filter_by(proyecto_id=pid, clave='primary_key').first()
                _pk_col2 = str(_pk_cfg2.valor or '').strip() if _pk_cfg2 else ''
                if _pk_col2 and _pk_col2 not in row_data:
                    row_data[_pk_col2] = key_val
            except Exception:
                pass

        new_record = NucleusData(proyecto_id=pid, key_value=key_val, data_json=json.dumps(row_data))
        db.session.add(new_record)
        if permite_pendiente:
            db.session.flush()
            prefijo = 'CL' if proy_nombre == 'FLM - CLARO' else 'IN'
            codigo = 'CI-%s-%s-%07d' % (prefijo, ahora_peru().year, new_record.id)
            row_data['CODIGO INTERNO'] = codigo
            if wo_pendiente:
                key_val = codigo
                new_record.key_value = codigo
                pk_cfg = AppConfig.query.filter_by(proyecto_id=pid, clave='primary_key').first()
                pk_wo = (pk_cfg.valor if pk_cfg and pk_cfg.valor else 'Número de WO')
                row_data[pk_wo] = ''
                row_data['_WO_PENDIENTE'] = True
            new_record.data_json = json.dumps(row_data)
        db.session.commit()

        if proy_nombre in ('FLM', 'FLM - ENTEL', 'FLM - CLARO', 'FLM - PEXT', 'FLM - INTEGRATEL', 'PEXT'):
            db.session.add(HistorialCambios(
                proyecto_id=pid, usuario_id=session.get('user_id'), username=audit_user(),
                key_value=key_val, campo_modificado='CREACIÓN',
                valor_anterior='', valor_nuevo=key_val, fecha=datetime.utcnow()))
            schema_cfg = AppConfig.query.filter_by(proyecto_id=pid, clave='app_schema').first()
            try:
                schema_cols = set(json.loads(schema_cfg.valor) if schema_cfg and schema_cfg.valor else [])
            except Exception:
                schema_cols = set()
            # Solo al esquema: columnas de origen importado. Las manuales ya se
            # listan por manual_columns y las variantes de mayúsculas (CATEGORY vs
            # Category) no deben re-entrar como residuo en cada WO manual.
            _manuales_cols = set()
            try:
                _mc_cfg = AppConfig.query.filter_by(proyecto_id=pid, clave='manual_columns').first()
                if _mc_cfg and _mc_cfg.valor:
                    _manuales_cols = {str(x.get('nombre', '')).strip() for x in json.loads(_mc_cfg.valor) if x.get('nombre')}
            except Exception:
                _manuales_cols = set()
            _schema_bajo = {str(c).casefold() for c in schema_cols}
            nuevas = {k for k in row_data.keys()
                      if k and not str(k).startswith('_') and not str(k).startswith('KPI_')
                      and not str(k).startswith('COTIZACION_') and k != 'MATERIALES'
                      and k not in _manuales_cols and str(k).casefold() not in _schema_bajo}
            if not nuevas.issubset(schema_cols):
                merged = schema_cols.union(nuevas)
                if schema_cfg:
                    schema_cfg.valor = safe_json_dumps(list(merged))
                else:
                    db.session.add(AppConfig(proyecto_id=pid, clave='app_schema', valor=safe_json_dumps(list(merged))))
            db.session.commit()

        return jsonify({'success': True, 'key': key_val})
    except IntegrityError as error:
        db.session.rollback()
        restriccion = getattr(getattr(error.orig, 'diag', None), 'constraint_name', 'desconocida')
        current_app.logger.error('Alta rechazada por integridad: proyecto=%s, restriccion=%s', pid, restriccion)
        return jsonify({'error': 'No se guardó el registro por un conflicto de integridad. Tus datos siguen en el formulario.',
                        'code': 'REGISTRO_INTEGRIDAD'}), 409
    except ValueError as e:
        db.session.rollback()
        return jsonify({'error': str(e)}), 400
    except Exception as e:
        db.session.rollback()
        return jsonify({'error': str(e)}), 500


@bp.route('/api/rows/delete', methods=['POST'])
@login_required
def api_rows_delete():
    if session.get('rol') not in ('zeno', 'suport', 'supervisor'):
        return jsonify({'error': 'No tienes permisos para eliminar registros. Solo Zeno, Suport y Supervisor pueden hacerlo.'}), 403
    
    pid = session.get('current_proyecto_id')
    if not pid: return jsonify({'error': 'No hay proyecto seleccionado'}), 400
    
    proy = Proyecto.query.get(pid)
    proy_nombre = proy.nombre if proy else ''
    
    try:
        data = request.json
        keys = data.get('keys', [])
        if not isinstance(keys, list):
            return jsonify({'error': 'Formato inválido: keys debe ser una lista.'}), 400
        # Normalizar: strings no vacíos, sin duplicados
        keys = [str(k).strip() for k in keys if str(k or '').strip()]
        keys = list(dict.fromkeys(keys))  # dedup preservando orden
        if not keys: return jsonify({'error': 'No se especificaron registros para eliminar'}), 400
        if proy_nombre == 'Rendicion':
            return jsonify({'error': 'En Rendición no se permite eliminar solicitudes definitivamente: '
                                     'el formulario de origen las volvería a importar como pendientes. '
                                     'Usa Anular para conservar su estado y su historial.'}), 409
        if proy_nombre == 'Dataper':
            from models import AsistenciaDiaria
            personas=[r.id for r in NucleusData.query.filter(NucleusData.proyecto_id==pid,NucleusData.key_value.in_(keys))]
            if personas and AsistenciaDiaria.query.filter(AsistenciaDiaria.personal_id.in_(personas)).first():
                return jsonify(error='Este personal tiene asistencia registrada. Cambia su estado a Cesado para conservar el historial.'),409

        
        # Combustible: eliminar un INGRESO (o cualquier movimiento) no puede
        # dejar en negativo el historial del generador.
        if proy_nombre == 'Combustible':
            _a_borrar = NucleusData.query.filter(
                NucleusData.proyecto_id == pid, NucleusData.key_value.in_(keys)).all()
            _por_gen = {}
            for _r in _a_borrar:
                try:
                    _d = json.loads(_r.data_json)
                except Exception:
                    continue
                _g = str(_d.get('QR ASIGNADO', '')).strip()
                if _g:
                    _por_gen.setdefault(_g, set()).add(str(_r.key_value))
            for _g, _keys_g in _por_gen.items():
                _filas = [f for f in _combustible_filas_gen(pid, _g)
                          if str(f.get('key')) not in _keys_g]
                _ok, _info = _combustible_chequear(_filas)
                if not _ok:
                    return jsonify({'error': (
                        'No se puede eliminar: ese movimiento sostiene el saldo del '
                        f"QR {_g}. Al {_info.get('fecha', '')} el saldo quedaría en "
                        f"{_info.get('saldo', 0):g} galones. "
                        'Elimine primero los GASTOS posteriores que dependen de él.')}), 400

        contexto = contexto_recursos()
        if contexto and proy_nombre in ('Dataper', 'Material'):
            for registro in NucleusData.query.filter(NucleusData.proyecto_id == pid, NucleusData.key_value.in_(keys)).all():
                if not validar_fila_catalogo(json.loads(registro.data_json or '{}')):
                    return jsonify({'error': 'No se pueden eliminar registros de otro FLM.'}), 403
        if proy_nombre == 'Cotizaciones':
            from models import RefacturableDetalle, LiquidacionNumero
            filas = NucleusData.query.filter(
                NucleusData.proyecto_id == pid, NucleusData.key_value.in_(keys)).with_for_update().all()
            ids = [fila.id for fila in filas]
            detalles = {d.origen_id: d for d in RefacturableDetalle.query.filter(
                RefacturableDetalle.origen_id.in_(ids)).with_for_update().all()} if ids else {}
            numeros = {n.origen_id: n.id for n in LiquidacionNumero.query.filter(
                LiquidacionNumero.origen_id.in_(ids)).all()} if ids else {}
            # Respaldo de la cotización y su seguimiento en la misma transacción.
            for fila in filas:
                detalle = detalles.get(fila.id)
                respaldo = {'origen_id': fila.id, 'registro_json': fila.data_json,
                            'numero_liquidacion': numeros.get(fila.id),
                            'liquidacion_json': detalle.data_json if detalle else None,
                            'liquidacion_actualizada_por': detalle.actualizado_por if detalle else None,
                            'liquidacion_actualizada_en': detalle.actualizado_en.isoformat() if detalle and detalle.actualizado_en else None}
                db.session.add(HistorialCambios(
                    proyecto_id=pid, usuario_id=session.get('user_id'), username=audit_user(),
                    key_value=fila.key_value, campo_modificado='_REGISTRO_ELIMINADO',
                    valor_anterior=safe_json_dumps(respaldo), valor_nuevo='Eliminado'))
            if ids:
                # La FK exige retirar el detalle antes de eliminar el origen.
                RefacturableDetalle.query.filter(RefacturableDetalle.origen_id.in_(ids)).delete(synchronize_session=False)
            # La numeración de Liquidaciones se conserva: nunca se reutiliza.

        # Acota el número de parámetros sin partir la transacción del borrado.
        eliminados = 0
        for inicio in range(0, len(keys), 500):
            lote = keys[inicio:inicio + 500]
            eliminados += NucleusData.query.filter(
                NucleusData.proyecto_id == pid, NucleusData.key_value.in_(lote)
            ).delete(synchronize_session=False)
        db.session.commit()
        
        return jsonify({'success': True, 'deleted': eliminados})
    except IntegrityError:
        db.session.rollback()
        current_app.logger.exception('No se pudo eliminar el registro por datos vinculados')
        return jsonify({'error': 'No se pudo eliminar porque el registro tiene datos vinculados. No se eliminó ningún registro; recarga la tabla e inténtalo nuevamente.'}), 409
    except Exception as e:
        db.session.rollback()
        return jsonify({'error': str(e)}), 500


@bp.route('/api/rows/bulk_update', methods=['POST'])
@login_required
def api_rows_bulk_update(datos=None):
    pid = session.get('current_proyecto_id')
    if session.get('rol') == 'demo':
        return jsonify({'error': 'Rol DEMO no tiene permisos para actualizar datos.'}), 403
    try:
        data = request.json if datos is None else datos
        key_val = data.get('key')
        updates = data.get('data')
        contexto = contexto_recursos()
        if contexto and session.get('current_proyecto_nombre') in ('Dataper', 'Material') and isinstance(updates, dict) and 'PROYECTO' in updates and familia(updates['PROYECTO']) != contexto['familia']:
            return jsonify({'error': 'El proyecto se asigna desde el FLM de origen.'}), 400
        if not key_val or not isinstance(updates, dict):
            return jsonify({'error': 'Datos incompletos'}), 400
        if session.get('current_proyecto_nombre') == 'Dataper':
            if session.get('rol') == 'contrata':
                return jsonify({'error': 'El rol Contrata no puede editar Dataper.'}), 403
            from services.personal import validar as validar_personal
            try: updates = validar_personal(updates)
            except ValueError as error: return jsonify(error=str(error)),400
        if session.get('current_proyecto_nombre') in ('Material','SITE','Generadores'):
            from services.proyectos_catalogo import validar as validar_proyecto
            try: updates = validar_proyecto(updates)
            except ValueError as error: return jsonify(error=str(error)),400
        record = NucleusData.query.filter_by(proyecto_id=pid, key_value=str(key_val)).first()
        if not record: return jsonify({'error': 'Registro no encontrado'}), 404
        row_dict = json.loads(record.data_json)
        from services.rendicion_validadores import error_edicion
        error = error_edicion(pid, row_dict, updates, session.get('rol'))
        if error:
            return jsonify({'error': error}), 403
        if cambio_bloqueado(row_dict,updates):
            return jsonify({'error':'El sustento aprobado no puede modificarse.'}),403
        error_estado = _error_estado_cotizacion(row_dict, updates)
        if error_estado: return jsonify({'error': error_estado}), 403
        if any(campo in updates for campo in ('INICIO EJECUCION', 'FIN EJECUCION')):
            error_fechas = _error_fechas_ejecucion({**row_dict, **updates})
            if error_fechas: return jsonify({'error': error_fechas}), 400
        contexto = contexto_recursos()
        if contexto and session.get('current_proyecto_nombre') in ('Dataper', 'Material'):
            if not validar_fila_catalogo(row_dict):
                return jsonify({'error': 'El registro pertenece a otro FLM.'}), 403

        old_state = str(row_dict.get('Estado de la tarea (WO State)', '')).strip()

        # Combustible: la edición masiva tampoco puede dejar saldos negativos.
        _proy_bulk = db.session.get(Proyecto, pid) if pid else None
        _proy_bulk_nombre = _proy_bulk.nombre.strip() if _proy_bulk and _proy_bulk.nombre else ''

        # WO enviado a aprobación: el rol Contrata ya no puede modificarlo.
        if (session.get('rol') == 'contrata' and _proy_bulk_nombre in ('FLM', 'FLM - ENTEL', 'PEXT', 'FLM - PEXT')
                and str(row_dict.get('_ENVIADO_APROBACION', '')).strip() == '1'):
            return jsonify({'error': 'Este WO ya fue enviado a aprobaci\u00f3n y no puede editarse. Contacta al personal administrativo.'}), 403

        # PEXT: fila finalizada → solo zeno/suport/supervisor pueden editar
        if (_proy_bulk_nombre in ('PEXT', 'FLM - PEXT', 'FLM', 'FLM - ENTEL')
                and str(row_dict.get('CATEGORY', '')).strip() == 'O&M PEXT'
                and str(row_dict.get('_FINALIZADO', '')).strip() == '1'
                and session.get('rol') not in ('zeno', 'suport', 'supervisor')):
            return jsonify({'error': 'Este WO est\u00e1 finalizado y no puede editarse. Contacta al supervisor o administrador.'}), 403

        # Bitácora es solo para el personal (admin/supervisor/gestor), no para Contrata:
        # el rol Contrata jamás envía ni modifica BITACORA / entradas de bitácora.
        if session.get('rol') == 'contrata':
            updates.pop('BITACORA', None)
            updates.pop('_BITACORA_ENTRY', None)

        # PEXT: cada guardado con texto en Bitácora agrega una entrada {texto, usuario,
        # fecha} a la pestaña Bitácora. La clave se consume siempre (sin persistirse).
        if '_BITACORA_ENTRY' in updates:
            _bit_txt = str(updates.pop('_BITACORA_ENTRY') or '').strip()
            if (_proy_bulk_nombre in ('PEXT', 'FLM - PEXT', 'FLM', 'FLM - ENTEL')
                and str(row_dict.get('CATEGORY', '')).strip() == 'O&M PEXT'
                and _bit_txt):
                _entradas = row_dict.get('_BITACORA_ENTRIES')
                if isinstance(_entradas, str):
                    try:
                        _entradas = json.loads(_entradas)
                    except Exception:
                        _entradas = []
                if not isinstance(_entradas, list):
                    _entradas = []
                _entradas.append({
                    'texto': _bit_txt,
                    'usuario': audit_user() or '',
                    'fecha': datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
                })
                row_dict['_BITACORA_ENTRIES'] = _entradas

        if _proy_bulk_nombre == 'Combustible' and any(
                k in ('MOVIMIENTO', 'GALONES', 'QR ASIGNADO', 'FECHA') for k in updates.keys()):
            _old_gen = str(row_dict.get('QR ASIGNADO', '')).strip()
            _new_gen = str(updates.get('QR ASIGNADO', row_dict.get('QR ASIGNADO', ''))).strip()
            _new_mov = str(updates.get('MOVIMIENTO', row_dict.get('MOVIMIENTO', ''))).strip().upper()
            _new_gal = _parse_galones(updates.get('GALONES', row_dict.get('GALONES')))
            _new_fec = _combustible_fecha_norm(updates.get('FECHA', row_dict.get('FECHA', '')))
            if 'FECHA' in updates:
                updates['FECHA'] = _new_fec
            _nuevo = {'key': str(key_val), 'fecha': _new_fec, 'mov': _new_mov, 'gal': _new_gal}
            for _g in ({_old_gen, _new_gen} - {''}):
                _filas = [f for f in _combustible_filas_gen(pid, _g)
                          if str(f.get('key')) != str(key_val)]
                if _g == _new_gen and _new_gen:
                    _filas.append(dict(_nuevo))
                    _filas.sort(key=lambda f: (_combustible_fecha_ord(f['fecha']), str(f.get('key') or '')))
                _ok, _info = _combustible_chequear(_filas)
                if not _ok:
                    return jsonify({'error': (
                        'No hay saldo disponible para este cambio. '
                        f"QR {_g}: al {_info.get('fecha', '')} el saldo quedaría en "
                        f"{_info.get('saldo', 0):g} galones.")}), 400

        for field, value in updates.items():
            valor_anterior = row_dict.get(field, '')
            if str(valor_anterior) != str(value):
                historial = HistorialCambios(
                    proyecto_id=pid,
                    usuario_id=session.get('user_id'),
                    username=audit_user(),
                    key_value=str(key_val),
                    campo_modificado=field,
                    valor_anterior=str(valor_anterior),
                    valor_nuevo=str(value)
                )
                db.session.add(historial)
            row_dict[field] = value
        if session.get('current_proyecto_nombre') == 'Dataper':
            from services.personal import con_nombre
            con_nombre(row_dict)
        row_dict['_ultimo_usuario_manual'] = audit_user()
        row_dict['_fecha_ultima_act_manual'] = datetime.utcnow().strftime('%Y-%m-%d %H:%M:%S')
        row_dict['EDITADO POR'] = audit_user()
        # FLM/PEXT: GESTOR = quien presiona Guardar; el admin no cuenta.
        if _proy_bulk_nombre in ('FLM', 'FLM - ENTEL', 'PEXT', 'FLM - PEXT') and session.get('rol') not in ('zeno', 'suport'):
            row_dict['GESTOR'] = audit_user()

        new_state = str(row_dict.get('Estado de la tarea (WO State)', '')).strip()
        if new_state and new_state != old_state:
            row_dict['FECHA CAMBIO ESTADO'] = datetime.utcnow().strftime('%Y-%m-%d %H:%M:%S')

        # --- Instant Logic: TablaMaestra ---
        tablas = TablaMaestra.query.filter_by(proyecto_id=pid).all()
        for t in tablas:
            t_cols = [c.strip() for c in t.columna_criterio.split(',')]
            t_vals = [v.strip() for v in t.valor_criterio.split(',')]
            match = True
            for c, v in zip(t_cols, t_vals):
                if str(row_dict.get(c, '')) != v:
                    match = False
                    break
            if match:
                row_dict[t.nueva_columna] = t.nuevo_valor

        # --- Instant Logic: Reglas de Estado Manual ---
        reglas_manuales = ReglaEstadoManual.query.filter_by(proyecto_id=pid).all()
        for r in reglas_manuales:
            r_cols = [c.strip() for c in r.columna_criterio.split(',')]
            r_vals = [v.strip() for v in r.valor_criterio.split(',')]
            match = True
            for c, v in zip(r_cols, r_vals):
                if str(row_dict.get(c, '')) != v:
                    match = False
                    break
            if match:
                row_dict[r.columna_manual] = r.nuevo_valor

        record.data_json = safe_json_dumps(row_dict)
        # FLM <-> FLM - ENTEL: propaga al CM espejo los campos editados del payload
        # (solo los propagables), para que la información/fotos se reflejen en el
        # otro proyecto sin pisar columnas de esquema propio.
        _flm_sync_campos(pid, key_val, updates, {
            '_ultimo_usuario_manual': row_dict.get('_ultimo_usuario_manual'),
            '_fecha_ultima_act_manual': row_dict.get('_fecha_ultima_act_manual'),
            'EDITADO POR': row_dict.get('EDITADO POR'),
            'FECHA CAMBIO ESTADO': row_dict.get('FECHA CAMBIO ESTADO'),
            'GESTOR': row_dict.get('GESTOR'),
        })
        db.session.commit()

        rows_injected, _ = inject_kpis(pid, [row_dict])
        final_row = rows_injected[0]

        # Update schema if new tracking columns
        config_schema = AppConfig.query.filter_by(proyecto_id=pid, clave='app_schema').first()
        if config_schema:
            schema_cols = set(json.loads(config_schema.valor))
            nuevas_cols = {'_ultimo_usuario_manual', '_fecha_ultima_act_manual', 'FECHA CAMBIO ESTADO', 'EDITADO POR'}
            if not nuevas_cols.issubset(schema_cols):
                updated_schema = list(schema_cols.union(nuevas_cols))
                config_schema.valor = safe_json_dumps(updated_schema)
                db.session.commit()

        return jsonify({'success': True, 'newData': final_row})
    except Exception as e:
        db.session.rollback()
        return jsonify({'error': str(e)}), 500


@bp.route('/api/rows/finalizar', methods=['POST'])
@login_required
def api_rows_finalizar():
    """Finaliza (o revierte) un WO de PEXT. Guarda _FINALIZADO='1'/'0' en data_json.
    Revertir solo lo puede hacer zeno/suport/supervisor."""
    pid = session.get('current_proyecto_id')
    if session.get('rol') == 'demo':
        return jsonify({'error': 'Rol DEMO no tiene permisos.'}), 403
    try:
        data = request.json
        key_val = data.get('key')
        finalizado = data.get('finalizado', True)  # True = finalizar, False = revertir
        if not key_val:
            return jsonify({'error': 'Falta la clave del registro.'}), 400

        # Solo proyecto PEXT (o FLM - ENTEL, donde viven hoy las filas PEXT migradas)
        proy = db.session.get(Proyecto, pid)
        if not proy or proy.nombre.strip() not in ('PEXT', 'FLM - PEXT', 'FLM', 'FLM - ENTEL'):
            return jsonify({'error': 'Esta acci\u00f3n solo est\u00e1 disponible en los proyectos PEXT/FLM.'}), 403

        # Revertir: solo roles privilegiados
        if not finalizado and session.get('rol') not in ('zeno', 'suport', 'supervisor'):
            return jsonify({'error': 'Solo el supervisor o administrador puede desbloquear un WO finalizado.'}), 403

        record = NucleusData.query.filter_by(proyecto_id=pid, key_value=str(key_val)).first()
        if not record:
            return jsonify({'error': 'Registro no encontrado.'}), 404

        row_dict = json.loads(record.data_json)
        contexto = contexto_recursos()
        if contexto and session.get('current_proyecto_nombre') in ('Dataper', 'Material'):
            if not validar_fila_catalogo(row_dict):
                return jsonify({'error': 'El registro pertenece a otro FLM.'}), 403

        nuevo_estado = '1' if finalizado else '0'
        estado_anterior = str(row_dict.get('_FINALIZADO', '0')).strip()

        if estado_anterior == nuevo_estado:
            return jsonify({'success': True, 'newData': row_dict, 'message': 'Sin cambios.'})  # idempotente

        # Historial
        historial = HistorialCambios(
            proyecto_id=pid,
            usuario_id=session.get('user_id'),
            username=audit_user(),
            key_value=str(key_val),
            campo_modificado='_FINALIZADO',
            valor_anterior=estado_anterior,
            valor_nuevo=nuevo_estado
        )
        db.session.add(historial)

        row_dict['_FINALIZADO'] = nuevo_estado
        row_dict['_FINALIZADO_POR'] = audit_user() if finalizado else ''
        row_dict['_FINALIZADO_FECHA'] = datetime.utcnow().strftime('%Y-%m-%d %H:%M:%S') if finalizado else ''
        record.data_json = safe_json_dumps(row_dict)
        db.session.commit()

        rows_injected, _ = inject_kpis(pid, [row_dict])
        return jsonify({'success': True, 'newData': rows_injected[0]})
    except Exception as e:
        db.session.rollback()
        return jsonify({'error': str(e)}), 500
