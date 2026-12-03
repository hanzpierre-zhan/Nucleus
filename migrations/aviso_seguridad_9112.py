"""Publica el aviso de la campaña «El lunes y la cultura de seguridad 9112».

Se crea una sola vez; después se puede editar, vencer o desactivar desde
Configuración → Avisos, como cualquier otro aviso.
"""
import hashlib
import json

from db import db
from models import TokenStore

CLAVE = 'aviso_nucleus_' + hashlib.sha256(b'seguridad-9112-2026-11-30').hexdigest()[:32]
TITULO = 'El lunes y la cultura de seguridad 9112'
MENSAJE = ('✅👷🏼‍♂️ EL LUNES Y LA CULTURA DE SEGURIDAD 9112 👷🏼‍♀️📢 30/11/2026\n\n'
           'https://forms.cloud.microsoft/r/484HJ1igiP\n\n'
           'Registro de Asistencia y Evaluación')
AVISO = {'titulo': TITULO, 'mensaje': MENSAJE, 'inicio': '2026-11-30T00:00', 'fin': '2026-12-31T23:59',
         'movil': True, 'web': True, 'activo': True}


def aplicar():
    """Crea el aviso si todavía no existe. Devuelve True solo cuando lo creó."""
    if TokenStore.query.filter_by(clave=CLAVE).first():
        return False
    db.session.add(TokenStore(clave=CLAVE, valor=json.dumps(AVISO, ensure_ascii=False)))
    db.session.commit()
    return True


def instalar():
    """Al publicar: solo en la base real (Postgres). Los tests llaman a `aplicar()`."""
    if db.engine.dialect.name != 'postgresql':
        return False
    return aplicar()
