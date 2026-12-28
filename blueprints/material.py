"""Módulo Material: catálogo MP, bandeja de liquidaciones, liquidados y stock."""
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
    ('stock', 'Stock', 'fa-warehouse'),
    ('entregas', 'Entregas', 'fa-people-carry-box'),
    ('pedidos', 'Pedidos', 'fa-clipboard-list'),
)
TIPOS = {
    'bandeja': ('LIQUIDACION', 'BANDEJA'),
    'liquidado': ('LIQUIDACION', 'LIQUIDADO'),
    'stock': ('INGRESO', None),
    'entregas': ('ENTREGA', None),
    'pedidos': ('PEDIDO', None),
}
COLUMNAS = {
    'bandeja': [('fecha', 'Fecha', 'fecha'), ('tipo_mtto', 'CM / PM', 'texto'),
                ('site', 'Site', 'texto'), ('tecnico', 'Técnico', 'texto'),
                ('codigo', 'Código', 'texto'), ('descripcion', 'Material', 'texto'),
                ('cantidad', 'Cantidad', 'numero')],
    'liquidado': [('fecha', 'Fecha', 'fecha'), ('tipo_mtto', 'CM / PM', 'texto'),
                  ('site', 'Site', 'texto'), ('tecnico', 'Técnico', 'texto'),
                  ('codigo', 'Código', 'texto'), ('descripcion', 'Material', 'texto'),
                  ('cantidad', 'Cantidad', 'numero'),
                  ('validado', 'Validado', 'texto')],
    'stock': [('codigo', 'Código', 'texto'), ('descripcion', 'Material', 'texto'),
              ('unidad', 'Unidad', 'texto'), ('ingresado', 'Ingresado', 'numero'),
              ('entregado', 'Entregado', 'numero'), ('disponible', 'Disponible', 'numero'),
              ('registrado_por', 'Registrado por', 'texto')],
    'entregas': [('tecnico', 'Técnico', 'texto'), ('codigo', 'Código', 'texto'),
                 ('descripcion', 'Material', 'texto'), ('unidad', 'Unidad', 'texto'),
                 ('entregado', 'Entregado', 'numero'), ('en_bandeja', 'En bandeja', 'numero'),
                 ('liquidado', 'Liquidado', 'numero'), ('disponible', 'Disponible', 'numero')],
    'pedidos': [('fecha', 'Fecha', 'fecha'), ('tecnico', 'Técnico', 'texto'),
                ('site', 'Site', 'texto'), ('codigo', 'Código', 'texto'),
                ('descripcion', 'Material', 'texto'), ('cantidad', 'Cantidad', 'numero'),
                ('estado', 'Estado', 'texto'), ('nota', 'Nota', 'texto')],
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


def _filas_stock(consulta=''):
    filas = mat.stock_almacen()
    texto = str(consulta or '').strip().casefold()
    if texto:
        filas = [f for f in filas if texto in ' '.join(str(f.get(k, '')) for k in
                 ('codigo', 'descripcion', 'unidad', 'registrado_por')).casefold()]
    return filas


def _filas_entregas(consulta=''):
    filas = mat.stock_tecnico()
    texto = str(consulta or '').strip().casefold()
    if texto:
        filas = [f for f in filas if texto in ' '.join(str(f.get(k, '')) for k in
                 ('tecnico_nombre', 'tecnico_documento', 'codigo', 'descripcion', 'unidad')).casefold()]
    return filas


def _cuentas():
    """Registros e ítems (suma de cantidades) por pestaña."""
    cuentas, totales = {}, {}
    for clave in ('bandeja', 'liquidado'):
        tipo, estado = TIPOS[clave]
        consulta = db.session.query(
            func.count(MaterialMovimiento.id),
            func.coalesce(func.sum(MaterialMovimiento.cantidad), 0),
        ).filter(MaterialMovimiento.tipo == tipo, MaterialMovimiento.estado == estado)
        registros, cantidad = consulta.one()
        cuentas[clave] = registros or 0
        totales[clave] = float(cantidad or 0)
    stock = mat.stock_almacen()
    cuentas['stock'] = sum(1 for s in stock if (s['disponible'] or 0) > 0)
    totales['stock'] = round(sum(s['disponible'] for s in stock), 3)
    mini = mat.stock_tecnico()
    cuentas['entregas'] = len({(m['tecnico_documento'], m['tecnico_nombre']) for m in mini if (m['entregado'] or 0) > 0})
    totales['entregas'] = round(sum(m['disponible'] for m in mini), 3)
    registros, cantidad = db.session.query(
        func.count(MaterialMovimiento.id),
        func.coalesce(func.sum(MaterialMovimiento.cantidad), 0),
    ).filter(MaterialMovimiento.tipo == 'PEDIDO', MaterialMovimiento.estado == 'PENDIENTE').one()
    cuentas['pedidos'] = registros or 0
    totales['pedidos'] = float(cantidad or 0)
    return cuentas, totales


@bp.get('/material/')
@login_required
def pagina():
    _acceso()
    pestana = _pestana(request.args.get('tab'))
    consulta = request.args.get('q', '').strip()[:100]
    if pestana == 'stock':
        movimientos = _filas_stock(consulta)[:500]
    elif pestana == 'entregas':
        movimientos = _filas_entregas(consulta)[:500]
    else:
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
        stock_actual={s['codigo']: s['disponible'] for s in mat.stock_almacen()},
        liquidar_sin_stock=mat.permitir_liquidar_sin_stock(),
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
    pestanas_destino = {'liquidacion': 'bandeja', 'stock': 'stock', 'ingreso': 'stock',
                        'declarar': 'bandeja', 'entrega': 'entregas'}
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
        if accion not in ('liquidacion', 'stock', 'ingreso', 'entrega'):
            raise ValueError('Acción no válida.')
        if accion == 'entrega':
            tecnico = _tecnico_formulario()
            if not tecnico:
                raise ValueError('Selecciona al técnico de la lista.')
            crudo = request.form.get('materiales')
            try:
                lista = json.loads(crudo) if crudo else []
            except (TypeError, ValueError):
                raise ValueError('Revisa los materiales ingresados.') from None
            items = mat.preparar_items(lista)
            mat.validar_stock_almacen(items)
            grupo = 'ENT-' + secrets.token_hex(6).upper()
            guardadas = []
            nota = str(request.form.get('nota') or '').strip()
            for material, cantidad in items:
                datos = {**request.form.to_dict(), 'material': material['codigo'],
                         'cantidad': '%g' % cantidad, 'grupo': grupo, 'nota': nota}
                guardadas.append(mat.registrar('ENTREGA', tecnico, datos, None,
                                               creado_por=session.get('username') or '', commit=False))
            db.session.commit()
            return redirect(url_for('material.pagina', tab='entregas', aviso=(
                f"Material asignado a {tecnico['nombre']}: {len(guardadas)} material(es).")))
        if accion in ('stock', 'ingreso'):
            # Stock: uno o más materiales por guía; sin asignación a técnicos.
            guia = str(request.form.get('guia') or '').strip()
            if not guia:
                raise ValueError('Escribe la guía.')
            try:
                total_form = float(str(request.form.get('total_guia') or '').replace(',', '.'))
            except ValueError:
                total_form = 0.0
            foto_nombre = ''
            archivo = request.files.get('foto')
            if archivo is not None and getattr(archivo, 'filename', ''):
                foto_nombre = mat.guardar_foto(archivo)
            crudo = request.form.get('materiales')
            try:
                materiales = json.loads(crudo) if crudo else []
            except (TypeError, ValueError):
                raise ValueError('Revisa los materiales ingresados.') from None
            if not isinstance(materiales, list) or not materiales:
                material_cod = str(request.form.get('material') or '').strip().upper()
                if not material_cod:
                    raise ValueError('Agrega al menos un material.')
                materiales = [{'material': material_cod, 'cantidad': request.form.get('cantidad')}]
            filas = []
            total_cantidades = 0.0
            vistos = set()
            for item in materiales:
                if not isinstance(item, dict):
                    raise ValueError('Revisa los materiales ingresados.')
                codigo = str(item.get('material') or '').strip().upper()
                if not codigo:
                    continue
                if codigo in vistos:
                    raise ValueError('El material está repetido en la lista.')
                material = mat.material_por_codigo(codigo)
                if not material:
                    raise ValueError('Selecciona un material de la lista.')
                vistos.add(codigo)
                try:
                    cantidad = float(str(item.get('cantidad') or '').replace(',', '.'))
                except ValueError:
                    raise ValueError('Escribe una cantidad válida para %s.' % material['descripcion']) from None
                if not (0 < cantidad <= 100000):
                    raise ValueError('La cantidad de %s debe ser mayor que cero.' % material['descripcion'])
                total_cantidades += cantidad
                filas.append((material, cantidad))
            if not filas:
                raise ValueError('Agrega al menos un material.')
            total_guia = total_form if total_form > 0 else total_cantidades
            if total_guia <= 0:
                raise ValueError('Escribe el total de la guía u OC.')
            if total_guia + 1e-6 < total_cantidades:
                raise ValueError('La cantidad ingresada (%.3g) supera el total de la guía (%.3g).'
                                 % (total_cantidades, total_guia))
            tecnico = _tecnico_formulario(permitir_libre=True) or {
                'documento': '', 'nombre': 'ALMACÉN', 'proyecto': ''}
            guardadas = []
            for material, cantidad in filas:
                datos = {**request.form.to_dict(), 'material': material['codigo'], 'cantidad': cantidad,
                         'total_guia': total_guia, '_foto': foto_nombre, 'accion': 'stock'}
                guardadas.append(mat.registrar('INGRESO', tecnico, datos, None,
                                               creado_por=session.get('username') or '', commit=False))
            db.session.commit()
        else:
            tecnico = _tecnico_formulario()
            if not tecnico:
                raise ValueError('Selecciona al técnico de la lista.')
            fila = mat.registrar(
                'LIQUIDACION', tecnico, request.form.to_dict(), request.files.get('foto'),
                creado_por=session.get('username') or '',
            )
            guardadas = [fila]
    except ValueError as exc:
        db.session.rollback()
        return redirect(url_for('material.pagina', tab=pestana, error=str(exc)))
    destino = 'bandeja' if accion == 'liquidacion' else 'stock'
    primera = guardadas[0]
    if accion in ('stock', 'ingreso'):
        extra = f' ({len(guardadas)} materiales)' if len(guardadas) > 1 else ''
        return redirect(url_for('material.pagina', tab=destino, aviso=(
            f"Stock registrado satisfactoriamente: {primera.material_codigo} · "
            f"{primera.material_descripcion} ({primera.cantidad:g} {primera.unidad}){extra}.")))
    return redirect(url_for('material.pagina', tab=destino, aviso=(
        f"Liquidación registrada satisfactoriamente: {primera.material_codigo} · "
        f"{primera.material_descripcion} ({primera.cantidad:g} {primera.unidad}).")))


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


@bp.post('/material/rechazar')
@login_required
def rechazar():
    _acceso()
    if not _puede_gestionar():
        abort(403)
    _comprobar_csrf()
    try:
        total = mat.rechazar(_ids(), session.get('username') or '', request.form.get('motivo', ''))
    except ValueError as exc:
        return redirect(url_for('material.pagina', tab='bandeja', error=str(exc)))
    return redirect(url_for('material.pagina', tab='bandeja', aviso=f'{total} material(es) rechazado(s).'))


@bp.post('/material/ingreso/<int:rid>/eliminar')
@login_required
def eliminar_ingreso(rid):
    _acceso()
    if not _puede_gestionar():
        abort(403)
    _comprobar_csrf()
    fila = db.session.get(MaterialMovimiento, rid)
    if not fila or fila.tipo != 'INGRESO':
        return redirect(url_for('material.pagina', tab='stock', error='El ingreso no existe.'))
    codigo = fila.material_codigo
    try:
        mat.eliminar_ingreso(fila)
    except ValueError as exc:
        db.session.rollback()
        return redirect(url_for('material.pagina', tab='stock', error=str(exc)))
    return redirect(url_for('material.pagina', tab='stock', aviso=f'Ingreso eliminado: {codigo}.'))


@bp.post('/material/pedido/entregar')
@login_required
def entregar_pedido():
    _acceso()
    if not _puede_gestionar():
        abort(403)
    _comprobar_csrf()
    try:
        total = mat.entregar_pedidos(_ids(), session.get('username') or '')
    except ValueError as exc:
        db.session.rollback()
        return redirect(url_for('material.pagina', tab='pedidos', error=str(exc)))
    return redirect(url_for('material.pagina', tab='entregas', aviso=(
        f'{total} material(es) del pedido pasaron a Entregas y al mini-stock del técnico.')))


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


@bp.get('/material/exportar')
@login_required
def exportar():
    _acceso()
    pestana = _pestana(request.args.get('tab'))
    consulta = request.args.get('q', '').strip()[:100]
    salida = io.StringIO()
    escritor = csv.writer(salida, delimiter=';')
    if pestana == 'stock':
        filas = _filas_stock(consulta)
        escritor.writerow(['Código', 'Material', 'Unidad', 'Ingresado', 'Entregado',
                           'En bandeja', 'Liquidado', 'Disponible', 'Registrado por'])
        for f in filas:
            escritor.writerow([f['codigo'], f['descripcion'], f['unidad'], f['ingresado'],
                               f['entregado'], f['en_bandeja'], f['liquidado'],
                               f['disponible'], f['registrado_por']])
    elif pestana == 'entregas':
        filas = _filas_entregas(consulta)
        escritor.writerow(['Técnico', 'Documento', 'Código', 'Material', 'Unidad',
                           'Entregado', 'En bandeja', 'Liquidado', 'Disponible'])
        for f in filas:
            escritor.writerow([f['tecnico_nombre'], f['tecnico_documento'], f['codigo'],
                               f['descripcion'], f['unidad'], f['entregado'], f['en_bandeja'],
                               f['liquidado'], f['disponible']])
    else:
        filas = _consulta(pestana, consulta).all()
        if pestana in ('bandeja', 'liquidado'):
            escritor.writerow(['Fecha', 'CM/PM', 'Site', 'Técnico', 'Documento', 'Código', 'Material',
                               'Cantidad', 'Unidad', 'Estado', 'Validado por', 'Validado en', 'Nota'])
        else:
            escritor.writerow(['Fecha', 'Técnico', 'Documento', 'Site', 'Ticket', 'Código', 'Material',
                               'Cantidad', 'Unidad', 'Estado', 'Nota'])
        for fila in filas:
            base = [fila.fecha.strftime('%d/%m/%Y')]
            if pestana in ('bandeja', 'liquidado'):
                base += [fila.tipo_mtto, fila.site, fila.tecnico_nombre, fila.tecnico_documento]
            else:
                base += [fila.tecnico_nombre, fila.tecnico_documento, fila.site, fila.ticket]
            base += [fila.material_codigo, fila.material_descripcion, fila.cantidad, fila.unidad]
            if pestana in ('bandeja', 'liquidado'):
                base += [fila.estado, fila.validado_por,
                         fila.validado_en.strftime('%d/%m/%Y %H:%M') if fila.validado_en else '',
                         fila.nota or '']
            else:
                base += [fila.estado, fila.nota or '']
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


@bp.get('/api/material/detalle/<int:rid>')
@login_required
def api_detalle(rid):
    _acceso()
    fila = db.session.get(MaterialMovimiento, rid)
    if not fila:
        abort(404)
    grupo = str(fila.grupo or '').strip()
    if fila.tipo == 'LIQUIDACION' and grupo:
        filas = (MaterialMovimiento.query
                 .filter_by(tipo='LIQUIDACION', estado=fila.estado, grupo=grupo)
                 .order_by(MaterialMovimiento.id).all())
    else:
        filas = [fila]
    materiales = [{
        'id': m.id,
        'codigo': m.material_codigo,
        'material': m.material_descripcion,
        'unidad': m.unidad,
        'cantidad': '%g' % (m.cantidad or 0),
        'foto': url_for('material.foto', rid=m.id) if m.foto else '',
    } for m in filas]
    return jsonify(registro={
        'id': fila.id,
        'ids': [m.id for m in filas],
        'grupo': grupo,
        'fecha': fila.fecha.strftime('%d/%m/%Y'),
        'tipo_mtto': fila.tipo_mtto,
        'site': fila.site,
        'tecnico': fila.tecnico_nombre,
        'documento': fila.tecnico_documento,
        'ticket': fila.ticket or '',
        'estado': fila.estado,
        'nota': fila.nota or '',
        'materiales': materiales,
    })


@bp.get('/api/material/ingresos/<path:codigo>')
@login_required
def api_ingresos(codigo):
    _acceso()
    buscado = str(codigo or '').strip()
    filas = (MaterialMovimiento.query
             .filter(MaterialMovimiento.tipo == 'INGRESO',
                     func.upper(MaterialMovimiento.material_codigo) == buscado.upper())
             .order_by(MaterialMovimiento.fecha.desc(), MaterialMovimiento.id.desc()).all())
    salida = [{
        'id': f.id,
        'fecha': f.fecha.isoformat(),
        'fecha_texto': f.fecha.strftime('%d/%m/%Y'),
        'guia': f.guia or '',
        'oc': f.oc or '',
        'cantidad': '%g' % (f.cantidad or 0),
        'unidad': f.unidad or '',
        'descripcion': f.material_descripcion or '',
        'codigo': f.material_codigo or '',
        'creado_por': f.creado_por or '',
        'creado_en': f.creado_en.strftime('%d/%m/%Y %H:%M') if f.creado_en else '',
        'foto': url_for('material.foto', rid=f.id) if f.foto else '',
    } for f in filas]
    actual = next((s for s in mat.stock_almacen()
                   if str(s['codigo']).upper() == buscado.upper()), None)
    return jsonify(ingresos=salida, resumen=actual or {})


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


@bp.get('/api/material/stock-saldo')
@login_required
def api_stock_saldo():
    _acceso()
    return jsonify(saldo=mat.saldo_guia(request.args.get('guia', ''), request.args.get('material', '')))


@bp.post('/api/material/liquidacion-sin-stock')
@login_required
def api_liquidacion_sin_stock():
    _acceso()
    if not _puede_gestionar():
        return jsonify(error='Tu rol no permite cambiar esta opción.'), 403
    _comprobar_csrf()
    datos = request.get_json(silent=True) or {}
    activo = datos.get('activo')
    if not isinstance(activo, bool):
        return jsonify(error='Indica si la opción queda activada.'), 400
    try:
        mat.configurar_liquidar_sin_stock(activo)
    except ValueError as exc:
        return jsonify(error=str(exc)), 400
    return jsonify(success=True, activo=mat.permitir_liquidar_sin_stock())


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
        tecnico = {'nombre': 'Técnico de ejemplo', 'documento': '45212345', 'proyecto': 'ENTEL'}
        vista = request.args.get('vista')
        if vista == 'liquidacion':
            stock_muestra = [{'codigo': 'MAT001', 'descripcion': 'Trapo industrial', 'unidad': 'kg',
                              'tipo': 'Consumible', 'disponible': 25, 'entregado': 25,
                              'en_bandeja': 0, 'liquidado': 0}]
            opciones = [{'codigo': m['codigo'], 'descripcion': m['descripcion'], 'tipo': m['tipo'],
                         'unidad': m['unidad'], 'disponible': 25 if m['codigo'] == 'MAT001' else None,
                         'en_stock': m['codigo'] == 'MAT001'} for m in mat.catalogo()]
            return render_template(
                'material_movil.html',
                tecnico=tecnico, catalogo=mat.catalogo(), csrf='preview', hoy=hoy,
                registrados=[], prueba=True, stock=stock_muestra,
                permitir_sin_stock=True, opciones_material=opciones,
            )
        if vista == 'stock':
            return render_template(
                'material_stock_movil.html', tecnico=tecnico, prueba=True,
                stock=[{
                    'codigo': 'MAT001', 'descripcion': 'Trapo industrial', 'unidad': 'kg',
                    'entregado': 25, 'en_bandeja': 0, 'liquidado': 0, 'disponible': 25,
                }],
                pedidos=[],
            )
        if vista == 'pedido':
            return render_template(
                'material_pedido_movil.html', tecnico=tecnico, catalogo=mat.catalogo(),
                csrf='preview', hoy=hoy, prueba=True, pedidos=[],
            )
        return render_template('material_inicio_movil.html', prueba=True)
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
    return render_template('material_inicio_movil.html', prueba=False)


@bp.get('/mobile/material/liquidacion')
def pantalla_movil_liquidacion():
    tecnico = _tecnico_movil()
    if not tecnico:
        return redirect(url_for('form_pruebas.inicio'))
    from blueprints.formularios_prueba import csrf
    from services.asistencia_movil import ficha

    tecnico_ficha = ficha(tecnico)
    sin_stock = mat.permitir_liquidar_sin_stock()
    stock = [r for r in mat.stock_tecnico(tecnico_ficha['documento']) if r['disponible'] > 0]
    return render_template(
        'material_movil.html', tecnico=tecnico_ficha, catalogo=mat.catalogo(),
        stock=stock, permitir_sin_stock=sin_stock,
        opciones_material=mat.opciones_liquidacion_movil(tecnico_ficha['documento'], sin_stock),
        csrf=csrf(), hoy=ahora_peru().date().isoformat(),
        registrados=[mat.a_dict(f) for f in MaterialMovimiento.query.filter_by(
            tipo='LIQUIDACION', tecnico_documento=tecnico_ficha['documento'])
            .order_by(MaterialMovimiento.id.desc()).limit(20).all()],
    )


@bp.get('/mobile/material/stock')
def pantalla_movil_stock():
    tecnico = _tecnico_movil()
    if not tecnico:
        return redirect(url_for('form_pruebas.inicio'))
    from services.asistencia_movil import ficha

    tecnico_ficha = ficha(tecnico)
    filas = mat.stock_tecnico(tecnico_ficha['documento'])
    pedidos = (MaterialMovimiento.query.filter_by(tipo='PEDIDO',
               tecnico_documento=tecnico_ficha['documento'])
               .order_by(MaterialMovimiento.id.desc()).limit(20).all())
    return render_template(
        'material_stock_movil.html', tecnico=tecnico_ficha, prueba=False,
        stock=[r for r in filas if (r['entregado'] or 0) > 0],
        pedidos=[mat.a_dict(f) for f in pedidos],
    )


@bp.get('/mobile/material/pedido')
def pantalla_movil_pedido():
    tecnico = _tecnico_movil()
    if not tecnico:
        return redirect(url_for('form_pruebas.inicio'))
    from blueprints.formularios_prueba import csrf
    from services.asistencia_movil import ficha

    tecnico_ficha = ficha(tecnico)
    pedidos = (MaterialMovimiento.query.filter_by(tipo='PEDIDO',
               tecnico_documento=tecnico_ficha['documento'])
               .order_by(MaterialMovimiento.id.desc()).limit(20).all())
    return render_template(
        'material_pedido_movil.html', tecnico=tecnico_ficha, catalogo=mat.catalogo(),
        csrf=csrf(), hoy=ahora_peru().date().isoformat(),
        pedidos=[mat.a_dict(f) for f in pedidos],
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
    try:
        preparados = mat.preparar_items(items)
        mat.validar_stock_tecnico(tecnico['documento'], preparados,
                                 permitir_sin_stock=mat.permitir_liquidar_sin_stock())
    except ValueError as exc:
        return jsonify(error=str(exc)), 400
    comunes = request.form.to_dict()
    grupo = 'LIQ-' + secrets.token_hex(8).upper()
    registros = []
    try:
        for n, (material, cantidad) in enumerate(preparados):
            datos = {**comunes, 'material': material['codigo'], 'cantidad': '%g' % cantidad, 'grupo': grupo}
            archivo = request.files.get('foto_%d' % n) or (request.files.get('foto') if len(preparados) == 1 else None)
            if archivo is None or not getattr(archivo, 'filename', ''):
                raise ValueError('Adjunta la foto de %s.' % material['descripcion'])
            fila = mat.registrar('LIQUIDACION', tecnico, datos, archivo,
                                 creado_por=tecnico['nombre'], commit=False)
            registros.append(mat.a_dict(fila))
        db.session.commit()
    except ValueError as exc:
        db.session.rollback()
        return jsonify(error=str(exc)), 400
    return jsonify(success=True, registros=registros,
                   fotos=[url_for('material.foto_movil', rid=r['id']) for r in registros])


@bp.post('/mobile/material/pedido')
def guardar_pedido_movil():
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
        return jsonify(error='Agrega al menos un material.'), 400
    if len(items) > 30:
        return jsonify(error='Puedes agregar hasta 30 materiales por pedido.'), 400
    try:
        preparados = mat.preparar_items(items)
    except ValueError as exc:
        return jsonify(error=str(exc)), 400
    comunes = request.form.to_dict()
    grupo = 'PED-' + secrets.token_hex(8).upper()
    registros = []
    try:
        for material, cantidad in preparados:
            datos = {**comunes, 'material': material['codigo'], 'cantidad': '%g' % cantidad, 'grupo': grupo}
            fila = mat.registrar('PEDIDO', tecnico, datos, None,
                                 creado_por=tecnico['nombre'], commit=False)
            registros.append(mat.a_dict(fila))
        db.session.commit()
    except ValueError as exc:
        db.session.rollback()
        return jsonify(error=str(exc)), 400
    return jsonify(success=True, registros=registros)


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
                       limite=200)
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
