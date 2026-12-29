/* Gráficos de los dashboards por módulo. */
(() => {
  'use strict';
  const raiz = document.getElementById('md-datos');
  if (!raiz || !window.Chart) return;
  let datos;
  try { datos = JSON.parse(raiz.textContent || '{}'); } catch (_) { return; }
  const estilos = getComputedStyle(document.body);
  const valorCss = (nombre, respaldo) => (estilos.getPropertyValue(nombre) || '').trim() || respaldo;
  const colorTexto = valorCss('--ios-label', '#0f172a');
  const colorSuave = valorCss('--ios-secondary', '#64748b');
  const colorTarjeta = valorCss('--ios-card-bg', '#ffffff');
  const colorGrilla = 'rgba(148, 163, 184, .18)';
  Chart.defaults.font.family = estilos.fontFamily || 'system-ui, -apple-system, sans-serif';
  Chart.defaults.font.size = 11;
  Chart.defaults.color = colorSuave;

  const compacto = (n) => {
    const valor = Number(n) || 0;
    const abs = Math.abs(valor);
    if (abs >= 1000000) return (valor / 1000000).toLocaleString('es-PE', {maximumFractionDigits: 1}) + 'M';
    if (abs >= 1000) return (valor / 1000).toLocaleString('es-PE', {maximumFractionDigits: 0}) + 'k';
    return valor.toLocaleString('es-PE', {maximumFractionDigits: 1});
  };

  const tooltip = (items) => ({
    backgroundColor: 'rgba(15, 23, 42, .94)',
    padding: 10,
    cornerRadius: 8,
    titleFont: {size: 11, weight: '700'},
    bodyFont: {size: 11},
    displayColors: true,
    callbacks: {
      label: (ctx) => {
        const item = items[ctx.dataIndex] || {};
        return ` ${item.label || ctx.label}: ${item.texto || item.valor || ctx.raw}`;
      },
    },
  });

  document.querySelectorAll('canvas[data-md-bloque]').forEach((canvas) => {
    const bloque = (datos.bloques || [])[Number(canvas.dataset.mdBloque)];
    if (!bloque) return;
    const items = bloque.items || [];
    if (!items.length) return;
    if (bloque.tipo === 'dona') {
      new Chart(canvas, {
        type: 'doughnut',
        data: {
          labels: items.map((i) => i.label),
          datasets: [{
            data: items.map((i) => i.valor),
            backgroundColor: items.map((i) => i.color),
            borderColor: colorTarjeta,
            borderWidth: 2,
            hoverOffset: 5,
          }],
        },
        options: {
          responsive: true,
          maintainAspectRatio: false,
          cutout: '74%',
          plugins: {legend: {display: false}, tooltip: tooltip(items)},
        },
      });
      return;
    }
    const alto = Math.max(170, Math.min(330, items.length * 36 + 34));
    const caja = canvas.parentElement;
    if (caja) caja.style.height = alto + 'px';
    new Chart(canvas, {
      type: 'bar',
      data: {
        labels: items.map((i) => i.label),
        datasets: [{
          data: items.map((i) => i.valor),
          backgroundColor: items.map((i) => i.color),
          borderRadius: 6,
          borderSkipped: false,
          barThickness: 14,
          maxBarThickness: 18,
        }],
      },
      options: {
        indexAxis: 'y',
        responsive: true,
        maintainAspectRatio: false,
        layout: {padding: {right: 8}},
        scales: {
          x: {
            beginAtZero: true,
            grid: {color: colorGrilla, drawBorder: false},
            border: {display: false},
            ticks: {callback: (v) => compacto(v), maxTicksLimit: 5},
          },
          y: {
            grid: {display: false},
            border: {display: false},
            ticks: {color: colorTexto, font: {weight: '600', size: 11}, autoSkip: false},
          },
        },
        plugins: {legend: {display: false}, tooltip: tooltip(items)},
      },
    });
  });
})();
