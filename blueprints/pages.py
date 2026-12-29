# -*- coding: utf-8 -*-
import os, io, re, json, time, glob, zipfile, gzip, mimetypes, tempfile
BASE_DIR = os.path.abspath(os.path.dirname(os.path.dirname(__file__)))
from datetime import datetime, timedelta
from collections import Counter
from types import SimpleNamespace
from flask import (Blueprint, request, jsonify, session, redirect, url_for,
                   render_template, current_app, make_response,
                   send_from_directory, send_file, Response, abort)
from werkzeug.security import generate_password_hash, check_password_hash
from werkzeug.utils import secure_filename
from sqlalchemy import func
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
    inject_kpis,
    apply_data_restrictions,
    get_session_info,
    get_menu_proyectos,
    puede_cotizaciones,
    puede_rendicion,
    _combustible_fecha_ord,
    _flm_wo_list,
)
from services.recursos_flm import contexto_recursos, filtrar_catalogo, FLM_NOMBRES


bp = Blueprint('pages', __name__)


# ─────────────────────────────────────────────────────────────────────────────
# Cache del cruce Site Name → FLM (5.000+ filas con json.loads en CADA / de FLM)
# ─────────────────────────────────────────────────────────────────────────────
_MARCADOR_DATOS_TABLA = '__NUCLEUS_DATOS_TABLA_9f4c1a__'
_SITE_MAP_TTL = 120.0
_site_map_cache = {'ts': 0.0, 'data': None}


def invalidar_site_map_cache():
    _site_map_cache['ts'] = 0.0
    _site_map_cache['data'] = None


def _get_site_map():
    from services.alcance_proyectos import contexto
    alcance = contexto()
    clave_alcance = tuple(sorted(alcance['familias'])) if alcance is not None else None
    if _site_map_cache.get('alcance') == clave_alcance and _site_map_cache['data'] is not None and (time.time() - _site_map_cache['ts']) < _SITE_MAP_TTL:
        return _site_map_cache['data']
    site_map = {}
    site_proy = Proyecto.query.filter_by(nombre='Site Name').first()
    if site_proy:
        for sr in NucleusData.query.filter_by(proyecto_id=site_proy.id).all():
            try:
                sd = json.loads(sr.data_json)
            except Exception:
                continue
            if str(sd.get('ESTADO', '')).strip().upper() != 'ACTIVO':
                continue
            nombre_site = str(sd.get('NOMBRE DE SITE', '')).strip()
            if not nombre_site:
                continue
            site_map[nombre_site] = {
                'DIRECCION': sd.get('DIRECCION', ''),
                'LATITUD': sd.get('LATITUD', ''),
                'LONGITUD': sd.get('LONGITUD', ''),
            }
    _site_map_cache['data'] = site_map
    _site_map_cache['alcance'] = clave_alcance
    _site_map_cache['ts'] = time.time()
    return site_map



@bp.route('/')
@login_required
def index():
    user_id, user_rol, pid = get_session_info()
    is_admin = user_rol == 'zeno'
    is_privileged = user_rol == 'zeno'

    from services.utilidades import PROYECTOS_REMOVIDOS
    # Módulos retirados o en backup (p. ej. Combustible): se pasa al primer módulo visible.
    if session.get('current_proyecto_nombre') in PROYECTOS_REMOVIDOS:
        proyectos_activos = get_menu_proyectos(user_id, user_rol)
        if proyectos_activos:
            proyecto_activo = proyectos_activos[0]
            session['current_proyecto_id'] = proyecto_activo.id
            session['current_proyecto_nombre'] = proyecto_activo.nombre
            return redirect(url_for('pages.index'))
        session.clear()
        return redirect(url_for('auth.login'))

    if not pid:
        # Emergency fallback or find first allowed
        if is_privileged:
            p = Proyecto.query.first()
        else:
            acc = AccesoProyecto.query.filter_by(usuario_id=user_id).first()
            p = db.session.get(Proyecto, acc.proyecto_id) if acc else None
            
        if p:
            session['current_proyecto_id'] = p.id
            session['current_proyecto_nombre'] = p.nombre
            pid = p.id
        else:
            session.clear()
            return render_template('login.html', error="No tiene proyectos asignados. Contacte al administrador.")

    if session.get('current_proyecto_nombre') == 'Dataper' and not request.args and not contexto_recursos():
        return redirect(url_for('vistas_nuevas.pagina', slug='dataper'))

    # Cotizaciones old ya no existe: todos van a Cotizaciones (Cot_New).
    _actual_nombre = (session.get('current_proyecto_nombre') or '').strip()
    if _actual_nombre == 'Cotizaciones':
        return redirect('/cot-new/')
    if _actual_nombre in ('Proveedor', 'Compras', 'Documentacion'):
        return redirect('/proveedor/' if _actual_nombre == 'Proveedor' else '/compras/' if _actual_nombre == 'Compras' else '/documentacion/')

    # Verify access to current project
    res_obj = {}
    if not is_privileged:
        acc = AccesoProyecto.query.filter_by(usuario_id=user_id, proyecto_id=pid).first()
        if not acc and contexto_recursos() and any(p.id == pid for p in get_menu_proyectos(user_id, user_rol)):
            acc = SimpleNamespace(restricciones='{}')
        if not acc:
            # Dataper/Material: permitir si el usuario tiene FLM o PEXT asignado.
            # Site Name: permitir solo si el usuario tiene FLM asignado.
            proy_check = db.session.get(Proyecto, pid)
            if proy_check and proy_check.nombre in ('Dataper', 'Material'):
                accs = AccesoProyecto.query.filter_by(usuario_id=user_id).all()
                allowed = False
                for a in accs:
                    ap = db.session.get(Proyecto, a.proyecto_id)
                    if ap and ap.nombre in ('FLM', 'FLM - ENTEL', 'FLM - INTEGRATEL', 'FLM - CLARO', 'FLM - PEXT', 'PEXT'):
                        allowed = True
                        break
                if not allowed:
                    session.clear()
                    return render_template('login.html', error="Acceso denegado a este proyecto. Por favor, solicite acceso al administrador.")
            elif proy_check and proy_check.nombre == 'Site Name':
                accs = AccesoProyecto.query.filter_by(usuario_id=user_id).all()
                allowed = False
                for a in accs:
                    ap = db.session.get(Proyecto, a.proyecto_id)
                    if ap and ap.nombre in ('FLM', 'FLM - ENTEL', 'FLM - INTEGRATEL', 'FLM - CLARO', 'FLM - PEXT'):
                        allowed = True
                        break
                if not allowed:
                    session.clear()
                    return render_template('login.html', error="Acceso denegado a este proyecto. Por favor, solicite acceso al administrador.")
            elif proy_check and proy_check.nombre == 'Generadores':
                accs = AccesoProyecto.query.filter_by(usuario_id=user_id).all()
                allowed = False
                for a in accs:
                    ap = db.session.get(Proyecto, a.proyecto_id)
                    if ap and ap.nombre in ('FLM', 'FLM - ENTEL', 'FLM - INTEGRATEL', 'FLM - CLARO', 'FLM - PEXT'):
                        allowed = True
                        break
                if not allowed:
                    session.clear()
                    return render_template('login.html', error="Acceso denegado a este proyecto. Por favor, solicite acceso al administrador.")
            elif proy_check and proy_check.nombre == 'Combustible':
                accs = AccesoProyecto.query.filter_by(usuario_id=user_id).all()
                allowed = False
                for a in accs:
                    ap = db.session.get(Proyecto, a.proyecto_id)
                    if ap and ap.nombre in ('FLM', 'FLM - ENTEL', 'FLM - INTEGRATEL', 'FLM - CLARO', 'FLM - PEXT'):
                        allowed = True
                        break
                if not allowed:
                    session.clear()
                    return render_template('login.html', error="Acceso denegado a este proyecto. Por favor, solicite acceso al administrador.")
            elif proy_check and proy_check.nombre == 'Cotizaciones':
                accs = AccesoProyecto.query.filter_by(usuario_id=user_id).all()
                allowed = False
                for a in accs:
                    ap = db.session.get(Proyecto, a.proyecto_id)
                    if ap and ap.nombre in ('FLM', 'FLM - ENTEL', 'FLM - INTEGRATEL', 'FLM - CLARO', 'FLM - PEXT', 'PEXT'):
                        allowed = True
                        break
                if not allowed:
                    session.clear()
                    return render_template('login.html', error="Acceso denegado a este proyecto. Por favor, solicite acceso al administrador.")
            else:
                session.clear()
                return render_template('login.html', error="Acceso denegado a este proyecto. Por favor, solicite acceso al administrador.")
        try:
            res_obj = json.loads(acc.restricciones or '{}')
        except:
            res_obj = {}

    # Se leen todas las claves de configuración del proyecto en UNA consulta y
    # se sirven desde memoria: en Render/Neon cada ida y vuelta a la BD se paga.
    app_cfg = {c.clave: c for c in AppConfig.query.filter_by(proyecto_id=pid).all()}
    schema_config = app_cfg.get('app_schema')
    columns_set = set(json.loads(schema_config.valor)) if schema_config else set()

    manual_cfg = app_cfg.get('manual_columns')
    manual_cols_data = json.loads(manual_cfg.valor) if manual_cfg else []
    from services.alcance_proyectos import limitar_opciones
    manual_cols_data = limitar_opciones(manual_cols_data)
    from services.legacy_columns import retired
    manual_cols_data=[c for c in manual_cols_data if not retired(c.get('nombre'))]
    columns_set={c for c in columns_set if not retired(c)}
    for mc in manual_cols_data:
        columns_set.add(mc['nombre'])

    # Generadores: el campo TECNICO ASIGNADO se llena dinámicamente con los técnicos
    # activos de Dataper con PROYECTO=FLM/PEXT/Claro/Integratel (catálogo declarado por el admin).
    # Combustible: QR ASIGNADO lista los QR declarados en Generadores, TIPO se
    # autocompleta desde el mapa generador->TIPO, TECNICO ASIGNADO lista los técnicos.
    proy_actual = db.session.get(Proyecto, pid)
    proy_actual_nombre = proy_actual.nombre.strip() if proy_actual and proy_actual.nombre else ''
    vistas_operativas_flm = False
    flm_operador = proy_actual_nombre.removeprefix('FLM - ').lower() if proy_actual_nombre in FLM_NOMBRES else ''
    flm_grupo_excel = bool(flm_operador and session.get('flm_vista_excel') == flm_operador)
    flm_excel_activo = False
    flm_excel_aviso = ''
    flm_excel_enlace = ''
    flm_filas, flm_columnas, flm_campo = [], [], ''
    vista_operativa = ''
    if proy_actual_nombre in FLM_NOMBRES and not contexto_recursos():
        from blueprints.operaciones import _proyecto_y_restricciones, renderizar_tablero
        clave_operativa = proy_actual_nombre.removeprefix('FLM - ').lower()
        proyecto_operativo, restricciones_operativas = _proyecto_y_restricciones(clave_operativa)
        vistas_operativas_flm = proyecto_operativo is not None
        vista_defecto = 'tickets' if (request.args.get('wo') or proy_actual_nombre == 'FLM - PEXT') else 'sla'
        vista_operativa = (request.args.get('vista') or vista_defecto).strip().lower()
        if vista_operativa not in ('sla', 'tickets', 'cuadrillas', 'actividad', 'dash'):
            vista_operativa = vista_defecto
        if vistas_operativas_flm and vista_operativa == 'dash':
            return _render_dor_proyecto(proyecto_operativo, clave_operativa.upper(), user_rol,
                                        get_menu_proyectos(user_id, user_rol), restricciones_operativas)
        if vistas_operativas_flm and vista_operativa == 'sla':
            from blueprints.sla import renderizar_proyecto
            return renderizar_proyecto(clave_operativa.upper(), proyecto_operativo.id)
        if vistas_operativas_flm and vista_operativa in ('cuadrillas', 'actividad'):
            return renderizar_tablero(proyecto_operativo, restricciones_operativas, clave_operativa,
                                      vista_operativa=vista_operativa)
        if not vistas_operativas_flm:
            vista_operativa = ''
    if flm_grupo_excel:
        # Solo la tabla de Tickets necesita leer el Excel aquí; SLA carga por su API.
        from services import flm_excel as flm_excel_srv
        flm_excel_enlace = flm_excel_srv.enlace_actual(flm_operador)
        flm_excel_activo = True
        if flm_excel_srv.modo_operacion(flm_operador):
            try:
                flm_filas, flm_columnas, flm_campo = flm_excel_srv.filas_operacion(flm_operador)
            except Exception as exc:
                current_app.logger.warning('No se pudo leer el Excel FLM de %s', flm_operador, exc_info=True)
                flm_excel_aviso = 'No se pudo leer el Excel de %s: %s' % (
                    flm_operador.capitalize(), str(exc)[:180])
        else:
            flm_excel_aviso = 'No hay enlace de OneDrive configurado para %s.' % flm_operador.capitalize()
    if proy_actual_nombre == 'Dataper':
        from services.personal import configurar
        manual_cols_data = configurar(manual_cols_data)
        columns_set.update(c['nombre'] for c in manual_cols_data)
    if proy_actual_nombre in ('Material','SITE','Generadores'):
        from services.proyectos_catalogo import configurar as configurar_proyectos
        manual_cols_data = configurar_proyectos(manual_cols_data)
        columns_set.update(c['nombre'] for c in manual_cols_data)
    if proy_actual_nombre == 'Cotizaciones':
        columns_set.update(('ADJUNTO CORREO CLIENTE', 'NOMBRE CORREO CLIENTE',
                            'ADJUNTO COTIZACION PROVEEDOR', 'ADJUNTO FACTURA PROVEEDOR'))
    if proy_actual_nombre in ('Generadores', 'Combustible'):
        dataper_proy = Proyecto.query.filter_by(nombre='Dataper').first()
        tecnicos_set = set()
        if dataper_proy:
            for r in NucleusData.query.filter_by(proyecto_id=dataper_proy.id).all():
                try:
                    d = json.loads(r.data_json)
                except Exception:
                    continue
                est = str(d.get('ESTADO', '')).strip().upper()
                # Excluir solo si ESTADO tiene un valor distinto a ACTIVO
                if est and est != 'ACTIVO':
                    continue
                t = str(d.get('TECNICO', '')).strip()
                if t:
                    tecnicos_set.add(t)
        tecnicos_list = sorted(tecnicos_set)
        for mc in manual_cols_data:
            if mc.get('nombre') == 'TECNICO ASIGNADO':
                mc['opciones'] = tecnicos_list

    gen_tipo_map = {}
    gen_tecnico_map = {}
    gen_zona_map = {}
    wo_list = []
    if proy_actual_nombre == 'Combustible':
        gen_proy = Proyecto.query.filter_by(nombre='Generadores').first()
        series_list = []
        if gen_proy:
            for r in NucleusData.query.filter_by(proyecto_id=gen_proy.id).all():
                try:
                    d = json.loads(r.data_json)
                except Exception:
                    continue
                serie = str(d.get('QR ASIGNADO', '')).strip()
                if not serie:
                    continue
                series_list.append(serie)
                gen_tipo_map[serie] = str(d.get('TIPO', '')).strip()
                gen_tecnico_map[serie] = str(d.get('TECNICO ASIGNADO', '')).strip()
                gen_zona_map[serie] = str(d.get('ZONA', '')).strip()
        series_list = sorted(set(series_list))
        for mc in manual_cols_data:
            if mc.get('nombre') == 'QR ASIGNADO':
                mc['opciones'] = series_list

        # WOs del proyecto FLM para el buscador del campo WO NUMBER
        wo_list = _flm_wo_list()
        for mc in manual_cols_data:
            if mc.get('nombre') == 'WO NUMBER':
                mc['opciones'] = wo_list
    
    # Campo del formulario: debe existir en la tabla aunque el esquema importado sea antiguo.
    if proy_actual_nombre.strip().lower() == 'cotizaciones':
        columns_set.add('TIPO DE GASTO')
        columns_set.add('TIPO GASTO APROBACION')

    # Add KPI columns to the set so frontend can see them
    kpi_configs = KpiConfig.query.filter_by(proyecto_id=pid).all()
    for k in kpi_configs:
        if k.tipo == 'DILACION':
            columns_set.add(f"KPI_{k.nombre}")
    
    # Ocultar columnas internas (prefijo _) y redundantes de la vista
    columns_set = {c for c in columns_set if not c.startswith('_') and c != 'WO Number'}
    # FLM/PEXT: EDITADO POR se reemplaza por GESTOR (quien presiona Guardar, el admin no cuenta).
    if proy_actual_nombre in ('FLM', 'FLM - ENTEL', 'PEXT', 'FLM - PEXT'):
        columns_set.discard('EDITADO POR')
        columns_set.add('GESTOR')
    # Columna obsoleta que no aporta información (FLM/PEXT).
    for _hc in list(columns_set):
        if 'HORA DE CR' in _hc.upper():
            columns_set.discard(_hc)
    
    personal_rendicion = None
    if proy_actual_nombre.strip().lower() == 'rendicion':
        columns_set.update(('N° COTIZACION', 'ENVIADO A TRANSITO POR', 'FECHA ENVIO TRANSITO'))
        from services.rendicion_personal import indice_personal, completar_personal, presentar_beneficiario_dataper
        personal_rendicion = indice_personal()
        columns_set.add('DEPARTAMENTO')
        columns_set.discard('VERIFICACIÓN PERSONAL')
        # Cruce de personal: columnas de auditoría (nombre ingresado vs cruce con Dataper).
        columns_set.add('Técnico beneficiario (Form)')
        columns_set.add('Documento del beneficiario (Form)')
        columns_set.add('Cruce de personal')
        columns_set.update(('Supervisor encargado', 'Supervisor encargado (Form)'))

    # Load and Filter data
    from services.columnas_fuente import presentar as presentar_columnas_fuente
    if proy_actual_nombre == 'Dataper':
        from services.personal import presentar as presentar_personal
    if proy_actual_nombre in ('Material', 'SITE', 'Generadores'):
        from services.proyectos_catalogo import presentar as presentar_proyecto

    # Solo se necesitan key_value + data_json: pedir esas dos columnas evita
    # cargar entidades ORM completas (menos memoria y menos sobrecarga en
    # proyectos con miles de filas).
    if flm_excel_activo:
        # La fuente es el Excel: sus columnas mandan (más las manuales); no se
        # arrastran columnas antiguas del esquema de Neon que ya no vienen en el archivo.
        if flm_columnas:
            manuales = {str(c.get('nombre') or '').strip() for c in manual_cols_data if isinstance(c, dict)}
            columns_set = ({str(c) for c in flm_columnas if c and not str(c).startswith('_')}
                           | {c for c in manuales if c})
        raw_data = []
        for fila_excel in flm_filas:
            d = dict(fila_excel)
            d['_key'] = str(d.get('_key') or d.get(flm_campo) or '').strip()
            wo_val = str(d.get(flm_campo) or d.get('Número de WO') or d.get('Numero de WO')
                         or d.get('NUMERO DE WO') or d.get('WO NUMBER') or d.get('WO Number') or '').strip()
            if wo_val:
                prefix = wo_val.split('-')[0]
                if prefix and prefix[0].isalpha():
                    d['Tipo WO'] = prefix
                    columns_set.add('Tipo WO')
            raw_data.append(d)
        # Columnas manuales: el Excel manda en los datos importados; solo se
        # superponen los valores manuales guardados en Neon (tabla flm_manual).
        nombres_manuales = {str(c.get('nombre') or '').strip() for c in manual_cols_data if isinstance(c, dict)}
        if nombres_manuales and raw_data:
            from services.flm_manual import valores as manuales_flm
            guardados = manuales_flm(pid)
            if guardados:
                guardados_ci = {clave.upper(): datos for clave, datos in guardados.items()}
                for d in raw_data:
                    clave = str(d.get('_key') or '').strip()
                    extra = guardados.get(clave) or guardados_ci.get(clave.upper())
                    if not extra:
                        continue
                    for campo in nombres_manuales:
                        if campo in extra:
                            d[campo] = extra[campo]
    else:
        filas = db.session.query(
            NucleusData.key_value, NucleusData.data_json
        ).filter_by(proyecto_id=pid).all()
        transito_cotizaciones = {}
        if proy_actual_nombre == 'Cotizaciones':
            from services.cotizacion_transito import indice_transito
            transito_cotizaciones = indice_transito()
        raw_data = []
        for key_value, data_json in filas:
            d = json.loads(data_json)
            if proy_actual_nombre == 'Cotizaciones':
                d['_COTIZACION_TRANSITO'] = transito_cotizaciones.get(key_value)
            if personal_rendicion is not None:
                completar_personal(d, personal_rendicion)
                d = presentar_beneficiario_dataper(d, personal_rendicion)
            d = presentar_columnas_fuente(d, proy_actual_nombre, key_value)
            if proy_actual_nombre == 'Dataper':
                d = presentar_personal(d)
            if proy_actual_nombre in ('Material','SITE','Generadores'):
                d = presentar_proyecto(d)
            d['_key'] = key_value
            if proy_actual_nombre in ('FLM', 'FLM - ENTEL', 'PEXT', 'FLM - PEXT') and not d.get('GESTOR'):
                d['GESTOR'] = d.get('EDITADO POR') or d.get('_ultimo_usuario_manual') or ''
            
            wo_val = str(d.get('NUMERO DE WO') or d.get('WO NUMBER') or d.get('WO Number') or d.get('Número de WO') or '').strip()
            if wo_val:
                prefix = wo_val.split('-')[0]
                if prefix and prefix[0].isalpha():
                    d['Tipo WO'] = prefix
                    columns_set.add('Tipo WO')

            raw_data.append(d)


    # Las filas crudas ya están decodificadas: se liberan antes de transformar y
    # serializar para no mantener a la vez los JSON de origen y los dicts.
    if not flm_excel_activo:
        del filas

    # Dataper y Material: solo mostrar registros cuyo campo PROYECTO sea FLM/PEXT/Claro/Integratel
    # según los proyectos asignados al usuario (si tiene varios, muestra todos). Comparación case-insensitive.
    if proy_actual_nombre in ('Dataper', 'Material'):
        raw_data = filtrar_catalogo(raw_data)
        contexto = contexto_recursos()
        if contexto:
            for columna in manual_cols_data:
                if columna.get('nombre') == 'PROYECTO':
                    columna['opciones'] = [contexto['flm_nombre']]

    # Cruce dinámico: Site Name → FLM. Se agregan a cada fila de FLM las columnas
    # DIRECCION, LATITUD, LONGITUD tomadas del proyecto "Site Name" cruzando por
    # la columna "Nombre de Site" ↔ "NOMBRE DE SITE", solo registros ACTIVOS.
    if proy_actual_nombre in ('FLM', 'FLM - ENTEL') and not flm_excel_activo:
        site_proy = Proyecto.query.filter_by(nombre='Site Name').first()
        if site_proy:
            site_map = _get_site_map()
            for d in raw_data:
                clave = str(d.get('Nombre de Site', '')).strip()
                info = site_map.get(clave)
                if info:
                    d['DIRECCION'] = info['DIRECCION']
                    d['LATITUD'] = info['LATITUD']
                    d['LONGITUD'] = info['LONGITUD']
            columns_set |= {'DIRECCION', 'LATITUD', 'LONGITUD'}

    data = apply_data_restrictions(raw_data, res_obj)

    # Combustible: saldo disponible por generador (INGRESOS - GASTOS acumulados)
    # y columna SALDO DISPONIBLE para saber cuántos galones quedan por generador.
    gen_saldo_map = {}
    if proy_actual_nombre == 'Combustible':
        try:
            def _parse_gal(n):
                try:
                    return float(str(n or '').replace(',', '.').strip())
                except (ValueError, TypeError):
                    return 0.0
            ordered = sorted(data, key=lambda d: (_combustible_fecha_ord(d.get('FECHA', '')), str(d.get('_key', '') or '')))
            balance = {}
            for d in ordered:
                gen = str(d.get('QR ASIGNADO', '')).strip()
                mov = str(d.get('MOVIMIENTO', '')).strip().upper()
                g = _parse_gal(d.get('GALONES'))
                prev = balance.get(gen, 0.0)
                bal = prev + g if mov != 'GASTO' else prev - g
                balance[gen] = bal
                d['SALDO ANTES'] = round(prev, 2)
                d['SALDO DISPONIBLE'] = round(bal, 2)
            columns_set.add('SALDO DISPONIBLE')
            gen_saldo_map = balance
        except Exception:
            pass

    data, kpi_meta = inject_kpis(pid, data, kpi_configs)

    config_key = app_cfg.get('primary_key')
    pk = config_key.valor if config_key else 'NO_DEF'
    if flm_excel_activo and flm_campo:
        pk = flm_campo

    # Keys con MÁS DE UN cambio de estado registrado (por importación o manual).
    # Cada transición de estado genera una fila en historial_cambios; el filtro
    # solo muestra los WO con más de una transición registrada (>= 2).
    changed_keys = []
    if not flm_excel_activo:
        WO_STATE_COL_CH = 'Estado de la tarea (WO State)'
        hist_counts = db.session.query(
            HistorialCambios.key_value,
            db.func.count(HistorialCambios.id)
        ).filter(
            HistorialCambios.proyecto_id == pid,
            HistorialCambios.campo_modificado == WO_STATE_COL_CH
        ).group_by(HistorialCambios.key_value).all()
        changed_keys_set = set(k for k, cnt in hist_counts if cnt > 1)
        changed_keys = sorted(changed_keys_set)
    
    cols = sorted(list(columns_set))
    if '_key' in cols: cols.remove('_key')
    cols.insert(0, '_key')
    # N° ORDEN siempre entre el check y N° COTIZACION (primero visible)
    try:
        if 'N° ORDEN' in cols:
            cols.remove('N° ORDEN')
            if '_key' in cols:
                cols.remove('_key')
                cols.insert(0, '_key')
                cols.insert(0, 'N° ORDEN')
            else:
                cols.insert(0, 'N° ORDEN')
    except Exception:
        pass
    # Si es Cotizaciones o Combustible y NO hay layout guardado, crearlo una
    # sola vez con el orden por defecto (N° ORDEN primero). Un layout existente
    # NUNCA se reescribe aquí: el orden y la visibilidad que configuró el admin
    # con "Ordenar columnas" mandan y no deben cambiar en cada carga.
    _proj_nombre_for_layout = proy_actual_nombre.lower()
    if _proj_nombre_for_layout in ('cotizaciones', 'combustible') and 'N° ORDEN' in cols:
        try:
            _layout_cfg2 = AppConfig.query.filter_by(proyecto_id=pid, clave='column_layout').first()
            if not _layout_cfg2 or not _layout_cfg2.valor or _layout_cfg2.valor.strip() in ('', '[]'):
                _new_layout = [{'field': c, 'visible': True} for c in cols]
                if _layout_cfg2:
                    _layout_cfg2.valor = json.dumps(_new_layout, ensure_ascii=False)
                else:
                    db.session.add(AppConfig(proyecto_id=pid, clave='column_layout', valor=json.dumps(_new_layout, ensure_ascii=False)))
                db.session.commit()
        except Exception:
            pass

    # Layout de columnas definido por el admin (orden + visibilidad) para todos los usuarios.
    clave_layout = 'column_layout__flm_compacta' if proy_actual_nombre in FLM_NOMBRES else 'column_layout'
    layout_cfg = AppConfig.query.filter_by(proyecto_id=pid, clave=clave_layout).first()
    column_layout = json.loads(layout_cfg.valor) if layout_cfg and layout_cfg.valor else []
    # En Rendicion cada hoja guarda su propia vista: column_layout__depositos, etc.
    column_layout_vistas = {}
    try:
        _pref = 'column_layout__'
        for _clave, _vcfg in app_cfg.items():
            if _clave and _clave.startswith(_pref):
                _vista = _clave[len(_pref):].strip().lower()
                if _vista and _vcfg.valor:
                    column_layout_vistas[_vista] = json.loads(_vcfg.valor)
    except Exception:
        column_layout_vistas = {}

    # List allowed projects for the menu
    proyectos = get_menu_proyectos(user_id, user_rol)
    # Descarga de Cotizaciones por fecha: disponible a quien tenga el módulo.
    puede_coti = puede_cotizaciones(user_id, user_rol, session.get('current_proyecto_nombre'))
    # Exportar / Sincronizar y botones del flujo: para quien tenga Rendicion.
    puede_rend = puede_rendicion(user_id, user_rol, session.get('current_proyecto_nombre'))
    filtros_flm = []
    if proy_actual_nombre in FLM_NOMBRES:
        from services.recursos_flm import vinculos_tickets
        puede_caja = any(p.nombre == 'Caja Chica' for p in proyectos)
        filtros_flm = [tipo for tipo, permitido in (('cotizacion', puede_coti), ('caja', puede_caja)) if permitido]
        if filtros_flm:
            tickets = {str(f['_key']).strip().upper() for f in data}
            cotizaciones, caja = vinculos_tickets(proy_actual_nombre, tickets, puede_coti, puede_caja)
            for fila in data:
                clave = str(fila['_key']).strip().upper()
                if clave in cotizaciones:
                    fila['_fv_tiene_cotizacion'] = True
                if clave in caja:
                    fila['_fv_tiene_caja'] = True

    # El HTML solo necesita el TEXTO del JSON. Se serializa aquí y se inserta
    # con un marcador único en vez de pasar el string gigante a Jinja: si se
    # pasa como valor, Jinja lo copia varias veces al renderizar (para ~8 MB de
    # datos el pico subía a ~50 MB). Además se liberan los diccionarios antes
    # de renderizar. El HTML resultante es byte a byte el mismo.
    datos_json = json.dumps(data, ensure_ascii=False, separators=(',', ':'))
    # Liberar las estructuras pesadas (dicts decodificados) antes de renderizar:
    # el HTML solo necesita `datos_json`.
    del data, raw_data

    html = render_template('index.html', 
                          data=_MARCADOR_DATOS_TABLA, 
                          columns=json.dumps(cols), 
                          pk=pk, 
                          manual_cols=json.dumps(manual_cols_data),
                          column_layout=json.dumps(column_layout),
                          column_layout_vistas=json.dumps(column_layout_vistas),
                          kpi_meta=json.dumps(kpi_meta),
                          changed_keys=json.dumps(changed_keys),
                          gen_tipo_map=json.dumps(gen_tipo_map),
                          gen_tecnico_map=json.dumps(gen_tecnico_map),
                          gen_zona_map=json.dumps(gen_zona_map),
                          gen_saldo_map=json.dumps(gen_saldo_map),
                          wo_list=json.dumps(wo_list),
                          proyecto_id=pid,
                          proyectos_list=proyectos,
                          puede_cotizaciones=puede_coti,
                          puede_rendicion=puede_rend,
                          filtros_flm=filtros_flm, vistas_operativas_flm=vistas_operativas_flm,
                          vista_operativa='' if vista_operativa == 'tickets' else vista_operativa,
                          flm_solo_lectura=flm_excel_activo, flm_onedrive_link=flm_excel_enlace,
                          flm_excel_aviso=flm_excel_aviso, flm_operador=flm_operador,
                          flm_grupo_excel=flm_grupo_excel)

    return html.replace(_MARCADOR_DATOS_TABLA, datos_json)


# Roles que ven todos los proyectos en los dashboards (sin depender de su menú).
ROLES_DASHBOARD_TODOS = ('zeno', 'suport', 'supervisor', 'admin')


def _rol_dashboard():
    return str(session.get('rol') or '').strip().lower()


def _proyectos_todos_dashboard():
    from services.utilidades import PROYECTOS_REMOVIDOS
    return Proyecto.query.filter(Proyecto.nombre.notin_(PROYECTOS_REMOVIDOS)).order_by(Proyecto.id).all()


def _resolver_proyecto_dor(nombres):
    """Proyecto y restricciones para el dashboard operativo (DOR).
    Gestor: solo sus proyectos asignados (su menú). Supervisor/suport/zeno/admin:
    cualquier proyecto; zeno y suport sin restricciones, supervisor respeta las
    restricciones explícitas que tenga asignadas.
    """
    rol = _rol_dashboard()
    user_id = session.get('user_id')
    if rol == 'contrata':
        return None, None
    proyectos = get_menu_proyectos(user_id, rol)
    if rol in ROLES_DASHBOARD_TODOS:
        proy = None
        for nombre in nombres:
            proy = Proyecto.query.filter_by(nombre=nombre).first()
            if proy:
                break
        if proy is None:
            return None, None
        if rol in ('zeno', 'suport'):
            return proy, {}
        acceso = AccesoProyecto.query.filter_by(usuario_id=user_id, proyecto_id=proy.id).first()
        if acceso and str(acceso.restricciones or '{}').strip() not in ('', '{}'):
            try:
                return proy, json.loads(acceso.restricciones or '{}')
            except (ValueError, TypeError):
                return proy, {}
        return proy, {}
    por_nombre = {p.nombre.strip().upper(): p for p in proyectos}
    proy = next((por_nombre[nombre] for nombre in nombres if nombre in por_nombre), None)
    if proy is None:
        return None, None
    acceso = AccesoProyecto.query.filter_by(usuario_id=user_id, proyecto_id=proy.id).first()
    restricciones = {}
    if acceso:
        try:
            restricciones = json.loads(acceso.restricciones or '{}')
        except (ValueError, TypeError):
            restricciones = {}
    return proy, restricciones


def _render_dor_proyecto(proy, operador, user_rol, proyectos, restricciones=None):
    """Renderiza el dashboard de Operación diaria CM para un proyecto FLM."""
    operador = str(operador or '').upper()
    restricciones = restricciones if isinstance(restricciones, dict) else {}
    def registros():
        from services.flm_excel import filas_si_activo
        filas_excel = filas_si_activo(proy.nombre)
        if filas_excel is not None:
            for datos in filas_excel:
                if apply_data_restrictions([datos], restricciones):
                    yield datos
            return
        for fila in NucleusData.query.with_entities(NucleusData.key_value, NucleusData.data_json).filter_by(proyecto_id=proy.id).order_by(NucleusData.id).yield_per(500):
            try:
                datos = json.loads(fila.data_json)
            except (ValueError, TypeError):
                continue
            if isinstance(datos, dict):
                datos['_key'] = fila.key_value
                if apply_data_restrictions([datos], restricciones):
                    yield datos
    from services.dashboard_dor import indicadores as indicadores_dor, ultima_importacion
    dataper_filas = None
    if operador == 'CLARO':
        def dataper():
            proyecto_dataper = Proyecto.query.filter_by(nombre='Dataper').first()
            if not proyecto_dataper:
                return
            for fila in NucleusData.query.with_entities(NucleusData.key_value, NucleusData.data_json).filter_by(proyecto_id=proyecto_dataper.id).yield_per(500):
                try:
                    d = json.loads(fila.data_json)
                except (ValueError, TypeError):
                    continue
                if isinstance(d, dict):
                    d['_key'] = fila.key_value
                    yield d
        dataper_filas = dataper()
    if user_rol in ROLES_DASHBOARD_TODOS:
        from services.alcance_proyectos import vista_global
        with vista_global():
            dashboard = indicadores_dor(registros(), operador, dataper_filas)
    else:
        dashboard = indicadores_dor(registros(), operador, dataper_filas)
    return render_template('dashboard_dor.html', dashboard=dashboard,
                           ultima_import=ultima_importacion(proy.id),
                           proyectos_list=proyectos, proyecto_nombre=proy.nombre, proyecto_id=proy.id,
                           flm_operador=operador.lower(), vista_operativa='dash')


@bp.route('/dashboard')
@login_required
def dashboard():
    # Módulo Dashboard sustituido por Analytics (igual que en Anton).
    return redirect(url_for('pages.analytics'))

@bp.route('/analytics/integratel', endpoint='analytics_integratel')
@bp.route('/analytics/pext', endpoint='analytics_pext')
@bp.route('/analytics/entel', endpoint='analytics_entel')
@login_required
def analytics_operativo():
    """Dashboard operativo del proyecto indicado por la ruta."""
    user_id, user_rol, pid = get_session_info()
    proyectos = get_menu_proyectos(user_id, user_rol)
    nombres = {
        'pages.analytics_integratel': ('FLM - INTEGRATEL',),
        'pages.analytics_pext': ('FLM - PEXT', 'PEXT'),
    }.get(request.endpoint, ('FLM - ENTEL',))
    proy, restricciones = _resolver_proyecto_dor(nombres)
    if proy is None:
        return redirect(url_for('pages.index'))
    def registros():
        from services.flm_excel import filas_si_activo
        filas_excel = filas_si_activo(proy.nombre)
        if filas_excel is not None:
            for datos in filas_excel:
                if apply_data_restrictions([datos], restricciones):
                    yield datos
            return
        for fila in NucleusData.query.with_entities(NucleusData.key_value, NucleusData.data_json).filter_by(proyecto_id=proy.id).order_by(NucleusData.id).yield_per(500):
            try:
                datos = json.loads(fila.data_json)
            except (ValueError, TypeError):
                continue
            if isinstance(datos, dict):
                datos['_key'] = fila.key_value
                if apply_data_restrictions([datos], restricciones):
                    yield datos
    # Integratel, Entel y PEXT usan el mismo dashboard de operación diaria CM que Claro.
    operador = {'pages.analytics_integratel': 'INTEGRATEL', 'pages.analytics_pext': 'PEXT'}.get(request.endpoint, 'ENTEL')
    from services.dashboard_dor import indicadores as indicadores_dor, ultima_importacion
    if user_rol in ROLES_DASHBOARD_TODOS:
        from services.alcance_proyectos import vista_global
        with vista_global():
            dashboard = indicadores_dor(registros(), operador)
    else:
        dashboard = indicadores_dor(registros(), operador)
    return render_template('dashboard_dor.html', dashboard=dashboard, ultima_import=ultima_importacion(proy.id),
                           proyectos_list=proyectos, proyecto_nombre=proy.nombre, proyecto_id=proy.id,
                           flm_operador=operador.lower(), vista_operativa='dash')


@bp.route('/analytics')
@login_required
def analytics():
    user_id, user_rol, _ = get_session_info()
    if user_rol == 'gestor':
        proyectos = get_menu_proyectos(user_id, user_rol)
        nombres = {p.nombre.strip().upper() for p in proyectos}
        for nombre, endpoint in (('FLM - ENTEL', 'analytics_entel'), ('FLM - CLARO', 'analytics_claro'),
                                 ('FLM - INTEGRATEL', 'analytics_integratel'), ('FLM - PEXT', 'analytics_pext'),
                                 ('PEXT', 'analytics_pext')):
            if nombre in nombres:
                return redirect(url_for('pages.' + endpoint))
        if puede_cotizaciones(user_id, user_rol, session.get('current_proyecto_nombre')):
            return redirect(url_for('pages.analytics_liquidaciones'))
        if any(n in ('Caja Chica', 'Rendicion') for n in nombres):
            return redirect(url_for('pages.analytics_rendicion'))
        return redirect(url_for('pages.index'))
    if user_rol == 'contrata':
        return redirect(url_for('pages.index'))
    if puede_cotizaciones(user_id, user_rol, session.get('current_proyecto_nombre')):
        return redirect(url_for('pages.analytics_liquidaciones'))
    proyectos = {p.nombre.strip().upper() for p in get_menu_proyectos(user_id, user_rol)}
    for nombre, endpoint in (('FLM - ENTEL', 'analytics_entel'), ('FLM - CLARO', 'analytics_claro'),
                             ('FLM - INTEGRATEL', 'analytics_integratel'), ('FLM - PEXT', 'analytics_pext'),
                             ('PEXT', 'analytics_pext')):
        if nombre in proyectos or (user_rol in ROLES_DASHBOARD_TODOS and Proyecto.query.filter_by(nombre=nombre).first()):
            return redirect(url_for('pages.' + endpoint))
    return redirect(url_for('pages.index'))


@bp.route('/analytics/liquidaciones')
@login_required
def analytics_liquidaciones():
    user_id, user_rol, _ = get_session_info()
    if not puede_cotizaciones(user_id, user_rol, session.get('current_proyecto_nombre')):
        abort(403)
    from blueprints.refacturable import _registros
    from services.cotizacion_conceptos import clasificar
    from services.dashboard_liquidaciones import indicadores
    from services.alcance_proyectos import vista_global
    def construir():
        fuentes = {}
        registros = _registros(resumen=True, fuentes_control=fuentes)
        for registro in registros:
            datos = (fuentes.get(registro.get('id')) or ({}, None))[0] or {}
            tipo, subtipo = clasificar(datos)
            registro['tipo'] = tipo or str(datos.get('TIPO DE COTIZACION') or datos.get('TIPO DE CONCEPTO') or '').strip()
            registro['subtipo'] = subtipo or str(datos.get('SUBTIPO DE COTIZACION') or datos.get('SUBTIPO DE CONCEPTO') or '').strip()
        return indicadores(registros, mes=request.args.get('mes'),
                           proyecto=request.args.get('proyecto', ''), etapa=request.args.get('etapa', ''),
                           pagina=request.args.get('pagina', 1, type=int),
                           casuistica=request.args.get('casuistica', ''),
                           subtipo=request.args.get('subtipo', ''),
                           estado=request.args.get('estado', ''),
                           cotizacion=request.args.get('cotizacion', ''))
    if user_rol in ROLES_DASHBOARD_TODOS:
        with vista_global():
            dashboard = construir()
    else:
        dashboard = construir()
    return render_template('dashboard_liquidaciones.html', dashboard=dashboard,
                           proyectos_list=get_menu_proyectos(user_id, user_rol))


@bp.route('/analytics/gerencial')
@login_required
def analytics_gerencial():
    user_id, user_rol, _ = get_session_info()
    if user_rol == 'contrata':
        return redirect(url_for('pages.index'))
    from services.dashboard_gerencial_v2 import resumen as resumen_v2
    if user_rol in ROLES_DASHBOARD_TODOS:
        from services.alcance_proyectos import vista_global
        proyectos = _proyectos_todos_dashboard()
        with vista_global():
            dashboard = resumen_v2(proyectos, request.args.get('periodo', 'mes'))
    else:
        proyectos = get_menu_proyectos(user_id, user_rol)
        familias = None
        if user_rol == 'gestor':
            from services.recursos_flm import familias_permitidas
            familias = familias_permitidas()
        dashboard = resumen_v2(proyectos, request.args.get('periodo', 'mes'), familias=familias)
    return render_template('dashboard_gerencial_v2.html', proyectos_list=proyectos,
                           dashboard=dashboard)


@bp.route('/analytics/claro')
@bp.route('/analytics/claro/diario', endpoint='analytics_claro_diario')
@login_required
def analytics_claro():
    user_id,user_rol,pid=get_session_info()
    proyectos=get_menu_proyectos(user_id,user_rol)
    proy, restricciones = _resolver_proyecto_dor(('FLM - CLARO',))
    if proy is None:
        return redirect(url_for('pages.index'))
    def registros():
        from services.flm_excel import filas_si_activo
        filas_excel = filas_si_activo(proy.nombre)
        if filas_excel is not None:
            for datos in filas_excel:
                if apply_data_restrictions([datos], restricciones):
                    yield datos
            return
        for fila in NucleusData.query.with_entities(NucleusData.key_value,NucleusData.data_json).filter_by(proyecto_id=proy.id).yield_per(500):
            try:d=json.loads(fila.data_json)
            except (ValueError,TypeError):continue
            if isinstance(d,dict):
                d['_key']=fila.key_value
                if apply_data_restrictions([d],restricciones):yield d
    # Claro usa la Operación diaria CM (como el reporte diario del cliente).
    from services.dashboard_dor import indicadores as indicadores_dor, ultima_importacion
    dataper=Proyecto.query.filter_by(nombre='Dataper').first()
    def filas_dataper():
        if not dataper:return
        for fila in NucleusData.query.with_entities(NucleusData.key_value,NucleusData.data_json).filter_by(proyecto_id=dataper.id).yield_per(500):
            try:d=json.loads(fila.data_json)
            except (ValueError,TypeError):continue
            if isinstance(d,dict):d['_key']=fila.key_value;yield d
    if user_rol in ROLES_DASHBOARD_TODOS:
        from services.alcance_proyectos import vista_global
        with vista_global():
            dashboard = indicadores_dor(registros(),'CLARO',filas_dataper())
    else:
        dashboard = indicadores_dor(registros(),'CLARO',filas_dataper())
    return render_template('dashboard_dor.html',dashboard=dashboard,ultima_import=ultima_importacion(proy.id),
                           proyectos_list=proyectos,proyecto_nombre=proy.nombre,proyecto_id=proy.id,
                           flm_operador='claro', vista_operativa='dash')


@bp.route('/analytics/cotizaciones')
@login_required
def analytics_cotizaciones():
    """Dashboard de Cotizaciones: el refacturable (lo que se cobrará al cliente) del mes, por proyecto,
    interacción, pago y ejecución. Vista global: toda la data del módulo para todos los usuarios."""
    user_id, user_rol, pid = get_session_info()
    proyectos = get_menu_proyectos(user_id, user_rol)
    proy = Proyecto.query.filter_by(nombre='Cotizaciones').first()
    if proy is None:
        proy = next((p for p in proyectos if str(p.nombre).strip().lower() == 'cotizaciones'), None)
    if proy is None:
        return redirect(url_for('pages.index'))
    from services.alcance_proyectos import vista_global
    from services import dashboard_refacturable
    if user_rol in ROLES_DASHBOARD_TODOS:
        with vista_global():
            dashboard = dashboard_refacturable.indicadores(dashboard_refacturable.filas_cotizaciones(proy.id))
    else:
        dashboard = dashboard_refacturable.indicadores(dashboard_refacturable.filas_cotizaciones(proy.id))
    return render_template('dashboard_cotizaciones.html', dashboard=dashboard,
                           proyectos_list=proyectos, proyecto_nombre='Cotizaciones', proyecto_id=proy.id)


@bp.route('/analytics/rendicion')
@login_required
def analytics_rendicion():
    """Dashboard de Caja Chica: el refacturable (lo que cobraremos al cliente) contado
    como historia. Supervisor/suport/zeno ven todos los proyectos; el gestor, solo los suyos."""
    user_id, user_rol, pid = get_session_info()
    proyectos = get_menu_proyectos(user_id, user_rol)
    if user_rol == 'contrata':
        return redirect(url_for('pages.index'))
    if user_rol not in ROLES_DASHBOARD_TODOS and not any(p.nombre in ('Caja Chica', 'Rendicion') for p in proyectos):
        return redirect(url_for('pages.analytics'))
    from services import dashboard_caja_chica
    from services.operaciones import ahora_peru
    hoy = ahora_peru().date()
    filas = dashboard_caja_chica.filas_caja_chica(dashboard_caja_chica.desde_de(hoy))
    if user_rol not in ROLES_DASHBOARD_TODOS:
        from services.recursos_flm import familias_permitidas
        familias = familias_permitidas()
        filas = (f for f in filas if str(f.get('c') or '').upper() in familias)
    dashboard = dashboard_caja_chica.indicadores(filas, hoy)
    return render_template('dashboard_rendicion.html', dashboard=dashboard,
                           proyectos_list=proyectos, proyecto_nombre='Caja Chica', proyecto_id=None)


@bp.route('/analytics/cobranza')
@login_required
def analytics_cobranza():
    """Cuadro de control de cobranza: cuánto se cobrará y cuánto está pendiente.

    Reutiliza el catálogo ya consolidado por el módulo Refacturable (una fila
    por cotización aprobada, cruzada con los FLM y el seguimiento manual), así
    no se duplica el cruce WO→cliente ni la lectura de RefacturableDetalle."""
    user_id, user_rol, pid = get_session_info()
    proyectos = get_menu_proyectos(user_id, user_rol)
    if not puede_cotizaciones(user_id, user_rol, session.get('current_proyecto_nombre')):
        return redirect(url_for('pages.analytics'))
    from blueprints.refacturable import _registros
    from services.dashboard_cobranza import indicadores
    from services.alcance_proyectos import vista_global
    if user_rol in ROLES_DASHBOARD_TODOS:
        with vista_global():
            dashboard = indicadores(_registros())
    else:
        dashboard = indicadores(_registros())
    return render_template('dashboard_cobranza.html', dashboard=dashboard,
                           proyectos_list=proyectos, proyecto_nombre='Cobranza',
                           proyecto_id=None, data_total=dashboard['total'], data_limite=dashboard['total'])


@bp.route('/configuraciones')
@login_required
def configuraciones():
    user_rol = str(session.get('rol') or 'supervisor').strip().lower()
    if user_rol in ('gestor', 'contrata'):
        return redirect(url_for('pages.index'))
    user_id = session.get('user_id')
    if user_rol == 'zeno':
        proyectos = Proyecto.query.all()
    else:
        accesos = AccesoProyecto.query.filter_by(usuario_id=user_id).all()
        pids = [a.proyecto_id for a in accesos]
        proyectos = Proyecto.query.filter(Proyecto.id.in_(pids)).all()
    return render_template('configuraciones.html', proyectos_list=proyectos)


@bp.route('/admin')
@login_required
def admin_panel():
    if session.get('rol') not in ('zeno', 'suport'):
        return redirect(url_for('pages.index'))
    return redirect(url_for('pages.proyectos_page'))


@bp.route('/proyectos')
@login_required
def proyectos_page():
    if session.get('rol') not in ('zeno', 'suport'):
        return redirect(url_for('pages.index'))
    proy = Proyecto.query.order_by(Proyecto.id).all()
    return render_template('proyectos.html', proyectos=proy, proyectos_list=proy)


@bp.route('/usuarios')
@login_required
def usuarios_page():
    if session.get('rol') not in ('zeno', 'suport'):
        return redirect(url_for('pages.index'))
    proy = Proyecto.query.order_by(Proyecto.id).all()
    from services.usuarios import usuarios_activos
    user = usuarios_activos().all()
    accesos = {}
    for a in AccesoProyecto.query.all():
        accesos.setdefault(a.usuario_id, []).append(a.proyecto_id)
    return render_template('usuarios.html', proyectos=proy, usuarios=user, proyectos_list=proy, accesos=accesos)


@bp.route('/healthz')
def healthz():
    return 'OK', 200, {'X-Nucleus-Cotizacion-Sequence': 'v2'}


@bp.route('/mapa-site')
@bp.route('/mapa')
@login_required
def mapa_site():
    """Mapa de sites del maestro SITE (lat/lng) con buscador para resaltar."""
    user_id = session.get('user_id')
    user_rol = session.get('rol')
    # Permiso: admin/demo o cualquier usuario con FLM (como SITE en el menú)
    proy_site = Proyecto.query.filter_by(nombre='SITE').first()
    if not proy_site:
        from flask import abort
        abort(404)
    if user_rol != 'zeno':
        # Debe tener FLM para ver el mapa de sites
        has_flm = any(p.nombre in FLM_NOMBRES or p.id == proy_site.id for p in get_menu_proyectos(user_id, user_rol))
        if not has_flm:
            from flask import redirect, url_for
            return redirect(url_for('pages.index'))
    # Contar sites con coordenadas válidas (para el hint)
    count_valid = 0
    for r in NucleusData.query.filter_by(proyecto_id=proy_site.id).all():
        try:
            d = json.loads(r.data_json)
        except Exception:
            continue
        lat_raw = d.get('Latitud (°)', '') or d.get('Latitud', '') or d.get('LATITUD', '')
        lng_raw = d.get('Longitud (°)', '') or d.get('Longitud', '') or d.get('LONGITUD', '')
        try:
            lat = float(str(lat_raw).replace(',', '.').strip())
            lng = float(str(lng_raw).replace(',', '.').strip())
        except Exception:
            continue
        if -90 <= lat <= 90 and -180 <= lng <= 180 and not (lat == 0 and lng == 0):
            count_valid += 1
    proyectos = get_menu_proyectos(user_id, user_rol)
    return render_template('mapa_site.html', sites_count=count_valid, proyectos_list=proyectos)


# ─────────────────────────────────────────────────────────────────────────────
# Avisos legales (públicos: se enlazan desde el login y desde el banner de cookies)
# ─────────────────────────────────────────────────────────────────────────────
@bp.route('/privacidad')
def privacidad_page():
    return render_template('legal.html', seccion='privacidad')


@bp.route('/terminos')
def terminos_page():
    return render_template('legal.html', seccion='terminos')


@bp.route('/cookies')
def cookies_page():
    return render_template('legal.html', seccion='cookies')
