/* Liquidaciones: tablero con historia y gráficos (Chart.js).
   Los datos vienen del servidor ya filtrados por mes, cliente, casuística, subtipo, estado y etapa. */
(function () {
  'use strict';
  const nodo = document.getElementById('dl-datos');
  if (!nodo || !window.Chart) return;
  const D = JSON.parse(nodo.textContent || '{}');
  const G = D;
  const DIARIO = D.diario || {};
  const charts = {};
  const OPC = {};
  const COLOR = {
    CLARO: '#e34948', ENTEL: '#2a78d6', INTEGRATEL: '#14a3a3', PEXT: '#6250d6',
  };
  const PALETA = ['#2a78d6', '#14a3a3', '#e34948', '#eb6834', '#6250d6', '#0e7490', '#a55813', '#64748b'];
  const ETAPA = {
    pendiente: {nombre: 'Falta preparar', color: '#f59e0b'},
    tramite: {nombre: 'En trámite de cobro', color: '#2a78d6'},
    listo: {nombre: 'Listo para presentar', color: '#1baf7a'},
  };
  const $ = id => document.getElementById(id);
  const num = v => Number(v || 0);
  const soles = v => 'S/ ' + num(v).toLocaleString('es-PE', {minimumFractionDigits: 2, maximumFractionDigits: 2});
  const corto = v => {
    const n = Math.abs(num(v));
    if (n >= 1000) return (num(v) / 1000).toLocaleString('es-PE', {maximumFractionDigits: n >= 100000 ? 0 : 1}) + ' k';
    return Math.round(num(v)).toLocaleString('es-PE');
  };
  const recorta = (t, n = 26) => String(t || '').length > n ? String(t).slice(0, n - 1) + '…' : String(t || '');
  const tema = () => {
    const s = getComputedStyle(document.body);
    return {
      texto: s.getPropertyValue('--ios-label').trim() || '#16253b',
      suave: s.getPropertyValue('--ios-secondary').trim() || '#6b7280',
      linea: 'rgba(137,135,129,.16)',
    };
  };
  const colorCliente = (nombre, i) => COLOR[String(nombre || '').toUpperCase()] || PALETA[i % PALETA.length];

  // Escribe el total encima o al costado de cada barra (se ve sin pasar el mouse).
  const etiquetas = {
    id: 'dlEtiquetas',
    afterDatasetsDraw(ch) {
      const op = OPC[ch.canvas.id]?.etiquetas || {};
      if (!op.valor && !op.total) return;
      const t = tema(), c = ch.ctx, horizontal = ch.options.indexAxis === 'y';
      const visibles = ch.data.datasets.map((_, i) => i).filter(i => !ch.getDatasetMeta(i).hidden);
      c.save();
      c.font = '600 10.5px system-ui, sans-serif';
      c.fillStyle = t.texto;
      if (op.total) {
        ch.data.labels.forEach((_, j) => {
          const total = visibles.reduce((s, i) => s + num(ch.data.datasets[i].data[j]), 0);
          if (!total) return;
          const ultimo = [...visibles].reverse().find(i => num(ch.data.datasets[i].data[j]));
          const b = ch.getDatasetMeta(ultimo)?.data?.[j];
          if (!b) return;
          if (horizontal) {
            c.textAlign = 'left'; c.textBaseline = 'middle';
            c.fillText(op.total(total, j), b.x + 6, b.y);
          } else {
            c.textAlign = 'center'; c.textBaseline = 'bottom';
            c.fillText(op.total(total, j), b.x, b.y - 4);
          }
        });
      }
      if (op.valor) {
        visibles.forEach(i => {
          ch.getDatasetMeta(i).data.forEach((b, j) => {
            const v = num(ch.data.datasets[i].data[j]);
            if (!v) return;
            c.fillStyle = op.color ? op.color(v) : t.texto;
            c.textAlign = 'left'; c.textBaseline = 'middle';
            c.fillText(op.valor(v, j), b.x + 6, b.y);
          });
        });
      }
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
      c.fillStyle = t.suave; c.font = '600 11px system-ui, sans-serif';
      c.fillText(opts.titulo || 'Total', (a.left + a.right) / 2, (a.top + a.bottom) / 2 - 9);
      c.fillStyle = t.texto; c.font = '700 15px system-ui, sans-serif';
      c.fillText(soles(opts.total), (a.left + a.right) / 2, (a.top + a.bottom) / 2 + 10);
      c.restore();
    },
  };

  function pintar(id, config, plugins = []) {
    if (!$(id)) return;
    charts[id]?.destroy();
    const t = tema();
    const horizontal = config.options?.indexAxis === 'y';
    const base = {
      responsive: true, maintainAspectRatio: false, animation: false,
      layout: {padding: {top: 10, right: horizontal ? 92 : 14, left: 4}},
      plugins: {
        legend: {position: 'top', align: 'start',
          labels: {color: t.suave, boxWidth: 10, boxHeight: 10, font: {size: 11}, usePointStyle: true}},
        tooltip: {
          callbacks: {
            label: ctx => (ctx.dataset.label ? ctx.dataset.label + ': ' : '') + soles(ctx.parsed.y ?? ctx.parsed.x ?? ctx.raw),
          },
        },
      },
      scales: {
        x: {stacked: config.type === 'bar', grid: {display: horizontal, color: t.linea},
          ticks: {color: t.suave, font: {size: 10.5}, callback: horizontal ? v => corto(v) : undefined}},
        y: {stacked: config.type === 'bar', beginAtZero: true, grid: {display: !horizontal, color: t.linea},
          ticks: {color: t.suave, font: {size: 10.5}, callback: horizontal ? undefined : v => corto(v)}},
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

  function graficoDias() {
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
    const t = tema();
    pintar('dl-chart-dias', {
      type: 'line',
      data: {
        labels: fechas.map(f => f.slice(8)),
        datasets: [
          {label: 'Monto del día', data: montos, borderColor: '#2a78d6', backgroundColor: 'rgba(42,120,214,.14)',
            fill: true, borderWidth: 2.4, tension: .32, pointRadius: 2.2, pointHoverRadius: 4, yAxisID: 'y'},
          {label: 'Acumulado del mes', data: acumulado, borderColor: '#6250d6', borderDash: [5, 4],
            borderWidth: 1.8, tension: .25, pointRadius: 0, fill: false, yAxisID: 'y1'},
        ],
      },
      options: {
        interaction: {mode: 'index', intersect: false},
        plugins: {
          tooltip: {callbacks: {
            title: items => {
              const f = fechas[items[0]?.dataIndex] || '';
              return f ? `${f.slice(8, 10)}/${f.slice(5, 7)}/${f.slice(0, 4)}` : '';
            },
            label: ctx => {
              const i = ctx.dataIndex;
              if (ctx.datasetIndex === 0) return `Monto del día: ${soles(ctx.raw)} · ${conteos[i]} ${conteos[i] === 1 ? 'caso' : 'casos'}`;
              return `Acumulado: ${soles(ctx.raw)}`;
            },
          }},
        },
        scales: {
          x: {grid: {display: false}, ticks: {color: t.suave, font: {size: 10.5}, maxRotation: 0, autoSkipPadding: 6}},
          y: {beginAtZero: true, grid: {color: t.linea}, ticks: {color: t.suave, callback: v => corto(v)}},
          y1: {position: 'right', beginAtZero: true, grid: {display: false},
            ticks: {color: t.suave, callback: v => corto(v)}},
        },
      },
    });
  }

  function graficoClientes() {
    const clientes = G.por_cliente || [];
    const orden = ['pendiente', 'tramite', 'listo'];
    const datasets = orden.map(clave => ({
      label: ETAPA[clave].nombre,
      backgroundColor: ETAPA[clave].color,
      borderRadius: 3,
      maxBarThickness: 28,
      data: clientes.map(c => num(c.etapas?.[clave]?.monto)),
    })).filter(ds => ds.data.some(Boolean));
    pintar('dl-chart-clientes', {
      type: 'bar',
      data: {labels: clientes.map(c => c.nombre), datasets},
      options: {
        indexAxis: 'y',
        plugins: {dlEtiquetas: {total: total => soles(total)},
          tooltip: {callbacks: {label: ctx => `${ctx.dataset.label}: ${soles(ctx.raw)}`}}},
        scales: {x: {stacked: true, ticks: {callback: v => corto(v)}}, y: {stacked: true, grid: {display: false}}},
      },
    }, []);
  }

  function graficoEtapas() {
    const etapas = G.etapas || [];
    const total = etapas.reduce((s, e) => s + num(e.monto), 0);
    pintar('dl-chart-etapas', {
      type: 'doughnut',
      data: {
        labels: etapas.map(e => e.nombre),
        datasets: [{data: etapas.map(e => num(e.monto)),
          backgroundColor: etapas.map(e => ETAPA[e.clave]?.color || '#64748b'),
          borderColor: 'rgba(0,0,0,0)', borderWidth: 2, hoverOffset: 5}],
      },
      options: {
        cutout: '64%',
        layout: {padding: 12},
        plugins: {
          legend: {position: 'bottom', align: 'start', labels: {color: tema().suave, boxWidth: 10, boxHeight: 10, font: {size: 11}, usePointStyle: true}},
          dlCentro: {total, titulo: 'Total liquidado'},
          tooltip: {callbacks: {label: ctx => `${ctx.label}: ${soles(ctx.raw)} (${total ? Math.round(ctx.raw / total * 1000) / 10 : 0} %)`}},
        },
        scales: {x: {display: false}, y: {display: false}},
      },
    }, []);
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
    const colores = opciones.color ? lista.map((_, i) => opciones.color(i)) : PALETA;
    pintar(id, {
      type: 'bar',
      data: {
        labels: lista.map(x => recorta(opciones.recorte ? opciones.recorte(x.nombre) : x.nombre)),
        datasets: [{
          label: opciones.label || 'Monto', data: lista.map(x => num(x.monto)),
          backgroundColor: lista.map((_, i) => colores[i % colores.length]),
          borderRadius: 4, maxBarThickness: 22,
        }],
      },
      options: {
        indexAxis: 'y',
        plugins: {
          legend: {display: false},
          dlEtiquetas: {valor: v => soles(v)},
          tooltip: {callbacks: {label: ctx => soles(ctx.raw)}},
        },
        scales: {x: {grid: {color: tema().linea}, ticks: {callback: v => corto(v)}}, y: {grid: {display: false}}},
      },
    }, []);
  }

  function graficoEstados() {
    const filas = [...(G.por_estado || [])].sort((a, b) => num(b.monto) - num(a.monto));
    graficoBarras('dl-chart-estados', filas, {label: 'Monto', recorte: t => recorta(t, 22)});
  }

  function graficoFaltantes() {
    const filas = [...(G.motivos || [])].filter(x => x.n > 0).slice(0, 10);
    pintar('dl-chart-faltantes', {
      type: 'bar',
      data: {
        labels: filas.map(x => recorta(x.nombre, 32)),
        datasets: [{
          label: 'Casos', data: filas.map(x => x.n),
          backgroundColor: '#f59e0b', borderRadius: 4, maxBarThickness: 18,
        }],
      },
      options: {
        indexAxis: 'y',
        plugins: {
          legend: {display: false},
          dlEtiquetas: {valor: v => `${v} ${v === 1 ? 'caso' : 'casos'}`},
          tooltip: {callbacks: {label: ctx => `${ctx.raw} ${ctx.raw === 1 ? 'caso' : 'casos'}`}},
        },
        scales: {x: {beginAtZero: true, ticks: {precision: 0}}, y: {grid: {display: false}}},
      },
    }, []);
  }

  function pintarTodo() {
    graficoDias();
    graficoClientes();
    graficoEtapas();
    graficoBarras('dl-chart-casuistica', G.por_casuistica || [], {tope: 8, label: 'Monto', recorte: t => recorta(t, 24)});
    graficoEstados();
    graficoFaltantes();
  }

  pintarTodo();
  const boton = document.getElementById('btn-tema');
  new MutationObserver(() => pintarTodo()).observe(document.body, {attributes: true, attributeFilter: ['class']});
})();
