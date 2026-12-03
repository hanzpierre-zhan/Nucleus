# -*- coding: utf-8 -*-
"""Los refacturables vacíos que dejó la regla anterior vuelven a 'Por rendir'."""
import json
import uuid
from datetime import datetime
from decimal import Decimal

from db import db
from models import AppConfig, CajaChicaItem, CajaChicaSolicitud, Proyecto
from migrations import refacturables_rendir as migracion

CONCEPTOS = {'1': {'tipo_presupuesto': 'Refacturable'}, '2': {'tipo_presupuesto': 'Refacturable'},
             '3': {'tipo_presupuesto': 'Gasto Cobra'}}


def _crear(app, estado, filas):
    with app.app_context():
        sol = CajaChicaSolicitud(codigo='QA-RF-%s' % uuid.uuid4().hex[:8], documento='99999999', tecnico='QA',
                                 proyecto='CLARO', motivo='x', banco='BCP', cuenta='00123456789012345678',
                                 estado=estado, total=sum(m for _, m, _ in filas), creado=datetime.utcnow(),
                                 historial=json.dumps([{'accion': 'solicitar', 'conceptos': CONCEPTOS}]))
        for n, (estado_item, monto, extra) in enumerate(filas, 1):
            sol.items.append(CajaChicaItem(numero=n, tipo_gasto='Alquiler de vehículos - Refacturable'
                                           if n < 3 else 'Peajes', monto=monto, estado=estado_item, **extra))
        db.session.add(sol)
        db.session.commit()
        return sol.id


def test_solo_los_vacios_de_solicitudes_abiertas_vuelven_a_por_rendir(app):
    rendido = {'monto_gastado': Decimal('45'), 'comprobante': 'F001-1', 'rendido_en': datetime.utcnow()}
    abierta = _crear(app, 'DEPOSITADO', [
        ('EN_REVISION', Decimal('120'), {'monto_gastado': Decimal('120')}),  # vacío: la regla anterior lo cerró
        ('EN_REVISION', Decimal('50'), rendido),                              # rendido de verdad: no se toca
        ('POR_RENDIR', Decimal('25'), {}),                                    # Gasto Cobra: no se toca
    ])
    cerrada = _crear(app, 'SUSTENTO', [('EN_REVISION', Decimal('80'), {'monto_gastado': Decimal('80')})])
    try:
        with app.app_context():
            antes = {sid: (db.session.get(CajaChicaSolicitud, sid).total,
                           [(i.estado, i.monto, i.monto_gastado) for i in db.session.get(CajaChicaSolicitud, sid).items])
                     for sid in (abierta, cerrada)}
        movidos = migracion.aplicar()
        assert [m['item'] for m in movidos] == [1]
        with app.app_context():
            sol = db.session.get(CajaChicaSolicitud, abierta)
            vacio, real, cobra = sol.items
            assert vacio.estado == 'POR_RENDIR' and not vacio.revisado_por
            assert vacio.monto == Decimal('120') and vacio.monto_gastado == Decimal('120')  # ningún monto cambia
            assert real.estado == 'EN_REVISION' and real.comprobante == 'F001-1'
            assert cobra.estado == 'POR_RENDIR'
            assert sol.total == antes[abierta][0] and sol.estado == 'DEPOSITADO'
            # La solicitud cerrada no se toca para no mover cifras ya reportadas.
            otra = db.session.get(CajaChicaSolicitud, cerrada)
            assert otra.estado == 'SUSTENTO' and otra.items[0].estado == 'EN_REVISION'
            assert otra.total == antes[cerrada][0]
            marcador = AppConfig.query.filter_by(clave=migracion.CLAVE).first()
            assert marcador and json.loads(marcador.valor)['movidos'] == 1
        assert migracion.aplicar() == []  # idempotente: ya quedó el marcador
    finally:
        with app.app_context():
            for sid in (abierta, cerrada):
                db.session.delete(db.session.get(CajaChicaSolicitud, sid))
            AppConfig.query.filter_by(clave=migracion.CLAVE).delete()
            db.session.commit()
