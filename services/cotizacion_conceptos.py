"""Catálogo y homologación de conceptos de cotización."""
import re
import unicodedata


CATALOGO = {
    'ACARREO': ('COMBUSTIBLE', 'GRUPO ELECTRÓGENO', 'BATERÍAS', 'EQUIPOS'),
    'ALQUILER': ('LOCAL', 'EQUIPOS', 'GRUPO ELECTRÓGENO', 'VEHÍCULO'),
    'HERRAMIENTA Y EPP': ('HERRAMIENTAS', 'EPP'),
    'MATERIALES Y REPUESTOS': ('MATERIALES', 'REPUESTOS'),
    'OTROS PAGOS MENORES': ('SOPORTE ADICIONAL', 'HOMOLOGACIÓN', 'RESGUARDO POLICIAL'),
    'TRABAJOS - AA': ('TRABAJOS - AA',),
    'TRABAJOS DE ENERGÍA': ('GRUPO ELECTRÓGENO', 'MEDIA TENSIÓN', 'BAJA TENSIÓN', 'BANCO DE BATERÍAS'),
    'TRABAJOS DE INFRAESTRUCTURA': ('EXTINTORES', 'LIMPIEZA, DESMALEZADO O FUMIGACIONES', 'PUERTAS Y ACCESO',
                                    'REPARACIÓN DE MUROS Y ESTRUCTURAS', 'REPARACIONES MENORES / OTROS'),
    'TRANSPORTE DE MATERIALES / EQUIPOS / PERSONAL': ('TRANSPORTE DE MATERIALES / EQUIPOS / PERSONAL',),
    'VIÁTICOS': ('VIÁTICOS',),
}

_REGLAS = {
    'ACARREO': (r'combustible|petroleo|diesel|gasolina', r'grupo electrogeno|generador(?:es)?|gep|ge',
                r'baterias?', r'equipos?'),
    'ALQUILER': (r'local(?:es)?|almacen(?:es)?', r'equipos?', r'grupo electrogeno|generador(?:es)?|gep|ge',
                 r'vehiculos?|camionetas?|camiones?|movilidad|motos?'),
    'HERRAMIENTA Y EPP': (r'herramientas?', r'epp|equipos? de proteccion personal'),
    'MATERIALES Y REPUESTOS': (r'material(?:es)?|insumos?', r'repuestos?|refacciones?'),
    'OTROS PAGOS MENORES': (r'soporte adicional', r'homologacion', r'resguardo policial|custodia policial'),
    'TRABAJOS - AA': (r'aire acondicionado|hvac|trabajos aa',),
    'TRABAJOS DE ENERGÍA': (r'grupo electrogeno|generador(?:es)?|gep', r'media tension', r'baja tension', r'banco de baterias'),
    'TRABAJOS DE INFRAESTRUCTURA': (r'extintores?', r'limpieza|desmalezad\w*|fumigacion\w*',
                                    r'puertas?|control de acceso', r'muros?|estructuras?', r'reparaciones? menores?'),
}

TIPO = 'TIPO DE CONCEPTO'
SUBTIPO = 'SUBTIPO DE CONCEPTO'


def _normalizar(valor):
    texto = unicodedata.normalize('NFKD', str(valor or '').casefold())
    texto = ''.join(c for c in texto if not unicodedata.combining(c))
    return ' '.join(re.findall(r'[a-z0-9]+', texto))


def _incluye(texto, patron):
    return bool(re.search(r'\b(?:' + patron + r')\b', texto))


def _subtipos(tipo, texto):
    return [subtipo for subtipo, patron in zip(CATALOGO[tipo], _REGLAS.get(tipo, ())) if _incluye(texto, patron)]


def clasificar(datos, items=()):
    """Completa equivalencias claras y deja las coincidencias ambiguas sin clasificar."""
    original = _normalizar(datos.get(TIPO) or datos.get('TIPO DE COTIZACION'))
    explicito = next((tipo for tipo in CATALOGO if _normalizar(tipo) == original), '')
    declarado = datos.get(SUBTIPO)
    if explicito and declarado in CATALOGO[explicito]:
        return explicito, declarado

    texto = _normalizar(' '.join(str(v or '') for v in (datos.get('MOTIVO'), datos.get('OBJETIVO'),
        *(i.get('texto') or i.get('descripcion') for i in (items or []) if isinstance(i, dict)))))
    if explicito:
        opciones = CATALOGO[explicito] if len(CATALOGO[explicito]) == 1 else _subtipos(explicito, texto)
        return explicito, opciones[0] if len(opciones) == 1 else ''

    candidatos = {}
    for tipo, patron in (
        ('ACARREO', r'acarreos?'),
        ('ALQUILER', r'alquiler(?:es)?|arrendamiento'),
        ('TRANSPORTE DE MATERIALES / EQUIPOS / PERSONAL', r'transporte|traslado|flete'),
        ('VIÁTICOS', r'viaticos?'),
    ):
        if _incluye(texto, patron) or _incluye(original, patron):
            candidatos[tipo] = list(CATALOGO[tipo]) if len(CATALOGO[tipo]) == 1 else _subtipos(tipo, texto)
    for tipo in ('HERRAMIENTA Y EPP', 'MATERIALES Y REPUESTOS', 'OTROS PAGOS MENORES', 'TRABAJOS - AA',
                 'TRABAJOS DE ENERGÍA', 'TRABAJOS DE INFRAESTRUCTURA'):
        opciones = _subtipos(tipo, texto)
        if tipo == 'TRABAJOS DE ENERGÍA' and not _incluye(texto, r'instalacion|mantenimiento|reparacion|trabajos?'):
            continue
        if opciones:
            candidatos[tipo] = opciones
    if len(candidatos) == 1:
        tipo, opciones = next(iter(candidatos.items()))
        return tipo, opciones[0] if len(opciones) == 1 else ''
    return '', ''
