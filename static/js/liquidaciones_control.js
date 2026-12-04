/* Liquidaciones · Vista Control (Excel). Primera versión paralela, solo lectura. */
(() => {
  'use strict';
  const $ = id => document.getElementById(id);
  const el = (tag, cls, texto) => { const n = document.createElement(tag); if (cls) n.className = cls; if (texto !== undefined) n.textContent = texto; return n; };
  const plano = t => String(t ?? '').normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase();
  const dinero = v => (v === '' || v == null) ? '—' : 'S/ ' + Number(v).toLocaleString('es-PE', {minimumFractionDigits: 2, maximumFractionDigits: 2});
  const crudo = v => (v === '' || v == null) ? '—' : String(v);

  // Campos de control con las etiquetas de Nucleus.
  const COLUMNAS = [
    {k: 'expense', t: 'N.º Expense'},
    {k: 'anexo', t: 'Código AJB/EJB'},
    {k: 'po', t: 'N.º OC'},
    {k: 'cooperador', t: 'Contrata'},
    {k: 'gestor_hw', t: 'Cliente'},
    {k: 'site_id', t: 'Código de site'},
    {k: 'site', t: 'Nombre del site'},
    {k: 'fm_office', t: 'FM Office'},
    {k: 'region', t: 'Región'},
    {k: 'tipo', t: 'Tipo'},
    {k: 'subtipo', t: 'Subtipo'},
    {k: 'descripcion', t: 'Descripción'},
    {k: 'fecha_ejecucion', t: 'Fecha de ejecución'},
    {k: 'periodo', t: 'Período de ejecución'},
    {k: 'condicion', t: 'Tipo de gasto'},
    {k: 'lpus', t: 'LPUs Asociadas'},
    {k: 'facturas_asociadas', t: 'Facturas asociadas'},
    {k: 'costo_facturas', t: 'Costo facturas', money: true},
    {k: 'valor_faltante', t: 'Valor faltante', money: true},
    {k: 'facturas', t: 'Subtotal sin FEE', money: true},
    {k: 'fee', t: 'Fee', money: true},
    {k: 'total_fee', t: 'Subtotal + FEE', money: true},
    {k: 'reporte_fotografico', t: 'Reporte fotográfico'},
    {k: 'comprobante', t: 'Comprobante'},
    {k: 'cotizacion', t: 'Cotización'},
    {k: 'correo_ppto', t: 'Correo de validación del cliente'},
    {k: 'correo_reporte', t: 'Correo de validación del reporte'},
    {k: 'documentacion', t: 'Documentación'},
    {k: 'status', t: 'Estado de liquidación'},
    {k: 'cliente', t: 'Proyecto'},
    {k: 'repositorio', t: 'Repositorio'},
    {k: 'mes', t: 'Mes de cierre'},
    {k: 'ultimo_cambio_por', t: 'Último cambio por'},
    {k: 'ultimo_cambio', t: 'Último cambio'},
    {k: 'creado_por', t: 'Creado por'},
    {k: 'fecha_creacion', t: 'Fecha de creación'},
    {k: 'ticket', t: 'Número de ticket'},
    {k: 'presupuesto', t: 'N.º de cotización'},
    {k: 'correo_asunto', t: 'Nombre del correo adjunto'},
    {k: 'documentador', t: 'Documentador Responsable'},
    {k: 'observaciones', t: 'Observaciones'},
    {k: 'estado_correo', t: 'Estado de correo de validación'},
    {k: 'tipo_atencion', t: 'Tipo de atención'},
    {k: 'numero_factura', t: 'N.º factura del proveedor'},
  ];

  const seleccionadas = new Set(COLUMNAS.map(col => col.k));
  let registros = [];
  const busquedas = new Map();
  const filtros = new Map();
  const filtro = $('lqc-filtro');
  let orden;
  const mostrar = (col, fila) => col.money ? dinero(fila[col.k]) : crudo(fila[col.k]);
  const comparar = new Intl.Collator('es', {numeric: true, sensitivity: 'base'}).compare;
  const texto = c => COLUMNAS.map(col => c[col.k]).join(' ');
  const visibles = (omitirFiltro) => {
    const q = plano($('lqc-buscar').value.trim());
    const cliente = $('lqc-cliente').value;
    const estado = $('lqc-liquidacion').value;
    const filas = registros.filter(c => (!q || plano(texto(c)).includes(q))
      && (!cliente || c.cliente === cliente) && (!estado || c.status === estado)
      && COLUMNAS.every(col => !seleccionadas.has(col.k) || (
        (!busquedas.has(col.k) || plano(mostrar(col, c)).includes(plano(busquedas.get(col.k).trim())))
        && (col.k === omitirFiltro || !filtros.has(col.k) || filtros.get(col.k).has(mostrar(col, c))))));
    if (orden) {
      const {col, direccion} = orden;
      filas.sort((a, b) => direccion * (col.money && a[col.k] && b[col.k]
        ? Number(a[col.k]) - Number(b[col.k]) : comparar(mostrar(col, a), mostrar(col, b))));
    }
    return filas;
  };

  function abrirFiltro(col, boton) {
    const valores = [...new Set(visibles(col.k).map(c => mostrar(col, c)))].sort(comparar);
    const buscar = el('input');
    Object.assign(buscar, {type: 'search', placeholder: 'Buscar en ' + col.t.toLowerCase()});
    const lista = el('div', 'cc-filtro-valores');
    const opciones = valores.map(valor => {
      const etiqueta = el('label');
      const check = el('input');
      check.type = 'checkbox';
      check.checked = filtros.get(col.k)?.has(valor) ?? true;
      etiqueta.append(check, ' ', valor);
      lista.append(etiqueta);
      return {etiqueta, check, valor};
    });
    buscar.addEventListener('input', () => {
      for (const {etiqueta, valor} of opciones) etiqueta.hidden = !plano(valor).includes(plano(buscar.value));
    });
    const pie = el('div', 'cc-filtro-pie');
    const limpiar = el('button', '', 'Limpiar');
    const aplicar = el('button', '', 'Aplicar');
    limpiar.addEventListener('click', () => {
      filtros.delete(col.k);
      filtro.hidden = true;
      pintar();
    });
    aplicar.addEventListener('click', () => {
      const elegidos = opciones.filter(opcion => opcion.check.checked).map(opcion => opcion.valor);
      if (elegidos.length === valores.length) filtros.delete(col.k);
      else filtros.set(col.k, new Set(elegidos));
      filtro.hidden = true;
      pintar();
    });
    pie.append(limpiar, aplicar);
    filtro.replaceChildren(buscar, lista, pie);
    filtro.hidden = false;
    const rect = boton.getBoundingClientRect();
    filtro.style.left = Math.max(8, Math.min(rect.left, window.innerWidth - filtro.offsetWidth - 8)) + 'px';
    filtro.style.top = Math.max(8, Math.min(rect.bottom + 4, window.innerHeight - filtro.offsetHeight - 8)) + 'px';
    buscar.focus();
  }

  function pintar() {
    const fila = el('tr');
    for (const col of COLUMNAS.filter(col => seleccionadas.has(col.k))) {
      const th = el('th');
      th.scope = 'col';
      const direccion = orden?.col === col ? orden.direccion : 0;
      th.setAttribute('aria-sort', direccion === 1 ? 'ascending' : direccion === -1 ? 'descending' : 'none');
      const cabecera = el('div', 'cc-th');
      const titulo = el('div', 'cc-th-fila');
      const nombre = el('span', 'cc-th-nombre', col.t);
      nombre.title = col.t;
      const ordenar = el('button', 'cc-th-btn' + (direccion ? ' activo' : ''));
      ordenar.type = 'button';
      ordenar.setAttribute('aria-label', 'Ordenar por ' + col.t);
      ordenar.append(el('i', 'fa-solid ' + (direccion === 1 ? 'fa-sort-up' : direccion === -1 ? 'fa-sort-down' : 'fa-sort')));
      ordenar.addEventListener('click', () => {
        orden = direccion === -1 ? null : {col, direccion: direccion === 1 ? -1 : 1};
        pintar();
      });
      const embudo = el('button', 'cc-th-btn' + (filtros.has(col.k) ? ' activo' : ''));
      embudo.type = 'button';
      embudo.setAttribute('aria-label', 'Filtrar ' + col.t);
      embudo.append(el('i', 'fa-solid fa-filter'));
      embudo.addEventListener('click', evento => {
        evento.stopPropagation();
        abrirFiltro(col, embudo);
      });
      const buscar = el('input', 'cc-th-buscar');
      Object.assign(buscar, {type: 'search', placeholder: 'Buscar…', value: busquedas.get(col.k) || ''});
      buscar.setAttribute('aria-label', 'Buscar en ' + col.t);
      buscar.addEventListener('input', () => {
        busquedas.set(col.k, buscar.value);
        pintarFilas();
      });
      titulo.append(nombre, ordenar, embudo);
      cabecera.append(titulo, buscar);
      th.append(cabecera);
      fila.append(th);
    }
    $('lqc-tabla').tHead.replaceChildren(fila);
    pintarFilas();
  }

  function pintarFilas() {
    const filas = visibles();
    const columnas = COLUMNAS.filter(col => seleccionadas.has(col.k));
    const cuerpo = $('lqc-tabla').tBodies[0];
    cuerpo.replaceChildren();
    for (const c of filas) {
      const f = el('tr');
      for (const col of columnas) {
        const valor = c[col.k];
        const celda = el('td', col.money ? 'num' : '', col.money ? dinero(valor) : crudo(valor));
        celda.title = celda.textContent;
        f.append(celda);
      }
      cuerpo.append(f);
    }
    const suma = filas.reduce((s, c) => s + (Number(c.total_fee) || 0), 0);
    $('lqc-cuenta').textContent = filas.length + ' caso(s) · S/ ' + suma.toLocaleString('es-PE', {minimumFractionDigits: 2, maximumFractionDigits: 2});
    $('lqc-estado').textContent = filas.length ? '' : 'No hay casos con estos filtros.';
    $('lqc-estado').style.display = filas.length ? 'none' : '';
  }

  function exportar() {
    if (typeof XLSX === 'undefined') { (window.nucleusAlert || alert)('Librería de exportación no disponible.'); return; }
    const filas = visibles().map(c => Object.fromEntries(COLUMNAS.map(col => [col.t, col.money ? (c[col.k] == null || c[col.k] === '' ? null : Number(c[col.k])) : c[col.k]])));
    const libro = XLSX.utils.book_new();
    XLSX.utils.book_append_sheet(libro, XLSX.utils.json_to_sheet(filas), 'Control');
    XLSX.writeFile(libro, 'Control_Refacturables.xlsx');
  }

  async function cargar() {
    const r = await fetch('/liquidaciones/api/control/registros');
    const j = await r.json().catch(() => ({}));
    if (!r.ok) { $('lqc-estado').textContent = j.error || 'No se pudo cargar.'; return; }
    registros = j.registros || [];
    const clientes = [...new Set(registros.map(c => c.cliente).filter(Boolean))].sort();
    const select = $('lqc-cliente');
    select.replaceChildren(select.options[0], ...clientes.map(v => new Option(v, v)));
    const estados = [...new Set(registros.map(c => c.status).filter(Boolean))].sort();
    const estado = $('lqc-liquidacion');
    estado.replaceChildren(estado.options[0], ...estados.map(v => new Option(v, v)));
    pintar();
  }

  for (const col of COLUMNAS) {
    const etiqueta = el('label');
    const check = el('input');
    check.type = 'checkbox';
    check.checked = seleccionadas.has(col.k);
    check.disabled = col.k === 'presupuesto';
    check.addEventListener('change', () => {
      if (check.checked) seleccionadas.add(col.k);
      else seleccionadas.delete(col.k);
      pintar();
    });
    etiqueta.append(check, col.t);
    $('lqc-columnas').append(etiqueta);
  }

  document.addEventListener('click', evento => {
    if (!filtro.contains(evento.target)) filtro.hidden = true;
  });
  document.addEventListener('keydown', evento => {
    if (evento.key === 'Escape' && !filtro.hidden) filtro.hidden = true;
  });
  $('lqc-liquidacion').addEventListener('change', pintarFilas);
  $('lqc-buscar').addEventListener('input', pintarFilas);
  $('lqc-cliente').addEventListener('change', pintarFilas);
  $('lqc-excel').addEventListener('click', exportar);
  cargar().catch(() => { $('lqc-estado').textContent = 'No se pudo cargar el control.'; });
})();
