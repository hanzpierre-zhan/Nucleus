# -*- coding: utf-8 -*-
"""Tests del dashboard de Rendición (/analytics/rendicion).

Además de los agregados, verifica que el mapa estado→pestaña del servicio siga
siendo IDÉNTICO al de blueprints/rendicion.py: si alguien cambia el flujo y no
el dashboard (o al revés), este test lo delata.
"""
import json
from datetime import date, datetime

from db import db
from models import CajaChicaItem, CajaChicaSolicitud, Proyecto, NucleusData
from services.dashboard_rendicion import indicadores, _estado_de, _etapa_de


def test_etapa_coincide_con_el_blueprint():
    from blueprints.rendicion import _estado_de as bp_estado, _etapa_de as bp_etapa
    casos = [
        {}, {'ESTADO': ''}, {'ESTADO': 'PENDIENTE'}, {'ESTADO': 'VALIDADO'},
        {'ESTADO': 'DEPOSITADO'}, {'ESTADO': 'CON SUSTENTO'}, {'ESTADO': 'OBSERVADO'},
        {'ESTADO': 'SUSTENTADO'}, {'ESTADO': 'ARCHIVADO'}, {'ESTADO': 'ANULADO'},
        {'ESTADO': 'RECHAZADO'}, {'ESTADO': 'RECHAZADO', '_RECHAZO_ETAPA': 'VALIDACION'},
        {'ESTADO': 'RECHAZADO', '_RECHAZO_ETAPA': 'EVIDENCIA'},
        {'ESTADO': 'RECHAZADO', 'RECHAZADO DESDE': 'VALIDADO'},
        {'ESTADO': 'RECHAZADO', 'RECHAZADO DESDE': 'DEPOSITADO'},
        {'ESTADO': 'RECHAZADO', 'RECHAZADO DESDE': 'CON SUSTENTO'},
        {'ESTADO': 'RECHAZADO', 'RECHAZADO DESDE': 'OBSERVADO'},
        {'ESTADO': 'RECHAZADO', 'RECHAZADO DESDE': 'OTRA COSA'},
        {'ESTADO': 'basura'},
    ]
    for caso in casos:
        assert _estado_de(caso) == bp_estado(caso), caso
        assert _etapa_de(caso) == bp_etapa(caso), caso


def _fila(key, estado, **extra):
    d = {'_key': key, 'ESTADO': estado}
    d.update(extra)
    return d


def test_indicadores_detalle():
    rows = [
        _fila('R1', '', **{'Marca temporal': '29/9/2026 15:45:43', 'Monto total del depósito': '70.36',
                           'Nombre de site': 'NUEVO COMAS', 'Nombre del proyecto': 'Integratel',
                           'Tipo de presupuesto': 'NO REFACTURABLE', 'Tipo de gasto': 'Movilidad'}),
        _fila('R2', 'VALIDADO', **{'Marca temporal': '2026-10-01 10:00', 'Monto total del depósito': '100',
                                   'VALIDADO POR': 'n_flm'}),
        _fila('R3', 'DEPOSITADO', **{'Marca temporal': '2026-10-02 10:00', 'Monto total del depósito': '200',
                                     'MONTO PAGO': '180', 'FOTO PAGO': '/x/foto.jpg', 'DEPOSITADO POR': 'hvargas'}),
        _fila('R4', 'SUSTENTADO', **{'Marca temporal': '2026-10-03 10:00', 'Monto total del depósito': '50'}),
    ]
    d = indicadores(rows, hoy=date(2026, 10, 10))
    assert d['total'] == 4
    # monto = pagado si existe, si no el solicitado
    assert d['monto_total'] == 70.36 + 100 + 180 + 50

    r1, r2, r3, r4 = d['detalle']
    assert r1['etapa'] == 'VALIDACION' and r1['estado'] == 'PENDIENTE'
    assert r1['mes'] == '2026-09' and r1['dia'] == '2026-09-29'
    assert r1['aging'] == 11
    assert r2['etapa'] == 'DEPOSITOS' and r2['valido_por'] == 'n_flm'
    assert r3['etapa'] == 'EVIDENCIA' and r3['pagado'] == 180.0 and r3['foto_pago'] is True
    assert r4['etapa'] == 'ATENDIDO' and r4['aging'] is None


def test_indicadores_vacio_y_fecha_mala():
    d = indicadores([{'_key': 'X', 'Marca temporal': 'no es fecha'}, 'no-dict'], hoy=date(2026, 10, 10))
    assert d['total'] == 1
    assert d['detalle'][0]['mes'] == '' and d['detalle'][0]['etapa'] == 'VALIDACION'


def _datos_caja(html):
    return json.loads(html.split('id="cc-data" type="application/json">', 1)[1].split('</script>', 1)[0])


def test_ruta_dashboard_rendicion(app, auth_client):
    """/analytics/rendicion es el dashboard de Caja Chica contado como historia."""
    with app.app_context():
        db.session.add(CajaChicaSolicitud(
            codigo='COB-DASH-RUTA', estado='VALIDADO', documento='12345678', tecnico='Técnico de prueba',
            proyecto='INTEGRATEL', motivo='Prueba', banco='BCP', cuenta='123', total=123.45,
            historial=json.dumps([{'conceptos': {'1': {'tipo_presupuesto': 'Refacturable'}}}]),
            items=[CajaChicaItem(numero=1, tipo_gasto='DASH-REND-TEST - Refacturable', monto=123.45, estado='POR_RENDIR')]))
        db.session.commit()
        try:
            r = auth_client.get('/analytics/rendicion')
            assert r.status_code == 200, r.status_code
            html = r.get_data(as_text=True)
            for marca in ('cc-historia', 'cc-pasos', 'cc-dia', 'cc-acumulado', 'cc-proyectos', 'cc-conceptos',
                          'cc-avance', 'cc-avance-con', 'cc-falta', 'cc-tabla', 'dashboard-historia.js', 'dashboard-caja-chica.js'):
                assert marca in html, marca
            assert 'data-finance="rendicion"' not in html and 'cc-tecnicos' not in html
            # Validada y sin depósito: refacturable en "Por depositar", con el concepto sin el sufijo.
            prueba = next(s for s in _datos_caja(html)['solicitudes'] if s['i'][0][1] == 'DASH-REND-TEST')
            assert prueba['c'] == 'INTEGRATEL' and prueba['i'] == [['R', 'DASH-REND-TEST', 'D', 123.45]]
            # El selector de dashboard y la hoja compartida deben estar en las tres vistas.
            assert 'dash-switch' in html
            for ruta in ('/analytics/gerencial', '/analytics/cotizaciones', '/analytics/rendicion'):
                pagina = auth_client.get(ruta).get_data(as_text=True)
                assert 'dash-switch' in pagina, ruta
                assert 'analytics-comun.css' in pagina, ruta
            # La barra de recursos del FLM no debe aparecer en ninguna vista de Analytics.
            # Los catálogos ahora tienen accesos propios en el menú de módulos.
            # Con un FLM como proyecto actual, la comprobación
            # de abajo no probaría nada.
            flm = Proyecto.query.filter_by(nombre='FLM - ENTEL').first()
            if flm:
                auth_client.get('/switch_project/%s' % flm.id)
                html = auth_client.get('/configuraciones').get_data(as_text=True)
                assert 'flm-resource-bar' not in html
                assert 'sidebar-link-text">Dataper</span>' in html
                for ruta in ('/analytics/gerencial', '/analytics/cotizaciones', '/analytics/rendicion'):
                    assert 'flm-resource-bar' not in auth_client.get(ruta).get_data(as_text=True), ruta
        finally:
            for solicitud in CajaChicaSolicitud.query.filter_by(codigo='COB-DASH-RUTA'):
                db.session.delete(solicitud)
            db.session.commit()


def test_fila_caja_chica_agrupa_por_tipo_concepto_y_etapa(app):
    from services.dashboard_caja_chica import concepto, desde_de, fila, indicadores
    historial = json.dumps([{'conceptos': {
        '1': {'tipo_presupuesto': 'Refacturable'}, '2': {'tipo_presupuesto': 'Gasto Cobra'},
        '3': {'tipo_presupuesto': 'Refacturable'}, '4': {'tipo_presupuesto': 'Refacturable'},
    }}])
    with app.app_context():
        # Creada a las 03:00 UTC del 2/12: en Perú todavía es 1/12.
        sol = CajaChicaSolicitud(codigo='X', estado='DEPOSITADO', proyecto='claro', historial=historial,
                                 creado=datetime(2026, 12, 2, 3, 0))
        sol.items = [
            CajaChicaItem(numero=1, tipo_gasto='Viáticos - Refacturable', monto=10, estado='EN_REVISION'),
            CajaChicaItem(numero=2, tipo_gasto='Viáticos - Gasto Cobra', monto=20, estado='POR_RENDIR'),
            CajaChicaItem(numero=3, tipo_gasto='Peajes', monto=30, estado='POR_RENDIR'),
            CajaChicaItem(numero=4, tipo_gasto='Peajes', monto=5.5, estado='POR_RENDIR'),
        ]
        assert fila(sol) == {'c': 'CLARO', 'd': '2026-12-01', 'i': [
            ['R', 'Viáticos', 'R', 10.0], ['G', 'Viáticos', 'P', 20.0], ['R', 'Peajes', 'P', 35.5]]}
        for estado, etapa in (('PENDIENTE', 'V'), ('RECHAZADO', 'V'), ('VALIDADO', 'D'), ('ANULADO', 'X'), ('ARCHIVADO', 'S')):
            sol.estado = estado
            for item in sol.items:
                item.estado = 'APROBADO' if estado == 'ARCHIVADO' else item.estado
            assert {g[2] for g in fila(sol)['i']} == {etapa}, estado
        sol.items = []
        assert fila(sol) is None
    assert concepto('Alquiler de vehículos - Costo Cobra') == 'Alquiler de vehículos'
    assert concepto(None) == 'Sin concepto'
    assert desde_de(date(2026, 1, 15)) == date(2025, 1, 1)
    d = indicadores(iter([{'c': 'ENTEL', 'd': '2026-12-01', 'i': []}]), date(2026, 12, 2))
    assert d == {'hoy': '2026-12-02', 'proyectos': ['CLARO', 'ENTEL', 'INTEGRATEL', 'PEXT'],
                 'solicitudes': [{'c': 'ENTEL', 'd': '2026-12-01', 'i': []}]}


def test_ruta_dashboard_rendicion_login_requerido(client):
    r = client.get('/analytics/rendicion')
    assert r.status_code in (301, 302)


def test_beneficiarios_por_documento_y_nombre_mas_frecuente():
    from services.dashboard_rendicion import indicadores
    rows=[{'Documento del beneficiario':doc,'Técnico beneficiario (Formulario)':name,'MONTO PAGO':str(amount),'ESTADO':'DEPOSITADO'}
          for doc,name,amount in [('00123456','Juan Perez',100),('00.123.456','J. Perez',20),('00123456','Juan Perez',30),('87654321','Juan Perez',50),('','Juan Perez',7),('','Juan Perez',3),('ALQUILER','Otro',5)]]
    result=indicadores(rows)['detalle']
    assert {r['beneficiario_id'] for r in result[:3]} == {'dni:00123456'}
    assert {r['beneficiario'] for r in result[:3]} == {'Juan Perez'}
    assert sum(r['pagado'] for r in result[:3]) == 150
    assert result[3]['beneficiario_id'] == 'dni:87654321'
    assert len({r['beneficiario_id'] for r in result[4:]}) == 3
    assert all(not r['documento_valido'] for r in result[4:])
    assert rows[1]['Técnico beneficiario (Formulario)'] == 'J. Perez'
