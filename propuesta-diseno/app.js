/* Nucleus v2.0 · Prototipo interactivo de rediseño */
(() => {
  'use strict';
  const $ = (s, c = document) => c.querySelector(s);
  const $$ = (s, c = document) => [...c.querySelectorAll(s)];
  const ICON = (n, cls = '') => `<i class="fa-solid ${n} ${cls}"></i>`;

  const state = {
    page: 'inicio',
    dark: false,
    collapsed: false,
    moduleMode: {},
    moduleTab: {},
    flmView: 'sla',
    flmProject: 'claro',
  };

  const NAV = [
    { label: 'Proyecto', items: [
      { id: 'inicio', label: 'Presentación', icon: 'fa-compass' },
    ]},
    { label: 'Sistema de diseño', items: [
      { id: 'fundamentos', label: 'Fundamentos', icon: 'fa-swatchbook' },
      { id: 'componentes', label: 'Componentes', icon: 'fa-shapes' },
      { id: 'navegacion', label: 'Navegación', icon: 'fa-map' },
      { id: 'inventario', label: 'Inventario CRM', icon: 'fa-clipboard-list' },
    ]},
    { label: 'Módulos · Gestión', items: [
      { id: 'cotizaciones', label: 'Cotizaciones', icon: 'fa-file-invoice-dollar', badge: 8 },
      { id: 'proveedor', label: 'Proveedor', icon: 'fa-file-invoice', badge: 12 },
      { id: 'compras', label: 'Compras', icon: 'fa-cart-shopping' },
      { id: 'caja-chica', label: 'Caja Chica', icon: 'fa-cash-register', badge: 3 },
      { id: 'operaciones', label: 'Operaciones', icon: 'fa-screwdriver-wrench', badge: 5 },
      { id: 'documentacion', label: 'Documentación', icon: 'fa-folder-open', badge: 6 },
    ]},
    { label: 'Logística y control', items: [
      { id: 'material', label: 'Material', icon: 'fa-boxes-stacked' },
      { id: 'liquidaciones', label: 'Liquidaciones', icon: 'fa-chart-pie' },
      { id: 'flm', label: 'FLM', icon: 'fa-tower-cell' },
    ]},
    { label: 'Diseño aplicado', items: [
      { id: 'dashboards', label: 'Dashboards', icon: 'fa-chart-line' },
      { id: 'graficos', label: 'Gráficos y datos', icon: 'fa-chart-area' },
      { id: 'login', label: 'Login y accesos', icon: 'fa-right-to-bracket' },
      { id: 'datos', label: 'Importar y estados', icon: 'fa-cloud-arrow-up' },
      { id: 'ventanas', label: 'Ventanas y modales', icon: 'fa-window-restore' },
      { id: 'handoff', label: 'Handoff', icon: 'fa-code' },
    ]},
  ];

  const ALL_PAGES = NAV.flatMap(g => g.items.map(i => ({ ...i, group: g.label })));

  /* ── Helpers de UI ────────────────────────────────────────────────────── */
  const SPARK = (cls = '') => `<svg class="kpi-spark ${cls}" viewBox="0 0 44 20" preserveAspectRatio="none"><path d="M1 16 L7 12 L13 14 L19 7 L25 10 L31 5 L39 8 L43 3" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/></svg>`;

  function kpi({ label, value, delta, deltaCls = 'up', hint, icon, tint, spark = true }) {
    return `<article class="kpi-card${tint ? ' tint-' + tint : ''}">
      <div class="kpi-top">
        ${icon ? `<span class="kpi-ic tint tint-${tint || 'blue'}">${ICON(icon)}</span>` : ''}
        <span class="kpi-label">${label}</span>
        ${spark ? SPARK() : ''}
      </div>
      <div class="kpi-value-row"><span class="kpi-value">${value}</span>${delta ? `<span class="kpi-delta ${deltaCls}">${delta}</span>` : ''}</div>
      ${hint ? `<div class="kpi-hint">${hint}</div>` : ''}
    </article>`;
  }

  function kpiStrip(items, cols = '') {
    return `<div class="kpi-grid ${cols}">${items.map(kpi).join('')}</div>`;
  }

  function chip(text, type = 'muted') {
    return `<span class="chip chip-${type}">${text}</span>`;
  }

  function menuBtn(items, icon = 'fa-ellipsis-vertical', extraCls = '') {
    return `<div class="menu-wrap">
      <button type="button" class="icon-btn btn-round btn-sm menu-btn ${extraCls}" data-menu-toggle aria-label="Más acciones">${ICON(icon)}</button>
      <div class="menu-panel">
        ${items.map(i => `<button type="button" class="menu-item${i.danger ? ' danger' : ''}" ${i.attrs || ''}>${i.icon ? ICON(i.icon) : ''}<span>${i.label}</span></button>`).join('')}
      </div>
    </div>`;
  }

  function pageHead({ title, desc, badge, crumbs, actions }) {
    return `<div class="page-head">
      ${crumbs ? `<nav class="crumbs">${crumbs.map((c, i) => (i ? ICON('fa-chevron-right') : '') + `<span class="${i === crumbs.length - 1 ? 'actual' : ''}">${c}</span>`).join('')}</nav>` : ''}
      <div class="page-head-row">
        <div class="page-head-text">
          <h1 class="page-title">${title}${badge ? ` <span class="badge-version">${badge}</span>` : ''}</h1>
          ${desc ? `<p class="page-desc">${desc}</p>` : ''}
        </div>
        ${actions ? `<div class="page-actions">${actions}</div>` : ''}
      </div>
    </div>`;
  }

  function sectionTitle(text, sub = '') {
    return `<h2 class="section-title">${text}${sub ? ` <small>${sub}</small>` : ''}</h2>`;
  }

  function card(title, body, { subtitle = '', action = '', cls = '', footer = '', divider = false } = {}) {
    return `<section class="card ${cls}">
      ${title ? `<div class="card-head${divider ? ' with-divider' : ''}"><div class="card-head-text"><h3>${title}</h3>${subtitle ? `<p>${subtitle}</p>` : ''}</div>${action}</div>` : ''}
      <div class="card-body">${body}</div>
      ${footer ? `<div class="card-footer">${footer}</div>` : ''}
    </section>`;
  }

  function progressRows(items) {
    const max = Math.max(...items.map(i => i.value), 1);
    return `<div>${items.map((i, idx) => `<div class="progress-row">
      <span class="pr-label">${i.label}</span>
      <span class="pr-track"><span style="width:${Math.round(i.value / max * 100)}%;background:${i.color || ['var(--accent)','var(--chart-2)','var(--chart-3)','var(--chart-4)','var(--tint-peach-ink)'][idx % 5]}"></span></span>
      <span class="pr-val">${i.text || i.value}</span>
    </div>`).join('')}</div>`;
  }

  function donutBlock(pct = 62, p2 = 78, p3 = 90, total = '565', label = 'total', legend = []) {
    return `<div class="donut-wrap">
      <div class="donut" style="--p:${pct};--p2:${p2}%;--p3:${p3}%">
        <div class="donut-center"><strong>${total}</strong><small>${label}</small></div>
      </div>
      <div class="legend">${legend.map(l => `<div class="legend-item"><span class="dot" style="background:${l.color}"></span><span>${l.label}</span><span class="val">${l.value}</span></div>`).join('')}</div>
    </div>`;
  }

  function barChart(items) {
    const max = Math.max(...items.map(i => i.value), 1);
    return `<div class="chart-box">${items.map(i => `<div class="bar-col">
      <div class="bar ${i.cls || ''}" style="height:${Math.max(4, Math.round(i.value / max * 100))}%;${i.color ? 'background:' + i.color : ''}" title="${i.label}: ${i.value}"></div>
      <span>${i.label}</span>
    </div>`).join('')}</div>`;
  }

  function sparkSvg(points = '2,40 18,28 34,34 50,18 68,24 86,12 104,16 120,6', cls = 'line') {
    const nums = points.split(' ').map(p => p.split(',').map(Number));
    const area = `M${nums[0][0]},64 L` + nums.map(p => p.join(',')).join(' L') + ` L${nums[nums.length - 1][0]},64 Z`;
    return `<svg class="sparkline" viewBox="0 0 122 66" preserveAspectRatio="none">
      <line class="grid-line" x1="0" y1="28" x2="122" y2="28" />
      <line class="grid-line" x1="0" y1="50" x2="122" y2="50" />
      <path class="area${cls === 'line ' ? '' : ''}" d="${area}" />
      <path class="${cls}" d="M${nums.map(p => p.join(',')).join(' L')}" />
    </svg>`;
  }

  function toast(msg, error = false) {
    const stack = $('#toast-stack');
    const el = document.createElement('div');
    el.className = 'toast' + (error ? ' error' : '');
    el.innerHTML = ICON(error ? 'fa-circle-exclamation' : 'fa-circle-check') + `<span>${msg}</span>`;
    stack.append(el);
    setTimeout(() => el.remove(), 2800);
  }

  /* ── Modales ──────────────────────────────────────────────────────────── */
  const MODALS = {
    ticket: () => ({
      cls: 'wide',
      html: `
        <div class="modal-head">
          <div class="modal-head-text">
            <h2>${ICON('fa-ticket')} CM-20261228-00000148</h2>
            <p>0130342_LM_Los_Proceres · CORTE · <span class="chip chip-info" style="height:18px;font-size:10px">dispatched</span></p>
          </div>
          <button type="button" class="icon-btn" data-close-modal aria-label="Cerrar">${ICON('fa-xmark')}</button>
        </div>
        <div class="modal-tabs">
          <button type="button" class="modal-tab active" data-modal-tab="ticket">${ICON('fa-ticket')} Ticket</button>
          <button type="button" class="modal-tab" data-modal-tab="materiales">${ICON('fa-boxes-packing')} Materiales</button>
          <button type="button" class="modal-tab" data-modal-tab="cotizacion">${ICON('fa-hand-holding-dollar')} Cotización</button>
          <button type="button" class="modal-tab" data-modal-tab="caja">${ICON('fa-cash-register')} Caja Chica</button>
          <button type="button" class="modal-tab" data-modal-tab="evidencia">${ICON('fa-camera')} Evidencia</button>
          <button type="button" class="modal-tab" data-modal-tab="sustento">${ICON('fa-paperclip')} Sustento</button>
        </div>
        <div class="modal-body" id="modal-ticket-body">
          ${ticketModalBody('ticket')}
        </div>
        <div class="modal-foot">
          <span class="chip chip-muted no-dot" style="margin-right:auto">Solo lectura</span>
          <button type="button" class="btn btn-secondary btn-sm" data-toast="Ficha enviada a Documentado">${ICON('fa-file-arrow-up')} Documentar</button>
          <button type="button" class="btn btn-primary btn-sm" data-close-modal>Cerrar</button>
        </div>`
    }),
    ficha: () => ({
      cls: 'wide',
      html: `
        <div class="modal-head">
          <div class="modal-head-text">
            <h2>${ICON('fa-file-signature')} Ficha de sustento · COT-2026-12-000897</h2>
            <p>Completa los datos del trabajo y del sitio. Se guarda por WO.</p>
          </div>
          <button type="button" class="icon-btn" data-close-modal aria-label="Cerrar">${ICON('fa-xmark')}</button>
        </div>
        <div class="modal-body">
          <div class="ficha-section">
            <div class="ficha-section-title">${ICON('fa-location-dot')} Datos del trabajo y del sitio</div>
            <div class="ficha-grid">
              ${['N.° presupuesto|COT-2026-12-000897','N.° WO|CM-20261228-00000148','AJB / EJB|AJB-2026-0148','Expense|EXP-99821','Nombre del sitio|HUAWEI CENTRO SATIPO','Código del sitio|SATIPO-01','Tipo de site|Centro de datos','Distrito|SATIPO'].map(x => { const [k,v] = x.split('|'); return `<label class="ficha-item"><span>${k}</span><input class="input" style="height:32px;margin-top:4px" value="${v}"></label>`; }).join('')}
            </div>
          </div>
          <div class="ficha-section">
            <div class="ficha-section-title">${ICON('fa-align-left')} Descripción del trabajo</div>
            <div class="grid-3">
              ${[['Antecedentes','Mantenimiento preventivo de tablero eléctrico.'],['Objetivos','Revisión de acometida y ajuste de protecciones.'],['Detalles del trabajo realizado','Se reemplazaron terminales y se midió aislamiento.']].map(([k,v]) => `<label class="field"><span class="field-label">${k}</span><textarea class="textarea" rows="3">${v}</textarea></label>`).join('')}
            </div>
          </div>
          <div class="ficha-section">
            <div class="ficha-section-title">${ICON('fa-camera')} Evidencia de la ubicación</div>
            <div class="upload-zone">${ICON('fa-cloud-arrow-up')}<strong>Subir foto de ubicación</strong><span>JPG, PNG o WebP · máximo 20 MB</span></div>
          </div>
        </div>
        <div class="modal-foot">
          <button type="button" class="btn btn-secondary btn-sm" data-close-modal>Cancelar</button>
          <button type="button" class="btn btn-secondary btn-sm" data-toast="Borrador guardado">${ICON('fa-floppy-disk')} Guardar</button>
          <button type="button" class="btn btn-primary btn-sm" data-toast="Caso enviado a Documentado">${ICON('fa-file-circle-check')} Enviar a Documentado</button>
        </div>`
    }),
    evidencia: () => ({
      cls: 'wide',
      html: `
        <div class="modal-head">
          <div class="modal-head-text">
            <h2>${ICON('fa-camera')} Evidencia PEXT · CM-20261228-00000148</h2>
            <p>Sube las fotos del reporte fotográfico y descarga el Excel del cliente.</p>
          </div>
          <button type="button" class="icon-btn" data-close-modal aria-label="Cerrar">${ICON('fa-xmark')}</button>
        </div>
        <div class="modal-body">
          <div class="between" style="margin-bottom:12px">
            <span class="chip chip-info">28 espacios del reporte</span>
            <div class="row">
              <button type="button" class="btn btn-secondary btn-sm" data-toast="ZIP de fotos generado">${ICON('fa-download')} Descargar fotos</button>
              <button type="button" class="btn btn-primary btn-sm" data-toast="Excel del reporte generado">${ICON('fa-file-excel')} Descargar Excel</button>
            </div>
          </div>
          <div class="evidence-grid">
            ${['FOTOGRAFIA 1','FOTOGRAFIA 2','FOTOGRAFIA 3','FOTOGRAFIA 4','FOTOGRAFIA 5','FOTOGRAFIA 6'].map((t, i) => `<div class="evidence-slot">
              <div class="ev-title"><span>${t}</span><span class="chip ${i < 2 ? 'chip-success' : 'chip-muted'}" style="height:18px;font-size:10px">${i < 2 ? 'Aplica' : 'No aplica'}</span></div>
              <div class="ev-photo${i < 2 ? ' filled' : ''}">${i < 2 ? ICON('fa-image') + ' Foto cargada' : ICON('fa-camera') + ' Subir foto'}</div>
              <label class="field" style="margin-top:8px"><span class="field-label" style="font-size:11px">Observaciones</span><input class="input" style="height:31px;font-size:11.5px" placeholder="Describir…" value="${i === 0 ? 'Se observa tablero sin energía.' : ''}"></label>
            </div>`).join('')}
          </div>
        </div>
        <div class="modal-foot">
          <span class="muted" style="margin-right:auto;font-size:11.5px">Los cambios de observaciones se guardan automáticamente.</span>
          <button type="button" class="btn btn-primary btn-sm" data-close-modal>Listo</button>
        </div>`
    }),
    nuevaCotizacion: () => ({
      html: `
        <div class="modal-head">
          <div class="modal-head-text">
            <h2>${ICON('fa-file-circle-plus')} Nueva cotización</h2>
            <p>Datos generales del cliente y del requerimiento.</p>
          </div>
          <button type="button" class="icon-btn" data-close-modal aria-label="Cerrar">${ICON('fa-xmark')}</button>
        </div>
        <div class="modal-body">
          <div class="grid-2">
            <label class="field"><span class="field-label">Cliente</span><select class="select"><option>ENTEL</option><option>CLARO</option><option>INTEGRATEL</option><option>PEXT</option></select></label>
            <label class="field"><span class="field-label">Fecha</span><input class="input" type="date" value="2026-12-29"></label>
            <label class="field span-2"><span class="field-label">Nombre del proyecto / site</span><input class="input" placeholder="Ej. SITE_DEMO_003"></label>
            <label class="field span-2"><span class="field-label">Objetivo</span><textarea class="textarea" rows="3" placeholder="Describe el trabajo solicitado…"></textarea></label>
          </div>
        </div>
        <div class="modal-foot">
          <button type="button" class="btn btn-secondary btn-sm" data-close-modal>Cancelar</button>
          <button type="button" class="btn btn-primary btn-sm" data-toast="Cotización creada correctamente">${ICON('fa-check')} Crear cotización</button>
        </div>`
    }),
    confirm: () => ({
      cls: 'narrow',
      html: `
        <div class="modal-head">
          <div class="modal-head-text"><h2>${ICON('fa-triangle-exclamation')} Anular solicitud</h2><p>Esta acción devuelve la solicitud al técnico.</p></div>
          <button type="button" class="icon-btn" data-close-modal aria-label="Cerrar">${ICON('fa-xmark')}</button>
        </div>
        <div class="modal-body">
          <p class="text-2" style="line-height:1.6">¿Seguro que deseas anular la solicitud <strong>COB-05221</strong>? Se conservará el historial, pero dejará de aparecer en las etapas activas.</p>
          <label class="field" style="margin-top:14px"><span class="field-label">Motivo</span><textarea class="textarea" rows="2" placeholder="Escribe el motivo de anulación…"></textarea></label>
        </div>
        <div class="modal-foot">
          <button type="button" class="btn btn-secondary btn-sm" data-close-modal>Cancelar</button>
          <button type="button" class="btn btn-danger btn-sm" data-toast="Solicitud anulada">Anular solicitud</button>
        </div>`
    }),
  };

  function ticketModalBody(tab) {
    if (tab === 'ticket') {
      return `<div class="ficha-section"><div class="ficha-section-title">${ICON('fa-location-dot')} Sitio</div>
        <div class="ficha-grid">${[['Código site','130342'],['Nombre del site','0130342_LM_Los_Proceres'],['Prioridad del site','P1'],['Departamento','LIMA'],['Provincia','LOS OLIVOS'],['Distrito','LIMA']].map(([k,v]) => `<div class="ficha-item"><span>${k}</span><strong>${v}</strong></div>`).join('')}</div></div>
        <div class="ficha-section"><div class="ficha-section-title">${ICON('fa-user-gear')} Técnico</div>
        <div class="ficha-grid">${[['O&M asignado','Omar Flores'],['Nombre de personal FLM asignado','RUBEN PAREDES CABALLERO']].map(([k,v]) => `<div class="ficha-item"><span>${k}</span><strong>${v}</strong></div>`).join('')}</div></div>
        <div class="ficha-section"><div class="ficha-section-title">${ICON('fa-clock')} Fechas y SLA</div>
        <div class="ficha-grid">${[['Fecha de creación (WO Creation Date)','2026-12-28 14:15:39'],['SLA Status','normal'],['Objetivo SLA','6 h'],['Comentarios','—']].map(([k,v]) => `<div class="ficha-item"><span>${k}</span><strong>${v}</strong></div>`).join('')}</div></div>`;
    }
    if (tab === 'evidencia') {
      return `<div class="between" style="margin-bottom:12px"><span class="chip chip-info">Evidencia PEXT · 2 de 6 cargadas</span><button class="btn btn-primary btn-sm" data-open-modal="evidencia">${ICON('fa-camera')} Abrir Evidencia</button></div>
        <div class="evidence-grid">${['FOTOGRAFIA 1','FOTOGRAFIA 2','FOTOGRAFIA 3','FOTOGRAFIA 4'].map((t,i) => `<div class="evidence-slot"><div class="ev-title"><span>${t}</span></div><div class="ev-photo${i<2?' filled':''}">${i<2?ICON('fa-image')+' Cargada':ICON('fa-camera')+' Pendiente'}</div></div>`).join('')}</div>`;
    }
    const text = { materiales: 'Materiales del módulo asociados al ticket.', cotizacion: 'Cotización vinculada al ticket y su estado de aprobación.', caja: 'Solicitudes de Caja Chica relacionadas.', sustento: 'Ficha de sustento y evidencias del WO.' }[tab] || '';
    return `<div class="alert alert-info">${ICON('fa-circle-info')}<div><strong>${tab.charAt(0).toUpperCase() + tab.slice(1)}</strong><br>${text} En la propuesta, cada pestaña conserva el lenguaje de tarjetas y fichas del CRM.</div></div>
      <div class="ficha-grid" style="margin-top:12px">${[['Registro','CM-20261228-00000148'],['Estado','Dispatched'],['Cliente','Claro'],['Responsable','Rubén Paredes']].map(([k,v]) => `<div class="ficha-item"><span>${k}</span><strong>${v}</strong></div>`).join('')}</div>`;
  }

  function openModal(key) {
    const def = MODALS[key];
    if (!def) return;
    const data = def();
    $('#modal-root').innerHTML = `<div class="modal-overlay" data-modal-overlay>
      <div class="modal-card ${data.cls || ''}" role="dialog" aria-modal="true">${data.html}</div>
    </div>`;
    document.body.style.overflow = 'hidden';
  }
  function closeModal() {
    $('#modal-root').innerHTML = '';
    document.body.style.overflow = '';
  }

  /* ── Command palette ─────────────────────────────────────────────────── */
  function openPalette() {
    $('#palette-root').innerHTML = `<div class="palette-overlay" data-palette-overlay>
      <div class="palette" role="dialog" aria-label="Buscar">
        <div class="palette-input">${ICON('fa-magnifying-glass')}<input type="search" id="palette-search" placeholder="Buscar módulos, componentes o acciones…" autocomplete="off"><kbd class="mono" style="font-size:10px;color:var(--muted)">ESC</kbd></div>
        <div class="palette-list" id="palette-list"></div>
      </div>
    </div>`;
    const input = $('#palette-search');
    const list = $('#palette-list');
    const renderList = (q = '') => {
      const term = q.trim().toLowerCase();
      const items = ALL_PAGES.filter(i => !term || i.label.toLowerCase().includes(term) || i.group.toLowerCase().includes(term));
      const groups = {};
      items.forEach(i => { (groups[i.group] ||= []).push(i); });
      list.innerHTML = Object.keys(groups).length ? Object.entries(groups).map(([g, arr]) => `<div class="palette-group">${g}</div>` + arr.map(i => `<button type="button" class="palette-item" data-goto="${i.id}" data-close-palette>${ICON(i.icon)}<span>${i.label}</span><small>${i.group}</small></button>`).join('')).join('') : `<p class="muted" style="padding:24px;text-align:center">Sin resultados para “${q}”.</p>`;
    };
    renderList();
    input.addEventListener('input', () => renderList(input.value));
    input.focus();
  }
  function closePalette() { $('#palette-root').innerHTML = ''; }

  function toggleNotif() {
    const root = $('#notif-root');
    if (root.innerHTML) { root.innerHTML = ''; return; }
    root.innerHTML = `<div class="notif-panel">
      <div class="notif-head"><span>Notificaciones</span><span class="chip chip-info no-dot" style="height:19px">3 nuevas</span></div>
      <div class="notif-item">${ICON('fa-file-circle-check')}<div><strong>Documentación actualizada</strong><small>DOC-2026-12-000897 pasó a Documentado · hace 4 min</small></div></div>
      <div class="notif-item">${ICON('fa-cash-register')}<div><strong>Nueva solicitud de Caja Chica</strong><small>COB-05233 espera validación · hace 12 min</small></div></div>
      <div class="notif-item">${ICON('fa-boxes-stacked')}<div><strong>Stock bajo</strong><small>THINNER ESTANDAR BLUX quedó en 1 unidad · hace 1 h</small></div></div>
    </div>`;
  }

  /* ── Datos de módulos ────────────────────────────────────────────────── */
  const MODULES = {
    cotizaciones: {
      title: 'Cotizaciones', desc: 'Cotizaciones registradas, aprobadas, pendientes y anuladas. Con pestañas por etapa y dashboard dedicado.', icon: 'fa-file-invoice-dollar',
      action: 'Nueva cotización', currency: true,
      tabs: [
        { id: 'cotizacion', label: 'Cotización', count: 1, icon: 'fa-pen-to-square' },
        { id: 'aprobacion', label: 'Pdt. Aprobación', count: 239, icon: 'fa-hourglass-half' },
        { id: 'aprobados', label: 'Aprobados', count: 8, icon: 'fa-circle-check' },
        { id: 'anulado', label: 'Anulado', count: 317, icon: 'fa-ban' },
      ],
      kpis: [
        { label: 'Total cotizaciones', value: '565', hint: 'S/ 1,247,505.30', icon: 'fa-file-invoice-dollar', tint: 'blue' },
        { label: 'Aprobadas', value: '8', hint: '1.4% del total · S/ 3,698.10', icon: 'fa-circle-check', tint: 'green' },
        { label: 'Pdt. aprobación', value: '239', hint: 'S/ 542,663.98', icon: 'fa-hourglass-half', tint: 'peach' },
        { label: 'Anuladas', value: '317', hint: 'S/ 701,017.22', icon: 'fa-ban', tint: 'rose' },
      ],
      columns: ['N.° Cotización', 'Cliente', 'Site / Proyecto', 'Estado', 'Monto', 'Fecha', 'Gestor', ''],
      rows: [
        { tabs: ['aprobados'], cells: ['<span class="cell-strong cell-link">DEMO-FLUJO-COT-003</span>', 'Integratel', 'SITE_DEMO_003', chip('Aprobado', 'success'), 'S/ 3,698.10', '29/12/2026', 'Supervisor Demo'] },
        { tabs: ['aprobados'], cells: ['<span class="cell-strong cell-link">HW-2026-0000293</span>', 'Entel', 'COMAS · Mantenimiento', chip('Atendido', 'info'), 'S/ 2,440.94', '09/10/2026', 'Ana Salazar'] },
        { tabs: ['aprobacion'], cells: ['<span class="cell-strong cell-link">CL-2026-12-001181</span>', 'Claro', 'MAYAPO · Cruce fluvial', chip('En aprobación', 'warning'), 'S/ 90.00', '19/12/2026', 'Luis Torres'] },
        { tabs: ['anulado'], cells: ['<span class="cell-strong cell-link">CL-2026-12-001165</span>', 'Claro', 'LA CANAYRE · Cruce fluvial', chip('Anulado', 'muted'), 'S/ 90.00', '11/12/2026', 'Luis Torres'] },
        { tabs: ['cotizacion'], cells: ['<span class="cell-strong cell-link">COT-2026-12-000099</span>', 'Entel', 'MALL AVENTURA · Inspección', chip('Cotización', 'neutral'), 'S/ 1,250.00', '28/12/2026', 'Ana Salazar'] },
      ],
    },
    proveedor: {
      title: 'Proveedor', desc: 'Casos del proveedor: pendientes de pago, con voucher, con OC, atendidos y anulados.', icon: 'fa-file-invoice',
      action: 'Nuevo caso', currency: true,
      tabs: [
        { id: 'proveedor', label: 'Proveedor', count: 12, icon: 'fa-hourglass-half' },
        { id: 'oc', label: 'OC', count: 28, icon: 'fa-file-circle-check' },
        { id: 'atendido', label: 'Atendido', count: 41, icon: 'fa-circle-check' },
        { id: 'anulado', label: 'Anulado', count: 4, icon: 'fa-ban' },
      ],
      kpis: [
        { label: 'Total proveedor', value: '85', hint: 'S/ 184,320.00', icon: 'fa-file-invoice', tint: 'lavender' },
        { label: 'Pendientes', value: '12', hint: 'Sin voucher de pago', icon: 'fa-hourglass-half', tint: 'peach' },
        { label: 'Con voucher', value: '46', hint: 'Pago registrado', icon: 'fa-money-check-dollar', tint: 'blue' },
        { label: 'Con OC', value: '28', hint: 'Orden de compra registrada', icon: 'fa-file-circle-check', tint: 'yellow' },
        { label: 'Atendidos', value: '41', hint: 'Documentos completos', icon: 'fa-circle-check', tint: 'green' },
      ],
      columns: ['N.° Cotización', 'Cliente', 'Proveedor', 'Estado', 'Voucher', 'OC', 'Monto', ''],
      rows: [
        { tabs: ['proveedor'], cells: ['<span class="cell-strong cell-link">HW-2026-0000284</span>', 'Integratel', 'Proveedor QA', chip('Pendiente de pago', 'warning'), chip('Falta', 'danger'), '—', 'S/ 1,245.00'] },
        { tabs: ['oc'], cells: ['<span class="cell-strong cell-link">HW-2026-0000293</span>', 'Entel', 'Prov. Telecom', chip('Con voucher', 'info'), 'S/ 2,440.94', chip('Pendiente', 'warning'), 'S/ 2,440.94'] },
        { tabs: ['oc'], cells: ['<span class="cell-strong cell-link">COT-2026-12-000101</span>', 'Claro', 'Prov. Servicios', chip('Con OC', 'success'), 'S/ 3,120.50', 'OC-8821', 'S/ 3,120.50'] },
        { tabs: ['atendido'], cells: ['<span class="cell-strong cell-link">COT-2026-12-000088</span>', 'PEXT', 'Prov. Norte', chip('Atendido', 'success'), 'S/ 870.00', 'OC-8790', 'S/ 870.00'] },
        { tabs: ['anulado'], cells: ['<span class="cell-strong cell-link">COT-2026-11-000071</span>', 'Entel', 'Prov. Centro', chip('Anulado', 'muted'), '—', '—', 'S/ 420.00'] },
      ],
    },
    compras: {
      title: 'Compras', desc: 'Compras derivadas de cotizaciones, con control de activas, anuladas y montos.', icon: 'fa-cart-shopping',
      action: 'Nueva compra', currency: true,
      tabs: [
        { id: 'compras', label: 'Compras', count: 18, icon: 'fa-cart-shopping' },
        { id: 'anulado', label: 'Anulado', count: 4, icon: 'fa-ban' },
      ],
      kpis: [
        { label: 'Total compras', value: '22', hint: 'S/ 48,230.00', icon: 'fa-cart-shopping', tint: 'blue' },
        { label: 'Activas', value: '18', hint: 'S/ 42,980.00', icon: 'fa-boxes-packing', tint: 'green' },
        { label: 'Anuladas', value: '4', hint: 'S/ 5,250.00', icon: 'fa-ban', tint: 'rose' },
        { label: 'Ticket promedio', value: 'S/ 2,387', hint: 'por compra activa', icon: 'fa-calculator', tint: 'lavender' },
      ],
      columns: ['N.° Cotización', 'Cliente', 'Site', 'Estado', 'Monto', 'Solicitado por', 'Fecha', ''],
      rows: [
        { tabs: ['compras'], cells: ['<span class="cell-strong cell-link">COT-2026-12-000112</span>', 'Claro', 'SITE NORTE', chip('Compra activa', 'info'), 'S/ 2,310.00', 'Ana Salazar', '28/12/2026'] },
        { tabs: ['compras'], cells: ['<span class="cell-strong cell-link">COT-2026-12-000109</span>', 'Entel', 'HUANCAYO', chip('Compra activa', 'info'), 'S/ 4,180.50', 'Luis Torres', '27/12/2026'] },
        { tabs: ['anulado'], cells: ['<span class="cell-strong cell-link">COT-2026-12-000102</span>', 'PEXT', 'SATIPO', chip('Anulado', 'muted'), 'S/ 1,250.00', 'Luis Torres', '26/12/2026'] },
      ],
    },
    'caja-chica': {
      title: 'Caja Chica', desc: 'Solicitudes por etapa, depósitos, rendición y archivo. Flujo completo con pestañas de estado.', icon: 'fa-cash-register',
      action: 'Nueva solicitud', currency: true,
      tabs: [
        { id: 'validacion', label: 'Validación', count: 3, icon: 'fa-clipboard-check' },
        { id: 'deposito', label: 'Depósito', count: 2, icon: 'fa-building-columns' },
        { id: 'por_rendir', label: 'Por rendir', count: 5, icon: 'fa-receipt' },
        { id: 'revision', label: 'Revisión', count: 1, icon: 'fa-magnifying-glass-dollar' },
        { id: 'sustento', label: 'Sustentado', count: 4, icon: 'fa-folder-open' },
        { id: 'archivado', label: 'Archivado', count: 12, icon: 'fa-box-archive' },
        { id: 'transito', label: 'Tránsito', count: 2, icon: 'fa-shoe-prints' },
        { id: 'anuladas', label: 'Anuladas', count: 2, icon: 'fa-ban' },
      ],
      kpis: [
        { label: 'Total solicitudes', value: '31', hint: 'S/ 14,820.00', icon: 'fa-cash-register', tint: 'blue' },
        { label: 'Por validar', value: '3', hint: 'S/ 1,510.00', icon: 'fa-clipboard-check', tint: 'peach' },
        { label: 'En depósito', value: '2', hint: 'S/ 900.00', icon: 'fa-building-columns', tint: 'green' },
        { label: 'Por rendir', value: '5', hint: 'S/ 3,240.00', icon: 'fa-receipt', tint: 'yellow' },
        { label: 'Archivadas', value: '12', hint: 'S/ 6,150.00', icon: 'fa-box-archive', tint: 'lavender' },
      ],
      columns: ['Código', 'Técnico', 'Proyecto', 'Site', 'Etapa', 'Total', 'Fecha', ''],
      rows: [
        { tabs: ['validacion'], cells: ['<span class="cell-strong cell-link">COB-05231</span>', 'Ruyer Paul Ramos Santos', 'CLARO', 'Mayapo', chip('Validación', 'warning'), 'S/ 90.00', '12/12/2026'] },
        { tabs: ['deposito'], cells: ['<span class="cell-strong cell-link">COB-05233</span>', 'Ruyer Paul Ramos Santos', 'CLARO', 'Mayapo', chip('Depósito', 'info'), 'S/ 90.00', '12/12/2026'] },
        { tabs: ['por_rendir'], cells: ['<span class="cell-strong cell-link">COB-05220</span>', 'Luis Torres', 'ENTEL', 'Huancayo', chip('Por rendir', 'warning'), 'S/ 450.00', '10/12/2026'] },
        { tabs: ['revision'], cells: ['<span class="cell-strong cell-link">COB-05211</span>', 'Ana Flores', 'INTEGRATEL', 'Arequipa', chip('Revisión', 'warning'), 'S/ 320.00', '08/12/2026'] },
        { tabs: ['sustento'], cells: ['<span class="cell-strong cell-link">COB-05205</span>', 'Carlos Mendoza', 'ENTEL', 'Satipo', chip('Sustentado', 'success'), 'S/ 610.00', '06/12/2026'] },
        { tabs: ['archivado'], cells: ['<span class="cell-strong cell-link">COB-05188</span>', 'Ruyer Paul Ramos Santos', 'CLARO', 'La Canayre', chip('Archivado', 'success'), 'S/ 90.00', '11/12/2026'] },
        { tabs: ['transito'], cells: ['<span class="cell-strong cell-link">COB-05179</span>', 'Ana Flores', 'INTEGRATEL', 'Arequipa', chip('Tránsito', 'info'), 'S/ 320.00', '05/12/2026'] },
        { tabs: ['anuladas'], cells: ['<span class="cell-strong cell-link">COB-05155</span>', 'Luis Torres', 'PEXT', 'Satipo', chip('Anulada', 'muted'), 'S/ 180.00', '01/12/2026'] },
      ],
    },
    operaciones: {
      title: 'Operaciones', desc: 'Casos aprobados por el cliente en su flujo operativo: programación, ejecución, culminación y extorno.', icon: 'fa-screwdriver-wrench',
      action: 'Nuevo caso', currency: true,
      tabs: [
        { id: 'pdt_programar', label: 'Pdt. Programar', count: 12, icon: 'fa-calendar-plus' },
        { id: 'en_ejecucion', label: 'En Ejecución', count: 7, icon: 'fa-person-digging' },
        { id: 'culminado', label: 'Culminados', count: 9, icon: 'fa-flag-checkered' },
        { id: 'extorno', label: 'Extorno', count: 2, icon: 'fa-rotate-left' },
      ],
      kpis: [
        { label: 'Total casos', value: '30', hint: 'S/ 128,450.00', icon: 'fa-screwdriver-wrench', tint: 'blue' },
        { label: 'Pdt. programar', value: '12', hint: 'Sin ejecución', icon: 'fa-calendar-plus', tint: 'peach' },
        { label: 'En ejecución', value: '7', hint: 'Programados y activos', icon: 'fa-person-digging', tint: 'lavender' },
        { label: 'Culminados', value: '9', hint: 'Pendientes de evidencia', icon: 'fa-flag-checkered', tint: 'blue' },
        { label: 'Extorno', value: '2', hint: 'Pendientes de devolución', icon: 'fa-rotate-left', tint: 'rose' },
      ],
      columns: ['N.° Cotización', 'Cliente', 'Site', 'Etapa', 'Responsable', 'Programado', 'Monto', ''],
      rows: [
        { tabs: ['culminado'], cells: ['<span class="cell-strong cell-link">IN-2026-11-000903</span>', 'Claro', 'SITE CENTRO', chip('Culminado', 'info'), 'Jorge Ruiz', '28/12/2026', 'S/ 3,820.00'] },
        { tabs: ['en_ejecucion'], cells: ['<span class="cell-strong cell-link">OP-2026-12-000081</span>', 'Entel', 'HUANCAYO', chip('En ejecución', 'info'), 'Rubén Paredes', '28/12/2026', 'S/ 4,180.00'] },
        { tabs: ['pdt_programar'], cells: ['<span class="cell-strong cell-link">OP-2026-12-000079</span>', 'Integratel', 'AREQUIPA', chip('Pdt. Programar', 'warning'), '—', '—', 'S/ 2,940.00'] },
        { tabs: ['extorno'], cells: ['<span class="cell-strong cell-link">OP-2026-12-000065</span>', 'PEXT', 'LIMA NORTE', chip('Extorno', 'danger'), 'Carlos Mendoza', '20/12/2026', 'S/ 1,250.00'] },
      ],
    },
    documentacion: {
      title: 'Documentación', desc: 'Ficha de sustento, evidencia fotográfica y control de casos por documentar y documentados.', icon: 'fa-folder-open',
      action: 'Documentar caso', currency: true,
      tabs: [
        { id: 'en_proceso', label: 'En proceso', count: 19, icon: 'fa-person-digging' },
        { id: 'por_documentar', label: 'Por documentar', count: 6, icon: 'fa-file-pen' },
        { id: 'documentado', label: 'Documentado', count: 24, icon: 'fa-file-image' },
      ],
      kpis: [
        { label: 'Total casos', value: '49', hint: 'S/ 214,900.00', icon: 'fa-folder-open', tint: 'blue' },
        { label: 'En proceso', value: '19', hint: 'Pdt. programar / En ejecución', icon: 'fa-person-digging', tint: 'peach' },
        { label: 'Por documentar', value: '6', hint: 'Culminados listos para ficha', icon: 'fa-file-pen', tint: 'blue' },
        { label: 'Documentados', value: '24', hint: 'Conforme', icon: 'fa-file-circle-check', tint: 'green' },
      ],
      columns: ['N.° Cotización', 'Cliente', 'Site', 'Etapa', 'Documentador', 'Último cambio', 'Monto', ''],
      rows: [
        { tabs: ['en_proceso'], cells: ['<span class="cell-strong cell-link">DOC-2026-12-000901</span>', 'Claro', 'SITE CENTRO', chip('En proceso', 'warning'), 'Sin asignar', '28/12/2026', 'S/ 3,820.00', `<button class="btn btn-secondary btn-sm" data-open-modal="ficha">Abrir ficha</button>`] },
        { tabs: ['en_proceso'], cells: ['<span class="cell-strong cell-link">DOC-2026-12-000899</span>', 'Entel', 'HUANCAYO', chip('En proceso', 'warning'), 'Hanz Vargas', '28/12/2026', 'S/ 4,180.00', `<button class="btn btn-secondary btn-sm" data-open-modal="ficha">Abrir ficha</button>`] },
        { tabs: ['por_documentar'], cells: ['<span class="cell-strong cell-link">DOC-2026-12-000897</span>', 'Entel', 'HUANCAYO', chip('Por documentar', 'info'), 'Hanz Vargas', '29/12/2026', 'S/ 2,440.94', `<button class="btn btn-secondary btn-sm" data-open-modal="ficha">Abrir ficha</button>`] },
        { tabs: ['documentado'], cells: ['<span class="cell-strong cell-link">DOC-2026-12-000888</span>', 'Integratel', 'AREQUIPA', chip('Documentado', 'success'), 'Hanz Vargas', '27/12/2026', 'S/ 1,860.00', `<button class="btn btn-secondary btn-sm" data-open-modal="ficha">Abrir ficha</button>`] },
        { tabs: ['documentado'], cells: ['<span class="cell-strong cell-link">DOC-2026-12-000880</span>', 'PEXT', 'LIMA NORTE', chip('Documentado', 'success'), 'Hanz Vargas', '26/12/2026', 'S/ 1,250.00', `<button class="btn btn-secondary btn-sm" data-open-modal="evidencia">Evidencia</button>`] },
      ],
    },
    material: {
      title: 'Material', desc: 'Catálogo, liquidaciones de técnicos, stock del almacén, entregas y pedidos.', icon: 'fa-boxes-stacked',
      action: 'Asignar material', currency: true,
      tabs: [
        { id: 'bandeja', label: 'Bandeja', count: 1, icon: 'fa-inbox' },
        { id: 'liquidado', label: 'Liquidado', count: 1, icon: 'fa-clipboard-check' },
        { id: 'stock', label: 'Stock', count: 5, icon: 'fa-warehouse' },
        { id: 'entregas', label: 'Entregas', count: 5, icon: 'fa-people-carry-box' },
        { id: 'pedidos', label: 'Pedidos', count: 0, icon: 'fa-clipboard-list' },
      ],
      kpis: [
        { label: 'En bandeja', value: '1', hint: '1 ítem', icon: 'fa-inbox', tint: 'blue' },
        { label: 'Liquidados', value: '1', hint: '5 ítems', icon: 'fa-clipboard-check', tint: 'green' },
        { label: 'Stock disponible', value: '5', hint: '5 ítems', icon: 'fa-warehouse', tint: 'lavender' },
        { label: 'Entregas activas', value: '5', hint: '5 técnicos', icon: 'fa-people-carry-box', tint: 'peach' },
      ],
      columns: ['Fecha', 'CM / PM', 'Site', 'Técnico', 'Código', 'Material', 'Cantidad', ''],
      rows: [
        { tabs: ['bandeja'], cells: ['14/12/2026', chip('CM', 'warning'), 'MOLINO PUEBLO', 'Hanz Pierre Vargas Ramos', '<span class="cell-strong">422</span>', 'THINNER ESTANDAR BLUX', '1 UN', menuBtn([{ label: 'Validar', icon: 'fa-check', attrs: 'data-toast="Liquidación validada"' }, { label: 'Rechazar', icon: 'fa-xmark', danger: true, attrs: 'data-toast="Liquidación rechazada"' }], 'fa-gear')] },
        { tabs: ['liquidado'], cells: ['12/12/2026', chip('PM', 'info'), 'SITE NORTE', 'Carlos Mendoza', '<span class="cell-strong">MAT001</span>', 'CABLE NYY 3x1x35', '12 M', menuBtn([{ label: 'Ver detalle', icon: 'fa-eye', attrs: 'data-toast="Detalle de liquidación"' }], 'fa-eye')] },
        { tabs: ['stock'], cells: ['10/12/2026', '—', 'ALMACÉN', '—', '<span class="cell-strong">MAT002</span>', 'CANALETA 40x25', '20 M', menuBtn([{ label: 'Ver ingresos', icon: 'fa-eye', attrs: 'data-toast="Ingresos del material"' }], 'fa-eye')] },
        { tabs: ['entregas'], cells: ['09/12/2026', '—', 'SITE SUR', 'Luis Torres', '<span class="cell-strong">MAT003</span>', 'PINTURA LATEX', '4 GLN', menuBtn([{ label: 'Ver entregas', icon: 'fa-eye', attrs: 'data-toast="Entregas del técnico"' }], 'fa-eye')] },
        { tabs: ['pedidos'], cells: ['—', '—', '—', '—', '—', 'No hay pedidos pendientes', '—', ''] },
      ],
    },
    liquidaciones: {
      title: 'Liquidaciones', desc: 'Control de refacturables, seguimiento de liquidaciones y cierre mensual.', icon: 'fa-chart-pie',
      action: 'Exportar', currency: true,
      tabs: [
        { id: 'control', label: 'Control', count: 29, icon: 'fa-table-list' },
        { id: 'presentar', label: 'Listo para presentar', count: 7, icon: 'fa-circle-check' },
        { id: 'tramite', label: 'En trámite de cobro', count: 0, icon: 'fa-hourglass-half' },
      ],
      kpis: [
        { label: 'Total del periodo', value: 'S/ 23,414.95', hint: '29 casos', icon: 'fa-coins', tint: 'blue' },
        { label: 'Falta preparar', value: 'S/ 23,414.95', hint: '29 casos', icon: 'fa-triangle-exclamation', tint: 'peach' },
        { label: 'Listo para presentar', value: 'S/ 0.00', hint: '0 casos', icon: 'fa-circle-check', tint: 'green' },
        { label: 'Promedio diario', value: 'S/ 1,801.15', hint: '24.1% del pico', icon: 'fa-calendar-day', tint: 'lavender' },
      ],
      columns: ['N.° Cotización', 'Cliente', 'Mes', 'Estado', 'Monto', 'Responsable', ''],
      rows: [
        { tabs: ['control', 'presentar'], cells: ['<span class="cell-strong cell-link">LIQ-2026-12-001</span>', 'Entel', '2026-12', chip('Listo para presentar', 'success'), 'S/ 11,728.68', 'Hanz Vargas'] },
        { tabs: ['control'], cells: ['<span class="cell-strong cell-link">LIQ-2026-12-002</span>', 'Claro', '2026-12', chip('Falta preparar', 'warning'), 'S/ 8,508.38', 'Ana Salazar'] },
        { tabs: ['control'], cells: ['<span class="cell-strong cell-link">LIQ-2026-12-003</span>', 'Integratel', '2026-12', chip('Falta preparar', 'warning'), 'S/ 3,051.69', 'Luis Torres'] },
        { tabs: ['control'], cells: ['<span class="cell-strong cell-link">LIQ-2026-12-004</span>', 'PEXT', '2026-12', chip('Falta preparar', 'warning'), 'S/ 126.20', 'Luis Torres'] },
      ],
    },
  };

  const DASH_CONTENT = {
    cotizaciones: () => `
      ${kpiStrip([
        { label: 'Total cotizaciones', value: '565', hint: 'S/ 1,247,505.30', icon: 'fa-file-invoice-dollar', tint: 'blue' },
        { label: 'Aprobadas', value: '8', delta: '1.4%', hint: 'S/ 3,698.10', icon: 'fa-circle-check', tint: 'green' },
        { label: 'Pdt. aprobación', value: '239', hint: 'S/ 542,663.98', icon: 'fa-hourglass-half', tint: 'peach' },
        { label: 'En registro', value: '1', hint: 'S/ 126.00', icon: 'fa-pen-to-square', tint: 'yellow' },
        { label: 'Anuladas', value: '317', hint: 'S/ 701,017.22', icon: 'fa-ban', tint: 'rose' },
        { label: 'Pend. WO / Site', value: '117', hint: 'requieren completar datos', icon: 'fa-triangle-exclamation', tint: 'lavender' },
      ])}
      <div class="dash-grid">
        ${card('Cotizaciones por etapa', donutBlock(62, 78, 90, '565', 'total', [
          { label: 'Aprobadas', value: '8 · 1.4%', color: 'var(--success)' },
          { label: 'Pdt. aprobación', value: '239 · 42.3%', color: 'var(--tint-peach-ink)' },
          { label: 'Anuladas', value: '317 · 56.1%', color: 'var(--muted)' },
        ]), { subtitle: 'Distribución del módulo Cotizaciones', footer: ICON('fa-chart-pie') + ' Total 565 registros' })}
        ${card('Monto por etapa', progressRows([
          { label: 'Cotización', value: 126, text: 'S/ 126.00', color: 'var(--chart-2)' },
          { label: 'Pdt. Aprobación', value: 542664, text: 'S/ 542,664', color: 'var(--tint-peach-ink)' },
          { label: 'Aprobadas', value: 3698, text: 'S/ 3,698', color: 'var(--success)' },
          { label: 'Anuladas', value: 701017, text: 'S/ 701,017', color: 'var(--muted)' },
        ]), { subtitle: 'Importe cotizado según la etapa actual', footer: ICON('fa-chart-simple') + ' 4 grupos' })}
        ${card('Cotizaciones por cliente', progressRows([
          { label: 'ENTEL', value: 280, text: '280 · 53%', color: 'var(--accent)' },
          { label: 'CLARO', value: 188, text: '188 · 39%', color: 'var(--tint-peach-ink)' },
          { label: 'INTEGRATEL', value: 61, text: '61 · 9%', color: 'var(--success)' },
          { label: 'PEXT', value: 36, text: '36 · 4%', color: 'var(--tint-lavender-ink)' },
        ]), { subtitle: 'Cuántas cotizaciones hay por cliente / proyecto', footer: ICON('fa-chart-simple') + ' 4 grupos' })}
      </div>`,
    proveedor: () => `
      ${kpiStrip([
        { label: 'Total proveedor', value: '85', hint: 'S/ 184,320.00', icon: 'fa-file-invoice', tint: 'lavender' },
        { label: 'Pendientes', value: '12', hint: 'S/ 14,820.00', icon: 'fa-hourglass-half', tint: 'peach' },
        { label: 'Con voucher', value: '46', hint: 'S/ 78,210.00', icon: 'fa-money-check-dollar', tint: 'blue' },
        { label: 'Con OC', value: '28', hint: 'S/ 62,140.00', icon: 'fa-file-circle-check', tint: 'yellow' },
        { label: 'Con factura', value: '25', hint: 'factura registrada', icon: 'fa-file-invoice-dollar', tint: 'blue' },
        { label: 'Atendidos', value: '41', hint: 'documentos completos', icon: 'fa-circle-check', tint: 'green' },
      ])}
      <div class="dash-grid">
        ${card('Proveedor por etapa', donutBlock(14, 32, 48, '85', 'total', [
          { label: 'Pendiente', value: '12 · 14%', color: 'var(--tint-peach-ink)' },
          { label: 'OC / factura', value: '28 · 33%', color: 'var(--accent)' },
          { label: 'Atendido', value: '41 · 48%', color: 'var(--success)' },
          { label: 'Anulado', value: '4 · 5%', color: 'var(--muted)' },
        ]), { subtitle: 'Estado actual de los casos de Proveedor' })}
        ${card('Documentos del proveedor', progressRows([
          { label: 'Pendiente pago', value: 12, text: '12', color: 'var(--tint-peach-ink)' },
          { label: 'Con voucher', value: 46, text: '46', color: 'var(--accent)' },
          { label: 'Con OC', value: 28, text: '28', color: 'var(--tint-lavender-ink)' },
          { label: 'Con factura', value: 25, text: '25', color: 'var(--accent)' },
          { label: 'Docs completos', value: 41, text: '41', color: 'var(--success)' },
        ]), { subtitle: 'Cuántos casos tienen cada documento' })}
      </div>`,
    compras: () => `
      ${kpiStrip([
        { label: 'Total compras', value: '22', hint: 'S/ 48,230.00', icon: 'fa-cart-shopping', tint: 'blue' },
        { label: 'Activas', value: '18', hint: 'S/ 42,980.00', icon: 'fa-boxes-packing', tint: 'green' },
        { label: 'Anuladas', value: '4', hint: 'S/ 5,250.00', icon: 'fa-ban', tint: 'rose' },
        { label: 'Ticket promedio', value: 'S/ 2,387', hint: 'por compra activa', icon: 'fa-calculator', tint: 'lavender' },
      ])}
      <div class="dash-grid">
        ${card('Compras por estado', donutBlock(82, 100, 100, '22', 'total', [
          { label: 'Activas', value: '18 · 82%', color: 'var(--success)' },
          { label: 'Anuladas', value: '4 · 18%', color: 'var(--muted)' },
        ]), { subtitle: 'Casos que están en el módulo Compras' })}
        ${card('Compras por cliente', barChart([{ label: 'ENTEL', value: 9, cls: 'soft' }, { label: 'CLARO', value: 6 }, { label: 'INTEGRATEL', value: 4, cls: 'lav' }, { label: 'PEXT', value: 3, cls: 'lav' }]), { subtitle: 'Cuántas compras hay por cliente / proyecto' })}
      </div>`,
    'caja-chica': () => `
      ${kpiStrip([
        { label: 'Total solicitudes', value: '31', hint: 'S/ 14,820.00', icon: 'fa-cash-register', tint: 'blue' },
        { label: 'Por validar', value: '3', hint: 'S/ 1,510.00', icon: 'fa-clipboard-check', tint: 'peach' },
        { label: 'En depósito', value: '2', hint: 'S/ 900.00', icon: 'fa-building-columns', tint: 'green' },
        { label: 'Por rendir', value: '5', hint: 'S/ 3,240.00', icon: 'fa-receipt', tint: 'yellow' },
        { label: 'Archivadas', value: '12', hint: 'S/ 6,150.00', icon: 'fa-box-archive', tint: 'lavender' },
        { label: 'Anuladas', value: '2', hint: 'S/ 350.00', icon: 'fa-ban', tint: 'rose' },
      ])}
      <div class="dash-grid">
        ${card('Solicitudes por etapa', donutBlock(10, 18, 34, '31', 'total', [
          { label: 'Validación', value: '3 · 10%', color: 'var(--accent)' },
          { label: 'Depósito', value: '2 · 6%', color: 'var(--success)' },
          { label: 'Por rendir', value: '5 · 16%', color: 'var(--tint-peach-ink)' },
          { label: 'Sustentado', value: '4 · 13%', color: 'var(--tint-lavender-ink)' },
          { label: 'Archivado', value: '12 · 39%', color: 'var(--muted)' },
        ]), { subtitle: 'Distribución de Caja Chica según su etapa actual' })}
        ${card('Solicitudes por proyecto', progressRows([
          { label: 'CLARO', value: 13, text: '13 · S/ 5,820', color: 'var(--tint-rose-ink)' },
          { label: 'ENTEL', value: 9, text: '9 · S/ 4,620', color: 'var(--accent)' },
          { label: 'INTEGRATEL', value: 6, text: '6 · S/ 3,210', color: 'var(--success)' },
          { label: 'PEXT', value: 3, text: '3 · S/ 1,170', color: 'var(--tint-peach-ink)' },
        ]), { subtitle: 'Cuántas solicitudes hay por proyecto' })}
      </div>`,
    operaciones: () => `
      ${kpiStrip([
        { label: 'Total casos', value: '30', hint: 'S/ 128,450.00', icon: 'fa-screwdriver-wrench', tint: 'blue' },
        { label: 'Pdt. programar', value: '12', hint: 'S/ 42,100.00', icon: 'fa-calendar-plus', tint: 'peach' },
        { label: 'En ejecución', value: '7', hint: 'S/ 38,900.00', icon: 'fa-person-digging', tint: 'lavender' },
        { label: 'Culminados', value: '9', hint: 'S/ 41,200.00', icon: 'fa-flag-checkered', tint: 'blue' },
        { label: 'Documentados', value: '24', hint: 'conforme', icon: 'fa-file-image', tint: 'green' },
        { label: 'Extorno', value: '2', hint: 'S/ 6,250.00', icon: 'fa-rotate-left', tint: 'rose' },
      ])}
      <div class="dash-grid">
        ${card('Casos por etapa', donutBlock(40, 63, 93, '30', 'total', [
          { label: 'Pdt. programar', value: '12 · 40%', color: 'var(--tint-peach-ink)' },
          { label: 'En ejecución', value: '7 · 23%', color: 'var(--accent)' },
          { label: 'Culminados', value: '9 · 30%', color: 'var(--success)' },
          { label: 'Extorno', value: '2 · 7%', color: 'var(--danger)' },
        ]), { subtitle: 'Distribución según el estado actual' })}
        ${card('Monto por etapa', progressRows([
          { label: 'Pdt. programar', value: 42100, text: 'S/ 42,100', color: 'var(--tint-peach-ink)' },
          { label: 'En ejecución', value: 38900, text: 'S/ 38,900', color: 'var(--accent)' },
          { label: 'Culminados', value: 41200, text: 'S/ 41,200', color: 'var(--success)' },
          { label: 'Extorno', value: 6250, text: 'S/ 6,250', color: 'var(--danger)' },
        ]), { subtitle: 'Importe de los casos en cada etapa' })}
      </div>`,
    documentacion: () => `
      ${kpiStrip([
        { label: 'Total casos', value: '49', hint: 'S/ 214,900.00', icon: 'fa-folder-open', tint: 'blue' },
        { label: 'En proceso', value: '19', hint: 'S/ 84,300.00', icon: 'fa-person-digging', tint: 'peach' },
        { label: 'Por documentar', value: '6', hint: 'S/ 31,200.00', icon: 'fa-file-pen', tint: 'blue' },
        { label: 'Documentados', value: '24', hint: 'S/ 99,400.00', icon: 'fa-file-circle-check', tint: 'green' },
      ])}
      <div class="dash-grid">
        ${card('Casos por etapa', donutBlock(39, 51, 100, '49', 'total', [
          { label: 'En proceso', value: '19 · 39%', color: 'var(--accent)' },
          { label: 'Por documentar', value: '6 · 12%', color: 'var(--tint-peach-ink)' },
          { label: 'Documentado', value: '24 · 49%', color: 'var(--success)' },
        ]), { subtitle: 'Distribución de Documentación' })}
        ${card('Casos por cliente', progressRows([
          { label: 'CLARO', value: 18, text: '18', color: 'var(--tint-rose-ink)' },
          { label: 'ENTEL', value: 14, text: '14', color: 'var(--accent)' },
          { label: 'INTEGRATEL', value: 10, text: '10', color: 'var(--success)' },
          { label: 'PEXT', value: 7, text: '7', color: 'var(--tint-peach-ink)' },
        ]), { subtitle: 'Cuántos casos hay por cliente / proyecto' })}
      </div>`,
    material: () => `
      ${kpiStrip([
        { label: 'En bandeja', value: '1', hint: '1 ítem', icon: 'fa-inbox', tint: 'blue' },
        { label: 'Liquidados', value: '1', hint: '5 ítems', icon: 'fa-clipboard-check', tint: 'green' },
        { label: 'Stock disponible', value: '5', hint: '5 ítems', icon: 'fa-warehouse', tint: 'lavender' },
        { label: 'Entregas activas', value: '5', hint: '5 técnicos', icon: 'fa-people-carry-box', tint: 'peach' },
      ])}
      <div class="dash-grid">
        ${card('Stock por material', progressRows([
          { label: 'MAT001 Cable', value: 120, text: '120 M', color: 'var(--accent)' },
          { label: 'MAT002 Canaleta', value: 80, text: '80 M', color: 'var(--chart-2)' },
          { label: 'MAT003 Pintura', value: 32, text: '32 GLN', color: 'var(--success)' },
          { label: 'MAT004 Thinner', value: 1, text: '1 UN', color: 'var(--danger)' },
        ]), { subtitle: 'Disponible en almacén' })}
        ${card('Movimientos por tipo', donutBlock(55, 75, 90, '12', 'total', [
          { label: 'Ingresos', value: '6 · 50%', color: 'var(--success)' },
          { label: 'Entregas', value: '4 · 33%', color: 'var(--accent)' },
          { label: 'Liquidaciones', value: '2 · 17%', color: 'var(--tint-peach-ink)' },
        ]), { subtitle: 'Distribución de movimientos del periodo' })}
      </div>`,
    liquidaciones: () => `
      ${kpiStrip([
        { label: 'Total del periodo', value: 'S/ 23,414', hint: '29 casos', icon: 'fa-coins', tint: 'blue' },
        { label: 'Falta preparar', value: 'S/ 23,414', hint: '29 casos', icon: 'fa-triangle-exclamation', tint: 'peach' },
        { label: 'Listo para presentar', value: 'S/ 0.00', hint: '0 casos', icon: 'fa-circle-check', tint: 'green' },
        { label: 'Promedio diario', value: 'S/ 1,801', hint: '24.1% del pico', icon: 'fa-calendar-day', tint: 'lavender' },
      ])}
      <div class="dash-grid">
        ${card('Monto por día', sparkSvg('4,52 20,40 36,46 52,26 68,34 84,18 100,24 118,5', 'line'), { subtitle: 'Evolución diaria del periodo' })}
        ${card('Etapas de liquidación', donutBlock(20, 60, 100, '29', 'casos', [
          { label: 'Falta preparar', value: '29 · 100%', color: 'var(--tint-peach-ink)' },
          { label: 'Listo para presentar', value: '0', color: 'var(--success)' },
        ]), { subtitle: 'Distribución del monto' })}
      </div>`,
  };

  /* ── Páginas ──────────────────────────────────────────────────────────── */
  const PAGES = {};

  PAGES.inicio = () => {
    const mods = ALL_PAGES.filter(p => ['cotizaciones', 'proveedor', 'compras', 'caja-chica', 'operaciones', 'documentacion', 'material', 'liquidaciones', 'flm'].includes(p.id));
    return `
      <section class="hero">
        <div class="eyebrow">Propuesta de rediseño · Diciembre 2026</div>
        <h1>El sistema visual del CRM aplicado a toda la operación de Nucleus.</h1>
        <p>Una entrega de diseño completa: fundamentos, componentes, navegación, módulos, dashboards y ventanas. Fusiona la claridad del CRM con la profundidad funcional y el flujo real de Nucleus.</p>
        <div class="hero-actions">
          <button class="btn btn-primary" data-goto="fundamentos">${ICON('fa-swatchbook')} Ver sistema de diseño</button>
          <button class="btn btn-secondary" data-goto="cotizaciones">${ICON('fa-layer-group')} Explorar módulos</button>
          <button class="btn btn-secondary" data-goto="ventanas">${ICON('fa-window-restore')} Ver ventanas</button>
        </div>
        <div class="hero-pills">
          <span class="hero-pill">${ICON('fa-circle-check')} Tokens claros y oscuros</span>
          <span class="hero-pill">${ICON('fa-circle-check')} Shell flotante estilo CRM</span>
          <span class="hero-pill">${ICON('fa-circle-check')} 9 módulos + FLM</span>
          <span class="hero-pill">${ICON('fa-circle-check')} Dashboards dedicados</span>
          <span class="hero-pill">${ICON('fa-circle-check')} Command palette Ctrl+K</span>
        </div>
      </section>

      <div class="overview-grid">
        ${[
          ['fa-palette', 'Lenguaje visual CRM', 'Inter, fondos degradados suaves, superficies blancas, bordes finos, acento índigo y tarjetas pastel para KPIs.'],
          ['fa-layer-group', 'Estructura Nucleus', 'Menú lateral por grupos, módulos de Gestión, Logística y FLM, con dashboards y flujos reales.'],
          ['fa-window-restore', 'Ventanas unificadas', 'Detalle por pestañas, fichas de sustento, evidencia PEXT, confirmaciones y menús de acciones.'],
          ['fa-bolt', 'Funcionalidades nuevas', 'Command palette, notificaciones, tema oscuro, sidebar colapsable, búsqueda global y filtros persistentes.'],
        ].map(([i,t,p]) => `<article class="overview-card"><div class="ov-icon">${ICON(i)}</div><h3>${t}</h3><p>${p}</p></article>`).join('')}
      </div>

      ${sectionTitle('Fusión de los dos diseños', 'qué se toma de cada lado')}
      <div class="grid-2">
        ${card('Del CRM', `<table class="compare-table"><tr><td>Tipografía y densidad</td><td>Inter, base 13px, títulos con tracking negativo, etiquetas 11–12px.</td></tr><tr><td>Paleta y superficies</td><td>Fondo degradado, panel redondeado, tarjetas planas con borde fino y acento índigo.</td></tr><tr><td>Controles</td><td>Botones píldora, segmented, tabs con contador, chips de estado con punto, menús flotantes.</td></tr><tr><td>KPIs</td><td>Tarjetas con icono pastel, valor tabular, variación y minigráfico.</td></tr><tr><td>Navegación</td><td>Sidebar flotante, topbar con breadcrumb, búsqueda y centro de notificaciones.</td></tr></table>`, { subtitle: 'Lo que se adopta como base del nuevo sistema' })}
        ${card('De Nucleus', `<table class="compare-table"><tr><td>Arquitectura</td><td>Módulos separados: Cotizaciones, Proveedor, Compras, Caja Chica, Operaciones, Documentación, Material, Liquidaciones y FLM.</td></tr><tr><td>Flujos reales</td><td>Etapas de cotización, tránsito, rendición, validación, programación y documentación.</td></tr><tr><td>Tablas</td><td>Filtros por columna, orden, selección múltiple, paginación y acciones por fila.</td></tr><tr><td>Operación</td><td>Ficha de sustento por WO, evidencia fotográfica PEXT, reporte Excel y dashboards por módulo.</td></tr><tr><td>Marca</td><td>Logo símbolo Nucleus, v2.0 y nombres de proyectos FLM.</td></tr></table>`, { subtitle: 'Lo que se conserva y se eleva visualmente' })}
      </div>

      ${sectionTitle('Módulos incluidos en la propuesta', 'clic para abrir cada mockup')}
      <div class="grid-auto">
        ${mods.map(m => `<button type="button" class="overview-card" style="text-align:left;cursor:pointer" data-goto="${m.id}">
          <div class="ov-icon">${ICON(m.icon)}</div><h3>${m.label}</h3><p>Vista de gestión, filtros, tabla y dashboard dedicado.</p>
          <span class="chip chip-info no-dot" style="margin-top:10px">Abrir módulo ${ICON('fa-arrow-right')}</span>
        </button>`).join('')}
      </div>

      ${sectionTitle('Plan de implementación sugerido', 'de la propuesta al código')}
      ${card('', `<div class="timeline">
        ${[['Tokens y tipografía','Definir variables CSS para claro/oscuro, Inter/JetBrains Mono, radios y sombras.'],
           ['Shell y navegación','Sidebar flotante colapsable, topbar con breadcrumb, búsqueda global y notificaciones.'],
           ['Componentes base','Botones, inputs, chips, segmented, tabs, tablas, menús y modales compartidos.'],
           ['Módulos de Gestión','Aplicar el rediseño módulo por módulo, manteniendo APIs y flujos actuales.'],
           ['Dashboards y FLM','Integrar dashboards dedicados y armonizar SLA, Tickets y Dash de FLM.'],
           ['QA visual y despliegue','Revisar responsive, modo oscuro, accesibilidad y pruebas de navegador.']
        ].map(([t,d],i) => `<div class="timeline-step"><div class="timeline-dot">${i+1}</div><div><h4>${t}</h4><p>${d}</p></div></div>`).join('')}
      </div>`)}
    `;
  };

  PAGES.fundamentos = () => `
    ${pageHead({ title: 'Fundamentos', desc: 'Tokens, color, tipografía, espaciado, radios, sombras e iconografía. Todo el sistema se controla desde variables CSS.', crumbs: ['Sistema de diseño', 'Fundamentos'] })}

    ${sectionTitle('Paleta de color', 'claro · extraída del CRM')}
    <div class="swatches">
      ${[
        ['Fondo app', 'linear-gradient(165deg,#eef0f4,#e8e7f0,#eceef2)', '--app-bg'],
        ['Superficie', '#ffffff', '--surface'],
        ['Superficie 2', '#f6f7f9', '--surface-2'],
        ['Borde', '#ebedf0', '--border'],
        ['Texto', '#14161b', '--text'],
        ['Texto 2', '#3d434d', '--text-2'],
        ['Muted', '#7a808b', '--muted'],
        ['Acento', '#3b5bdb', '--accent'],
        ['Éxito', '#14804a', '--success'],
        ['Advertencia', '#b45c0c', '--warning'],
        ['Peligro', '#c8323a', '--danger'],
        ['Chart 2', '#8299ea', '--chart-2'],
      ].map(([n,c,v]) => `<div class="swatch"><div class="swatch-color" style="background:${c}"></div><div class="swatch-info"><strong>${n}</strong><span>${v}</span></div></div>`).join('')}
    </div>

    ${sectionTitle('Tonos pastel para KPIs y estados')}
    <div class="swatches">
      ${[['Verde','--tint-green','--tint-green-ink'],['Durazno','--tint-peach','--tint-peach-ink'],['Lavanda','--tint-lavender','--tint-lavender-ink'],['Amarillo','--tint-yellow','--tint-yellow-ink'],['Azul','--tint-blue','--tint-blue-ink'],['Rosa','--tint-rose','--tint-rose-ink']].map(([n,bg,ink]) => `<div class="swatch"><div class="swatch-color" style="background:var(${bg});display:grid;place-items:center;color:var(${ink});font-size:12px;font-weight:700">Aa</div><div class="swatch-info"><strong>${n}</strong><span>${bg} · ${ink}</span></div></div>`).join('')}
    </div>

    <div class="grid-2" style="margin-top:16px">
      ${card('Tipografía', `<div>
        ${[
          ['Display / 26px / 700', '<span style="font-size:26px;font-weight:700;letter-spacing:-.03em">Nucleus v2.0</span>'],
          ['Título / 18px / 700', '<span style="font-size:18px;font-weight:700;letter-spacing:-.02em">Flujo de cotizaciones</span>'],
          ['Card / 14px / 650', '<span style="font-size:14px;font-weight:650">Cotizaciones por etapa</span>'],
          ['Body / 13px / 400', '<span style="font-size:13px">Control de servicio técnico y documentación operativa.</span>'],
          ['Label / 12.5px / 600', '<span style="font-size:12.5px;font-weight:600;color:var(--text-2)">N.° WO</span>'],
          ['Caption / 11.5px / 400', '<span style="font-size:11.5px;color:var(--muted)">Actualizado hace 4 minutos</span>'],
          ['Mono / 12px', '<span class="mono" style="font-size:12px">CM-20261228-00000148</span>'],
        ].map(([m,s]) => `<div class="type-row"><div class="type-meta">${m}</div><div class="type-sample">${s}</div></div>`).join('')}
      </div>`, { subtitle: 'Inter para interfaz · JetBrains Mono para códigos y evidencias' })}
      ${card('Tokens semánticos', `<table class="token-table">
        ${[
          ['--surface', 'Fondo de tarjetas, tablas y modales'],
          ['--surface-2', 'Fondo de inputs, controles y filas alternas'],
          ['--border', 'Borde fino de tarjetas, tablas y separadores'],
          ['--border-strong', 'Hover de inputs y bordes activos'],
          ['--text / --text-2', 'Títulos y texto secundario'],
          ['--muted', 'Etiquetas, ayudas y metadatos'],
          ['--accent', 'Enlaces, foco, selección y énfasis'],
          ['--success / --warning / --danger', 'Estados semánticos y feedback'],
          ['--radius-sm / md / lg / xl', '8 · 10 · 14 · 18 px'],
          ['--shadow-soft / shell / pop', 'Tarjetas activas · panel · modales'],
        ].map(([k,v]) => `<tr><td>${k}</td><td>${v}</td></tr>`).join('')}
      </table>`, { subtitle: 'Variables CSS equivalentes a los tokens de Tailwind del CRM' })}
    </div>

    <div class="grid-3" style="margin-top:16px">
      ${card('Radios', `<div class="radius-demo">
        ${[['8','8px'],['10','10px'],['14','14px'],['18','18px'],['999','full']].map(([l,r]) => `<div class="radius-box" style="border-radius:${r};${r==='999'?'width:64px;height:34px':''}">${l}</div>`).join('')}
      </div>`, { subtitle: 'Cápsulas para botones y chips, 14px para tarjetas, 18px para modales' })}
      ${card('Sombras', `<div class="shadow-demo">
        <div class="shadow-box" style="box-shadow:var(--shadow-soft)">soft</div>
        <div class="shadow-box" style="box-shadow:var(--shadow-shell)">shell</div>
        <div class="shadow-box" style="box-shadow:var(--shadow-pop)">pop</div>
      </div>`, { subtitle: 'Sutiles, enfocadas en separar capas sin ruido' })}
      ${card('Espaciado', `<div style="display:grid;gap:8px;font-size:12px">
        ${[4,8,12,16,20,24,32].map(n => `<div style="display:flex;align-items:center;gap:10px"><span class="mono muted" style="width:30px">${n}px</span><span style="height:10px;width:${n*4}px;background:var(--accent-soft);border:1px solid color-mix(in srgb,var(--accent) 30%, transparent);border-radius:999px"></span></div>`).join('')}
      </div>`, { subtitle: 'Escala base de 4 px' })}
    </div>

    ${sectionTitle('Iconografía', 'Font Awesome 6 · trazo limpio y tamaño 12–16 px')}
    ${card('', `<div class="icon-grid">${['fa-file-invoice-dollar','fa-file-invoice','fa-cart-shopping','fa-cash-register','fa-screwdriver-wrench','fa-folder-open','fa-boxes-stacked','fa-chart-pie','fa-tower-cell','fa-ticket','fa-truck-ramp-box','fa-gas-pump','fa-users-gear','fa-calendar-check','fa-magnifying-glass','fa-bell','fa-gear','fa-arrow-right','fa-download','fa-upload','fa-circle-check','fa-triangle-exclamation','fa-clock-rotate-left','fa-ellipsis-vertical'].map(i => `<div class="icon-cell">${ICON(i)}<span>${i.replace('fa-','')}</span></div>`).join('')}</div>`)}
  `;

  PAGES.componentes = () => `
    ${pageHead({ title: 'Componentes', desc: 'Catálogo de controles reutilizables con todos sus estados, variantes y tamaños.', crumbs: ['Sistema de diseño', 'Componentes'] })}

    ${sectionTitle('Botones', 'variantes, tamaños y estados')}
    ${card('', `
      <div class="stack">
        <div class="row">
          <button class="btn btn-primary">${ICON('fa-plus')} Acción principal</button>
          <button class="btn btn-secondary">${ICON('fa-filter')} Secundario</button>
          <button class="btn btn-ghost">${ICON('fa-xmark')} Ghost</button>
          <button class="btn btn-danger">${ICON('fa-ban')} Peligro</button>
          <button class="btn btn-success">${ICON('fa-check')} Guardar</button>
          <button class="btn btn-soft">${ICON('fa-bolt')} Soft</button>
        </div>
        <div class="row">
          <button class="btn btn-primary btn-lg">Grande · 40px</button>
          <button class="btn btn-primary">Normal · 36px</button>
          <button class="btn btn-primary btn-sm">Pequeño · 28px</button>
          <button class="btn btn-primary" disabled>Deshabilitado</button>
        </div>
        <div class="row">
          <button class="icon-btn">${ICON('fa-magnifying-glass')}</button>
          <button class="icon-btn">${ICON('fa-moon')}</button>
          <button class="icon-btn">${ICON('fa-bell')}<span class="dot-red"></span></button>
          <button class="icon-btn menu-btn">${ICON('fa-gear')}</button>
          <button class="btn btn-secondary btn-round">${ICON('fa-download')}</button>
          <button class="btn btn-primary btn-round">${ICON('fa-plus')}</button>
        </div>
      </div>`, { subtitle: 'Siempre píldora; una sola acción principal por contexto' })}

    <div class="grid-2">
      ${card('Campos de formulario', `<div class="stack">
        <label class="field"><span class="field-label">Nombre del sitio</span><input class="input" placeholder="Ej. HUAWEI CENTRO SATIPO"></label>
        <label class="field"><span class="field-label">Estado</span><select class="select"><option>Aprobado</option><option>Pdt. Aprobación</option><option>Anulado</option></select></label>
        <label class="field"><span class="field-label">Correo de validación</span><input class="input input-error" value="archivo-invalido.exe"><span class="field-error">${ICON('fa-circle-exclamation')} Adjunta un archivo .msg, PDF o imagen.</span></label>
        <label class="field"><span class="field-label">Observación</span><textarea class="textarea" placeholder="Escribe una observación opcional…"></textarea><span class="field-hint">Máximo 300 caracteres.</span></label>
        <label class="search-pill" style="max-width:none"><i class="fa-solid fa-magnifying-glass"></i><input placeholder="Buscar ticket, site u operador…"></label>
        <div class="row">
          <label class="check-row"><input type="checkbox" checked> Incluir históricos</label>
          <label class="switch"><input type="checkbox" checked><span class="switch-track"></span> Modo regularización</label>
        </div>
      </div>`, { subtitle: 'Altura 36 px, radio 10 px, foco visible con halo suave' })}
      ${card('Chips y estados', `<div class="stack">
        <div class="row">${chip('Aprobado','success')}${chip('En ejecución','info')}${chip('Pendiente','warning')}${chip('Anulado','muted')}${chip('Observado','danger')}${chip('Borrador','neutral')}${chip('Prioridad P1','info')}${chip('CM','warning')}</div>
        <div class="alert alert-success">${ICON('fa-circle-check')}<div><strong>Guardado.</strong> Los cambios se registraron correctamente.</div></div>
        <div class="alert alert-info">${ICON('fa-circle-info')}<div><strong>Dato informativo.</strong> El Excel se actualizó a las 12:37 p. m.</div></div>
        <div class="alert alert-warning">${ICON('fa-triangle-exclamation')}<div><strong>Atención.</strong> Faltan 3 documentos por adjuntar.</div></div>
        <div class="alert alert-danger">${ICON('fa-circle-xmark')}<div><strong>Error.</strong> La sesión venció, vuelve a ingresar.</div></div>
      </div>`, { subtitle: 'Pastillas de 22 px con punto; alertas de 12 px de radio' })}
    </div>

    ${sectionTitle('Tabs, segmented y filtros')}
    ${card('', `
      <div class="stack">
        <div class="pill-tabs">
          <button class="pill-tab active">${ICON('fa-table-list')} Todos <span class="count">699</span></button>
          <button class="pill-tab">${ICON('fa-hourglass-half')} dispatched <span class="count">31</span></button>
          <button class="pill-tab">${ICON('fa-check')} completed <span class="count">3</span></button>
          <button class="pill-tab">${ICON('fa-ban')} canceled <span class="count">107</span></button>
        </div>
        <div class="row">
          <div class="segmented segmented-dark">
            <button class="active">${ICON('fa-table-list')} Gestión</button>
            <button>${ICON('fa-chart-line')} Dash</button>
          </div>
          <div class="segmented">
            <button>${ICON('fa-stopwatch')} SLA</button>
            <button class="active">${ICON('fa-list')} Tickets</button>
            <button>${ICON('fa-chart-line')} Dash</button>
          </div>
          <button class="btn btn-secondary btn-sm">${ICON('fa-filter')} Filtros <span class="chip chip-muted no-dot" style="height:18px">3</span></button>
          <button class="btn btn-secondary btn-sm">Todos los proyectos ${ICON('fa-chevron-down')}</button>
        </div>
      </div>`, { subtitle: 'Pestañas en píldora con contador y switch de modo por módulo' })}

    ${sectionTitle('KPIs y tarjetas', 'pastel, variación y minigráfico')}
    ${kpiStrip([
      { label: 'Cumplimiento de SLA', value: '89.8%', delta: '+2.1%', hint: '876 cumplen · 100 no cumplen', icon: 'fa-stopwatch', tint: 'peach' },
      { label: 'Vencidos abiertos', value: '81', delta: '1.5%', hint: 'pasaron su SLA Hour', icon: 'fa-triangle-exclamation', tint: 'rose' },
      { label: 'Por vencer', value: '1', hint: 'queda ≤ 25% o ≤ 60 min', icon: 'fa-hourglass-half', tint: 'yellow' },
      { label: 'En plazo', value: '7', delta: '+1', hint: 'con tiempo de sobra', icon: 'fa-circle-check', tint: 'green' },
    ], 'cols-4')}

    <div class="grid-3">
      ${card('Tarjeta simple', `<p class="text-2" style="line-height:1.6">Superficie blanca, borde fino, radio 14 px. Ideal para agrupar información relacionada y separar secciones del flujo.</p>`, { title: 'Título de tarjeta', subtitle: 'Subtítulo o descripción breve', footer: ICON('fa-circle-info') + ' Pie opcional' })}
      ${card('Mini gráfico', barChart([{ label: 'L', value: 44, cls: 'soft' }, { label: 'M', value: 22 }, { label: 'X', value: 18 }, { label: 'J', value: 38, cls: 'soft' }, { label: 'V', value: 82 }, { label: 'S', value: 60, cls: 'lav' }]), { subtitle: 'Barras CSS ligeras para tendencias' })}
      ${card('Progreso', progressRows([{ label: 'Validación', value: 92, text: '92%', color: 'var(--accent)' }, { label: 'Depósito', value: 64, text: '64%', color: 'var(--success)' }, { label: 'Rendición', value: 38, text: '38%', color: 'var(--tint-peach-ink)' }, { label: 'Archivo', value: 18, text: '18%', color: 'var(--muted)' }]), { subtitle: 'Barras horizontales con valor' })}
    </div>

    ${sectionTitle('Otros controles')}
    <div class="grid-2">
      ${card('Menú de acciones', `<div class="row"><div class="menu-wrap open" style="position:relative"><button class="icon-btn btn-round btn-sm menu-btn">${ICON('fa-ellipsis')}</button><div class="menu-panel" style="position:static;display:block;margin-top:6px"><button class="menu-item">${ICON('fa-pen')} Editar</button><button class="menu-item">${ICON('fa-copy')} Duplicar</button><div class="menu-sep"></div><button class="menu-item danger">${ICON('fa-ban')} Anular</button></div></div></div>`, { subtitle: 'Menú desplegable para acciones secundarias' })}
      ${card('Modales y notificaciones', `<div class="row"><button class="btn btn-secondary btn-sm" data-open-modal="ticket">${ICON('fa-window-restore')} Abrir detalle</button><button class="btn btn-secondary btn-sm" data-open-modal="confirm">${ICON('fa-triangle-exclamation')} Confirmar</button><button class="btn btn-secondary btn-sm" data-toast="Cambios guardados">${ICON('fa-bell')} Probar toast</button></div>`, { subtitle: 'Capas por encima del shell, con fondo atenuado y blur' })}
    </div>
  `;

  PAGES.navegacion = () => `
    ${pageHead({ title: 'Navegación y shell', desc: 'El marco de la aplicación: sidebar flotante, topbar con breadcrumb, búsqueda global y notificaciones.', crumbs: ['Sistema de diseño', 'Navegación'] })}

    <div class="grid-2">
      ${card('Menú lateral', `<div class="stack">
        <p class="text-2" style="line-height:1.6">Fondo sobre el degradado general, ancho 244 px y estado colapsado de 68 px. El elemento activo es una pastilla blanca con sombra suave; los grupos se separan con etiquetas de 11.5 px.</p>
        <ul style="display:flex;flex-direction:column;gap:4px">
          <li class="sb-link active" style="pointer-events:none">${ICON('fa-file-invoice-dollar')}<span>Cotizaciones</span><span class="sb-badge">8</span></li>
          <li class="sb-link" style="pointer-events:none">${ICON('fa-cash-register')}<span>Caja Chica</span><span class="sb-badge">3</span></li>
          <li class="sb-link" style="pointer-events:none">${ICON('fa-screwdriver-wrench')}<span>Operaciones</span></li>
        </ul>
        <div class="row"><button class="btn btn-secondary btn-sm" id="demo-collapse">${ICON('fa-table-columns')} Probar menú colapsado</button><span class="muted" style="font-size:11.5px">También funciona con el botón del sidebar</span></div>
      </div>`, { subtitle: 'Estructura por grupos: Proyecto, Módulos, Logística y Diseño aplicado' })}
      ${card('Barra superior', `<div class="stack">
        <p class="text-2" style="line-height:1.6">Breadcrumb dinámico del módulo actual, buscador global con atajo <strong>Ctrl + K</strong>, cambio de tema y campana de notificaciones con indicador.</p>
        <div class="row">
          <button class="btn btn-secondary btn-sm" id="demo-palette">${ICON('fa-magnifying-glass')} Abrir command palette</button>
          <button class="btn btn-secondary btn-sm" id="demo-notif">${ICON('fa-bell')} Ver notificaciones</button>
          <button class="btn btn-secondary btn-sm" id="demo-theme">${ICON('fa-moon')} Cambiar tema</button>
        </div>
        <div class="code-block">Ctrl + K  →  Buscar módulos, componentes y acciones
Esc       →  Cerrar modal, menú o búsqueda</div>
      </div>`, { subtitle: 'Patrón tomado del CRM: barra de 60 px y acciones a la derecha' })}
    </div>

    ${sectionTitle('Estructura de pantalla', 'anatomía del shell')}
    ${card('', `<div class="grid-3">
      ${[['1 · Sidebar', 'Marca Nucleus, grupos con etiquetas, enlaces con icono, contador de pendientes y usuario al pie.'], ['2 · Topbar', 'Breadcrumb con icono, buscador con atajo, tema y notificaciones.'], ['3 · Contenido', 'Ancho máximo 1320 px, padding 28/32 px y scroll independiente.'], ['4 · Encabezado', 'Título de 26 px, descripción corta y acciones contextuales a la derecha.'], ['5 · Cuerpo', 'KPIs, toolbar, tabs, tabla y paginación dentro de tarjetas blancas.'], ['6 · Capas', 'Menús, modal, command palette y toasts por encima del shell.']].map(([t,d]) => `<div class="overview-card"><h3>${t}</h3><p>${d}</p></div>`).join('')}
    </div>`)}
  `;

  function moduleHeader(key) {
    const spec = MODULES[key];
    const mode = state.moduleMode[key] || 'gestion';
    return pageHead({
      title: `${spec.icon.startsWith('fa-') ? `<span style="color:var(--accent);font-size:20px">${ICON(spec.icon)}</span>` : ''} ${spec.title}`,
      desc: spec.desc,
      crumbs: ['Módulos', spec.title],
      actions: `<div class="segmented segmented-dark">
        <button class="${mode !== 'dash' ? 'active' : ''}" data-mod-mode="gestion" data-module="${key}">${ICON('fa-table-list')} Gestión</button>
        <button class="${mode === 'dash' ? 'active' : ''}" data-mod-mode="dash" data-module="${key}">${ICON('fa-chart-line')} Dash</button>
      </div>`,
    });
  }

  function renderModule(key) {
    const spec = MODULES[key];
    const mode = state.moduleMode[key] || 'gestion';
    if (mode === 'dash') {
      return `${moduleHeader(key)}${(DASH_CONTENT[key] || (() => ''))()}`;
    }
    const activeTab = state.moduleTab[key] || spec.tabs[0].id;
    const rows = spec.rows.filter(r => r.tabs.includes(activeTab));
    return `${moduleHeader(key)}
      <div class="module-toolbar">
        <label class="search-pill"><i class="fa-solid fa-magnifying-glass"></i><input placeholder="Buscar N.° cotización, site o técnico…"></label>
        <button class="btn btn-secondary btn-sm">${ICON('fa-filter')} Filtros <span class="chip chip-muted no-dot" style="height:18px">2</span></button>
        <button class="btn btn-secondary btn-sm">${ICON('fa-building')} Todos los proyectos</button>
        <button class="btn btn-secondary btn-sm" data-toast="Exportando a Excel…">${ICON('fa-file-excel')} Excel</button>
        ${menuBtn([{ label: 'Columnas', icon: 'fa-columns' }, { label: 'Exportar todo', icon: 'fa-download' }, { label: 'Opciones del módulo', icon: 'fa-gear' }], 'fa-gear')}
        <button class="btn btn-primary btn-sm" ${key === 'cotizaciones' ? 'data-open-modal="nuevaCotizacion"' : 'data-toast="Acción del módulo"'}>${ICON('fa-plus')} ${spec.action}</button>
      </div>
      ${spec.kpis ? kpiStrip(spec.kpis, spec.kpis.length >= 5 ? 'cols-5' : 'cols-4') : ''}
      <div class="pill-tabs module-nav-tabs" role="tablist">
        ${spec.tabs.map(t => `<button type="button" class="pill-tab${t.id === activeTab ? ' active' : ''}" data-mod-tab="${t.id}" data-module="${key}">${t.icon ? ICON(t.icon) : ''} ${t.label} <span class="count">${t.count}</span></button>`).join('')}
      </div>
      <section class="card module-table-card">
        <div class="card-head with-divider">
          <div class="card-head-text"><h3>${spec.tabs.find(t => t.id === activeTab)?.label || 'Registros'}</h3><p>${spec.desc}</p></div>
          <div class="menu-wrap"><button class="btn btn-secondary btn-sm">Ordenar ${ICON('fa-arrow-down-wide-short')}</button></div>
        </div>
        <div class="table-wrap"><table class="ds-table">
          <thead><tr>${spec.columns.map(c => `<th>${c}</th>`).join('')}</tr></thead>
          <tbody>
            ${rows.length ? rows.map(r => `<tr>${r.cells.map(c => `<td>${c}</td>`).join('')}${spec.columns[spec.columns.length - 1] === '' && r.cells.length < spec.columns.length ? `<td class="cell-actions">${menuBtn([{ label: 'Ver detalle', icon: 'fa-eye', attrs: 'data-open-modal="ficha"' }, { label: 'Editar', icon: 'fa-pen', attrs: 'data-toast="Editando registro"' }, { label: 'Anular', icon: 'fa-ban', danger: true, attrs: 'data-toast="Registro anulado"' }])}</td>` : ''}</tr>`).join('') : `<tr><td class="empty" colspan="${spec.columns.length}">No hay registros en esta etapa.</td></tr>`}
          </tbody>
        </table></div>
        <div class="table-footer"><span>Mostrando ${rows.length} de ${spec.tabs.find(t => t.id === activeTab)?.count || rows.length} registros</span><div class="pager"><button disabled>${ICON('fa-chevron-left')}</button><button class="active">1</button><button>2</button><button>3</button><button>${ICON('fa-chevron-right')}</button></div></div>
      </section>`;
  }

  ['cotizaciones','proveedor','compras','caja-chica','operaciones','documentacion','material','liquidaciones'].forEach(key => {
    PAGES[key] = () => renderModule(key);
  });

  /* ── FLM ─────────────────────────────────────────────────────────────── */
  PAGES.flm = () => {
    const view = state.flmView;
    const project = state.flmProject;
    const names = { claro: 'Claro', entel: 'Entel', integratel: 'Integratel', pext: 'PEXT' };
    const projectLabel = names[project] || 'Claro';
    const bar = `<div class="module-toolbar flm-bar">
      <label class="search-pill"><i class="fa-solid fa-magnifying-glass"></i><input placeholder="Buscar ticket, site, operador o WO"></label>
      <div class="segmented segmented-dark">
        <button class="${view === 'sla' ? 'active' : ''}" data-flm-view="sla">${ICON('fa-stopwatch')} SLA</button>
        <button class="${view === 'tickets' ? 'active' : ''}" data-flm-view="tickets">${ICON('fa-list')} Tickets</button>
        <button class="${view === 'dash' ? 'active' : ''}" data-flm-view="dash">${ICON('fa-chart-line')} Dash</button>
      </div>
      <div class="segmented">
        ${Object.entries(names).map(([k, n]) => `<button class="${project === k ? 'active' : ''}" data-flm-project="${k}">${n}</button>`).join('')}
      </div>
      <button class="btn btn-secondary btn-sm" data-toast="Exportando vista FLM…">${ICON('fa-file-excel')} Excel</button>
    </div>`;

    let body = '';
    if (view === 'sla') {
      body = `
        ${kpiStrip([
          { label: 'Cumplimiento', value: '89.8%', delta: '+2.1%', hint: '876 cumplen · 100 no cumplen', icon: 'fa-bullseye', tint: 'peach' },
          { label: 'Vencidos abiertos', value: '81', delta: '1.5%', hint: 'pasaron su SLA Hour', icon: 'fa-triangle-exclamation', tint: 'rose' },
          { label: 'Por vencer', value: '1', hint: 'queda ≤ 25% o ≤ 60 min', icon: 'fa-hourglass-half', tint: 'yellow' },
          { label: 'En plazo', value: '7', delta: '+1', hint: 'con tiempo de sobra', icon: 'fa-circle-check', tint: 'green' },
          { label: 'Sin medir', value: '0', hint: 'sin inicio · 0 con SLA en 0', icon: 'fa-circle-minus', tint: 'blue' },
        ], 'cols-5')}
        ${card('', `<div class="between" style="margin-bottom:10px"><div class="pill-tabs"><button class="pill-tab active">${ICON('fa-calendar-day')} Diciembre 2026</button><button class="pill-tab">${ICON('fa-filter')} Abiertos</button></div><span class="muted" style="font-size:11.5px">${ICON('fa-file-excel')} Excel actualizado 29/12/2026 12:37 p. m.</span></div>
        <div class="table-wrap"><table class="ds-table">
          <thead><tr><th>Ticket / Site</th><th>Tipo</th><th>Task Category</th><th>FM Office</th><th>Técnico asignado</th><th>Dispatch Time</th><th>SLA Status</th><th>Timer</th></tr></thead>
          <tbody>
            ${[
              ['CM-20261229-00000156','ACOSTAMBO','CM','TX','HUAWEI CENTRO HUÁNUCO','HUAMANÍ LAZO RODRIGO JORDÁN','2026-12-29 10:01','normal','6 h 30 min','78%'],
              ['CM-20261229-00000112','NAT CONSOLIDACIONES 2','CM','Caida','HUAWEI LIMA OESTE','CARLOS ANDRÉS VELAZCO CÁBRERA','2026-12-29 10:57','sla_violation','3 h 30 min','119%'],
              ['CM-20261229-00000076','TOCACHE','CM','Caida','HUAWEI CENTRO TINGO MARÍA','Jéiner Ñaupa Fernández','2026-12-29 06:43','sla_violation','7 h 40 min','109%'],
              ['CM-20261229-00000044','FLOR DE UMARÍ','CM','Caida','HUAWEI CENTRO TINGO MARÍA','JULIO VARGAS VÁSQUEZ','2026-12-29 05:19','sla_violation','8 h','122%'],
            ].map(r => `<tr>
              <td><span class="cell-strong cell-link">${r[0]}</span><span class="cell-sub">${r[1]}</span></td>
              <td>${chip(r[2], 'warning')}</td><td>${r[3]}</td><td>${r[4]}</td><td>${r[5]}</td><td>${r[6]}</td>
              <td>${chip(r[7] === 'normal' ? 'normal' : 'sla_violation', r[7] === 'normal' ? 'success' : 'danger')}</td>
              <td><strong>${r[8]}</strong><span class="cell-sub">${r[9]} del objetivo</span></td>
            </tr>`).join('')}
          </tbody>
        </table></div>`)}
      `;
    } else if (view === 'tickets') {
      body = `
        <div class="pill-tabs" style="margin-bottom:12px">
          <button class="pill-tab active">${ICON('fa-table-list')} Todos <span class="count">10,188</span></button>
          <button class="pill-tab">${ICON('fa-truck-fast')} dispatched <span class="count">47</span></button>
          <button class="pill-tab">${ICON('fa-circle-check')} accepted <span class="count">6</span></button>
          <button class="pill-tab">${ICON('fa-screwdriver-wrench')} inprocess <span class="count">69</span></button>
          <button class="pill-tab">${ICON('fa-flag-checkered')} completed <span class="count">3,665</span></button>
          <button class="pill-tab">${ICON('fa-lock')} closed <span class="count">378</span></button>
          <button class="pill-tab">${ICON('fa-ban')} canceled <span class="count">6,023</span></button>
        </div>
        <section class="card module-table-card"><div class="table-wrap"><table class="ds-table">
          <thead><tr><th>TICKET ID</th><th>TASK STATUS</th><th>TASK TYPE</th><th>SITE NAME</th><th>FM OFFICE SITE</th><th>ASSIGN TO FME</th><th>TASK CATEGORY</th><th>FAULT LEVEL</th><th>DISPATCH TIME</th></tr></thead>
          <tbody>
            ${[
              ['CM-20261228-00000203','Canceled','CM','RIO COLORADO','HUAWEI CENTRO LA MERCED','—','Corte,Energía','2-High','2026-12-28 14:10'],
              ['CM-20261228-00000204','Canceled','CM','LLAYLLA','HUAWEI CENTRO SATIPO','—','Corte,Energía','2-High','2026-12-28 13:45'],
              ['CM-20261228-00000205','Canceled','CM','RIO NEGRO','HUAWEI CENTRO SATIPO','—','Corte,Energía','2-High','2026-12-28 12:28'],
              ['CM-20261228-00000206','Inprocess','CM','ESTADIO PICHANAKI','HUAWEI CENTRO LA MERCED','RUBÉN PAREDES CABALLERO','Corte,Energía','1-Critical','2026-12-28 11:16'],
              ['CM-20261228-00000207','Completed','CM','RIO TAMBO','HUAWEI CENTRO SATIPO','JULIO VARGAS VÁSQUEZ','Corte,Energía','2-High','2026-12-28 10:05'],
            ].map(r => `<tr><td><span class="cell-strong cell-link">${r[0]}</span></td><td>${chip(r[1], r[1] === 'Canceled' ? 'muted' : r[1] === 'Inprocess' ? 'info' : r[1] === 'Completed' ? 'success' : 'warning')}</td><td>${r[2]}</td><td>${r[3]}</td><td>${r[4]}</td><td>${r[5]}</td><td>${r[6]}</td><td>${chip(r[7], r[7].includes('Critical') ? 'danger' : 'success')}</td><td>${r[8]}</td></tr>`).join('')}
          </tbody>
        </table></div></section>`;
    } else {
      body = `
        <div class="flm-board-title"><h2>FLM · ${projectLabel}</h2><p>Operación diaria CM · SLA, backlog y causa raíz</p></div>
        <div class="flm-filters">
          <div class="segmented segmented-dark"><button>7 días</button><button class="active">15 días</button><button>30 días</button><button>45 días</button></div>
          ${[['Región','Todas'],['FM Office','Todas'],['Contrata','Todas'],['Técnico','Todos']].map(([l,v]) => `<label class="field"><span class="field-label">${l}</span><select class="select"><option>${v}</option></select></label>`).join('')}
          <label class="check-row" style="height:32px"><input type="checkbox"> Incluir sin despachar</label>
        </div>
        <div class="dor-kpi-row">
          ${[
            ['Cumplimiento de SLA','90.8%','+2.1%','good','426 de 469 dentro del SLA · meta 95%','line'],
            ['Cierre desde el despacho','40.3%','1.2 pp','bad','Mismo día: 40.3% · Al 2.º día: 26.7%','orange'],
            ['Eficiencia (tickets por técnico al día)','2.8','0.1','good','460 atendidos · 16.3 técnicos por día','line'],
            ['Backlog al corte','5','3','good','Línea base Lima 10 · Centro 24','orange'],
            ['Flujo del periodo','492','','good','Despachados 492 · Cerrados 469','line'],
            ['Tickets en parada de reloj','48','','good','De 94 abiertos al corte · 1 con parada retirada','green'],
          ].map(([t,v,d,cls,h,color]) => `<article class="dor-card">
            <h3>${t}</h3>
            <div class="big">${v}${d ? `<span class="delta ${cls}">${cls === 'good' ? '▲' : '▼'} ${d}</span>` : ''}</div>
            ${sparkSvg('4,52 20,38 36,44 52,24 68,32 84,16 100,22 118,6', 'line ' + (color === 'orange' ? '' : ''))}
            <p>${h}</p>
          </article>`).join('')}
        </div>
        <div class="dor-chart-pair">
          ${card('Cumplimiento de SLA por día', `<div class="between" style="margin-bottom:6px"><span class="chip chip-success">Meta ≥ 95%</span><div class="segmented"><button class="active">Del día</button><button>Acumulado</button></div></div>${sparkSvg('4,46 20,34 36,42 52,22 68,30 84,14 100,24 118,8', 'line green')}`, { subtitle: 'Tickets completados cada día dentro del SLA' })}
          ${card('SLA promedio del periodo', `<div class="between"><div><div class="big" style="font-size:28px;font-weight:700">85%</div><p class="muted" style="font-size:11.5px">Todos los cierres del periodo con los filtros activos</p></div><div class="donut" style="--p:85;--p2:100%;--p3:100%;width:112px;height:112px"><div class="donut-center"><strong style="font-size:17px">85%</strong></div></div></div>`, { subtitle: 'Distribución acumulada' })}
        </div>
        <div class="dor-chart-pair">
          ${card('Evolución del backlog', sparkSvg('4,50 20,42 36,46 52,36 68,32 84,26 100,30 118,22', 'orange'), { subtitle: 'Tickets sin completar al cierre de cada día' })}
          ${card('Antigüedad del backlog', barChart([{ label: '0-1d', value: 18, cls: 'soft' }, { label: '2-3d', value: 10 }, { label: '4-7d', value: 6, cls: 'lav' }, { label: '8-15d', value: 3, cls: 'lav' }, { label: '+15d', value: 1, cls: 'lav' }]), { subtitle: 'Días abiertos desde la creación' })}
        </div>`;
    }
    return `${pageHead({ title: 'FLM', desc: 'Operación FLM con una barra compartida para SLA, Tickets y Dash.', crumbs: ['Módulos', 'FLM'], actions: `<button class="btn btn-secondary btn-sm" data-toast="Configuración FLM">${ICON('fa-gear')} Configuración</button>` })}${bar}${body}`;
  };

  /* ── Dashboards gallery ──────────────────────────────────────────────── */
  PAGES.dashboards = () => `
    ${pageHead({ title: 'Dashboards por módulo', desc: 'Cada módulo del grupo Gestión y FLM tiene su propio dashboard. Mismo lenguaje visual, métricas propias.', crumbs: ['Diseño aplicado', 'Dashboards'] })}
    <div class="grid-auto">
      ${[
        ['cotizaciones','Cotizaciones','Total, aprobadas, pendientes de aprobación y anuladas.','fa-file-invoice-dollar','blue'],
        ['proveedor','Proveedor','Pendientes, con voucher, con OC y atendidos.','fa-file-invoice','lavender'],
        ['compras','Compras','Compras activas, anuladas y ticket promedio.','fa-cart-shopping','green'],
        ['caja-chica','Caja Chica','Etapas de validación, depósito, rendición y archivo.','fa-cash-register','peach'],
        ['operaciones','Operaciones','Programación, ejecución, culminación y extorno.','fa-screwdriver-wrench','blue'],
        ['documentacion','Documentación','En proceso, por documentar y documentado.','fa-folder-open','green'],
        ['material','Material','Stock, bandeja, entregas y movimientos.','fa-boxes-stacked','yellow'],
        ['liquidaciones','Liquidaciones','Monto del periodo, etapas y promedio diario.','fa-chart-pie','lavender'],
        ['flm','FLM','SLA, backlog, flujo y cumplimiento por proyecto.','fa-tower-cell','rose'],
      ].map(([id,title,desc,icon,tint]) => `<article class="overview-card">
        <div class="ov-icon tint-${tint}" style="background:var(--tint-${tint});color:var(--tint-${tint}-ink)">${ICON(icon)}</div>
        <h3>${title}</h3><p>${desc}</p>
        <div class="row" style="margin-top:12px">
          <button class="btn btn-secondary btn-sm" data-open-dash="${id}">${ICON('fa-chart-line')} Ver dashboard</button>
        </div>
      </article>`).join('')}
    </div>
    ${sectionTitle('Anatomía de un dashboard', 'siempre la misma jerarquía')}
    ${card('', `<div class="grid-4">
      ${[['1 · Encabezado','Título + descripción y switch Gestión / Dash.'],['2 · KPIs','Tarjetas con icono pastel, valor, variación y minigráfico.'],['3 · Gráficos','Dona, barras y líneas en tarjetas de 14 px.'],['4 · Detalle','Listas, tablas y ranking por cliente o etapa.']].map(([t,d]) => `<div class="overview-card"><h3>${t}</h3><p>${d}</p></div>`).join('')}
    </div>`)}
  `;

  /* ── Ventanas y modales ──────────────────────────────────────────────── */
  PAGES.ventanas = () => `
    ${pageHead({ title: 'Ventanas y modales', desc: 'Catálogo de ventanas de trabajo: detalle de ticket, ficha, evidencia, confirmaciones y formularios.', crumbs: ['Diseño aplicado', 'Ventanas y modales'] })}
    <div class="grid-auto">
      ${[
        ['ticket','Detalle de ticket','Pestañas por módulo: Ticket, Materiales, Cotización, Caja Chica, Evidencia y Sustento.','fa-ticket','blue','Abrir detalle'],
        ['ficha','Ficha de sustento','Formulario por bloques con datos del sitio, descripción, ubicación y evidencia.','fa-file-signature','peach','Abrir ficha'],
        ['evidencia','Evidencia PEXT','Slots por fotografía, estado aplica/no aplica, observaciones y descarga Excel.','fa-camera','green','Abrir evidencia'],
        ['nuevaCotizacion','Nueva cotización','Formulario compacto en modal con cliente, sitio y objetivo.','fa-file-circle-plus','lavender','Abrir formulario'],
        ['confirm','Confirmación peligrosa','Diálogo estrecho para anular o rechazar con motivo.','fa-triangle-exclamation','rose','Abrir confirmación'],
      ].map(([id,t,d,ic,tint,btn]) => `<article class="overview-card">
        <div class="ov-icon" style="background:var(--tint-${tint});color:var(--tint-${tint}-ink)">${ICON(ic)}</div>
        <h3>${t}</h3><p>${d}</p>
        <button class="btn btn-secondary btn-sm" style="margin-top:12px" data-open-modal="${id}">${ICON('fa-up-right-from-square')} ${btn}</button>
      </article>`).join('')}
    </div>
    ${sectionTitle('Estructura de una ventana', 'cabecera · contenido · pie')}
    ${card('', `<div class="grid-3">
      ${[['Cabecera','Título de 15 px con icono, descripción breve, badge de estado y botón cerrar circular.'],['Cuerpo','Scroll interno, pestañas en píldora o bloques de ficha con etiquetas en mayúsculas.'],['Pie','Acciones alineadas a la derecha, con fondo suave y botón principal al final.']].map(([t,d]) => `<div class="overview-card"><h3>${t}</h3><p>${d}</p></div>`).join('')}
    </div>`)}
    ${sectionTitle('Comportamiento', 'interacción esperada')}
    ${card('', `<ul style="display:grid;gap:8px;font-size:12.5px;color:var(--text-2)">
      <li>${ICON('fa-check')} Esc cierra modales, menús y command palette.</li>
      <li>${ICON('fa-check')} Clic fuera del modal o del menú también cierra.</li>
      <li>${ICON('fa-check')} El foco se mueve al primer campo al abrir formularios.</li>
      <li>${ICON('fa-check')} Los cambios destructivos piden confirmación con motivo.</li>
      <li>${ICON('fa-check')} Los procesos largos muestran estado y evitan cierres accidentales.</li>
    </ul>`)}
  `;

  PAGES.handoff = () => `
    ${pageHead({ title: 'Handoff de implementación', desc: 'Especificaciones y orden sugerido para aplicar el rediseño a Nucleus sin romper los flujos actuales.', crumbs: ['Diseño aplicado', 'Handoff'] })}
    <div class="grid-2">
      ${card('Tokens CSS base', `<pre class="code-block">:root {
  --app-bg: linear-gradient(165deg,#eef0f4,#e8e7f0,#eceef2);
  --surface: #ffffff;
  --surface-2: #f6f7f9;
  --hover: #f2f3f6;
  --border: #ebedf0;
  --border-strong: #d9dce2;
  --text: #14161b;
  --text-2: #3d434d;
  --muted: #7a808b;
  --accent: #3b5bdb;
  --success: #14804a;
  --warning: #b45c0c;
  --danger: #c8323a;
  --radius-card: 14px;
  --radius-modal: 18px;
  --font-sans: "Inter", system-ui, sans-serif;
}
html.dark {
  --app-bg: linear-gradient(165deg,#0d0e12,#121119,#0d0f12);
  --surface: #15171c;
  --surface-2: #1a1d23;
  --border: #252830;
  --text: #eceef2;
  --muted: #868d99;
  --accent: #7591f2;
}</pre>`, { subtitle: 'Copiar a variables globales; las clases existentes pueden mapearse por alias' })}
      ${card('Equivalencias con el diseño actual', `<table class="token-table">
        ${[
          ['--ios-card-bg', '→ --surface', 'Fondo de tarjetas y modales'],
          ['--ios-fill', '→ --surface-2', 'Inputs, controles, filas'],
          ['--ios-hairline', '→ --border', 'Bordes y separadores'],
          ['--ios-label', '→ --text', 'Texto principal'],
          ['--ios-secondary', '→ --muted', 'Textos de apoyo'],
          ['--pl-marca', '→ --accent / --text', 'Acción principal y enlaces'],
          ['cc-tab / cc-barra', '→ pill-tabs / module-toolbar', 'Pestañas y barra de módulo'],
          ['cc-tabla', '→ card + ds-table', 'Tabla y panel'],
          ['cc-solicitud-dialogo', '→ modal-card', 'Ventanas de detalle'],
          ['cn-menu', '→ menu-wrap / menu-panel', 'Menú de acciones por fila'],
        ].map(([a,b,c]) => `<tr><td>${a}</td><td>${b}<br><span class="muted">${c}</span></td></tr>`).join('')}
      </table>`, { subtitle: 'Guía rápida para migrar estilos sin tocar la lógica' })}
    </div>
    ${sectionTitle('Checklist de entrega', 'definición de terminado')}
    ${card('', `<div class="grid-2">
      <ul style="display:grid;gap:8px;font-size:12.5px;color:var(--text-2)">
        <li>${ICON('fa-square-check')} Tokens CSS en claro y oscuro.</li>
        <li>${ICON('fa-square-check')} Sidebar colapsable con persistencia.</li>
        <li>${ICON('fa-square-check')} Topbar con breadcrumb y búsqueda global.</li>
        <li>${ICON('fa-square-check')} Componentes: botón, input, chip, tabs, tabla, menú, modal, toast.</li>
        <li>${ICON('fa-square-check')} Módulos de Gestión con switch Gestión / Dash.</li>
      </ul>
      <ul style="display:grid;gap:8px;font-size:12.5px;color:var(--text-2)">
        <li>${ICON('fa-square-check')} FLM con barra compartida SLA / Tickets / Dash.</li>
        <li>${ICON('fa-square-check')} Ficha de sustento y evidencia PEXT restauradas.</li>
        <li>${ICON('fa-square-check')} Responsive tablet y móvil.</li>
        <li>${ICON('fa-square-check')} Accesibilidad: foco, contraste, aria-labels.</li>
        <li>${ICON('fa-square-check')} Pruebas visuales y de navegador actualizadas.</li>
      </ul>
    </div>`)}
  `;

  /* ── Navegación y render ─────────────────────────────────────────────── */
  function renderSidebar() {
    const nav = $('#sb-nav');
    nav.innerHTML = NAV.map(group => `<div class="sb-group">
      <div class="sb-group-label">${group.label}</div>
      ${group.items.map(item => `<button type="button" class="sb-link${state.page === item.id ? ' active' : ''}" data-page="${item.id}" title="${item.label}">
        ${ICON(item.icon)}<span style="min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap">${item.label}</span>${item.badge ? `<span class="sb-badge">${item.badge}</span>` : ''}
      </button>`).join('')}
    </div>`).join('');
  }

  function renderCrumbs() {
    const item = ALL_PAGES.find(p => p.id === state.page) || ALL_PAGES[0];
    $('#topbar-crumbs').innerHTML = `<span class="crumb-root">Nucleus</span>${ICON('fa-chevron-right')}<span class="crumb-root">${item.group}</span>${ICON('fa-chevron-right')}<span class="crumb-current">${ICON(item.icon)} ${item.label}</span>`;
  }

  function render() {
    const fn = PAGES[state.page] || PAGES.inicio;
    $('#content').innerHTML = fn();
    renderSidebar();
    renderCrumbs();
    $('#page-scroll').scrollTop = 0;
    $('#sidebar').classList.toggle('collapsed', state.collapsed);
    $('#mobile-backdrop').classList.remove('show');
    $('#sidebar').classList.remove('open');
  }

  function navigate(page, opts = {}) {
    if (!PAGES[page]) return;
    if (opts.mode && MODULES[page]) state.moduleMode[page] = opts.mode;
    if (opts.tab && MODULES[page]) state.moduleTab[page] = opts.tab;
    state.page = page;
    render();
  }

  function applyTheme() {
    document.documentElement.classList.toggle('dark', state.dark);
    const btn = $('#toggle-theme');
    if (btn) btn.innerHTML = `<i class="fa-solid ${state.dark ? 'fa-sun' : 'fa-moon'}"></i>`;
    $$('.logo-light').forEach(x => x.classList.toggle('hidden', state.dark));
    $$('.logo-dark').forEach(x => x.classList.toggle('hidden', !state.dark));
  }

  /* ── Eventos globales ────────────────────────────────────────────────── */
  document.addEventListener('click', e => {
    const t = e.target.closest('[data-page],[data-goto],[data-mod-mode],[data-mod-tab],[data-flm-view],[data-flm-project],[data-open-modal],[data-close-modal],[data-modal-overlay],[data-toast],[data-menu-toggle],[data-palette-overlay],[data-close-palette],[data-open-dash],[data-modal-tab],[data-close-notif]');
    // cerrar menús si el clic es fuera
    if (!e.target.closest('.menu-wrap')) $$('.menu-wrap.open').forEach(m => m.classList.remove('open'));
    if (!e.target.closest('.notif-panel') && !e.target.closest('#toggle-notif')) $('#notif-root').innerHTML = '';

    if (t && t.matches('[data-menu-toggle]')) {
      e.preventDefault(); e.stopPropagation();
      const wrap = t.closest('.menu-wrap');
      const wasOpen = wrap.classList.contains('open');
      $$('.menu-wrap.open').forEach(m => m.classList.remove('open'));
      wrap.classList.toggle('open', !wasOpen);
      return;
    }
    if (t && t.matches('[data-page]')) { navigate(t.dataset.page); return; }
    if (t && t.matches('[data-goto]')) {
      if (t.hasAttribute('data-close-palette')) closePalette();
      navigate(t.dataset.goto, { mode: t.dataset.mode });
      return;
    }
    if (t && t.matches('[data-open-dash]')) {
      const id = t.dataset.openDash;
      if (id === 'flm') { state.flmView = 'dash'; navigate('flm'); }
      else { state.moduleMode[id] = 'dash'; navigate(id); }
      return;
    }
    if (t && t.matches('[data-mod-mode]')) {
      state.moduleMode[t.dataset.module] = t.dataset.modMode;
      render();
      return;
    }
    if (t && t.matches('[data-mod-tab]')) {
      state.moduleTab[t.dataset.module] = t.dataset.modTab;
      render();
      return;
    }
    if (t && t.matches('[data-flm-view]')) { state.flmView = t.dataset.flmView; render(); return; }
    if (t && t.matches('[data-flm-project]')) { state.flmProject = t.dataset.flmProject; render(); return; }
    if (t && t.matches('[data-open-modal]')) { openModal(t.dataset.openModal); return; }
    if (t && (t.matches('[data-close-modal]') || t.matches('[data-modal-overlay]'))) { if (t.matches('[data-modal-overlay]') && e.target !== t) return; closeModal(); return; }
    if (t && t.matches('[data-palette-overlay]')) { if (e.target === t) closePalette(); return; }
    if (t && t.matches('[data-close-palette]')) { closePalette(); return; }
    if (t && t.matches('[data-toast]')) { toast(t.dataset.toast); return; }
    if (t && t.matches('[data-modal-tab]')) {
      const modal = $('#modal-root');
      $$('.modal-tab', modal).forEach(b => b.classList.toggle('active', b === t));
      const body = $('#modal-ticket-body');
      if (body) body.innerHTML = ticketModalBody(t.dataset.modalTab);
      return;
    }
  });

  document.addEventListener('keydown', e => {
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'k') { e.preventDefault(); openPalette(); return; }
    if (e.key === 'Escape') {
      if ($('#palette-root').innerHTML) { closePalette(); return; }
      if ($('#modal-root').innerHTML) { closeModal(); return; }
      $('#notif-root').innerHTML = '';
      $$('.menu-wrap.open').forEach(m => m.classList.remove('open'));
      $('#sidebar').classList.remove('open');
      $('#mobile-backdrop').classList.remove('show');
    }
  });

  $('#toggle-theme').addEventListener('click', () => { state.dark = !state.dark; applyTheme(); });
  $('#open-palette').addEventListener('click', openPalette);
  $('#toggle-notif').addEventListener('click', toggleNotif);
  $('#sb-collapse').addEventListener('click', () => { state.collapsed = !state.collapsed; $('#sidebar').classList.toggle('collapsed', state.collapsed); });
  $('#open-mobile').addEventListener('click', () => { $('#sidebar').classList.add('open'); $('#mobile-backdrop').classList.add('show'); });
  $('#mobile-backdrop').addEventListener('click', () => { $('#sidebar').classList.remove('open'); $('#mobile-backdrop').classList.remove('show'); });
  $('#sb-user').addEventListener('click', () => toast('Menú de cuenta · Mi cuenta / Cerrar sesión'));
  document.addEventListener('click', e => {
    if (e.target.id === 'demo-palette') openPalette();
    if (e.target.id === 'demo-notif') toggleNotif();
    if (e.target.id === 'demo-theme') { state.dark = !state.dark; applyTheme(); }
    if (e.target.id === 'demo-collapse') { state.collapsed = !state.collapsed; $('#sidebar').classList.toggle('collapsed', state.collapsed); }
  });

  render();
  applyTheme();
})();
