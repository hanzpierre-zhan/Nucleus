"""Catálogo inicial de materiales MP (lista entregada por FLM / ENTEL).

Se carga una sola vez en el módulo Material; después se edita o amplía
desde la opción «Declarar material» de la tuerca.
"""
import json

from db import db
from models import NucleusData, Proyecto

CATALOGO = (
    ('MAT001', 'Trapo industrial', 'Consumible', 'kg'),
    ('MAT002', 'Cinta aislante negra', 'Consumible', 'UND'),
    ('MAT003', 'Pintura spray blanco', 'Consumible', 'PZA'),
    ('MAT004', 'Limpiacontactos electrónico', 'Consumible', 'UND'),
    ('MAT005', 'Detergente industrial', 'Consumible', 'kg'),
    ('MAT006', 'Pintura spray amarillo', 'Consumible', 'UND'),
    ('MAT007', 'Cintillo negro 30 cm × 4.8 mm, paquete de 100', 'Consumible', 'paquete de 100'),
    ('MAT008', 'Alcohol isopropílico', 'Consumible', '900 ml'),
    ('MAT009', 'Espuma expansiva Sika Boom 500 ml', 'Consumible', 'UND'),
    ('MAT010', 'Aceite 3 en 1, frasco pequeño', 'Consumible', 'frasco'),
    ('MAT011', 'Pintura spray gris anticorrosivo 400 ml', 'Consumible', 'UND'),
    ('MAT012', 'Brocha 2 pulgadas', 'Consumible', 'UND'),
    ('MAT013', 'Limpiacarburador en spray', 'Consumible', 'UND'),
    ('MAT014', 'Pintura spray negro', 'Consumible', 'UND'),
    ('MAT015', 'Grasa dieléctrica blanca x 5kg', 'Consumible', 'UND'),
    ('MAT016', 'Cintillo blanco 100 × 2.5 mm, paquete de 100', 'Consumible', 'paquete de 100'),
    ('MAT017', 'Gas refrigerante R410A', 'Consumible', 'UND'),
    ('MAT018', 'Gas refrigerante R134A', 'Consumible', 'UND'),
    ('MAT019', 'Interruptor termomagnético Schneider 3 × 63 A', 'Repuesto', 'UND'),
    ('MAT020', 'Patch cord F.O. LC-SC, 3 m, dúplex', 'Repuesto', 'UND'),
    ('MAT021', 'Patch cord F.O. LC-LC, 3 m, dúplex', 'Repuesto', 'UND'),
    ('MAT022', 'Filtro de aceite Perkins 140517050', 'Repuesto', 'PZA'),
    ('MAT023', 'Filtro de aceite Perkins 2654407', 'Repuesto', 'PZA'),
    ('MAT024', 'Filtro de aire Perkins 5543095', 'Repuesto', 'PZA'),
    ('MAT025', 'Filtro de combustible Perkins 26561117 / 4326658', 'Repuesto', 'PZA'),
    ('MAT026', 'Filtro de combustible Perkins 4816636 / 26560201', 'Repuesto', 'PZA'),
    ('MAT027', 'Cintillo blanco 20 cm × 4.8 mm, paquete de 100', 'Consumible', 'paquete de 100'),
    ('MAT028', 'Cintillo tipo bandera, paquete de 100', 'Consumible', 'paquete de 100'),
    ('MAT029', 'Cinta vulcanizante 3M negra', 'Consumible', 'UND'),
    ('MAT030', 'Spray galvanizado en frío', 'Consumible', 'UND'),
    ('MAT031', 'Solvente dieléctrico', 'Consumible', 'UND'),
    ('MAT032', 'Aflojatodo penetrante', 'Consumible', 'UND'),
    ('MAT033', 'Aceite 20W50 para GE portátil', 'Consumible', 'galón'),
    ('MAT034', 'Spray plateado Ultracraft 400 ml', 'Consumible', 'UND'),
    ('MAT035', 'Bolsa negra Orange 50 L x 10 unidades', 'Consumible', 'paquete de 10'),
    ('MAT036', 'Silicona en barra transparente x 5', 'Consumible', 'paquete de 5'),
    ('MAT037', 'Recogedor', 'Consumible', 'UND'),
    ('MAT038', 'Pintura gris', 'Consumible', 'UND'),
    ('MAT039', 'Silicona en barra blanca x 5', 'Consumible', 'paquete de 5'),
    ('MAT040', 'Zincromato gris', 'Consumible', 'galón'),
    ('MAT041', 'Escoba simple', 'Consumible', 'UND'),
    ('MAT042', 'Thinner estándar Blux', 'Consumible', 'galón'),
    ('MAT043', 'Grasa conductiva cobreada 500 g', 'Consumible', 'UND'),
    ('MAT044', 'CABLE UTP CAT 6 x mt', 'Repuesto', 'Mt'),
    ('MAT045', 'CONECTORES RJ45 CAT 6', 'Repuesto', 'UND'),
    ('MAT046', 'CAPUCHOS PARA CONECTOR RJ45 CAT 6', 'Repuesto', 'UND'),
    ('MAT047', 'CINTILLOS X UNIDAD', 'Consumible', 'paquete de 100'),
    ('MAT048', 'BOLSA DE RESIDUOS NEGRO  75LT', 'Consumible', 'Paquete'),
    ('MAT049', 'FUSIBLE TIPO CHICOTE 5A', 'Repuesto', 'UND'),
    ('MAT050', 'SILICONA SPRAY PARA TABLERO x 450 ml', 'Consumible', 'UND'),
    ('MAT051', 'FUSIBLE TIPO CHICOTE 3A', 'Repuesto', 'UND'),
    ('MAT052', 'MR. MUSCULO x 500 ml', 'Consumible', 'UND'),
    ('MAT053', 'FUSIBLE TIPO CHICOTE 2A', 'Repuesto', 'UND'),
    ('MAT054', 'PINTURA SPRAY AMARILLO CATERPILLAR x 400 ml', 'Consumible', 'UND'),
    ('MAT055', 'SEÑALETICAS DE RIESGO ELECTRICO FOTOLUMINICENSES', 'Consumible', 'UND'),
    ('MAT056', 'PINTURA SPRAY ALUMINIO x 400 ml', 'Consumible', 'UND'),
    ('MAT057', 'ACEITE 15W40 RIMULA GE ESTACIONARIO  X GALON', 'Consumible', 'galón'),
    ('MAT058', 'FUSIBLE TIPO CHICOTE 1A', 'Repuesto', 'UND'),
    ('MAT059', 'BUJIA DUCATI: DGR12000ES/P1/4', 'Consumible', 'UND'),
    ('MAT060', 'FUSIBLE TIPO CHICOTE 8A', 'Repuesto', 'UND'),
    ('MAT061', 'CINTA VULCANIZANTE GRUESA', 'Consumible', 'UND'),
    ('MAT062', 'ITM 2X63A SHENEIDER IC60N TIPO RIEL', 'Repuesto', 'UND'),
    ('MAT063', 'THOR GEL', 'Consumible', 'UND'),
    ('MAT064', 'STICKER ATENCION RIESGO ELECTRICO', 'Consumible', 'UND'),
    ('MAT065', 'ITM SCHENEIDER 1X63A', 'Repuesto', 'UND'),
    ('MAT066', 'LIJA N°80', 'Consumible', 'UND'),
    ('MAT067', 'LIMPIA VIDRIO 500 ML', 'Consumible', 'UND'),
    ('MAT068', 'SILICONA MULTIUSOS x 225 ml', 'Consumible', 'UND'),
    ('MAT069', 'DRANO x 980 ml', 'Consumible', 'UND'),
    ('MAT070', 'Alcohol Isopropílico 99% 1L', 'Consumible', 'UND'),
    ('MAT071', 'TUBO DE COBRE FLEXIBLE - 3/8"', 'Repuesto', 'Mt'),
    ('MAT072', 'Pintura anticorrosiva', 'Consumible', 'UND'),
    ('MAT073', 'BORNERAS ESTANDAR DE 35MM', 'Repuesto', 'UND'),
    ('MAT074', 'Grasa dielectrica', 'Consumible', 'UND'),
    ('MAT075', 'AYUDIN CON ESPONJA x 180 kg', 'Consumible', 'UND'),
    ('MAT076', 'ITM 2X40A SHENEIDER IC60N TIPO RIEL', 'Repuesto', 'UND'),
    ('MAT077', 'Limpia contacto dielectrico', 'Consumible', 'UND'),
    ('MAT078', 'CINTA ALUMINIO 2"', 'Consumible', 'UND'),
    ('MAT079', 'cinta metalica extra fuerte', 'Consumible', 'UND'),
    ('MAT080', 'ITM 2X32A SHENEIDER IC60N TIPO RIEL', 'Repuesto', 'UND'),
    ('MAT081', 'PINTURA SPRAY COLOR PLOMO', 'Consumible', 'UND'),
    ('MAT082', 'PINTURA SPRAY AMARILLO ANTICORROSIVO X 400 ml', 'Consumible', 'UND'),
    ('MAT083', 'Cable Patch Core FO - LC/SC UPC 3M', 'Repuesto', 'UND'),
    ('MAT084', 'Cable Patch Core FO - LC/LC UPC 3M', 'Repuesto', 'UND'),
    ('MAT085', 'REFRIGERANTE AZUL FLEETGUARD', 'Consumible', 'galón'),
    ('MAT086', 'Cintillos / Amarres Plásticos 30cm', 'Consumible', 'paquete de 100'),
    ('MAT087', 'Cable Patch Core FO - LC/FC UPC 3M', 'Repuesto', 'UND'),
    ('MAT088', 'PATCH CORD F.O LC-SC - 5MT DUPLEX', 'Repuesto', 'UND'),
    ('MAT089', 'PINTURA SPRAY NEGRO ANTICORROSIVO X 400 ml', 'Consumible', 'UND'),
    ('MAT090', 'CINTA TEFLON', 'Consumible', 'UND'),
    ('MAT091', 'ITM SCHENEIDER 2 X 50A', 'Repuesto', 'UND'),
    ('MAT092', 'ITM SCHENEIDER 2 X 63A', 'Repuesto', 'UND'),
    ('MAT093', 'BORNERAS ESTANDAR DE 16MM', 'Repuesto', 'UND'),
    ('MAT094', 'FILTRO DE AIRE P/ GEP AZUL', 'Repuesto', 'UND'),
    ('MAT095', 'CINTA VULCANIZANTE DELGADA', 'Consumible', 'UND'),
    ('MAT096', 'SPLIT BOLT 120 mm', 'Repuesto', 'UND'),
    ('MAT097', 'PATCH CORD F.O LC-LC - 5MT DUPLEX', 'Repuesto', 'UND'),
    ('MAT098', 'Interruptor termomagnetico 3x63A', 'Repuesto', 'UND'),
    ('MAT099', 'CAPACITOR 5 UF', 'Repuesto', 'UND'),
    ('MAT100', 'GRASA CONDUCTIVA GRIS x kg', 'Consumible', 'UND'),
    ('MAT101', 'ITM SCHENEIDER 1X32A', 'Repuesto', 'UND'),
    ('MAT102', 'REFRIGERANTE AZUL FLEETGUARD premezclado 50/50', 'Consumible', 'galón'),
    ('MAT103', 'GRASA AMARILLO MULTIPROPOSITO', 'Consumible', 'UND'),
    ('MAT104', 'Patch core RJ45 Cat6 Amphenol x5m', 'Repuesto', 'UND'),
    ('MAT105', 'CAPACITOR 10UF', 'Repuesto', 'UND'),
    ('MAT106', 'LIQUIDO / REFRIGERANTE ROJO', 'Consumible', 'galón'),
    ('MAT107', 'CAPACITOR 2UF', 'Repuesto', 'UND'),
    ('MAT108', 'PATCH CORD F.O LC-SC - 10MT DUPLEX', 'Repuesto', 'UND'),
    ('MAT109', 'PATCH CORD F.O LC-LC - 10MT DUPLEX', 'Repuesto', 'UND'),
    ('MAT110', 'ITM SCHENEIDER 1X100A', 'Repuesto', 'UND'),
    ('MAT111', 'FILTRO DE GASOLINA DUCATI: DGR12000ES/P2/22', 'Repuesto', 'UND'),
    ('MAT112', 'FILTRO DE ACEITE DUCATI:DGR12000ES/P7/1', 'Repuesto', 'UND'),
    ('MAT113', 'FILTRO DE AIRE DUCATI  DGR12000ES/P9/1', 'Repuesto', 'UND'),
    ('MAT114', 'FILTRO DE AIRE GE PORTATIL DUCATI', 'Repuesto', 'UND'),
    ('MAT115', 'FILTRO DE COMBUSTIBLE GE PORTATIL DUCATI', 'Repuesto', 'UND'),
    ('MAT116', 'BATERIA BOSCH 15 PLACAS - S4 90D-27', 'Repuesto', 'UND'),
    ('MAT117', 'FILTRO DE ACEITE GE PORTATIL DUCATI', 'Repuesto', 'UND'),
    ('MAT118', 'LIQUIDO PARA RADIADOR GEP', 'Consumible', 'galón'),
    ('MAT119', 'Interruptor termomagnetico 2x50A', 'Repuesto', 'UND'),
    ('MAT120', 'Pintura esmalte sintetico color gris', 'Consumible', 'UND'),
    ('MAT121', 'Pintura esmalte sintetico color negro', 'Consumible', 'UND'),
    ('MAT122', 'pintura esmalte sintetico color amarillo', 'Consumible', 'UND'),
    ('MAT123', 'FAJA PERKINS T801091107', 'Repuesto', 'UND'),
    ('MAT124', 'Interruptor termomagnetico 2x63A', 'Repuesto', 'UND'),
    ('MAT125', 'BORNES PARA BATERIA NEGATIVO', 'Repuesto', 'UND'),
    ('MAT126', 'BORNES PARA BATERIA POSITIVO', 'Repuesto', 'UND'),
    ('MAT127', 'ITM 2X50A SHENEIDER IC60N TIPO RIEL', 'Repuesto', 'UND'),
    ('MAT128', 'BROCHA 3"', 'Consumible', 'UND'),
    ('MAT129', 'LIJA DE FIERRO 120', 'Consumible', 'UND'),
    ('MAT130', 'Interruptor unipolar 1x32A', 'Repuesto', 'UND'),
    ('MAT131', 'FUSIBLE TIPO CHICOTE 10A', 'Repuesto', 'UND'),
    ('MAT132', 'Interruptor unipolar 1x63A', 'Repuesto', 'UND'),
    ('MAT133', 'FAJA PERKINS 2614B554- MOD. 2614B654', 'Repuesto', 'UND'),
    ('MAT134', 'FILTRO DE COMBUSTIBLE FLEETGUARD FF-246', 'Repuesto', 'UND'),
    ('MAT135', 'PAÑOS DE F.O. x 300 pcs', 'Consumible', 'UND'),
    ('MAT136', 'PILAS AAA X 2', 'Consumible', 'UND'),
    ('MAT137', 'CONTACTOR 3X40A - BOBINA 24VAC', 'Repuesto', 'PZA'),
    ('MAT138', 'Bolsas de basura industrial', 'Consumible', 'paquete de 100'),
    ('MAT139', 'Thinner industrial', 'Consumible', 'galón'),
    ('MAT140', 'GAS REFRIGERANTE R-22', 'Consumible', 'UND'),
    ('MAT141', 'BROCHA 4"', 'Consumible', 'UND'),
    ('MAT142', 'CONTACTOR 2X30 - BOBINA 24VAC', 'Repuesto', 'UND'),
    ('MAT143', 'Trapo industrial / Gaipe seco', 'Consumible', 'paquete de 100'),
    ('MAT144', 'Bolsa para residuos peligrosos color rojo', 'Consumible', 'paquete de 100'),
    ('MAT145', 'SILICONA SIKAFLEX', 'Consumible', 'UND'),
    ('MAT146', 'PATCH CORD F.O LC-SC - 5MT SIMPLEX', 'Repuesto', 'UND'),
    ('MAT147', 'VENENO PARA AVISPAS', 'Consumible', 'UND'),
    ('MAT148', 'FILTRO DE ACEITE PERKINS 2654403', 'Repuesto', 'UND'),
    ('MAT149', 'BATERIA DE ARRANQUE DE GE ESTACIONARIO', 'Repuesto', 'UND'),
    ('MAT150', 'FILTRO DE AIRE PERKINS 26510362', 'Repuesto', 'UND'),
    ('MAT151', 'ITM SCHENEIDER 3 X 80A', 'Repuesto', 'UND'),
    ('MAT152', 'KIT LIMPIEZA FIBRA OPTICA', 'Consumible', 'UND'),
    ('MAT153', 'SILICONA LIQUIDA x lt', 'Consumible', 'UND'),
    ('MAT154', 'FILTRO DE  AIRE PERKINS 5543095 / 135326206', 'Repuesto', 'PZA'),
    ('MAT155', 'MASA VULCANIZANTE x ROLLO 3 MTS', 'Consumible', 'UND'),
    ('MAT156', 'LIJA 180º', 'Consumible', 'UND'),
    ('MAT157', 'CINTILLO NEGRO 150x3.6MM (100u)', 'Consumible', 'Paquete'),
    ('MAT158', 'FILTRO ACEITE GE ESTACIONARIO', 'Repuesto', 'UND'),
    ('MAT159', 'FAJA PARA EQUIPO AIRE ACONDICIONADO', 'Repuesto', 'UND'),
    ('MAT160', 'LIMPIADOR ACTICLEAN (VERDE)', 'Consumible', 'UND'),
    ('MAT161', 'CAPACITOR 15 MFD', 'Repuesto', 'UND'),
    ('MAT162', 'LIMPIADOR ALKIFOAM (MORADO)', 'Consumible', 'UND'),
    ('MAT163', 'GAS REFRIGERANTE R-407', 'Consumible', 'UND'),
    ('MAT164', 'GAS REFRIGERANTE R422D', 'Consumible', 'galón'),
    ('MAT165', 'FAJA A39', 'Repuesto', 'PZA'),
    ('MAT166', 'FILTRO AIRE GE ESTACIONARIO', 'Repuesto', 'UND'),
    ('MAT167', 'FILTRO DE PETROLEO GE ESTACIONARIO', 'Repuesto', 'UND'),
    ('MAT168', 'CAPACITOR 2UF', 'Repuesto', 'UND'),
    ('MAT169', 'FILTRO PERKINS 26510342', 'Repuesto', 'PZA'),
    ('MAT170', 'FILTRO SEPARADOR DE AGUA GE ESTACIONARIO', 'Repuesto', 'UND'),
    ('MAT171', 'FILTRO DE COMBUSTIBLE FF5327', 'Repuesto', 'PZA'),
    ('MAT172', 'FILTRO DE AIRE PERKINS MODELO 26510342', 'Repuesto', 'PZA'),
    ('MAT173', 'FILTRO PERKINS 4415122', 'Repuesto', 'PZA'),
    ('MAT174', 'CINTILLO BLANCO 300x4.8MM (100u)', 'Consumible', 'Paquete'),
    ('MAT175', 'FILTRO SEPARADOR FS1280', 'Repuesto', 'PZA'),
    ('MAT176', 'FILTRO DE ACEITE LF3345', 'Repuesto', 'PZA'),
    ('MAT177', 'FILTRO DE COMBUSTIBLE PERKINS MODELO 26561117', 'Repuesto', 'PZA'),
    ('MAT178', 'GAS REFRIGERANTE 407C', 'Consumible', 'UND'),
    ('MAT179', 'FILTRO SEPARADOR DE AGUA PERKINS MODELO4415122 (2 UND)', 'Repuesto', 'PZA'),
    ('MAT180', 'GAS REFRIGERANTE R-410', 'Consumible', 'UND'),
    ('MAT181', 'FILTRO DE COMBUSTIBLE PERKINS MODELO 26560201', 'Repuesto', 'PZA'),
    ('MAT182', 'GAS REFRIGERANTE MOD R22 (13.6 KG)', 'Consumible', 'UND'),
    ('MAT183', 'GAS REFRIGERANTE MOD R134 (13.6 KG)', 'Consumible', 'UND'),
    ('MAT184', 'GAS REFRIGERANTE MOD R410A (11.30 KG)', 'Consumible', 'UND'),
    ('MAT185', 'BALON DE GAS REFRIGERANTE R-410', 'Consumible', 'UND'),
    ('MAT186', 'Baterías de arranque\xa0-Ritar/RT12180', 'Repuesto', 'UND'),
    ('MAT187', 'Filtro para aire - Daruma/DA-2016', 'Repuesto', 'UND'),
    ('MAT188', 'Filtro para aceite -Daruma/ DL-3001', 'Repuesto', 'UND'),
    ('MAT189', 'Filtro de Aceite DGR12000ES/P7/13', 'Repuesto', 'UND'),
    ('MAT190', 'Filtro de Combustible DGR12000ES/P2/22', 'Repuesto', 'UND'),
    ('MAT191', 'Filtro de Aire DGR12000ES/P9/1', 'Repuesto', 'UND'),
    ('MAT192', 'Batería de Arranque DGR12000ES/P14/20', 'Repuesto', 'UND'),
    ('MAT193', 'FILTRO DE ACEITE, (FLEETGUARD -LF701)', 'Repuesto', 'UND'),
    ('MAT194', 'FILTRO DE COMBUSTIBLE, (FLEETGUARD: FF5058)', 'Repuesto', 'UND'),
    ('MAT195', 'FILTRO DE LINEA DE TANQUE, (FCO534 PETROELOFLEETGUARD)', 'Repuesto', 'UND'),
    ('MAT196', 'FILTRO DE AIRE A8505/A8602 FILTRO DE AIRE SAKURA', 'Repuesto', 'UND'),
    ('MAT197', 'FILTRO DE COMBUSTIBLE  PERKINS : 26560201/ IMPORT ENERGY', 'Repuesto', 'UND'),
    ('MAT198', 'FILTRO DE LINEA TANQUE LEETGUARD: FF246', 'Repuesto', 'UND'),
    ('MAT199', 'FILTRO DE AIRE Y equivalente PERKINS : 26510380 / DONALDSON P633607', 'Repuesto', 'UND'),
    ('MAT200', 'REFRIGERANTE FLEERTGUARD / ROJO', 'Consumible', 'UND'),
)


def _migrar_estados():
    """Agrega el estado de validación a la tabla de movimientos si falta."""
    from sqlalchemy import inspect

    inspector = inspect(db.engine)
    if 'material_movimientos' not in inspector.get_table_names():
        return
    columnas = {columna['name'] for columna in inspector.get_columns('material_movimientos')}
    nuevas = [
        ('estado', "VARCHAR(20) NOT NULL DEFAULT 'BANDEJA'"),
        ('validado_por', "VARCHAR(100) NOT NULL DEFAULT ''"),
        ('validado_en', 'TIMESTAMP NULL'),
        ('ticket', "VARCHAR(40) NOT NULL DEFAULT ''"),
        ('grupo', "VARCHAR(40) NOT NULL DEFAULT ''"),
        ('total_guia', 'FLOAT NOT NULL DEFAULT 0'),
        ('nota', "VARCHAR(300) NOT NULL DEFAULT ''"),
    ]
    for nombre, definicion in nuevas:
        if nombre in columnas:
            continue
        try:
            db.session.execute(db.text(
                f'ALTER TABLE material_movimientos ADD COLUMN {nombre} {definicion}'))
            db.session.commit()
        except Exception:
            db.session.rollback()
            raise
    # Los ingresos anteriores no pasan por la bandeja de liquidación.
    db.session.execute(db.text(
        "UPDATE material_movimientos SET estado='REGISTRADO' "
        "WHERE tipo='INGRESO' AND (estado IS NULL OR estado='' OR estado='BANDEJA')"))
    db.session.execute(db.text(
        "UPDATE material_movimientos SET estado='PENDIENTE' "
        "WHERE tipo IN ('REQUERIMIENTO','PEDIDO') AND (estado IS NULL OR estado='' OR estado='BANDEJA')"))
    db.session.execute(db.text(
        "UPDATE material_movimientos SET tipo='PEDIDO' WHERE tipo='REQUERIMIENTO'"))
    db.session.commit()


def aplicar():
    """Crea los materiales que falten. Devuelve cuántos agregó."""
    _migrar_estados()
    proyecto = Proyecto.query.filter_by(nombre='Material').first()
    if not proyecto:
        return 0
    existentes = {str(f.key_value or '').strip().upper()
                  for f in NucleusData.query.filter_by(proyecto_id=proyecto.id)}
    agregados = 0
    for codigo, descripcion, tipo, unidad in CATALOGO:
        if codigo.upper() in existentes:
            continue
        datos = {
            'COD_MATERIAL': codigo, 'DESCRIPCION_MATERIAL': descripcion,
            'PROYECTO': 'FLM - ENTEL', 'UM': unidad, 'TIPO': tipo,
        }
        db.session.add(NucleusData(proyecto_id=proyecto.id, key_value=codigo,
                                   data_json=json.dumps(datos, ensure_ascii=False)))
        agregados += 1
    if agregados:
        db.session.commit()
    return agregados


def instalar():
    """Al arrancar la app: completa el catálogo sin duplicar materiales."""
    try:
        return aplicar()
    except Exception:
        db.session.rollback()
        raise
