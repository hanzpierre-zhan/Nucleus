"""Levanta Nucleus en local con datos de ejemplo de Asistencia (Personal / Vehículos).

Trabaja sobre una copia en backups/demo_asistencia/ (no modifica nucleus.db ni las
fotos reales). Uso:

    python scripts/demo_asistencia_local.py
    python scripts/demo_asistencia_local.py --reiniciar --port 5058
"""
import argparse
import json
import os
import secrets
import shutil
import sys
import uuid
from datetime import datetime, time, timedelta
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ))

DEMO_USER = "demo"
DEMO_PASS = "demo1234"
PLAN = {
    "FLM - CLARO": ["BXD-482", "C9V-721"],
    "FLM - ENTEL": ["V1K-903", "F4R-218"],
    "FLM - PEXT": ["D6T-105"],
    "FLM - INTEGRATEL": ["E7L-834"],
}
DIAS_POR_VEHICULO = 5


def _fuente(tam):
    from PIL import ImageFont
    for nombre in ("arialbd.ttf", "arial.ttf", "DejaVuSans-Bold.ttf"):
        try:
            return ImageFont.truetype(nombre, tam)
        except Exception:
            continue
    try:
        return ImageFont.load_default(size=tam)
    except TypeError:
        return ImageFont.load_default()


def _centrar(draw, y, texto, fuente, color, ancho):
    caja = draw.textbbox((0, 0), texto, font=fuente)
    draw.text(((ancho - (caja[2] - caja[0])) / 2, y), texto, font=fuente, fill=color)


def _foto_vehiculo(ruta, placa, vista, nombre, fecha_hora):
    from PIL import Image, ImageDraw
    ancho, alto = 960, 640
    imagen = Image.new("RGB", (ancho, alto), (214, 228, 240))
    d = ImageDraw.Draw(imagen)
    d.rectangle((0, 400, ancho, alto), fill=(118, 124, 132))
    d.rectangle((0, 0, ancho, 92), fill=(28, 41, 59))
    _centrar(d, 18, f"VISTA {vista.upper()} · PLACA {placa}", _fuente(44), (255, 255, 255), ancho)
    # Carrocería del vehículo
    color = (58, 110, 165) if vista == "frontal" else (142, 66, 66)
    d.rounded_rectangle((290, 104, 670, 242), 34, fill=color)
    d.rounded_rectangle((320, 122, 640, 226), 18, fill=(186, 214, 238))
    d.rounded_rectangle((150, 208, 810, 478), 42, fill=color)
    d.rounded_rectangle((175, 425, 785, 492), 20, fill=(52, 58, 66))
    d.rounded_rectangle((165, 440, 270, 520), 18, fill=(26, 28, 32))
    d.rounded_rectangle((690, 440, 795, 520), 18, fill=(26, 28, 32))
    if vista == "frontal":
        for x in (190, 650):
            d.rounded_rectangle((x, 292, x + 120, 356), 20, fill=(255, 244, 190), outline=(110, 110, 110), width=4)
        d.rounded_rectangle((430, 300, 530, 370), 10, fill=(30, 34, 40))
        d.rounded_rectangle((365, 392, 595, 458), 12, fill=(244, 244, 246), outline=(25, 25, 25), width=5)
    else:
        for x in (190, 650):
            d.rounded_rectangle((x, 292, x + 120, 356), 20, fill=(220, 45, 45), outline=(120, 20, 20), width=4)
        d.rounded_rectangle((390, 300, 570, 356), 8, fill=(230, 230, 230), outline=(90, 90, 90), width=3)
        d.rounded_rectangle((365, 392, 595, 458), 12, fill=(244, 246, 250), outline=(25, 25, 25), width=5)
    _centrar(d, 400, placa, _fuente(48), (18, 18, 20), ancho)
    d.rectangle((0, 548, ancho, alto), fill=(18, 24, 32))
    _centrar(d, 562, nombre, _fuente(27), (255, 255, 255), ancho)
    _centrar(d, 598, f"{fecha_hora} · Foto de ejemplo (demo local)", _fuente(21), (190, 202, 216), ancho)
    ruta.parent.mkdir(parents=True, exist_ok=True)
    imagen.save(ruta, "JPEG", quality=88)


def _foto_tecnico(ruta, nombre, proyecto, fecha_hora):
    from PIL import Image, ImageDraw
    ancho, alto = 720, 720
    imagen = Image.new("RGB", (ancho, alto), (196, 216, 232))
    d = ImageDraw.Draw(imagen)
    d.rectangle((0, 520, ancho, alto), fill=(92, 104, 118))
    d.rectangle((0, 0, ancho, 92), fill=(28, 41, 59))
    _centrar(d, 22, "FOTO DE ASISTENCIA", _fuente(38), (255, 255, 255), ancho)
    d.rounded_rectangle((150, 480, 570, 720), 120, fill=(240, 132, 44))
    d.ellipse((240, 230, 480, 490), fill=(226, 180, 148))
    d.pieslice((205, 190, 515, 420), 180, 360, fill=(245, 202, 62))
    d.rectangle((195, 300, 525, 320), fill=(245, 202, 62))
    d.rectangle((0, 560, ancho, alto), fill=(18, 24, 32))
    _centrar(d, 574, nombre, _fuente(28), (255, 255, 255), ancho)
    _centrar(d, 612, proyecto, _fuente(22), (190, 202, 216), ancho)
    _centrar(d, 646, f"{fecha_hora} · Foto de ejemplo (demo local)", _fuente(19), (170, 184, 200), ancho)
    ruta.parent.mkdir(parents=True, exist_ok=True)
    imagen.save(ruta, "JPEG", quality=88)


def _personal_por_proyecto():
    """Personal activo de Dataper agrupado por nombre de proyecto (lo mismo que arma la planilla)."""
    from models import NucleusData, Proyecto

    dataper = Proyecto.query.filter_by(nombre="Dataper").first()
    salida = {}
    if not dataper:
        return salida
    for fila in NucleusData.query.filter_by(proyecto_id=dataper.id).order_by(NucleusData.id):
        try:
            datos = json.loads(fila.data_json)
        except (TypeError, ValueError):
            continue
        if not isinstance(datos, dict):
            continue
        if str(datos.get("ESTADO") or "").strip().upper() not in ("", "ACTIVO"):
            continue
        proyecto = str(datos.get("PROYECTO") or "").strip().upper()
        nombre = str(datos.get("TECNICO") or datos.get("NOMBRE COMPLETO") or "").strip()
        documento = str(datos.get("DOCUMENTO") or fila.key_value).strip()
        if proyecto and nombre and documento:
            salida.setdefault(proyecto, []).append(
                {"personal_id": fila.id, "documento": documento, "nombre": nombre}
            )
    return salida


def _sembrar(app, evidencia):
    from sqlalchemy import inspect as sa_inspect

    from blueprints.auth import LEGAL_VERSION
    from db import db
    from models import (
        AsistenciaCuadrilla,
        AsistenciaDiaria,
        ConformidadUsuario,
        Proyecto,
        UbicacionMovil,
        Usuario,
    )
    from services.asistencia_movil import instalar
    from services.utilidades import ahora_peru
    from werkzeug.security import generate_password_hash

    if "foto_frontal" not in {c["name"] for c in sa_inspect(db.engine).get_columns("asistencia_cuadrilla")}:
        instalar()

    if (
        Usuario.query.filter_by(username=DEMO_USER).first()
        and AsistenciaCuadrilla.query.filter_by(dispositivo="demo-local").first()
    ):
        return False

    demo = Usuario.query.filter_by(username=DEMO_USER).first()
    if demo is None:
        demo = Usuario(
            username=DEMO_USER,
            nombre="Demo Local",
            password_hash=generate_password_hash(DEMO_PASS),
            rol="zeno",
        )
        db.session.add(demo)
        db.session.flush()
    if db.session.get(ConformidadUsuario, demo.id) is None:
        db.session.add(
            ConformidadUsuario(
                usuario_id=demo.id,
                version=LEGAL_VERSION,
                aceptado_en=datetime.utcnow(),
            )
        )

    hoy = ahora_peru().date()
    inicio = hoy.replace(day=1)
    dias = []
    cursor = inicio
    while cursor <= hoy:
        if cursor.weekday() != 6:  # sin domingos
            dias.append(cursor)
        cursor += timedelta(days=1)
    dias = dias[-DIAS_POR_VEHICULO:] or [hoy]
    proyectos = {p.nombre.upper(): p for p in Proyecto.query.all()}
    personal = _personal_por_proyecto()
    prefijo = evidencia / "asistencia"

    def guardar_foto(fecha, placa, vista, nombre, registro_en):
        nombre_rel = f"{fecha.strftime('%Y-%m')}/{uuid.uuid4().hex}.jpg"
        ruta = prefijo / nombre_rel
        if vista == "principal":
            _foto_tecnico(ruta, nombre, placa, registro_en.strftime("%d/%m/%Y %H:%M"))
        else:
            _foto_vehiculo(ruta, placa, vista, nombre, registro_en.strftime("%d/%m/%Y %H:%M"))
        return nombre_rel

    total = 0
    for giro, (proy_nombre, placas) in enumerate(PLAN.items()):
        proyecto = proyectos.get(proy_nombre)
        tecnicos = personal.get(proy_nombre, [])
        if not proyecto or not tecnicos:
            continue
        for j, placa in enumerate(placas):
            tecnico = tecnicos[j % len(tecnicos)]
            lat_base = -12.0464 - (giro * 0.013) - (j * 0.006)
            lng_base = -77.0428 + (giro * 0.011) + (j * 0.007)
            for k, fecha in enumerate(dias):
                if k == 0:
                    validacion, motivo = "VALIDADA", ""
                elif k == 1:
                    validacion, motivo = "RECHAZADA", "La placa no se ve bien en la foto trasera."
                else:
                    validacion, motivo = "PENDIENTE", ""
                hora = datetime.combine(fecha, time(7, 18 + j * 3 + k))
                lat = round(lat_base + ((k % 3) - 1) * 0.0004, 6)
                lng = round(lng_base + ((k % 2) - 1) * 0.0005, 6)
                registro = AsistenciaCuadrilla(
                    fecha=fecha,
                    personal_id=tecnico["personal_id"],
                    documento=tecnico["documento"],
                    nombre=tecnico["nombre"],
                    proyecto=proy_nombre,
                    placa=placa,
                    movilidad="VEHICULO",
                    foto=guardar_foto(fecha, placa, "principal", tecnico["nombre"], hora),
                    foto_frontal=guardar_foto(fecha, placa, "frontal", tecnico["nombre"], hora),
                    foto_trasera=guardar_foto(fecha, placa, "trasera", tecnico["nombre"], hora),
                    latitud=lat,
                    longitud=lng,
                    precision_m=8 + (j + k) % 14,
                    registrado_en=hora,
                    dispositivo="demo-local",
                    validacion=validacion,
                    validado_por=DEMO_USER if validacion != "PENDIENTE" else "",
                    validado_en=(hora + timedelta(hours=2)) if validacion != "PENDIENTE" else None,
                    motivo=motivo,
                )
                db.session.add(registro)
                total += 1
                if validacion != "PENDIENTE":
                    db.session.add(
                        AsistenciaDiaria(
                            personal_id=tecnico["personal_id"],
                            proyecto_id=proyecto.id,
                            fecha=fecha,
                            estado="PRESENTE" if validacion == "VALIDADA" else "FALTA",
                            observacion="Validada desde Nucleus Mobile" if validacion == "VALIDADA" else motivo,
                            nombre=tecnico["nombre"],
                            documento=tecnico["documento"],
                            actualizado_por=demo.id,
                            actualizado_en=hora + timedelta(hours=2),
                        )
                    )
                # Recorrido del día: inicio, marcación y un movimiento posterior.
                puntos = [
                    (hora - timedelta(minutes=25 + k), "Inicio del día", lat - 0.002, lng + 0.001),
                    (hora, "Asistencia", lat, lng),
                    (hora + timedelta(hours=2, minutes=10 + k), "Consulta en Mobile", lat + 0.001, lng + 0.002),
                ]
                for momento, evento, la, lo in puntos:
                    db.session.add(
                        UbicacionMovil(
                            documento=tecnico["documento"],
                            fecha=fecha,
                            hora=momento,
                            latitud=round(la, 6),
                            longitud=round(lo, 6),
                            precision_m=10,
                            evento=evento,
                            dispositivo="demo-local",
                        )
                    )

        # Un caminante (A_PIE) para comprobar que no aparece en la vista de vehículos.
        if len(tecnicos) > len(placas):
            caminante = tecnicos[len(placas)]
            for k, fecha in enumerate(dias[:2]):
                hora = datetime.combine(fecha, time(7, 35 + k))
                lat = round(-12.07 + k * 0.002, 6)
                lng = round(-77.06 - k * 0.001, 6)
                db.session.add(
                    AsistenciaCuadrilla(
                        fecha=fecha,
                        personal_id=caminante["personal_id"],
                        documento=caminante["documento"],
                        nombre=caminante["nombre"],
                        proyecto=proy_nombre,
                        placa="",
                        movilidad="A_PIE",
                        foto=guardar_foto(fecha, "A pie", "principal", caminante["nombre"], hora),
                        foto_frontal="",
                        foto_trasera="",
                        latitud=lat,
                        longitud=lng,
                        precision_m=12,
                        registrado_en=hora,
                        dispositivo="demo-local",
                        validacion="PENDIENTE",
                    )
                )
                total += 1

    db.session.commit()
    return total


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=5058, help="Puerto local (por defecto 5058)")
    parser.add_argument("--reiniciar", action="store_true", help="Volver a copiar la base y regenerar los ejemplos")
    args = parser.parse_args()

    carpeta = RAIZ / "backups" / "demo_asistencia"
    carpeta.mkdir(parents=True, exist_ok=True)
    db_path = carpeta / "demo.db"
    evidencia = carpeta / "evidencia"
    if args.reiniciar or not db_path.exists():
        shutil.copy2(RAIZ / "nucleus.db", db_path)
        if evidencia.exists():
            shutil.rmtree(evidencia)
    evidencia.mkdir(parents=True, exist_ok=True)

    # Aislado: nunca usa credenciales externas aunque existan en el entorno.
    os.environ["DATABASE_URL"] = "sqlite:///" + db_path.as_posix()
    os.environ.setdefault("SECRET_KEY", secrets.token_urlsafe(48))
    for clave in list(os.environ):
        if clave.startswith(("B2_", "OD_", "NEON_", "RENDER_API_")):
            os.environ.pop(clave)
    os.environ.pop("SESSION_COOKIE_SECURE", None)

    from app import app

    app.config["EVIDENCIA_DIR"] = str(evidencia)

    from db import db

    with app.app_context():
        nuevos = _sembrar(app, evidencia)

    print("")
    print("Nucleus local (datos de ejemplo) listo:")
    print(f"  URL:     http://127.0.0.1:{args.port}/personal/asistencia")
    print(f"  Usuario: {DEMO_USER}")
    print(f"  Clave:   {DEMO_PASS}")
    print(f"  Base:    {db_path}  (no toca nucleus.db)")
    if nuevos:
        print(f"  Se crearon {nuevos} marcaciones de ejemplo del mes en curso.")
    print("")

    app.run(host="127.0.0.1", port=args.port, debug=False, use_reloader=False)


if __name__ == "__main__":
    main()
