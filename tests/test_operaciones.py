"""Analytics › Operaciones: técnicos sin ticket, tickets abiertos demasiado tiempo y mapeo con Dataper."""
import json
from datetime import datetime, timedelta

from db import db
from models import AppConfig, NucleusData, Proyecto
from services.operaciones import FUERA, indicadores

AHORA = datetime(2026, 11, 30, 12, 0, 0)


def h(horas):
    return (AHORA - timedelta(hours=horas)).strftime('%Y-%m-%d %H:%M:%S')


DATAPER = [
    {'DOCUMENTO': '111', 'TECNICO': 'JUAN CARLOS PEREZ DIAZ', 'CARGO': 'TÉCNICO ESPECIALISTA', 'PROYECTO': 'FLM - CLARO', 'ESTADO': 'ACTIVO', 'DEPARTAMENTO': 'LIMA'},
    {'DOCUMENTO': '222', 'TECNICO': 'ANA LUCIA RAMOS', 'CARGO': 'TÉCNICO JUNIOR', 'PROYECTO': 'FLM - CLARO', 'ESTADO': 'ACTIVO', 'DEPARTAMENTO': 'ICA'},
    {'DOCUMENTO': '333', 'TECNICO': 'LUIS TORRES VEGA', 'CARGO': 'TECNICO DE TELECOMUNICACIONES', 'PROYECTO': 'FLM - CLARO', 'ESTADO': 'ACTIVO'},
    {'DOCUMENTO': '444', 'TECNICO': 'MARIA SUPERVISORA', 'CARGO': 'SUPERVISOR', 'PROYECTO': 'FLM - CLARO', 'ESTADO': 'ACTIVO'},
    {'DOCUMENTO': '555', 'TECNICO': 'PEDRO CESADO', 'CARGO': 'TÉCNICO JUNIOR', 'PROYECTO': 'FLM - CLARO', 'ESTADO': 'CESADO'},
]


def ticket(tid, nombre, estado, despacho=None, cierre=None, oficina='HUAWEI LIMA OESTE', **extra):
    return {'Ticket Id': tid, 'Assign To FME Full Name': nombre, 'Task Status': estado, 'Dispatch Time': despacho or '',
            'Complete Time': cierre or '', 'FM  Office Site': oficina, 'Site Name': 'SITE ' + tid, 'Task Type': 'CM', **extra}


def test_alertas_y_cruce_por_palabras():
    tickets = [
        # Mismo técnico con el nombre en otro orden y sin tildes.
        ticket('CM-1', 'Perez Diaz, Juan Carlos', 'inprocess', h(30)),
        ticket('CM-2', 'JUAN CARLOS PEREZ DIAZ', 'dispatched', h(1)),
        ticket('CM-3', 'JUAN CARLOS PEREZ DIAZ', 'completed', h(5), h(2)),
        # Solo parte del nombre: única persona que lo contiene.
        ticket('CM-4', 'ANA RAMOS', 'accepted', h(6), oficina='HUAWEI CENTRO ICA', **{'Depart Time': h(5)}),
        # Nadie de Dataper.
        ticket('CM-5', 'EXTERNO DESCONOCIDO', 'dispatched', h(2)),
        ticket('CM-6', 'LUIS TORRES VEGA', 'completed', h(30), h(26)),
    ]
    d = indicadores(tickets, DATAPER, ahora=AHORA)
    filas = {f['documento'] or f['nombre']: f for f in d['filas']}
    assert '444' not in filas and '555' not in filas  # supervisor y cesado fuera
    juan = filas['111']
    assert juan['abiertos'] == 2 and juan['ticket'] == 'CM-2' and juan['estado'] == 'Asignado'
    assert juan['alerta'] == '+24 h' and juan['hoy'] == 1 and juan['zona'] == 'Lima Oeste'
    ana = filas['222']
    assert ana['estado'] == 'En ruta' and ana['alerta'] == 'Lento' and ana['zona'] == 'Ica'
    luis = filas['333']
    assert luis['estado'] == 'Disponible' and luis['alerta'] == 'Sin trabajo' and luis['libre'] == '1 d 2 h' and luis['hoy'] == 0
    externo = filas['EXTERNO DESCONOCIDO']
    assert externo['en_dataper'] is False and d['sin_cruzar'] == ['EXTERNO DESCONOCIDO']
    # Primero las alertas más graves dentro de cada zona.
    lima = [f['nombre'] for f in d['filas'] if f['zona'] == 'Lima Oeste']
    assert lima[:2] == ['LUIS TORRES VEGA', 'JUAN CARLOS PEREZ DIAZ']  # sin trabajo, luego +24 h


def test_mapeo_asigna_o_oculta():
    tickets = [ticket('CM-1', 'J. PEREZ', 'dispatched', h(1)), ticket('CM-2', 'OTRA EMPRESA', 'dispatched', h(1))]
    d = indicadores(tickets, DATAPER, ahora=AHORA, mapeo={'J PEREZ': '111', 'OTRA EMPRESA': FUERA})
    assert d['sin_cruzar'] == []
    juan = next(f for f in d['filas'] if f['documento'] == '111')
    assert juan['ticket'] == 'CM-1'
    assert not any(f['nombre'] == 'OTRA EMPRESA' for f in d['filas'])


def test_pagina_y_guardar_mapeo(app, auth_client):
    with app.app_context():
        claro = Proyecto.query.filter_by(nombre='FLM - CLARO').one().id
        dataper = Proyecto.query.filter_by(nombre='Dataper').first()
        creado = dataper is None
        if creado:
            dataper = Proyecto(nombre='Dataper'); db.session.add(dataper); db.session.commit()
        ahora = (datetime.utcnow() - timedelta(hours=5)).strftime('%Y-%m-%d %H:%M:%S')
        filas = [NucleusData(proyecto_id=dataper.id, key_value='OP-999', data_json=json.dumps(
                     {'DOCUMENTO': 'OP-999', 'TECNICO': 'TECNICO PRUEBA OPERACIONES', 'CARGO': 'TÉCNICO JUNIOR', 'PROYECTO': 'FLM - CLARO', 'ESTADO': 'ACTIVO'})),
                 NucleusData(proyecto_id=claro, key_value='CM-OP-1', data_json=json.dumps(ticket('CM-OP-1', 'NOMBRE RARO OPERACIONES', 'dispatched', ahora)))]
        db.session.add_all(filas); db.session.commit()
        ids = [f.id for f in filas]
    try:
        r = auth_client.get('/seguimiento')
        assert r.status_code == 200
        assert auth_client.get('/analytics/operaciones').status_code == 302
        html = r.get_data(as_text=True)
        assert 'TECNICO PRUEBA OPERACIONES' in html and 'NOMBRE RARO OPERACIONES' in html
        assert 'data-nav="/seguimiento"' not in html
        for proyecto in ('FLM - CLARO', 'FLM - ENTEL', 'FLM - INTEGRATEL', 'FLM - PEXT'):
            with app.app_context():
                pid = Proyecto.query.filter_by(nombre=proyecto).one().id
            tickets = auth_client.get(f'/switch_project/{pid}?next=/', follow_redirects=True).text
            assert 'Cambiar vista' in tickets and 'vista%3Dactividad' in tickets
            for vista in ('cuadrillas', 'actividad'):
                respuesta = auth_client.get(f'/?vista={vista}')
                assert respuesta.status_code == 200
                assert f'data-vista-inicial="{vista}"' in respuesta.text
                assert 'class="op-barra-flm"' in respuesta.text and 'flm-selector-vista' in respuesta.text  # misma barra que Tickets
        with auth_client.session_transaction() as s:
            token = s['operaciones_csrf']
        assert auth_client.post('/seguimiento/mapeo', json={'nombre': 'NOMBRE RARO OPERACIONES', 'documento': 'OP-999'}).status_code == 403
        r = auth_client.post('/seguimiento/mapeo', json={'nombre': 'NOMBRE RARO OPERACIONES', 'documento': 'NO-EXISTE'}, headers={'X-CSRF-Token': token})
        assert r.status_code == 400
        r = auth_client.post('/seguimiento/mapeo', json={'nombre': 'Nombre Raro Operaciones', 'documento': 'OP-999'}, headers={'X-CSRF-Token': token})
        assert r.status_code == 200
        with app.app_context():
            assert json.loads(AppConfig.query.filter_by(proyecto_id=claro, clave='operaciones_mapeo').one().valor) == {'NOMBRE RARO OPERACIONES': 'OP-999'}
        datos = auth_client.get('/seguimiento').get_data(as_text=True)
        assert '"sin_cruzar": []' in datos.replace('"sin_cruzar":[]', '"sin_cruzar": []')
    finally:
        with app.app_context():
            NucleusData.query.filter(NucleusData.id.in_(ids)).delete(synchronize_session=False)
            AppConfig.query.filter_by(proyecto_id=claro, clave='operaciones_mapeo').delete()
            if creado:
                db.session.delete(db.session.get(Proyecto, dataper.id))
            db.session.commit()


def test_dashboard_claro_zona_supervisor_hijo_y_recover():
    from services.dashboard_dor import indicadores as dor
    dataper = [dict(DATAPER[0], SUPERVISOR='MARIA SUPERVISORA')]
    tickets = [
        {'Ticket Id': 'CM-A', 'Task Type': 'CM', 'Task Status': 'inprocess', 'Create Time': h(5), 'Dispatch Time': h(4), 'FM  Office Site': 'HUAWEI CENTRO ICA',
         'Assign To FME Full Name': 'Perez Diaz Juan Carlos', 'Suspend State': 'recover', 'associateorderid': 'CM-20261101-00000001'},
        {'Ticket Id': 'CM-B', 'Task Type': 'CM', 'Task Status': 'dispatched', 'Create Time': h(5), 'Dispatch Time': h(4), 'FM  Office Site': 'LIMA OESTE CLARO',
         'Assign To FME Full Name': 'OTRO TECNICO', 'associateorderid': 'INC-1'},
    ]
    d = dor(tickets, 'CLARO', dataper)
    a, b = d['rows']
    assert a['zona'] == 'Ica' and a['supervisor'] == 'MARIA SUPERVISORA' and a['hijo'] is True and a['recover'] is True
    assert b['zona'] == 'Lima Oeste' and b['supervisor'] == 'No está en Dataper' and b['hijo'] is False
    assert d['detalle_claro'] is True and d['plantilla'] == 1
    # Otros proyectos no cambian.
    assert 'zona' not in dor([dict(tickets[0], **{'Task Id': 'CM-A', 'Fm Office': 'X'})], 'INTEGRATEL')['rows'][0]


def test_cuadrilla_junta_titular_y_junior_y_actividad_por_dia():
    dataper = DATAPER + [{'DOCUMENTO': '666', 'TECNICO': 'PEDRO JUNIOR SOTO', 'PRIMER NOMBRE': 'PEDRO', 'APELLIDO PATERNO': 'SOTO',
                          'CARGO': 'TÉCNICO JUNIOR', 'PROYECTO': 'FLM - CLARO', 'ESTADO': 'ACTIVO'}]
    tickets = [ticket('CM-1', 'JUAN CARLOS PEREZ DIAZ', 'inprocess', h(3), **{'Arrive Time': h(2), 'Platform Affected': 'RADIO'}),
               ticket('CM-2', 'JUAN CARLOS PEREZ DIAZ', 'completed', h(30), h(26)),
               ticket('CM-3', 'JUAN CARLOS PEREZ DIAZ', 'completed', h(10), h(5))]
    d = indicadores(tickets, dataper, ahora=AHORA, cuadrillas=[{'documento': '111', 'junior_documento': '666', 'junior_nombre': 'PEDRO JUNIOR SOTO'}])
    juan = next(f for f in d['filas'] if f['documento'] == '111')
    assert juan['acompanante'] == 'Pedro Soto' and juan['plataforma'] == 'RADIO' and juan['site_inicio'] == 'SITE CM-3'  # primer ticket del día
    assert not any(f['documento'] == '666' for f in d['filas'])  # el junior va en la fila de su titular
    assert d['backlog']['Lima Oeste']['EN ATENCIÓN'][0]['site'] == 'SITE CM-1'
    act = {a['nombre']: a for a in d['actividad']}
    assert act['JUAN CARLOS PEREZ DIAZ']['dias'] == {'2026-11-29': 1, '2026-11-30': 1}
    assert act['PEDRO JUNIOR SOTO']['dias'] == {} and len(d['dias']) == 90 and d['dias'][-1] == '2026-11-30'


def test_otros_proyectos_usan_sus_columnas(app, auth_client):
    dataper = [{'DOCUMENTO': '777', 'TECNICO': 'ANA PEXT ROJAS', 'CARGO': 'TÉCNICO ESPECIALISTA', 'PROYECTO': 'FLM - PEXT', 'ESTADO': 'ACTIVO'},
               {'DOCUMENTO': '888', 'TECNICO': 'LUIS ENTEL VEGA', 'CARGO': 'TÉCNICO JUNIOR', 'PROYECTO': 'FLM - ENTEL', 'ESTADO': 'ACTIVO'}]
    pext = [{'Número de WO': 'WO-1', 'Nombre de personal FLM asignado': 'ANA PEXT ROJAS', 'Estado de la tarea (WO State)': 'inprocess',
             '_fecha_dispatched': h(30), 'Departamento': 'lima', 'Nombre de Site': 'SITE P', 'Estado suspendido': 'YES', 'Alarma': 'Fibra cortada'},
            {'Número de WO': 'WO-2', 'Nombre de personal FLM asignado': 'ANA PEXT ROJAS', 'Estado de la tarea (WO State)': 'closed',
             'Fecha de creación (WO Creation date)': h(10), 'Fecha y hora de WO a estado complete': h(2), 'Departamento': 'lima'}]
    d = indicadores(pext, dataper, 'FLM - PEXT', ahora=AHORA)
    ana = d['filas'][0]
    assert ana['ticket'] == 'WO-1' and ana['zona'] == 'Lima' and ana['suspendido'] is True and ana['alerta'] == '+24 h' and ana['hoy'] == 1
    assert d['backlog']['Lima']['EN PAUSA'][0]['site'] == 'SITE P'
    entel = [{'Task ID(create)': 'T-1', 'assign_to_fme': 'LUIS ENTEL VEGA', 'Ticket Status': 'Completed', 'dispatch_time': h(8),
              'SubmitTime(complete)': h(1), 'fm_office': 'TRUJILLO_REGIÓN NORTE', 'Site Name(create)': 'SITE E'}]
    d = indicadores(entel, dataper, 'FLM - ENTEL', ahora=AHORA)
    luis = d['filas'][0]
    assert luis['estado'] == 'Disponible' and luis['hoy'] == 1 and luis['zona'] == 'Trujillo Region Norte'
    # La página acepta el proyecto en la URL.
    assert auth_client.get('/seguimiento?p=pext').status_code == 200


def test_cargos_iguales_a_dataper():
    from services.operaciones import cargo_grupo, es_tecnico
    # Dataper no reconoce "TL – jefe de Cuadrilla" ni "SPECIALIST": salen sin cargo, pero siguen siendo personal de campo.
    assert cargo_grupo('TL – jefe de Cuadrilla') == 'Sin cargo en Dataper' and es_tecnico('TL – jefe de Cuadrilla')
    assert cargo_grupo('SPECIALIST') == 'Sin cargo en Dataper' and es_tecnico('SPECIALIST')
    assert cargo_grupo('Junior') == 'Técnico junior' and cargo_grupo('TÉCNICO DE TELECOMUNICACIONES') == 'Técnico especialista'
    assert es_tecnico('Especialista') and not es_tecnico('SUPERVISOR') and not es_tecnico('GESTORA') and not es_tecnico('ADMINISTRATIVO')
