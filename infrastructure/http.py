"""Errores, compresión y caché HTTP; sin reglas de negocio."""

import gzip
from flask import abort, request, jsonify, Response, current_app
from werkzeug.exceptions import HTTPException


MENSAJES_ERROR = {
    403: ("Sin acceso", "No tienes permiso para ver esta página. Si lo necesitas, pídelo al administrador."),
    404: ("Página no encontrada", "La página o el recurso que buscas no existe."),
    405: ("Acción no permitida", "Esta página no admite esa acción."),
    413: ("Archivo muy pesado", "El archivo supera el tamaño permitido."),
    500: ("Algo salió mal", "Tuvimos un problema al cargar esta página. Inténtalo de nuevo en unos minutos."),
}


def _pagina_error_http(titulo, mensaje, codigo):
    """Página de error con la marca de Nucleus para la navegación web.
    No depende de plantillas: si el error viene de una plantilla, esta sigue funcionando."""
    html = (
        '<!DOCTYPE html>\n<html lang="es">\n<head>\n'
        '<meta charset="utf-8">\n'
        '<meta name="viewport" content="width=device-width, initial-scale=1">\n'
        '<meta name="robots" content="noindex, nofollow">\n'
        '<link rel="icon" type="image/svg+xml" href="/static/img/brand-symbol.svg?v=5">\n'
        "<title>%s · Nucleus</title>\n"
        "<style>"
        ":root{color-scheme:light dark}"
        "body{font-family:system-ui,-apple-system,'Segoe UI',Arial,sans-serif;background:#f4f5f8;color:#1d1d1f;"
        "display:flex;align-items:center;justify-content:center;min-height:100vh;margin:0;padding:1rem;box-sizing:border-box}"
        "main{background:#fff;padding:2.5rem 2rem;border-radius:16px;box-shadow:0 8px 30px rgba(15,23,42,.08);"
        "text-align:center;max-width:420px;width:100%%}"
        "img{width:48px;height:48px;margin-bottom:1rem}"
        ".codigo{font-size:.85rem;font-weight:600;letter-spacing:.08em;color:#6b7280;margin:0}"
        "h1{margin:.25rem 0 .5rem;font-size:1.6rem}"
        "p{color:#4b5563;margin:0 0 1.5rem;line-height:1.5}"
        "nav{display:flex;gap:.75rem;justify-content:center;flex-wrap:wrap}"
        "a{display:inline-block;padding:.6rem 1.2rem;border-radius:10px;text-decoration:none;font-weight:600}"
        ".primario{background:#173E76;color:#fff}.secundario{border:1px solid #d1d5db;color:#1d1d1f}"
        "a:focus-visible{outline:3px solid #7aa7e6;outline-offset:2px}"
        "@media (prefers-color-scheme:dark){body{background:#0f1115;color:#f3f4f6}main{background:#181b22;box-shadow:none}"
        "p{color:#9ca3af}.secundario{border-color:#374151;color:#f3f4f6}}"
        "</style>\n"
        '</head>\n<body>\n<main>\n'
        '<img src="/static/img/brand-symbol.svg?v=5" alt="Nucleus">\n'
        '<p class="codigo">ERROR %s</p>\n'
        "<h1>%s</h1>\n<p>%s</p>\n"
        '<nav><a class="secundario" href="javascript:history.back()">Volver</a>'
        '<a class="primario" href="/">Ir al inicio</a></nav>\n'
        "</main>\n</body>\n</html>\n"
    ) % (titulo, codigo, titulo, mensaje)
    return Response(html, status=codigo, mimetype="text/html")


def _pide_pagina_html():
    """La petición viene de navegar con el navegador (no de un fetch/API que espera JSON)."""
    if request.path.startswith("/api") or "/api/" in request.path or request.method != "GET":
        return False
    if request.headers.get("X-Requested-With") == "XMLHttpRequest":
        return False
    aceptados = request.accept_mimetypes
    return aceptados.best == "text/html" or (
        aceptados.accept_html and aceptados["text/html"] >= aceptados["application/json"])


def _register_error_handlers(app):
    @app.errorhandler(Exception)
    def handle_exception(e):
        if isinstance(e, HTTPException):
            # Las APIs mantienen el contrato JSON. La navegación web recibe una página
            # amigable: 404 siempre fuera de /api, y 403/405/413/500 cuando el navegador pide HTML.
            if e.code in MENSAJES_ERROR and (
                    (e.code == 404 and not request.path.startswith("/api")) or _pide_pagina_html()):
                return _pagina_error_http(*MENSAJES_ERROR[e.code], e.code)
            return jsonify(error=e.description), e.code
        # Errores 500: loguear el traceback y NO filtrar str(e) al cliente.
        current_app.logger.exception("Error no controlado en %s", request.path)
        if _pide_pagina_html():
            return _pagina_error_http(*MENSAJES_ERROR[500], 500)
        return jsonify(error="Error interno del servidor"), 500


def _register_security_headers(app):
    """Cabeceras de seguridad comunes. Nucleus es interno: los buscadores no deben indexarlo."""
    @app.route("/robots.txt")
    def robots_txt():
        return Response("User-agent: *\nDisallow: /\n", mimetype="text/plain")

    @app.before_request
    def _evidencia_no_publica():
        # Cotizaciones guarda correos y fotos de pago en static/evidencia; Flask sirve
        # static/ sin login. Esos archivos solo se entregan por sus rutas /api con permiso.
        if request.path.startswith(("/static/evidencia/", "/static/uploads/")):
            abort(404)

    @app.after_request
    def _cabeceras_seguridad(response):
        cabeceras = response.headers
        cabeceras.setdefault("X-Content-Type-Options", "nosniff")
        cabeceras.setdefault("X-Frame-Options", "SAMEORIGIN")
        cabeceras.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        cabeceras.setdefault("X-Robots-Tag", "noindex, nofollow")
        if request.is_secure:
            cabeceras.setdefault("Strict-Transport-Security", "max-age=31536000")
        return response


def _register_compress(app):
    @app.after_request
    def _compress_response(response):
        try:
            if response.direct_passthrough:
                return response
            if response.status_code < 200 or response.status_code >= 300:
                return response
            if response.headers.get("Content-Encoding"):
                return response
            if "gzip" not in request.accept_encodings:
                return response
            ctype = (response.content_type or "").lower()
            if not any(
                t in ctype
                for t in (
                    "text/",
                    "application/json",
                    "application/javascript",
                    "application/xml",
                    "image/svg",
                )
            ):
                return response
            data = response.get_data()
            if len(data) < 1024:
                return response
            # Nivel adaptativo: comprimir a nivel 6 una respuesta grande (la
            # tabla FLM ronda los 9 MB) cuesta ~1 s de CPU en una instancia
            # pequeña. Para esos tamaños el nivel 3 obtiene casi el mismo
            # resultado con la mitad de CPU; las respuestas pequeñas siguen
            # usando el nivel 6.
            nivel = 3 if len(data) >= 1_000_000 else 6
            compressed = gzip.compress(data, nivel)
            if len(compressed) >= len(data):
                return response
            response.set_data(compressed)
            response.headers["Content-Encoding"] = "gzip"
            response.headers["Content-Length"] = str(len(compressed))
            vary = response.headers.get("Vary")
            response.headers["Vary"] = (
                (vary + ", Accept-Encoding") if vary else "Accept-Encoding"
            )
        except Exception:
            pass
        return response


def _register_no_cache_html(app):
    @app.after_request
    def _no_cache_html(response):
        try:
            if response.mimetype == "text/html" and not response.headers.get(
                "Cache-Control"
            ):
                response.headers["Cache-Control"] = "no-cache"
        except Exception:
            pass
        return response
