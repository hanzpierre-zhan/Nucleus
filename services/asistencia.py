"""Consultas de asistencia y catálogo; sin respuestas HTTP ni controladores."""

import calendar
import json
from datetime import datetime, date
from db import db
from flask import abort
from models import Proyecto, NucleusData, AsistenciaDiaria, AsistenciaCambio
from services import espacios

ESTADOS = {
    "PRESENTE": "Presente",
    "FALTA": "Falta",
    "PERMISO": "Permiso",
    "DESCANSO": "Descanso",
    "VACACIONES": "Vacaciones",
    "LICENCIA": "Licencia",
    "PENDIENTE": "Sin marcar",
}


def roster(permitidos):
    dataper = Proyecto.query.filter_by(nombre="Dataper").first()
    if not dataper:
        return {}
    nombres = {p.nombre: pid for pid, p in permitidos.items()}
    salida = {}
    for fila in NucleusData.query.filter_by(proyecto_id=dataper.id):
        try:
            d = json.loads(fila.data_json)
        except (ValueError, TypeError):
            continue
        if not isinstance(d, dict):
            continue
        pid = nombres.get(espacios.nombre_negocio(d.get("PROYECTO")))
        if pid is None:
            continue
        nombre = str(d.get("TECNICO") or d.get("NOMBRE COMPLETO") or "").strip()
        salida[fila.id, pid] = {
            "personal_id": fila.id,
            "proyecto_id": pid,
            "proyecto": permitidos[pid].nombre,
            "nombre": nombre or "Sin nombre en Personal",
            "documento": str(d.get("DOCUMENTO") or fila.key_value),
            "activo": str(d.get("ESTADO") or "").strip().upper() in ("", "ACTIVO"),
            "departamento": str(d.get("DEPARTAMENTO") or "").strip(),
            "provincia": str(d.get("PROVINCIA") or "").strip(),
        }
    return salida


def datos_registro(r):
    return {
        "estado": r.estado,
        "observacion": r.observacion,
        "version": r.version,
        "actualizado_en": r.actualizado_en.isoformat() if r.actualizado_en else None,
    }


def periodo_mensual(valor):
    try:
        inicio = datetime.strptime(valor, "%Y-%m").date()
        dias = calendar.monthrange(inicio.year, inicio.month)[1]
        return (inicio, date(inicio.year, inicio.month, dias), dias)
    except (ValueError, TypeError):
        abort(400, "Mes inválido.")


def filtro_personal(valor):
    if valor not in ("activos", "cesados", "ambos"):
        abort(400, "Filtro de personal inválido.")
    return valor


def registros_periodo(proyectos, inicio, fin):
    return AsistenciaDiaria.query.filter(
        AsistenciaDiaria.proyecto_id.in_(proyectos),
        AsistenciaDiaria.fecha >= inicio,
        AsistenciaDiaria.fecha <= fin,
    )


def consultar_dia(ps, escritura, fecha):
    base = roster(ps)
    registros = AsistenciaDiaria.query.filter(
        AsistenciaDiaria.proyecto_id.in_(ps), AsistenciaDiaria.fecha == fecha
    ).all()
    guardados = {(r.personal_id, r.proyecto_id): r for r in registros}
    salida = []
    for clave, p in base.items():
        if not p["activo"] and clave not in guardados:
            continue
        r = guardados.get(clave)
        salida.append(
            {
                **p,
                **(
                    datos_registro(r)
                    if r
                    else {"estado": "PENDIENTE", "observacion": "", "version": 0}
                ),
                "editar": p["proyecto_id"] in escritura
                and (p["activo"] or r is not None),
            }
        )
    for clave, r in guardados.items():
        if clave in base:
            continue
        salida.append(
            {
                "personal_id": r.personal_id,
                "proyecto_id": r.proyecto_id,
                "proyecto": ps[r.proyecto_id].nombre,
                "nombre": r.nombre,
                "documento": r.documento,
                "activo": False,
                "editar": r.proyecto_id in escritura,
                **datos_registro(r),
            }
        )
    salida.sort(key=lambda f: (f["proyecto"], f["nombre"].casefold(), f["documento"]))
    return salida


def consultar_planilla(ps, escritura, inicio, fin, filtro):
    from services.asistencia_movil import aplicar_corte, completar_planilla

    aplicar_corte()
    base = roster(ps)
    filtro = filtro_personal(filtro)
    salida = {
        k: {**p, "editar": p["proyecto_id"] in escritura, "marcas": {}}
        for k, p in base.items()
    }
    registros = registros_periodo(ps, inicio, fin).all()
    for r in registros:
        clave = (r.personal_id, r.proyecto_id)
        p = salida.setdefault(
            clave,
            {
                "personal_id": r.personal_id,
                "proyecto_id": r.proyecto_id,
                "proyecto": ps[r.proyecto_id].nombre,
                "nombre": r.nombre,
                "documento": r.documento,
                "activo": False,
                "editar": r.proyecto_id in escritura,
                "marcas": {},
            },
        )
        p["marcas"][str(r.fecha.day)] = datos_registro(r)
    personas = [
        p
        for p in salida.values()
        if filtro == "ambos" or p["activo"] == (filtro == "activos")
    ]
    completar_planilla(personas, inicio, fin)
    return sorted(personas, key=lambda p: (p["proyecto"], p["nombre"].casefold()))


def consultar_vehiculos(ps, inicio, fin):
    """Planilla de vehiculos del mes: una fila por placa/proyecto/persona que marco en Mobile."""
    from models import AsistenciaCuadrilla
    from services.asistencia_movil import aplicar_corte

    aplicar_corte()
    permitidos = roster(ps)
    por_personal = {}
    for (personal_id, proyecto_id) in permitidos:
        por_personal.setdefault(personal_id, proyecto_id)
    nombres = {espacios.nombre_negocio(p.nombre): pid for pid, p in ps.items()}
    por_nombre = {p.nombre: pid for pid, p in ps.items()}
    diarias = {
        (a.personal_id, a.proyecto_id, a.fecha): a
        for a in AsistenciaDiaria.query.filter(
            AsistenciaDiaria.proyecto_id.in_(ps),
            AsistenciaDiaria.fecha >= inicio,
            AsistenciaDiaria.fecha <= fin,
        ).all()
    }
    filas = AsistenciaCuadrilla.query.filter(
        AsistenciaCuadrilla.fecha >= inicio,
        AsistenciaCuadrilla.fecha <= fin,
    ).order_by(AsistenciaCuadrilla.fecha, AsistenciaCuadrilla.registrado_en).all()
    salida = {}
    for r in filas:
        placa = str(r.placa or '').strip().upper()
        if not placa or str(r.movilidad or '').upper() == 'A_PIE':
            continue
        proyecto_id = (
            nombres.get(espacios.nombre_negocio(r.proyecto))
            or por_nombre.get((r.proyecto or '').strip())
            or por_personal.get(r.personal_id)
        )
        if proyecto_id not in ps:
            continue
        clave = (placa, proyecto_id, r.personal_id)
        persona = salida.setdefault(
            clave,
            {
                "placa": placa,
                "proyecto_id": proyecto_id,
                "proyecto": ps[proyecto_id].nombre,
                "personal_id": r.personal_id,
                "documento": r.documento,
                "nombre": r.nombre,
                "editar": False,
                "activo": True,
                "departamento": (permitidos.get((r.personal_id, proyecto_id)) or {}).get("departamento", ""),
                "provincia": (permitidos.get((r.personal_id, proyecto_id)) or {}).get("provincia", ""),
                "marcas": {},
            },
        )
        diaria = diarias.get((r.personal_id, proyecto_id, r.fecha))
        vencida = r.validacion == "VENCIDA"
        persona["marcas"][str(r.fecha.day)] = {
            "estado": diaria.estado if diaria else ("FALTA" if vencida else "PRESENTE"),
            "observacion": diaria.observacion if diaria else (
                "No validada antes de las 12:00 p. m." if vencida
                else "Marcó en Mobile a las %s" % r.registrado_en.strftime('%H:%M')
            ),
            "version": diaria.version if diaria else 0,
            "movil": {
                "id": r.id,
                "validacion": r.validacion,
                "hora": r.registrado_en.strftime("%H:%M"),
                "placa": placa,
                "a_pie": False,
                "companero": r.junior_nombre or "",
                "vehiculo": True,
            },
        }
    return sorted(
        salida.values(),
        key=lambda p: (p["proyecto"].casefold(), p["placa"].casefold(), p["nombre"].casefold()),
    )


def resumir(filas, ps):
    resumen = {}
    for r in filas:
        clave = (r.personal_id, r.proyecto_id)
        item = resumen.setdefault(
            clave,
            {
                "personal_id": r.personal_id,
                "proyecto": ps[r.proyecto_id].nombre,
                "nombre": r.nombre,
                "documento": r.documento,
                "estados": {e: 0 for e in ESTADOS},
            },
        )
        item["estados"][r.estado] += 1
    return list(resumen.values())


def filtrar_registros(filas, ps, filtro):
    if filtro is not None:
        filtro_personal(filtro)
        base = roster(ps)
        if filtro != "ambos":
            filas = [
                r
                for r in filas
                if bool(
                    base.get((r.personal_id, r.proyecto_id), {}).get("activo", False)
                )
                == (filtro == "activos")
            ]
    return filas


class ConflictoVersion(Exception):
    """El cliente intenta guardar sobre una versión que ya cambió."""


def guardar_marcas(ps, escritura, fecha, cambios, usuario_id):
    base = roster(ps)
    pendientes = []
    vistos = set()
    for marca in cambios:
        if not isinstance(marca, dict):
            raise ValueError("Formato inválido.")
        clave = (int(marca["personal_id"]), int(marca["proyecto_id"]))
        if clave in vistos:
            raise ValueError("Una persona aparece dos veces en el envío.")
        vistos.add(clave)
        if clave[1] not in escritura:
            abort(403)
        estado = marca.get("estado")
        nota = marca.get("observacion", "")
        if estado not in ESTADOS or not isinstance(nota, str) or len(nota) > 500:
            raise ValueError("Revisa estado y observación (máximo 500 caracteres).")
        r = AsistenciaDiaria.query.filter_by(
            personal_id=clave[0], proyecto_id=clave[1], fecha=fecha
        ).first()
        if r is None and (clave not in base or not base[clave]["activo"]):
            abort(403)
        if int(marca.get("version", -1)) != (r.version if r else 0):
            raise ConflictoVersion(
                "Otro usuario cambió la asistencia. Actualiza antes de guardar."
            )
        pendientes.append((clave, estado, nota.strip(), r))
    for clave, estado, nota, r in pendientes:
        anterior = datos_registro(r) if r else {}
        if r and r.estado == estado and (r.observacion == nota):
            continue
        if r is None:
            p = base[clave]
            r = AsistenciaDiaria(
                personal_id=clave[0],
                proyecto_id=clave[1],
                fecha=fecha,
                nombre=p["nombre"],
                documento=p["documento"],
            )
            db.session.add(r)
        r.estado = estado
        r.observacion = nota
        r.actualizado_por = usuario_id
        r.actualizado_en = datetime.utcnow()
        db.session.flush()
        db.session.add(
            AsistenciaCambio(
                asistencia_id=r.id,
                usuario_id=usuario_id,
                anterior_json=json.dumps(anterior),
                nuevo_json=json.dumps(datos_registro(r)),
            )
        )
    db.session.commit()
    return len(pendientes)
