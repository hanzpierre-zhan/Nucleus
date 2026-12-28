# -*- coding: utf-8 -*-
import os, io, re, json, time, glob, zipfile, gzip, mimetypes, tempfile, unicodedata
import urllib.request, urllib.parse, urllib.error, http.cookiejar
BASE_DIR = os.path.abspath(os.path.dirname(os.path.dirname(__file__)))
from datetime import datetime, timedelta
from collections import Counter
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
    get_session_info,
    audit_user,
    get_menu_proyectos,
    _flm_hermano_id,
    _flm_sync_campos,
)
from services.recursos_flm import familia


bp = Blueprint('wo', __name__)



@bp.route('/api/combustible/por_wo', methods=['GET'])
@login_required
def api_combustible_por_wo():
    """Movimientos de Combustible (INGRESO/GASTO) asociados al WO (campo WO NUMBER)."""
    wo = request.args.get('wo', '').strip()
    if not wo:
        return jsonify({'movimientos': []})
    usuario = db.session.get(Usuario, session.get('user_id'))
    if not usuario:
        return jsonify({'error':'Sesión inválida.'}),401
    if usuario.rol not in ('zeno', 'suport'):
        permitidos = {p.id for p in get_menu_proyectos(session.get('user_id'), session.get('rol'))}
        modulo_combustible = Proyecto.query.filter_by(nombre='Combustible').first()
        if not modulo_combustible or modulo_combustible.id not in permitidos:
            return jsonify({'error':'No tienes acceso al módulo Combustible.'}),403
        fuentes = [p.id for p in Proyecto.query.filter(Proyecto.nombre.in_(
            ('FLM','PEXT','FLM - ENTEL','FLM - INTEGRATEL','FLM - CLARO','FLM - PEXT'))).all()]
        origenes = NucleusData.query.filter(NucleusData.proyecto_id.in_(fuentes), NucleusData.key_value == wo).all()
        # Una clave repetida entre universos no permite atribuir un gasto sin proyecto.
        if len(origenes) != 1 or origenes[0].proyecto_id not in permitidos:
            return jsonify({'error':'No tienes acceso a la WO solicitada.'}),403
    try:
        comb_proy = Proyecto.query.filter_by(nombre='Combustible').first()
        if not comb_proy:
            return jsonify({'movimientos': []})
        rows = []
        for r in NucleusData.query.filter_by(proyecto_id=comb_proy.id).all():
            try:
                d = json.loads(r.data_json)
            except Exception:
                continue
            if str(d.get('WO NUMBER', '')).strip() != wo:
                continue
            d['_key'] = r.key_value
            rows.append(d)
        rows.sort(key=lambda d: (str(d.get('FECHA', '') or ''), str(d.get('_key', '') or '')))
        return jsonify({'movimientos': rows})
    except Exception:
        return jsonify({'movimientos': []})


@bp.route('/api/wo/meta', methods=['GET'])
@login_required
def api_wo_meta():
    pid = session.get('current_proyecto_id')
    proy_obj = db.session.get(Proyecto, pid) if pid else None
    proy_nombre = proy_obj.nombre.strip() if proy_obj and proy_obj.nombre else ''
    try:
        # Opciones de SERVICIO (configurables por proyecto)
        scfg = AppConfig.query.filter_by(proyecto_id=pid, clave='servicio_opciones').first()
        if scfg:
            try:
                servicios = json.loads(scfg.valor)
                if not isinstance(servicios, list):
                    servicios = []
            except Exception:
                servicios = []
        else:
            servicios = ['PREVENTIVO', 'CORRECTIVO', 'PREDICTIVO', 'ABASTECIMIENTO DE COMBUSTIBLE',
                         'ADICIONALES', 'CORTE PROGRAMADO', 'TRABAJO PROGRAMADO']

        # Técnicos: se unen DOS fuentes para que el desplegable nunca quede vacío:
        #  (1) tabla `tecnicos` declarada en el panel de administración — proyecto
        #      actual y su hermano FLM / FLM - ENTEL (comparten el mismo equipo);
        #  (2) Dataper (histórico): técnicos ACTIVOS cuyo PROYECTO coincida con la
        #      familia del proyecto actual (FLM y FLM - ENTEL cuentan como la misma).
        # Se deduplica por nombre; si una fuente trae la contrata y la otra no, se conserva.
        _tec_map = {}

        def _add_tec(nombre, contrata):
            nom = str(nombre or '').strip()
            if not nom:
                return
            k = nom.lower()
            reg = _tec_map.get(k)
            if reg is None:
                _tec_map[k] = {'nombre': nom, 'contrata': str(contrata or '').strip()}
            elif not reg['contrata'] and str(contrata or '').strip():
                reg['contrata'] = str(contrata or '').strip()

        # (1) Declarados en el admin (proyecto actual + hermano FLM)
        _tec_pids = [pid] if pid else []
        _hermano = _flm_hermano_id(pid) if pid else None
        if _hermano:
            _tec_pids.append(_hermano)
        if _tec_pids:
            for t in Tecnico.query.filter(Tecnico.proyecto_id.in_(_tec_pids)).all():
                _add_tec(t.nombre, t.contrata)
        elif not pid:
            for t in Tecnico.query.all():
                _add_tec(t.nombre, t.contrata)

        # (2) Dataper: cargar técnicos activos (o sin ESTADO definido).
        # Se incluyen registros cuyo ESTADO sea 'ACTIVO' o esté vacío/null.
        # Registros con ESTADO='CESADO' u otro valor se excluyen.
        import logging as _log
        dataper = Proyecto.query.filter_by(nombre='Dataper').first()
        if dataper:
            dataper_rows = NucleusData.query.filter_by(proyecto_id=dataper.id).all()
            _log.warning(f'[WO-META] Dataper id={dataper.id} filas={len(dataper_rows)}')
            _incluidos = 0
            for r in dataper_rows:
                try:
                    d = json.loads(r.data_json)
                except Exception:
                    continue
                est = str(d.get('ESTADO') or '').strip().upper()
                # Excluir solo si el campo existe Y tiene un valor distinto a ACTIVO
                if est and est != 'ACTIVO':
                    continue
                if familia(proy_nombre) and familia(d.get('PROYECTO')) != familia(proy_nombre):
                    continue
                _add_tec(d.get('TECNICO'), d.get('CONTRATA'))
                _incluidos += 1
            _log.warning(f'[WO-META] técnicos incluidos desde Dataper={_incluidos}, total_map={len(_tec_map)}')

        tecnicos = sorted(_tec_map.values(), key=lambda x: x['nombre'])

        # Materiales desde MATERIAL, filtrados por el PROYECTO actual
        materiales = []
        material_proy = Proyecto.query.filter_by(nombre='Material').first()
        if material_proy:
            seen = set()
            for r in NucleusData.query.filter_by(proyecto_id=material_proy.id).all():
                try:
                    d = json.loads(r.data_json)
                except Exception:
                    continue
                pr = str(d.get('PROYECTO') or '').strip()
                # FLM/PEXT/FLM - ENTEL se tratan como el mismo mundo: si el
                # proyecto actual es FLM - ENTEL, acepta material etiquetado
                # 'FLM' o 'PEXT' (filas migradas) y viceversa.
                if familia(proy_nombre) and familia(pr) != familia(proy_nombre):
                    continue
                desc = str(d.get('DESCRIPCION_MATERIAL') or '').strip()
                if not desc or desc in seen:
                    continue
                seen.add(desc)
                materiales.append({
                    'codigo': str(d.get('COD_MATERIAL') or r.key_value or '').strip(),
                    'descripcion': desc,
                    'tipo': str(d.get('TIPO') or '').strip(),
                    'um': str(d.get('UM') or '').strip()
                })
        materiales.sort(key=lambda x: x['descripcion'])

        return jsonify({'success': True, 'servicios': servicios, 'tecnicos': tecnicos,
                        'materiales': materiales, 'proyecto': proy_nombre})
    except Exception as e:
        db.session.rollback()
        return jsonify({'error': str(e)}), 500


_OPCIONES_TTL = 120.0
_opciones_cache = {'ts': 0.0, 'data': None}


def invalidar_opciones_cache():
    """Se llama tras escribir filas para que las listas de opciones se recalculen."""
    _opciones_cache['ts'] = 0.0
    _opciones_cache['data'] = None


DEPARTAMENTOS_PERU = (
    'Amazonas', 'Áncash', 'Apurímac', 'Arequipa', 'Ayacucho', 'Cajamarca',
    'Callao', 'Cusco', 'Huancavelica', 'Huánuco', 'Ica', 'Junín',
    'La Libertad', 'Lambayeque', 'Lima', 'Loreto', 'Madre de Dios',
    'Moquegua', 'Pasco', 'Piura', 'Puno', 'San Martín', 'Tacna',
    'Tumbes', 'Ucayali',
)


def _sin_tildes(s):
    return ''.join(ch for ch in unicodedata.normalize('NFD', str(s))
                   if unicodedata.category(ch) != 'Mn')


@bp.route('/api/detalle/opciones', methods=['GET'])
@login_required
def api_detalle_opciones():
    try:
        from services.alcance_proyectos import contexto
        alcance = contexto()
        clave_alcance = tuple(sorted(alcance['familias'])) if alcance is not None else None
        # Cache en memoria: este endpoint recorre SITE + Site Name + FLM + PEXT
        # (decenas de miles de filas con json.loads) y se pide en CADA carga de FLM.
        if _opciones_cache.get('alcance') == clave_alcance and _opciones_cache['data'] is not None and (time.time() - _opciones_cache['ts']) < _OPCIONES_TTL:
            return jsonify(_opciones_cache['data'])
        # Agrega valores válidos para los 5 campos del Detalle (solo admin los edita):
        # NOMBRE DE SITE, DEPARTAMENTO, PRIORIDAD DEL SITE, PROVINCIA, DISTRITO.
        # Se recolectan desde SITE (maestro) + Site Name + WOs (FLM/PEXT) para cubrir casos históricos.
        nombres_set = set()
        dept_set = set()
        prov_set = set()
        dist_set = set()
        prio_set = set()
        dept_prov_map = {}
        prov_dist_map = {}
        site_geo_map = {}
        def add_norm(s): return str(s or '').strip()
        # SITE maestro (id 9) y Site Name (id 5) + FLM/PEXT como respaldo
        for nombre_proy in ('SITE', 'Site Name', 'FLM', 'FLM - ENTEL', 'PEXT',
                            'FLM - INTEGRATEL', 'FLM - CLARO', 'FLM - PEXT', 'FLM - CLARO y INTEGRATEL'):
            proy = Proyecto.query.filter_by(nombre=nombre_proy).first()
            if not proy:
                continue
            filas_flm = None
            if nombre_proy in ('FLM - ENTEL', 'FLM - INTEGRATEL', 'FLM - CLARO', 'FLM - PEXT'):
                from services.flm_excel import ARCHIVOS, filas_operacion, modo_operacion
                operador = nombre_proy[6:].strip().lower()
                if operador in ARCHIVOS and modo_operacion(operador):
                    try:
                        filas_flm = filas_operacion(operador)[0]
                    except Exception:
                        filas_flm = None
            if filas_flm is not None:
                fuentes = filas_flm
            else:
                fuentes = []
                for r in NucleusData.query.filter_by(proyecto_id=proy.id).all():
                    try:
                        fuentes.append(json.loads(r.data_json))
                    except Exception:
                        pass
            for d in fuentes:
                if not isinstance(d, dict):
                    continue
                # Normalizar claves para búsqueda insensible
                low_map = {str(k).strip().lower(): v for k, v in d.items()}
                # Nombre de Site
                for k in ('nombre de site', 'nombre', 'codigo site'):
                    v = add_norm(low_map.get(k))
                    if v and k in ('nombre de site', 'nombre'):
                        nombres_set.add(v)
                        # Para SITE, guardar geo del site
                        if nombre_proy == 'SITE':
                            dept = add_norm(low_map.get('departamento'))
                            prov = add_norm(low_map.get('provincia'))
                            dist = add_norm(low_map.get('distrito'))
                            prio = add_norm(low_map.get('prioridad'))
                            if dept: dept_set.add(dept)
                            if prov: prov_set.add(prov)
                            if dist: dist_set.add(dist)
                            if prio: prio_set.add(prio)
                            if dept and prov:
                                dept_prov_map.setdefault(dept, set()).add(prov)
                            if prov and dist:
                                prov_dist_map.setdefault(prov, set()).add(dist)
                            site_geo_map[v] = {'departamento': dept, 'provincia': prov, 'distrito': dist, 'prioridad': prio}
                        # Site Name no tiene geo detallado, pero igual agrega nombre
                    elif v and k == 'codigo site' and nombre_proy in ('FLM', 'FLM - ENTEL', 'PEXT', 'FLM - PEXT'):
                        # No usar código como nombre, solo como fallback si falta nombre
                        pass
                if nombre_proy in ('FLM', 'FLM - ENTEL', 'PEXT',
                                   'FLM - INTEGRATEL', 'FLM - CLARO', 'FLM - PEXT', 'FLM - CLARO y INTEGRATEL'):
                    for k in ('departamento', 'provincia', 'distrito', 'prioridad del site'):
                        v = add_norm(low_map.get(k))
                        if not v:
                            continue
                        if k == 'departamento': dept_set.add(v)
                        elif k == 'provincia': prov_set.add(v)
                        elif k == 'distrito': dist_set.add(v)
                        elif k == 'prioridad del site': prio_set.add(v)
                    # También mapa geo desde WOs para jerarquía adicional
                    dept = add_norm(low_map.get('departamento'))
                    prov = add_norm(low_map.get('provincia'))
                    dist = add_norm(low_map.get('distrito'))
                    if dept and prov:
                        dept_prov_map.setdefault(dept, set()).add(prov)
                    if prov and dist:
                        prov_dist_map.setdefault(prov, set()).add(dist)
        # Completar siempre con la lista oficial de los 25 departamentos del Perú
        # para que el desplegable/autocomplete no dependa de lo que haya en la BD.
        dept_set.update(DEPARTAMENTOS_PERU)
        # Canonizar: si el valor de la BD es el mismo depto en otra forma
        # (MAYÚSCULAS / sin acentos), se reemplaza por la forma oficial.
        _oficiales = {_sin_tildes(d).lower(): d for d in DEPARTAMENTOS_PERU}
        dept_set = {_oficiales.get(_sin_tildes(d).lower(), d) for d in dept_set}
        # Prioridad siempre restringida a P0,P0+,P1-P4
        if not prio_set:
            prio_set = {'P0', 'P0+', 'P1', 'P2', 'P3', 'P4'}
        # Convertir sets a listas ordenadas (sin duplicados por acentos/mayúsculas)
        def s2l(s):
            elegidos = {}
            for x in sorted(s, key=lambda t: t.lower()):
                k = _sin_tildes(x).lower().strip()
                if k not in elegidos:
                    elegidos[k] = x
            return list(elegidos.values())
        payload = {'success': True,
                   'nombres': s2l(nombres_set),
                   'departamentos': s2l(dept_set),
                   'provincias': s2l(prov_set),
                   'distritos': s2l(dist_set),
                   'prioridades': s2l(prio_set),
                   'dept_prov_map': {k: s2l(v) for k, v in dept_prov_map.items()},
                   'prov_dist_map': {k: s2l(v) for k, v in prov_dist_map.items()},
                   'site_geo_map': site_geo_map}
        _opciones_cache['data'] = payload
        _opciones_cache['alcance'] = clave_alcance
        _opciones_cache['ts'] = time.time()
        return jsonify(payload)
    except Exception as e:
        return jsonify({'error': str(e)}), 500


@bp.route('/api/wo/servicios', methods=['POST'])
@login_required
def api_wo_servicios():
    pid = session.get('current_proyecto_id')
    if session.get('rol') not in ['zeno', 'suport', 'supervisor']:
        return jsonify({'error': 'No tienes permisos para editar servicios.'}), 403
    try:
        data = request.json or {}
        opciones = data.get('opciones', [])
        if not isinstance(opciones, list):
            return jsonify({'error': 'Formato inválido'}), 400
        opciones = [str(o).strip() for o in opciones if str(o).strip()]
        scfg = AppConfig.query.filter_by(proyecto_id=pid, clave='servicio_opciones').first()
        if scfg:
            scfg.valor = json.dumps(opciones, ensure_ascii=False)
        else:
            db.session.add(AppConfig(proyecto_id=pid, clave='servicio_opciones', valor=json.dumps(opciones, ensure_ascii=False)))
        db.session.commit()
        return jsonify({'success': True, 'servicios': opciones})
    except Exception as e:
        db.session.rollback()
        return jsonify({'error': str(e)}), 500


@bp.route('/api/wo/historial', methods=['GET'])
@login_required
def api_wo_historial():
    # Estado e Historial del WO: solo visible para el personal administrativo/supervisor.
    if str(session.get('rol') or '').strip().lower() not in ('zeno', 'suport', 'supervisor'):
        return jsonify({'error': 'Solo el personal administrativo puede ver el historial.'}), 403
    pid = session.get('current_proyecto_id')
    key_val = (request.args.get('key') or '').strip()
    if not key_val:
        return jsonify({'error': 'Falta el identificador del WO'}), 400
    try:
        rows = (HistorialCambios.query
                .filter_by(proyecto_id=pid, key_value=key_val)
                .order_by(HistorialCambios.fecha.desc(), HistorialCambios.id.desc())
                .all())
        items = [{
            'campo': h.campo_modificado,
            'valor_anterior': h.valor_anterior or '',
            'valor_nuevo': h.valor_nuevo or '',
            'username': h.username,
            # La fecha se guarda en UTC y se convierte a hora de Perú (UTC-5).
            'fecha': (h.fecha - timedelta(hours=5)).isoformat() if h.fecha else None
        } for h in rows]
        return jsonify({'success': True, 'historial': items})
    except Exception as e:
        db.session.rollback()
        return jsonify({'error': str(e)}), 500


@bp.route('/api/wo/enviar_aprobacion', methods=['POST'])
@login_required
def api_wo_enviar_aprobacion():
    """Enviar/un-deshacer la aprobación de un WO PEXT/FLM.

    - Gestor envía ('enviar'): marca `_ENVIADO_APROBACION` y bloquea su edición.
    - Admin desbloquea ('desbloquear'): vuelve a permitir la edición tras revisión."""
    rol = str(session.get('rol') or '').strip().lower()
    if rol not in ('contrata', 'gestor', 'supervisor', 'zeno', 'suport'):
        return jsonify({'error': 'No tienes permisos para esta acción.'}), 403
    data = request.json or {}
    pid = session.get('current_proyecto_id')
    key = str(data.get('key') or '').strip()
    accion = str(data.get('accion') or 'enviar').strip().lower()
    if not pid or not key:
        return jsonify({'error': 'Faltan datos.'}), 400
    proy = db.session.get(Proyecto, pid)
    proy_nombre = proy.nombre.strip() if proy and proy.nombre else ''
    if proy_nombre not in ('PEXT', 'FLM - PEXT', 'FLM', 'FLM - ENTEL'):
        return jsonify({'error': 'Acción solo válida para WOs PEXT/FLM.'}), 400
    if rol in ('contrata', 'gestor'):
        acc = AccesoProyecto.query.filter_by(usuario_id=session.get('user_id'), proyecto_id=pid).first()
        if not acc:
            return jsonify({'error': 'No tienes acceso a este proyecto.'}), 403
    record = NucleusData.query.filter_by(proyecto_id=pid, key_value=key).first()
    if not record:
        return jsonify({'error': 'WO no encontrado.'}), 404
    try:
        d = json.loads(record.data_json or '{}')
    except Exception:
        d = {}
    if accion == 'enviar':
        if str(d.get('_ENVIADO_APROBACION', '')).strip() == '1':
            return jsonify({'error': 'Este WO ya fue enviado a aprobación.'}), 400
        d['_ENVIADO_APROBACION'] = '1'
        d['_APROBACION_FECHA'] = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
        d['_APROBACION_USUARIO'] = audit_user() or ''
    elif accion == 'desbloquear':
        if rol not in ('zeno', 'suport'):
            return jsonify({'error': 'Solo el administrador puede desbloquear la aprobación.'}), 403
        if str(d.get('_ENVIADO_APROBACION', '')).strip() != '1':
            return jsonify({'error': 'Este WO no está enviado a aprobación.'}), 400
        d['_ENVIADO_APROBACION'] = '0'
        d.pop('_APROBACION_FECHA', None)
        d.pop('_APROBACION_USUARIO', None)
    else:
        return jsonify({'error': 'Acción no válida.'}), 400
    record.data_json = json.dumps(d, ensure_ascii=False)
    # FLM <-> FLM - ENTEL: la aprobación se refleja en el CM espejo del otro proyecto.
    _flm_sync_campos(pid, key, {
        '_ENVIADO_APROBACION': d.get('_ENVIADO_APROBACION', '0'),
        '_APROBACION_FECHA': d.get('_APROBACION_FECHA', ''),
        '_APROBACION_USUARIO': d.get('_APROBACION_USUARIO', ''),
    }, None)
    db.session.commit()
    rows_injected, _ = inject_kpis(pid, [d])
    return jsonify({'success': True, 'newData': rows_injected[0]})


@bp.route('/api/sites')
@login_required
def api_sites():
    """API que devuelve todos los sites con coordenadas válidas para el mapa."""
    proy_site = Proyecto.query.filter_by(nombre='SITE').first()
    if not proy_site:
        return jsonify([])
    sites = []
    # Solo se piden las dos columnas necesarias y se itera por lotes: el maestro
    # SITE tiene miles de filas y así no se materializan entidades ORM completas.
    filas = db.session.query(
        NucleusData.key_value, NucleusData.data_json
    ).filter_by(proyecto_id=proy_site.id).yield_per(1000)
    for key_value, data_json in filas:
        try:
            d = json.loads(data_json)
        except Exception:
            continue
        lat_raw = d.get('Latitud (°)', '') or d.get('Latitud', '') or d.get('LATITUD', '')
        lng_raw = d.get('Longitud (°)', '') or d.get('Longitud', '') or d.get('LONGITUD', '')
        try:
            lat = float(str(lat_raw).replace(',', '.').strip())
            lng = float(str(lng_raw).replace(',', '.').strip())
        except Exception:
            continue
        if not (-90 <= lat <= 90 and -180 <= lng <= 180):
            continue
        if lat == 0 and lng == 0:
            continue
        site_entry = {
            'codigo': d.get('Código del sitio | Site ID') or d.get('Código', '') or d.get('Código Site', '') or d.get('Codigo', '') or key_value,
            'nombre': d.get('Nombre del sitio | Site name') or d.get('Nombre', '') or d.get('Nombre Site', ''),
            'lat': lat,
            'lng': lng,
            'estado': d.get('Estado', '') or d.get('ESTADO', ''),
            'prioridad': d.get('Prioridad', '') or d.get('PRIORIDAD', ''),
            'contrata': d.get('Contrata', '') or d.get('CONTRATA', ''),
            'departamento': d.get('Departamento', ''),
            'provincia': d.get('Provincia | Provincia') or d.get('Provincia', ''),
            'distrito': d.get('Distrito | District') or d.get('Distrito', ''),
            'direccion': d.get('Ubicación del sitio | Site address') or d.get('Dirección', '') or d.get('Direccion', ''),
            'region': d.get('Region | Region') or d.get('Región', '') or d.get('Region', ''),
            'supervisor': d.get('SUPERVISOR', '') or d.get('Supervisor', ''),
        }
        sites.append(site_entry)
    return jsonify(sites)


@bp.route('/api/sites/nombres')
@login_required
def api_sites_nombres():
    """Nombres de los sites registrados en el maestro SITE.

    Fuente única del autocompletado de "site" / "nombre de site" en todos los
    módulos (decisión de negocio: solo el maestro SITE, sin mezclar cotizaciones
    ni rendiciones). A diferencia de /api/sites no filtra por coordenadas.
    """
    from services.sites_maestro import nombres_maestro
    return jsonify(nombres_maestro())


@bp.route('/api/site/detalle')
@login_required
def api_site_detalle():
    """Devuelve TODOS los campos de un site (para el panel de detalle del mapa).
    Se carga bajo demanda para no enviar el maestro completo en la lista."""
    codigo = (request.args.get('codigo') or '').strip()
    proy_site = Proyecto.query.filter_by(nombre='SITE').first()
    if not proy_site:
        return jsonify({}), 404
    rec = NucleusData.query.filter_by(proyecto_id=proy_site.id, key_value=codigo).first()
    if not rec:
        return jsonify({'error': 'Site no encontrado.'}), 404
    try:
        d = json.loads(rec.data_json)
    except Exception:
        d = {}
    return jsonify({k: str(v) for k, v in d.items() if not k.startswith('_')})


@bp.route('/api/wos_flm')
@login_required
def api_wos_flm():
    """Devuelve la lista de números de WO (CMs) del proyecto FLM para autocompletado."""
    proy_flm = Proyecto.query.filter_by(nombre='FLM - ENTEL').first()
    if not proy_flm:
        proy_flm = Proyecto.query.filter_by(nombre='FLM').first()
    wos = [r.key_value for r in db.session.query(NucleusData.key_value).filter_by(proyecto_id=proy_flm.id).all()] if proy_flm else []
    if not wos:
        from services.flm_excel import ARCHIVOS, filas_operacion, modo_operacion
        for operador in ARCHIVOS:
            if not modo_operacion(operador):
                continue
            try:
                wos.extend(str(f.get('_key') or '') for f in filas_operacion(operador)[0] if f.get('_key'))
            except Exception:
                continue
    return jsonify(wos)


@bp.route('/api/wo/resolver')
@login_required
def api_wo_resolver():
    """Resuelve a qué proyecto (FLM/PEXT) pertenece un WO por su Número de WO."""
    wo = (request.args.get('wo') or request.args.get('key') or '').strip()
    if not wo:
        return jsonify({'found': False, 'error': 'Falta WO'}), 400
    nombres = ['FLM - ENTEL', 'FLM - INTEGRATEL', 'FLM - CLARO', 'FLM - PEXT', 'FLM', 'PEXT']
    for nombre in nombres:
        proy = Proyecto.query.filter_by(nombre=nombre).first()
        if not proy:
            continue
        rec = NucleusData.query.filter_by(proyecto_id=proy.id, key_value=wo).first()
        if rec:
            return jsonify({'found': True, 'proyecto_id': proy.id, 'proyecto_nombre': proy.nombre, 'key': wo})
    # Si el ticket ya no está en Neon, se busca en el Excel compartido del FLM.
    from services.flm_excel import ARCHIVOS, filas_operacion, modo_operacion
    for nombre in nombres:
        if not nombre.startswith('FLM - '):
            continue
        operador = nombre[6:].strip().lower()
        if operador not in ARCHIVOS or not modo_operacion(operador):
            continue
        proy = Proyecto.query.filter_by(nombre=nombre).first()
        if not proy:
            continue
        try:
            filas = filas_operacion(operador)[0]
        except Exception:
            continue
        if any(str(f.get('_key') or '').strip().lower() == wo.lower() for f in filas):
            return jsonify({'found': True, 'proyecto_id': proy.id, 'proyecto_nombre': proy.nombre,
                            'key': wo, 'excel': True})
    return jsonify({'found': False}), 404

@bp.route('/api/wo/relacionados')
@login_required
def api_wo_relacionados():
    """Datos relacionados de un ticket en los m?dulos Material, Caja Chica y Operaciones."""
    wo = (request.args.get('wo') or request.args.get('key') or '').strip()
    modulo = (request.args.get('modulo') or '').strip().lower()
    pid = request.args.get('proyecto_id', type=int) or session.get('current_proyecto_id')
    if not wo:
        return jsonify({'error': 'Falta el n?mero de WO.'}), 400
    proyectos = get_menu_proyectos(session.get('user_id'), session.get('rol'))
    if pid and not any(p.id == pid for p in proyectos):
        return jsonify({'error': 'No tienes acceso a este ticket.'}), 403
    wo_up = wo.upper()

    if modulo == 'materiales':
        from models import MaterialMovimiento
        from services import material as mat
        filas = (MaterialMovimiento.query
                 .filter(func.upper(func.trim(MaterialMovimiento.ticket)) == wo_up)
                 .order_by(MaterialMovimiento.fecha.desc(), MaterialMovimiento.id.desc()).all())
        lista = []
        for f in filas:
            d = mat.a_dict(f)
            d['fecha'] = f.fecha.strftime('%d/%m/%Y') if f.fecha else ''
            d['foto_url'] = url_for('material.foto', rid=f.id) if getattr(f, 'foto', '') else ''
            lista.append(d)
        return jsonify({'lista': lista})

    if modulo == 'caja_chica':
        from sqlalchemy import or_
        from sqlalchemy.orm import selectinload
        from models import CajaChicaSolicitud
        from services import caja_chica as cc
        patron = '%' + wo.lower() + '%'
        filas = (CajaChicaSolicitud.query
                 .filter(CajaChicaSolicitud.estado != 'ELIMINADO')
                 .filter(or_(func.lower(func.coalesce(CajaChicaSolicitud.historial, '')).like(patron),
                             func.lower(func.coalesce(CajaChicaSolicitud.motivo, '')).like(patron)))
                 .options(selectinload(CajaChicaSolicitud.items))
                 .order_by(CajaChicaSolicitud.id.desc()).all())
        def url_foto(sid, nombre):
            return url_for('caja_chica.foto', sid=sid, nombre=nombre) if nombre else ''
        lista = []
        for sol in filas:
            try:
                d = cc.a_dict(sol, gestion=True)
            except Exception:
                continue
            form = d.get('formulario') or {}
            wos = [x.strip().upper() for x in re.split(r'[,;|\n]+', str(form.get('wo') or '')) if x.strip()]
            textos = [str(d.get('motivo') or '')] + [str((i or {}).get('descripcion') or '') for i in (d.get('items') or [])]
            if wo_up not in wos and not any(wo_up in t.upper() for t in textos):
                continue
            items, nombres_fotos = [], []
            for it in (d.get('items') or []):
                item = dict(it)
                fotos = [{'nombre': n, 'url': url_foto(sol.id, n)} for n in (item.get('fotos') or []) if isinstance(n, str) and n]
                evidencias = [{'nombre': n, 'url': url_foto(sol.id, n)} for n in (item.get('evidencias') or []) if isinstance(n, str) and n]
                if isinstance(item.get('evidencia'), str) and item['evidencia'] and not any(e['nombre'] == item['evidencia'] for e in evidencias):
                    evidencias.append({'nombre': item['evidencia'], 'url': url_foto(sol.id, item['evidencia'])})
                item['fotos_url'] = fotos
                item['evidencias_url'] = evidencias
                nombres_fotos.extend(x['nombre'] for x in fotos + evidencias)
                items.append(item)
            fotos_extra = [{'nombre': n, 'url': url_foto(sol.id, n)} for n in cc.fotos_de(sol) if n and n not in nombres_fotos]
            lista.append({
                'id': sol.id, 'codigo': d.get('codigo') or '', 'estado': d.get('estado') or '',
                'estado_texto': cc.ESTADO_SOLICITUD.get(d.get('estado') or '', d.get('estado') or ''),
                'proyecto': d.get('proyecto') or '', 'tecnico': d.get('tecnico') or '', 'documento': d.get('documento') or '',
                'motivo': d.get('motivo') or '', 'banco': d.get('banco') or '', 'cuenta': d.get('cuenta') or '',
                'total': d.get('total') or '', 'creado': d.get('creado') or '', 'site': form.get('site') or '',
                'wo': form.get('wo') or '', 'deposito_fecha': d.get('deposito_fecha') or '',
                'deposito_monto': d.get('deposito_monto') or '',
                'validado_por': d.get('validado_por_nombre') or d.get('validado_por') or '',
                'items': items, 'fotos_extra': fotos_extra,
            })
        return jsonify({'lista': lista})

    if modulo == 'operaciones':
        from services import operaciones_modulo as om
        proy = Proyecto.query.filter_by(nombre='Cotizaciones').first()
        if not proy:
            return jsonify({'lista': []})
        patron = '%' + wo.lower() + '%'
        candidatas = (NucleusData.query.filter_by(proyecto_id=proy.id)
                      .filter(func.lower(func.coalesce(NucleusData.data_json, '')).like(patron))
                      .order_by(NucleusData.id.desc()).all())
        lista = []
        for fila in candidatas:
            try:
                datos = json.loads(fila.data_json or '{}')
            except Exception:
                continue
            if not isinstance(datos, dict) or not om.aprobada_cliente(datos):
                continue
            wos = [x.strip().upper() for x in re.split(r'[,;|\n]+', str(datos.get('NUMERO WO') or '')) if x.strip()]
            ejec = datos.get('_EJECUCION_WO') if isinstance(datos.get('_EJECUCION_WO'), dict) else {}
            if wo_up not in wos and wo_up.casefold() not in {str(k).casefold() for k in ejec}:
                continue
            f = om.fila_operacion(fila.id, fila.key_value, datos)
            fotos = []
            rep = f.get('reporte') if isinstance(f.get('reporte'), dict) else {}
            for u in (rep.get('fotos') or []):
                if isinstance(u, str) and u.strip():
                    fotos.append(u.strip())
            for u in om.fotos_ficha_sustento(datos):
                if isinstance(u, str) and u.strip():
                    fotos.append(u.strip())
            for u in (f.get('fotos_pago') or []):
                if isinstance(u, str) and u.strip():
                    fotos.append(u.strip())
            for k in ('foto_pago', 'comprobante_foto', 'extorno_foto'):
                u = f.get(k) or ''
                if isinstance(u, str) and u.strip():
                    fotos.append(u.strip())
            f['fotos'] = list(dict.fromkeys(fotos))
            lista.append(f)
        return jsonify({'lista': lista})

    return jsonify({'error': 'M?dulo no v?lido.'}), 400
