/* Vistas nuevas (Dataper, Material, Sites, Combustible y Usuarios) con el diseño de Caja Chica. */
(() => {
  'use strict';
  const $ = id => document.getElementById(id);
  const el = (tag, cls, texto) => { const n = document.createElement(tag); if (cls) n.className = cls; if (texto !== undefined) n.textContent = texto; return n; };
  const icono = nombre => { const i = el('i', 'fa-solid ' + nombre); i.setAttribute('aria-hidden', 'true'); return i; };
  const avisar = m => (window.nucleusAlert || alert)(m);
  const confirmar = async (m, t, o) => window.nucleusConfirm ? window.nucleusConfirm(m, t, o) : confirm(m);
  const plano = t => String(t ?? '').normalize('NFD').replace(/[̀-ͯ]/g, '').toLowerCase();
  const cfg = JSON.parse($('vn-config').textContent);
  const esUsuarios = cfg.slug === 'usuarios';
  const esDataper = cfg.slug === 'dataper';
  const esMaterial = cfg.slug === 'material';
  let verCesados = false;
  const etiquetasMaterial = {COD_MATERIAL: 'Código de material', DESCRIPCION_MATERIAL: 'Descripción', PROYECTO: 'Proyecto', UM: 'Unidad de medida', TIPO: 'Tipo de material'};
  const etiquetaCampo = c => esMaterial ? etiquetasMaterial[c] || c : c;
  const seccionesDataper = [
    ['Identificación', 'fa-id-card', ['DOCUMENTO', 'TECNICO', 'PRIMER NOMBRE', 'SEGUNDO NOMBRE', 'APELLIDO PATERNO', 'APELLIDO MATERNO', 'FECHA DE NACIMIENTO']],
    ['Datos de trabajo', 'fa-briefcase', ['PROYECTO', 'CARGO', 'SUPERVISOR', 'CONTRATA', 'ESTADO', 'USUARIO AUTIN']],
    ['Contacto', 'fa-address-book', ['CELULAR', 'CORREO CORPORATIVO', 'NÚMERO DE EMERGENCIA', 'CONTACTO DE EMERGENCIA']],
    ['Ubicación', 'fa-location-dot', ['DEPARTAMENTO', 'PROVINCIA', 'DISTRITO']],
  ];
  const esCesado = f => String(f.datos.ESTADO || '').trim().toUpperCase() === 'CESADO';
  const coincidePestana = (f, clave) => (!clave || f.pestana === clave)
    && (!esDataper || esCesado(f) === verCesados);
  const dialogo = $('cc-solicitud-dialogo');
  const eliminar = $('cc-eliminar');
  const switchEstado = $('vn-estado-switch');
  const actualizarSwitchEstado = () => {
    if (!switchEstado) return;
    switchEstado.setAttribute('aria-checked', String(!verCesados));
    switchEstado.classList.toggle('vn-cesados', verCesados);
    switchEstado.querySelector('[data-vn-estado-label]').textContent = verCesados ? 'Cesado' : 'Activo';
  };
  const seleccionadas = new Set();
  const actualizarEliminar = () => {
    if (eliminar) eliminar.hidden = !seleccionadas.size;
  };
  const POR_PAGINA = 300;

  let filas = [], columnas = [], columnasBase = [], tab = '', orden = null, filtros = {}, busquedas = {}, limite = POR_PAGINA;
  const memoria = 'vn-' + cfg.slug;
  try { tab = localStorage.getItem(memoria + '-tab') || ''; } catch (_) {}
  if (esDataper && tab === 'CESADOS') {
    tab = '';
    try { localStorage.setItem(memoria + '-tab', ''); } catch (_) {}
  }

  const valor = (f, c) => {
    const v = f.datos[c];
    if (v === undefined || v === null || v === '') return cfg.slug === 'dataper' && c === 'CARGO' ? '' : '—';
    return cfg.slug === 'dataper' ? String(v).toLocaleUpperCase('es-PE') : String(v);
  };
  const numero = v => { const n = Number(String(v ?? '').replace(',', '.')); return Number.isFinite(n) ? n : null; };

  // ── Encabezado con ordenar, filtrar y buscar por columna ──
  function plantilla() {
    const anchos = columnas.map(c => c.length > 18 ? 'minmax(170px, 1.4fr)' : 'minmax(120px, 1fr)');
    const anchoAcciones = esDataper ? 92 : (esUsuarios ? 96 : 112);
    $('cn-tabla').style.setProperty('--cc-min', (columnas.length * 150 + anchoAcciones + (eliminar ? 52 : 0)) + 'px');
    return [...(eliminar ? ['52px'] : []), anchoAcciones + 'px', ...anchos].join(' ');
  }
  function pintarEncabezado() {
    $('cn-tabla').style.setProperty('--cc-cols', plantilla());
    const cab = $('cn-encabezado');
    const activo = document.activeElement, foco = activo && cab.contains(activo) && activo.dataset.buscar
      ? {col: activo.dataset.buscar, ini: activo.selectionStart, fin: activo.selectionEnd} : null;
    cab.replaceChildren(el('div', 'cc-th cc-th-nombre cc-acciones-cab', 'Acciones'));
    if (eliminar) cab.prepend(el('div', 'cc-th cc-seleccion', 'Sel.'));
    for (const id of columnas) {
      const th = el('div', 'cc-th'), fila = el('div', 'cc-th-fila'); fila.draggable = true;
      const sentido = orden?.col === id ? orden.dir : 0;
      const ordenar = el('button', 'cc-th-btn' + (sentido ? ' activo' : '')); ordenar.type = 'button';
      ordenar.append(icono(sentido === 1 ? 'fa-arrow-up-short-wide' : sentido === -1 ? 'fa-arrow-down-wide-short' : 'fa-sort'));
      ordenar.title = sentido === 1 ? 'De menor a mayor · clic: de mayor a menor' : sentido === -1 ? 'De mayor a menor · clic: quitar orden' : 'Ordenar de menor a mayor';
      ordenar.addEventListener('click', e => { e.stopPropagation(); orden = sentido === 1 ? {col: id, dir: -1} : sentido === -1 ? null : {col: id, dir: 1}; pintar(); });
      const filtrar = el('button', 'cc-th-btn' + (filtros[id] ? ' activo' : '')); filtrar.type = 'button';
      filtrar.append(icono('fa-filter')); filtrar.title = 'Filtrar ' + id;
      filtrar.addEventListener('click', e => { e.stopPropagation(); abrirFiltro(id, filtrar); });
      fila.append(el('span', 'cc-th-nombre', etiquetaCampo(id)), ordenar, filtrar);
      const buscar = el('input', 'cc-th-buscar'); buscar.dataset.buscar = id;
      Object.assign(buscar, {type: 'search', value: busquedas[id] || '', placeholder: 'Buscar…'});
      buscar.addEventListener('input', () => { if (buscar.value.trim()) busquedas[id] = buscar.value; else delete busquedas[id]; limite = POR_PAGINA; pintar(); });
      th.append(fila, buscar);
      fila.addEventListener('dragstart', e => e.dataTransfer.setData('text/plain', id));
      th.addEventListener('dragover', e => { e.preventDefault(); const r = th.getBoundingClientRect(), antes = e.clientX < r.left + r.width / 2; th.classList.toggle('soltar-antes', antes); th.classList.toggle('soltar-despues', !antes); });
      th.addEventListener('dragleave', () => th.classList.remove('soltar-antes', 'soltar-despues'));
      th.addEventListener('drop', e => {
        e.preventDefault();
        const origen = e.dataTransfer.getData('text/plain'); if (!columnas.includes(origen) || origen === id) return pintarEncabezado();
        const antes = th.classList.contains('soltar-antes');
        columnas = columnas.filter(c => c !== origen); columnas.splice(columnas.indexOf(id) + (antes ? 0 : 1), 0, origen);
        try { localStorage.setItem(memoria + '-columnas', JSON.stringify(columnas)); } catch (_) {}
        pintar();
      });
      cab.append(th);
    }
    if (foco) { const i = cab.querySelector('[data-buscar="' + CSS.escape(foco.col) + '"]'); if (i) { i.focus(); i.setSelectionRange(foco.ini, foco.fin); } }
  }
  function abrirFiltro(id, boton) {
    const caja = $('cn-filtro');
    if (!caja.hidden && caja.dataset.col === id) { caja.hidden = true; return; }
    const valores = [...new Set(base(id).map(f => valor(f, id)))].sort((a, b) => a.localeCompare(b, 'es', {numeric: true})).slice(0, 2000);
    const marcados = new Set(filtros[id] || valores);
    caja.dataset.col = id; caja.replaceChildren();
    const buscar = Object.assign(el('input'), {type: 'search', placeholder: 'Buscar en ' + id.toLowerCase()});
    const lista = el('div', 'cc-filtro-valores');
    const todos = el('label', 'cc-todos'), todosCheck = Object.assign(el('input'), {type: 'checkbox'}); todos.append(todosCheck, 'Seleccionar todo');
    const checks = valores.map(v => { const l = el('label'), c = Object.assign(el('input'), {type: 'checkbox', value: v, checked: marcados.has(v)}); l.append(c, v); return l; });
    const sincronizar = () => { const v = checks.filter(l => !l.hidden); todosCheck.checked = v.length > 0 && v.every(l => l.firstChild.checked); };
    todosCheck.addEventListener('change', () => checks.filter(l => !l.hidden).forEach(l => { l.firstChild.checked = todosCheck.checked; }));
    checks.forEach(l => l.firstChild.addEventListener('change', sincronizar));
    buscar.addEventListener('input', () => { const t = plano(buscar.value.trim()); checks.forEach(l => { l.hidden = t && !plano(l.textContent).includes(t); }); sincronizar(); });
    lista.append(todos, ...checks);
    const limpiar = el('button', 'cc-btn', 'Limpiar'), aplicar = el('button', 'cc-btn cc-ok', 'Aplicar'); limpiar.type = aplicar.type = 'button';
    limpiar.addEventListener('click', () => { delete filtros[id]; caja.hidden = true; pintar(); });
    aplicar.addEventListener('click', () => {
      const elegidos = checks.filter(l => l.firstChild.checked).map(l => l.firstChild.value);
      if (elegidos.length === valores.length) delete filtros[id]; else filtros[id] = elegidos;
      caja.hidden = true; limite = POR_PAGINA; pintar();
    });
    const pie = el('div', 'cc-filtro-pie'); pie.append(limpiar, aplicar);
    caja.append(buscar, lista, pie); sincronizar(); caja.hidden = false;
    const r = boton.getBoundingClientRect();
    caja.style.top = Math.min(r.bottom + 6, innerHeight - caja.offsetHeight - 8) + 'px';
    caja.style.left = Math.max(8, Math.min(r.left - 8, innerWidth - caja.offsetWidth - 8)) + 'px';
    buscar.focus();
  }
  document.addEventListener('click', e => { const c = $('cn-filtro'); if (!c.hidden && !c.contains(e.target)) c.hidden = true; });

  function base(excepto) {
    const texto = plano($('cc-buscar').value.trim());
    const lista = filas.filter(f => coincidePestana(f, tab)
      && (!texto || plano(f.key + ' ' + Object.values(f.datos).join(' ')).includes(texto))
      && Object.entries(filtros).every(([id, vals]) => id === excepto || vals.includes(valor(f, id)))
      && Object.entries(busquedas).every(([id, t]) => plano(valor(f, id)).includes(plano(t.trim()))));
    if (orden) lista.sort((a, b) => {
      const x = valor(a, orden.col), y = valor(b, orden.col), nx = numero(x), ny = numero(y);
      return (nx !== null && ny !== null ? nx - ny : x.localeCompare(y, 'es', {numeric: true, sensitivity: 'base'})) * orden.dir;
    });
    return lista;
  }

  // ── Botones redondos ──
  function redondo(titulo, clase, simbolo, fn, grande) {
    const b = el('button', (grande ? 'cc-dialogo-icono cn-redondo cn-grande ' : 'cc-rapida cn-redondo ') + clase); b.type = 'button';
    b.title = titulo; b.setAttribute('aria-label', titulo); b.append(icono(simbolo));
    b.addEventListener('click', async e => { e.stopPropagation(); b.disabled = true; try { await fn(); } catch (err) { avisar(err.message); } finally { b.disabled = false; } });
    return b;
  }
  async function restablecerClave(f) {
    if (!await confirmar('La clave del portal de ' + (f.datos.TECNICO || f.key) + ' volverá a ser su documento (' + f.key + '). Deberá cambiarla al ingresar.',
      'Restablecer clave', {okText: 'Restablecer', circular: true})) return;
    const r = await fetch('/api/dataper/clave/restablecer', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({key: f.key})});
    const j = await r.json().catch(() => ({}));
    if (!r.ok) throw Error(j.error || 'No se pudo restablecer la clave.');
    avisar('Clave restablecida: ahora es el documento ' + f.key + '.');
  }
  // Campos que se eligen de una lista (Dataper: estado, proyecto y departamento del Perú).
  const LISTAS = Object.fromEntries(Object.entries(cfg.listas || {}).map(([c, ops]) => [c, ops.map(o => [o, o])]));
  // Dataper: cesar o reactivar al técnico con un toque (queda registrado como cualquier edición).
  async function cambiarEstado(f) {
    const activo = !esCesado(f);
    const nuevo = activo ? 'CESADO' : 'ACTIVO';
    if (!await confirmar((f.datos.TECNICO || f.key) + (activo ? ' pasará a CESADO: ya no podrá entrar al portal ni pedir Caja Chica.' : ' volverá a ACTIVO y podrá entrar al portal.'),
      activo ? 'Cesar técnico' : 'Reactivar técnico', {okText: activo ? 'Cesar' : 'Reactivar', circular: true})) return;
    const r = await fetch('/api/vista/' + cfg.slug + '/actualizar', {method: 'POST', headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({key: f.key, field: 'ESTADO', value: nuevo})});
    const j = await r.json().catch(() => ({}));
    if (!r.ok || j.error) throw Error(j.error || 'No se pudo cambiar el estado.');
    if (dialogo.open) dialogo.close();
    await cargar();
  }
  const botonEstado = (f, grande) => esCesado(f)
    ? redondo('Reactivar (pasar a ACTIVO)', 'cn-verde', 'fa-user-check', () => cambiarEstado(f), grande)
    : redondo('Cesar (pasar a CESADO)', 'cn-rojo', 'fa-user-xmark', () => cambiarEstado(f), grande);
  // Dataper: las acciones van en la tuerca y la foto del técnico en una bola.
  let menuAcciones = null, anclaMenuAcciones = null;
  function cerrarMenuAcciones() {
    if (anclaMenuAcciones) anclaMenuAcciones.setAttribute('aria-expanded', 'false');
    if (menuAcciones) menuAcciones.remove();
    menuAcciones = null; anclaMenuAcciones = null;
  }
  function opcionesDataper(f) {
    const lista = [];
    if (cfg.editar) {
      lista.push({texto: 'Editar', clase: 'cn-azul', icono: 'fa-pen', accion: () => verDetalle(f)});
      lista.push(esCesado(f)
        ? {texto: 'Reactivar', clase: 'cn-verde', icono: 'fa-user-check', accion: () => cambiarEstado(f)}
        : {texto: 'Cesar', clase: 'cn-rojo', icono: 'fa-user-xmark', accion: () => cambiarEstado(f)});
    }
    if (cfg.clave_portal) lista.push({texto: 'Resetear', clase: 'cn-naranja', icono: 'fa-key', accion: () => restablecerClave(f)});
    return lista;
  }
  function abrirMenuDataper(f, boton) {
    if (menuAcciones && anclaMenuAcciones === boton) { cerrarMenuAcciones(); return; }
    cerrarMenuAcciones();
    const menu = el('div', 'cn-menu vn-menu-acciones');
    menu.setAttribute('role', 'menu');
    menu.setAttribute('aria-label', 'Acciones de ' + (f.datos.TECNICO || f.key));
    for (const op of opcionesDataper(f)) {
      const b = el('button', 'cn-menu-item' + (op.clase ? ' ' + op.clase : ''));
      b.type = 'button'; b.setAttribute('role', 'menuitem');
      b.append(icono(op.icono), el('span', null, op.texto));
      b.addEventListener('click', e => {
        e.stopPropagation(); cerrarMenuAcciones();
        Promise.resolve().then(op.accion).catch(err => avisar(err.message));
      });
      menu.append(b);
    }
    menu.addEventListener('click', e => e.stopPropagation());
    document.body.append(menu);
    const rect = boton.getBoundingClientRect(), caja = menu.getBoundingClientRect();
    const zoom = menu.offsetWidth ? caja.width / menu.offsetWidth : 1;
    let left = rect.right + 6;
    if (left + caja.width > innerWidth - 8) left = rect.left - caja.width - 6;
    left = Math.max(8, Math.min(left, innerWidth - caja.width - 8));
    const top = Math.max(8, Math.min(rect.top + rect.height / 2 - caja.height / 2, innerHeight - caja.height - 8));
    menu.style.top = (top / zoom) + 'px';
    menu.style.left = (left / zoom) + 'px';
    boton.setAttribute('aria-expanded', 'true');
    menuAcciones = menu; anclaMenuAcciones = boton;
  }
  document.addEventListener('click', e => { if (menuAcciones && !menuAcciones.contains(e.target)) cerrarMenuAcciones(); });
  window.addEventListener('resize', cerrarMenuAcciones);
  document.addEventListener('scroll', cerrarMenuAcciones, true);
  function tuercaDataper(f) {
    const nombre = f.datos.TECNICO || f.key;
    const b = el('button', 'cc-rapida cn-redondo cn-neutro vn-tuerca');
    b.type = 'button'; b.title = 'Acciones de ' + nombre; b.setAttribute('aria-label', 'Acciones de ' + nombre);
    b.setAttribute('aria-haspopup', 'menu'); b.setAttribute('aria-expanded', 'false');
    b.append(icono('fa-gear'));
    b.addEventListener('click', e => { e.stopPropagation(); abrirMenuDataper(f, b); });
    return b;
  }
  function inicialesDataper(nombre) {
    const partes = String(nombre || '').trim().split(/\s+/).filter(Boolean);
    if (!partes.length) return '?';
    if (partes.length === 1) return partes[0].slice(0, 2).toUpperCase();
    return (partes[0][0] + partes[partes.length - 1][0]).toUpperCase();
  }
  function avatarDataper(f) {
    const nombre = f.datos.TECNICO || f.key;
    if (!f.foto_perfil) {
      const bola = el('span', 'vn-avatar vn-avatar-foto vn-avatar-iniciales', inicialesDataper(nombre));
      bola.setAttribute('aria-hidden', 'true'); bola.title = 'Sin foto de perfil';
      return bola;
    }
    const b = el('button', 'vn-avatar vn-avatar-foto');
    b.type = 'button'; b.title = 'Ver foto de perfil de ' + nombre; b.setAttribute('aria-label', 'Ver foto de perfil de ' + nombre);
    const img = el('img'); img.src = f.foto_perfil; img.alt = ''; img.loading = 'lazy'; img.decoding = 'async';
    img.addEventListener('error', () => {
      img.remove(); b.append(el('span', null, inicialesDataper(nombre)));
      b.classList.add('vn-avatar-iniciales');
      b.disabled = true; b.style.cursor = 'default'; b.title = 'Sin foto de perfil'; b.removeAttribute('aria-label');
    });
    b.append(img);
    b.addEventListener('click', e => { e.stopPropagation(); Promise.resolve().then(() => verFotoPerfil(f)).catch(err => avisar(err.message)); });
    return b;
  }
  function acciones(f) {
    const lista = [redondo(cfg.editar ? 'Ver y editar' : 'Ver detalle', cfg.editar ? 'cn-azul' : 'cn-neutro', cfg.editar ? 'fa-pen' : 'fa-eye', () => verDetalle(f))];
    if (cfg.slug === 'dataper' && cfg.editar) lista.push(botonEstado(f));
    if (cfg.clave_portal) lista.push(redondo('Restablecer clave del portal (vuelve a ser el documento)', 'cn-naranja', 'fa-key', () => restablecerClave(f)));
    if (f.foto_perfil) lista.push(redondo('Ver foto de perfil', 'cn-morado', 'fa-image', () => verFotoPerfil(f)));
    return lista;
  }

  function verFotoPerfil(f) {
    const nombre = f.datos.TECNICO || f.key;
    $('cc-solicitud-titulo').textContent = 'Foto de perfil · ' + nombre;
    $('cn-dialogo-acciones').querySelectorAll('.cn-redondo').forEach(b => b.remove());
    const foto = el('div', 'vn-foto');
    const imagen = el('img');
    imagen.alt = 'Foto de perfil de ' + nombre;
    imagen.addEventListener('error', () => foto.replaceChildren(el('p', 'cc-vacio', 'La foto no está disponible.')));
    imagen.src = f.foto_perfil;
    foto.append(imagen);
    $('cc-solicitud-contenido').replaceChildren(foto);
    if (!dialogo.open) dialogo.showModal();
  }

  // ── Detalle / edición: datos a la izquierda; tarjeta del módulo a la derecha ──
  function campoEdicion(nombre, actual, opciones) {
    const fila = el('label', 'cc-pendiente-campo');
    let control;
    if (opciones) {
      control = el('select');
      control.add(new Option('Selecciona…', ''));
      opciones.forEach(([v, t]) => control.add(new Option(t, v)));
      // Un valor antiguo que no está en la lista se conserva para no perderlo al guardar otro campo.
      const igual = opciones.find(([v]) => v.normalize('NFD').replace(/[̀-ͯ]/g, '').toLowerCase() === String(actual ?? '').normalize('NFD').replace(/[̀-ͯ]/g, '').toLowerCase());
      if (igual) actual = igual[0];
      else if (actual) control.add(new Option(actual + ' (revisar)', actual));
      control.value = actual ?? '';
    } else if (cfg.slug === 'dataper' && nombre === 'CELULAR') {
      // Celular: solo 9 dígitos, sin espacios ni signos.
      control = Object.assign(el('input'), {value: String(actual ?? '').replace(/\D/g, '').slice(-9), inputMode: 'numeric', maxLength: 9, pattern: '9[0-9]{8}', placeholder: '9XXXXXXXX'});
      control.addEventListener('input', () => { control.value = control.value.replace(/\D/g, '').slice(0, 9); });
    } else control = Object.assign(el('input'), {value: actual ?? '', maxLength: 500});
    if (cfg.slug === 'dataper' && control.tagName === 'INPUT') {
      if (nombre === 'FECHA DE NACIMIENTO' && (!actual || /^\d{4}-\d{2}-\d{2}$/.test(actual))) {
        control.type = 'date';
        control.min = '1900-01-01';
      }
      if (nombre === 'CORREO CORPORATIVO') control.type = 'email';
      if (nombre === 'NÚMERO DE EMERGENCIA') control.type = 'tel';
    }
    if (!cfg.editar) control.disabled = true;
    control.dataset.campo = nombre; control.dataset.inicial = actual ?? '';
    fila.append(el('span', null, etiquetaCampo(nombre)), control);
    return fila;
  }
  function tarjetaDerecha(f, nuevo) {
    const caja = el('section', 'cc-ficha');
    const titulo = (t, i) => { const h = el('h4', 'cc-ficha-titulo'); h.append(icono(i), el('span', null, t)); caja.append(h); };
    if (cfg.slug === 'dataper' && !nuevo) {
      titulo('Clave del portal', 'fa-key');
      caja.append(el('p', 'cc-nota', 'El técnico entra al portal con su documento y su clave. Si la olvidó, restablécela: volverá a ser su documento ' + f.key + ' y deberá cambiarla al ingresar.'));
      if (cfg.clave_portal) {
        const boton = redondo('Restablecer clave', 'cn-naranja', 'fa-key', () => restablecerClave(f), true);
        boton.className = 'vn-restablecer-clave';
        boton.append('Restablecer clave');
        caja.append(boton);
      }
      return caja;
    }
    if (cfg.slug === 'sites' && !nuevo) {
      titulo('Ubicación', 'fa-map-location-dot');
      const lat = numero(f.datos.Latitud), lon = numero(f.datos.Longitud);
      if (lat !== null && lon !== null) {
        const a = el('a', 'vn-mapa'); a.href = 'https://www.google.com/maps?q=' + lat + ',' + lon; a.target = '_blank'; a.rel = 'noopener';
        a.append(icono('fa-map-pin'), el('span', null, lat.toFixed(5) + ', ' + lon.toFixed(5)), el('small', null, 'Abrir en Google Maps'));
        caja.append(a);
      } else caja.append(el('p', 'cc-nota', 'Sin coordenadas registradas.'));
      return caja;
    }
    if (cfg.slug === 'combustible' && !nuevo) {
      titulo('Foto del reporte', 'fa-image');
      const url = String(f.datos.FOTO || '').match(/(https?:\/\/\S+|\/(?:api|static)\/\S+)/)?.[0];
      if (url) { const a = el('a', 'vn-foto'); a.href = url; a.target = '_blank'; a.rel = 'noopener'; const img = el('img'); img.src = url; img.alt = 'Foto'; img.loading = 'lazy'; a.append(img); caja.append(a); }
      else caja.append(el('p', 'cc-nota', 'Sin foto.'));
      return caja;
    }
    return null;
  }
  function verDetalle(f, nuevo = false) {
    $('cc-solicitud-titulo').textContent = nuevo ? 'Nuevo registro · ' + cfg.titulo : [cfg.titulo, f.key, f.datos.TECNICO || f.datos.DESCRIPCION_MATERIAL || f.datos.Site || ''].filter(Boolean).join(' · ');
    const accionesCab = $('cn-dialogo-acciones');
    accionesCab.querySelectorAll('.cn-redondo').forEach(b => b.remove());
    const form = el('form', esDataper ? 'vn-ficha-personal' : 'cc-ficha vn-form'); form.noValidate = true;
    const cab = el('h4', 'cc-ficha-titulo'); cab.append(icono('fa-file-lines'), el('span', null, nuevo ? 'Datos del nuevo registro' : 'Datos'));
    if (!esDataper) form.append(cab);
    if (esDataper) form.autocomplete = 'off';
    const campoClave = nuevo ? campoEdicion(esDataper || esMaterial ? cfg.clave : cfg.clave + ' (clave)', '', null) : null;
    if (campoClave && !esDataper) form.append(campoClave);
    const campos = [...new Set([...columnasBase, ...Object.keys(f.datos)])]
      .filter(c => !['EDITADO POR', 'REVISIÓN DEL NOMBRE'].includes(c) &&
        (!(esDataper && nuevo || esMaterial) || c !== cfg.clave));
    // Campos con valores fijos: se eligen de una lista (p. ej. ESTADO en Dataper).
    function crearCampo(c) {
      const opciones = LISTAS[c];
      let inicial = '';
      if (nuevo && opciones?.length) {
        if (esMaterial) inicial = c === 'PROYECTO' ? (opciones.find(([p]) => p === 'FLM - ' + tab)?.[0] || (opciones.length === 1 ? opciones[0][0] : '')) : '';
        else if (!esDataper) inicial = opciones[0][0];
        else if (c === 'ESTADO') inicial = 'ACTIVO';
        else if (c === 'PROYECTO' && opciones.length === 1) inicial = opciones[0][0];
      }
      return campoEdicion(c, f.datos[c] ?? inicial, opciones);
    }
    if (esDataper) {
      const restantes = new Set(campos);
      const seccion = (titulo, simbolo, nombres) => {
        const panel = el('section', 'cc-ficha vn-ficha-seccion');
        const heading = el('h4', 'cc-ficha-titulo');
        heading.append(icono(simbolo), titulo);
        panel.append(heading);
        for (const c of nombres) {
          if (nuevo && c === cfg.clave) panel.append(campoClave);
          else if (restantes.delete(c)) panel.append(crearCampo(c));
        }
        if (panel.children.length > 1) form.append(panel);
      };
      seccionesDataper.forEach(args => seccion(...args));
      if (restantes.size) seccion('Otros datos', 'fa-file-lines', [...restantes]);
    } else {
      if (esMaterial && !nuevo) {
        const codigo = campoEdicion(cfg.clave, f.datos[cfg.clave] || f.key, null);
        codigo.querySelector('input').readOnly = true;
        form.append(codigo);
      }
      for (const c of campos) form.append(crearCampo(c));
    }
    if (!nuevo && f.datos['EDITADO POR']) form.append(el('p', 'cc-nota', 'Última edición: ' + f.datos['EDITADO POR']));
    const derecha = esMaterial && nuevo ? ejemplosMaterial(form) : tarjetaDerecha(f, nuevo);
    const contenedor = el('div', 'cc-validacion-columnas' + (derecha && !esDataper ? '' : ' cc-una-columna'));
    contenedor.append(form); if (derecha) contenedor.append(derecha);
    if (cfg.editar) accionesCab.prepend(redondo(nuevo ? 'Crear registro' : 'Guardar cambios', 'cn-verde', 'fa-floppy-disk', () => guardar(f, form, nuevo), true));
    if (cfg.editar && cfg.slug === 'dataper' && !nuevo) accionesCab.prepend(botonEstado(f, true));
    $('cc-solicitud-contenido').replaceChildren(contenedor);
    if (!dialogo.open) dialogo.showModal();
  }
  function ejemplosMaterial(form) {
    const ejemplos = {
      'FLM - ENTEL': [['Patch cord de fibra óptica LC–LC', 'UN'], ['Cable UTP categoría 6', 'MT']],
      'FLM - CLARO': [['Conector RJ45 categoría 6', 'UN'], ['Cable de puesta a tierra', 'MT']],
      'FLM - INTEGRATEL': [['Fusible para tablero DC', 'UN'], ['Terminal de compresión para cable de potencia', 'UN']],
      'FLM - PEXT': [['Pigtail de fibra óptica SC/APC', 'UN'], ['Fibra óptica monomodo para planta externa', 'MT']],
    };
    const panel = el('section', 'cc-ficha');
    const titulo = el('h4', 'cc-ficha-titulo');
    titulo.append(icono('fa-boxes-stacked'), 'Materiales de ejemplo');
    panel.append(titulo, el('p', 'cc-nota', 'Elige un ejemplo para completar la descripción, el proyecto y la unidad. Ingresa el código real del material.'));
    const lista = el('div', 'vn-material-ejemplos');
    for (const [proyecto] of LISTAS.PROYECTO || []) {
      for (const [descripcion, unidad] of ejemplos[proyecto] || []) {
        const opcion = el('button', 'vn-material-ejemplo');
        opcion.type = 'button';
        opcion.append(el('strong', null, descripcion), el('small', null, proyecto + ' · ' + unidad));
        opcion.onclick = () => {
          for (const [campo, valor] of Object.entries({DESCRIPCION_MATERIAL: descripcion, PROYECTO: proyecto, UM: unidad})) {
            form.querySelector('[data-campo="' + campo + '"]').value = valor;
          }
          form.querySelector('[data-campo="COD_MATERIAL"]').focus();
        };
        lista.append(opcion);
      }
    }
    panel.append(lista);
    return panel;
  }
  async function guardar(f, form, nuevo) {
    const controles = [...form.querySelectorAll('[data-campo]')];
    if (nuevo) {
      const clave = controles.shift().value.trim();
      if (!clave) throw Error(esMaterial ? 'Ingresa el código de material.' : 'Escribe ' + cfg.clave + '.');
      const datos = Object.fromEntries(controles.filter(c => c.value.trim()).map(c => [c.dataset.campo, c.value.trim()]));
      if (esMaterial && !datos.DESCRIPCION_MATERIAL) throw Error('Ingresa la descripción del material.');
      const r = await fetch('/api/vista/' + cfg.slug + '/agregar', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({key: clave, data: datos})});
      const j = await r.json().catch(() => ({}));
      if (!r.ok || j.error) throw Error(j.error || 'No se pudo crear el registro.');
    } else {
      const cambios = controles.filter(c => c.value !== c.dataset.inicial);
      if (!cambios.length) { dialogo.close(); return; }
      for (const c of cambios) {
        const r = await fetch('/api/vista/' + cfg.slug + '/actualizar', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({key: f.key, field: c.dataset.campo, value: c.value})});
        const j = await r.json().catch(() => ({}));
        if (!r.ok || j.error) throw Error(c.dataset.campo + ': ' + (j.error || 'no se pudo guardar.'));
      }
    }
    dialogo.close(); await cargar();
  }

  // ── Usuarios ──
  const ROLES = cfg.pestanas.map(([v, t]) => [v, t]);
  function verUsuario(f, nuevo = false) {
    const u = f.usuario || {nombre: '', username: '', rol: 'supervisor', proyectos: []};
    $('cc-solicitud-titulo').textContent = nuevo ? 'Nuevo usuario' : 'Usuario · ' + (u.nombre || u.username);
    const accionesCab = $('cn-dialogo-acciones');
    accionesCab.querySelectorAll('.cn-redondo').forEach(b => b.remove());
    const form = el('form', 'cc-ficha vn-form'); form.noValidate = true;
    const cab = el('h4', 'cc-ficha-titulo'); cab.append(icono('fa-id-badge'), el('span', null, 'Datos')); form.append(cab);
    const personales = [['primer_nombre', 'Primer nombre'], ['segundo_nombre', 'Segundo nombre'], ['apellido_paterno', 'Apellido paterno'], ['apellido_materno', 'Apellido materno'], ['fecha_nacimiento', 'Fecha de nacimiento']];
    for (const [key, label] of personales) {
      const campo = campoEdicion(label, u[key] || '');
      const input = campo.querySelector('input');
      if (key === 'fecha_nacimiento') input.type = 'date'; else input.maxLength = 60;
      form.append(campo);
    }
    form.append(campoEdicion('Usuario', u.username), campoEdicion('Rol', u.rol, ROLES));
    const clave = campoEdicion(nuevo ? 'Clave' : 'Nueva clave (vacío = no cambia)', ''); clave.querySelector('input').type = 'password'; clave.querySelector('input').autocomplete = 'new-password';
    form.append(clave);
    const derecha = el('section', 'cc-ficha');
    const h = el('h4', 'cc-ficha-titulo'); h.append(icono('fa-layer-group'), el('span', null, 'Módulos con acceso')); derecha.append(h);
    const lista = el('div', 'vn-modulos');
    const asignados = new Set(u.proyectos);
    const visibles = new Set(cfg.proyectos.map(p => p.id));
    const accesosOcultos = [...asignados].filter(id => !visibles.has(id));
    for (const p of cfg.proyectos) {
      const l = el('label'), c = Object.assign(el('input'), {type: 'checkbox', value: p.id, checked: asignados.has(p.id)});
      l.append(c, el('span', null, p.nombre)); lista.append(l);
    }
    derecha.append(lista);
    // Celular: el depositante de Caja Chica entra directo a "Por depositar" desde el móvil.
    const celular = el('label', 'vn-interruptor');
    const depositante = Object.assign(el('input'), {type: 'checkbox', checked: !!u.depositante});
    depositante.setAttribute('role', 'switch');
    const textoCel = el('span'); textoCel.append(el('strong', null, 'Depositante de Caja Chica'),
      el('small', null, 'En el celular entra directo a "Por depositar" y deposita con su captura. Necesita el módulo Caja Chica. En computadora sigue viendo Nucleus normal.'));
    celular.append(depositante, textoCel);
    const hCel = el('h4', 'cc-ficha-titulo'); hCel.append(icono('fa-mobile-screen'), el('span', null, 'Celular'));
    derecha.append(hCel, celular);
    const contenedor = el('div', 'cc-validacion-columnas'); contenedor.append(form, derecha);
    accionesCab.prepend(redondo(nuevo ? 'Crear usuario' : 'Guardar cambios', 'cn-verde', 'fa-floppy-disk', async () => {
      // Campo por su etiqueta; vacío si no existe (el formulario ya no tiene "Nombre": se arma con los datos personales).
      const v = n => (form.querySelector('[data-campo="' + n + '"]')?.value || '').trim();
      const cuerpo = {username: v('Usuario'), rol: v('Rol'), password: clave.querySelector('input').value,
                      proyectos: [...accesosOcultos, ...[...lista.querySelectorAll('input:checked')].map(c => Number(c.value))]};
      if (!nuevo) cuerpo.id = u.id;
      for (const [key, label] of personales) cuerpo[key] = v(label);
      cuerpo.nombre = [cuerpo.primer_nombre, cuerpo.segundo_nombre, cuerpo.apellido_paterno, cuerpo.apellido_materno].filter(Boolean).join(' ');
      if (!cuerpo.username) throw Error('Escribe el usuario.');
      if (nuevo && !cuerpo.password) throw Error('Escribe la clave.');
      const r = await fetch('/api/admin/usuario', {method: nuevo ? 'POST' : 'PUT', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(cuerpo)});
      const j = await r.json().catch(() => ({}));
      if (!r.ok || j.error) throw Error(j.error || 'No se pudo guardar el usuario.');
      const id = nuevo ? j.id : u.id;
      if (id && depositante.checked !== !!u.depositante) {
        const d = await fetch('/api/vista/usuarios/depositante', {method: 'POST', headers: {'Content-Type': 'application/json'},
          body: JSON.stringify({id, activo: depositante.checked})});
        if (!d.ok) throw Error((await d.json().catch(() => ({}))).error || 'Se guardó el usuario, pero no la opción de celular.');
      }
      dialogo.close(); await cargar();
    }, true));
    $('cc-solicitud-contenido').replaceChildren(contenedor);
    if (!dialogo.open) dialogo.showModal();
  }

  // Usuarios: desplegable de módulos para no llenar la tabla con una lista cortada.
  let menuUsuarioModulos = null, anclaUsuarioModulos = null;
  const modulosDeUsuario = f => {
    const u = f.usuario || {};
    if (u.rol === 'zeno') return cfg.proyectos.map(p => p.nombre);
    const nombres = new Map(cfg.proyectos.map(p => [Number(p.id), p.nombre]));
    return (u.proyectos || []).map(id => nombres.get(Number(id))).filter(Boolean);
  };
  function cerrarMenuUsuarioModulos() {
    if (anclaUsuarioModulos) anclaUsuarioModulos.setAttribute('aria-expanded', 'false');
    menuUsuarioModulos?.remove();
    menuUsuarioModulos = null; anclaUsuarioModulos = null;
  }
  function abrirMenuUsuarioModulos(f, boton) {
    if (menuUsuarioModulos && anclaUsuarioModulos === boton) { cerrarMenuUsuarioModulos(); return; }
    cerrarMenuUsuarioModulos();
    const u = f.usuario || {}, modulos = modulosDeUsuario(f);
    const menuMod = el('div', 'cn-menu vn-modulos-menu');
    menuMod.setAttribute('role', 'dialog');
    menuMod.setAttribute('aria-label', 'Módulos con acceso de ' + (u.nombre || u.username || 'usuario'));
    menuMod.append(el('strong', 'vn-modulos-titulo', u.rol === 'zeno' ? 'Acceso total' : 'Módulos asignados'));
    const lista = el('div', 'vn-modulos-lista');
    if (!modulos.length) lista.append(el('span', 'vn-modulo-vacio', 'Sin módulos asignados'));
    else for (const nombre of modulos) {
      const item = el('span', 'vn-modulo-item');
      item.append(icono('fa-cube'), el('span', null, nombre));
      lista.append(item);
    }
    menuMod.append(lista);
    menuMod.addEventListener('click', e => e.stopPropagation());
    document.body.append(menuMod);
    const rect = boton.getBoundingClientRect(), caja = menuMod.getBoundingClientRect();
    let left = rect.left;
    if (left + caja.width > innerWidth - 8) left = rect.right - caja.width;
    left = Math.max(8, Math.min(left, innerWidth - caja.width - 8));
    const top = Math.max(8, Math.min(rect.bottom + 5, innerHeight - caja.height - 8));
    menuMod.style.top = top + 'px'; menuMod.style.left = left + 'px';
    boton.setAttribute('aria-expanded', 'true');
    menuUsuarioModulos = menuMod; anclaUsuarioModulos = boton;
  }
  function botonModulosUsuario(f) {
    const u = f.usuario || {}, total = modulosDeUsuario(f).length;
    const boton = el('button', 'vn-user-modules');
    boton.type = 'button';
    boton.append(el('span', null, u.rol === 'zeno' ? 'Todos' : total + (total === 1 ? ' módulo' : ' módulos')),
      icono('fa-chevron-down'));
    boton.setAttribute('aria-haspopup', 'dialog');
    boton.setAttribute('aria-expanded', 'false');
    boton.setAttribute('aria-label', u.rol === 'zeno' ? 'Ver todos los módulos' : `Ver ${total} módulos`);
    boton.addEventListener('click', e => { e.stopPropagation(); abrirMenuUsuarioModulos(f, boton); });
    return boton;
  }
  function botonEditarUsuario(f) {
    const boton = el('button', 'vn-user-edit');
    boton.type = 'button'; boton.title = 'Editar usuario';
    boton.setAttribute('aria-label', 'Editar ' + (f.usuario?.nombre || f.usuario?.username || 'usuario'));
    boton.append(icono('fa-pen'), el('span', null, 'Editar'));
    boton.addEventListener('click', () => verUsuario(f));
    return boton;
  }
  const fechaUsuario = valor => {
    const partes = /^(\d{4})-(\d{2})-(\d{2})$/.exec(String(valor || ''));
    return partes ? `${partes[3]}/${partes[2]}/${partes[1]}` : (valor || '—');
  };
  document.addEventListener('click', e => { if (menuUsuarioModulos && !menuUsuarioModulos.contains(e.target)) cerrarMenuUsuarioModulos(); });
  document.addEventListener('scroll', cerrarMenuUsuarioModulos, true);
  window.addEventListener('resize', cerrarMenuUsuarioModulos);

  // ── Pintar ──
  function pintar() {
    cerrarMenuAcciones();
    cerrarMenuUsuarioModulos();
    actualizarSwitchEstado();
    document.querySelectorAll('.cn-tab').forEach(b => { b.classList.toggle('activa', b.dataset.tab === tab); b.setAttribute('aria-selected', b.dataset.tab === tab); });
    document.querySelectorAll('[data-cuenta]').forEach(n => { n.textContent = filas.filter(f => coincidePestana(f, n.dataset.cuenta)).length.toLocaleString('es-PE'); });
    if (cfg.suma) document.querySelectorAll('[data-plata]').forEach(p => {
      const s = filas.filter(f => !p.dataset.plata || f.pestana === p.dataset.plata).reduce((t, f) => t + (numero(f.datos[cfg.suma]) || 0), 0);
      p.textContent = s.toLocaleString('es-PE', {maximumFractionDigits: 1}) + ' ' + cfg.unidad;
    }); else document.querySelectorAll('[data-plata]').forEach(p => { p.hidden = true; });
    pintarEncabezado();
    const lista = $('cn-lista'); lista.replaceChildren();
    const visibles = base();
    if (!visibles.length) { lista.append(el('p', 'cc-vacio', filas.length ? 'Ningún registro coincide con los filtros.' : 'No hay registros.')); return; }
    for (const f of visibles.slice(0, limite)) {
      const fila = el('div', 'cc-card cc-resumen cc-fila-solicitud' + (esUsuarios ? ' vn-fila-usuario' : '') + (esDataper && esCesado(f) ? ' vn-fila-cesada' : ''));
      if (eliminar) {
        const celda = el('span', 'cc-seleccion');
        const check = Object.assign(el('input'), {type: 'checkbox', checked: seleccionadas.has(f.key)});
        check.setAttribute('aria-label', 'Seleccionar ' + f.key);
        check.addEventListener('change', () => {
          if (check.checked) seleccionadas.add(f.key);
          else seleccionadas.delete(f.key);
          actualizarEliminar();
        });
        celda.append(check);
        fila.append(celda);
      }
      const controles = el('span', 'cc-acciones-rapidas cc-col-acciones');
      if (esDataper) controles.append(tuercaDataper(f), avatarDataper(f));
      else controles.append(...(esUsuarios ? [botonEditarUsuario(f)] : acciones(f)));
      fila.append(controles);
      for (const c of columnas) {
        const texto = valor(f, c);
        const celda = el('span', esUsuarios ? 'vn-usuario-texto' : '');
        if (esUsuarios && texto) celda.title = texto;
        if (esUsuarios && c === 'Módulos') {
          celda.classList.add('vn-user-modules-cell');
          celda.append(botonModulosUsuario(f));
        } else if (esUsuarios && c === 'Fecha de nacimiento') {
          celda.textContent = fechaUsuario(texto);
        } else if (esUsuarios && c === 'Caja Chica' && texto) {
          const etiqueta = el('span', 'vn-user-depositante');
          etiqueta.append(icono('fa-money-bill-transfer'), 'Depositante');
          celda.append(etiqueta);
        } else {
          const marca = esDataper && c === 'PROYECTO' ? window.NucleusProjectBadge?.brand(texto) : '';
          if (marca) celda.append(el('span', 'project-badge project-badge--' + marca, texto));
        else if (esDataper && c === 'CARGO' && texto !== '—' && texto.trim()) {
          const cargo = el('span', 'vn-cargo');
          cargo.append(icono('fa-briefcase'), el('span', null, texto));
          celda.append(cargo);
        } else if (esDataper && c === 'ESTADO' && ['ACTIVO', 'CESADO'].includes(texto.trim())) {
          const cesado = esCesado(f);
          const estado = el('span', 'vn-estado ' + (cesado ? 'vn-estado-cesado' : 'vn-estado-activo'));
          estado.append(icono(cesado ? 'fa-user-xmark' : 'fa-circle-check'), cesado ? 'Cesado' : 'Activo');
          celda.append(estado);
        } else celda.textContent = texto;
        }
        fila.append(celda);
      }
      lista.append(fila);
    }
    if (visibles.length > limite) {
      const mas = el('button', 'cc-btn vn-mas', 'Mostrar ' + Math.min(POR_PAGINA, visibles.length - limite) + ' más · ' + visibles.length.toLocaleString('es-PE') + ' en total');
      mas.type = 'button'; mas.addEventListener('click', () => { limite += POR_PAGINA; pintar(); });
      lista.append(mas);
    }
  }

  // ── Barra ──
  document.querySelectorAll('.cn-tab').forEach(b => b.addEventListener('click', () => {
    tab = b.dataset.tab; filtros = {}; busquedas = {}; limite = POR_PAGINA;
    try { localStorage.setItem(memoria + '-tab', tab); } catch (_) {}
    pintar();
  }));
  switchEstado?.addEventListener('click', () => {
    verCesados = !verCesados;
    filtros = {}; busquedas = {}; limite = POR_PAGINA;
    pintar();
  });
  $('cc-buscar').addEventListener('input', () => { limite = POR_PAGINA; pintar(); });
  $('vn-nuevo')?.addEventListener('click', () => esUsuarios ? verUsuario({}, true) : verDetalle({key: '', datos: {}}, true));
  $('cc-excel').addEventListener('click', async () => {
    const lista = base();
    if (!lista.length) return;
    if (esUsuarios) return copiar(lista, true);
    const r = await fetch('/api/vista/' + cfg.slug + '/exportar', {method: 'POST', headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({ids: lista.map(f => f.id), columnas})});
    if (!r.ok) return avisar('No se pudo exportar.');
    const a = el('a'); a.href = URL.createObjectURL(await r.blob()); a.download = cfg.titulo + '.xlsx'; document.body.append(a); a.click(); a.remove();
  });
  eliminar?.addEventListener('click', async () => {
    const keys = [...seleccionadas];
    if (!keys.length || !await confirmar(`¿Eliminar definitivamente los ${keys.length} registros seleccionados?`, 'Eliminar registros')) return;
    eliminar.disabled = true;
    try {
      const respuesta = await fetch('/api/vista/dataper/eliminar', {method: 'POST',
        headers: {'Content-Type': 'application/json'}, body: JSON.stringify({keys})});
      const datos = await respuesta.json().catch(() => ({}));
      if (!respuesta.ok || !datos.success) throw Error(datos.error || 'No se pudieron eliminar los registros.');
      seleccionadas.clear();
      actualizarEliminar();
      await cargar();
    } catch (error) {
      avisar(error.message);
    } finally {
      eliminar.disabled = false;
    }
  });
  async function copiar(lista, comoExcel) {
    const texto = [columnas.join('\t'), ...lista.map(f => columnas.map(c => valor(f, c).replace(/\s+/g, ' ')).join('\t'))].join('\n');
    try { await navigator.clipboard.writeText(texto); avisar(lista.length + ' filas copiadas' + (comoExcel ? ': pégalas en Excel.' : '.')); }
    catch (_) { avisar('No se pudo copiar al portapapeles.'); }
  }
  const ajustes = $('cn-ajustes-btn'), menu = $('cn-ajustes-menu');
  const cerrarMenu = () => { menu.hidden = true; ajustes.setAttribute('aria-expanded', 'false'); };
  ajustes.addEventListener('click', e => { e.stopPropagation(); const abrir = menu.hidden; menu.hidden = !abrir; ajustes.setAttribute('aria-expanded', String(abrir)); });
  document.addEventListener('click', e => { if (!menu.hidden && !menu.contains(e.target)) cerrarMenu(); });
  menu.addEventListener('click', e => {
    const opcion = e.target.closest('[data-accion]'); if (!opcion) return;
    e.stopPropagation(); cerrarMenu();
    const a = opcion.dataset.accion;
    if (a === 'copiar') return copiar(base());
    if (a === 'limpiar') { filtros = {}; busquedas = {}; orden = null; $('cc-buscar').value = ''; }
    if (a === 'restablecer') { columnas = [...columnasBase]; try { localStorage.removeItem(memoria + '-columnas'); } catch (_) {} }
    limite = POR_PAGINA; pintar();
  });
  document.addEventListener('keydown', e => {
    if (e.key === 'Escape') {
      $('cn-filtro').hidden = true; cerrarMenu(); cerrarMenuAcciones(); cerrarMenuUsuarioModulos();
    }
  });

  async function cargar() {
    const r = await fetch('/api/vista/' + cfg.slug + '/lista'); const j = await r.json().catch(() => ({}));
    if (!r.ok) { $('cn-lista').replaceChildren(el('p', 'cc-alerta', j.error || 'No se pudo cargar.')); return; }
    if (esUsuarios) {
      const nombres = Object.fromEntries(cfg.proyectos.map(p => [Number(p.id), p.nombre]));
      columnasBase = ['Nombre completo', 'Primer nombre', 'Segundo nombre', 'Apellido paterno',
        'Apellido materno', 'Fecha de nacimiento', 'Usuario', 'Rol', 'Módulos', 'Caja Chica'];
      filas = j.usuarios.map(u => ({id: u.id, key: u.username, pestana: u.rol, usuario: u,
        datos: {'Nombre completo': u.nombre || u.username, 'Primer nombre': u.primer_nombre || '',
                'Segundo nombre': u.segundo_nombre || '', 'Apellido paterno': u.apellido_paterno || '',
                'Apellido materno': u.apellido_materno || '', 'Fecha de nacimiento': u.fecha_nacimiento || '',
                Usuario: u.username, Rol: (ROLES.find(r => r[0] === u.rol) || [0, u.rol])[1],
                'Módulos': (u.rol === 'zeno' ? cfg.proyectos.map(p => p.nombre)
                  : (u.proyectos || []).map(p => nombres[Number(p)]).filter(Boolean)).join(', '),
                'Caja Chica': u.depositante ? 'Depositante' : ''}}));
    } else { columnasBase = j.columnas; filas = j.filas; }
    let guardadas = null;
    try { guardadas = JSON.parse(localStorage.getItem(memoria + '-columnas') || 'null'); } catch (_) {}
    columnas = Array.isArray(guardadas) && guardadas.length === columnasBase.length && columnasBase.every(c => guardadas.includes(c)) ? guardadas : [...columnasBase];
    pintar();
  }
  // Desde Seguimiento: "Registrar en Dataper" abre el formulario nuevo con el nombre del ticket ya puesto.
  const pedido = new URLSearchParams(location.search);
  cargar().then(() => {
    if (!esDataper || !cfg.editar || !pedido.get('nuevo')) return;
    const datos = {TECNICO: pedido.get('nuevo').trim().toUpperCase()};
    if (pedido.get('proyecto')) datos.PROYECTO = pedido.get('proyecto');
    verDetalle({key: '', datos}, true);
    history.replaceState(null, '', location.pathname);
  });
})();
