from io import BytesIO

import pytest
from openpyxl import load_workbook


@pytest.mark.parametrize('tipo, columnas', [
    ('filtros', ('columna', 'valor')),
    ('tablas', ('columna_criterio', 'valor_criterio', 'nueva_columna', 'nuevo_valor')),
])
def test_descarga_plantillas_maestro_con_el_formato_de_importacion(auth_client, tipo, columnas):
    respuesta = auth_client.get('/api/master/template/' + tipo)
    assert respuesta.status_code == 200
    assert 'attachment' in respuesta.headers['Content-Disposition']
    libro = load_workbook(BytesIO(respuesta.data), read_only=True)
    try:
        assert list(libro['Plantilla'].values) == [columnas]
    finally:
        libro.close()
