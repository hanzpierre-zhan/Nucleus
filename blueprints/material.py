"""Módulo Material: catálogo MP, bandeja de liquidaciones, liquidados, requerimientos e ingresos."""
import csv
import io
import json
import secrets

from flask import (Blueprint, Response, abort, current_app, jsonify, redirect,
                   render_template, request, session, url_for)
from sqlalchemy import func, or_

from db import db
from models import MaterialMovimiento
from services import material as mat
from services import login_required
from services.utilidades import ahora_peru, get_menu_proyectos

bp = Blueprint('material', __name__)
ROLES_EDICION = ('zeno', 'suport', 'admin', 'supervisor', 'gestor')
PESTANAS = (
    ('bandeja', 'Bandeja', 'fa-inbox'),
    ('liquidado', 'Liquidado', 'fa-clipboard-check'),
    ('requerimiento', 'Requerimiento', 'fa-clipboard-list'),
    ('ingreso', 'Ingreso', 'fa-truck-ramp-box'),
)
TIPOS = {
    'bandeja': ('LIQUIDACION', 'BANDEJA'),
    'liquidado': ('LIQUIDACION', 'LIQUIDADO'),
    'requerimiento': ('REQUERIMIENTO', None),
    'ingreso': ('INGRESO', None),
}
COLUMNAS = {
    'bandeja': [('fecha', 'Fecha', 'fecha'), ('tipo_mtto', 'CM / PM', 'texto'),
                ('site', 'Site', 'texto'), ('tecnico', 'Técnico', 'texto'),
                ('codigo', 'Código', 'texto'), ('descripcion', 'Material', 'texto'),
                ('cantidad', 'Cantidad', 'numero'), ('foto', 'Foto', 'texto')],
    'liquidado': [('fecha', 'Fecha', 'fecha'), ('tipo_mtto', 'CM / PM', 'texto'),
                  ('site', 'Site', 'texto'), ('tecnico', 'Técnico', 'texto'),
                  ('codigo', 'Código', 'texto'), ('descripcion', 'Material', 'texto'),
                  ('cantidad', 'Cantidad', 'numero'), ('foto', 'Foto', 'texto'),
                  ('validado', 'Validado', 'texto')],
    'requerimiento': [('fecha', 'Fecha', 'fecha'), ('tipo_mtto', 'CM / PM', 'texto'),
                      ('site', 'Site', 'texto'), ('tecnico', 'Técnico', 'texto'),
                      ('codigo', 'Código', 'texto'), ('descripcion', 'Material', 'texto'),
                      ('cantidad', 'Cantidad', 'numero'), ('estado', 'Estado', 'texto')],
    'ingreso': [('fecha', 'Fecha', 'fecha'), ('guia', 'Guía', 'texto'), ('oc', 'OC', 'texto'),
                ('tecnico', 'Técnico', 'texto'), ('codigo', 'Código', 'texto'),
                ('descripcion', 'Material', 'texto'), ('cantidad', 'Cantidad', 'numero')],
}


def _rol():
    return str(session.get('rol') or '').strip().lower()


def _puede_gestionar():
    return _rol() in ROLES_EDICION


def _acceso():
    menu = get_menu_proyectos(session.get('user_id'), session.get('rol'))
    if _rol() in ('zeno', 'suport'):
        return menu
    if not any(p.nombre == 'Material' for p in menu):
        abort(403)
    return menu


def _csrf():
    return session.setdefault('material_csrf', secrets.token_urlsafe(32))


def _comprobar_csrf():
    token = request.form.get('csrf', '') or request.headers.get('X-CSRF-Token', '')
    if not token or not secrets.compare_digest(str(token), str(session.get('material_csrf', ''))):
        abort(400, 'La sesión venció. Actualiza la página.')


def _tecnico_admin(documento):
    documento = str(documento or '').strip()
    return next((t for t in mat.tecnicos() if t['documento'] == documento), None)


def _tecnico_formulario(permitir_libre=False):
    tecnico = _tecnico_admin(request.form.get('tecnico'))
    if tecnico:
        return tecnico
    if permitir_libre:
        nombre = str(request.form.get('tecnico_nombre') or '').strip()
        if nombre:
            conocido = next((t for t in mat.tecnicos() if t['nombre'].casefold() == nombre.casefold()), None)
            return conocido or {'nombre': nombre, 'documento': '', 'proyecto': ''}
    return None


def _pestana(valor):
    return valor if valor in TIPOS else 'bandeja'


def _consulta(pestana, consulta=''):
    tipo, estado = TIPOS[pestana]
    base = MaterialMovimiento.query.filter_by(tipo=tipo)
    if estado:
        base = base.filter_by(estado=estado)
    if consulta:
        patron = f'%{consulta}%'
        base = base.filter(or_(
            MaterialMovimiento.material_descripcion.ilike(patron),
            MaterialMovimiento.material_codigo.ilike(patron),
            MaterialMovimiento.tecnico_nombre.ilike(patron),
            MaterialMovimiento.tecnico_documento.ilike(patron),
            MaterialMovimiento.site.ilike(patron),
            MaterialMovimiento.guia.ilike(patron),
            MaterialMovimiento.oc.ilike(patron),
        ))
    return base.order_by(MaterialMovimiento.fecha.desc(), MaterialMovimiento.id.desc())


def _cuentas():
    """Registros e ítems (suma de cantidades) por pestaña."""
    cuentas, totales = {}, {}
    for clave, (tipo, estado) in TIPOS.items():
        consulta = db.session.query(
            func.count(MaterialMovimiento.id),
            func.coalesce(func.sum(MaterialMovimiento.cantidad), 0),
        ).filter(MaterialMovimiento.tipo == tipo)
        if estado:
            consulta = consulta.filter(MaterialMovimiento.estado == estado)
        registros, cantidad = consulta.one()
        cuentas[clave] = registros or 0
        totales[clave] = float(cantidad or 0)
    return cuentas, totales


@bp.get('/material/')
@login_required
def pagina():
    _acceso()
    pestana = _pestana(request.args.get('tab'))
    consulta = request.args.get('q', '').strip()[:100]
    movimientos = _consulta(pestana, consulta).limit(500).all()
    cuentas, totales = _cuentas()
    return render_template(
        'material.html', pestana=pestana, pestanas=PESTANAS, movimientos=movimientos,
        columnas=COLUMNAS[pestana],
        catalogo=mat.catalogo(), tecnicos=mat.tecnicos(), csrf=_csrf(),
        puede_gestionar=_puede_gestionar(), consulta=consulta,
        hoy=ahora_peru().date().isoformat(),
        sugerencias_tecnicos=mat.sugerencias_tecnicos(),
        siguiente_codigo=mat.siguiente_codigo(), cuentas=cuentas, totales=totales,
        aviso=request.args.get('aviso', ''), error=request.args.get('error', ''),
        proyectos_list=get_menu_proyectos(session.get('user_id'), session.get('rol')),
    )


@bp.post('/material/guardar')
@login_required
def guardar():
    _acceso()
    if not _puede_gestionar():
        abort(403)
    _comprobar_csrf()
    accion = request.form.get('accion', '')
    pestanas_destino = {'liquidacion': 'bandeja', 'ingreso': 'ingreso',
                        'requerimiento': 'requerimiento', 'declarar': 'bandeja'}
    pestana = pestanas_destino.get(accion, _pestana(request.form.get('tab')))
    try:
        if accion == 'declarar':
            datos = mat.declarar({
                'codigo': request.form.get('codigo', ''),
                'descripcion': request.form.get('descripcion', ''),
                'tipo': request.form.get('tipo', ''),
                'unidad': request.form.get('unidad', ''),
                'proyecto': request.form.get('proyecto', ''),
            })
            aviso = f"Material declarado: {datos['COD_MATERIAL']} · {datos['DESCRIPCION_MATERIAL']}."
            return redirect(url_for('material.pagina', tab=pestana, aviso=aviso))
        if accion not in ('liquidacion', 'ingreso', 'requerimiento'):
            raise ValueError('Acción no válida.')
        if accion == 'ingreso':
            tecnico = _tecnico_formulario(permitir_libre=True)
        else:
            tecnico = _tecnico_formulario()
        if not tecnico:
            raise ValueError('Selecciona al técnico de la lista.')
        fila = mat.registrar(
            {'liquidacion': 'LIQUIDACION', 'ingreso': 'INGRESO',
             'requerimiento': 'REQUERIMIENTO'}[accion],
            tecnico, request.form.to_dict(), request.files.get('foto'),
            creado_por=session.get('username') or '',
        )
    except ValueError as exc:
        db.session.rollback()
        return redirect(url_for('material.pagina', tab=pestana, error=str(exc)))
    destino = 'bandeja' if accion == 'liquidacion' else pestana
    return redirect(url_for('material.pagina', tab=destino, aviso=(
        f"Registrado: {fila.material_codigo} · {fila.material_descripcion} ({fila.cantidad:g} {fila.unidad}).")))


def _ids():
    return request.form.getlist('ids') + ([request.form.get('id')] if request.form.get('id') else [])


@bp.post('/material/validar')
@login_required
def validar():
    _acceso()
    if not _puede_gestionar():
        abort(403)
    _comprobar_csrf()
    try:
        total = mat.validar(_ids(), session.get('username') or '')
    except ValueError as exc:
        return redirect(url_for('material.pagina', tab='bandeja', error=str(exc)))
    return redirect(url_for('material.pagina', tab='liquidado', aviso=f'{total} material(es) pasaron a Liquidado.'))


@bp.post('/material/devolver')
@login_required
def devolver():
    _acceso()
    if not _puede_gestionar():
        abort(403)
    _comprobar_csrf()
    try:
        total = mat.devolver(_ids(), session.get('username') or '')
    except ValueError as exc:
        return redirect(url_for('material.pagina', tab='liquidado', error=str(exc)))
    return redirect(url_for('material.pagina', tab='bandeja', aviso=f'{total} material(es) volvieron a la Bandeja.'))


@bp.post('/material/atender')
@login_required
def atender():
    _acceso()
    if not _puede_gestionar():
        abort(403)
    _comprobar_csrf()
    try:
        total = mat.atender(_ids(), session.get('username') or '')
    except ValueError as exc:
        return redirect(url_for('material.pagina', tab='requerimiento', error=str(exc)))
    return redirect(url_for('material.pagina', tab='requerimiento', aviso=f'{total} requerimiento(s) marcados como atendidos.'))


@bp.get('/material/exportar')
@login_required
def exportar():
    _acceso()
    pestana = _pestana(request.args.get('tab'))
    consulta = request.args.get('q', '').strip()[:100]
    filas = _consulta(pestana, consulta).all()
    salida = io.StringIO()
    escritor = csv.writer(salida, delimiter=';')
    if pestana in ('bandeja', 'liquidado'):
        escritor.writerow(['Fecha', 'CM/PM', 'Site', 'Técnico', 'Documento', 'Código', 'Material',
                           'Cantidad', 'Unidad', 'Estado', 'Validado por', 'Validado en'])
    elif pestana == 'requerimiento':
        escritor.writerow(['Fecha', 'CM/PM', 'Site', 'Técnico', 'Documento', 'Código', 'Material',
                           'Cantidad', 'Unidad', 'Estado'])
    else:
        escritor.writerow(['Fecha', 'Guía', 'OC', 'Técnico', 'Código', 'Material', 'Cantidad', 'Unidad'])
    for fila in filas:
        base = [fila.fecha.strftime('%d/%m/%Y')]
        if pestana in ('bandeja', 'liquidado'):
            base += [fila.tipo_mtto, fila.site, fila.tecnico_nombre, fila.tecnico_documento]
        elif pestana == 'requerimiento':
            base += [fila.tipo_mtto, fila.site, fila.tecnico_nombre, fila.tecnico_documento]
        else:
            base += [fila.guia, fila.oc, fila.tecnico_nombre]
        base += [fila.material_codigo, fila.material_descripcion, fila.cantidad, fila.unidad]
        if pestana in ('bandeja', 'liquidado', 'requerimiento'):
            base += [fila.estado]
        if pestana in ('bandeja', 'liquidado'):
            base += [fila.validado_por,
                     fila.validado_en.strftime('%d/%m/%Y %H:%M') if fila.validado_en else '']
        escritor.writerow(base)
    contenido = '\ufeff' + salida.getvalue()
    nombre = f'material_{pestana}_{ahora_peru().strftime("%Y%m%d")}.csv'
    return Response(contenido, mimetype='text/csv',
                    headers={'Content-Disposition': f'attachment; filename="{nombre}"'})


@bp.get('/api/material/foto/<int:rid>')
@login_required
def foto(rid):
    _acceso()
    fila = db.session.get(MaterialMovimiento, rid)
    if not fila or not fila.foto:
        abort(404)
    try:
        contenido = mat.leer_foto(fila.foto)
    except Exception:
        abort(404)
    return Response(contenido, mimetype='image/jpeg',
                    headers={'Cache-Control': 'private, max-age=3600', 'X-Content-Type-Options': 'nosniff'})


@bp.get('/api/material/catalogo')
@login_required
def api_catalogo():
    _acceso()
    consulta = request.args.get('q', '').strip().casefold()[:80]
    lista = mat.catalogo()
    if consulta:
        lista = [m for m in lista
                 if consulta in m['descripcion'].casefold() or consulta in m['codigo'].casefold()]
    return jsonify(materiales=lista[:80])


@bp.get('/api/material/sites')
@login_required
def api_sites():
    _acceso()
    consulta = request.args.get('q', '').strip()[:100]
    from services.cotizacion_ficha import sitios
    from services.recursos_flm import familia

    proyecto = request.args.get('proyecto', '').strip()
    try:
        lista = sitios(consulta, proyecto=familia(proyecto) or proyecto, limite=500)
    except Exception:
        current_app.logger.warning('No se pudieron sugerir sites para Material', exc_info=True)
        lista = []
    nombres = []
    for item in lista:
        nombre = str(item.get('site_name') or '').strip()
        if nombre and nombre not in nombres:
            nombres.append(nombre)
    return jsonify(sitios=nombres[:500])


@bp.get('/api/material/tickets')
@login_required
def api_tickets():
    _acceso()
    proyecto = request.args.get('proyecto', '').strip()[:40]
    site = request.args.get('site', '').strip()[:200]
    consulta = request.args.get('q', '').strip()[:60]
    return jsonify(tickets=mat.tickets(proyecto, site=site, consulta=consulta))


# ── Vista previa de Nucleus Mobile (solo para revisar cambios) ─────────────

PANTALLAS_MOVIL = (
    ('inicio', 'Inicio', 'fa-house'),
    ('material', 'Material', 'fa-boxes-stacked'),
    ('caja', 'Caja Chica', 'fa-cash-register'),
    ('asistencia', 'Asistencia', 'fa-user-check'),
    ('abastecimiento', 'Abastecimiento', 'fa-gas-pump'),
    ('acceso', 'Acceso', 'fa-right-to-bracket'),
)


@bp.get('/mobile-preview/')
@login_required
def vista_movil():
    _acceso()
    pantalla = request.args.get('pantalla') or 'inicio'
    if pantalla not in {clave for clave, _, _ in PANTALLAS_MOVIL}:
        pantalla = 'inicio'
    return render_template('mobile_preview.html', pantalla=pantalla, pantallas=PANTALLAS_MOVIL,
                           proyectos_list=get_menu_proyectos(session.get('user_id'), session.get('rol')))


@bp.get('/mobile-preview/pantalla/<nombre>')
@login_required
def vista_movil_pantalla(nombre):
    _acceso()
    hoy = ahora_peru().date().isoformat()
    if nombre == 'material':
        return render_template(
            'material_movil.html',
            tecnico={'nombre': 'Técnico de ejemplo', 'documento': '45212345', 'proyecto': 'ENTEL'},
            catalogo=mat.catalogo(), csrf='preview', hoy=hoy, registrados=[],
        )
    if nombre == 'caja':
        return render_template('caja_chica_inicio_tecnico.html', prueba=True)
    if nombre == 'asistencia':
        return render_template('asistencia_movil.html', prueba=True, continuar_solicitud=False, rechazo=None)
    if nombre == 'abastecimiento':
        return render_template('abastecimiento_mobile.html', prueba=True,
                               ruta='abastecimiento.prueba_tecnico',
                               persona={'nombre': 'Técnico', 'proyecto': 'ENTEL'},
                               csrf='preview', pedidos=[], detalle=None, saldo=None, qr=None)
    if nombre == 'acceso':
        return render_template('form_pruebas.html', autenticado=False, debe_cambiar=False, avisos_movil=[],
                               qr_abastecimiento=False, mostrar_abastecimiento=False,
                               catalogo_gastos=[], bancos=[])
    return render_template(
        'abastecimiento_prueba_inicio.html',
        persona={'nombre': 'Técnico'}, proyecto='ENTEL',
        qr_abastecimiento=False, mostrar_abastecimiento=True,
        autenticado=True, debe_cambiar=False,
    )


# ── Nucleus Mobile ──────────────────────────────────────────────────────────

def _tecnico_movil():
    from services import formularios_prueba as piloto
    documento = session.get('form_documento', '')
    if not documento or session.get('form_debe_cambiar'):
        return None
    persona = piloto.buscar_personal(documento)
    if not persona or persona['id'] != session.get('form_personal_id'):
        return None
    return persona


@bp.get('/mobile/material')
def pantalla_movil():
    tecnico = _tecnico_movil()
    if not tecnico:
        return redirect(url_for('form_pruebas.inicio'))
    from blueprints.formularios_prueba import csrf
    from services.asistencia_movil import ficha

    return render_template(
        'material_movil.html', tecnico=ficha(tecnico), catalogo=mat.catalogo(),
        csrf=csrf(), hoy=ahora_peru().date().isoformat(),
        registrados=[mat.a_dict(f) for f in MaterialMovimiento.query.filter_by(
            tipo='LIQUIDACION', tecnico_documento=tecnico['documento'])
            .order_by(MaterialMovimiento.id.desc()).limit(20).all()],
    )


@bp.post('/mobile/material')
def guardar_movil():
    from blueprints.formularios_prueba import comprobar_csrf

    tecnico = _tecnico_movil()
    if not tecnico:
        return jsonify(error='Tu sesión venció. Vuelve a ingresar.'), 401
    comprobar_csrf()
    crudo = request.form.get('items')
    try:
        items = json.loads(crudo) if crudo else []
    except (TypeError, ValueError):
        items = []
    if not isinstance(items, list) or not items:
        # Compatibilidad con el envío de un solo material.
        items = [{'material': request.form.get('material'), 'cantidad': request.form.get('cantidad')}]
    if len(items) > 30:
        return jsonify(error='Puedes agregar hasta 30 materiales por envío.'), 400
    comunes = request.form.to_dict()
    registros = []
    for n, item in enumerate(items):
        if not isinstance(item, dict):
            return jsonify(error='Revisa los materiales enviados.'), 400
        datos = {**comunes, 'material': item.get('material'), 'cantidad': item.get('cantidad')}
        archivo = request.files.get('foto_%d' % n) or (request.files.get('foto') if len(items) == 1 else None)
        try:
            fila = mat.registrar('LIQUIDACION', tecnico, datos, archivo, creado_por=tecnico['nombre'])
        except ValueError as exc:
            db.session.rollback()
            return jsonify(error=str(exc), registros=registros), 400
        registros.append(mat.a_dict(fila))
    return jsonify(success=True, registros=registros,
                   fotos=[url_for('material.foto_movil', rid=r['id']) for r in registros])


@bp.get('/mobile/material/sites')
def api_sites_movil():
    tecnico = _tecnico_movil()
    if not tecnico:
        return jsonify(sitios=[]), 401
    consulta = request.args.get('q', '').strip()[:100]
    from services.cotizacion_ficha import sitios
    from services.recursos_flm import familia

    try:
        lista = sitios(consulta, proyecto=familia(tecnico.get('proyecto') or '') or tecnico.get('proyecto') or '',
                       limite=500)
    except Exception:
        current_app.logger.warning('No se pudieron sugerir sites para Material Mobile', exc_info=True)
        lista = []
    nombres = []
    for item in lista:
        nombre = str(item.get('site_name') or '').strip()
        if nombre and nombre not in nombres:
            nombres.append(nombre)
    return jsonify(sitios=nombres[:500])


@bp.get('/mobile/material/tickets')
def api_tickets_movil():
    tecnico = _tecnico_movil()
    if not tecnico:
        return jsonify(tickets=[]), 401
    site = request.args.get('site', '').strip()[:200]
    consulta = request.args.get('q', '').strip()[:60]
    return jsonify(tickets=mat.tickets(tecnico.get('proyecto') or '', site=site, consulta=consulta))


@bp.get('/mobile/material/foto/<int:rid>')
def foto_movil(rid):
    fila = db.session.get(MaterialMovimiento, rid)
    if not fila or not fila.foto:
        abort(404)
    tecnico = _tecnico_movil()
    if not (tecnico and fila.tecnico_documento == tecnico['documento']):
        if not session.get('user_id'):
            abort(404)
        _acceso()
    try:
        contenido = mat.leer_foto(fila.foto)
    except Exception:
        abort(404)
    return Response(contenido, mimetype='image/jpeg',
                    headers={'Cache-Control': 'private, max-age=3600', 'X-Content-Type-Options': 'nosniff'})
