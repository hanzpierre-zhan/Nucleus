import json

from db import db
from models import NucleusData, Proyecto


def test_aprobada_sin_tipo_no_se_marca_atendida():
    from blueprints.cot_new import pestana_de, estado_operativo
    datos = {'ESTADO COTIZACION': 'Aprobado'}
    assert pestana_de(datos) == 'cliente'
    assert estado_operativo(datos) == 'Pdt. ejecutar'


def test_excel_conserva_tipo_en_etapas_de_pago():
    from blueprints.cot_new import interaccion_excel
    for etapa in ('cajachica', 'transito', 'proveedor', 'oc'):
        datos = {'TIPO GASTO APROBACION': 'Proveedor', 'pestanas': [etapa]}
        assert interaccion_excel(datos) == 'Proveedor'


def _cot(app, estado, extra=None):
    with app.app_context():
        pid = Proyecto.query.filter_by(nombre='Cotizaciones').one().id
        datos = {'N° COTIZACION': 'QA-EDIT-' + estado[:3], 'ESTADO COTIZACION': estado, 'GENERADA': '1', 'MOTIVO': 'antes',
                 'ITEMS_JSON': '[]', **(extra or {})}
        fila = NucleusData(proyecto_id=pid, key_value=datos['N° COTIZACION'], data_json=json.dumps(datos))
        db.session.add(fila); db.session.commit()
        return pid, fila.id, fila.key_value


def test_editar_en_cliente_antes_de_aprobar(app, auth_client):
    pid, rid, key = _cot(app, 'En Aprobación')
    try:
        r = auth_client.post('/api/cot-new/guardar', json={'key': key, 'data': {'MOTIVO': 'después'}})
        assert r.status_code == 200, r.get_data(as_text=True)
        with app.app_context():
            assert json.loads(db.session.get(NucleusData, rid).data_json)['MOTIVO'] == 'después'
    finally:
        with app.app_context():
            db.session.delete(db.session.get(NucleusData, rid)); db.session.commit()


def test_admin_campos_ofrece_opciones_para_el_estado(app, auth_client):
    """El campo ESTADO COTIZACION viaja con las opciones configuradas para el desplegable."""
    from models import AppConfig
    pid, rid, key = _cot(app, 'Atendido')
    opciones = ['Pdt. Cotización', 'En Aprobación', 'Atendido']
    try:
        with app.app_context():
            config = AppConfig.query.filter_by(proyecto_id=pid, clave='manual_columns').first()
            previo = config.valor if config else None
            columnas = json.loads(previo or '[]')
            columnas = [c for c in columnas if str(c.get('nombre', '')).strip().upper() != 'ESTADO COTIZACION']
            columnas.append({'nombre': 'ESTADO COTIZACION', 'tipo': 'lista', 'opciones': opciones})
            if config is None:
                config = AppConfig(proyecto_id=pid, clave='manual_columns')
                db.session.add(config)
            config.valor = json.dumps(columnas)
            db.session.commit()
        r = auth_client.get('/api/cot-new/admin-campos?key=' + key)
        assert r.status_code == 200, r.get_data(as_text=True)
        campos = {c['campo']: c for c in r.json['campos']}
        assert campos['ESTADO COTIZACION']['valor'] == 'Atendido'
        assert campos['ESTADO COTIZACION']['opciones'] == opciones
        assert 'opciones' not in campos['MOTIVO']
    finally:
        with app.app_context():
            config = AppConfig.query.filter_by(proyecto_id=pid, clave='manual_columns').first()
            if config is not None:
                if previo is None:
                    db.session.delete(config)
                else:
                    config.valor = previo
            fila = db.session.get(NucleusData, rid)
            if fila is not None:
                db.session.delete(fila)
            db.session.commit()
