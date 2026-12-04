"""Registra el lote histórico de viáticos Entel sin crear depósitos."""
import argparse
import json
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path

from openpyxl import load_workbook
from sqlalchemy import MetaData, Table, create_engine, select, update


def registrar(conexion, historicos, cuadre):
    meta = MetaData()
    solicitudes = Table('caja_chica_solicitudes', meta, autoload_with=conexion)
    items = Table('caja_chica_items', meta, autoload_with=conexion)
    libro = load_workbook(historicos, read_only=True, data_only=True)
    resumen = load_workbook(cuadre, read_only=True, data_only=True)
    try:
        filas = list(libro['Históricos COB-H'].iter_rows(min_row=5, values_only=True))
        originales = {fila[0] for fila in resumen['Detalle por COB'].iter_rows(min_row=5, values_only=True)}
    finally:
        libro.close()
        resumen.close()
    if len(filas) != 547 or len(originales) != 628:
        raise ValueError('Los archivos no corresponden al lote revisado de Entel.')
    if {fila[0] for fila in filas} != {f'COB-H-{i:05d}' for i in range(1, 548)}:
        raise ValueError('El correlativo histórico debe contener 547 códigos únicos.')
    if sum(Decimal(str(fila[9])) for fila in filas) != Decimal('18736.17'):
        raise ValueError('El importe histórico debe sumar S/ 18,736.17.')
    codigo = solicitudes.c.codigo
    existentes = {f.codigo: f for f in conexion.execute(
        select(solicitudes.c.id, codigo, solicitudes.c.historial, solicitudes.c.estado)
        .where(codigo.in_(originales | {fila[0] for fila in filas})).with_for_update()
    )}
    ahora = datetime.now(timezone.utc).replace(tzinfo=None).isoformat(timespec='seconds')
    evento = {'accion': 'lote_entel_2026', 'usuario': 'importacion_historica', 'fecha': ahora}
    etiquetas = 0
    for cod in sorted(originales & existentes.keys()):
        actual = existentes[cod]
        historial = json.loads(actual.historial or '[]')
        if not any(e.get('accion') == evento['accion'] for e in historial):
            historial.append({**evento, 'estado': actual.estado})
            conexion.execute(update(solicitudes).where(codigo == cod).values(historial=json.dumps(historial, ensure_ascii=False)))
            etiquetas += 1
    altas = 0
    for f in filas:
        cod, mes, fecha, deposito, ticket, tecnico, site, concepto, asunto, monto = f[:10]
        if deposito or mes != fecha[:7] or mes not in {'2026-07', '2026-08', '2026-09'}:
            raise ValueError(f'La fila histórica {cod} tiene un mes o un depósito inesperado.')
        origen = {'hoja': f[10], 'fila': f[11], 'fila_original': f[12], 'candidato_cob': f[13], 'observacion': f[15]}
        if cod in existentes:
            historial = json.loads(existentes[cod].historial or '[]')
            if not any(e.get('accion') == evento['accion'] and e.get('origen') == origen for e in historial):
                raise ValueError(f'{cod} ya pertenece a otro registro.')
            if existentes[cod].estado == 'HISTORICO':
                historial.append({**evento, 'accion': 'archivar_historico_entel', 'estado': 'ARCHIVADO'})
                conexion.execute(update(solicitudes).where(codigo == cod).values(
                    estado='ARCHIVADO', archivado_en=datetime.fromisoformat(ahora),
                    historial=json.dumps(historial, ensure_ascii=False)))
            continue
        fecha_utc = datetime.fromisoformat(fecha) + timedelta(hours=5)
        importe = Decimal(str(monto)).quantize(Decimal('.01'))
        historial = [{**evento, 'estado': 'ARCHIVADO', 'origen': origen,
                      'formulario': {'site': site or '', 'wo': ticket or ''}}]
        alta = conexion.execute(solicitudes.insert().values(
            codigo=cod, documento='', tecnico=(tecnico or '')[:150], proyecto='ENTEL',
            motivo=asunto or '', banco='', cuenta='', estado='ARCHIVADO',
            total=importe, creado=fecha_utc, archivado_en=datetime.fromisoformat(ahora), historial=json.dumps(historial, ensure_ascii=False)))
        conexion.execute(items.insert().values(
            solicitud_id=alta.inserted_primary_key[0], numero=1, tipo_gasto=(concepto or '')[:80],
            descripcion=(asunto or '')[:300], monto=importe, estado='HISTORICO', fotos='[]'))
        altas += 1
    return altas, etiquetas, len(originales - existentes.keys())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('historicos', type=Path)
    parser.add_argument('cuadre', type=Path)
    destinos = parser.add_mutually_exclusive_group(required=True)
    destinos.add_argument('--sqlite', type=Path, help='Ruta a la base local existente.')
    destinos.add_argument('--usar-database-url', action='store_true')
    args = parser.parse_args()
    if args.sqlite:
        url = 'sqlite:///' + args.sqlite.resolve(strict=True).as_posix()
    else:
        import os
        from config import _normalizar_db_url
        url = _normalizar_db_url(os.environ['DATABASE_URL'])
    engine = create_engine(url)
    with engine.begin() as conexion:
        altas, etiquetas, faltantes = registrar(conexion, args.historicos, args.cuadre)
    print(f'Históricos registrados: {altas}. COB del cuadre etiquetados: {etiquetas}. COB del cuadre ausentes: {faltantes}.')


if __name__ == '__main__':
    main()
