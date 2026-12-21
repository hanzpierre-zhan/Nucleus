from datetime import date, datetime
from decimal import Decimal

from services import dashboard_liquidaciones


def caso(cotizacion, **cambios):
    return {
        'cotizacion': cotizacion, 'nombre_proyecto': 'CLARO', 'periodo_ejecucion': '2026-12',
        'fecha_fin': '2026-11-29', 'estado_cotizacion': 'Aprobado', 'aprobada_cliente': True,
        'documentos': {'sustento': 'Completo', 'factura': 'No aplica', 'correo': 'Completo',
                       'cotizacion': 'Completo'},
        'monto_hw': '100.00', **cambios,
    }


def test_liquidaciones_agrupa_por_estado_y_periodo_de_produccion():
    filas = [
        caso('TRAMITE', numero_expense='EXP-1', estado_liquidacion='En revisión', monto_cobra='125.50'),
        caso('LISTO', monto_cobra=0),
        caso('FALTANTE', estado_liquidacion='Observado', documentos={'factura': 'Pendiente'}),
        caso('SIN-EXPENSE', estado_liquidacion='En revisión', documentos={'correo': 'Pendiente'}),
        caso('ANTERIOR', periodo_ejecucion='', nombre_proyecto='ENTEL'),
        caso('ANULADO', estado_cotizacion='Anulado'),
    ]
    d = dashboard_liquidaciones.indicadores(filas, hoy=date(2026, 12, 6))
    assert d['mes'] == '2026-12'
    assert d['meses'] == [('2026-12', 'Diciembre 2026'), ('2026-11', 'Noviembre 2026')]
    assert d['totales'] == {
        'tramite': {'n': 1, 'monto': Decimal('125.50')},
        'listo': {'n': 1, 'monto': Decimal('0')},
        'pendiente': {'n': 2, 'monto': Decimal('200.00')},
    }
    assert dict(d['motivos']) == {'Levantar observación': 1, 'Factura': 1, 'Correo de validación': 1}
    assert d['detalle'][1]['siguiente'] == 'Registrar N.º Expense'
    anterior = dashboard_liquidaciones.indicadores(filas, mes='2026-11', hoy=date(2026, 12, 6))
    assert [c['cotizacion'] for c in anterior['detalle']] == ['ANTERIOR']
    pendientes = dashboard_liquidaciones.indicadores(filas, etapa='pendiente', hoy=date(2026, 12, 6))
    assert pendientes['cantidad'] == 2 and pendientes['totales'] == d['totales']


def test_dashboard_liquidaciones_prepara_graficos_y_resumen():
    filas = [
        caso('A', monto_cobra='300.00', fecha_fin='2026-12-02', fecha_inicio='2026-12-02',
             tipo='ACARREO', subtipo='COMBUSTIBLE'),
        caso('B', monto_cobra='100.00', nombre_proyecto='ENTEL', fecha_fin='2026-12-05',
             fecha_inicio='2026-12-05', tipo='ALQUILER'),
    ]
    d = dashboard_liquidaciones.indicadores(filas, hoy=date(2026, 12, 6))
    g = d['graficos']
    assert g['mes'] == '2026-12'
    assert g['diario']['total'] == {'n': 2, 'monto': 400.0}
    assert [c['nombre'] for c in g['por_cliente']] == ['CLARO', 'ENTEL']
    assert g['por_cliente'][0]['etapas']['listo']['monto'] == 300.0
    assert g['por_casuistica'][0]['nombre'] == 'ACARREO'
    assert g['etapas'][2]['clave'] == 'pendiente'
    assert d['resumen']['top_cliente']['nombre'] == 'CLARO'
    assert d['resumen']['top_dia']['fecha'] == '2026-12-02'
    assert d['resumen']['total'] == {'n': 2, 'monto': 400.0}


def test_dashboard_liquidaciones_filtra_por_cotizacion():
    filas = [
        caso('COT-A', monto_cobra='100.00', tipo='ACARREO'),
        caso('COT-B', monto_cobra='250.00', tipo='ALQUILER'),
    ]
    d = dashboard_liquidaciones.indicadores(filas, hoy=date(2026, 12, 6), cotizacion='COT-B')
    assert d['cotizacion'] == 'COT-B'
    assert 'COT-A' in d['cotizaciones'] and 'COT-B' in d['cotizaciones']
    assert d['total'] == {'n': 1, 'monto': Decimal('250.00')}
    assert d['resumen']['top_cliente']['nombre'] == 'CLARO'
    assert d['graficos']['por_casuistica'][0]['nombre'] == 'ALQUILER'


def test_mes_cierre_manda_sobre_fechas_de_ejecucion():
    filas = [
        caso('CIERRE-OCT', mes_cierre='2026-10', periodo_ejecucion='', fecha_fin='2026-09-30'),
        caso('SIN-CIERRE', mes_cierre='', periodo_ejecucion='', fecha_fin='2026-10-15'),
    ]
    d = dashboard_liquidaciones.indicadores(filas, mes='2026-10', hoy=date(2026, 12, 6))
    assert sorted(c['cotizacion'] for c in d['detalle']) == ['CIERRE-OCT', 'SIN-CIERRE']
    assert d['total'] == {'n': 2, 'monto': Decimal('200.00')}
    assert dashboard_liquidaciones.periodo_produccion(filas[0]) == '2026-10'


def test_dashboard_liquidaciones_muestra_mes_actual_y_un_solo_enlace_finanzas(auth_client, monkeypatch):
    from blueprints import refacturable

    monkeypatch.setattr(dashboard_liquidaciones, 'ahora_peru', lambda: datetime(2026, 12, 6, 14))
    monkeypatch.setattr(refacturable, '_registros', lambda **kwargs: [
        caso('COT-DICIEMBRE', numero_expense='EXP-TEST', estado_liquidacion='Con PO'),
        caso('COT-NOVIEMBRE', periodo_ejecucion='2026-11', aprobada_cliente=False),
    ])
    respuesta = auth_client.get('/analytics', follow_redirects=True)
    assert respuesta.request.path == '/analytics/liquidaciones'
    assert respuesta.status_code == 200
    html = respuesta.get_data(as_text=True)
    assert 'value="2026-12" selected' in html
    assert 'Monto por proyecto' in html and 'dl-chart-proyectos' in html
    assert 'Desglose diario por cliente' not in html
    assert ('name="casuistica"' in html and 'name="subtipo"' in html and 'name="estado"' in html
            and 'name="cotizacion"' in html)
    assert 'S/ 100.00' in html
    assert 'href="/analytics/cotizaciones"' not in html
    assert 'href="/analytics/rendicion"' not in html
    anterior = auth_client.get('/analytics/liquidaciones?mes=2026-11').get_data(as_text=True)
    assert 'value="2026-11" selected' in anterior
    assert 'S/ 100.00' in anterior


def test_dashboard_liquidaciones_desglose_diario_y_filtros_por_casuistica():
    filas = [
        caso('A', fecha_fin='2026-12-02', fecha_inicio='2026-12-02', tipo='ACARREO', subtipo='COMBUSTIBLE'),
        caso('B', fecha_fin='2026-12-02', fecha_inicio='2026-12-02', nombre_proyecto='ENTEL', tipo='ALQUILER'),
        caso('C', fecha_fin='2026-12-05', fecha_inicio='2026-12-05', tipo='ALQUILER', estado_liquidacion='Observado'),
    ]
    d = dashboard_liquidaciones.indicadores(filas, hoy=date(2026, 12, 6))
    assert d['diario']['clientes'] == ['CLARO', 'ENTEL']
    assert d['diario']['total'] == {'n': 3, 'monto': Decimal('300.00')}
    assert d['diario']['por_cliente']['CLARO'] == {'n': 2, 'monto': Decimal('200.00')}
    dia2 = next(f for f in d['diario']['filas'] if f['fecha'] == '2026-12-02')
    assert dia2['n'] == 2 and dia2['por_cliente']['ENTEL']['n'] == 1
    alquiler = dashboard_liquidaciones.indicadores(filas, hoy=date(2026, 12, 6), casuistica='ALQUILER')
    assert alquiler['total']['n'] == 2
    assert alquiler['diario']['clientes'] == ['CLARO', 'ENTEL']
    observado = dashboard_liquidaciones.indicadores(filas, hoy=date(2026, 12, 6), estado='Observado')
    assert observado['total']['n'] == 1 and observado['diario']['total']['n'] == 1
