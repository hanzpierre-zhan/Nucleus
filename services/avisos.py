"""Avisos programables para Nucleus web y móvil."""
import hashlib
import html
import json
import re
from datetime import datetime
from zoneinfo import ZoneInfo

from flask import request

from models import TokenStore


LIMA = ZoneInfo('America/Lima')
CLAVE = 'aviso_general_nucleus'
PREFIJO = 'aviso_nucleus_'
URL = re.compile(r'https?://[^\s<>"\']+')
PREDETERMINADO = {
    'titulo': 'Cierre de rendiciones',
    'mensaje': ('Estimado personal:\n\n'
                'Las rendiciones de casos anteriores se recibirán hasta el 5 de diciembre a las 13:00 h, hora de Perú. '
                'Después de esa hora, ya no podrás cargar esos casos en Nucleus. '
                'Las rendiciones pendientes pasarán a descuento.'),
    'inicio': '2026-12-03T00:00',
    'fin': '2026-12-05T13:00',
    'movil': True,
    'web': True,
    'activo': True,
    'mostrar_hora': True,
}


def registro(clave=CLAVE):
    return TokenStore.query.filter_by(clave=clave).one_or_none()


def configuracion(fila):
    return json.loads(fila.valor) if fila else dict(PREDETERMINADO)


def listado():
    filas = (TokenStore.query.filter((TokenStore.clave == CLAVE) | TokenStore.clave.startswith(PREFIJO, autoescape=True))
             .order_by(TokenStore.id.desc()))
    avisos = [{**configuracion(fila), 'clave': fila.clave} for fila in filas]
    if not any(aviso['clave'] == CLAVE for aviso in avisos):
        avisos.append({**PREDETERMINADO, 'clave': CLAVE})
    return avisos


def _fecha(valor):
    return datetime.strptime(valor, '%Y-%m-%dT%H:%M').replace(tzinfo=LIMA)


def enlazar(texto):
    """Escapa el mensaje y convierte los enlaces http(s) en enlaces reales.

    Los avisos se escriben como texto plano; este filtro evita que el enlace de
    un formulario quede como texto sin poder abrirse.
    """
    escapado = html.escape(str(texto or ''))
    return URL.sub(lambda match: '<a href="%s" target="_blank" rel="noopener noreferrer">%s</a>'
                   % (match.group(0), match.group(0)), escapado)


def validar(form):
    aviso = {k: form.get(k, '').strip() for k in ('titulo', 'mensaje', 'inicio', 'fin')}
    aviso.update({k: k in form for k in ('movil', 'web', 'activo', 'mostrar_hora')})
    if not 0 < len(aviso['titulo']) <= 100 or not 0 < len(aviso['mensaje']) <= 2000:
        raise ValueError('Completa el título (hasta 100 caracteres) y el mensaje (hasta 2000).')
    try:
        inicio, fin = _fecha(aviso['inicio']), _fecha(aviso['fin'])
    except ValueError:
        raise ValueError('Ingresa la fecha y hora de inicio y vencimiento.') from None
    if fin <= inicio:
        raise ValueError('El vencimiento debe ser posterior al inicio.')
    if aviso['activo'] and not (aviso['movil'] or aviso['web']):
        raise ValueError('Selecciona Móvil o Web para habilitar el aviso.')
    return aviso


def estado(aviso, ahora):
    if not aviso['activo']:
        return 'Desactivado'
    if ahora < _fecha(aviso['inicio']):
        return 'Programado'
    if ahora >= _fecha(aviso['fin']):
        return 'Vencido'
    return 'Activo'


def vigentes(canal, ahora=None):
    clave_contexto = 'nucleus.avisos'
    if clave_contexto not in request.environ:
        request.environ[clave_contexto] = listado()
    ahora = ahora or datetime.now(LIMA)
    resultado = []
    for aviso in request.environ[clave_contexto]:
        if not aviso[canal] or estado(aviso, ahora) != 'Activo':
            continue
        fin = _fecha(aviso['fin'])
        version = hashlib.sha256(json.dumps(aviso, sort_keys=True).encode()).hexdigest()[:16]
        # La hora solo se muestra si el aviso lo pide; para campañas basta la fecha.
        vence_texto = fin.strftime('%d/%m/%Y · %H:%M h (Perú)') if aviso.get('mostrar_hora', True) else fin.strftime('%d/%m/%Y')
        resultado.append({**aviso, 'version': version, 'vence': fin.isoformat(), 'vence_texto': vence_texto})
    return resultado
