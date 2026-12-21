import json

from db import db
from models import NucleusData, Proyecto
from services import operaciones_modulo as op
from services.sustento import efectivos
from test_sustento_por_wo import caso  # noqa: F401


def test_programar_y_culminar_llenan_las_fechas_de_la_ficha(app):
    clave = 'QA-FECHA-OP'
    with app.app_context():
        pid = Proyecto.query.filter_by(nombre='Cotizaciones').one().id
        db.session.add(NucleusData(proyecto_id=pid, key_value=clave, data_json=json.dumps({
            'N° COTIZACION': clave, 'CLIENTE': 'CLARO', 'NOMBRE SITE': 'QA-SITE', 'NUMERO WO': 'WO-FECHA-1',
            'FECHA': '2026-12-19 10:00', 'ESTADO COTIZACION': 'Aprobado', 'FECHA APROBACION': '2026-12-19 10:05:00',
            'TIPO GASTO APROBACION': 'Caja Chica', 'OP_ESTADO': 'pdt_programar', 'SUB TOTAL + FEE': '100.00',
        })))
        db.session.commit()
    try:
        with app.app_context():
            programado = op.accion_operacion(clave, 'programar', {'fecha_inicio': '2026-12-20', 'responsable': 'Ana'}, 'zeno')
            assert programado['fecha_programada'] == '2026-12-20'
            fila = NucleusData.query.filter_by(proyecto_id=pid, key_value=clave).one()
            datos = json.loads(fila.data_json)
            assert datos['INICIO EJECUCION'] == '2026-12-20 00:00:00'
            assert datos['FECHA INICIO OBRA'] == '2026-12-20'
            assert datos['_EJECUCION_WO']['wo-fecha-1']['inicio'] == '2026-12-20 00:00:00'
            assert efectivos(datos, {}, True)['INICIO EJECUCION'] == '2026-12-20 00:00:00'
            assert efectivos(datos, {}, False)['INICIO EJECUCION'] == '2026-12-20 00:00:00'
            culminado = op.accion_operacion(clave, 'culminar', {'fecha_fin': '2026-12-21'}, 'zeno')
            assert culminado['fecha_fin'] == '2026-12-21'
            fila = NucleusData.query.filter_by(proyecto_id=pid, key_value=clave).one()
            datos = json.loads(fila.data_json)
            assert datos['FIN EJECUCION'] == '2026-12-21 00:00:00'
            assert datos['FECHA FIN OBRA'] == '2026-12-21'
            assert datos['_EJECUCION_WO']['wo-fecha-1']['fin'] == '2026-12-21 00:00:00'
            assert efectivos(datos, {}, True)['FIN EJECUCION'] == '2026-12-21 00:00:00'
    finally:
        with app.app_context():
            NucleusData.query.filter_by(proyecto_id=pid, key_value=clave).delete()
            db.session.commit()


def test_fechas_de_la_ficha_actualizan_programacion_y_culminado(app, auth_client, caso):
    auth_client.get('/switch_project/%s' % caso['cot'])
    r = auth_client.post('/api/cotizacion/sustento/wo', json={
        'key': 'COT-SUST-TEST', 'wo': 'WO-SUST-1',
        'evidencia': {'INICIO EJECUCION': '2026-11-02 07:15:00', 'FIN EJECUCION': '2026-11-02 18:00:00'},
    })
    assert r.status_code == 200, r.json
    with app.app_context():
        d = json.loads(db.session.get(NucleusData, caso['ids'][2]).data_json)
        assert d['OP_FECHA_PROGRAMADA'] == '2026-11-02'
        assert d['OP_FECHA_FIN'] == '2026-11-02'
        wo1 = json.loads(db.session.get(NucleusData, caso['ids'][0]).data_json)
        assert efectivos(d, wo1, False)['INICIO EJECUCION'] == '2026-11-02 07:15:00'
        # Un WO sin fecha propia toma la fecha de programación / culminación de Operaciones.
        wo2 = efectivos(d, {}, False)
        assert wo2['INICIO EJECUCION'] == '2026-11-02 00:00:00'
        assert wo2['FIN EJECUCION'] == '2026-11-02 00:00:00'
