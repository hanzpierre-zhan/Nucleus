/* FLM con el diseño de Caja Chica (mismas clases cc-*): barra con buscador, pestañas por estado y botones redondos.
   Solo diseño: reutiliza Nuevo WO, Menú, Excel y la paginación de la tabla clásica; no cambia datos ni funciones. */
(() => {
  'use strict';
  const main = document.querySelector('.excel-main.vista-flm');
  if (!main) return;
  const $ = id => document.getElementById(id);
  const el = (tag, cls, texto) => { const n = document.createElement(tag); if (cls) n.className = cls; if (texto !== undefined) n.textContent = texto; return n; };
  const icono = nombre => { const i = el('i', 'fa-solid ' + nombre); i.setAttribute('aria-hidden', 'true'); return i; };
  const plano = t => String(t ?? '').normalize('NFD').replace(/[̀-ͯ]/g, '').toLowerCase();

  const TODOS = ['', 'Todos', '#3b82f6', 'fa-list'];
  const ESTILOS_ESTADO = {
    pendiente: ['#a16207', 'fa-clock'],
    proceso: ['#2563eb', 'fa-screwdriver-wrench'],
    completado: ['#15803d', 'fa-circle-check'],
    cancelado: ['#64748b', 'fa-ban'],
  };
  const grupoDe = estado => {
    const e = plano(estado);
    if (/cancel|cencell|reject|rechaz|anulad/.test(e)) return 'cancelado';
    if (/complet|closed|cerrad|culmin/.test(e)) return 'completado';
    if (/inprocess|process|arrive|depart|ejecuc/.test(e)) return 'proceso';
    return e ? 'pendiente' : '';
  };
  const CHIP = {pendiente: 'fv-chip-pendiente', proceso: 'fv-chip-proceso', completado: 'fv-chip-completado', cancelado: 'fv-chip-cancelado'};

  // ── SLA por proyecto ──
  // Claro (mismas reglas que la página SLA): CM desde Dispatch Time; PM y PLM desde Arrive Time. Objetivo: SLA Hour (min).
  //   Cerrado (completed/closed): termina en Complete Time y cumple según SLA Status.
  // Entel: desde dispatch_time hasta SubmitTime(complete), menos Total SLA Pause Duration (segundos).
  //   Objetivo según Fault Level (KPI OM Sitios): Crítica/Critical 4 h · Alta/Major 4 h · Media 6 h · Baja/Minor 48 h.
  //   "SLA Cobra" es nuestro cálculo, para contrastarlo con el SLA Status que trae la data.
  const esClaro = main.dataset.proyecto === 'FLM - CLARO';
  const esEntel = main.dataset.proyecto === 'FLM - ENTEL';
  const esIntegratel = main.dataset.proyecto === 'FLM - INTEGRATEL';
  // Entel: las pestañas salen del estado de la programación; si está vacío, de Operate Phase.
  const CAMPO_ESTADO_ENTEL = 'CorrectiveMaintenance_TaskStatus(schedule )';
  const campoPestanas = esClaro || esIntegratel ? 'Task Status' : esEntel ? CAMPO_ESTADO_ENTEL : 'Ticket Status';
  const camposPestanas = esEntel ? [CAMPO_ESTADO_ENTEL, 'Operate Phase'] :
    campoPestanas === 'Task Status' ? [campoPestanas] :
    [campoPestanas, 'Estado de la tarea (WO State)', 'Estado de la tarea'];
  const SIN_ESTADO = '__sin_estado__';
  const SECUENCIA_ESTADOS = [
    /^(dispatch(ed)?|despachad[oa])$/,
    /^(accept(ed)?|aceptad[oa])$/,
    /^(depart(ed)?|en ruta)$/,
    /^(arriv(e|ed)|en sitio)$/,
    /^(in[ _-]?process|en proceso)$/,
    /^(complet(e|ed)|completad[oa])$/,
    /^(leave|left|salida)$/,
    /^(close(d)?|cerrad[oa])$/,
    /^(cancel(ed|led)?|cencelled|cancelad[oa]|anulad[oa]|reject(ed)?|rechazad[oa])$/,
  ];
  const posicionEstado = estado => {
    if (estado === SIN_ESTADO) return SECUENCIA_ESTADOS.length + 1;
    const posicion = SECUENCIA_ESTADOS.findIndex(patron => patron.test(estado));
    return posicion < 0 ? SECUENCIA_ESTADOS.length : posicion;
  };
  const conSla = esClaro || esEntel || esIntegratel;
  // Integratel trae su estado de SLA en "Sla Status" (la otra columna, "SLA Status", es vieja).
  const CAMPO_ESTADO = esIntegratel ? 'Sla Status' : 'SLA Status';
  const PAUSAS = ['First', 'Second', 'Third', 'Fourth', 'Fifth'];
  const COLUMNAS_SLA = esEntel
    ? ['Ticket Status', 'Fault Level(create)', 'dispatch_time', 'SubmitTime(complete)', 'Total SLA Pause Duration', 'SLA Status',
       // Formato en español (WOs All Entel.xlsx, clave Número de WO).
       'Estado de la tarea (WO State)', 'Fault Level', 'Fecha de creación (WO Creation date)', 'Fecha y hora de WO a estado complete']
    : esIntegratel
      ? ['Task Type', 'Task Status', 'Dispatch Time', 'First Complete Time', 'Require Finish Time', 'Sla', 'Sla Status', 'Reject Counter',
         ...PAUSAS.flatMap(n => [n + ' Pause Time', n + ' Resume Time'])]
      : ['Task Type', 'Task Status', 'Dispatch Time', 'Arrive Time', 'SLA Hour', 'Complete Time', 'SLA Status', 'Schedule Operator'];
  const estadoDe = f => camposPestanas.map(c => String(f[c] ?? '').trim().replace(/\s+/g, ' ')).find(Boolean) || '';
  const claveEstado = f => {
    const estado = plano(estadoDe(f));
    return grupoDe(estado) === 'cancelado' ? 'canceled' : estado || SIN_ESTADO;
  };
  const POR_VENCER = [0.25, 60];
  const fecha = v => { const m = String(v || '').match(/^(\d{4})-(\d{2})-(\d{2})[ T](\d{2}):(\d{2})(?::(\d{2}))?/); return m ? new Date(m[1], m[2] - 1, m[3], m[4], m[5], m[6] || 0) : null; };
  const duracion = min => { min = Math.max(0, Math.round(min)); const d = Math.floor(min / 1440), h = Math.floor(min % 1440 / 60), m = min % 60; return d ? d + 'd ' + h + 'h' : h ? h + 'h ' + m + 'm' : m + 'm'; };
  // Abierto: azul en plazo, ámbar por vencer, rojo vencido.
  function abierto(pasado, objetivo, extra = '') {
    if (!objetivo) return {clase: 'fv-sla-gris', icono: 'fa-clock', texto: duracion(pasado), ayuda: 'Abierto hace ' + duracion(pasado) + ' · sin objetivo' + extra};
    const meta = ' · objetivo ' + duracion(objetivo) + extra;
    const resto = objetivo - pasado;
    if (resto < 0) return {clase: 'fv-sla-rojo', icono: 'fa-triangle-exclamation', texto: '+' + duracion(-resto), ayuda: 'Vencido hace ' + duracion(-resto) + meta};
    const urgente = resto <= objetivo * POR_VENCER[0] || resto <= POR_VENCER[1];
    return {clase: urgente ? 'fv-sla-ambar' : 'fv-sla-azul', icono: 'fa-hourglass-half', texto: duracion(resto),
      ayuda: (urgente ? 'Por vencer: quedan ' : 'En plazo: quedan ') + duracion(resto) + meta};
  }
  function cerrado(cumple, falla, usado, ayudaExtra) {
    return {clase: cumple ? 'fv-sla-verde' : falla ? 'fv-sla-rojo' : 'fv-sla-gris', icono: cumple ? 'fa-circle-check' : falla ? 'fa-circle-xmark' : 'fa-stopwatch',
      texto: usado === null ? (cumple ? 'Cumplió' : falla ? 'No cumplió' : 'Cerrado') : duracion(usado),
      ayuda: (cumple ? 'Cumplió el SLA' : falla ? 'No cumplió el SLA' : 'Cerrado') + (usado === null ? '' : ' en ' + duracion(usado)) + ayudaExtra};
  }
  function slaClaro(f) {
    const estado = plano(f['Task Status']);
    if (/cancel/.test(estado)) return null;
    let tipo = String(f['Task Type'] || '').trim().toUpperCase();
    if (!['CM', 'PM', 'PLM'].includes(tipo)) tipo = (String(f._key || '').toUpperCase().match(/^(CM|PLM|PM)\b/) || [])[1] || '';
    if (!tipo || tipo === 'PLM') return null;
    const inicio = fecha(tipo === 'CM' ? f['Dispatch Time'] : f['Arrive Time']);
    const objetivo = Number(f['SLA Hour']) > 0 ? Number(f['SLA Hour']) : null;
    if (!inicio) return {clase: 'fv-sla-gris', icono: 'fa-hourglass-start', texto: 'Sin inicio', ayuda: (tipo === 'CM' ? 'Falta Dispatch Time' : 'Falta Arrive Time')};
    if (/complet|closed/.test(estado)) {
      const fin = fecha(f['Complete Time'] || f['FECHA CAMBIO ESTADO']);
      const st = plano(f['SLA Status']), m = medidaClaro(f);
      return cerrado(st === 'normal', st.includes('violation'), m ? m.neto : fin ? (fin - inicio) / 60000 : null,
        (objetivo ? ' · objetivo ' + duracion(objetivo) : '') + (m && m.pausa ? ' · parada de reloj ' + duracion(m.pausa) : ''));
    }
    const m = medidaClaro(f);
    return abierto(m ? m.neto : (Date.now() - inicio) / 60000, objetivo, m && m.pausa ? ' · parada de reloj ' + duracion(m.pausa) : '');
  }

  const OBJETIVO_ENTEL = {critica: 4, critical: 4, alta: 4, major: 4, media: 6, baja: 48, minor: 48, calidad: 720};  // respaldo si no viene SLA Target Time
  const nivelEntel = f => String(f['Fault Level(create)'] || f['Fault Level'] || '').trim();
  const pausaEntel = f => { const s = Number(String(f['Total SLA Pause Duration'] ?? '').trim()); return s > 0 ? s / 60 : 0; };  // segundos → minutos
  const inicioEntel = f => fecha(f['dispatch_time'] || f['Fecha de creación (WO Creation date)']);
  // Objetivo en minutos: se usa el SLA Target Time del archivo (ya incluye la pausa).
  const objetivoEntel = f => {
    const inicio = inicioEntel(f), target = fecha(f['SLA Target Time']);
    if (target && inicio) {
      const minutos = (target - inicio) / 60000 - pausaEntel(f);
      return minutos > 0 ? minutos : null;
    }
    const horas = OBJETIVO_ENTEL[plano(nivelEntel(f))];
    return horas ? horas * 60 : null;
  };
  // Minutos netos de SLA (sin la parada de reloj); fin = null si sigue abierto.
  // El cierre oficial es Closure Time; el respaldo antiguo es SubmitTime(complete) / complete_time.
  function medidaEntel(f) {
    const inicio = inicioEntel(f);
    if (!inicio) return null;
    const cerrado = /complet|close/.test(plano(estadoDe(f)));
    const fin = cerrado ? fecha(f['Closure Time'] || f['SubmitTime(complete)'] || f['complete_time']
      || f['Fecha y hora de WO a estado complete'] || f['Fecha y hora de WO a estado close'] || f['Hora de Cierre del TT']) : null;
    return {fin, neto: Math.max(0, ((fin || Date.now()) - inicio) / 60000 - pausaEntel(f))};
  }
  // SLA Cobra: "normal" si el tiempo neto no pasó el objetivo; "sla_violation" si lo pasó.
  // Claro: CM desde Dispatch Time, PM/PLM desde Arrive Time, hasta Complete Time; objetivo SLA Hour (min).
  function medidaClaro(f) {
    if (/cancel/.test(plano(f['Task Status']))) return null;
    let tipo = String(f['Task Type'] || '').trim().toUpperCase();
    if (!['CM', 'PM', 'PLM'].includes(tipo)) tipo = (String(f._key || '').toUpperCase().match(/^(CM|PLM|PM)\b/) || [])[1] || '';
    const inicio = fecha(tipo === 'CM' ? f['Dispatch Time'] : f['Arrive Time']);
    const objetivo = Number(f['SLA Hour']) > 0 ? Number(f['SLA Hour']) : null;
    if (!tipo || !inicio || !objetivo) return null;
    const cerrado = /complet|closed/.test(plano(f['Task Status']));
    const fin = cerrado ? fecha(f['Complete Time'] || f['FECHA CAMBIO ESTADO']) : null;
    if (cerrado && !fin) return null;
    // Parada de reloj: Require Finish Time = inicio + SLA Hour + pausa (así lo calcula Claro; coincide con su SLA Status).
    const limite = fecha(f['Require Finish Time']);
    const pausa = limite ? Math.max(0, (limite - inicio) / 60000 - objetivo) : 0;
    return {fin, neto: ((fin || Date.now()) - inicio) / 60000 - pausa, objetivo, pausa};
  }
  // Integratel:
  //   CM: Fault First Occur Time (luego Createtime/Dispatch) → First Complete Time (primer cierre) − pausas,
  //       contra Sla (minutos).
  //   PM: Dispatch Time (luego Createtime) → First Complete Time, contra Require Finish Time.
  //   PLM se omite.
  const rechazosIntegratel = f => { const n = Number(String(f['Reject Counter'] ?? '').trim()); return n > 0 ? n : 0; };
  const inicioIntegratel = f => {
    if (tipoDe(f) === 'CM') return fecha(f['Fault First Occur Time'] || f['Createtime'] || f['Create Time'] || f['Dispatch Time']);
    return fecha(f['Dispatch Time'] || f['Createtime'] || f['Create Time']);
  };
  function medidaIntegratel(f) {
    if (/cancel/.test(plano(f['Task Status']))) return null;
    const inicio = inicioIntegratel(f);
    if (!inicio) return null;
    const cerrado = /complet|closed/.test(plano(f['Task Status'])) || !!String(f['First Complete Time'] || '').trim();
    const fin = cerrado ? fecha(f['First Complete Time'] || f['Complete Time']) : null;
    if (cerrado && !fin) return null;
    const hasta = fin || new Date();
    if (tipoDe(f) === 'CM') {
      const objetivo = Number(f['Sla']) > 0 ? Number(f['Sla']) : null;
      let pausa = 0;
      PAUSAS.forEach(n => {
        const p = fecha(f[n + ' Pause Time']);
        if (!p || p >= hasta) return;
        const r = fecha(f[n + ' Resume Time']), cierre = r && r < hasta ? r : hasta;
        pausa += Math.max(0, (cierre - p) / 60000);
      });
      return {fin, neto: Math.max(0, (hasta - inicio) / 60000 - pausa), objetivo, pausa};
    }
    const limite = fecha(f['Require Finish Time']);
    const objetivo = limite && limite > inicio ? (limite - inicio) / 60000 : null;
    return {fin, neto: (hasta - inicio) / 60000, objetivo, pausa: 0};
  }
  function slaIntegratel(f) {
    if (/cancel/.test(plano(f['Task Status']))) return null;
    const m = medidaIntegratel(f);
    if (!m) return {clase: 'fv-sla-gris', icono: 'fa-hourglass-start', texto: 'Sin inicio', ayuda: 'Falta Fault First Occur Time / Dispatch Time'};
    const pausa = m.pausa ? ' · parada de reloj ' + duracion(m.pausa) : '';
    const meta = m.objetivo ? ' · objetivo ' + duracion(m.objetivo) : tipoDe(f) === 'CM' ? ' · sin Sla' : ' · sin Require Finish Time';
    const rech = rechazosIntegratel(f) ? ' · rechazado ' + rechazosIntegratel(f) + ' vez/veces (cuenta hasta el primer cierre)' : '';
    if (!m.fin) {
      const estado = abierto(m.neto, m.objetivo, pausa);
      return {...estado, icono: 'fa-stopwatch', texto: duracion(m.neto), ayuda: 'Transcurrido ' + duracion(m.neto) + ' · ' + estado.ayuda};
    }
    const cobra = slaCobra(f), data = plano(f[CAMPO_ESTADO]);
    const contraste = data && cobra && data !== cobra ? ' · ⚠ la data dice ' + f[CAMPO_ESTADO] : '';
    return cerrado(cobra === 'normal', cobra === 'sla_violation', m.neto, meta + pausa + rech + contraste);
  }
  // SLA Cobra: "normal" si el tiempo neto no pasó el objetivo; "sla_violation" si lo pasó (abiertos: solo si ya venció).
  function slaCobra(f) {
    if (tipoDe(f) === 'PLM') return '';
    if (esIntegratel) {
      if (/cancel/.test(plano(f['Task Status']))) return '';
      if (tipoDe(f) === 'CM' && !(Number(f['Sla']) > 0)) return 'sin_sla';
      const m = medidaIntegratel(f);
      if (!m || !m.objetivo) return '';
      if (m.neto > m.objetivo) return 'sla_violation';
      return m.fin ? 'normal' : '';
    }
    if (esClaro) {
      // SLA Hour vacío o en 0: se marcan para tenerlos ubicados (no se puede medir sin objetivo).
      const hora = String(f['SLA Hour'] ?? '').trim();
      if (!hora) return 'sin_sla_hour';
      if (Number(hora) === 0) return 'sla_hour_0';
      const m = medidaClaro(f);
      if (!m) return '';
      if (m.neto > m.objetivo) return 'sla_violation';
      return m.fin ? 'normal' : '';
    }
    const m = medidaEntel(f), objetivo = objetivoEntel(f);
    if (!m || objetivo === null) return '';
    if (m.neto > objetivo) return 'sla_violation';
    return m.fin ? 'normal' : '';
  }
  function slaEntel(f) {
    if (/cancel/.test(plano(estadoDe(f)))) return null;
    const m = medidaEntel(f), objetivo = objetivoEntel(f);
    if (!m) return {clase: 'fv-sla-gris', icono: 'fa-hourglass-start', texto: 'Sin inicio', ayuda: 'Falta dispatch_time / Fecha de creación'};
    const pausa = pausaEntel(f) ? ' · parada de reloj ' + duracion(pausaEntel(f)) : '';
    if (!m.fin) {
      // Abierto: muestra el tiempo que va transcurriendo (sin la parada de reloj); el color dice cómo va.
      const estado = abierto(m.neto, objetivo, pausa);
      return {...estado, icono: 'fa-stopwatch', texto: duracion(m.neto), ayuda: 'Transcurrido ' + duracion(m.neto) + ' · ' + estado.ayuda};
    }
    const cobra = slaCobra(f), data = plano(f['SLA Status']);
    const contraste = data && cobra && data !== cobra ? ' · ⚠ la data dice ' + f['SLA Status'] : '';
    return cerrado(cobra === 'normal', cobra === 'sla_violation', m.neto,
      (objetivo === null ? ' · sin objetivo (Fault Level ' + (nivelEntel(f) || 'vacío') + ')' : ' · objetivo ' + duracion(objetivo)) + pausa + contraste);
  }
  const sla = f => (tipoDe(f) === 'PLM' ? null : esEntel ? slaEntel(f) : esIntegratel ? slaIntegratel(f) : slaClaro(f));
  function chipSla(f) {
    const s = sla(f);
    if (!s) return el('span', 'fv-sla fv-sla-vacio', '—');
    const chip = el('span', 'fv-sla ' + s.clase);
    chip.title = s.ayuda; chip.setAttribute('aria-label', 'SLA: ' + s.ayuda);
    chip.append(icono(s.icono), el('span', null, s.texto));
    return chip;
  }

  let tabla = null, grupo = '', texto = '', filtro = null, tipo = '', infoFiltro = '';
  // Filtro por lista de tickets pegada (tuerca): null = sin filtro; si no, el conjunto de códigos.
  let lista = null, faltantes = [];
  const codigo = v => String(v ?? '').trim().toUpperCase();
  function tieneFotos(fila) {
    return ['INICIO', 'PROCESO', 'CIERRE', 'RESGUARDO', 'FOTOS'].some(tipo => {
      let lista = fila['_EVIDENCIA_' + tipo];
      if (typeof lista === 'string') {
        try { lista = JSON.parse(lista); } catch (_) { return false; }
      }
      return Array.isArray(lista) && lista.some(url => typeof url === 'string' && url.trim());
    });
  }
  const tieneInformacion = fila => fila['_fv_tiene_cotizacion'] === true || fila['_fv_tiene_caja'] === true || tieneFotos(fila);
  const coincideInfo = fila => !infoFiltro || tieneInformacion(fila) === (infoFiltro === 'con');
  // El tipo (CM / PM / PLM) se recuerda por proyecto: elegir PLM en Claro no debe vaciar Entel.
  const claveTipo = 'fv-tipo:' + main.dataset.proyecto;
  const clavePestana = 'fv-estado:' + main.dataset.proyecto + (esEntel ? ':correctivo' : '');
  try {
    grupo = localStorage.getItem(clavePestana) || '';
    tipo = localStorage.getItem(claveTipo) || '';
    if (!['', 'CM', 'PM', 'PLM'].includes(tipo)) tipo = '';
  } catch (_) {}
  // El selector CM/PM/PLM queda oculto por ahora; los tickets se ven todos en la pestaña.
  // Tipo de ticket: Task Type (CM, PM o PLM); si no lo trae, el prefijo del N.º de ticket (CM-…, PM-…, PLM-…).
  const tipoDe = f => {
    const t = String(f['Task Type'] || f['Tipo tarea'] || '').trim().toUpperCase();
    if (['CM', 'PM', 'PLM'].includes(t)) return t;
    return (String(f._key || f['Ticket ID'] || f['Número de WO'] || '').toUpperCase().match(/^(CM|PLM|PM)\b/) || [])[1] || '';
  };

  // ── Barra (mismo marcado que Caja Chica) ──
  const gestion = el('section', 'cc-gestion fv-gestion');
  const barra = el('div', 'cc-barra');
  const buscar = Object.assign(el('input'), {type: 'search', id: 'cc-buscar', placeholder: 'Buscar ticket, site, operador o WO'});
  buscar.setAttribute('aria-label', 'Buscar en la tabla');
  const pestanas = el('nav', 'cc-tabs'); pestanas.setAttribute('role', 'tablist'); pestanas.setAttribute('aria-label', campoPestanas);
  const acciones = el('div', 'fv-acciones');
  // Todos · CM · PM · PLM (igual que en la página SLA).
  const tipos = el('nav', 'sla-tipos fv-tipos'); tipos.setAttribute('aria-label', 'Tipo de ticket');
  ['', 'CM', 'PM', 'PLM'].forEach(t => {
    const b = el('button', 'sla-tipo' + (tipo === t ? ' activo' : ''), t || 'Todos'); b.type = 'button'; b.dataset.tipo = t;
    b.setAttribute('aria-pressed', String(tipo === t));
    b.addEventListener('click', () => {
      tipo = t; try { localStorage.setItem(claveTipo, tipo); } catch (_) {}
      tipos.querySelectorAll('.sla-tipo').forEach(x => { x.classList.toggle('activo', x.dataset.tipo === tipo); x.setAttribute('aria-pressed', String(x.dataset.tipo === tipo)); });
      aplicar();
    });
    tipos.append(b);
  });
  const filtros = el('div', 'fv-filtros-vinculos');
  filtros.setAttribute('role', 'group');
  filtros.setAttribute('aria-label', 'Información del ticket');
  const opcionesInfo = [
    ['con', 'Con información', 'fa-circle-info'],
    ['sin', 'Sin información', 'fa-circle-minus'],
  ];
  const botonesInfo = [];
  for (const [clave, titulo, simbolo] of opcionesInfo) {
    const b = el('button', 'fv-menu-item');
    b.type = 'button';
    b.dataset.vinculo = clave;
    b.setAttribute('role', 'switch');
    b.setAttribute('aria-checked', 'false');
    const interruptor = el('span', 'fv-interruptor');
    interruptor.setAttribute('aria-hidden', 'true');
    b.append(icono(simbolo), el('span', null, titulo), interruptor);
    b.addEventListener('click', ev => {
      ev.stopPropagation();
      infoFiltro = infoFiltro === clave ? '' : clave;
      botonesInfo.forEach(x => {
        const activo = infoFiltro === x.clave;
        x.b.classList.toggle('activo', activo);
        x.b.setAttribute('aria-checked', String(activo));
      });
      aplicar();
    });
    botonesInfo.push({b, clave});
    filtros.append(b);
  }
  barra.append(buscar, pestanas, acciones);
  gestion.append(barra);
  let espera;
  buscar.addEventListener('input', () => { clearTimeout(espera); espera = setTimeout(() => { texto = buscar.value; aplicar(); }, 200); });

  function aplicar() {
    if (filtro) { tabla.removeFilter(filtro); filtro = null; }
    // Si la pestaña recordada ya no existe en este grupo, se vuelve a "Todos".
    if (grupo && !(new Set(tabla.getData().map(claveEstado))).has(grupo)) {
      grupo = '';
      try { localStorage.removeItem(clavePestana); } catch (_) {}
    }
    const campos = tabla.getColumns().filter(c => c.getField() &&
      (c.isVisible() || /site|operat|operador|asignado|\bwo\b/i.test(c.getField()))).map(c => c.getField());
    const q = plano(texto.trim());
    filtro = fila => coincideInfo(fila) && (!tipo || tipoDe(fila) === tipo) && (!grupo || claveEstado(fila) === grupo) && (!q || campos.some(c => plano(fila[c]).includes(q)));
    tabla.addFilter(filtro);
    pintarPestanas();
  }

  // ── Filtrar por lista de tickets: ventana solo para pegar los códigos; los casos se ven en la tabla ──
  let dialogoLista = null;
  function abrirLista() {
    if (!dialogoLista) {
      dialogoLista = el('dialog', 'fv-lista-dialogo');
      const cab = el('header', 'fv-lista-cab');
      const titulo = el('h2', null, 'Filtrar por lista de tickets');
      const botones = el('div', 'fv-lista-botones');
      const ok = el('button', 'fv-redondo fv-verde'); ok.type = 'button'; ok.title = 'Filtrar'; ok.setAttribute('aria-label', 'Filtrar'); ok.append(icono('fa-filter'));
      const cerrar = el('button', 'fv-redondo fv-lista-cerrar'); cerrar.type = 'button'; cerrar.title = 'Cerrar'; cerrar.setAttribute('aria-label', 'Cerrar'); cerrar.append(icono('fa-xmark'));
      botones.append(ok, cerrar); cab.append(titulo, botones);
      const area = Object.assign(el('textarea'), {id: 'fv-lista-codigos', rows: 12, placeholder: 'Pega aquí los N.º WO / Ticket Id\nCM-20261014-00000084\nCM-20261031-00000129'});
      area.setAttribute('aria-label', 'Lista de tickets');
      const ayuda = el('small', 'fv-lista-ayuda', 'Uno por línea, o separados por coma o espacio. Se puede copiar la columna desde Excel.');
      dialogoLista.append(cab, area, ayuda);
      document.body.append(dialogoLista);
      cerrar.addEventListener('click', () => dialogoLista.close());
      ok.addEventListener('click', () => {
        const codigos = [...new Set(area.value.split(/[\s,;]+/).map(codigo).filter(Boolean))];
        if (!codigos.length) { area.focus(); return; }
        const existentes = new Set(tabla.getData().map(f => codigo(f._key)));
        lista = new Set(codigos);
        faltantes = codigos.filter(c => !existentes.has(c));
        // Para que se vean todos los encontrados: pestaña Todos, sin tipo ni búsqueda.
        grupo = ''; tipo = ''; texto = ''; buscar.value = '';
        tipos.querySelectorAll('.sla-tipo').forEach(x => { x.classList.toggle('activo', !x.dataset.tipo); x.setAttribute('aria-pressed', String(!x.dataset.tipo)); });
        dialogoLista.close();
        aplicar();
      });
    }
    dialogoLista.showModal();
    dialogoLista.querySelector('textarea').focus();
  }
  const avisoLista = el('div', 'fv-lista-aviso'); avisoLista.hidden = true;
  function pintarAvisoLista() {
    if (!avisoLista.isConnected) $('data-grid')?.before(avisoLista);
    avisoLista.hidden = !lista;
    if (!lista) return;
    const encontrados = lista.size - faltantes.length;
    avisoLista.replaceChildren();
    const texto1 = el('span', null); texto1.append(icono('fa-filter'), ' Filtrado por lista: ', el('strong', null, encontrados + ' de ' + lista.size), ' tickets');
    avisoLista.append(texto1);
    if (faltantes.length) {
      const no = el('span', 'fv-lista-faltan'); no.append(icono('fa-triangle-exclamation'), ' No encontrados (' + faltantes.length + '): ', el('strong', null, faltantes.join(', ')));
      avisoLista.append(no);
    }
    const quitar = el('button', 'fv-lista-quitar', 'Quitar filtro'); quitar.type = 'button';
    quitar.addEventListener('click', () => { lista = null; faltantes = []; aplicar(); });
    avisoLista.append(quitar);
  }

  function pintarPestanas() {
    // Las pestañas cuentan solo el tipo elegido (CM, PM o PLM).
    const filas = tabla.getData(), cuenta = new Map(), etiquetas = new Map();
    const estadosDeCierre = new Set();
    let total = 0;
    for (const f of filas) {
      const clave = claveEstado(f);
      const nombre = estadoDe(f) || 'Sin estado';
      if (clave === 'canceled') estadosDeCierre.add(nombre);
      else if (!etiquetas.has(clave)) etiquetas.set(clave, nombre);
      if (coincideInfo(f) && (!tipo || tipoDe(f) === tipo)) {
        total++;
        cuenta.set(clave, (cuenta.get(clave) || 0) + 1);
      }
    }
    if (estadosDeCierre.size) {
      const nombres = [...estadosDeCierre];
      const cancelado = nombres.find(nombre => !/reject|rechaz/i.test(nombre));
      const rechazado = nombres.find(nombre => /reject|rechaz/i.test(nombre));
      etiquetas.set('canceled', [cancelado, rechazado].filter(Boolean).join(' / '));
    }
    if (grupo && !etiquetas.has(grupo)) {
      grupo = '';
      try { localStorage.removeItem(clavePestana); } catch (_) {}
      setTimeout(() => { if (tabla) aplicar(); }, 0);
    }
    const estados = [...etiquetas].sort(([a, x], [b, y]) =>
      posicionEstado(a) - posicionEstado(b) || x.localeCompare(y, 'es'));
    const opciones = [TODOS, ...estados.map(([clave, nombre]) => [
      clave, nombre, ...(ESTILOS_ESTADO[grupoDe(clave === SIN_ESTADO ? '' : clave)] || ['#64748b', 'fa-circle']),
    ])];
    pestanas.replaceChildren(...opciones.map(([clave, nombre, color, simbolo]) => {
      const b = el('button', 'cc-tab' + (grupo === clave ? ' activa' : '')); b.type = 'button'; b.setAttribute('role', 'tab');
      b.setAttribute('aria-selected', String(grupo === clave)); b.style.setProperty('--cc-color', color);
      const fila = el('span', 'cc-tab-fila');
      const n = clave ? cuenta.get(clave) || 0 : total;
      fila.append(icono(simbolo), el('span', null, nombre), el('span', 'cc-cuenta', n.toLocaleString('es-PE')));
      // Segunda línea como en Caja Chica: en vez del monto, la parte del total.
      const parte = total ? Math.round(n * 100 / total) : 0;
      b.append(fila);
      if (clave && n) b.append(el('span', 'cc-plata', parte + '% del total'));
      b.addEventListener('click', () => { grupo = clave; try { localStorage.setItem(clavePestana, grupo); } catch (_) {} aplicar(); });
      return b;
    }));
  }

  // Reutiliza las acciones de la barra clásica antes de ocultarla.
  function moverBotones() {
    const nuevo = document.querySelector('.topbar-row .coti-new-record');
    if (nuevo) { nuevo.classList.add('fv-redondo', 'fv-verde'); acciones.append(nuevo); }
    const eliminar = $('btn-delete-rows');
    if (eliminar) {
      eliminar.setAttribute('aria-label', 'Eliminar registros seleccionados');
      acciones.append(eliminar);
    }
    if (typeof window.descargarExcel === 'function' || $('btn-top-export')) {
      const excel = el('button', 'cc-excel fv-excel'); excel.type = 'button'; excel.id = 'cc-excel';
      excel.title = 'Exportar a Excel'; excel.setAttribute('aria-label', 'Exportar a Excel'); excel.append(icono('fa-file-excel'));
      excel.addEventListener('click', async () => {
        if (excel.disabled) return;
        excel.disabled = true; excel.setAttribute('aria-busy', 'true');
        const cantidad = (() => { try { return tabla.getDataCount('active'); } catch (_) { return 0; } })();
        window.NucleusCarga?.mostrar('Preparando el Excel de ' + cantidad + (cantidad === 1 ? ' ticket…' : ' tickets…'));
        await new Promise(r => requestAnimationFrame(() => setTimeout(r, 60)));
        try {
          if ($('btn-top-export')) $('btn-top-export').click(); else await window.descargarExcel();
        } finally {
          window.NucleusCarga?.ocultar();
          excel.removeAttribute('aria-busy'); excel.disabled = false;
        }
      });
      acciones.append(excel);
    }
    const menu = $('module-settings-wrap');
    if (menu) { menu.classList.add('cc-ajustes'); $('btn-module-settings')?.classList.add('cc-ajustes-btn'); acciones.append(menu); }
    const opciones = $('module-settings-menu');
    if (opciones && !opciones.classList.contains('fv-menu')) armarMenu(opciones);
  }

  // ── Menú de la tuerca (igual para todos): fotos, lista de tickets, columnas, orden e importar ──
  function armarMenu(opciones) {
    opciones.classList.add('fv-menu');
    const item = (id, simbolo, textoItem, accion) => {
      const b = el('button', 'fv-menu-item'); b.type = 'button'; b.id = id;
      b.append(icono(simbolo), el('span', null, textoItem));
      b.addEventListener('click', ev => { ev.stopPropagation(); accion(b); });
      return b;
    };
    const cerrarMenu = () => { opciones.classList.remove('show'); $('btn-module-settings')?.setAttribute('aria-expanded', 'false'); };
    const bCols = item('fv-abrir-columnas', 'fa-table-columns', 'Columnas…', () => { cerrarMenu(); abrirColumnas(); });
    const bOrden = item('fv-abrir-orden', 'fa-arrow-down-short-wide', 'Ordenar columnas…', () => { cerrarMenu(); abrirOrden(); });
    const bImportar = item('fv-importar', 'fa-file-import', 'Importar', () => { cerrarMenu(); $('btn-top-import')?.click(); });
    if (!$('btn-top-import')) bImportar.hidden = true;
    const lista = el('div', 'fv-menu-lista');
    lista.append(el('div', 'fv-menu-etiqueta', 'Filtrar tickets'), filtros, bCols, bOrden, bImportar);
    if (esAdmin() && configExcel().grupo_excel) {
      lista.append(item('fv-abrir-enlace', 'fa-cloud-arrow-down', 'Enlace', () => { cerrarMenu(); abrirEnlaceOneDrive(); }));
    }
    opciones.prepend(lista);
  }

  function configExcel() {
    try { return JSON.parse(document.getElementById('flm-excel-config')?.textContent || '{}'); } catch (_) { return {}; }
  }

  function abrirEnlaceOneDrive() {
    const cfg = configExcel();
    const {d, cuerpo, pie, boton} = ventanaFv('Enlace', 'fv-dialogo-ancho');
    const input = Object.assign(el('input'), {type: 'url', id: 'fv-enlace-onedrive', autocomplete: 'off',
      placeholder: 'https://empresa.sharepoint.com/:f:/g/...'});
    input.value = cfg.enlace || '';
    input.setAttribute('aria-label', 'Enlace de la carpeta compartida de OneDrive');
    const estado = el('p', 'fv-dialogo-nota', cfg.aviso || '');
    estado.hidden = !cfg.aviso;
    const archivo = {claro: 'WOs All Claro.xlsx', entel: 'WOs All Entel.xlsx',
      integratel: 'WOs All Integratel.xlsx', pext: 'WOs All Pext.xlsx'}[cfg.operador] || 'el Excel del proyecto';
    const ayuda = el('p', 'fv-dialogo-nota',
      'Pega el enlace de la carpeta compartida que contiene ' + archivo + '.');
    cuerpo.append(ayuda, input, estado);
    pie.textContent = 'Cada proyecto guarda su propio enlace.';
    boton('fa-check', 'Guardar enlace', 'fv-verde', async () => {
      const enlace = input.value.trim();
      estado.hidden = false;
      estado.textContent = 'Guardando…';
      try {
        const respuesta = await fetch('/api/flm-excel/enlace', {
          method: 'POST', headers: {'Content-Type': 'application/json'},
          body: JSON.stringify({operador: cfg.operador, enlace}),
        });
        const datos = await respuesta.json().catch(() => ({}));
        if (!respuesta.ok) throw Error(datos.error || 'No se pudo guardar el enlace.');
        d.close();
        (window.nucleusAlert || alert)('Enlace guardado. Se recargará la vista con los datos del Excel.');
        window.location.reload();
      } catch (error) {
        estado.hidden = false;
        estado.textContent = error.message;
      }
    });
    d.showModal();
    input.focus();
  }

  // ── Ventanas (mismo formato: título y botones redondos junto a la X) ──
  function ventanaFv(titulo, clase) {
    const d = el('dialog', 'fv-dialogo ' + (clase || ''));
    const cab = el('header', 'fv-dialogo-cab'), botones = el('div', 'fv-dialogo-botones');
    const cerrar = el('button', 'fv-redondo fv-dialogo-cerrar'); cerrar.type = 'button'; cerrar.title = 'Cerrar'; cerrar.setAttribute('aria-label', 'Cerrar'); cerrar.append(icono('fa-xmark'));
    cerrar.addEventListener('click', () => d.close());
    botones.append(cerrar); cab.append(el('h2', null, titulo), botones);
    const cuerpo = el('div', 'fv-dialogo-cuerpo'), pie = el('p', 'fv-dialogo-nota');
    d.append(cab, cuerpo, pie); document.body.append(d);
    d.addEventListener('close', () => d.remove());
    const boton = (simbolo, tituloB, claseB, accion) => {
      const b = el('button', 'fv-redondo ' + (claseB || '')); b.type = 'button'; b.title = tituloB; b.setAttribute('aria-label', tituloB); b.append(icono(simbolo));
      b.addEventListener('click', accion); botones.insertBefore(b, cerrar); return b;
    };
    return {d, cuerpo, pie, boton};
  }
  const esAdmin = () => { try { return typeof isAdmin !== 'undefined' && !!isAdmin; } catch (_) { return false; } };
  // Columnas de datos de la tabla (sin selección, acciones ni campos internos de esta vista).
  const columnasDatos = () => tabla.getColumns().filter(c => {
    const f = c.getField(); return f && (f === '_key' || f === '_fv_sla_cobra' || !f.startsWith('_'));
  });
  const tituloDe = c => String(c.getDefinition().title || c.getField()).replace(/<[^>]*>/g, '').trim() || c.getField();
  const manuales = () => { try { return new Set((typeof manualColsConfig !== 'undefined' ? manualColsConfig : []).map(m => String(m.nombre || '').trim())); } catch (_) { return new Set(); } };
  async function guardarDiseno() {
    if (esAdmin() && typeof saveColumnLayout === 'function') { await saveColumnLayout(true); return 'Guardado para todos los usuarios.'; }
    return 'Aplicado en tu pantalla. Para dejarlo fijo para todos, lo guarda un administrador.';
  }

  function abrirColumnas() {
    const {d, cuerpo, pie, boton} = ventanaFv('Columnas visibles', 'fv-dialogo-ancho');
    const man = manuales(), cols = columnasDatos();
    const marcado = new Map(cols.map(c => [c.getField(), c.isVisible()]));
    const buscar = Object.assign(el('input'), {type: 'search', id: 'fv-columnas-buscar', placeholder: 'Buscar columna…'});
    buscar.setAttribute('aria-label', 'Buscar columna');
    const contador = el('span', 'fv-dialogo-contador');
    const grupos = el('div', 'fv-columnas-grupos');
    const contar = () => { contador.textContent = [...marcado.values()].filter(Boolean).length + ' de ' + cols.length + ' visibles'; };
    const grupo = (titulo, lista) => {
      const caja = el('section', 'fv-columnas-grupo'), cab = el('div', 'fv-columnas-cab');
      const todas = el('button', 'fv-chip-btn', 'Todas'), ninguna = el('button', 'fv-chip-btn', 'Ninguna'); todas.type = ninguna.type = 'button';
      cab.append(el('h3', null, titulo + ' (' + lista.length + ')'), todas, ninguna);
      const items = el('div', 'fv-columnas-lista');
      const checks = lista.map(c => {
        const l = el('label', 'fv-columna'), ch = Object.assign(el('input'), {type: 'checkbox', checked: marcado.get(c.getField())});
        ch.addEventListener('change', () => { marcado.set(c.getField(), ch.checked); contar(); });
        l.append(ch, el('span', null, tituloDe(c))); l.dataset.buscar = plano(tituloDe(c)); items.append(l); return {l, ch, c};
      });
      const marcarTodas = v => { checks.filter(x => !x.l.hidden).forEach(x => { x.ch.checked = v; marcado.set(x.c.getField(), v); }); contar(); };
      todas.addEventListener('click', () => marcarTodas(true)); ninguna.addEventListener('click', () => marcarTodas(false));
      caja.append(cab, items); grupos.append(caja); return checks;
    };
    const todosChecks = [...grupo('De la importación', cols.filter(c => !man.has(c.getField()))), ...grupo('Manuales (gestión)', cols.filter(c => man.has(c.getField())))];
    buscar.addEventListener('input', () => { const q = plano(buscar.value.trim()); todosChecks.forEach(x => { x.l.hidden = !!q && !x.l.dataset.buscar.includes(q); }); });
    const barraSup = el('div', 'fv-dialogo-barra'); barraSup.append(buscar, contador);
    cuerpo.append(barraSup, grupos); contar();
    pie.textContent = esAdmin() ? 'Al aplicar, se guarda para todos los usuarios de este módulo.' : 'Se aplica en tu pantalla.';
    boton('fa-check', 'Aplicar', 'fv-verde', async () => {
      cols.forEach(c => { const v = marcado.get(c.getField()); if (v && !c.isVisible()) c.show(); else if (!v && c.isVisible()) c.hide(); });
      tabla.redraw?.(true);
      const msg = await guardarDiseno(); d.close(); (window.nucleusAlert || alert)(msg);
    });
    d.showModal(); buscar.focus();
  }

  function abrirOrden() {
    const {d, cuerpo, pie, boton} = ventanaFv('Ordenar columnas', 'fv-dialogo-ancho');
    const cols = columnasDatos();
    let orden = cols.map(c => ({campo: c.getField(), titulo: tituloDe(c), visible: c.isVisible()}));
    const buscar = Object.assign(el('input'), {type: 'search', id: 'fv-orden-buscar', placeholder: 'Buscar columna…'});
    buscar.setAttribute('aria-label', 'Buscar columna');
    const ayuda = el('span', 'fv-dialogo-contador', 'Arrastra o usa las flechas');
    const lista = el('ol', 'fv-orden-lista');
    let arrastrado = null;
    const mover = (i, j) => { if (j < 0 || j >= orden.length || i === j) return; const [x] = orden.splice(i, 1); orden.splice(j, 0, x); pintar(x.campo); };
    function pintar(foco) {
      const q = plano(buscar.value.trim());
      lista.replaceChildren(...orden.map((o, i) => {
        const li = el('li', 'fv-orden-fila' + (o.visible ? '' : ' oculta') + (q && plano(o.titulo).includes(q) ? ' resaltada' : ''));
        li.draggable = true; li.dataset.i = i;
        const asa = el('span', 'fv-orden-asa'); asa.append(icono('fa-grip-vertical'));
        const acciones = el('span', 'fv-orden-acciones');
        [['fa-angles-up', 'Al inicio', () => mover(i, 0)], ['fa-arrow-up', 'Subir', () => mover(i, i - 1)],
         ['fa-arrow-down', 'Bajar', () => mover(i, i + 1)], ['fa-angles-down', 'Al final', () => mover(i, orden.length - 1)]].forEach(([s2, t2, f2]) => {
          const b = el('button', 'fv-orden-btn'); b.type = 'button'; b.title = t2; b.setAttribute('aria-label', t2 + ': ' + o.titulo); b.append(icono(s2)); b.addEventListener('click', f2); acciones.append(b);
        });
        li.append(asa, el('span', 'fv-orden-n', String(i + 1)), el('span', 'fv-orden-titulo', o.titulo + (o.visible ? '' : ' (oculta)')), acciones);
        li.addEventListener('dragstart', () => { arrastrado = i; li.classList.add('arrastrando'); });
        li.addEventListener('dragend', () => li.classList.remove('arrastrando'));
        li.addEventListener('dragover', ev => ev.preventDefault());
        li.addEventListener('drop', ev => { ev.preventDefault(); if (arrastrado !== null) mover(arrastrado, i); arrastrado = null; });
        return li;
      }));
      if (foco) lista.querySelector('.fv-orden-fila:nth-child(' + (orden.findIndex(o => o.campo === foco) + 1) + ')')?.scrollIntoView({block: 'nearest'});
    }
    buscar.addEventListener('input', () => { pintar(); lista.querySelector('.resaltada')?.scrollIntoView({block: 'nearest'}); });
    const barraSup = el('div', 'fv-dialogo-barra'); barraSup.append(buscar, ayuda);
    cuerpo.append(barraSup, lista); pintar();
    pie.textContent = esAdmin() ? 'Al aplicar, el orden se guarda para todos los usuarios de este módulo.' : 'Se aplica en tu pantalla.';
    if (esAdmin() && typeof resetLayout === 'function') boton('fa-rotate-left', 'Volver al orden original', '', () => { d.close(); resetLayout(); });
    boton('fa-check', 'Aplicar', 'fv-verde', async () => {
      for (let i = 1; i < orden.length; i++) tabla.moveColumn(orden[i].campo, orden[i - 1].campo, true);
      const msg = await guardarDiseno(); d.close(); (window.nucleusAlert || alert)(msg);
    });
    d.showModal(); buscar.focus();
  }

  // Contador y paginación debajo de la tabla (la barra queda como en Caja Chica).
  function moverPaginacion() {
    const pie = el('div', 'fv-pie');
    const cuenta = $('status-record-count'), paginas = $('pagination-container');
    if (cuenta) pie.append(cuenta);
    if (paginas) pie.append(paginas);
    $('data-grid').after(pie);
  }

  // Encabezado como Caja Chica: TÍTULO · ordenar · filtrar en una línea y "Buscar…" debajo.
  function ajustarEncabezado() {
    document.querySelectorAll('#data-grid .tabulator-col').forEach(col => {
      const holder = col.querySelector('.tabulator-col-title-holder');
      const filtroCol = col.querySelector('.tabulator-col-title .tabulator-header-popup-button');
      if (holder && filtroCol) holder.append(filtroCol);
      const input = col.querySelector('.tabulator-header-filter input');
      if (input && !input.placeholder) input.placeholder = 'Buscar…';
    });
  }

  // Ajusta las columnas de la tabla (chips, Acciones, SLA) sobre sus definiciones, en un solo paso.
  // table-controller la llama ANTES de crear la tabla: así no se redibuja la tabla una vez por cada columna.
  function ajustarColumnas(defs, layout = []) {
    const col = campo => defs.find(d => d && d.field === campo);
    const poner = (campo, props) => { const d = col(campo); if (d) Object.assign(d, props); return d; };
    const indice = campo => defs.findIndex(d => d && d.field === campo);
    if (col('_fv_acciones')) return defs;
    // El N.º de ticket completo, sin cortarse.
    const clave = col('_key');
    if (clave) Object.assign(clave, {minWidth: 200, width: Math.max(200, Number(clave.width) || 0)});
    // Estado como chip de color (solo cómo se ve).
    const campoVisible = camposPestanas.find(col);
    const estadoMostrado = fila => estadoDe(fila) || 'Sin estado';
    if (esEntel) poner(CAMPO_ESTADO_ENTEL, {title: 'CorrectiveMaintenance.TaskStatus(schedule )'});
    for (const campo of ['Task Status', 'Ticket Status', CAMPO_ESTADO_ENTEL, 'Operate Phase', 'Estado de la tarea (WO State)', 'Estado de la tarea']) poner(campo, {formatter: celda => {
      const v = campo === campoVisible ? estadoMostrado(celda.getRow().getData()) : celda.getValue();
      return v ? el('span', 'fv-chip ' + (CHIP[grupoDe(v)] || ''), v) : '';
    }});
    poner(campoVisible, {
      headerFilterFunc: (busqueda, _valor, fila) => plano(estadoMostrado(fila)).includes(plano(busqueda)),
      sorter: (_a, _b, filaA, filaB) => estadoMostrado(filaA.getData()).localeCompare(estadoMostrado(filaB.getData()), 'es'),
    });
    // SLA Status: normal en verde, sla_violation en rojo.
    poner(CAMPO_ESTADO, {formatter: celda => {
      const v = String(celda.getValue() ?? '').trim(), e = plano(v);
      if (!v) return '';
      const clase = e === 'normal' ? 'fv-chip-sla-ok' : e.includes('violation') ? 'fv-chip-sla-mal' : '';
      return clase ? el('span', 'fv-chip ' + clase, v) : v;
    }});
    // El detalle se abre haciendo clic en el ticket. Aquí solo va el tiempo SLA (sin lápiz).
    if (clave) {
      const ancho = conSla ? 92 : 30;
      defs.splice(indice('_key'), 0, {title: conSla ? 'SLA' : 'Acciones', field: '_fv_acciones', visible: conSla, headerSort: false, headerFilter: false,
        width: ancho, minWidth: ancho, hozAlign: 'left', download: false,
        formatter: celda => {
          const caja = el('div', 'fv-acciones-celda');
          if (conSla) caja.append(chipSla(celda.getRow().getData()));
          return caja;
        }});
    }
    if (esEntel) {
      // Fault Level y su objetivo de SLA en un solo chip ("Media · 6 h"), así no se suma otra columna.
      const colNivel = ['Fault Level(create)', 'Fault Level'].find(col);
      if (colNivel) poner(colNivel, {hozAlign: 'left', headerTooltip: 'Objetivo SLA según Fault Level: Crítica/Critical 4 h · Alta/Major 4 h · Media 6 h · Baja/Minor 48 h · Calidad 30 días',
        sorter: (a, b, filaA, filaB) => (objetivoEntel(filaA.getData()) ?? 1e9) - (objetivoEntel(filaB.getData()) ?? 1e9),
        formatter: celda => {
          const f = celda.getRow().getData(), nivel = nivelEntel(f), minutos = objetivoEntel(f);
          if (!nivel) return '';
          const clase = {critica: 'critica', critical: 'critica', alta: 'alta', major: 'alta', media: 'media', baja: 'baja', minor: 'baja', calidad: 'calidad'}[plano(nivel)];
          const chip = el('span', 'fv-nivel ' + (clase ? 'fv-nivel-' + clase : 'fv-nivel-otro'));
          const num = n => { const r = Math.round(n * 10) / 10; return Number.isInteger(r) ? String(r) : String(r).replace('.', ','); };
          let texto = '· sin regla';
          if (minutos !== null) {
            if (minutos >= 1440) texto = '· ' + num(minutos / 1440) + ' días';
            else if (minutos >= 60) texto = '· ' + num(minutos / 60) + ' h';
            else texto = '· ' + Math.round(minutos) + ' min';
          }
          chip.title = minutos === null ? nivel + ': sin objetivo de SLA' : nivel + ': SLA ' + texto.replace('· ', '');
          chip.append(el('span', null, nivel), el('span', 'fv-nivel-horas', texto));
          return chip;
        }});
    }
    if (conSla) {
      // SLA Cobra: nuestro cálculo con los mismos estados que SLA Status, para contrastar. ⚠ si no coinciden.
      const tras = indice(CAMPO_ESTADO);
      // Se guarda el cálculo en la fila (mutator) para poder filtrar y buscar como cualquier columna, con el mismo embudo que SLA Status.
      const filtroDe = col(CAMPO_ESTADO) || {};
      defs.splice(tras >= 0 ? tras + 1 : indice('_key') + 1, 0, {title: 'SLA Cobra', field: '_fv_sla_cobra', headerSort: true, width: 150, minWidth: 140, hozAlign: 'left', download: true,
        mutator: (valor, fila) => slaCobra(fila),
        headerFilter: filtroDe.headerFilter ?? 'input', headerFilterFunc: filtroDe.headerFilterFunc ?? 'like', headerFilterParams: filtroDe.headerFilterParams,
        headerFilterPlaceholder: filtroDe.headerFilterPlaceholder, headerPopup: filtroDe.headerPopup, headerPopupIcon: filtroDe.headerPopupIcon,
        cssClass: 'fv-col-sla', headerTooltip: esEntel ? 'Cálculo Cobra: dispatch_time → SubmitTime(complete) − parada de reloj, contra el objetivo por Fault Level'
          : esIntegratel ? 'Cálculo Cobra: CM Dispatch Time → First Complete Time − pausas, contra Sla (min) · PM/PLM: cierre antes de Require Finish Time'
          : 'Cálculo Cobra: CM desde Dispatch Time, PM/PLM desde Arrive Time, hasta Complete Time, contra SLA Hour',
        sorter: (a, b, filaA, filaB) => slaCobra(filaA.getData()).localeCompare(slaCobra(filaB.getData())),
        formatter: celda => {
          const f = celda.getRow().getData(), v = slaCobra(f);
          if (!v) return '';
          const medible = v === 'normal' || v === 'sla_violation';
          const chip = el('span', 'fv-chip ' + (v === 'normal' ? 'fv-chip-sla-ok' : v === 'sla_violation' ? 'fv-chip-sla-mal' : 'fv-chip-sla-sin'), v);
          if (!medible) { chip.title = v === 'sla_hour_0' ? 'SLA Hour = 0: sin objetivo para medir' : v === 'sin_sla' ? 'Sla vacío: sin objetivo para medir' : 'SLA Hour vacío: sin objetivo para medir'; return chip; }
          const data = plano(f[CAMPO_ESTADO]);
          const caja = el('span', 'fv-sla-contraste');
          caja.append(chip);
          if (data && data !== v) {
            caja.title = 'No coincide: la data dice ' + f[CAMPO_ESTADO] + ' y el cálculo Cobra dice ' + v;
            caja.append(icono('fa-triangle-exclamation'));
          }
          // Integratel: aviso de rechazo aparte (el SLA se mide hasta el primer cierre).
          const rech = esIntegratel ? rechazosIntegratel(f) : 0;
          if (rech) {
            const r = el('span', 'fv-rechazo'); r.title = 'Rechazado ' + rech + (rech === 1 ? ' vez' : ' veces') + ': el SLA se mide hasta el primer cierre';
            r.append(icono('fa-rotate-left'), el('span', null, String(rech))); caja.append(r);
          }
          return caja.childNodes.length > 1 ? caja : chip;
        }});
    }
    if (esEntel) {
      // Viene en segundos: se muestra en horas y minutos (el número original queda al pasar el mouse).
      poner('Total SLA Pause Duration', {formatter: celda => {
        const s = Number(String(celda.getValue() ?? '').trim());
        if (!(s > 0)) return '';
        const t = el('span', null, duracion(s / 60)); t.title = s + ' segundos'; return t;
      }});
    }
    if (conSla) {
      // Columnas que usa el SLA: cabecera y celdas con color.
      COLUMNAS_SLA.forEach(campo => {
        const d = col(campo);
        if (!d) return;
        const clases = new Set(String(d.cssClass || '').split(' ').filter(Boolean)).add('fv-col-sla');
        Object.assign(d, {cssClass: [...clases].join(' '), headerTooltip: 'Se usa para calcular el SLA'});
      });
    }
    // Una columna por dato operativo; los demás campos siguen en el selector.
    const esenciales = [
      ['_fv_acciones'], ['_key'], camposPestanas,
      ['Task Type', 'Tipo tarea', 'Tipo WO'],
      ['Site Name', 'Site Name(create)', 'Site Name(create_site_name)', 'Site Id Name', 'Nombre de Site', 'Site ID', 'Site ID(create)'],
      ['FM  Office Site', 'FM Office Site', 'Fm Office', 'fm_office', 'Departamento', 'DEPARTAMENTO'],
      ['Assign To FME Full Name', 'Assign To Fme Full Name', 'assign_to_fme', 'Nombre de personal FLM asignado', 'TECNICO ASIGNADO'],
      ['Task Category', 'Task Category(create)', 'Category'],
      ['Fault Level(create)', 'Fault Level', 'Prioridad del Site'],
      ['Dispatch Time', 'dispatch_time', 'Fecha de creación (WO Creation date)', 'Fecha de creacion', 'Createtime'],
      ['Complete Time', 'SubmitTime(complete)', 'complete_time', 'Fecha y hora de WO a estado complete'],
      ['_fv_sla_cobra'],
    ];
    const seleccionadas = esenciales.map(opciones => opciones.find(col)).filter(Boolean);
    const guardadas = new Map((Array.isArray(layout) ? layout : []).filter(c => c && c.field)
      .map(c => [c.field, c.visible !== false]));
    // Un layout guardado con el esquema anterior del Excel (por ejemplo, las columnas
    // en español de Entel) no debe ocultar las columnas nuevas del archivo actual.
    const manualesSet = manuales();
    const datosClave = seleccionadas.filter(f => f !== '_key' && !String(f).startsWith('_')
      && !manualesSet.has(f) && !['Tipo WO', 'GESTOR'].includes(f));
    const layoutVigente = guardadas.size > 0 && (datosClave.length === 0 || datosClave.some(f => guardadas.has(f)));
    if (layoutVigente) {
      for (const d of defs) {
        if (d.field && d.field !== '_fv_acciones') d.visible = guardadas.get(d.field) === true;
      }
      return defs;
    }
    const posiciones = new Map(seleccionadas.map((campo, i) => [campo, i]));
    for (const d of defs) {
      if (d.field) d.visible = posiciones.has(d.field);
    }
    defs.sort((a, b) => (a.field ? posiciones.get(a.field) ?? Infinity : -1) -
      (b.field ? posiciones.get(b.field) ?? Infinity : -1));
    return defs;
  }
  // Para el Excel: SLA Cobra y la duración neta (sin parada de reloj) de cada fila.
  function extrasExport(f) {
    if (!conSla || tipoDe(f) === 'PLM' || /cancel/.test(plano(estadoDe(f)))) return null;
    const m = esEntel ? medidaEntel(f) : esIntegratel ? medidaIntegratel(f) : medidaClaro(f);
    const neto = m ? Math.max(0, Math.round(m.neto)) : null;
    return {'SLA Cobra': slaCobra(f) || '', 'Duración SLA': neto === null ? '' : duracion(neto), 'Duración SLA (min)': neto === null ? '' : neto};
  }
  window.FlmVista = {columnas: ajustarColumnas, extrasExport, columnasExport: conSla ? ['SLA Cobra', 'Duración SLA', 'Duración SLA (min)'] : [], campoEstado: CAMPO_ESTADO};

  function preparar(t) {
    tabla = t;
    const fila = document.querySelector('.topbar-row');
    if (fila && !document.querySelector('.fv-gestion')) {
      fila.before(gestion);
      const selector = $('flm-selector-vista');
      if (selector) buscar.after(selector);
      moverBotones();
      moverPaginacion();
      fila.classList.add('fv-oculta');
    }
    ajustarEncabezado();
    // Con la cabecera ya ordenada, la tabla recalcula su alto para no tapar los buscadores.
    setTimeout(() => tabla.redraw(), 0);
    // Las columnas ya vienen ajustadas (FlmVista.columnas, antes de crear la tabla). Si no, se ajustan aquí en un solo paso.
    if (!tabla.getColumn('_fv_acciones') && tabla.getColumn('_key')) {
      tabla.setColumns(ajustarColumnas(tabla.getColumnDefinitions(), typeof columnLayout === 'undefined' ? [] : columnLayout));
    }
    const cab = document.querySelector('#data-grid .tabulator-header');
    if (cab) new MutationObserver(() => { clearTimeout(ajustarEncabezado.t); ajustarEncabezado.t = setTimeout(ajustarEncabezado, 50); }).observe(cab, {childList: true, subtree: true});
    if (conSla) {
      // El cronómetro del SLA se actualiza cada minuto: solo el chip de las filas en pantalla, sin redibujar la fila.
      setInterval(() => {
        try {
          tabla.getRows('visible').forEach(r => {
            const viejo = r.getElement().querySelector('.fv-acciones-celda .fv-sla');
            if (viejo) viejo.replaceWith(chipSla(r.getData()));
          });
        } catch (_) {}
      }, 60000);
    }
    const avisoExcel = configExcel().aviso;
    if (avisoExcel && !document.querySelector('.fv-aviso-excel')) {
      const aviso = el('p', 'cc-alerta fv-aviso-excel', avisoExcel);
      $('data-grid')?.before(aviso);
    }
    main.classList.add('fv-lista');  // ya con el diseño nuevo: se muestra
    tabla.on('dataLoaded', () => setTimeout(pintarPestanas, 0));
    tabla.on('dataChanged', () => setTimeout(pintarPestanas, 0));
    if (grupo || tipo) aplicar(); else pintarPestanas();
  }

  // La tabla clásica se crea en otro script: se espera a que exista y tenga datos.
  let intentos = 0;
  const esperar = setInterval(() => {
    const t = window.Tabulator?.findTable?.('#data-grid')?.[0];
    // Con datos, en el grupo FLM desde Excel, o tras 5 s aunque esté vacío, se arma el diseño nuevo.
    if (t && t.initialized !== false && (t.getData().length || configExcel().grupo_excel || intentos > 25)) {
      clearInterval(esperar); preparar(t);
    } else if (++intentos > 150) { clearInterval(esperar); main.classList.add('fv-lista'); }
  }, 200);
})();
