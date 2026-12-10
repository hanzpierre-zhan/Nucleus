import json

from services.utilidades import safe_json_dumps


def test_texto_con_surrogates_o_nulo_se_guarda_limpio():
    sucio = {'asunto': 'Conformidad \udc80 cliente', 'nombre': 'correo\x00.msg',
             'lista': ['ok', 'x\udfff'], 'anidado': {'clave\ud800': 1}}
    texto = safe_json_dumps(sucio)
    assert '\x00' not in texto
    for roto in ('\udc80', '\udfff', '\ud800'):
        assert roto not in texto
    limpio = json.loads(texto)
    assert limpio['asunto'] == 'Conformidad  cliente'
    assert limpio['nombre'] == 'correo.msg'
    assert limpio['lista'][1] == 'x'
    assert limpio['anidado'] == {'clave': 1}


def test_json_normal_no_cambia():
    datos = {'a': 'Cotización Ñ', 'b': [1, 2], 'c': None, 'd': True}
    assert json.loads(safe_json_dumps(datos)) == datos
