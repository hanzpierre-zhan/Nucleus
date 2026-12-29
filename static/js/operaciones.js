/* Operaciones · casos de cotizaciones aprobadas, mismo diseño y tabla que Cotizaciones. */
(() => {
  'use strict';
  const $ = id => document.getElementById(id);
  const el = (tag, cls, texto) => { const n = document.createElement(tag); if (cls) n.className = cls; if (texto !== undefined) n.textContent = texto; return n; };
  const icono = nombre => { const i = el('i', 'fa-solid ' + nombre); i.setAttribute('aria-hidden', 'true'); return i; };
  const dinero = v => 'S/ ' + Number(v || 0).toLocaleString('es-PE', {minimumFractionDigits: 2, maximumFractionDigits: 2});
  const avisar = m => (window.nucleusAlert || alert)(m);
  const seccion = document.querySelector('.op-gestion');
  const MODULO = String(seccion.dataset.modulo || 'operaciones').trim().toLowerCase();
  const API = '/api/' + MODULO;
  const puedeGestionar = seccion.dataset.gestionar === 'si';
  const dialogo = $('cc-solicitud-dialogo');
  const CLIENTES = {CLARO: 'Claro', ENTEL: 'Entel', INTEGRATEL: 'Integratel', PEXT: 'PEXT'};
  const TABS = [...document.querySelectorAll('.op-tab')].map(b => b.dataset.tab);
  const NOMBRE_TAB = {pdt_presupuesto: 'Pdt. de Presupuesto', pdt_programar: 'Pdt. Programar', en_ejecucion: 'En Ejecución', culminado: 'Culminado', documentado: 'Documentado', extorno: 'Extorno', culminados: 'Culminados', en_proceso: 'En proceso', por_documentar: 'Por documentar'};
  let casos = [], supervisores = {}, estatusCatalogo = [], tab = TABS[0] || 'pdt_programar', busqueda = '', cliente = '';
  let modoRegularizacion = false;
  let ocultarAntiguos = false;
  try { ocultarAntiguos = localStorage.getItem('op-ocultar-antiguos') === '1'; } catch (_) {}
  const ETAPAS_ESPEJO = ['pdt_programar', 'en_ejecucion', 'culminado'];
  // En regularización el caso se ve en su etapa y en las siguientes del flujo.
  // Cuando se regulariza y avanza de etapa, deja de mostrarse en las anteriores.
  const enPestana = (c, pestana) => {
    if (pestana === 'en_proceso') return ['pdt_programar', 'en_ejecucion'].includes(c.estado);
    if (pestana === 'por_documentar') return c.estado === 'culminado';
    if (pestana === 'culminados') return ['culminado', 'documentado'].includes(c.estado);
    if (c.estado === pestana) return true;
    if (!modoRegularizacion || !c.regularizable) return false;
    const actual = ETAPAS_ESPEJO.indexOf(c.estado);
    const destino = ETAPAS_ESPEJO.indexOf(pestana);
    return actual >= 0 && destino > actual;
  };
  const regularizableEnTab = c => modoRegularizacion && c.regularizable
    && ETAPAS_ESPEJO.includes(c.estado) && enPestana(c, tab);
  let orden = null, filtros = new Map(), busquedas = {};
  const seleccionadas = new Set();
  const CLAVE_TAB = MODULO === 'documentacion' ? 'doc-tab' : 'op-tab';
  try { const guardado = localStorage.getItem(CLAVE_TAB); if (TABS.includes(guardado)) tab = guardado; } catch (_) {}
  const hoy = () => { const d = new Date(); d.setMinutes(d.getMinutes() - d.getTimezoneOffset()); return d.toISOString().slice(0, 10); };

  function fechaValor(t) {
    const s = String(t || '').trim();
    if (!s) return null;
    const m = s.match(/^(\d{4})-(\d{2})-(\d{2})(?:[ T](\d{2}):(\d{2}))?/);
    if (!m) return null;
    return new Date(+m[1], m[2] - 1, +m[3], +(m[4] || 0), +(m[5] || 0));
  }
  function fechaTexto(t) {
    const v = fechaValor(t);
    return v ? v.toLocaleDateString('es-PE') : (t || '-');
  }
  function fechaHoraTexto(t) {
    const s = String(t || '').trim();
    const m = s.match(/^(\d{4})-(\d{2})-(\d{2})(?:[ T](\d{2}):(\d{2}))?/);
    if (!m) return s || '-';
    const fecha = m[3] + '/' + m[2] + '/' + m[1];
    return m[4] ? fecha + ' ' + m[4] + ':' + m[5] : fecha;
  }
  function tiempoHoras(c) {
    const inicio = fechaValor(c.fecha_programada);
    if (!inicio) return null;
    let fin = new Date();
    if (['culminado', 'documentado'].includes(c.estado) && c.fecha_fin) {
      const f = fechaValor(c.fecha_fin);
      if (f) fin = f;
    } else if (c.estado === 'extorno' && c.anulado_en) {
      const f = fechaValor(c.anulado_en);
      if (f) fin = f;
    }
    return Math.max(0, (fin - inicio) / 3600000);
  }
  function textoDuracion(horas) {
    const h = Math.max(0, Math.floor(horas));
    if (h < 24) return h + 'h';
    const d = Math.floor(h / 24), rh = h % 24;
    return d + 'd' + (rh ? ' ' + rh + 'h' : '');
  }
  function nivelTiempo(horas) {
    if (horas < 6) return 'azul';
    if (horas < 16) return 'ambar';
    if (horas < 24) return 'naranja';
    return 'rojo';
  }
  const plano = t => String(t ?? '').normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase();
  const clienteTexto = c => CLIENTES[c.cliente] || c.cliente_nombre || c.cliente || '-';
  const etiquetaEstado = c => c.estado_texto || c.estado || '-';
  const estadoOperacionTexto = c => NOMBRE_TAB[c.estado] || c.estado_texto || c.estado || '-';
  const refacturableTexto = c => c.refacturable === true ? 'Sí' : (c.refacturable === false ? 'No' : 'Sin dato');
  function claseEstatus(c) {
    const e = plano(c.estatus || '');
    if (e.includes('incidencia') || e.includes('pendiente')) return 'op-sub-rojo';
    if (e.includes('reprogramado')) return 'op-sub-ambar';
    if (e.includes('programado') && !e.includes('reprogramado')) return 'op-sub-azul';
    if (e.includes('devolución') || e.includes('devolucion') || e.includes('conforme')) return 'op-sub-verde';
    return 'op-sub-neutro';
  }

  function textoExtra(c) {
    if (c.estado === 'pdt_presupuesto') return 'Esperando depósito / OC';
    if (c.estado === 'pdt_programar') return 'Sin ejecución';
    if (c.estado === 'en_ejecucion') {
      const pref = (c.reprogramaciones || []).length ? 'Reprogramado: ' : 'Programado: ';
      return pref + fechaTexto(c.fecha_programada) + (c.responsable ? ' · ' + c.responsable : '');
    }
    if (c.estado === 'culminado') return 'Fin: ' + fechaTexto(c.fecha_fin);
    if (c.estado === 'documentado') {
      const fotos = Array.isArray(c.reporte?.fotos) ? c.reporte.fotos.length : 0;
      return fotos + (fotos === 1 ? ' foto' : ' fotos') + (c.reporte?.fecha ? ' · ' + fechaTexto(c.reporte.fecha) : '');
    }
    if (c.estado === 'extorno') {
      return c.extorno_estado === 'Extornado' ? 'Extornado: ' + fechaTexto(c.extorno_fecha) : 'Pendiente de extorno';
    }
    return '-';
  }
  function celdaExtra(c) {
    if (c.estado === 'pdt_presupuesto') return el('span', null, 'Esperando depósito / OC');
    if (c.estado === 'pdt_programar') return el('span', null, 'Sin ejecución');
    if (c.estado === 'en_ejecucion') {
      const caja = el('span', 'op-doble');
      const pref = (c.reprogramaciones || []).length ? 'Reprogramado: ' : 'Programado: ';
      caja.append(el('strong', null, pref + fechaTexto(c.fecha_programada)));
      if (c.responsable) caja.append(el('small', null, c.responsable));
      return caja;
    }
    if (c.estado === 'culminado') return el('span', 'op-fecha', 'Fin: ' + fechaTexto(c.fecha_fin));
    if (c.estado === 'documentado') {
      const fotos = Array.isArray(c.reporte?.fotos) ? c.reporte.fotos.length : 0;
      const caja = el('span', 'op-doble');
      caja.append(el('strong', null, fotos + (fotos === 1 ? ' foto' : ' fotos')));
      if (c.reporte?.fecha) caja.append(el('small', null, fechaTexto(c.reporte.fecha)));
      return caja;
    }
    if (c.estado === 'extorno') return el('span', 'op-fecha', c.extorno_estado === 'Extornado' ? 'Extornado: ' + fechaTexto(c.extorno_fecha) : 'Pendiente de extorno');
    return el('span', null, '-');
  }

  const COLS = {
    cotizacion: {titulo: 'N.° cotización', ancho: 'minmax(145px, 1.1fr)', texto: c => c.cotizacion || c.key, orden: c => c.cotizacion || c.key, celda: c => {
      const a = el('a', 'cc-codigo-link', c.cotizacion || c.key); a.href = '#op-' + c.id;
      a.addEventListener('click', e => { e.preventDefault(); verDetalle(c); }); return a;
    }},
    cliente: {titulo: 'Cliente', ancho: 'minmax(95px, .75fr)', texto: clienteTexto, orden: clienteTexto, celda: c => {
      const nombre = CLIENTES[c.cliente];
      return el('span', nombre ? 'project-badge project-badge--' + c.cliente.toLowerCase() : null, nombre || clienteTexto(c));
    }},
    site: {titulo: 'Nombre del site', ancho: 'minmax(150px, 1.2fr)', texto: c => c.site || '-', celda: c => el('span', null, c.site || '-')},
    wo: {titulo: 'Número de Ticket', ancho: 'minmax(130px, 1fr)', texto: c => c.wo || '-', celda: c => el('span', null, c.wo || '-')},
    motivo: {titulo: 'Descripción', ancho: 'minmax(200px, 1.8fr)', texto: c => c.motivo || '-', celda: c => el('span', 'op-motivo', c.motivo || '-')},
    supervisor: {titulo: 'Supervisor', ancho: 'minmax(150px, 1.2fr)', texto: c => c.supervisor || '-', celda: c => el('span', null, c.supervisor || '-')},
    tipo_gasto: {titulo: 'Tipo de gasto', ancho: 'minmax(110px, .8fr)', texto: c => c.tipo_gasto || '-', celda: c => el('span', null, c.tipo_gasto || '-')},
    refacturable: {titulo: '¿Es refacturable?', ancho: 'minmax(125px, .85fr)', texto: c => refacturableTexto(c),
      orden: c => c.refacturable === true ? 1 : (c.refacturable === false ? 0 : -1),
      celda: c => {
        const chip = el('span', 'op-refact-chip ' + (c.refacturable === true ? 'op-refact-si' : (c.refacturable === false ? 'op-refact-no' : 'op-refact-sin')), refacturableTexto(c));
        chip.title = c.tipo_gasto ? 'Tipo de gasto: ' + c.tipo_gasto : 'Sin tipo de gasto registrado';
        return chip;
      }},
    monto: {titulo: 'Sub total + FEE', ancho: 'minmax(120px, .8fr)', num: true, texto: c => dinero(c.monto), orden: c => Number(c.monto) || 0, celda: c => el('strong', 'cc-num', dinero(c.monto))},
    fecha_aprobacion: {titulo: 'Aprobado cliente', ancho: 'minmax(135px, .9fr)', texto: c => fechaTexto(c.fecha_aprobacion), orden: c => fechaValor(c.fecha_aprobacion)?.getTime() || 0, celda: c => el('span', 'op-fecha', fechaTexto(c.fecha_aprobacion))},
    estado: {titulo: 'Estado de operación', ancho: 'minmax(165px, 1fr)', texto: estadoOperacionTexto,
      celda: c => el('span', 'cc-chip op-e-' + c.estado, estadoOperacionTexto(c))},
    estatus: {titulo: 'Estatus', ancho: 'minmax(190px, 1.15fr)', texto: c => c.estatus || '-', celda: c => {
      const b = el('button', 'cc-chip ' + claseEstatus(c) + ' op-chip-btn', c.estatus || 'Sin estatus');
      b.type = 'button'; b.title = 'Ver bitácora operativa'; b.setAttribute('aria-label', 'Ver bitácora de ' + (c.cotizacion || c.key));
      b.addEventListener('click', e => { e.stopPropagation(); verBitacora(c); });
      return b;
    }},
    fecha_programada: {titulo: 'Fecha programación', ancho: 'minmax(145px, .9fr)',
      texto: c => c.fecha_programada ? fechaTexto(c.fecha_programada) + ((c.reprogramaciones || []).length ? ' (reprogramado)' : '') : '-',
      orden: c => fechaValor(c.fecha_programada)?.getTime() || 0,
      celda: c => {
        const s = fechaTexto(c.fecha_programada);
        if (!s || s === '-') return el('span', null, '-');
        const caja = el('span', 'op-doble');
        caja.append(el('strong', null, s));
        if ((c.reprogramaciones || []).length) caja.append(el('small', null, 'Reprogramado'));
        return caja;
      }},
    responsable: {titulo: 'Responsable', ancho: 'minmax(170px, 1.15fr)', texto: c => c.responsable || '-', celda: c => el('span', null, c.responsable || '-')},
    tiempo: {titulo: 'Tiempo', ancho: 'minmax(100px, .7fr)', texto: c => { const h = tiempoHoras(c); return h === null ? '-' : textoDuracion(h); },
             orden: c => tiempoHoras(c) ?? -1, celda: c => {
               const h = tiempoHoras(c); if (h === null) return el('span', null, '-');
               const chip = el('span', 'op-sla op-sla-' + nivelTiempo(h));
               chip.append(icono('fa-stopwatch'), el('span', null, textoDuracion(h)));
               chip.title = 'Desde la fecha programada: ' + fechaTexto(c.fecha_programada) + ((c.reprogramaciones || []).length ? ' (reprogramado)' : '');
               return chip;
             }},
    fecha_fin: {titulo: 'Fin de ejecución', ancho: 'minmax(135px, .85fr)', texto: c => fechaTexto(c.fecha_fin), orden: c => fechaValor(c.fecha_fin)?.getTime() || 0, celda: c => el('span', 'op-fecha', fechaTexto(c.fecha_fin))},
    reporte: {titulo: 'Reporte', ancho: 'minmax(115px, .75fr)', texto: c => { const n = c.reporte?.fotos?.length || 0; return n ? n + (n === 1 ? ' foto' : ' fotos') : '-'; },
              celda: c => {
                const n = c.reporte?.fotos?.length || 0; if (!n) return el('span', null, '-');
                const caja = el('span', 'op-doble'); caja.append(el('strong', null, n + (n === 1 ? ' foto' : ' fotos')));
                if (c.reporte?.fecha) caja.append(el('small', null, fechaTexto(c.reporte.fecha)));
                return caja;
              }},
  };
  const COL_IDS = ['cotizacion', 'cliente', 'site', 'wo', 'motivo', 'estado', 'estatus', 'fecha_programada',
    'responsable', 'supervisor', 'tipo_gasto', 'refacturable', 'monto', 'fecha_aprobacion', 'fecha_fin', 'reporte'];
  let columnas = [...COL_IDS];
  try {
    const guardadas = JSON.parse(localStorage.getItem('op-columnas-v5') || 'null');
    if (Array.isArray(guardadas) && guardadas.length === columnas.length && columnas.every(c => guardadas.includes(c))) columnas = guardadas;
  } catch (_) {}
  const guardarColumnas = () => { try { localStorage.setItem('op-columnas-v5', JSON.stringify(columnas)); } catch (_) {} };
  const columnasVisibles = () => columnas.filter(id => COLS[id]);
  const ANCHO_ACCIONES = 82, MINIMO = 1700;

  function plantilla() {
    const cols = columnasVisibles();
    return ['40px', ANCHO_ACCIONES + 'px', ...cols.map(c => COLS[c].ancho)].join(' ');
  }

  function ficha(iconoNombre, titulo, filas) {
    const caja = el('section', 'cc-ficha'), cabeza = el('h4', 'cc-ficha-titulo');
    cabeza.append(icono(iconoNombre), el('span', null, titulo));
    const lista = el('dl', 'cc-ficha-datos');
    for (const [k, v] of filas) {
      if (v === null || v === undefined || v === '') continue;
      const f = el('div', 'cc-ficha-fila');
      const dd = el('dd');
      if (v instanceof Node) dd.append(v); else dd.textContent = v;
      f.append(el('dt', null, k), dd); lista.append(f);
    }
    caja.append(cabeza, lista); return caja;
  }
  function botonRedondo([titulo, clase, simbolo, fn], tamano) {
    const b = el('button', (tamano ? 'cc-dialogo-icono cn-redondo ' : 'cc-rapida cn-redondo ') + clase + (tamano ? ' ' + tamano : ''));
    b.type = 'button'; b.title = titulo; b.setAttribute('aria-label', titulo); b.append(icono(simbolo));
    b.addEventListener('click', async e => { e.stopPropagation(); b.disabled = true; try { await fn(e); } finally { b.disabled = false; } });
    return b;
  }
  function botonVerDetalle(c) {
    return botonRedondo(['Ver detalle', 'cn-azul', 'fa-eye', () => verDetalle(c)]);
  }
  function ventana(titulo, izquierda, derecha, botones) {
    cerrarDesplegable();
    $('cc-solicitud-titulo').textContent = titulo;
    const acciones = $('cn-dialogo-acciones');
    acciones.querySelectorAll('.cn-redondo, .cn-modo-pdf').forEach(b => b.remove());
    acciones.prepend(...botones.map(b => (b instanceof Node ? b : botonRedondo(b, 'cn-grande'))));
    const cols = el('div', 'cc-validacion-columnas' + (derecha ? ' op-columnas-asim' : ' cc-una-columna'));
    cols.append(izquierda); if (derecha) cols.append(derecha);
    $('cc-solicitud-contenido').replaceChildren(cols);
    if (!dialogo.open) dialogo.showModal();
  }
  const errorCaja = () => { const e = el('p', 'cc-alerta'); e.hidden = true; return e; };
  const conError = (caja, fn) => async () => {
    caja.hidden = true;
    try { await fn(); } catch (e) { caja.textContent = e.message || 'No se pudo guardar.'; caja.hidden = false; }
  };
  async function leerJson(r) { return r.json().catch(() => ({})); }

  function chipTiempo(c) {
    const h = tiempoHoras(c);
    if (h === null) return null;
    const chip = el('span', 'op-sla op-sla-' + nivelTiempo(h));
    chip.append(icono('fa-stopwatch'), el('span', null, textoDuracion(h)));
    chip.title = 'Desde la fecha programada: ' + fechaTexto(c.fecha_programada) + ((c.reprogramaciones || []).length ? ' (reprogramado)' : '');
    return chip;
  }

  function fotosPagoDe(c) {
    const urls = Array.isArray(c.fotos_pago) && c.fotos_pago.length ? c.fotos_pago : (c.foto_pago ? [c.foto_pago] : []);
    return [...new Set(urls.filter(Boolean))];
  }
  function bloqueFotoDeposito(c) {
    const fotos = fotosPagoDe(c);
    if (!fotos.length) return null;
    const bloque = el('div', 'op-deposito-foto');
    bloque.append(el('span', 'op-deposito-foto-titulo', fotos.length > 1 ? 'Fotos del dep\u00f3sito (' + fotos.length + ')' : 'Foto del dep\u00f3sito'));
    const grid = el('div', 'op-reporte-fotos op-deposito-fotos');
    fotos.forEach((url, i) => {
      const a = el('a', 'op-reporte-fotos'); a.href = url; a.target = '_blank'; a.rel = 'noopener';
      const img = el('img'); img.src = url; img.alt = 'Foto del dep\u00f3sito' + (fotos.length > 1 ? ' ' + (i + 1) : ''); a.append(img); grid.append(a);
    });
    bloque.append(grid);
    return bloque;
  }

  function fichaDetalleCaso(c, conFoto = false) {
    const color = (texto, clase) => el('span', clase, texto);
    const nombreCliente = CLIENTES[c.cliente];
    const clienteNodo = nombreCliente
      ? el('span', 'project-badge project-badge--' + c.cliente.toLowerCase(), nombreCliente)
      : color(clienteTexto(c), 'op-dato-principal');
    const caja = ficha('fa-file-lines', 'Detalle de la cotización', [
      ['N.° cotización', color(c.cotizacion || c.key, 'op-dato-codigo')],
      ['Estado de operación', color(estadoOperacionTexto(c), 'op-dato-azul')],
      ['Estatus', c.estatus ? el('span', 'cc-chip ' + claseEstatus(c), c.estatus) : 'Sin estatus'],
      ['Cliente', clienteNodo],
      ['Nombre de cliente', c.cliente_nombre],
      ['Site', c.site && color(c.site, 'op-dato-principal')],
      ['N.° WO', c.wo && color(c.wo, 'op-dato-principal')],
      ['Descripción', c.motivo], ['Objetivo', c.objetivo !== c.motivo ? c.objetivo : ''],
      ['Supervisor', c.supervisor], ['Tipo de gasto', c.tipo_gasto],
      ['¿Es refacturable?', el('span', 'op-refact-chip ' + (c.refacturable === true ? 'op-refact-si' : (c.refacturable === false ? 'op-refact-no' : 'op-refact-sin')), refacturableTexto(c))],
      ['Tipo de atención', c.interaccion && color(c.interaccion, 'op-dato-azul')],
      ['Departamento', c.departamento],
      ['Sub total + FEE', color(dinero(c.monto), 'op-dato-monto')],
      ['Aprobado por el cliente', c.fecha_aprobacion && color(fechaTexto(c.fecha_aprobacion), 'op-dato-fecha')],
      ['Depósito registrado', c.fecha_pago && color(fechaTexto(c.fecha_pago), 'op-dato-verde')],
      ['Monto pagado', c.monto_pagado && color(dinero(c.monto_pagado), 'op-dato-monto')],
      ['Proveedor', c.proveedor && color(c.proveedor, 'op-dato-morado')],
      ['N.° factura', c.factura && color(c.factura, 'op-dato-morado')],
      ['N.° OC', c.oc && color(c.oc, 'op-dato-morado')],
      ['Subtotal factura', c.subtotal_proveedor && color(dinero(c.subtotal_proveedor), 'op-dato-monto')],
    ]);
    caja.classList.add('op-ficha-doble');
    if (conFoto) {
      const foto = bloqueFotoDeposito(c);
      if (foto) caja.append(foto);
    }
    return caja;
  }

  function fichaProgramacion(c) {
    const horas = tiempoHoras(c);
    const sla = horas === null ? '' : textoDuracion(horas) + ((['culminado', 'documentado'].includes(c.estado) && c.fecha_fin)
      ? ' · ' + fechaTexto(c.fecha_programada) + ' → ' + fechaTexto(c.fecha_fin)
      : ' · desde ' + fechaTexto(c.fecha_programada));
    return ficha('fa-calendar-check', 'Programación', [
      ['Estado de operación', estadoOperacionTexto(c)],
      ['Estatus', c.estatus],
      ['Inicio programado', c.fecha_programada && fechaTexto(c.fecha_programada)],
      ['Responsable', c.responsable],
      ['Casuística / restricción', c.casuistica],
      ['Comentarios', c.observacion],
      ['Fin de ejecución', c.fecha_fin && fechaTexto(c.fecha_fin)],
      ['Reprogramaciones', (c.reprogramaciones || []).length ? String((c.reprogramaciones || []).length) : ''],
      ['Tiempo / SLA', sla],
    ]);
  }

  function fichaEstadoExtra(c) {
    const filas = [
      ['Motivo de anulación', c.motivo_anulacion],
      ['Anulado por', c.anulado_por && (c.anulado_por + (c.anulado_en ? ' · ' + fechaHoraTexto(c.anulado_en) : ''))],
      ['Extorno', c.estado === 'extorno' || c.extorno_estado ? (c.extorno_estado || 'Pendiente') : ''],
      ['Monto de extorno', c.extorno_monto && dinero(c.extorno_monto)],
      ['Fecha de extorno', c.extorno_fecha && fechaHoraTexto(c.extorno_fecha)],
      ['Comentario de extorno', c.extorno_comentario],
    ];
    if (!filas.some(([, v]) => v)) return null;
    return ficha('fa-flag', 'Anulación y extorno', filas);
  }

  function fichasCaso(c) {
    const izquierda = el('div', 'cc-validacion-izquierda');
    izquierda.append(fichaDetalleCaso(c), fichaProgramacion(c));
    const extra = fichaEstadoExtra(c);
    if (extra) izquierda.append(extra);
    return izquierda;
  }

  function resumenCaso(c) {
    const barra = el('div', 'op-resumen-caso');
    const item = (label, valor) => {
      const caja = el('div', 'op-rc-item');
      caja.append(el('span', 'op-rc-label', label));
      if (valor instanceof Node) caja.append(valor);
      else caja.append(el('strong', 'op-rc-value', valor));
      return caja;
    };
    const datos = [
      ['Estatus', el('span', 'cc-chip op-e-' + c.estado, etiquetaEstado(c))],
      ['Sub total + FEE', dinero(c.monto)],
    ];
    if (c.fecha_programada) datos.push(['Fecha programación', fechaTexto(c.fecha_programada)]);
    if (c.responsable) datos.push(['Responsable', c.responsable]);
    const chip = chipTiempo(c); if (chip) datos.push(['Tiempo / SLA', chip]);
    if (c.fecha_fin) datos.push(['Fin de ejecución', fechaTexto(c.fecha_fin)]);
    datos.forEach(([label, valor]) => barra.append(item(label, valor)));
    return barra;
  }

  function fichaFotoDeposito(c) {
    const fotos = fotosPagoDe(c);
    if (!fotos.length) return null;
    const caja = ficha('fa-receipt', 'Depósito / Pago', [['Fecha', c.fecha_pago && fechaTexto(c.fecha_pago)], ['Monto', c.monto_pagado && dinero(c.monto_pagado)]]);
    const grid = el('div', 'op-reporte-fotos');
    fotos.forEach((url, i) => {
      const a = el('a', 'op-reporte-fotos'); a.href = url; a.target = '_blank'; a.rel = 'noopener';
      const img = el('img'); img.src = url; img.alt = 'Comprobante de depósito' + (fotos.length > 1 ? ' ' + (i + 1) : ''); a.append(img); grid.append(a);
    });
    caja.append(grid);
    return caja;
  }

  function fichasExtra(c) {
    const derecha = el('div', 'cc-validacion-derecha');
    const fotoDeposito = fichaFotoDeposito(c);
    if (fotoDeposito) derecha.append(fotoDeposito);
    const r = c.reporte || {};
    if (r.fecha || r.comentario || (Array.isArray(r.fotos) && r.fotos.length)) {
      const caja = ficha('fa-file-image', 'Reporte fotográfico', [['Fecha', r.fecha && fechaTexto(r.fecha)], ['Comentario', r.comentario]]);
      const fotos = Array.isArray(r.fotos) ? r.fotos : [];
      if (fotos.length) {
        const grid = el('div', 'op-reporte-fotos');
        fotos.forEach((url, i) => {
          const a = el('a'); a.href = url; a.target = '_blank'; a.rel = 'noopener'; a.title = 'Ver foto ' + (i + 1);
          const img = el('img'); img.src = url; img.alt = 'Reporte fotográfico ' + (i + 1); a.append(img); grid.append(a);
        });
        caja.append(grid);
      }
      derecha.append(caja);
    }
    if (c.comprobante_foto) {
      const caja = ficha('fa-receipt', 'Comprobante');
      const a = el('a', 'op-reporte-fotos'); a.href = c.comprobante_foto; a.target = '_blank'; a.rel = 'noopener';
      const img = el('img'); img.src = c.comprobante_foto; img.alt = 'Comprobante'; a.append(img); caja.append(a);
      derecha.append(caja);
    }
    if (c.extorno_foto) {
      const caja = ficha('fa-receipt', 'Depósito de extorno', [
        ['Fecha', c.extorno_fecha && fechaTexto(c.extorno_fecha)],
        ['Monto extornado', c.extorno_monto && dinero(c.extorno_monto)],
        ['Comentario', c.extorno_comentario],
      ]);
      const a = el('a', 'op-reporte-fotos'); a.href = c.extorno_foto; a.target = '_blank'; a.rel = 'noopener';
      const img = el('img'); img.src = c.extorno_foto; img.alt = 'Depósito de extorno'; a.append(img); caja.append(a);
      derecha.append(caja);
    }
    return derecha.childNodes.length ? derecha : null;
  }

  function interfaceReprogramar(c) {
    if (!puedeGestionar || c.estado !== 'en_ejecucion') return null;
    const caja = el('section', 'cc-ficha cn-aprobacion');
    const h = el('h4', 'cc-ficha-titulo'); h.append(icono('fa-calendar-days'), el('span', null, 'Reprogramar ejecución')); caja.append(h);
    caja.append(el('p', 'op-nota', 'Inicio programado actual: ' + fechaTexto(c.fecha_programada) + '. Si se requiere, indica la nueva fecha de inicio, la casuística o restricción y el comentario.'));
    const fecha = Object.assign(el('input'), {type: 'date', value: c.fecha_programada || hoy(), required: true});
    const casuistica = selectorCasuistica(c.casuistica || 'Reprogramado sin ejecución');
    const comentario = Object.assign(el('textarea'), {value: c.observacion || '', maxLength: 1000, placeholder: 'Comentarios opcionales'});
    for (const [texto, control] of [['Nueva fecha programada (inicio)', fecha], ['Casuística / restricción (estatus)', casuistica], ['Comentarios (opcional)', comentario]]) {
      const campo = el('label', 'op-campo'); campo.append(el('span', null, texto), control); caja.append(campo);
    }
    const error = errorCaja(); caja.append(error);
    const btn = el('button', 'op-btn-principal'); btn.type = 'button';
    btn.append(icono('fa-calendar-check'), el('span', null, 'Confirmar reprogramación'));
    btn.addEventListener('click', conError(error, async () => {
      if (!fecha.value) throw Error('Elige la nueva fecha programada.');
      if (!casuistica.value) throw Error('Selecciona la casuística o restricción.');
      await ejecutarAccion(c, 'reprogramar', {fecha_inicio: fecha.value, casuistica: casuistica.value, comentario: comentario.value.trim()});
      const actual = casos.find(x => x.key === c.key) || c;
      if (dialogo.open) verDetalle(actual);
      avisar('Caso reprogramado: ' + (c.cotizacion || c.key));
    }));
    caja.append(btn);
    return caja;
  }

  function fichaBitacora(c) {
    const caja = el('section', 'cc-ficha');
    const h = el('h4', 'cc-ficha-titulo'); h.append(icono('fa-clock-rotate-left'), el('span', null, 'Bitácora operativa')); caja.append(h);
    const eventos = Array.isArray(c.bitacora) ? c.bitacora : [];
    if (!eventos.length) {
      caja.append(el('p', 'op-b-vacio', 'Sin movimientos registrados para este caso.'));
      return caja;
    }
    const tabla = el('table', 'op-bitacora-tabla');
    const thead = el('thead'), trh = el('tr');
    ['Fecha', 'Acción', 'Usuario', 'Detalle'].forEach(t => trh.append(el('th', null, t)));
    thead.append(trh); tabla.append(thead);
    const tbody = el('tbody');
    eventos.forEach(ev => {
      const tr = el('tr');
      tr.append(el('td', 'op-b-fecha', fechaHoraTexto(ev.fecha)), el('td', 'op-b-accion', ev.accion || '-'),
        el('td', 'op-b-usuario', ev.usuario || '-'), el('td', null, ev.detalle || '-'));
      tbody.append(tr);
    });
    tabla.append(tbody); caja.append(tabla);
    return caja;
  }

  function accionesRegular(c, modal) {
    const lista = [];
    if (tab === 'pdt_programar' || tab === 'en_ejecucion') {
      lista.push(['WO/Site', 'cn-azul', 'fa-pen', () => editarWoSite(c)]);
    }
    if (tab === 'culminado' || tab === 'culminados') lista.push(['Abrir ficha', 'cn-azul', 'fa-screwdriver-wrench', () => fichaSustento(c)]);
    if (!puedeGestionar) return lista;
    if (tab === 'pdt_programar') {
      lista.push(['Programar', 'cn-verde', 'fa-calendar-plus', () => programar(c)]);
      lista.push(['Anular', 'cn-rojo', 'fa-ban', () => anular(c)]);
    } else if (tab === 'en_ejecucion') {
      if (modal) {
        lista.push(['Reprogramar', 'cn-azul', 'fa-calendar-days', () => reprogramar(c)]);
        lista.push(['Culminar', 'cn-morado', 'fa-flag-checkered', () => culminar(c)]);
      } else {
        lista.push(['Estatus', 'cn-azul', 'fa-clipboard-list', () => verDetalle(c)]);
      }
      lista.push(['Anular', 'cn-rojo', 'fa-ban', () => anular(c)]);
    } else if (tab === 'culminado' || tab === 'culminados') {
      if (modal && c.estado === 'culminado') lista.push(['Reporte', 'cn-verde', 'fa-camera', () => documentar(c)]);
      lista.push(['Anular', 'cn-rojo', 'fa-ban', () => anular(c)]);
    }
    return lista;
  }

  function accionesModal(c) {
    if (regularizableEnTab(c)) {
      return accionesRegular(c, true);
    }
    const lista = [];
    if (MODULO === 'documentacion' && ['pdt_programar', 'en_ejecucion'].includes(c.estado))
      lista.push(['Abrir ficha', 'cn-azul', 'fa-screwdriver-wrench', () => fichaSustento(c)]);
    if (!puedeGestionar) return lista;
    if (c.estado === 'pdt_programar') lista.push(['Programar', 'cn-verde', 'fa-calendar-plus', () => programar(c)]);
    if (c.estado === 'en_ejecucion') {
      lista.push(['Reprogramar', 'cn-azul', 'fa-calendar-days', () => reprogramar(c)]);
      lista.push(['Culminar', 'cn-morado', 'fa-flag-checkered', () => culminar(c)]);
    }
    if (c.estado === 'culminado') {
      lista.push(['Abrir ficha', 'cn-azul', 'fa-screwdriver-wrench', () => fichaSustento(c)]);
      lista.push(['Reporte', 'cn-verde', 'fa-camera', () => documentar(c)]);
    }
    if (c.estado === 'documentado') lista.push(['Abrir ficha', 'cn-azul', 'fa-screwdriver-wrench', () => fichaSustento(c)]);
    if (c.estado === 'extorno' && c.extorno_estado !== 'Extornado') lista.push(['Devolver', 'cn-verde', 'fa-receipt', () => extornar(c)]);
    if (['pdt_programar', 'en_ejecucion', 'culminado'].includes(c.estado)) lista.push(['Anular', 'cn-rojo', 'fa-ban', () => anular(c)]);
    return lista;
  }

  function verDetalle(c) {
    if (c.estado === 'extorno') { mostrarExtorno(c); return; }
    const cont = el('div', 'op-detalle-limpio');
    const izquierda = el('div', 'cc-validacion-izquierda');
    izquierda.append(fichaDetalleCaso(c));
    const derecha = el('div', 'cc-validacion-derecha');
    const estadoExtra = fichaEstadoExtra(c); if (estadoExtra) derecha.append(estadoExtra);
    const extra = fichasExtra(c);
    if (extra) while (extra.firstChild) derecha.append(extra.firstChild);
    const bitForm = formBitacora(c); if (bitForm) derecha.append(bitForm);
    if (derecha.childNodes.length) {
      const columnas = el('div', 'cc-validacion-columnas op-columnas-asim');
      columnas.append(izquierda, derecha);
      cont.append(columnas);
    } else {
      izquierda.classList.add('op-una-columna');
      cont.append(izquierda);
    }
    if (c.estado !== 'pdt_programar' || (modoRegularizacion && c.regularizable && tab !== 'pdt_programar')) cont.append(fichaBitacora(c));
    ventana([c.cotizacion || c.key, clienteTexto(c)].filter(Boolean).join(' · '), cont, null, accionesModal(c));
  }

  function verBitacora(c) {
    if (c.estado === 'pdt_programar') { verDetalle(c); return; }
    const cont = el('div', 'op-detalle');
    cont.append(fichaBitacora(c));
    ventana('Bitácora · ' + (c.cotizacion || c.key), cont, null, []);
  }

  async function abrirEstatus() {
    try {
      const r = await fetch(API + '/estatus');
      const j = await leerJson(r);
      if (r.ok && Array.isArray(j.estatus)) estatusCatalogo = j.estatus;
    } catch (_) {}
    const cont = el('div', 'op-estatus-gestor');
    cont.append(el('p', 'op-nota', 'Declara los estatus y sus criterios. Se usan en la lista desplegable de casuística / restricción al reprogramar.'));
    const tabla = el('table', 'op-estatus-tabla');
    const thead = el('thead'), trh = el('tr');
    ['Estatus', 'Criterio', ''].forEach(t => trh.append(el('th', null, t)));
    thead.append(trh); tabla.append(thead);
    const tbody = el('tbody'); tabla.append(tbody);
    let filas = estatusCatalogo.map(x => ({clave: x.clave || '', nombre: x.nombre || '', criterio: x.criterio || ''}));
    function pintarFilas() {
      tbody.replaceChildren();
      filas.forEach((fila, idx) => {
        const tr = el('tr');
        const tdN = el('td');
        const inpN = Object.assign(el('input'), {type: 'text', value: fila.nombre || '', maxLength: 120, placeholder: 'Nombre del estatus / casuística'});
        inpN.addEventListener('input', () => { fila.nombre = inpN.value; });
        tdN.append(inpN);
        const tdC = el('td');
        const inpC = Object.assign(el('textarea'), {value: fila.criterio || '', maxLength: 800, placeholder: 'Criterio / descripción'});
        inpC.addEventListener('input', () => { fila.criterio = inpC.value; });
        tdC.append(inpC);
        const tdA = el('td', 'op-estatus-acciones');
        const del = el('button', 'cc-rapida cn-redondo cn-rojo'); del.type = 'button'; del.title = 'Eliminar estatus'; del.setAttribute('aria-label', 'Eliminar estatus');
        del.append(icono('fa-trash-can'));
        del.addEventListener('click', () => { filas.splice(idx, 1); pintarFilas(); });
        tdA.append(del);
        tr.append(tdN, tdC, tdA); tbody.append(tr);
      });
    }
    pintarFilas();
    const error = errorCaja();
    const pie = el('div', 'op-estatus-pie');
    const agregar = el('button', 'op-btn-secundario'); agregar.type = 'button';
    agregar.append(icono('fa-plus'), el('span', null, 'Agregar estatus'));
    agregar.addEventListener('click', () => { filas.push({clave: '', nombre: '', criterio: ''}); pintarFilas(); });
    const guardar = el('button', 'op-btn-principal'); guardar.type = 'button';
    guardar.append(icono('fa-floppy-disk'), el('span', null, 'Guardar estatus y criterios'));
    guardar.addEventListener('click', conError(error, async () => {
      const r = await fetch(API + '/estatus', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({estatus: filas})});
      const j = await leerJson(r);
      if (!r.ok || j.error) throw Error(j.error || 'No se pudieron guardar los estatus.');
      estatusCatalogo = Array.isArray(j.estatus) ? j.estatus : filas;
      dialogo.close(); avisar('Estatus y criterios guardados.');
    }));
    pie.append(agregar, guardar);
    cont.append(tabla, pie, error);
    ventana('Estatus y criterios', cont, null, []);
  }

  function actualizarRegularizacion() {
    const opcion = document.querySelector('#op-ajustes-menu [data-accion="regularizacion"]');
    if (opcion) {
      opcion.classList.toggle('activo', modoRegularizacion);
      opcion.setAttribute('aria-checked', String(modoRegularizacion));
    }
  }
  function actualizarAntiguos() {
    const txt = $('op-antiguos-txt');
    if (txt) txt.textContent = ocultarAntiguos ? 'Mostrar históricos' : 'Ocultar históricos';
    const icono = $('op-antiguos-icono');
    if (icono) icono.className = 'fa-solid ' + (ocultarAntiguos ? 'fa-eye' : 'fa-eye-slash');
    const opcion = document.querySelector('#op-ajustes-menu [data-accion="antiguos"]');
    if (opcion) opcion.classList.toggle('activo', ocultarAntiguos);
  }
  async function recargar() {
    const r = await fetch(API + '/lista');
    const j = await leerJson(r);
    if (!r.ok || !Array.isArray(j.casos)) throw Error(j.error || 'No se pudieron cargar los casos de Operaciones.');
    casos = j.casos;
    supervisores = j.supervisores || supervisores || {};
    estatusCatalogo = Array.isArray(j.estatus) ? j.estatus : estatusCatalogo;
    modoRegularizacion = !!j.regularizacion;
    actualizarRegularizacion();
    for (const k of [...seleccionadas]) if (!casos.some(c => c.key === k)) seleccionadas.delete(k);
    pintar();
  }

  async function ejecutarAccion(c, accion, extra) {
    const r = await fetch(API + '/' + encodeURIComponent(c.key) + '/accion', {
      method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({accion, ...(extra || {})})
    });
    const j = await leerJson(r);
    if (!r.ok || j.error) throw Error(j.error || 'No se pudo actualizar el caso.');
    await recargar();
  }

  async function accionSimple(c, accion, texto, okText) {
    const ok = window.nucleusConfirm ? await window.nucleusConfirm(texto, okText, {okText: 'Aceptar', circular: true}) : confirm(texto);
    if (!ok) return;
    try { await ejecutarAccion(c, accion); avisar('Caso actualizado: ' + (c.cotizacion || c.key)); }
    catch (e) { avisar(e.message); }
  }

  function editarWoSite(c) {
    const izquierda = fichasCaso(c);
    const form = el('section', 'cc-ficha cn-aprobacion');
    const h = el('h4', 'cc-ficha-titulo'); h.append(icono('fa-pen'), el('span', null, 'N.º WO y site')); form.append(h);
    form.append(el('p', 'op-nota', 'Puedes agregar, cambiar o quitar el número y el site. El cambio queda en la bitácora.'));
    const wo = Object.assign(el('input'), {type: 'text', value: c.wo || '', maxLength: 100, placeholder: 'Número de WO / ticket'});
    const site = Object.assign(el('input'), {type: 'text', value: c.site || '', maxLength: 150, placeholder: 'Nombre del site'});
    for (const [texto, control] of [['N.º WO (ticket)', wo], ['Site', site]]) {
      const campo = el('label', 'op-campo'); campo.append(el('span', null, texto), control); form.append(campo);
    }
    const error = errorCaja(); form.append(error);
    const derecha = el('div', 'cc-validacion-derecha'); derecha.append(form);
    ventana('N.º WO y site · ' + (c.cotizacion || c.key), izquierda, derecha, [[
      'Guardar WO y site', 'cn-verde', 'fa-floppy-disk', conError(error, async () => {
        await ejecutarAccion(c, 'editar_wo_site', {wo: wo.value.trim(), site: site.value.trim()});
        dialogo.close(); avisar('WO y site guardados: ' + (c.cotizacion || c.key));
      })
    ]]);
  }

  function programar(c) {
    const izquierda = el('div', 'cc-validacion-izquierda');
    izquierda.append(fichaDetalleCaso(c, true));
    const form = el('section', 'cc-ficha cn-aprobacion');
    const h = el('h4', 'cc-ficha-titulo'); h.append(icono('fa-calendar-plus'), el('span', null, 'Programación')); form.append(h);
    form.append(el('p', 'op-nota', 'Al confirmar la programación, el caso pasa a En Ejecución.'));
    const fechaInicio = Object.assign(el('input'), {type: 'date', value: c.fecha_programada || hoy(), required: true});
    const responsable = el('select');
    responsable.append(new Option('Selecciona el responsable', ''));
    const lista = supervisores[c.cliente] || supervisores.OTROS || supervisores[''] || [];
    lista.forEach(nombre => responsable.append(new Option(nombre, nombre)));
    if (c.responsable && !lista.includes(c.responsable)) responsable.append(new Option(c.responsable, c.responsable));
    responsable.value = c.responsable || '';
    const comentario = Object.assign(el('textarea'), {value: c.observacion || '', maxLength: 1000, placeholder: 'Comentarios opcionales'});
    for (const [texto, control] of [['Fecha programada (inicio)', fechaInicio], ['Responsable', responsable], ['Comentarios (opcional)', comentario]]) {
      const campo = el('label', 'op-campo'); campo.append(el('span', null, texto), control); form.append(campo);
    }
    const error = errorCaja(); form.append(error);
    const derecha = el('div', 'cc-validacion-derecha'); derecha.append(form);
    ventana('Programar · ' + (c.cotizacion || c.key), izquierda, derecha, [[
      'Confirmar programación', 'cn-verde', 'fa-calendar-check', conError(error, async () => {
        if (!fechaInicio.value) throw Error('Elige la fecha de inicio.');
        if (!responsable.value) throw Error('Selecciona el responsable.');
        await ejecutarAccion(c, 'programar', {fecha_inicio: fechaInicio.value, responsable: responsable.value, comentario: comentario.value.trim()});
        dialogo.close(); avisar('Programación confirmada: ' + (c.cotizacion || c.key) + ' pasó a En Ejecución.');
      })
    ]]);
  }

  function selectorCasuistica(actual) {
    const sel = el('select');
    sel.append(new Option('Selecciona la casuística / restricción', ''));
    const vistos = new Set();
    estatusCatalogo.forEach(e => {
      const nombre = String(e.nombre || '').trim();
      if (!nombre || vistos.has(nombre)) return;
      vistos.add(nombre);
      const opt = new Option(nombre, nombre);
      if (e.criterio) opt.title = e.criterio;
      sel.append(opt);
    });
    if (actual && !vistos.has(actual)) sel.append(new Option(actual, actual));
    sel.value = actual || '';
    return sel;
  }

  function selectorEstatus(actual) {
    const sel = el('select');
    sel.append(new Option('Selecciona el estatus', ''));
    const vistos = new Set();
    estatusCatalogo.forEach(e => {
      const nombre = String(e.nombre || '').trim();
      if (!nombre || vistos.has(nombre)) return;
      vistos.add(nombre);
      const opt = new Option(nombre, nombre);
      if (e.criterio) opt.title = e.criterio;
      sel.append(opt);
    });
    if (actual && !vistos.has(actual)) sel.append(new Option(actual, actual));
    sel.value = actual || '';
    return sel;
  }

  function formBitacora(c) {
    if (!puedeGestionar || (!['en_ejecucion', 'culminado'].includes(c.estado) && !regularizableEnTab(c))) return null;
    const caja = el('section', 'cc-ficha cn-aprobacion op-bitacora-form');
    const h = el('h4', 'cc-ficha-titulo'); h.append(icono('fa-pen-to-square'), el('span', null, 'Estatus y bitácora')); caja.append(h);
    caja.append(el('p', 'op-nota', 'Selecciona el estatus y escribe la bitácora o comentario del avance del caso.'));
    const estatus = selectorEstatus(c.estatus || '');
    const comentario = Object.assign(el('textarea'), {maxLength: 1000, placeholder: 'Escribe la bitácora o comentario...'});
    for (const [texto, control] of [['Estatus', estatus], ['Bitácora / comentario', comentario]]) {
      const campo = el('label', 'op-campo'); campo.append(el('span', null, texto), control); caja.append(campo);
    }
    const error = errorCaja(); caja.append(error);
    const btn = el('button', 'op-btn-principal'); btn.type = 'button';
    btn.append(icono('fa-floppy-disk'), el('span', null, 'Guardar bitácora'));
    btn.addEventListener('click', conError(error, async () => {
      if (!estatus.value) throw Error('Selecciona el estatus.');
      if (!comentario.value.trim() && estatus.value === (c.estatus || '')) throw Error('Escribe la bitácora o cambia el estatus.');
      await ejecutarAccion(c, 'actualizar_estatus', {estatus: estatus.value, comentario: comentario.value.trim()});
      const actual = casos.find(x => x.key === c.key) || c;
      if (dialogo.open) verDetalle(actual);
      avisar('Bitácora registrada: ' + (c.cotizacion || c.key));
    }));
    caja.append(btn);
    return caja;
  }

  function reprogramar(c) {
    const izquierda = fichasCaso(c);
    const form = el('section', 'cc-ficha cn-aprobacion');
    const h = el('h4', 'cc-ficha-titulo'); h.append(icono('fa-calendar-days'), el('span', null, 'Reprogramar ejecución')); form.append(h);
    form.append(el('p', 'op-nota', 'Fecha programada actual: ' + fechaTexto(c.fecha_programada) + '. La nueva fecha será el nuevo inicio programado.'));
    const fechaInicio = Object.assign(el('input'), {type: 'date', value: c.fecha_programada || hoy(), required: true});
    const casuistica = selectorCasuistica(c.casuistica || 'Reprogramado sin ejecución');
    const comentario = Object.assign(el('textarea'), {value: c.observacion || '', maxLength: 1000, placeholder: 'Comentarios opcionales'});
    for (const [texto, control] of [['Nueva fecha programada (inicio)', fechaInicio], ['Casuística / restricción (estatus)', casuistica], ['Comentarios (opcional)', comentario]]) {
      const campo = el('label', 'op-campo'); campo.append(el('span', null, texto), control); form.append(campo);
    }
    const error = errorCaja(); form.append(error);
    const derecha = el('div', 'cc-validacion-derecha'); derecha.append(form);
    ventana('Reprogramar fecha · ' + (c.cotizacion || c.key), izquierda, derecha, [[
      'Confirmar reprogramación', 'cn-verde', 'fa-calendar-check', conError(error, async () => {
        if (!fechaInicio.value) throw Error('Elige la nueva fecha programada.');
        if (!casuistica.value) throw Error('Selecciona la casuística o restricción.');
        await ejecutarAccion(c, 'reprogramar', {fecha_inicio: fechaInicio.value, casuistica: casuistica.value, comentario: comentario.value.trim()});
        dialogo.close(); avisar('Caso reprogramado: ' + (c.cotizacion || c.key));
      })
    ]]);
  }

  function culminar(c) {
    const izquierda = fichasCaso(c);
    const form = el('section', 'cc-ficha cn-aprobacion');
    const h = el('h4', 'cc-ficha-titulo'); h.append(icono('fa-flag-checkered'), el('span', null, 'Culminar ejecución')); form.append(h);
    form.append(el('p', 'op-nota', 'Inicio programado: ' + fechaTexto(c.fecha_programada) + '. Indica la fecha de fin de la ejecución para pasar a Culminado.'));
    const fechaFin = Object.assign(el('input'), {type: 'date', value: hoy(), required: true});
    const campo = el('label', 'op-campo'); campo.append(el('span', null, 'Fin de la ejecución (fecha)'), fechaFin); form.append(campo);
    const error = errorCaja(); form.append(error);
    const derecha = el('div', 'cc-validacion-derecha'); derecha.append(form);
    ventana('Culminar · ' + (c.cotizacion || c.key), izquierda, derecha, [[
      'Confirmar culminación', 'cn-verde', 'fa-flag-checkered', conError(error, async () => {
        if (!fechaFin.value) throw Error('Elige la fecha de fin de la ejecución.');
        await ejecutarAccion(c, 'culminar', {fecha_fin: fechaFin.value});
        dialogo.close(); avisar('Caso culminado: ' + (c.cotizacion || c.key));
      })
    ]]);
  }

  function anular(c) {
    const izquierda = fichasCaso(c);
    const form = el('section', 'cc-ficha cn-aprobacion');
    const h = el('h4', 'cc-ficha-titulo'); h.append(icono('fa-ban'), el('span', null, 'Anular caso')); form.append(h);
    form.append(el('p', 'op-nota', 'El caso pasará a la pestaña Extorno para registrar la devolución del presupuesto.'));
    const motivo = Object.assign(el('textarea'), {maxLength: 1000, placeholder: 'Motivo de anulación'});
    const campo = el('label', 'op-campo'); campo.append(el('span', null, 'Motivo de anulación'), motivo); form.append(campo);
    const error = errorCaja(); form.append(error);
    const derecha = el('div', 'cc-validacion-derecha'); derecha.append(form);
    ventana('Anular · ' + (c.cotizacion || c.key), izquierda, derecha, [[
      'Anular caso', 'cn-rojo', 'fa-ban', conError(error, async () => {
        if (!motivo.value.trim()) throw Error('Escribe el motivo de anulación.');
        await ejecutarAccion(c, 'anular', {motivo: motivo.value.trim()});
        dialogo.close(); avisar('Caso anulado: ' + (c.cotizacion || c.key) + ' pasó a Extorno.');
      })
    ]]);
  }

  function mostrarExtorno(c) {
    const izquierda = el('div', 'cc-validacion-izquierda');
    izquierda.append(fichaDetalleCaso(c));
    const derecha = el('div', 'cc-validacion-derecha');
    derecha.append(ficha('fa-ban', 'Motivo de anulación', [['Motivo', c.motivo_anulacion || '-']]));
    const caja = el('section', 'cc-ficha');
    const h = el('h4', 'cc-ficha-titulo'); h.append(icono('fa-receipt'), el('span', null, 'Comprobante')); caja.append(h);
    const pendiente = c.extorno_estado !== 'Extornado';
    const editable = pendiente && puedeGestionar;
    const fotoActual = c.extorno_foto || '';
    if (fotoActual) {
      const a = el('a', 'op-reporte-fotos'); a.href = fotoActual; a.target = '_blank'; a.rel = 'noopener';
      const img = el('img'); img.src = fotoActual; img.alt = 'Comprobante de devolución'; a.append(img); caja.append(a);
    }
    if (editable) {
      const foto = Object.assign(el('input'), {type: 'file', accept: 'image/png,image/jpeg,image/webp', required: true});
      const campo = el('label', 'op-campo'); campo.append(el('span', null, 'Subir comprobante'), foto); caja.append(campo);
      const error = errorCaja(); caja.append(error);
      const btn = el('button', 'op-btn-principal'); btn.type = 'button';
      btn.append(icono('fa-rotate-left'), el('span', null, 'Registrar devolución'));
      btn.addEventListener('click', conError(error, async () => {
        if (!foto.files.length) throw Error('Adjunta el comprobante de la devolución.');
        const datos = new FormData();
        datos.append('monto', Number(c.monto || 0).toFixed(2));
        datos.append('foto', foto.files[0]);
        const r = await fetch(API + '/' + encodeURIComponent(c.key) + '/extorno', {method: 'POST', body: datos});
        const j = await leerJson(r);
        if (!r.ok || j.error) throw Error(j.error || 'No se pudo registrar la devolución.');
        dialogo.close(); await recargar(); avisar('Devolución registrada: ' + (c.cotizacion || c.key));
      }));
      caja.append(btn);
    } else if (!fotoActual) {
      caja.append(el('p', 'op-nota', 'Sin comprobante registrado.'));
    }
    derecha.append(caja);
    ventana([c.cotizacion || c.key, clienteTexto(c)].filter(Boolean).join(' · '), izquierda, derecha, []);
  }

  function extornar(c) { mostrarExtorno(c); }

  async function descargarFacturas(c) {
    const url = API + '/' + encodeURIComponent(c.key) + '/facturas';
    const r = await fetch(url);
    if (!r.ok) { const j = await leerJson(r); avisar(j.error || 'No se pudieron descargar las facturas.'); return; }
    window.location.assign(url);
  }

  function descargarCorreoCliente(c) {
    if (!c.correo_cliente) return;
    window.open(c.correo_cliente, '_blank', 'noopener');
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
  function accionEntregables(c) {
    return ['Entregables', 'cn-azul', 'fa-download', evento => abrirDesplegable(evento, 'Entregables', [
      {titulo: 'Cotización', icono: 'fa-file-pdf', disponible: true, fn: () => descargarCotizacion(c)},
      {titulo: 'Correo', icono: 'fa-envelope-open-text', disponible: !!c.correo_cliente, fn: () => descargarCorreoCliente(c)},
      {titulo: 'Facturas', icono: 'fa-file-invoice', disponible: !!c.tiene_facturas, fn: () => descargarFacturas(c)},
      {titulo: 'Ficha sustento', icono: 'fa-file-excel', disponible: !!c.tiene_ficha, fn: () => descargarFichaSustento(c)},
    ])];
  }
  function botonEntregables(c, tamano) { return botonRedondo(accionEntregables(c), tamano); }
  function botonAcciones(acciones, tamano) {
    if (!acciones.length) return null;
    const items = acciones.map(([titulo, clase, iconoNombre, fn]) => ({titulo, clase, icono: iconoNombre, disponible: true, fn}));
    return botonRedondo(['Acciones', 'cn-neutro', 'fa-gear', evento => abrirDesplegable(evento, 'Acciones', items)], tamano);
  }

  function fichaSustento(c) {
    if (!window.NucleusFichaSustento) { avisar('No se pudo cargar la ficha de sustento.'); return; }
    window.NucleusFichaSustento.abrir(c, {
      contexto: 'operaciones',
      editable: puedeGestionar,
      alFallbackPext: () => documentar(c),
      alDocumentar: async () => { await recargar(); },
    });
  }

  function documentar(c) {
    const izquierda = fichasCaso(c);
    const form = el('section', 'cc-ficha cn-aprobacion');
    const h = el('h4', 'cc-ficha-titulo'); h.append(icono('fa-camera'), el('span', null, 'Reporte fotográfico')); form.append(h);
    form.append(el('p', 'op-nota', 'Al guardar el reporte fotográfico el caso pasa a Documentado.'));
    const fecha = Object.assign(el('input'), {type: 'date', value: hoy(), required: true});
    const comentario = Object.assign(el('textarea'), {maxLength: 1500, placeholder: 'Comentario del trabajo realizado (opcional)'});
    const fotos = Object.assign(el('input'), {type: 'file', accept: 'image/jpeg,image/png,image/webp', multiple: true, required: true});
    for (const [texto, control] of [['Fecha del reporte', fecha], ['Comentario (opcional)', comentario], ['Fotos (JPG, PNG o WEBP)', fotos]]) {
      const campo = el('label', 'op-campo'); campo.append(el('span', null, texto), control); form.append(campo);
    }
    const error = errorCaja(); form.append(error);
    const derecha = el('div', 'cc-validacion-derecha'); derecha.append(form);
    ventana('Reporte fotográfico · ' + (c.cotizacion || c.key), izquierda, derecha, [[
      'Guardar reporte', 'cn-verde', 'fa-camera', conError(error, async () => {
        if (!fotos.files.length) throw Error('Adjunta al menos una foto del reporte.');
        const datos = new FormData(); datos.append('fecha', fecha.value); datos.append('comentario', comentario.value.trim());
        for (const archivo of fotos.files) datos.append('fotos', archivo);
        const r = await fetch(API + '/' + encodeURIComponent(c.key) + '/reporte', {method: 'POST', body: datos});
        const j = await leerJson(r);
        if (!r.ok || j.error) throw Error(j.error || 'No se pudo guardar el reporte.');
        dialogo.close(); await recargar(); avisar('Reporte fotográfico guardado: ' + (c.cotizacion || c.key));
      })
    ]]);
  }

  function accionesDe(c) {
    if (regularizableEnTab(c)) {
      return accionesRegular(c, false);
    }
    if (c.estado === 'pdt_programar') {
      const lista = [];
      if (MODULO === 'documentacion') lista.push(['Abrir ficha', 'cn-azul', 'fa-screwdriver-wrench', () => fichaSustento(c)]);
      if (!puedeGestionar) return lista;
      lista.push(
        ['WO/Site', 'cn-azul', 'fa-pen', () => editarWoSite(c)],
        ['Programar', 'cn-verde', 'fa-calendar-plus', () => programar(c)],
        ['Anular', 'cn-rojo', 'fa-ban', () => anular(c)],
      );
      return lista;
    }
    if (c.estado === 'en_ejecucion') {
      const lista = [];
      if (MODULO === 'documentacion') lista.push(['Abrir ficha', 'cn-azul', 'fa-screwdriver-wrench', () => fichaSustento(c)]);
      lista.push(['WO/Site', 'cn-azul', 'fa-pen', () => editarWoSite(c)], ['Estatus', 'cn-azul', 'fa-clipboard-list', () => verDetalle(c)]);
      if (puedeGestionar) lista.push(['Anular', 'cn-rojo', 'fa-ban', () => anular(c)]);
      return lista;
    }
    if (c.estado === 'culminado') {
      const lista = [['Abrir ficha', 'cn-azul', 'fa-screwdriver-wrench', () => fichaSustento(c)]];
      if (puedeGestionar) lista.push(['Anular', 'cn-rojo', 'fa-ban', () => anular(c)]);
      return lista;
    }
    if (c.estado === 'extorno') {
      const lista = [];
      if (puedeGestionar && c.extorno_estado !== 'Extornado') lista.push(['Devolver', 'cn-verde', 'fa-receipt', () => extornar(c)]);
      if (c.foto_pago) lista.push(['Ver depósito', 'cn-azul', 'fa-image', () => window.open(c.foto_pago, '_blank', 'noopener')]);
      return lista;
    }
    if (c.estado === 'documentado') return [['Abrir ficha', 'cn-azul', 'fa-screwdriver-wrench', () => fichaSustento(c)]];
    return [['Estatus', 'cn-azul', 'fa-clipboard-list', () => verDetalle(c)]];
  }

  async function descargarCotizacion(c) {
    try {
      const r = await fetch('/api/cot-new/pdf', {
        method: 'POST',
        headers: {'Content-Type': 'application/json', 'X-Nucleus-Vista': 'cot-new', 'X-Nucleus-Operaciones': '1'},
        body: JSON.stringify({key: c.key}),
      });
      if (!r.ok) throw Error((await leerJson(r)).error || 'No se pudo descargar la cotización.');
      descargar(await r.blob(), (c.cotizacion || c.key) + '.pdf');
    } catch (e) { avisar(e.message); }
  }

  async function descargarFichaSustento(c) {
    try {
      const wos = String(c.wo || '').split(/\s*[,;|\n]\s*/).map(x => x.trim()).filter(Boolean);
      const listaWos = wos.length ? wos : [''];
      for (const wo of listaWos) {
        const r = await fetch('/api/cotizacion/sustento/expediente?' + new URLSearchParams({key: c.key, wo}),
          {headers: {'X-Nucleus-Vista': 'cot-new', 'X-Nucleus-Operaciones': '1'}});
        if (!r.ok) throw Error((await leerJson(r)).error || 'No se pudo descargar la ficha de sustento.');
        const nombre = (r.headers.get('Content-Disposition') || '').match(/filename\*?=(?:UTF-8'')?"?([^";]+)/i)?.[1];
        descargar(await r.blob(), nombre ? decodeURIComponent(nombre) : 'Ficha_sustento_' + (c.cotizacion || c.key) + '.xlsx');
      }
    } catch (e) { avisar(e.message); }
  }

  // Los casos anteriores a noviembre (jul–oct) se pueden ocultar desde la tuerca.
  const sinAntiguos = lista => ocultarAntiguos ? lista.filter(c => !c.anterior_noviembre) : lista;
  const delCliente = () => sinAntiguos(casos).filter(c => !cliente || c.cliente === cliente);
  function coincideFiltros(c, excepto) {
    const q = plano(busqueda.trim());
    if (q) {
      const texto = [c.cotizacion, c.key, c.cliente, c.cliente_nombre, c.site, c.wo, c.motivo, c.supervisor,
        c.tipo_gasto, c.responsable, c.estado_texto, textoExtra(c)].join(' ');
      if (!plano(texto).includes(q)) return false;
    }
    for (const [id, valores] of filtros.entries()) {
      if (id !== excepto && !valores.has(COLS[id].texto(c))) return false;
    }
    for (const [id, termino] of Object.entries(busquedas)) {
      if (id !== excepto && !plano(String(COLS[id].texto(c))).includes(plano(termino.trim()))) return false;
    }
    return true;
  }
  function filasBase(excepto) {
    return delCliente().filter(c => enPestana(c, tab) && coincideFiltros(c, excepto));
  }
  function visibles() {
    const filas = filasBase(null);
    const col = orden ? COLS[orden.col] : null;
    if (!col || !columnasVisibles().includes(orden.col)) return filas;
    return filas.sort((a, b) => {
      const va = col.orden ? col.orden(a) : col.texto(a);
      const vb = col.orden ? col.orden(b) : col.texto(b);
      let cmp = (typeof va === 'number' && typeof vb === 'number')
        ? va - vb
        : String(va ?? '').localeCompare(String(vb ?? ''), 'es', {numeric: true, sensitivity: 'base'});
      return cmp * orden.dir;
    });
  }

  function abrirFiltro(id, boton) {
    const caja = $('cc-filtro');
    if (!caja.hidden && caja.dataset.col === id) { caja.hidden = true; return; }
    const col = COLS[id];
    const valores = [...new Set(filasBase(id).map(c => col.texto(c)))].sort((a, b) => String(a).localeCompare(String(b), 'es', {numeric: true}));
    const marcados = new Set(filtros.get(id) || valores);
    const buscar = Object.assign(el('input'), {type: 'search', placeholder: 'Buscar valor', value: ''});
    const lista = el('div', 'cc-filtro-valores');
    const usaArbol = !!(window.NucleusFiltroFecha && window.NucleusFiltroFecha.esColumnaFecha(valores));
    let elegidosDe;
    if (usaArbol) {
      const arbol = window.NucleusFiltroFecha.construir({valores, marcados, contenedor: lista, buscar, conTodos: false});
      elegidosDe = () => arbol.elegidos();
    } else {
      const opciones = valores.map(valor => {
        const etiqueta = el('label', 'cc-filtro-opcion');
        const check = Object.assign(el('input'), {type: 'checkbox', checked: marcados.has(valor)});
        check.value = valor;
        etiqueta.append(check, ' ', String(valor));
        lista.append(etiqueta);
        return {valor, etiqueta, check};
      });
      buscar.addEventListener('input', () => {
        const q = plano(buscar.value.trim());
        opciones.forEach(o => { o.etiqueta.hidden = !!q && !plano(String(o.valor)).includes(q); });
      });
      elegidosDe = () => opciones.filter(o => o.check.checked).map(o => o.valor);
    }
    const pie = el('div', 'cc-filtro-pie');
    const limpiar = el('button', '', 'Limpiar'); limpiar.type = 'button';
    limpiar.addEventListener('click', () => { filtros.delete(id); caja.hidden = true; pintar(); });
    const aplicar = el('button', '', 'Aplicar'); aplicar.type = 'button';
    aplicar.addEventListener('click', () => {
      const elegidos = elegidosDe();
      if (!elegidos.length) { filtros.set(id, new Set()); }
      else if (elegidos.length === valores.length) filtros.delete(id);
      else filtros.set(id, new Set(elegidos));
      caja.hidden = true; pintar();
    });
    pie.append(limpiar, aplicar);
    caja.replaceChildren(buscar, lista, pie);
    caja.dataset.col = id; caja.hidden = false;
    const rect = boton.getBoundingClientRect();
    caja.style.left = Math.max(8, Math.min(rect.left, window.innerWidth - caja.offsetWidth - 8)) + 'px';
    caja.style.top = Math.max(8, Math.min(rect.bottom + 4, window.innerHeight - caja.offsetHeight - 8)) + 'px';
    buscar.focus();
  }

  function pintarEncabezado() {
    const tabla = $('op-tabla');
    tabla.style.setProperty('--cc-cols', plantilla());
    const cols = columnasVisibles();
    const minimo = Math.max(MINIMO, cols.reduce((s, id) => s + parseInt(COLS[id].ancho.slice(7), 10), 0) + 12 * cols.length + ANCHO_ACCIONES + 40 + 48);
    tabla.style.setProperty('--cc-min', minimo + 'px');
    const cab = $('op-encabezado'); cab.replaceChildren();
    const selTh = el('div', 'cc-th cc-th-nombre cc-acciones-cab cc-seleccion');
    const todas = Object.assign(el('input'), {type: 'checkbox', title: 'Seleccionar todos los visibles'});
    const filas = visibles();
    todas.checked = filas.length > 0 && filas.every(c => seleccionadas.has(c.key));
    todas.addEventListener('change', () => {
      filas.forEach(c => todas.checked ? seleccionadas.add(c.key) : seleccionadas.delete(c.key));
      pintar();
    });
    selTh.append(todas); cab.append(selTh);
    cab.append(el('div', 'cc-th cc-th-nombre cc-acciones-cab cc-col-acciones', 'Acciones'));
    for (const id of cols) {
      const col = COLS[id], th = el('div', 'cc-th' + (col.num ? ' cc-th-num' : ''));
      const fila = el('div', 'cc-th-fila'); fila.draggable = true; fila.title = 'Arrastra para mover la columna';
      const sentido = orden?.col === id ? orden.dir : 0;
      const ordenar = el('button', 'cc-th-btn' + (sentido ? ' activo' : '')); ordenar.type = 'button';
      ordenar.append(icono(sentido === 1 ? 'fa-arrow-up-short-wide' : sentido === -1 ? 'fa-arrow-down-wide-short' : 'fa-sort'));
      ordenar.title = sentido === 1 ? 'De menor a mayor · clic: de mayor a menor' : sentido === -1 ? 'De mayor a menor · clic: quitar orden' : 'Ordenar de menor a mayor';
      ordenar.addEventListener('click', e => { e.stopPropagation(); orden = sentido === 1 ? {col: id, dir: -1} : sentido === -1 ? null : {col: id, dir: 1}; pintar(); });
      const filtrar = el('button', 'cc-th-btn' + (filtros.has(id) ? ' activo' : '')); filtrar.type = 'button';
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
        if (!COLS[origen] || origen === id) return pintarEncabezado();
        const antes = th.classList.contains('soltar-antes');
        columnas = columnas.filter(c => c !== origen);
        columnas.splice(columnas.indexOf(id) + (antes ? 0 : 1), 0, origen);
        guardarColumnas(); pintar();
      });
      cab.append(th);
    }
  }

  const resumenPlata = s => 'S/ ' + s.toLocaleString('es-PE', {minimumFractionDigits: s >= 1000 || !s ? 0 : 2, maximumFractionDigits: s >= 1000 ? 0 : 2});
  const opcionesCliente = [];
  function pintarCliente() {
    $('op-cliente-texto').textContent = cliente ? (CLIENTES[cliente] || cliente) : 'Todos los clientes';
    const pill = $('op-cliente-btn').closest('.cc-proyecto-pill');
    if (pill) pill.classList.toggle('activo', !!cliente);
    opcionesCliente.forEach(b => {
      b.setAttribute('aria-selected', String(b.dataset.valor === cliente));
      b.lastChild.textContent = sinAntiguos(casos).filter(c => !b.dataset.valor || c.cliente === b.dataset.valor).length;
    });
  }

  function pintar() {
    cerrarDesplegable();
    pintarCliente();
    document.querySelectorAll('.op-tab').forEach(b => {
      const activo = b.dataset.tab === tab;
      b.classList.toggle('activa', activo); b.setAttribute('aria-selected', String(activo));
    });
    const delFiltro = delCliente().filter(c => coincideFiltros(c));
    document.querySelectorAll('[data-cuenta]').forEach(n => { n.textContent = delFiltro.filter(c => enPestana(c, n.dataset.cuenta)).length; });
    document.querySelectorAll('[data-plata]').forEach(p => {
      const suma = delFiltro.filter(c => enPestana(c, p.dataset.plata)).reduce((t, c) => t + Number(c.monto || 0), 0);
      p.textContent = resumenPlata(suma); p.title = 'Total: ' + dinero(suma);
    });
    $('op-excel').disabled = !casos.length;
    pintarEncabezado();
    const lista = $('op-lista'); lista.replaceChildren();
    const filas = visibles();
    if (!filas.length) {
      const hayFiltro = busqueda.trim() || cliente || ocultarAntiguos || filtros.size || Object.keys(busquedas).length;
      lista.append(el('p', 'cc-vacio', hayFiltro ? 'No hay casos con el filtro actual.' : 'No hay casos en esta etapa.'));
      return;
    }
    for (const c of filas) {
      const fila = el('div', 'cc-card cc-resumen cc-fila-solicitud op-fila');
      fila.addEventListener('click', e => { if (!e.target.closest('button,a,input')) verDetalle(c); });
      const sel = el('span', 'cc-seleccion');
      const check = Object.assign(el('input'), {type: 'checkbox', checked: seleccionadas.has(c.key)});
      check.setAttribute('aria-label', 'Seleccionar ' + (c.cotizacion || c.key));
      check.addEventListener('click', e => e.stopPropagation());
      check.addEventListener('change', () => { if (check.checked) seleccionadas.add(c.key); else seleccionadas.delete(c.key); pintar(); });
      sel.append(check); fila.append(sel);
      const controles = el('span', 'cc-acciones-rapidas cc-col-acciones');
      const botones = [botonEntregables(c)];
      if (tab === 'culminados') {
        botones.push(botonVerDetalle(c));
      } else {
        const menuAcciones = botonAcciones(accionesDe(c));
        if (menuAcciones) botones.push(menuAcciones);
      }
      controles.append(...botones);
      fila.append(controles);
      for (const id of columnasVisibles()) fila.append(COLS[id].celda(c));
      lista.append(fila);
    }
  }

  // Al cambiar de pestaña se conserva la búsqueda del buscador superior (para ver si el caso está ahí).
  document.querySelectorAll('.op-tab').forEach(b => b.addEventListener('click', () => {
    tab = b.dataset.tab; filtros = new Map(); busquedas = {}; orden = null; seleccionadas.clear();
    try { localStorage.setItem(CLAVE_TAB, tab); } catch (_) {}
    pintar();
  }));
  $('cc-buscar').addEventListener('input', e => {
    busqueda = e.target.value;
    // Si en la pestaña actual no hay coincidencias, salta a la primera pestaña donde está el registro.
    if (busqueda.trim()) {
      const buscados = delCliente().filter(c => coincideFiltros(c));
      if (!buscados.some(c => enPestana(c, tab))) {
        const destino = [...document.querySelectorAll('.op-tab')].map(b => b.dataset.tab).find(t => buscados.some(c => enPestana(c, t)));
        if (destino) {
          tab = destino; filtros = new Map(); busquedas = {}; orden = null; seleccionadas.clear();
          try { localStorage.setItem(CLAVE_TAB, tab); } catch (_) {}
        }
      }
    }
    pintar();
  });

  // Cliente (píldora)
  const botonCliente = $('op-cliente-btn'), menuCliente = $('op-cliente-menu');
  const cerrarCliente = () => { menuCliente.hidden = true; botonCliente.setAttribute('aria-expanded', 'false'); };
  [['', 'Todos los clientes'], ...Object.entries(CLIENTES)].forEach(([valor, texto]) => {
    const b = el('button', 'cc-proyecto-opcion'); b.type = 'button'; b.setAttribute('role', 'option'); b.dataset.valor = valor;
    const punto = el('span', 'cc-proyecto-punto ' + (valor ? 'project-badge--' + valor.toLowerCase() : 'cc-proyecto-todos'));
    b.append(icono('fa-check cc-proyecto-check'), punto, el('span', null, texto), el('span', 'cc-proyecto-cuenta', '0'));
    b.addEventListener('click', () => { cerrarCliente(); cliente = valor; pintar(); });
    menuCliente.append(b); opcionesCliente.push(b);
  });
  botonCliente.addEventListener('click', e => { e.stopPropagation(); const abrir = menuCliente.hidden; menuCliente.hidden = !abrir; botonCliente.setAttribute('aria-expanded', String(abrir)); });

  // Exportar
  const excel = $('op-excel'), menuExportar = $('op-exportar-menu');
  const cerrarExportar = () => { menuExportar.hidden = true; excel.setAttribute('aria-expanded', 'false'); };
  function descargar(blob, nombre) {
    const a = el('a'); a.href = URL.createObjectURL(blob); a.download = nombre;
    document.body.append(a); a.click(); a.remove();
    setTimeout(() => URL.revokeObjectURL(a.href), 1000);
  }
  excel.addEventListener('click', e => {
    e.stopPropagation();
    if (!menuExportar.hidden) return cerrarExportar();
    $('op-exportar-pestana').textContent = (NOMBRE_TAB[tab] || tab) + ' · ' + visibles().length + ' casos';
    $('op-exportar-todo').textContent = 'Todas las etapas · ' + delCliente().length + ' casos';
    const btnSel = $('op-exportar-seleccion');
    btnSel.disabled = !seleccionadas.size;
    $('op-exportar-seleccion-txt').textContent = seleccionadas.size ? seleccionadas.size + ' caso(s) marcados' : 'Marca casos en la tabla';
    menuExportar.hidden = false; excel.setAttribute('aria-expanded', 'true');
  });
  menuExportar.querySelectorAll('.cc-exportar-opcion').forEach(o => o.addEventListener('click', async () => {
    cerrarExportar();
    const alcance = o.dataset.alcance;
    const ids = alcance === 'seleccion' ? casos.filter(c => seleccionadas.has(c.key) && !(ocultarAntiguos && c.anterior_noviembre)).map(c => c.id)
      : (alcance === 'todo' ? delCliente() : visibles()).map(c => c.id);
    if (!ids.length) { avisar('No hay casos para exportar.'); return; }
    excel.disabled = true; excel.setAttribute('aria-busy', 'true');
    try {
      const r = await fetch(API + '/exportar', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(ids)});
      if (!r.ok) throw Error((await leerJson(r)).error || 'No se pudo exportar.');
      const prefijo = MODULO === 'documentacion' ? 'Documentacion' : 'Operaciones';
      descargar(await r.blob(), alcance === 'todo' ? prefijo + '.xlsx'
        : alcance === 'seleccion' ? prefijo + '-seleccionados.xlsx' : prefijo + '-' + (NOMBRE_TAB[tab] || tab) + '.xlsx');
    } catch (e) { avisar(e.message); }
    finally { excel.removeAttribute('aria-busy'); excel.disabled = !casos.length; }
  }));

  // Tuerca
  const ajustes = $('op-ajustes-btn'), menuAjustes = $('op-ajustes-menu');
  const cerrarAjustes = () => { menuAjustes.hidden = true; ajustes.setAttribute('aria-expanded', 'false'); };
  ajustes.addEventListener('click', e => { e.stopPropagation(); const abrir = menuAjustes.hidden; menuAjustes.hidden = !abrir; ajustes.setAttribute('aria-expanded', String(abrir)); });
  menuAjustes.addEventListener('click', async e => {
    const opcion = e.target.closest('[data-accion]'); if (!opcion) return;
    e.stopPropagation(); cerrarAjustes();
    const accion = opcion.dataset.accion;
    if (accion === 'estatus') { abrirEstatus(); return; }
    if (accion === 'regularizacion') {
      try {
        const r = await fetch('/api/regularizacion/Operaciones', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({activo: !modoRegularizacion})});
        const j = await leerJson(r);
        if (!r.ok || j.error) throw Error(j.error || 'No se pudo cambiar el modo regularización.');
        modoRegularizacion = !!j.activo;
        actualizarRegularizacion();
        await recargar();
        avisar(modoRegularizacion ? 'Modo regularización ACTIVADO para casos del 01/11/2026 al 15/12/2026. Casos pasados a Pdt. Programar: ' + (j.liberados || 0) + '.' : 'Modo regularización desactivado.');
      } catch (err) { avisar(err.message); }
      return;
    }
    if (accion === 'antiguos') {
      ocultarAntiguos = !ocultarAntiguos;
      try { localStorage.setItem('op-ocultar-antiguos', ocultarAntiguos ? '1' : '0'); } catch (_) {}
      actualizarAntiguos();
      seleccionadas.clear();
      pintar();
    }
  });

  document.addEventListener('click', e => {
    if (!menuExportar.hidden && !menuExportar.contains(e.target)) cerrarExportar();
    if (!menuCliente.hidden && !menuCliente.contains(e.target) && !botonCliente.contains(e.target)) cerrarCliente();
    if (!menuAjustes.hidden && !menuAjustes.contains(e.target) && !ajustes.contains(e.target)) cerrarAjustes();
    if (!$('cc-filtro').hidden && !$('cc-filtro').contains(e.target) && !e.target.closest('.cc-th-btn')) $('cc-filtro').hidden = true;
  });
  document.addEventListener('keydown', e => {
    if (e.key === 'Escape') { cerrarExportar(); cerrarCliente(); cerrarAjustes(); cerrarDesplegable(); $('cc-filtro').hidden = true; }
  });

  async function iniciar() {
    try { await recargar(); }
    catch (e) {
      $('op-lista').replaceChildren(el('p', 'cc-alerta', e.message));
    }
  }
  actualizarAntiguos();
  pintarEncabezado();
  iniciar();
})();
