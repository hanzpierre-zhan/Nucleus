import io
import json

import pytest

from db import db
from models import Proyecto, NucleusData, RefacturableDetalle, Notificacion, NucleusHistory
from blueprints.cotizacion import _cot_en_proveedor


def test_items_importa_gasto_cobra_y_plantilla(auth_client):
    from openpyxl import load_workbook
    plantilla=auth_client.get('/api/cotizacion/items_template')
    assert plantilla.status_code==200
    wb=load_workbook(io.BytesIO(plantilla.data))
    assert any('GASTO COBRA' in str(v.formula1) for v in wb.active.data_validations.dataValidation)
    csv=b'TIPO,TEXTO EXPLICATIVO,UND,CANTIDAD,VALOR UNITARIO\nGASTO COBRA,Trabajo,Und,2,100\n'
    response=auth_client.post('/api/cotizacion/items_import',data={'file':(io.BytesIO(csv),'items.csv')})
    assert response.status_code==200,response.json
    assert response.json['items'][0]['tipo']=='GASTO COBRA'
    assert response.json['items'][0]['valor_total']=='200.0'

def test_aviso_cambio_estado_y_lectura(app, auth_client, cotizacion):
    from models import Notificacion
    pid, key = cotizacion
    auth_client.get('/switch_project/%s' % pid)
    respuesta = auth_client.post('/api/cotizacion/accion', json={'key': key, 'accion': 'conformar_aprobacion'})
    assert respuesta.status_code == 200, respuesta.json
    with app.app_context():
        aviso = Notificacion.query.filter_by(proyecto_id=pid, tipo='cotizacion_estado').order_by(Notificacion.id.desc()).first()
        assert aviso is not None
        assert key in aviso.texto and 'En Aprobación a Aprobado' in aviso.texto
        aviso_id = aviso.id
    listado = auth_client.get('/api/cotizacion/avisos')
    assert listado.status_code == 200
    assert any(a['id'] == aviso_id and not a['leida'] for a in listado.json['avisos'])
    assert auth_client.post('/api/cotizacion/avisos/leer', json={'ids': [aviso_id]}).status_code == 200
    assert any(a['id'] == aviso_id and a['leida'] for a in auth_client.get('/api/cotizacion/avisos').json['avisos'])
    auth_client.post('/api/cotizacion/accion', json={'key': key, 'accion': 'conformar_aprobacion'})
    with app.app_context():
        assert Notificacion.query.filter_by(proyecto_id=pid, tipo='cotizacion_estado').filter(Notificacion.texto.contains(key)).count() == 1


@pytest.fixture
def cotizacion(app, monkeypatch, tmp_path):
    import blueprints.cotizacion as modulo
    monkeypatch.setattr(modulo, '_cot_folder', lambda pid, key: str(tmp_path))
    monkeypatch.setattr(modulo, 'evidencia_usa_b2', lambda: False)
    with app.app_context():
        pid = Proyecto.query.filter_by(nombre='Cotizaciones').one().id
        fila = NucleusData(proyecto_id=pid, key_value='TEST-PROVEEDOR',
                           data_json=json.dumps({'ESTADO COTIZACION': 'En Aprobación', 'TIPO GASTO APROBACION':'Proveedor'}))
        db.session.add(fila)
        db.session.commit()
    yield pid, 'TEST-PROVEEDOR'
    with app.app_context():
        fila = NucleusData.query.filter_by(proyecto_id=pid, key_value='TEST-PROVEEDOR').first()
        if fila:
            rendicion = Proyecto.query.filter_by(nombre='Rendicion').one()
            NucleusData.query.filter_by(proyecto_id=rendicion.id, key_value='COT-'+str(fila.id)).delete()
            RefacturableDetalle.query.filter_by(origen_id=fila.id).delete()
        NucleusData.query.filter_by(proyecto_id=pid, key_value='TEST-PROVEEDOR').delete()
        Notificacion.query.filter_by(proyecto_id=pid).filter(Notificacion.texto.contains('TEST-PROVEEDOR')).delete(synchronize_session=False)
        NucleusHistory.query.filter_by(proyecto_id=pid,key_value='TEST-PROVEEDOR').delete(synchronize_session=False)
        db.session.commit()


def test_ficha_sustento_admite_pdf_y_excel_nada_mas(auth_client, cotizacion):
    pid, key = cotizacion
    auth_client.get('/switch_project/%s' % pid)
    for nombre, extension in (('ficha.pdf', '.pdf'), ('ficha.xlsx', '.xlsx'), ('ficha.xls', '.xls')):
        r = auth_client.post('/api/cotizacion/subir_sustento_pdf', data={
            'key': key, 'adjunto': (io.BytesIO(b'archivo de prueba'), nombre)})
        assert r.status_code == 200, r.json
        assert r.json['url'].split('?')[0].endswith(extension)
    malo = auth_client.post('/api/cotizacion/subir_sustento_pdf', data={
        'key': key, 'adjunto': (io.BytesIO(b'foto'), 'ficha.jpg')})
    assert malo.status_code == 400 and 'PDF o Excel' in malo.json['error']


def test_aprobar_con_proveedor_y_pdf(app, auth_client, cotizacion):
    pid, key = cotizacion
    contenido = b'%PDF-1.4\nProveedor test'
    subida = auth_client.post('/api/cotizacion/subir_cotizacion_proveedor', data={
        'key': key, 'adjunto': (io.BytesIO(contenido), 'oferta.pdf'),
    })
    assert subida.status_code == 200, subida.json
    url = subida.json['url']
    assert auth_client.get(url).data == contenido
    respuesta = auth_client.post('/api/cotizacion/accion', json={
        'key': key, 'accion': 'conformar_aprobacion',
        'nombre_proveedor': 'Proveedor SAC', 'adjunto_cotizacion_proveedor': url,
    })
    assert respuesta.status_code == 200, respuesta.json
    with app.app_context():
        datos = json.loads(NucleusData.query.filter_by(proyecto_id=pid, key_value=key).one().data_json)
        assert datos['NOMBRE DE PROVEEDOR'] == 'Proveedor SAC'
        assert datos['ADJUNTO COTIZACION PROVEEDOR'] == url
        assert datos['ESTADO COTIZACION'] == 'Aprobado'


def test_aprobacion_guarda_el_nombre_original_del_correo(app, auth_client, cotizacion):
    """El enlace guarda un nombre técnico; la aprobación conserva además el
    nombre original del archivo para poder mostrarlo en Liquidaciones."""
    pid, key = cotizacion
    subida = auth_client.post('/api/cotizacion/subir_correo', data={
        'key': key, 'adjunto': (io.BytesIO(b'correo outlook'), 'RE Aprobacion cotizacion.msg'),
    })
    assert subida.status_code == 200, subida.json
    assert subida.json['nombre'] == 'RE Aprobacion cotizacion.msg'
    respuesta = auth_client.post('/api/cotizacion/accion', json={
        'key': key, 'accion': 'conformar_aprobacion',
        'adjunto_correo': subida.json['url'], 'nombre_correo': subida.json['nombre'],
    })
    assert respuesta.status_code == 200, respuesta.json
    with app.app_context():
        datos = json.loads(NucleusData.query.filter_by(proyecto_id=pid, key_value=key).one().data_json)
        assert datos['ADJUNTO CORREO CLIENTE'] == subida.json['url']
        assert datos['NOMBRE CORREO CLIENTE'] == 'RE Aprobacion cotizacion.msg'


def test_aprobacion_proveedor_no_falla_por_una_rendicion_incompleta(app, auth_client, cotizacion):
    pid, key = cotizacion
    with app.app_context():
        proyecto = Proyecto.query.filter_by(nombre='Rendicion').one()
        anterior = NucleusData(proyecto_id=proyecto.id, key_value='TRANSITO-INCOMPLETO-TEST',
                               data_json=json.dumps({'ESTADO': 'TRANSITO', '_COTIZACION_ORIGEN': {'id': 1}}))
        db.session.add(anterior)
        db.session.commit()
        anterior_id = anterior.id
    try:
        subida = auth_client.post('/api/cotizacion/subir_correo', data={
            'key': key, 'adjunto': (io.BytesIO(b'correo outlook'), 'RE Aprobacion.msg'),
        })
        assert subida.status_code == 200, subida.json
        respuesta = auth_client.post('/api/cotizacion/accion', json={
            'key': key, 'accion': 'conformar_aprobacion', 'tipo_gasto_aprobacion': 'Proveedor',
            'adjunto_correo': subida.json['url'],
        })
        assert respuesta.status_code == 200, respuesta.json
        assert respuesta.json['estado'] == 'Aprobado'
        assert auth_client.get('/api/cot-new/lista').status_code == 200
        with app.app_context():
            datos = json.loads(NucleusData.query.filter_by(proyecto_id=pid, key_value=key).one().data_json)
            assert datos['ADJUNTO CORREO CLIENTE'] == subida.json['url']
    finally:
        with app.app_context():
            fila = db.session.get(NucleusData, anterior_id)
            db.session.delete(fila)
            db.session.commit()


def test_cargar_correo_de_aprobacion_no_escribe_cotizacion_hasta_aprobar(app, auth_client, cotizacion):
    pid, key = cotizacion
    with app.app_context():
        original = NucleusData.query.filter_by(proyecto_id=pid, key_value=key).one().data_json
    subida = auth_client.post('/api/cotizacion/subir_correo', data={
        'key': key, 'para_aprobacion': '1',
        'adjunto': (io.BytesIO(b'Subject: Conformidad cliente\r\n\r\nAprobado'), 'Correo cliente.eml'),
    })
    assert subida.status_code == 200, subida.json
    assert subida.json['recibo']
    with app.app_context():
        assert NucleusData.query.filter_by(proyecto_id=pid, key_value=key).one().data_json == original

    datos = {'key': key, 'accion': 'conformar_aprobacion', 'tipo_gasto_aprobacion': 'Caja Chica',
             'adjunto_correo': subida.json['url'], 'recibo_correo': subida.json['recibo']}
    invalida = auth_client.post('/api/cotizacion/accion', json={**datos, 'adjunto_correo': '/otro-correo'})
    assert invalida.status_code == 400
    respuesta = auth_client.post('/api/cotizacion/accion', json=datos)
    assert respuesta.status_code == 200, respuesta.json
    guardada = respuesta.json['newData']
    assert guardada['ESTADO COTIZACION'] == 'Aprobado'
    assert guardada['NOMBRE CORREO CLIENTE'] == 'Correo cliente.eml'
    assert list(guardada['_ADJUNTOS_ASUNTOS'].values()) == ['Conformidad cliente']
    assert auth_client.get(subida.json['url']).status_code == 200


def test_rechaza_archivo_ejecutable(auth_client, cotizacion):
    _, key = cotizacion
    respuesta = auth_client.post('/api/cotizacion/subir_cotizacion_proveedor', data={
        'key': key, 'adjunto': (io.BytesIO(b'alert(1)'), 'oferta.html'),
    })
    assert respuesta.status_code == 400


def test_no_acepta_enlace_externo(auth_client, cotizacion):
    _, key = cotizacion
    respuesta = auth_client.post('/api/cotizacion/accion', json={
        'key': key, 'accion': 'conformar_aprobacion',
        'adjunto_cotizacion_proveedor': 'javascript:alert(1)',
    })
    assert respuesta.status_code == 400


def test_subida_requiere_cotizacion_existente(auth_client, cotizacion):
    respuesta = auth_client.post('/api/cotizacion/subir_cotizacion_proveedor', data={
        'key': 'NO-EXISTE', 'adjunto': (io.BytesIO(b'%PDF'), 'oferta.pdf'),
    })
    assert respuesta.status_code == 404


def test_proveedor_paralelo_no_cambia_sustento(app, auth_client, cotizacion):
    pid, key = cotizacion
    aprobacion = auth_client.post('/api/cotizacion/accion', json={
        'key': key, 'accion': 'conformar_aprobacion',
    })
    assert aprobacion.status_code == 200
    assert aprobacion.json['pestania'] == 'sustentar'
    assert _cot_en_proveedor(aprobacion.json['newData'])
    factura = auth_client.post('/api/cotizacion/subir_factura_proveedor', data={
        'key': key, 'adjunto': (io.BytesIO(b'%PDF-1.4\nFactura'), 'factura.pdf'),
    })
    assert factura.status_code == 200
    assert auth_client.get(factura.json['url']).status_code == 200
    guardado = auth_client.post('/api/cotizacion/proveedor', json={
        'key': key, 'numero_factura': 'F001-123', 'numero_oc': 'OC-456', 'subtotal_factura': '90.25',
        'factura_proveedor': factura.json['url'],
    })
    assert guardado.status_code == 200
    assert guardado.json['newData']['ESTADO COTIZACION'] == 'Aprobado'
    assert guardado.json['newData']['NUMERO FACTURA PROVEEDOR'] == 'F001-123'
    assert guardado.json['newData']['NUMERO OC PROVEEDOR'] == 'OC-456'
    assert guardado.json['newData']['SUBTOTAL FACTURA PROVEEDOR'] == '90.25'
    atendido = auth_client.post('/api/cotizacion/accion', json={
        'key': key, 'accion': 'pasar_atendido',
    })
    assert atendido.status_code == 200
    assert _cot_en_proveedor(atendido.json['newData'])
    assert atendido.json['newData']['ADJUNTO FACTURA PROVEEDOR'] == factura.json['url']
    with app.app_context():
        assert NucleusData.query.filter_by(proyecto_id=pid, key_value=key).count() == 1


def test_proveedor_varios_archivos_en_un_registro_y_sin_tope_de_filas(auth_client, cotizacion):
    pid, key = cotizacion
    assert auth_client.post('/api/cotizacion/accion', json={'key': key, 'accion': 'conformar_aprobacion'}).status_code == 200
    urls = []
    for n in range(12):
        r = auth_client.post('/api/cotizacion/subir_factura_proveedor', data={
            'key': key, 'adjunto': (io.BytesIO(b'%PDF-1.4\nFactura'), 'factura-%d.pdf' % n)})
        assert r.status_code == 200, r.json
        urls.append(r.json['url'])
    r = auth_client.post('/api/cotizacion/proveedor', json={
        'key': key, 'registros': [{'factura': 'F001-12', 'oc': 'OC-12', 'subtotal': '100', 'url': urls[0], 'urls': urls}]})
    assert r.status_code == 200, r.json
    datos = r.json['newData']
    assert datos['_PROVEEDOR_FACTURAS'] == urls
    assert len(datos['_PROVEEDOR_REGISTROS'][0]['urls']) == 12
    # Más de 50 filas de facturas: sin tope.
    filas = [{'factura': 'F-%03d' % n, 'oc': 'OC-12', 'subtotal': '0', 'url': urls[0], 'urls': [urls[0]]}
             for n in range(55)]
    r = auth_client.post('/api/cotizacion/proveedor', json={'key': key, 'registros': filas})
    assert r.status_code == 200, r.json
    assert len(r.json['newData']['_PROVEEDOR_REGISTROS']) == 55


def test_proveedor_varios_registros_y_total(auth_client, cotizacion):
    pid, key = cotizacion
    assert auth_client.post('/api/cotizacion/accion', json={'key': key, 'accion': 'conformar_aprobacion'}).status_code == 200
    urls = []
    for n in range(3):
        r = auth_client.post('/api/cotizacion/subir_factura_proveedor', data={
            'key': key, 'adjunto': (io.BytesIO(b'%PDF-1.4\nFactura'), 'factura-%d.pdf' % n)})
        assert r.status_code == 200, r.json
        urls.append(r.json['url'])
    registros = [{'factura': 'F001-1', 'oc': 'OC-1', 'subtotal': '100.50', 'url': urls[0]},
                 {'factura': 'F001-2', 'oc': 'OC-1', 'subtotal': '1,200.25', 'url': urls[1]},
                 {'factura': 'F002-3', 'oc': 'OC-2', 'subtotal': '0', 'url': urls[2]}]
    r = auth_client.post('/api/cotizacion/proveedor', json={'key': key, 'registros': registros, 'montos_oc': {'OC-1': '1350', 'OC-2': '90'}})
    assert r.status_code == 200, r.json
    datos = r.json['newData']
    assert [x['subtotal'] for x in datos['_PROVEEDOR_REGISTROS']] == ['100.50', '1200.25', '0.00']
    # Campos de siempre: liquidaciones y dashboards leen estos.
    assert datos['SUBTOTAL FACTURA PROVEEDOR'] == '1300.75'
    assert datos['NUMERO FACTURA PROVEEDOR'] == 'F001-1, F001-2, F002-3'
    assert datos['NUMERO OC PROVEEDOR'] == 'OC-1, OC-2'
    assert datos['ADJUNTO FACTURA PROVEEDOR'] == urls[0]
    assert datos['_PROVEEDOR_FACTURAS'] == urls
    assert datos['_PROVEEDOR_MONTOS_OC'] == {'OC-1': '1350.00', 'OC-2': '90.00'}
    control = auth_client.get('/liquidaciones/api/control/registros')
    fila = next(f for f in control.json['registros'] if f['presupuesto'] == (datos.get('N° COTIZACION') or key))
    assert fila['po'] == 'OC-1, OC-2'
    assert fila['total_oc'] == '1440.00'
    assert [oc['monto'] for oc in fila['detalle_oc']] == ['1350.00', '90.00']
    # Cada registro exige número, OC, subtotal y su propio archivo
    for cambio, mensaje in (({'oc': ''}, 'OC'), ({'subtotal': 'abc'}, 'subtotal'), ({'url': ''}, 'adjunta'),
                            ({'url': '/api/cotizacion/correo/1/OTRA/factura_proveedor_x.pdf'}, 'no corresponde')):
        malo = [dict(registros[0]), {**registros[1], **cambio}]
        r = auth_client.post('/api/cotizacion/proveedor', json={'key': key, 'registros': malo})
        assert r.status_code == 400 and 'Registro 2' in r.json['error'] and mensaje in r.json['error'], r.json
    assert auth_client.post('/api/cotizacion/proveedor', json={'key': key, 'registros': []}).status_code == 400


def test_factura_no_se_guarda_antes_de_aprobar(auth_client, cotizacion):
    _, key = cotizacion
    respuesta = auth_client.post('/api/cotizacion/proveedor', json={
        'key': key, 'numero_factura': 'F-1', 'numero_oc': 'OC-1', 'subtotal_factura': '100',
        'factura_proveedor': '/archivo.pdf',
    })
    assert respuesta.status_code == 409


def test_proveedor_exige_los_tres_datos(auth_client, cotizacion):
    _, key = cotizacion
    auth_client.post('/api/cotizacion/accion', json={'key': key, 'accion': 'aprobar'})
    assert auth_client.post('/api/cotizacion/proveedor', json={
        'key': key, 'numero_factura': 'F-1', 'numero_oc': 'OC-1', 'subtotal_factura': '100',
    }).status_code == 400


def test_proveedor_rechaza_factura_de_otro_registro(auth_client, cotizacion):
    pid, key = cotizacion
    auth_client.post('/api/cotizacion/accion', json={'key': key, 'accion': 'aprobar'})
    respuesta = auth_client.post('/api/cotizacion/proveedor', json={
        'key': key, 'numero_factura': 'F-1', 'numero_oc': 'OC-1', 'subtotal_factura': '100',
        'factura_proveedor': '/api/cotizacion/correo/%d/OTRA/factura_proveedor_test.pdf' % pid,
    })
    assert respuesta.status_code == 400


def test_liquidacion_visible_desde_creacion_y_conserva_caso(app, auth_client, cotizacion):
    pid, key = cotizacion
    def registros():
        return [r for r in auth_client.get('/liquidaciones/api/registros').json['registros'] if r['cotizacion']==key]
    # La cotización aparece en Liquidaciones desde que se crea, sin esperar aprobación.
    assert len(registros())==1
    assert auth_client.post('/api/cotizacion/accion',json={'key':key,'accion':'conformar_aprobacion'}).status_code==200
    assert len(registros())==1
    origen_id=registros()[0]['id']
    with app.app_context():
        detalle=db.session.get(RefacturableDetalle,origen_id)
        assert detalle is not None
        assert json.loads(detalle.data_json)['estado_liquidacion']=='Pendiente'
    assert auth_client.patch('/liquidaciones/api/registros/%s'%origen_id,json={'observacion':'Caso en seguimiento'}).status_code==200
    assert auth_client.post('/api/cotizacion/accion',json={'key':key,'accion':'revertir'}).status_code==200
    assert len(registros())==1
    assert registros()[0]['estado_cotizacion']=='En Aprobación'
    assert auth_client.post('/api/cotizacion/accion',json={'key':key,'accion':'conformar_aprobacion'}).status_code==200
    assert len(registros())==1 and registros()[0]['observacion']=='Caso en seguimiento'
    assert auth_client.post('/api/cotizacion/accion',json={'key':key,'accion':'revertir'}).status_code==200
    assert auth_client.post('/api/cotizacion/accion',json={'key':key,'accion':'cancelar','motivo':'Caso cancelado'}).status_code==200
    assert len(registros())==1 and registros()[0]['estado_cotizacion']=='Cancelado'


@pytest.mark.parametrize('tipo,esperado',[('Caja chica','Caja Chica'),('Proveedor','Proveedor')])
def test_tipo_gasto_en_aprobacion(auth_client,cotizacion,tipo,esperado):
    pid,key=cotizacion
    r=auth_client.post('/api/cotizacion/accion',json={'key':key,'accion':'conformar_aprobacion','tipo_gasto_aprobacion':tipo})
    assert r.status_code==200
    assert r.json['newData']['TIPO GASTO APROBACION']==esperado
    registros=auth_client.get('/liquidaciones/api/registros').json['registros']
    assert next(fila for fila in registros if fila['cotizacion']==key)['tipo_gasto']==esperado


@pytest.mark.parametrize('tipo', ['', 'Otro'])
def test_tipo_gasto_aprobacion_invalido(auth_client,cotizacion,tipo):
    pid,key=cotizacion
    assert auth_client.post('/api/cotizacion/accion',json={'key':key,'accion':'conformar_aprobacion','tipo_gasto_aprobacion':tipo}).status_code==400


def test_aprobacion_transito_guarda_el_monto_a_depositar(auth_client,cotizacion):
    pid,key=cotizacion
    respuesta=auth_client.post('/api/cotizacion/accion',json={
        'key':key,'accion':'conformar_aprobacion','tipo_gasto_aprobacion':'Tránsito','monto_transito':'320'})
    assert respuesta.status_code==200,respuesta.json
    datos=respuesta.json['newData']
    assert datos['ESTADO COTIZACION']=='Aprobado'
    assert datos['TIPO GASTO APROBACION']=='Tránsito'
    assert datos['MONTO TRANSITO']=='320.00'
    assert datos['_PAGO_PENDIENTE']=='1'
    registros=auth_client.get('/liquidaciones/api/registros').json['registros']
    assert next(f for f in registros if f['cotizacion']==key)['correlativo']


def test_aprobacion_se_guarda_aunque_liquidaciones_falle(app,auth_client,cotizacion,monkeypatch):
    pid,key=cotizacion
    import services.liquidacion_numero as numeracion
    from sqlalchemy.exc import OperationalError
    def falla(*_):
        raise OperationalError('insert','parametros','sin conexión')
    monkeypatch.setattr(numeracion,'numero_liquidacion',falla)
    respuesta=auth_client.post('/api/cotizacion/accion',json={'key':key,'accion':'conformar_aprobacion'})
    assert respuesta.status_code==200,respuesta.json
    assert respuesta.json['newData']['ESTADO COTIZACION']=='Aprobado'
    with app.app_context():
        guardado=json.loads(NucleusData.query.filter_by(proyecto_id=pid,key_value=key).one().data_json)
        assert guardado['ESTADO COTIZACION']=='Aprobado'
        assert guardado['_LIQUIDACION_INGRESO']


@pytest.mark.parametrize('gasto', ['Gasto Cobra','Refacturable'])
@pytest.mark.parametrize('pago', ['Caja chica','Proveedor'])
def test_proveedor_depende_del_pago_aprobado(app, auth_client, cotizacion, gasto, pago):
    pid,key=cotizacion
    with app.app_context():
        fila=NucleusData.query.filter_by(proyecto_id=pid,key_value=key).one()
        datos=json.loads(fila.data_json);datos['TIPO DE GASTO']=gasto
        datos['_PROVEEDOR_PARALELO']=True
        fila.data_json=json.dumps(datos);db.session.commit()
    respuesta=auth_client.post('/api/cotizacion/accion',json={'key':key,'accion':'conformar_aprobacion','tipo_gasto_aprobacion':pago})
    assert respuesta.status_code==200
    datos=respuesta.json['newData']
    assert _cot_en_proveedor(datos)==(pago=='Proveedor')
    from services.dashboard_cotizaciones import _en_proveedor
    assert _en_proveedor(datos)==(pago=='Proveedor')
    if pago!='Proveedor':
        assert auth_client.post('/api/cotizacion/proveedor',json={'key':key}).status_code==409


def test_cambiar_tipo_gasto_mueve_entre_caja_chica_y_proveedor(app, auth_client, cotizacion):
    pid, key = cotizacion
    # Antes de aprobar (pestaña Cliente) no se puede mover.
    antes = auth_client.post('/api/cotizacion/accion', json={'key': key, 'accion': 'cambiar_tipo_gasto', 'tipo_gasto_aprobacion': 'Caja chica'})
    assert antes.status_code == 409
    # Aprobar: la cotización queda en Pdt. Sustento (aparece en Proveedor).
    aprobada = auth_client.post('/api/cotizacion/accion', json={'key': key, 'accion': 'conformar_aprobacion'})
    assert aprobada.status_code == 200
    assert _cot_en_proveedor(aprobada.json['newData'])
    # Mover a caja chica: sale de la pestaña Proveedor.
    a_caja = auth_client.post('/api/cotizacion/accion', json={'key': key, 'accion': 'cambiar_tipo_gasto', 'tipo_gasto_aprobacion': 'Caja chica'})
    assert a_caja.status_code == 200, a_caja.json
    datos = a_caja.json['newData']
    assert datos['TIPO GASTO APROBACION'] == 'Caja Chica'
    assert datos['_PROVEEDOR_PARALELO'] is False
    assert not _cot_en_proveedor(datos)
    assert datos['_TIPO_GASTO_MODIFICADO']['anterior'] == 'Proveedor'
    # Volver a proveedor: reaparece en la pestaña.
    a_prov = auth_client.post('/api/cotizacion/accion', json={'key': key, 'accion': 'cambiar_tipo_gasto', 'tipo_gasto_aprobacion': 'Proveedor'})
    assert a_prov.status_code == 200
    assert _cot_en_proveedor(a_prov.json['newData'])
    # Tipo de gasto inválido.
    assert auth_client.post('/api/cotizacion/accion', json={'key': key, 'accion': 'cambiar_tipo_gasto', 'tipo_gasto_aprobacion': 'Otro'}).status_code == 400
    # El cambio queda persistido en la fila.
    with app.app_context():
        guardado = json.loads(NucleusData.query.filter_by(proyecto_id=pid, key_value=key).one().data_json)
        assert guardado['TIPO GASTO APROBACION'] == 'Proveedor'


def test_adjunto_cotizacion_con_clave_que_requiere_sanear(app, auth_client, cotizacion):
    pid, original = cotizacion
    clave = 'QA Cotización con espacios'
    with app.app_context():
        fila = NucleusData.query.filter_by(proyecto_id=pid, key_value=original).one()
        fila.key_value = clave
        db.session.commit()
    try:
        with auth_client.session_transaction() as ses:
            ses.update(current_proyecto_id=pid, current_proyecto_nombre='Cotizaciones')
        contenido = b'%PDF-1.4 oferta'
        subida = auth_client.post('/api/cotizacion/subir_cotizacion_proveedor', data={
            'key': clave, 'adjunto': (io.BytesIO(contenido), 'oferta.pdf')})
        assert subida.status_code == 200, subida.json
        assert auth_client.get(subida.json['url']).data == contenido
    finally:
        with app.app_context():
            fila = NucleusData.query.filter_by(proyecto_id=pid, key_value=clave).one()
            fila.key_value = original
            db.session.commit()



def test_nombre_desde_subida_sin_depender_del_navegador(app,auth_client,cotizacion):
    pid,key=cotizacion
    original='RE Aprobación del cliente 2026.msg'
    subida=auth_client.post('/api/cotizacion/subir_correo',data={
        'key':key,'adjunto':(io.BytesIO(b'correo original'),original)})
    assert subida.status_code==200 and subida.json['nombre']==original
    with app.app_context():
        datos=json.loads(NucleusData.query.filter_by(proyecto_id=pid,key_value=key).one().data_json)
        assert original in datos['_ADJUNTOS_NOMBRES'].values()
    respuesta=auth_client.post('/api/cotizacion/accion',json={
        'key':key,'accion':'conformar_aprobacion','adjunto_correo':subida.json['url']})
    assert respuesta.status_code==200,respuesta.text
    assert respuesta.json['newData']['NOMBRE CORREO CLIENTE']==original
    descarga=auth_client.get(subida.json['url'])
    assert descarga.data==b'correo original'
    assert "filename*=UTF-8''RE%20Aprobaci%C3%B3n%20del%20cliente%202026.msg" in descarga.headers['Content-Disposition']


def test_nombre_almacenado_prevalece_sobre_nombre_manipulado(auth_client,cotizacion):
    pid,key=cotizacion
    subida=auth_client.post('/api/cotizacion/subir_correo',data={
        'key':key,'adjunto':(io.BytesIO(b'correo'),'Aprobacion real.msg')})
    r=auth_client.post('/api/cotizacion/accion',json={'key':key,'accion':'conformar_aprobacion',
        'adjunto_correo':subida.json['url'],'nombre_correo':'otro archivo.msg'})
    assert r.status_code==200
    assert r.json['newData']['NOMBRE CORREO CLIENTE']=='Aprobacion real.msg'


@pytest.mark.parametrize('rol',['zeno','gestor','supervisor'])
def test_envio_a_transito_vinculado_sin_duplicar(app,auth_client,cotizacion,rol):
    from models import Usuario,AccesoProyecto
    from services.rendicion_estados import etapa_de
    pid,key=cotizacion
    uid=None
    with app.app_context():
        origen=NucleusData.query.filter_by(proyecto_id=pid,key_value=key).one();origen_id=origen.id
        origen.data_json=json.dumps({'ESTADO COTIZACION':'Aprobado','CLIENTE':'ENTEL','TIPO GASTO APROBACION':'Proveedor',
            'MOTIVO':'Traslado de equipo','NOMBRE SITE':'Site de prueba','NUMERO WO':'WO-TEST','SUB TOTAL + FEE':'125.50','TIPO DE GASTO':'Refacturable'})
        rend=Proyecto.query.filter_by(nombre='Rendicion').one().id
        if rol!='zeno':
            u=Usuario(username='transito-'+rol,password_hash='no-login',rol=rol)
            db.session.add(u);db.session.flush();uid=u.id
            flm=Proyecto.query.filter_by(nombre='FLM - ENTEL').one().id
            for acceso in (pid,flm,rend):db.session.add(AccesoProyecto(usuario_id=uid,proyecto_id=acceso,restricciones='{}'))
        db.session.commit()
    if uid:
        with auth_client.session_transaction() as s:s.update(user_id=uid,username='transito-'+rol,rol=rol)
    try:
        payload={'key':key,'accion':'cambiar_tipo_gasto','tipo_gasto_aprobacion':'Caja chica'}
        for intento in range(2):
            r=auth_client.post('/api/cotizacion/accion',json=payload)
            assert r.status_code==200,r.text
        enlace=r.json['newData']['_RENDICION_TRANSITO']
        assert r.json['newData']['_COTIZACION_TRANSITO']['key'] == enlace['key']
        auth_client.get('/switch_project/%s' % pid)
        r_cot = auth_client.get('/')
        # Cotizaciones old ya no existe: todos van a Cotizaciones (Cot_New).
        assert r_cot.status_code == 302 and r_cot.headers['Location'].endswith('/cot-new/')
        with app.app_context():
            q=NucleusData.query.filter_by(proyecto_id=rend,key_value=enlace['key'])
            assert q.count()==1
            traslado=q.one();datos=json.loads(traslado.data_json)
            assert etapa_de(datos)=='TRANSITO'
            assert datos['N° COTIZACION']==key and datos['Monto total del depósito']=='125.50'
            assert datos['Nombre del proyecto']=='ENTEL' and datos['Motivo de la solicitud']=='Traslado de equipo'
            assert datos['_COTIZACION_ORIGEN']['id']==origen_id
            # Un reintento no altera el trabajo realizado posteriormente en Rendición.
            datos.update(ESTADO='VALIDADO',OBSERVACIONES='Conservar');traslado.data_json=json.dumps(datos);db.session.commit()
        terminado = auth_client.post('/api/cotizacion/accion',json=payload)
        assert terminado.status_code==200
        assert terminado.json['newData']['_COTIZACION_TRANSITO'] is None
        with app.app_context():
            datos=json.loads(NucleusData.query.filter_by(proyecto_id=rend,key_value=enlace['key']).one().data_json)
            assert datos['ESTADO']=='VALIDADO' and datos['OBSERVACIONES']=='Conservar'
        auth_client.get('/switch_project/%s'%rend)
        html=auth_client.get('/').text
        assert 'rend-cnt-transito' not in html
    finally:
        if uid:
            with app.app_context():
                AccesoProyecto.query.filter_by(usuario_id=uid).delete()
                db.session.delete(db.session.get(Usuario,uid));db.session.commit()
