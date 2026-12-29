# -*- coding: utf-8 -*-
"""Modelos de base de datos de Nucleus.
Importa db desde db.py para desacoplar el singleton de la factory."""
from datetime import datetime
from db import db


class Usuario(db.Model):
    __tablename__ = 'usuarios'
    id = db.Column(db.Integer, primary_key=True)
    nombre = db.Column(db.String(100), default='')
    username = db.Column(db.String(50), unique=True, nullable=False)
    password_hash = db.Column(db.String(200), nullable=False)
    rol = db.Column(db.String(20), default='supervisor')


class DatosPersonalesUsuario(db.Model):
    __tablename__ = 'datos_personales_usuario'
    usuario_id = db.Column(db.Integer, db.ForeignKey('usuarios.id'), primary_key=True)
    primer_nombre = db.Column(db.String(60), nullable=False)
    segundo_nombre = db.Column(db.String(60), nullable=False, default='')
    apellido_paterno = db.Column(db.String(60), nullable=False)
    apellido_materno = db.Column(db.String(60), nullable=False)
    fecha_nacimiento = db.Column(db.Date, nullable=False)


class ConformidadUsuario(db.Model):
    __tablename__ = 'conformidad_usuario'
    usuario_id = db.Column(db.Integer, db.ForeignKey('usuarios.id'), primary_key=True)
    version = db.Column(db.String(30), nullable=False)
    aceptado_en = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)


class Proyecto(db.Model):
    __tablename__ = 'proyectos'
    id = db.Column(db.Integer, primary_key=True)
    nombre = db.Column(db.String(100), unique=True, nullable=False)
    descripcion = db.Column(db.String(200))
    icono = db.Column(db.String(50), default='fa-folder-open', nullable=False)


class AppConfig(db.Model):
    __tablename__ = 'app_config'
    id = db.Column(db.Integer, primary_key=True)
    proyecto_id = db.Column(db.Integer, db.ForeignKey('proyectos.id'), nullable=False)
    clave = db.Column(db.String(50), nullable=False)
    valor = db.Column(db.Text, nullable=False)
    __table_args__ = (db.UniqueConstraint('proyecto_id', 'clave', name='_proj_clave_uc'),)


class TokenStore(db.Model):
    """Almacén global clave/valor (p. ej. refresh token de OneDrive)."""
    __tablename__ = 'token_store'
    id = db.Column(db.Integer, primary_key=True)
    clave = db.Column(db.String(50), unique=True, nullable=False)
    valor = db.Column(db.Text, nullable=False)


class NucleusData(db.Model):
    __tablename__ = 'nucleus_data'
    id = db.Column(db.Integer, primary_key=True)
    proyecto_id = db.Column(db.Integer, db.ForeignKey('proyectos.id'), nullable=False)
    key_value = db.Column(db.String(100), nullable=False, index=True)
    data_json = db.Column(db.Text, nullable=False)
    __table_args__ = (db.UniqueConstraint('proyecto_id', 'key_value', name='_proj_key_uc'),)


class FlmManual(db.Model):
    """Valores manuales de un ticket FLM cuando la fuente es el Excel compartido.

    Evita duplicar en Neon los tickets importados: solo se guarda una fila por
    ticket que tenga alguna columna manual escrita en la vista FLM (Excel).
    """
    __tablename__ = 'flm_manual'
    id = db.Column(db.Integer, primary_key=True)
    proyecto_id = db.Column(db.Integer, db.ForeignKey('proyectos.id'), nullable=False, index=True)
    key_value = db.Column(db.String(100), nullable=False)
    data_json = db.Column(db.Text, nullable=False, default='{}')
    actualizado_por = db.Column(db.String(100), nullable=False, default='')
    actualizado_en = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)
    __table_args__ = (db.UniqueConstraint('proyecto_id', 'key_value', name='_flm_manual_proj_key_uc'),)


class AbastecimientoSolicitud(db.Model):
    __tablename__ = 'abastecimiento_solicitudes'
    id = db.Column(db.Integer, primary_key=True)
    tecnico_id = db.Column(db.Integer, nullable=False, index=True)
    proyecto = db.Column(db.String(20), nullable=False, index=True)
    unidad = db.Column(db.String(100), nullable=False, index=True)
    estado = db.Column(db.String(20), nullable=False, default='gestora')
    datos = db.Column(db.JSON, nullable=False)
    solicitado = db.Column(db.Numeric(9, 2), nullable=False)
    saldo_previo = db.Column(db.Numeric(9, 2))
    autorizado = db.Column(db.Numeric(9, 2))
    cargado = db.Column(db.Numeric(9, 2))
    consumido = db.Column(db.Numeric(9, 2))
    saldo_final = db.Column(db.Numeric(9, 2))
    gestora_id = db.Column(db.Integer)
    parque_id = db.Column(db.Integer)

    @property
    def codigo(self):
        return f'ABA-{self.id:06d}'



class AbastecimientoFoto(db.Model):
    __tablename__ = 'abastecimiento_fotos'
    solicitud_id = db.Column(db.Integer, db.ForeignKey('abastecimiento_solicitudes.id', ondelete='CASCADE'), primary_key=True)
    tipo = db.Column(db.String(24), primary_key=True)
    contenido = db.deferred(db.Column(db.LargeBinary, nullable=False))
    mime = db.Column(db.String(20), nullable=False, default='image/jpeg')


class RendicionCorreo(db.Model):
    """Copia durable del correo, fuera del JSON que alimenta las tablas."""
    __tablename__ = 'rendicion_correos'
    id = db.Column(db.Integer, primary_key=True)
    origen_id = db.Column(db.Integer, db.ForeignKey('nucleus_data.id', ondelete='CASCADE'), nullable=False, index=True)
    nombre = db.Column(db.String(80), nullable=False)
    nombre_original = db.Column(db.String(255), nullable=False)
    contenido = db.deferred(db.Column(db.LargeBinary, nullable=False))
    __table_args__ = (db.UniqueConstraint('origen_id', 'nombre', name='_rend_correo_origen_nombre_uc'),)


class NucleusHistory(db.Model):
    __tablename__ = 'nucleus_history'
    id = db.Column(db.Integer, primary_key=True)
    proyecto_id = db.Column(db.Integer, db.ForeignKey('proyectos.id'), nullable=False)
    key_value = db.Column(db.String(100), nullable=False, index=True)
    data_json = db.Column(db.Text, nullable=False)
    fecha_consolidado = db.Column(db.DateTime, default=datetime.utcnow)


class FiltroMaestro(db.Model):
    __tablename__ = 'filtros_maestros'
    id = db.Column(db.Integer, primary_key=True)
    proyecto_id = db.Column(db.Integer, db.ForeignKey('proyectos.id'), nullable=False)
    columna = db.Column(db.String(100), nullable=False)
    valor = db.Column(db.String(100), nullable=False)
    __table_args__ = (db.UniqueConstraint('proyecto_id', 'columna', 'valor', name='_proj_filtro_uc'),)


class TablaMaestra(db.Model):
    __tablename__ = 'tablas_maestras'
    id = db.Column(db.Integer, primary_key=True)
    proyecto_id = db.Column(db.Integer, db.ForeignKey('proyectos.id'), nullable=False)
    columna_criterio = db.Column(db.String(100), nullable=False)
    valor_criterio = db.Column(db.String(100), nullable=False)
    nueva_columna = db.Column(db.String(100), nullable=False)
    nuevo_valor = db.Column(db.String(100), nullable=False)


class ReglaEstadoManual(db.Model):
    __tablename__ = 'reglas_estado_manual'
    id = db.Column(db.Integer, primary_key=True)
    proyecto_id = db.Column(db.Integer, db.ForeignKey('proyectos.id'), nullable=False)
    columna_criterio = db.Column(db.String(100), nullable=False)
    valor_criterio = db.Column(db.String(100), nullable=False)
    columna_manual = db.Column(db.String(100), nullable=False)
    nuevo_valor = db.Column(db.String(100), nullable=False)


class AccesoProyecto(db.Model):
    __tablename__ = 'accesos_proyecto'
    id = db.Column(db.Integer, primary_key=True)
    usuario_id = db.Column(db.Integer, db.ForeignKey('usuarios.id'), nullable=False)
    proyecto_id = db.Column(db.Integer, db.ForeignKey('proyectos.id'), nullable=False)
    restricciones = db.Column(db.Text, default='{}')
    __table_args__ = (db.UniqueConstraint('usuario_id', 'proyecto_id', name='_user_proj_uc'),)


class KpiConfig(db.Model):
    __tablename__ = 'kpi_configs'
    id = db.Column(db.Integer, primary_key=True)
    proyecto_id = db.Column(db.Integer, db.ForeignKey('proyectos.id'), nullable=False)
    nombre = db.Column(db.String(100), nullable=False)
    col_inicio = db.Column(db.String(100), nullable=False)
    restar_contra = db.Column(db.String(20), default='HOY')
    col_fin = db.Column(db.String(100), nullable=True)
    tipo = db.Column(db.String(20), default='DILACION')


class ClaveTecnico(db.Model):
    """Clave del portal de técnicos (personal ACTIVO de Dataper).

    Sin fila, la clave es el documento y se exige cambiarla al ingresar.
    """
    __tablename__ = 'claves_tecnico'
    documento = db.Column(db.String(20), primary_key=True)
    clave_hash = db.Column(db.String(255), nullable=False)
    cambiada_en = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)


class CajaChicaSolicitud(db.Model):
    """Caja Chica: módulo aislado de Rendición (solicitud del técnico por ítems)."""
    __tablename__ = 'caja_chica_solicitudes'
    id = db.Column(db.Integer, primary_key=True)
    codigo = db.Column(db.String(20), unique=True)
    documento = db.Column(db.String(20), nullable=False, index=True)
    tecnico = db.Column(db.String(150), nullable=False)
    proyecto = db.Column(db.String(20), nullable=False, index=True)
    motivo = db.Column(db.Text, nullable=False)
    banco = db.Column(db.String(60), nullable=False)
    cuenta = db.Column(db.String(40), nullable=False)
    # PENDIENTE → VALIDADO → DEPOSITADO → (POR_DEVOLVER) → ARCHIVADO | RECHAZADO | ANULADO
    estado = db.Column(db.String(20), nullable=False, default='PENDIENTE', index=True)
    total = db.Column(db.Numeric(12, 2), nullable=False)
    creado = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)
    validado_por = db.Column(db.String(100))
    validado_en = db.Column(db.DateTime)
    motivo_rechazo = db.Column(db.Text)
    deposito_fecha = db.Column(db.String(10))
    deposito_monto = db.Column(db.Numeric(12, 2))
    deposito_foto = db.Column(db.String(120))
    depositado_por = db.Column(db.String(100))
    depositado_en = db.Column(db.DateTime)  # fecha y hora (UTC) en que se confirmó el depósito
    devolucion_monto = db.Column(db.Numeric(12, 2))
    devolucion_foto = db.Column(db.String(120))
    devolucion_aceptada = db.Column(db.Boolean, default=False)
    archivado_en = db.Column(db.DateTime)
    historial = db.Column(db.Text, nullable=False, default='[]')
    items = db.relationship('CajaChicaItem', backref='solicitud', order_by='CajaChicaItem.numero',
                            cascade='all, delete-orphan')


class CajaChicaItem(db.Model):
    """Cada ítem se rinde y se revisa por separado."""
    __tablename__ = 'caja_chica_items'
    id = db.Column(db.Integer, primary_key=True)
    solicitud_id = db.Column(db.Integer, db.ForeignKey('caja_chica_solicitudes.id'), nullable=False, index=True)
    numero = db.Column(db.Integer, nullable=False)
    tipo_gasto = db.Column(db.String(80), nullable=False)
    descripcion = db.Column(db.String(300), nullable=False, default='')
    monto = db.Column(db.Numeric(12, 2), nullable=False)
    # POR_RENDIR → EN_REVISION → APROBADO | RECHAZADO (vuelve a rendirse o se devuelve: DEVUELTO)
    estado = db.Column(db.String(20), nullable=False, default='POR_RENDIR')
    ruc = db.Column(db.String(11))
    razon_social = db.Column(db.String(200))
    comprobante = db.Column(db.String(40))
    monto_gastado = db.Column(db.Numeric(12, 2))
    fotos = db.Column(db.Text, nullable=False, default='[]')  # fotos de la boleta o factura
    evidencia = db.Column(db.String(120))  # foto que muestra en qué se usó el gasto
    # Varios comprobantes por ítem: [{ruc, razon_social, comprobante, monto, foto}] y fotos de evidencia.
    # ruc/comprobante/razon_social/fotos/evidencia guardan el primero (compatibilidad con lo ya rendido).
    comprobantes = db.Column(db.Text)
    evidencias = db.Column(db.Text)
    rendido_en = db.Column(db.DateTime)
    motivo_rechazo = db.Column(db.Text)
    revisado_por = db.Column(db.String(100))
    revisado_en = db.Column(db.DateTime)


class ControlCJMovimiento(db.Model):
    """Control CJ: registro manual de ingresos y egresos de dinero (caja chica)."""
    __tablename__ = 'control_cj_movimientos'
    id = db.Column(db.Integer, primary_key=True)
    fecha = db.Column(db.String(10), nullable=False, index=True)
    tipo = db.Column(db.String(10), nullable=False, index=True)  # Ingreso | Egreso
    concepto = db.Column(db.String(300), nullable=False)
    categoria = db.Column(db.String(80), nullable=False, default='')
    proyecto = db.Column(db.String(40), nullable=False, default='General')
    responsable = db.Column(db.String(150), nullable=False, default='')
    medio_pago = db.Column(db.String(60), nullable=False, default='')
    comprobante = db.Column(db.String(80), nullable=False, default='')
    monto = db.Column(db.Numeric(12, 2), nullable=False, default=0)
    observacion = db.Column(db.Text, nullable=False, default='')
    creado = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)
    creado_por = db.Column(db.String(100), nullable=False, default='')
    actualizado = db.Column(db.DateTime)


class HistorialCambios(db.Model):
    __tablename__ = 'historial_cambios'
    id = db.Column(db.Integer, primary_key=True)
    proyecto_id = db.Column(db.Integer, db.ForeignKey('proyectos.id'), nullable=False)
    usuario_id = db.Column(db.Integer, db.ForeignKey('usuarios.id'), nullable=True)
    username = db.Column(db.String(50), nullable=False)
    key_value = db.Column(db.String(100), nullable=False, index=True)
    campo_modificado = db.Column(db.String(100), nullable=False)
    valor_anterior = db.Column(db.Text, nullable=True)
    valor_nuevo = db.Column(db.Text, nullable=True)
    fecha = db.Column(db.DateTime, default=datetime.utcnow)


class Tecnico(db.Model):
    __tablename__ = 'tecnicos'
    id = db.Column(db.Integer, primary_key=True)
    proyecto_id = db.Column(db.Integer, db.ForeignKey('proyectos.id'), nullable=False)
    nombre = db.Column(db.String(120), nullable=False)
    contrata = db.Column(db.String(120), default='')
    especialidad = db.Column(db.String(120), default='')
    telefono = db.Column(db.String(30), default='')


class Cotizacion(db.Model):
    __tablename__ = 'cotizaciones'
    id = db.Column(db.Integer, primary_key=True)
    proyecto_id = db.Column(db.Integer, db.ForeignKey('proyectos.id'), nullable=False)
    key_value = db.Column(db.String(100), nullable=False, index=True)
    numero = db.Column(db.String(50), nullable=False)
    nota = db.Column(db.Text, default='')
    cotizado_por = db.Column(db.String(100), default='')
    revisado_por = db.Column(db.String(100), default='')
    gastos_json = db.Column(db.Text, default='[]')
    mano_obra_json = db.Column(db.Text, default='[]')
    fecha_generacion = db.Column(db.DateTime, default=datetime.utcnow)
    bloqueada = db.Column(db.Boolean, default=True)
    formato = db.Column(db.String(20), default='')
    site = db.Column(db.String(200), default='')
    supervisor = db.Column(db.String(120), default='')
    items_json = db.Column(db.Text, default='[]')


class Notificacion(db.Model):
    """Avisos del flujo de Rendicion (quién validó, depositó, rechazó...).

    Los ve todo usuario que tenga el módulo Rendicion asignado.
    """
    __tablename__ = 'notificaciones'
    id = db.Column(db.Integer, primary_key=True)
    proyecto_id = db.Column(db.Integer, index=True)
    tipo = db.Column(db.String(20), default='')      # validar/depositar/rechazar/sustentar/revertir
    texto = db.Column(db.Text, default='')
    color = db.Column(db.String(20), default='#007AFF')
    autor = db.Column(db.String(80), default='')     # usuario que hizo clic
    creada_en = db.Column(db.String(19), default='')
    leida_por = db.Column(db.Text, default='')       # ids de usuario, separados por coma


class RefacturableDetalle(db.Model):
    """Seguimiento independiente de una cotización aprobada, sin duplicarla."""
    __tablename__ = 'refacturable_detalle'
    origen_id = db.Column(db.Integer, db.ForeignKey('nucleus_data.id'), primary_key=True)
    data_json = db.Column(db.Text, nullable=False, default='{}')
    actualizado_por = db.Column(db.String(100), default='')
    actualizado_en = db.Column(db.DateTime, default=datetime.utcnow)


class LiquidacionNumero(db.Model):
    """Numeración permanente; no depende del orden ni del filtro de la tabla."""
    __tablename__ = 'liquidacion_numero'
    id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    origen_id = db.Column(db.Integer, nullable=False, unique=True)
    __table_args__ = {'sqlite_autoincrement': True}


class PerfilEspacio(db.Model):
    __tablename__ = 'espacio_perfiles'
    id = db.Column(db.Integer, primary_key=True)
    nombre = db.Column(db.String(80), nullable=False, unique=True)
    permisos_json = db.Column(db.Text, nullable=False, default='{}')


class ProyectoNegocio(db.Model):
    """Registro extensible de espacios; su operación sigue en Proyecto."""
    __tablename__ = 'espacio_proyectos'
    proyecto_id = db.Column(db.Integer, db.ForeignKey('proyectos.id'), primary_key=True)
    nombre = db.Column(db.String(80), nullable=False, unique=True)


class CuentaEspacio(db.Model):
    """Mantiene el aislamiento aunque se revoque la última asignación."""
    __tablename__ = 'espacio_cuentas'
    usuario_id = db.Column(db.Integer, db.ForeignKey('usuarios.id'), primary_key=True)


class AccesoEspacio(db.Model):
    __tablename__ = 'espacio_accesos'
    id = db.Column(db.Integer, primary_key=True)
    usuario_id = db.Column(db.Integer, db.ForeignKey('usuarios.id'), nullable=False)
    proyecto_id = db.Column(db.Integer, db.ForeignKey('proyectos.id'), nullable=False)
    perfil_id = db.Column(db.Integer, db.ForeignKey('espacio_perfiles.id'), nullable=False)
    __table_args__ = (db.UniqueConstraint('usuario_id', 'proyecto_id', name='uq_espacio_usuario_proyecto'),)


class ClasificacionEspacio(db.Model):
    """Asignación revisada sin mover ni duplicar el registro original."""
    __tablename__ = 'espacio_clasificaciones'
    registro_id = db.Column(db.Integer, db.ForeignKey('nucleus_data.id'), primary_key=True)
    proyecto_id = db.Column(db.Integer, db.ForeignKey('proyectos.id'), nullable=False)


class AuditoriaEspacio(db.Model):
    __tablename__ = 'espacio_auditoria'
    id = db.Column(db.Integer, primary_key=True)
    usuario_id = db.Column(db.Integer, db.ForeignKey('usuarios.id'), nullable=False)
    accion = db.Column(db.String(80), nullable=False)
    detalle_json = db.Column(db.Text, nullable=False)
    creado_en = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)


class AsistenciaDiaria(db.Model):
    """Marcación explícita; ausencia de registro significa pendiente, nunca falta."""
    __tablename__ = 'asistencia_diaria'
    id = db.Column(db.Integer, primary_key=True)
    personal_id = db.Column(db.Integer, db.ForeignKey('nucleus_data.id'), nullable=False, index=True)
    proyecto_id = db.Column(db.Integer, db.ForeignKey('proyectos.id'), nullable=False, index=True)
    fecha = db.Column(db.Date, nullable=False, index=True)
    estado = db.Column(db.String(24), nullable=False)
    observacion = db.Column(db.String(500), nullable=False, default='')
    nombre = db.Column(db.String(200), nullable=False)
    documento = db.Column(db.String(100), nullable=False)
    actualizado_por = db.Column(db.Integer, db.ForeignKey('usuarios.id'), nullable=False)
    actualizado_en = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)
    version = db.Column(db.Integer, nullable=False, default=1)
    __mapper_args__ = {'version_id_col': version}
    __table_args__ = (db.UniqueConstraint('personal_id','proyecto_id','fecha',name='uq_asistencia_persona_proyecto_dia'),)


class AsistenciaCambio(db.Model):
    __tablename__ = 'asistencia_cambios'
    id = db.Column(db.Integer, primary_key=True)
    asistencia_id = db.Column(db.Integer, db.ForeignKey('asistencia_diaria.id'), nullable=False, index=True)
    usuario_id = db.Column(db.Integer, db.ForeignKey('usuarios.id'), nullable=False)
    anterior_json = db.Column(db.Text, nullable=False, default='{}')
    nuevo_json = db.Column(db.Text, nullable=False)
    creado_en = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)


class ConciliacionOrigen(db.Model):
    __tablename__ = 'conciliacion_origen'
    id = db.Column(db.Integer, primary_key=True)
    fuente_sha256 = db.Column(db.String(64), nullable=False)
    fuente = db.Column(db.String(160), nullable=False)
    origen_id = db.Column(db.String(80), nullable=False)
    destino_id = db.Column(db.Integer, db.ForeignKey('nucleus_data.id'), nullable=False)
    original_json = db.Column(db.Text, nullable=False)
    creado_en = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)
    __table_args__ = (db.UniqueConstraint('fuente_sha256','origen_id',name='uq_conciliacion_origen'),)


class LpuRegistro(db.Model):
    __tablename__ = 'lpu_catalogo'
    id = db.Column(db.Integer, primary_key=True)
    code = db.Column(db.String(100), nullable=False, unique=True)
    unit = db.Column(db.String(100), nullable=False, default='')
    description_es = db.Column(db.Text, nullable=False, default='')
    description_en = db.Column(db.Text, nullable=False, default='')
    activity = db.Column(db.Text, nullable=False, default='')
    actualizado_por = db.Column(db.String(100), nullable=False, default='')
    actualizado_en = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


class AsistenciaCuadrilla(db.Model):
    """Asistencia marcada desde Nucleus Mobile: principal, junior, placa y foto con coordenadas (una por día)."""
    __tablename__ = 'asistencia_cuadrilla'
    id = db.Column(db.Integer, primary_key=True)
    fecha = db.Column(db.Date, nullable=False, index=True)
    personal_id = db.Column(db.Integer, nullable=False, index=True)
    documento = db.Column(db.String(30), nullable=False, index=True)
    nombre = db.Column(db.String(200), nullable=False)
    proyecto = db.Column(db.String(100), nullable=False, default='')
    junior_id = db.Column(db.Integer, nullable=True)
    junior_documento = db.Column(db.String(30), nullable=False, default='')
    junior_nombre = db.Column(db.String(200), nullable=False, default='')
    placa = db.Column(db.String(20), nullable=False, default='')
    # VEHICULO o A_PIE (técnico caminante, sin placa). El compañero (junior) es opcional: puede trabajar solo.
    movilidad = db.Column(db.String(12), nullable=False, default='VEHICULO')
    foto = db.Column(db.String(200), nullable=False)
    # Fotos del vehiculo (solo movilidad VEHICULO): frontal y trasera mostrando la placa.
    foto_frontal = db.Column(db.String(200), nullable=False, default='')
    foto_trasera = db.Column(db.String(200), nullable=False, default='')
    latitud = db.Column(db.Float, nullable=False)
    longitud = db.Column(db.Float, nullable=False)
    precision_m = db.Column(db.Float, nullable=True)
    registrado_en = db.Column(db.DateTime, nullable=False)
    dispositivo = db.Column(db.String(64), nullable=False, default='')
    # PENDIENTE (falta validar), VALIDADA u OBSERVADA: lo decide el gestor o supervisor en Dataper.
    validacion = db.Column(db.String(12), nullable=False, default='PENDIENTE')
    validado_por = db.Column(db.String(100), nullable=False, default='')
    validado_en = db.Column(db.DateTime, nullable=True)
    motivo = db.Column(db.String(500), nullable=False, default='')
    # Ultimo rechazo: TODO (persona y vehiculo), PERSONA o VEHICULO. El tecnico solo vuelve a tomar eso.
    rechazo_parte = db.Column(db.String(12), nullable=False, default='')
    __table_args__ = (db.UniqueConstraint('documento', 'fecha', name='uq_asistencia_cuadrilla_dia'),)


class UbicacionMovil(db.Model):
    """Punto del recorrido: cada acción del técnico en Nucleus Mobile guarda dónde estaba."""
    __tablename__ = 'ubicacion_movil'
    id = db.Column(db.Integer, primary_key=True)
    documento = db.Column(db.String(30), nullable=False, index=True)
    fecha = db.Column(db.Date, nullable=False, index=True)
    hora = db.Column(db.DateTime, nullable=False)
    latitud = db.Column(db.Float, nullable=False)
    longitud = db.Column(db.Float, nullable=False)
    precision_m = db.Column(db.Float, nullable=True)
    evento = db.Column(db.String(60), nullable=False)
    dispositivo = db.Column(db.String(64), nullable=False, default='')


class MaterialMovimiento(db.Model):
    """Movimientos de Material: ingreso a almacén, entrega a técnico, pedido y liquidación."""
    __tablename__ = 'material_movimientos'
    id = db.Column(db.Integer, primary_key=True)
    tipo = db.Column(db.String(12), nullable=False, index=True)  # INGRESO | ENTREGA | PEDIDO | LIQUIDACION | DEVOLUCION
    fecha = db.Column(db.Date, nullable=False, index=True)
    proyecto = db.Column(db.String(40), nullable=False, default='', index=True)
    tipo_mtto = db.Column(db.String(4), nullable=False, default='')  # CM | PM
    site = db.Column(db.String(200), nullable=False, default='')
    guia = db.Column(db.String(40), nullable=False, default='')
    oc = db.Column(db.String(40), nullable=False, default='')
    tecnico_documento = db.Column(db.String(30), nullable=False, default='', index=True)
    tecnico_nombre = db.Column(db.String(200), nullable=False, default='')
    material_codigo = db.Column(db.String(40), nullable=False, default='')
    material_descripcion = db.Column(db.String(300), nullable=False, default='')
    unidad = db.Column(db.String(40), nullable=False, default='')
    cantidad = db.Column(db.Float, nullable=False, default=1)
    total_guia = db.Column(db.Float, nullable=False, default=0)
    ticket = db.Column(db.String(40), nullable=False, default='')
    grupo = db.Column(db.String(40), nullable=False, default='', index=True)
    foto = db.Column(db.String(200), nullable=False, default='')
    estado = db.Column(db.String(20), nullable=False, default='BANDEJA', index=True)
    nota = db.Column(db.String(300), nullable=False, default='')
    validado_por = db.Column(db.String(100), nullable=False, default='')
    validado_en = db.Column(db.DateTime, nullable=True)
    creado_por = db.Column(db.String(100), nullable=False, default='')
    creado_en = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)
