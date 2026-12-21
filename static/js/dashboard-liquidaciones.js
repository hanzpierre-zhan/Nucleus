/* Liquidaciones: tablero analítico con datos filtrados desde el servidor. */
(function () {
  'use strict';
  const nodo = document.getElementById('dl-datos');
  if (!nodo || !window.Chart) return;
  const D = JSON.parse(nodo.textContent || '{}');
  const G = D;
  const DIARIO = D.diario || {};
  const charts = {};
  const OPC = {};
  const COLOR = {CLARO: '#e34948', ENTEL: '#2a78d6', INTEGRATEL: '#14a3a3', PEXT: '#6250d6'};
  const PALETA = ['#2a78d6', '#0e9bb5', '#16a36a', '#e08a00', '#e05252', '#7c5cd6', '#64748b', '#14a3a3'];
  const ETAPA = {
    pendiente: {nombre: 'Falta preparar', color: '#e08a00'},
    tramite: {nombre: 'En trámite de cobro', color: '#2a78d6'},
    listo: {nombre: 'Listo para presentar', color: '#16a36a'},
  };
  if (window.Chart && document.body) Chart.defaults.font.family = getComputedStyle(document.body).fontFamily || 'system-ui, sans-serif';

  const $ = id => document.getElementById(id);
  const num = v => Number(v || 0);
  const soles = v => 'S/ ' + num(v).toLocaleString('es-PE', {minimumFractionDigits: 2, maximumFractionDigits: 2});
  const corto = v => {
    const n = Math.abs(num(v));
    if (n >= 1000) return (num(v) / 1000).toLocaleString('es-PE', {maximumFractionDigits: n >= 100000 ? 0 : 1}) + ' k';
    return Math.round(num(v)).toLocaleString('es-PE');
  };
  const recorta = (t, n = 24) => String(t || '').length > n ? String(t).slice(0, n - 1) + '…' : String(t || '');
  const tema = () => {
    const s = getComputedStyle(document.body);
    return {
      texto: s.getPropertyValue('--ios-label').trim() || '#16253b',
      suave: s.getPropertyValue('--ios-secondary').trim() || '#6b7280',
      linea: 'rgba(127,127,127,.14)',
    };
  };
  const colorCliente = (nombre, i) => COLOR[String(nombre || '').toUpperCase()] || PALETA[i % PALETA.length];

  // Escribe el valor/porcentaje junto a cada barra o punto.
  const etiquetas = {
    id: 'dlEtiquetas',
    afterDatasetsDraw(ch) {
      const op = OPC[ch.canvas.id]?.etiquetas || {};
      if (!op.valor) return;
      const t = tema(), c = ch.ctx, horizontal = ch.options.indexAxis === 'y';
      const visibles = ch.data.datasets.map((_, i) => i).filter(i => !ch.getDatasetMeta(i).hidden);
      c.save();
      c.font = '700 9.5px system-ui, sans-serif';
      visibles.forEach(i => {
        ch.getDatasetMeta(i).data.forEach((b, j) => {
          const v = num(ch.data.datasets[i].data[j]);
          if (!v) return;
          c.fillStyle = op.color ? op.color(v) : t.texto;
          if (horizontal) {
            c.textAlign = 'left'; c.textBaseline = 'middle';
            c.fillText(op.valor(v, j), b.x + 6, b.y);
          } else {
            c.textAlign = 'center'; c.textBaseline = 'bottom';
            c.fillText(op.valor(v, j), b.x, b.y - 4);
          }
        });
      });
      c.restore();
    },
  };

  const centro = {
    id: 'dlCentro',
    afterDraw(ch) {
      const opts = OPC[ch.canvas.id]?.centro;
      if (!opts || !opts.total) return;
      const t = tema(), c = ch.ctx, a = ch.chartArea;
      c.save();
      c.textAlign = 'center'; c.textBaseline = 'middle';
      c.fillStyle = t.suave; c.font = '600 9.5px system-ui, sans-serif';
      c.fillText(opts.titulo || 'Total', (a.left + a.right) / 2, (a.top + a.bottom) / 2 - 8);
      c.fillStyle = t.texto; c.font = '800 12.5px system-ui, sans-serif';
      c.fillText(soles(opts.total), (a.left + a.right) / 2, (a.top + a.bottom) / 2 + 9);
      c.restore();
    },
  };

  function pintar(id, config, plugins = []) {
    if (!$(id)) return;
    charts[id]?.destroy();
    const t = tema();
    const horizontal = config.options?.indexAxis === 'y';
    const ticksX = {color: t.suave, font: {size: 9}};
    const ticksY = {color: t.suave, font: {size: 9}};
    if (horizontal) ticksX.callback = v => corto(v);
    else ticksY.callback = v => corto(v);
    const base = {
      responsive: true, maintainAspectRatio: false, animation: false,
      layout: {padding: {top: horizontal ? 4 : 14, right: horizontal ? 88 : 8, left: 2, bottom: 0}},
      plugins: {
        legend: {position: 'top', align: 'start',
          labels: {color: t.suave, boxWidth: 7, boxHeight: 7, boxPadding: 2, padding: 5, font: {size: 8.5}, usePointStyle: true}},
        tooltip: {
          backgroundColor: 'rgba(17, 24, 39, .94)', titleColor: '#f8fafc', bodyColor: '#e5e7eb',
          borderColor: 'rgba(255,255,255,.14)', borderWidth: 1, padding: 8, cornerRadius: 8,
          boxPadding: 4, usePointStyle: true,
          callbacks: {
            label: ctx => (ctx.dataset.label ? ctx.dataset.label + ': ' : '') + soles(ctx.parsed.y ?? ctx.parsed.x ?? ctx.raw),
          },
        },
      },
      scales: {
        x: {stacked: config.type === 'bar', grid: {display: horizontal, color: t.linea}, ticks: ticksX},
        y: {stacked: config.type === 'bar', beginAtZero: true, grid: {display: !horizontal, color: t.linea}, ticks: ticksY},
      },
    };
    const o = config.options || {};
    const extraScales = o.scales || {};
    const opPlugins = o.plugins || {};
    OPC[id] = {etiquetas: opPlugins.dlEtiquetas || {}, centro: opPlugins.dlCentro || {}};
    const opPluginsLimpios = {...opPlugins};
    delete opPluginsLimpios.dlEtiquetas;
    delete opPluginsLimpios.dlCentro;
    const merged = {
      ...base, ...o,
      plugins: {
        ...base.plugins, ...opPluginsLimpios,
        legend: {...base.plugins.legend, ...(opPlugins.legend || {})},
        tooltip: {...base.plugins.tooltip, ...(opPlugins.tooltip || {})},
      },
      scales: {
        x: {...base.scales.x, ...(extraScales.x || {})},
        y: {...base.scales.y, ...(extraScales.y || {})},
        ...Object.fromEntries(Object.entries(extraScales).filter(([k]) => !['x', 'y'].includes(k))),
      },
    };
    charts[id] = new Chart($(id), {...config, options: merged, plugins: [...plugins.filter(Boolean), etiquetas, centro]});
  }

  function serieDiaria() {
    const filas = (DIARIO.filas || []).filter(f => f.dia !== 'sin-fecha');
    const porDia = new Map(filas.map(f => [f.fecha, f]));
    const esActual = D.mes === String(D.hoy || '').slice(0, 7);
    const [anio, mm] = String(D.mes || '').split('-').map(Number);
    const finMes = anio && mm ? new Date(anio, mm, 0).getDate() : 30;
    const hoyDia = esActual ? Number(String(D.hoy || '').slice(8, 10)) : finMes;
    const tope = Math.max(1, hoyDia);
    const fechas = Array.from({length: tope}, (_, i) => `${D.mes}-${String(i + 1).padStart(2, '0')}`);
    const montos = [], conteos = [], acumulado = [];
    let suma = 0;
    fechas.forEach(f => {
      const fila = porDia.get(f);
      const m = fila ? num(fila.monto) : 0;
      montos.push(m); conteos.push(fila ? fila.n : 0);
      suma += m; acumulado.push(suma);
    });
    return {fechas, montos, conteos, acumulado};
  }

  function graficoDias() {
    const {fechas, montos, conteos} = serieDiaria();
    const t = tema();
    pintar('dl-chart-dias', {
      type: 'line',
      data: {
        labels: fechas.map(f => f.slice(8)),
        datasets: [{
          label: 'Monto del día', data: montos, borderColor: '#2a78d6',
          backgroundColor: ctx => {
            const area = ctx.chart?.chartArea, c = ctx.chart?.ctx;
            if (!area || !c) return 'rgba(42,120,214,.12)';
            const g = c.createLinearGradient(0, area.top, 0, area.bottom);
            g.addColorStop(0, 'rgba(42,120,214,.28)'); g.addColorStop(1, 'rgba(42,120,214,.02)');
            return g;
          },
          fill: true, borderWidth: 2.2, tension: .32, pointRadius: 0, pointHoverRadius: 4, pointHitRadius: 10,
        }],
      },
      options: {
        interaction: {mode: 'index', intersect: false},
        plugins: {tooltip: {callbacks: {
          title: items => {
            const f = fechas[items[0]?.dataIndex] || '';
            return f ? `${f.slice(8, 10)}/${f.slice(5, 7)}/${f.slice(0, 4)}` : '';
          },
          label: ctx => `Monto: ${soles(ctx.raw)} · ${conteos[ctx.dataIndex]} ${conteos[ctx.dataIndex] === 1 ? 'caso' : 'casos'}`,
        }}},
        scales: {
          x: {grid: {display: false}, ticks: {color: t.suave, font: {size: 8.5}, maxRotation: 0, autoSkipPadding: 8}},
          y: {beginAtZero: true, grid: {color: t.linea}, ticks: {color: t.suave, font: {size: 8.5}, callback: v => corto(v)}},
        },
      },
    });
  }

  function graficoAcumulado() {
    const {fechas, acumulado} = serieDiaria();
    const t = tema();
    pintar('dl-chart-acumulado', {
      type: 'line',
      data: {
        labels: fechas.map(f => f.slice(8)),
        datasets: [{
          label: 'Acumulado', data: acumulado, borderColor: '#7c5cd6',
          backgroundColor: ctx => {
            const area = ctx.chart?.chartArea, c = ctx.chart?.ctx;
            if (!area || !c) return 'rgba(124,92,214,.10)';
            const g = c.createLinearGradient(0, area.top, 0, area.bottom);
            g.addColorStop(0, 'rgba(124,92,214,.24)'); g.addColorStop(1, 'rgba(124,92,214,.01)');
            return g;
          },
          fill: true, borderWidth: 2, tension: .28, pointRadius: 0, pointHoverRadius: 4, pointHitRadius: 10,
        }],
      },
      options: {
        plugins: {legend: {display: false}, tooltip: {callbacks: {
          label: ctx => `Acumulado: ${soles(ctx.raw)}`,
        }}},
        scales: {
          x: {grid: {display: false}, ticks: {color: t.suave, font: {size: 8.5}, maxRotation: 0, autoSkip: true, maxTicksLimit: 6}},
          y: {beginAtZero: true, grid: {color: t.linea}, ticks: {color: t.suave, font: {size: 8.5}, callback: v => corto(v)}},
        },
      },
    });
  }

  function graficoProyectos() {
    const clientes = G.por_cliente || [];
    const total = clientes.reduce((s, c) => s + num(c.monto), 0);
    pintar('dl-chart-proyectos', {
      type: 'bar',
      data: {
        labels: clientes.map(c => c.nombre),
        datasets: [{
          label: 'Monto', data: clientes.map(c => num(c.monto)),
          backgroundColor: clientes.map((c, i) => colorCliente(c.nombre, i)),
          borderRadius: 5, maxBarThickness: 34,
        }],
      },
      options: {
        plugins: {
          legend: {display: false},
          dlEtiquetas: {valor: v => `${soles(v)} · ${total ? Math.round(v / total * 1000) / 10 : 0} %`},
          tooltip: {callbacks: {label: ctx => {
            const c = clientes[ctx.dataIndex] || {};
            return `${soles(ctx.raw)} · ${c.n || 0} ${c.n === 1 ? 'caso' : 'casos'}`;
          }}},
        },
        scales: {
          x: {grid: {display: false}, ticks: {color: tema().suave, font: {size: 9, weight: '700'}}},
          y: {beginAtZero: true, ticks: {color: tema().suave, font: {size: 8.5}, callback: v => corto(v)}},
        },
      },
    });
  }

  function graficoDonut(id, filas, colores, titulo) {
    const total = filas.reduce((s, e) => s + num(e.monto), 0);
    pintar(id, {
      type: 'doughnut',
      data: {
        labels: filas.map(e => e.nombre),
        datasets: [{data: filas.map(e => num(e.monto)),
          backgroundColor: filas.map((_, i) => colores[i % colores.length]),
          borderColor: 'rgba(0,0,0,0)', borderWidth: 0, spacing: 2, hoverOffset: 5}],
      },
      options: {
        cutout: '64%',
        layout: {padding: 2},
        plugins: {
          legend: {position: 'bottom', align: 'start', labels: {color: tema().suave, boxWidth: 7, boxHeight: 7, boxPadding: 2, padding: 4, font: {size: 8.5}, usePointStyle: true}},
          dlCentro: {total, titulo: titulo || 'Total'},
          tooltip: {callbacks: {label: ctx => `${ctx.label}: ${soles(ctx.raw)} (${total ? Math.round(ctx.raw / total * 1000) / 10 : 0} %)`}},
        },
        scales: {x: {display: false}, y: {display: false}},
      },
    });
  }

  function graficoEtapas() {
    const orden = ['pendiente', 'tramite', 'listo'];
    const por = new Map((G.etapas || []).map(e => [e.clave, e]));
    const filas = orden.map(c => por.get(c)).filter(Boolean);
    graficoDonut('dl-chart-etapas', filas, filas.map(f => ETAPA[f.clave]?.color || '#64748b'), 'Total');
  }

  function graficoEstados() {
    let filas = [...(G.por_estado || [])].sort((a, b) => num(b.monto) - num(a.monto));
    if (filas.length > 5) {
      const resto = filas.slice(4);
      filas = [...filas.slice(0, 4), {
        nombre: 'Otros', n: resto.reduce((s, x) => s + x.n, 0),
        monto: resto.reduce((s, x) => s + num(x.monto), 0),
      }];
    }
    graficoDonut('dl-chart-estados', filas, PALETA, 'Total');
  }

  function graficoBarras(id, filas, opciones = {}) {
    let lista = [...(filas || [])].filter(x => num(x.monto) > 0 || opciones.incluirCero);
    if (opciones.tope && lista.length > opciones.tope + 1) {
      const resto = lista.slice(opciones.tope);
      lista = [...lista.slice(0, opciones.tope), {
        nombre: 'Otros', n: resto.reduce((s, x) => s + x.n, 0),
        monto: resto.reduce((s, x) => s + num(x.monto), 0),
      }];
    }
    pintar(id, {
      type: 'bar',
      data: {
        labels: lista.map(x => recorta(opciones.recorte ? opciones.recorte(x.nombre) : x.nombre)),
        datasets: [{
          label: opciones.label || 'Monto', data: lista.map(x => num(x.monto)),
          backgroundColor: lista.map((_, i) => PALETA[i % PALETA.length]),
          borderRadius: 4, maxBarThickness: 13,
        }],
      },
      options: {
        indexAxis: 'y',
        plugins: {
          legend: {display: false},
          dlEtiquetas: {valor: v => soles(v)},
          tooltip: {callbacks: {label: ctx => soles(ctx.raw)}},
        },
        scales: {
          x: {grid: {color: tema().linea}, ticks: {color: tema().suave, font: {size: 8.5}, callback: v => corto(v)}},
          y: {grid: {display: false}, ticks: {color: tema().suave, font: {size: 8.5}}},
        },
      },
    });
  }

  function pintarTodo() {
    graficoDias();
    graficoEtapas();
    graficoEstados();
    graficoProyectos();
    graficoBarras('dl-chart-casuistica', G.por_casuistica || [], {tope: 4, label: 'Monto', recorte: t => recorta(t, 16)});
    graficoBarras('dl-chart-subtipo', G.por_subtipo || [], {tope: 4, label: 'Monto', recorte: t => recorta(t, 16)});
    graficoAcumulado();
  }

  pintarTodo();
  new MutationObserver(() => pintarTodo()).observe(document.body, {attributes: true, attributeFilter: ['class']});
})();
