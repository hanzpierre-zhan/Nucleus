/* Control CJ: registro manual de ingresos y egresos de dinero. */
(function () {
  'use strict';
  const $ = id => document.getElementById(id);
  const app = $('cj-app');
  if (!app) return;
  const CFG = JSON.parse($('cj-config')?.textContent || '{}');
  const PUEDE = !!CFG.editar;
  let movimientos = [];
  let tab = 'todos';
  let buscar = '';
  let filtros = {};
  let editando = null;

  const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const num = n => Number(n || 0).toLocaleString('es-PE', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
  const soles = n => 'S/ ' + num(n);
  const fechaCorta = iso => {
    const m = String(iso || '').match(/^(\d{4})-(\d{2})-(\d{2})/);
    return m ? `${m[3]}/${m[2]}/${m[1]}` : (iso || '—');
  };
  const hoy = () => {
    const d = new Date();
    return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
  };
  let toastTimer = null;
  function avisar(texto) {
    const t = $('cj-toast');
    t.textContent = texto;
    t.hidden = false;
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => { t.hidden = true; }, 2400);
  }
  const headers = () => ({ 'Content-Type': 'application/json', 'X-CSRF-Token': CFG.csrf || '' });

  function visibles() {
    const q = buscar.trim().toLowerCase();
    return movimientos.filter(m => {
      if (tab !== 'todos' && m.tipo !== tab) return false;
      if (q) {
        const texto = `${m.concepto} ${m.categoria} ${m.proyecto} ${m.responsable} ${m.comprobante} ${m.observacion} ${m.medio_pago}`.toLowerCase();
        if (!texto.includes(q)) return false;
      }
      for (const [col, valor] of Object.entries(filtros)) {
        const v = String(valor || '').trim().toLowerCase();
        if (!v) continue;
        if (col === 'fecha') {
          if (!String(m.fecha || '').startsWith(v)) return false;
        } else if (col === 'monto') {
          if (!soles(m.monto).toLowerCase().includes(v)) return false;
        } else if (['tipo', 'categoria', 'proyecto', 'medio_pago'].includes(col)) {
          if (String(m[col] || '').toLowerCase() !== v) return false;
        } else if (!String(m[col] || '').toLowerCase().includes(v)) return false;
      }
      return true;
    });
  }

  function renderResumen(filas) {
    const ingresos = filas.filter(m => m.tipo === 'Ingreso').reduce((s, m) => s + Number(m.monto || 0), 0);
    const egresos = filas.filter(m => m.tipo === 'Egreso').reduce((s, m) => s + Number(m.monto || 0), 0);
    const saldo = ingresos - egresos;
    $('cj-saldo').textContent = soles(saldo);
    $('cj-saldo').classList.toggle('cj-rojo', saldo < 0);
    $('cj-ingresos').textContent = soles(ingresos);
    $('cj-egresos').textContent = soles(egresos);
    $('cj-count').textContent = `${filas.length.toLocaleString('es-PE')} / ${movimientos.length.toLocaleString('es-PE')}`;
    $('cj-tab-ingresos').textContent = movimientos.filter(m => m.tipo === 'Ingreso').length;
    $('cj-tab-egresos').textContent = movimientos.filter(m => m.tipo === 'Egreso').length;
  }

  function renderTabla() {
    const filas = visibles();
    renderResumen(filas);
    const hayFiltros = !!(buscar.trim() || Object.values(filtros).some(v => String(v || '').trim()));
    $('cj-limpiar').hidden = !hayFiltros;
    const cuerpo = $('cj-cuerpo');
    const cols = PUEDE ? 11 : 10;
    if (!filas.length) {
      const vacio = movimientos.length
        ? 'No hay movimientos con estos filtros.'
        : 'Sin movimientos registrados. Registra el primer ingreso o egreso de dinero.';
      cuerpo.innerHTML = `<tr><td colspan="${cols}" class="cj-vacio">${vacio}</td></tr>`;
      return;
    }
    cuerpo.innerHTML = filas.map(m => {
      const ingreso = m.tipo === 'Ingreso';
      const acciones = PUEDE ? `<td><div class="cj-acciones-celda">
          <button type="button" class="cj-icono-btn" data-editar="${m.id}" title="Editar" aria-label="Editar movimiento"><i class="fa-solid fa-pencil" aria-hidden="true"></i></button>
          <button type="button" class="cj-icono-btn cj-peligro" data-eliminar="${m.id}" title="Eliminar" aria-label="Eliminar movimiento"><i class="fa-solid fa-trash-can" aria-hidden="true"></i></button>
        </div></td>` : '';
      return `<tr>
        ${acciones}
        <td>${esc(fechaCorta(m.fecha))}</td>
        <td><span class="cj-chip ${ingreso ? 'cj-chip-ingreso' : 'cj-chip-egreso'}">${esc(m.tipo)}</span></td>
        <td><span class="cj-truncar" title="${esc(m.concepto)}">${esc(m.concepto || '—')}</span></td>
        <td><span class="cj-truncar cj-corto" title="${esc(m.categoria)}">${esc(m.categoria || '—')}</span></td>
        <td><span class="cj-proyecto">${esc(m.proyecto || 'General')}</span></td>
        <td><span class="cj-truncar cj-corto" title="${esc(m.medio_pago)}">${esc(m.medio_pago || '—')}</span></td>
        <td><span class="cj-truncar cj-corto" title="${esc(m.responsable)}">${esc(m.responsable || '—')}</span></td>
        <td><span class="cj-codigo" title="${esc(m.comprobante)}">${esc(m.comprobante || '—')}</span></td>
        <td class="cj-der"><span class="cj-monto ${ingreso ? 'cj-monto-ingreso' : 'cj-monto-egreso'}">${ingreso ? '+' : '−'} ${soles(m.monto)}</span></td>
        <td><span class="cj-truncar" title="${esc(m.observacion)}">${esc(m.observacion || '—')}</span></td>
      </tr>`;
    }).join('');
  }

  function cargar() {
    return fetch('/api/control-cj', { headers: { Accept: 'application/json' } })
      .then(r => r.ok ? r.json() : Promise.reject(new Error('No se pudieron cargar los movimientos.')))
      .then(data => { movimientos = data.movimientos || []; renderTabla(); })
      .catch(err => { $('cj-cuerpo').innerHTML = `<tr><td colspan="${PUEDE ? 11 : 10}" class="cj-vacio">${esc(err.message)}</td></tr>`; });
  }

  // ── Diálogo de alta/edición ──
  const dialogo = $('cj-dialogo');
  function pintarTipos(tipo) {
    $('cj-tipo').value = tipo;
    dialogo.querySelectorAll('.cj-tipo').forEach(b => b.classList.toggle('activo', b.dataset.tipo === tipo));
    const select = $('cj-categoria');
    const actual = select.value;
    const opciones = (CFG.categorias || {})[tipo] || [];
    select.innerHTML = opciones.map(c => `<option value="${esc(c)}">${esc(c)}</option>`).join('');
    if (opciones.includes(actual)) select.value = actual;
  }
  function abrirDialogo(mov) {
    editando = mov || null;
    $('cj-dialogo-titulo').textContent = mov ? 'Editar movimiento' : 'Nuevo movimiento';
    $('cj-guardar').textContent = mov ? 'Guardar cambios' : 'Registrar movimiento';
    $('cj-fecha').value = mov ? (mov.fecha || hoy()) : hoy();
    $('cj-monto').value = mov ? Number(mov.monto || 0) : '';
    pintarTipos(mov ? mov.tipo : 'Egreso');
    $('cj-categoria').value = mov ? (mov.categoria || '') : ((CFG.categorias || {}).Egreso?.[0] || '');
    $('cj-concepto').value = mov ? (mov.concepto || '') : '';
    $('cj-proyecto').value = mov ? (mov.proyecto || 'General') : 'General';
    $('cj-responsable').value = mov ? (mov.responsable || '') : '';
    $('cj-medio-pago').value = mov ? (mov.medio_pago || 'Efectivo') : 'Efectivo';
    $('cj-comprobante').value = mov ? (mov.comprobante || '') : '';
    $('cj-observacion').value = mov ? (mov.observacion || '') : '';
    $('cj-error').hidden = true;
    $('cj-error').textContent = '';
    if (typeof dialogo.showModal === 'function') dialogo.showModal(); else dialogo.setAttribute('open', '');
    setTimeout(() => $('cj-concepto').focus(), 40);
  }
  function cerrarDialogo() {
    if (typeof dialogo.close === 'function') dialogo.close(); else dialogo.removeAttribute('open');
    editando = null;
  }
  function error(texto) {
    const p = $('cj-error');
    p.textContent = texto;
    p.hidden = !texto;
  }
  async function guardar(ev) {
    ev.preventDefault();
    error('');
    const concepto = $('cj-concepto').value.trim();
    const monto = Number(String($('cj-monto').value || '').replace(',', '.'));
    if (!$('cj-fecha').value) return error('Indica la fecha del movimiento.');
    if (!concepto) return error('Escribe el concepto o descripción.');
    if (!(monto > 0)) return error('Ingresa un monto mayor a cero.');
    const payload = {
      id: editando?.id, fecha: $('cj-fecha').value, tipo: $('cj-tipo').value, concepto,
      categoria: $('cj-categoria').value, proyecto: $('cj-proyecto').value,
      responsable: $('cj-responsable').value.trim(), medio_pago: $('cj-medio-pago').value,
      comprobante: $('cj-comprobante').value.trim(), monto, observacion: $('cj-observacion').value.trim(),
    };
    const boton = $('cj-guardar');
    const eraEdicion = !!editando;
    boton.disabled = true;
    try {
      const r = await fetch('/api/control-cj/guardar', { method: 'POST', headers: headers(), body: JSON.stringify(payload) });
      const data = await r.json().catch(() => ({}));
      if (!r.ok) throw new Error(data.error || 'No se pudo guardar el movimiento.');
      const guardado = data.movimiento;
      if (editando) movimientos = movimientos.map(m => m.id === guardado.id ? guardado : m);
      else movimientos = [guardado, ...movimientos];
      cerrarDialogo();
      renderTabla();
      avisar(eraEdicion ? 'Movimiento actualizado.' : 'Movimiento registrado.');
    } catch (err) {
      error(err.message);
    } finally {
      boton.disabled = false;
    }
  }
  async function eliminar(id) {
    const mov = movimientos.find(m => m.id === id);
    if (!mov) return;
    if (!window.confirm(`¿Eliminar ${mov.tipo.toLowerCase()} de ${soles(mov.monto)} — «${mov.concepto}»?`)) return;
    try {
      const r = await fetch(`/api/control-cj/${id}/eliminar`, { method: 'POST', headers: headers() });
      const data = await r.json().catch(() => ({}));
      if (!r.ok) throw new Error(data.error || 'No se pudo eliminar.');
      movimientos = movimientos.filter(m => m.id !== id);
      renderTabla();
      avisar('Movimiento eliminado.');
    } catch (err) { avisar(err.message); }
  }

  function exportar() {
    const filas = visibles();
    const cab = ['Fecha', 'Tipo', 'Concepto', 'Categoría', 'Proyecto', 'Medio de pago', 'Responsable', 'Comprobante', 'Monto', 'Observación'];
    const escCsv = v => `"${String(v ?? '').replace(/"/g, '""')}"`;
    const lineas = [cab.map(escCsv).join(',')].concat(filas.map(m => [
      m.fecha, m.tipo, m.concepto, m.categoria, m.proyecto, m.medio_pago, m.responsable, m.comprobante,
      Number(m.monto || 0).toFixed(2), m.observacion,
    ].map(escCsv).join(',')));
    const blob = new Blob(['\ufeff' + lineas.join('\r\n')], { type: 'text/csv;charset=utf-8;' });
    const a = document.createElement('a');
    a.href = URL.createObjectURL(blob);
    a.download = 'control-cj.csv';
    document.body.append(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(a.href), 1000);
  }

  // ── Eventos ──
  $('cj-buscar').addEventListener('input', e => { buscar = e.target.value; renderTabla(); });
  app.querySelectorAll('.cj-tab').forEach(b => b.addEventListener('click', () => {
    tab = b.dataset.tab;
    app.querySelectorAll('.cj-tab').forEach(x => x.classList.toggle('activa', x === b));
    renderTabla();
  }));
  app.querySelectorAll('.cj-filtros [data-col]').forEach(el => {
    const evento = el.tagName === 'SELECT' || el.type === 'month' ? 'change' : 'input';
    el.addEventListener(evento, () => { filtros[el.dataset.col] = el.value; renderTabla(); });
  });
  $('cj-limpiar').addEventListener('click', () => {
    buscar = ''; filtros = {};
    $('cj-buscar').value = '';
    app.querySelectorAll('.cj-filtros [data-col]').forEach(el => { el.value = ''; });
    renderTabla();
  });
  $('cj-exportar').addEventListener('click', exportar);
  $('cj-nuevo')?.addEventListener('click', () => abrirDialogo(null));
  $('cj-cancelar').addEventListener('click', cerrarDialogo);
  $('cj-cerrar').addEventListener('click', cerrarDialogo);
  dialogo.addEventListener('click', ev => { if (ev.target === dialogo) cerrarDialogo(); });
  dialogo.querySelectorAll('.cj-tipo').forEach(b => b.addEventListener('click', () => pintarTipos(b.dataset.tipo)));
  $('cj-form').addEventListener('submit', guardar);
  $('cj-cuerpo').addEventListener('click', ev => {
    const editar = ev.target.closest('button[data-editar]');
    if (editar) { const mov = movimientos.find(m => String(m.id) === editar.dataset.editar); if (mov) abrirDialogo(mov); return; }
    const eliminarBtn = ev.target.closest('button[data-eliminar]');
    if (eliminarBtn) eliminar(Number(eliminarBtn.dataset.eliminar));
  });

  cargar();
})();
