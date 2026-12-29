/* Cot_New · Cotizaciones con el diseño de Caja Chica: pestañas, tuerca, tabla con filtros y detalle. */
(() => {
  'use strict';
  // Identifica las llamadas de esta vista: el switch de Cotizaciones old no la bloquea.
  const fetchOriginal = window.fetch.bind(window);
  window.fetch = (url, opciones = {}) => {
    if (typeof url === 'string' && url.startsWith('/')) {
      const h = new Headers(opciones.headers || {}); h.set('X-Nucleus-Vista', 'cot-new'); opciones = {...opciones, headers: h};
    }
    return fetchOriginal(url, opciones);
  };
  const $ = id => document.getElementById(id);
  const el = (tag, cls, texto) => { const n = document.createElement(tag); if (cls) n.className = cls; if (texto !== undefined) n.textContent = texto; return n; };
  const icono = nombre => { const i = el('i', 'fa-solid ' + nombre); i.setAttribute('aria-hidden', 'true'); return i; };
  const dinero = v => 'S/ ' + Number(v || 0).toLocaleString('es-PE', {minimumFractionDigits: 2, maximumFractionDigits: 2});
  const avisar = m => (window.nucleusAlert || alert)(m);
  const seccion = document.querySelector('.cn-gestion');
  const MODULO = String(seccion.dataset.modulo || 'cotizaciones').trim().toLowerCase();
  const puedeGestionar = seccion.dataset.gestionar === 'si';
  // Casillas para marcar una o varias cotizaciones y eliminarlas (solo administradores y supervisores).
  const puedeEliminar = seccion.dataset.eliminar === 'si';
  // zeno y suport: pueden corregir cualquier campo de una cotización (botón "Editar campos" en el detalle).
  const puedeAdminCampos = seccion.dataset.adminCampos === 'si';
  // zeno, suport y admin: pueden devolver un sustento aprobado a Sustentar.
  const puedeReabrirSustento = seccion.dataset.adminSustento === 'si';
  // Temporal: datos bancarios del depósito en la ventana Aprobar (solicitud REF-). Ocultos hasta definirlos.
  const CAMPOS_DEPOSITO_APROBACION = false;
  const seleccionadas = new Set();
  const botonEliminar = $('cc-eliminar');
  let eliminando = false;
  const dialogo = $('cc-solicitud-dialogo');
  let guardarAlCerrar = null;
  function cerrarDetalle(evento) {
    if (!guardarAlCerrar) return;
    evento.preventDefault();
    guardarAlCerrar();
  }
  dialogo.querySelector('form[method="dialog"]').addEventListener('submit', cerrarDetalle);
  dialogo.addEventListener('cancel', cerrarDetalle);
  dialogo.addEventListener('close', () => {
    cerrarDesplegable();
    if (!dialogo.open) guardarAlCerrar = null;
  });
  const NOMBRE_TAB = Object.fromEntries([...document.querySelectorAll('.cn-tab')].map(b => [b.dataset.tab, b.textContent.trim().replace(/\s+\d+\s+S\/.*$/s, '').trim()]));
  const COLOR_ESTADO = {registro: 'cn-e-registro', cliente: 'cn-e-cliente', aprobados: 'cn-e-atendido', cajachica: 'cn-e-atendido', proveedor: 'cn-e-proveedor', oc: 'cn-e-proveedor', sustentar: 'cn-e-sustentar', atendido: 'cn-e-atendido', cancelado: 'cn-e-cancelado', compras: 'cn-e-compras'};
  const CLIENTES = {CLARO: 'Claro', ENTEL: 'Entel', INTEGRATEL: 'Integratel', PEXT: 'PEXT'};

  let usuarios = {};
  // Muestra el nombre completo del usuario de Nucleus (rhuaman → Ricardo Huaman).
  const nombreDe = u => usuarios[String(u || '').trim().toLowerCase()] || u;
  const TAB_COTIZACIONES = 'cotizaciones';
  const TAB_APROBACION = 'aprobacion';
  const TAB_APROBADOS = 'aprobados';
  const TABS_DISPONIBLES = Object.keys(NOMBRE_TAB);
  const etapasCotizacion = ['registro', 'cliente'];
  const botonPendientes = $('cn-solo-pendientes');
  const botonCargadas = $('cn-facturas-cargadas');
  let soloPendientes = false;
  let soloCargadas = false;
  let ocultarAntiguos = false;
  try { ocultarAntiguos = localStorage.getItem('cn-ocultar-antiguos') === '1'; } catch (_) {}
  let cotizaciones = [], tab = TABS_DISPONIBLES[0] || TAB_COTIZACIONES, cliente = '', orden = null, filtros = {}, busquedas = {};
  let modoRegularizacion = false;
  const CLAVE_TAB = MODULO === 'cotizaciones' ? 'cn-tab' : 'cn-tab-' + MODULO;
  try { tab = localStorage.getItem(CLAVE_TAB) || tab; } catch (_) {}
  if (!Object.hasOwn(NOMBRE_TAB, tab)) tab = TABS_DISPONIBLES[0] || TAB_COTIZACIONES;
  const etapaCot = c => c.pestana_cot ?? (c.pestanas || [])[0] ?? '';
  const enPestana = (c, pestana) => {
    if (MODULO !== 'cotizaciones') return (c.pestanas || []).includes(pestana);
    const etapa = etapaCot(c);
    if (pestana === TAB_COTIZACIONES) return etapa === 'registro';
    if (pestana === TAB_APROBACION) return etapa === 'cliente';
    if (pestana === TAB_APROBADOS) return etapa === 'aprobados';
    if (pestana === 'cancelado') return etapa === 'cancelado';
    return false;
  };

  // Fecha guardada como '2026-11-07 15:57' o '07/11/2026': se ordena por su valor real.
  function fechaValor(t) {
    const s = String(t || '').trim();
    let m = s.match(/^(\d{4})-(\d{2})-(\d{2})(?:[ T](\d{2}):(\d{2}))?/);
    if (m) return new Date(+m[1], m[2] - 1, +m[3], +(m[4] || 0), +(m[5] || 0)).getTime();
    m = s.match(/^(\d{1,2})\/(\d{1,2})\/(\d{4})/);
    return m ? new Date(+m[3], m[2] - 1, +m[1]).getTime() : 0;
  }
  // Cómo se atiende la cotización aprobada: Caja chica, Proveedor o Tránsito.
  const atencion = c => ({'caja chica': 'Caja chica', proveedor: 'Proveedor', transito: 'Tránsito', 'tránsito': 'Tránsito'})[String(c['TIPO GASTO APROBACION'] || '').trim().toLowerCase()] || '';
  // Estados independientes de la pestaña: corren desde que el cliente aprueba.
  const CHIP_PAGO = {'Pendiente Depósito': 'cn-p-pendiente', 'Depositado Caja Chica': 'cn-a-caja', 'Depositado Proveedor': 'cn-a-proveedor', 'Depositado sin proveedor': 'cn-a-transito', 'Facturado Proveedor': 'cn-a-proveedor'};
  // Etiqueta corta del estado de pago (el detalle completo queda en el tooltip).
  const PAGO_CORTO = {'Pendiente Depósito': 'Por pagar', 'Depositado Caja Chica': 'Depositado', 'Depositado Proveedor': 'Depositado', 'Depositado sin proveedor': 'Depositado', 'Facturado Proveedor': 'Facturado'};
  const CHIP_OPERATIVO = {'Pdt. ejecutar': 'cn-o-pendiente', 'En ejecución': 'cn-o-ejecucion', 'Ejecutado en campo': 'cn-o-ejecutado', 'Sustentado': 'cn-o-sustentado'};
  const fechaTexto = t => { const v = fechaValor(t); return v ? new Date(v).toLocaleDateString('es-PE') : (t || '—'); };

  // SLA de Proveedor: desde la aprobación del cliente hasta que se guardan las facturas.
  // Semáforo: verde < 2 días, ámbar < 5 días, rojo desde 5 días; con facturas queda fijo (✓).
  function slaProveedor(c) {
    if (!(c.pestanas.includes('proveedor') || c.pestanas.includes('oc') || c['FECHA FACTURA PROVEEDOR'])) return null;
    const inicio = fechaValor(c['FECHA APROBACION']); if (!inicio) return null;
    const fin = fechaValor(c['FECHA FACTURA PROVEEDOR']), ms = Math.max(0, (fin || Date.now()) - inicio);
    const h = Math.floor(ms / 3600000), texto = h >= 24 ? Math.floor(h / 24) + ' d ' + (h % 24) + ' h' : h + ' h';
    return {ms, texto, cerrado: !!fin, nivel: fin ? 'ok' : h < 48 ? 'verde' : h < 120 ? 'ambar' : 'rojo'};
  }
  function chipSla(c) {
    const s = slaProveedor(c); if (!s) return el('span', null, '—');
    const chip = el('span', 'cc-chip cn-sla cn-sla-' + s.nivel); chip.append(icono(s.cerrado ? 'fa-check' : 'fa-clock'), el('span', null, ' ' + s.texto));
    chip.title = 'Aprobado: ' + (c['FECHA APROBACION'] || '—') + (s.cerrado ? ' · Facturas guardadas: ' + c['FECHA FACTURA PROVEEDOR'] : ' · Facturas aún no guardadas');
    return chip;
  }
  // Fotos del depósito: pago registrado aquí y depósitos de Caja Chica ya hechos.
  // En la tabla, solo la captura del pago registrado aquí; las fotos de Caja Chica van junto a cada depósito (ventana Depósitos).
  const fotosDeposito = c => {
    const urls = Array.isArray(c._FOTOS_PAGO) && c._FOTOS_PAGO.length ? c._FOTOS_PAGO : (c['FOTO PAGO'] ? [c['FOTO PAGO']] : []);
    const unicas = [...new Set(urls.filter(Boolean))];
    return unicas.map((url, i) => ({url, titulo: 'Pago' + (unicas.length > 1 ? ' ' + (i + 1) : '') + ' · ' + (c['FECHA PAGO'] || '')}));
  };
  const listaWo = v => String(v || '').split(/\s*[,;|\n]\s*/).map(t => t.trim()).filter(Boolean);
  const acumuladoCC = c => (c.depositos_cc || []).reduce((t, d) => t + Number(d.monto || 0), 0);
  // ── Columnas ──
  // Cotizaciones termina en Caja chica / Proveedor / Tránsito y al completar pasa a Atendido.
  // Lo operativo y el sustento ahora viven en el módulo Operaciones.
  const T_REGISTRO = ['registro', 'cliente', 'cajachica', 'transito', 'proveedor', 'oc', 'compras', 'atendido', 'cancelado', 'pendientes'];
  const T_CLIENTE = ['cliente', 'cajachica', 'transito', 'proveedor', 'compras', 'atendido', 'cancelado'];
  const T_PAGO = ['cajachica', 'transito', 'proveedor', 'oc', 'compras', 'atendido'];
  const T_DEPOSITO = ['transito', 'atendido'];
  const T_PROVEEDOR = ['proveedor', 'atendido'];
  const T_OPERACION = [];
  const SIN_DATO = ['', '-', '--', '—', 'NO TIENE', 'NO APLICA', 'N/A', 'NA', 'PENDIENTE', 'SIN WO', 'SIN SITE', 'CM PENDIENTE', 'SITE PENDIENTE', 'POR DEFINIR'];
  const sinDato = v => SIN_DATO.includes(String(v || '').trim().toUpperCase());
  const faltaWoSite = c => [sinDato(c['NUMERO WO']) && 'WO', sinDato(c['NOMBRE SITE']) && 'Site'].filter(Boolean).join(' y ');
  // Días desde que se envió al cliente (semáforo: verde < 7, ámbar < 15, rojo desde 15).
  const diasEsperando = c => { const v = fechaValor(c['FECHA ENVIO CLIENTE']); return v ? Math.max(0, Math.floor((Date.now() - v) / 864e5)) : null; };
  // Documentos del proveedor: solo para Proveedor o Tránsito que pasó a proveedor (como la pestaña Proveedor).
  const usaDocumentos = c => atencion(c) === 'Proveedor' || (atencion(c) === 'Tránsito' && !!c._TRANSITO_A_PROVEEDOR);
  const documentosTexto = c => {
    if (!usaDocumentos(c)) return '-';
    if (c.documentos_ok) return 'Completo';
    const falta = [['NUMERO FACTURA PROVEEDOR', 'Factura'], ['NUMERO OC PROVEEDOR', 'OC'], ['ADJUNTO FACTURA PROVEEDOR', 'archivo']]
      .filter(([campo]) => !String(c[campo] || '').trim()).map(([, nombre]) => nombre);
    return 'Falta: ' + (falta.join(', ') || 'subtotal');
  };
  // Facturas del proveedor registradas (una o varias por cotización).
  const facturasProveedor = c => {
    const registros = Array.isArray(c._PROVEEDOR_REGISTROS) ? c._PROVEEDOR_REGISTROS : [];
    const filas = registros.map(r => ({
      factura: String(r?.factura || '').trim(), oc: String(r?.oc || '').trim(),
      subtotal: r?.subtotal ?? '',
    })).filter(r => r.factura || r.oc || String(r.subtotal).trim());
    if (filas.length) return filas;
    if (c['NUMERO FACTURA PROVEEDOR'] || c['NUMERO OC PROVEEDOR'] || c['SUBTOTAL FACTURA PROVEEDOR']) {
      return [{factura: String(c['NUMERO FACTURA PROVEEDOR'] || '').trim(),
        oc: String(c['NUMERO OC PROVEEDOR'] || '').trim(), subtotal: c['SUBTOTAL FACTURA PROVEEDOR'] || ''}];
    }
    return [];
  };
  const unicosFacturas = (c, campo) => [...new Set(facturasProveedor(c).map(f => f[campo]).filter(Boolean))].join(', ');
  const chipTexto = (texto, clase) => texto && texto !== '—' ? el('span', 'cc-chip ' + clase, texto) : el('span', null, '—');
  const fecha = (titulo, campo, tabs, ancho) => ({titulo, ancho: ancho || 'minmax(140px, .8fr)', tabs,
    texto: c => fechaTexto(c[campo]), orden: c => fechaValor(c[campo])});
  const COLUMNAS = {
    numero: {titulo: 'N.º cotización', ancho: 'minmax(150px, 1fr)', tabs: ['registro','cliente','cajachica','transito','proveedor','oc','compras','atendido','cancelado'], texto: c => c['N° COTIZACION'] || c.key, celda: c => {
      const a = el('a', 'cc-codigo-link', c['N° COTIZACION'] || c.key); a.href = '#cot-' + c.id;
      a.addEventListener('click', e => { e.preventDefault(); verDetalle(c); }); return a;
    }},
    fecha: {titulo: 'Fecha', ancho: 'minmax(100px, .7fr)', tabs: ['registro','cliente','cancelado'], texto: c => fechaTexto(c.FECHA), orden: c => fechaValor(c.FECHA)},
    cliente: {titulo: 'Cliente', ancho: 'minmax(100px, .7fr)', tabs: ['registro','cliente','cajachica','transito','proveedor','oc','compras','atendido','cancelado'], texto: c => CLIENTES[c.familia] || c.CLIENTE || '—', celda: c => {
      const nombre = CLIENTES[c.familia];
      return el('span', nombre ? 'project-badge project-badge--' + c.familia.toLowerCase() : null, nombre || c.CLIENTE || '—');
    }},
    // Junto al cliente: cómo va el caso en la etapa de la pestaña.
    interaccion: {titulo: 'Tipo de atención', ancho: 'minmax(120px, .8fr)', tabs: ['atendido', 'compras'], texto: c => atencion(c) || '—'},
    pago: {titulo: 'Estado de pago', ancho: 'minmax(110px, .8fr)', tabs: ['cajachica','transito','proveedor','oc','atendido','compras'], texto: c => PAGO_CORTO[c.estado_pago] || c.estado_pago || '—',
           celda: c => c.estado_pago ? (() => { const s = el('span', 'cc-chip ' + (CHIP_PAGO[c.estado_pago] || ''), PAGO_CORTO[c.estado_pago] || c.estado_pago); s.title = c.estado_pago; return s; })() : el('span', null, '—')},
    operativo: {titulo: 'Estado operativo', ancho: 'minmax(140px, .9fr)', tabs: T_OPERACION, texto: c => c.estado_operativo || '—',
                celda: c => c.estado_operativo ? el('span', 'cc-chip ' + (CHIP_OPERATIVO[c.estado_operativo] || ''), c.estado_operativo) : el('span', null, '—')},
    inicioEjecucion: {titulo: 'Inicio de ejecución', ancho: 'minmax(155px, .9fr)', tabs: T_OPERACION, texto: c => fechaTexto(c.inicio_ejecucion), orden: c => fechaValor(c.inicio_ejecucion)},
    finEjecucion: {titulo: 'Fin de ejecución', ancho: 'minmax(155px, .9fr)', tabs: T_OPERACION, texto: c => fechaTexto(c.fin_ejecucion), orden: c => fechaValor(c.fin_ejecucion)},
    sustento: {titulo: 'Sustento', ancho: 'minmax(120px, .8fr)', tabs: [], texto: c => c._SUSTENTO_APROBADO ? 'Aprobado' : 'Por revisar',
               celda: c => chipTexto(c._SUSTENTO_APROBADO ? 'Aprobado' : 'Por revisar', c._SUSTENTO_APROBADO ? 'cn-a-caja' : 'cn-p-pendiente')},
    fotoDeposito: {titulo: 'Foto depósito', ancho: 'minmax(110px, .7fr)', tabs: ['proveedor', 'oc', 'atendido'], texto: c => fotosDeposito(c).length ? fotosDeposito(c).length + ' foto(s)' : '—',
                   celda: c => {
                     const fotos = fotosDeposito(c); if (!fotos.length) return el('span', null, '—');
                     const caja = el('span', 'cn-fotos-deposito');
                     fotos.forEach(f => { const a = el('a', 'cn-foto-deposito'); a.href = f.url; a.target = '_blank'; a.rel = 'noopener'; a.title = f.titulo; a.setAttribute('aria-label', 'Ver foto del depósito: ' + f.titulo); a.append(icono('fa-camera')); a.addEventListener('click', e => e.stopPropagation()); caja.append(a); });
                     return caja;
                   }},
    montoTransito: {titulo: 'Monto Tránsito', ancho: 'minmax(135px, .8fr)', num: true, tabs: ['transito'], texto: c => c['MONTO TRANSITO'] ? dinero(c['MONTO TRANSITO']) : '—', orden: c => Number(c['MONTO TRANSITO']) || 0,
                   celda: c => el('span', 'cc-num', c['MONTO TRANSITO'] ? dinero(c['MONTO TRANSITO']) : '—')},
    provision: {titulo: 'Provisión', ancho: 'minmax(110px, .7fr)', num: true, tabs: ['transito','oc','atendido'], texto: c => c.PROVISION ? dinero(c.PROVISION) : '—', orden: c => Number(c.PROVISION) || 0,
                celda: c => c.PROVISION ? el('strong', 'cc-num cn-provision-texto', dinero(c.PROVISION)) : el('span', null, '—')},
    estado: {titulo: 'Estado', ancho: 'minmax(130px, .9fr)', tabs: ['pendientes', 'compras', 'aprobados', 'proveedor', 'oc', 'atendido', 'cancelado', 'transito', 'cajachica', ...etapasCotizacion], texto: c => estadoTexto(c),
             celda: c => el('span', 'cc-chip ' + (COLOR_ESTADO[c.pestanas[0]] || ''), estadoTexto(c))},
    falta: {titulo: 'Qué falta', ancho: 'minmax(110px, .7fr)', tabs: [], texto: c => faltaWoSite(c) || '—', celda: c => chipTexto(faltaWoSite(c), 'cn-p-pendiente')},
    fechaAnulacion: fecha('Fecha de anulación', 'FECHA CANCELACION', ['cancelado']),
    motivoAnulacion: {titulo: 'Motivo de anulación', ancho: 'minmax(200px, 1.6fr)', tabs: ['cancelado'], texto: c => c['MOTIVO CANCELACION'] || '—', clase: 'cn-motivo'},
    site: {titulo: 'Nombre del site', ancho: 'minmax(150px, 1.1fr)', tabs: ['registro','cliente','cajachica','transito','proveedor','oc','compras','atendido','cancelado'], texto: c => c['NOMBRE SITE'] || '—'},
    // Varios WO: una línea con la cantidad (clic: lista); uno solo se ve tal cual.
    wo: {titulo: 'Número de Ticket', ancho: 'minmax(150px, .9fr)', tabs: ['registro','cliente','cajachica','transito','proveedor','oc','compras','atendido','cancelado'], texto: c => c['NUMERO WO'] || '—', celda: c => {
      const lista = listaWo(c['NUMERO WO']);
      if (lista.length < 2) return el('span', null, lista[0] || '—');
      const b = el('button', 'cn-depositos-resumen'); b.type = 'button';
      b.title = lista.join(', '); b.setAttribute('aria-label', 'Ver ' + lista.length + ' WO');
      b.append(el('span', null, lista.length + ' WO'), icono('fa-chevron-right'));
      b.addEventListener('click', e => { e.stopPropagation(); verWos(c, lista); });
      return b;
    }},
    motivo: {titulo: 'Descripción', ancho: 'minmax(200px, 1.8fr)', tabs: ['registro','cliente','cajachica','transito','proveedor','oc','compras','atendido','cancelado'], texto: c => c.MOTIVO || c.OBJETIVO || '—', clase: 'cn-motivo'},
    supervisor: {titulo: 'Supervisor', ancho: 'minmax(140px, 1fr)', tabs: ['registro','cliente','cajachica','transito','proveedor','oc','compras','atendido','cancelado'], texto: c => c.SUPERVISOR || '—'},
    gestor: {titulo: 'Solicitante', ancho: 'minmax(120px, .9fr)', tabs: [], texto: c => nombreDe(c['SOLICITADO POR'] || c.GESTOR) || '—'},
    cotizador: {titulo: 'Cotizador', ancho: 'minmax(130px, .9fr)', tabs: [], texto: c => nombreDe(c['COTIZADO POR']) || '—'},
    tipoGasto: {titulo: 'Tipo de gasto', ancho: 'minmax(120px, .8fr)', tabs: ['registro','cliente','aprobados','proveedor','oc','atendido','compras','cancelado'], texto: c => c['TIPO DE GASTO'] || '—'},
    envio: fecha('Fecha envío al cliente', 'FECHA ENVIO CLIENTE', ['registro','cliente'], 'minmax(165px, .9fr)'),
    dias: {titulo: 'Días esperando', ancho: 'minmax(130px, .7fr)', num: true, tabs: ['cliente'],
           texto: c => { const n = diasEsperando(c); return n === null ? '—' : n + (n === 1 ? ' día' : ' días'); }, orden: c => diasEsperando(c) ?? -1,
           celda: c => { const n = diasEsperando(c); return n === null ? el('span', null, '—')
             : el('span', 'cc-chip cn-sla cn-sla-' + (n >= 15 ? 'rojo' : n >= 7 ? 'ambar' : 'verde'), n + (n === 1 ? ' día' : ' días')); }},
    aprobacion: fecha('Fecha aprobación', 'FECHA APROBACION', ['cajachica','transito','proveedor','oc','compras','atendido']),
    // Ítems de la cotización: clic abre el detalle con la lista y sus montos.
    items: {titulo: 'Ítems', ancho: 'minmax(100px, .6fr)', tabs: [], orden: c => c.items.length,
            texto: c => c.items.length ? c.items.length + (c.items.length === 1 ? ' ítem' : ' ítems') : '—',
            celda: c => {
              if (!c.items.length) return el('span', null, '—');
              const b = el('button', 'cn-depositos-resumen'); b.type = 'button'; b.title = 'Ver los ítems de la cotización';
              b.append(el('span', null, c.items.length + (c.items.length === 1 ? ' ítem' : ' ítems')), icono('fa-chevron-right'));
              b.addEventListener('click', e => { e.stopPropagation(); verDetalle(c); });
              return b;
            }},
    monto: {titulo: 'Sub total + FEE', ancho: 'minmax(120px, .8fr)', num: true, tabs: ['registro','cliente','cajachica','transito','proveedor','oc','compras','atendido','cancelado'], texto: c => dinero(c.monto), orden: c => Number(c.monto) || 0,
            celda: c => el('strong', 'cc-num', dinero(c.monto))},
    // Depósitos de Caja Chica que citan esta cotización: uno se ve tal cual; varios, cantidad y acumulado (clic: lista).
    depositos: {titulo: 'Depósitos Caja Chica', ancho: 'minmax(170px, 1.1fr)', num: true, tabs: ['cajachica', 'transito'],
                texto: c => (c.depositos_cc || []).map(d => d.codigo + ' ' + dinero(d.monto)).join(' · ') || '—',
                orden: c => acumuladoCC(c),
                celda: c => {
                  const lista = c.depositos_cc || [];
                  if (!lista.length) return el('span', null, '—');
                  const b = el('button', 'cn-depositos-resumen'); b.type = 'button';
                  b.title = 'Ver depósitos de Caja Chica'; b.setAttribute('aria-label', 'Ver ' + lista.length + ' depósitos de Caja Chica');
                  b.append(el('span', null, lista.length === 1 ? lista[0].codigo : lista.length + ' depósitos'),
                    el('strong', 'cc-num', dinero(acumuladoCC(c))), icono('fa-chevron-right'));
                  b.addEventListener('click', e => { e.stopPropagation(); verDepositos(c); });
                  return b;
                }},
    fechaPago: fecha('Fecha de pago', 'FECHA PAGO', ['transito','oc','atendido'], 'minmax(125px, .7fr)'),
    pagadoPor: {titulo: 'Pagado por', ancho: 'minmax(140px, 1fr)', tabs: [], texto: c => c['PAGADO POR'] ? nombreDe(c['PAGADO POR']) : '—'},
    montoPagado: {titulo: 'Monto pagado', ancho: 'minmax(120px, .7fr)', num: true, tabs: ['transito','oc','atendido'], texto: c => c['MONTO PAGADO'] ? dinero(c['MONTO PAGADO']) : '—',
                  orden: c => Number(c['MONTO PAGADO']) || 0, celda: c => el('span', 'cc-num', c['MONTO PAGADO'] ? dinero(c['MONTO PAGADO']) : '—')},
    proveedor: {titulo: 'Proveedor', ancho: 'minmax(150px, 1fr)', tabs: ['oc','atendido'], texto: c => c['NOMBRE DE PROVEEDOR'] || '-'},
    facturaProveedor: {titulo: 'N.º de factura', ancho: 'minmax(155px, 1.1fr)', tabs: ['oc','atendido'],
                       texto: c => unicosFacturas(c, 'factura') || '-'},
    ocProveedor: {titulo: 'N.º OC', ancho: 'minmax(130px, .9fr)', tabs: ['oc','atendido'],
                  texto: c => unicosFacturas(c, 'oc') || '-'},
    subtotalProveedor: {titulo: 'Subtotal factura', ancho: 'minmax(135px, .8fr)', num: true, tabs: ['oc','atendido'],
                        texto: c => c['SUBTOTAL FACTURA PROVEEDOR'] !== '' && c['SUBTOTAL FACTURA PROVEEDOR'] != null
                          ? dinero(c['SUBTOTAL FACTURA PROVEEDOR']) : '-',
                        orden: c => Number(c['SUBTOTAL FACTURA PROVEEDOR']) || 0,
                        celda: c => el('span', 'cc-num', c['SUBTOTAL FACTURA PROVEEDOR'] !== '' && c['SUBTOTAL FACTURA PROVEEDOR'] != null
                          ? dinero(c['SUBTOTAL FACTURA PROVEEDOR']) : '-')},
    documentos: {titulo: 'Documentos proveedor', ancho: 'minmax(170px, 1fr)', tabs: ['oc','atendido'], texto: documentosTexto,
                 celda: c => chipTexto(documentosTexto(c), c.documentos_ok ? 'cn-a-caja' : 'cn-p-pendiente')},
  };
  // Orden general (se puede arrastrar); cada pestaña muestra solo las suyas.
  let columnas = Object.keys(COLUMNAS);
  const columnaVisible = id => {
    if (id === 'falta') return soloPendientes;
    const col = COLUMNAS[id]; if (!col) return false;
    if (MODULO === 'cotizaciones') {
      const baseTabs = tab === TAB_COTIZACIONES ? ['registro']
        : tab === TAB_APROBACION ? ['cliente']
        : tab === TAB_APROBADOS ? ['registro', 'cliente']
        : tab === 'cancelado' ? ['cancelado'] : [tab];
      return col.tabs.some(t => baseTabs.includes(t));
    }
    return col.tabs.includes(tab);
  };
  const columnasTab = () => columnas.filter(columnaVisible);
  function estadoTexto(c) {
    if (['cajachica', 'proveedor', 'transito', 'oc'].includes(c.pestanas[0])) {
      if (c.estado_pago === 'Pendiente Depósito') return 'Por pagar';
    }
    return c['ESTADO COTIZACION'] || 'Pdt. Cotización';
  }
  try {
    const guardadas = JSON.parse(localStorage.getItem('cn-columnas') || 'null');
    if (Array.isArray(guardadas) && guardadas.length === columnas.length && columnas.every(c => guardadas.includes(c))) columnas = guardadas;
  } catch (_) {}
  const guardarColumnas = () => { try { localStorage.setItem('cn-columnas', JSON.stringify(columnas)); } catch (_) {} };
  const plano = t => String(t).normalize('NFD').replace(/[̀-ͯ]/g, '').toLowerCase();

  function plantilla() {
    // Solo dos botones por fila: Entregables y Acciones (o Ver detalle).
    const maxBotones = 2;
    const anchoAcciones = maxBotones * 30 + (maxBotones - 1) * 6 + 16;
    const cols = columnasTab();
    const minimo = cols.reduce((s, c) => s + parseInt(COLUMNAS[c].ancho.slice(7), 10), 0) + 12 * cols.length + anchoAcciones + 28 + (puedeEliminar ? 52 : 0);
    $('cn-tabla').style.setProperty('--cc-min', minimo + 'px');
    return [...(puedeEliminar ? ['40px'] : []), anchoAcciones + 'px', ...cols.map(c => COLUMNAS[c].ancho)].join(' ');
  }

  function pintarEncabezado() {
    $('cn-tabla').style.setProperty('--cc-cols', plantilla());
    const cab = $('cn-encabezado');
    const activo = document.activeElement, foco = activo && cab.contains(activo) && activo.dataset.buscar
      ? {col: activo.dataset.buscar, ini: activo.selectionStart, fin: activo.selectionEnd} : null;
    cab.replaceChildren();
    if (puedeEliminar) {
      const celdaTodas = el('div', 'cc-th cc-th-nombre cc-acciones-cab cc-seleccion');
      const todas = Object.assign(el('input'), {type: 'checkbox', title: 'Seleccionar todas las visibles'});
      const visibles = base().map(c => c.key);
      todas.checked = visibles.length > 0 && visibles.every(k => seleccionadas.has(k));
      todas.addEventListener('change', () => { visibles.forEach(k => todas.checked ? seleccionadas.add(k) : seleccionadas.delete(k)); pintar(); });
      celdaTodas.append(todas);
      cab.append(celdaTodas);
    }
    cab.append(el('div', 'cc-th cc-th-nombre cc-acciones-cab cc-col-acciones', 'Acciones'));
    for (const id of columnasTab()) {
      const col = COLUMNAS[id], th = el('div', 'cc-th' + (col.num ? ' cc-th-num' : ''));
      const fila = el('div', 'cc-th-fila'); fila.draggable = true; fila.title = 'Arrastra para mover la columna';
      const sentido = orden?.col === id ? orden.dir : 0;
      const ordenar = el('button', 'cc-th-btn' + (sentido ? ' activo' : '')); ordenar.type = 'button';
      ordenar.append(icono(sentido === 1 ? 'fa-arrow-up-short-wide' : sentido === -1 ? 'fa-arrow-down-wide-short' : 'fa-sort'));
      ordenar.title = sentido === 1 ? 'De menor a mayor · clic: de mayor a menor' : sentido === -1 ? 'De mayor a menor · clic: quitar orden' : 'Ordenar de menor a mayor';
      ordenar.addEventListener('click', e => { e.stopPropagation(); orden = sentido === 1 ? {col: id, dir: -1} : sentido === -1 ? null : {col: id, dir: 1}; pintar(); });
      const filtrar = el('button', 'cc-th-btn' + (filtros[id] ? ' activo' : '')); filtrar.type = 'button';
      filtrar.append(icono('fa-filter')); filtrar.title = 'Filtrar ' + col.titulo;
      filtrar.addEventListener('click', e => { e.stopPropagation(); abrirFiltro(id, filtrar); });
      fila.append(el('span', 'cc-th-nombre', col.titulo), ordenar, filtrar);
      const buscar = el('input', 'cc-th-buscar'); buscar.dataset.buscar = id;
      Object.assign(buscar, {type: 'search', value: busquedas[id] || '', placeholder: 'Buscar…'});
      buscar.setAttribute('aria-label', 'Buscar en ' + col.titulo);
      buscar.addEventListener('input', () => { if (buscar.value.trim()) busquedas[id] = buscar.value; else delete busquedas[id]; pintar(); });
      th.append(fila, buscar);
      fila.addEventListener('dragstart', e => { e.dataTransfer.setData('text/plain', id); th.classList.add('arrastrando'); });
      th.addEventListener('dragover', e => { e.preventDefault(); const r = th.getBoundingClientRect(), antes = e.clientX < r.left + r.width / 2; th.classList.toggle('soltar-antes', antes); th.classList.toggle('soltar-despues', !antes); });
      th.addEventListener('dragleave', () => th.classList.remove('soltar-antes', 'soltar-despues'));
      th.addEventListener('drop', e => {
        e.preventDefault();
        const origen = e.dataTransfer.getData('text/plain');
        if (!COLUMNAS[origen] || origen === id) return pintarEncabezado();
        const antes = th.classList.contains('soltar-antes');
        columnas = columnas.filter(c => c !== origen);
        columnas.splice(columnas.indexOf(id) + (antes ? 0 : 1), 0, origen);
        guardarColumnas(); pintar();
      });
      cab.append(th);
    }
    if (foco) { const i = cab.querySelector('[data-buscar="' + foco.col + '"]'); if (i) { i.focus(); i.setSelectionRange(foco.ini, foco.fin); } }
  }

  // Filtro por columna: lista de valores de la pestaña, como en Excel.
  function abrirFiltro(id, boton) {
    const caja = $('cn-filtro');
    if (!caja.hidden && caja.dataset.col === id) { caja.hidden = true; return; }
    const col = COLUMNAS[id], valores = [...new Set(base(id).map(col.texto))].sort((a, b) => a.localeCompare(b, 'es', {numeric: true}));
    const marcados = new Set(filtros[id] || valores);
    caja.dataset.col = id; caja.replaceChildren();
    const buscar = Object.assign(el('input'), {type: 'search', placeholder: 'Buscar en ' + col.titulo.toLowerCase()});
    const lista = el('div', 'cc-filtro-valores');
    const usaArbol = !!(window.NucleusFiltroFecha && window.NucleusFiltroFecha.esColumnaFecha(valores));
    let elegidosDe;
    if (usaArbol) {
      const arbol = window.NucleusFiltroFecha.construir({valores, marcados, contenedor: lista, buscar, conTodos: true});
      elegidosDe = () => arbol.elegidos();
    } else {
      const todos = el('label', 'cc-todos'), todosCheck = Object.assign(el('input'), {type: 'checkbox'}); todos.append(todosCheck, 'Seleccionar todo');
      const checks = valores.map(v => { const l = el('label'), c = Object.assign(el('input'), {type: 'checkbox', value: v, checked: marcados.has(v)}); l.append(c, v || '(vacío)'); return l; });
      const sincronizar = () => { const v = checks.filter(l => !l.hidden); todosCheck.checked = v.length > 0 && v.every(l => l.firstChild.checked); };
      todosCheck.addEventListener('change', () => checks.filter(l => !l.hidden).forEach(l => { l.firstChild.checked = todosCheck.checked; }));
      checks.forEach(l => l.firstChild.addEventListener('change', sincronizar));
      buscar.addEventListener('input', () => { const t = plano(buscar.value.trim()); checks.forEach(l => { l.hidden = t && !plano(l.textContent).includes(t); }); sincronizar(); });
      lista.append(todos, ...checks);
      sincronizar();
      elegidosDe = () => checks.filter(l => l.firstChild.checked).map(l => l.firstChild.value);
    }
    const limpiar = el('button', 'cc-btn', 'Limpiar'), aplicar = el('button', 'cc-btn cc-ok', 'Aplicar');
    limpiar.type = aplicar.type = 'button';
    limpiar.addEventListener('click', () => { delete filtros[id]; caja.hidden = true; pintar(); });
    aplicar.addEventListener('click', () => {
      const elegidos = elegidosDe();
      if (elegidos.length === valores.length) delete filtros[id]; else filtros[id] = elegidos;
      caja.hidden = true; pintar();
    });
    const pie = el('div', 'cc-filtro-pie'); pie.append(limpiar, aplicar);
    caja.append(buscar, lista, pie); caja.hidden = false;
    const r = boton.getBoundingClientRect();
    caja.style.top = Math.min(r.bottom + 6, innerHeight - caja.offsetHeight - 8) + 'px';
    caja.style.left = Math.max(8, Math.min(r.left - 8, innerWidth - caja.offsetWidth - 8)) + 'px';
    buscar.focus();
  }
  document.addEventListener('click', e => { const c = $('cn-filtro'); if (!c.hidden && !c.contains(e.target)) c.hidden = true; });

  // Los casos anteriores a noviembre (jul–oct) se pueden ocultar desde la tuerca.
  const sinAntiguos = lista => ocultarAntiguos ? lista.filter(c => !c.anterior_noviembre) : lista;
  const delCliente = () => sinAntiguos(cotizaciones).filter(c => !cliente || c.familia === cliente);
  // Proveedor: casos con factura, OC y subtotal ya cargados (salen de la pestaña al completarse).
  const cargadoProveedor = c => usaDocumentos(c) && !!c.documentos_ok && !c.pestanas.includes('cancelado');
  function coincideFiltros(c, excepto) {
    const texto = plano($('cc-buscar').value.trim());
    if (texto && !plano([c['N° COTIZACION'], c.key, c['NOMBRE SITE'], c['NUMERO WO'], c.MOTIVO, c.SUPERVISOR].join(' ')).includes(texto)) return false;
    if (!Object.entries(filtros).every(([id, vals]) => id === excepto || vals.includes(COLUMNAS[id].texto(c)))) return false;
    if (!Object.entries(busquedas).every(([id, t]) => id === excepto || plano(COLUMNAS[id].texto(c)).includes(plano(t.trim())))) return false;
    return true;
  }
  // Cantidad y monto de una pestaña con los filtros activos (buscador, columnas, cliente, pendientes).
  function filasPestana(pestana) {
    return delCliente().filter(c => coincideFiltros(c)
      && (!soloPendientes || c.pestanas.includes('pendientes'))
      && (pestana === 'oc' && soloCargadas ? (cargadoProveedor(c) && enPestana(c, pestana)) : enPestana(c, pestana)));
  }
  function base(excepto) {
    const filas = delCliente().filter(c => (tab === 'oc' && soloCargadas
        ? (cargadoProveedor(c) && enPestana(c, tab)) : enPestana(c, tab))
      && (!soloPendientes || c.pestanas.includes('pendientes'))
      && coincideFiltros(c, excepto));
    const col = orden && columnaVisible(orden.col) ? COLUMNAS[orden.col] : null;
    filas.sort(col ? (a, b) => (col.orden ? col.orden(a) - col.orden(b)
      : String(col.texto(a)).localeCompare(String(col.texto(b)), 'es', {numeric: true, sensitivity: 'base'})) * orden.dir || b.id - a.id
      : (a, b) => fechaValor(b.FECHA) - fechaValor(a.FECHA) || b.id - a.id);
    return filas;
  }

  // ── Acciones (botones redondos) ──
  async function accion(c, nombre, extra = {}) {
    const aprobacion = nombre === 'conformar_aprobacion';
    let r;
    try {
      r = await fetch('/api/cotizacion/accion', {method: 'POST', headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({key: c.key, accion: nombre, ...extra})});
    } catch {
      throw Error(aprobacion ? 'No se recibió confirmación de la aprobación. Revisa el estado antes de reenviar.'
        : 'No se recibió confirmación del servidor. Revisa el estado antes de reenviar.');
    }
    const j = await r.json().catch(() => ({}));
    if (!r.ok || j.success !== true) {
      const detalle = j.error && j.error !== 'Error interno del servidor' ? j.error : '';
      throw Error(detalle || (aprobacion
        ? 'No se pudo confirmar la aprobación (HTTP ' + r.status + '). Revisa el estado antes de reenviar.'
        : 'No se pudo confirmar el cambio (HTTP ' + r.status + ').'));
    }
    const actualizado = await cargar().catch(() => false);
    if (!actualizado) avisar(aprobacion ? 'La aprobación se guardó. Actualiza la lista para ver el estado.'
      : 'El cambio se guardó. Actualiza la lista para verlo.');
    return j;
  }
  function pedirMotivo(titulo, subtitulo, okText, iconoNombre) {
    return new Promise(resolve => {
      const d = el('dialog', 'cc-motivo'), form = el('form', 'cc-motivo-form'); form.method = 'dialog';
      const cabeza = el('header', 'cc-motivo-cabeza'), marca = el('span', 'cc-motivo-icono'); marca.append(icono(iconoNombre));
      const textos = el('div'); textos.append(el('h3', null, titulo), el('p', null, subtitulo)); cabeza.append(marca, textos);
      const texto = Object.assign(el('textarea'), {rows: 3, maxLength: 300, placeholder: 'Escribe el motivo…'});
      const pie = el('nav', 'cc-motivo-pie');
      const cancelar = el('button', 'cc-motivo-cancelar', 'Cancelar'); cancelar.type = 'button';
      const ok = el('button', 'cc-motivo-ok'); ok.type = 'submit'; ok.value = 'ok'; ok.append(icono(iconoNombre), el('span', null, okText));
      pie.append(cancelar, ok);
      form.append(cabeza, el('span', 'cc-motivo-etiqueta', 'Motivo'), texto, pie); d.append(form);
      const validar = () => { ok.disabled = !texto.value.trim(); }; texto.addEventListener('input', validar); validar();
      cancelar.addEventListener('click', () => d.close(''));
      d.addEventListener('close', () => { resolve(d.returnValue === 'ok' ? texto.value.trim() : null); d.remove(); });
      document.body.append(d); d.showModal(); texto.focus();
    });
  }
  const conMotivo = (c, nombre, titulo, okText, iconoNombre) => async () => {
    const motivo = await pedirMotivo(titulo, (c['N° COTIZACION'] || c.key) + ' · ' + (c['NOMBRE SITE'] || ''), okText, iconoNombre);
    if (motivo === null) return;
    try { await accion(c, nombre, {motivo}); if (dialogo.open) dialogo.close(); } catch (e) { avisar(e.message); }
  };
  // ── Nueva cotización: datos a la izquierda, ítems a la derecha; guarda con el alta de Cotizaciones ──
  const TIPOS_ITEM = ['REEMBOLSABLE', 'LPU', 'GASTO COBRA'];
  const num = v => { const n = Number(String(v ?? '').replace(',', '.')); return Number.isFinite(n) ? n : 0; };
  function campo(form, etiqueta, control, clase) {
    const l = el('label', 'cc-pendiente-campo' + (clase ? ' ' + clase : ''));
    l.append(el('span', null, etiqueta), control); form.append(l); return control;
  }
  function filaItem(cuerpo, recalcular, item = {}) {
    const tr = el('tr');
    const tipo = el('select'); TIPOS_ITEM.forEach(t => tipo.add(new Option(t, t))); tipo.value = item.tipo || 'REEMBOLSABLE';
    const entrada = (v, cls, modo) => Object.assign(el('input', cls), {value: v ?? '', inputMode: modo || 'text'});
    const texto = entrada(item.texto, 'cn-item-texto'), und = entrada(item.und || 'UND', 'cn-item-und');
    const cant = entrada(item.cantidad || '1', 'cn-item-num', 'decimal'), vu = entrada(item.valor_unitario, 'cn-item-num', 'decimal');
    const fee = entrada(item.fee ?? (tipo.value === 'REEMBOLSABLE' ? '5' : '0'), 'cn-item-num', 'decimal');
    const total = el('td', 'cc-num cn-item-total');
    const quitar = el('button', 'cn-item-quitar', '×'); quitar.type = 'button'; quitar.title = 'Quitar ítem';
    quitar.addEventListener('click', () => { tr.remove(); recalcular(); });
    tipo.addEventListener('change', () => { fee.value = tipo.value === 'REEMBOLSABLE' ? '5' : '0'; recalcular(); });
    [cant, vu, fee].forEach(i => i.addEventListener('input', recalcular));
    const td = n => { const c = el('td'); c.append(n); return c; };
    const tdq = el('td'); tdq.append(quitar);
    tr.append(td(tipo), td(texto), td(und), td(cant), td(vu), td(fee), total, tdq);
    tr.leer = () => {
      const t = Math.round(num(cant.value) * num(vu.value) * (1 + num(fee.value) / 100) * 100) / 100;
      return {tipo: tipo.value, texto: texto.value.trim(), und: und.value.trim(), cantidad: cant.value.trim(),
              valor_unitario: vu.value.trim(), fee: fee.value.trim(), valor_total: t.toFixed(2), comentarios: ''};
    };
    tr.pintar = () => { total.textContent = dinero(tr.leer().valor_total); };
    cuerpo.append(tr); recalcular();
    return tr;
  }
  function nuevaCotizacion() {
    $('cc-solicitud-titulo').textContent = 'Nueva cotización';
    const acciones = $('cn-dialogo-acciones');
    acciones.querySelectorAll('.cn-redondo').forEach(b => b.remove());
    const form = el('form', 'cc-ficha vn-form'); form.noValidate = true;
    const h = el('h4', 'cc-ficha-titulo'); h.append(icono('fa-file-lines'), el('span', null, 'Datos')); form.append(h);
    const cliente = el('select'); Object.entries(CLIENTES).forEach(([v, t]) => cliente.add(new Option(t, v)));
    cliente.value = window._cnUltimoCliente || 'CLARO';
    campo(form, 'Cliente', cliente);
    const ahora = new Date(); ahora.setMinutes(ahora.getMinutes() - ahora.getTimezoneOffset());
    const fecha = campo(form, 'Fecha', Object.assign(el('input'), {type: 'datetime-local', value: ahora.toISOString().slice(0, 16)}));
    const lista = el('datalist'); lista.id = 'cn-supervisores';
    [...new Set(cotizaciones.map(c => c.SUPERVISOR).filter(Boolean))].sort().forEach(s => lista.append(new Option(s)));
    form.append(lista);
    const supervisor = campo(form, 'Supervisor', Object.assign(el('input'), {maxLength: 150})); supervisor.setAttribute('list', 'cn-supervisores');
    const site = campo(form, 'Nombre del site', Object.assign(el('input'), {maxLength: 150}));
    const wo = campo(form, 'N.º WO', Object.assign(el('input'), {maxLength: 100, placeholder: 'CM-AAAAMMDD-NNNNNNNN'}));
    const motivo = campo(form, 'Motivo', Object.assign(el('input'), {maxLength: 300}));
    const objetivo = campo(form, 'Objetivo', Object.assign(el('input'), {maxLength: 300}));
    const tipoGasto = el('select'); ['Refacturable', 'Gasto Cobra'].forEach(t => tipoGasto.add(new Option(t, t))); campo(form, 'Tipo de gasto', tipoGasto);
    const departamento = campo(form, 'Departamento', Object.assign(el('input'), {maxLength: 80}));
    form.append(el('p', 'cc-nota', 'El N.º de cotización se asigna solo al guardar.'));
    const derecha = el('section', 'cc-ficha cn-items');
    const t = el('h4', 'cc-ficha-titulo'); t.append(icono('fa-list-check'), el('span', null, 'Ítems de la cotización')); derecha.append(t);
    const tabla = el('table', 'cn-items-tabla cn-items-editar');
    const cab = el('tr'); ['Tipo', 'Descripción', 'Und', 'Cant.', 'V. unit.', 'FEE %', 'Total', ''].forEach(x => cab.append(el('th', null, x)));
    const cuerpo = el('tbody'); tabla.append(cab, cuerpo);
    const total = el('strong');
    const recalcular = () => {
      let suma = 0; [...cuerpo.children].forEach(tr => { if (tr.leer) { tr.pintar(); suma += num(tr.leer().valor_total); } });
      total.textContent = dinero(suma);
    };
    const agregar = el('button', 'cc-btn cn-agregar-item', '+ Agregar ítem'); agregar.type = 'button';
    agregar.addEventListener('click', () => filaItem(cuerpo, recalcular).querySelector('.cn-item-texto').focus());
    const pie = el('div', 'cn-total'); pie.append(el('span', null, 'Sub total + FEE'), total);
    const envoltura = el('div', 'cn-items-scroll'); envoltura.append(tabla);
    derecha.append(envoltura, agregar, pie);
    filaItem(cuerpo, recalcular);
    const error = el('p', 'cc-alerta'); error.hidden = true; form.append(error);
    const columnasDetalle = el('div', 'cc-validacion-columnas cn-nueva'); columnasDetalle.append(form, derecha);

    async function guardar(generarDespues) {
      error.hidden = true;
      const items = [...cuerpo.children].map(tr => tr.leer()).filter(i => i.texto || num(i.valor_unitario));
      if (items.some(i => !i.texto || !(num(i.valor_unitario) > 0) || !(num(i.cantidad) > 0))) throw Error('Cada ítem necesita descripción, cantidad y valor unitario.');
      if (generarDespues && !items.length) throw Error('Agrega al menos un ítem antes de generar.');
      if (!motivo.value.trim()) throw Error('Escribe el motivo.');
      const subtotal = items.reduce((s, i) => s + num(i.valor_total), 0);
      const datos = {CLIENTE: cliente.value, FECHA: fecha.value.replace('T', ' '), SUPERVISOR: supervisor.value.trim(),
        'NOMBRE SITE': site.value.trim(), 'NUMERO WO': wo.value.trim(), MOTIVO: motivo.value.trim(), OBJETIVO: objetivo.value.trim() || motivo.value.trim(),
        'TIPO DE GASTO': tipoGasto.value, DEPARTAMENTO: departamento.value.trim(), 'ESTADO COTIZACION': 'Pdt. Cotización',
        ITEMS_JSON: JSON.stringify(items), 'SUB TOTAL + FEE': subtotal > 0 ? subtotal.toFixed(2) : ''};
      const r = await fetch('/api/cot-new/agregar', {method: 'POST', headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({key: '', data: datos, numeracion_modo: 'automatico'})});
      const j = await r.json().catch(() => ({}));
      if (!r.ok || j.error) throw Error(j.error || 'No se pudo guardar la cotización.');
      window._cnUltimoCliente = cliente.value;
      if (generarDespues) await generarClave(j.key);
      dialogo.close();
      await cargar();
      avisar('Cotización ' + j.key + (generarDespues ? ' generada: pasó a Cliente.' : ' guardada en Registro.'));
    }
    const conError = fn => async () => { try { await fn(); } catch (e) { error.textContent = e.message; error.hidden = false; } };
    acciones.prepend(botonRedondo(['Guardar y generar (pasa a Cliente)', 'cn-verde', 'fa-paper-plane', conError(() => guardar(true))], 'cn-grande'));
    acciones.prepend(botonRedondo(['Guardar en Registro', 'cn-azul', 'fa-floppy-disk', conError(() => guardar(false))], 'cn-grande'));
    $('cc-solicitud-contenido').replaceChildren(columnasDetalle);
    if (!dialogo.open) dialogo.showModal();
    motivo.focus();
  }
  function camposConcepto(contenedor, tipoInicial = '', subtipoInicial = '') {
    const tipo = el('select'), subtipo = el('select');
    tipo.add(new Option('Selecciona el tipo', ''));
    (CN_CFG.tipos_concepto || []).forEach(t => tipo.add(new Option(t, t)));
    tipo.value = tipoInicial;
    const actualizar = valor => {
      const opciones = CN_CFG.subtipos_concepto?.[tipo.value] || [];
      subtipo.replaceChildren(new Option(tipo.value ? 'Selecciona el subtipo' : 'Elige primero el tipo', ''));
      opciones.forEach(s => subtipo.add(new Option(s, s)));
      subtipo.disabled = !opciones.length;
      subtipo.value = opciones.includes(valor) ? valor : '';
    };
    tipo.addEventListener('change', () => actualizar(''));
    actualizar(subtipoInicial);
    campo(contenedor, 'Tipo', tipo);
    campo(contenedor, 'Subtipo', subtipo);
    return {
      datos() {
        if (!tipo.value || !subtipo.value) throw Error('Selecciona el tipo y el subtipo de concepto.');
        return {'TIPO DE CONCEPTO': tipo.value, 'SUBTIPO DE CONCEPTO': subtipo.value};
      },
      cambio: () => tipo.value !== tipoInicial || subtipo.value !== subtipoInicial,
    };
  }

  // ── Nuevo registro (solicitud): proyecto FLM, site registrado, WO, tipo de gasto y de concepto ──
  const CN_CFG = JSON.parse(document.getElementById('cn-config')?.textContent || '{}');
  // Selector de varios valores (WO o site): chips y buscador en una sola caja, con lista desplegable.
  // buscar(texto) devuelve [{valor, detalle}] o un texto de aviso; Enter agrega lo escrito.
  function selectorChips({valores = [], buscar, placeholder, mayusculas = true, vacio, libre}) {
    const env = el('div', 'cn-buscador'), caja = el('div', 'cn-multi'), lista = el('div', 'cn-opciones'); lista.hidden = true;
    const input = Object.assign(el('input'), {type: 'text', placeholder, autocomplete: 'off'});
    const flecha = icono('fa-chevron-down'); flecha.classList.add('cn-multi-flecha');
    const elegidos = new Set(valores.map(v => String(v).trim()).filter(Boolean));
    caja.append(input, flecha); env.append(caja, lista);
    const normal = v => { v = String(v || '').trim().replace(/[,;]+$/, ''); return mayusculas ? v.toUpperCase() : v; };
    function pintar() {
      caja.querySelectorAll('.cn-chip').forEach(c => c.remove());
      for (const v of elegidos) {
        const c = el('span', 'cn-chip', v), x = el('button', null, '×'); x.type = 'button'; x.title = 'Quitar';
        x.addEventListener('click', e => { e.stopPropagation(); elegidos.delete(v); pintar(); env.dispatchEvent(new Event('cambio')); });
        c.append(x); caja.insertBefore(c, input);
      }
    }
    const agregar = v => { v = normal(v); if (v) elegidos.add(v); input.value = ''; pintar(); env.dispatchEvent(new Event('cambio')); abrir(); };
    let turno = 0;
    async function abrir() {
      const t = ++turno, texto = input.value.trim();
      const r = await buscar(texto);
      if (t !== turno) return;
      if (typeof r === 'string') { lista.replaceChildren(el('p', 'cc-nota', r)); lista.hidden = false; return; }
      const libres = r.filter(o => !elegidos.has(o.valor));
      // Valor escrito que no está en la lista: se ofrece agregarlo tal cual (p. ej. un WO que no está en Nucleus).
      const escrito = normal(texto);
      const nuevo = libre && escrito.length >= 2 && !elegidos.has(escrito) && !r.some(o => normal(o.valor) === escrito);
      lista.replaceChildren(...libres.slice(0, 20).map(o => {
        const b = el('button', 'cn-opcion'); b.type = 'button'; b.append(el('strong', null, o.valor));
        if (o.detalle) b.append(el('small', null, o.detalle));
        b.addEventListener('click', () => { agregar(o.valor); input.focus(); }); return b;
      }));
      if (nuevo) {
        const b = el('button', 'cn-opcion cn-opcion-nueva'); b.type = 'button';
        b.append(el('strong', null, '＋ Agregar ' + escrito), el('small', null, libre));
        b.addEventListener('click', () => { agregar(escrito); input.focus(); });
        lista.prepend(b);
      }
      if (!libres.length && !nuevo) lista.append(el('p', 'cc-nota', vacio ? vacio(texto) : 'Sin coincidencias. Escribe y presiona Enter para agregarlo.'));
      lista.hidden = false;
      // Si no hay espacio abajo dentro de la ventana, la lista se abre hacia arriba.
      const marco = (env.closest('#cc-solicitud-contenido') || document.body).getBoundingClientRect(), pos = caja.getBoundingClientRect();
      lista.classList.toggle('cn-arriba', pos.bottom + lista.offsetHeight + 8 > marco.bottom && pos.top - lista.offsetHeight > marco.top);
    }
    caja.addEventListener('click', () => input.focus());
    input.addEventListener('focus', abrir);
    input.addEventListener('input', () => { clearTimeout(input._t); input._t = setTimeout(abrir, input.value.trim() ? 250 : 0); });
    input.addEventListener('keydown', e => {
      if (e.key === 'Enter' || e.key === ',') { e.preventDefault(); agregar(input.value); }
      else if (e.key === 'Backspace' && !input.value && elegidos.size) { elegidos.delete([...elegidos].pop()); pintar(); }
      else if (e.key === 'Escape') { e.stopPropagation(); lista.hidden = true; }
    });
    const cerrar = e => { if (!env.isConnected) return document.removeEventListener('click', cerrar); if (!env.contains(e.target)) lista.hidden = true; };
    document.addEventListener('click', cerrar);
    pintar();
    env.valores = () => { if (input.value.trim()) agregar(input.value); return [...elegidos]; };
    env.limpiar = () => { elegidos.clear(); input.value = ''; pintar(); lista.hidden = true; };
    env.abrir = abrir; env.input = input;
    return env;
  }
  // WO registrados en un proyecto FLM (los del site primero; sin texto, los más recientes).
  async function buscarWosDe(proyecto, texto, delSite = []) {
    if (!proyecto) return 'Elige primero el proyecto.';
    let encontrados = [];
    if (texto.length !== 1) {
      const r = await fetch('/api/cot-new/wos?' + new URLSearchParams({proyecto, q: texto}));
      encontrados = (await r.json().catch(() => ({}))).wos || [];
    }
    const t = texto.toUpperCase();
    return [...new Set([...delSite, ...encontrados])].filter(w => !t || w.toUpperCase().includes(t)).map(w => ({valor: w}));
  }
  async function buscarSitesDe(proyecto, texto) {
    if (!proyecto) return 'Elige primero el proyecto.';
    const r = await fetch('/api/cot-new/sites?' + new URLSearchParams({proyecto, q: texto}));
    return ((await r.json().catch(() => ({}))).sites || []).map(s => ({valor: s.site, detalle: [s.codigo, s.distrito, s.provincia].filter(Boolean).join(' · '), site: s}));
  }
  function nuevoRegistro() {
    $('cc-solicitud-titulo').textContent = 'Nuevo registro · cotización';
    const acciones = $('cn-dialogo-acciones');
    acciones.querySelectorAll('.cn-redondo').forEach(b => b.remove());
    // Izquierda: proyecto, nombre de cliente, site (con sus datos) y WO.
    const izq = el('form', 'cc-ficha vn-form cn-registro'); izq.noValidate = true;
    const h = el('h4', 'cc-ficha-titulo'); h.append(icono('fa-location-dot'), el('span', null, 'Proyecto y site')); izq.append(h);
    const proyecto = el('select');
    const proyectosCfg = CN_CFG.proyectos || [];
    proyecto.add(new Option(proyectosCfg.length ? 'Selecciona el proyecto' : 'Sin proyectos asignados', ''));
    proyectosCfg.forEach(p => proyecto.add(new Option(p, p)));
    proyecto.value = JSON.parse(document.getElementById('cn-proyecto-inicial')?.textContent || '""');
    campo(izq, 'Proyecto', proyecto);
    const nombreCliente = el('select');
    const pintarNombresCliente = () => {
      const familia = proyecto.value.replace('FLM - ', '');
      nombreCliente.replaceChildren(new Option(proyecto.value ? 'Selecciona el nombre del cliente' : 'Elige primero el proyecto', ''));
      (CN_CFG.nombres_cliente?.[familia] || []).forEach(n => nombreCliente.add(new Option(n, n)));
      nombreCliente.disabled = !proyecto.value;
    };
    pintarNombresCliente();
    campo(izq, 'Nombre de cliente', nombreCliente);
    const buscarSite = Object.assign(el('input'), {type: 'text', placeholder: 'Escribe el nombre o código del site', autocomplete: 'off'});
    const listaSites = el('div', 'cn-opciones'); listaSites.hidden = true;
    const envSite = el('div', 'cn-buscador'); envSite.append(buscarSite, listaSites);
    campo(izq, 'Nombre del site (registrados en el proyecto)', envSite, 'cn-ancho');
    const auto = el('div', 'cn-auto');
    const dato = t => { const d = el('div'); const v = el('strong', null, '—'); d.append(el('small', null, t), v); auto.append(d); return v; };
    const vCodigo = dato('Código'), vDistrito = dato('Distrito'), vProvincia = dato('Provincia'), vRegion = dato('Región');
    izq.append(auto, el('p', 'cc-nota', 'Código, distrito, provincia y región se llenan solos al elegir el site.'));
    let sitesWo = [];
    const selWo = selectorChips({placeholder: 'Agregar WO…', buscar: texto => buscarWosDe(proyecto.value, texto, sitesWo), libre: 'No está en Nucleus: se agrega igual',
      vacio: t => t.length >= 2 ? 'No hay WO con "' + t.toUpperCase() + '" en ' + proyecto.value + '. Si es correcto, presiona Enter.' : 'Escribe el WO y presiona Enter.'});
    campo(izq, 'N.º WO (puedes elegir varios)', selWo, 'cn-ancho');
    // Derecha: clasificación y justificación.
    const der = el('section', 'cc-ficha');
    const h2 = el('h4', 'cc-ficha-titulo'); h2.append(icono('fa-tag'), el('span', null, 'Clasificación')); der.append(h2);
    const gasto = el('div', 'cn-segmento'); let tipoGasto = 'Gasto Cobra';
    ['Gasto Cobra', 'Refacturable'].forEach(t => {
      const b = el('button', t === tipoGasto ? 'activo' : '', t); b.type = 'button';
      b.addEventListener('click', () => { tipoGasto = t; gasto.querySelectorAll('button').forEach(x => x.classList.toggle('activo', x === b)); });
      gasto.append(b);
    });
    const lGasto = el('label', 'cc-pendiente-campo'); lGasto.append(el('span', null, 'Tipo de gasto'), gasto); der.append(lGasto);
    const concepto = camposConcepto(der);
    const solicitante = el('select');
    solicitante.setAttribute('aria-label', 'Solicitante');
    solicitante.add(new Option('Selecciona el solicitante', ''));
    (CN_CFG.solicitantes || []).forEach(([valor, nombre]) => solicitante.add(new Option(nombre, valor)));
    campo(der, 'Solicitante', solicitante);
    const justificacion = campo(der, 'Justificación de la solicitud', Object.assign(el('textarea'), {rows: 4, maxLength: 500}));
    const error = el('p', 'cc-alerta'); error.hidden = true; der.append(error);

    let siteElegido = null, buscaSite = 0;
    const limpiarSite = () => {
      siteElegido = null; vCodigo.textContent = vDistrito.textContent = vProvincia.textContent = vRegion.textContent = '—';
      sitesWo = [];
    };
    proyecto.addEventListener('change', () => {
      buscaSite++; clearTimeout(buscarSite._t);
      limpiarSite(); selWo.limpiar(); listaSites.hidden = true;
      pintarNombresCliente();
      if (buscarSite.value.trim()) cargarSites();
    });
    // La lista de sites sale al tocar el campo (sin escribir) y se filtra al escribir.
    buscarSite.addEventListener('focus', () => { if (!siteElegido) cargarSites(); });
    buscarSite.addEventListener('input', () => { limpiarSite(); cargarSites(); });
    function cargarSites() {
      const turno = ++buscaSite;
      clearTimeout(buscarSite._t);
      if (!proyecto.value && !buscarSite.value.trim()) { listaSites.hidden = true; return; }
      buscarSite._t = setTimeout(async () => {
        const r = await fetch('/api/cot-new/sites?' + new URLSearchParams({proyecto: proyecto.value, q: buscarSite.value.trim()}));
        const j = await r.json().catch(() => ({}));
        if (turno !== buscaSite) return;
        listaSites.replaceChildren(...(j.sites || []).map(s => {
          const b = el('button', 'cn-opcion'); b.type = 'button';
          b.append(el('strong', null, s.nombre || s.site), el('small', null, [s.codigo, s.proyecto, s.distrito, s.provincia].filter(Boolean).join(' · ')));
          b.addEventListener('click', () => elegirSite(s));
          return b;
        }));
        if (!(j.sites || []).length) listaSites.append(el('p', 'cc-nota', 'No se encontraron sites con ese nombre o código.'));
        listaSites.hidden = false;
      }, buscarSite.value.trim() ? 250 : 0);
    }
    async function elegirSite(s) {
      if (!proyecto.value) { proyecto.value = s.proyecto; pintarNombresCliente(); }
      buscaSite++; clearTimeout(buscarSite._t);
      siteElegido = s; buscarSite.value = s.site; listaSites.hidden = true;
      vCodigo.textContent = s.codigo || '—'; vDistrito.textContent = s.distrito || '—'; vProvincia.textContent = s.provincia || '—'; vRegion.textContent = s.region || '—';
      const r = await fetch('/api/cot-new/wos?' + new URLSearchParams({proyecto: proyecto.value, codigo: s.codigo, nombre: s.nombre}));
      sitesWo = (await r.json().catch(() => ({}))).wos || [];
      selWo.input.focus();
    }
    const guardarBorrador = el('button', 'cn-nuevo-registro', 'Guardar borrador');
    const continuarItems = el('button', 'cn-nuevo-registro', 'Continuar a ítems');
    guardarBorrador.type = continuarItems.type = 'button';
    const guardarRegistro = async continuar => {
      error.hidden = true;
      guardarBorrador.disabled = continuarItems.disabled = true;
      try {
        const wos = selWo.valores();
        if (!proyecto.value) throw Error('Elige el proyecto.');
        if (!nombreCliente.value) throw Error('Elige el nombre del cliente.');
        if (!siteElegido) throw Error('Elige el site de la lista.');
        const clasificacion = concepto.datos();
        if (!solicitante.value) throw Error('Elige el solicitante.');
        if (!justificacion.value.trim()) throw Error('Escribe la justificación de la solicitud.');
        const familia = proyecto.value.replace('FLM - ', '');
        const ahora = new Date(); ahora.setMinutes(ahora.getMinutes() - ahora.getTimezoneOffset());
        const datos = {CLIENTE: familia, 'PROYECTO FLM': proyecto.value, FECHA: ahora.toISOString().slice(0, 16).replace('T', ' '),
          'NOMBRE CLIENTE': nombreCliente.value,
          'NOMBRE SITE': siteElegido.site, 'CODIGO SITE': siteElegido.codigo, DISTRITO: siteElegido.distrito, PROVINCIA: siteElegido.provincia,
          REGION: siteElegido.region, DEPARTAMENTO: siteElegido.region, 'NUMERO WO': wos.join(', '),
          'TIPO DE GASTO': tipoGasto, ...clasificacion, 'TIPO DE COTIZACION': clasificacion['TIPO DE CONCEPTO'],
          'SOLICITADO POR': solicitante.value,
          MOTIVO: justificacion.value.trim(), OBJETIVO: justificacion.value.trim(), 'ESTADO COTIZACION': 'Pdt. Cotización',
          ITEMS_JSON: '[]', 'SUB TOTAL + FEE': ''};
        const r = await fetch('/api/cot-new/agregar', {method: 'POST', headers: {'Content-Type': 'application/json'},
          body: JSON.stringify({key: '', data: datos, numeracion_modo: 'automatico'})});
        const j = await r.json().catch(() => ({}));
        if (!r.ok || j.error) throw Error(j.error || 'No se pudo guardar el borrador.');
        seleccionarPestana(TAB_COTIZACIONES);
        if (continuar) {
          editorCotizacion({...datos, key: j.key, 'N° COTIZACION': j.key, familia, pestanas: ['registro'], items: [],
            concepto_tipo: clasificacion['TIPO DE CONCEPTO'], concepto_subtipo: clasificacion['SUBTIPO DE CONCEPTO']});
          await cargar();
        } else {
          dialogo.close();
          await cargar();
          avisar('Borrador ' + j.key + ' guardado.');
        }
      } catch (e) { error.textContent = e.message; error.hidden = false; }
      finally { guardarBorrador.disabled = continuarItems.disabled = false; }
    };
    guardarBorrador.addEventListener('click', () => guardarRegistro(false));
    continuarItems.addEventListener('click', () => guardarRegistro(true));
    const pie = el('div', 'cn-registro-pie');
    pie.append(guardarBorrador, continuarItems);
    der.append(pie);
    // Las listas de sugerencias se cierran al hacer clic fuera de su buscador.
    izq.addEventListener('click', e => {
      if (!envSite.contains(e.target)) listaSites.hidden = true;
    });
    const cols = el('div', 'cc-validacion-columnas cn-registro-cols'); cols.append(izq, der);
    $('cc-solicitud-contenido').replaceChildren(cols);
    if (!dialogo.open) dialogo.showModal();
    proyecto.focus();
  }
  // Generar: descarga el PDF (queda como generada) y la cotización pasa a Cliente.
  async function generarClave(key) {
    const r = await fetch('/api/cot-new/generar', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({key})});
    if (!r.ok) throw Error((await r.json().catch(() => ({}))).error || 'No se pudo generar el PDF.');
    descargar(await r.blob(), key + '.pdf');
    const a = await fetch('/api/cotizacion/accion', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({key, accion: 'generar'})});
    const j = await a.json().catch(() => ({}));
    if (!a.ok || j.success === false) throw Error(j.error || 'Se generó el PDF, pero no pasó a Cliente.');
  }
  async function generarCotizacion(c) {
    if (!(c.items || []).length) { avisar('Agrega ítems a la cotización antes de generarla.'); return; }
    const ok = await (window.nucleusConfirm ? window.nucleusConfirm('Se descargará el PDF de ' + (c['N° COTIZACION'] || c.key) + ' por ' + dinero(c.monto) + ' y pasará a Cliente.',
      'Generar cotización', {okText: 'Generar', circular: true}) : confirm('¿Generar la cotización?'));
    if (!ok) return;
    try { await generarClave(c.key); if (dialogo.open) dialogo.close(); await cargar(); } catch (e) { avisar(e.message); }
  }
  // ── Generar cotización: detalle a la izquierda; ítems, FEE único y total a la derecha ──
  function editorCotizacion(c) {
    const izquierda = el('div', 'cc-validacion-izquierda');
    izquierda.append(ficha('fa-file-lines', 'Detalle', [['Fecha', fechaTexto(c.FECHA)], ['Cliente', CLIENTES[c.familia] || c.CLIENTE],
      ['Nombre de cliente', c['NOMBRE CLIENTE']], ['Tipo', c.concepto_tipo], ['Subtipo', c.concepto_subtipo],
      ['Tipo de gasto', c['TIPO DE GASTO']], ['Cotizador', nombreDe(c['COTIZADO POR'])], ['Solicitante', nombreDe(c['SOLICITADO POR'] || c.GESTOR)]]));
    const textos = el('form', 'cc-ficha cn-editor-textos'); textos.noValidate = true;
    const ht = el('h4', 'cc-ficha-titulo'); ht.append(icono('fa-pen-to-square'), el('span', null, 'Datos de la cotización')); textos.append(ht);
    const proyectoFlm = c['PROYECTO FLM'] || (c.familia ? 'FLM - ' + c.familia : '');
    const partes = v => String(v || '').split(/\s*[,;]\s*/).filter(Boolean);
    // La lista de cotizaciones ya entrega el nombre homologado.
    const supervisor = el('select'); supervisor.add(new Option('Selecciona el supervisor', ''));
    const lista = [...((CN_CFG.supervisores_cliente || {})[c.familia] || []), ...(CN_CFG.supervisores || [])];
    lista.forEach(n => supervisor.add(new Option(n, n)));
    const actual = String(c.SUPERVISOR || '').trim();
    if (actual && !lista.includes(actual)) supervisor.add(new Option(actual, actual));
    supervisor.value = actual;
    campo(textos, 'Supervisor', supervisor);
    const selWo = selectorChips({valores: partes(c['NUMERO WO']), placeholder: 'Agregar otro WO…', buscar: t => buscarWosDe(proyectoFlm, t), libre: 'No está en Nucleus: se agrega igual'});
    campo(textos, 'N.º WO', selWo);
    const selSite = selectorChips({valores: c['NOMBRE SITE'] ? [c['NOMBRE SITE']] : [], placeholder: 'Agregar otro site…', mayusculas: false,
      buscar: t => buscarSitesDe(proyectoFlm, t)});
    campo(textos, 'Nombre del site', selSite);
    const concepto = camposConcepto(textos, c.concepto_tipo, c.concepto_subtipo);
    const area = (v, filas) => Object.assign(el('textarea'), {value: v || '', rows: filas, maxLength: 300});
    const textoSolicitud = [...new Set([c.OBJETIVO, c.MOTIVO].map(v => String(v || '').trim()).filter(Boolean))].join('\n\n');
    const motivo = campo(textos, 'Motivo de la cotización', area(textoSolicitud, 2));
    motivo.maxLength = 600;
    motivo.parentElement.classList.add('cn-editor-motivo');
    izquierda.append(textos);

    const derecha = el('section', 'cc-ficha cn-items');
    const cabeza = el('div', 'cn-editor-cabeza'), t = el('h4', 'cc-ficha-titulo'); t.append(icono('fa-list-check'), el('span', null, 'Ítems'));
    const feeInicial = (c.items || []).map(i => i.fee).find(f => f !== undefined && f !== '') ?? '5';
    const fee = Object.assign(el('input', 'cn-item-num'), {value: String(feeInicial).replace('%', ''), inputMode: 'decimal'});
    const feeCaja = el('label', 'cn-editor-fee'); feeCaja.append(el('span', null, 'FEE %'), fee);
    cabeza.append(t, feeCaja);
    const tabla = el('table', 'cn-items-tabla cn-items-editar');
    const cab = el('tr'); ['#', 'Tipo', 'Descripción', 'Und', 'Cant.', 'V. unit. inicial', '% Terc.', 'V. tercerizado', 'V. unit. final', 'Valor final', 'Comentarios', ''].forEach(x => cab.append(el('th', null, x)));
    const cuerpo = el('tbody'), pieTabla = el('tfoot'), filaPie = el('tr');
    const totVu = el('td', 'cc-num cn-pie-vu'), totFee = el('td', 'cc-num cn-pie-total');
    const etiquetaPie = el('td', 'cn-pie-etiqueta', 'Sub total · Sub total + FEE'); etiquetaPie.colSpan = 8;
    const espacioPie = el('td'); espacioPie.colSpan = 2;
    filaPie.append(etiquetaPie, totVu, totFee, espacioPie); pieTabla.append(filaPie);
    tabla.append(cab, cuerpo, pieTabla);
    const sub = el('span'), feeMonto = el('span'), feeTexto = el('span', 'cc-nota'), total = el('strong');
    function fila(item = {}) {
      const tr = el('tr'), n = el('td', 'cn-item-n');
      const tipo = el('select'); TIPOS_ITEM.forEach(x => tipo.add(new Option(x, x))); tipo.value = TIPOS_ITEM.includes(item.tipo) ? item.tipo : 'REEMBOLSABLE';
      const entrada = (v, cls, modo) => Object.assign(el('input', cls), {value: v ?? '', inputMode: modo || 'text'});
      const texto = entrada(item.texto || item.descripcion, 'cn-item-texto'), und = entrada(item.und || 'UND', 'cn-item-und');
      const cant = entrada(item.cantidad || '1', 'cn-item-num', 'decimal'), vu = entrada(item.valor_unitario, 'cn-item-num', 'decimal');
      const pct = entrada(item.tercerizado ?? (item.valor_unitario ? '0' : '20'), 'cn-item-num cn-item-pct', 'decimal');
      const comentarios = entrada(item.comentarios, 'cn-item-comentarios');
      const vTerc = el('td', 'cc-num cn-item-calc'), vFinal = el('td', 'cc-num cn-item-calc'), tot = el('td', 'cc-num cn-item-total');
      const quitar = el('button', 'cn-item-quitar'); quitar.type = 'button'; quitar.title = 'Quitar ítem'; quitar.append(icono('fa-trash-can'));
      quitar.addEventListener('click', () => { tr.remove(); recalcular(); });
      [cant, vu, pct].forEach(i => i.addEventListener('input', recalcular));
      const td = x => { const d = el('td'); d.append(x); return d; };
      tr.append(n, td(tipo), td(texto), td(und), td(cant), td(vu), td(pct), vTerc, vFinal, tot, td(comentarios), td(quitar));
      // V. tercerizado = V. unit. × %; V. unit. final = V. unit. + V. tercerizado; Valor final = V. unit. final × cantidad.
      tr.leer = () => {
        const terc = Math.round(num(vu.value) * num(pct.value)) / 100, final = Math.round((num(vu.value) + terc) * 100) / 100;
        const base = Math.round(num(cant.value) * final * 100) / 100, f = num(fee.value);
        return {base, terc, final, item: {tipo: tipo.value, texto: texto.value.trim(), und: und.value.trim(), cantidad: cant.value.trim(), valor_unitario: vu.value.trim(),
          tercerizado: String(num(pct.value)), valor_tercerizado: terc.toFixed(2), valor_unitario_final: final.toFixed(2), valor_final: base.toFixed(2),
          fee: String(f), valor_total: (Math.round(base * (1 + f / 100) * 100) / 100).toFixed(2), comentarios: comentarios.value.trim()}};
      };
      tr.pintar = i => { const l = tr.leer(); n.textContent = i + 1; comentarios.setAttribute('aria-label', 'Comentarios del ítem ' + (i + 1)); vTerc.textContent = dinero(l.terc); vFinal.textContent = dinero(l.final); tot.textContent = dinero(l.base); };
      cuerpo.append(tr); return tr;
    }
    function recalcular() {
      let s = 0; [...cuerpo.children].forEach((tr, i) => { tr.pintar(i); s += tr.leer().base; });
      const f = num(fee.value), m = Math.round(s * f) / 100;
      totVu.textContent = dinero(s); totFee.textContent = dinero(s + m);
      sub.textContent = dinero(s); feeTexto.textContent = 'FEE ' + f + '%'; feeMonto.textContent = dinero(m); total.textContent = dinero(s + m);
      t.lastChild.textContent = 'Ítems (' + cuerpo.children.length + ')';
    }
    fee.addEventListener('input', recalcular);
    (c.items || []).forEach(i => fila(i)); if (!cuerpo.children.length) fila();
    const agregar = el('button', 'cc-btn cn-agregar-item'); agregar.type = 'button'; agregar.append(icono('fa-plus'), el('span', null, ' Agregar ítem'));
    agregar.addEventListener('click', () => { fila().querySelector('.cn-item-texto').focus(); recalcular(); });
    const resumen = el('div', 'cn-resumen');
    const linea = (a, b) => { const d = el('div'); d.append(a, b); return d; };
    resumen.append(linea(el('span', 'cc-nota', 'Sub total'), sub), linea(feeTexto, feeMonto));
    const pie = el('div', 'cn-total'); pie.append(el('span', null, 'Sub total + FEE'), total);
    const envoltura = el('div', 'cn-items-scroll'); envoltura.append(tabla);
    // Condiciones: vienen llenas y se pueden cambiar; salen en el PDF debajo de los ítems.
    const condiciones = el('div', 'cn-condiciones');
    const hc = el('h4', 'cc-ficha-titulo'); hc.append(icono('fa-file-contract'), el('span', null, 'Condiciones (salen en el PDF)'));
    const condicion = (titulo, valor) => { const a = Object.assign(el('textarea'), {value: valor, rows: 2, maxLength: 500}); a.setAttribute('aria-label', titulo);
      const l = el('label', 'cn-condicion'); l.append(el('span', null, titulo), a); condiciones.append(l); return a; };
    condiciones.append(hc);
    const cTiempo = condicion('Tiempo de entrega', c['TIEMPO DE ENTREGA'] || 'Por definir (posterior a la validación del presente presupuesto)');
    const cLugar = condicion('Lugar de entrega', c['LUGAR DE ENTREGA'] || (c['NOMBRE SITE'] || c.SITE || ''));
    const cValidez = condicion('Validez de la oferta', c['VALIDEZ DE LA OFERTA'] || '2 días calendario');
    const cGenerales = condicion('Condiciones generales', c['CONDICIONES GENERALES'] || 'Después de OC');
    const error = errorCaja();
    derecha.append(cabeza, envoltura, agregar, resumen, pie, condiciones, error);
    recalcular();

    async function guardar(requiereItems = true) {
      const leidos = [...cuerpo.children].map(tr => tr.leer().item).filter(i => i.texto || num(i.valor_unitario));
      if (leidos.some(i => !i.texto || !(num(i.valor_unitario) > 0) || !(num(i.cantidad) > 0))) throw Error('Cada ítem necesita descripción, cantidad y valor unitario.');
      if (!leidos.length && requiereItems) throw Error('Agrega al menos un ítem.');
      if (!motivo.value.trim()) throw Error('Escribe el motivo.');
      const s = leidos.reduce((a, i) => a + num(i.valor_total), 0);
      const r = await fetch('/api/cot-new/guardar', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({key: c.key,
        data: {MOTIVO: motivo.value.trim(), OBJETIVO: motivo.value.trim(), SUPERVISOR: supervisor.value,
          ...(concepto.cambio() ? concepto.datos() : {}),
          'NUMERO WO': selWo.valores().join(', '), 'NOMBRE SITE': selSite.valores().join(', '), ITEMS_JSON: JSON.stringify(leidos), 'SUB TOTAL + FEE': s.toFixed(2),
          'TIEMPO DE ENTREGA': cTiempo.value.trim(), 'LUGAR DE ENTREGA': cLugar.value.trim(), 'VALIDEZ DE LA OFERTA': cValidez.value.trim(), 'CONDICIONES GENERALES': cGenerales.value.trim()}})});
      const j = await r.json().catch(() => ({}));
      if (!r.ok || j.error || j.success === false) throw Error(j.error || 'No se pudo guardar la cotización.');
      return s;
    }
    const guardarSolo = async () => { await guardar(c.pestanas[0] === 'cliente'); await cargar(); avisar('Cotización guardada.'); };
    const enCliente = c.pestanas[0] === 'cliente';
    const generar = async () => {
      const s = await guardar();
      const ok = await (window.nucleusConfirm ? window.nucleusConfirm('Se descargará el PDF de ' + (c['N° COTIZACION'] || c.key) + ' por ' + dinero(s) + (enCliente ? ' con los cambios. Seguirá en aprobación.' : ' y quedará en aprobación.'),
        'Generar cotización', {okText: 'Generar', circular: true}) : confirm('¿Generar la cotización?'));
      if (!ok) { await cargar(); return; }
      await generarClave(c.key); dialogo.close(); seleccionarPestana(TAB_APROBACION); await cargar();
    };
    ventana((c['N° COTIZACION'] || c.key) + ' · ' + (CLIENTES[c.familia] || c.CLIENTE || ''), izquierda, derecha, [
      [enCliente ? 'Guardar cambios' : 'Guardar borrador', 'cn-neutro', 'fa-floppy-disk', conErrorEn(error, guardarSolo)],
      [enCliente ? 'Guardar y volver a generar el PDF' : 'Generar cotización', 'cn-verde', 'fa-paper-plane', conErrorEn(error, generar)]]);
    $('cc-solicitud-contenido').firstChild.classList.add('cn-editor');
  }
  // ── Pago: foto del pago; la fecha y hora se graban solas. Sale de Caja chica (ya está en Operaciones); si es Tránsito, pasa a Tránsito ──
  // Proveedor: antes de Factura y OC se carga el voucher de depósito, igual que Caja chica.
  function pagar(c) {
    const izquierda = fichasDetalle(c);
    const derecha = el('div', 'cc-validacion-derecha cn-columna-archivos');
    const caja = el('section', 'cc-ficha cn-aprobacion');
    const esProveedor = atencion(c) === 'Proveedor';
    const h = el('h4', 'cc-ficha-titulo'); h.append(icono('fa-money-bill-wave'), el('span', null, esProveedor ? 'Voucher de depósito' : 'Pago')); caja.append(h);
    const esTransito = atencion(c) === 'Tránsito', aPagar = esTransito ? (num(c['MONTO TRANSITO']) || num(c.monto)) : num(c.monto);
    // El monto se escribe según la captura del depósito; el total solo es referencia.
    const montoPagado = Object.assign(el('input'), {type: 'text', inputMode: 'decimal', placeholder: aPagar ? aPagar.toFixed(2) : '0.00', value: ''});
    montoPagado.setAttribute('aria-label', 'Monto pagado (S/)');
    const monto = el('label', 'cn-total cn-monto-pago');
    monto.append(el('span', null, 'Monto pagado (S/)'), montoPagado);
    // Capturas del depósito: se pueden adjuntar todas las fotos que hagan falta.
    const fotosPago = zonaArchivoMultiple(esProveedor ? 'Vouchers de depósito' : 'Capturas del depósito', 'Haz clic para elegir una o más fotos (o arrástralas / pégalas con Ctrl+V)', 'image/png,image/jpeg,image/webp');
    const pegar = e => { if (dialogo.open && fotosPago.isConnected) fotosPago.usar(e.clipboardData?.files); };
    document.addEventListener('paste', pegar);
    dialogo.addEventListener('close', () => document.removeEventListener('paste', pegar), {once: true});
    const tras = atencion(c) === 'Tránsito' ? ' y pasa a Tránsito hasta encontrar proveedor' : '';
    caja.append(monto);
    caja.append(el('p', 'cc-nota', 'Sub total + FEE: ' + dinero(aPagar) + '. Escribe el monto que realmente se pagó según la captura.'), fotosPago, el('p', 'cc-nota', esProveedor
      ? 'La fecha y hora del depósito se registran solas al confirmar. El caso pasará a la pestaña OC para completar Factura, OC, total y adjuntos.'
      : 'La fecha y hora del pago se registran solas al confirmar. Sale de Caja chica' + (esTransito ? tras + '.' : ' y pasa a Atendido.')));
    const error = errorCaja(); caja.append(error);
    derecha.append(fichaItems(c), caja);
    ventana((esProveedor ? 'Voucher de depósito' : 'Registrar pago') + ' · ' + (c['N° COTIZACION'] || c.key), izquierda, derecha, [accionEntregables(c), [esProveedor ? 'Confirmar depósito' : 'Confirmar pago', 'cn-verde', 'fa-check', conErrorEn(error, async () => {
      if (!fotosPago.archivos.length) throw Error('Adjunta la captura del depósito.');
      const montoTexto = montoPagado.value.trim();
      if (!montoTexto || !(num(montoTexto) > 0)) throw Error('Escribe el monto pagado.');
      const urls = [];
      for (const item of fotosPago.archivos) urls.push((await subir('/api/cotizacion/subir_pago', c.key, item.archivo)).url);
      const r = await fetch('/api/cot-new/pagar', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({key: c.key, foto: urls[0], fotos: urls, monto: montoTexto})});
      const j = await r.json().catch(() => ({}));
      if (!r.ok) throw Error(j.error || 'No se pudo registrar el pago.');
      dialogo.close();
      if (esProveedor) seleccionarPestana('oc');
      await cargar();
      avisar(esProveedor
        ? 'Depósito registrado: ' + (c['N° COTIZACION'] || c.key) + '. Pasó a la pestaña OC.'
        : 'Pago registrado: ' + (c['N° COTIZACION'] || c.key) + ' salió de Caja chica' + (atencion(c) === 'Tránsito' ? ' y pasó a Tránsito.' : ' y pasó a Atendido.'));
    })]]);
  }
  function pedirMonto(c) {
    return new Promise(resolve => {
      const d = el('dialog', 'cc-motivo'), form = el('form', 'cc-motivo-form'); form.method = 'dialog';
      const cabeza = el('header', 'cc-motivo-cabeza'), marca = el('span', 'cc-motivo-icono'); marca.append(icono('fa-shoe-prints'));
      const textos = el('div'); textos.append(el('h3', null, 'Pasar a Tránsito'), el('p', null, (c['N° COTIZACION'] || c.key) + ' · Sub total + FEE ' + dinero(c.monto))); cabeza.append(marca, textos);
      const monto = Object.assign(el('input'), {type: 'text', inputMode: 'decimal', value: Number(c.monto || 0).toFixed(2)});
      const pie = el('nav', 'cc-motivo-pie');
      const cancelar = el('button', 'cc-motivo-cancelar', 'Cancelar'); cancelar.type = 'button';
      const ok = el('button', 'cc-motivo-ok'); ok.type = 'submit'; ok.value = 'ok'; ok.append(icono('fa-shoe-prints'), el('span', null, 'Pasar'));
      pie.append(cancelar, ok);
      form.append(cabeza, el('span', 'cc-motivo-etiqueta', 'Monto a depositar para Tránsito (S/)'), monto,
        el('small', 'cc-nota', 'La provisión del 20 % se verá como sugerencia al pasar a Proveedor.'), pie); d.append(form);
      const validar = () => { ok.disabled = !(num(monto.value) > 0); }; monto.addEventListener('input', validar); validar();
      cancelar.addEventListener('click', () => d.close(''));
      d.addEventListener('close', () => { resolve(d.returnValue === 'ok' ? monto.value : null); d.remove(); });
      document.body.append(d); d.showModal(); monto.select();
    });
  }
  // Tránsito → Proveedor: muestra lo pagado, la captura del depósito y el 20 % sugerido antes de pasar.
  function fechaHoraCorta(t) {
    const texto = String(t || '').trim();
    const m = texto.match(/^(\d{4})-(\d{2})-(\d{2})[ T](\d{2}):(\d{2})/);
    return m ? m[3] + '/' + m[2] + '/' + m[1] + ' ' + m[4] + ':' + m[5] : fechaTexto(t);
  }

  function transitoAProveedor(c) {
    const izquierda = fichasDetalle(c, {sinPago: true});
    const derecha = el('div', 'cc-validacion-derecha cn-columna-archivos');
    const caja = el('section', 'cc-ficha cn-aprobacion cn-pago-transito');
    const h = el('h4', 'cc-ficha-titulo');
    h.append(icono('fa-shoe-prints'), el('span', null, 'Pago en Tránsito'));
    caja.append(h);
    const pagado = num(c['MONTO PAGADO'] || c['MONTO TRANSITO']);
    const provision = Math.round(pagado * 20) / 100;
    const info = el('div', 'cn-pago-info');
    info.append(el('span', null, 'Pagado el: ' + (c['FECHA PAGO'] ? fechaHoraCorta(c['FECHA PAGO']) : '-')),
      el('span', null, 'Pagado por: ' + (c['PAGADO POR'] ? nombreDe(c['PAGADO POR']) : '-')));
    caja.append(info);
    fotosDeposito(c).forEach(f => caja.append(capturaDeposito(f.url, f.titulo)));
    for (const d of (c.depositos_cc || []).filter(x => x.foto)) {
      caja.append(capturaDeposito(d.foto, 'Depósito de Caja Chica · ' + d.codigo + ' · ' + dinero(d.monto)));
    }
    const resumen = el('div', 'cn-pago-resumen');
    const tarjeta = (texto, valor, clase) => {
      const d = el('div', 'cn-pago-card' + (clase ? ' ' + clase : ''));
      d.append(el('small', null, texto), el('strong', null, dinero(valor)));
      return d;
    };
    resumen.append(tarjeta('Monto pagado (Tránsito)', pagado),
      tarjeta('Provisión sugerida (20 %)', provision, 'cn-provision'),
      tarjeta('Total con el 20 %', pagado + provision, 'cn-total-final'));
    caja.append(resumen, el('p', 'cc-nota cn-pago-nota', 'El 20 % es una sugerencia para negociar con el proveedor.'));
    const error = errorCaja(); caja.append(error);
    derecha.append(fichaItems(c), caja);
    ventana('Pasar a Proveedor · ' + (c['N° COTIZACION'] || c.key), izquierda, derecha, [accionEntregables(c), ['Pasar a Proveedor', 'cn-morado', 'fa-file-invoice', conErrorEn(error, async () => {
      const r = await fetch('/api/cot-new/mover', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({key: c.key, desde: 'transito', hacia: 'proveedor'})});
      const j = await r.json().catch(() => ({}));
      if (!r.ok) throw Error(j.error || 'No se pudo mover la cotización.');
      dialogo.close(); await cargar();
      avisar((c['N° COTIZACION'] || c.key) + ' pasó a Proveedor.');
    })]], 'cn-pasar-oc');
  }
  async function regresarACotizaciones(c) {
    const ok = await (window.nucleusConfirm ? window.nucleusConfirm(
      (c['N° COTIZACION'] || c.key) + ' volverá a Pdt. Aprobación. Se limpiarán la aprobación, el pago y el tipo de atención registrados.',
      'Regresar a Cotizaciones', {okText: 'Regresar', circular: true})
      : confirm('¿Regresar a Cotizaciones?'));
    if (!ok) return;
    const r = await fetch('/api/cot-new/regresar-cotizacion', {method: 'POST', headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({key: c.key})});
    const j = await r.json().catch(() => ({}));
    if (!r.ok) { avisar(j.error || 'No se pudo regresar a Cotizaciones.'); return; }
    if (dialogo.open) dialogo.close();
    await cargar();
    if (MODULO === 'cotizaciones') seleccionarPestana(TAB_APROBACION);
    avisar((c['N° COTIZACION'] || c.key) + ' regresó a Pdt. Aprobación.');
  }
  async function moverACompras(c) {
    const ok = await (window.nucleusConfirm ? window.nucleusConfirm(
      (c['N° COTIZACION'] || c.key) + ' pasará al módulo Compras y permanecerá allí hasta nuevo aviso.',
      'Mover a Compras', {okText: 'Mover', circular: true})
      : confirm('¿Mover a Compras?'));
    if (!ok) return;
    const r = await fetch('/api/cot-new/mover-compras', {method: 'POST', headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({key: c.key, activo: true})});
    const j = await r.json().catch(() => ({}));
    if (!r.ok) { avisar(j.error || 'No se pudo mover a Compras.'); return; }
    if (dialogo.open) dialogo.close();
    await cargar();
    avisar((c['N° COTIZACION'] || c.key) + ' pasó a Compras.');
  }
  async function quitarDeCompras(c) {
    const ok = await (window.nucleusConfirm ? window.nucleusConfirm(
      (c['N° COTIZACION'] || c.key) + ' saldrá de Compras y volverá a su etapa anterior.',
      'Quitar de Compras', {okText: 'Quitar', circular: true})
      : confirm('¿Quitar de Compras?'));
    if (!ok) return;
    const r = await fetch('/api/cot-new/mover-compras', {method: 'POST', headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({key: c.key, activo: false})});
    const j = await r.json().catch(() => ({}));
    if (!r.ok) { avisar(j.error || 'No se pudo quitar de Compras.'); return; }
    if (dialogo.open) dialogo.close();
    await cargar();
    avisar((c['N° COTIZACION'] || c.key) + ' salió de Compras.');
  }
  async function moverA(c, desde, hacia, nombre) {
    let monto = '';
    if (hacia === 'transito') { monto = await pedirMonto(c); if (monto === null) return; }
    const ok = hacia === 'transito' || await (window.nucleusConfirm ? window.nucleusConfirm((c['N° COTIZACION'] || c.key) + ' pasará a ' + nombre + '.', 'Pasar a ' + nombre, {okText: 'Pasar', circular: true})
      : confirm('¿Pasar a ' + nombre + '?'));
    if (!ok) return;
    const r = await fetch('/api/cot-new/mover', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({key: c.key, desde, hacia, monto_transito: monto})});
    const j = await r.json().catch(() => ({}));
    if (!r.ok) { avisar(j.error || 'No se pudo mover la cotización.'); return; }
    if (dialogo.open) dialogo.close();
    await cargar();
    avisar((c['N° COTIZACION'] || c.key) + ' pasó a ' + nombre + '.');
  }
  // ── Flujo dentro de Cot_New: aprobar, proveedor, sustento y atención (mismos servicios de Cotizaciones) ──
  async function subir(ruta, key, archivo) {
    const datos = new FormData(); datos.append('key', key); datos.append('adjunto', archivo);
    const seSubeCorreo = ruta === '/api/cotizacion/subir_correo';
    if (seSubeCorreo) datos.append('para_aprobacion', '1');
    let r;
    try {
      r = await fetch(ruta, {method: 'POST', body: datos});
    } catch {
      throw Error(seSubeCorreo ? 'No se recibió respuesta al subir el correo. La aprobación aún no se envió.'
        : 'No se recibió respuesta al subir el archivo.');
    }
    const j = await r.json().catch(() => ({}));
    if (r.status === 413) throw Error('El archivo supera el tamaño máximo permitido.');
    if (!r.ok || !j.url) {
      const detalle = j.error && j.error !== 'Error interno del servidor' ? j.error : 'HTTP ' + r.status;
      throw Error(seSubeCorreo ? 'No se pudo confirmar la carga del correo. ' + detalle : 'No se pudo subir el archivo. ' + detalle);
    }
    return j;
  }
  function ventana(titulo, izquierda, derecha, botones, claseColumnas = '') {
    cerrarDesplegable();
    guardarAlCerrar = null;
    $('cc-solicitud-titulo').textContent = titulo;
    const acciones = $('cn-dialogo-acciones');
    acciones.querySelectorAll('.cn-redondo').forEach(b => b.remove());
    acciones.prepend(...botones.map(b => botonRedondo(b, 'cn-grande')));
    const cols = el('div', 'cc-validacion-columnas' + (derecha ? '' : ' cc-una-columna') + (claseColumnas ? ' ' + claseColumnas : ''));
    cols.append(izquierda); if (derecha) cols.append(derecha);
    $('cc-solicitud-contenido').replaceChildren(cols);
    if (!dialogo.open) dialogo.showModal();
  }
  // ── Editar campos (solo zeno y suport): todos los campos del registro; muestra los cambios antes de guardar ──
  async function editarCampos(c) {
    const r = await fetch('/api/cot-new/admin-campos?key=' + encodeURIComponent(c.key));
    const j = await r.json().catch(() => ({}));
    if (!r.ok) { avisar(j.error || 'No se pudieron cargar los campos.'); return; }
    const originales = Object.fromEntries(j.campos.map(x => [x.campo, x.valor]));
    const izquierda = el('section', 'cc-ficha cn-admin-campos');
    const h = el('h4', 'cc-ficha-titulo'); h.append(icono('fa-pen-to-square'), el('span', null, 'Campos (' + j.campos.length + ')')); izquierda.append(h);
    const filtros = el('div', 'cn-admin-filtros');
    const buscar = Object.assign(el('input'), {type: 'search', id: 'cn-admin-buscar', placeholder: 'Buscar campo…'});
    buscar.setAttribute('aria-label', 'Buscar campo');
    const soloMod = el('label', 'cn-admin-solo'); const chSolo = Object.assign(el('input'), {type: 'checkbox', id: 'cn-admin-solo'}); soloMod.append(chSolo, ' Solo modificados');
    filtros.append(buscar, soloMod); izquierda.append(filtros);
    const rejilla = el('div', 'cn-admin-rejilla');
    const derecha = el('section', 'cc-ficha cn-admin-resumen');
    const hr = el('h4', 'cc-ficha-titulo'), lista = el('div', 'cn-admin-cambios');
    derecha.append(hr, lista, el('p', 'cc-nota', 'El N.º de cotización (llave) y los datos internos (fotos, sustento, enlaces) no se editan aquí. Cada cambio queda en el historial con tu usuario y se guarda una copia del registro anterior.'));
    const entradas = j.campos.map(x => {
      const opciones = Array.isArray(x.opciones) && x.opciones.length ? x.opciones : null;
      let control;
      if (opciones) {
        // Campos con lista configurada (p. ej. ESTADO COTIZACION): desplegable en vez de texto libre.
        control = el('select');
        if (!opciones.includes(x.valor)) control.append(new Option(x.valor || '(Sin estado)', x.valor));
        opciones.forEach(v => control.append(new Option(v, v)));
        control.value = x.valor;
      } else {
        const largo = x.valor.length > 60 || x.valor.includes('\n');
        control = Object.assign(el(largo ? 'textarea' : 'input'), {value: x.valor}); if (largo) control.rows = 3;
      }
      control.dataset.campo = x.campo; control.setAttribute('aria-label', x.campo);
      const fila = el('label', 'cn-admin-fila'); fila.append(el('span', null, x.campo), control);
      control.addEventListener('input', pintarCambios);
      if (control.tagName === 'SELECT') control.addEventListener('change', pintarCambios);
      rejilla.append(fila); return {fila, control, campo: x.campo};
    });
    izquierda.append(rejilla);
    const cambios = () => Object.fromEntries(entradas.filter(e => e.control.value !== originales[e.campo]).map(e => [e.campo, e.control.value]));
    function pintarCambios() {
      const ch = cambios();
      hr.replaceChildren(icono('fa-list-check'), el('span', null, 'Cambios a guardar (' + Object.keys(ch).length + ')'));
      lista.replaceChildren(...(Object.keys(ch).length ? Object.entries(ch).map(([k, v]) => {
        const li = el('div', 'cn-admin-cambio'); li.append(el('strong', null, k), el('span', 'cn-admin-antes', originales[k] || '(vacío)'), el('span', null, '→'), el('span', 'cn-admin-nuevo', v || '(vacío)'));
        return li;
      }) : [el('p', 'cc-nota', 'Todavía no cambiaste ningún campo.')]));
      entradas.forEach(e => e.fila.classList.toggle('modificado', e.control.value !== originales[e.campo]));
      filtrar();
    }
    function filtrar() {
      const q = plano(buscar.value.trim()), solo = chSolo.checked;
      entradas.forEach(e => { e.fila.hidden = (q && !plano(e.campo + ' ' + e.control.value).includes(q)) || (solo && e.control.value === originales[e.campo]); });
    }
    buscar.addEventListener('input', filtrar); chSolo.addEventListener('change', filtrar);
    pintarCambios();
    const error = errorCaja(); derecha.append(error);
    ventana('Editar campos · ' + (c['N° COTIZACION'] || c.key), izquierda, derecha, [
      ['Guardar cambios', 'cn-verde', 'fa-floppy-disk', conErrorEn(error, async () => {
        const ch = cambios();
        if (!Object.keys(ch).length) throw Error('No hay cambios para guardar.');
        const ok = await (window.nucleusConfirm ? window.nucleusConfirm('Se guardarán ' + Object.keys(ch).length + ' cambio(s) en ' + (c['N° COTIZACION'] || c.key) + '. Quedarán en el historial.', 'Guardar cambios', {okText: 'Guardar', circular: true}) : confirm('¿Guardar los cambios?'));
        if (!ok) return;
        const x = await fetch('/api/cot-new/admin-editar', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({key: c.key, cambios: ch})});
        const y = await x.json().catch(() => ({}));
        if (!x.ok || !y.success) throw Error(y.error || 'No se pudieron guardar los cambios.');
        dialogo.close(); await cargar(); avisar(y.cambiados + ' campo(s) actualizados en ' + (c['N° COTIZACION'] || c.key) + '.');
      })]]);
    $('cc-solicitud-contenido').firstChild.classList.add('cn-admin');
    buscar.focus();
  }
  const resumenCot = c => ficha('fa-file-lines', 'Cotización', [['N.º', c['N° COTIZACION'] || c.key], ['Cliente', CLIENTES[c.familia] || c.CLIENTE],
    ['Site', c['NOMBRE SITE']], ['N.º WO', c['NUMERO WO']], ['Motivo', c.MOTIVO], ['Enviada', c['FECHA ENVIO CLIENTE']],
    ['Aprobada', c['FECHA APROBACION']], ['Interacción', c['TIPO GASTO APROBACION']], ['Sub total + FEE', dinero(c.monto)]]);
  function verWos(c, lista) {
    const tabla = el('table', 'cn-depositos-tabla');
    const cab = el('tr'); ['#', 'N.º WO'].forEach(t => cab.append(el('th', null, t))); tabla.append(cab);
    lista.forEach((w, n) => { const f = el('tr'); f.append(el('td', null, String(n + 1)), el('td', null, w)); tabla.append(f); });
    const caja = el('section', 'cc-ficha'); const h = el('h4', 'cc-ficha-titulo');
    h.append(icono('fa-list-ol'), el('span', null, lista.length + ' WO · ' + (c['NOMBRE SITE'] || ''))); caja.append(h, tabla);
    ventana('WO · ' + (c['N° COTIZACION'] || c.key), caja, null, []);
  }
  // Lista de depósitos de Caja Chica asociados; cada código abre su solicitud en Caja Chica.
  function verDepositos(c) {
    const lista = c.depositos_cc || [];
    const tabla = el('table', 'cn-depositos-tabla');
    const cab = el('tr'); ['Código', 'Técnico', 'Estado', 'Monto', 'Foto'].forEach(t => cab.append(el('th', null, t)));
    tabla.append(cab);
    lista.forEach(d => {
      const f = el('tr'), a = el('a', 'cc-codigo-link', d.codigo);
      a.href = '/caja-chica/#solicitud-' + d.id; a.target = '_blank'; a.rel = 'noopener';
      const td = el('td'); td.append(a);
      // Foto del depósito al lado de cada registro (si ya se depositó).
      const foto = el('td', 'cn-depositos-foto');
      if (d.foto) { const v = el('a', 'cn-foto-deposito'); v.href = d.foto; v.target = '_blank'; v.rel = 'noopener'; v.title = 'Ver foto del depósito ' + d.codigo; v.setAttribute('aria-label', v.title); v.append(icono('fa-camera')); foto.append(v); }
      else foto.append(el('span', 'cc-nota', '—'));
      f.append(td, el('td', null, d.tecnico || '—'), el('td', null, d.estado || '—'), el('td', 'cc-num', dinero(d.monto)), foto);
      tabla.append(f);
    });
    const pie = el('tr', 'cn-depositos-pie');
    pie.append(el('td', null, 'Acumulado (' + lista.length + ')'), el('td'), el('td'), el('td', 'cc-num', dinero(acumuladoCC(c))), el('td'));
    tabla.append(pie);
    const caja = el('section', 'cc-ficha'); const h = el('h4', 'cc-ficha-titulo');
    h.append(icono('fa-wallet'), el('span', null, 'Depósitos de Caja Chica')); caja.append(h, tabla);
    ventana('Depósitos · ' + (c['N° COTIZACION'] || c.key), caja, null, []);
  }
  function zonaArchivo(texto, ayuda, acepta, previa = false) {
    const zona = el('label', 'cc-validacion-zona' + (previa ? ' cn-zona-previa' : ''));
    const input = Object.assign(el('input'), {type: 'file', accept: acepta});
    const pie = el('small', null, ayuda), img = el('img'); img.hidden = true; img.alt = texto;
    zona.append(input, img, icono('fa-paperclip'), el('strong', null, texto), pie);
    let url = '';
    const pintar = () => {
      const f = input.files[0];
      pie.textContent = f ? f.name + ' · toca para cambiarlo' : ayuda; zona.classList.toggle('con-archivo', !!f);
      if (previa) { if (url) URL.revokeObjectURL(url); url = f && f.type.startsWith('image/') ? URL.createObjectURL(f) : ''; img.src = url; img.hidden = !url; }
    };
    input.addEventListener('change', pintar);
    // Arrastrar o pegar (Ctrl+V) una captura.
    zona.usar = lista => { const f = [...(lista || [])].find(x => !previa || x.type.startsWith('image/')); if (!f) return; const t = new DataTransfer(); t.items.add(f); input.files = t.files; pintar(); };
    zona.addEventListener('dragover', e => { e.preventDefault(); zona.classList.add('arrastrando'); });
    zona.addEventListener('dragleave', () => zona.classList.remove('arrastrando'));
    zona.addEventListener('drop', e => { e.preventDefault(); zona.classList.remove('arrastrando'); zona.usar(e.dataTransfer.files); });
    zona.input = input; return zona;
  }
  // Varias capturas del depósito/pago: se acumulan y se pueden quitar antes de guardar.
  function zonaArchivoMultiple(texto, ayuda, acepta) {
    const zona = el('div', 'cc-validacion-zona cn-zona-multiple');
    const input = Object.assign(el('input'), {type: 'file', accept: acepta, multiple: true, hidden: true});
    const boton = el('label', 'cn-archivo-boton');
    boton.append(input, icono('fa-paperclip'), el('strong', null, texto));
    const pie = el('small', null, ayuda);
    const tira = el('div', 'cn-archivo-tira');
    const archivos = [], urls = new Map();
    const clave = f => [f.name, f.size, f.lastModified].join('|');
    const pintar = () => {
      tira.replaceChildren(...archivos.map(item => {
        const fig = el('figure', 'cn-archivo-mini');
        const img = el('img'); img.src = item.url; img.alt = item.archivo.name;
        const quitar = el('button', 'cn-archivo-quitar'); quitar.type = 'button'; quitar.title = 'Quitar'; quitar.setAttribute('aria-label', 'Quitar ' + item.archivo.name);
        quitar.append(icono('fa-xmark'));
        quitar.addEventListener('click', ev => { ev.preventDefault(); ev.stopPropagation(); quitarArchivo(item); });
        fig.append(img, quitar); return fig;
      }));
      zona.classList.toggle('con-archivo', archivos.length > 0);
      pie.textContent = archivos.length ? archivos.length + ' foto' + (archivos.length === 1 ? '' : 's') + ' seleccionada' + (archivos.length === 1 ? '' : 's') : ayuda;
    };
    function quitarArchivo(item) {
      const i = archivos.indexOf(item); if (i < 0) return;
      archivos.splice(i, 1); URL.revokeObjectURL(item.url); urls.delete(item.clave); pintar();
    }
    function agregar(lista) {
      let nuevos = 0;
      for (const f of (lista || [])) {
        if (!f || (f.type && !f.type.startsWith('image/'))) continue;
        const k = clave(f); if (urls.has(k)) continue;
        const url = URL.createObjectURL(f); urls.set(k, url); archivos.push({archivo: f, clave: k, url}); nuevos++;
      }
      if (nuevos) pintar();
    }
    input.addEventListener('change', () => { agregar([...input.files]); input.value = ''; });
    zona.usar = lista => agregar([...(lista || [])]);
    zona.addEventListener('dragover', e => { e.preventDefault(); zona.classList.add('arrastrando'); });
    zona.addEventListener('dragleave', () => zona.classList.remove('arrastrando'));
    zona.addEventListener('drop', e => { e.preventDefault(); zona.classList.remove('arrastrando'); zona.usar(e.dataTransfer.files); });
    zona.append(boton, tira, pie);
    zona.input = input; zona.archivos = archivos; return zona;
  }
  // Captura del depósito: se ve en grande; si no carga, dice por qué y deja abrirla aparte.
  function capturaDeposito(url, etiqueta = 'Captura del depósito') {
    const caja = el('div', 'cn-captura');
    if (!url) { caja.append(el('p', 'cc-nota', 'Sin captura del depósito.')); return caja; }
    const a = el('a', 'cn-captura-pago'); a.href = url; a.target = '_blank'; a.rel = 'noopener'; a.title = 'Abrir captura del depósito';
    const img = el('img'); img.src = url; img.alt = 'Captura del depósito'; a.append(img);
    img.addEventListener('error', async () => {
      let motivo = '';
      try { const r = await fetch(url, {method: 'GET'}); motivo = r.ok ? '' : ' (' + r.status + ' · ' + (((await r.json().catch(() => ({}))).error) || 'sin respuesta') + ')'; } catch (_) {}
      a.replaceChildren(icono('fa-image'), el('span', null, 'No se pudo mostrar la captura' + motivo + ' · abrir aparte'));
      a.classList.add('cn-captura-error');
    });
    caja.append(el('span', 'cc-motivo-etiqueta', etiqueta), a);
    return caja;
  }
  const errorCaja = () => { const e = el('p', 'cc-alerta'); e.hidden = true; return e; };
  const conErrorEn = (caja, fn) => async () => { caja.hidden = true; try { await fn(); } catch (e) { caja.textContent = e.message; caja.hidden = false; } };

  // Aprobar: conformidad del cliente. La decisión de módulo se toma después en Aprobados.
  function aprobar(c) {
    const izquierda = fichasDetalle(c);
    const form = el('form', 'cc-ficha cn-aprobacion'); form.noValidate = true;
    const h = el('h4', 'cc-ficha-titulo'); h.append(icono('fa-check'), el('span', null, 'Conformidad del cliente')); form.append(h);
    const correo = zonaArchivo('Correo de aprobación', 'Toca para adjuntar .msg, PDF o imagen', '.msg,.eml,.pdf,.jpg,.jpeg,.png,.webp');
    form.append(correo);
    const comentario = campo(form, 'Comentario', Object.assign(el('input'), {maxLength: 500}));
    const error = errorCaja(); form.append(error);
    const derecha = el('div', 'cc-validacion-derecha cn-columna-archivos');
    derecha.append(fichaItems(c), form);
    ventana('Aprobar · ' + (c['N° COTIZACION'] || c.key), izquierda, derecha, [['Aprobar', 'cn-verde', 'fa-check', conErrorEn(error, async () => {
      if (!correo.input.files.length) throw Error('Adjunta el correo de aprobación del cliente.');
      const subido = await subir('/api/cotizacion/subir_correo', c.key, correo.input.files[0]);
      const hoy = new Date(); hoy.setMinutes(hoy.getMinutes() - hoy.getTimezoneOffset());
      const extra = {fecha_aprobacion: hoy.toISOString().slice(0, 19).replace('T', ' '), comentario: comentario.value.trim(),
                     adjunto_correo: subido.url, nombre_correo: subido.nombre, recibo_correo: subido.recibo};
      await accion(c, 'conformar_aprobacion', extra);
      dialogo.close();
      await cargar();
      avisar('Cotización aprobada: pasó a la pestaña Aprobados.');
    })]]);
  }

  async function enrutar(c, destino) {
    const nombres = {proveedor: 'Proveedor', cajachica: 'Caja Chica', transito: 'Tránsito', compras: 'Compras'};
    let monto = '';
    if (destino === 'transito') { monto = await pedirMonto(c); if (monto === null) return; }
    const ok = destino === 'transito' || await (window.nucleusConfirm
      ? window.nucleusConfirm((c['N° COTIZACION'] || c.key) + ' pasará a ' + nombres[destino] + '.', 'Enviar a ' + nombres[destino], {okText: 'Enviar', circular: true})
      : confirm('¿Enviar a ' + nombres[destino] + '?'));
    if (!ok) return;
    const r = await fetch('/api/cot-new/enrutar', {method: 'POST', headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({key: c.key, destino, monto_transito: monto})});
    const j = await r.json().catch(() => ({}));
    if (!r.ok || j.error) { avisar(j.error || 'No se pudo derivar la cotización.'); return; }
    if (dialogo.open) dialogo.close();
    await cargar();
    avisar((c['N° COTIZACION'] || c.key) + ' pasó a ' + nombres[destino] +
      (j.caja_chica?.codigo ? ' · ' + j.caja_chica.codigo + ' en Caja Chica → Depósito.' : '.'));
  }

  // Proveedor: una fila por factura (N.º, OC, subtotal y su archivo).
  function proveedor(c) {
    const izquierda = fichasDetalle(c);
    const derecha = el('div', 'cc-validacion-derecha cn-columna-archivos');
    const fotosProv = fotosDeposito(c);
    if (fotosProv.length) {
      const comprobante = ficha('fa-receipt', 'Voucher de depósito', [
        ['Fecha de pago', c['FECHA PAGO']],
        ['Monto pagado', c['MONTO PAGADO'] && dinero(c['MONTO PAGADO'])],
      ]);
      fotosProv.forEach(f => comprobante.append(capturaDeposito(f.url, 'Voucher de depósito del proveedor' + (fotosProv.length > 1 ? ' · ' + f.titulo : ''))));
      derecha.append(comprobante);
    }
    const caja = el('section', 'cc-ficha');
    const t = el('h4', 'cc-ficha-titulo'); t.append(icono('fa-file-invoice'), el('span', null, 'Facturas del proveedor')); caja.append(t);
    const lista = el('div', 'cn-facturas');
    const total = el('strong');
    const importesOc = new Map(Object.entries(c._PROVEEDOR_MONTOS_OC || {}));
    const camposOc = el('div', 'cn-facturas');
    const actualizarOrdenes = () => {
      const ordenes = [...new Set([...lista.children].map(f => f.oc.value.trim()).filter(Boolean))];
      const actuales = new Map([...camposOc.querySelectorAll('input')].map(input => [input.dataset.oc, input.closest('label')]));
      for (const [oc, etiqueta] of actuales) {
        if (!ordenes.includes(oc)) etiqueta.remove();
      }
      for (const oc of ordenes) {
        if (actuales.has(oc)) continue;
        const input = Object.assign(el('input'), {type: 'text', inputMode: 'decimal', placeholder: '0.00', value: importesOc.get(oc) ?? ''});
        input.dataset.oc = oc;
        input.addEventListener('input', () => importesOc.set(oc, input.value));
        campo(camposOc, 'Importe OC ' + oc + ' sin IGV (S/)', input);
      }
    };
    const recalcular = () => {
      total.textContent = dinero([...lista.children].reduce((s, f) => s + num(f.subtotal.value), 0));
      [...lista.children].forEach((f, n) => { f.numero.textContent = 'Factura ' + (n + 1); });
    };
    const fila = (r = {}) => {
      const f = el('div', 'cn-factura');
      const cabeza = el('div', 'cn-factura-cabeza'); f.numero = el('strong');
      const quitar = el('button', 'cn-factura-quitar'); quitar.type = 'button'; quitar.title = 'Quitar factura'; quitar.setAttribute('aria-label', 'Quitar factura'); quitar.append(icono('fa-trash-can'));
      quitar.addEventListener('click', () => { f.remove(); recalcular(); actualizarOrdenes(); });
      cabeza.append(f.numero, quitar);
      const datos = el('div', 'cn-factura-datos');
      const entrada = (v, modo, ph) => Object.assign(el('input'), {type: 'text', value: v ?? '', inputMode: modo || 'text', placeholder: ph || ''});
      f.factura = campo(datos, 'N.º factura', entrada(r.factura, 'text', 'F001-000123'));
      f.oc = campo(datos, 'N.º OC', entrada(r.oc, 'text', 'OC-0001'));
      f.oc.addEventListener('input', actualizarOrdenes);
      f.subtotal = campo(datos, 'Subtotal (S/)', entrada(r.subtotal, 'decimal', '0.00'));
      f.subtotal.addEventListener('input', recalcular);
      // Adjuntar: botón claro con los archivos elegidos o enlaces a las facturas ya cargadas.
      f.urls = Array.isArray(r.urls) ? r.urls.filter(Boolean) : (r.url ? [r.url] : []);
      const adjuntar = el('label', 'cn-factura-adjunto');
      f.archivo = Object.assign(el('input'), {type: 'file', accept: '.pdf,.doc,.docx,.xls,.xlsx,.jpg,.jpeg,.png,.webp', multiple: true, hidden: true});
      const texto = el('span'), detalle = el('small');
      const pintar = () => {
        const elegidos = [...f.archivo.files];
        adjuntar.classList.toggle('lleno', !!(elegidos.length || f.urls.length));
        texto.textContent = elegidos.length
          ? (elegidos.length === 1 ? elegidos[0].name : elegidos.length + ' archivos seleccionados')
          : (f.urls.length ? (f.urls.length === 1 ? 'Factura cargada · toca para cambiarla' : f.urls.length + ' archivos cargados · toca para reemplazarlos') : 'Adjuntar factura');
        detalle.textContent = elegidos.length ? 'Se suben al guardar' : f.urls.length ? '' : 'PDF, Word, Excel o imagen · puede elegir varios';
      };
      f.archivo.addEventListener('change', pintar);
      adjuntar.append(f.archivo, icono('fa-paperclip'), texto, detalle);
      const pie = el('div', 'cn-factura-pie'); pie.append(adjuntar);
      f.urls.forEach((u, n) => { const ver = el('a', 'cn-factura-ver'); ver.href = u; ver.target = '_blank'; ver.rel = 'noopener'; ver.title = 'Ver archivo ' + (n + 1); ver.append(icono('fa-eye')); pie.append(ver); });
      pintar();
      f.append(cabeza, datos, pie);
      lista.append(f); recalcular(); actualizarOrdenes();
    };
    (Array.isArray(c._PROVEEDOR_REGISTROS) && c._PROVEEDOR_REGISTROS.length ? c._PROVEEDOR_REGISTROS : [{}]).forEach(fila);
    const agregar = el('button', 'cc-btn cn-agregar-item'); agregar.type = 'button'; agregar.append(icono('fa-plus'), el('span', null, ' Agregar factura'));
    agregar.addEventListener('click', () => fila());
    const pieTotal = el('div', 'cn-total'); pieTotal.append(el('span', null, 'Total facturado'), total);
    const error = errorCaja();
    caja.append(lista, agregar, pieTotal, camposOc);
    if (c.PROVISION) { const prov = el('div', 'cn-total cn-provision'); prov.append(el('span', null, 'Provisión de Tránsito (20 %)'), el('strong', null, dinero(c.PROVISION))); caja.append(prov); }
    caja.append(error);
    { const sla = slaProveedor(c); if (sla) { const f = el('div', 'cn-total cn-sla-fila'); f.append(el('span', null, 'SLA proveedor (desde la aprobación del cliente)'), chipSla(c)); caja.querySelector('.cc-ficha-titulo').after(f); } }
    derecha.append(fichaItems(c), caja);
    ventana('Factura y OC · ' + (c['N° COTIZACION'] || c.key), izquierda, derecha, [['Guardar factura y OC', 'cn-verde', 'fa-floppy-disk', conErrorEn(error, async () => {
      const registros = [];
      for (const f of lista.children) {
        let urls = f.urls.slice();
        if (f.archivo.files.length) {
          urls = [];
          for (const archivo of f.archivo.files) urls.push((await subir('/api/cotizacion/subir_factura_proveedor', c.key, archivo)).url);
        }
        registros.push({factura: f.factura.value.trim(), oc: f.oc.value.trim(), subtotal: f.subtotal.value.trim(), url: urls[0] || '', urls});
      }
      const montos_oc = Object.fromEntries([...camposOc.querySelectorAll('input')].map(input => [input.dataset.oc, input.value.trim()]));
      const r = await fetch('/api/cotizacion/proveedor', {method: 'POST', headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({key: c.key, registros, montos_oc})});
      const j = await r.json().catch(() => ({}));
      if (!r.ok || j.error) throw Error(j.error || 'No se pudieron guardar las facturas.');
      dialogo.close(); await cargar();
    })]]);
  }

  // Sustento: fotos y bitácora por WO; desde aquí se pasa a Atendido o se revisa (aprobar / rechazar).
  async function sustento(c) {
    const r = await fetch('/api/cotizacion/sustento?key=' + encodeURIComponent(c.key));
    const j = await r.json().catch(() => ({}));
    if (!r.ok || !j.success) { avisar(j.error || 'No se pudo cargar el sustento.'); return; }
    const izquierda = el('div'); izquierda.append(resumenCot(c));
    if (c['OBSERVACION SUSTENTO']) izquierda.append(ficha('fa-triangle-exclamation', 'Observación anterior', [['Motivo', c['OBSERVACION SUSTENTO']]]));
    const derecha = el('div');
    for (const w of (j.wos.length ? j.wos : [{wo: 'Sin WO', encontrado: false}])) {
      const caja = el('section', 'cc-ficha');
      const h = el('h4', 'cc-ficha-titulo'); h.append(icono('fa-book'), el('span', null, 'WO ' + (w.wo || '—') + ' · bitácoras')); caja.append(h);
      if (!w.encontrado) { caja.append(el('p', 'cc-nota', 'El WO no está registrado en su FLM.')); derecha.append(caja); continue; }
      for (const fase of ['inicio', 'proceso', 'cierre']) {
        const fotos = (w.fotos_urls?.[fase] || []).filter(Boolean);
        // Solo el nombre de la fase (bitácora); el conteo de fotos del formato antiguo confundía con las de la ficha.
        caja.append(el('p', 'cn-fase', fase[0].toUpperCase() + fase.slice(1)));
        if (fotos.length) {
          const tira = el('div', 'cc-rev-miniaturas');
          fotos.forEach(u => { const a = el('a'); a.href = u; a.target = '_blank'; a.rel = 'noopener'; const img = el('img'); img.src = u; img.loading = 'lazy'; img.alt = fase; a.append(img); tira.append(a); });
          caja.append(tira);
        }
        if (w.bitacoras?.[fase]) caja.append(el('small', 'cc-nota', w.bitacoras[fase]));
      }
      derecha.append(caja);
    }
    const botones = [];
    if (tab === 'sustentar') botones.push(['Pasar a Atendido', 'cn-verde', 'fa-circle-check', async () => {
      if (!await (window.nucleusConfirm ? window.nucleusConfirm('La cotización pasará a Atendido para revisar su sustento.', 'Pasar a Atendido', {okText: 'Pasar', circular: true}) : confirm('¿Pasar a Atendido?'))) return;
      try { await accion(c, 'pasar_atendido'); dialogo.close(); } catch (e) { avisar(e.message); }
    }]);
    if (tab === 'atendido' && !j.sustento_aprobado) botones.push(
      ['Aprobar sustento', 'cn-verde', 'fa-check', async () => { try { await accion(c, 'aprobar_sustento'); dialogo.close(); } catch (e) { avisar(e.message); } }],
      ['Rechazar sustento: vuelve a Sustentar', 'cn-naranja', 'fa-rotate-left', conMotivo(c, 'rechazar_sustento', 'Rechazar sustento', 'Rechazar', 'fa-rotate-left')]);
    // Administradores: reabrir un sustento aprobado para corregirlo o agregar fotos.
    if (j.sustento_aprobado && puedeReabrirSustento) botones.push(['Devolver a Sustentar', 'cn-naranja', 'fa-rotate-left', async () => {
      if (!await (window.nucleusConfirm ? window.nucleusConfirm('Se devolverá ' + (c['N° COTIZACION'] || c.key) + ' a Sustentar y se desbloqueará la carga de fotos.', 'Devolver a Sustentar', {okText: 'Devolver', circular: true}) : confirm('¿Devolver a Sustentar?'))) return;
      try { await accion(c, 'reabrir_sustento'); dialogo.close(); avisar((c['N° COTIZACION'] || c.key) + ' volvió a Sustentar.'); } catch (e) { avisar(e.message); }
    }]);
    // Para revisar todo lo cargado: la ficha completa (solo lectura fuera de Operaciones) y el expediente en Excel de cada WO.
    // En Operaciones abre la ficha para cargar o editar fotos; en Atendido, la misma ficha para revisar y hacer ajustes puntuales (con Guardar).
    botones.push(tab === 'sustentar' ? ['Cargar o editar fotos (ficha de sustento)', 'cn-azul', 'fa-images', () => operaciones(c)]
      : ['Ver ficha de sustento completa', 'cn-azul', 'fa-images', () => operaciones(c)]);
    for (const w of j.wos.filter(x => x.encontrado && x.wo)) {
      botones.push(['Generar expediente (Excel) · ' + w.wo, 'cn-azul', 'fa-file-excel', async () => {
        try {
          const x = await fetch('/api/cotizacion/sustento/expediente?' + new URLSearchParams({key: c.key, wo: w.wo}));
          if (!x.ok) throw Error((await leerJson(x)).error || 'No se pudo generar el expediente.');
          const nombre = (x.headers.get('Content-Disposition') || '').match(/filename\*?=(?:UTF-8'')?"?([^";]+)/i)?.[1];
          descargar(await x.blob(), nombre ? decodeURIComponent(nombre) : 'Expediente_' + (c['N° COTIZACION'] || c.key) + '.xlsx');
        } catch (e) { avisar(e.message); }
      }]);
    }
    ventana('Sustento · ' + (c['N° COTIZACION'] || c.key) + (j.sustento_aprobado ? ' · aprobado' : ''), izquierda, derecha, botones);
  }
  // ── Operaciones: ficha de sustento (mismos datos que Cotizaciones) con el diseño nuevo ──
  // Un sustento por WO. Izquierda: datos del trabajo y descripción. Derecha: foto de ubicación, evidencia por ítem y pago.
  // Mismo orden que la ficha de sustento clásica (rejilla de 4 columnas; true = ocupa 2).
  const OP_CAMPOS = [['ajb_ejb', 'AJB / EJB'], ['expense', 'Expense'], ['site_name', 'Nombre del sitio', true], ['site_id', 'Código del sitio'],
    ['site_type', 'Tipo de site'], ['site_address', 'Ubicación del sitio', true], ['district', 'Distrito'], ['province', 'Provincia'], ['region', 'Región']];
  const OP_RESPALDO = {site_name: ['NOMBRE SITE'], site_id: ['CODIGO SITE'], site_address: ['DIRECCION'], site_type: ['TIPO SITE'],
    district: ['DISTRITO'], province: ['PROVINCIA'], region: ['REGION', 'DEPARTAMENTO']};
  const OP_FASES = [['before', 'Antes'], ['during', 'Durante'], ['after', 'Después']];
  // Motivos por los que la ficha de sustento se abre en solo lectura (el servidor los calcula).
  function avisoBloqueo(b) {
    const motivo = b && b.motivo;
    const textos = {
      aprobado: 'El sustento de esta cotización ya fue aprobado: la ficha está en solo lectura. Un administrador puede devolverla a Sustentar para agregar o corregir fotos.',
      wo_aprobado: 'La evidencia de este WO ya fue aprobada en su FLM, por eso no se puede modificar desde Cotizaciones.',
      otra_cotizacion: 'Este WO ya tiene el sustento aprobado en la cotización ' + ((b && b.cotizacion) || 'de otra cotización') + '. Devuélvelo a Sustentar desde esa cotización para poder editarlo aquí.',
      enviado_aprobacion: 'Este WO fue enviado a aprobación y tu rol no puede modificar su evidencia.'
    };
    return el('p', 'cc-nota', textos[motivo] || 'Esta ficha se abrió en solo lectura.');
  }
  const aLocal = s => { const m = String(s || '').match(/^(\d{4})-(\d{2})-(\d{2})[ T](\d{2}):(\d{2})/); return m ? m[1] + '-' + m[2] + '-' + m[3] + 'T' + m[4] + ':' + m[5] : ''; };
  const deLocal = s => s ? s.replace('T', ' ') + ':00' : '';
  async function leerJson(r) { return r.json().catch(() => ({})); }

  async function operaciones(c, indice) {
    const r = await fetch('/api/cotizacion/sustento?key=' + encodeURIComponent(c.key));
    const j = await leerJson(r);
    if (!r.ok || !j.success) { avisar(j.error || 'No se pudo cargar el sustento.'); return; }
    // FLM - PEXT conserva el formulario anterior.
    if ([c.CLIENTE, c.familia, ...j.wos.map(w => w.proyecto_nombre)].some(v => String(v || '').toUpperCase().includes('PEXT'))) { sustento(c); return; }
    const lista = j.wos.length ? j.wos : [{wo: '', encontrado: true, wo_data: j.cotizacion_data, bloqueado: j.sustento_aprobado}];
    const i = indice ?? lista.findIndex(w => w.encontrado);
    if (i < 0) { avisar('Primero registra los WO en el FLM correspondiente.'); return; }
    const entry = lista[i], datos = entry.wo_data || {}, manual = datos._SUSTENTO_MANUAL || {};
    // Operaciones edita; en Atendido también se pueden hacer ajustes puntuales mientras el sustento no esté aprobado.
    const enAtendido = tab === 'atendido';
    const editable = puedeGestionar && (tab === 'sustentar' || enAtendido) && !j.sustento_aprobado && !entry.bloqueado;
    const bloqueo = entry.bloqueo || (j.sustento_aprobado ? {motivo: 'aprobado', cotizacion: ''} : {motivo: '', cotizacion: ''});
    const ctx = {subiendo: 0};
    const entrada = (valor, tipo) => { const x = Object.assign(el('input'), {type: tipo || 'text', value: valor || '', disabled: !editable}); return x; };

    // Izquierda: datos del trabajo y del sitio.
    const izquierda = el('div', 'cc-validacion-izquierda');
    const datosForm = el('form', 'cc-ficha cn-op-form'); datosForm.noValidate = true;
    const h1 = el('h4', 'cc-ficha-titulo'); h1.append(icono('fa-location-dot'), el('span', null, 'Datos del trabajo y del sitio')); datosForm.append(h1);
    const rejilla = el('div', 'cn-op-rejilla cn-op-4'); datosForm.append(rejilla);
    campo(rejilla, 'N.º presupuesto', Object.assign(entrada(c['N° COTIZACION'] || c.key), {disabled: true}));
    const campoWo = campo(rejilla, 'N.º WO', Object.assign(entrada(manual.wo ?? entry.wo), {maxLength: 100}));
    const valores = {};
    for (const [k, t, ancho] of OP_CAMPOS) {
      const inicial = manual[k] ?? (OP_RESPALDO[k] || [k.toUpperCase()]).map(x => datos[x] || j.cotizacion_data?.[x]).find(Boolean) ?? '';
      valores[k] = campo(rejilla, t, Object.assign(entrada(inicial), {maxLength: k === 'site_address' ? 2000 : 300}), ancho ? 'cn-ancho' : '');
    }
    const responsable = campo(rejilla, 'Responsable del trabajo', Object.assign(entrada(manual.work_responsible), {maxLength: 300}));
    const listaResp = el('datalist'); listaResp.id = 'cn-op-responsables'; responsable.setAttribute('list', listaResp.id); rejilla.append(listaResp);
    fetch('/api/cotizacion/sustento/responsables').then(leerJson).then(x => (x.opciones || []).forEach(o => listaResp.append(new Option(o)))).catch(() => {});
    const inicio = campo(rejilla, 'Fecha de inicio', entrada(aLocal(datos['INICIO EJECUCION']), 'datetime-local'));
    const fin = campo(rejilla, 'Fecha de fin', entrada(aLocal(datos['FIN EJECUCION']), 'datetime-local'));
    valores.work_responsible = responsable;
    const desc = el('form', 'cc-ficha cn-op-form'); desc.noValidate = true;
    const h2 = el('h4', 'cc-ficha-titulo'); h2.append(icono('fa-align-left'), el('span', null, 'Descripción del trabajo')); desc.append(h2);
    const bitacora = {}, rejillaDesc = el('div', 'cn-op-rejilla cn-op-3'); desc.append(rejillaDesc);
    [['INICIO', 'Antecedentes'], ['PROCESO', 'Objetivos'], ['CIERRE', 'Detalles del trabajo realizado']].forEach(([fase, t]) => {
      bitacora[fase] = campo(rejillaDesc, t, Object.assign(el('textarea'), {rows: 3, value: datos['_BITACORA_' + fase] || '', placeholder: t, disabled: !editable}));
    });

    // Derecha: foto de ubicación, evidencia por ítem y pago.
    const derecha = el('div', 'cc-validacion-derecha cn-columna-archivos');
    const estado = el('p', 'cc-nota'); estado.setAttribute('role', 'status');
    const ubic = el('section', 'cc-ficha');
    const h3 = el('h4', 'cc-ficha-titulo'); h3.append(icono('fa-image'), el('span', null, 'Foto de la ubicación del sitio')); ubic.append(h3);
    const zonaUbic = el('label', 'cc-validacion-zona cn-op-ubicacion');
    const archivoUbic = Object.assign(el('input'), {type: 'file', accept: 'image/jpeg,image/png,image/webp,image/heic,image/heif', hidden: true, disabled: !editable});
    let fotoUbic = manual.location_picture || '';
    function pintarUbic() {
      zonaUbic.replaceChildren(archivoUbic);
      if (fotoUbic) {
        const img = el('img'); img.src = fotoUbic; img.alt = 'Ubicación del sitio'; zonaUbic.append(img);
        if (editable) {
          const quitar = el('button', 'cn-op-quitar'); quitar.type = 'button'; quitar.title = 'Eliminar foto de ubicación'; quitar.append(icono('fa-xmark'));
          quitar.addEventListener('click', async e => {
            e.preventDefault(); e.stopPropagation();
            if (!await (window.nucleusConfirm ? window.nucleusConfirm('¿Eliminar la foto de ubicación?') : confirm('¿Eliminar la foto?'))) return;
            const x = await fetch('/api/cotizacion/sustento/foto/eliminar', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({key: c.key, wo: entry.wo, url: fotoUbic})});
            const y = await leerJson(x); if (!x.ok || !y.success) { estado.textContent = y.error || 'No se pudo eliminar.'; return; }
            fotoUbic = ''; pintarUbic();
          });
          zonaUbic.append(quitar);
        }
      } else zonaUbic.append(icono('fa-camera'), el('strong', null, editable ? 'Seleccionar foto de ubicación' : 'Sin foto de ubicación'), el('small', null, 'JPG, PNG o WebP · máximo 20 MB'));
    }
    archivoUbic.addEventListener('change', async () => {
      const f = archivoUbic.files[0]; if (!f) return;
      ctx.subiendo++; estado.textContent = 'Guardando foto de ubicación…';
      try {
        const cuerpo = new FormData(); cuerpo.append('key', c.key); cuerpo.append('wo', entry.wo); cuerpo.append('foto', f);
        const x = await fetch('/api/cotizacion/sustento/ubicacion', {method: 'POST', body: cuerpo}); const y = await leerJson(x);
        if (!x.ok || !y.success) throw Error(y.error || 'No se pudo subir la foto.');
        fotoUbic = y.url; pintarUbic(); estado.textContent = 'Foto de ubicación guardada.';
      } catch (e) { estado.textContent = e.message; } finally { ctx.subiendo--; archivoUbic.value = ''; }
    });
    pintarUbic(); ubic.append(zonaUbic);

    const evid = el('section', 'cc-ficha');
    const h4 = el('h4', 'cc-ficha-titulo'); h4.append(icono('fa-list-check'), el('span', null, 'Evidencia de los ítems (' + (j.items || []).length + ')')); evid.append(h4);
    if (!editable && (puedeGestionar && (tab === 'sustentar' || enAtendido))) evid.append(avisoBloqueo(bloqueo));
    else if (editable && bloqueo.motivo === 'otra_cotizacion') evid.append(el('p', 'cc-nota',
      'Este WO también figura aprobado en la cotización ' + (bloqueo.cotizacion || 'de otra cotización') + '. Esta ficha se sustenta por separado.'));
    if (!(j.items || []).length) evid.append(el('p', 'cc-nota', 'La cotización no tiene ítems. Agrégalos al generar la cotización.'));
    const fotosItems = manual.item_photos || {}, detalles = manual.item_details || {}, lecturas = [];
    for (const item of (j.items || [])) {
      const caja = el('details', 'cn-op-item'); const previo = detalles[item.key] || {};
      caja.open = true;
      const cabeza = el('summary'); const cuenta = el('small');
      cabeza.append(el('span', null, 'Ítem ' + item.numero + ' · ' + item.texto), cuenta); caja.append(cabeza);
      const codigo = previo.unique_code || item.unique_code || '8828126757', fila = (j.lpu || []).find(x => x.code === codigo);
      const campos = el('div', 'cn-op-rejilla cn-op-3');
      const sel = el('select'); sel.disabled = !editable;
      (j.lpu || []).forEach(x => sel.add(new Option(x.code, x.code))); if (!(j.lpu || []).some(x => x.code === codigo)) sel.add(new Option(codigo, codigo)); sel.value = codigo;
      campo(campos, 'Código único', sel);
      const v = (k, def) => (previo.unique_code ? previo[k] : undefined) ?? def;
      const unidad = campo(campos, 'Unidad', entrada(v('unit', fila?.unit ?? item.und ?? '')));
      const obs = campo(campos, 'Comentario', entrada(previo.remarks === item.texto ? '' : (previo.remarks || '')));
      const esp = campo(campos, 'Descripción de la partida (Esp)', Object.assign(el('textarea'), {rows: 2, value: v('description_es', fila?.description_es ?? item.texto ?? ''), disabled: !editable}));
      const eng = campo(campos, 'LPU description (Eng)', Object.assign(el('textarea'), {rows: 2, value: v('description_en', fila?.description_en ?? ''), disabled: !editable}));
      const act = campo(campos, 'Descripción de la actividad', Object.assign(el('textarea'), {rows: 2, value: v('activity', fila?.activity || fila?.description_es || ''), disabled: !editable}));
      sel.addEventListener('change', () => { const x = (j.lpu || []).find(y => y.code === sel.value); if (!x) return; unidad.value = x.unit || ''; esp.value = x.description_es || ''; eng.value = x.description_en || ''; act.value = x.activity || x.description_es || ''; });
      caja.append(campos);
      lecturas.push(() => [item.key, {unique_code: sel.value, unit: unidad.value, description_es: esp.value, description_en: eng.value, activity: act.value, remarks: obs.value}]);
      const fases = el('div', 'cn-op-fases'); caja.append(fases);
      const pintarFotos = () => {
        const fotos = fotosItems[item.key] || [];
        cuenta.textContent = fotos.length + ' foto' + (fotos.length === 1 ? '' : 's');
        fases.replaceChildren(...OP_FASES.map(([fase, t]) => {
          const s = el('div', 'cn-op-fase'); s.append(el('strong', 'cn-op-fase-titulo', t));
          const tira = el('div', 'cn-op-tira');
          fotos.forEach((f, n) => {
            if ((f.phase || 'before') !== fase) return;
            const fig = el('figure'), a = el('a'), img = el('img'); a.href = f.url; a.target = '_blank'; a.rel = 'noopener'; img.src = f.url; img.loading = 'lazy'; img.alt = t + ' · ítem ' + item.numero; a.append(img); fig.append(a);
            if (editable) {
              const q = el('button', 'cn-op-quitar'); q.type = 'button'; q.title = 'Eliminar foto'; q.append(icono('fa-xmark'));
              q.addEventListener('click', async () => {
                if (!await (window.nucleusConfirm ? window.nucleusConfirm('¿Eliminar esta foto?') : confirm('¿Eliminar esta foto?'))) return;
                const x = await fetch('/api/cotizacion/sustento/foto/eliminar', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({key: c.key, wo: entry.wo, item_key: item.key, url: f.url})});
                const y = await leerJson(x); if (!x.ok || !y.success) { estado.textContent = y.error || 'No se pudo eliminar.'; return; }
                fotosItems[item.key] = y.photos || []; pintarFotos();
              });
              fig.append(q);
            }
            tira.append(fig);
          });
          if (editable) {
            const add = el('label', 'cn-op-agregar' + (tira.children.length ? '' : ' vacio')); const inp = Object.assign(el('input'), {type: 'file', accept: 'image/*', multiple: true, hidden: true});
            add.append(icono('fa-plus'), el('span', null, 'Subir foto'), inp);
            inp.addEventListener('change', async () => {
              ctx.subiendo++; estado.textContent = 'Guardando fotos…';
              try {
                for (const f of inp.files) {
                  const cuerpo = new FormData(); cuerpo.append('key', c.key); cuerpo.append('wo', entry.wo); cuerpo.append('item_key', item.key); cuerpo.append('phase', fase); cuerpo.append('foto', f);
                  const x = await fetch('/api/cotizacion/sustento/item-foto', {method: 'POST', body: cuerpo}); const y = await leerJson(x);
                  if (!x.ok || !y.success) throw Error(y.error || 'No se pudo guardar la foto.');
                  fotosItems[item.key] = y.photos;
                }
                estado.textContent = 'Fotos guardadas.';
              } catch (e) { estado.textContent = e.message; } finally { ctx.subiendo--; pintarFotos(); }
            });
            tira.append(add);
          }
          s.append(tira); return s;
        }));
      };
      pintarFotos(); evid.append(caja);
    }
    const itemsActuales = new Set((j.items || []).map(item => item.key));
    const fotosAnteriores = Object.entries(fotosItems)
      .filter(([clave, fotos]) => !itemsActuales.has(clave) && Array.isArray(fotos))
      .flatMap(([, fotos]) => fotos);
    const anteriores = el('div', 'cn-op-tira');
    for (const foto of fotosAnteriores) {
      if (!foto?.url) continue;
      let url;
      try { url = new URL(foto.url, window.location.origin); } catch (_) { continue; }
      if (url.protocol !== 'http:' && url.protocol !== 'https:') continue;
      const enlace = el('a');
      enlace.href = url.href; enlace.target = '_blank'; enlace.rel = 'noopener';
      const img = el('img');
      img.src = url.href; img.loading = 'lazy'; img.alt = 'Foto de un ítem modificado o retirado';
      const figura = el('figure');
      enlace.append(img); figura.append(enlace); anteriores.append(figura);
    }
    if (anteriores.childElementCount) {
      const seccion = el('section', 'cn-op-fase');
      seccion.append(el('h4', null, 'Evidencias de ítems modificados o retirados'), anteriores);
      evid.append(seccion);
    }
    const previas = (() => {
      const fotos = entry && entry.fotos_urls && typeof entry.fotos_urls === 'object' ? entry.fotos_urls : {};
      const ya = new Set();
      if (manual.location_picture) ya.add(String(manual.location_picture).trim());
      Object.values(manual.item_photos || {}).forEach(lista => Array.isArray(lista) && lista.forEach(f => { if (f && f.url) ya.add(String(f.url).trim()); }));
      const fases = [['inicio', 'Inicio'], ['proceso', 'Proceso'], ['cierre', 'Cierre']];
      const grupos = fases.map(([clave, titulo]) => ({
        titulo, urls: Array.isArray(fotos[clave]) ? fotos[clave].filter(u => typeof u === 'string' && u.trim() && !ya.has(u.trim())) : [],
      })).filter(x => x.urls.length);
      if (!grupos.length) return null;
      const caja = el('section', 'cc-ficha');
      const h = el('h4', 'cc-ficha-titulo'); h.append(icono('fa-images'), el('span', null, 'Evidencias anteriores')); caja.append(h);
      grupos.forEach(({titulo, urls}) => {
        const grupo = el('div', 'cn-op-fase'); grupo.append(el('strong', 'cn-op-fase-titulo', titulo));
        const tira = el('div', 'cn-op-tira');
        urls.forEach(url => {
          const fig = el('figure'), a = el('a'), img = el('img');
          a.href = url; a.target = '_blank'; a.rel = 'noopener';
          img.src = url; img.loading = 'lazy'; img.alt = 'Evidencia ' + titulo;
          a.append(img); fig.append(a); tira.append(fig);
        });
        grupo.append(tira); caja.append(grupo);
      });
      return caja;
    })();
    const pago = ficha('fa-money-bill-wave', 'Pago', [['Interacción', atencion(c)], ['Pagado', c['FECHA PAGO'] && (c['FECHA PAGO'] + ' · ' + nombreDe(c['PAGADO POR']))]]);
    const fotosPago = fotosDeposito(c);
    if (fotosPago.length) fotosPago.forEach(f => { const a = el('a', 'cc-codigo-link', 'Ver foto del pago' + (fotosPago.length > 1 ? ' ' + (fotosPago.indexOf(f) + 1) : '')); a.href = f.url; a.target = '_blank'; a.rel = 'noopener'; pago.append(a); });
    // Una sola columna, en el orden de la ficha clásica: datos, ubicación, descripción, evidencia.
    const columna = el('div', 'cn-op-columna');
    columna.append(datosForm, ubic, desc, fichaItems(c), evid);
    if (previas) columna.append(previas);
    columna.append(pago);
    if (c['OBSERVACION SUSTENTO']) columna.append(ficha('fa-triangle-exclamation', 'Observación anterior', [['Motivo', c['OBSERVACION SUSTENTO']]]));
    columna.append(estado);

    // Guardado: igual que Cotizaciones (solo envía lo cambiado y avisa si otra persona lo modificó).
    const leerManual = () => ({wo: campoWo.value.trim(), ...Object.fromEntries(Object.entries(valores).map(([k, x]) => [k, x.value])), item_details: Object.fromEntries(lecturas.map(f => f()))});
    const leerEvidencia = () => ({_BITACORA_INICIO: bitacora.INICIO.value, _BITACORA_PROCESO: bitacora.PROCESO.value, _BITACORA_CIERRE: bitacora.CIERRE.value,
      'INICIO EJECUCION': deLocal(inicio.value), 'FIN EJECUCION': deLocal(fin.value)});
    const baseManual = leerManual(), vista = leerEvidencia();
    const baseEvidencia = Object.fromEntries(Object.keys(vista).map(k => [k, datos[k] || '']));
    async function guardar(finalizar) {
      if (!editable) return;
      if (ctx.subiendo) throw Error('Espera a que termine la carga de fotos.');
      if ([inicio, fin].some(x => x.validity.badInput)) throw Error('Completa la fecha y la hora de inicio y de fin.');
      const ahora = leerEvidencia(), evidencia = Object.fromEntries(Object.entries(ahora).filter(([k, x]) => x !== vista[k]));
      const x = await fetch(finalizar ? '/api/cotizacion/sustento/guardar' : '/api/cotizacion/sustento/wo', {method: 'POST', headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({key: c.key, wo: entry.wo, evidencia, base_evidencia: baseEvidencia, manual: leerManual(), base_manual: baseManual})});
      const y = await leerJson(x);
      if (!x.ok || !y.success) throw Error(y.error || 'No se pudo guardar el sustento.');
      Object.assign(vista, ahora); Object.assign(baseManual, leerManual());
      Object.keys(evidencia).forEach(k => { baseEvidencia[k] = y.wo_data?.[k] || ''; });
      if (y.wo !== undefined) entry.wo = y.wo;
    }
    const error = errorCaja(); columna.append(error);
    const botones = [];
    if ((j.items || []).length) botones.push(['Generar expediente (Excel)', 'cn-azul', 'fa-file-excel', conErrorEn(error, async () => {
      await guardar(false);
      const x = await fetch('/api/cotizacion/sustento/expediente?' + new URLSearchParams({key: c.key, wo: entry.wo}));
      if (!x.ok) throw Error((await leerJson(x)).error || 'No se pudo generar el expediente.');
      const nombre = (x.headers.get('Content-Disposition') || '').match(/filename\*?=(?:UTF-8'')?"?([^";]+)/i)?.[1];
      descargar(await x.blob(), nombre ? decodeURIComponent(nombre) : 'Expediente_' + (c['N° COTIZACION'] || c.key) + '.xlsx');
    })]);
    if (editable) botones.push(['Guardar', 'cn-neutro', 'fa-floppy-disk', conErrorEn(error, async () => { await guardar(false); estado.textContent = 'Sustento guardado.'; })]);
    if (editable && !enAtendido) botones.push(
      ['Enviar a Atendido', 'cn-verde', 'fa-paper-plane', conErrorEn(error, async () => {
        if (!await (window.nucleusConfirm ? window.nucleusConfirm('Se guardará el sustento y la cotización pasará a Atendido.', 'Enviar a Atendido', {okText: 'Enviar', circular: true}) : confirm('¿Enviar a Atendido?'))) return;
        await guardar(true); dialogo.close(); await cargar(); avisar((c['N° COTIZACION'] || c.key) + ' pasó a Atendido.');
      })]);
    // Administradores: única salida de un sustento aprobado; desbloquea la ficha.
    if (puedeReabrirSustento && j.sustento_aprobado) botones.push(['Devolver a Sustentar', 'cn-naranja', 'fa-rotate-left', conErrorEn(error, async () => {
      if (!await (window.nucleusConfirm ? window.nucleusConfirm('Se devolverá ' + (c['N° COTIZACION'] || c.key) + ' a Sustentar y se desbloqueará la ficha para agregar o corregir fotos.', 'Devolver a Sustentar', {okText: 'Devolver', circular: true}) : confirm('¿Devolver a Sustentar?'))) return;
      await accion(c, 'reabrir_sustento');
      dialogo.close();
      avisar((c['N° COTIZACION'] || c.key) + ' volvió a Sustentar. Ya puedes agregar las fotos.');
    })]);
    const barraAcciones = el('div', 'cn-acciones-ficha');
    botones.forEach(([titulo, clase, simbolo, fn]) => {
      const b = el('button', clase); b.type = 'button';
      b.append(icono(simbolo), el('span', null, titulo));
      b.addEventListener('click', async () => { b.disabled = true; try { await fn(); } finally { b.disabled = false; } });
      barraAcciones.append(b);
    });
    columna.append(barraAcciones);
    ventana((enAtendido ? 'Ficha de sustento · ' : 'Operaciones · ') + (c['N° COTIZACION'] || c.key) + ' · ' + (CLIENTES[c.familia] || c.CLIENTE || ''), columna, null, botones);
    $('cc-solicitud-contenido').firstChild.classList.add('cn-operaciones');
    if (editable) {
      let cerrando = false;
      guardarAlCerrar = async () => {
        if (cerrando) return;
        cerrando = true;
        columna.inert = true;
        try {
          if (ctx.subiendo || [inicio, fin].some(campo => campo.validity.badInput)
              || JSON.stringify(leerManual()) !== JSON.stringify(baseManual)
              || JSON.stringify(leerEvidencia()) !== JSON.stringify(vista)) {
            await guardar(false);
          }
          dialogo.close();
        } catch (e) {
          error.textContent = e.message;
          error.hidden = false;
        } finally {
          columna.inert = false;
          cerrando = false;
        }
      };
    }
    // Un sustento por WO: botones arriba para cambiar de WO (guarda antes de cambiar).
    if (lista.length > 1) {
      const wos = el('nav', 'cn-op-wos');
      lista.forEach((w, n) => {
        const b = el('button', n === i ? 'activo' : '', w.wo || 'Sin WO'); b.type = 'button'; b.disabled = !w.encontrado;
        if (!w.encontrado) b.title = 'WO no registrado en su FLM';
        b.addEventListener('click', async () => { if (n === i) return; try { await guardar(false); operaciones(c, n); } catch (e) { error.textContent = e.message; error.hidden = false; } });
        wos.append(b);
      });
      $('cc-solicitud-contenido').prepend(wos);
    }
  }
  // ── Menús desplegables: Entregables (descargas) y Acciones (engranaje) ──
  let menuAbierto = null, limpiarMenuAbierto = null, anclaMenu = null;
  function cerrarDesplegable() {
    if (menuAbierto) { menuAbierto.remove(); menuAbierto = null; }
    if (limpiarMenuAbierto) { limpiarMenuAbierto(); limpiarMenuAbierto = null; }
    anclaMenu = null;
  }
  function abrirDesplegable(evento, etiqueta, items) {
    const ancla = evento?.currentTarget || null;
    // Un segundo clic en el mismo botón cierra el menú.
    if (menuAbierto && ancla && anclaMenu === ancla) { cerrarDesplegable(); return; }
    cerrarDesplegable();
    const menu = el('div', 'cn-menu');
    menu.setAttribute('role', 'menu');
    menu.setAttribute('aria-label', etiqueta);
    for (const item of items) {
      const b = el('button', 'cn-menu-item' + (item.clase ? ' ' + item.clase : ''));
      b.type = 'button'; b.setAttribute('role', 'menuitem');
      b.disabled = !item.disponible;
      b.title = item.titulo;
      b.append(icono(item.icono), el('span', null, item.titulo));
      if (item.disponible) b.addEventListener('click', async ev => {
        ev.stopPropagation(); cerrarDesplegable();
        try { await item.fn(); } catch (error) { avisar(error.message); }
      });
      menu.append(b);
    }
    const contenedor = dialogo && dialogo.open ? dialogo : document.body;
    contenedor.append(menu);
    const rect = evento?.currentTarget?.getBoundingClientRect?.() || {top: 80, bottom: 80, left: innerWidth / 2, right: innerWidth / 2};
    const caja = menu.getBoundingClientRect();
    const zoom = menu.offsetWidth ? (caja.width / menu.offsetWidth) : 1;
    // Se muestra al lado del botón: a la derecha si cabe; si no, a la izquierda.
    let left = rect.right + 6;
    if (left + caja.width > innerWidth - 8) left = rect.left - caja.width - 6;
    left = Math.max(8, Math.min(left, innerWidth - caja.width - 8));
    const top = Math.max(8, Math.min(rect.top + rect.height / 2 - caja.height / 2, innerHeight - caja.height - 8));
    menu.style.top = (top / zoom) + 'px';
    menu.style.left = (left / zoom) + 'px';
    menuAbierto = menu;
    anclaMenu = ancla;
    const cerrarFuera = ev => { if (menuAbierto && !menuAbierto.contains(ev.target)) cerrarDesplegable(); };
    const tecla = ev => { if (ev.key === 'Escape') cerrarDesplegable(); };
    document.addEventListener('click', cerrarFuera);
    document.addEventListener('keydown', tecla);
    limpiarMenuAbierto = () => {
      document.removeEventListener('click', cerrarFuera);
      document.removeEventListener('keydown', tecla);
    };
  }
  function facturasUrls(c) {
    const urls = [];
    const registros = Array.isArray(c._PROVEEDOR_REGISTROS) ? c._PROVEEDOR_REGISTROS : [];
    for (const r of registros) {
      if (Array.isArray(r?.urls)) urls.push(...r.urls);
      else if (r?.url) urls.push(r.url);
    }
    if (c['ADJUNTO FACTURA PROVEEDOR']) urls.push(c['ADJUNTO FACTURA PROVEEDOR']);
    return [...new Set(urls.map(u => String(u || '').trim()).filter(Boolean))];
  }
  async function descargarCotizacionPDF(c) {
    const r = await fetch('/api/cot-new/pdf', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({key: c.key})});
    if (!r.ok) throw Error((await leerJson(r)).error || 'No se pudo descargar la cotización.');
    descargar(await r.blob(), (c['N° COTIZACION'] || c.key) + '.pdf');
  }
  function descargarCorreoCliente(c) {
    if (!c['ADJUNTO CORREO CLIENTE']) throw Error('Este caso no tiene correo de aprobación.');
    window.location.assign(c['ADJUNTO CORREO CLIENTE']);
  }
  async function descargarFacturasProveedor(c) {
    const url = '/api/cot-new/' + encodeURIComponent(c.key) + '/facturas';
    const r = await fetch(url);
    if (!r.ok) {
      const j = await r.json().catch(() => ({}));
      throw Error(j.error || 'No se pudieron descargar las facturas.');
    }
    window.location.assign(url);
  }
  function entregablesDe(c) {
    return [
      {titulo: 'Cotización', icono: 'fa-file-pdf', disponible: true, fn: () => descargarCotizacionPDF(c)},
      {titulo: 'Correo', icono: 'fa-envelope-open-text', disponible: !!c['ADJUNTO CORREO CLIENTE'], fn: () => descargarCorreoCliente(c)},
      {titulo: 'Facturas', icono: 'fa-file-invoice', disponible: facturasUrls(c).length > 0, fn: () => descargarFacturasProveedor(c)},
    ];
  }
  const accionEntregables = c => ['Entregables', 'cn-azul', 'fa-download', evento => abrirDesplegable(evento, 'Entregables', entregablesDe(c))];
  function botonEntregables(c, tamano) { return botonRedondo(accionEntregables(c), tamano); }
  function botonAcciones(acciones, tamano) {
    if (!acciones.length) return null;
    const items = acciones.map(([titulo, clase, iconoNombre, fn]) => ({titulo, clase, icono: iconoNombre, disponible: true, fn}));
    return botonRedondo(['Acciones', 'cn-neutro', 'fa-gear', evento => abrirDesplegable(evento, 'Acciones', items)], tamano);
  }
  function accionesDe(c) {
    const regular = modoRegularizacion && !!c.regularizable;
    const enCotView = MODULO === 'cotizaciones';
    const etapa = etapaCot(c);
    const p = enCotView ? (regular ? 'regular_cot'
      : etapa === 'registro' ? 'registro' : etapa === 'cliente' ? 'cliente'
      : etapa === 'aprobados' ? 'aprobados' : etapa === 'cancelado' ? 'cancelado'
      : (c.pestanas && c.pestanas[0]) || 'registro') : tab;
    const lista = [];
    function verFotosPago(c) {
      const fotos = fotosDeposito(c);
      const caja = el('section', 'cc-ficha');
      const h = el('h4', 'cc-ficha-titulo'); h.append(icono('fa-camera'), el('span', null, 'Fotos del depósito (' + fotos.length + ')')); caja.append(h);
      if (!fotos.length) caja.append(el('p', 'cc-nota', 'Sin fotos del depósito.'));
      fotos.forEach((f, i) => caja.append(capturaDeposito(f.url, 'Foto ' + (i + 1) + ' · ' + (c['FECHA PAGO'] || ''))));
      ventana('Fotos del depósito · ' + (c['N° COTIZACION'] || c.key), caja, null, []);
    }
    const fotos = fotosDeposito(c);
    const agregarFoto = () => {
      if (fotos.length) lista.push([fotos.length > 1 ? 'Fotos (' + fotos.length + ')' : 'Foto', 'cn-cian', 'fa-camera', () => verFotosPago(c)]);
    };
    if (!puedeGestionar) { agregarFoto(); return lista; }
    const verCaja = () => { if (c.vinculo_cc && c.vinculo_cc.id) lista.push(['Ver solicitud', 'cn-azul', 'fa-wallet', () => window.open('/caja-chica/#solicitud-' + c.vinculo_cc.id, '_blank', 'noopener')]); };
    // Lápiz: se edita hasta que el cliente la aprueba (Registro y Cliente).
    if (p === 'regular_cot') lista.push(
      ['Editar', 'cn-neutro', 'fa-pen', () => editorCotizacion(c)],
      ['Generar', 'cn-verde', 'fa-file-invoice-dollar', () => editorCotizacion(c)],
      ['Aprobar', 'cn-verde', 'fa-check', () => aprobar(c)],
      ['Anular', 'cn-rojo', 'fa-ban', conMotivo(c, 'cancelar', 'Anular cotización', 'Anular', 'fa-ban')]);
    else if (p === 'registro') lista.push(['Editar', 'cn-neutro', 'fa-pen', () => editorCotizacion(c)],
      ['Generar', 'cn-verde', 'fa-file-invoice-dollar', () => editorCotizacion(c)],
      ['Anular', 'cn-rojo', 'fa-ban', conMotivo(c, 'cancelar', 'Anular cotización', 'Anular', 'fa-ban')]);
    else if (p === 'cliente') lista.push(['Editar', 'cn-neutro', 'fa-pen', () => editorCotizacion(c)],
      ['Aprobar', 'cn-verde', 'fa-check', () => aprobar(c)],
      ['Anular', 'cn-rojo', 'fa-ban', conMotivo(c, 'cancelar', 'Anular cotización', 'Anular', 'fa-ban')]);
    else if (p === 'aprobados') lista.push(
      ['Anular', 'cn-rojo', 'fa-ban', conMotivo(c, 'cancelar', 'Anular cotización', 'Anular', 'fa-ban')]);
    else if (p === 'cajachica') {
      if (c.vinculo_cc && c.vinculo_cc.id) verCaja();
      else lista.push(['Registrar pago', 'cn-verde', 'fa-money-bill-wave', () => pagar(c)]);
      lista.push(['A Proveedor', 'cn-morado', 'fa-file-invoice', () => moverA(c, 'cajachica', 'proveedor', 'Proveedor')]);
      lista.push(['Anular', 'cn-rojo', 'fa-ban', conMotivo(c, 'cancelar', 'Anular cotización', 'Anular', 'fa-ban')]);
    } else if (p === 'proveedor') {
      if (atencion(c) === 'Tránsito' && c._TRANSITO_A_PROVEEDOR && c['FECHA PAGO']) lista.push(['A OC', 'cn-morado', 'fa-file-invoice', () => moverA(c, 'proveedor', 'oc', 'OC')]);
      else if (regular || !c['FECHA PAGO']) lista.push(['Cargar voucher', 'cn-verde', 'fa-receipt', () => pagar(c)]);
      lista.push(['Mover a Caja Chica', 'cn-naranja', 'fa-wallet', () => moverA(c, 'proveedor', 'cajachica', 'Caja Chica')]);
      lista.push(['Mover a Compras', 'cn-morado', 'fa-cart-shopping', () => moverACompras(c)]);
      lista.push(['Anular', 'cn-rojo', 'fa-ban', conMotivo(c, 'cancelar', 'Anular cotización', 'Anular', 'fa-ban')]);
    } else if (p === 'oc') {
      lista.push(['Factura', 'cn-morado', 'fa-file-arrow-up', () => proveedor(c)]);
      lista.push(['Anular', 'cn-rojo', 'fa-ban', conMotivo(c, 'cancelar', 'Anular cotización', 'Anular', 'fa-ban')]);
    } else if (p === 'transito') {
      lista.push(['A Proveedor', 'cn-morado', 'fa-file-invoice', () => transitoAProveedor(c)]);
      lista.push(['Caja chica', 'cn-naranja', 'fa-wallet', () => moverA(c, 'transito', 'cajachica', 'Caja chica')]);
      lista.push(['Anular', 'cn-rojo', 'fa-ban', conMotivo(c, 'cancelar', 'Anular cotización', 'Anular', 'fa-ban')]);
    }
    if (puedeGestionar && p === 'compras') lista.push(
      ['Quitar de Compras', 'cn-azul', 'fa-rotate-left', () => quitarDeCompras(c)],
      ['Anular', 'cn-rojo', 'fa-ban', conMotivo(c, 'cancelar', 'Anular cotización', 'Anular', 'fa-ban')]);
    const enCotizacion = p === 'registro' || p === 'cliente' || p === 'aprobados';
    if (puedeGestionar && (enCotizacion || (soloPendientes && c.pestanas.includes('pendientes')))) {
      const falta = !!faltaWoSite(c);
      lista.push([falta ? 'Agregar CM / Site' : 'Editar CM / Site', 'cn-naranja', 'fa-location-dot', () => completarWoSite(c)]);
    }
    agregarFoto();
    return lista;
  }
  // WO / Site pendiente: se completan el N.º WO y el site; al tener ambos sale de la pestaña.
  function completarWoSite(c) {
    const proyectoFlm = c['PROYECTO FLM'] || (c.familia ? 'FLM - ' + c.familia : '');
    const sinDato = v => ['', '-', '--', '—', 'NO TIENE', 'NO APLICA', 'N/A', 'NA', 'PENDIENTE', 'SIN WO', 'SIN SITE', 'CM PENDIENTE', 'SITE PENDIENTE', 'POR DEFINIR'].includes(String(v || '').trim().toUpperCase());
    const partes = v => sinDato(v) ? [] : String(v || '').split(/\s*[,;]\s*/).filter(Boolean);
    const caja = el('section', 'cc-ficha cn-aprobacion');
    const h = el('h4', 'cc-ficha-titulo'); h.append(icono('fa-location-dot'), el('span', null, 'N.º WO y site')); caja.append(h);
    const faltan = [sinDato(c['NUMERO WO']) && 'N.º WO', sinDato(c['NOMBRE SITE']) && 'site'].filter(Boolean);
    caja.append(el('p', 'cc-nota', faltan.length ? 'Falta: ' + faltan.join(' y ') + (c['NUMERO WO'] && sinDato(c['NUMERO WO']) ? ' (dice "' + c['NUMERO WO'] + '")' : '') + '.' : 'Puedes agregar o corregir el CM (N.º WO) y el site.'));
    const selWo = selectorChips({valores: partes(c['NUMERO WO']), placeholder: 'Agregar WO…', buscar: t => buscarWosDe(proyectoFlm, t)});
    campo(caja, 'N.º WO (puedes elegir varios)', selWo);
    const selSite = selectorChips({valores: partes(c['NOMBRE SITE']), placeholder: 'Agregar site…', mayusculas: false, buscar: t => buscarSitesDe(proyectoFlm, t)});
    campo(caja, 'Nombre del site', selSite);
    const error = errorCaja(); caja.append(error);
    ventana('WO / Site pendiente · ' + (c['N° COTIZACION'] || c.key), fichasDetalle(c), caja, [['Guardar WO y site', 'cn-verde', 'fa-floppy-disk', conErrorEn(error, async () => {
      const wo = selWo.valores().join(', '), site = selSite.valores().join(', ');
      if (!wo && !site) throw Error('Agrega el N.º WO o el site.');
      const r = await fetch('/api/cot-new/guardar', {method: 'POST', headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({key: c.key, data: {...(wo ? {'NUMERO WO': wo} : {}), ...(site ? {'NOMBRE SITE': site} : {})}})});
      const j = await r.json().catch(() => ({}));
      if (!r.ok || j.error) throw Error(j.error || 'No se pudo guardar.');
      dialogo.close(); await cargar();
      avisar((c['N° COTIZACION'] || c.key) + ': WO y site guardados.');
    })]]);
  }
  function botonRedondo([titulo, clase, simbolo, fn], tamano) {
    // Fila: mismo botón redondo de Caja Chica (cc-rapida); ventana: botón grande junto a la X.
    const b = el('button', (tamano ? 'cc-dialogo-icono cn-redondo ' : 'cc-rapida cn-redondo ') + clase + (tamano ? ' ' + tamano : '')); b.type = 'button';
    b.title = titulo; b.setAttribute('aria-label', titulo); b.append(icono(simbolo));
    b.addEventListener('click', async e => { e.stopPropagation(); b.disabled = true; try { await fn(e); } finally { b.disabled = false; } });
    return b;
  }

  // ── Detalle: datos a la izquierda; ítems y monto a la derecha ──
  function ficha(iconoNombre, titulo, filas) {
    const caja = el('section', 'cc-ficha'), cabeza = el('h4', 'cc-ficha-titulo');
    cabeza.append(icono(iconoNombre), el('span', null, titulo));
    const lista = el('dl', 'cc-ficha-datos');
    for (const [k, v] of filas) { if (!v) continue; const f = el('div', 'cc-ficha-fila'); f.append(el('dt', null, k), el('dd', null, v)); lista.append(f); }
    caja.append(cabeza, lista); return caja;
  }
  // Detalle (izquierda) e ítems (derecha): los usan la vista de detalle y la de aprobar.
  function fichasDetalle(c, opciones = {}) {
    const izquierda = el('div', 'cc-validacion-izquierda');
    izquierda.append(
      ficha('fa-file-lines', 'Detalle de la cotización', [
        ['Fecha', fechaTexto(c.FECHA)], ['Nombre de cliente', c['NOMBRE CLIENTE']], ['Site', c['NOMBRE SITE']],
        ['N.° WO', c['NUMERO WO']], ['Motivo', c.MOTIVO], ['Objetivo', c.OBJETIVO !== c.MOTIVO ? c.OBJETIVO : ''],
        ['Supervisor', c.SUPERVISOR], ['Departamento', c.DEPARTAMENTO], ['Tipo de gasto', c['TIPO DE GASTO']],
        ['Tipo', c['TIPO DE COTIZACION']], ['Código interno', c['CODIGO INTERNO']],
        ['Estado', c['ESTADO COTIZACION'] || 'Pdt. Cotización']]),
      ficha('fa-users', 'Responsables y fechas', [
        ['Solicitante', nombreDe(c['SOLICITADO POR'])], ['Gestor', nombreDe(c.GESTOR)],
        ['Cotizador', nombreDe(c['COTIZADO POR'])],
        ['Fecha cotizado', c['FECHA COTIZADO'] && fechaHoraCorta(c['FECHA COTIZADO'])],
        ['Enviado al cliente', c['FECHA ENVIO CLIENTE'] && fechaHoraCorta(c['FECHA ENVIO CLIENTE'])],
        ['Aprobado', c['FECHA APROBACION'] && fechaHoraCorta(c['FECHA APROBACION'])]]));
    const extra = [
      ['Interacción', atencion(c)],
      ['Estado de pago', c.estado_pago], ['Estado operativo', c.estado_operativo],
      ['Rechazo', c['MOTIVO RECHAZO'] && (c['MOTIVO RECHAZO'] + ' · ' + (c['FECHA RECHAZO'] || ''))],
      ['Anulación', c['MOTIVO CANCELACION'] && (c['MOTIVO CANCELACION'] + ' · ' + (c['FECHA CANCELACION'] || ''))],
      ['Comentario', c['COMENTARIO APROBACION']],
    ];
    if (!opciones.sinPago) extra.push(
      ['Pago', c['FECHA PAGO'] ? fechaHoraCorta(c['FECHA PAGO']) + ' · ' + nombreDe(c['PAGADO POR']) : (c._PAGO_PENDIENTE ? 'Por pagar' : '')],
      ['Monto a depositar (Tránsito)', c['MONTO TRANSITO'] && dinero(c['MONTO TRANSITO'])],
      ['Monto pagado', c['MONTO PAGADO'] && c['FECHA PAGO'] && dinero(c['MONTO PAGADO'])],
      ['Provisión (20 %)', c.PROVISION && dinero(c.PROVISION)]);
    extra.push(
      ['Proveedor', c['NOMBRE DE PROVEEDOR']], ['Factura', c['NUMERO FACTURA PROVEEDOR']],
      ['OC', c['NUMERO OC PROVEEDOR']],
      ['Tránsito', c.transito && ('Enviada ' + (c.transito.fecha || '') + ' · ' + (c.transito.usuario || ''))]);
    const conDatos = extra.filter(([, v]) => v);
    if (conDatos.length) izquierda.append(ficha('fa-flag', 'Estado y referencias', conDatos));
    return izquierda;
  }
  // Montos de un ítem, igual que el Excel (hoja Descripciones): valor unitario final, sub total sin FEE, FEE y total.
  const valorItem = v => { const s = String(v ?? '').trim(); if (!s) return null; const n = Number(s.replace(',', '.')); return Number.isFinite(n) ? n : null; };
  const redondear = n => Math.round(n * 100) / 100;
  function montosItem(i) {
    const unitario = valorItem(i.valor_unitario_final) ?? valorItem(i.valor_unitario);
    let subtotal = valorItem(i.valor_final);
    if (subtotal === null && unitario !== null) subtotal = redondear((valorItem(i.cantidad) ?? 0) * unitario);
    let total = valorItem(i.valor_total);
    if (total === null && subtotal !== null) total = redondear(subtotal * (1 + (valorItem(i.fee) ?? 0) / 100));
    return {unitario, subtotal, fee: total !== null && subtotal !== null ? redondear(total - subtotal) : null, total};
  }
  function fichaItems(c) {
    const caja = el('section', 'cc-ficha cn-items cn-items-tarjetas');
    const t = el('h4', 'cc-ficha-titulo');
    t.append(icono('fa-list-check'), el('span', null, 'Ítems de la cotización (' + (c.items || []).length + ')'));
    caja.append(t);
    const lista = el('div', 'cn-items-lista');
    const suma = {subtotal: 0, fee: 0};
    if (!(c.items || []).length) lista.append(el('p', 'cc-nota', 'Sin ítems registrados.'));
    (c.items || []).forEach(i => {
      const m = montosItem(i);
      suma.subtotal += m.subtotal || 0; suma.fee += m.fee || 0;
      const tarjeta = el('article', 'cn-item-card');
      tarjeta.append(el('div', 'cn-item-desc', i.texto || i.descripcion || '-'));
      const metricas = el('dl', 'cn-item-metricas');
      const meter = (texto, valor, extra) => {
        const d = el('div', 'cn-item-metrica' + (extra ? ' ' + extra : ''));
        d.append(el('dt', null, texto), el('dd', null, valor === null || valor === undefined || valor === '' ? '-' : String(valor)));
        metricas.append(d);
      };
      meter('Und', i.und || '-');
      meter('Cant.', i.cantidad || '-');
      meter('V. unitario', m.unitario === null ? '-' : dinero(m.unitario));
      meter('Sub total', m.subtotal === null ? '-' : dinero(m.subtotal));
      meter('FEE', m.fee === null ? '-' : dinero(m.fee));
      meter('Sub total + FEE', m.total === null ? '-' : dinero(m.total), 'total');
      tarjeta.append(metricas); lista.append(tarjeta);
    });
    caja.append(lista);
    if ((c.items || []).length) {
      const parciales = el('div', 'cn-subtotales');
      const linea = (texto, valor) => { const s = el('span', null, texto + ' '); s.append(el('strong', null, dinero(redondear(valor)))); return s; };
      parciales.append(linea('Sub total sin FEE', suma.subtotal), linea('FEE', suma.fee));
      caja.append(parciales);
    }
    const total = el('div', 'cn-total cn-total-items');
    total.append(el('span', null, 'Sub total + FEE'), el('strong', null, dinero(c.monto)));
    caja.append(total);
    return caja;
  }
  // ── Detalle completo: historial, movimientos y todos los datos ──
  let detalleSecuencia = 0;
  function cnTextoEvento(v) {
    if (v === null || v === undefined) return '';
    if (typeof v === 'string') return v;
    if (typeof v === 'number' || typeof v === 'boolean') return String(v);
    try { return JSON.stringify(v, null, 2); } catch (_) { return String(v); }
  }
  function cnDatoValor(v) {
    if (v === null || v === undefined || v === '') return {texto: '(vacío)', json: false};
    if (typeof v === 'boolean') return {texto: v ? 'Sí' : 'No', json: false};
    let objeto = (typeof v === 'object') ? v : null;
    if (!objeto && typeof v === 'string') {
      const t = v.trim();
      if ((t.startsWith('{') && t.endsWith('}')) || (t.startsWith('[') && t.endsWith(']'))) {
        try { const p = JSON.parse(t); if (p && typeof p === 'object') objeto = p; } catch (_) {}
      }
    }
    if (objeto) {
      try { return {texto: JSON.stringify(objeto, null, 2), json: true}; } catch (_) {}
    }
    return {texto: String(v), json: false};
  }
  function cnEventos(detalle) {
    const salida = [];
    const datos = detalle.datos || {};
    const agregar = (tipo, lista, titulo, usuario, detalleTxt) => {
      if (!Array.isArray(lista)) return;
      for (const ev of lista) {
        if (!ev || typeof ev !== 'object') continue;
        salida.push({fecha: String(ev.fecha || ''), ms: fechaValor(ev.fecha), tipo,
                     titulo: titulo(ev), usuario: usuario(ev) || '', detalle: detalleTxt(ev) || ''});
      }
    };
    agregar('Pago', datos._MOVIMIENTOS_PAGO, e => e.accion || 'Movimiento de pago', e => e.por, e => cnTextoEvento(e.detalle));
    agregar('Operación', datos._MOVIMIENTOS_OPERACION, e => e.accion || 'Movimiento de operación', e => e.por, e => cnTextoEvento(e.detalle));
    if (detalle.caja_chica) agregar('Caja Chica', detalle.caja_chica.historial, e => e.accion || 'Movimiento de Caja Chica',
      e => e.usuario || e.por, e => [e.estado ? 'Estado: ' + e.estado : '', e.motivo ? 'Motivo: ' + e.motivo : '', cnTextoEvento(e.detalle)].filter(Boolean).join(' · '));
    for (const c of (detalle.historial_cambios || [])) {
      const antes = cnTextoEvento(c.anterior).trim() || '(vacío)';
      const nuevo = cnTextoEvento(c.nuevo).trim() || '(vacío)';
      salida.push({fecha: String(c.fecha || ''), ms: fechaValor(c.fecha), tipo: 'Auditoría',
                   titulo: 'Cambio en ' + (c.campo || 'campo'), usuario: c.usuario || '',
                   detalle: antes + '  →  ' + nuevo});
    }
    salida.sort((a, b) => (b.ms || 0) - (a.ms || 0));
    return salida;
  }
  function cnHitos(detalle, c) {
    const d = detalle.datos || c || {};
    const hitos = [];
    const add = (valor, titulo, texto) => {
      if (!String(valor || '').trim()) return;
      hitos.push({fecha: String(valor).trim(), ms: fechaValor(valor), titulo, detalle: texto || ''});
    };
    const nombre = u => nombreDe(u || '');
    add(d.FECHA, 'Registro de la cotización', [d['SOLICITADO POR'] && 'Solicitado por ' + nombre(d['SOLICITADO POR']), d.GESTOR && 'Gestor ' + nombre(d.GESTOR)].filter(Boolean).join(' · '));
    add(d['FECHA COTIZADO'], 'Cotización generada', d['COTIZADO POR'] && 'Cotizado por ' + nombre(d['COTIZADO POR']));
    add(d['FECHA ENVIO CLIENTE'], 'Enviada al cliente', d['ENVIADO POR'] && 'Enviado por ' + nombre(d['ENVIADO POR']));
    add(d['FECHA APROBACION'], 'Aprobación del cliente', [d['APROBADO POR'] && 'Aprobado por ' + nombre(d['APROBADO POR']), d['TIPO GASTO APROBACION'] && 'Tipo: ' + d['TIPO GASTO APROBACION'], d['COMENTARIO APROBACION']].filter(Boolean).join(' · '));
    add(d['FECHA PAGO'], 'Pago registrado', [d['PAGADO POR'] && 'Pagado por ' + nombre(d['PAGADO POR']), d['MONTO PAGADO'] && 'Monto ' + dinero(d['MONTO PAGADO'])].filter(Boolean).join(' · '));
    add(d['FECHA FACTURA PROVEEDOR'], 'Factura del proveedor registrada', [d['NOMBRE DE PROVEEDOR'] && 'Proveedor: ' + d['NOMBRE DE PROVEEDOR'], d['NUMERO FACTURA PROVEEDOR'] && 'Factura ' + d['NUMERO FACTURA PROVEEDOR'], d['NUMERO OC PROVEEDOR'] && 'OC ' + d['NUMERO OC PROVEEDOR'], d['SUBTOTAL FACTURA PROVEEDOR'] && 'Subtotal ' + dinero(d['SUBTOTAL FACTURA PROVEEDOR'])].filter(Boolean).join(' · '));
    add(d['INICIO EJECUCION'], 'Inicio de ejecución');
    add(d['FIN EJECUCION'], 'Fin de ejecución');
    add(d['OP_FECHA_PROGRAMADA'], 'Programado en Operaciones', d.OP_RESPONSABLE && 'Responsable: ' + d.OP_RESPONSABLE);
    add(d['OP_FECHA_FIN'], 'Fecha fin en Operaciones');
    add(d['OP_CULMINADO_EN'], 'Culminado en Operaciones', d.OP_CULMINADO_POR && 'Por ' + nombre(d.OP_CULMINADO_POR));
    add(d['OP_DOCUMENTADO_EN'], 'Documentado en Operaciones', d.OP_DOCUMENTADO_POR && 'Por ' + nombre(d.OP_DOCUMENTADO_POR));
    add(d['OP_ANULADO_EN'], 'Anulado en Operaciones', [d.OP_ANULADO_POR && 'Por ' + nombre(d.OP_ANULADO_POR), d.OP_MOTIVO_ANULACION].filter(Boolean).join(' · '));
    add(d['FECHA ATENCION'], 'Atendido en Cotizaciones', d['ATENDIDO POR'] && 'Por ' + nombre(d['ATENDIDO POR']));
    add(d['FECHA APROBACION SUSTENTO'], 'Sustento aprobado', d['SUSTENTO APROBADO POR'] && 'Por ' + nombre(d['SUSTENTO APROBADO POR']));
    add(d['FECHA RECHAZO SUSTENTO'], 'Sustento rechazado', [d['SUSTENTO RECHAZADO POR'] && 'Por ' + nombre(d['SUSTENTO RECHAZADO POR']), d['OBSERVACION SUSTENTO']].filter(Boolean).join(' · '));
    add(d['FECHA REAPERTURA SUSTENTO'], 'Sustento reabierto', d['SUSTENTO REABIERTO POR'] && 'Por ' + nombre(d['SUSTENTO REABIERTO POR']));
    add(d['FECHA RECHAZO'], 'Rechazo', [d['RECHAZADO POR'] && 'Por ' + nombre(d['RECHAZADO POR']), d['MOTIVO RECHAZO']].filter(Boolean).join(' · '));
    add(d['FECHA CANCELACION'], 'Anulación', [d['CANCELADO POR'] && 'Por ' + nombre(d['CANCELADO POR']), d['MOTIVO CANCELACION']].filter(Boolean).join(' · '));
    add(d._LIQUIDACION_INGRESO, 'Ingreso a Liquidaciones');
    hitos.sort((a, b) => (a.ms || Number.MAX_SAFE_INTEGER) - (b.ms || Number.MAX_SAFE_INTEGER));
    return hitos;
  }
  function cnTimeline(eventos) {
    const ol = el('ol', 'cn-timeline');
    for (const ev of eventos) {
      const li = el('li');
      const cab = el('div', 'cn-timeline-cab');
      cab.append(el('span', 'cn-tl-tipo', ev.tipo));
      if (ev.fecha) cab.append(el('span', 'cn-timeline-fecha', fechaHoraCorta(ev.fecha)));
      if (ev.usuario) cab.append(el('span', 'cn-timeline-usuario', '· ' + nombreDe(ev.usuario)));
      li.append(cab);
      if (ev.titulo) li.append(el('div', 'cn-timeline-titulo', ev.titulo));
      if (ev.detalle) li.append(el('div', 'cn-timeline-det', ev.detalle));
      ol.append(li);
    }
    return ol;
  }
  function cnListaHitos(hitos) {
    const caja = el('div', 'cn-hitos');
    for (const h of hitos) {
      const fila = el('div', 'cn-hito');
      const fecha = el('span', 'cn-hito-fecha', fechaHoraCorta(h.fecha));
      const texto = el('span', 'cn-hito-texto');
      texto.append(el('strong', null, h.titulo));
      if (h.detalle) texto.append(el('small', null, h.detalle));
      fila.append(fecha, texto); caja.append(fila);
    }
    return caja;
  }
  function cnArchivos(detalle) {
    const d = detalle.datos || {};
    const vistos = new Set(), items = [];
    const add = (url, etiqueta) => {
      const u = String(url || '').trim();
      if (!u || vistos.has(u)) return;
      vistos.add(u); items.push({url: u, etiqueta});
    };
    add(d['ADJUNTO CORREO CLIENTE'], 'Correo de aprobación del cliente' + (d['NOMBRE CORREO CLIENTE'] ? ' · ' + d['NOMBRE CORREO CLIENTE'] : ''));
    add(d['ADJUNTO COTIZACION PROVEEDOR'], 'Cotización del proveedor');
    add(d['ADJUNTO FACTURA PROVEEDOR'], 'Factura del proveedor' + (d['NUMERO FACTURA PROVEEDOR'] ? ' · ' + d['NUMERO FACTURA PROVEEDOR'] : ''));
    add(d['ADJUNTO OC PROVEEDOR'], 'OC del proveedor' + (d['NUMERO OC PROVEEDOR'] ? ' · ' + d['NUMERO OC PROVEEDOR'] : ''));
    const fotos = new Set();
    if (d['FOTO PAGO']) fotos.add(String(d['FOTO PAGO']).trim());
    for (const u of (Array.isArray(d._FOTOS_PAGO) ? d._FOTOS_PAGO : [])) if (typeof u === 'string' && u.trim()) fotos.add(u.trim());
    [...fotos].forEach((u, i) => add(u, 'Voucher de pago' + (fotos.size > 1 ? ' ' + (i + 1) : '')));
    for (const r of (Array.isArray(d._PROVEEDOR_REGISTROS) ? d._PROVEEDOR_REGISTROS : [])) {
      if (!r || typeof r !== 'object') continue;
      const urls = Array.isArray(r.urls) ? r.urls : [r.url];
      const etiqueta = ['Factura ' + (r.factura || 'del proveedor'), r.oc ? 'OC ' + r.oc : '', r.subtotal ? dinero(r.subtotal) : ''].filter(Boolean).join(' · ');
      for (const u of urls) add(u, etiqueta);
    }
    for (const [i, u] of (Array.isArray(d._PROVEEDOR_FACTURAS) ? d._PROVEEDOR_FACTURAS : []).entries()) add(u, 'Factura del proveedor ' + (i + 1));
    for (const [i, u] of (Array.isArray(d._PROVEEDOR_OCS) ? d._PROVEEDOR_OCS : []).entries()) add(u, 'OC del proveedor ' + (i + 1));
    add(d._SUSTENTO_PDF, 'Ficha de sustento (PDF)');
    for (const [i, e] of (Array.isArray(d._EVIDENCIAS_LIQUIDACION) ? d._EVIDENCIAS_LIQUIDACION : []).entries()) {
      if (typeof e === 'string') add(e, 'Evidencia de liquidación ' + (i + 1));
      else if (e && typeof e === 'object') add(e.url || e.url_archivo, 'Evidencia de liquidación' + (e.nombre ? ' · ' + e.nombre : ' ' + (i + 1)));
    }
    add(d.OP_COMPROBANTE_FOTO, 'Comprobante de Operaciones');
    add(d.OP_EXTORNO_FOTO, 'Foto de extorno');
    const caja = detalle.caja_chica;
    if (caja) {
      if (caja.revision && caja.revision.archivo) add('/api/caja-chica/' + caja.id + '/correo-validacion', 'Correo de validación de Caja Chica · ' + caja.revision.archivo);
      if (caja.deposito_foto) add('/api/caja-chica/deposito/' + caja.id + '/' + encodeURIComponent(caja.deposito_foto), 'Voucher de depósito de Caja Chica · ' + (caja.codigo || ''));
    }
    return items;
  }
  function cnTodosLosDatos(d) {
    const campos = Object.keys(d).sort((a, b) => a.localeCompare(b, 'es'));
    const visibles = campos.filter(k => k !== 'ITEMS_JSON');
    const normales = visibles.filter(k => !k.startsWith('_'));
    const internos = visibles.filter(k => k.startsWith('_'));
    const crearLista = lista => {
      const dl = el('dl', 'cn-todos-datos');
      for (const k of lista) {
        const fila = el('div', 'cn-dato');
        const dt = el('dt', null, k);
        const valor = cnDatoValor(d[k]);
        const dd = el('dd', valor.json ? 'cn-json' : null, valor.texto);
        fila.append(dt, dd); dl.append(fila);
      }
      return dl;
    };
    const cont = document.createDocumentFragment();
    if (normales.length) cont.append(crearLista(normales));
    if (internos.length) cont.append(el('h5', 'cn-subtitulo cn-datos-internos-titulo', 'Datos internos y técnicos'), crearLista(internos));
    if (!visibles.length) cont.append(el('p', 'cc-nota', 'Sin datos registrados.'));
    else if (campos.includes('ITEMS_JSON')) cont.append(el('p', 'cc-nota cn-nota-items', 'La lista de ítems (ITEMS_JSON) se muestra en la sección «Ítems de la cotización».'));
    return cont;
  }
  function cnCajaChica(caja) {
    const card = el('section', 'cc-ficha cn-caja-cc');
    const h = el('h4', 'cc-ficha-titulo'); h.append(icono('fa-wallet'), el('span', null, 'Caja Chica vinculada')); card.append(h);
    const filas = el('dl', 'cc-ficha-datos');
    const row = (k, v) => { if (v === undefined || v === null || v === '') return; const f = el('div', 'cc-ficha-fila'); f.append(el('dt', null, k), el('dd', null, v)); filas.append(f); };
    row('Solicitud', (() => { const a = el('a', 'cc-codigo-link', caja.codigo || ('Solicitud ' + caja.id)); a.href = '/caja-chica/#solicitud-' + caja.id; a.target = '_blank'; a.rel = 'noopener'; return a; })());
    row('Estado', caja.estado || '');
    row('Total', caja.total && dinero(caja.total));
    row('Técnico', caja.tecnico || '');
    row('Proyecto', caja.proyecto || '');
    row('Creada', caja.creado && fechaHoraCorta(caja.creado));
    row('Validada', caja.validado_en ? fechaHoraCorta(caja.validado_en) + ((caja.validado_por_nombre || caja.validado_por) ? ' · ' + nombreDe(caja.validado_por_nombre || caja.validado_por) : '') : '');
    row('Depositada', caja.depositado_en ? fechaHoraCorta(caja.depositado_en) + (caja.deposito_monto ? ' · ' + dinero(caja.deposito_monto) : '') : '');
    if (caja.revision && caja.revision.cotizacion) row('Cotización', caja.revision.cotizacion);
    if (caja.motivo_rechazo) row('Motivo de rechazo', caja.motivo_rechazo);
    card.append(filas);
    if (Array.isArray(caja.items) && caja.items.length) {
      const sub = el('div', 'cn-cc-items');
      for (const it of caja.items) {
        const linea = el('div', 'cn-cc-item');
        linea.append(el('strong', null, 'Ítem ' + it.numero + ' · ' + (it.tipo_gasto || '')), el('span', null, dinero(it.monto) + ' · ' + (it.estado || '')));
        if (it.descripcion) linea.append(el('small', null, it.descripcion));
        sub.append(linea);
      }
      card.append(sub);
    }
    return card;
  }
  async function cnCargarDetalleExtra(c, extra, secuencia) {
    try {
      const r = await fetch('/api/cot-new/detalle?key=' + encodeURIComponent(c.key));
      const det = await r.json().catch(() => ({}));
      if (secuencia !== detalleSecuencia) return;
      if (!r.ok) throw Error(det.error || 'No se pudo cargar el detalle.');
      const datos = det.datos || {};
      const eventos = cnEventos(det), hitos = cnHitos(det, c);
      const hist = el('section', 'cc-ficha cn-historial');
      const hh = el('h4', 'cc-ficha-titulo'); hh.append(icono('fa-clock-rotate-left'), el('span', null, 'Historial y movimientos')); hist.append(hh);
      const subMov = el('div', 'cn-subseccion');
      subMov.append(el('h5', 'cn-subtitulo', 'Movimientos registrados · ' + eventos.length));
      if (eventos.length) subMov.append(cnTimeline(eventos)); else subMov.append(el('p', 'cc-nota', 'Sin movimientos registrados en la bitácora.'));
      hist.append(subMov);
      const subHitos = el('div', 'cn-subseccion');
      subHitos.append(el('h5', 'cn-subtitulo', 'Hitos y fechas del caso · ' + hitos.length));
      if (hitos.length) subHitos.append(cnListaHitos(hitos)); else subHitos.append(el('p', 'cc-nota', 'Sin fechas registradas.'));
      hist.append(subHitos);

      const datosCard = el('section', 'cc-ficha cn-todos-card');
      const hd = el('h4', 'cc-ficha-titulo'); hd.append(icono('fa-database'), el('span', null, 'Todos los datos (' + Object.keys(datos).length + ' campos)')); datosCard.append(hd, cnTodosLosDatos(datos));

      const nodos = [hist, datosCard];
      const archivos = cnArchivos(det);
      if (archivos.length) {
        const ac = el('section', 'cc-ficha cn-archivos-card');
        const ha = el('h4', 'cc-ficha-titulo'); ha.append(icono('fa-paperclip'), el('span', null, 'Archivos y enlaces (' + archivos.length + ')')); ac.append(ha);
        const ul = el('ul', 'cn-archivos');
        for (const a of archivos) {
          const li = el('li'), link = el('a');
          link.href = a.url; link.target = '_blank'; link.rel = 'noopener';
          link.append(icono('fa-up-right-from-square'), el('span', null, a.etiqueta));
          li.append(link); ul.append(li);
        }
        ac.append(ul); nodos.push(ac);
      }
      if (det.caja_chica) nodos.push(cnCajaChica(det.caja_chica));
      extra.replaceChildren(...nodos);
    } catch (e) {
      if (secuencia !== detalleSecuencia) return;
      extra.replaceChildren(el('p', 'cc-alerta', 'No se pudo cargar el historial completo: ' + e.message));
    }
  }
  function verDetalle(c) {
    cerrarDesplegable();
    $('cc-solicitud-titulo').textContent = [c['N° COTIZACION'] || c.key, CLIENTES[c.familia] || c.CLIENTE].filter(Boolean).join(' · ');
    const acciones = $('cn-dialogo-acciones');
    acciones.querySelectorAll('.cn-redondo').forEach(b => b.remove());
    const listaAcciones = accionesDe(c);
    if (puedeAdminCampos) listaAcciones.push(['Campos', 'cn-neutro', 'fa-user-pen', () => editarCampos(c)]);
    const botonesDetalle = [botonEntregables(c, 'cn-grande')];
    const menuAcciones = botonAcciones(listaAcciones, 'cn-grande');
    if (menuAcciones) botonesDetalle.push(menuAcciones);
    acciones.prepend(...botonesDetalle);
    const izquierda = fichasDetalle(c), derecha = el('div', 'cc-validacion-derecha'); derecha.append(fichaItems(c));
    if (c.pestanas?.includes('transito')) {
      const comprobante = ficha('fa-receipt', 'Comprobante de depósito', [
        ['Fecha de pago', c['FECHA PAGO']],
        ['Monto pagado', c['MONTO PAGADO'] && dinero(c['MONTO PAGADO'])],
      ]);
      const depositos = (c.depositos_cc || []).filter(d => d.foto);
      const fotosPago = fotosDeposito(c);
      if (fotosPago.length) fotosPago.forEach(f => comprobante.append(capturaDeposito(f.url, f.titulo)));
      else if (!depositos.length) comprobante.append(capturaDeposito(''));
      for (const deposito of depositos) {
        comprobante.append(capturaDeposito(deposito.foto, 'Depósito de Caja Chica · ' + deposito.codigo));
      }
      derecha.append(comprobante);
    }
    const columnasDetalle = el('div', 'cc-validacion-columnas'); columnasDetalle.append(izquierda, derecha);
    const extra = el('div', 'cn-detalle-extra');
    extra.append(el('p', 'cc-nota', 'Cargando historial, movimientos y todos los datos…'));
    const completo = el('div', 'cn-detalle-completo');
    completo.append(columnasDetalle, extra);
    $('cc-solicitud-contenido').replaceChildren(completo);
    if (!dialogo.open) dialogo.showModal();
    const secuencia = ++detalleSecuencia;
    cnCargarDetalleExtra(c, extra, secuencia);
  }

  // ── Pintar ──
  const resumenPlata = s => 'S/ ' + s.toLocaleString('es-PE', {minimumFractionDigits: s >= 1000 || !s ? 0 : 2, maximumFractionDigits: s >= 1000 ? 0 : 2});
  // Botón superior: solo tiene sentido en Proveedor.
  function actualizarCargados() {
    if (!botonCargadas) return;
    const aplica = tab === 'oc';
    botonCargadas.hidden = !aplica;
    botonCargadas.setAttribute('aria-pressed', String(aplica && soloCargadas));
    botonCargadas.querySelector('.cc-cuenta').textContent = delCliente().filter(c => coincideFiltros(c) && cargadoProveedor(c) && enPestana(c, 'oc')).length;
  }
  function pintar() {
    cerrarDesplegable();
    pintarCliente();
    actualizarCargados();
    if (botonPendientes) {
      botonPendientes.setAttribute('aria-pressed', soloPendientes);
      botonPendientes.querySelector('.cc-cuenta').textContent = delCliente()
        .filter(c => coincideFiltros(c) && enPestana(c, tab) && c.pestanas.includes('pendientes')).length;
    }
    document.querySelectorAll('.cn-tab').forEach(b => { b.classList.toggle('activa', b.dataset.tab === tab); b.setAttribute('aria-selected', b.dataset.tab === tab); });
    const porPestana = new Map();
    const conteo = pestana => {
      if (!porPestana.has(pestana)) porPestana.set(pestana, filasPestana(pestana));
      return porPestana.get(pestana);
    };
    document.querySelectorAll('[data-cuenta]').forEach(n => { n.textContent = conteo(n.dataset.cuenta).length; });
    document.querySelectorAll('[data-plata]').forEach(p => {
      const suma = conteo(p.dataset.plata).reduce((t, c) => t + Number(c.monto || 0), 0);
      p.textContent = resumenPlata(suma); p.title = 'Total: ' + dinero(suma);
    });
    pintarEncabezado();
    const lista = $('cn-lista'); lista.replaceChildren();
    const visibles = base();
    // Lo marcado que ya no se ve (otra pestaña, filtro o búsqueda) se desmarca.
    const clavesVisibles = new Set(visibles.map(c => c.key));
    for (const k of seleccionadas) if (!clavesVisibles.has(k)) seleccionadas.delete(k);
    // El botón de eliminar solo aparece cuando hay cotizaciones marcadas.
    if (botonEliminar) { botonEliminar.disabled = eliminando || !seleccionadas.size; botonEliminar.hidden = !seleccionadas.size; }
    $('cc-excel').disabled = !cotizaciones.length;
    if (!visibles.length) {
      const hay = soloPendientes || soloCargadas || ocultarAntiguos || Object.keys(filtros).length || Object.keys(busquedas).length || $('cc-buscar').value.trim();
      lista.append(el('p', 'cc-vacio', hay ? 'Ninguna cotización coincide con los filtros.' : 'No hay cotizaciones en esta etapa.'));
      return;
    }
    const cols = columnasTab();
    for (const c of visibles) {
      const fila = el('div', 'cc-card cc-resumen cc-fila-solicitud');
      const controles = el('span', 'cc-acciones-rapidas cc-col-acciones');
      const botones = [botonEntregables(c)];
      const menuAcciones = botonAcciones(accionesDe(c));
      if (menuAcciones) botones.push(menuAcciones);
      if (botones.length === 1) botones.push(botonRedondo(['Ver detalle', 'cn-neutro', 'fa-eye', () => verDetalle(c)]));
      controles.append(...botones);
      if (puedeEliminar) {
        const celda = el('span', 'cc-seleccion');
        const check = Object.assign(el('input'), {type: 'checkbox', checked: seleccionadas.has(c.key)});
        check.setAttribute('aria-label', 'Seleccionar ' + (c['N° COTIZACION'] || c.key));
        check.addEventListener('change', () => { if (check.checked) seleccionadas.add(c.key); else seleccionadas.delete(c.key); pintar(); });
        celda.append(check);
        fila.append(celda);
      }
      fila.append(controles);
      for (const id of cols) { const col = COLUMNAS[id]; fila.append(col.celda ? col.celda(c) : el('span', col.clase || null, col.texto(c))); }
      fila.addEventListener('click', e => { if (!e.target.closest('button,a,input')) verDetalle(c); });
      lista.append(fila);
    }
  }

  // ── Cliente (píldora) ──
  const botonCliente = $('cn-cliente-btn'), menuCliente = $('cn-cliente-menu');
  const cerrarCliente = () => { menuCliente.hidden = true; botonCliente.setAttribute('aria-expanded', 'false'); };
  const opcionesCliente = [['', 'Todos los clientes'], ...Object.entries(CLIENTES)].map(([valor, texto]) => {
    const b = el('button', 'cc-proyecto-opcion'); b.type = 'button'; b.setAttribute('role', 'option'); b.dataset.valor = valor;
    const punto = el('span', 'cc-proyecto-punto ' + (valor ? 'project-badge--' + valor.toLowerCase() : 'cc-proyecto-todos'));
    b.append(icono('fa-check cc-proyecto-check'), punto, el('span', null, texto), el('span', 'cc-proyecto-cuenta', '0'));
    b.addEventListener('click', () => { cerrarCliente(); cliente = valor; pintar(); });
    menuCliente.append(b); return b;
  });
  botonCliente.addEventListener('click', e => { e.stopPropagation(); const abrir = menuCliente.hidden; menuCliente.hidden = !abrir; botonCliente.setAttribute('aria-expanded', String(abrir)); });
  document.addEventListener('click', e => { if (!menuCliente.hidden && !menuCliente.contains(e.target)) cerrarCliente(); });
  function pintarCliente() {
    $('cc-proyecto-texto').textContent = cliente ? CLIENTES[cliente] : 'Todos los clientes';
    botonCliente.closest('.cc-proyecto-pill').classList.toggle('activo', !!cliente);
    opcionesCliente.forEach(b => {
      b.setAttribute('aria-selected', String(b.dataset.valor === cliente));
      b.lastChild.textContent = sinAntiguos(cotizaciones).filter(c => !b.dataset.valor || c.familia === b.dataset.valor).length;
    });
  }

  // ── Exportar ──
  const excel = $('cc-excel'), menuExportar = $('cn-exportar-menu');
  const cerrarExportar = () => { menuExportar.hidden = true; excel.setAttribute('aria-expanded', 'false'); };
  excel.addEventListener('click', e => {
    e.stopPropagation();
    if (!menuExportar.hidden) return cerrarExportar();
    $('cn-exportar-pestana').textContent = NOMBRE_TAB[tab] + ' · ' + base().length + ' cotizaciones';
    $('cn-exportar-todo').textContent = 'Todas las pestañas · ' + delCliente().length + ' cotizaciones';
    menuExportar.hidden = false; excel.setAttribute('aria-expanded', 'true');
  });
  document.addEventListener('click', e => { if (!menuExportar.hidden && !menuExportar.contains(e.target)) cerrarExportar(); });
  menuExportar.querySelectorAll('.cc-exportar-opcion').forEach(o => o.addEventListener('click', async () => {
    cerrarExportar();
    const todo = o.dataset.alcance === 'todo', ids = (todo ? delCliente() : base()).map(c => c.id);
    if (!ids.length || excel.disabled) return;
    const carga = $('cn-exportar-carga'), estado = $('cn-exportar-estado');
    excel.disabled = true; excel.setAttribute('aria-busy', 'true');
    carga.hidden = false; estado.textContent = 'Preparando el Excel de ' + ids.length + (ids.length === 1 ? ' cotización…' : ' cotizaciones…');
    try {
      const r = await fetch('/api/cot-new/exportar', {method: 'POST', headers: {'Content-Type': 'application/json'},
        body: JSON.stringify(MODULO === 'cotizaciones' ? ids : {ids, modulo: MODULO})});
      if (!r.ok) throw Error('No se pudo exportar.');
      estado.textContent = 'Descargando el archivo…';
      const prefijo = MODULO === 'cotizaciones' ? 'Cotizaciones' : (MODULO === 'proveedor' ? 'Proveedor' : 'Compras');
      descargar(await r.blob(), todo ? prefijo + '.xlsx' : prefijo + '-' + NOMBRE_TAB[tab] + '.xlsx');
    } catch (e) { avisar(e.message); } finally { carga.hidden = true; estado.textContent = ''; excel.removeAttribute('aria-busy'); excel.disabled = false; }
  }));
  function descargar(blob, nombre) {
    const a = el('a'); a.href = URL.createObjectURL(blob); a.download = nombre; document.body.append(a); a.click(); a.remove();
    setTimeout(() => URL.revokeObjectURL(a.href), 1000);
  }

  // ── Tuerca ──
  function actualizarRegularizacion() {
    const opcion = document.querySelector('#cn-ajustes-menu [data-accion="regularizacion"]');
    if (opcion) {
      opcion.classList.toggle('activo', modoRegularizacion);
      opcion.setAttribute('aria-checked', String(modoRegularizacion));
    }
  }
  function actualizarAntiguos() {
    const txt = $('cn-antiguos-txt');
    if (txt) txt.textContent = ocultarAntiguos ? 'Mostrar históricos' : 'Ocultar históricos';
    const icono = $('cn-antiguos-icono');
    if (icono) icono.className = 'fa-solid ' + (ocultarAntiguos ? 'fa-eye' : 'fa-eye-slash');
    const opcion = document.querySelector('#cn-ajustes-menu [data-accion="antiguos"]');
    if (opcion) opcion.classList.toggle('activo', ocultarAntiguos);
  }
  const ajustes = $('cn-ajustes-btn'), menu = $('cn-ajustes-menu');
  const cerrarMenu = () => { menu.hidden = true; ajustes.setAttribute('aria-expanded', 'false'); };
  ajustes.addEventListener('click', e => { e.stopPropagation(); const abrir = menu.hidden; menu.hidden = !abrir; ajustes.setAttribute('aria-expanded', String(abrir)); });
  document.addEventListener('click', e => { if (!menu.hidden && !menu.contains(e.target)) cerrarMenu(); });
  menu.addEventListener('click', async e => {
    const opcion = e.target.closest('[data-accion]'); if (!opcion) return;
    e.stopPropagation(); cerrarMenu();
    const a = opcion.dataset.accion;
    if (a === 'regularizacion') {
      try {
        const r = await fetch('/api/regularizacion/Cotizaciones', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({activo: !modoRegularizacion})});
        const j = await r.json().catch(() => ({}));
        if (!r.ok) throw Error(j.error || 'No se pudo cambiar el modo regularización.');
        modoRegularizacion = !!j.activo;
        actualizarRegularizacion();
        await cargar();
        avisar(modoRegularizacion ? 'Modo regularización ACTIVADO para casos del 01/11/2026 al 15/12/2026.' : 'Modo regularización desactivado.');
      } catch (err) { avisar(err.message); }
      return;
    }
    if (a === 'antiguos') {
      ocultarAntiguos = !ocultarAntiguos;
      try { localStorage.setItem('cn-ocultar-antiguos', ocultarAntiguos ? '1' : '0'); } catch (_) {}
      actualizarAntiguos();
      pintar();
    }
  });

  document.querySelectorAll('.cn-tab').forEach(b => b.addEventListener('click', () => {
    seleccionarPestana(b.dataset.tab);
    pintar();
  }));
  function seleccionarPestana(valor) {
    tab = valor; filtros = {}; busquedas = {}; soloCargadas = false;
    try { localStorage.setItem(CLAVE_TAB, tab); } catch (_) {}
  }
  $('cc-buscar').addEventListener('input', pintar);
  botonPendientes?.addEventListener('click', () => { soloPendientes = !soloPendientes; pintar(); });
  botonCargadas?.addEventListener('click', () => { soloCargadas = !soloCargadas; pintar(); });
  $('cn-nueva')?.addEventListener('click', nuevoRegistro);
  document.addEventListener('keydown', e => { if (e.key === 'Escape') { $('cn-filtro').hidden = true; cerrarMenu(); cerrarExportar(); cerrarCliente(); cerrarDesplegable(); } });

  botonEliminar?.addEventListener('click', async () => {
    const keys = [...seleccionadas];
    if (!keys.length || eliminando) return;
    const texto = keys.length === 1 ? '¿Eliminar la cotización seleccionada?' : '¿Eliminar las ' + keys.length + ' cotizaciones seleccionadas?';
    if (!await (window.nucleusConfirm ? window.nucleusConfirm(texto) : confirm(texto))) return;
    eliminando = true; botonEliminar.disabled = true;
    try {
      const r = await fetch('/api/cot-new/eliminar', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({keys})});
      const j = await r.json().catch(() => ({}));
      if (!r.ok || j.error) throw Error(j.error || 'No se pudieron eliminar las cotizaciones.');
      const borradas = new Set(keys);
      cotizaciones = cotizaciones.filter(c => !borradas.has(c.key));
      seleccionadas.clear();
    } catch (e) { avisar(e.message); } finally { eliminando = false; pintar(); }
  });

  async function cargar() {
    try {
      const r = await fetch('/api/cot-new/lista' + (MODULO === 'cotizaciones' ? '' : '?modulo=' + encodeURIComponent(MODULO))); const j = await r.json().catch(() => ({}));
      if (!r.ok || !Array.isArray(j.cotizaciones)) {
        $('cn-lista').replaceChildren(el('p', 'cc-alerta', j.error || 'No se pudieron cargar las cotizaciones.'));
        return false;
      }
      cotizaciones = j.cotizaciones; usuarios = j.usuarios || {};
      modoRegularizacion = !!j.regularizacion;
      actualizarRegularizacion();
      actualizarAntiguos();
      pintar();
      return true;
    } catch (_) {
      $('cn-lista').replaceChildren(el('p', 'cc-alerta', 'No se pudo conectar con el servidor. Recarga la página.'));
      return false;
    }
  }
  pintarEncabezado();
  actualizarAntiguos();
  cargar();
})();
