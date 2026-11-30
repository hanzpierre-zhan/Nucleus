"""Zeno y suport pueden agregar solicitudes en Caja Chica (como un depositante); otros roles no."""
import pytest


@pytest.mark.parametrize('rol,permitido', [('zeno', True), ('suport', True), ('supervisor', False)])
def test_solicitar_por_rol(auth_client, cambiar_rol, rol, permitido):
    cambiar_rol(auth_client, rol)
    respuesta = auth_client.get('/caja-chica/solicitar')
    if permitido:
        assert respuesta.status_code == 302 and '/form-pruebas/caja-chica' in respuesta.location
        # El formulario del portal abre como asignado (sin pedir DNI).
        assert auth_client.get('/form-pruebas/caja-chica/datos').json.get('asignado') is True
    else:
        assert respuesta.status_code == 403
