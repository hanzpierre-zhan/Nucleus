# -*- coding: utf-8 -*-
import os, io, re, json, time, glob, zipfile, gzip, mimetypes, tempfile
BASE_DIR = os.path.abspath(os.path.dirname(os.path.dirname(__file__)))
from datetime import datetime, timedelta
from collections import Counter
from urllib.parse import urlsplit, unquote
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
    puede_cotizaciones,
    _flm_hermano_id,
    EVIDENCIA_TIPOS,
    EVIDENCIA_MAX_POR_TIPO,
    EVIDENCIA_TIPO_RESGUARDO,
    EVIDENCIA_MAX_RESGUARDO,
    EVIDENCIA_EXT_ALLOWED,
    PEX_REPORTE_XLSX,
    evidencia_folder,
    evidencia_limpiar_slot,
    evidencia_comprimir,
    evidencia_usa_b2,
    b2_cliente,
    evidencia_eliminar_b2,
    onedrive_subir,
    onedrive_eliminar,
    _evidencia_aprobacion_bloquea,
    _evidencia_migrar_legacy,
    _evidencia_leer,
    _box_px,
    _n_a_en_box,
    _encajar_foto_cover,
    _pext_config,
    _pext_max,
)
from services.sustento import acceso_desde_cotizacion, actualizar_slot, preparar_wo_desde_cotizacion, registro_evidencia
from services.apoyo import guardar_archivo_atomico, comprobar_error_b2


bp = Blueprint('evidencia', __name__)
_ZIP_FOTO_EXTENSIONES = ('.jpg', '.jpeg', '.png', '.webp', '.gif', '.heic')


def _fotos_zip_referenciadas(registro, pid):
    """Usar las fotos declaradas, incluso después de asignar el WO a un CI."""
    try:
        datos = json.loads(registro.data_json or '{}')
    except (ValueError, TypeError):
        return []
    if not isinstance(datos, dict):
        return []
    referencias = []
    for tipo in EVIDENCIA_TIPOS:
        fotos = datos.get('_EVIDENCIA_' + tipo.upper()) or []
        if isinstance(fotos, str):
            try:
                fotos = json.loads(fotos)
            except (ValueError, TypeError):
                fotos = []
        if not isinstance(fotos, list):
            continue
        for url in fotos:
            if not isinstance(url, str):
                continue
            try:
                path = unquote(urlsplit(url).path)
            except ValueError:
                continue
            match = re.fullmatch(r'/api/evidencia/foto/(\d+)/([^/]+)/([^/]+)', path)
            if not match or int(match[1]) != pid:
                continue
            origen, nombre = match[2], match[3]
            if '..' in origen or '\\' in origen or '..' in nombre or '\\' in nombre:
                continue
            if os.path.splitext(nombre)[1].lower() not in _ZIP_FOTO_EXTENSIONES:
                continue
            item = (tipo, origen, nombre)
            if item not in referencias:
                referencias.append(item)
    return referencias


def _guardar_pex_slot(pid, key, indice, url):
    """Guarda la foto del reporte PEXT directamente en la ficha del WO."""
    if pid is None or not key:
        return
    fila = NucleusData.query.filter_by(proyecto_id=pid, key_value=key).first()
    if fila is None:
        fila = NucleusData(proyecto_id=pid, key_value=key, data_json='{}')
        db.session.add(fila)
    try:
        d = json.loads(fila.data_json or '{}')
    except (TypeError, ValueError):
        d = {}
    if not isinstance(d, dict):
        d = {}
    try:
        fotos = json.loads(d.get('_EVIDENCIA_FOTOS') or '[]')
    except (TypeError, ValueError):
        fotos = []
    if not isinstance(fotos, list):
        fotos = []
    while len(fotos) <= indice:
        fotos.append('')
    fotos[indice] = url or ''
    d['_EVIDENCIA_FOTOS'] = json.dumps(fotos, ensure_ascii=False)
    fila.data_json = json.dumps(d, ensure_ascii=False)


@bp.route('/api/evidencia/pex', methods=['GET'])
@login_required
def api_evidencia_pex_estado():
    """Estado del reporte fotográfico PEXT de un WO (para el detalle del ticket)."""
    key = str(request.args.get('key') or '').strip()
    pid = request.args.get('proyecto_id', type=int) or session.get('current_proyecto_id')
    if not key or not pid:
        return jsonify({'error': 'Falta el ticket o el proyecto.'}), 400
    try:
        slots = _pext_config()
    except Exception as exc:
        current_app.logger.warning('No se pudo leer la configuracion del reporte PEXT: %s', exc)
        slots = []
    fila = NucleusData.query.filter_by(proyecto_id=pid, key_value=key).first()
    try:
        d = json.loads(fila.data_json or '{}') if fila else {}
    except (TypeError, ValueError):
        d = {}
    if not isinstance(d, dict):
        d = {}
    if fila and _evidencia_migrar_legacy(d):
        fila.data_json = json.dumps(d, ensure_ascii=False)
        db.session.commit()

    def _lista(campo):
        try:
            valor = json.loads(d.get(campo) or '[]') if isinstance(d.get(campo), str) else (d.get(campo) or [])
            return valor if isinstance(valor, list) else []
        except (TypeError, ValueError):
            return []

    n = len(slots)
    fotos = [str(x or '') for x in _lista('_EVIDENCIA_FOTOS')][:n]
    obs = [str(x or '') for x in _lista('_EVIDENCIA_OBS')][:n]
    aplica_raw = _lista('_EVIDENCIA_APLICA')[:n]
    while len(fotos) < n:
        fotos.append('')
    while len(obs) < n:
        obs.append('')
    while len(aplica_raw) < n:
        aplica_raw.append(True)
    aplica = [bool(x) for x in aplica_raw]
    try:
        bloqueado = bool(_evidencia_aprobacion_bloquea(pid, key))
    except Exception:
        bloqueado = False
    return jsonify({'slots': slots, 'fotos': fotos, 'obs': obs, 'aplica': aplica,
                    'max': n, 'bloqueado': bloqueado})


@bp.route('/api/evidencia/pex_reporte', methods=['POST'])
@login_required
def api_evidencia_pex_reporte():
    """Guarda observaciones y marcas de 'no aplica' del reporte PEXT."""
    data = request.get_json(silent=True) or {}
    key = str(data.get('key') or '').strip()
    pid = session.get('current_proyecto_id')
    if not key or not pid:
        return jsonify({'error': 'Falta el ticket o el proyecto.'}), 400
    try:
        n = len(_pext_config())
    except Exception:
        n = 0
    def _textos(valor):
        if not isinstance(valor, list):
            return []
        return [str(x or '')[:2000] for x in valor[:n]]
    obs = _textos(data.get('obs'))
    aplica = [bool(x) for x in (data.get('aplica') if isinstance(data.get('aplica'), list) else [])[:n]]
    while len(obs) < n:
        obs.append('')
    while len(aplica) < n:
        aplica.append(True)
    fila = NucleusData.query.filter_by(proyecto_id=pid, key_value=key).first()
    if fila is None:
        fila = NucleusData(proyecto_id=pid, key_value=key, data_json='{}')
        db.session.add(fila)
    try:
        d = json.loads(fila.data_json or '{}')
    except (TypeError, ValueError):
        d = {}
    if not isinstance(d, dict):
        d = {}
    d['_EVIDENCIA_OBS'] = json.dumps(obs, ensure_ascii=False)
    d['_EVIDENCIA_APLICA'] = json.dumps(aplica)
    fila.data_json = json.dumps(d, ensure_ascii=False)
    db.session.commit()
    return jsonify({'success': True})


@bp.route('/api/evidencia/subir', methods=['POST'])
@login_required
def api_evidencia_subir():
    if session.get('rol') == 'demo':
        return jsonify({'error': 'Rol DEMO no tiene permisos para subir evidencia.'}), 403
    pid_form = request.form.get('proyecto_id') or request.args.get('proyecto_id')
    try:
        pid = int(pid_form) if pid_form is not None and str(pid_form).strip() else session.get('current_proyecto_id')
    except (TypeError, ValueError):
        pid = session.get('current_proyecto_id')
    cur = session.get('current_proyecto_id')
    rol = session.get('rol')
    cot_key = (request.form.get('cotizacion_key') or request.args.get('cotizacion_key') or '').strip()
    if request.is_json:
        cot_key = str((request.get_json(silent=True) or {}).get('cotizacion_key') or cot_key)
    wo_clave = str(request.form.get('key') or ((request.get_json(silent=True) or {}).get('key') if request.is_json else '') or '').strip()
    permiso_cot = acceso_desde_cotizacion(pid, wo_clave, cot_key)
    permitido = (pid == cur) or permiso_cot
    if not permitido and rol in ('zeno', 'suport'):
        permitido = True
    if not permitido:
        try:
            her = _flm_hermano_id(cur)
            if her == pid:
                permitido = True
        except Exception:
            pass
    if not permitido:
        try:
            from models import AccesoProyecto
            if AccesoProyecto.query.filter_by(usuario_id=session.get('user_id'), proyecto_id=pid).first():
                permitido = True
        except Exception:
            pass
    if not permitido and rol not in ('zeno', 'suport'):
        return jsonify({'error': 'Acceso denegado'}), 403

    key = (request.form.get('key') or '').strip()
    tipo = (request.form.get('tipo') or '').strip().lower()
    try:
        if _evidencia_aprobacion_bloquea(pid, key):
            return jsonify({'error': 'Este WO ya fue enviado a aprobación. Solo el personal administrativo puede cambiar su evidencia.'}), 403
    except Exception:
        pass
    try:
        indice = int(request.form.get('indice'))
    except (TypeError, ValueError):
        return jsonify({'error': 'Índice inválido'}), 400
    file = request.files.get('foto')
    if not key or tipo not in EVIDENCIA_TIPOS + ('comb', 'pex', EVIDENCIA_TIPO_RESGUARDO):
        return jsonify({'error': 'Datos incompletos'}), 400
    if tipo == 'pex':
        max_i = _pext_max()
    elif tipo == EVIDENCIA_TIPO_RESGUARDO:
        max_i = EVIDENCIA_MAX_RESGUARDO
    else:
        max_i = EVIDENCIA_MAX_POR_TIPO
    if indice < 0 or indice >= max_i:
        return jsonify({'error': 'Índice fuera de rango'}), 400
    if file is None or not file.filename:
        return jsonify({'error': 'No se recibió ningún archivo'}), 400
    ext = os.path.splitext(file.filename)[1].lower()
    if ext not in EVIDENCIA_EXT_ALLOWED:
        return jsonify({'error': f'Formato no permitido: {ext}. Usa {", ".join(sorted(EVIDENCIA_EXT_ALLOWED))}'}), 400

    preparar_wo_desde_cotizacion(pid,key,cot_key)
    # Guardar a un archivo temporal, comprimir y luego mover/subir.
    fd, ruta_tmp = tempfile.mkstemp(suffix=ext)
    os.close(fd)
    try:
        file.save(ruta_tmp)
        nombre = f'{tipo}_{indice}{ext}'
        if evidencia_comprimir(ruta_tmp):
            if not nombre.lower().endswith('.jpg'):
                nueva = ruta_tmp + '.jpg'
                os.rename(ruta_tmp, nueva)
                ruta_tmp = nueva
                nombre = f'{tipo}_{indice}.jpg'

        if evidencia_usa_b2():
            destino = f'{secure_filename(str(key))}/{nombre}'
            b2_cliente().upload_file(ruta_tmp, current_app.config['B2_BUCKET'], destino)
            for prefijo in dict.fromkeys((key, secure_filename(str(key)))):
                evidencia_eliminar_b2(prefijo, tipo, indice, conservar=destino)
        else:
            folder = evidencia_folder(pid, key)
            os.makedirs(folder, exist_ok=True)
            guardar_archivo_atomico(ruta_tmp, os.path.join(folder, nombre))
            for anterior in glob.glob(os.path.join(folder, f'{tipo}_{indice}.*')):
                if os.path.basename(anterior) != nombre:
                    try:
                        os.remove(anterior)
                    except OSError:
                        current_app.logger.warning('No se pudo limpiar una versión antigua de evidencia')
            # FLM <-> FLM - ENTEL: replica la foto física en la carpeta del proyecto
            # hermano para que la evidencia sea visible/eliminable desde ambos.
            her = _flm_hermano_id(pid)
            if her is not None:
                her_folder = evidencia_folder(her, key)
                os.makedirs(her_folder, exist_ok=True)
                try:
                    guardar_archivo_atomico(os.path.join(folder, nombre), os.path.join(her_folder, nombre))
                except Exception:
                    pass

        # 2do backup: OneDrive personal. Si falla, no interrumpe la subida principal.
        try:
            ruta_backup = ruta_tmp if os.path.isfile(ruta_tmp) else os.path.join(evidencia_folder(pid, key), nombre)
            onedrive_subir(f'{key}/{nombre}', ruta_backup)
        except Exception as e:
            current_app.logger.warning('OD backup fallo: %s', e)

        url = f'/api/evidencia/foto/{pid}/{secure_filename(str(key))}/{nombre}?v={int(time.time())}'
        actualizar_slot(pid,key,tipo,indice,url)
        if tipo == 'pex':
            _guardar_pex_slot(pid, key, indice, url)
        db.session.commit()
        return jsonify({'success': True, 'url': url})
    finally:
        if os.path.exists(ruta_tmp):
            try:
                os.remove(ruta_tmp)
            except Exception:
                pass


@bp.route('/api/evidencia/eliminar', methods=['POST'])
@login_required
def api_evidencia_eliminar():
    if session.get('rol') == 'demo':
        return jsonify({'error': 'Rol DEMO no tiene permisos.'}), 403
    pid_form = (request.get_json(silent=True) or {}).get('proyecto_id') or request.form.get('proyecto_id') or request.args.get('proyecto_id')
    try:
        pid = int(pid_form) if pid_form is not None and str(pid_form).strip() else session.get('current_proyecto_id')
    except (TypeError, ValueError):
        pid = session.get('current_proyecto_id')
    cur = session.get('current_proyecto_id')
    rol = session.get('rol')
    cot_key = (request.form.get('cotizacion_key') or request.args.get('cotizacion_key') or '').strip()
    if request.is_json:
        cot_key = str((request.get_json(silent=True) or {}).get('cotizacion_key') or cot_key)
    wo_clave = str(request.form.get('key') or ((request.get_json(silent=True) or {}).get('key') if request.is_json else '') or '').strip()
    permiso_cot = acceso_desde_cotizacion(pid, wo_clave, cot_key)
    permitido = (pid == cur) or permiso_cot
    if not permitido and rol in ('zeno', 'suport'):
        permitido = True
    if not permitido:
        try:
            if _flm_hermano_id(cur) == pid:
                permitido = True
        except Exception:
            pass
    if not permitido:
        try:
            from models import AccesoProyecto
            if AccesoProyecto.query.filter_by(usuario_id=session.get('user_id'), proyecto_id=pid).first():
                permitido = True
        except Exception:
            pass
    if not permitido and rol not in ('zeno', 'suport'):
        return jsonify({'error': 'Acceso denegado'}), 403

    data = request.json or {}
    key = (data.get('key') or '').strip()
    tipo = (data.get('tipo') or '').strip().lower()
    try:
        if _evidencia_aprobacion_bloquea(pid, key):
            return jsonify({'error': 'Este WO ya fue enviado a aprobación. Solo el personal administrativo puede cambiar su evidencia.'}), 403
    except Exception:
        pass
    try:
        indice = int(data.get('indice'))
    except (TypeError, ValueError):
        return jsonify({'error': 'Índice inválido'}), 400
    if not key or tipo not in EVIDENCIA_TIPOS + ('comb', 'pex', EVIDENCIA_TIPO_RESGUARDO):
        return jsonify({'error': 'Datos incompletos'}), 400
    if tipo == 'pex':
        max_i = _pext_max()
    elif tipo == EVIDENCIA_TIPO_RESGUARDO:
        max_i = EVIDENCIA_MAX_RESGUARDO
    else:
        max_i = EVIDENCIA_MAX_POR_TIPO
    if indice < 0 or indice >= max_i:
        return jsonify({'error': 'Índice inválido'}), 400
    # Solo admin puede borrar foto de Combustible
    if tipo == 'comb' and session.get('rol') not in ('zeno', 'suport', 'supervisor'):
        return jsonify({'error': 'Solo el administrador puede eliminar la foto.'}), 403
    preparar_wo_desde_cotizacion(pid,key,cot_key)
    if evidencia_usa_b2():
        evidencia_eliminar_b2(key, tipo, indice)
    else:
        evidencia_limpiar_slot(pid, key, tipo, indice)
        # FLM <-> FLM - ENTEL: limpiar también en la carpeta del proyecto hermano.
        her = _flm_hermano_id(pid)
        if her is not None:
            evidencia_limpiar_slot(her, key, tipo, indice)
    try:
        onedrive_eliminar(key, tipo, indice)
    except Exception as e:
        current_app.logger.warning('OD delete fallo: %s', e)
    actualizar_slot(pid,key,tipo,indice,'')
    if tipo == 'pex':
        _guardar_pex_slot(pid, key, indice, '')
    db.session.commit()
    return jsonify({'success': True})


@bp.route('/api/evidencia/foto/<int:pid>/<path:key>/<path:nombre>')
@login_required
def api_evidencia_foto(pid, key, nombre):
    from services.alcance_proyectos import comprobar_archivo
    comprobar_archivo(pid, key)
    cur = session.get('current_proyecto_id')
    # FLM <-> FLM - ENTEL: las fotos subidas desde uno son accesibles desde el otro.
    from services.entel_old import proyectos_de_fotos
    fuentes = proyectos_de_fotos(pid)  # incluye el Backup FLM ENTEL si pid es FLM - ENTEL
    permitido = (cur in fuentes) or (_flm_hermano_id(cur) == pid)
    if not permitido:
        from blueprints.cotizacion import _split_wos, _resolver_wo_sustento
        if puede_cotizaciones(session.get('user_id'),session.get('rol'),session.get('current_proyecto_nombre')):
            cp=Proyecto.query.filter_by(nombre='Cotizaciones').first()
            if cp:
                for cf in NucleusData.query.filter_by(proyecto_id=cp.id).all():
                    cd=json.loads(cf.data_json or '{}')
                    if key.casefold() in [w.casefold() for w in _split_wos(cd.get('NUMERO WO'))]:
                        origen=_resolver_wo_sustento(key,cd.get('CLIENTE'))
                        if origen and origen[0].id in fuentes:permitido=True;break

    if not permitido and session.get('rol') in ('zeno', 'suport'):
        permitido = True
    if not permitido:
        try:
            from models import AccesoProyecto
            if AccesoProyecto.query.filter_by(usuario_id=session.get('user_id'), proyecto_id=pid).first():
                permitido = True
        except Exception:
            pass
    if not permitido:
        return jsonify({'error': 'Acceso denegado'}), 403
    nombre = os.path.basename(nombre)
    if evidencia_usa_b2():
        try:
            obj = b2_cliente().get_object(Bucket=current_app.config['B2_BUCKET'], Key=f'{key}/{nombre}')
            data = obj['Body'].read()
            mt = mimetypes.guess_type(nombre)[0] or 'application/octet-stream'
            resp = Response(data, mimetype=mt)
            resp.headers['Cache-Control'] = 'private, max-age=604800, immutable'
            return resp
        except Exception as error:
            comprobar_error_b2(error)
            from services.apoyo import evidencia_claves
            for original in evidencia_claves(pid, key):
                if original == key:
                    continue
                try:
                    obj = b2_cliente().get_object(Bucket=current_app.config['B2_BUCKET'], Key=f'{original}/{nombre}')
                    return Response(obj['Body'].read(), mimetype=mimetypes.guess_type(nombre)[0] or 'application/octet-stream')
                except Exception as error:
                    comprobar_error_b2(error)
                    continue
    folder = evidencia_folder(pid, key)
    ruta = os.path.join(folder, nombre)
    if not os.path.exists(ruta):
        if '/' not in nombre and '\\' not in nombre and not nombre.startswith('.') and os.path.isdir(folder):
            pre, _ = os.path.splitext(nombre)
            candidatos = [f for f in os.listdir(folder) if f == nombre or f.startswith(pre + '.')]
            if candidatos:
                nombre = sorted(candidatos)[0]
    return send_from_directory(folder, nombre, max_age=604800)


@bp.route('/api/evidencia/zip/<int:pid>/<path:key>')
@login_required
def api_evidencia_zip(pid, key):
    from services.alcance_proyectos import comprobar_archivo
    comprobar_archivo(pid, key)
    if pid != session.get('current_proyecto_id') and not acceso_desde_cotizacion(pid, key, request.args.get('cotizacion_key', ''), lectura=True):
        return jsonify({'error': 'Acceso denegado'}), 403
    key = (key or '').strip()
    if not key:
        return jsonify({'error': 'Ticket sin clave'}), 400
    # Sanitizar para evitar path traversal
    if '/' in key or '\\' in key or '..' in key:
        return jsonify({'error': 'Clave inválida'}), 400
    solo_fotos = request.args.get('solo_fotos') == '1'
    referencias = []
    if solo_fotos:
        registro = registro_evidencia(pid, key)
        if not registro:
            return jsonify({'error': 'WO no encontrada.'}), 404
        referencias = _fotos_zip_referenciadas(registro, pid)
    def incluir(nombre):
        return not solo_fotos or (any(nombre.startswith(tipo + '_') for tipo in EVIDENCIA_TIPOS)
                                  and os.path.splitext(nombre)[1].lower() in _ZIP_FOTO_EXTENSIONES)
    zip_buf = io.BytesIO()
    count = 0
    with zipfile.ZipFile(zip_buf, 'w', zipfile.ZIP_DEFLATED) as zf:
        if solo_fotos and referencias:
            contador_tipo = Counter()
            try:
                storage = b2_cliente() if evidencia_usa_b2() else None
                for tipo, origen, nombre in referencias:
                    if storage:
                        data = storage.get_object(Bucket=current_app.config['B2_BUCKET'], Key=f'{origen}/{nombre}')['Body'].read()
                    else:
                        with open(os.path.join(evidencia_folder(pid, origen), nombre), 'rb') as archivo:
                            data = archivo.read()
                    contador_tipo[tipo] += 1
                    extension = os.path.splitext(nombre)[1].lower()
                    zf.writestr(f'{key}/{tipo}_{contador_tipo[tipo]:02d}{extension}', data)
                    count += 1
            except Exception:
                current_app.logger.exception('No se pudieron recuperar todas las fotos del WO %s', key)
                return jsonify({'error': 'No se pudieron recuperar todas las fotos. Revisa las evidencias y vuelve a intentar.'}), 502
        elif evidencia_usa_b2():
            try:
                client = b2_cliente()
                bucket = current_app.config['B2_BUCKET']
                resp = client.list_objects_v2(Bucket=bucket, Prefix=f'{key}/')
                for obj in resp.get('Contents', []):
                    k = obj['Key']
                    # solo archivos de evidencia de este ticket
                    fname = os.path.basename(k)
                    if not fname:
                        continue
                    if not incluir(fname):
                        continue
                    # opcional: filtrar por tipos conocidos
                    if not any(fname.startswith(t + '_') for t in EVIDENCIA_TIPOS) and not fname.startswith('comb_'):
                        # incluir igual si está bajo el prefijo
                        pass
                    try:
                        data = client.get_object(Bucket=bucket, Key=k)['Body'].read()
                    except Exception:
                        continue
                    # Guardar en zip con carpeta por clave
                    arcname = f'{key}/{fname}'
                    zf.writestr(arcname, data)
                    count += 1
            except Exception as e:
                return jsonify({'error': f'Error B2: {e}'}), 500
        else:
            folder = evidencia_folder(pid, key)
            if os.path.isdir(folder):
                for fp in glob.glob(os.path.join(folder, '*.*')):
                    if not os.path.isfile(fp):
                        continue
                    fname = os.path.basename(fp)
                    if not incluir(fname):
                        continue
                    try:
                        with open(fp, 'rb') as f:
                            data = f.read()
                    except Exception:
                        continue
                    zf.writestr(f'{key}/{fname}', data)
                    count += 1
    if count == 0:
        return jsonify({'error': 'No hay fotos cargadas para este ticket'}), 404
    zip_buf.seek(0)
    return Response(
        zip_buf.getvalue(),
        mimetype='application/zip',
        headers={'Content-Disposition': f'attachment; filename="evidencia_{secure_filename(key)}.zip"'}
    )


@bp.route('/api/evidencia/reporte_config')
@login_required
def api_evidencia_reporte_config():
    """Devuelve la configuración del reporte fotográfico leída de la plantilla."""
    if not os.path.isfile(PEX_REPORTE_XLSX):
        return jsonify({'error': 'Plantilla del reporte no disponible en el servidor.',
                        'plantilla': os.path.basename(PEX_REPORTE_XLSX),
                        'slots': [], 'max': 0}), 503
    try:
        slots = _pext_config()
    except Exception as e:
        current_app.logger.warning('reporte_config: %s', e)
        return jsonify({'error': 'No se pudo leer la plantilla del reporte: %s' % e,
                        'slots': [], 'max': 0}), 500
    return jsonify({'slots': slots, 'max': len(slots)})


@bp.route('/api/evidencia/reporte_xlsx/<int:pid>/<path:key>')
@login_required
def api_evidencia_reporte_xlsx(pid, key):
    """Genera el reporte fotográfico de PEXT (plantilla del cliente) con las
    fotos incrustadas en su cuadro, CM, contratista y observaciones."""
    if pid != session.get('current_proyecto_id'):
        return jsonify({'error': 'Acceso denegado'}), 403
    key = (key or '').strip()
    if not key or '/' in key or '\\' in key or '..' in key:
        return jsonify({'error': 'Clave inválida'}), 400
    if not os.path.isfile(PEX_REPORTE_XLSX):
        return jsonify({'error': 'Plantilla del reporte no disponible en el servidor.'}), 500

    record = NucleusData.query.filter_by(proyecto_id=pid, key_value=key).first()
    if not record:
        return jsonify({'error': 'Registro no encontrado'}), 404
    try:
        d = json.loads(record.data_json)
    except Exception:
        d = {}

    # Heal: si el registro aún viene del formato anterior (26), se reubica al formato
    # actual (28) y se persiste para que la interfaz también lo muestre ordenado.
    if _evidencia_migrar_legacy(d):
        record.data_json = json.dumps(d, ensure_ascii=False)
        db.session.commit()

    def _arr(campo):
        try:
            v = json.loads(d.get(campo) or '[]')
            return v if isinstance(v, list) else []
        except Exception:
            return []

    fotos = _arr('_EVIDENCIA_FOTOS')
    obs = _arr('_EVIDENCIA_OBS')
    aplica = _arr('_EVIDENCIA_APLICA')

    try:
        from openpyxl import load_workbook
        from openpyxl.drawing.image import Image as XLImage
        wb = load_workbook(PEX_REPORTE_XLSX)
    except Exception as e:
        return jsonify({'error': f'No se pudo cargar la plantilla: {e}'}), 500
    ws = wb.worksheets[0]

    # Cabecera del reporte: CM = número de WO (B5) y CONTRATISTA siempre "COBRA".
    ws['B5'] = key
    ws['J4'] = 'COBRA'
    ws['K5'] = 'COBRA'

    try:
        conf_slots = _pext_config() or []
    except Exception:
        conf_slots = []

    # Solo se muestran las fotos subidas, en orden de FOTOGRAFIA (01, 02, ...),
    # compactadas en los primeros cuadros del reporte. Los cuadros que quedan
    # sin foto se limpian y las bandas vacias se ocultan.
    from openpyxl.styles import Border

    def _num_foto(titulo, indice):
        m = re.search(r'FOTOGRAFIA\s+(\d+)', str(titulo or ''), re.I)
        return (int(m.group(1)) if m else 10 ** 6, indice)

    def _obs_efectiva(i, slot):
        o = obs[i] if i < len(obs) else ''
        o = ('' if o is None else str(o)).strip()
        return o or str(slot.get('obs') or '').strip()

    cargadas = []
    for i, slot in enumerate(conf_slots):
        top = slot.get('top')
        bottom = slot.get('bottom')
        col0 = slot.get('col0')
        col1 = slot.get('col1')
        anchor = slot.get('anchor')
        if not (top and bottom and col0 and col1 and anchor):
            continue
        url = fotos[i] if i < len(fotos) else ''
        no_aplica = (i < len(aplica)) and not aplica[i]
        if not url or no_aplica:
            continue
        fname = os.path.basename(str(url).split('?')[0])
        data = _evidencia_leer(pid, key, fname)
        if not data:
            continue
        cargadas.append({
            'i': i, 'slot': slot, 'data': data,
            'titulo': slot.get('titulo') or f'FOTOGRAFIA {i + 1:02d}',
            'obs': _obs_efectiva(i, slot),
        })
    cargadas.sort(key=lambda e: _num_foto(e['titulo'], e['i']))

    # Posiciones visuales de la plantilla: izquierda/derecha por banda, de arriba a abajo.
    posiciones = sorted(
        [s for s in conf_slots if s.get('top') and s.get('col0')],
        key=lambda s: (s.get('top') or 0, s.get('col0') or 0),
    )
    filas_totales = ws.max_row

    def _limpiar_casilla(slot):
        top, bottom = slot['top'], slot['bottom']
        col0, col1 = slot['col0'], slot['col1']
        titulo_row = top - 1
        obs_row = bottom + 1
        vistos = set()
        for r in (titulo_row, obs_row):
            for c in range(col0, col1 + 1):
                if (r, c) in vistos:
                    continue
                vistos.add((r, c))
                celda = ws.cell(row=r, column=c)
                try:
                    celda.value = None
                except AttributeError:
                    pass
                try:
                    celda.border = Border()
                except AttributeError:
                    pass
        for r in range(top, bottom + 1):
            for c in range(col0, col1 + 1):
                celda = ws.cell(row=r, column=c)
                try:
                    celda.value = None
                except AttributeError:
                    pass
                try:
                    celda.border = Border()
                except AttributeError:
                    pass
        ws[slot['anchor']] = None

    n_fotos = 0
    for k, entry in enumerate(cargadas):
        if k >= len(posiciones):
            break
        slot = posiciones[k]
        top, bottom = slot['top'], slot['bottom']
        col0, col1 = slot['col0'], slot['col1']
        anchor = slot['anchor']
        box_w, box_h = _box_px(ws, top, bottom, col0, col1)
        img_w, img_h = _encajar_foto_cover(entry['data'], box_w, box_h)
        xl = XLImage(io.BytesIO(entry['data']))
        xl.width = img_w
        xl.height = img_h
        off_x = max(0, (box_w - img_w) // 2)
        off_y = max(0, (box_h - img_h) // 2)
        from openpyxl.drawing.spreadsheet_drawing import AnchorMarker, OneCellAnchor
        from openpyxl.drawing.xdr import XDRPositiveSize2D
        from openpyxl.utils.units import pixels_to_EMU
        mk = AnchorMarker(col=col0 - 1, colOff=pixels_to_EMU(off_x),
                          row=top - 1, rowOff=pixels_to_EMU(off_y))
        xl.anchor = OneCellAnchor(_from=mk,
                                  ext=XDRPositiveSize2D(cx=pixels_to_EMU(img_w),
                                                        cy=pixels_to_EMU(img_h)))
        ws.add_image(xl)
        ws[anchor] = None
        # Titulo del cuadro: el que corresponde a la foto reubicada.
        ws.cell(row=top - 1, column=col0).value = entry['titulo']
        # Observaciones: la de la foto; si no hay, se deja vacia.
        orng = None
        for mr in ws.merged_cells.ranges:
            if (mr.min_row == bottom + 1
                    and mr.min_col <= col1 and mr.max_col >= col0):
                orng = mr
                break
        o = entry['obs']
        if orng:
            if orng.min_row != orng.max_row:
                ws.unmerge_cells(str(orng))
                ws.merge_cells(start_row=orng.min_row, start_column=orng.min_col,
                               end_row=orng.min_row, end_column=orng.max_col)
            celda_obs = ws.cell(row=orng.min_row, column=orng.min_col)
        else:
            celda_obs = ws.cell(row=bottom + 1, column=col0)
        celda_obs.value = ('OBSERVACIONES: ' + o) if o else ''
        n_fotos += 1

    # Cuadros restantes: limpiar los que sobran en bandas usadas y ocultar
    # las bandas que quedan completamente vacias.
    for k in range(len(cargadas), len(posiciones)):
        slot = posiciones[k]
        _limpiar_casilla(slot)
    for b in range(0, len(posiciones), 2):
        if b < len(cargadas):
            continue
        fila_ini = (posiciones[b]['top'] or 1) - 1
        fila_fin = (posiciones[b]['bottom'] or 1) + 1
        if b + 1 < len(posiciones):
            fila_fin = max(fila_fin, (posiciones[b + 1]['bottom'] or 1) + 1)
        fila_fin = min(fila_fin, filas_totales)
        for r in range(fila_ini, fila_fin + 1):
            ws.row_dimensions[r].hidden = True

    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    return Response(
        buf.getvalue(),
        mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
        headers={'Content-Disposition': f'attachment; filename="reporte_fotografico_{secure_filename(key)}.xlsx"'}
    )
