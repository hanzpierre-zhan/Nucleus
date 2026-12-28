"""Módulo SLA: casos de FLM con su inicio según el tipo, objetivo y técnico."""
import json

from db import db
from models import NucleusData, Proyecto


def test_sla_claro_inicio_dispatch_y_cierre_por_task_status(app, auth_client):
    with app.app_context():
        pid = Proyecto.query.filter_by(nombre='FLM - CLARO').one().id
        filas = [NucleusData(proyecto_id=pid, key_value=k, data_json=json.dumps(d)) for k, d in (
            ('CM-T-1', {'Ticket Id': 'CM-T-1', 'Task Type': 'CM', 'Task Status': 'completed', 'Dispatch Time': '2026-11-10 08:00:00', 'Arrive Time': '2026-11-10 09:00:00',
                        'Complete Time': '2026-11-10 11:00:00', 'SLA Hour': '240', 'SLA Status': 'normal', 'Schedule Operator': 'E1234567', 'Task Category': 'Caida',
                        'Create Operator ID': 'E1234567', 'Create Operator': 'JUAN PEREZ'}),
            ('PM-T-2', {'Ticket Id': 'PM-T-2', 'Task Type': 'PM', 'Dispatch Time': '2026-11-10 08:00:00', 'Arrive Time': '2026-11-10 09:30:00',
                        'SLA Hour': '150', 'SLA Status': 'normal', 'Schedule Operator': 'E7654321',
                        'Assign To FME': 'E9999999', 'Assign To FME Full Name': 'TÉCNICO ASIGNADO'}),
            ('PLM-T-3', {'Ticket Id': 'PLM-T-3', 'Task Status': 'canceled', 'Task Type': 'PLM'}))]
        db.session.add_all(filas); db.session.commit()
        ids = [f.id for f in filas]
    try:
        assert auth_client.get('/sla/').status_code == 200
        casos = {c['ticket']: c for c in auth_client.get('/api/sla/claro').json['casos']}
        assert casos['CM-T-1']['inicio'] == '2026-11-10 08:00:00' and casos['CM-T-1']['objetivo'] == 240  # CM: Dispatch Time
        assert casos['CM-T-1']['tecnico_nombre'] == 'Juan Perez' and casos['CM-T-1']['categoria'] == 'Caida'
        assert casos['CM-T-1']['dispatch'] == '2026-11-10 08:00:00' and casos['CM-T-1']['sla_hour'] == '240' and casos['CM-T-1']['sla_status_original'] == 'normal'
        assert casos['CM-T-1']['cerrado'] is True
        # PM/PLM cuentan desde Arrive Time; abierto mientras no esté completed.
        assert casos['PM-T-2']['inicio'] == '2026-11-10 09:30:00' and casos['PM-T-2']['cerrado'] is False
        assert casos['PM-T-2']['tecnico'] == 'E9999999'
        assert casos['PM-T-2']['tecnico_nombre'] == 'TÉCNICO ASIGNADO'
        assert 'PLM-T-3' not in casos  # cancelados fuera
        assert auth_client.get('/api/sla/otro').status_code == 404
        # PEXT aún no tiene criterios: no se calcula.
        r = auth_client.get('/api/sla/pext').json
        assert r['pendiente'] is True and r['casos'] == []
    finally:
        with app.app_context():
            NucleusData.query.filter(NucleusData.id.in_(ids)).delete(synchronize_session=False); db.session.commit()


def test_alertas_por_vencer(app, auth_client):
    from datetime import datetime, timedelta
    from blueprints import sla
    ahora = datetime.utcnow() - timedelta(hours=5)
    inicio = lambda minutos: (ahora - timedelta(minutes=minutos)).strftime('%Y-%m-%d %H:%M:%S')
    with app.app_context():
        pid = Proyecto.query.filter_by(nombre='FLM - CLARO').one().id
        filas = [NucleusData(proyecto_id=pid, key_value=k, data_json=json.dumps(d)) for k, d in (
            ('CM-AL-1', {'Ticket Id': 'CM-AL-1', 'Task Type': 'CM', 'Dispatch Time': inicio(200), 'SLA Hour': '240',
                         'Assign To FME': 'E9876543', 'Detalle innecesario': 'x' * 15000}),
            ('CM-AL-CERRADO', {'Task Status': 'completed', 'Create Operator ID': 'E9876543', 'Create Operator': 'ANA PEREZ',
                               'Dispatch Time': inicio(200), 'SLA Hour': '240'}),
            ('CM-AL-2', {'Ticket Id': 'CM-AL-2', 'Task Type': 'CM', 'Dispatch Time': inicio(30), 'SLA Hour': '240'}),    # en plazo
            ('CM-AL-3', {'Ticket Id': 'CM-AL-3', 'Task Type': 'CM', 'Dispatch Time': inicio(300), 'SLA Hour': '240'}))]  # vencido
        db.session.add_all(filas); db.session.commit()
        ids = [f.id for f in filas]
    sla._CACHE_ALERTAS.clear()
    try:
        with app.app_context():
            proyecto = db.session.get(Proyecto, pid)
            proyeccion = dict(sla._filas_alertas(proyecto))
            assert 'Detalle innecesario' not in json.loads(proyeccion['CM-AL-1'])
        alertas = {a['ticket']: a for a in auth_client.get('/api/sla/alertas').json['alertas']}
        assert 'CM-AL-1' in alertas and 38 <= alertas['CM-AL-1']['resto'] <= 41 and alertas['CM-AL-1']['proyecto'] == 'Claro'
        assert 'CM-AL-2' not in alertas and 'CM-AL-3' not in alertas
        assert 'CM-AL-CERRADO' not in alertas and alertas['CM-AL-1']['tecnico_nombre'] == 'Ana Perez'
    finally:
        sla._CACHE_ALERTAS.clear()
        with app.app_context():
            NucleusData.query.filter(NucleusData.id.in_(ids)).delete(synchronize_session=False); db.session.commit()


def test_sla_integratel_primer_cierre_y_pausas():
    """Integratel CM: Dispatch Time → First Complete Time − pausas, contra Sla (min). PM: contra Require Finish Time."""
    from datetime import datetime
    from blueprints.sla import _caso_integratel
    ahora = datetime(2026, 11, 16, 12, 0)
    cm = {'Task Type': 'CM', 'Task Status': 'completed', 'Sla': '480', 'Sla Status': 'normal', 'Reject Counter': '1',
          'Dispatch Time': '2026-11-10 08:00:00', 'First Complete Time': '2026-11-10 18:00:00', 'Complete Time': '2026-11-12 10:00:00',
          'First Pause Time': '2026-11-10 10:00:00', 'First Resume Time': '2026-11-10 13:00:00'}
    c = _caso_integratel(cm, 'CM-1', ahora)
    # 10 h − 3 h de pausa = 7 h ≤ 8 h: cumple, aunque el último cierre (rechazo) fue días después.
    assert c['fin'] == '2026-11-10 18:00:00' and c['pausa'] == 180 and c['objetivo'] == 480
    assert c['sla_cobra'] == 'normal' and c['rechazos'] == 1
    pm = {'Task Type': 'PM', 'Task Status': 'closed', 'Dispatch Time': '2026-11-10 08:00:00',
          'First Complete Time': '2026-11-11 09:00:00', 'Require Finish Time': '2026-11-11 08:00:00'}
    assert _caso_integratel(pm, 'PM-1', ahora)['sla_cobra'] == 'sla_violation'
    assert _caso_integratel({'Task Type': 'CM', 'Task Status': 'canceled'}, 'CM-2', ahora) is None


def test_integratel_reabierto_cuenta_hasta_el_primer_cierre_y_omite_plm():
    from datetime import datetime
    from blueprints.sla import _caso_integratel
    d = {'Task Id': 'CM-1', 'Task Type': 'CM', 'Task Status': 'inprocess', 'Sla': '480',
         'Fault First Occur Time': '2026-11-04 08:40:00', 'Dispatch Time': '2026-11-04 08:48:43',
         'First Complete Time': '2026-11-04 14:37:50', 'Complete Time': '2026-11-06 10:00:00', 'Sla Status': 'normal'}
    c = _caso_integratel(d, 'CM-1', datetime(2026, 11, 17, 10, 0))
    assert c['cerrado'] is True and c['fin'] == '2026-11-04 14:37:50' and c['sla_cobra'] == 'normal'
    assert c['inicio'] == '2026-11-04 08:40:00'  # Fault First Occur Time, no Dispatch Time
    abierto = _caso_integratel({**d, 'First Complete Time': '', 'Complete Time': ''}, 'CM-1', datetime(2026, 11, 17, 10, 0))
    assert abierto['cerrado'] is False and abierto['fin'] == ''
    # PLM se omite en todos los proyectos.
    assert _caso_integratel({**d, 'Task Type': 'PLM'}, 'PLM-1', datetime(2026, 11, 17, 10, 0)) is None


def test_sla_claro_omite_plm_y_pm_usa_arrive():
    from services.sla_calculo import calcular
    # PM: Arrive Time (09:30) -> Complete Time (11:00) = 90 min = SLA Hour.
    pm = calcular('CLARO', {'Ticket Id': 'PM-1', 'Task Type': 'PM', 'Task Status': 'completed',
                            'Dispatch Time': '2026-11-10 08:00:00', 'Arrive Time': '2026-11-10 09:30:00',
                            'Complete Time': '2026-11-10 11:00:00', 'SLA Hour': '90', 'SLA Status': 'normal'}, 'PM-1')
    assert pm['inicio'] == '2026-11-10 09:30:00' and pm['sla_status'] == 'normal'
    plm = {'Ticket Id': 'PLM-1', 'Task Type': 'PLM', 'Task Status': 'inprocess', 'Arrive Time': '2026-11-10 09:00:00', 'SLA Hour': '240'}
    assert calcular('CLARO', plm, 'PLM-1') is None
    plm_entel = {'Ticket ID': 'PLM-2', 'Ticket Status': 'Completed', 'dispatch_time': '2026-11-10 08:00:00',
                 'Closure Time': '2026-11-10 09:00:00', 'SLA Target Time': '2026-11-10 12:00:00'}
    assert calcular('ENTEL', plm_entel, 'PLM-2') is None


def test_sla_entel_dispatch_a_closure_contra_target():
    from services.sla_calculo import calcular
    base = {'Ticket ID': 'CM-E1', 'Ticket Status': 'Completed', 'Fault Level(create)': 'Media',
            'Task Category(create)': 'Energía & Clima',
            'dispatch_time': '2026-12-20 08:00:00', 'Closure Time': '2026-12-20 18:00:00',
            'SubmitTime(complete)': '2026-12-20 17:50:00', 'SLA Target Time': '2026-12-21 08:00:00',
            'SLA Status': 'sla_violation'}
    r = calcular('ENTEL', base, 'CM-E1')
    assert r['inicio'] == '2026-12-20 08:00:00' and r['fin'] == '2026-12-20 18:00:00'
    assert r['objetivo'] == 1440 and r['sla_status'] == 'normal'
    assert calcular('ENTEL', {**base, 'Closure Time': '2026-12-21 09:00:00'}, 'CM-E1')['sla_status'] == 'sla_violation'
    pm = {'Ticket ID': 'PM-E1', 'Ticket Status': 'Completed', 'dispatch_time': '2026-12-20 08:00:00',
          'Closure Time': '2026-12-20 11:00:00', 'SLA Target Time': '2026-12-20 12:00:00'}
    rp = calcular('ENTEL', pm, 'PM-E1')
    assert rp['objetivo'] == 240 and rp['sla_status'] == 'normal'


def test_sla_integratel_pm_usa_dispatch_y_require_finish():
    from services.sla_calculo import calcular
    pm = {'Task Id': 'PM-I1', 'Task Type': 'PM', 'Task Status': 'completed',
          'Createtime': '2026-12-17 10:46:42', 'Dispatch Time': '2026-12-17 10:59:43',
          'First Complete Time': '2026-12-17 12:38:43', 'Require Finish Time': '2026-12-31 00:00:00',
          'Sla Status': 'normal'}
    r = calcular('INTEGRATEL', pm, 'PM-I1')
    assert r['inicio'] == '2026-12-17 10:59:43' and r['fin'] == '2026-12-17 12:38:43'
    assert r['sla_status'] == 'normal' and r['objetivo'] > 0

def test_sla_abierto_vencido_no_se_muestra_como_normal():
    from datetime import datetime
    from services.sla_calculo import calcular
    abierto = {'Ticket Id': 'CM-AB-1', 'Task Type': 'CM', 'Task Status': 'inprocess',
               'Dispatch Time': '2026-12-20 08:00:00', 'SLA Hour': '240', 'SLA Status': 'normal'}
    r = calcular('CLARO', abierto, 'CM-AB-1', ahora=datetime(2026, 12, 20, 14, 0))
    assert r['cerrado'] is False and r['sla_status'] == 'sla_violation'
    assert r['sla_status_original'] == 'normal'
    vigente = calcular('CLARO', abierto, 'CM-AB-1', ahora=datetime(2026, 12, 20, 10, 0))
    assert vigente['sla_status'] == 'normal'


def test_sla_tiene_switch_k1_k2_k3_y_nav_sla_primero():
    # La plantilla SLA ya usa K1/K2/K3 en lugar del selector de tipo.
    from pathlib import Path
    html = Path('templates/sla.html').read_text(encoding='utf-8')
    assert 'data-k="k1"' in html and 'data-k="k2"' in html and 'data-k="k3"' in html
    assert 'data-tipo=' not in html
    # Filtros desplegables: panel cerrado por defecto, mes actual seleccionado y filtros clave.
    assert 'id="sla-filtros-btn"' in html and 'id="sla-filtros-panel" hidden' in html
    assert 'id="sla-f-periodo"' in html and 'value="mes" selected' in html
    for campo in ('sla-f-mes', 'sla-f-estado', 'sla-f-categoria', 'sla-f-office',
                  'sla-f-tecnico', 'sla-f-prioridad', 'sla-f-site', 'sla-f-sla-status'):
        assert f'id="{campo}"' in html
    # Los filtros son de lista y permiten selección múltiple (el estado ya no es una fila de chips).
    assert 'id="sla-filtros"' not in html and 'sla-chip' not in html
    for clave in ('estado', 'categoria', 'oficina', 'tecnico', 'prioridad', 'site', 'sla_status'):
        assert f'data-multi="{clave}"' in html
    script = Path('static/js/sla.js').read_text(encoding='utf-8')
    assert 'sincronizarMulti' in script and 'abrirMulti' in script
    script = Path('static/js/sla.js').read_text(encoding='utf-8')
    assert "periodo = 'mes'" in script and 'MES_ACTUAL' in script
    assert 'pintarK3' in script and 'sla-k3-resumen' in html
    # El buscador de ticket es el de la barra superior, no uno duplicado en filtros.
    assert 'sla-f-ticket' not in html
    nav = Path('templates/_flm_selector_vista.html').read_text(encoding='utf-8')
    assert nav.index("'SLA'") < nav.index("'Tickets'")
    assert 'Cuadrillas' not in nav and 'Actividad' not in nav
