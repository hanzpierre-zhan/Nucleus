/* Piezas comunes de los dashboards contados como historia (Cotizaciones y Caja Chica):
   formato de soles, filtro de mes, gráficos Chart.js con su número visible, pasos y tarjetas de "qué falta". */
window.DashHistoria = (function () {
  'use strict';
  const $ = id => document.getElementById(id);
  const el = (tag, cls, txt) => { const n = document.createElement(tag); if (cls) n.className = cls; if (txt !== undefined) n.textContent = txt; return n; };
  const NOM = {CLARO: 'Claro', ENTEL: 'Entel', INTEGRATEL: 'Integratel', PEXT: 'PEXT'};
  const nombre = c => NOM[c] || c.charAt(0) + c.slice(1).toLowerCase();
  const COLOR = {CLARO: '#e34948', ENTEL: '#2a78d6', INTEGRATEL: '#14a3a3', PEXT: '#6250d6'};
  const color = c => COLOR[c] || '#898781';
  const MESES = ['enero', 'febrero', 'marzo', 'abril', 'mayo', 'junio', 'julio', 'agosto', 'septiembre', 'octubre', 'noviembre', 'diciembre'];
  const nombreMes = m => MESES[+m.slice(5, 7) - 1];
  const Mes = m => nombreMes(m).charAt(0).toUpperCase() + nombreMes(m).slice(1);
  const soles = v => 'S/ ' + Number(v || 0).toLocaleString('es-PE', {minimumFractionDigits: 0, maximumFractionDigits: 0});
  const corto = v => Math.abs(v) >= 1000 ? (v / 1000).toLocaleString('es-PE', {maximumFractionDigits: Math.abs(v) >= 100000 ? 0 : 1}) + ' k' : String(Math.round(v));
  const pct = (a, b) => b ? Math.round(a / b * 1000) / 10 : 0;
  const ddmm = d => d.slice(8, 10) + '/' + d.slice(5, 7);
  const suma = (lista, f = () => true) => lista.reduce((s, x) => s + (f(x) ? x.m : 0), 0);
  const tema = () => { const s = getComputedStyle(document.body);
    return {texto: s.getPropertyValue('--ios-label').trim() || '#111827', suave: s.getPropertyValue('--ios-secondary').trim() || '#6b7280'}; };
  const html = (id, partes) => { $(id).innerHTML = partes.filter(Boolean).join(' '); };
  const b = txt => '<strong>' + txt + '</strong>';
  const mayor = (lista, clave) => lista.reduce((x, y) => (y[clave] > x[clave] ? y : x), lista[0] || {});

  /* Mes elegido y sus datos de calendario: hasta qué día contar y cuál es el mes anterior. */
  function periodo(mes, hoy) {
    const anio = +mes.slice(0, 4), m = +mes.slice(5, 7), finMes = new Date(anio, m, 0).getDate();
    const enCurso = mes === hoy.slice(0, 7), hasta = enCurso ? +hoy.slice(8, 10) : finMes;
    const mesAntes = m === 1 ? (anio - 1) + '-12' : anio + '-' + String(m - 1).padStart(2, '0');
    const dias = Array.from({length: finMes}, (_, i) => mes + '-' + String(i + 1).padStart(2, '0'));
    const rango = 'Del 01/' + mes.slice(5) + '/' + anio + ' al ' + String(hasta).padStart(2, '0') + '/' + mes.slice(5) + '/' + anio + (enCurso ? ' · mes en curso' : '');
    return {anio, finMes, enCurso, hasta, mesAntes, dias, rango, delMes: nombreMes(mes) + (enCurso ? ' (en lo que va del mes)' : '')};
  }
  /* Llena el selector de mes (el actual siempre primero aunque aún no tenga datos). */
  function opcionesMes(select, hoy, fechas) {
    [...new Set([hoy.slice(0, 7), ...fechas.map(d => d.slice(0, 7))])].sort().reverse()
      .forEach(m => select.append(new Option(Mes(m) + ' ' + m.slice(0, 4), m)));
  }
  /* "▲ 12 % más que en noviembre a la misma fecha" */
  const comparacion = (total, antes, mesAntes) => antes ? ', ' + (total >= antes ? b('▲ ' + pct(total - antes, antes) + ' %') + ' más'
    : b('▼ ' + pct(antes - total, antes) + ' %') + ' menos') + ' que en ' + nombreMes(mesAntes) + ' a la misma fecha' : '';
  /* Suma día a día; después del día "tope" queda vacío (el futuro no se dibuja). */
  const acumulado = (lista, mesX, largo, tope) => { let s = 0; return Array.from({length: largo}, (_, i) => {
    s += suma(lista, f => f.d === mesX + '-' + String(i + 1).padStart(2, '0')); return i + 1 > tope ? null : Math.round(s); }); };

  // ── Gráficos (Chart.js) con su número siempre visible ──
  const ETQ = {}, graficos = {};
  const etiquetas = {id: 'dhEtiquetas', afterDatasetsDraw(ch) {
    const o = ETQ[ch.canvas.id] || {}, c = ch.ctx, t = tema(); c.save(); c.font = '600 10.5px system-ui, sans-serif';
    const visibles = ch.data.datasets.map((d, i) => i).filter(i => !ch.getDatasetMeta(i).hidden);
    if (o.total) {
      c.fillStyle = t.texto;
      ch.data.labels.forEach((_, j) => {
        const total = visibles.reduce((s, i) => s + (ch.data.datasets[i].data[j] || 0), 0); if (!total) return;
        const ultimo = [...visibles].reverse().find(i => ch.data.datasets[i].data[j]); const b = ch.getDatasetMeta(ultimo).data[j]; if (!b) return;
        if (o.horizontal) { c.textAlign = 'left'; c.textBaseline = 'middle'; c.fillText(o.total(total, j), b.x + 6, b.y); }
        else { c.textAlign = 'center'; c.textBaseline = 'bottom'; c.fillText(o.total(total, j), b.x, b.y - 4); }
      });
    }
    if (o.dentro) {
      c.fillStyle = '#fff'; c.textAlign = 'center'; c.textBaseline = 'middle';
      visibles.forEach(i => ch.getDatasetMeta(i).data.forEach((b, j) => {
        const v = ch.data.datasets[i].data[j]; if (!v) return;
        const largo = o.horizontal ? Math.abs(b.x - b.base) : Math.abs(b.y - b.base), grueso = o.horizontal ? b.height : b.width;
        if (largo < 40 || grueso < 14) return;
        c.fillText(corto(v), o.horizontal ? (b.x + b.base) / 2 : b.x, o.horizontal ? b.y : (b.y + b.base) / 2);
      }));
    }
    if (o.finLinea) {
      ch.data.datasets.forEach((d, i) => { if (ch.getDatasetMeta(i).hidden) return; const j = d.data.map(v => v !== null).lastIndexOf(true); if (j < 0) return;
        const p = ch.getDatasetMeta(i).data[j]; c.fillStyle = d.borderColor; c.textAlign = 'right'; c.textBaseline = 'bottom'; c.fillText(soles(d.data[j]), p.x - 4, p.y - 6); });
    }
    c.restore();
  }};
  function grafico(id, config, etq) {
    graficos[id]?.destroy();
    ETQ[id] = etq || {};
    const t = tema(), horizontal = config.options?.indexAxis === 'y', apilado = config.type === 'bar';
    const ejes = {grid: {color: 'rgba(137,135,129,.16)'}, ticks: {color: t.suave, font: {size: 10.5}}};
    const o = config.options || {};
    config.options = {responsive: true, maintainAspectRatio: false, animation: false, layout: {padding: {top: 20, right: horizontal ? 78 : 12}}, ...o,
      plugins: {legend: {position: 'top', align: 'start', labels: {color: t.suave, boxWidth: 10, boxHeight: 10, font: {size: 11}}},
        tooltip: {callbacks: {label: c => c.dataset.label + ': ' + soles(c.raw)}}, ...(o.plugins || {})},
      scales: {x: {...ejes, stacked: apilado, grid: {display: horizontal, color: ejes.grid.color}, ...(o.scales?.x || {})},
        y: {...ejes, stacked: apilado, grid: {display: !horizontal, color: ejes.grid.color}, ...(o.scales?.y || {})}}};
    config.plugins = [etiquetas];
    graficos[id] = new Chart($(id), config);
  }
  /* Barras horizontales apiladas (se ocultan las series vacías). */
  const barras = (etiquetasEje, series, extra) => ({type: 'bar', data: {labels: etiquetasEje, datasets: series.filter(s => s.data.some(Boolean))
    .map(s => ({borderRadius: 3, maxBarThickness: 30, ...s}))}, options: {indexAxis: 'y', scales: {x: {ticks: {callback: v => corto(v)}}}, ...(extra || {})}});
  /* Barras por día apiladas por proyecto, con el total del día arriba (los días futuros quedan vacíos). */
  function porDia(id, lista, p, proyectos) {
    grafico(id, {type: 'bar', data: {labels: p.dias.map(d => d.slice(8)), datasets: proyectos.map(c => ({label: nombre(c), backgroundColor: color(c), borderRadius: 3, maxBarThickness: 26,
      data: p.dias.map(d => +d.slice(8) > p.hasta ? null : suma(lista, f => f.c === c && f.d === d) || null)})).filter(s => s.data.some(Boolean))},
      options: {scales: {y: {ticks: {callback: v => corto(v)}}}}}, {total: v => corto(v)});
  }
  /* Línea acumulada: este mes contra el anterior. */
  function frenteAlAnterior(id, lista, antes, mes, p) {
    const finAntes = new Date(+p.mesAntes.slice(0, 4), +p.mesAntes.slice(5), 0).getDate(), largo = Math.max(p.finMes, finAntes), t = tema();
    grafico(id, {type: 'line', data: {labels: Array.from({length: largo}, (_, i) => String(i + 1).padStart(2, '0')), datasets: [
      {label: Mes(mes), data: acumulado(lista, mes, largo, p.hasta), borderColor: '#2a78d6', backgroundColor: 'rgba(42,120,214,.12)', fill: true, borderWidth: 2.5, tension: .3, pointRadius: 0},
      {label: Mes(p.mesAntes), data: acumulado(antes, p.mesAntes, largo, finAntes), borderColor: t.suave, borderDash: [6, 5], borderWidth: 1.6, tension: .3, pointRadius: 0}]},
      options: {scales: {y: {ticks: {callback: v => corto(v)}}}}}, {finLinea: true});
  }

  function paso(titulo, icono, valor, detalle, base, colorPaso, final) {
    const li = el('li', 'rf-paso' + (final ? ' rf-final' : '')); li.style.setProperty('--c', colorPaso);
    const h = el('h2'); h.innerHTML = '<i class="fa-solid ' + icono + '" aria-hidden="true"></i>'; h.append(titulo);
    const barra = el('div', 'rf-barra'), i = el('i'); i.style.width = Math.min(100, base ? valor / base * 100 : 0) + '%'; barra.append(i);
    li.append(h, el('strong', null, soles(valor)), el('small', null, detalle), barra); return li;
  }
  function tarjetaFalta(titulo, total, pie, items) {
    const a = el('article', 'dor-kpi'); a.append(el('h2', null, titulo));
    const v = el('div', 'dor-valor'); v.append(el('strong', null, soles(total))); a.append(v);
    if (pie) a.append(el('p', null, pie));
    const ul = el('ul'); items.filter(([, m]) => m).forEach(([txt, m, c]) => { const li = el('li'); const s = el('span', null, txt); s.style.setProperty('--c', c); li.append(s, el('b', null, soles(m))); ul.append(li); });
    a.append(ul); return a;
  }
  /* Tabla resumen: fila de grupos, cabecera y una fila por grupo más el total. */
  function tabla(id, grupos, cabecera, filas, resaltar) {
    const t = $(id); t.replaceChildren();
    const g = el('tr', 'rf-grupo'); grupos.forEach(([txt, span]) => { const th = el('th', null, txt); th.colSpan = span; g.append(th); }); t.append(g);
    const cab = el('tr'); cabecera.forEach((x, i) => cab.append(el('th', i === resaltar ? 'rf-listo' : '', x))); t.append(cab);
    filas.forEach(([celdas, cls]) => { const tr = el('tr', cls); celdas.forEach((x, i) => tr.append(el('td', i === resaltar ? 'rf-listo' : '', x))); t.append(tr); });
  }
  /* Modo noche: repinta para que los textos de los gráficos tomen el color nuevo. */
  const alCambiarTema = fn => new MutationObserver(fn).observe(document.body, {attributes: true, attributeFilter: ['class']});

  return {$, el, nombre, color, nombreMes, Mes, soles, corto, pct, ddmm, suma, html, b, mayor, periodo, opcionesMes, comparacion,
    grafico, barras, porDia, frenteAlAnterior, paso, tarjetaFalta, tabla, alCambiarTema};
})();
