"""Modo regularización por módulo para casos antiguos (01/11/2026 al 15/12/2026).

Permite que los responsables de Cotizaciones y Operaciones llenen su información aunque
la etapa anterior no esté cerrada. Los casos nuevos (desde 16/12/2026) no se tocan.
"""
from datetime import date, datetime

from db import db
from models import AppConfig, Proyecto

INICIO = date(2026, 11, 1)
FIN = date(2026, 12, 15)
ANTES_DE_NOVIEMBRE = date(2026, 11, 1)
MODULOS = ('Cotizaciones', 'Operaciones', 'Caja Chica')
ROLES_ADMIN = ('zeno', 'suport', 'admin')
CLAVE = 'modo_regularizacion'


def _proyecto(nombre):
    return Proyecto.query.filter_by(nombre=str(nombre or '').strip()).first()


def activo(nombre):
    proyecto = _proyecto(nombre)
    if not proyecto:
        return False
    cfg = AppConfig.query.filter_by(proyecto_id=proyecto.id, clave=CLAVE).first()
    return bool(cfg and str(cfg.valor or '').strip() == '1')


def activar(nombre, valor):
    proyecto = _proyecto(nombre)
    if not proyecto:
        raise ValueError('No existe el módulo %s.' % nombre)
    cfg = AppConfig.query.filter_by(proyecto_id=proyecto.id, clave=CLAVE).first()
    if cfg is None:
        cfg = AppConfig(proyecto_id=proyecto.id, clave=CLAVE, valor='0')
        db.session.add(cfg)
    cfg.valor = '1' if valor else '0'
    db.session.commit()
    return bool(valor)


def fecha_valor(valor):
    if isinstance(valor, datetime):
        return valor.date()
    if isinstance(valor, date):
        return valor
    texto = str(valor or '').strip()
    if not texto:
        return None
    for formato, largo in (('%Y-%m-%d', 10), ('%d/%m/%Y', 10), ('%Y/%m/%d', 10)):
        try:
            return datetime.strptime(texto[:largo], formato).date()
        except ValueError:
            continue
    return None


def en_rango(valor):
    fecha = fecha_valor(valor)
    return bool(fecha and INICIO <= fecha <= FIN)


def anterior_a_noviembre(valor):
    """True para casos anteriores al 01/11/2026 (jul–oct)."""
    fecha = fecha_valor(valor)
    return bool(fecha and fecha < ANTES_DE_NOVIEMBRE)


def regularizable(nombre, fecha):
    return activo(nombre) and en_rango(fecha)


CASOS_OPERACIONES_EXTRA = {
    'HW-2026-0000212', 'HW-2026-0000201', 'HW-2026-0000158', 'HW-2026-0000135',
    'HW-2026-0000128', 'HW-2026-0000074', 'HW-2026-0000073', 'HW-2026-0000327',
}


def excepcion_operacion(datos):
    numero = str(datos.get('N° COTIZACION') or '').strip().upper() if isinstance(datos, dict) else ''
    return numero in CASOS_OPERACIONES_EXTRA


def regularizable_operacion(datos):
    return activo('Operaciones') and (en_rango(fecha_operacion(datos)) or excepcion_operacion(datos))


def regularizable_cotizacion(datos, activo_modo=None):
    """Cotización regularizable: en el rango de fechas y con aprobación del cliente.
    `activo_modo` permite reutilizar el valor leído una sola vez al listar filas."""
    from services import operaciones_modulo as opmod
    datos = datos if isinstance(datos, dict) else {}
    if activo_modo is None:
        activo_modo = activo('Cotizaciones')
    return bool(activo_modo) and en_rango(fecha_cotizacion(datos)) and opmod.aprobada_cliente(datos)


def fecha_cotizacion(datos):
    datos = datos if isinstance(datos, dict) else {}
    return datos.get('FECHA') or datos.get('FECHA COTIZADO') or datos.get('FECHA APROBACION')


def fecha_operacion(datos):
    datos = datos if isinstance(datos, dict) else {}
    return datos.get('FECHA APROBACION') or datos.get('FECHA')


def liberar_casos_operaciones(usuario='Desconocido', limite_inicio=None, limite_fin=None, solo_excepcion=False):
    """Al activar el modo en Operaciones, los casos antiguos en Pdt. de Presupuesto pasan a Pdt. Programar.
    Incluye los casos de CASOS_OPERACIONES_EXTRA fuera del rango de fechas."""
    from models import NucleusData, NucleusHistory
    from services import operaciones_modulo as op
    from services.utilidades import safe_json_dumps
    modulo = Proyecto.query.filter_by(nombre='Cotizaciones').first()
    if not modulo:
        return 0
    desde = limite_inicio or INICIO
    hasta = limite_fin or FIN
    def en_rango_limites(valor):
        fecha = fecha_valor(valor)
        return bool(fecha and desde <= fecha <= hasta)
    liberados = 0
    for fila in NucleusData.query.filter_by(proyecto_id=modulo.id).all():
        try:
            import json
            datos = json.loads(fila.data_json or '{}')
        except (TypeError, ValueError):
            continue
        excepcion = excepcion_operacion(datos)
        if solo_excepcion and not excepcion:
            continue
        if not (en_rango_limites(fecha_operacion(datos)) or excepcion):
            continue
        if op.estado_operacion(datos) != 'pdt_presupuesto':
            continue
        momento = op.ahora()
        datos['OP_ESTADO'] = 'pdt_programar'
        datos['OP_ACTUALIZADO'] = momento
        datos['OP_USUARIO'] = usuario
        datos.setdefault('_MOVIMIENTOS_OPERACION', []).append(
            {'accion': 'regularizacion: pasa a Pdt. Programar', 'por': usuario, 'fecha': momento})
        db.session.add(NucleusHistory(proyecto_id=modulo.id, key_value=fila.key_value, data_json=fila.data_json))
        fila.data_json = safe_json_dumps(datos)
        liberados += 1
    if liberados:
        db.session.commit()
    return liberados


def enviar_cotizaciones_a_caja_chica(usuario='Regularización', inicio=None, fin=None, dry_run=False):
    """Envía a Depósito en Caja Chica las cotizaciones antiguas (01/11–15/12)
    aprobadas como Caja Chica o Tránsito que aún no tienen depósito ni solicitud."""
    import json
    from datetime import datetime, timedelta
    from models import CajaChicaSolicitud, NucleusData, NucleusHistory
    from services import caja_chica as cc
    from services import operaciones_modulo as opmod
    from services.utilidades import safe_json_dumps
    from blueprints.cot_new import pestana_de
    modulo = Proyecto.query.filter_by(nombre='Cotizaciones').first()
    if not modulo:
        return {'creados': 0, 'vinculados': 0, 'omitidos': 0, 'errores': []}
    desde = inicio or INICIO
    hasta = fin or FIN
    def en_rango_limites(valor):
        fecha = fecha_valor(valor)
        return bool(fecha and desde <= fecha <= hasta)
    existentes = {}
    for sol in CajaChicaSolicitud.query.filter(CajaChicaSolicitud.estado.notin_(('ELIMINADO', 'ANULADO'))).all():
        try:
            revision = cc.revision_guardada(json.loads(sol.historial or '[]'))
        except (TypeError, ValueError):
            continue
        if str(revision.get('origen') or '') != 'cotizacion':
            continue
        clave = str(revision.get('cotizacion_key') or '').strip()
        numero = str(revision.get('cotizacion') or '').strip().upper()
        if clave:
            existentes[('key', clave)] = sol
        if numero:
            existentes[('num', numero)] = sol
    creados = vinculados = omitidos = 0
    errores = []
    ahora = (datetime.utcnow() - timedelta(hours=5)).strftime('%Y-%m-%d %H:%M:%S')
    for rid, key, crudo in (NucleusData.query.filter_by(proyecto_id=modulo.id)
                            .with_entities(NucleusData.id, NucleusData.key_value, NucleusData.data_json)
                            .order_by(NucleusData.id.asc())):
        try:
            datos = json.loads(crudo or '{}')
        except (TypeError, ValueError):
            continue
        if not isinstance(datos, dict):
            continue
        if not en_rango_limites(fecha_cotizacion(datos)):
            continue
        if not opmod.aprobada_cliente(datos):
            continue
        if str(datos.get('FECHA PAGO') or '').strip():
            continue
        if pestana_de(datos) != 'cajachica':
            continue
        tipo = str(datos.get('TIPO GASTO APROBACION') or '').strip().casefold()
        if tipo not in ('caja chica', 'transito', 'tránsito'):
            continue
        numero = str(datos.get('N° COTIZACION') or key or '').strip()
        vinculo = datos.get('_CAJA_CHICA_SOLICITUD')
        if isinstance(vinculo, dict) and vinculo.get('id'):
            omitidos += 1
            continue
        existente = existentes.get(('key', str(key or '').strip())) or existentes.get(('num', numero.upper()))
        if existente:
            if not dry_run:
                fila = db.session.get(NucleusData, rid)
                if not cc.sincronizar_cotizacion_existente(existente, usuario):
                    datos['_CAJA_CHICA_SOLICITUD'] = {'id': existente.id, 'codigo': existente.codigo,
                                                      'estado': existente.estado}
                    db.session.add(NucleusHistory(proyecto_id=modulo.id, key_value=key, data_json=fila.data_json))
                    fila.data_json = safe_json_dumps(datos)
                db.session.commit()
            existentes[('key', str(key or '').strip())] = existente
            existentes[('num', numero.upper())] = existente
            vinculados += 1
            continue
        if dry_run:
            creados += 1
            continue
        try:
            sol = cc.preparar_regularizacion_desde_cotizacion(key, datos, usuario)
            db.session.flush()
            fila = db.session.get(NucleusData, rid)
            datos['_CAJA_CHICA_SOLICITUD'] = {'id': sol.id, 'codigo': sol.codigo}
            datos.setdefault('_MOVIMIENTOS_PAGO', []).append({
                'accion': 'regularizacion: envia a Caja Chica', 'por': usuario, 'fecha': ahora,
                'detalle': '%s - %s' % (sol.codigo, numero)})
            db.session.add(NucleusHistory(proyecto_id=modulo.id, key_value=key, data_json=fila.data_json))
            fila.data_json = safe_json_dumps(datos)
            db.session.commit()
            existentes[('key', str(key or '').strip())] = sol
            existentes[('num', numero.upper())] = sol
            creados += 1
        except Exception as exc:
            db.session.rollback()
            errores.append((str(key or ''), str(exc)[:200]))
    return {'creados': creados, 'vinculados': vinculados, 'omitidos': omitidos, 'errores': errores}
