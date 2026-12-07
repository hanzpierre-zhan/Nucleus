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
    assert 'COT-DICIEMBRE' in html and 'COT-NOVIEMBRE' not in html
    assert 'href="/analytics/cotizaciones"' not in html
    assert 'href="/analytics/rendicion"' not in html
    assert 'href="/liquidaciones/?periodo=2026-12"' in html
    anterior = auth_client.get('/analytics/liquidaciones?mes=2026-11').get_data(as_text=True)
    assert 'value="2026-11" selected' in anterior
    assert 'COT-NOVIEMBRE' in anterior and 'Aprobación del cliente' in anterior
