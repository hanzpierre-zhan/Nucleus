import io
import json
from datetime import datetime
from decimal import Decimal

from openpyxl import load_workbook

from db import db
from models import NucleusData, Proyecto
from blueprints.cot_new import armar_excel, en_proveedor, pestana_de


def _sin_pendientes(lista):
    """Estas pruebas no completan WO/site: se ignora la pestaña extra 'WO / Site pendiente'."""
    return [p for p in lista if p != 'pendientes']


def test_pestanas_segun_estado():
    assert pestana_de({'ESTADO COTIZACION': 'Pdt. Cotización'}) == 'registro'
    assert pestana_de({'ESTADO COTIZACION': 'En Aprobación'}) == 'cliente'
    assert pestana_de({'ESTADO COTIZACION': 'Aprobado'}) == 'sustentar'
    assert pestana_de({'ESTADO COTIZACION': 'Validado'}) == 'atendido'
    assert pestana_de({'ESTADO COTIZACION': 'Anulada'}) == 'cancelado'
    assert pestana_de({}) == 'registro'
    pendiente = {'ESTADO COTIZACION': 'Aprobado', 'TIPO GASTO APROBACION': 'Proveedor'}
    assert en_proveedor(pendiente)
    completo = {**pendiente, 'NUMERO FACTURA PROVEEDOR': 'F1', 'NUMERO OC PROVEEDOR': 'OC1',
                'ADJUNTO FACTURA PROVEEDOR': '/x.pdf', 'SUBTOTAL FACTURA PROVEEDOR': '10'}
    assert not en_proveedor(completo)
    assert not en_proveedor({'ESTADO COTIZACION': 'En Aprobación', 'TIPO GASTO APROBACION': 'Proveedor'})


def test_lista_y_exportar(app, auth_client):
    with app.app_context():
        pid = Proyecto.query.filter_by(nombre='Cotizaciones').one().id
        fila = NucleusData(proyecto_id=pid, key_value='CN-TEST-1', data_json=json.dumps({
            'N° COTIZACION': 'CL-2026-11-999001', 'CLIENTE': 'CLARO', 'ESTADO COTIZACION': 'Aprobado',
            'TIPO GASTO APROBACION': 'Proveedor', 'SUB TOTAL + FEE': '2440.94', 'SUPERVISOR': 'Becquer Sebastian',
            'NUMERO WO': 'CM-20261105-00000001, CM-20261105-00000002',
            '_EJECUCION_WO': {
                'cm-20261105-00000001': {'inicio': '2026-11-06 14:00', 'fin': '2026-11-07 10:00'},
                'cm-20261105-00000002': {'inicio': '2026-11-05 08:00', 'fin': '2026-11-08 15:00'},
            },
            'ITEMS_JSON': json.dumps([{'texto': 'Cable', 'cantidad': '70', 'valor_unitario': '33.21', 'valor_total': '2440.94'}])}))
        db.session.add(fila); db.session.commit()
        fid = fila.id
    try:
        assert auth_client.get('/cot-new/').status_code == 200
        datos = next(c for c in auth_client.get('/api/cot-new/lista').json['cotizaciones'] if c['id'] == fid)
        assert _sin_pendientes(datos['pestanas']) == ['sustentar', 'proveedor'] and datos['monto'] == '2440.94'
        assert datos['familia'] == 'CLARO' and datos['items'][0]['texto'] == 'Cable'
        assert datos['SUPERVISOR'] == 'Sebastian Ascayo Vianny Becquer'
        assert (datos['inicio_ejecucion'], datos['fin_ejecucion']) == ('2026-11-05', '2026-11-08')
        r = auth_client.post('/api/cot-new/exportar', json=[fid])
        libro = load_workbook(io.BytesIO(r.data))
        # Sin hoja de resumen: un registro por cotización y el detalle aparte.
        assert libro.sheetnames == ['Cotizaciones', 'Descripciones']
        hoja = libro['Cotizaciones']
        cabecera = [c.value for c in hoja[1]]
        fila_excel = dict(zip(cabecera, [c.value for c in hoja[2]]))
        assert fila_excel['N.º cotización'] == 'CL-2026-11-999001' and fila_excel['Sub total + FEE'] == 2440.94
        assert fila_excel['Tipo gasto aprobación'] == 'Proveedor' and fila_excel['Falta WO / site'] == 'Sí'
        assert fila_excel['Proyecto'] == 'FLM Claro' and 'Fecha cotización' in fila_excel
        assert fila_excel['Supervisor'] == datos['SUPERVISOR']
        assert 'Cliente' in fila_excel and 'Nombre de cliente' not in fila_excel
        assert 'Cotizador' in fila_excel and 'Cotizado por' not in fila_excel
        assert 'Pagado por' not in fila_excel and 'Fecha' not in fila_excel
        assert fila_excel['Subtotal sin FEE'] == 2324.70
        assert fila_excel['Estado de pago'] == 'Pendiente'
        assert 'Interacción' not in fila_excel and not any('SLA' in c for c in cabecera)
        assert {'Número de Ticket', 'Descripción'} <= fila_excel.keys()
        # Orden del flujo: Cotización → Caja chica / Proveedor → Operaciones.
        assert cabecera.index('Sub total + FEE') < cabecera.index('Tipo gasto aprobación') < cabecera.index('Estado operativo')
        assert (fila_excel['Inicio de ejecución'], fila_excel['Fin de ejecución']) == (datetime(2026, 11, 5), datetime(2026, 11, 8))
        # Ítem antiguo (sin % tercerizado ni valor final): 70 × 33.21 = 2,324.70 + FEE 116.24 = 2,440.94.
        desc = libro['Descripciones']
        item = dict(zip([c.value for c in desc[1]], [c.value for c in desc[2]]))
        assert (item['N.º cotización'], item['#'], item['Descripción'], item['Cant.']) == ('CL-2026-11-999001', 1, 'Cable', 70)
        assert (item['Valor final'], item['FEE'], item['Sub total + FEE']) == (2324.7, 116.24, 2440.94)
        assert desc.max_row == 2
        assert auth_client.post('/api/cot-new/exportar', json='x').status_code == 400
    finally:
        with app.app_context():
            NucleusData.query.filter_by(id=fid).delete(); db.session.commit()


def test_excel_descripciones_cuadran_con_la_cotizacion():
    """Varias descripciones por cotización: suman su Sub total + FEE, ni más ni menos; la fila vacía no sale."""
    def item(texto, unitario, terc, final, valor_total, comentarios=''):
        return {'tipo': 'REEMBOLSABLE', 'texto': texto, 'und': 'UND', 'cantidad': '1', 'valor_unitario': unitario,
                'tercerizado': '20', 'valor_tercerizado': terc, 'valor_unitario_final': final, 'valor_final': final,
                'fee': '5', 'valor_total': valor_total, 'comentarios': comentarios}
    items = [item('cintilo de 20cm', '18', '3.60', '21.60', '22.68'), item('SPRAY AMARILLO', '9', '1.80', '10.80', '11.34', 'Urgente'),
             {'tipo': 'REEMBOLSABLE', 'texto': '', 'cantidad': '1', 'valor_unitario': '', 'fee': '5', 'valor_total': ''}]
    filas = [{'N° COTIZACION': 'EN-2026-12-999050', 'monto': '34.02', 'pestanas': ['cliente'],
              'TIPO GASTO APROBACION': 'Caja chica', 'items': items},
             {'N° COTIZACION': 'EN-2026-12-999051', 'monto': '0.00', 'pestanas': ['cancelado'], 'items': []},
             {'N° COTIZACION': 'EN-2026-12-999052', 'monto': '0.00', 'pestanas': ['cliente'], 'items': [], 'familia': 'INTEGRATEL'},
             {'N° COTIZACION': 'EN-2026-12-999053', 'monto': '0.00', 'pestanas': ['atendido'], 'items': [], 'familia': 'PEXT'}]
    libro = load_workbook(armar_excel(filas))
    cot = libro['Cotizaciones']
    cab = [c.value for c in cot[1]]
    columna = lambda titulo: [cot.cell(n, cab.index(titulo) + 1).value for n in range(2, cot.max_row + 1)]
    assert columna('Tipo gasto aprobación') == [None, None, None, 'Sin registrar']
    assert columna('Proyecto') == [None, None, 'FLM Integratel', 'FLM PEXT']
    desc = libro['Descripciones']
    cab_desc = [c.value for c in desc[1]]
    detalle = [dict(zip(cab_desc, [c.value for c in f])) for f in desc.iter_rows(min_row=2)]
    detalle = [f for f in detalle if f['N.º cotización'] == 'EN-2026-12-999050']
    assert [(f['#'], f['Descripción'], f['Comentarios']) for f in detalle] == [(1, 'cintilo de 20cm', None), (2, 'SPRAY AMARILLO', 'Urgente')]
    suma = lambda columna: sum(Decimal(str(f[columna])) for f in detalle)
    assert (suma('Valor final'), suma('FEE'), suma('Sub total + FEE')) == (Decimal('32.40'), Decimal('1.62'), Decimal('34.02'))
    assert Decimal(str(cot.cell(2, cab.index('Sub total + FEE') + 1).value)) == suma('Sub total + FEE')


def test_nueva_cotizacion_desde_cot_new(app, auth_client):
    items = [{'tipo': 'REEMBOLSABLE', 'texto': 'Cable', 'cantidad': '10', 'valor_unitario': '33.21', 'valor_total': '348.71'}]
    invalida = auth_client.post('/api/cot-new/agregar', json={'data': {
        'TIPO DE CONCEPTO': 'ALQUILER', 'SUBTIPO DE CONCEPTO': 'REPUESTOS',
    }})
    assert invalida.status_code == 400
    solicitante_invalido = auth_client.post('/api/cot-new/agregar', json={'data': {
        'SOLICITADO POR': 'no-existe-en-el-directorio',
    }})
    assert solicitante_invalido.status_code == 400
    r = auth_client.post('/api/cot-new/agregar', json={'key': '', 'numeracion_modo': 'automatico', 'data': {
        'CLIENTE': 'CLARO', 'MOTIVO': 'Prueba', 'ITEMS_JSON': json.dumps(items), 'SUB TOTAL + FEE': '348.71',
        'TIPO DE CONCEPTO': 'MATERIALES Y REPUESTOS', 'SUBTIPO DE CONCEPTO': 'MATERIALES',
        'ESTADO COTIZACION': 'Pdt. Cotización'}})
    assert r.status_code == 200 and r.json['key'].startswith('CL-'), r.json
    try:
        fila = next(c for c in auth_client.get('/api/cot-new/lista').json['cotizaciones'] if c['key'] == r.json['key'])
        assert _sin_pendientes(fila['pestanas']) == ['registro'] and fila['monto'] == '348.71' and fila['GESTOR']
        assert (fila['concepto_tipo'], fila['concepto_subtipo']) == ('MATERIALES Y REPUESTOS', 'MATERIALES')
    finally:
        with app.app_context():
            NucleusData.query.filter_by(key_value=r.json['key']).delete(); db.session.commit()


def test_solicitante_dataper_distinto_del_cotizador(app, auth_client):
    with app.app_context():
        pid = Proyecto.query.filter_by(nombre='Dataper').one().id
        ficha = NucleusData(proyecto_id=pid, key_value='TEST-SOLICITANTE', data_json=json.dumps({
            'TECNICO': 'SUPERVISORA DE PRUEBA', 'CARGO': 'SUPERVISOR', 'ESTADO': 'ACTIVO',
        }))
        db.session.add(ficha)
        db.session.commit()
        ficha_id = ficha.id
    clave = None
    try:
        pagina = auth_client.get('/cot-new/')
        assert b'SUPERVISORA DE PRUEBA' in pagina.data
        r = auth_client.post('/api/cot-new/agregar', json={'data': {
            'CLIENTE': 'CLARO', 'SOLICITADO POR': 'SUPERVISORA DE PRUEBA',
            'COTIZADOR': 'Diego Rodriguez', 'COTIZADOR USUARIO': 'drodriguez',
        }})
        assert r.status_code == 200, r.json
        clave = r.json['key']
        fila = next(c for c in auth_client.get('/api/cot-new/lista').json['cotizaciones'] if c['key'] == clave)
        assert fila['SOLICITADO POR'] == 'SUPERVISORA DE PRUEBA'
        assert fila['COTIZADOR USUARIO'] == 'drodriguez'
        assert fila['GESTOR'] != fila['SOLICITADO POR']
        assert not fila['COTIZADO POR']
        with auth_client.session_transaction() as sesion:
            autor = sesion['username']
        pdf = auth_client.post('/api/cot-new/generar', json={'key': clave})
        assert pdf.status_code == 200 and pdf.mimetype == 'application/pdf'
        fila = next(c for c in auth_client.get('/api/cot-new/lista').json['cotizaciones'] if c['key'] == clave)
        assert fila['COTIZADO POR'] == autor
        exportado = auth_client.post('/api/cot-new/exportar', json=[fila['id']])
        hoja = load_workbook(io.BytesIO(exportado.data))['Cotizaciones']
        registro = dict(zip(next(hoja.values), list(hoja.values)[1]))
        assert registro['Cotizador'] != 'Diego Rodriguez' and registro['Cotizador']
    finally:
        with app.app_context():
            if clave:
                NucleusData.query.filter_by(key_value=clave).delete()
            NucleusData.query.filter_by(id=ficha_id).delete()
            db.session.commit()


def test_nuevo_registro_busca_sites_y_wo_del_proyecto(app, auth_client):
    with app.app_context():
        site = Proyecto.query.filter_by(nombre='SITE').one().id
        flm = Proyecto.query.filter_by(nombre='FLM - CLARO').one().id
        filas = [NucleusData(proyecto_id=site, key_value='ZZ9901_PRUEBA', data_json=json.dumps({
                    'Site': 'ZZ9901_PRUEBA', 'Nombre del sitio | Site name': 'PRUEBA', 'Código del sitio | Site ID': 'ZZ9901',
                    'Distrito | District': 'PERENE', 'Provincia | Provincia': 'CHANCHAMAYO', 'Region | Region': 'CENTRO', 'Proyecto': 'FLM - CLARO'})),
                 NucleusData(proyecto_id=flm, key_value='CM-20261109-00009901', data_json=json.dumps({'Site ID': 'ZZ9901', 'Site Name': 'PRUEBA'}))]
        db.session.add_all(filas); db.session.commit()
        ids = [f.id for f in filas]
    try:
        sitios = auth_client.get('/api/cot-new/sites?proyecto=FLM - CLARO&q=ZZ9901').json['sites']
        assert sitios == [{'site': 'ZZ9901_PRUEBA', 'nombre': 'PRUEBA', 'codigo': 'ZZ9901', 'distrito': 'PERENE',
                           'provincia': 'CHANCHAMAYO', 'region': 'CENTRO', 'proyecto': 'FLM - CLARO'}]
        assert sitios[0] in auth_client.get('/api/cot-new/sites?q=prueba').json['sites']
        assert auth_client.get('/api/cot-new/sites?proyecto=FLM - ENTEL&q=ZZ9901').json['sites'] == []  # otro proyecto
        wos = auth_client.get('/api/cot-new/wos?proyecto=FLM - CLARO&codigo=ZZ9901&nombre=PRUEBA').json['wos']
        assert 'CM-20261109-00009901' in wos
        assert auth_client.get('/api/cot-new/sites?proyecto=OTRO').status_code == 400
    finally:
        with app.app_context():
            NucleusData.query.filter(NucleusData.id.in_(ids)).delete(synchronize_session=False); db.session.commit()


def test_flujo_pago_caja_chica_proveedor_transito(app, auth_client):
    from blueprints.cot_new import pestanas_de
    with app.app_context():
        pid = Proyecto.query.filter_by(nombre='Cotizaciones').one().id
        base = {'CLIENTE': 'CLARO', 'ESTADO COTIZACION': 'Aprobado', '_PAGO_PENDIENTE': '1', 'SUB TOTAL + FEE': '100.00'}
        transito = NucleusData(proyecto_id=pid, key_value='CN-PAGO-T', data_json=json.dumps({**base, 'TIPO GASTO APROBACION': 'Tránsito', 'MONTO TRANSITO': '80.00'}))
        caja = NucleusData(proyecto_id=pid, key_value='CN-PAGO-C', data_json=json.dumps({**base, 'TIPO GASTO APROBACION': 'Caja Chica'}))
        db.session.add_all([transito, caja]); db.session.commit()
    pestanas = lambda key: next(c for c in auth_client.get('/api/cot-new/lista').json['cotizaciones'] if c['key'] == key)['pestanas']
    foto = '/api/cotizacion/correo/%d/%s/pago_abc.jpg'
    try:
        # Aprobadas antes del flujo de pago: van directo a Operaciones.
        assert _sin_pendientes(pestanas_de({'ESTADO COTIZACION': 'Aprobado', 'TIPO GASTO APROBACION': 'Caja Chica'})) == ['sustentar']
        # Tránsito: desde la aprobación está en Operaciones y Caja chica; al pagar sale de Caja chica y queda en Tránsito.
        assert _sin_pendientes(pestanas('CN-PAGO-T')) == ['sustentar', 'cajachica']
        assert _sin_pendientes(pestanas('CN-PAGO-C')) == ['sustentar', 'cajachica']
        # Si Operaciones la pasa a Atendido antes del pago, sigue en Caja chica hasta pagar.
        assert _sin_pendientes(pestanas_de({**base, 'ESTADO COTIZACION': 'Atendido', 'TIPO GASTO APROBACION': 'Caja Chica'})) == ['atendido', 'cajachica']
        assert auth_client.post('/api/cot-new/pagar', json={'key': 'CN-PAGO-T', 'foto': '/otra/foto.jpg'}).status_code == 400
        r = auth_client.post('/api/cot-new/pagar', json={'key': 'CN-PAGO-T', 'foto': foto % (pid, 'CN-PAGO-T')})
        assert r.status_code == 200 and _sin_pendientes(r.json['pestanas']) == ['sustentar', 'transito'], r.json
        fila = next(c for c in auth_client.get('/api/cot-new/lista').json['cotizaciones'] if c['key'] == 'CN-PAGO-T')
        # Tránsito paga el monto definido y deja la provisión (20 % de ese monto) para el proveedor.
        assert fila['FECHA PAGO'] and fila['FOTO PAGO'].endswith('pago_abc.jpg') and fila['MONTO PAGADO'] == '80.00'
        assert fila['PROVISION'] == '16.00'
        assert auth_client.post('/api/cot-new/pagar', json={'key': 'CN-PAGO-T', 'foto': foto % (pid, 'CN-PAGO-T')}).status_code == 409
        r = auth_client.post('/api/cot-new/mover', json={'key': 'CN-PAGO-T', 'desde': 'transito', 'hacia': 'proveedor'})
        assert _sin_pendientes(r.json['pestanas']) == ['sustentar', 'proveedor']
        # En Proveedor (ya pagada): derivar a Caja chica la saca de Proveedor y sigue en Operaciones.
        r = auth_client.post('/api/cot-new/mover', json={'key': 'CN-PAGO-T', 'desde': 'proveedor', 'hacia': 'cajachica'})
        assert _sin_pendientes(r.json['pestanas']) == ['sustentar']
        # Pasar a Tránsito exige el monto a depositar.
        assert auth_client.post('/api/cot-new/mover', json={'key': 'CN-PAGO-C', 'desde': 'cajachica', 'hacia': 'transito'}).status_code == 400
        r = auth_client.post('/api/cot-new/mover', json={'key': 'CN-PAGO-C', 'desde': 'cajachica', 'hacia': 'transito', 'monto_transito': '50'})
        assert r.status_code == 200 and _sin_pendientes(r.json['pestanas']) == ['sustentar', 'cajachica']
        fila = next(c for c in auth_client.get('/api/cot-new/lista').json['cotizaciones'] if c['key'] == 'CN-PAGO-C')
        assert fila['MONTO TRANSITO'] == '50.00'
        # Caja chica: a Proveedor (pide factura antes de pagar; en paralelo ya está en Operaciones) y de vuelta a Caja chica.
        assert _sin_pendientes(auth_client.post('/api/cot-new/mover', json={'key': 'CN-PAGO-C', 'desde': 'cajachica', 'hacia': 'proveedor'}).json['pestanas']) == ['sustentar', 'proveedor']
        assert auth_client.post('/api/cot-new/pagar', json={'key': 'CN-PAGO-C', 'foto': foto % (pid, 'CN-PAGO-C')}).status_code == 409
        assert auth_client.post('/api/cot-new/mover', json={'key': 'CN-PAGO-C', 'desde': 'transito', 'hacia': 'proveedor'}).status_code == 409
        assert _sin_pendientes(auth_client.post('/api/cot-new/mover', json={'key': 'CN-PAGO-C', 'desde': 'proveedor', 'hacia': 'cajachica'}).json['pestanas']) == ['sustentar', 'cajachica']
        r = auth_client.post('/api/cot-new/pagar', json={'key': 'CN-PAGO-C', 'foto': foto % (pid, 'CN-PAGO-C')})
        assert _sin_pendientes(r.json['pestanas']) == ['sustentar']
    finally:
        with app.app_context():
            NucleusData.query.filter(NucleusData.key_value.in_(['CN-PAGO-T', 'CN-PAGO-C'])).delete(); db.session.commit()


def test_regularizacion_respeta_flujo_caja_chica_y_transito():
    from blueprints.cot_new import etapa_regularizacion, etapas_regularizacion
    base = {'ESTADO COTIZACION': 'Aprobado', 'NUMERO WO': 'CM-1', 'NOMBRE SITE': 'SITE',
            '_CAJA_CHICA_SOLICITUD': {'id': 1, 'codigo': 'COB-1', 'estado': 'ARCHIVADO'}}
    # Caja Chica: al depositar pasa directo a Atendido.
    caja = {**base, 'TIPO GASTO APROBACION': 'Caja Chica', 'FECHA PAGO': '2026-12-10 10:00:00'}
    assert etapa_regularizacion(caja) == 'atendido'
    assert etapas_regularizacion(caja) == ['atendido']
    # Tránsito: depósito -> Tránsito -> Proveedor -> OC -> Atendido.
    transito = {**base, 'TIPO GASTO APROBACION': 'Tránsito', 'FECHA PAGO': '2026-12-10 10:00:00'}
    assert etapa_regularizacion(transito) == 'transito'
    assert etapas_regularizacion(transito) == ['transito', 'proveedor', 'oc', 'atendido']
    transito['_TRANSITO_A_PROVEEDOR'] = '1'
    assert etapa_regularizacion(transito) == 'proveedor'
    assert etapas_regularizacion(transito) == ['proveedor', 'oc', 'atendido']
    transito['TIPO GASTO APROBACION'] = 'Proveedor'  # tras "A OC"
    assert etapa_regularizacion(transito) == 'oc'
    assert etapas_regularizacion(transito) == ['oc', 'atendido']
    transito.update({'NUMERO FACTURA PROVEEDOR': 'F1', 'NUMERO OC PROVEEDOR': 'OC1',
                     'ADJUNTO FACTURA PROVEEDOR': '/f.pdf', 'SUBTOTAL FACTURA PROVEEDOR': '10'})
    assert etapa_regularizacion(transito) == 'atendido'
    assert etapas_regularizacion(transito) == ['atendido']


def test_pago_guarda_varias_fotos(app, auth_client):
    with app.app_context():
        pid = Proyecto.query.filter_by(nombre='Cotizaciones').one().id
        db.session.add(NucleusData(proyecto_id=pid, key_value='CN-PAGO-FOTOS', data_json=json.dumps({
            'CLIENTE': 'CLARO', 'ESTADO COTIZACION': 'Aprobado', 'TIPO GASTO APROBACION': 'Caja Chica',
            '_PAGO_PENDIENTE': '1', 'SUB TOTAL + FEE': '100.00'})))
        db.session.commit()
    base = '/api/cotizacion/correo/%d/CN-PAGO-FOTOS/pago_' % pid
    urls = [base + '1.jpg', base + '2.jpg', base + '3.jpg']
    try:
        malo = auth_client.post('/api/cot-new/pagar', json={'key': 'CN-PAGO-FOTOS', 'fotos': [urls[0], '/otra/foto.jpg']})
        assert malo.status_code == 400
        r = auth_client.post('/api/cot-new/pagar', json={'key': 'CN-PAGO-FOTOS', 'foto': urls[0], 'fotos': urls, 'monto': '90'})
        assert r.status_code == 200, r.json
        fila = next(c for c in auth_client.get('/api/cot-new/lista').json['cotizaciones'] if c['key'] == 'CN-PAGO-FOTOS')
        assert fila['FOTO PAGO'] == urls[0]
        assert fila['_FOTOS_PAGO'] == urls
        assert fila['MONTO PAGADO'] == '90.00'
        with app.app_context():
            from services.operaciones_modulo import fila_operacion
            caso = fila_operacion(1, 'CN-PAGO-FOTOS', json.loads(NucleusData.query.filter_by(
                proyecto_id=pid, key_value='CN-PAGO-FOTOS').one().data_json))
            assert caso['fotos_pago'] == urls and caso['foto_pago'] == urls[0]
    finally:
        with app.app_context():
            NucleusData.query.filter_by(proyecto_id=pid, key_value='CN-PAGO-FOTOS').delete(); db.session.commit()


def test_transito_puede_regresar_a_caja_chica(app, auth_client):
    with app.app_context():
        pid = Proyecto.query.filter_by(nombre='Cotizaciones').one().id
        db.session.add(NucleusData(proyecto_id=pid, key_value='CN-TRANS-CC', data_json=json.dumps({
            'CLIENTE': 'CLARO', 'ESTADO COTIZACION': 'Aprobado', 'TIPO GASTO APROBACION': 'Tránsito',
            'FECHA PAGO': '2026-12-22 10:00:00', 'FOTO PAGO': '/api/cotizacion/correo/%d/CN-TRANS-CC/pago_x.jpg' % pid,
            'MONTO PAGADO': '80.00', 'MONTO TRANSITO': '80.00', 'SUB TOTAL + FEE': '100.00',
            'NUMERO WO': 'CM-20261222-00000001', 'NOMBRE SITE': 'SITE PRUEBA'})))
        db.session.commit()
    try:
        r = auth_client.post('/api/cot-new/mover', json={'key': 'CN-TRANS-CC', 'desde': 'transito', 'hacia': 'cajachica'})
        assert r.status_code == 200, r.json
        fila = next(c for c in auth_client.get('/api/cot-new/lista').json['cotizaciones'] if c['key'] == 'CN-TRANS-CC')
        assert fila['TIPO GASTO APROBACION'] == 'Caja Chica'
        assert 'transito' not in fila['pestanas'] and 'atendido' in fila['pestanas']
        with app.app_context():
            datos = json.loads(NucleusData.query.filter_by(proyecto_id=pid, key_value='CN-TRANS-CC').one().data_json)
            assert not datos.get('_TRANSITO_A_PROVEEDOR') and datos.get('_PROVEEDOR_PARALELO') is False
    finally:
        with app.app_context():
            NucleusData.query.filter_by(proyecto_id=pid, key_value='CN-TRANS-CC').delete(); db.session.commit()


def test_estado_de_pago_y_operativo():
    from blueprints.cot_new import estado_operativo, estado_pago
    base = {'ESTADO COTIZACION': 'Aprobado'}
    assert estado_pago({'ESTADO COTIZACION': 'En Aprobación'}) == '' and estado_operativo({'ESTADO COTIZACION': 'En Aprobación'}) == ''
    assert estado_pago({**base, '_PAGO_PENDIENTE': '1', 'TIPO GASTO APROBACION': 'Caja Chica'}) == 'Pendiente Depósito'
    assert estado_pago({**base, 'TIPO GASTO APROBACION': 'Caja Chica', 'FECHA PAGO': 'x'}) == 'Depositado Caja Chica'
    assert estado_pago({**base, 'TIPO GASTO APROBACION': 'Tránsito', 'FECHA PAGO': 'x'}) == 'Depositado sin proveedor'
    factura = {'NUMERO FACTURA PROVEEDOR': 'F1', 'NUMERO OC PROVEEDOR': 'OC1', 'ADJUNTO FACTURA PROVEEDOR': '/f.pdf', 'SUBTOTAL FACTURA PROVEEDOR': '10'}
    assert estado_pago({**base, 'TIPO GASTO APROBACION': 'Tránsito', 'FECHA PAGO': 'x', **factura}) == 'Facturado Proveedor'
    assert estado_pago({**base, 'TIPO GASTO APROBACION': 'Proveedor', '_PAGO_PENDIENTE': '1'}) == 'Pendiente Depósito'
    # Operativo: por las fechas de la ficha (todas las WO) y Sustentado al pasar a Atendido.
    assert estado_operativo({**base, 'NUMERO WO': 'CM-1'}) == 'Pdt. ejecutar'
    assert estado_operativo({**base, 'NUMERO WO': 'CM-1', 'INICIO EJECUCION': '2026-11-10 08:00:00'}) == 'En ejecución'
    assert estado_operativo({**base, 'NUMERO WO': 'CM-1', 'INICIO EJECUCION': 'a', 'FIN EJECUCION': 'b'}) == 'Ejecutado en campo'
    dos = {**base, 'NUMERO WO': 'CM-1, CM-2', '_EJECUCION_WO': {'cm-1': {'inicio': 'a', 'fin': 'b'}}}
    assert estado_operativo(dos) == 'En ejecución'
    dos['_EJECUCION_WO']['cm-2'] = {'inicio': 'a', 'fin': 'b'}
    assert estado_operativo(dos) == 'Ejecutado en campo'
    assert estado_operativo({'ESTADO COTIZACION': 'Atendido'}) == 'Sustentado'


def test_eliminar_cotizaciones_marcadas(app, auth_client, cambiar_rol):
    with app.app_context():
        pid = Proyecto.query.filter_by(nombre='Cotizaciones').one().id
        db.session.add_all([NucleusData(proyecto_id=pid, key_value=k, data_json=json.dumps({'CLIENTE': 'CLARO'}))
                            for k in ('CN-DEL-1', 'CN-DEL-2')])
        db.session.commit()
    try:
        cambiar_rol(auth_client, 'zeno')
        assert 'id="cc-eliminar"' in auth_client.get('/cot-new/').get_data(as_text=True)
        cambiar_rol(auth_client, 'admin')
        assert 'id="cc-eliminar"' not in auth_client.get('/cot-new/').get_data(as_text=True)
        assert auth_client.post('/api/cot-new/eliminar', json={'keys': ['CN-DEL-1']}).status_code == 403
        cambiar_rol(auth_client, 'zeno')
        assert auth_client.post('/api/cot-new/eliminar', json={'keys': ['CN-DEL-1', 'CN-DEL-2']}).json == {'success': True, 'deleted': 2}
        with app.app_context():
            assert not NucleusData.query.filter(NucleusData.key_value.in_(['CN-DEL-1', 'CN-DEL-2'])).count()
    finally:
        with app.app_context():
            NucleusData.query.filter(NucleusData.key_value.in_(['CN-DEL-1', 'CN-DEL-2'])).delete(); db.session.commit()


def test_depositos_de_caja_chica_por_cotizacion(app, auth_client):
    from models import CajaChicaSolicitud
    base = {'documento': '70000000', 'tecnico': 'Técnico', 'proyecto': 'CLARO', 'motivo': 'x', 'banco': 'BCP', 'cuenta': '123456'}
    revision = lambda cot: json.dumps([{'revision': {'cotizacion': cot}}])
    with app.app_context():
        pid = Proyecto.query.filter_by(nombre='Cotizaciones').one().id
        db.session.add_all([
            NucleusData(proyecto_id=pid, key_value='CN-DEP-1', data_json=json.dumps({'N° COTIZACION': 'COT-DEP-1', 'CLIENTE': 'CLARO'})),
            CajaChicaSolicitud(codigo='COB-90001', total=50, estado='DEPOSITADO', historial=revision('cot-dep-1'), **base),
            CajaChicaSolicitud(codigo='COB-90002', total=30, estado='VALIDADO', historial=revision('COT-DEP-1'), **base),
            CajaChicaSolicitud(codigo='COB-90003', total=99, estado='ANULADO', historial=revision('COT-DEP-1'), **base)])
        db.session.commit()
    try:
        fila = next(c for c in auth_client.get('/api/cot-new/lista').json['cotizaciones'] if c['key'] == 'CN-DEP-1')
        assert [(d['codigo'], d['monto'], d['estado'], d['tecnico']) for d in fila['depositos_cc']] == [
            ('COB-90001', '50.00', 'Depositada', 'Técnico'), ('COB-90002', '30.00', 'Validada', 'Técnico')]
        assert all(isinstance(d['id'], int) for d in fila['depositos_cc'])
    finally:
        with app.app_context():
            NucleusData.query.filter_by(key_value='CN-DEP-1').delete()
            CajaChicaSolicitud.query.filter(CajaChicaSolicitud.codigo.like('COB-9000%')).delete(synchronize_session=False)
            db.session.commit()


def test_pestana_wo_site_pendiente():
    from blueprints.cot_new import falta_wo_site, pestanas_de
    base = {'ESTADO COTIZACION': 'Aprobado', 'NUMERO WO': 'CM-20261109-00000002', 'NOMBRE SITE': 'LIMA_CENTRO'}
    assert not falta_wo_site(base) and 'pendientes' not in pestanas_de(base)
    for cambio in ({'NUMERO WO': ''}, {'NUMERO WO': 'NO TIENE'}, {'NOMBRE SITE': ' '}, {'NOMBRE SITE': 'site pendiente'}):
        datos = {**base, **cambio}
        assert pestanas_de(datos)[-1] == 'pendientes' and pestanas_de(datos)[0] == 'sustentar'  # se suma a la normal
    assert 'pendientes' not in pestanas_de({**base, 'NUMERO WO': '', 'ESTADO COTIZACION': 'Anulado'})
    assert pestanas_de({**base, 'NOMBRE SITE': '', '_PAGO_PENDIENTE': '1', 'TIPO GASTO APROBACION': 'Caja Chica'}) == ['sustentar', 'cajachica', 'pendientes']


def test_sla_proveedor_guarda_fecha_al_completar_facturas(app):
    from blueprints.cotizacion import _marcar_fecha_factura
    row = {'NUMERO FACTURA PROVEEDOR': 'F001-1', 'NUMERO OC PROVEEDOR': 'OC-1', 'SUBTOTAL FACTURA PROVEEDOR': '100.00'}
    _marcar_fecha_factura(row)
    assert 'FECHA FACTURA PROVEEDOR' not in row  # falta el archivo de la factura
    row['ADJUNTO FACTURA PROVEEDOR'] = '/api/cotizacion/correo/1/X/factura_proveedor_a.pdf'
    _marcar_fecha_factura(row)
    primera = row['FECHA FACTURA PROVEEDOR']
    _marcar_fecha_factura(row)
    assert row['FECHA FACTURA PROVEEDOR'] == primera  # el SLA se cierra una sola vez


def test_descargar_facturas_proveedor_en_zip(app, auth_client):
    import os
    import shutil
    import zipfile
    from werkzeug.utils import secure_filename
    from blueprints.cotizacion import _cot_folder
    clave = 'CN-FACT-ZIP'
    with app.app_context():
        pid = Proyecto.query.filter_by(nombre='Cotizaciones').one().id
        url = '/api/cotizacion/correo/%d/%s/factura_proveedor_1.pdf' % (pid, clave)
        db.session.add(NucleusData(proyecto_id=pid, key_value=clave, data_json=json.dumps({
            'CLIENTE': 'CLARO', 'ESTADO COTIZACION': 'Aprobado', 'TIPO GASTO APROBACION': 'Proveedor',
            '_PROVEEDOR_REGISTROS': [{'factura': 'F1', 'oc': 'OC1', 'subtotal': '10', 'url': url, 'urls': [url]}],
        })))
        db.session.commit()
        carpeta = _cot_folder(pid, secure_filename(clave))
        os.makedirs(carpeta, exist_ok=True)
        with open(os.path.join(carpeta, 'factura_proveedor_1.pdf'), 'wb') as archivo:
            archivo.write(b'%PDF-1.4 prueba')
    try:
        assert auth_client.get('/api/cot-new/NO-EXISTE/facturas').status_code == 404
        r = auth_client.get('/api/cot-new/%s/facturas' % clave)
        assert r.status_code == 200 and r.mimetype == 'application/zip'
        with zipfile.ZipFile(io.BytesIO(r.data)) as z:
            nombre = z.namelist()[0]
            assert nombre.startswith('factura_01') and z.read(nombre) == b'%PDF-1.4 prueba'
    finally:
        with app.app_context():
            NucleusData.query.filter_by(proyecto_id=pid, key_value=clave).delete()
            db.session.commit()
        shutil.rmtree(carpeta, ignore_errors=True)
