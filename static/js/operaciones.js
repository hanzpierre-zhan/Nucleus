/* Seguimiento: dos vistas con los mismos filtros (zona, cargo, búsqueda; fechas en Actividad).
   - Cuadrillas: gráficos de resumen con su número fijo y tabla por zona con el ticket actual y el backlog de la zona.
   - Actividad: tickets cerrados por técnico y por día (SA = sin actividad), como el control en Excel. */
(() => {
  const D = JSON.parse(document.getElementById('op-data').textContent);
  const csrf = document.currentScript.dataset.csrf;
  const $ = id => document.getElementById(id);
  const el = (tag, cls, texto) => { const n = document.createElement(tag); if (cls) n.className = cls; if (texto != null) n.textContent = texto; return n; };
  const icono = nombre => { const i = el('i', 'fa-solid ' + nombre); i.setAttribute('aria-hidden', 'true'); return i; };
  const leer = (k, def) => { try { return localStorage.getItem(k) ?? def; } catch (_) { return def; } };
  const guardar = (k, v) => { try { localStorage.setItem(k, v); } catch (_) {} };
  const num = (v, d = 0) => Number(v).toLocaleString('es-PE', {minimumFractionDigits: d, maximumFractionDigits: d});
  const AZULES = ['#0b3c8c', '#1f5fbf', '#4a86d8', '#7fa9e6', '#a9c6ef', '#d0e0f7'];
  const COLOR_ZONA = ['#f59e0b', '#2563eb', '#7c3aed', '#16a34a', '#db2777', '#0891b2', '#ea580c', '#64748b'];
  const CLASE_ESTADO = {'EN COLA': 'ambar', 'ACEPTADO': 'azul', 'EN RUTA': 'azul', 'EN ATENCIÓN': 'verde', 'EN PAUSA': 'rojo'};
  const DIA = ['Do', 'Lu', 'Ma', 'Mi', 'Ju', 'Vi', 'Sá'];
  const MES = ['Enero', 'Febrero', 'Marzo', 'Abril', 'Mayo', 'Junio', 'Julio', 'Agosto', 'Setiembre', 'Octubre', 'Noviembre', 'Diciembre'];
  const fechaDe = d => new Date(d + 'T12:00:00');
  const st = {
    completed: leer('op-completed', '1') === '1',
    vista: (document.currentScript.dataset.vistaInicial || leer('op-vista', 'cuadrillas')) === 'actividad' ? 'actividad' : 'cuadrillas',
    alertas: leer('op-solo-alertas', '0') === '1', sa: leer('op-solo-sa', '0') === '1', fuera: leer('op-quitar-fuera', '0') === '1',
  };

  // ── Filtros (compartidos por las dos vistas) ──
  const zonas = [...new Set([...D.filas.map(f => f.zona), ...D.actividad.map(a => a.zona), ...Object.keys(D.backlog || {})])].sort((a, b) => a.localeCompare(b, 'es'));
  const cargos = [...new Set([...D.filas.map(f => f.cargo_grupo), ...D.actividad.map(a => a.cargo)])].filter(Boolean).sort((a, b) => a.localeCompare(b, 'es'));
  const colorZona = z => COLOR_ZONA[Math.max(0, zonas.indexOf(z)) % COLOR_ZONA.length];
  zonas.forEach(z => $('op-zona').add(new Option(z, z)));
  cargos.forEach(c => $('op-cargo').add(new Option(c, c)));
  const restaurar = (id, lista) => { const v = leer(id, ''); $(id).value = lista.includes(v) ? v : ''; };
  restaurar('op-zona', zonas); restaurar('op-cargo', cargos);
  const primerDia = D.dias[0], ultimoDia = D.dias[D.dias.length - 1];
  const sumar = (d, n) => { const f = fechaDe(d); f.setDate(f.getDate() + n); return f.toISOString().slice(0, 10); };
  for (const id of ['op-desde', 'op-hasta']) { $(id).min = primerDia; $(id).max = ultimoDia; }
  function rango(n) {
    $('op-hasta').value = ultimoDia;
    $('op-desde').value = n === 'mes' ? ultimoDia.slice(0, 8) + '01' : sumar(ultimoDia, -(Number(n) - 1));
    if ($('op-desde').value < primerDia) $('op-desde').value = primerDia;
  }
  rango(30);
  const marcar = (id, v) => $(id).setAttribute('aria-pressed', String(v));
  marcar('op-completed', st.completed);
  alternarCompleted();
  function alternarCompleted() {
    $('op-completed').addEventListener('click', () => {
      st.completed = !st.completed;
      guardar('op-completed', st.completed ? '1' : '0');
      pintarTodo();
    });
  }
  marcar('op-solo-alertas', st.alertas); marcar('op-solo-sa', st.sa); marcar('op-quitar-fuera', st.fuera);
  const alternar = (id, clave, guardado) => $(id).addEventListener('click', () => { st[clave] = !st[clave]; guardar(guardado, st[clave] ? '1' : '0'); marcar(id, st[clave]); pintarTodo(); });
  alternar('op-solo-alertas', 'alertas', 'op-solo-alertas'); alternar('op-solo-sa', 'sa', 'op-solo-sa'); alternar('op-quitar-fuera', 'fuera', 'op-quitar-fuera');
  $('op-zona').addEventListener('change', () => { guardar('op-zona', $('op-zona').value); pintarTodo(); });
  $('op-cargo').addEventListener('change', () => { guardar('op-cargo', $('op-cargo').value); pintarTodo(); });
  $('op-buscar').addEventListener('input', pintarTodo);
  ['op-desde', 'op-hasta'].forEach(id => $(id).addEventListener('change', () => {
    if ($('op-desde').value > $('op-hasta').value) [$('op-desde').value, $('op-hasta').value] = [$('op-hasta').value, $('op-desde').value];
    document.querySelectorAll('[data-rango]').forEach(b => b.removeAttribute('aria-pressed')); pintarTodo();
  }));
  document.querySelectorAll('[data-rango]').forEach(b => b.addEventListener('click', () => {
    rango(b.dataset.rango); document.querySelectorAll('[data-rango]').forEach(x => x.setAttribute('aria-pressed', String(x === b))); pintarTodo();
  }));
  document.querySelector('[data-rango="30"]').setAttribute('aria-pressed', 'true');
  $('op-limpiar').addEventListener('click', () => {
    st.completed = true; guardar('op-completed', '1');
    $('op-zona').value = $('op-cargo').value = $('op-buscar').value = ''; guardar('op-zona', ''); guardar('op-cargo', '');
    st.alertas = st.sa = st.fuera = false; ['op-solo-alertas', 'op-solo-sa', 'op-quitar-fuera'].forEach(id => { marcar(id, false); guardar(id, '0'); });
    rango(30); document.querySelectorAll('[data-rango]').forEach(x => x.setAttribute('aria-pressed', String(x.dataset.rango === '30'))); pintarTodo();
  });
  const q = () => $('op-buscar').value.trim().toUpperCase();
  const pasaComun = (zona, cargo, enDataper) => (!$('op-zona').value || zona === $('op-zona').value) && (!$('op-cargo').value || cargo === $('op-cargo').value) && (!st.fuera || enDataper);

  // ── Gráficos (Chart.js) con el número siempre visible ──
  const tema = () => { const s = getComputedStyle(document.body); return {texto: s.getPropertyValue('--ios-label').trim() || '#1f2937', suave: s.getPropertyValue('--ios-secondary').trim() || '#6b7280'}; };
  const numeros = {
    id: 'numeros',
    afterDatasetsDraw(ch) {
      const ctx = ch.ctx, t = tema(), dona = ch.config.type === 'doughnut';
      ctx.save(); ctx.font = '700 11px system-ui, -apple-system, Segoe UI, sans-serif'; ctx.textAlign = 'center'; ctx.textBaseline = 'middle';
      ch.data.datasets.forEach((ds, i) => ch.getDatasetMeta(i).data.forEach((e, j) => {
        const v = ds.data[j]; if (!v) return;
        if (dona) { const p = e.tooltipPosition(); ctx.fillStyle = j > 2 ? '#0b2a5c' : '#fff'; ctx.fillText(String(v), p.x, p.y); }
        else { ctx.fillStyle = t.texto; ctx.fillText(String(v), e.x, e.y - 8); }
      }));
      ctx.restore();
    },
  };
  const graficos = {};
  function grafico(id, tipo, etiquetas, valores, colores) {
    graficos[id]?.destroy();
    const t = tema(), dona = tipo === 'doughnut';
    graficos[id] = new Chart($(id), {
      type: tipo, plugins: [numeros],
      data: {labels: etiquetas, datasets: [{data: valores, backgroundColor: colores, borderWidth: dona ? 2 : 0, borderColor: getComputedStyle(document.body).getPropertyValue('--ios-card-bg') || '#fff', borderRadius: dona ? 0 : 4, maxBarThickness: 30}]},
      options: {responsive: true, maintainAspectRatio: false, animation: false, cutout: dona ? '55%' : undefined, layout: {padding: {top: dona ? 2 : 16}},
        plugins: {legend: {display: dona, position: 'right', labels: {color: t.suave, boxWidth: 9, boxHeight: 9, font: {size: 10}}}, tooltip: {enabled: true}},
        scales: dona ? {} : {x: {grid: {display: false}, ticks: {color: t.suave, font: {size: 9.5}, autoSkip: false, maxRotation: 40}},
                              y: {beginAtZero: true, grid: {color: 'rgba(137,135,129,.14)'}, ticks: {color: t.suave, font: {size: 10}, precision: 0}}}},
    });
  }
  const contar = (lista, campo) => { const c = {}; lista.forEach(x => { c[x[campo]] = (c[x[campo]] || 0) + 1; }); return Object.entries(c).sort((a, b) => b[1] - a[1]); };
  const backlogVisible = () => Object.entries(D.backlog || {}).filter(([z]) => !$('op-zona').value || z === $('op-zona').value);
  function pintarGraficos(filas) {
    const sup = contar(filas, 'supervisor'), car = contar(filas, 'cargo_grupo');
    grafico('op-g-supervisor', 'doughnut', sup.map(x => x[0]), sup.map(x => x[1]), sup.map((_, i) => AZULES[i % AZULES.length]));
    grafico('op-g-cargo', 'doughnut', car.map(x => x[0]), car.map(x => x[1]), car.map((_, i) => AZULES[i % AZULES.length]));
    const tickets = backlogVisible().flatMap(([, cats]) => Object.entries(cats).flatMap(([c, l]) => l.map(x => ({...x, cat: c}))));
    grafico('op-g-estado', 'bar', D.categorias, D.categorias.map(c => tickets.filter(x => x.cat === c).length), '#1f5fbf');
    const h = x => x.horas ?? 0;
    grafico('op-g-antiguedad', 'bar', ['< 24 h', '24–48 h', '> 48 h'],
      [tickets.filter(x => h(x) < 24).length, tickets.filter(x => h(x) >= 24 && h(x) < 48).length, tickets.filter(x => h(x) >= 48).length], ['#4a86d8', '#f59e0b', '#dc2626']);
    const porZona = backlogVisible().map(([z, cats]) => [z, Object.values(cats).reduce((s, l) => s + l.length, 0)]).sort((a, b) => b[1] - a[1]);
    grafico('op-g-zona', 'bar', porZona.map(x => x[0]), porZona.map(x => x[1]), '#1f5fbf');
  }

  // ── Cuadrillas: tabla por zona con el backlog de la zona a la derecha ──
  function cajaBacklog(zona, filasZona) {
    const td = el('td', 'op-backlog'), cats = D.backlog?.[zona] || {}, caja = el('div', 'op-bl');
    caja.style.setProperty('--filas', String(Math.max(filasZona, 2)));
    D.categorias.forEach(c => {
      const lista = (cats[c] || []).slice().sort((a, b) => (b.horas ?? 0) - (a.horas ?? 0));
      if (!lista.length) return;
      const g = el('div', 'op-bl-grupo op-bl-' + CLASE_ESTADO[c]);
      g.append(el('strong', null, c + ' (' + lista.length + ')'));
      const chips = el('div', 'op-bl-chips');
      lista.forEach(x => {
        const chip = el('span', 'op-chip', x.site || x.ticket); chip.title = x.ticket + (x.horas != null ? ' · ' + Math.floor(x.horas) + ' h abierto' : '');
        if (x.horas >= 48) chip.append(el('span', 'op-marca op-marca-48', '●'));
        else if (x.horas >= 24) chip.append(el('span', 'op-marca op-marca-24', '★'));
        chips.append(chip);
      });
      g.append(chips); caja.append(g);
    });
    if (!caja.children.length) caja.append(el('span', 'op-sin', 'Sin backlog'));
    td.append(caja); return td;
  }
  function pintarCuadrillas() {
    let filas = D.filas.filter(f => pasaComun(f.zona, f.cargo_grupo, f.en_dataper) && (!q() || [f.nombre, f.acompanante, f.ticket, f.site, f.site_inicio].join(' ').toUpperCase().includes(q())));
    pintarGraficos(filas);
    if (st.alertas) filas = filas.filter(f => f.alerta);
    const cuerpo = $('op-filas'); cuerpo.replaceChildren();
    const grupos = new Map();
    filas.forEach(f => { if (!grupos.has(f.zona)) grupos.set(f.zona, []); grupos.get(f.zona).push(f); });
    if (!grupos.size) { const tr = el('tr'), td = el('td', 'op-vacio', 'Ninguna cuadrilla coincide con los filtros.'); td.colSpan = 8; tr.append(td); cuerpo.append(tr); return; }
    for (const [zona, lista] of grupos) {
      lista.forEach((f, i) => {
        const tr = el('tr', (i === 0 ? 'op-inicio-zona' : '') + (f.alerta ? ' op-con-alerta' : ''));
        if (i === 0) { const z = el('th', 'op-zona'); z.scope = 'rowgroup'; z.rowSpan = lista.length; z.style.setProperty('--zona', colorZona(zona)); z.append(el('span', null, zona.toUpperCase())); tr.append(z); }
        const tec = el('td', 'op-tecnicos');
        tec.append(el('strong', null, f.corto), f.acompanante ? el('span', 'op-junior', ' / ' + f.acompanante) : '');
        const sub = el('small', null, f.cargo_grupo + (f.en_dataper ? '' : ' · revisar mapeo')); tec.append(sub);
        const estado = el('td'); estado.append(el('span', 'op-estado op-estado-' + f.estado.toLowerCase().replace(/\s+/g, '-'), f.estado));
        const ticket = el('td', 'op-ticket'); ticket.append(el('span', null, f.ticket || 'SIN CM'));
        if (f.abiertos > 1) ticket.append(el('small', null, '+' + (f.abiertos - 1) + ' abierto' + (f.abiertos > 2 ? 's' : '')));
        const alarma = el('td', 'op-alarma');
        if (f.ticket) {
          if (f.plataforma) alarma.append(el('span', 'op-plataforma', f.plataforma));
          alarma.append(el('span', 'op-tiempo ' + (f.horas >= D.umbral.limite ? 'rojo' : f.horas >= D.umbral.lento ? 'ambar' : ''), f.tiempo));
          if (f.suspendido) alarma.append(el('small', null, 'En pausa'));
        } else alarma.append(el('span', 'op-tiempo rojo', f.libre ? 'Libre ' + f.libre : 'Sin tickets'));
        tr.append(tec, estado, ticket, el('td', 'op-site', f.site_inicio || '—'), el('td', 'op-site op-ahora', f.site || '—'), alarma);
        if (i === 0) { const b = cajaBacklog(zona, lista.length); b.rowSpan = lista.length; tr.append(b); }
        cuerpo.append(tr);
      });
    }
  }

  // ── Actividad: técnico × día ──
  const claseCargo = c => /Supervisor/.test(c) ? 'sup' : /junior/.test(c) ? 'jun' : /especialista/.test(c) ? 'esp' : /telecom/.test(c) ? 'tel' : 'fuera';
  const nivel = n => n >= 4 ? 4 : n;
  function pintarActividad() {
    marcar('op-completed', st.completed);
    $('op-completed').querySelector('span').textContent = st.completed ? 'Solo Completed' : 'Sin Completed';
    const desde = $('op-desde').value || primerDia, hasta = $('op-hasta').value || ultimoDia;
    const dias = D.dias.filter(d => d >= desde && d <= hasta);
    const datos = D.actividad.filter(a => pasaComun(a.zona, a.cargo, a.en_dataper) && (!q() || a.nombre.includes(q()))).map(a => {
      const conteos = st.completed ? a.dias_completed : a.dias_otros;
      const primero = D.dias.find(d => conteos[d]);
      const celdas = dias.map(d => conteos[d] || (primero && d >= primero ? 'SA' : ''));
      const total = celdas.reduce((s, v) => s + (typeof v === 'number' ? v : 0), 0);
      return {...a, celdas, total, activos: celdas.filter(v => typeof v === 'number').length, sa: celdas.filter(v => v === 'SA').length};
    }).filter(a => !st.sa || a.sa);
    // Resumen del rango
    const ultimo = dias.length - 1, conHoy = datos.filter(a => typeof a.celdas[ultimo] === 'number').length, saHoy = datos.filter(a => a.celdas[ultimo] === 'SA').length;
    const tickets = datos.reduce((s, a) => s + a.total, 0), activosDia = datos.reduce((s, a) => s + a.activos, 0);
    const kpi = (t, v, c, sub, ico) => {
      const k = el('div', 'op-kpi ' + (c || '')), txt = el('div', 'op-kpi-txt');
      txt.append(el('span', null, t), el('strong', null, v)); if (sub) txt.append(el('small', null, sub));
      const ic = el('span', 'op-kpi-ico'); ic.append(icono(ico)); k.append(ic, txt); return k;
    };
    const etiquetaDia = dias.length ? fechaDe(dias[ultimo]).toLocaleDateString('es-PE', {day: '2-digit', month: '2-digit'}) : '';
    $('op-act-kpis').replaceChildren(
      kpi('Técnicos', num(datos.length), 'azul', 'en el filtro', 'fa-users'),
      kpi('Con actividad el ' + etiquetaDia, num(conHoy), 'verde', datos.length ? Math.round(conHoy / datos.length * 100) + '% de los técnicos' : '', 'fa-user-check'),
      kpi('Sin actividad el ' + etiquetaDia, num(saHoy), 'rojo', datos.length ? Math.round(saHoy / datos.length * 100) + '% de los técnicos' : '', 'fa-user-clock'),
      kpi(st.completed ? 'Tickets Completed' : 'Tickets sin Completed', num(tickets), 'morado', 'en ' + dias.length + ' días', 'fa-ticket'),
      kpi('Promedio por día trabajado', activosDia ? num(tickets / activosDia, 1) : '0', 'ambar', 'tickets por técnico', 'fa-chart-line'));
    // Tabla
    const t = $('op-actividad'); t.replaceChildren();
    // Anchos fijos: así las columnas fijas de la izquierda y cada día quedan alineados con su encabezado.
    const anchos = [240, 150, 170, ...dias.map(() => 36), 70, 88, 64];
    const cols = el('colgroup'); anchos.forEach(w => { const c = el('col'); c.style.width = w + 'px'; cols.append(c); });
    t.append(cols); t.style.width = anchos.reduce((s, w) => s + w, 0) + 'px';
    const thead = el('thead'), rMes = el('tr', 'op-act-meses'), rDia = el('tr', 'op-act-dias');
    for (const [titulo, cls] of [['Técnico', 'op-col-tec'], ['Cargo', 'op-col-cargo'], ['Zona principal', 'op-col-zona']]) {
      const th = el('th', 'op-fijo ' + cls, titulo); th.rowSpan = 2; th.scope = 'col'; rMes.append(th);
    }
    let mes = -1, celdaMes = null;
    dias.forEach(d => {
      const f = fechaDe(d);
      // colSpan no admite 0 (el navegador lo deja en 1): el primer día del mes empieza en 1 y los siguientes suman.
      if (f.getMonth() !== mes) { mes = f.getMonth(); celdaMes = el('th', 'op-mes', MES[mes] + ' ' + f.getFullYear()); celdaMes.colSpan = 1; rMes.append(celdaMes); }
      else celdaMes.colSpan += 1;
      const th = el('th', 'op-dia' + (f.getDay() === 0 ? ' op-domingo' : '')); th.append(el('small', null, DIA[f.getDay()]), el('b', null, d.slice(8, 10))); rDia.append(th);
    });
    for (const titulo of ['Tickets', 'Días activos', 'Días SA']) { const th = el('th', 'op-total', titulo); th.rowSpan = 2; rMes.append(th); }
    thead.append(rMes, rDia); t.append(thead);
    const tb = el('tbody');
    const grupos = new Map(); datos.forEach(a => { if (!grupos.has(a.zona)) grupos.set(a.zona, []); grupos.get(a.zona).push(a); });
    for (const [zona, lista] of grupos) {
      const tz = el('tr', 'op-act-grupo'), cz = el('th', 'op-fijo op-col-tec'); cz.colSpan = 3; cz.scope = 'rowgroup';
      cz.style.setProperty('--zona', colorZona(zona)); cz.append(el('span', null, zona.toUpperCase()), el('small', null, lista.length + ' técnico' + (lista.length === 1 ? '' : 's')));
      tz.append(cz);
      dias.forEach((d, i) => { const n = lista.reduce((s, a) => s + (typeof a.celdas[i] === 'number' ? a.celdas[i] : 0), 0); tz.append(el('td', 'op-act-suma' + (fechaDe(d).getDay() === 0 ? ' op-domingo' : ''), n ? String(n) : '')); });
      tz.append(el('td', 'op-total', num(lista.reduce((s, a) => s + a.total, 0))), el('td', 'op-total'), el('td', 'op-total'));
      tb.append(tz);
      lista.forEach(a => {
        const tr = el('tr');
        const nombre = el('th', 'op-fijo op-col-tec', a.nombre); nombre.scope = 'row';
        const cargo = el('td', 'op-fijo op-col-cargo'); cargo.append(el('span', 'op-cargo op-cargo-' + claseCargo(a.cargo), a.cargo));
        tr.append(nombre, cargo, el('td', 'op-fijo op-col-zona', a.oficina));
        a.celdas.forEach((v, i) => {
          const td = el('td', 'op-celda' + (fechaDe(dias[i]).getDay() === 0 ? ' op-domingo' : ''));
          if (v === 'SA') { td.textContent = 'SA'; td.classList.add('op-sa'); }
          else if (v) { td.textContent = v; td.classList.add('op-n' + nivel(v)); }
          td.title = a.nombre + ' · ' + fechaDe(dias[i]).toLocaleDateString('es-PE') + ' · ' + (v === 'SA' ? 'sin actividad' : v ? v + ' ticket' + (v > 1 ? 's' : '') : 'sin registro');
          tr.append(td);
        });
        const pct = a.activos + a.sa ? a.activos / (a.activos + a.sa) : 0;
        const dActivos = el('td', 'op-total'); dActivos.append(el('span', 'op-barra', ''), el('b', null, String(a.activos))); dActivos.firstChild.style.setProperty('--p', (pct * 100) + '%');
        tr.append(el('td', 'op-total op-total-n', num(a.total)), dActivos, el('td', 'op-total' + (a.sa ? ' op-sa-txt' : ''), a.celdas.some(Boolean) ? String(a.sa) : '—'));
        tb.append(tr);
      });
    }
    if (!datos.length) { const tr = el('tr'), td = el('td', 'op-vacio', 'Ningún técnico coincide con los filtros.'); td.colSpan = dias.length + 6; tr.append(td); tb.append(tr); }
    t.append(tb);
    const scroll = t.parentElement; requestAnimationFrame(() => { scroll.scrollLeft = scroll.scrollWidth; });  // muestra primero los días más recientes
  }

  // ── Vistas ──
  function pintarTodo() { st.vista === 'actividad' ? pintarActividad() : pintarCuadrillas(); }
  function mostrarVista() {
    document.querySelectorAll('.op-vista').forEach(b => b.setAttribute('aria-selected', String(b.dataset.vista === st.vista)));
    $('op-vista-cuadrillas').hidden = st.vista !== 'cuadrillas'; $('op-vista-actividad').hidden = st.vista !== 'actividad';
    document.querySelectorAll('.op-solo-actividad').forEach(x => { x.hidden = st.vista !== 'actividad'; });
    document.querySelectorAll('.op-solo-cuadrillas').forEach(x => { x.hidden = st.vista !== 'cuadrillas'; });
    pintarTodo();
  }
  document.querySelectorAll('.op-vista').forEach(b => b.addEventListener('click', () => { st.vista = b.dataset.vista; guardar('op-vista', st.vista); mostrarVista(); }));
  new MutationObserver(() => { if (st.vista === 'cuadrillas') pintarCuadrillas(); }).observe(document.body, {attributes: true, attributeFilter: ['class']});

  // ── Mapeo con Dataper ──
  async function enviar(nombre, documento, boton) {
    boton.disabled = true;
    try {
      const r = await fetch('/seguimiento/mapeo', {method: 'POST', headers: {'Content-Type': 'application/json', 'X-CSRF-Token': csrf}, body: JSON.stringify({nombre, documento, proyecto: D.clave})});
      const j = await r.json().catch(() => ({}));
      if (!r.ok) throw new Error(j.error || 'No se pudo guardar. Actualiza la página e intenta de nuevo.');
      location.reload();
    } catch (e) { boton.disabled = false; alert(e.message); }
  }
  function mapeo() {
    const cuerpo = $('op-mapeo-cuerpo');
    cuerpo.replaceChildren();
    D.sin_cruzar.forEach(nombre => {
      const fila = el('div', 'op-mapeo-fila');
      const quien = el('div', 'op-mapeo-quien');
      const ini = el('span', 'op-mapeo-ini', nombre.split(/\s+/).slice(0, 2).map(p => p[0] || '').join(''));
      ini.setAttribute('aria-hidden', 'true');
      quien.append(ini, el('span', 'op-mapeo-nombre', nombre));
      // Si es personal nuestro y no está: se registra en Dataper con el nombre ya puesto.
      const registrar = el('a', 'op-boton verde', null);
      registrar.href = '/vista/dataper/?nuevo=' + encodeURIComponent(nombre) + '&proyecto=' + encodeURIComponent(D.proyecto || '');
      registrar.target = '_blank'; registrar.rel = 'noopener';
      registrar.append(icono('fa-user-plus'), ' Registrar en Dataper');
      // Si no es de Cobra: deja de salir en Seguimiento y en sus datos.
      const fuera = el('button', 'op-boton rojo'); fuera.type = 'button'; fuera.append(icono('fa-user-slash'), ' No pertenece a Cobra');
      fuera.addEventListener('click', () => { if (confirm(nombre + ' no pertenece a Cobra: no volverá a salir en Seguimiento ni en sus datos. ¿Continuar?')) enviar(nombre, '__fuera__', fuera); });
      const acciones = el('div', 'op-mapeo-acciones'); acciones.append(registrar, fuera);
      fila.append(quien, acciones);
      cuerpo.append(fila);
    });
    if (!D.sin_cruzar.length) cuerpo.append(el('p', 'op-vacio', 'Todos los técnicos de los tickets están en Dataper.'));
    const extra = (titulo, items, texto, accion) => {
      if (!items.length) return;
      const det = el('details', 'op-mapeo-extra');
      det.append(el('summary', null, titulo + ' (' + items.length + ')'));
      items.forEach(item => {
        const fila = el('div', 'op-mapeo-fila op-mapeo-fila-simple');
        const b = el('button', 'op-boton'); b.type = 'button'; b.append(icono('fa-rotate-left'), ' ' + accion);
        b.addEventListener('click', () => enviar(item.nombre || item, '', b));
        fila.append(el('span', 'op-mapeo-nombre', texto(item)), b);
        det.append(fila);
      });
      cuerpo.append(det);
    };
    extra('Ya vinculados', D.mapeados, m => m.nombre + ' → ' + (m.persona || m.documento), 'Quitar vínculo');
    extra('No pertenecen a Cobra', D.ocultos, n => n, 'Volver a mostrar');
  }
  $('op-mapeo-plegar').addEventListener('click', e => {
    const b = e.currentTarget, abierto = b.getAttribute('aria-expanded') === 'true';
    b.setAttribute('aria-expanded', String(!abierto)); $('op-mapeo-cuerpo').hidden = abierto;
    b.querySelector('i').className = 'fa-solid ' + (abierto ? 'fa-chevron-down' : 'fa-chevron-up');
  });

  mapeo();
  mostrarVista();
})();
