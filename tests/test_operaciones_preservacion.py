"""Regresión: ninguna foto ni dato guardado debe desaparecer al editar, documentar o quitar de la ficha."""
import json
import os

from flask import current_app

from db import db
from models import NucleusData, NucleusHistory, Proyecto
from services.operaciones_modulo import fila_operacion, fotos_ficha_sustento


def _ficha_ejemplo(wo='WO-OP-1'):
    return {
        'wo': wo,
        'site_name': 'SITE PRUEBA',
        'location_picture': '/api/cotizacion/sustento/ubicacion/1/ubic.jpg',
        'item_photos': {'item-1': [{'url': '/api/cotizacion/sustento/foto/1/item.jpg', 'phase': 'before'}]},
        'item_details': {'item-1': {'unit': 'EACH', 'remarks': 'conservar'}},
        'dato_interno': 'no borrar',
    }


def test_fotos_ficha_reune_todas_las_fuentes():
    datos = {
        '_SUSTENTO_FICHAS': {'wo-op-1': _ficha_ejemplo()},
        '_SUSTENTOS_ADICIONALES': {'otro': {'_EVIDENCIA_PROCESO': json.dumps(['/adicional.jpg']), '_EVIDENCIA_INICIO': '[]'}},
        '_EVIDENCIA_INICIO': json.dumps(['/antigua.jpg']),
        '_EVIDENCIA_PROCESO': '[]',
        '_EVIDENCIA_CIERRE': '',
    }
    fotos = fotos_ficha_sustento(datos)
    for url in ('/api/cotizacion/sustento/ubicacion/1/ubic.jpg',
                '/api/cotizacion/sustento/foto/1/item.jpg', '/adicional.jpg', '/antigua.jpg'):
        assert url in fotos


def test_documentado_muestra_fotos_de_ficha_aunque_el_reporte_sea_antiguo():
    datos = {
        'CLIENTE': 'CLARO', 'ESTADO COTIZACION': 'Atendido', 'OP_ESTADO': 'documentado',
        'OP_REPORTE': {'fecha': '2026-12-12', 'comentario': 'Listo', 'fotos': ['/reporte.jpg']},
        '_SUSTENTO_FICHAS': {'wo-op-1': _ficha_ejemplo()},
    }
    fila = fila_operacion(1, 'COT-OP-TEST', datos)
    fotos = fila['reporte']['fotos']
    assert '/reporte.jpg' in fotos
    assert '/api/cotizacion/sustento/ubicacion/1/ubic.jpg' in fotos
    assert '/api/cotizacion/sustento/foto/1/item.jpg' in fotos
    assert fila['estado'] == 'documentado' and fila['estatus'] == 'Conforme'


def test_documentar_desde_operaciones_conserva_fotos_datos_y_reporte(app, auth_client):
    with app.app_context():
        cot = Proyecto.query.filter_by(nombre='Cotizaciones').one()
        row = NucleusData(proyecto_id=cot.id, key_value='COT-OP-PRES', data_json=json.dumps({
            'N° COTIZACION': 'COT-OP-PRES', 'CLIENTE': 'CLARO', 'ESTADO COTIZACION': 'Aprobado',
            'NUMERO WO': 'WO-OP-1', 'FECHA APROBACION': '2026-12-10 10:00:00',
            'OP_ESTADO': 'culminado', 'OP_ESTATUS': 'Pendiente de evidencia',
            'OP_FECHA_FIN': '2026-12-12',
            'OP_REPORTE': {'fotos': ['/reporte-viejo.jpg'], 'comentario': 'comentario anterior', 'otro': 'conservar'},
            'OP_COMPROBANTE_FOTO': '/comprobante.jpg', 'FOTO PAGO': '/pago.jpg',
            '_EVIDENCIA_INICIO': json.dumps(['/evidencia-antigua.jpg']),
            '_SUSTENTO_FICHAS': {'wo-op-1': _ficha_ejemplo()},
        }))
        db.session.add(row); db.session.commit()
        cot_id, row_id = cot.id, row.id
    try:
        auth_client.get('/switch_project/%s' % cot_id)
        borrador = auth_client.post('/api/cotizacion/sustento/wo', headers={'X-Nucleus-Operaciones': '1'}, json={
            'key': 'COT-OP-PRES', 'wo': 'WO-OP-1', 'evidencia': {}, 'modo_pdf': False,
        })
        assert borrador.status_code == 200, borrador.json
        assert borrador.json['newData']['_SUSTENTO_MODO'] == 'ficha'
        assert borrador.json['newData']['OP_ESTADO'] == 'culminado'
        r = auth_client.post('/api/cotizacion/sustento/guardar', headers={'X-Nucleus-Operaciones': '1'}, json={
            'key': 'COT-OP-PRES', 'wo': 'WO-OP-1', 'evidencia': {}, 'manual': {'region': 'LIMA'}, 'operaciones': True,
        })
        assert r.status_code == 200, r.json
        nd = r.json['newData']
        assert nd['OP_ESTADO'] == 'documentado' and nd['OP_ESTATUS'] == 'Conforme'
        assert nd['ESTADO COTIZACION'] == 'Aprobado'  # no se envía a Atendido
        ficha = nd['_SUSTENTO_FICHAS']['wo-op-1']
        assert ficha['location_picture'] == '/api/cotizacion/sustento/ubicacion/1/ubic.jpg'
        assert ficha['item_photos']['item-1'][0]['url'] == '/api/cotizacion/sustento/foto/1/item.jpg'
        assert ficha['dato_interno'] == 'no borrar'
        assert ficha['region'] == 'LIMA' and ficha['site_name'] == 'SITE PRUEBA'
        reporte = nd['OP_REPORTE']
        for url in ('/reporte-viejo.jpg', '/api/cotizacion/sustento/ubicacion/1/ubic.jpg',
                    '/api/cotizacion/sustento/foto/1/item.jpg', '/evidencia-antigua.jpg',
                    '/comprobante.jpg', '/pago.jpg'):
            assert url in reporte['fotos'], url
        assert reporte['comentario'] == 'comentario anterior' and reporte['otro'] == 'conservar'
        assert nd['OP_COMPROBANTE_FOTO'] == '/comprobante.jpg'
    finally:
        with app.app_context():
            NucleusData.query.filter_by(id=row_id).delete(synchronize_session=False)
            NucleusHistory.query.filter_by(key_value='COT-OP-PRES').delete(synchronize_session=False)
            db.session.commit()


def test_quitar_foto_de_ficha_conserva_archivo_e_historial(app, auth_client):
    with app.app_context():
        cot = Proyecto.query.filter_by(nombre='Cotizaciones').one()
        row = NucleusData(proyecto_id=cot.id, key_value='COT-OP-QUITAR', data_json=json.dumps({
            'N° COTIZACION': 'COT-OP-QUITAR', 'CLIENTE': 'CLARO', 'ESTADO COTIZACION': 'Atendido', 'NUMERO WO': '',
        }))
        db.session.add(row); db.session.commit()
        cot_id, row_id = cot.id, row.id
        nombre = ('b' * 32) + '.jpg'
        url = '/api/cotizacion/sustento/ubicacion/%d/%s' % (row_id, nombre)
        d = json.loads(row.data_json)
        d['_SUSTENTO_FICHAS'] = {'': {'wo': '', 'location_picture': url,
                                      'item_photos': {'x': [{'url': '/otra.jpg', 'phase': 'before'}]}}}
        row.data_json = json.dumps(d); db.session.commit()
        original = row.data_json
        carpeta = os.path.join(current_app.config['EVIDENCIA_DIR'], 'cot_ubicacion', str(row_id))
        os.makedirs(carpeta, exist_ok=True)
        ruta = os.path.join(carpeta, nombre)
        with open(ruta, 'wb') as archivo:
            archivo.write(b'foto')
    try:
        auth_client.get('/switch_project/%s' % cot_id)
        r = auth_client.post('/api/cotizacion/sustento/foto/eliminar', json={'key': 'COT-OP-QUITAR', 'wo': '', 'url': url})
        assert r.status_code == 200, r.json
        assert os.path.isfile(ruta)  # el archivo no se borra del almacenamiento
        with app.app_context():
            d = json.loads(db.session.get(NucleusData, row_id).data_json)
            assert 'location_picture' not in d['_SUSTENTO_FICHAS']['']
            assert d['_SUSTENTO_FICHAS']['']['item_photos']['x'][0]['url'] == '/otra.jpg'
            assert NucleusHistory.query.filter_by(proyecto_id=cot_id, key_value='COT-OP-QUITAR', data_json=original).count() == 1
    finally:
        with app.app_context():
            NucleusData.query.filter_by(id=row_id).delete(synchronize_session=False)
            NucleusHistory.query.filter_by(key_value='COT-OP-QUITAR').delete(synchronize_session=False)
            db.session.commit()
        try:
            os.remove(ruta)
            os.rmdir(carpeta)
        except OSError:
            pass
