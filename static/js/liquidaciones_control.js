/* Liquidaciones · Vista Control (Excel). Primera versión paralela, solo lectura. */
(() => {
  'use strict';
  const $ = id => document.getElementById(id);
  const el = (tag, cls, texto) => { const n = document.createElement(tag); if (cls) n.className = cls; if (texto !== undefined) n.textContent = texto; return n; };
  const plano = t => String(t ?? '').normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase();
  const dinero = v => (v === '' || v == null) ? '—' : 'S/ ' + Number(v).toLocaleString('es-PE', {minimumFractionDigits: 2, maximumFractionDigits: 2});
  const crudo = v => (v === '' || v == null) ? '—' : String(v);

  // Mismo orden y nombres que la hoja "Expenses" del Excel.
  const COLUMNAS = [
    {k: 'expense', t: 'Expense ID'},
    {k: 'anexo', t: 'ID Anexo'},
    {k: 'po', t: 'Nro de PO'},
    {k: 'cooperador', t: 'Cooperador'},
    {k: 'gestor_hw', t: 'Gestor HW'},
    {k: 'site_id', t: 'Site ID'},
    {k: 'site', t: 'Site'},
    {k: 'fm_office', t: 'FM Office'},
    {k: 'region', t: 'Región'},
    {k: 'tipo', t: 'Tipo'},
    {k: 'subtipo', t: 'Subtipo'},
    {k: 'descripcion', t: 'Descripción'},
    {k: 'fecha_ejecucion', t: 'Fecha de ejecución'},
    {k: 'periodo', t: 'Período de ejecución'},
    {k: 'condicion', t: 'Condición'},
    {k: 'lpus', t: 'LPUs Asociadas'},
    {k: 'facturas_asociadas', t: 'Facturas asociadas'},
    {k: 'costo_facturas', t: 'Costo facturas', money: true},
    {k: 'valor_faltante', t: 'Valor faltante', money: true},
    {k: 'facturas', t: 'Facturas', money: true},
    {k: 'fee', t: 'Fee', money: true},
    {k: 'total_fee', t: 'Total + FEE (5%)', money: true},
    {k: 'reporte_fotografico', t: 'Reporte fotográfico'},
    {k: 'comprobante', t: 'Comprobante'},
    {k: 'cotizacion', t: 'Cotización'},
    {k: 'correo_ppto', t: 'Correo de validación de PPTO'},
    {k: 'correo_reporte', t: 'Correo de validación del reporte'},
    {k: 'documentacion', t: 'Documentación'},
    {k: 'status', t: 'Status'},
    {k: 'cliente', t: 'Cliente'},
    {k: 'repositorio', t: 'Repositorio'},
    {k: 'mes', t: 'MES'},
    {k: 'ultimo_cambio_por', t: 'Último cambio por'},
    {k: 'ultimo_cambio', t: 'Último cambio'},
    {k: 'creado_por', t: 'Creado por'},
    {k: 'fecha_creacion', t: 'Fecha de creación'},
    {k: 'ticket', t: 'Nro. De ticket'},
    {k: 'presupuesto', t: 'Presupuesto o cotización'},
    {k: 'correo_asunto', t: 'Correo o asunto'},
    {k: 'documentador', t: 'Documentador Responsable'},
    {k: 'observaciones', t: 'Observaciones'},
    {k: 'estado_correo', t: 'Estado de correo de validación'},
    {k: 'proveedor', t: 'proveedor'},
  ];

  let registros = [];
  const texto = c => COLUMNAS.map(col => c[col.k]).join(' ');
  const visibles = () => {
    const q = plano($('lqc-buscar').value.trim());
    const cliente = $('lqc-cliente').value;
    return registros.filter(c => (!q || plano(texto(c)).includes(q)) && (!cliente || c.cliente === cliente));
  };

  function pintar() {
    const filas = visibles();
    const cab = $('lqc-tabla').tHead, cuerpo = $('lqc-tabla').tBodies[0];
    cab.replaceChildren();
    const tr = el('tr');
    for (const col of COLUMNAS) tr.append(el('th', col.money ? 'num' : '', col.t));
    cab.append(tr);
    cuerpo.replaceChildren();
    for (const c of filas) {
      const f = el('tr');
      for (const col of COLUMNAS) {
        const valor = c[col.k];
        f.append(el('td', col.money ? 'num' : '', col.money ? dinero(valor) : crudo(valor)));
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
    const filas = visibles().map(c => Object.fromEntries(COLUMNAS.map(col => [col.t, col.money ? (Number(c[col.k]) || 0) : c[col.k]])));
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
    pintar();
  }

  $('lqc-buscar').addEventListener('input', pintar);
  $('lqc-cliente').addEventListener('change', pintar);
  $('lqc-excel').addEventListener('click', exportar);
  cargar();
})();
