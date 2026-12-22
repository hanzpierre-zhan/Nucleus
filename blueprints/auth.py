# -*- coding: utf-8 -*-
import os, io, re, json, time, glob, zipfile, gzip, mimetypes, tempfile
import secrets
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
from models import (ConformidadUsuario, Usuario, Proyecto, AppConfig, TokenStore, NucleusData,
                    NucleusHistory, FiltroMaestro, TablaMaestra,
                    ReglaEstadoManual, AccesoProyecto, KpiConfig,
                    HistorialCambios, Tecnico, Cotizacion)
from services import (
    login_required,
    get_menu_proyectos,
)
from services.usuarios import usuarios_activos, ROL_ELIMINADO


bp = Blueprint('auth', __name__)



def _es_ruta_interna(target):
    """Verdadero SOLO para rutas locales tipo '/ruta'.

    Bloquea URL absolutas (http://dominio), protocol-relative (//dominio),
    esquemas raros (javascript:) y barras invertidas, cerrando el open redirect.
    """
    try:
        if not isinstance(target, str):
            return False
        if not target.startswith('/'):
            return False
        if target.startswith('//') or '\\' in target:
            return False
        from urllib.parse import urlparse
        parsed = urlparse(target)
        return not (parsed.scheme or parsed.netloc)
    except Exception:
        return False



LEGAL_VERSION = '2026-10-09'


def _iniciar_sesion(user, conformidad):
    session.clear()
    session['user_id'] = user.id
    session['username'] = user.username
    session['rol'] = str(user.rol).strip().lower()
    session['aviso_cumpleanos_pendiente'] = True
    session['legal_acceptance'] = {
        'version': conformidad.version,
        'accepted_at': conformidad.aceptado_en.isoformat(timespec='seconds') + 'Z',
    }
    proyectos = get_menu_proyectos(user.id, session['rol'])
    if proyectos:
        session['current_proyecto_id'] = proyectos[0].id
        session['current_proyecto_nombre'] = proyectos[0].nombre
    # Los usuarios administrativos entran siempre a Nucleus, también desde el celular,
    # salvo el depositante de Caja Chica: en el celular va directo a depositar.
    from services import caja_chica as cc
    if cc.es_celular(request.headers.get('User-Agent')) and user.id in cc.depositantes():
        return redirect('/caja-chica/movil')
    return redirect(url_for('auth.inicio'))


@bp.get('/inicio')
@login_required
def inicio():
    from sqlalchemy import extract
    from models import DatosPersonalesUsuario
    from services.frases_inicio import frase_para
    from services.perfil_personal import hoy_lima

    hoy = hoy_lima()
    meses = ('enero', 'febrero', 'marzo', 'abril', 'mayo', 'junio', 'julio',
             'agosto', 'septiembre', 'octubre', 'noviembre', 'diciembre')
    dias = ('lunes', 'martes', 'miércoles', 'jueves', 'viernes', 'sábado', 'domingo')
    frases = []
    for atraso in range(10):
        fecha = hoy - timedelta(days=atraso)
        frases.append(dict(frase_para(fecha), fecha=f'{dias[fecha.weekday()]}, {fecha.day} de {meses[fecha.month - 1]}'))
    dia = extract('day', DatosPersonalesUsuario.fecha_nacimiento)
    cumpleanos = (usuarios_activos()
                  .join(DatosPersonalesUsuario, DatosPersonalesUsuario.usuario_id == Usuario.id)
                  .with_entities(Usuario.nombre, dia)
                  .filter(extract('month', DatosPersonalesUsuario.fecha_nacimiento) == hoy.month)
                  .order_by(dia, Usuario.nombre).all())
    return render_template('inicio.html', frases=frases, cumpleanos=cumpleanos,
                           mes=meses[hoy.month - 1], dia_actual=hoy.day, hoy_mmdd=hoy.strftime('%m/%d'),
                           proyectos_list=get_menu_proyectos(session['user_id'], session.get('rol')))


@bp.route('/configuracion/avisos', methods=['GET', 'POST'])
@login_required
def avisos_configuracion():
    from services import avisos
    from uuid import uuid4

    if str(session.get('rol') or '').lower() not in ('zeno', 'suport'):
        abort(403)
    csrf = session.setdefault('aviso_nucleus_csrf', secrets.token_urlsafe(32))
    parametro = request.args.get('aviso')
    editando = parametro is not None
    clave = parametro or avisos.CLAVE
    nuevo = clave == 'nuevo'
    if not nuevo and clave != avisos.CLAVE and not re.fullmatch(avisos.PREFIJO + r'[a-f0-9]{32}', clave):
        abort(404)
    fila = None if nuevo else avisos.registro(clave)
    if not nuevo and clave != avisos.CLAVE and fila is None:
        abort(404)
    error = ''
    ahora = datetime.now(avisos.LIMA)
    aviso = {'titulo': '', 'mensaje': '', 'inicio': ahora.strftime('%Y-%m-%dT%H:%M'), 'fin': '',
             'movil': False, 'web': True, 'activo': False} if nuevo else avisos.configuracion(fila)
    if request.method == 'POST':
        if not secrets.compare_digest(request.form.get('csrf', ''), csrf):
            abort(400)
        try:
            aviso = avisos.validar(request.form)
        except ValueError as exc:
            error = str(exc)
            editando = True
            aviso = {**request.form.to_dict(), **{k: k in request.form for k in ('movil', 'web', 'activo')}}
        else:
            if fila is None:
                fila = TokenStore(clave=avisos.PREFIJO + uuid4().hex if nuevo else clave)
                db.session.add(fila)
            fila.valor = json.dumps(aviso, ensure_ascii=False)
            db.session.commit()
            return redirect(url_for('auth.avisos_configuracion', guardado=1))
    comunicados = [{**item, 'estado': avisos.estado(item, ahora),
                    'es_base': item['clave'] == avisos.CLAVE,
                    'inicio_texto': avisos.fecha_texto(item['inicio']),
                    'fin_texto': avisos.fecha_texto(item['fin']),
                    'canales': ' · '.join(n for n, activo in (('Móvil', item['movil']), ('Web', item['web'])) if activo) or '—'}
                   for item in avisos.listado()]
    return render_template('avisos_configuracion.html', aviso=aviso, csrf=csrf, error=error,
                           comunicados=comunicados, aviso_seleccionado=clave, nuevo=nuevo,
                           editando=editando,
                           proyectos_list=get_menu_proyectos(session['user_id'], session.get('rol'))), 400 if error else 200


@bp.route('/configuracion/avisos/eliminar', methods=['POST'])
@login_required
def avisos_eliminar():
    from services import avisos

    if str(session.get('rol') or '').lower() not in ('zeno', 'suport'):
        abort(403)
    csrf = session.get('aviso_nucleus_csrf')
    if not csrf or not secrets.compare_digest(request.form.get('csrf', ''), csrf):
        abort(400)
    clave = request.form.get('aviso', '')
    if clave == avisos.CLAVE or not re.fullmatch(avisos.PREFIJO + r'[a-f0-9]{32}', clave):
        abort(400)
    fila = avisos.registro(clave)
    if fila is not None:
        db.session.delete(fila)
        db.session.commit()
    return redirect(url_for('auth.avisos_configuracion', eliminado=1))


@bp.route('/login', methods=['GET', 'POST'])
def login():
    pendiente = session.get('legal_pending') or {}
    vigente = (isinstance(pendiente, dict)
               and time.time() - pendiente.get('verified_at', 0) < 300)
    if pendiente and not vigente:
        session.pop('legal_pending', None)
    if request.method == 'POST':
        if request.form.get('consent_step') == '1':
            user = db.session.get(Usuario, pendiente.get('user_id')) if vigente else None
            if not user or user.rol == ROL_ELIMINADO:
                return render_template('login.html', error='La verificación expiró. Inicia sesión de nuevo.'), 400
            if request.form.get('legal_accept') != '1':
                return render_template('login.html', consent_required=True,
                                       error='Confirma tu conformidad para continuar.'), 400
            conformidad = db.session.get(ConformidadUsuario, user.id)
            if conformidad is None:
                conformidad = ConformidadUsuario(usuario_id=user.id, version=LEGAL_VERSION)
                db.session.add(conformidad)
            conformidad.version = LEGAL_VERSION
            conformidad.aceptado_en = datetime.utcnow()
            db.session.commit()
            return _iniciar_sesion(user, conformidad)

        username = (request.form.get('username') or '').strip()
        password = request.form.get('password') or ''
        user = usuarios_activos().filter(func.lower(Usuario.username) == username.lower()).first()
        if not user:
            user = usuarios_activos().filter(func.lower(Usuario.nombre) == username.lower()).first()
        if not user:
            # El documento de Personal da acceso solo al piloto de formularios.
            # No crea Usuario, permisos de proyecto ni sesiones administrativas.
            from blueprints.formularios_prueba import habilitado, iniciar_tecnico
            from services.formularios_prueba import buscar_personal, documento
            import hmac
            doc = documento(username)
            if habilitado() and re.fullmatch(r'[A-Z0-9]{6,15}', doc) and hmac.compare_digest(doc, password):
                tecnico = buscar_personal(doc)
                if tecnico:
                    iniciar_tecnico(tecnico)
                    return redirect(url_for('form_pruebas.inicio'))
        if not user or not check_password_hash(user.password_hash, password):
            session.pop('legal_pending', None)
            return render_template('login.html', error='Credenciales inválidas', username=username)
        conformidad = db.session.get(ConformidadUsuario, user.id)
        if conformidad and conformidad.version == LEGAL_VERSION:
            return _iniciar_sesion(user, conformidad)
        session.clear()
        session['legal_pending'] = {'user_id': user.id, 'verified_at': time.time()}
        return render_template('login.html', consent_required=True)
    return render_template('login.html', consent_required=bool(pendiente and vigente))


@bp.route('/logout')
def logout():
    session.clear()
    return redirect(url_for('auth.login'))


@bp.route('/api/perfil-personal', methods=['GET', 'POST'])
@login_required
def perfil_personal():
    from services.perfil_personal import datos_perfil, guardar_perfil, cumpleaneros
    usuario = db.session.get(Usuario, session['user_id'])
    if request.method == 'POST':
        try:
            guardar_perfil(usuario, request.get_json(silent=True) or {})
        except ValueError as error:
            return jsonify(error=str(error)), 400
        db.session.commit()
    return jsonify(perfil=datos_perfil(usuario),
                   cumpleanos=cumpleaneros() if session.get('aviso_cumpleanos_pendiente') else [])


@bp.post('/api/cumpleanos/visto')
@login_required
def cumpleanos_visto():
    session.pop('aviso_cumpleanos_pendiente', None)
    return jsonify(success=True)


@bp.get('/api/perfil-personal/usuario/<int:uid>')
@login_required
def perfil_personal_usuario(uid):
    if session.get('rol') not in ('zeno', 'suport'):
        abort(403)
    from services.perfil_personal import datos_perfil
    usuario = usuarios_activos().filter_by(id=uid).first_or_404()
    return jsonify(datos_perfil(usuario))


@bp.get('/cumpleanos')
@login_required
def cumpleanos():
    from services.perfil_personal import datos_perfil, hoy_lima
    admin = session.get('rol') in ('zeno', 'suport')
    filas = []
    for usuario in usuarios_activos().order_by(Usuario.nombre).all():
        datos = datos_perfil(usuario)
        if not datos:
            if admin:
                filas.append({'nombre': usuario.nombre or usuario.username, 'pendiente': True})
            continue
        nacimiento = datetime.strptime(datos['fecha_nacimiento'], '%Y-%m-%d').date()
        fila = {'nombre': usuario.nombre, 'dia': nacimiento.day, 'mes': nacimiento.month,
                'hoy': (nacimiento.month, nacimiento.day) == (hoy_lima().month, hoy_lima().day)}
        if admin:
            fila.update(datos)
        filas.append(fila)
    filas.sort(key=lambda f: (not f.get('hoy', False), f.get('mes', 13), f.get('dia', 32), f['nombre']))
    return render_template('cumpleanos.html', filas=filas, admin=admin, mes_actual=hoy_lima().month,
                           proyectos_list=get_menu_proyectos(session.get('user_id'), session.get('rol')))


@bp.route('/api/cambiar-password', methods=['POST'])
@login_required
def cambiar_password():
    data = request.json or {}
    actual = (data.get('actual') or '').strip()
    nueva = (data.get('nueva') or '').strip()
    if not actual or not nueva:
        return jsonify({'error': 'Actual y nueva requeridas'}), 400
    if len(nueva) < 4:
        return jsonify({'error': 'La nueva contraseña debe tener al menos 4 caracteres'}), 400
    u = db.session.get(Usuario, session.get('user_id'))
    if not u or not check_password_hash(u.password_hash, actual):
        return jsonify({'error': 'Contraseña actual incorrecta'}), 403
    u.password_hash = generate_password_hash(nueva)
    db.session.commit()
    return jsonify({'success': True})


@bp.route('/api/auth/cambiar-password', methods=['POST'])
def cambiar_password_public():
    """Cambio de contraseña desde la pantalla de login (sin sesión):
    lo usa templates/login.html con {username, actual, nueva}."""
    data = request.json or {}
    username = (data.get('username') or '').strip()
    actual = (data.get('actual') or '').strip()
    nueva = (data.get('nueva') or '').strip()
    if not username or not actual or not nueva:
        return jsonify({'error': 'Usuario, actual y nueva requeridas'}), 400
    if len(nueva) < 4:
        return jsonify({'error': 'Mínimo 4 caracteres'}), 400
    u = usuarios_activos().filter(func.lower(Usuario.username) == username.lower()).first()
    if not u or not check_password_hash(u.password_hash, actual):
        return jsonify({'error': 'Usuario o contraseña actual incorrecta'}), 403
    u.password_hash = generate_password_hash(nueva)
    db.session.commit()
    return jsonify({'success': True})


@bp.route('/switch_project/<int:pid>')
@login_required
def switch_project(pid):
    session.pop('flm_resource_context',None)
    if request.args.get('origen') != 'flm':
        session.pop('flm_vista_excel', None)
        session.pop('flm_modo_excel', None)
    from services.utilidades import PROYECTOS_REMOVIDOS, get_menu_proyectos
    proy_destino = db.session.get(Proyecto, pid)
    if proy_destino and proy_destino.nombre in PROYECTOS_REMOVIDOS:
        return redirect(url_for('pages.index'))
    if proy_destino and proy_destino.nombre == 'Generadores':
        menu = get_menu_proyectos(session.get('user_id'), session.get('rol'))
        if any(p.nombre == 'Abastecimiento' for p in menu):
            return redirect(url_for('vistas_nuevas.abastecimiento', estado='generadores'))
    # Check permission
    if session.get('rol') != 'zeno':
        acceso = AccesoProyecto.query.filter_by(usuario_id=session.get('user_id'), proyecto_id=pid).first()
        visible = any(p.id == pid for p in get_menu_proyectos(session.get('user_id'), session.get('rol')))
        if not acceso and not visible:
            # Gestor y Contrata solo pueden operar en los proyectos que tienen asignados.
            if session.get('rol') in ('gestor', 'contrata'):
                return redirect(url_for('pages.index'))
            # Dataper/Material: permitir si el usuario tiene FLM o PEXT asignado.
            # Site Name: permitir solo si el usuario tiene FLM asignado.
            proy = db.session.get(Proyecto, pid)
            if proy and proy.nombre in ('Dataper', 'Material'):
                accs = AccesoProyecto.query.filter_by(usuario_id=session.get('user_id')).all()
                allowed = False
                for a in accs:
                    ap = db.session.get(Proyecto, a.proyecto_id)
                    if ap and ap.nombre in ('FLM', 'FLM - ENTEL', 'PEXT', 'Claro', 'Integratel'):
                        allowed = True
                        break
                if not allowed:
                    return redirect(url_for('pages.index'))
            elif proy and proy.nombre == 'Site Name':
                accs = AccesoProyecto.query.filter_by(usuario_id=session.get('user_id')).all()
                allowed = False
                for a in accs:
                    ap = db.session.get(Proyecto, a.proyecto_id)
                    if ap and ap.nombre in ('FLM', 'FLM - ENTEL'):
                        allowed = True
                        break
                if not allowed:
                    return redirect(url_for('pages.index'))
            elif proy and proy.nombre == 'Generadores':
                accs = AccesoProyecto.query.filter_by(usuario_id=session.get('user_id')).all()
                allowed = False
                for a in accs:
                    ap = db.session.get(Proyecto, a.proyecto_id)
                    if ap and ap.nombre in ('FLM', 'FLM - ENTEL'):
                        allowed = True
                        break
                if not allowed:
                    return redirect(url_for('pages.index'))
            elif proy and proy.nombre == 'Combustible':
                accs = AccesoProyecto.query.filter_by(usuario_id=session.get('user_id')).all()
                allowed = False
                for a in accs:
                    ap = db.session.get(Proyecto, a.proyecto_id)
                    if ap and ap.nombre in ('FLM', 'FLM - ENTEL'):
                        allowed = True
                        break
                if not allowed:
                    return redirect(url_for('pages.index'))
            elif proy and proy.nombre == 'Cotizaciones':
                accs = AccesoProyecto.query.filter_by(usuario_id=session.get('user_id')).all()
                allowed = False
                for a in accs:
                    ap = db.session.get(Proyecto, a.proyecto_id)
                    if ap and ap.nombre in ('FLM', 'FLM - ENTEL'):
                        allowed = True
                        break
                if not allowed:
                    return redirect(url_for('pages.index'))
            elif proy and proy.nombre == 'SITE':
                accs = AccesoProyecto.query.filter_by(usuario_id=session.get('user_id')).all()
                allowed = False
                for a in accs:
                    ap = db.session.get(Proyecto, a.proyecto_id)
                    if ap and ap.nombre in ('FLM', 'FLM - ENTEL'):
                        allowed = True
                        break
                if not allowed:
                    return redirect(url_for('pages.index'))
            else:
                return redirect(url_for('pages.index'))
            
    proj = db.session.get(Proyecto, pid)
    if proj:
        session['current_proyecto_id'] = int(proj.id)
        session['current_proyecto_nombre'] = proj.nombre
    
    # Redirect back to specified page, referrer, or index
    target = request.args.get('next') or request.referrer or url_for('pages.index')
    # Validar open redirect (A1): solo permitir rutas internas
    if not _es_ruta_interna(target):
        target = url_for('pages.index')
    return redirect(target)
