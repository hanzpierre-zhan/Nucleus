"""Aviso general programable y compartido por Nucleus web y móvil."""
import hashlib
import json
from datetime import datetime
from zoneinfo import ZoneInfo

from flask import request

from models import TokenStore


LIMA = ZoneInfo('America/Lima')
CLAVE = 'aviso_general_nucleus'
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
}


def registro():
    return TokenStore.query.filter_by(clave=CLAVE).one_or_none()


def configuracion(fila):
    return json.loads(fila.valor) if fila else dict(PREDETERMINADO)


def _fecha(valor):
    return datetime.strptime(valor, '%Y-%m-%dT%H:%M').replace(tzinfo=LIMA)


def validar(form):
    aviso = {k: form.get(k, '').strip() for k in ('titulo', 'mensaje', 'inicio', 'fin')}
    aviso.update({k: k in form for k in ('movil', 'web', 'activo')})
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


def vigente(canal, ahora=None):
    clave_contexto = 'nucleus.aviso_general'
    if clave_contexto not in request.environ:
        request.environ[clave_contexto] = configuracion(registro())
    aviso = request.environ[clave_contexto]
    if not aviso['activo'] or not aviso[canal]:
        return None
    fin = _fecha(aviso['fin'])
    if not _fecha(aviso['inicio']) <= (ahora or datetime.now(LIMA)) < fin:
        return None
    version = hashlib.sha256(json.dumps(aviso, sort_keys=True).encode()).hexdigest()[:16]
    return {**aviso, 'version': version, 'vence': fin.isoformat(),
            'vence_texto': fin.strftime('%d/%m/%Y · %H:%M h (Perú)')}
