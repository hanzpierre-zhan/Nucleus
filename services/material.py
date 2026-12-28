"""Material: catálogo MP y movimientos de liquidación / ingreso."""
import io
import json
import os
import re
import uuid

from flask import current_app
from PIL import Image, ImageOps

from db import db
from models import AppConfig, MaterialMovimiento, NucleusData, Proyecto
from services.formularios_prueba import valor
from services.utilidades import ahora_peru

CLAVE_LIQUIDAR_SIN_STOCK = 'material_liquidar_sin_stock'


def _proyecto():
    return Proyecto.query.filter_by(nombre='Material').first()


def permitir_liquidar_sin_stock():
    """Interruptor de la tuerca Material; activado por defecto."""
    proyecto = _proyecto()
    if not proyecto:
        return True
    config = AppConfig.query.filter_by(proyecto_id=proyecto.id, clave=CLAVE_LIQUIDAR_SIN_STOCK).first()
    return True if config is None else str(config.valor or '').strip() != '0'


def configurar_liquidar_sin_stock(activo):
    proyecto = _proyecto()
    if not proyecto:
        raise ValueError('El módulo Material no está configurado.')
    config = AppConfig.query.filter_by(proyecto_id=proyecto.id, clave=CLAVE_LIQUIDAR_SIN_STOCK).first()
    if config is None:
        config = AppConfig(proyecto_id=proyecto.id, clave=CLAVE_LIQUIDAR_SIN_STOCK, valor='0')
        db.session.add(config)
    config.valor = '1' if activo else '0'
    db.session.commit()
    return bool(activo)


def catalogo():
    """Materiales declarados en el módulo Material, ordenados por descripción."""
    proyecto = _proyecto()
    if not proyecto:
        return []
    resultado = []
    for fila in NucleusData.query.filter_by(proyecto_id=proyecto.id):
        try:
            datos = json.loads(fila.data_json or '{}')
        except ValueError:
            continue
        codigo = str(datos.get('COD_MATERIAL') or fila.key_value or '').strip()
        descripcion = str(datos.get('DESCRIPCION_MATERIAL') or '').strip()
        if not codigo or not descripcion:
            continue
        resultado.append({
            'id': fila.id,
            'codigo': codigo,
            'descripcion': descripcion,
            'tipo': str(datos.get('TIPO') or '').strip(),
            'unidad': str(datos.get('UM') or '').strip() or 'UND',
            'proyecto': str(datos.get('PROYECTO') or '').strip(),
        })
    resultado.sort(key=lambda m: (m['descripcion'].casefold(), m['codigo']))
    return resultado


def material_por_codigo(codigo):
    buscado = str(codigo or '').strip().upper()
    return next((m for m in catalogo() if m['codigo'].upper() == buscado), None)


def siguiente_codigo():
    numeros = []
    proyecto = _proyecto()
    if not proyecto:
        return 'MAT001'
    for fila in NucleusData.query.filter_by(proyecto_id=proyecto.id).with_entities(NucleusData.key_value):
        coincidencia = re.fullmatch(r'MAT(\d+)', str(fila.key_value or '').strip().upper())
        if coincidencia:
            numeros.append(int(coincidencia.group(1)))
    return 'MAT%03d' % ((max(numeros) + 1) if numeros else 1)


def tecnicos():
    """Personal ACTIVO de Dataper para elegir en los formularios de gestión."""
    proyecto = Proyecto.query.filter_by(nombre='Dataper').first()
    if not proyecto:
        return []
    lista = []
    for fila in NucleusData.query.filter_by(proyecto_id=proyecto.id):
        try:
            datos = json.loads(fila.data_json or '{}')
        except ValueError:
            continue
        if str(valor(datos, 'ESTADO') or '').strip().upper() != 'ACTIVO':
            continue
        nombre = str(valor(datos, 'TECNICO') or '').strip()
        documento = str(valor(datos, 'DOCUMENTO') or fila.key_value or '').strip()
        if not nombre:
            continue
        lista.append({'documento': documento, 'nombre': nombre,
                      'proyecto': str(valor(datos, 'PROYECTO') or '').strip(),
                      'supervisor': str(valor(datos, 'SUPERVISOR') or '').strip(),
                      'cargo': str(valor(datos, 'CARGO') or '').strip(),
                      'departamento': str(valor(datos, 'DEPARTAMENTO') or '').strip()})
    lista.sort(key=lambda t: t['nombre'].casefold())
    return lista


def tickets(proyecto='', site='', consulta=''):
    """Números de WO (CM / PM / PLM) del proyecto FLM, los más recientes primero."""
    familia = str(proyecto or '').strip().upper().replace('FLM - ', '').strip()
    if not familia:
        return []
    fila_proyecto = Proyecto.query.filter_by(nombre='FLM - ' + familia).first()
    if not fila_proyecto:
        return []
    buscado = str(consulta or '').strip().upper()
    sitio = str(site or '').strip().upper()
    vistos, resultado = set(), []
    for fila in (NucleusData.query.filter_by(proyecto_id=fila_proyecto.id)
                 .order_by(NucleusData.id.desc()).limit(800)):
        try:
            datos = json.loads(fila.data_json or '{}')
        except ValueError:
            continue
        numero = str(datos.get('Número de WO') or datos.get('Ticket ID')
                     or datos.get('Task ID(create)') or '').strip()
        if not numero or numero.upper() in vistos:
            continue
        if buscado and buscado not in numero.upper():
            continue
        if sitio:
            codigo = str(datos.get('Código Site') or '').strip().upper()
            nombre = str(datos.get('Nombre de Site') or '').strip().upper()
            if sitio not in (codigo, nombre) and sitio not in nombre:
                continue
        vistos.add(numero.upper())
        resultado.append(numero)
        if len(resultado) >= 200:
            break
    return resultado


def sugerencias_tecnicos():
    """Nombres para el ingreso de almacén: técnicos de Dataper y usuarios del sistema."""
    nombres, vistos = [], set()
    for tecnico in tecnicos():
        clave = tecnico['nombre'].casefold()
        if clave not in vistos:
            vistos.add(clave)
            nombres.append(tecnico['nombre'])
    from models import Usuario
    for usuario in Usuario.query.order_by(Usuario.username).all():
        nombre = str(usuario.nombre or usuario.username or '').strip()
        if nombre and nombre.casefold() not in vistos:
            vistos.add(nombre.casefold())
            nombres.append(nombre)
    nombres.sort(key=str.casefold)
    return nombres


def _cantidad(valor_cantidad):
    texto = str(valor_cantidad or '').strip().replace(',', '.')
    try:
        cantidad = float(texto)
    except ValueError:
        raise ValueError('Escribe una cantidad válida.') from None
    if not (0 < cantidad <= 100000):
        raise ValueError('La cantidad debe ser mayor que cero.')
    return round(cantidad, 3)


def _fecha(valor_fecha, por_defecto=None):
    texto = str(valor_fecha or '').strip()
    if not texto:
        if por_defecto:
            return por_defecto
        raise ValueError('Selecciona la fecha.')
    from datetime import datetime
    try:
        return datetime.strptime(texto, '%Y-%m-%d').date()
    except ValueError:
        raise ValueError('La fecha no es válida.') from None


def _foto(archivo):
    if archivo is None or not archivo.filename:
        raise ValueError('Adjunta la foto del material.')
    contenido = archivo.read(20 * 1024 * 1024 + 1)
    if not contenido:
        raise ValueError('Adjunta la foto del material.')
    if len(contenido) > 20 * 1024 * 1024:
        raise ValueError('La foto debe pesar como máximo 20 MB.')
    try:
        with Image.open(io.BytesIO(contenido)) as imagen:
            imagen = ImageOps.exif_transpose(imagen).convert('RGB')
            imagen.thumbnail((1600, 1600))
    except Exception:
        raise ValueError('La foto no se pudo abrir. Vuelve a tomarla.') from None
    salida = io.BytesIO()
    imagen.save(salida, 'JPEG', quality=84, optimize=True)
    salida.seek(0)
    nombre = '%s/%s.jpg' % (ahora_peru().strftime('%Y-%m'), uuid.uuid4().hex)
    _guardar(nombre, salida)
    return nombre


def _guardar(nombre, salida):
    from services.apoyo import b2_cliente, disco_efimero_sin_b2, evidencia_usa_b2
    if disco_efimero_sin_b2():
        raise ValueError('El almacenamiento de fotos no está configurado. Avisa al administrador.')
    if evidencia_usa_b2():
        b2_cliente().upload_fileobj(salida, current_app.config['B2_BUCKET'], 'material/' + nombre)
        return
    ruta = os.path.join(current_app.config['EVIDENCIA_DIR'], 'material', nombre)
    os.makedirs(os.path.dirname(ruta), exist_ok=True)
    with open(ruta, 'wb') as destino:
        destino.write(salida.getvalue())


def leer_foto(nombre):
    if not re.fullmatch(r'\d{4}-\d{2}/[a-f0-9]{32}\.jpg', str(nombre or '')):
        raise FileNotFoundError(nombre)
    from services.apoyo import b2_cliente, evidencia_usa_b2
    if evidencia_usa_b2():
        return b2_cliente().get_object(Bucket=current_app.config['B2_BUCKET'],
                                       Key='material/' + nombre)['Body'].read()
    with open(os.path.join(current_app.config['EVIDENCIA_DIR'], 'material', nombre), 'rb') as origen:
        return origen.read()


def _normalizar_tipo(tipo):
    valor = str(tipo or '').strip().upper()
    return 'PEDIDO' if valor == 'REQUERIMIENTO' else valor


def registrar(tipo, tecnico, datos, archivo=None, creado_por='', commit=True):
    """Guarda una fila de material (un material por registro).

    Tipos: INGRESO (almacén), ENTREGA (almacén → técnico), PEDIDO (técnico pide),
    LIQUIDACION (técnico → Bandeja) o DEVOLUCION (técnico → almacén).
    """
    tipo = _normalizar_tipo(tipo)
    if tipo not in ('LIQUIDACION', 'INGRESO', 'ENTREGA', 'PEDIDO', 'DEVOLUCION'):
        raise ValueError('El tipo de movimiento no es válido.')
    material = material_por_codigo(datos.get('material'))
    if not material:
        raise ValueError('Selecciona un material de la lista.')
    cantidad = _cantidad(datos.get('cantidad'))
    fecha = _fecha(datos.get('fecha'), ahora_peru().date())
    nombre_tecnico = str((tecnico or {}).get('nombre') or '').strip()
    documento = str((tecnico or {}).get('documento') or '').strip()
    if not nombre_tecnico:
        raise ValueError('Selecciona al técnico.')
    estado_por_defecto = {'LIQUIDACION': 'BANDEJA', 'PEDIDO': 'PENDIENTE',
                          'INGRESO': 'REGISTRADO', 'ENTREGA': 'ENTREGADO',
                          'DEVOLUCION': 'DEVUELTO'}[tipo]
    if tipo == 'LIQUIDACION':
        tipo_mtto = str(datos.get('tipo_mtto') or '').strip().upper()
        if tipo_mtto not in ('CM', 'PM'):
            raise ValueError('Indica si el trabajo es CM o PM.')
        site = str(datos.get('site') or '').strip()[:200]
        if not site:
            raise ValueError('Escribe el site.')
        foto = _foto(archivo)
    elif tipo == 'PEDIDO':
        tipo_mtto = ''
        site = str(datos.get('site') or '').strip()[:200]
        foto = ''
    elif tipo == 'INGRESO':
        tipo_mtto = ''
        site = ''
        foto = str(datos.get('_foto') or '') or (
            _foto(archivo) if archivo is not None and getattr(archivo, 'filename', '') else '')
        if not str(datos.get('guia') or '').strip():
            raise ValueError('Escribe la guía.')
        if not str(datos.get('oc') or '').strip():
            raise ValueError('Escribe la OC.')
    else:  # ENTREGA | DEVOLUCION
        tipo_mtto = ''
        site = ''
        foto = ''
    total_guia = 0.0
    if tipo == 'INGRESO':
        try:
            total_guia = float(str(datos.get('total_guia') or 0).replace(',', '.'))
        except ValueError:
            total_guia = 0.0
        if total_guia < cantidad:
            total_guia = cantidad
        total_guia = round(total_guia, 3)
    fila = MaterialMovimiento(
        tipo=tipo, fecha=fecha, proyecto=str((tecnico or {}).get('proyecto') or '').strip()[:40],
        tipo_mtto=tipo_mtto, site=site,
        guia=str(datos.get('guia') or '').strip()[:40], oc=str(datos.get('oc') or '').strip()[:40],
        tecnico_documento=documento[:30], tecnico_nombre=nombre_tecnico[:200],
        material_codigo=material['codigo'][:40], material_descripcion=material['descripcion'][:300],
        unidad=material['unidad'][:40], cantidad=cantidad, total_guia=total_guia,
        ticket=str(datos.get('ticket') or '').strip()[:40],
        grupo=str(datos.get('grupo') or '').strip()[:40],
        foto=foto,
        estado=str(datos.get('estado') or estado_por_defecto)[:20],
        nota=str(datos.get('nota') or '').strip()[:300],
        creado_por=str(creado_por or '')[:100], creado_en=ahora_peru().replace(tzinfo=None),
    )
    db.session.add(fila)
    if commit:
        db.session.commit()
    else:
        db.session.flush()
    return fila


def preparar_items(items):
    """Valida y normaliza una lista [{material, cantidad}] del formulario."""
    if not isinstance(items, list) or not items:
        raise ValueError('Agrega al menos un material.')
    resultado, vistos = [], set()
    for item in items:
        if not isinstance(item, dict):
            raise ValueError('Revisa los materiales enviados.')
        codigo = str(item.get('material') or '').strip().upper()
        material = material_por_codigo(codigo)
        if not material:
            raise ValueError('Selecciona un material de la lista.')
        if codigo in vistos:
            raise ValueError('El material está repetido en la lista.')
        vistos.add(codigo)
        try:
            cantidad = _cantidad(item.get('cantidad'))
        except ValueError:
            raise ValueError('Escribe una cantidad válida para %s.' % material['descripcion']) from None
        resultado.append((material, cantidad))
    return resultado


def stock_almacen():
    """Saldo del almacén por material: ingresado, entregado y disponible."""
    filas = (MaterialMovimiento.query
             .filter(MaterialMovimiento.tipo.in_(('INGRESO', 'ENTREGA', 'LIQUIDACION')))
             .with_entities(MaterialMovimiento.material_codigo, MaterialMovimiento.material_descripcion,
                            MaterialMovimiento.unidad, MaterialMovimiento.tipo, MaterialMovimiento.estado,
                            MaterialMovimiento.cantidad, MaterialMovimiento.creado_por)
             .order_by(MaterialMovimiento.id.asc()).all())
    reg = {}
    for codigo, desc, unidad, tipo, estado, cantidad, creado_por in filas:
        codigo = str(codigo or '').strip()
        if not codigo:
            continue
        d = reg.setdefault(codigo, {
            'codigo': codigo, 'descripcion': str(desc or '').strip(), 'unidad': str(unidad or '').strip(),
            'ingresado': 0.0, 'entregado': 0.0, 'en_bandeja': 0.0, 'liquidado': 0.0,
            'disponible': 0.0, 'registrado_por': ''})
        cantidad = float(cantidad or 0)
        if tipo == 'INGRESO':
            d['ingresado'] += cantidad
            if creado_por:
                d['registrado_por'] = str(creado_por)
        elif tipo == 'ENTREGA':
            d['entregado'] += cantidad
        elif tipo == 'LIQUIDACION' and estado == 'BANDEJA':
            d['en_bandeja'] += cantidad
        elif tipo == 'LIQUIDACION' and estado == 'LIQUIDADO':
            d['liquidado'] += cantidad
    salida = []
    for d in reg.values():
        for campo in ('ingresado', 'entregado', 'en_bandeja', 'liquidado'):
            d[campo] = round(d[campo], 3)
        d['disponible'] = round(max(d['ingresado'] - d['entregado'], 0), 3)
        salida.append(d)
    salida.sort(key=lambda x: (x['descripcion'].casefold(), x['codigo']))
    return salida


def stock_tecnico(documento=None):
    """Mini-stock por técnico y material: entregado, en bandeja, liquidado y disponible."""
    consulta = MaterialMovimiento.query.filter(MaterialMovimiento.tipo.in_(('ENTREGA', 'LIQUIDACION')))
    if documento:
        consulta = consulta.filter(MaterialMovimiento.tecnico_documento == str(documento).strip())
    filas = (consulta.with_entities(
        MaterialMovimiento.tecnico_documento, MaterialMovimiento.tecnico_nombre,
        MaterialMovimiento.material_codigo, MaterialMovimiento.material_descripcion,
        MaterialMovimiento.unidad, MaterialMovimiento.tipo, MaterialMovimiento.estado,
        MaterialMovimiento.cantidad).order_by(MaterialMovimiento.id.asc()).all())
    reg = {}
    for doc, nombre, codigo, desc, unidad, tipo, estado, cantidad in filas:
        codigo = str(codigo or '').strip()
        if not codigo:
            continue
        doc = str(doc or '').strip()
        nombre = str(nombre or '').strip()
        clave = (doc, codigo)
        d = reg.setdefault(clave, {
            'tecnico_documento': doc, 'tecnico_nombre': nombre,
            'codigo': codigo, 'descripcion': str(desc or '').strip(), 'unidad': str(unidad or '').strip(),
            'entregado': 0.0, 'en_bandeja': 0.0, 'liquidado': 0.0, 'disponible': 0.0})
        if nombre:
            d['tecnico_nombre'] = nombre
        cantidad = float(cantidad or 0)
        if tipo == 'ENTREGA':
            d['entregado'] += cantidad
        elif tipo == 'LIQUIDACION' and estado == 'BANDEJA':
            d['en_bandeja'] += cantidad
        elif tipo == 'LIQUIDACION' and estado == 'LIQUIDADO':
            d['liquidado'] += cantidad
    salida = []
    for d in reg.values():
        for campo in ('entregado', 'en_bandeja', 'liquidado'):
            d[campo] = round(d[campo], 3)
        d['disponible'] = round(max(d['entregado'] - d['en_bandeja'] - d['liquidado'], 0), 3)
        salida.append(d)
    salida.sort(key=lambda x: (x['tecnico_nombre'].casefold(), x['descripcion'].casefold(), x['codigo']))
    return salida


def validar_stock_almacen(items):
    """Verifica que el almacén tenga saldo para todos los materiales a entregar."""
    saldos = {r['codigo']: r for r in stock_almacen()}
    for material, cantidad in items:
        fila = saldos.get(material['codigo'])
        disponible = fila['disponible'] if fila else 0
        if cantidad > disponible + 1e-6:
            raise ValueError('Stock insuficiente de %s (disponible: %g %s).'
                             % (material['descripcion'], disponible, material['unidad']))


def validar_stock_tecnico(documento, items, permitir_sin_stock=False):
    """Verifica que el mini-stock del técnico tenga saldo para liquidar.

    Con permitir_sin_stock=True, los materiales sin stock asignado se permiten;
    los que sí tienen saldo disponible conservan su límite.
    """
    saldos = {r['codigo']: r for r in stock_tecnico(documento)}
    for material, cantidad in items:
        fila = saldos.get(material['codigo'])
        disponible = fila['disponible'] if fila else 0
        if permitir_sin_stock and (not fila or disponible <= 0):
            continue
        if cantidad > disponible + 1e-6:
            raise ValueError('No tienes stock suficiente de %s (disponible: %g %s).'
                             % (material['descripcion'], disponible, material['unidad']))


def opciones_liquidacion_movil(documento, permitir_sin_stock=None):
    """Materiales que el técnico puede elegir al liquidar desde el celular."""
    if permitir_sin_stock is None:
        permitir_sin_stock = permitir_liquidar_sin_stock()
    stock = [r for r in stock_tecnico(documento) if (r.get('disponible') or 0) > 0]
    if not permitir_sin_stock:
        return [{'codigo': r['codigo'], 'descripcion': r['descripcion'], 'tipo': '', 'unidad': r['unidad'],
                 'disponible': r['disponible'], 'en_stock': True} for r in stock]
    disponibles = {str(r['codigo']).strip().upper(): r['disponible'] for r in stock}
    salida = []
    for material in catalogo():
        disponible = disponibles.get(str(material['codigo']).strip().upper())
        salida.append({
            'codigo': material['codigo'], 'descripcion': material['descripcion'],
            'tipo': material['tipo'], 'unidad': material['unidad'],
            'disponible': disponible if (disponible or 0) > 0 else None,
            'en_stock': bool(disponible and disponible > 0),
        })
    return salida


def eliminar_ingreso(fila):
    """Elimina un ingreso del almacén si el material todavía no fue entregado."""
    if not fila or fila.tipo != 'INGRESO':
        raise ValueError('El ingreso no existe.')
    actual = next((s for s in stock_almacen() if s['codigo'] == fila.material_codigo), None)
    entregado = float(actual['entregado']) if actual else 0.0
    restante = (float(actual['ingresado']) if actual else 0.0) - float(fila.cantidad or 0)
    if restante + 1e-6 < entregado:
        raise ValueError('No se puede eliminar: de %s ya se entregó %g %s a técnicos.'
                         % (fila.material_descripcion, entregado, fila.unidad or ''))
    db.session.delete(fila)
    db.session.commit()
    return True


def entregar_pedidos(ids, usuario=''):
    """Convierte pedidos pendientes en entregas al técnico (descuenta stock del almacén)."""
    import uuid
    from datetime import datetime
    filas = _filas_con_grupo(ids, 'PEDIDO', 'PENDIENTE')
    if not filas:
        raise ValueError('Los pedidos seleccionados ya no están pendientes.')
    items = preparar_items([{'material': f.material_codigo, 'cantidad': f.cantidad} for f in filas])
    validar_stock_almacen(items)
    ahora = ahora_peru().replace(tzinfo=None)
    grupo = 'ENT-' + uuid.uuid4().hex[:12].upper()
    for f in filas:
        entrega = MaterialMovimiento(
            tipo='ENTREGA', fecha=ahora_peru().date(), proyecto=f.proyecto or '', tipo_mtto='', site='',
            guia='', oc='', tecnico_documento=f.tecnico_documento or '',
            tecnico_nombre=f.tecnico_nombre or '', material_codigo=f.material_codigo,
            material_descripcion=f.material_descripcion, unidad=f.unidad, cantidad=f.cantidad,
            total_guia=0, ticket='', grupo=grupo, foto='', estado='ENTREGADO',
            nota='Entrega de pedido %s' % (f.grupo or ''), creado_por=str(usuario or '')[:100], creado_en=ahora)
        db.session.add(entrega)
        f.estado = 'ENTREGADO'
        f.validado_por = str(usuario or '')[:100]
        f.validado_en = ahora
    db.session.commit()
    return len(filas)


def _filas_con_grupo(ids, tipo, estado):
    """Incluye todos los materiales de la misma liquidación (grupo) al validar/devolver."""
    ids = [int(i) for i in ids if str(i).isdigit()]
    if not ids:
        return []
    filas = MaterialMovimiento.query.filter(
        MaterialMovimiento.id.in_(ids),
        MaterialMovimiento.tipo == tipo,
        MaterialMovimiento.estado == estado,
    ).all()
    grupos = {str(f.grupo or '').strip() for f in filas if str(f.grupo or '').strip()}
    if grupos:
        extras = MaterialMovimiento.query.filter(
            MaterialMovimiento.tipo == tipo,
            MaterialMovimiento.estado == estado,
            MaterialMovimiento.grupo.in_(grupos),
        ).all()
        por_id = {f.id: f for f in filas}
        for f in extras:
            por_id.setdefault(f.id, f)
        filas = list(por_id.values())
    return filas


def validar(ids, usuario=''):
    """Pasa registros de la Bandeja a Liquidado. Devuelve cuántos cambió."""
    if not any(str(i).isdigit() for i in ids):
        raise ValueError('Selecciona al menos un registro de la bandeja.')
    filas = _filas_con_grupo(ids, 'LIQUIDACION', 'BANDEJA')
    if not filas:
        raise ValueError('Los registros seleccionados ya no están en la bandeja.')
    for fila in filas:
        fila.estado = 'LIQUIDADO'
        fila.validado_por = str(usuario or '')[:100]
        fila.validado_en = ahora_peru().replace(tzinfo=None)
    db.session.commit()
    return len(filas)


def rechazar(ids, usuario='', motivo=''):
    """Rechaza registros de la Bandeja; salen del flujo de liquidación y devuelven el saldo al técnico."""
    if not any(str(i).isdigit() for i in ids):
        raise ValueError('Selecciona al menos un registro de la bandeja.')
    filas = _filas_con_grupo(ids, 'LIQUIDACION', 'BANDEJA')
    if not filas:
        raise ValueError('Los registros seleccionados ya no están en la bandeja.')
    for fila in filas:
        fila.estado = 'RECHAZADO'
        fila.validado_por = str(usuario or '')[:100]
        fila.validado_en = ahora_peru().replace(tzinfo=None)
        fila.nota = str(motivo or '').strip()[:300]
    db.session.commit()
    return len(filas)


def devolver(ids, usuario=''):
    """Devuelve registros de Liquidado a la Bandeja para corregir."""
    if not any(str(i).isdigit() for i in ids):
        raise ValueError('Selecciona al menos un registro liquidado.')
    filas = _filas_con_grupo(ids, 'LIQUIDACION', 'LIQUIDADO')
    if not filas:
        raise ValueError('Los registros seleccionados ya no están liquidados.')
    for fila in filas:
        fila.estado = 'BANDEJA'
        fila.validado_por = ''
        fila.validado_en = None
    db.session.commit()
    return len(filas)


def atender(ids, usuario=''):
    """Marca requerimientos como atendidos. Devuelve cuántos cambió."""
    ids = [int(i) for i in ids if str(i).isdigit()]
    if not ids:
        raise ValueError('Selecciona al menos un requerimiento.')
    filas = MaterialMovimiento.query.filter(
        MaterialMovimiento.id.in_(ids),
        MaterialMovimiento.tipo == 'REQUERIMIENTO',
        MaterialMovimiento.estado == 'PENDIENTE',
    ).all()
    if not filas:
        raise ValueError('Los requerimientos seleccionados ya fueron atendidos.')
    for fila in filas:
        fila.estado = 'ATENDIDO'
        fila.validado_por = str(usuario or '')[:100]
        fila.validado_en = ahora_peru().replace(tzinfo=None)
    db.session.commit()
    return len(filas)


def guardar_foto(archivo):
    """Procesa y guarda la foto una sola vez (para reutilizarla en varias filas)."""
    return _foto(archivo)


def saldo_guia(guia, codigo):
    """Total, usado y saldo de una guía/OC para un material (solo stock)."""
    guia = str(guia or '').strip().upper()
    codigo = str(codigo or '').strip().upper()
    vacio = {'existe': False, 'total': 0, 'usado': 0, 'saldo': 0}
    if not guia or not codigo:
        return vacio
    filas = [f for f in MaterialMovimiento.query.filter_by(tipo='INGRESO').order_by(MaterialMovimiento.id).all()
             if str(f.guia or '').strip().upper() == guia
             and str(f.material_codigo or '').strip().upper() == codigo]
    if not filas:
        return vacio
    total = next(((f.total_guia or 0) for f in reversed(filas) if (f.total_guia or 0) > 0), 0)
    usado = sum((f.cantidad or 0) for f in filas)
    return {'existe': True, 'total': round(total, 3), 'usado': round(usado, 3),
            'saldo': round(max(total - usado, 0), 3)}


def declarar(datos):
    """Agrega un material al catálogo del módulo Material."""
    proyecto = _proyecto()
    if not proyecto:
        raise ValueError('El módulo Material no está configurado.')
    codigo = str(datos.get('codigo') or '').strip().upper()
    if not codigo:
        codigo = siguiente_codigo()
    if not re.fullmatch(r'[A-Z0-9._-]{2,40}', codigo):
        raise ValueError('El código debe tener entre 2 y 40 caracteres (letras, números, punto, guion).')
    if NucleusData.query.filter_by(proyecto_id=proyecto.id, key_value=codigo).first():
        raise ValueError('Ya existe un material con ese código.')
    descripcion = str(datos.get('descripcion') or '').strip()
    if not 0 < len(descripcion) <= 300:
        raise ValueError('Escribe la descripción del material (hasta 300 caracteres).')
    unidad = str(datos.get('unidad') or '').strip()[:40]
    if not unidad:
        raise ValueError('Selecciona la unidad de medida.')
    tipo = str(datos.get('tipo') or '').strip()[:40]
    if not tipo:
        raise ValueError('Selecciona el tipo de material.')
    familia = str(datos.get('proyecto') or '').strip() or 'TODOS'
    datos_fila = {'COD_MATERIAL': codigo, 'DESCRIPCION_MATERIAL': descripcion,
                  'PROYECTO': familia, 'UM': unidad, 'TIPO': tipo}
    db.session.add(NucleusData(proyecto_id=proyecto.id, key_value=codigo,
                               data_json=json.dumps(datos_fila, ensure_ascii=False)))
    db.session.commit()
    return datos_fila


def a_dict(fila, con_foto=True):
    resultado = {
        'id': fila.id, 'tipo': fila.tipo, 'fecha': fila.fecha.isoformat(),
        'proyecto': fila.proyecto, 'tipo_mtto': fila.tipo_mtto, 'site': fila.site,
        'ticket': fila.ticket or '',
        'guia': fila.guia, 'oc': fila.oc, 'tecnico': fila.tecnico_nombre,
        'documento': fila.tecnico_documento, 'codigo': fila.material_codigo,
        'descripcion': fila.material_descripcion, 'unidad': fila.unidad,
        'cantidad': fila.cantidad, 'cantidad_texto': ('%g' % (fila.cantidad or 0)),
        'fecha_texto': fila.fecha.strftime('%d/%m/%Y'),
        'estado': fila.estado, 'nota': getattr(fila, 'nota', '') or '',
        'validado_por': fila.validado_por,
        'validado_en': fila.validado_en.strftime('%d/%m/%Y %H:%M') if fila.validado_en else '',
        'creado_por': fila.creado_por,
        'creado_en': fila.creado_en.strftime('%d/%m/%Y %H:%M') if fila.creado_en else '',
    }
    if con_foto:
        resultado['foto'] = bool(fila.foto)
    return resultado
