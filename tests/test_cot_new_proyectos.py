"""Nuevo registro de Cotizaciones: cada usuario solo ve los proyectos FLM asignados."""
import json
import re

from db import db
from models import AccesoProyecto, Proyecto, Usuario


def _proyectos_del_html(html):
    m = re.search(r'<script id="cn-config" type="application/json">(.*?)</script>', html, re.S)
    assert m, 'No se encontró cn-config en la página.'
    return json.loads(m.group(1)).get('proyectos')


def test_cotizaciones_nuevo_registro_solo_muestra_proyectos_asignados(app, client):
    with app.app_context():
        creados = []
        for nombre in ('FLM - CLARO', 'FLM - ENTEL', 'Cotizaciones'):
            if not Proyecto.query.filter_by(nombre=nombre).first():
                p = Proyecto(nombre=nombre)
                db.session.add(p); db.session.flush()
                creados.append(p.id)
        usuario = Usuario(username='gestor-proyectos-qa', password_hash='no-login', rol='gestor')
        db.session.add(usuario); db.session.flush(); uid = usuario.id
        for nombre in ('Cotizaciones', 'FLM - CLARO'):
            p = Proyecto.query.filter_by(nombre=nombre).one()
            db.session.add(AccesoProyecto(usuario_id=uid, proyecto_id=p.id, restricciones='{}'))
        cot_id = Proyecto.query.filter_by(nombre='Cotizaciones').one().id
        db.session.commit()
    try:
        with client.session_transaction() as ses:
            ses.update(user_id=uid, rol='gestor', username='gestor-proyectos-qa',
                       current_proyecto_id=cot_id, current_proyecto_nombre='Cotizaciones')
        r = client.get('/cot-new/')
        assert r.status_code == 200
        assert _proyectos_del_html(r.get_data(as_text=True)) == ['FLM - CLARO']
        assert client.get('/api/cot-new/sites?proyecto=FLM - ENTEL&q=algo').status_code == 400
    finally:
        with app.app_context():
            AccesoProyecto.query.filter_by(usuario_id=uid).delete()
            db.session.delete(db.session.get(Usuario, uid))
            for pid in creados:
                p = db.session.get(Proyecto, pid)
                if p is not None:
                    db.session.delete(p)
            db.session.commit()
