"""Lectura del asunto original de archivos de correo."""
from email import policy
from email.parser import BytesHeaderParser


def leer_asunto(fuente, extension):
    """Lee únicamente el asunto y limita la lectura de adjuntos grandes."""
    limite = 20 * 1024 * 1024
    contenido = fuente.read(limite + 1)
    if len(contenido) > limite:
        raise ValueError('El correo supera el máximo de 20 MB para leer el asunto.')
    if extension == '.eml':
        mensaje = BytesHeaderParser(policy=policy.default).parsebytes(contenido)
        return str(mensaje.get('Subject') or '')
    if extension == '.msg':
        import extract_msg
        with extract_msg.openMsg(contenido, delayAttachments=True) as mensaje:
            return str(getattr(mensaje, 'subject', '') or '')
    raise ValueError('El adjunto debe estar en formato MSG o EML para leer su asunto.')
