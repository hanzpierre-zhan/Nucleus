# -*- coding: utf-8 -*-
"""Punto de entrada de Nucleus (factory + instancia a nivel de módulo).

`gunicorn app:app` (Procfile) y `python app.py` funcionan sin cambios
gracias al `app = create_app()` a nivel de módulo.

Estructura del proyecto:
  app.py          ← composición y arranque
  infrastructure/ ← HTTP y registro de módulos
  config.py       ← configuración por entorno
  db.py           ← singleton SQLAlchemy
  models.py       ← modelos de base de datos
  migrations/     ← migraciones de arranque
  services/       ← lógica de negocio pura (sin rutas)
  blueprints/     ← rutas agrupadas por dominio
  templates/      ← plantillas Jinja2
  static/         ← archivos estáticos
"""

import os
from time import perf_counter
import mimetypes
from flask import Flask

try:
    from db import db
except ImportError as error:
    # Solo el arranque directo en Windows puede usar el entorno local verificado.
    # Las importaciones de servidor y pruebas mantienen sus errores originales.
    import sys
    from pathlib import Path

    local_python = Path(__file__).resolve().parent / ".venv" / "Scripts" / "python.exe"
    blocked = any(
        text in str(error).lower()
        for text in (
            "control de aplicaciones",
            "application control",
        )
    )
    if (
        __name__ == "__main__"
        and sys.platform == "win32"
        and blocked
        and local_python.is_file()
        and Path(sys.executable).resolve() != local_python.resolve()
    ):
        import subprocess

        print(
            "Windows bloqueó una dependencia de este Python. Iniciando Nucleus con .venv…",
            flush=True,
        )
        try:
            result = subprocess.call(
                [str(local_python), str(Path(__file__).resolve()), *sys.argv[1:]],
                cwd=str(Path(__file__).resolve().parent),
            )
        except KeyboardInterrupt:
            result = 130
        raise SystemExit(result)
    raise
from config import Config, get_default_config
from infrastructure.http import (
    _pagina_error_http,
    _register_error_handlers,
    _register_compress,
    _register_no_cache_html,
    _register_security_headers,
)
from infrastructure.blueprints import _register_blueprints

mimetypes.add_type("font/woff2", ".woff2")
mimetypes.add_type("font/woff", ".woff")
mimetypes.add_type("font/ttf", ".ttf")


# ─────────────────────────────────────────────────────────────────────────────
# Invalidación del cache de "opciones del Detalle" (ver blueprints/wo.py)
# ─────────────────────────────────────────────────────────────────────────────
def _on_commit(*_args, **_kwargs):
    from flask import request, has_request_context

    if has_request_context():
        request.environ.pop("nucleus.menu_proyectos_cache", None)
    try:
        from blueprints.wo import invalidar_opciones_cache

        invalidar_opciones_cache()
    except Exception:
        pass
    try:
        from blueprints.pages import invalidar_site_map_cache

        invalidar_site_map_cache()
    except Exception:
        pass


def _register_opciones_cache_invalidation():
    """Cada COMMIT (alta/edición/import de filas) recalcula la lista de opciones."""
    from sqlalchemy import event

    if getattr(_register_opciones_cache_invalidation, "_hecho", False):
        return
    try:
        event.listen(db.session, "after_commit", _on_commit)
        _register_opciones_cache_invalidation._hecho = True
    except Exception:
        pass


# ─────────────────────────────────────────────────────────────────────────────
# App factory
# ─────────────────────────────────────────────────────────────────────────────
def create_app(config_object=None):
    """Construye la app con la configuración indicada (útil para tests)."""
    config = config_object or get_default_config()
    app = Flask(__name__)
    # Render está detrás de un proxy: así request.remote_addr es la IP real del usuario.
    from werkzeug.middleware.proxy_fix import ProxyFix
    app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1)
    startup_started = perf_counter()
    def startup_stage(name):
        app.logger.warning('[startup] %s (%.1f s)', name, perf_counter()-startup_started)
    app.config.from_object(config)
    app.config["SQLALCHEMY_DATABASE_URI"] = config.get_sqlalchemy_uri()
    # connect_args de Postgres (connect_timeout) no existen en sqlite3;
    # se retiran cuando la URI es SQLite (desarrollo/tests locales).
    if app.config["SQLALCHEMY_DATABASE_URI"].startswith("sqlite"):
        _opts = dict(app.config.get("SQLALCHEMY_ENGINE_OPTIONS") or {})
        _opts.pop("connect_args", None)
        app.config["SQLALCHEMY_ENGINE_OPTIONS"] = _opts

    os.makedirs(app.config["EVIDENCIA_DIR"], exist_ok=True)

    _register_error_handlers(app)
    _register_compress(app)
    _register_no_cache_html(app)
    _register_security_headers(app)

    db.init_app(app)
    from services.avisos import enlazar as enlazar_aviso
    app.add_template_filter(enlazar_aviso, 'enlazar_aviso')
    from services.alcance_proyectos import instalar as instalar_alcance_proyectos
    instalar_alcance_proyectos()
    _register_opciones_cache_invalidation()
    _register_blueprints(app)
    from services.legacy_columns import install, clean_existing_config

    startup_stage('Configurando columnas históricas')
    install()
    from services.rendicion_presupuesto import instalar as instalar_presupuesto
    startup_stage('Configurando presupuesto de rendición')
    instalar_presupuesto()

    # Migraciones de base de datos (idempotentes)
    from migrations import run_migrations

    database_url = os.environ.get("DATABASE_URL", "")
    startup_stage('Ejecutando migraciones de base de datos')
    run_migrations(app, database_url)
    with app.app_context():
        from migrations.material_catalogo import instalar as instalar_material_catalogo

        try:
            agregados = instalar_material_catalogo()
            if agregados:
                app.logger.warning('[startup] Catálogo Material: %s materiales agregados', agregados)
        except Exception:
            app.logger.exception('[startup] No se pudo preparar el catálogo de Material')
        from services.columnas_fuente import instalar as instalar_columnas_fuente

        startup_stage('Configurando columnas de proyectos')
        instalar_columnas_fuente()
        from services.form_options import instalar_pext

        instalar_pext()
        startup_stage('Normalizando configuración')
        clean_existing_config()
        from migrations.entel_columnas import instalar as restaurar_columnas_entel
        startup_stage('Comprobando columnas de Entel')
        restaurar_columnas_entel()
        from migrations.claro_identificador import instalar as corregir_clave_claro
        corregir_clave_claro()
        from services.liquidacion_numero import numerar_historicos

        startup_stage('Comprobando numeración histórica')
        numerar_historicos()
        from migrations.cotizacion_correlativos import instalar as instalar_correlativos

        startup_stage('Comprobando correlativos de cotizaciones')
        instalar_correlativos()
        from services.caja_chica import instalar as instalar_caja_chica

        startup_stage('Configurando Caja Chica')
        instalar_caja_chica()
        from migrations.refacturables_rendir import instalar as instalar_refacturables

        try:
            movidos = instalar_refacturables()
            if movidos:
                app.logger.warning('[startup] Refacturables vacíos que vuelven a por rendir: %s', len(movidos))
        except Exception:
            app.logger.exception('[startup] No se pudieron revisar los refacturables vacíos')
        from migrations.aviso_seguridad_9112 import instalar as instalar_aviso_seguridad

        try:
            if instalar_aviso_seguridad():
                app.logger.warning('[startup] Aviso «Cultura de seguridad 9112» publicado')
        except Exception:
            app.logger.exception('[startup] No se pudo publicar el aviso de seguridad 9112')
        from services.asistencia_movil import instalar as instalar_asistencia_movil

        instalar_asistencia_movil()
        from services.operaciones_modulo import instalar as instalar_operaciones_modulo

        startup_stage('Configurando Operaciones')
        instalar_operaciones_modulo()
        from migrations.regularizacion_extra import instalar as instalar_regularizacion_extra

        try:
            liberados = instalar_regularizacion_extra()
            if liberados:
                app.logger.warning('[startup] Casos HW de regularización liberados a Pdt. Programar: %s', liberados)
        except Exception:
            app.logger.exception('[startup] No se pudieron liberar los casos HW de regularización')
        from migrations.regresar_cotizacion_cl_001353 import instalar as regresar_cotizacion_cl_001353

        try:
            if regresar_cotizacion_cl_001353():
                app.logger.warning('[startup] CL-2026-12-001353 regresó a Cotizaciones')
        except Exception:
            app.logger.exception('[startup] No se pudo regresar CL-2026-12-001353 a Cotizaciones')

    startup_stage('Aplicación lista')
    return app


# ─────────────────────────────────────────────────────────────────────────────
# Instancia a nivel de módulo (compatible con `gunicorn app:app`)
# ─────────────────────────────────────────────────────────────────────────────
app = create_app()

if __name__ == "__main__":
    app.run(debug=True, port=int(os.environ.get("PORT", 5001)))
