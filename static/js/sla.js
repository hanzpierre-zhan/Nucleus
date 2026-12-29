/* SLA · cumplimiento por proyecto FLM: indicadores, casos abiertos con cuenta regresiva y ranking por técnico. */
(() => {
  'use strict';
  const $ = id => document.getElementById(id);
  const el = (tag, cls, texto) => { const n = document.createElement(tag); if (cls) n.className = cls; if (texto !== undefined) n.textContent = texto; return n; };
  const icono = nombre => { const i = el('i', 'fa-solid ' + nombre); i.setAttribute('aria-hidden', 'true'); return i; };
  const plano = t => String(t ?? '').normalize('NFD').replace(/[̀-ͯ]/g, '').toLowerCase();
  const CFG = JSON.parse($('sla-config').textContent);
  const ESTADOS = {
    vencido: ['Vencido', 'fa-circle-xmark', 'sla-rojo'], por_vencer: ['Por vencer', 'fa-hourglass-half', 'sla-ambar'],
    en_plazo: ['En plazo', 'fa-circle-check', 'sla-verde'], sin_objetivo: ['Sin objetivo', 'fa-circle-question', 'sla-gris'],
    sla_cero: ['SLA en 0', 'fa-circle-exclamation', 'sla-gris'], sin_inicio: ['Sin inicio', 'fa-hourglass-start', 'sla-gris'],
    cumple: ['Cerrado · cumplió', 'fa-circle-check', 'sla-verde'], no_cumple: ['Cerrado · no cumplió', 'fa-circle-xmark', 'sla-rojo'],
  };
  const NOMBRE_FILTRO = {
    abiertos: 'Abiertos', vencido: 'Vencidos', por_vencer: 'Por vencer', en_plazo: 'En plazo',
    sin_medir: 'Sin medir', cerrados: 'Cerrados',
  };

  // Al abrir, se ve por defecto la pestaña Abiertos (filtro vacío).
  // Por defecto el cumplimiento y los cierres se muestran del mes actual.
  const PERIODOS = {mes: 'Mes seleccionado', hoy: 'Hoy', ayer: 'Ayer', '7': 'Últimos 7 días', anterior: 'Mes anterior', todo: 'Todo el periodo'};
  const dos = n => String(n).padStart(2, '0');
  const mesDe = d => d.getFullYear() + '-' + dos(d.getMonth() + 1);
  const MES_ACTUAL = mesDe(new Date());
  const nombreMes = valor => {
    const [y, m] = String(valor || MES_ACTUAL).split('-').map(Number);
    if (!y || !m) return 'Mes actual';
    const texto = new Date(y, m - 1, 1).toLocaleDateString('es-PE', {month: 'long', year: 'numeric'});
    return texto ? texto.charAt(0).toUpperCase() + texto.slice(1) : valor;
  };
  const selecciones = {
    estado: new Set(), sla_estado: new Set(['abiertos']), categoria: new Set(), oficina: new Set(), tecnico: new Set(),
    prioridad: new Set(), site: new Set(), sla_status: new Set(),
  };
  const MULTI_DEFS = {
    estado: {vacio: 'Todos los estados'},
    sla_estado: {vacio: 'Abiertos', texto: v => NOMBRE_FILTRO[v] || v},
    categoria: {vacio: 'Todas las categorías'},
    oficina: {vacio: 'Todas las oficinas'},
    tecnico: {vacio: 'Todos los técnicos'},
    prioridad: {vacio: 'Todos los niveles'},
    site: {vacio: 'Todos los sites'},
    sla_status: {vacio: 'Todos los estados SLA'},
  };
  const opcionesMulti = {};
  let proyecto = '', k = 'k1', periodo = 'mes', mes = MES_ACTUAL, k3MesSel = '';
  try { proyecto = localStorage.getItem('sla-proyecto') || ''; k = localStorage.getItem('sla-k') || 'k1'; } catch (_) {}
  if (!['k1', 'k2', 'k3'].includes(k)) k = 'k1';
  const cache = {};
  const cacheActualizado = {};

  // Fechas guardadas como "2026-11-02 14:47:13" (hora de Perú, la del navegador).
  const fecha = s => { const m = String(s || '').match(/^(\d{4})-(\d{2})-(\d{2})[ T](\d{2}):(\d{2})(?::(\d{2}))?/); return m ? new Date(+m[1], m[2] - 1, +m[3], +m[4], +m[5], +(m[6] || 0)) : null; };
  const duracion = min => {
    min = Math.round(Math.abs(min));
    const d = Math.floor(min / 1440), h = Math.floor(min % 1440 / 60), m = min % 60;
    const partes = [];
    if (d) partes.push(d + ' d');
    if (h) partes.push(h + ' h');
    if (m || !partes.length) partes.push(m + ' min');
    return partes.join(' ');
  };
  const textoObjetivo = c => {
    const raw = String(c.sla_hour ?? '').trim();
    if (/^\d+(\.\d+)?$/.test(raw) && Number(raw) > 0) return duracion(Number(raw));
    return raw || '—';
  };
  const duracionCorta = min => {
    min = Math.max(0, Math.round(min));
    const d = Math.floor(min / 1440), h = Math.floor(min % 1440 / 60), m = min % 60;
    const partes = [];
    if (d) partes.push(d + 'd');
    if (h) partes.push(h + 'h');
    if (m && !d) partes.push(m + 'm');
    return partes.join(' ') || '0m';
  };
  function actualizarTimers() {
    document.querySelectorAll('[data-backlog-dispatch]').forEach(timer => {
      const segundos = Math.max(0, Math.floor((Date.now() - Number(timer.dataset.backlogDispatch)) / 1000));
      const dias = Math.floor(segundos / 86400);
      const reloj = [Math.floor(segundos % 86400 / 3600), Math.floor(segundos % 3600 / 60), segundos % 60]
        .map(n => String(n).padStart(2, '0')).join(':');
      timer.textContent = dias + ' d · ' + reloj;
    });
  }
  // K3: todos los tickets abiertos, del mes actual y de meses anteriores.

  // Estado de un caso abierto, calculado contra la hora actual.
  function medir(c, ahora) {
    const ini = fecha(c.inicio);
    // Sin medir: SLA en 0, sin objetivo (vacío) o sin la fecha de inicio (CM: Dispatch Time; PM/PLM: Arrive Time).
    if (/^0+(\.0+)?$/.test(String(c.sla_hour ?? '').trim())) return {estado: 'sla_cero', resto: null, uso: 0};
    if (!c.objetivo) return {estado: 'sin_objetivo', resto: null, uso: 0};
    if (!ini) return {estado: 'sin_inicio', resto: null, uso: 0};
    const transcurrido = (ahora - ini) / 60000 - (c.pausa || 0), resto = c.objetivo - transcurrido, uso = Math.max(0, transcurrido / c.objetivo * 100);
    const estado = resto < 0 ? 'vencido' : (resto <= c.objetivo * CFG.porcentaje || resto <= CFG.minutos) ? 'por_vencer' : 'en_plazo';
    return {estado, resto, uso};
  }
  // Cerrado: cumple si SLA Status es "normal" (si no lo trae, se compara la duración con el objetivo).
  function cumple(c) {
    if (c.sla_status) return c.sla_status === 'normal';
    const ini = fecha(c.inicio), fin = fecha(c.fin);
    return !(ini && fin && c.objetivo) || (fin - ini) / 60000 - (c.pausa || 0) <= c.objetivo;
  }
  function enPeriodo(c) {
    if (!periodo || periodo === 'todo') return true;
    const fin = fecha(c.fin || c.inicio); if (!fin) return false;
    if (periodo === 'mes') {
      const [y, m] = String(mes || MES_ACTUAL).split('-').map(Number);
      if (!y || !m) return true;
      const inicioMes = new Date(y, m - 1, 1), finMes = new Date(y, m, 1);
      return fin >= inicioMes && fin < finMes;
    }
    const hoy = new Date(), inicioHoy = new Date(hoy.getFullYear(), hoy.getMonth(), hoy.getDate());
    const manana = new Date(inicioHoy); manana.setDate(manana.getDate() + 1);
    if (periodo === 'hoy') return fin >= inicioHoy && fin < manana;
    if (periodo === 'ayer') { const ayer = new Date(inicioHoy); ayer.setDate(ayer.getDate() - 1); return fin >= ayer && fin < inicioHoy; }
    if (periodo === '7') { const desde = new Date(inicioHoy); desde.setDate(desde.getDate() - 6); return fin >= desde && fin < manana; }
    const inicioMes = new Date(hoy.getFullYear(), hoy.getMonth() - 1, 1);
    const finMes = new Date(hoy.getFullYear(), hoy.getMonth(), 1);
    return fin >= inicioMes && fin < finMes;
  }
  // SLA Status: "normal" = Cumplimiento; "sla_violation" (u otro valor) = Incumplimiento. El valor original queda en el tooltip.
  const resultadoSla = c => !c.sla_status ? '' : c.sla_status === 'normal' ? 'Cumplimiento' : 'Incumplimiento';
  function estadoSla(c) {
    const texto = resultadoSla(c);
    // Se muestra el estado calculado (normal / sla_violation); el color y el tooltip dicen si cumplió.
    const valor = c.sla_status || c.sla_status_original || '—';
    const s = el('span', 'sla-status ' + (!texto ? '' : texto === 'Cumplimiento' ? 'sla-status-normal' : 'sla-status-sla_violation'), valor);
    if (c.sla_status_original && c.sla_status_original !== valor) s.title = 'Archivo: ' + c.sla_status_original;
    if (texto) s.title = texto;
    // Entel: contraste con el cálculo Cobra (⚠ si no coinciden).
    if (c.sla_cobra && c.sla_status && c.sla_cobra !== c.sla_status) {
      const caja = el('span', 'sla-contraste'); caja.title = 'La data dice ' + c.sla_status_original + ' y el cálculo Cobra dice ' + c.sla_cobra;
      caja.append(s, icono('fa-triangle-exclamation')); return caja;
    }
    return s;
  }
  // ── Ordenar y filtrar por columna (como en Caja Chica) ──
  // valor: lo que se compara al ordenar; texto: lo que se elige en el filtro.
  const COLS = {
    ticket: {valor: c => c.ticket, texto: c => c.ticket},
    tipo: {valor: c => c.tipo, texto: c => c.tipo},
    categoria: {valor: c => c.categoria || '', texto: c => c.categoria || '(vacío)'},
    fm_office: {valor: c => c.fm_office || '', texto: c => c.fm_office || '(vacío)'},
    tecnico: {valor: c => c.tecnico_nombre || c.tecnico || '', texto: c => nombreTec(c)},
    dispatch: {valor: c => c.dispatch || '', texto: c => (c.dispatch || '').slice(0, 10) || '(vacío)'},
    arrive: {valor: c => c.arrive || '', texto: c => (c.arrive || '').slice(0, 10) || '(vacío)'},
    fin: {valor: c => c.fin || '', texto: c => (c.fin || '').slice(0, 10) || '(vacío)'},
    objetivo: {valor: c => Number(c.objetivo) || 0, texto: c => c.sla_hour || '(vacío)'},
    sla_status: {valor: c => c.sla_status_original || '', texto: c => c.sla_status_original || '(vacío)'},
    uso: {valor: c => Number(c.uso) || 0, texto: c => !c.uso ? '0 %' : c.uso > 100 ? 'Más del 100 %' : c.uso >= 75 ? '75 a 100 %' : c.uso >= 50 ? '50 a 75 %' : 'Menos del 50 %'},
    estado: {valor: c => c.resto ?? (c.estado === 'cumple' ? 1e9 : -1e9), texto: c => (ESTADOS[c.estado] || [c.estado])[0]},
    estado_ticket: {valor: c => String(c.estado_ticket || ''), texto: c => c.estado_ticket || '(vacío)'},
  };
  let ordenCol = null;            // {col, dir: 1 | -1}
  const filtrosCol = {};          // col -> Set de textos elegidos
  let baseFiltro = [];            // filas antes de los filtros por columna (para armar las opciones)
  let filasExport = [];           // filas visibles actualmente, para exportar a Excel
  function prepararEncabezado() {
    document.querySelectorAll('.sla-encabezado [data-col]').forEach(h => {
      if (h.querySelector('.sla-th-txt')) return;
      const col = h.dataset.col, txt = el('span', 'sla-th-txt', h.textContent.trim());
      const ordenar = el('button', 'sla-th-btn sla-th-orden'); ordenar.type = 'button'; ordenar.title = 'Ordenar'; ordenar.append(icono('fa-sort'));
      const filtrar = el('button', 'sla-th-btn sla-th-filtro'); filtrar.type = 'button'; filtrar.title = 'Filtrar'; filtrar.append(icono('fa-filter'));
      ordenar.addEventListener('click', () => {
        ordenCol = ordenCol?.col !== col ? {col, dir: 1} : ordenCol.dir === 1 ? {col, dir: -1} : null; pintar();
      });
      filtrar.addEventListener('click', e => { e.stopPropagation(); abrirFiltro(col, filtrar); });
      h.replaceChildren(txt, ordenar, filtrar);
    });
  }
  function pintarEncabezado() {
    document.querySelectorAll('.sla-encabezado [data-col]').forEach(h => {
      const col = h.dataset.col, o = h.querySelector('.sla-th-orden'), f = h.querySelector('.sla-th-filtro');
      if (!o) return;
      const sentido = ordenCol?.col === col ? ordenCol.dir : 0;
      o.classList.toggle('activo', !!sentido); o.replaceChildren(icono(sentido === 1 ? 'fa-arrow-up-short-wide' : sentido === -1 ? 'fa-arrow-down-wide-short' : 'fa-sort'));
      o.title = sentido === 1 ? 'De menor a mayor · clic: de mayor a menor' : sentido === -1 ? 'De mayor a menor · clic: quitar orden' : 'Ordenar de menor a mayor';
      f.classList.toggle('activo', !!filtrosCol[col]?.size);
    });
  }
  let popFiltro = null;
  function cerrarFiltro() { popFiltro?.remove(); popFiltro = null; }
  document.addEventListener('click', e => { if (popFiltro && !popFiltro.contains(e.target)) cerrarFiltro(); });
  function abrirFiltro(col, boton) {
    cerrarFiltro(); cerrarMulti();
    const conteo = new Map();
    for (const c of baseFiltro) { const t = COLS[col].texto(c); conteo.set(t, (conteo.get(t) || 0) + 1); }
    const valores = [...conteo.keys()].sort((a, b) => String(a).localeCompare(String(b), 'es', {numeric: true}));
    const elegidos = filtrosCol[col] || new Set();
    const pop = el('div', 'sla-pop'); pop.setAttribute('role', 'dialog'); pop.addEventListener('click', e => e.stopPropagation());
    const buscar = Object.assign(el('input', 'sla-pop-buscar'), {type: 'search', placeholder: 'Buscar…'});
    const lista = el('div', 'sla-pop-lista');
    const pintarLista = () => {
      const q = plano(buscar.value);
      lista.replaceChildren(...valores.filter(v => plano(v).includes(q)).slice(0, 300).map(v => {
        const l = el('label', 'sla-pop-op'), ch = Object.assign(el('input'), {type: 'checkbox', checked: elegidos.has(v)});
        ch.addEventListener('change', () => { ch.checked ? elegidos.add(v) : elegidos.delete(v); filtrosCol[col] = elegidos; if (!elegidos.size) delete filtrosCol[col]; pintar(); });
        l.append(ch, el('span', null, v), el('small', null, String(conteo.get(v)))); return l;
      }));
    };
    buscar.addEventListener('input', pintarLista); pintarLista();
    const limpiar = el('button', 'sla-pop-limpiar', 'Limpiar filtro'); limpiar.type = 'button';
    limpiar.addEventListener('click', () => { delete filtrosCol[col]; cerrarFiltro(); pintar(); });
    pop.append(buscar, lista, limpiar);
    document.body.append(pop);
    const r = boton.getBoundingClientRect();
    pop.style.top = Math.min(innerHeight - 340, r.bottom + 6) + 'px';
    pop.style.left = Math.max(8, Math.min(innerWidth - 268, r.left - 120)) + 'px';
    popFiltro = pop; buscar.focus();
  }

  const nombreTec = c => proyecto === 'CLARO' ? c.tecnico_nombre || c.fme || 'Sin nombre asignado'
    : c.tecnico ? c.tecnico + (c.tecnico_nombre ? ' · ' + c.tecnico_nombre : '') : 'Sin técnico';

  function sincronizarFecha() {
    const selPeriodo = $('sla-f-periodo'), campoMes = $('sla-f-mes');
    if (selPeriodo) selPeriodo.value = periodo;
    if (campoMes) { campoMes.value = mes; campoMes.disabled = periodo !== 'mes'; }
  }
  function abrirPanel(abrir = true) {
    const panel = $('sla-filtros-panel'), btn = $('sla-filtros-btn');
    if (!panel || !btn) return;
    panel.hidden = !abrir;
    btn.setAttribute('aria-expanded', String(abrir));
    if (!abrir) cerrarMulti();
  }
  function textoSeleccion(clave) {
    const sel = selecciones[clave], def = MULTI_DEFS[clave];
    const nombres = [...sel].map(v => def.texto ? def.texto(v) : v);
    if (!nombres.length) return def.vacio;
    if (clave === 'sla_estado' && sel.size === 1 && sel.has('abiertos')) return 'Abiertos';
    if (nombres.length <= 2) return nombres.join(', ');
    return nombres.slice(0, 2).join(', ') + ' +' + (nombres.length - 2);
  }
  function pintarBotonesMulti() {
    document.querySelectorAll('.sla-multi').forEach(cont => {
      const clave = cont.dataset.multi, def = MULTI_DEFS[clave], sel = selecciones[clave];
      const btn = cont.querySelector('.sla-multi-btn'); if (!btn) return;
      const txt = btn.querySelector('.sla-multi-texto'), badge = btn.querySelector('.sla-multi-cuenta');
      const porDefecto = clave === 'sla_estado' ? (sel.size === 1 && sel.has('abiertos')) : sel.size === 0;
      txt.textContent = porDefecto ? (clave === 'sla_estado' ? 'Abiertos' : def.vacio) : textoSeleccion(clave);
      if (badge) { badge.hidden = porDefecto; badge.textContent = sel.size; }
      btn.classList.toggle('activo', !porDefecto);
      btn.title = porDefecto ? def.vacio : [...sel].map(v => def.texto ? def.texto(v) : v).join('\n');
    });
  }
  function sincronizarMulti(clave, opciones) {
    const sel = selecciones[clave], validos = new Set(opciones.map(o => o.valor));
    for (const v of [...sel]) if (!validos.has(v)) sel.delete(v);
    if (clave === 'sla_estado') {
      if (!sel.size) sel.add('abiertos');
      if (sel.has('abiertos')) ['vencido', 'por_vencer', 'en_plazo', 'sin_medir'].forEach(v => sel.delete(v));
    }
    opcionesMulti[clave] = opciones;
  }
  let popMulti = null, botonMulti = null;
  function cerrarMulti() {
    if (popMulti) popMulti.remove();
    if (botonMulti) botonMulti.setAttribute('aria-expanded', 'false');
    popMulti = null; botonMulti = null;
  }
  function toggleMulti(clave, valor, marcado) {
    const sel = selecciones[clave];
    if (clave === 'sla_estado') {
      const abiertosEspecificos = ['vencido', 'por_vencer', 'en_plazo', 'sin_medir'];
      if (valor === 'abiertos') {
        if (marcado) { abiertosEspecificos.forEach(v => sel.delete(v)); sel.add('abiertos'); }
        else sel.delete('abiertos');
      } else if (abiertosEspecificos.includes(valor)) {
        if (marcado) { sel.delete('abiertos'); sel.add(valor); }
        else sel.delete(valor);
      } else if (marcado) sel.add(valor); else sel.delete(valor);
      if (!sel.size) sel.add('abiertos');
    } else if (marcado) sel.add(valor); else sel.delete(valor);
    pintar();
  }
  function abrirMulti(clave, boton) {
    if (popMulti && botonMulti === boton) { cerrarMulti(); return; }
    cerrarMulti(); cerrarFiltro();
    const opciones = opcionesMulti[clave] || [];
    const pop = el('div', 'sla-pop sla-multi-pop');
    pop.setAttribute('role', 'listbox'); pop.setAttribute('aria-multiselectable', 'true');
    pop.addEventListener('click', e => e.stopPropagation());
    const buscar = Object.assign(el('input', 'sla-pop-buscar'), {type: 'search', placeholder: 'Buscar…'});
    const lista = el('div', 'sla-pop-lista');
    const pintarLista = () => {
      const q = plano(buscar.value);
      const filtradas = opciones.filter(o => plano(o.texto).includes(q));
      const ver = filtradas.slice(0, 300);
      lista.replaceChildren(...ver.map(o => {
        const l = el('label', 'sla-pop-op');
        const ch = Object.assign(el('input'), {type: 'checkbox', checked: selecciones[clave].has(o.valor)});
        ch.dataset.valor = o.valor;
        ch.addEventListener('change', () => {
          toggleMulti(clave, o.valor, ch.checked);
          lista.querySelectorAll('input[data-valor]').forEach(x => { x.checked = selecciones[clave].has(x.dataset.valor); });
        });
        l.append(ch, el('span', null, o.texto));
        if (o.conteo !== undefined) l.append(el('small', null, String(o.conteo)));
        return l;
      }));
      if (!ver.length) lista.append(el('p', 'cc-vacio', 'Sin opciones.'));
      if (filtradas.length > 300) lista.append(el('small', 'sla-multi-mas', 'Escribe para filtrar más opciones.'));
    };
    buscar.addEventListener('input', pintarLista);
    pintarLista();
    const limpiar = el('button', 'sla-pop-limpiar', 'Limpiar selección'); limpiar.type = 'button';
    limpiar.addEventListener('click', () => {
      const sel = selecciones[clave]; sel.clear();
      if (clave === 'sla_estado') sel.add('abiertos');
      lista.querySelectorAll('input[data-valor]').forEach(x => { x.checked = selecciones[clave].has(x.dataset.valor); });
      pintar();
    });
    pop.append(buscar, lista, limpiar);
    document.body.append(pop);
    const r = boton.getBoundingClientRect();
    pop.style.top = Math.max(8, Math.min(innerHeight - 360, r.bottom + 6)) + 'px';
    pop.style.left = Math.max(8, Math.min(innerWidth - 268, r.left)) + 'px';
    popMulti = pop; botonMulti = boton; boton.setAttribute('aria-expanded', 'true');
    buscar.focus();
  }
  document.addEventListener('click', e => {
    if (!popMulti) return;
    if (popMulti.contains(e.target) || (botonMulti && botonMulti.contains(e.target))) return;
    cerrarMulti();
  });
  function pintarActivos() {
    const caja = $('sla-filtros-activos'); if (!caja) return;
    caja.replaceChildren();
    const esK3 = document.querySelector('.sla-gestion')?.classList.contains('sla-k3');
    const agregar = (texto, iconoNombre, quitar, titulo, clase) => {
      const b = el('button', 'sla-activo' + (clase ? ' ' + clase : ''));
      b.type = 'button'; b.title = titulo; b.setAttribute('aria-label', titulo + ': ' + texto);
      if (iconoNombre) b.append(icono(iconoNombre));
      b.append(el('span', null, texto));
      if (quitar) b.append(icono('fa-xmark'));
      b.addEventListener('click', quitar || (() => {
        abrirPanel(true);
        const campoMes = $('sla-f-mes');
        (campoMes && !campoMes.disabled ? campoMes : $('sla-f-periodo'))?.focus();
      }));
      caja.append(b);
    };
    const etiquetaPeriodo = periodo === 'mes' ? nombreMes(mes) : (PERIODOS[periodo] || 'Periodo');
    const selEstado = selecciones.sla_estado;
    const estadoPorDefecto = selEstado.size === 1 && selEstado.has('abiertos');
    const quitarEstado = () => { selEstado.clear(); selEstado.add('abiertos'); pintar(); };
    if (esK3) {
      agregar('Abiertos · mes actual y anteriores', 'fa-box-archive', null, 'Abrir filtros', 'sla-activo-periodo');
      if (!estadoPorDefecto) agregar('Situación SLA: ' + textoSeleccion('sla_estado'), 'fa-filter', quitarEstado, 'Quitar filtro de situación SLA', 'sla-activo-estado');
      if (periodo !== 'mes' || mes !== MES_ACTUAL) agregar(etiquetaPeriodo, 'fa-calendar-day', () => {
        periodo = 'mes'; mes = MES_ACTUAL; sincronizarFecha(); pintar();
      }, 'Quitar filtro de fecha', 'sla-activo-estado');
    } else {
      agregar(etiquetaPeriodo, 'fa-calendar-day', null, 'Cambiar mes o periodo', 'sla-activo-periodo');
      if (!estadoPorDefecto) agregar('Situación SLA: ' + textoSeleccion('sla_estado'), 'fa-filter', quitarEstado, 'Quitar filtro de situación SLA', 'sla-activo-estado');
      else agregar('Abiertos', 'fa-list-check', null, 'Abrir filtros', 'sla-activo-estado');
    }
    const dimensiones = [['estado', 'fa-list-check', 'Estado'], ['categoria', 'fa-tag', 'Task Category'], ['oficina', 'fa-building', 'FM Office'],
      ['tecnico', 'fa-user', 'Técnico'], ['prioridad', 'fa-layer-group', 'Fault Level'],
      ['site', 'fa-location-dot', 'Site'], ['sla_status', 'fa-flag-checkered', 'SLA Status']];
    for (const [clave, ico, titulo] of dimensiones) {
      const sel = selecciones[clave]; if (!sel.size) continue;
      agregar(titulo + ': ' + textoSeleccion(clave), ico, () => { sel.clear(); pintar(); }, 'Quitar ' + titulo);
    }
    const activos = (!estadoPorDefecto ? 1 : 0) + dimensiones.filter(([clave]) => selecciones[clave].size).length
      + (periodo !== 'mes' || mes !== MES_ACTUAL ? 1 : 0);
    const cuenta = $('sla-filtros-cuenta'); if (cuenta) cuenta.textContent = activos;
    $('sla-filtros-btn')?.classList.toggle('con-filtros', activos > 0);
  }

  function pintarK3(datos, ahora) {
    const caja = $('sla-k3-resumen'); if (!caja) return;
    caja.replaceChildren();
    const conFecha = datos.map(c => {
      const d = fecha(c.creado || c.inicio || c.dispatch);
      return {c, fecha: d, dias: d ? Math.max(0, (ahora - d) / 86400000) : null};
    });
    const total = datos.length;
    const diasValidos = conFecha.filter(x => x.dias !== null).map(x => x.dias);
    const promedio = diasValidos.length ? diasValidos.reduce((a, b) => a + b, 0) / diasValidos.length : null;
    const maxDias = diasValidos.length ? Math.max(...diasValidos) : null;
    const masAntiguo = maxDias === null ? null : conFecha.find(x => x.dias === maxDias)?.c;
    const vencidos = datos.filter(c => c.estado === 'vencido').length;

    const metricas = el('div', 'sla-k3-metricas');
    const metrica = (color, ico, titulo, valor, detalle) => {
      const t = el('div', 'sla-kpi sla-k3-kpi ' + color);
      const cab = el('span', 'sla-kpi-cab');
      const ic = el('span', 'sla-kpi-ico'); ic.append(icono(ico));
      cab.append(ic, el('span', 'sla-kpi-titulo', titulo));
      t.append(cab, el('strong', null, valor), el('span', 'sla-kpi-detalle', detalle));
      metricas.append(t);
    };
    metrica('sla-azul', 'fa-box-archive', 'Tickets abiertos', String(total),
      total ? 'del mes actual y de meses anteriores' : 'Sin casos pendientes');
    metrica('sla-ambar', 'fa-clock-rotate-left', 'Más antiguo', maxDias === null ? '—' : Math.round(maxDias) + ' días',
      masAntiguo ? (masAntiguo.ticket + ' · ' + (masAntiguo.tecnico_nombre || masAntiguo.tecnico || 'Sin técnico')) : 'Sin fecha de creación');
    metrica('sla-gris', 'fa-hourglass-half', 'Antigüedad promedio', promedio === null ? '—' : Math.round(promedio) + ' días',
      'desde la creación del ticket');
    metrica('sla-rojo', 'fa-alarm-clock', 'Vencidos', String(vencidos),
      vencidos ? 'ya pasaron su SLA' : 'Ninguno vencido');

    const graficos = el('div', 'sla-k3-graficos');

    // Por mes de creación (barras verticales; clic para filtrar ese mes).
    const porMes = new Map();
    for (const x of conFecha) {
      if (!x.fecha) continue;
      const clave = x.fecha.getFullYear() + '-' + dos(x.fecha.getMonth() + 1);
      if (!porMes.has(clave)) porMes.set(clave, {clave, y: x.fecha.getFullYear(), m: x.fecha.getMonth(), total: 0});
      porMes.get(clave).total++;
    }
    const meses = [...porMes.values()].sort((a, b) => a.clave.localeCompare(b.clave));
    if (k3MesSel && !porMes.has(k3MesSel)) k3MesSel = '';
    const maxMes = Math.max(1, ...meses.map(x => x.total));
    const cardMes = el('section', 'sla-k3-card sla-k3-meses');
    const headMes = el('header');
    headMes.append(el('h4', null, 'Abiertos por mes · clic para filtrar'),
      el('span', 'sla-k3-card-nota', meses.length + ' mes' + (meses.length === 1 ? '' : 'es')));
    const barrasMes = el('div', 'sla-k3-barras');
    for (const x of meses) {
      const btn = el('button', 'sla-k3-mes'); btn.type = 'button';
      const activo = k3MesSel === x.clave;
      btn.classList.toggle('activo', activo);
      btn.title = 'Resaltar ' + nombreMes(x.clave) + ' · ' + x.total + ' pendiente' + (x.total === 1 ? '' : 's');
      const pista = el('span', 'sla-k3-mes-pista');
      const barra = el('i');
      barra.style.height = Math.max(6, Math.round(x.total / maxMes * 100)) + '%';
      pista.append(barra);
      const etiquetaFecha = new Date(x.y, x.m, 1).toLocaleDateString('es-PE', {month: 'short', year: '2-digit'});
      btn.append(el('span', 'sla-k3-mes-val', String(x.total)), pista, el('span', 'sla-k3-mes-label', etiquetaFecha));
      btn.addEventListener('click', () => {
        k3MesSel = k3MesSel === x.clave ? '' : x.clave;
        pintar();
      });
      barrasMes.append(btn);
    }
    if (!meses.length) barrasMes.append(el('p', 'sla-k3-vacio', 'Sin fechas de creación para graficar.'));
    cardMes.append(headMes, barrasMes);
    graficos.append(cardMes);

    // Por estado de antigüedad.
    const SIN_MEDIR_K3 = ['sin_inicio', 'sla_cero', 'sin_objetivo'];
    const cardEstados = el('section', 'sla-k3-card sla-k3-estados');
    const headEstados = el('header');
    headEstados.append(el('h4', null, 'Estado de antigüedad'), el('span', 'sla-k3-card-nota', total + ' en total'));
    cardEstados.append(headEstados);
    const estadosK3 = [
      ['vencido', 'Vencidos', '#dc2626', datos.filter(c => c.estado === 'vencido').length],
      ['por_vencer', 'Por vencer', '#f59e0b', datos.filter(c => c.estado === 'por_vencer').length],
      ['en_plazo', 'En plazo', '#22c55e', datos.filter(c => c.estado === 'en_plazo').length],
      ['sin_medir', 'Sin medir', '#94a3b8', datos.filter(c => SIN_MEDIR_K3.includes(c.estado)).length],
    ];
    for (const [clave, texto, color, cantidad] of estadosK3) {
      const fila = el('div', 'sla-k3-fila');
      const punto = el('span', 'sla-k3-dot'); punto.style.background = color;
      const barra = el('span', 'sla-k3-fila-barra');
      const relleno = el('i'); relleno.style.width = (total ? Math.max(cantidad ? 3 : 0, cantidad / total * 100) : 0) + '%'; relleno.style.background = color;
      barra.append(relleno);
      fila.append(punto, el('span', 'sla-k3-fila-label', texto), barra, el('strong', 'sla-k3-fila-count', String(cantidad)));
      cardEstados.append(fila);
    }
    graficos.append(cardEstados);

    // Top técnicos con más pendientes.
    const porTecnico = new Map();
    for (const c of datos) {
      const nombre = nombreTec(c) || 'Sin técnico';
      porTecnico.set(nombre, (porTecnico.get(nombre) || 0) + 1);
    }
    const tecnicosK3 = [...porTecnico.entries()].sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0], 'es'));
    const maxTec = Math.max(1, ...tecnicosK3.map(x => x[1]));
    const cardTec = el('section', 'sla-k3-card sla-k3-tecnicos');
    const headTec = el('header');
    headTec.append(el('h4', null, 'Técnicos con más pendientes'), el('span', 'sla-k3-card-nota', tecnicosK3.length + ' técnico' + (tecnicosK3.length === 1 ? '' : 's')));
    cardTec.append(headTec);
    for (const [nombre, cantidad] of tecnicosK3.slice(0, 6)) {
      const fila = el('div', 'sla-k3-fila sla-k3-fila-tec');
      const barra = el('span', 'sla-k3-fila-barra');
      const relleno = el('i'); relleno.style.width = Math.max(3, cantidad / maxTec * 100) + '%';
      barra.append(relleno);
      fila.append(el('span', 'sla-k3-fila-label', nombre), barra, el('strong', 'sla-k3-fila-count', String(cantidad)));
      fila.title = nombre + ': ' + cantidad + ' pendiente' + (cantidad === 1 ? '' : 's');
      cardTec.append(fila);
    }
    if (!tecnicosK3.length) cardTec.append(el('p', 'sla-k3-vacio', 'Sin casos pendientes.'));
    else if (tecnicosK3.length > 6) cardTec.append(el('small', 'sla-k3-mas', '+' + (tecnicosK3.length - 6) + ' técnicos más'));
    graficos.append(cardTec);

    caja.append(metricas, graficos);
  }

  function abrirDetalleTicket(c) {
    if (!window.FlmDetalleLectura || typeof window.FlmDetalleLectura.abrir !== 'function') return;
    const campos = {
      _key: c.ticket,
      'Ticket Id': c.ticket,
      'Task Type': c.tipo,
      'Task Status': c.estado_ticket,
      'Site Name': c.site,
      'FM Office': c.fm_office,
      'Assign To FME': c.tecnico,
      'Assign To FME Full Name': c.tecnico_nombre || c.fme || '',
      'Task Category': c.categoria,
      'Fault Level': c.prioridad,
      'Create Time': c.creado,
      'Dispatch Time': c.dispatch,
      'Arrive Time': c.arrive,
      'Complete Time': c.fin,
      'SLA Hour': c.sla_hour,
      'SLA Status': c.sla_status_original || c.sla_status,
      'SLA Cobra': c.sla_cobra,
      'Inicio SLA': c.inicio,
      'Pausa SLA (min)': c.pausa,
    };
    const datos = {};
    Object.entries(campos).forEach(([k, v]) => { if (v !== undefined && v !== null && String(v).trim() !== '') datos[k] = v; });
    window.FlmDetalleLectura.abrir(datos, {sustento: true, proyecto});
  }

  function pintar() {
    const lista = cache[proyecto];
    document.querySelectorAll('.sla-proyecto').forEach(b => { b.classList.toggle('activa', b.dataset.proyecto === proyecto); b.setAttribute('aria-selected', String(b.dataset.proyecto === proyecto)); });
    document.querySelectorAll('.sla-k').forEach(b => b.classList.toggle('activo', b.dataset.k === k));
    const esK3 = k === 'k3';
    document.querySelector('.sla-gestion').classList.toggle('sla-k3', esK3);
    pintarActivos();
    if (!lista) { $('sla-k3-resumen').hidden = true; $('sla-lista').replaceChildren(el('p', 'cc-vacio', 'Cargando…')); return; }
    // Proyecto sin criterios aún: se avisa en vez de calcular con reglas que no le corresponden.
    const pendiente = !(CFG.con_criterios || []).includes(proyecto);
    document.querySelector('.sla-gestion').classList.toggle('sla-sin-criterios', pendiente && k !== 'k3');
    if (pendiente && k !== 'k3') {
      const nombre = document.querySelector('.sla-proyecto[data-proyecto="' + proyecto + '"]')?.textContent.trim().split(/\s/)[0] || proyecto;
      const aviso = el('div', 'sla-pendiente'); aviso.append(icono('fa-screwdriver-wrench'), el('strong', null, 'Criterios de SLA de ' + nombre + ' por definir'),
        el('span', null, 'Cuando estén definidos (desde qué fecha cuenta, objetivo y cumplimiento) se activa esta pestaña.'));
      $('sla-kpis').hidden = false;
      $('sla-kpis').replaceChildren(aviso); $('sla-tecnicos').replaceChildren();
      $('sla-k3-resumen').hidden = true; $('sla-k3-resumen').replaceChildren();
      filasExport = [];
      $('sla-filtros-btn').hidden = true; abrirPanel(false);
      $('sla-filtros-activos').replaceChildren(); $('sla-filtros-cuenta').textContent = '0';
      $('sla-lista').replaceChildren(el('p', 'cc-vacio', 'Sin criterios definidos para este proyecto.'));
      return;
    }
    $('sla-filtros-btn').hidden = false;
    const ahora = new Date(), q = plano($('cc-buscar').value.trim());
    // Nombres de las columnas según el proyecto (Entel trae otras columnas).
    const entel = proyecto === 'ENTEL';
    const integratel = proyecto === 'INTEGRATEL';
    const CABECERAS = entel
      ? {tecnico: 'assign_to_fme', dispatch: 'dispatch_time', arrive: 'arrive_time', fin: 'Closure Time', objetivo: 'SLA Target Time', categoria: 'Task Category', fm_office: 'fm_office'}
      : integratel
      ? {tecnico: 'Assign To Fme', dispatch: 'Fault First Occur / Dispatch', arrive: 'Arrive Time', fin: 'First Complete Time', objetivo: 'Sla (min) / Require Finish', categoria: 'Task Category', fm_office: 'Fm Office'}
      : {tecnico: proyecto === 'CLARO' ? 'Técnico asignado' : 'Schedule Operator', dispatch: 'Dispatch Time', arrive: 'Arrive Time', fin: 'Complete Time', objetivo: 'SLA Hour', categoria: 'Task Category', fm_office: proyecto === 'PEXT' ? 'Departamento' : 'FM Office'};
    prepararEncabezado();
    document.querySelectorAll('[data-cabecera]').forEach(h => { const t = h.querySelector('.sla-th-txt') || h; t.textContent = CABECERAS[h.dataset.cabecera] || t.textContent; });
    const vistaSimple = esK3;
    $('sla-kpis').hidden = esK3;
    $('sla-k3-resumen').hidden = !esK3;
    $('sla-panel-titulo').textContent = esK3 ? 'Tickets abiertos · mes actual y meses anteriores'
      : k === 'k1' ? 'Casos abiertos de PM · más urgentes primero' : 'Casos abiertos de CM · más urgentes primero';
    if (esK3) {
      document.querySelector('[data-cabecera="dispatch"] .sla-th-txt').textContent = 'Inicio';
      document.querySelector('[data-cabecera="arrive"] .sla-th-txt').textContent = 'Creado';
    } else {
      document.querySelector('[data-cabecera="dispatch"] .sla-th-txt').textContent = CABECERAS.dispatch || '';
      document.querySelector('[data-cabecera="arrive"] .sla-th-txt').textContent = CABECERAS.arrive || '';
    }
    document.querySelector('.sla-tabla').classList.toggle('sla-tabla-backlog', vistaSimple);
    document.querySelectorAll('.sla-encabezado [data-col]').forEach(h => {
      h.hidden = vistaSimple && ['fin', 'objetivo', 'sla_status', 'estado_ticket'].includes(h.dataset.col);
      if (h.dataset.col === 'uso') h.querySelector('.sla-th-txt').textContent = vistaSimple ? 'Tiempo abierto' : 'Tiempo SLA';
      if (h.dataset.col === 'estado') h.querySelector('.sla-th-txt').textContent = vistaSimple ? 'Task Status' : 'Timer';
    });
    const tipo = k === 'k1' ? 'PM' : k === 'k2' ? 'CM' : '';
    const delK = lista.filter(c => esK3 ? !c.cerrado : c.tipo === tipo);
    // Filtros clave del proyecto (se alimentan solo con los casos del K actual).
    const opcionesConteo = (fn, etiqueta = v => v, fuente = delK) => {
      const mapa = new Map();
      for (const c of fuente) {
        const v = String(fn(c) || '').trim();
        if (v) mapa.set(v, (mapa.get(v) || 0) + 1);
      }
      return [...mapa.entries()].sort((a, b) => etiqueta(a[0]).localeCompare(etiqueta(b[0]), 'es', {numeric: true}))
        .map(([valor, conteo]) => ({valor, texto: etiqueta(valor), conteo}));
    };
    const usaFechaK3 = esK3 && (periodo !== 'mes' || mes !== MES_ACTUAL);
    const enFecha = c => esK3
      ? (!usaFechaK3 || enPeriodo({...c, fin: c.creado || c.inicio || c.dispatch, inicio: c.creado || c.inicio || c.dispatch}))
      : enPeriodo(c);
    const delPeriodo = delK.filter(enFecha);
    sincronizarMulti('estado', opcionesConteo(c => c.estado_ticket));
    sincronizarMulti('categoria', opcionesConteo(c => c.categoria, v => v, delPeriodo));
    sincronizarMulti('oficina', opcionesConteo(c => c.fm_office, v => v, delPeriodo));
    sincronizarMulti('tecnico', opcionesConteo(c => nombreTec(c), v => v, delPeriodo));
    sincronizarMulti('prioridad', opcionesConteo(c => c.prioridad, v => v, delPeriodo));
    sincronizarMulti('site', opcionesConteo(c => c.site, v => v, delPeriodo));
    sincronizarMulti('sla_status', opcionesConteo(c => c.sla_status || c.sla_status_original, v => v, delPeriodo));
    sincronizarFecha();
    pintarActivos();
    const coincide = (clave, valor) => !selecciones[clave].size || selecciones[clave].has(valor);
    const delClave = delPeriodo.filter(c => coincide('estado', String(c.estado_ticket || '').trim())
      && coincide('categoria', String(c.categoria || '').trim())
      && coincide('oficina', String(c.fm_office || '').trim())
      && coincide('tecnico', nombreTec(c))
      && coincide('prioridad', String(c.prioridad || '').trim())
      && coincide('site', String(c.site || '').trim())
      && coincide('sla_status', c.sla_status || c.sla_status_original || ''));
    const delTipo = delClave.filter(c => !q || plano(c.ticket + ' ' + c.site + ' ' + c.tecnico + ' ' + c.tecnico_nombre + ' ' + (c.fme || '') + ' ' + (c.fm_office || '')).includes(q));
    const abiertos = delTipo.filter(c => !c.cerrado).map(c => ({...c, ...medir(c, ahora)}));
    const cerrados = delTipo.filter(c => c.cerrado);
    const cumplidos = cerrados.filter(cumple).length;
    const porcentaje = cerrados.length ? cumplidos / cerrados.length * 100 : null;
    const cuenta = e => abiertos.filter(c => c.estado === e).length;

    // Indicadores
    const kpis = $('sla-kpis'); kpis.replaceChildren();
    const totalAbiertos = abiertos.length;
    const tarjeta = (cls, simbolo, titulo, valor, detalle, clave) => {
      const activo = clave && selecciones.sla_estado.has(clave) && !selecciones.sla_estado.has('abiertos');
      const t = el(clave ? 'button' : 'div', 'sla-kpi ' + cls + (activo ? ' activo' : ''));
      if (clave) {
        t.type = 'button';
        t.addEventListener('click', () => {
          const sel = selecciones.sla_estado, soloEste = sel.size === 1 && sel.has(clave);
          sel.clear(); sel.add(soloEste ? 'abiertos' : clave); pintar();
        });
        t.title = 'Ver solo ' + titulo.toLowerCase();
      }
      const cab = el('span', 'sla-kpi-cab');
      const ico = el('span', 'sla-kpi-ico'); ico.append(icono(simbolo));
      const chk = icono('fa-circle-check'); chk.classList.add('sla-kpi-check');
      cab.append(ico, el('span', 'sla-kpi-titulo', titulo), chk);
      const valorFila = el('span', 'sla-kpi-valor');
      valorFila.append(el('strong', null, String(valor)), el('small', null, (totalAbiertos ? Math.round(valor / totalAbiertos * 100) : 0) + ' % de abiertos'));
      const barraK = el('span', 'sla-kpi-barra'), relleno = el('i');
      relleno.style.width = (totalAbiertos && valor ? Math.max(3, valor / totalAbiertos * 100) : 0) + '%';
      barraK.append(relleno);
      t.append(cab, valorFila, el('span', 'sla-kpi-detalle', detalle), barraK);
      kpis.append(t);
    };
    const barra = el('div', 'sla-kpi sla-kpi-cumple');
    barra.dataset.nivel = porcentaje === null ? 'sin' : porcentaje >= 90 ? 'ok' : porcentaje >= 80 ? 'medio' : 'bajo';
    const cabCumple = el('span', 'sla-kpi-cab');
    const icoCumple = el('span', 'sla-kpi-ico'); icoCumple.append(icono('fa-chart-pie'));
    cabCumple.append(icoCumple, el('span', 'sla-kpi-titulo', 'Cumplimiento'), el('span', 'sla-kpi-tag', 'Cerrados del periodo'));
    const cuerpoCumple = el('span', 'sla-kpi-cuerpo');
    const infoCumple = el('span', 'sla-kpi-info');
    const valorCumple = el('span', 'sla-kpi-valor');
    valorCumple.append(el('strong', null, porcentaje === null ? '—' : porcentaje.toFixed(1) + ' %'));
    infoCumple.append(valorCumple, el('span', 'sla-kpi-detalle',
      cumplidos.toLocaleString('es-PE') + ' cumplen · ' + (cerrados.length - cumplidos).toLocaleString('es-PE') + ' no cumplen'));
    const anillo = el('div', 'sla-kpi-anillo');
    anillo.style.setProperty('--pct', String(Math.max(0, Math.min(100, porcentaje || 0))));
    anillo.append(icono(porcentaje !== null && porcentaje >= 90 ? 'fa-medal' : 'fa-gauge-high'));
    cuerpoCumple.append(infoCumple, anillo);
    const pista = el('span', 'sla-kpi-barra sla-kpi-barra-doble');
    const okBar = el('i', 'sla-kpi-ok'), noBar = el('i', 'sla-kpi-no');
    okBar.style.width = (cerrados.length ? cumplidos / cerrados.length * 100 : 0) + '%';
    noBar.style.width = (cerrados.length ? (cerrados.length - cumplidos) / cerrados.length * 100 : 0) + '%';
    pista.append(okBar, noBar);
    barra.append(cabCumple, cuerpoCumple, pista);
    // Entel: el mismo cumplimiento con el cálculo Cobra, para contrastar con SLA Status.
    const conCobra = cerrados.filter(c => c.sla_cobra);
    if (conCobra.length) {
      const okCobra = conCobra.filter(c => c.sla_cobra === 'normal').length, distintos = conCobra.filter(c => c.sla_status && c.sla_cobra !== c.sla_status).length;
      const nota = el('span', 'sla-cobra-nota', 'Cálculo Cobra: ' + (okCobra / conCobra.length * 100).toFixed(1) + ' % · ' + distintos + ' no coinciden con SLA Status');
      nota.title = integratel ? 'CM: Fault First Occur Time → First Complete Time − pausas, contra Sla · PM: Dispatch → First Complete contra Require Finish Time'
        : 'dispatch_time → Closure Time contra SLA Target Time';
      barra.append(nota);
    }
    kpis.append(barra);
    tarjeta('sla-rojo', 'fa-alarm-clock', 'Vencidos abiertos', cuenta('vencido'), entel ? 'pasaron su objetivo' : 'pasaron su SLA Hour', 'vencido');
    tarjeta('sla-ambar', 'fa-hourglass-half', 'Por vencer', cuenta('por_vencer'), 'queda ≤ ' + Math.round(CFG.porcentaje * 100) + ' % o ≤ ' + CFG.minutos + ' min', 'por_vencer');
    tarjeta('sla-verde', 'fa-circle-check', 'En plazo', cuenta('en_plazo'), 'con tiempo de sobra', 'en_plazo');
    const sinMedir = cuenta('sin_objetivo') + cuenta('sla_cero') + cuenta('sin_inicio');
    tarjeta('sla-gris', 'fa-circle-question', 'Sin medir', sinMedir, [cuenta('sin_inicio') + ' sin inicio', cuenta('sla_cero') + ' con SLA en 0', cuenta('sin_objetivo') + (entel ? ' sin regla' : ' sin SLA')].join(' · '), 'sin_medir');

    // Cumplimiento por técnico (cerrados del periodo), de menor a mayor para ver primero a quién apoyar.
    // Por técnico: el técnico asignado (nombre) con su backlog abierto y su SLA de los cerrados del periodo.
    const fmeDe = c => String(c.fme || '').trim() || 'Sin técnico asignado';
    const porTec = {};
    const tecDe = k => porTec[k] ||= {nombre: k, abiertos: 0, vencido: 0, por_vencer: 0, en_plazo: 0, sin: 0, cerrados: 0, ok: 0};
    for (const c of abiertos) { const x = tecDe(fmeDe(c)); x.abiertos++; if (['vencido', 'por_vencer', 'en_plazo'].includes(c.estado)) x[c.estado]++; else x.sin++; }
    for (const c of cerrados) { const x = tecDe(fmeDe(c)); x.cerrados++; if (cumple(c)) x.ok++; }
    const tecs = Object.values(porTec).map(x => ({...x, pct: x.cerrados ? x.ok / x.cerrados * 100 : null}))
      .sort((a, b) => b.vencido - a.vencido || b.por_vencer - a.por_vencer || b.abiertos - a.abiertos || (a.pct ?? 101) - (b.pct ?? 101));

    // Situación SLA como filtro de lista múltiple (con conteo dinámico).
    const SIN_MEDIR = ['sin_inicio', 'sla_cero', 'sin_objetivo'];
    const opcionesEstado = [
      {valor: 'abiertos', texto: 'Abiertos', conteo: abiertos.length},
      {valor: 'vencido', texto: 'Vencidos', conteo: cuenta('vencido')},
      {valor: 'por_vencer', texto: 'Por vencer', conteo: cuenta('por_vencer')},
      {valor: 'en_plazo', texto: 'En plazo', conteo: cuenta('en_plazo')},
      {valor: 'sin_medir', texto: 'Sin medir', conteo: sinMedir},
      {valor: 'cerrados', texto: 'Cerrados', conteo: cerrados.length},
    ];
    sincronizarMulti('sla_estado', opcionesEstado);
    pintarBotonesMulti();
    pintarActivos();
    const botonSlaEstado = $('sla-f-sla-estado');
    if (botonSlaEstado) botonSlaEstado.title = cuenta('sin_inicio') + ' sin inicio · ' + cuenta('sla_cero') + ' con SLA en 0 · ' + cuenta('sin_objetivo') + ' sin objetivo';

    // "Por técnico" usa el mismo panel: se oculta la tabla de casos y se muestra la lista de técnicos.
    const verTecnicos = false;
    document.querySelector('.sla-tabla').hidden = verTecnicos;
    $('sla-tecnicos').hidden = !verTecnicos;
    // Casos abiertos, más urgentes primero: por vencer y en plazo según lo que les queda; luego vencidos (los más recientes arriba).
    const orden = {por_vencer: 0, vencido: 1, en_plazo: 2, sin_inicio: 3, sla_cero: 4, sin_objetivo: 5};
    // "Cerrados": los del periodo, del más reciente al más antiguo, con su resultado según SLA Status.
    const usoCerrado = c => { const i = fecha(c.inicio), f = fecha(c.fin); return i && f && c.objetivo ? Math.max(0, (f - i) / 60000 - (c.pausa || 0)) / c.objetivo * 100 : 0; };
    const ordenarAbiertos = lista => lista.slice().sort((a, b) => orden[a.estado] - orden[b.estado]
      || (a.estado === 'vencido' ? b.resto - a.resto : (a.resto ?? 1e9) - (b.resto ?? 1e9)));
    const selEstado = selecciones.sla_estado;
    const soloCerrados = selEstado.size === 1 && selEstado.has('cerrados');
    const abiertosEstado = selEstado.has('abiertos') ? abiertos
      : abiertos.filter(c => selEstado.has(c.estado) || (selEstado.has('sin_medir') && SIN_MEDIR.includes(c.estado)));
    const verCerrados = selEstado.has('cerrados')
      || (selEstado.size === 1 && selEstado.has('abiertos') && selecciones.estado.size > 0);
    const cerradosEstado = verCerrados
      ? cerrados.map(c => ({...c, estado: cumple(c) ? 'cumple' : 'no_cumple', uso: usoCerrado(c)})).sort((a, b) => String(b.fin).localeCompare(String(a.fin)))
      : [];
    if (esK3) pintarK3(abiertosEstado, ahora); else $('sla-k3-resumen').replaceChildren();
    if (esK3) baseFiltro = [...abiertosEstado].sort((a, b) => (fecha(a.inicio || a.dispatch) || 0) - (fecha(b.inicio || b.dispatch) || 0));
    else if (verTecnicos) baseFiltro = [];
    else if (soloCerrados) baseFiltro = cerradosEstado;
    else baseFiltro = [...ordenarAbiertos(abiertosEstado), ...cerradosEstado];
    // Filtros y orden elegidos en los encabezados.
    let visibles = baseFiltro.filter(c => Object.entries(filtrosCol).every(([col, set]) => set.has(COLS[col].texto(c))));
    if (ordenCol) {
      const v = COLS[ordenCol.col].valor;
      visibles = [...visibles].sort((a, b) => { const x = v(a), y = v(b); return (typeof x === 'number' && typeof y === 'number' ? x - y : String(x).localeCompare(String(y), 'es', {numeric: true})) * ordenCol.dir; });
    }
    filasExport = verTecnicos ? [] : visibles;
    pintarEncabezado();
    const cuerpo = $('sla-lista'); cuerpo.replaceChildren();
    if (!visibles.length && !verTecnicos) cuerpo.append(el('p', 'cc-vacio', soloCerrados ? 'No hay casos cerrados en el periodo.' : (abiertos.length || selecciones.estado.size || Object.keys(filtrosCol).length || q) ? 'No hay casos con este filtro.' : 'No hay casos abiertos. 🎉'));
    for (const c of visibles.slice(0, 400)) {
      const [nombre, simbolo, cls] = ESTADOS[c.estado];
      const fila = el('div', 'sla-fila ' + cls); fila.setAttribute('role', 'row');
      const t = el('span', 'sla-dos sla-ticket-btn'); t.append(el('strong', 'sla-ticket', c.ticket), el('small', null, c.site || '—'));
      t.title = 'Ver detalle del ticket'; t.tabIndex = 0; t.setAttribute('role', 'button');
      t.addEventListener('click', () => abrirDetalleTicket(c));
      t.addEventListener('keydown', ev => { if (ev.key === 'Enter' || ev.key === ' ') { ev.preventDefault(); abrirDetalleTicket(c); } });
      const tec = el('span', 'sla-dos');
      // Back log: el nombre del técnico asignado, en todos los proyectos.
      if (proyecto === 'CLARO') tec.append(el('strong', null, nombreTec(c)));
      else tec.append(el('span', null, c.tecnico || '—'), el('small', null, c.tecnico_nombre || ''));
      // Columnas reales; la fecha con la que empieza el SLA va resaltada (CM: Dispatch; PM/PLM: Arrive).
      const celdaFecha = (valor, usada) => { const s = el('span', 'sla-fecha' + (usada ? ' sla-fecha-inicio' : ''), valor || '—'); if (usada) s.title = 'Desde aquí cuenta el SLA'; return s; };
      const chipEstadoTicket = () => {
        const actual = plano(c.estado_ticket).replace(/[\s_-]/g, '');
        const color = /dispatch/.test(actual) ? 'dispatch' : /process|arriv|depart|start/.test(actual) ? 'proceso' : /suspend|pause|hold/.test(actual) ? 'pausa' : 'otro';
        return el('strong', 'sla-wo-estado sla-wo-' + color, c.estado_ticket || 'Sin estado');
      };
      if (vistaSimple) {
        tec.classList.add('sla-backlog-tecnico');
        const etiqueta = chipEstadoTicket();
        const inicioFila = esK3 ? (c.inicio || c.dispatch) : c.dispatch;
        const segundaFecha = esK3 ? c.creado : c.arrive;
        const timer = el('strong', 'sla-backlog-timer');
        timer.dataset.backlogDispatch = String((fecha(inicioFila) || new Date()).getTime());
        timer.title = 'Tiempo abierto desde ' + (esK3 ? 'el inicio' : 'Dispatch') + ' · días y horas:minutos:segundos';
        fila.append(t, el('span', 'sla-tipo-chip', c.tipo), el('span', 'sla-categoria', c.categoria || '—'),
          el('span', 'sla-categoria', c.fm_office || '—'), tec, celdaFecha(inicioFila, true), celdaFecha(segundaFecha, false), timer, etiqueta);
        cuerpo.append(fila);
        continue;
      }
      const usaDispatch = proyecto !== 'CLARO' || c.tipo === 'CM';
      const reales = [celdaFecha(c.dispatch, usaDispatch), celdaFecha(c.arrive, !usaDispatch), celdaFecha(c.fin, false),
        el('span', 'sla-num', textoObjetivo(c)),
        estadoSla(c)];
      const tiempo = el('span', 'sla-tiempo');
      if (c.estado === 'cumple' || c.estado === 'no_cumple') {
        const cab = el('span', 'sla-tiempo-cab'); cab.append(el('small', null, c.uso ? 'Usó ' + Math.round(c.uso) + ' % del objetivo' + (c.pausa ? ' · pausa ' + duracion(c.pausa) : '') : '—'));
        const p = el('span', 'sla-pista'), f = el('span'); f.style.width = Math.min(100, c.uso) + '%'; p.append(f); tiempo.append(cab, p);
      } else if (SIN_MEDIR.includes(c.estado)) tiempo.append(el('small', null, c.estado === 'sin_inicio' ? 'Falta ' + (c.tipo === 'CM' || entel || integratel ? 'Dispatch Time' : 'Arrive Time')
        : c.estado === 'sla_cero' ? 'SLA en 0: no se puede medir' : entel ? 'Sin regla de Fault Level' : integratel && c.tipo === 'CM' ? 'Sla vacío' : integratel ? 'Sin Require Finish Time' : 'SLA Hour vacío'));
      else {
        const cab = el('span', 'sla-tiempo-cab'); cab.append(el('small', null, 'Objetivo ' + duracion(c.objetivo) + (c.pausa ? ' · pausa ' + duracion(c.pausa) : '')), el('small', null, Math.round(c.uso) + ' %'));
        const p = el('span', 'sla-pista'), f = el('span'); f.style.width = Math.min(100, c.uso) + '%'; p.append(f);
        tiempo.append(cab, p);
      }
      const estado = el('span', 'sla-estado sla-timer');
      const ini = fecha(c.inicio), fin = c.cerrado ? fecha(c.fin) : ahora;
      const usado = ini && fin ? Math.max(0, (fin - ini) / 60000 - (c.pausa || 0)) : null;
      const corto = usado !== null ? duracionCorta(usado) : '';
      let textoEstado = nombre;
      if (c.estado === 'cumple' && corto) { textoEstado = corto; estado.title = 'Cumplió en ' + duracion(usado); }
      else if (c.estado === 'no_cumple' && corto) { textoEstado = corto; estado.title = 'No cumplió · ' + duracion(usado); }
      else if (c.estado === 'vencido' && corto) {
        textoEstado = corto;
        estado.title = 'Vencido · lleva ' + duracion(usado) + (c.resto !== null ? ' · venció hace ' + duracion(-c.resto) : '');
      } else if ((c.estado === 'por_vencer' || c.estado === 'en_plazo') && corto) {
        textoEstado = corto;
        estado.title = 'Lleva ' + duracion(usado) + (c.resto !== null ? ' · quedan ' + duracion(c.resto) + ' para el SLA' : '');
      } else if (c.estado === 'sin_inicio') estado.title = 'Sin fecha de inicio para medir el SLA';
      else if (c.estado === 'sin_objetivo') estado.title = 'Sin objetivo de SLA configurado';
      else if (c.estado === 'sla_cero') estado.title = 'SLA en 0: no se puede medir';
      estado.append(icono(simbolo), el('span', null, textoEstado));
      fila.append(t, el('span', 'sla-tipo-chip', c.tipo), el('span', 'sla-categoria', c.categoria || '—'), el('span', 'sla-categoria', c.fm_office || '—'), tec, ...reales, tiempo, estado, chipEstadoTicket());
      cuerpo.append(fila);
    }
    if (visibles.length > 400) cuerpo.append(el('p', 'cc-vacio', 'Se muestran 400 de ' + visibles.length + '. Usa la búsqueda o los filtros.'));
    actualizarTimers();

    const caja = $('sla-tecnicos'); caja.replaceChildren();
    if (!tecs.length) caja.append(el('p', 'cc-vacio', 'Sin casos abiertos ni cerrados en el periodo.'));
    else {
      const leyenda = el('p', 'sla-tec-leyenda');
      leyenda.append('Técnico asignado, ordenado por lo más urgente de sus casos abiertos.',
        ...[['vencido', 'Vencidos'], ['por_vencer', 'Por vencer'], ['en_plazo', 'En plazo'], ['sin', 'Sin medir']].map(([k, t]) => el('span', 'sla-tec-punto sla-tec-' + k, t)),
        'Clic en un técnico para ver sus casos abiertos.');
      caja.append(leyenda);
    }
    const NOMBRES_ESTADO = {vencido: 'vencidos', por_vencer: 'por vencer', en_plazo: 'en plazo', sin: 'sin medir'};
    for (const x of tecs) {
      const tarjeta = el('button', 'sla-tec' + (x.vencido ? ' con-vencidos' : x.por_vencer ? ' con-por-vencer' : '')); tarjeta.type = 'button';
      tarjeta.title = 'Ver los casos abiertos de ' + x.nombre;
      const cab = el('div', 'sla-tec-cab');
      cab.append(el('strong', null, x.nombre), el('span', 'sla-tec-backlog', x.abiertos ? x.abiertos + ' abiertos' : 'Sin abiertos'));
      const barra = el('div', 'sla-tec-barra' + (x.abiertos ? '' : ' vacia'));
      const cifras = el('div', 'sla-tec-cifras');
      for (const k of Object.keys(NOMBRES_ESTADO)) {
        if (!x[k]) continue;
        const tramo = el('span', 'sla-tec-' + k); tramo.style.flex = String(x[k]); tramo.title = x[k] + ' ' + NOMBRES_ESTADO[k]; barra.append(tramo);
        cifras.append(el('span', 'sla-tec-punto sla-tec-' + k, x[k] + ' ' + NOMBRES_ESTADO[k]));
      }
      const pie = el('div', 'sla-tec-pie');
      if (x.pct === null) pie.append(el('span', null, 'Sin cierres en el periodo'));
      else {
        const nivel = x.pct >= 95 ? 'ok' : x.pct >= 85 ? 'medio' : 'bajo';
        pie.append(el('span', null, 'SLA de cerrados: '), el('strong', 'sla-tec-sla-' + nivel, x.pct.toFixed(1) + ' %'), el('span', null, ' · ' + x.ok + ' de ' + x.cerrados));
      }
      tarjeta.append(cab, barra, cifras, pie);
      tarjeta.addEventListener('click', () => {
        $('cc-buscar').value = x.nombre === 'Sin técnico asignado' ? '' : x.nombre;
        selecciones.sla_estado.clear(); selecciones.sla_estado.add('abiertos'); pintar();
      });
      caja.append(tarjeta);
    }
    const reloj = $('sla-reloj');
    const fechaExcel = cacheActualizado[proyecto] ? new Date(cacheActualizado[proyecto]) : null;
    if (fechaExcel && !isNaN(fechaExcel.getTime())) {
      reloj.textContent = 'Excel actualizado ' + fechaExcel.toLocaleString('es-PE', {
        day: '2-digit', month: '2-digit', year: 'numeric', hour: '2-digit', minute: '2-digit',
        hour12: true, timeZone: 'America/Lima',
      });
      reloj.title = 'Fecha y hora de la última modificación del archivo Excel.';
    } else {
      reloj.textContent = 'Actualizado ' + ahora.toLocaleString('es-PE', {
        day: '2-digit', month: '2-digit', year: 'numeric', hour: '2-digit', minute: '2-digit',
        hour12: true,
      });
      reloj.title = 'Fecha y hora en que se actualizó esta vista.';
    }
  }

  async function cargar(clave) {
    if (cache[clave]) return;
    const r = await fetch('/api/sla/' + clave); const j = await r.json().catch(() => ({}));
    cache[clave] = r.ok ? j.casos || [] : [];
    cacheActualizado[clave] = r.ok ? j.actualizado || '' : '';
    if (j.pendiente) {
      document.querySelector('[data-cuenta="' + clave + '"]').textContent = '—';
      document.querySelector('[data-cumple="' + clave + '"]').textContent = 'Por definir';
      return;
    }
    resumenPestana(clave);
  }
  // Cuenta de abiertos y % de cumplimiento de la pestaña (cerrados del periodo elegido).
  function resumenPestana(clave) {
    const lista = cache[clave]; if (!lista) return;
    const cerrados = lista.filter(c => c.cerrado && enPeriodo(c)), ok = cerrados.filter(cumple).length;
    document.querySelector('[data-cuenta="' + clave + '"]').textContent = lista.filter(c => !c.cerrado).length.toLocaleString('es-PE');
    document.querySelector('[data-cumple="' + clave + '"]').textContent = cerrados.length ? (ok / cerrados.length * 100).toFixed(1) + ' % cumple' : 'Sin cerrados';
  }

  // Sin casos abiertos (ej. Entel, que llega todo en Completed): se abre en "Cerrados" para no mostrar la lista vacía.
  const filtroInicial = () => {
    if (k === 'k3') return;
    const l = cache[proyecto], sel = selecciones.sla_estado;
    if (sel.size === 1 && sel.has('abiertos') && l && l.length && !l.some(c => !c.cerrado)) {
      sel.clear(); sel.add('cerrados');
    }
  };
  const limpiarDimensiones = () => {
    Object.values(selecciones).forEach(sel => sel.clear());
    selecciones.sla_estado.add('abiertos');
    k3MesSel = '';
    cerrarMulti();
  };
  document.querySelectorAll('.sla-proyecto').forEach(b => b.addEventListener('click', async () => {
    proyecto = b.dataset.proyecto; limpiarDimensiones();
    try { localStorage.setItem('sla-proyecto', proyecto); } catch (_) {} pintar(); await cargar(proyecto); filtroInicial(); pintar();
  }));
  document.querySelectorAll('.sla-k').forEach(b => b.addEventListener('click', () => {
    k = b.dataset.k; limpiarDimensiones(); ordenCol = null; filtrosCol && Object.keys(filtrosCol).forEach(x => delete filtrosCol[x]);
    try { localStorage.setItem('sla-k', k); } catch (_) {}
    pintar();
  }));
  $('sla-filtros-btn').addEventListener('click', () => abrirPanel($('sla-filtros-panel').hidden));
  document.addEventListener('keydown', e => {
    if (e.key !== 'Escape') return;
    if (popMulti) { cerrarMulti(); return; }
    if (popFiltro) { cerrarFiltro(); return; }
    if (!$('sla-filtros-panel').hidden) abrirPanel(false);
  });
  $('sla-f-periodo').addEventListener('change', e => {
    periodo = e.target.value || 'mes';
    sincronizarFecha();
    document.querySelectorAll('.sla-proyecto').forEach(b => resumenPestana(b.dataset.proyecto));
    pintar();
  });
  $('sla-f-mes').addEventListener('change', e => {
    mes = e.target.value || MES_ACTUAL;
    periodo = 'mes';
    sincronizarFecha();
    document.querySelectorAll('.sla-proyecto').forEach(b => resumenPestana(b.dataset.proyecto));
    pintar();
  });
  document.querySelectorAll('.sla-multi').forEach(cont => {
    const btn = cont.querySelector('.sla-multi-btn'), clave = cont.dataset.multi;
    if (btn) btn.addEventListener('click', e => { e.stopPropagation(); abrirMulti(clave, btn); });
  });
  $('sla-f-limpiar').addEventListener('click', () => {
    limpiarDimensiones(); periodo = 'mes'; mes = MES_ACTUAL;
    ordenCol = null; filtrosCol && Object.keys(filtrosCol).forEach(x => delete filtrosCol[x]);
    $('cc-buscar').value = '';
    sincronizarFecha();
    document.querySelectorAll('.sla-proyecto').forEach(b => resumenPestana(b.dataset.proyecto));
    pintar();
  });
  $('cc-buscar').addEventListener('input', pintar);
  $('cc-excel').addEventListener('click', async () => {
    if (typeof XLSX === 'undefined' || !cache[proyecto]) return;
    const cantidad = filasExport.length;
    window.NucleusCarga?.mostrar('Preparando el Excel de ' + cantidad + (cantidad === 1 ? ' ticket…' : ' tickets…'));
    await new Promise(r => requestAnimationFrame(() => setTimeout(r, 60)));
    try {
      const ahora = new Date();
      const filas = filasExport.map(c => {
        const m = c.cerrado ? null : medir(c, ahora);
        return {'Ticket': c.ticket, 'Tipo': c.tipo, 'Task Category': c.categoria, 'FM Office': c.fm_office || '', 'Site': c.site,
          [proyecto === 'CLARO' ? 'Assign To FME' : 'Schedule Operator']: c.tecnico, 'Nombre': c.tecnico_nombre,
          'Creado': c.creado, 'Dispatch Time': c.dispatch, 'Arrive Time': c.arrive, 'Complete Time': c.fin, 'SLA Hour': c.sla_hour, 'SLA Status': c.sla_status_original, 'Resultado SLA': resultadoSla(c),
          'Inicio SLA usado': c.inicio, 'Objetivo (min)': c.objetivo || '', 'Task Status': c.estado_ticket, 'Estado': c.cerrado ? (cumple(c) ? 'Cerrado · cumple' : 'Cerrado · no cumple') : ESTADOS[m.estado][0],
          'Minutos restantes': m && m.resto !== null ? Math.round(m.resto) : '',
          'Pausa SLA (min)': c.pausa || '', 'SLA Cobra': c.sla_cobra || ''};
      });
      const libro = XLSX.utils.book_new(); XLSX.utils.book_append_sheet(libro, XLSX.utils.json_to_sheet(filas), 'SLA ' + proyecto);
      XLSX.writeFile(libro, 'SLA_' + proyecto + '.xlsx');
    } finally {
      window.NucleusCarga?.ocultar();
    }
  });

  const disponibles = [...document.querySelectorAll('.sla-proyecto')].map(b => b.dataset.proyecto);
  if (!disponibles.includes(proyecto)) proyecto = disponibles.includes('CLARO') ? 'CLARO' : disponibles[0];
  sincronizarFecha();
  pintar();
  cargar(proyecto).then(filtroInicial).then(pintar).then(() => {
    // Las demás pestañas se precargan después, sin competir con la primera carga.
    const resto = disponibles.filter(p => p !== proyecto);
    setTimeout(() => resto.forEach(p => { if (!cache[p]) cargar(p); }), 350);
  });
  // Cuenta regresiva: se recalcula cada minuto para avisar antes de que venza.
  setInterval(pintar, 60000);
  setInterval(actualizarTimers, 1000);
})();
