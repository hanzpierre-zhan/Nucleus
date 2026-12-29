/* Caja Chica · gestión en Nucleus: validar, depositar y revisar cada ítem. */
(() => {
  'use strict';
  const $ = id => document.getElementById(id);
  const ESTADOS = {PENDIENTE: 'Pendiente', VALIDADO: 'Validado', DEPOSITADO: 'Depositado', POR_DEVOLVER: 'Por devolver',
                   SUSTENTO: 'Sustentada', ARCHIVADO: 'Archivado', RECHAZADO: 'Rechazado · con el técnico', ANULADO: 'Anulado'};
  // Una solicitud que volvió a una etapa anterior se marca con su motivo de retorno.
  const RETORNO = {desde_deposito: ['Rechazado en depósito', 'cc-retorno'], reenviada: ['Corregida y reenviada', 'cc-reenviada']};
  const ITEM = {POR_RENDIR: 'Por rendir', EN_REVISION: 'En revisión', APROBADO: 'Aprobado', RECHAZADO: 'Rechazado', DEVUELTO: 'Se devuelve'};
  const el = (tag, cls, texto) => { const n = document.createElement(tag); if (cls) n.className = cls; if (texto !== undefined) n.textContent = texto; return n; };
  const dinero = v => 'S/ ' + Number(v || 0).toLocaleString('es-PE', {minimumFractionDigits: 2, maximumFractionDigits: 2});
  const avisar = m => (window.nucleusAlert || alert)(m);
  const confirmar = async (mensaje, titulo, opciones) => window.nucleusConfirm ? window.nucleusConfirm(mensaje, titulo, opciones) : confirm(mensaje);
  const permisos = document.querySelector('[data-gestionar]').dataset;
  const puedeGestionar = permisos.gestionar === 'si';
  const puedeEliminar = permisos.eliminar === 'si';
  const esAdmin = permisos.admin === 'si';
  const seleccionadas = new Set();
  const eliminar = $('cc-eliminar');
  let eliminando = false;
  const dialogo = $('cc-solicitud-dialogo');
  const configuracion = JSON.parse($('cc-revision-config').textContent);
  const OFICINA = configuracion.oficina || {};
  const csrfToken = () => $('cc-excel')?.dataset.csrf || document.querySelector('.cc-gestion')?.dataset.csrf || '';
  function esSolicitudOficina(sol) {
    return !!OFICINA.activa && sol.documento === OFICINA.documento;
  }
  function tieneItemsPorRendir(sol) {
    return ['DEPOSITADO', 'POR_DEVOLVER'].includes(sol.estado)
      && (sol.items || []).some(i => ['POR_RENDIR', 'RECHAZADO'].includes(i.estado));
  }
  function puedeRendirOficina(sol) {
    // Propia solicitud de oficina o gestor que apoya a rendir por el técnico.
    return tieneItemsPorRendir(sol) && (esSolicitudOficina(sol) || puedeGestionar);
  }
  const botonPendientes = $('cc-solo-pendientes');
  let soloPendientes = false;
  let ocultarAntiguos = false;
  try { ocultarAntiguos = localStorage.getItem('cc-ocultar-antiguos') === '1'; } catch (_) {}
  let modoRegularizacion = false;
  const ETAPAS_FLUJO = ['validacion', 'deposito', 'por_rendir', 'revision', 'sustento', 'archivado'];
  // En regularización la solicitud se ve en su etapa y en las siguientes del flujo.
  // Cuando se regulariza y avanza, deja de mostrarse en las anteriores.
  const enPestana = (s, pestana) => {
    if (s.etapas.includes(pestana)) return true;
    if (!modoRegularizacion || !s.regularizable) return false;
    const actuales = ETAPAS_FLUJO.map((e, i) => s.etapas.includes(e) ? i : -1).filter(i => i >= 0);
    if (!actuales.length) return false;
    const destino = ETAPAS_FLUJO.indexOf(pestana);
    return destino > Math.min(...actuales);
  };
  const tienePendientes = sol => sol.etapas.includes('pendientes');
  let solicitudes = [], transito = [], tab = 'validacion', solicitudAbierta = null;
  try { tab = localStorage.getItem('cc-tab') || tab; } catch (_) {}
  if (!document.querySelector('.cc-tab[data-tab="' + tab + '"]')) tab = 'validacion';  // p. ej. la antigua pestaña "cerradas"

  async function accion(sol, nombre, cuerpo) {
    const opciones = cuerpo instanceof FormData ? {method: 'POST', body: cuerpo}
      : {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(cuerpo || {})};
    if (['editar', 'documentos', 'cm_site', 'tecnico'].includes(nombre)) opciones.headers = {...opciones.headers, 'X-CSRF-Token': $('cc-excel').dataset.csrf};
    const r = await fetch('/api/caja-chica/' + sol.id + '/' + nombre, opciones);
    const j = await r.json().catch(() => ({}));
    if (!r.ok) throw Error(j.error || 'No se pudo completar la acción.');
    const i = solicitudes.findIndex(s => s.id === sol.id);
    if (i >= 0) solicitudes[i] = j.solicitud;
    if (nombre === 'rechazar' && sol.estado === 'VALIDADO' && j.solicitud?.estado === 'PENDIENTE') {
      tab = 'validacion';
      filtros = {};
      busquedas = {};
      seleccionadas.clear();
      try { localStorage.setItem('cc-tab', tab); } catch (_) {}
    }
    pintar();
    if (dialogo.open && solicitudAbierta === sol.id && j.solicitud) {
      if (nombre === 'depositar') dialogo.close();
      else verDetalle(j.solicitud);
    }
  }
  const estadosPorEtapa = {
    por_rendir: ['POR_RENDIR', 'RECHAZADO'],
    revision: ['EN_REVISION'],
    sustento: ['APROBADO', 'DEVUELTO'],
    archivado: ['APROBADO', 'DEVUELTO'],
  };
  function itemsEtapa(sol, etapa = tab) {
    const estados = estadosPorEtapa[etapa];
    return estados ? sol.items.filter(item =>
      estados.includes(item.estado) && (item.estado !== 'DEVUELTO' || ['SUSTENTO', 'ARCHIVADO'].includes(sol.estado))) : sol.items;
  }
  const importeEtapa = (sol, etapa = tab) => sol.montos_etapa?.[etapa] ?? sol.total;

  const intentar = fn => async (...a) => { try { await fn(...a); } catch (e) { avisar(e.message); } };
  function boton(texto, clase, fn) { const b = el('button', 'cc-btn ' + clase, texto); b.type = 'button'; b.addEventListener('click', async () => { b.disabled = true; try { await fn(); } finally { b.disabled = false; } }); return b; }
  // Ventana para escribir un motivo: título, datos de contexto, motivos rápidos y texto libre.
  // Devuelve el texto o null si se cancela.
  const SUGERENCIAS = {
    item: ['La boleta no se lee', 'El RUC no coincide', 'El monto no coincide con la boleta', 'Falta la foto de evidencia', 'El comprobante no es válido'],
    rechazar: ['Falta la cotización', 'El monto no corresponde', 'Falta el correo de validación', 'Datos bancarios incorrectos'],
    anular: ['Solicitud duplicada', 'Ya no se necesita', 'Registrada por error'],
  };
  function pedirMotivo({titulo, subtitulo = '', datos = [], sugerencias = [], ayuda = '', okText = 'Rechazar', iconoNombre = 'fa-rotate-left'}) {
    return new Promise(resolve => {
      const dialogo = el('dialog', 'cc-motivo');
      const form = el('form', 'cc-motivo-form'); form.method = 'dialog';
      const cabeza = el('header', 'cc-motivo-cabeza');
      const marca = el('span', 'cc-motivo-icono'); marca.append(icono(iconoNombre));
      const textos = el('div'); textos.append(el('h3', null, titulo));
      if (subtitulo) textos.append(el('p', null, subtitulo));
      cabeza.append(marca, textos);
      form.append(cabeza);
      if (datos.length) {
        const lista = el('dl', 'cc-motivo-datos');
        for (const [k, v, clase] of datos.filter(d => d[1])) { const d = el('div', clase || null); d.append(el('dt', null, k), el('dd', null, v)); lista.append(d); }
        form.append(lista);
      }
      const texto = Object.assign(el('textarea'), {rows: 3, maxLength: 300, required: true, placeholder: 'Escribe el motivo…'});
      texto.setAttribute('aria-label', titulo);
      if (sugerencias.length) {
        // En <nav> para que el decorador de botones del sitio no les cambie el estilo.
        const chips = el('nav', 'cc-motivo-chips'); chips.setAttribute('aria-label', 'Motivos frecuentes');
        for (const sugerencia of sugerencias) {
          const chip = el('button', 'cc-motivo-chip', sugerencia); chip.type = 'button';
          chip.addEventListener('click', () => {
            texto.value = texto.value.trim() ? texto.value.trim().replace(/[.;,]?$/, '; ') + sugerencia.toLowerCase() : sugerencia;
            chip.classList.add('usado'); texto.focus(); validar();
          });
          chips.append(chip);
        }
        form.append(el('span', 'cc-motivo-etiqueta', 'Motivos frecuentes'), chips);
      }
      form.append(el('span', 'cc-motivo-etiqueta', 'Motivo'), texto);
      if (ayuda) form.append(el('p', 'cc-motivo-ayuda', ayuda));
      const pie = el('nav', 'cc-motivo-pie');
      const cancelar = el('button', 'cc-motivo-cancelar', 'Cancelar'); cancelar.type = 'button'; cancelar.value = '';
      const ok = el('button', 'cc-motivo-ok'); ok.type = 'submit'; ok.value = 'ok';
      ok.append(icono(iconoNombre), el('span', null, okText));
      pie.append(cancelar, ok);
      form.append(pie);
      dialogo.append(form);
      const validar = () => { ok.disabled = !texto.value.trim(); };
      texto.addEventListener('input', validar); validar();
      texto.addEventListener('keydown', e => { if (e.key === 'Enter' && (e.ctrlKey || e.metaKey) && texto.value.trim()) form.requestSubmit(ok); });
      cancelar.addEventListener('click', () => dialogo.close(''));
      dialogo.addEventListener('close', () => {
        resolve(dialogo.returnValue === 'ok' && texto.value.trim() ? texto.value.trim() : null);
        dialogo.remove();
      });
      document.body.append(dialogo);
      dialogo.showModal();
      texto.focus();
    });
  }
  function conMotivo(sol, nombre, opciones, extra = {}) {
    if (typeof opciones === 'string') opciones = {titulo: opciones};
    return intentar(async () => {
      const motivo = await pedirMotivo(opciones);
      if (motivo === null) return;
      await accion(sol, nombre, {...extra, motivo});
    });
  }
  // Ítems aprobados en Sustentado mientras la solicitud espera la devolución u otros ítems.
  const rechazableEnSustento = sol => ['POR_DEVOLVER', 'DEPOSITADO'].includes(sol.estado)
    && (sol.items || []).some(i => i.estado === 'APROBADO');
  const MOTIVO_DEVOLUCION = sol => ({titulo: 'Rechazar devolución', subtitulo: sol.codigo + ' · ' + (sol.tecnico || ''),
    datos: [['Monto', dinero(sol.devolucion_monto || sol.diferencia)]],
    sugerencias: ['La transferencia no llegó', 'El monto no coincide', 'La captura no se lee', 'No se ve la operación'],
    ayuda: 'El técnico deberá volver a subir la captura.'});
  function motivoItem(sol, item) {
    const sobrante = Number(item.monto) - Number(item.monto_gastado || 0);
    return {
      titulo: 'Rechazar ' + item.tipo_gasto, subtitulo: sol.codigo + ' · ' + (sol.tecnico || ''),
      datos: [['Comprobante', (item.comprobantes || []).map(c => c.comprobante).join(' / ') || item.comprobante], ['Solicitado', dinero(item.monto)],
        ['Gastó', item.monto_gastado && dinero(item.monto_gastado)], ['Sobrante', sobrante > 0 && item.monto_gastado ? dinero(sobrante) : '', 'naranja'],
        ['Excede lo depositado', sobrante < 0 && item.monto_gastado ? dinero(-sobrante) : '', 'rojo']],
      sugerencias: SUGERENCIAS.item, ayuda: 'El técnico verá este motivo y podrá corregir el ítem o devolverlo.',
    };
  }
  function foto(sol, nombre, etiqueta) {
    const enlace = el('a', 'cc-foto');
    enlace.href = '/mobile/caja-chica/foto/' + sol.id + '/' + nombre;
    enlace.target = '_blank';
    enlace.rel = 'noopener';
    enlace.title = etiqueta;
    enlace.setAttribute('aria-label', etiqueta);
    const icono = el('i', 'fa-solid fa-camera');
    icono.setAttribute('aria-hidden', 'true');
    enlace.append(icono);
    return enlace;
  }

  function botonRapido(sol, etiqueta, clase, simbolo, ejecutar) {
    const b = boton('', 'cc-rapida ' + clase, ejecutar);
    b.title = etiqueta;
    b.setAttribute('aria-label', etiqueta + ' ' + sol.codigo);
    b.append(icono(simbolo));
    b.addEventListener('click', e => { e.stopPropagation(); e.preventDefault(); });
    return b;
  }
  // SLA de "Por rendir": tiempo desde que se confirmó el depósito (depositado_en viene en UTC).
  // Plazo para rendir: 24 h. Semáforo: azul < 6 h, verde < 12 h, amarillo < 18 h, ámbar < 24 h, rojo vencido.
  const NIVELES_SLA = [[6, 'cc-sla-azul'], [12, 'cc-sla-verde'], [18, 'cc-sla-amarillo'], [24, 'cc-sla-ambar'], [Infinity, 'cc-sla-rojo']];
  function pintarSla(nodo) {
    const horas = Math.max(0, Math.floor((Date.now() - new Date(nodo.dataset.sla + 'Z')) / 3600000));
    const dias = Math.floor(horas / 24);
    nodo.querySelector('.cc-sla-tiempo').textContent = dias ? dias + 'd ' + (horas % 24) + 'h' : horas + 'h';
    const nivel = NIVELES_SLA.find(([limite]) => horas < limite)[1];
    NIVELES_SLA.forEach(([, clase]) => nodo.classList.toggle(clase, clase === nivel));
  }
  const fechaDeposito = sol => new Date(sol.depositado_en + 'Z').toLocaleString('es-PE', {dateStyle: 'short', timeStyle: 'short'});
  function sla(sol) {
    if (!sol.depositado_en) return el('span', 'cc-sla', '—');
    const chip = boton('', 'cc-sla', () => verDetalle(sol));
    chip.dataset.sla = sol.depositado_en;
    chip.title = 'Depositado el ' + fechaDeposito(sol) + ' · ver solicitud';
    chip.setAttribute('aria-label', 'Ver solicitud ' + sol.codigo);
    chip.append(icono('fa-clock'), el('span', 'cc-sla-tiempo'));
    chip.addEventListener('click', e => e.stopPropagation());
    pintarSla(chip); return chip;
  }
  setInterval(() => document.querySelectorAll('[data-sla]').forEach(pintarSla), 60000);
  // Archivado: SLA desde el depósito hasta que terminó de rendir (último ítem rendido).
  const horasEntre = (a, b) => Math.max(0, Math.floor((new Date(b + 'Z') - new Date(a + 'Z')) / 3600000));
  const duracion = horas => { const d = Math.floor(horas / 24); return d ? d + 'd ' + (horas % 24) + 'h' : horas + 'h'; };
  const fechaCorta = f => new Date(f + 'Z').toLocaleString('es-PE', {dateStyle: 'short', timeStyle: 'short'});
  function slaArchivo(sol) {
    const rendidos = sol.items.map(i => i.rendido_en).filter(Boolean).sort();
    const fin = rendidos.at(-1) || sol.archivado_en;
    if (!sol.depositado_en || !fin) return el('span', 'cc-sla', '—');
    const total = horasEntre(sol.depositado_en, fin);
    const chip = boton('', 'cc-sla cc-sla-cerrado ' + NIVELES_SLA.find(([limite]) => total < limite)[1], () => verDetalle(sol));
    chip.title = ['Depositado: ' + fechaCorta(sol.depositado_en), 'Rindió: ' + fechaCorta(fin),
      'Tiempo de rendición: ' + duracion(total) + (total <= 24 ? ' · dentro de plazo' : ' · fuera de plazo')].join('\n');
    chip.setAttribute('aria-label', 'Tiempo de rendición ' + duracion(total) + ' · ver solicitud ' + sol.codigo);
    chip.append(icono('fa-stopwatch'), el('span', 'cc-sla-tiempo', duracion(total)));
    chip.addEventListener('click', e => e.stopPropagation());
    return chip;
  }
  // Ventana para que el gestor complete el CM y/o el site que faltan.
  function completarDatos(sol) {
    const f = sol.formulario || {};
    const dialogo = el('dialog', 'cc-motivo cc-completar');
    const form = el('form', 'cc-motivo-form'); form.method = 'dialog';
    const cabeza = el('header', 'cc-motivo-cabeza');
    const marca = el('span', 'cc-motivo-icono'); marca.append(icono('fa-triangle-exclamation'));
    const textos = el('div'); textos.append(el('h3', null, 'Completar CM / Site'), el('p', null, sol.codigo + ' · ' + (sol.tecnico || '')));
    cabeza.append(marca, textos);
    const limpio = (v, pendiente) => (v || '').trim().toUpperCase() === pendiente ? '' : (v || '');
    const cm = Object.assign(el('input'), {maxLength: 100, value: limpio(f.wo, 'CM PENDIENTE'), placeholder: 'CM-AAAAMMDD-NNNNNNNN'});
    const site = Object.assign(el('input'), {maxLength: 150, value: limpio(f.site, 'SITE PENDIENTE'), placeholder: 'Nombre del site'});
    cm.setAttribute('aria-label', 'N.º CM / PM / PLM'); site.setAttribute('aria-label', 'Nombre del site');
    const error = el('p', 'cc-alerta'); error.hidden = true;
    const pie = el('nav', 'cc-motivo-pie');
    const cancelar = el('button', 'cc-motivo-cancelar', 'Cancelar'); cancelar.type = 'button';
    const ok = el('button', 'cc-motivo-ok'); ok.type = 'submit';
    ok.append(icono('fa-check'), el('span', null, 'Guardar'));
    pie.append(cancelar, ok);
    form.append(cabeza, el('span', 'cc-motivo-etiqueta', 'N.º CM / PM / PLM (vacío = CM PENDIENTE)'), cm,
                el('span', 'cc-motivo-etiqueta', 'Nombre del site (vacío = SITE PENDIENTE)'), site, error, pie);
    dialogo.append(form);
    cancelar.addEventListener('click', () => dialogo.close());
    dialogo.addEventListener('close', () => dialogo.remove());
    form.addEventListener('submit', async e => {
      e.preventDefault();
      ok.disabled = true; error.hidden = true;
      try { await accion(sol, 'cm_site', {wo: cm.value, site: site.value}); dialogo.close(); }
      catch (err) { error.textContent = err.message; error.hidden = false; }
      finally { ok.disabled = false; }
    });
    document.body.append(dialogo);
    dialogo.showModal();
    (sol.faltan?.includes('CM') ? cm : site).focus();
  }
  // Sustentado ⇄ Archivado: un solo botón en cada pestaña (fila y ventana de detalle).
  async function pasarEtapa(sol, nombre) {
    const archivar = nombre === 'archivar';
    const pendiente = archivar && sol.estado === 'POR_DEVOLVER' && Number(sol.diferencia) > 0
      ? ' Aún falta la devolución de ' + dinero(sol.diferencia) + '.'
      : archivar && sol.estado === 'DEPOSITADO' ? ' Solo se archiva lo aprobado; lo demás queda cerrado.' : '';
    if (!await confirmar('La solicitud ' + sol.codigo + (archivar ? ' pasará a Archivado.' + pendiente : ' volverá a Sustentado.'),
      archivar ? 'Archivar solicitud' : 'Volver a Sustentado', {okText: archivar ? 'Archivar' : 'Volver', circular: true})) return;
    await accion(sol, nombre);
    if (dialogo.open && solicitudAbierta === sol.id) dialogo.close();
  }
  // Corrige un DNI mal escrito: el nombre se toma de Dataper (solo administradores).
  function corregirTecnico(sol) {
    const dialogo = el('dialog', 'cc-motivo cc-completar');
    const form = el('form', 'cc-motivo-form'); form.method = 'dialog';
    const cabeza = el('header', 'cc-motivo-cabeza');
    const marca = el('span', 'cc-motivo-icono'); marca.append(icono('fa-id-card'));
    const textos = el('div'); textos.append(el('h3', null, 'Corregir DNI del técnico'), el('p', null, sol.codigo + ' · ahora: ' + sol.documento + ' · ' + (sol.tecnico || '')));
    cabeza.append(marca, textos);
    const dni = Object.assign(el('input'), {maxLength: 15, inputMode: 'numeric', placeholder: 'DNI correcto'});
    dni.setAttribute('aria-label', 'DNI correcto');
    const error = el('p', 'cc-alerta'); error.hidden = true;
    const pie = el('nav', 'cc-motivo-pie');
    const cancelar = el('button', 'cc-motivo-cancelar', 'Cancelar'); cancelar.type = 'button';
    const ok = el('button', 'cc-motivo-ok'); ok.type = 'submit';
    ok.append(icono('fa-check'), el('span', null, 'Corregir'));
    pie.append(cancelar, ok);
    form.append(cabeza, el('span', 'cc-motivo-etiqueta', 'DNI correcto (debe estar ACTIVO en Dataper)'), dni,
                el('p', 'cc-motivo-ayuda', 'El nombre del técnico se toma de Dataper y el cambio queda en el historial.'), error, pie);
    dialogo.append(form);
    cancelar.addEventListener('click', () => dialogo.close());
    dialogo.addEventListener('close', () => dialogo.remove());
    form.addEventListener('submit', async e => {
      e.preventDefault();
      ok.disabled = true; error.hidden = true;
      try { await accion(sol, 'tecnico', {documento: dni.value}); dialogo.close(); }
      catch (err) { error.textContent = err.message; error.hidden = false; }
      finally { ok.disabled = false; }
    });
    document.body.append(dialogo);
    dialogo.showModal();
    dni.focus();
  }
  // ── Menús desplegables de la columna Acciones: Entregables (descargas) y Acciones (engranaje) ──
  let menuAbierto = null, limpiarMenuAbierto = null, anclaMenu = null;
  function cerrarDesplegable() {
    if (menuAbierto) { menuAbierto.remove(); menuAbierto = null; }
    if (limpiarMenuAbierto) { limpiarMenuAbierto(); limpiarMenuAbierto = null; }
    if (anclaMenu) anclaMenu.setAttribute('aria-expanded', 'false');
    anclaMenu = null;
  }
  function abrirDesplegable(evento, etiqueta, items) {
    const ancla = evento?.currentTarget || null;
    if (menuAbierto && ancla && anclaMenu === ancla) { cerrarDesplegable(); return; }
    cerrarDesplegable();
    const menu = el('div', 'cn-menu');
    menu.setAttribute('role', 'menu');
    menu.setAttribute('aria-label', etiqueta);
    for (const item of items) {
      const b = el('button', 'cn-menu-item' + (item.clase ? ' ' + item.clase : ''));
      b.type = 'button'; b.setAttribute('role', 'menuitem');
      b.disabled = !item.disponible;
      b.title = item.titulo;
      b.append(icono(item.icono), el('span', null, item.titulo));
      if (item.disponible) b.addEventListener('click', async ev => {
        ev.stopPropagation(); cerrarDesplegable();
        try { await item.fn(); } catch (error) { avisar(error.message); }
      });
      menu.append(b);
    }
    const contenedor = dialogo && dialogo.open ? dialogo : document.body;
    contenedor.append(menu);
    const rect = evento?.currentTarget?.getBoundingClientRect?.() || {top: 80, bottom: 80, left: innerWidth / 2, right: innerWidth / 2};
    const caja = menu.getBoundingClientRect();
    const zoom = menu.offsetWidth ? (caja.width / menu.offsetWidth) : 1;
    let left = rect.right + 6;
    if (left + caja.width > innerWidth - 8) left = rect.left - caja.width - 6;
    left = Math.max(8, Math.min(left, innerWidth - caja.width - 8));
    const top = Math.max(8, Math.min(rect.top + rect.height / 2 - caja.height / 2, innerHeight - caja.height - 8));
    menu.style.top = (top / zoom) + 'px';
    menu.style.left = (left / zoom) + 'px';
    menuAbierto = menu;
    anclaMenu = ancla;
    if (ancla) ancla.setAttribute('aria-expanded', 'true');
    const cerrarFuera = ev => { if (menuAbierto && !menuAbierto.contains(ev.target)) cerrarDesplegable(); };
    const tecla = ev => { if (ev.key === 'Escape') cerrarDesplegable(); };
    document.addEventListener('click', cerrarFuera);
    document.addEventListener('keydown', tecla);
    limpiarMenuAbierto = () => {
      document.removeEventListener('click', cerrarFuera);
      document.removeEventListener('keydown', tecla);
    };
  }
  function botonMenu(sol, etiqueta, clase, simbolo, items) {
    const b = el('button', 'cc-rapida cn-redondo ' + clase); b.type = 'button';
    b.title = etiqueta; b.setAttribute('aria-label', etiqueta);
    b.setAttribute('aria-haspopup', 'menu'); b.setAttribute('aria-expanded', 'false');
    b.append(icono(simbolo));
    b.addEventListener('click', e => { e.stopPropagation(); e.preventDefault(); abrirDesplegable(e, etiqueta, items); });
    return b;
  }
  function entregablesDe(sol) {
    const lista = [];
    const abrir = url => window.open(url, '_blank', 'noopener');
    const fotoUrl = nombre => '/mobile/caja-chica/foto/' + sol.id + '/' + encodeURIComponent(nombre);
    if (sol.deposito_foto) lista.push({titulo: 'Comprobante de depósito', icono: 'fa-money-check-dollar',
      disponible: true, fn: () => abrir(fotoUrl(sol.deposito_foto))});
    if (sol.revision?.archivo) lista.push({titulo: 'Correo de validación', icono: 'fa-envelope-open-text',
      disponible: true, fn: () => window.location.assign('/api/caja-chica/' + sol.id + '/correo-validacion')});
    if (sol.devolucion_foto) lista.push({titulo: 'Captura de devolución', icono: 'fa-money-bill-transfer',
      disponible: true, fn: () => abrir(fotoUrl(sol.devolucion_foto))});
    for (const item of sol.items || []) {
      const sufijo = ' · ' + (item.tipo_gasto || ('Ítem ' + item.numero));
      (item.fotos || []).forEach((nombre, i) => lista.push({
        titulo: 'Comprobante ' + (i + 1) + sufijo, icono: 'fa-file-invoice',
        disponible: true, fn: () => abrir(fotoUrl(nombre))}));
      const evidencias = item.evidencias?.length ? item.evidencias : (item.evidencia ? [item.evidencia] : []);
      evidencias.forEach((nombre, i) => lista.push({
        titulo: 'Evidencia ' + (i + 1) + sufijo, icono: 'fa-camera',
        disponible: true, fn: () => abrir(fotoUrl(nombre))}));
    }
    if (!lista.length) lista.push({titulo: 'Sin entregables disponibles', icono: 'fa-folder-open', disponible: false, fn: () => {}});
    return lista;
  }
  function accionesDe(sol) {
    const lista = [];
    const agregar = (titulo, clase, simbolo, fn) => lista.push({titulo, clase, icono: simbolo, disponible: true, fn});
    if (sol.historico_entel) {
      agregar('Ver histórico', 'cn-azul', 'fa-eye', () => verDetalle(sol));
      return lista;
    }
    if (soloPendientes && puedeGestionar && tienePendientes(sol)) {
      agregar('Completar CM / Site', 'cn-verde', 'fa-pen', () => completarDatos(sol));
    }
    // En "Por rendir": rendir desde PC (el tiempo del SLA queda visible junto a los botones).
    if (tab === 'por_rendir') {
      if (puedeRendirOficina(sol)) agregar('Rendir', 'cn-verde', 'fa-upload', () => abrirRendirOficina(sol));
      return lista;
    }
    if (tab === 'sustento') {
      // También cuando lo aprobado espera la devolución u otros ítems de la solicitud.
      if (sol.estado === 'SUSTENTO' || rechazableEnSustento(sol)) {
        if (puedeGestionar) {
          agregar('Archivar', 'cn-verde', 'fa-box-archive', () => pasarEtapa(sol, 'archivar'));
          agregar('Rechazar: vuelve a Por rendir', 'cn-naranja', 'fa-rotate-left', conMotivo(sol, 'rechazar_sustentada', {
            titulo: 'Rechazar sustentada', subtitulo: sol.codigo + ' · ' + (sol.tecnico || ''), sugerencias: SUGERENCIAS.item,
            ayuda: 'Los ítems aprobados vuelven al técnico en Por rendir para que corrija.', okText: 'Rechazar'}));
        }
      }
      return lista;
    }
    if (tab === 'archivado') {
      if (sol.estado === 'ARCHIVADO' && puedeGestionar) {
        agregar('Rechazar: vuelve a Por rendir', 'cn-naranja', 'fa-rotate-left', conMotivo(sol, 'rechazar_sustentada', {
          titulo: 'Rechazar archivada', subtitulo: sol.codigo + ' · ' + (sol.tecnico || ''), sugerencias: SUGERENCIAS.item,
          ayuda: 'Los ítems vuelven al técnico en Por rendir para que corrija.', okText: 'Rechazar'}));
      }
      return lista;
    }
    if (tab === 'revision') {
      agregar('Revisar', 'cn-verde', 'fa-magnifying-glass-dollar', () => verDetalle(sol));
      return lista;
    }
    if (tab === 'deposito') {
      if (puedeGestionar && sol.estado === 'VALIDADO') {
        agregar('Depositar', 'cn-verde', 'fa-money-bill-transfer', () => verDetalle(sol));
        agregar('Rechazar', 'cn-rojo', 'fa-rotate-left', conMotivo(sol, 'rechazar', {
          titulo: 'Rechazar solicitud', subtitulo: sol.codigo + ' · ' + (sol.tecnico || ''),
          datos: [['Proyecto', sol.proyecto], ['Total', dinero(sol.total)]], sugerencias: SUGERENCIAS.rechazar,
          ayuda: 'La solicitud volverá a Validación.', okText: 'Rechazar'}));
      }
      return lista;
    }
    if (puedeGestionar && sol.estado === 'PENDIENTE') {
      agregar('Validar', 'cn-verde', 'fa-check', () => verDetalle(sol));
    }
    if (puedeGestionar && ['PENDIENTE', 'VALIDADO', 'RECHAZADO'].includes(sol.estado)) {
      agregar('Anular', 'cn-rojo', 'fa-ban', () => verDetalle(sol));
    }
    return lista;
  }
  function botonDetalle(sol) {
    const b = el('button', 'cc-rapida cn-redondo cn-azul'); b.type = 'button';
    b.title = 'Ver detalle'; b.setAttribute('aria-label', 'Ver detalle');
    b.append(icono('fa-eye'));
    b.addEventListener('click', e => { e.stopPropagation(); e.preventDefault(); verDetalle(sol); });
    return b;
  }
  function accionesRapidas(sol) {
    const caja = el('span', 'cc-acciones-rapidas');
    if (['archivado', 'anuladas'].includes(tab)) caja.append(botonDetalle(sol));
    const acciones = accionesDe(sol);
    if (acciones.length) caja.append(botonMenu(sol, 'Acciones', 'cn-neutro', 'fa-gear', acciones));
    if (tab === 'por_rendir') caja.append(sla(sol));
    if (tab === 'sustento' && sol.estado === 'POR_DEVOLVER' && Number(sol.diferencia) > 0)
      caja.append(el('span', 'cc-nota', 'Falta devolución ' + dinero(sol.diferencia)));
    return caja;
  }

  function acciones(sol) {
    const caja = el('div', 'cc-acciones');
    if (sol.estado === 'RECHAZADO') caja.append(el('span', 'cc-nota', 'Devuelta al técnico: cuando la corrija y reenvíe vuelve a esta etapa.'));
    if (sol.estado === 'POR_DEVOLVER' && sol.devolucion_foto) {
      caja.append(el('span', 'cc-nota', 'Devolución de ' + dinero(sol.diferencia) + ':'), foto(sol, sol.devolucion_foto, 'Ver foto de la devolución'),
                  boton('Aceptar devolución y archivar', 'cc-ok', intentar(() => accion(sol, 'devolucion', {aceptar: true}))),
                  boton('Rechazar devolución', 'cc-no', conMotivo(sol, 'devolucion', MOTIVO_DEVOLUCION(sol), {aceptar: false})));
    }
    return caja;
  }
  function detalle(sol) {
    const d = el('div', 'cc-detalle');
    if (sol.depositado_en) d.append(el('p', 'cc-nota', 'Depositado el ' + new Date(sol.depositado_en + 'Z').toLocaleString('es-PE', {dateStyle: 'medium', timeStyle: 'short'})));
    else if (sol.deposito_fecha) d.append(el('p', 'cc-nota', 'Depositado el ' + sol.deposito_fecha));
    if (sol.motivo_rechazo) d.append(el('p', 'cc-alerta', 'Motivo: ' + sol.motivo_rechazo));
    const tabla = el('table', 'cc-items'), cab = el('tr');
    ['Ítem', 'Tipo de gasto', 'Monto', 'Comprobante', 'Gastado', 'Fotos', 'Estado', ''].forEach(t => cab.append(el('th', null, t)));
    tabla.append(cab);
    for (const item of sol.items) {
      const tr = el('tr');
      const fotos = el('td'); item.fotos.forEach((n, i) => fotos.append(foto(sol, n, 'Foto ' + (i + 1)), ' '));
      const estado = el('td'); estado.append(el('span', 'cc-chip cc-' + item.estado.toLowerCase(), ITEM[item.estado]));
      if (item.motivo_rechazo) estado.append(el('small', 'cc-alerta', item.motivo_rechazo));
      const botones = el('td');
      if (sol.estado === 'DEPOSITADO' && item.estado === 'EN_REVISION') {
        botones.append(boton('Aprobar', 'cc-ok', intentar(() => accion(sol, 'revisar_item', {item: item.id, aprobar: true}))),
                       boton('Rechazar', 'cc-no', conMotivo(sol, 'revisar_item', motivoItem(sol, item), {item: item.id, aprobar: false})));
      }
      const concepto = el('td', null, [item.tipo_gasto, item.tipo_presupuesto, item.descripcion].filter(Boolean).join(' · '));
      if (item.correo_validador) concepto.append(el('div', null, 'Correo de validación: ' + item.correo_validador));
      tr.append(el('td', null, String(item.numero)), concepto,
                el('td', 'cc-num', dinero(item.monto)), el('td', null, (item.comprobantes || []).length > 1 ? item.comprobantes.map(c => c.comprobante).join(' / ') : item.comprobante ? item.comprobante + ' · RUC ' + item.ruc : '—'),
                el('td', 'cc-num', item.monto_gastado ? dinero(item.monto_gastado) : '—'), fotos, estado, botones);
      tabla.append(tr);
    }
    if (['DEPOSITADO', 'POR_DEVOLVER', 'SUSTENTO', 'ARCHIVADO'].includes(sol.estado)) d.append(tabla);
    if (sol.deposito_foto) { const p = el('p', 'cc-nota', 'Depósito: '); p.append(foto(sol, sol.deposito_foto, 'Ver foto del depósito')); d.append(p); }
    if (sol.devolucion_foto && ['SUSTENTO', 'ARCHIVADO'].includes(sol.estado)) { const p = el('p', 'cc-nota', 'Devolución: '); p.append(foto(sol, sol.devolucion_foto, 'Ver foto de la devolución')); d.append(p); }
    const controles = acciones(sol);
    if (controles.hasChildNodes()) d.append(controles);
    return d;
  }

  // Edición en el mismo formato de la ventana: las fichas de la columna izquierda pasan a ser
  // editables (misma cabecera, mismos bordes). Cotización y correo siguen en la columna derecha.
  function editorSolicitud(sol, documentos) {
    const form = el('form', 'cc-editar-solicitud cc-editor');
    form.id = 'cc-solicitud-editor';
    function seccion(iconoNombre, titulo) {
      const caja = el('section', 'cc-ficha cc-editor-ficha');
      const cabeza = el('h4', 'cc-ficha-titulo');
      cabeza.append(icono(iconoNombre), el('span', null, titulo));
      caja.append(cabeza);
      form.append(caja);
      return caja;
    }
    // Fila etiqueta / control, igual que las filas de solo lectura.
    function campo(titulo, control, contenedor) {
      const fila = el('label', 'cc-editor-fila');
      fila.append(el('span', null, titulo), control);
      contenedor.append(fila);
      return control;
    }
    function texto(valor, maxLength, required = false) {
      return Object.assign(el('input'), {value: valor || '', maxLength, required});
    }
    function selector(valores, seleccionado) {
      const control = el('select');
      [...new Set([seleccionado, ...valores])].forEach(v => control.add(new Option(v, v)));
      control.value = seleccionado;
      return control;
    }
    const justificacion = seccion('fa-file-lines', 'Justificación de la solicitud');
    const motivo = campo('Justificación', Object.assign(el('textarea'), {value: sol.motivo || '', rows: 3, maxLength: 500, required: true}), justificacion);
    // Conceptos: concepto y monto por fila, con el total al pie.
    const conceptos = seccion('fa-list-check', 'Datos de la solicitud');
    const proyecto = selector(configuracion.proyectos, sol.proyecto);
    const controles = sol.items.map(item => {
      const fila = el('div', 'cc-editor-concepto');
      const tipo = selector([], item.tipo_gasto);
      tipo.setAttribute('aria-label', 'Concepto ' + item.numero);
      function actualizar() {
        const seleccionado = tipo.value;
        const disponibles = configuracion.catalogo.filter(c => c.proyectos[proyecto.value]).map(c => c.nombre);
        tipo.replaceChildren(new Option('Selecciona', ''), ...disponibles.map(v => new Option(v, v)));
        if (proyecto.value === sol.proyecto && seleccionado === item.tipo_gasto && !disponibles.includes(seleccionado)) {
          tipo.add(new Option(seleccionado, seleccionado));
        }
        tipo.value = [...tipo.options].some(o => o.value === seleccionado) ? seleccionado : '';
      }
      tipo.required = true;
      actualizar();
      proyecto.addEventListener('change', actualizar);
      const montoCaja = el('span', 'cc-editor-monto');
      const monto = Object.assign(texto(item.monto, 16, true), {inputMode: 'decimal'});
      monto.setAttribute('aria-label', 'Monto del concepto ' + item.numero);
      monto.dataset.monto = '';
      montoCaja.append(el('span', null, 'S/'), monto);
      fila.append(tipo, montoCaja);
      conceptos.append(fila);
      return () => ({tipo_gasto: tipo.value, descripcion: item.descripcion || '', monto: monto.value, correo_validador: item.correo_validador || ''});
    });
    const total = el('output', 'cc-num');
    const filaTotal = el('div', 'cc-ficha-concepto cc-ficha-total');
    filaTotal.append(el('strong', null, 'Total solicitado'), total);
    conceptos.append(filaTotal);
    const cotizacion = documentos.elements.namedItem('cotizacion');
    const actualizarTotal = () => {
      const centimos = controles.reduce((suma, leer) => {
        const valor = leer().monto.replace('S/', '').replace(/ /g, '');
        const decimal = valor.includes('.') ? valor.replace(/,/g, '') : valor.replace(',', '.');
        return suma + (/^\d+(?:\.\d{0,2})?$/.test(decimal) ? Math.round(Number(decimal) * 100) : 0);
      }, 0);
      total.textContent = dinero(centimos / 100);
      cotizacion.dataset.totalCentimos = String(centimos);
      cotizacion.dispatchEvent(new Event('input'));
    };
    conceptos.addEventListener('input', e => { if (e.target.hasAttribute('data-monto')) actualizarTotal(); });

    const detalleFicha = seccion('fa-file-lines', 'Detalle de la solicitud');
    campo('Técnico', Object.assign(texto([sol.tecnico, sol.documento].filter(Boolean).join(' · '), 200), {readOnly: true, tabIndex: -1}), detalleFicha);
    campo('Proyecto', proyecto, detalleFicha);
    const f = sol.formulario || {};
    const sinPendiente = (v, p) => (String(v || '').trim().toUpperCase() === p ? '' : (v || ''));
    const site = campo('Site', Object.assign(texto(sinPendiente(f.site, 'SITE PENDIENTE'), 150), {placeholder: 'Site pendiente'}), detalleFicha);
    const wo = campo('CM / PM / PLM', Object.assign(texto(sinPendiente(f.wo, 'CM PENDIENTE'), 100), {placeholder: 'CM pendiente'}), detalleFicha);
    wo.classList.add('cc-mono');

    const deposito = seccion('fa-building-columns', 'Datos del depósito');
    const banco = campo('Banco', selector(configuracion.bancos, sol.banco), deposito);
    const cuenta = campo('Número de cuenta o CCI', Object.assign(texto(sol.cuenta, 40, true), {inputMode: 'numeric'}), deposito);
    cuenta.classList.add('cc-mono');
    const titular = campo('Titular', Object.assign(texto(f.titular || '', 150), {placeholder: sol.tecnico || ''}), deposito);
    const billetera = campo('Billetera', selector(['No aplica', 'Yape', 'Plin'], f.tipo_billetera || 'No aplica'), deposito);
    const numeroBilletera = campo('Yape / Plin', Object.assign(texto(f.numero_billetera, 9), {inputMode: 'numeric', pattern: '[0-9]{9}', placeholder: '9 dígitos'}), deposito);
    numeroBilletera.classList.add('cc-mono');
    const filaBilletera = numeroBilletera.closest('.cc-editor-fila');
    const verBilletera = () => { const usa = billetera.value !== 'No aplica'; filaBilletera.style.display = usa ? '' : 'none'; numeroBilletera.required = usa; };
    billetera.addEventListener('change', verBilletera);
    verBilletera();
    actualizarTotal();

    const adjunto = documentos.elements.namedItem('correo');
    const guardar = $('cc-solicitud-guardar');
    const error = el('p', 'cc-alerta');
    error.setAttribute('role', 'alert');
    error.hidden = true;
    form.append(error);
    form.addEventListener('submit', async e => {
      e.preventDefault();
      if (guardar.disabled) return;
      error.hidden = true;
      const datos = new FormData();
      datos.set('datos', JSON.stringify({proyecto: proyecto.value, motivo: motivo.value, banco: banco.value,
        cuenta: cuenta.value, items: controles.map(leer => leer()), cotizacion: cotizacion.value,
        formulario: {site: site.value, wo: wo.value, titular: titular.value, tipo_billetera: billetera.value, numero_billetera: numeroBilletera.value}}));
      if (adjunto?.files.length) datos.set('correo', adjunto.files[0]);
      guardar.disabled = true;
      try {
        await accion(sol, 'editar', datos);
      } catch (e) {
        error.textContent = e.message;
        error.hidden = false;
      } finally {
        if (form.isConnected) guardar.disabled = false;
      }
    });
    return form;
  }

  function totalSolicitud(valor) {
    const total = el('div', 'cc-total-solicitud cc-campo-ancho');
    total.append(el('span', null, 'Total solicitado'), valor);
    return total;
  }

  function datosEnviados(datos, titulo) {
    const panel = el('section', 'cc-datos-enviados');
    if (titulo) panel.append(el('h3', null, titulo));
    const extra = datos.formulario || {};
    function campos(datosCampos) {
      const lista = el('dl', 'cc-datos-solicitud');
      for (const [etiqueta, valor, ancho] of datosCampos) {
        const campo = el('div', ancho ? 'cc-campo-ancho' : null);
        campo.append(el('dt', null, etiqueta), el('dd', null, valor || 'Sin registrar'));
        lista.append(campo);
      }
      return lista;
    }
    function grupo(titulo, valores = []) {
      const seccion = el('fieldset', 'cc-grupo-solicitud');
      seccion.append(el('legend', null, titulo));
      if (valores.length) seccion.append(campos(valores));
      panel.append(seccion);
      return seccion;
    }
    const solicitud = el('div', 'cc-solicitud-contenido');
    panel.append(solicitud);
    solicitud.append(el('h4', null, 'Datos de la solicitud'));
    for (const item of datos.items) {
      const fila = el('div', 'cc-concepto-enviado');
      const nombre = el('strong', 'cc-concepto-marcado');
      nombre.append(icono('fa-square-check'), document.createTextNode(item.tipo_gasto));
      fila.append(nombre,
        el('strong', 'cc-num', dinero(item.monto)));
      const detalle = el('div', 'cc-campo-ancho');
      for (const texto of [item.descripcion, item.tipo_presupuesto,
        item.correo_validador && 'Correo de quien valida: ' + item.correo_validador].filter(Boolean)) {
        detalle.append(el('p', 'cc-nota', texto));
      }
      if (detalle.childNodes.length) fila.append(detalle);
      solicitud.append(fila);
    }
    solicitud.append(totalSolicitud(el('strong', 'cc-num', dinero(datos.total))));
    solicitud.append(campos([['Nombre de site', extra.site], ['Número CM / PM / PLM', extra.wo],
      ['Responsable de la validación', extra.responsable_validacion], ['Justificar la solicitud', datos.motivo, true]]));
    grupo('Datos del depósito', [['CCI o número de cuenta', datos.cuenta], ['Banco', datos.banco],
      ['Titular de la cuenta', extra.titular]]);
    const billetera = [['Tipo de billetera', extra.tipo_billetera]];
    if (extra.numero_billetera) billetera.push(['Número de Yape / Plin', extra.numero_billetera]);
    grupo('Billetera digital', billetera);
    return panel;
  }

  // Tarjeta compacta (formato de ventanas): título con ícono y filas etiqueta / valor.
  // filas: [etiqueta, valor, clase?]; las vacías se omiten. copiable agrega "copiar".
  function ficha(iconoNombre, titulo, filas, copiable = false) {
    const caja = el('section', 'cc-ficha');
    const cabeza = el('h4', 'cc-ficha-titulo');
    cabeza.append(icono(iconoNombre), el('span', null, titulo));
    const lista = el('dl', 'cc-ficha-datos' + (copiable ? ' cc-ficha-copiable' : ''));
    for (const [nombre, valor, clase] of filas) {
      if (!valor) continue;
      const fila = el('div', 'cc-ficha-fila');
      fila.append(el('dt', null, nombre), el('dd', clase || null, valor));
      if (copiable) {
        const copiar = el('button', 'cc-ficha-copiar');
        copiar.type = 'button';
        copiar.title = 'Copiar ' + nombre.toLowerCase();
        copiar.setAttribute('aria-label', copiar.title);
        copiar.append(icono('fa-copy'));
        copiar.addEventListener('click', async () => {
          try { await navigator.clipboard.writeText(valor); copiar.replaceChildren(icono('fa-check')); }
          catch (_) { copiar.replaceChildren(icono('fa-xmark')); }
          setTimeout(() => copiar.replaceChildren(icono('fa-copy')), 1500);
        });
        fila.append(copiar);
      }
      lista.append(fila);
    }
    caja.append(cabeza, lista);
    return caja;
  }
  function datosBancarios(sol) {
    const f = sol.formulario || {};
    const etiquetaCuenta = /^\d{13,14}$/.test(sol.cuenta) ? 'Número de cuenta' : 'CCI';
    const filas = [['Banco', sol.banco], [etiquetaCuenta, sol.cuenta, 'cc-mono'], ['Titular', f.titular || sol.tecnico]];
    if (f.tipo_billetera && f.tipo_billetera !== 'No aplica') filas.push([f.tipo_billetera, f.numero_billetera, 'cc-mono']);
    return filas;
  }
  // Gastos seleccionados con su importe individual y el total.
  function datosSolicitud(sol) {
    const conceptos = el('section', 'cc-ficha');
    const cabeza = el('h4', 'cc-ficha-titulo');
    cabeza.append(icono('fa-list-check'), el('span', null, 'Conceptos solicitados'));
    conceptos.append(cabeza);
    for (const item of sol.items) {
      const fila = el('div', 'cc-ficha-concepto');
      const nombre = el('span');
      nombre.append(item.tipo_gasto);
      if (item.tipo_presupuesto) nombre.append(el('span', 'cc-ficha-suave', ' · ' + item.tipo_presupuesto));
      fila.append(nombre, el('strong', 'cc-num', dinero(item.monto)));
      conceptos.append(fila);
    }
    const total = el('div', 'cc-ficha-concepto cc-ficha-total');
    total.append(el('strong', null, 'Total solicitado'), el('strong', 'cc-num', dinero(sol.total)));
    conceptos.append(total);
    return conceptos;
  }

  function resumenSolicitud(sol) {
    const f = sol.formulario || {};
    const detalle = [
      ['Técnico', [sol.tecnico, sol.documento].filter(Boolean).join(' · ')],
      ['Fecha de solicitud', sol.creado ? fechaCorta(sol.creado) : '—'],
      ...(f.solicitante ? [['Solicitante', f.solicitante]] : []),
      ['Supervisor', f.supervisor],
      ['Site', f.site], ['CM / PM / PLM', f.wo], ['Responsable', f.responsable_validacion || sol.validado_por]];
    if (sol.validado_en) detalle.push(['Fecha de validación', fechaCorta(sol.validado_en)]);
    detalle.push(['Año fiscal', sol.anio_fiscal],
      ['Justificación', sol.motivo || 'Sin registrar', 'cc-justificacion-texto']);
    return [datosSolicitud(sol),
      ficha('fa-file-lines', 'Detalle de la solicitud', detalle),
      ficha('fa-building-columns', 'Datos del depósito', datosBancarios(sol))];
  }

  function formularioDocumentos(sol) {
    const form = el('form', 'cc-editar-solicitud cc-documentos-validacion');
    form.id = 'cc-solicitud-documentos';
    const grupo = el('section', 'cc-ficha cc-ficha-cotizacion');
    const cabeza = el('h4', 'cc-ficha-titulo');
    cabeza.append(icono('fa-file-invoice'), el('span', null, 'Cotización'));
    grupo.append(cabeza);
    const cotizacion = el('div', 'cc-cotizacion-campo');
    const entrada = Object.assign(el('input'), {
      name: 'cotizacion', value: sol.revision?.cotizacion || '', maxLength: 80,
      autocomplete: 'off', placeholder: 'Busca por número de cotización',
    });
    entrada.setAttribute('aria-label', 'Número de cotización');
    const opciones = el('datalist');
    opciones.id = 'cc-cotizaciones-opciones';
    entrada.setAttribute('list', opciones.id);
    const estado = el('span', 'cc-nota cc-cotizacion-estado');
    estado.setAttribute('aria-live', 'polite');
    cotizacion.append(entrada, opciones, estado);
    const control = el('div', 'cc-cotizacion-control cc-campo-ancho');
    control.hidden = true;
    let todas = [];
    const actualizar = lista => {
      const numero = entrada.value.trim().toUpperCase();
      const seleccion = lista.find(c => c.numero.toUpperCase() === numero);
      control.hidden = !seleccion;
      if (!seleccion) {
        const otra = todas.find(c => c.numero.toUpperCase() === numero);
        estado.textContent = !numero ? '' : !otra ? 'Selecciona una cotización de la lista.'
          : !otra.aprobada ? 'La cotización ' + otra.numero + ' aún no está aprobada por el cliente (' + (otra.estado || 'sin estado') + ').'
            : 'La cotización ' + otra.numero + ' no tiene adjunto el correo de aprobación del cliente.';
        estado.classList.toggle('cc-cotizacion-no', !!otra);
        return;
      }
      estado.classList.remove('cc-cotizacion-no');
      estado.textContent = [seleccion.estado || 'Sin estado', seleccion.proyecto].filter(Boolean).join(' · ');
      const actual = Number(entrada.dataset.totalCentimos ?? Math.round(Number(sol.total) * 100));
      const otras = Math.round(Number(seleccion.otras_solicitudes) * 100);
      const acumulado = otras + actual;
      const cotizado = seleccion.monto === null ? null : Math.round(Number(seleccion.monto) * 100);
      const saldo = cotizado === null ? null : cotizado - acumulado;
      const mensaje = el('p', 'cc-cotizacion-aviso', saldo === null ? 'Monto cotizado sin registrar.'
        : saldo < 0 ? 'Excede el monto cotizado en ' + dinero(-saldo / 100) + '.'
          : 'Dentro del monto cotizado. Saldo disponible: ' + dinero(saldo / 100) + '.');
      mensaje.dataset.resultado = saldo === null ? '' : saldo < 0 ? 'excede' : 'dentro';
      const tarjetas = el('dl', 'cc-cotizacion-montos');
      for (const [etiqueta, monto] of [['Cotizado', cotizado], ['Otras solicitudes', otras],
        ['Esta solicitud', actual], ['Acumulado', acumulado]]) {
        const fila = el('div');
        fila.append(el('dt', null, etiqueta), el('dd', 'cc-num', monto === null ? '—' : dinero(monto / 100)));
        tarjetas.append(fila);
      }
      control.replaceChildren(mensaje, tarjetas);
    };
    fetch('/api/caja-chica/cotizaciones?' + new URLSearchParams({solicitud: sol.id})).then(async respuesta => {
      if (!respuesta.ok) throw Error('No se pudieron cargar las cotizaciones.');
      const {cotizaciones} = await respuesta.json();
      todas = cotizaciones;
      // Solo se pueden elegir las aprobadas por el cliente y con su correo adjunto.
      const usables = cotizaciones.filter(c => c.aprobada && c.correo);
      const lista = [...usables.filter(c => c.proyecto === sol.proyecto),
        ...usables.filter(c => c.proyecto !== sol.proyecto)];
      const sugerencias = document.createDocumentFragment();
      for (const c of lista) {
        sugerencias.append(new Option([c.estado || 'Sin estado', c.proyecto].filter(Boolean).join(' · '), c.numero));
      }
      opciones.replaceChildren(sugerencias);
      entrada.addEventListener('input', () => actualizar(lista));
      actualizar(lista);
    }).catch(() => { estado.textContent = 'No se pudieron cargar las cotizaciones.'; });
    // Correo de validación como zona para tocar (el input se oculta solo dentro de la zona:
    // el editor de la solicitud lo reutiliza y ahí debe verse).
    const correo = el('label', 'cc-validacion-zona');
    const archivoCorreo = Object.assign(el('input'), {
      type: 'file', name: 'correo', accept: '.pdf,.eml,.msg,.jpg,.jpeg,.png,.webp',
    });
    const ayudaCorreo = el('small', null, 'Toca para adjuntar .msg, PDF o imagen');
    correo.append(archivoCorreo, icono('fa-envelope'), el('strong', null, 'Correo de validación'), ayudaCorreo);
    archivoCorreo.addEventListener('change', () => {
      const elegido = archivoCorreo.files[0];
      ayudaCorreo.textContent = elegido ? elegido.name + ' · toca para cambiarlo' : 'Toca para adjuntar .msg, PDF o imagen';
      correo.classList.toggle('con-archivo', Boolean(elegido));
    });
    const tiempo = el('section', 'cc-ficha cc-ficha-tiempo');
    const cabezaTiempo = el('h4', 'cc-ficha-titulo');
    cabezaTiempo.append(icono('fa-stopwatch'), el('span', null, 'Tiempo de respuesta *'));
    const opcionesTiempo = el('div', 'cc-tiempo');
    opcionesTiempo.setAttribute('role', 'radiogroup');
    opcionesTiempo.setAttribute('aria-label', 'Tiempo de respuesta');
    for (const [valor, simbolo] of [['Menor a 4 horas', 'fa-regular fa-clock'], ['Mayor a 4 horas', 'fa-solid fa-clock'],
      ['Atención Continua', 'fa-solid fa-headset'], ['No aplica', 'fa-solid fa-ban']]) {
      const opcion = el('label');
      const radio = Object.assign(el('input'), {type: 'radio', name: 'tiempo', value: valor});
      radio.checked = (sol.revision?.tiempo || '') === valor;
      opcion.append(radio, icono(simbolo), el('span', null, valor));
      opcionesTiempo.append(opcion);
    }
    tiempo.append(cabezaTiempo, opcionesTiempo);
    const guardar = $('cc-solicitud-guardar');
    const editar = $('cc-solicitud-editar');
    const error = el('p', 'cc-alerta cc-campo-ancho');
    error.hidden = true;
    error.setAttribute('role', 'alert');
    grupo.append(cotizacion, control);
    form.append(grupo, tiempo, correo, error);
    // Cotización y correo solo se piden si algún concepto de gasto lo exige (o ya se cargaron).
    form.pideCotizacion = sol.items.some(i => i.requiere_cotizacion) || Boolean(sol.revision?.cotizacion);
    form.pideCorreo = sol.items.some(i => i.requiere_correo) || Boolean(sol.revision?.archivo);
    grupo.hidden = !form.pideCotizacion;
    correo.hidden = !form.pideCorreo;
    form.addEventListener('submit', async e => {
      e.preventDefault();
      if (guardar.disabled) return;
      guardar.disabled = true;
      editar.disabled = true;
      error.hidden = true;
      try {
        await accion(sol, 'documentos', new FormData(form));
      } catch (e) {
        error.textContent = e.message;
        error.hidden = false;
      } finally {
        if (form.isConnected) {
          guardar.disabled = false;
          editar.disabled = false;
        }
      }
    });
    return form;
  }

  // Depósito: detalle a la izquierda, foto vertical a la derecha. Se confirma con
  // el botón redondo de la cabecera (#cc-solicitud-depositar, junto a la X).
  function formularioDeposito(sol) {
    const form = el('form', 'cc-deposito-panel');
    form.id = 'cc-deposito-form';
    const izquierda = el('div', 'cc-deposito-izquierda');
    izquierda.append(...resumenSolicitud(sol));

    const monto = el('div', 'cc-deposito-cabecera');
    const bolsa = el('span', 'cc-deposito-bolsa');
    bolsa.append(icono('fa-sack-dollar'));
    const textos = el('div');
    textos.append(el('small', null, 'Monto a depositar'), el('strong', 'cc-deposito-monto', dinero(sol.total)));
    monto.append(bolsa, textos);

    // Foto: tocar, arrastrar o pegar (Ctrl+V), con vista previa.
    const archivo = Object.assign(el('input'), {type: 'file', name: 'foto', accept: 'image/*', required: true, hidden: true});
    const zona = el('label', 'cc-deposito-zona');
    zona.tabIndex = 0;
    const vista = el('img');
    vista.alt = 'Vista previa del comprobante';
    vista.hidden = true;
    const ayuda = el('span', 'cc-deposito-ayuda');
    ayuda.append(icono('fa-camera'), el('strong', null, 'Foto del comprobante'),
      el('small', null, 'Toca para elegir, arrástrala aquí o pégala con Ctrl+V'));
    zona.append(archivo, vista, ayuda);
    let previa = '';
    function usar(lista) {
      const imagen = [...(lista || [])].find(f => f.type.startsWith('image/'));
      if (!imagen) return;
      const transferencia = new DataTransfer();
      transferencia.items.add(imagen);
      archivo.files = transferencia.files;
      if (previa) URL.revokeObjectURL(previa);
      previa = URL.createObjectURL(imagen);
      vista.src = previa;
      vista.hidden = false;
      zona.classList.add('con-foto');
      ayuda.querySelector('small').textContent = imagen.name + ' · toca para cambiarla';
    }
    archivo.addEventListener('change', () => usar(archivo.files));
    zona.addEventListener('keydown', e => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); archivo.click(); } });
    zona.addEventListener('dragover', e => { e.preventDefault(); zona.classList.add('arrastrando'); });
    zona.addEventListener('dragleave', () => zona.classList.remove('arrastrando'));
    zona.addEventListener('drop', e => { e.preventDefault(); zona.classList.remove('arrastrando'); usar(e.dataTransfer.files); });
    form.addEventListener('paste', e => usar(e.clipboardData?.files));
    dialogo.addEventListener('paste', e => { if (form.isConnected && !form.contains(e.target)) usar(e.clipboardData?.files); });

    const error = el('p', 'cc-alerta cc-deposito-error');
    error.setAttribute('role', 'alert');
    error.hidden = true;
    const montoOculto = Object.assign(el('input'), {type: 'hidden', name: 'monto', value: sol.total});
    const comentario = Object.assign(el('textarea'), {name: 'comentario', rows: 2, maxLength: 300, placeholder: 'Opcional: p. ej. se depositó desde otra cuenta'});
    const lComentario = el('label', 'cc-deposito-comentario'); lComentario.append(el('span', null, 'Comentario (opcional)'), comentario);
    const derecha = el('div', 'cc-deposito-derecha');
    derecha.append(monto, zona, lComentario);
    form.append(error, izquierda, derecha, montoOculto);

    const enviar = $('cc-solicitud-depositar');
    form.addEventListener('submit', async e => {
      e.preventDefault();
      if (enviar.disabled) return;
      error.hidden = true;
      if (!archivo.files.length) {
        error.textContent = 'Adjunta la foto del comprobante del depósito.';
        error.hidden = false;
        zona.focus();
        return;
      }
      enviar.disabled = true;
      enviar.replaceChildren(icono('fa-spinner fa-spin'));
      try {
        await accion(sol, 'depositar', new FormData(form));
      } catch (e) {
        error.textContent = e.message;
        error.hidden = false;
      } finally {
        enviar.disabled = false;
        enviar.replaceChildren(icono('fa-sack-dollar'));
      }
    });
    return form;
  }

  // Ventana de "Revisión": detalle arriba y una tarjeta por concepto con sus 2 fotos.
  // Se valida o rechaza cada concepto; la devolución aparece cuando ya no queda nada pendiente.
  function fotoRevision(sol, nombre, titulo) {
    const figura = el('figure', 'cc-rev-foto');
    if (nombre) {
      const enlace = el('a'); enlace.href = '/mobile/caja-chica/foto/' + sol.id + '/' + nombre;
      enlace.target = '_blank'; enlace.rel = 'noopener'; enlace.title = 'Abrir ' + titulo.toLowerCase();
      const img = el('img'); img.src = enlace.href; img.alt = titulo; img.loading = 'lazy';
      enlace.append(img); figura.append(enlace);
    } else {
      const vacio = el('div', 'cc-rev-sin-foto'); vacio.append(icono('fa-image')); figura.append(vacio);
    }
    figura.append(el('figcaption', null, titulo));
    return figura;
  }
  // Primera foto en grande y el resto en miniaturas (varios comprobantes o evidencias).
  function galeriaRevision(sol, nombres, titulo) {
    const figura = fotoRevision(sol, nombres[0], titulo + (nombres.length > 1 ? ' (' + nombres.length + ')' : ''));
    if (nombres.length > 1) {
      const tira = el('div', 'cc-rev-miniaturas');
      nombres.slice(1).forEach((n, i) => {
        const a = el('a'); a.href = '/mobile/caja-chica/foto/' + sol.id + '/' + n; a.target = '_blank'; a.rel = 'noopener';
        a.title = titulo + ' ' + (i + 2);
        const img = el('img'); img.src = a.href; img.alt = a.title; img.loading = 'lazy'; a.append(img); tira.append(a);
      });
      figura.insertBefore(tira, figura.querySelector('figcaption'));
    }
    return figura;
  }
  // ID de un archivo de Google Drive (open?id=ID, /file/d/ID/view, uc?id=ID).
  const driveId = u => (String(u || '').match(/[?&]id=([A-Za-z0-9_-]{8,})/) || String(u || '').match(/\/d\/([A-Za-z0-9_-]{8,})/) || [])[1] || null;
  const cacheOrigen = new Map();
  function fotosOrigen(sol) {
    if (!cacheOrigen.has(sol.id)) {
      cacheOrigen.set(sol.id, fetch('/api/caja-chica/' + sol.id + '/fotos-origen', {credentials: 'same-origin'})
        .then(r => r.ok ? r.json() : {fotos: []}).then(j => j.fotos || []).catch(() => []));
    }
    return cacheOrigen.get(sol.id);
  }
  function tarjetaConcepto(sol, item) {
    const caja = el('section', 'cc-ficha cc-rev-item cc-rev-' + item.estado.toLowerCase());
    const cabeza = el('h4', 'cc-ficha-titulo');
    const iconos = {EN_REVISION: 'fa-magnifying-glass-dollar', RECHAZADO: 'fa-rotate-left', POR_RENDIR: 'fa-hourglass-half'};
    const nombre = el('span', 'cc-rev-nombre', item.numero + ' · ' + item.tipo_gasto);
    if (item.tipo_presupuesto) nombre.append(el('span', 'cc-ficha-suave', ' · ' + item.tipo_presupuesto));
    cabeza.append(icono(iconos[item.estado] || 'fa-receipt'), nombre, el('span', 'cc-chip cc-' + item.estado.toLowerCase(), ITEM[item.estado]));
    if (puedeGestionar && sol.estado === 'DEPOSITADO' && item.estado === 'EN_REVISION') {
      const acciones = el('span', 'cc-dialogo-acciones');
      const validar = boton('', 'cc-dialogo-icono cc-dialogo-guardar', intentar(() => accion(sol, 'revisar_item', {item: item.id, aprobar: true})));
      validar.title = 'Validar ' + item.tipo_gasto; validar.setAttribute('aria-label', validar.title); validar.append(icono('fa-check'));
      const rechazar = boton('', 'cc-dialogo-icono cc-dialogo-cerrar',
        conMotivo(sol, 'revisar_item', motivoItem(sol, item), {item: item.id, aprobar: false}));
      rechazar.title = 'Rechazar ' + item.tipo_gasto; rechazar.setAttribute('aria-label', rechazar.title); rechazar.append(icono('fa-xmark'));
      const corregir = boton('', 'cc-dialogo-icono cc-dialogo-editar', intentar(() => corregirMonto(sol, item)));
      corregir.title = 'Corregir monto según la boleta'; corregir.setAttribute('aria-label', corregir.title); corregir.append(icono('fa-pen'));
      acciones.append(corregir, validar, rechazar);
      cabeza.append(acciones);
    }
    caja.append(cabeza);
    if (item.estado === 'POR_RENDIR') {
      caja.append(el('p', 'cc-rev-espera', 'El técnico aún no rinde este concepto · solicitado ' + dinero(item.monto)));
      return caja;
    }
    const cuerpo = el('div', 'cc-rev-cuerpo');
    const sobrante = Number(item.monto) - Number(item.monto_gastado || 0);
    const razon = item.razon_social || (item.ruc ? 'Sin consultar' : '');
    const comps = item.comprobantes || [];
    const filasComp = comps.length > 1
      ? comps.map((c, i) => ['Comprobante ' + (i + 1), [c.comprobante, dinero(c.monto), 'RUC ' + c.ruc, c.razon_social].filter(Boolean).join(' · ')])
      : [['RUC', item.ruc, 'cc-mono'], ['Razón social', razon], ['Comprobante', item.comprobante]];
    cuerpo.append(ficha('fa-receipt', '', [
      ...filasComp,
      ['Solicitado', dinero(item.monto)], ['Gastó', item.monto_gastado && dinero(item.monto_gastado)],
      ['Sobrante', sobrante > 0 && item.monto_gastado ? dinero(sobrante) + ' · va a devolución' : '', 'cc-rev-sobrante'],
      ['Excede lo depositado', sobrante < 0 && item.monto_gastado ? dinero(-sobrante) + ' · gastó más de lo solicitado: apruébalo o recházalo' : '', 'cc-rev-excede'],
      ['Monto corregido', item.correccion, 'cc-rev-sobrante']]).querySelector('dl'));
    const evidencias = item.evidencias?.length ? item.evidencias : [item.evidencia].filter(Boolean);
    if (!item.fotos.length && !evidencias.length) {
      const sinGasto = item.estado === 'DEVUELTO' || !Number(item.monto_gastado || 0);
      if (sinGasto) {
        // Sin gasto no hay boleta ni evidencia: no se muestra el recuadro vacío.
        cuerpo.append(el('p', 'cc-nota', item.estado === 'DEVUELTO'
          ? 'Ítem devuelto: no se gastó el dinero, por eso no tiene comprobante ni foto de evidencia.'
          : 'Este ítem no tiene gasto registrado, por eso no tiene comprobante ni foto de evidencia.'));
      } else {
        // Solicitud migrada desde Rendición: las fotos quedaron en el registro original.
        const origen = el('div', 'cc-rev-origen');
        origen.append(el('p', 'cc-nota', 'Buscando fotos en Rendición…'));
        cuerpo.append(origen);
        fotosOrigen(sol).then(fotos => {
          origen.replaceChildren();
          if (!fotos.length) { origen.append(fotoRevision(sol, '', 'Sin fotos guardadas para este caso')); return; }
        for (const f of fotos) {
          const figura = el('figure', 'cc-rev-foto'), enlace = el('a');
          const id = driveId(f.url);
          enlace.href = id ? 'https://drive.google.com/file/d/' + id + '/view' : f.url;
          enlace.target = '_blank'; enlace.rel = 'noopener'; enlace.title = 'Abrir ' + f.etiqueta.toLowerCase();
          // Fotos del formulario (Drive): se prueban las miniaturas de Google, como en Rendición.
          const opciones = id ? ['https://lh3.googleusercontent.com/d/' + id + '=w600',
            'https://drive.google.com/thumbnail?id=' + id + '&sz=w600', f.url] : [f.url];
          const img = el('img'); img.alt = f.etiqueta; img.loading = 'lazy'; img.referrerPolicy = 'no-referrer';
          img.src = opciones.shift();
          img.addEventListener('error', () => {
            if (opciones.length) img.src = opciones.shift();
            else img.replaceWith(el('span', 'cc-rev-sin-foto', 'Abrir foto'));
          });
          enlace.append(img); figura.append(enlace, el('figcaption', null, f.etiqueta)); origen.append(figura);
        }
        });
      }
    } else cuerpo.append(galeriaRevision(sol, item.fotos, 'Boleta / factura'), galeriaRevision(sol, evidencias, 'Evidencia del gasto'));
    caja.append(cuerpo);
    if (item.estado === 'RECHAZADO') {
      const motivo = el('div', 'cc-rev-motivo');
      const texto = el('span'); texto.append(el('strong', null, 'Motivo: '), item.motivo_rechazo || '');
      motivo.append(texto, el('span', null, 'El técnico corrige o devuelve ' + dinero(item.monto)));
      caja.append(motivo);
    }
    return caja;
  }
  // Corrige lo gastado según la boleta: la diferencia queda al técnico para rendir o devolver.
  function corregirMonto(sol, item) {
    return new Promise(resolve => {
      const comps = (item.comprobantes || []).length ? item.comprobantes : [{comprobante: item.comprobante, monto: item.monto_gastado}];
      const d = el('dialog', 'cc-motivo'), form = el('form', 'cc-motivo-form'); form.method = 'dialog';
      const cabeza = el('header', 'cc-motivo-cabeza'), marca = el('span', 'cc-motivo-icono'); marca.append(icono('fa-pen'));
      const textos = el('div'); textos.append(el('h3', null, 'Corregir monto · ' + item.tipo_gasto), el('p', null, sol.codigo + ' · ' + (sol.tecnico || ''))); cabeza.append(marca, textos);
      form.append(cabeza);
      const entradas = comps.map((c, n) => {
        const entrada = Object.assign(el('input'), {type: 'text', inputMode: 'decimal', value: Number(c.monto || 0).toFixed(2)});
        form.append(el('span', 'cc-motivo-etiqueta', (c.comprobante || 'Comprobante ' + (n + 1)) + ' · monto según la boleta (S/)'), entrada);
        return entrada;
      });
      const resumen = el('dl', 'cc-motivo-datos'); form.append(resumen);
      const motivo = Object.assign(el('textarea'), {rows: 2, maxLength: 300, placeholder: 'Ej.: la boleta F001-568 es por S/ 76.00'});
      form.append(el('span', 'cc-motivo-etiqueta', 'Comentario para el técnico (por qué se corrige)'), motivo);
      const error = el('p', 'cc-alerta'); error.hidden = true; form.append(error);
      const pie = el('nav', 'cc-motivo-pie');
      const cancelar = el('button', 'cc-motivo-cancelar', 'Cancelar'); cancelar.type = 'button';
      const ok = el('button', 'cc-motivo-ok'); ok.type = 'submit'; ok.value = 'ok'; ok.append(icono('fa-check'), el('span', null, 'Guardar monto'));
      pie.append(cancelar, ok); form.append(pie); d.append(form);
      const total = () => entradas.reduce((t, e) => t + Number(String(e.value).replace(',', '.') || 0), 0);
      const pintar = () => {
        const nuevo = Math.round(total() * 100) / 100, antes = Number(item.monto_gastado || 0);
        resumen.replaceChildren();
        for (const [k, v, clase] of [['Solicitado', dinero(item.monto)], ['Rindió', dinero(antes)], ['Queda gastado', dinero(nuevo)],
          ['Pasa al técnico (rendir o devolver)', dinero(Math.max(0, Number(item.monto) - nuevo)), 'naranja']]) {
          const fila = el('div', clase || null); fila.append(el('dt', null, k), el('dd', null, v)); resumen.append(fila);
        }
        ok.disabled = !(nuevo > 0) || nuevo > Number(item.monto) || nuevo === antes || !motivo.value.trim();
      };
      entradas.forEach(e => e.addEventListener('input', pintar)); motivo.addEventListener('input', pintar); pintar();
      cancelar.addEventListener('click', () => d.close(''));
      form.addEventListener('submit', async e => {
        e.preventDefault();
        ok.disabled = true; error.hidden = true;
        try { await accion(sol, 'corregir_monto', {item: item.id, montos: entradas.map(x => x.value), motivo: motivo.value.trim()}); d.close('ok'); }
        catch (err) { error.textContent = err.message; error.hidden = false; ok.disabled = false; }
      });
      d.addEventListener('close', () => { resolve(); d.remove(); });
      document.body.append(d); d.showModal(); entradas[0].select();
    });
  }
  function panelRevision(sol) {
    const f = sol.formulario || {};
    const columna = el('div', 'cc-rev');
    const detalleFicha = ficha('fa-file-lines', 'Detalle de la solicitud', [
      ['Técnico', [sol.tecnico, sol.documento].filter(Boolean).join(' · ')], ['Fecha de solicitud', sol.creado ? fechaCorta(sol.creado) : '—'],
      ['Supervisor', f.supervisor], ['Site', f.site],
      ['CM / PM / PLM', f.wo], ['Cotización', sol.revision?.cotizacion],
      ['Banco', sol.banco], ['Depositado', sol.depositado_en ? fechaDeposito(sol) : sol.deposito_fecha], ['Por', sol.depositado_por],
      ['Comentario del depósito', sol.deposito_comentario]]);
    detalleFicha.classList.add('cc-rev-detalle');
    // Foto del depósito a la derecha de los datos.
    const datosDetalle = detalleFicha.querySelector('dl'), cuerpoDetalle = el('div', 'cc-rev-detalle-cuerpo');
    datosDetalle.replaceWith(cuerpoDetalle);
    cuerpoDetalle.append(datosDetalle, fotoRevision(sol, sol.deposito_foto, 'Foto del depósito'));
    // Totales: depositado, aprobado, en revisión, rechazado y la devolución estimada.
    const suma = (estados, campo) => sol.items.filter(i => estados.includes(i.estado)).reduce((t, i) => t + Number(i[campo] || 0), 0);
    const depositado = Number(sol.deposito_monto || sol.total);
    // Refacturable: no se rinde; la revisión lo valida con el correo del cliente. Va aparte del aprobado.
    const refacturable = sol.items.filter(i => i.refacturable_auto).reduce((t, i) => t + Number(i.monto || 0), 0);
    const sumaRf = (estado, campo) => sol.items.filter(i => i.refacturable_auto && i.estado === estado).reduce((t, i) => t + Number(i[campo] || 0), 0);
    const aprobado = suma(['APROBADO'], 'monto_gastado') - sumaRf('APROBADO', 'monto_gastado');
    const enRevision = suma(['EN_REVISION'], 'monto_gastado') - sumaRf('EN_REVISION', 'monto_gastado');
    const porDevolver = sol.estado === 'POR_DEVOLVER' ? Number(sol.diferencia)
      : depositado - refacturable - aprobado - enRevision - suma(['RECHAZADO', 'POR_RENDIR'], 'monto');
    const totales = el('div', 'cc-rev-totales');
    for (const [titulo, valor, clase] of [['Depositado', depositado], ...(refacturable ? [['Refacturable', refacturable, 'rf']] : []), ['Aprobado', aprobado, 'ok'], ['En revisión', enRevision, 'rev'],
      ['Rechazado', suma(['RECHAZADO'], 'monto'), 'no'], [sol.estado === 'POR_DEVOLVER' ? 'Por devolver' : 'Por devolver (estimado)', Math.max(0, porDevolver), 'dev']]) {
      const caja = el('div', clase ? 'cc-rev-' + clase : null); caja.append(el('small', null, titulo), el('strong', null, dinero(valor))); totales.append(caja);
    }
    detalleFicha.append(totales);
    columna.append(detalleFicha);
    const refacturables = sol.items.filter(i => i.refacturable_auto);
    if (refacturables.length) {
      const caja = el('section', 'cc-ficha cc-rev-refacturable');
      const cab = el('h4', 'cc-ficha-titulo'); cab.append(icono('fa-file-invoice-dollar'), el('span', 'cc-rev-nombre', 'Refacturable · ' + refacturables.length + (refacturables.length === 1 ? ' concepto' : ' conceptos')));
      caja.append(cab);
      const lista = el('dl', 'cc-ficha-datos');
      for (const i of refacturables) {
        const f = el('div', 'cc-ficha-fila');
        const dd = el('dd', 'cc-num cc-rev-rf-fila'); dd.append(el('span', null, dinero(i.monto)), el('span', 'cc-chip cc-' + i.estado.toLowerCase(), i.estado === 'EN_REVISION' ? 'Por validar' : ITEM[i.estado]));
        // Validar o rechazar con el detalle del correo de aprobación del cliente.
        if (puedeGestionar && sol.estado === 'DEPOSITADO' && i.estado === 'EN_REVISION') {
          const validar = boton('', 'cc-dialogo-icono cc-dialogo-guardar', intentar(() => accion(sol, 'revisar_item', {item: i.id, aprobar: true})));
          validar.title = 'Validar refacturable ' + i.tipo_gasto + ' (correo del cliente conforme)'; validar.setAttribute('aria-label', validar.title); validar.append(icono('fa-check'));
          const rechazar = boton('', 'cc-dialogo-icono cc-dialogo-cerrar', conMotivo(sol, 'revisar_item', {
            titulo: 'Rechazar refacturable · ' + i.tipo_gasto, subtitulo: sol.codigo + ' · ' + (sol.tecnico || ''),
            datos: [['Solicitado', dinero(i.monto)], ['Cotización', sol.revision?.cotizacion || 'Sin cotización vinculada']],
            sugerencias: ['Sin correo de aprobación del cliente', 'La cotización no está aprobada', 'El monto no coincide con la cotización', 'El correo no corresponde a este gasto'],
            ayuda: 'Al rechazarlo, el técnico deberá rendirlo con boleta o devolverlo.'}, {item: i.id, aprobar: false}));
          rechazar.title = 'Rechazar refacturable ' + i.tipo_gasto; rechazar.setAttribute('aria-label', rechazar.title); rechazar.append(icono('fa-xmark'));
          const acciones = el('span', 'cc-dialogo-acciones'); acciones.append(validar, rechazar); dd.append(acciones);
        }
        f.append(el('dt', null, i.numero + ' · ' + i.tipo_gasto), dd); lista.append(f);
      }
      caja.append(lista);
      const correo = el('p', 'cc-nota', sol.revision?.cotizacion ? 'Buscando el correo de aprobación del cliente…' : 'Sin cotización vinculada.');
      caja.append(correo);
      if (sol.revision?.cotizacion) {
        fetch('/api/caja-chica/cotizacion-cliente?' + new URLSearchParams({numero: sol.revision.cotizacion})).then(r => r.json()).then(({cotizacion: c}) => {
          if (!c?.correo) { correo.textContent = 'La cotización ' + sol.revision.cotizacion + ' no tiene el correo de aprobación del cliente.'; return; }
          const a = el('a', 'cc-rev-correo'); a.href = c.correo; a.target = '_blank'; a.rel = 'noopener';
          a.append(icono('fa-envelope'), el('span', null, 'Correo de aprobación del cliente · ' + c.numero + (c.nombre_correo ? ' · ' + c.nombre_correo : '')));
          correo.replaceWith(a);
        }).catch(() => { correo.textContent = 'No se pudo cargar el correo de aprobación.'; });
      }
      columna.append(caja);
    }
    const porRevisar = itemsEtapa(sol, 'revision').filter(i => !i.refacturable_auto);  // los refacturables se validan arriba
    if (porRevisar.length) {
      columna.append(el('h5', 'cc-rev-seccion', 'Por revisar · ' + porRevisar.length),
        ...porRevisar.map(item => tarjetaConcepto(sol, item)));
    }
    const devolucion = el('section', 'cc-ficha cc-rev-devolucion');
    const cabeza = el('h4', 'cc-ficha-titulo'); cabeza.append(icono('fa-hand-holding-dollar'), el('span', 'cc-rev-nombre', 'Devolución'));
    devolucion.append(cabeza);
    if (sol.estado === 'POR_DEVOLVER' && sol.devolucion_foto) {
      if (puedeGestionar) {
        const acciones = el('span', 'cc-dialogo-acciones');
        const aceptar = boton('', 'cc-dialogo-icono cc-dialogo-guardar', intentar(() => accion(sol, 'devolucion', {aceptar: true})));
        aceptar.title = 'Aceptar devolución y archivar'; aceptar.setAttribute('aria-label', aceptar.title); aceptar.append(icono('fa-check'));
        const rechazar = boton('', 'cc-dialogo-icono cc-dialogo-cerrar', conMotivo(sol, 'devolucion', MOTIVO_DEVOLUCION(sol), {aceptar: false}));
        rechazar.title = 'Rechazar la captura'; rechazar.setAttribute('aria-label', rechazar.title); rechazar.append(icono('fa-xmark'));
        acciones.append(aceptar, rechazar); cabeza.append(acciones);
      }
      const cuerpo = el('div', 'cc-rev-cuerpo');
      cuerpo.append(ficha('fa-receipt', '', [['Monto devuelto', dinero(sol.diferencia)]]).querySelector('dl'),
        fotoRevision(sol, sol.devolucion_foto, 'Captura de la devolución'));
      devolucion.append(cuerpo);
    } else if (sol.estado === 'DEPOSITADO' && sol.devolucion_foto) {
      // La captura llegó antes de revisar todos los ítems: se aprueba o rechaza ya.
      const aprobada = sol.devolucion_aceptada;
      cabeza.append(el('span', 'cc-chip ' + (aprobada ? 'cc-aprobado' : 'cc-en_revision'), aprobada ? 'Aprobada' : 'Por revisar'));
      if (puedeGestionar && !aprobada) {
        const acciones = el('span', 'cc-dialogo-acciones');
        const aceptar = boton('', 'cc-dialogo-icono cc-dialogo-guardar', intentar(() => accion(sol, 'devolucion', {aceptar: true})));
        aceptar.title = 'Aprobar devolución'; aceptar.setAttribute('aria-label', aceptar.title); aceptar.append(icono('fa-check'));
        const rechazar = boton('', 'cc-dialogo-icono cc-dialogo-cerrar', conMotivo(sol, 'devolucion', MOTIVO_DEVOLUCION(sol), {aceptar: false}));
        rechazar.title = 'Rechazar devolución'; rechazar.setAttribute('aria-label', rechazar.title); rechazar.append(icono('fa-xmark'));
        acciones.append(aceptar, rechazar); cabeza.append(acciones);
      }
      const cuerpo = el('div', 'cc-rev-cuerpo');
      cuerpo.append(ficha('fa-receipt', '', [['Monto devuelto', dinero(sol.devolucion_monto)],
        ['Estado', aprobada ? 'Aprobada · se archiva al validar todos los ítems' : 'Revisa que la transferencia haya llegado']]).querySelector('dl'),
        fotoRevision(sol, sol.devolucion_foto, 'Captura de la devolución'));
      devolucion.append(cuerpo);
    } else {
      const aviso = el('div', 'cc-cotizacion-aviso');
      aviso.dataset.resultado = '';
      aviso.textContent = sol.estado === 'POR_DEVOLVER'
        ? 'Esperando que el técnico devuelva ' + dinero(sol.diferencia) + ' y suba la captura.'
        : 'Aparece cuando no quede nada por revisar ni corregir. El técnico verá el monto a devolver y subirá la captura; aquí se acepta o se rechaza.';
      devolucion.append(aviso);
    }
    columna.append(devolucion);
    return columna;
  }

  // Ventana de "Por rendir" (solo lectura): timer y datos a la izquierda, foto del depósito a la derecha.
  function panelPorRendir(sol) {
    const panel = el('div', 'cc-rendir-panel');
    const izquierda = el('div', 'cc-deposito-izquierda');
    const timer = el('div', 'cc-sla-timer');
    timer.dataset.sla = sol.depositado_en;
    const textos = el('div');
    textos.append(el('small', null, 'Tiempo desde el depósito'), el('strong', 'cc-sla-tiempo'));
    const cuando = el('div', 'cc-sla-cuando');
    cuando.append(el('small', null, 'Depositado'), el('strong', null, fechaDeposito(sol)));
    timer.append(icono('fa-clock'), textos, cuando);
    pintarSla(timer);
    const pendientes = itemsEtapa(sol, 'por_rendir');
    if (sol.estado === 'POR_DEVOLVER') {
      izquierda.append(ficha('fa-hand-holding-dollar', 'Devolución pendiente', [['Por devolver', dinero(sol.diferencia)]]));
    }
    if (sol.deposito_comentario) izquierda.append(ficha('fa-comment', 'Comentario del depósito', [['Comentario', sol.deposito_comentario]]));
    const fichas = resumenSolicitud({...sol, items: pendientes, total: sol.pendiente});
    izquierda.append(...(pendientes.length ? fichas : fichas.slice(1)));
    const derecha = el('figure', 'cc-rendir-foto');
    if (sol.deposito_foto) {
      const enlace = el('a');
      enlace.href = '/mobile/caja-chica/foto/' + sol.id + '/' + sol.deposito_foto;
      enlace.target = '_blank'; enlace.rel = 'noopener'; enlace.title = 'Abrir la foto en otra pestaña';
      const imagen = el('img'); imagen.src = enlace.href; imagen.alt = 'Comprobante del depósito de ' + sol.codigo;
      enlace.append(imagen);
      derecha.append(enlace, el('figcaption', null, 'Comprobante del depósito · clic para ampliar'));
    } else {
      derecha.append(el('p', 'cc-nota', 'Sin foto del depósito.'));
    }
    const columnaFoto = el('div', 'cc-rendir-derecha');
    columnaFoto.append(timer, derecha);
    panel.append(izquierda, columnaFoto);
    // Rechazados: lo que rindió el técnico (boletas, evidencias y motivo) para que la gestión lo revise.
    const rechazados = pendientes.filter(i => i.estado === 'RECHAZADO');
    if (rechazados.length) {
      const bloque = el('section', 'cc-rendir-rechazados');
      const titulo = el('h4', 'cc-ficha-titulo');
      titulo.append(icono('fa-rotate-left'), el('span', null, 'Rendición rechazada · lo que subió el técnico (' + rechazados.length + ')'));
      bloque.append(titulo, ...rechazados.map(item => tarjetaConcepto(sol, item)));
      panel.append(bloque);
    }
    if (puedeRendirOficina(sol)) {
      const acciones = el('div', 'cc-rendir-acciones');
      acciones.append(boton('Rendir por el técnico', 'cc-ok', () => {
        dialogo.close();
        abrirRendirOficina(sol);
      }));
      panel.append(acciones);
    }
    return panel;
  }

  function justificacionSolicitud(sol) {
    const tarjeta = el('section', 'cc-ficha cc-justificacion');
    const titulo = el('h4', 'cc-ficha-titulo');
    titulo.append(icono('fa-file-lines'), el('span', null, 'Justificación de la solicitud'));
    tarjeta.append(titulo, el('p', 'cc-justificacion-texto', sol.motivo || 'Sin registrar'));
    return tarjeta;
  }

  function mostrarDetalle() {
    if (!dialogo.open) dialogo.showModal();
    $('cc-solicitud-contenido').scrollTop = 0;
    dialogo.scrollTop = 0;
  }

  function verDetalle(sol) {
    solicitudAbierta = sol.id;
    $('cc-solicitud-editar').classList.remove('activo');
    $('cc-solicitud-titulo').textContent = [sol.codigo, sol.tecnico, sol.proyecto].join(' · ');
    const contenido = $('cc-solicitud-contenido');
    const editar = $('cc-solicitud-editar');
    const guardar = $('cc-solicitud-guardar');
    const validar = $('cc-solicitud-validar');
    const anular = $('cc-solicitud-anular');
    const rechazar = $('cc-solicitud-rechazar');
    validar.hidden = !puedeGestionar || sol.estado !== 'PENDIENTE';
    anular.hidden = !puedeGestionar || !['PENDIENTE', 'RECHAZADO'].includes(sol.estado);
    rechazar.hidden = !puedeGestionar || sol.estado !== 'VALIDADO';
    rechazar.disabled = false;
    rechazar.onclick = intentar(async () => {
      const motivo = await pedirMotivo({titulo: 'Rechazar solicitud', subtitulo: sol.codigo + ' · ' + (sol.tecnico || ''),
        datos: [['Proyecto', sol.proyecto], ['Total', dinero(sol.total)]], sugerencias: SUGERENCIAS.rechazar,
        ayuda: 'La solicitud volverá a Validación.'});
      if (motivo === null) return;
      rechazar.disabled = true;
      try { await accion(sol, 'rechazar', {motivo}); }
      finally { rechazar.disabled = false; }
    });
    validar.disabled = anular.disabled = false;
    validar.onclick = intentar(async () => {
      const elegido = document.querySelector('#cc-solicitud-documentos input[name="tiempo"]:checked')?.value || sol.revision?.tiempo;
      if (!elegido) { avisar('Elige el tiempo de respuesta antes de validar.'); return; }
      if (!await confirmar('La solicitud ' + sol.codigo + ' por ' + dinero(sol.total) + ' pasará a Por depositar.', 'Validar solicitud', {okText: 'Validar', circular: true})) return;
      validar.disabled = true;
      try {
        // Lo cargado en la ventana (correo, cotización, tiempo) se guarda primero; si no, el servidor no lo ve al validar.
        const docs = document.getElementById('cc-solicitud-documentos');
        let actual = sol;
        if (docs) {
          const correoNuevo = docs.querySelector('input[name="correo"]')?.files?.length;
          const cot = docs.querySelector('[name="cotizacion"]')?.value.trim() || '';
          if (correoNuevo || cot !== (sol.revision?.cotizacion || '') || elegido !== (sol.revision?.tiempo || '')) {
            await accion(sol, 'documentos', new FormData(docs));
            actual = solicitudes.find(x => x.id === sol.id) || sol;
          }
        }
        await accion(actual, 'validar', {tiempo: elegido});
      }
      finally { validar.disabled = false; }
    });
    anular.onclick = intentar(async () => {
      const motivo = await pedirMotivo({titulo: 'Anular solicitud', subtitulo: sol.codigo + ' · ' + (sol.tecnico || ''),
        datos: [['Proyecto', sol.proyecto], ['Total', dinero(sol.total)]], sugerencias: SUGERENCIAS.anular,
        ayuda: 'La solicitud pasará a Anuladas.', okText: 'Anular', iconoNombre: 'fa-ban'});
      if (motivo === null) return;
      anular.disabled = true;
      try { await accion(sol, 'anular', {motivo}); }
      finally { anular.disabled = false; }
    });
    const enDeposito = tab === 'deposito' && sol.estado === 'VALIDADO';
    editar.hidden = guardar.hidden = enDeposito;
    // El botón redondo de depósito (junto a la X) solo se ve al depositar.
    $('cc-solicitud-depositar').hidden = !(enDeposito && puedeGestionar);
    const botonTecnico = $('cc-solicitud-tecnico');
    botonTecnico.hidden = !esAdmin;
    botonTecnico.onclick = () => corregirTecnico(sol);
    const botonArchivar = $('cc-solicitud-archivar');
    botonArchivar.hidden = !(puedeGestionar && tab === 'sustento' && (sol.estado === 'SUSTENTO' || rechazableEnSustento(sol)));
    botonArchivar.onclick = intentar(() => pasarEtapa(sol, 'archivar'));
    // Sustentado: rechazar devuelve los ítems al técnico (Por rendir) con el motivo.
    const botonRechazarSustento = $('cc-solicitud-rechazar-sustento');
    // Sustentado y Archivado: rechazar devuelve los ítems al técnico (Por rendir).
    botonRechazarSustento.hidden = !(puedeGestionar && ((tab === 'sustento' && (sol.estado === 'SUSTENTO' || rechazableEnSustento(sol))) || (tab === 'archivado' && sol.estado === 'ARCHIVADO')));
    botonRechazarSustento.onclick = conMotivo(sol, 'rechazar_sustentada', {titulo: sol.estado === 'ARCHIVADO' ? 'Rechazar archivada' : 'Rechazar sustentada', subtitulo: sol.codigo + ' · ' + (sol.tecnico || ''),
      datos: [['Gasto aprobado', dinero(importeEtapa(sol, 'sustento'))]], sugerencias: SUGERENCIAS.item,
      ayuda: 'Los ítems vuelven al técnico en Por rendir para que corrija.', okText: 'Rechazar'});
    if (tab === 'archivado' || tab === 'sustento') {
      editar.hidden = guardar.hidden = true;
      const fichaArchivada = ficha('fa-file-lines', 'Gastos conformes', [
        ['Estado de la solicitud', sol.estado === 'ARCHIVADO' ? 'Cerrada' : sol.estado === 'SUSTENTO' ? 'Lista para archivar' : 'Faltan ítems por rendir o revisar'],
        ['Fecha de solicitud', sol.creado ? fechaCorta(sol.creado) : '—'],
        ['Gasto aprobado', dinero(importeEtapa(sol, tab))],
        ['Justificación', sol.motivo || 'Sin registrar', 'cc-justificacion-texto'],
      ]);
      // Foto del depósito realizado, junto al resumen.
      const deposito = el('section', 'cc-ficha cc-deposito-hecho');
      const tituloDep = el('h4', 'cc-ficha-titulo'); tituloDep.append(icono('fa-money-bill-transfer'), el('span', null, 'Depósito realizado'));
      deposito.append(tituloDep, el('p', 'cc-nota', [dinero(sol.deposito_monto || sol.total), sol.depositado_en ? fechaDeposito(sol) : sol.deposito_fecha, sol.depositado_por].filter(Boolean).join(' · ')),
        fotoRevision(sol, sol.deposito_foto, 'Comprobante del depósito'));
      const cabecera = el('div', 'cc-validacion-columnas'); cabecera.append(fichaArchivada, deposito);
      contenido.replaceChildren(cabecera, ...itemsEtapa(sol, tab).map(item => tarjetaConcepto(sol, item)));
      mostrarDetalle();
      return;
    }
    if (tab === 'revision' && ['DEPOSITADO', 'POR_DEVOLVER'].includes(sol.estado)) {
      editar.hidden = guardar.hidden = true;
      contenido.replaceChildren(justificacionSolicitud(sol), panelRevision(sol));
      mostrarDetalle();
      return;
    }
    if (tab === 'por_rendir' && sol.depositado_en) {
      editar.hidden = guardar.hidden = true;
      contenido.replaceChildren(panelPorRendir(sol));
      mostrarDetalle();
      return;
    }
    if (enDeposito) {
      contenido.replaceChildren(...(puedeGestionar
        ? [formularioDeposito(sol)]
        : [justificacionSolicitud(sol), datosEnviados(sol, 'Datos de la solicitud')]));
      mostrarDetalle();
      return;
    }
    // Dos columnas: detalle a la izquierda; cotización, revisión y adjunto a la derecha.
    const izquierda = el('div', 'cc-validacion-izquierda');
    const derecha = el('div', 'cc-validacion-derecha');
    izquierda.append(...resumenSolicitud(sol));
    if (sol.envio_tecnico) {
      const original = el('details', 'cc-ficha cc-ficha-original');
      original.append(el('summary', null, 'Ver lo que envió el técnico'), datosEnviados(sol.envio_tecnico));
      izquierda.append(original);
    }
    const revision = sol.revision || {};
    const tiempo = revision.tiempo || sol.tiempo_respuesta_historico;
    if (tiempo) derecha.append(el('p', 'cc-validacion-dato', 'Tiempo de respuesta: ' + tiempo));
    if (revision.cotizacion) derecha.append(el('p', 'cc-validacion-dato', 'Cotización: ' + revision.cotizacion));
    if (revision.archivo) {
      const enlace = el('a', 'cc-foto', 'Descargar correo de validación');
      enlace.href = '/api/caja-chica/' + sol.id + '/correo-validacion';
      derecha.append(enlace);
    }
    if (sol.items.some(i => i.requiere_correo) && !revision.archivo) derecha.append(el('p', 'cc-alerta', 'Falta adjuntar el correo de validación.'));
    if (sol.items.some(i => i.requiere_cotizacion) && !revision.cotizacion) derecha.append(el('p', 'cc-alerta', 'Falta el número de cotización.'));
    const columnas = el('div', 'cc-validacion-columnas');
    columnas.append(izquierda, derecha);
    contenido.replaceChildren(columnas);
    editar.disabled = !puedeGestionar || sol.estado !== 'PENDIENTE';
    const documentos = editar.disabled ? null : formularioDocumentos(sol);
    guardar.setAttribute('form', 'cc-solicitud-documentos');
    guardar.disabled = !documentos;
    editar.onclick = () => {
      // La columna izquierda se vuelve editable; la derecha (cotización y correo) no cambia.
      const form = editorSolicitud(sol, documentos);
      izquierda.replaceChildren(form);
      editar.disabled = true;
      editar.classList.add('activo');
      validar.disabled = anular.disabled = true;
      guardar.setAttribute('form', form.id);
      guardar.disabled = false;
      form.querySelector('select').focus();
    };
    const seguimiento = detalle(sol);
    if (seguimiento.hasChildNodes()) izquierda.append(seguimiento);
    if (documentos) derecha.prepend(documentos);
    columnas.classList.toggle('cc-una-columna', ![...derecha.children].some(n => !n.hidden));
    mostrarDetalle();
  }
  // ── Tabla: columnas que se filtran y se mueven arrastrando ──
  // Columna "Estado": dice qué falta en lenguaje simple, con el color de la pestaña.
  function estadoDe(s) {
    const items = s.items || [];
    const hay = estado => items.some(i => i.estado === estado);
    const devolucionPorRevisar = s.devolucion_foto && !s.devolucion_aceptada;
    if (s.estado === 'ANULADO') return ['Anulada', 'cc-e-anulada'];
    if (s.estado === 'RECHAZADO') return ['Observada · la corrige el técnico', 'cc-e-observada'];
    if (s.estado === 'PENDIENTE') {
      if (s.retorno === 'desde_deposito') return ['Devuelta desde Depósito · por validar', 'cc-e-observada'];
      if (s.retorno === 'reenviada') return ['Corregida · por validar', 'cc-e-reenviada'];
      return ['Por validar', 'cc-e-validar'];
    }
    if (s.estado === 'VALIDADO') return ['Por depositar', 'cc-e-depositar'];
    if (s.estado === 'ARCHIVADO') return ['Archivada · cerrada', 'cc-e-archivada'];
    if (s.estado === 'SUSTENTO') return ['Por archivar', 'cc-e-sustento'];
    // Depositada: el texto depende de la pestaña donde se mira.
    if (tab === 'sustento') return ['Aprobada en parte · ítems pendientes', 'cc-e-archivada'];
    if (tab === 'revision') {
      if (hay('EN_REVISION')) return [devolucionPorRevisar ? 'Ítems y devolución por revisar' : 'Ítems por revisar', 'cc-e-revisar'];
      return ['Devolución por revisar', 'cc-e-revisar'];
    }
    if (hay('RECHAZADO')) return ['Ítem observado · lo corrige el técnico', 'cc-e-observada'];
    if (hay('POR_RENDIR')) return ['Por rendir', 'cc-e-rendir'];
    if (Number(s.diferencia) > 0 && !s.devolucion_foto) return ['Falta la devolución', 'cc-e-rendir'];
    if (devolucionPorRevisar) return ['Devolución por revisar', 'cc-e-revisar'];
    if (hay('EN_REVISION')) return ['Rendida · por revisar', 'cc-e-revisar'];
    return [ESTADOS[s.estado] || s.estado, 'cc-e-rendir'];
  }
  const creado = s => new Date(s.creado + 'Z');
  const NOMBRES_PROYECTO = {CLARO: 'Claro', ENTEL: 'Entel', INTEGRATEL: 'Integratel', PEXT: 'PEXT', 'CAJA CHICA': 'Caja Chica', COMPRAS: 'Compras'};
  // Desplegable de proyecto: filtra cantidades, montos y la tabla. Vacío = todos.
  const selectorProyecto = $('cc-proyecto');
  configuracion.proyectos.forEach(p => selectorProyecto.add(new Option(NOMBRES_PROYECTO[p] || p, p)));
  const botonProyecto = $('cc-proyecto-btn'), menuProyecto = $('cc-proyecto-menu');
  const cerrarProyecto = () => { menuProyecto.hidden = true; botonProyecto.setAttribute('aria-expanded', 'false'); };
  const opcionesProyecto = [...selectorProyecto.options].map(o => {
    const b = el('button', 'cc-proyecto-opcion'); b.type = 'button'; b.setAttribute('role', 'option'); b.dataset.valor = o.value;
    const punto = el('span', 'cc-proyecto-punto ' + (o.value ? 'project-badge--' + o.value.toLowerCase() : 'cc-proyecto-todos'));
    const check = el('i', 'fa-solid fa-check cc-proyecto-check'); check.setAttribute('aria-hidden', 'true');
    b.append(check, punto, el('span', null, o.text), el('span', 'cc-proyecto-cuenta', '0'));
    b.addEventListener('click', () => {
      cerrarProyecto(); botonProyecto.focus();
      if (selectorProyecto.value === o.value) return;
      selectorProyecto.value = o.value; selectorProyecto.dispatchEvent(new Event('change'));
    });
    menuProyecto.append(b); return b;
  });
  botonProyecto.addEventListener('click', e => {
    e.stopPropagation();
    const abrir = menuProyecto.hidden; menuProyecto.hidden = !abrir; botonProyecto.setAttribute('aria-expanded', String(abrir));
    if (abrir) (menuProyecto.querySelector('[aria-selected="true"]') || opcionesProyecto[0]).focus();
  });
  menuProyecto.addEventListener('keydown', e => {
    const i = opcionesProyecto.indexOf(document.activeElement), n = opcionesProyecto.length;
    if (e.key === 'ArrowDown' || e.key === 'ArrowUp') { e.preventDefault(); opcionesProyecto[(i + (e.key === 'ArrowDown' ? 1 : -1) + n) % n].focus(); }
    else if (e.key === 'Escape') { cerrarProyecto(); botonProyecto.focus(); }
  });
  document.addEventListener('click', e => { if (!menuProyecto.hidden && !menuProyecto.contains(e.target)) cerrarProyecto(); });
  // Texto del botón, opción marcada y cantidad de solicitudes por proyecto.
  function pintarProyecto() {
    const elegido = selectorProyecto.selectedOptions[0];
    $('cc-proyecto-texto').textContent = elegido ? elegido.text : 'Todos los proyectos';
    $('cc-proyecto-btn').title = 'Proyecto: ' + (elegido ? elegido.text : 'Todos los proyectos');
    botonProyecto.closest('.cc-proyecto-pill').classList.toggle('activo', !!selectorProyecto.value);
    opcionesProyecto.forEach(b => {
      b.setAttribute('aria-selected', String(b.dataset.valor === selectorProyecto.value));
      b.lastChild.textContent = solicitudes.filter(s => (!ocultarAntiguos || !s.anterior_noviembre) && (!b.dataset.valor || s.proyecto === b.dataset.valor)).length;
    });
  }
  const delProyecto = () => solicitudes.filter(s => (!selectorProyecto.value || s.proyecto === selectorProyecto.value)
    && (!ocultarAntiguos || !s.anterior_noviembre));
  const COLUMNAS = {
    codigo:   {titulo: 'Código depósito', ancho: 'minmax(145px, 1fr)', texto: s => s.codigo, celda: s => {
      const enlace = el('a', 'cc-codigo-link', s.codigo);
      enlace.href = '#solicitud-' + s.id;
      enlace.addEventListener('click', e => { e.preventDefault(); verDetalle(s); });
      return enlace;
    }},
    // N.º de cotización asociada: visible al inicio de la tabla para ubicar la solicitud.
    cotizacion: {titulo: 'N.º cotización', ancho: 'minmax(130px, .9fr)', texto: s => s.revision?.cotizacion || '—',
                 celda: s => el('span', s.revision?.cotizacion ? 'cc-num' : null, s.revision?.cotizacion || '—')},
    fiscal: {titulo: 'Año fiscal', ancho: 'minmax(95px, .55fr)', texto: s => String(s.anio_fiscal || '—')},
    tecnico:  {titulo: 'Técnico · Documento', ancho: 'minmax(180px, 2.4fr)', texto: s => s.tecnico + ' · ' + s.documento,
               celda: s => {
                 const caja = el('span', 'cc-ofi-tecnico');
                 if (s.origen === 'Oficina') caja.append(el('span', 'cc-chip cc-oficina-chip', 'Oficina'));
                 caja.append(el('span', null, s.tecnico + ' · ' + s.documento));
                 return caja;
               }},
    proyecto: {titulo: 'Proyecto', ancho: 'minmax(100px, .8fr)', texto: s => s.proyecto, celda: s => {
      const nombre = NOMBRES_PROYECTO[s.proyecto];
      return el('span', nombre ? 'project-badge project-badge--' + s.proyecto.toLowerCase() : null, nombre || s.proyecto);
    }},
    site: {titulo: 'Nombre del site', ancho: 'minmax(150px, 1fr)', texto: s => s.formulario?.site || '—',
           celda: s => el('span', s.faltan?.includes('Site') ? 'cc-falta' : null, s.formulario?.site || '—')},
    wo: {titulo: 'N.º CM / PM / PLM', ancho: 'minmax(145px, 1fr)', texto: s => s.formulario?.wo || '—',
         celda: s => el('span', s.faltan?.includes('CM') ? 'cc-falta' : null, s.formulario?.wo || '—')},
    // Gasto Cobra / Refacturable según los conceptos de la solicitud (pueden ser ambos).
    presupuesto: {titulo: 'Gasto Cobra / Refacturable', ancho: 'minmax(150px, 1fr)',
                  texto: s => [...new Set(itemsEtapa(s).map(i => i.tipo_presupuesto).filter(Boolean))].join(' · ') || '—',
                  celda: s => {
                    const tipos = [...new Set(itemsEtapa(s).map(i => i.tipo_presupuesto).filter(Boolean))];
                    if (!tipos.length) return el('span', null, '—');
                    const caja = el('span', 'cc-presupuestos');
                    tipos.forEach(t => caja.append(el('span', 'cc-chip ' + (/refact/i.test(t) ? 'cc-refacturable' : 'cc-gasto-cobra'), t)));
                    return caja;
                  }},
    justificacion: {titulo: 'Justificación', ancho: 'minmax(220px, 1.8fr)', texto: s => s.motivo || '—', clase: 'cc-justificacion-celda'},
    gasto: {titulo: 'Tipo de gasto', ancho: 'minmax(190px, 1.4fr)',
            texto: s => [...new Set(itemsEtapa(s).map(item => item.tipo_gasto))].join(' · ') || '—'},
    dataper: {titulo: 'Dataper', ancho: 'minmax(150px, .9fr)', texto: s => s.dataper ? 'Registrado' : 'No registrado',
              celda: s => el('span', 'cc-chip ' + (s.dataper ? 'cc-dataper-si' : 'cc-dataper-no'), s.dataper ? 'Registrado' : 'No registrado')},
    responsable: {titulo: 'Responsable de validación', ancho: 'minmax(190px, 1.3fr)',
                  texto: s => s.formulario?.responsable_validacion || '—'},
    // Quién validó la solicitud (auditoría), con su nombre de presentación.
    validador: {titulo: 'Validado por', ancho: 'minmax(170px, 1.2fr)', texto: s => s.validado_por_nombre || '—'},
    estado:   {titulo: 'Estado', ancho: 'minmax(180px, 1.3fr)', texto: s => estadoDe(s)[0],
               celda: s => { const [t, c] = estadoDe(s); return el('span', 'cc-chip ' + c, t); }},
    // Seguimiento: el último rechazo u observación (solicitud, gasto o devolución), quién y cuándo.
    rechazo:  {titulo: 'Motivo de rechazo', ancho: 'minmax(230px, 1.6fr)', clase: 'cc-justificacion-celda',
               texto: s => { const r = ultimoRechazo(s); return r ? r.motivo : '—'; },
               celda: s => {
                 const r = ultimoRechazo(s); if (!r) return el('span', 'cc-nota', '—');
                 const caja = el('span', 'cc-rechazo-celda' + (r.corregido ? ' corregido' : ''));
                 caja.append(el('span', 'cc-rechazo-motivo', r.motivo));
                 caja.append(el('small', null, [r.que, r.usuario, r.fecha].filter(Boolean).join(' · ')));
                 caja.title = r.que + ': ' + r.motivo; return caja;
               }},
    solicitud: {titulo: 'Fecha de solicitud', ancho: 'minmax(155px, .95fr)', clase: 'cc-avance',
                orden: s => creado(s).getTime(), texto: s => s.creado ? fechaCorta(s.creado) : '—',
                celda: s => el('span', null, s.creado ? fechaCorta(s.creado) : '—')},
    fecha:    {titulo: 'Fecha / Avance', ancho: 'minmax(140px, 1.1fr)', clase: 'cc-avance', orden: s => creado(s).getTime(),
               texto: s => s.estado === 'DEPOSITADO' ? s.avance : creado(s).toLocaleDateString('es-PE')},
    total:    {titulo: 'Importe de etapa', ancho: 'minmax(110px, .8fr)', num: true, orden: s => Number(importeEtapa(s)) || 0, texto: s => dinero(importeEtapa(s)),
               celda: s => el('strong', 'cc-num', dinero(importeEtapa(s)))},
  };
  // Último rechazo u observación de la solicitud: del historial (acciones "rechazar…"), o del ítem rechazado vigente.
  function ultimoRechazo(sol) {
    const hist = sol.historial || [];
    const ev = [...hist].reverse().find(e => /rechaz|observ/i.test(e.accion || '') && (e.motivo || '').trim());
    // Si después del rechazo hubo un avance (volvió a rendir, se aprobó, depositó…), queda como corregido.
    const corregido = ev && hist.slice(hist.indexOf(ev) + 1).some(e => /rendir|aprobar|deposit|validar|enviar|sustento/i.test(e.accion || '') && !/rechaz/i.test(e.accion || ''));
    const fecha = ev?.fecha ? new Date(ev.fecha + 'Z').toLocaleString('es-PE', {day: '2-digit', month: '2-digit', hour: '2-digit', minute: '2-digit'}) : '';
    if (ev) {
      const que = (/devoluci/i.test(ev.accion) ? 'Devolución' : /dep[oó]sito/i.test(ev.accion) ? 'Depósito' : /tem|gasto/i.test(ev.accion) ? 'Gasto' : 'Solicitud')
        + (corregido ? ' (ya corregido)' : '');
      return {motivo: ev.motivo.trim(), usuario: ev.usuario || '', fecha, que, corregido};
    }
    const item = (sol.items || []).find(i => i.estado === 'RECHAZADO' && i.motivo_rechazo);
    if (item) return {motivo: item.motivo_rechazo, usuario: '', fecha: '', que: 'Gasto · ' + item.tipo_gasto};
    if (sol.motivo_rechazo) return {motivo: sol.motivo_rechazo, usuario: '', fecha: '', que: 'Solicitud'};
    return null;
  }
  // El orden de las columnas lo fija el administrador y es igual para todos (se guarda en el servidor).
  // El ancho de cada columna se recuerda solo en este navegador.
  let columnas = Object.keys(COLUMNAS), filtros = {}, busquedas = {}, anchos = {};
  // Orden de la tabla: columna y sentido (1 = menor a mayor, -1 = mayor a menor).
  let orden = null;
  // Búsqueda sin distinguir mayúsculas ni tildes ("peru" encuentra "Perú").
  const plano = t => String(t).normalize('NFD').replace(/[̀-ͯ]/g, '').toLowerCase();
  try {
    // Columnas guardadas que siguen existiendo, y al final las nuevas que aún no estaban en el orden.
    const compartido = JSON.parse(permisos.columnas || '[]').filter(c => COLUMNAS[c]);
    // Columna nueva: se ubica después de la que la precede en el orden por defecto.
    if (compartido.length) columnas = columnas.reduce((orden, c, n) => {
      if (!orden.includes(c)) orden.splice(n ? orden.indexOf(columnas[n - 1]) + 1 : 0, 0, c);
      return orden;
    }, compartido);
  } catch (_) {}
  try {
    const p = JSON.parse(localStorage.getItem('cc-tabla') || '{}');
    if (p.anchos && typeof p.anchos === 'object') for (const [c, w] of Object.entries(p.anchos)) if (COLUMNAS[c] && w >= 60) anchos[c] = w;
  } catch (_) {}
  const guardar = () => { try { localStorage.setItem('cc-tabla', JSON.stringify({anchos})); } catch (_) {} };
  const guardarOrden = () => fetch('/api/caja-chica/columnas', {
    method: 'POST', credentials: 'same-origin',
    headers: {'Content-Type': 'application/json', 'X-CSRF-Token': permisos.csrf},
    body: JSON.stringify({columnas}),
  }).then(r => { if (!r.ok) avisar('No se pudo guardar el orden de columnas.'); })
    .catch(() => avisar('No se pudo guardar el orden de columnas.'));
  // Ancho de cada columna: el que el usuario fijó arrastrando o, si no, el automático.
  // Acciones: Entregables + Acciones (y el chip de tiempo en "Por rendir").
  const anchoAcciones = () => tab === 'por_rendir' ? 182 : 78;
  const plantilla = () => {
    // Ancho mínimo de la tabla = suma de columnas + espacios; si no cabe, se desplaza a lo ancho.
    const minimo = columnas.reduce((s, c) => s + (anchos[c] || parseInt(COLUMNAS[c].ancho.slice(7), 10)), 0)
      + 12 * columnas.length + anchoAcciones() + 52;
    $('cc-tabla').style.setProperty('--cc-min', minimo + 'px');
    const medidas = columnas.map(c => anchos[c] ? anchos[c] + 'px' : COLUMNAS[c].ancho);
    return ['40px', anchoAcciones() + 'px', ...medidas].join(' ');  // la casilla de selección es para todos
  };
  // Nucleus aplica zoom al área principal: factor para pasar px de pantalla a px CSS.
  const escala = () => { const t = $('cc-tabla'); return t.getBoundingClientRect().width / t.offsetWidth || 1; };

  // Ajustar ancho: arrastrar el borde derecho de la cabecera. Doble clic vuelve al automático.
  function asa(id, th) {
    const a = el('span', 'cc-th-asa'); a.title = 'Arrastra para ajustar el ancho · doble clic: automático';
    a.addEventListener('pointerdown', e => {
      e.preventDefault(); e.stopPropagation(); a.setPointerCapture(e.pointerId);
      const inicio = e.clientX, base = th.getBoundingClientRect().width, z = escala();
      document.body.classList.add('cc-redimensionando');
      const mover = ev => { anchos[id] = Math.max(60, Math.round((base + ev.clientX - inicio) / z)); $('cc-tabla').style.setProperty('--cc-cols', plantilla()); };
      const soltar = () => { a.removeEventListener('pointermove', mover); document.body.classList.remove('cc-redimensionando'); guardar(); };
      a.addEventListener('pointermove', mover);
      a.addEventListener('pointerup', soltar, {once: true});
      a.addEventListener('pointercancel', soltar, {once: true});
    });
    a.addEventListener('dblclick', e => { e.stopPropagation(); delete anchos[id]; guardar(); pintarEncabezado(); });
    return a;
  }

  function icono(nombre) { const i = el('i', 'fa-solid ' + nombre); i.setAttribute('aria-hidden', 'true'); return i; }
  function pintarEncabezado() {
    $('cc-tabla').style.setProperty('--cc-cols', plantilla());
    const cab = $('cc-encabezado');
    // El encabezado se redibuja al filtrar: se conserva el cuadro de búsqueda donde se está escribiendo.
    const activo = document.activeElement, foco = activo && cab.contains(activo) && activo.dataset.buscar
      ? {col: activo.dataset.buscar, ini: activo.selectionStart, fin: activo.selectionEnd} : null;
    cab.replaceChildren();
    // Seleccionar: todos los roles (para exportar lo marcado); eliminar sigue siendo solo de administración.
    const celdaTodas = el('div', 'cc-th cc-th-nombre cc-acciones-cab cc-seleccion');
    const todas = Object.assign(el('input'), {type: 'checkbox', title: 'Seleccionar todas las visibles'});
    const visiblesIds = base().map(x => x.id);
    todas.checked = visiblesIds.length > 0 && visiblesIds.every(id => seleccionadas.has(id));
    todas.addEventListener('change', () => { visiblesIds.forEach(id => todas.checked ? seleccionadas.add(id) : seleccionadas.delete(id)); pintar(); });
    celdaTodas.append(todas);
    cab.append(celdaTodas);
    cab.append(el('div', 'cc-th cc-th-nombre cc-acciones-cab cc-col-acciones', 'Acciones'));
    for (const id of columnas) {
      const col = COLUMNAS[id], th = el('div', 'cc-th' + (col.num ? ' cc-th-num' : ''));
      th.dataset.col = id;
      const fila = el('div', 'cc-th-fila'); fila.draggable = esAdmin;
      if (esAdmin) fila.title = 'Arrastra para mover la columna (se aplica a todos los usuarios)';
      const buscar = el('input', 'cc-th-buscar'); buscar.dataset.buscar = id;
      Object.assign(buscar, {type: 'search', value: busquedas[id] || '', placeholder: 'Buscar…', ariaLabel: 'Buscar en ' + col.titulo});
      buscar.addEventListener('input', () => { if (buscar.value.trim()) busquedas[id] = buscar.value; else delete busquedas[id]; pintar(); });
      const filtrar = el('button', 'cc-th-btn' + (filtros[id] ? ' activo' : '')); filtrar.type = 'button';
      filtrar.append(icono('fa-filter')); filtrar.title = filtrar.ariaLabel = 'Filtrar ' + col.titulo;
      filtrar.addEventListener('click', e => { e.stopPropagation(); abrirFiltro(id, filtrar); });
      // Ordenar: 1.er clic de menor a mayor, 2.º de mayor a menor, 3.º quita el orden.
      const sentido = orden?.col === id ? orden.dir : 0;
      const ordenar = el('button', 'cc-th-btn' + (sentido ? ' activo' : '')); ordenar.type = 'button';
      ordenar.append(icono(sentido === 1 ? 'fa-arrow-up-short-wide' : sentido === -1 ? 'fa-arrow-down-wide-short' : 'fa-sort'));
      ordenar.title = ordenar.ariaLabel = sentido === 1 ? 'Ordenado de menor a mayor · clic: de mayor a menor'
        : sentido === -1 ? 'Ordenado de mayor a menor · clic: quitar orden' : 'Ordenar ' + col.titulo + ' de menor a mayor';
      ordenar.addEventListener('click', e => {
        e.stopPropagation();
        orden = sentido === 1 ? {col: id, dir: -1} : sentido === -1 ? null : {col: id, dir: 1};
        pintar();
      });
      fila.append(el('span', 'cc-th-nombre', col.titulo), ordenar, filtrar);
      th.append(fila, buscar, asa(id, th));
      fila.addEventListener('dragstart', e => { e.dataTransfer.setData('text/plain', id); e.dataTransfer.effectAllowed = 'move'; th.classList.add('arrastrando'); });
      th.addEventListener('dragend', () => cab.querySelectorAll('.cc-th').forEach(t => t.classList.remove('arrastrando', 'soltar-antes', 'soltar-despues')));
      th.addEventListener('dragover', e => {
        e.preventDefault();
        const r = th.getBoundingClientRect(), antes = e.clientX < r.left + r.width / 2;
        th.classList.toggle('soltar-antes', antes); th.classList.toggle('soltar-despues', !antes);
      });
      th.addEventListener('dragleave', () => th.classList.remove('soltar-antes', 'soltar-despues'));
      th.addEventListener('drop', e => {
        e.preventDefault();
        const origen = e.dataTransfer.getData('text/plain');
        if (!COLUMNAS[origen] || origen === id) return pintarEncabezado();
        const antes = th.classList.contains('soltar-antes');
        columnas = columnas.filter(c => c !== origen);
        columnas.splice(columnas.indexOf(id) + (antes ? 0 : 1), 0, origen);
        guardarOrden(); pintar();
      });
      cab.append(th);
    }
    if (foco) { const i = cab.querySelector('[data-buscar="' + foco.col + '"]'); if (i) { i.focus(); i.setSelectionRange(foco.ini, foco.fin); } }
  }

  // Filtro por columna: lista de valores de la etapa actual, como en Excel.
  function abrirFiltro(id, boton) {
    const caja = $('cc-filtro');
    if (!caja.hidden && caja.dataset.col === id) { caja.hidden = true; return; }
    const col = COLUMNAS[id], valores = [...new Set(base(id).map(col.texto))].sort((a, b) => a.localeCompare(b, 'es', {numeric: true}));
    const marcados = new Set(filtros[id] || valores);
    caja.dataset.col = id; caja.replaceChildren();
    const buscar = el('input'); Object.assign(buscar, {type: 'search', placeholder: 'Buscar en ' + col.titulo.toLowerCase()});
    const lista = el('div', 'cc-filtro-valores');
    const todos = el('label', 'cc-todos'), todosCheck = el('input'); todosCheck.type = 'checkbox'; todos.append(todosCheck, 'Seleccionar todo');
    const checks = valores.map(v => { const l = el('label'), c = el('input'); c.type = 'checkbox'; c.value = v; c.checked = marcados.has(v); l.append(c, v || '(vacío)'); return l; });
    const sincronizar = () => { const v = checks.filter(l => !l.hidden); todosCheck.checked = v.length > 0 && v.every(l => l.firstChild.checked); };
    todosCheck.addEventListener('change', () => { checks.filter(l => !l.hidden).forEach(l => { l.firstChild.checked = todosCheck.checked; }); });
    checks.forEach(l => l.firstChild.addEventListener('change', sincronizar));
    buscar.addEventListener('input', () => { const t = buscar.value.trim().toLowerCase(); checks.forEach(l => { l.hidden = t && !l.textContent.toLowerCase().includes(t); }); sincronizar(); });
    lista.append(todos, ...checks);
    if (!valores.length) lista.append(el('p', 'cc-nota', 'Sin valores en esta etapa.'));
    const limpiar = el('button', 'cc-btn', 'Limpiar'), aplicar = el('button', 'cc-btn cc-ok', 'Aplicar');
    limpiar.type = aplicar.type = 'button';
    limpiar.addEventListener('click', () => { delete filtros[id]; caja.hidden = true; pintar(); });
    aplicar.addEventListener('click', () => {
      const elegidos = checks.filter(l => l.firstChild.checked).map(l => l.firstChild.value);
      if (elegidos.length === valores.length) delete filtros[id]; else filtros[id] = elegidos;
      caja.hidden = true; pintar();
    });
    const pie = el('div', 'cc-filtro-pie'); pie.append(limpiar, aplicar);
    caja.append(buscar, lista, pie); sincronizar();
    caja.hidden = false;
    const z = escala(), r = boton.getBoundingClientRect(), alto = innerHeight / z, ancho = innerWidth / z;
    caja.style.top = Math.min(r.bottom / z + 6, alto - caja.offsetHeight - 8) + 'px';
    caja.style.left = Math.max(8, Math.min(r.left / z - 8, ancho - caja.offsetWidth - 8)) + 'px';
    buscar.focus();
  }
  document.addEventListener('click', e => { const c = $('cc-filtro'); if (!c.hidden && !c.contains(e.target)) c.hidden = true; });
  document.addEventListener('keydown', e => { if (e.key === 'Escape') $('cc-filtro').hidden = true; });

  // Solicitudes de la etapa con el buscador general y los filtros de columna (menos `excepto`).
  function base(excepto) {
    const filas = filtrar(excepto);
    if (orden && COLUMNAS[orden.col]) {
      const col = COLUMNAS[orden.col];
      filas.sort((a, b) => (col.orden ? col.orden(a) - col.orden(b)
        : String(col.texto(a)).localeCompare(String(col.texto(b)), 'es', {numeric: true, sensitivity: 'base'})) * orden.dir || b.id - a.id);
    } else if (tab === 'por_rendir') {
      const fechaDepositoOrden = s => Date.parse(s.depositado_en ? s.depositado_en + 'Z' : s.deposito_fecha || '') || 0;
      filas.sort((a, b) => fechaDepositoOrden(b) - fechaDepositoOrden(a) || b.id - a.id);
    }
    return filas;
  }
  // Buscador general: busca en todas las pestañas (no solo en la que se ve).
  const coincideBusqueda = s => {
    const texto = plano($('cc-buscar').value.trim());
    return !texto || plano([s.codigo, s.tecnico, s.documento, s.proyecto, s.formulario?.site, s.formulario?.wo].join(' ')).includes(texto);
  };
  function coincideFiltros(s, excepto) {
    return coincideBusqueda(s)
      && Object.entries(filtros).every(([id, vals]) => id === excepto || vals.includes(COLUMNAS[id].texto(s)))
      && Object.entries(busquedas).every(([id, t]) => id === excepto || plano(COLUMNAS[id].texto(s)).includes(plano(t.trim())));
  }
  function filtrar(excepto) {
    return delProyecto().filter(s => enPestana(s, tab) && (!soloPendientes || tienePendientes(s)) && coincideFiltros(s, excepto));
  }
  const excel = $('cc-excel');
  function estadoEliminar() {
    // El botón de eliminar solo aparece cuando hay solicitudes marcadas.
    if (eliminar) { eliminar.disabled = eliminando || !seleccionadas.size; eliminar.hidden = !seleccionadas.size; }
  }
  eliminar?.addEventListener('click', intentar(async () => {
    const ids = [...seleccionadas];
    if (!ids.length || eliminando) return;
    eliminando = true;
    estadoEliminar();
    try {
      if (!await confirmar(ids.length === 1 ? '¿Eliminar la solicitud seleccionada?' : '¿Eliminar las ' + ids.length + ' solicitudes seleccionadas?')) return;
      const r = await fetch(eliminar.dataset.url, {
        method: 'POST',
        headers: {'Content-Type': 'application/json', 'X-CSRF-Token': excel.dataset.csrf},
        body: JSON.stringify(ids),
      });
      if (!r.ok) throw Error('No se pudieron eliminar las solicitudes. Actualiza la lista e inténtalo de nuevo.');
      const borradas = new Set(ids);
      solicitudes = solicitudes.filter(sol => !borradas.has(sol.id));
      seleccionadas.clear();
      pintar();
    } finally {
      eliminando = false;
      estadoEliminar();
    }
  }));
  let exportando = false;
  // El botón de Excel despliega dos opciones: la pestaña actual (con filtros) o todo el historial.
  const menuExportar = $('cc-exportar-menu');
  const NOMBRE_TAB = {validacion: 'Validación', deposito: 'Depósito', transito: 'Tránsito', por_rendir: 'Por rendir', revision: 'Revisión', sustento: 'Sustentado', archivado: 'Archivado', anuladas: 'Anuladas'};
  const cerrarExportar = () => { menuExportar.hidden = true; excel.setAttribute('aria-expanded', 'false'); };
  excel.addEventListener('click', e => {
    e.stopPropagation();
    if (!menuExportar.hidden) { cerrarExportar(); return; }
    const visibles = tab === 'transito' ? transitoVisibles().length : base().length;
    const opcionPestana = menuExportar.querySelector('[data-alcance="pestana"]');
    opcionPestana.disabled = !visibles;
    const opcionSeleccion = menuExportar.querySelector('[data-alcance="seleccion"]');
    opcionSeleccion.disabled = !seleccionadas.size;
    $('cc-exportar-seleccion').textContent = seleccionadas.size ? seleccionadas.size + (seleccionadas.size === 1 ? ' solicitud marcada' : ' solicitudes marcadas') : 'Marca solicitudes con la casilla';
    $('cc-exportar-pestana').textContent = NOMBRE_TAB[tab] + ' · ' + visibles + (visibles === 1 ? ' solicitud' : ' solicitudes');
    const todas = tab === 'transito' ? transito.length : delProyecto().length;
    $('cc-exportar-todo').textContent = (tab === 'transito' ? 'Todo Tránsito' : 'Todas las pestañas') + (selectorProyecto.value ? ' · ' + selectorProyecto.value : '') + ' · ' + todas + (todas === 1 ? ' solicitud' : ' solicitudes');
    menuExportar.hidden = false; excel.setAttribute('aria-expanded', 'true');
    menuExportar.querySelector('button:not(:disabled)')?.focus();
  });
  document.addEventListener('click', e => { if (!menuExportar.hidden && !menuExportar.contains(e.target)) cerrarExportar(); });
  document.addEventListener('keydown', e => { if (e.key === 'Escape' && !menuExportar.hidden) { cerrarExportar(); excel.focus(); } });
  menuExportar.querySelectorAll('.cc-exportar-opcion').forEach(opcion => opcion.addEventListener('click', () => {
    const alcance = opcion.dataset.alcance, todo = alcance === 'todo';
    cerrarExportar();
    if (tab === 'transito') {
      if (alcance === 'seleccion') return exportarTransito([...seleccionadas], 'Caja-Chica-Transito-seleccionadas.xlsx');
      const filas = todo ? transito : transitoVisibles();
      return exportarTransito(filas.map(c => c.key), todo ? 'Caja-Chica-Transito.xlsx' : 'Caja-Chica-Transito-' + selectorProyecto.value + '.xlsx');
    }
    if (alcance === 'seleccion') return exportar([...seleccionadas], 'Caja-Chica-seleccionadas.xlsx');
    exportar(todo ? delProyecto().map(s => s.id) : base().map(s => s.id),
      todo ? 'Caja-Chica-historial.xlsx' : 'Caja-Chica-' + NOMBRE_TAB[tab].replace(/\s+/g, '-') + '.xlsx');
  }));
  async function exportarTransito(claves, nombre) {
    if (exportando || !claves.length) return;
    const carga = $('cc-exportar-carga'), estado = $('cc-exportar-estado');
    exportando = excel.disabled = true;
    excel.setAttribute('aria-busy', 'true');
    carga.hidden = false;
    estado.textContent = 'Preparando el Excel de ' + claves.length + (claves.length === 1 ? ' caso…' : ' casos…');
    try {
      const respuesta = await fetch('/api/caja-chica/transito/exportar', {
        method: 'POST', headers: {'Content-Type': 'application/json', 'X-CSRF-Token': excel.dataset.csrf},
        body: JSON.stringify(claves),
      });
      if (!respuesta.ok || !respuesta.headers.get('Content-Type')?.includes('spreadsheetml')) throw Error('No se pudo exportar.');
      estado.textContent = 'Descargando el archivo…';
      const url = URL.createObjectURL(await respuesta.blob());
      const descarga = el('a'); descarga.href = url; descarga.download = nombre; descarga.click();
      setTimeout(() => URL.revokeObjectURL(url), 10000);
    } catch { window.nucleusToast('No se pudo descargar el Excel. Inténtalo de nuevo.', {error: true}); }
    finally { carga.hidden = true; estado.textContent = ''; excel.removeAttribute('aria-busy'); exportando = false; excel.disabled = !solicitudes.length; }
  }
  async function exportar(ids, nombre) {
    if (exportando || !ids.length) return;
    const carga = $('cc-exportar-carga'), estado = $('cc-exportar-estado');
    exportando = excel.disabled = true;
    excel.setAttribute('aria-busy', 'true');
    carga.hidden = false;
    estado.textContent = 'Preparando el Excel de ' + ids.length + (ids.length === 1 ? ' solicitud…' : ' solicitudes…');
    try {
      const respuesta = await fetch(excel.dataset.url, {
        method: 'POST',
        headers: {'Content-Type': 'application/json', 'X-CSRF-Token': excel.dataset.csrf},
        body: JSON.stringify(ids),
      });
      if (!respuesta.ok || !respuesta.headers.get('Content-Type')?.includes('spreadsheetml')) {
        throw Error('La respuesta no contiene un archivo Excel.');
      }
      estado.textContent = 'Descargando el archivo…';
      const url = URL.createObjectURL(await respuesta.blob());
      const descarga = el('a');
      descarga.href = url;
      descarga.download = nombre;
      descarga.click();
      setTimeout(() => URL.revokeObjectURL(url), 10000);
      window.nucleusToast?.('Descarga del Excel iniciada.');
    } catch {
      window.nucleusToast('No se pudo descargar el Excel. Inténtalo de nuevo.', {error: true});
    } finally {
      carga.hidden = true;
      estado.textContent = '';
      excel.removeAttribute('aria-busy');
      exportando = false;
      excel.disabled = !solicitudes.length;
    }
  }
  const CLIENTES_TRANSITO = {CLARO: 'Claro', ENTEL: 'Entel', INTEGRATEL: 'Integratel', PEXT: 'PEXT'};
  const TRANSITO_COLUMNAS = {
    cotizacion: {titulo: 'N.° cotización', ancho: 'minmax(145px, 1fr)', texto: c => c['N° COTIZACION'] || c.key,
      celda: c => el('a', 'cc-codigo-link', c['N° COTIZACION'] || c.key)},
    cliente: {titulo: 'Cliente', ancho: 'minmax(100px, .8fr)', texto: c => CLIENTES_TRANSITO[c.familia] || c.CLIENTE || '-',
      celda: c => { const n = CLIENTES_TRANSITO[c.familia]; return el('span', n ? 'project-badge project-badge--' + String(c.familia || '').toLowerCase() : null, n || c.CLIENTE || '-'); }},
    site: {titulo: 'Site', ancho: 'minmax(150px, 1.2fr)', texto: c => c['NOMBRE SITE'] || '—'},
    wo: {titulo: 'N.° Ticket', ancho: 'minmax(145px, 1fr)', texto: c => c['NUMERO WO'] || '—'},
    supervisor: {titulo: 'Supervisor', ancho: 'minmax(160px, 1.2fr)', texto: c => c['SUPERVISOR'] || '—'},
    motivo: {titulo: 'Descripción', ancho: 'minmax(260px, 2fr)', texto: c => c['MOTIVO'] || c.OBJETIVO || '—',
      celda: c => { const s = el('span', 'cc-justificacion-celda', c['MOTIVO'] || c.OBJETIVO || '—'); s.title = c['MOTIVO'] || c.OBJETIVO || ''; return s; }},
    total: {titulo: 'Sub total + FEE', ancho: 'minmax(120px, .85fr)', num: true, orden: c => Number(c.monto) || 0,
      texto: c => dinero(c.monto), celda: c => el('strong', 'cc-num', dinero(c.monto))},
    pagado: {titulo: 'Monto pagado', ancho: 'minmax(130px, .85fr)', num: true,
      orden: c => Number(c['MONTO PAGADO'] || c['MONTO TRANSITO'] || 0) || 0,
      texto: c => dinero(c['MONTO PAGADO'] || c['MONTO TRANSITO'] || 0),
      celda: c => el('span', 'cc-num', dinero(c['MONTO PAGADO'] || c['MONTO TRANSITO'] || 0))},
  };
  const ORDEN_TRANSITO = Object.keys(TRANSITO_COLUMNAS);
  let filtrosTransito = {}, busquedasTransito = {}, ordenTransito = null;
  function coincideTransito(c, excepto) {
    const q = plano($('cc-buscar')?.value.trim() || '');
    if (q && !plano([c['N° COTIZACION'], c.key, c.CLIENTE, c['NOMBRE SITE'], c['NUMERO WO'], c['MOTIVO'], c.OBJETIVO, c.SUPERVISOR].join(' ')).includes(q)) return false;
    if (!Object.entries(filtrosTransito).every(([id, vals]) => id === excepto || vals.includes(TRANSITO_COLUMNAS[id].texto(c)))) return false;
    if (!Object.entries(busquedasTransito).every(([id, t]) => id === excepto || plano(TRANSITO_COLUMNAS[id].texto(c)).includes(plano(t.trim())))) return false;
    return true;
  }
  const transitoVisibles = (excepto) => {
    let filas = transito.filter(c => (!selectorProyecto.value || c.familia === selectorProyecto.value) && coincideTransito(c, excepto));
    const col = ordenTransito && TRANSITO_COLUMNAS[ordenTransito.col];
    if (col) {
      const valor = col.orden || (c => col.texto(c));
      filas.sort((a, b) => {
        const x = valor(a), y = valor(b);
        const cmp = typeof x === 'number' && typeof y === 'number' ? x - y
          : String(x).localeCompare(String(y), 'es', {numeric: true, sensitivity: 'base'});
        return cmp * ordenTransito.dir;
      });
    }
    return filas;
  };
  function abrirFiltroTransito(id, boton) {
    const caja = $('cc-filtro');
    if (!caja.hidden && caja.dataset.col === id) { caja.hidden = true; return; }
    const col = TRANSITO_COLUMNAS[id];
    const valores = [...new Set(transitoVisibles(id).map(col.texto))].sort((a, b) => String(a).localeCompare(String(b), 'es', {numeric: true}));
    const marcados = new Set(filtrosTransito[id] || valores);
    const buscar = Object.assign(el('input'), {type: 'search', placeholder: 'Buscar valor', value: ''});
    const lista = el('div', 'cc-filtro-valores');
    const opciones = valores.map(valor => {
      const etiqueta = el('label', 'cc-filtro-opcion');
      const check = Object.assign(el('input'), {type: 'checkbox', checked: marcados.has(valor)});
      check.value = valor;
      etiqueta.append(check, ' ', String(valor));
      lista.append(etiqueta);
      return {valor, etiqueta, check};
    });
    buscar.addEventListener('input', () => {
      const q = plano(buscar.value.trim());
      opciones.forEach(o => { o.etiqueta.hidden = !!q && !plano(String(o.valor)).includes(q); });
    });
    const pie = el('div', 'cc-filtro-pie');
    const limpiar = el('button', '', 'Limpiar'); limpiar.type = 'button';
    limpiar.addEventListener('click', () => { delete filtrosTransito[id]; caja.hidden = true; pintar(); });
    const aplicar = el('button', '', 'Aplicar'); aplicar.type = 'button';
    aplicar.addEventListener('click', () => {
      const elegidos = opciones.filter(o => o.check.checked).map(o => o.valor);
      if (!elegidos.length) filtrosTransito[id] = new Set();
      else if (elegidos.length === valores.length) delete filtrosTransito[id];
      else filtrosTransito[id] = new Set(elegidos);
      caja.hidden = true; pintar();
    });
    pie.append(limpiar, aplicar);
    caja.replaceChildren(buscar, lista, pie);
    caja.dataset.col = id; caja.hidden = false;
    const rect = boton.getBoundingClientRect();
    caja.style.left = Math.max(8, Math.min(rect.left, window.innerWidth - caja.offsetWidth - 8)) + 'px';
    caja.style.top = Math.max(8, Math.min(rect.bottom + 4, window.innerHeight - caja.offsetHeight - 8)) + 'px';
    buscar.focus();
  }
  async function cargarTransito() {
    try {
      const r = await fetch('/api/caja-chica/transito'); const j = await r.json().catch(() => ({}));
      if (r.ok) transito = Array.isArray(j.transito) ? j.transito : [];
    } catch (_) {}
  }
  async function derivarTransito(c, destino) {
    const nombre = c['N° COTIZACION'] || c.key;
    const esProveedor = destino === 'proveedor';
    const titulo = esProveedor ? 'Derivar a Proveedor' : 'Derivar a Compras';
    const modulo = esProveedor ? 'Proveedor' : 'Compras';
    const ok = window.nucleusConfirm
      ? await window.nucleusConfirm('La cotización ' + nombre + ' pasará al módulo ' + modulo + '.', titulo, {okText: 'Derivar', circular: true})
      : confirm('¿' + titulo + '?');
    if (!ok) return;
    const r = esProveedor
      ? await fetch('/api/caja-chica/transito/' + encodeURIComponent(c.key) + '/derivar', {method: 'POST'})
      : await fetch('/api/cot-new/mover-compras', {method: 'POST', headers: {'Content-Type': 'application/json'},
          body: JSON.stringify({key: c.key, activo: true})});
    const j = await r.json().catch(() => ({}));
    if (!r.ok) throw Error(j.error || 'No se pudo derivar.');
    avisar(nombre + ' pasó al módulo ' + modulo + '.');
    await cargarTransito(); pintar();
  }
  async function anularTransito(c) {
    const nombre = c['N° COTIZACION'] || c.key;
    const motivo = await pedirMotivo({
      titulo: 'Anular cotización', subtitulo: nombre + ' · ' + (c['NOMBRE SITE'] || ''),
      datos: [['Cliente', CLIENTES_TRANSITO[c.familia] || c.CLIENTE || '-'], ['Total', dinero(c.monto)]],
      sugerencias: SUGERENCIAS.anular, ayuda: 'La cotización pasará a Anuladas.', okText: 'Anular', iconoNombre: 'fa-ban',
    });
    if (motivo === null) return;
    const r = await fetch('/api/cotizacion/accion', {method: 'POST', headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({key: c.key, accion: 'cancelar', motivo})});
    const j = await r.json().catch(() => ({}));
    if (!r.ok) throw Error(j.error || 'No se pudo anular.');
    avisar(nombre + ' fue anulada.');
    await cargarTransito(); pintar();
  }
  function accionesTransito(c) {
    return [
      {titulo: 'Derivar a Proveedor', clase: 'cn-verde', icono: 'fa-file-invoice', disponible: true,
        fn: () => derivarTransito(c, 'proveedor')},
      {titulo: 'Derivar a Compras', clase: 'cn-azul', icono: 'fa-cart-shopping', disponible: true,
        fn: () => derivarTransito(c, 'compras')},
      {titulo: 'Anular', clase: 'cn-rojo', icono: 'fa-ban', disponible: true,
        fn: () => anularTransito(c)},
    ];
  }
  function pintarTransito() {
    const tabla = $('cc-tabla');
    const visibles = transitoVisibles();
    const medidas = ORDEN_TRANSITO.map(id => TRANSITO_COLUMNAS[id].ancho);
    const minimo = ORDEN_TRANSITO.reduce((s, id) => s + parseInt(TRANSITO_COLUMNAS[id].ancho.slice(7), 10), 0)
      + 12 * ORDEN_TRANSITO.length + anchoAcciones() + 52;
    tabla.style.setProperty('--cc-cols', ['40px', anchoAcciones() + 'px', ...medidas].join(' '));
    tabla.style.setProperty('--cc-min', Math.max(1000, minimo) + 'px');
    const cab = $('cc-encabezado');
    const activo = document.activeElement;
    const foco = activo && cab.contains(activo) && activo.dataset.buscar
      ? {col: activo.dataset.buscar, ini: activo.selectionStart, fin: activo.selectionEnd} : null;
    cab.replaceChildren();
    const celdaTodas = el('div', 'cc-th cc-th-nombre cc-acciones-cab cc-seleccion');
    const todas = Object.assign(el('input'), {type: 'checkbox', title: 'Seleccionar todas las visibles'});
    const clavesVisibles = visibles.map(c => c.key);
    todas.checked = clavesVisibles.length > 0 && clavesVisibles.every(k => seleccionadas.has(k));
    todas.addEventListener('change', () => { clavesVisibles.forEach(k => todas.checked ? seleccionadas.add(k) : seleccionadas.delete(k)); pintar(); });
    celdaTodas.append(todas);
    cab.append(celdaTodas);
    cab.append(el('div', 'cc-th cc-th-nombre cc-acciones-cab cc-col-acciones', 'Acciones'));
    for (const id of ORDEN_TRANSITO) {
      const col = TRANSITO_COLUMNAS[id], th = el('div', 'cc-th' + (col.num ? ' cc-th-num' : ''));
      const fila = el('div', 'cc-th-fila');
      const sentido = ordenTransito?.col === id ? ordenTransito.dir : 0;
      const ordenar = el('button', 'cc-th-btn' + (sentido ? ' activo' : '')); ordenar.type = 'button';
      ordenar.append(icono(sentido === 1 ? 'fa-arrow-up-short-wide' : sentido === -1 ? 'fa-arrow-down-wide-short' : 'fa-sort'));
      ordenar.title = sentido === 1 ? 'De menor a mayor · clic: de mayor a menor' : sentido === -1 ? 'De mayor a menor · clic: quitar orden' : 'Ordenar de menor a mayor';
      ordenar.addEventListener('click', e => { e.stopPropagation(); ordenTransito = sentido === 1 ? {col: id, dir: -1} : sentido === -1 ? null : {col: id, dir: 1}; pintar(); });
      const filtrar = el('button', 'cc-th-btn' + (filtrosTransito[id] ? ' activo' : '')); filtrar.type = 'button';
      filtrar.append(icono('fa-filter')); filtrar.title = 'Filtrar ' + col.titulo;
      filtrar.addEventListener('click', e => { e.stopPropagation(); abrirFiltroTransito(id, filtrar); });
      fila.append(el('span', 'cc-th-nombre', col.titulo), ordenar, filtrar);
      const buscar = el('input', 'cc-th-buscar'); buscar.dataset.buscar = id;
      Object.assign(buscar, {type: 'search', value: busquedasTransito[id] || '', placeholder: 'Buscar…'});
      buscar.setAttribute('aria-label', 'Buscar en ' + col.titulo);
      buscar.addEventListener('input', () => { if (buscar.value.trim()) busquedasTransito[id] = buscar.value; else delete busquedasTransito[id]; pintar(); });
      th.append(fila, buscar);
      cab.append(th);
    }
    if (foco) {
      const i = cab.querySelector('[data-buscar="' + foco.col + '"]');
      if (i) { i.focus(); i.setSelectionRange(foco.ini, foco.fin); }
    }
    const lista = $('cc-lista'); lista.replaceChildren();
    const clavesSet = new Set(clavesVisibles);
    for (const k of seleccionadas) if (!clavesSet.has(k)) seleccionadas.delete(k);
    excel.disabled = exportando || !visibles.length;
    if (!visibles.length) {
      lista.append(el('p', 'cc-vacio', transito.length ? 'Ningún caso coincide con los filtros.' : 'No hay casos en Tránsito pendientes de derivar a Proveedor.'));
      return;
    }
    for (const c of visibles) {
      const fila = el('div', 'cc-card cc-resumen cc-fila-solicitud');
      const celda = el('span', 'cc-seleccion');
      const check = Object.assign(el('input'), {type: 'checkbox', checked: seleccionadas.has(c.key)});
      check.setAttribute('aria-label', 'Seleccionar ' + (c['N° COTIZACION'] || c.key));
      check.addEventListener('change', () => { if (check.checked) seleccionadas.add(c.key); else seleccionadas.delete(c.key); pintar(); });
      celda.append(check); fila.append(celda);
      const controles = el('span', 'cc-acciones-rapidas cc-col-acciones');
      controles.append(botonMenu(c, 'Acciones', 'cn-neutro', 'fa-gear', accionesTransito(c)));
      fila.append(controles);
      for (const id of ORDEN_TRANSITO) {
        const col = TRANSITO_COLUMNAS[id];
        fila.append(col.celda ? col.celda(c) : el('span', col.num ? 'cc-num' : null, col.texto(c)));
      }
      lista.append(fila);
    }
  }
  function pintar() {
    pintarProyecto();
    document.querySelectorAll('.cc-tab').forEach(b => { b.classList.toggle('activa', b.dataset.tab === tab); b.setAttribute('aria-selected', b.dataset.tab === tab); });
    // Cada pestaña cuenta y suma solo lo que coincide con buscador, filtros y pendientes.
    const filtradas = delProyecto().filter(s => coincideFiltros(s) && (!soloPendientes || tienePendientes(s)));
    if (botonPendientes) {
      botonPendientes.setAttribute('aria-pressed', soloPendientes);
      botonPendientes.querySelector('.cc-cuenta').textContent = filtradas.filter(s => enPestana(s, tab) && tienePendientes(s)).length;
    }
    document.querySelectorAll('[data-cuenta]').forEach(c => {
      if (c.dataset.cuenta === 'transito') { c.textContent = transitoVisibles().length; return; }
      c.textContent = filtradas.filter(s => enPestana(s, c.dataset.cuenta)).length;
    });
    // Plata acumulada de cada etapa: suma del total solicitado de sus solicitudes.
    document.querySelectorAll('[data-plata]').forEach(p => {
      const suma = p.dataset.plata === 'transito'
        ? transitoVisibles().reduce((t, c) => t + Number(c.monto || 0), 0)
        : filtradas.filter(s => enPestana(s, p.dataset.plata)).reduce((t, s) => t + Number(importeEtapa(s, p.dataset.plata)), 0);
      p.textContent = 'S/ ' + suma.toLocaleString('es-PE', {minimumFractionDigits: suma >= 1000 || !suma ? 0 : 2, maximumFractionDigits: suma >= 1000 ? 0 : 2});
      p.classList.toggle('cc-plata-cero', suma === 0);
      p.title = 'Total acumulado: ' + dinero(suma);
    });
    if (tab === 'transito') { pintarTransito(); return; }
    pintarEncabezado();
    const lista = $('cc-lista'); lista.replaceChildren();
    const visibles = base();
    const idsVisibles = new Set(visibles.map(sol => sol.id));
    for (const id of seleccionadas) if (!idsVisibles.has(id)) seleccionadas.delete(id);
    estadoEliminar();
    excel.disabled = exportando || !solicitudes.length;
    if (!visibles.length) {
      const hayFiltros = soloPendientes || ocultarAntiguos || Object.keys(filtros).length || Object.keys(busquedas).length || $('cc-buscar').value.trim();
      lista.append(el('p', 'cc-vacio', hayFiltros && solicitudes.some(s => enPestana(s, tab)) ? 'Ninguna solicitud coincide con los filtros.' : 'No hay solicitudes en esta etapa.'));
      return;
    }
    for (const sol of visibles) {
      const s = el('div', 'cc-card cc-resumen cc-fila-solicitud' + (sol.items.some(i => /refact/i.test(i.tipo_presupuesto || '')) ? ' cc-fila-refacturable' : ''));
      {
        const celda = el('span', 'cc-seleccion');
        const check = Object.assign(el('input'), {type: 'checkbox', checked: seleccionadas.has(sol.id)});
        check.setAttribute('aria-label', 'Seleccionar ' + sol.codigo);
        check.addEventListener('change', () => {
          if (check.checked) seleccionadas.add(sol.id);
          else seleccionadas.delete(sol.id);
          estadoEliminar();
        });
        celda.append(check);
        s.append(celda);
      }
      const controles = accionesRapidas(sol);
      controles.classList.add('cc-col-acciones');
      s.append(controles);
      for (const id of columnas) { const col = COLUMNAS[id]; s.append(col.celda ? col.celda(sol) : el('span', col.clase || null, col.texto(sol))); }
      lista.append(s);
    }
  }
  async function cargar() {
    const r = await fetch('/api/caja-chica/solicitudes'); const j = await r.json().catch(() => ({}));
    if (!r.ok) { $('cc-lista').replaceChildren(el('p', 'cc-alerta', j.error || 'No se pudo cargar Caja Chica.')); return; }
    solicitudes = j.solicitudes; modoRegularizacion = !!j.regularizacion; actualizarRegularizacion();
    await cargarTransito();
    pintar();
    // Enlace directo (p. ej. desde Cot_New): #solicitud-<id> abre su detalle.
    const pedida = /^#solicitud-(\d+)$/.exec(location.hash);
    const sol = pedida && solicitudes.find(s => String(s.id) === pedida[1]);
    if (sol) verDetalle(sol);
  }
  // ── Oficina: solicitar y rendir desde PC ──
  function campoOficina(titulo, control) {
    const lab = el('label', 'cc-ofi-campo');
    lab.append(el('span', null, titulo), control);
    return lab;
  }
  function entradaOficina(tipo, valor = '', placeholder = '') {
    const input = el('input');
    input.type = tipo; input.value = valor || '';
    if (placeholder) input.placeholder = placeholder;
    return input;
  }
  function cabeceraOficina(titulo, subtitulo, iconoNombre, color, alCerrar) {
    const cab = el('header', 'cc-motivo-cabeza');
    const marca = el('span', 'cc-motivo-icono');
    marca.style.background = 'color-mix(in srgb, ' + color + ' 16%, transparent)';
    marca.style.color = color;
    marca.append(icono(iconoNombre));
    const textos = el('div');
    textos.append(el('h3', null, titulo), el('p', null, subtitulo));
    cab.append(marca, textos);
    if (alCerrar) {
      const cerrar = el('button', 'cc-ofi-cerrar');
      cerrar.type = 'button'; cerrar.title = 'Cerrar'; cerrar.setAttribute('aria-label', 'Cerrar');
      cerrar.append(icono('fa-xmark'));
      cerrar.addEventListener('click', alCerrar);
      cab.append(cerrar);
    }
    return cab;
  }

  function archivoOficina(titulo, ayuda) {
    const caja = el('label', 'cc-ofi-archivo');
    const input = el('input');
    input.type = 'file'; input.accept = 'image/*'; input.multiple = true;
    const marca = el('span', 'cc-ofi-archivo-icono'); marca.append(icono('fa-cloud-arrow-up'));
    const textos = el('span', 'cc-ofi-archivo-textos');
    const nombre = el('strong', null, titulo);
    const detalle = el('small', null, ayuda);
    textos.append(nombre, detalle);
    caja.append(input, marca, textos);
    input.addEventListener('change', () => {
      const archivos = [...input.files];
      detalle.textContent = !archivos.length ? ayuda
        : archivos.length === 1 ? archivos[0].name : archivos.length + ' imágenes seleccionadas';
      caja.classList.toggle('con-archivo', archivos.length > 0);
    });
    return {caja, input};
  }

  function abrirSolicitudOficina() {
    if (!OFICINA.activa) return;
    const dlg = el('dialog', 'cc-motivo cc-oficina-dialogo');
    const form = el('form', 'cc-ofi-form'); form.noValidate = true;
    form.append(cabeceraOficina('Nueva solicitud de oficina',
      'Completa los datos de la solicitud.', 'fa-plus', '#2a78d6', () => dlg.close()));
    const destino = el('select');
    [['mi', 'Para mí (oficina)'], ['tecnico', 'Para un técnico'], ['usuario', 'Para otro usuario']]
      .forEach(([valor, texto]) => destino.add(new Option(texto, valor)));
    destino.hidden = true;
    const destinoBloque = el('div', 'cc-ofi-destino-bloque');
    const switchEtiqueta = el('label', 'cc-ofi-switch');
    const switchInput = el('input'); switchInput.type = 'checkbox'; switchInput.checked = true;
    switchInput.setAttribute('role', 'switch');
    const switchPista = el('span', 'cc-ofi-switch-pista');
    switchPista.append(el('span', 'cc-ofi-switch-bola'));
    const switchTextos = el('span', 'cc-ofi-switch-textos');
    const switchTitulo = el('strong', null, 'Para mí');
    switchTextos.append(switchTitulo);
    switchEtiqueta.append(switchInput, switchPista, switchTextos);
    let tipoOtra = 'tecnico';
    const tipoPersona = el('div', 'cc-ofi-tipo-persona');
    const btnTecnico = el('button', 'cc-ofi-tipo-btn activo', 'Técnico'); btnTecnico.type = 'button';
    const btnUsuario = el('button', 'cc-ofi-tipo-btn', 'Usuario'); btnUsuario.type = 'button';
    tipoPersona.append(btnTecnico, btnUsuario);
    destinoBloque.append(switchEtiqueta, tipoPersona);
    const filaDestino = el('div', 'cc-ofi-destino-fila');
    filaDestino.append(destinoBloque);
    // Técnico de campo: búsqueda por DNI o nombre en Dataper.
    let tecnicoElegido = null;
    const cajaTecnico = el('div', 'cc-ofi-campo');
    const buscador = el('div', 'cc-ofi-buscar');
    const inputTecnico = entradaOficina('text', '', 'Busca por DNI o nombre del técnico');
    inputTecnico.autocomplete = 'off';
    const sugerencias = el('div', 'cc-ofi-sugerencias'); sugerencias.hidden = true;
    buscador.append(inputTecnico, sugerencias);
    cajaTecnico.append(el('span', null, 'Técnico'), buscador);
    let temporizadorTecnico;
    const buscarTecnicos = async q => {
      try {
        const r = await fetch('/api/caja-chica/oficina/tecnicos?q=' + encodeURIComponent(q));
        const j = await r.json().catch(() => ({}));
        sugerencias.replaceChildren();
        if (!r.ok) throw Error(j.error || 'No se pudo buscar técnicos.');
        if (!(j.tecnicos || []).length) {
          sugerencias.append(el('p', 'cc-ofi-sugerencia-vacia', 'Sin resultados. Escribe más letras o el DNI.'));
        } else {
          (j.tecnicos || []).forEach(t => {
            const boton = el('button', 'cc-ofi-sugerencia'); boton.type = 'button';
            boton.append(el('strong', null, t.nombre),
              el('small', null, [t.documento, NOMBRES_PROYECTO[t.proyecto] || t.proyecto].filter(Boolean).join(' · ')));
            boton.addEventListener('click', () => {
              tecnicoElegido = t;
              inputTecnico.value = t.nombre + ' · ' + t.documento;
              sugerencias.hidden = true;
            });
            sugerencias.append(boton);
          });
        }
        sugerencias.hidden = false;
      } catch (err) {
        sugerencias.replaceChildren(el('p', 'cc-ofi-sugerencia-vacia', err.message));
        sugerencias.hidden = false;
      }
    };
    inputTecnico.addEventListener('input', () => {
      tecnicoElegido = null;
      clearTimeout(temporizadorTecnico);
      const q = inputTecnico.value.trim();
      if (q.length < 2) { sugerencias.hidden = true; sugerencias.replaceChildren(); return; }
      temporizadorTecnico = setTimeout(() => buscarTecnicos(q), 250);
    });
    inputTecnico.addEventListener('blur', () => setTimeout(() => { sugerencias.hidden = true; }, 180));
    // Otro usuario de Nucleus con acceso a Caja Chica.
    const cajaUsuario = el('div', 'cc-ofi-campo');
    const selUsuario = el('select');
    selUsuario.add(new Option('Selecciona un usuario', ''));
    let usuariosListos = false;
    const cargarUsuarios = async () => {
      if (usuariosListos) return;
      try {
        const r = await fetch('/api/caja-chica/oficina/usuarios');
        const j = await r.json().catch(() => ({}));
        if (!r.ok) throw Error(j.error || 'No se pudieron cargar los usuarios.');
        (j.usuarios || []).forEach(u => selUsuario.add(new Option(u.nombre + ' (' + u.username + ')', u.id)));
        usuariosListos = true;
      } catch (err) {
        selUsuario.replaceChildren(new Option(err.message, ''));
      }
    };
    cajaUsuario.append(el('span', null, 'Usuario'), selUsuario);
    const actualizarDestino = () => {
      const paraMi = switchInput.checked;
      destino.value = paraMi ? 'mi' : tipoOtra;
      const tipo = destino.value;
      switchTitulo.textContent = paraMi ? 'Para mí' : 'Otra persona';
      tipoPersona.hidden = paraMi;
      btnTecnico.classList.toggle('activo', tipoOtra === 'tecnico');
      btnUsuario.classList.toggle('activo', tipoOtra === 'usuario');
      cajaTecnico.hidden = tipo !== 'tecnico';
      cajaUsuario.hidden = tipo !== 'usuario';
      if (tipo === 'tecnico') setTimeout(() => { if (!cajaTecnico.hidden) inputTecnico.focus(); }, 0);
      if (tipo === 'usuario') cargarUsuarios();
    };
    form.append(filaDestino, cajaTecnico, cajaUsuario);
    switchInput.addEventListener('change', actualizarDestino);
    btnTecnico.addEventListener('click', () => { tipoOtra = 'tecnico'; actualizarDestino(); });
    btnUsuario.addEventListener('click', () => { tipoOtra = 'usuario'; actualizarDestino(); });
    actualizarDestino();
    const grid = el('div', 'cc-ofi-grid2');
    const proyecto = el('select');
    (OFICINA.proyectos || ['CAJA CHICA', 'COMPRAS']).forEach(p => proyecto.add(new Option(NOMBRES_PROYECTO[p] || p, p)));
    const banco = el('select'); banco.add(new Option('Selecciona un banco', ''));
    (configuracion.bancos || []).forEach(b => banco.add(new Option(b, b)));
    const cuenta = entradaOficina('text', '', '13-14 dígitos o CCI 20');
    const titular = entradaOficina('text', OFICINA.nombre || '', 'Titular de la cuenta');
    const billetera = el('select'); ['No aplica', 'Yape', 'Plin'].forEach(x => billetera.add(new Option(x, x)));
    const numeroBilletera = entradaOficina('text', '', '9 dígitos'); numeroBilletera.hidden = true;
    billetera.addEventListener('change', () => { numeroBilletera.hidden = billetera.value === 'No aplica'; });
    grid.append(campoOficina('Proyecto', proyecto), campoOficina('Banco', banco),
      campoOficina('Cuenta / CCI', cuenta), campoOficina('Titular', titular),
      campoOficina('Billetera', billetera), campoOficina('Número Yape / Plin', numeroBilletera));
    const camposProyecto = el('div', 'cc-ofi-grid2');
    const site = entradaOficina('text', '', 'Nombre del site (opcional)');
    const wo = entradaOficina('text', '', 'CM-AAAAMMDD-NNNNNNNN (opcional)');
    const responsable = el('select');
    camposProyecto.append(campoOficina('Site', site), campoOficina('Número CM / PM / PLM', wo),
      campoOficina('Responsable de validación', responsable));
    const sinSite = () => ['CAJA CHICA', 'COMPRAS'].includes(proyecto.value);
    const actualizarCamposProyecto = () => {
      camposProyecto.hidden = sinSite();
      responsable.replaceChildren(new Option('Sin responsable', ''));
      Object.entries((OFICINA.responsables || {})[proyecto.value] || {})
        .forEach(([id, nombre]) => responsable.add(new Option(nombre, id)));
    };
    const motivo = el('textarea'); Object.assign(motivo, {rows: 2, maxLength: 500, placeholder: '¿Qué necesitas solicitar y para qué?'});
    form.append(grid, camposProyecto, campoOficina('Justificación', motivo));
    const seccion = el('section', 'cc-ofi-seccion');
    seccion.append(el('h4', null, 'Conceptos'), el('p', 'cc-nota', 'Marca uno o más conceptos y escribe su monto.'));
    const lista = el('div', 'cc-ofi-items'); seccion.append(lista);
    const total = el('strong', 'cc-ofi-total', 'S/ 0.00');
    const lineaTotal = el('div', 'cc-ofi-total-linea'); lineaTotal.append(el('span', null, 'Total solicitado'), total); seccion.append(lineaTotal);
    form.append(seccion);
    const totalizar = () => {
      const suma = [...lista.querySelectorAll('.cc-ofi-concepto')].reduce((t, fila) => {
        const check = fila.querySelector('input[type="checkbox"]');
        const monto = fila.querySelector('input[type="text"]');
        return t + (check.checked ? (Number(String(monto.value).replace(',', '.')) || 0) : 0);
      }, 0);
      total.textContent = dinero(suma);
    };
    const pintarConceptos = () => {
      const disponibles = (configuracion.catalogo || []).filter(c => c.proyectos && c.proyectos[proyecto.value]);
      lista.replaceChildren();
      disponibles.forEach(c => {
        const fila = el('div', 'cc-ofi-concepto'); fila.dataset.concepto = c.nombre;
        const check = el('input'); check.type = 'checkbox';
        const nombre = el('span', 'cc-ofi-concepto-nombre');
        nombre.append(el('strong', null, c.nombre), el('small', null, c.descripcion || ''));
        const monto = entradaOficina('text', '', 'Monto S/');
        monto.inputMode = 'decimal'; monto.disabled = true;
        check.addEventListener('change', () => { monto.disabled = !check.checked; if (check.checked) monto.focus(); totalizar(); });
        monto.addEventListener('input', totalizar);
        fila.append(check, nombre, monto);
        lista.append(fila);
      });
      totalizar();
    };
    proyecto.addEventListener('change', () => { actualizarCamposProyecto(); pintarConceptos(); });
    actualizarCamposProyecto();
    pintarConceptos();
    const error = el('p', 'cc-alerta'); error.hidden = true; error.setAttribute('role', 'alert');
    const pie = el('nav', 'cc-motivo-pie');
    const cancelar = el('button', 'cc-motivo-cancelar', 'Cancelar'); cancelar.type = 'button';
    const enviar = el('button', 'cc-motivo-ok cc-ofi-enviar-solicitud', 'Enviar solicitud'); enviar.type = 'submit';
    enviar.prepend(icono('fa-paper-plane'));
    pie.append(cancelar, enviar); form.append(error, pie); dlg.append(form);
    cancelar.addEventListener('click', () => dlg.close());
    dlg.addEventListener('close', () => dlg.remove());
    form.addEventListener('submit', async e => {
      e.preventDefault(); error.hidden = true; enviar.disabled = true;
      try {
        if (destino.value === 'tecnico' && !tecnicoElegido) throw Error('Selecciona un técnico activo de la lista.');
        if (destino.value === 'usuario' && !selUsuario.value) throw Error('Selecciona otro usuario de Nucleus.');
        const items = [];
        for (const fila of lista.querySelectorAll('.cc-ofi-concepto')) {
          const check = fila.querySelector('input[type="checkbox"]');
          if (!check.checked) continue;
          const monto = fila.querySelector('input[type="text"]').value.trim();
          if (!monto || !(Number(monto.replace(',', '.')) > 0)) throw Error('Escribe el monto de ' + fila.dataset.concepto + '.');
          items.push({tipo_gasto: fila.dataset.concepto, monto});
        }
        if (!items.length) throw Error('Marca al menos un concepto y escribe su monto.');
        if (!motivo.value.trim()) throw Error('Escribe la justificación de la solicitud.');
        if (!banco.value) throw Error('Selecciona el banco.');
        if (!cuenta.value.trim()) throw Error('Escribe la cuenta o CCI.');
        if (billetera.value !== 'No aplica' && !/^[0-9]{9}$/.test(numeroBilletera.value.trim())) throw Error('Escribe los 9 dígitos de Yape o Plin.');
        const payload = {proyecto: proyecto.value, motivo: motivo.value.trim(), banco: banco.value,
          cuenta: cuenta.value.trim(), titular: titular.value.trim(), tipo_billetera: billetera.value,
          numero_billetera: billetera.value === 'No aplica' ? '' : numeroBilletera.value.trim(), items,
          para: destino.value};
        if (destino.value === 'tecnico') payload.persona_documento = tecnicoElegido.documento;
        if (destino.value === 'usuario') payload.usuario_id = Number(selUsuario.value);
        if (!sinSite()) Object.assign(payload, {site: site.value.trim(), wo: wo.value.trim(),
          responsable_validacion: responsable.value});
        const r = await fetch('/api/caja-chica/oficina/solicitar', {method: 'POST',
          headers: {'Content-Type': 'application/json', 'X-CSRF-Token': csrfToken()}, body: JSON.stringify(payload)});
        const j = await r.json().catch(() => ({}));
        if (!r.ok) throw Error(j.error || 'No se pudo registrar la solicitud.');
        const paraTecnico = destino.value === 'tecnico';
        dlg.close();
        avisar(paraTecnico
          ? 'Solicitud ' + j.solicitud.codigo + ' creada para ' + j.solicitud.tecnico + '. Pasa a Validación.'
          : 'Solicitud ' + j.solicitud.codigo + ' creada para ' + j.solicitud.tecnico + '. Va directo a Depósito.');
        await cargar();
        tab = paraTecnico ? 'validacion' : 'deposito'; filtros = {}; busquedas = {}; seleccionadas.clear();
        try { localStorage.setItem('cc-tab', tab); } catch (_) {}
        pintar();
      } catch (err) {
        error.textContent = err.message; error.hidden = false;
      } finally { enviar.disabled = false; }
    });
    document.body.append(dlg); dlg.showModal(); motivo.focus();
  }

  function abrirRendirOficina(sol) {
    const dlg = el('dialog', 'cc-motivo cc-oficina-dialogo');
    const form = el('form', 'cc-ofi-form'); form.noValidate = true;
    form.append(cabeceraOficina('Rendir solicitud · ' + sol.codigo,
      'Sube las boletas o facturas y las fotos de evidencia de cada ítem.', 'fa-upload', '#16a34a', () => dlg.close()));
    const pendientes = (sol.items || []).filter(i => ['POR_RENDIR', 'RECHAZADO'].includes(i.estado));
    pendientes.forEach(item => {
      const sec = el('fieldset', 'cc-ofi-item'); sec.dataset.item = item.id;
      sec.append(el('legend', null, 'Ítem ' + item.numero + ' · ' + item.tipo_gasto + ' · Solicitado ' + dinero(item.monto)));
      if (item.motivo_rechazo) sec.append(el('p', 'cc-alerta', 'Motivo de rechazo: ' + item.motivo_rechazo));
      const comps = el('div', 'cc-ofi-comps');
      const agregarComp = (primero) => {
        const caja = el('div', 'cc-ofi-comp');
        const grid = el('div', 'cc-ofi-grid2');
        const ruc = entradaOficina('text', '', 'RUC (11 dígitos)'); ruc.inputMode = 'numeric'; ruc.maxLength = 11;
        const numero = entradaOficina('text', '', 'N.º boleta o factura');
        const monto = entradaOficina('text', '', 'Monto gastado S/'); monto.inputMode = 'decimal';
        const razon = entradaOficina('text', '', 'Razón social (opcional)');
        const adjunto = archivoOficina('Adjuntar boleta o factura', 'Haz clic para elegir una o más fotos');
        const foto = adjunto.input;
        grid.append(campoOficina('RUC', ruc), campoOficina('Comprobante', numero),
          campoOficina('Monto (S/)', monto), campoOficina('Razón social', razon));
        caja.append(grid, adjunto.caja);
        if (!primero) {
          const quitar = el('button', 'cc-ofi-quitar', 'Quitar comprobante'); quitar.type = 'button';
          quitar.addEventListener('click', () => caja.remove());
          caja.append(quitar);
        }
        caja._campos = {ruc, numero, monto, razon, foto};
        comps.append(caja);
      };
      agregarComp(true);
      const mas = el('button', 'cc-ofi-agregar'); mas.type = 'button'; mas.append(icono('fa-plus'), el('span', null, 'Agregar otro comprobante'));
      mas.addEventListener('click', () => agregarComp(false));
      const evidenciaAdjunta = archivoOficina('Adjuntar fotos de evidencia', 'Haz clic para elegir una o más fotos del gasto');
      const evidencia = evidenciaAdjunta.input;
      const error = el('p', 'cc-alerta'); error.hidden = true; error.setAttribute('role', 'alert');
      const enviar = el('button', 'cc-motivo-ok cc-ofi-enviar-rendir', 'Enviar rendición'); enviar.type = 'button';
      enviar.prepend(icono('fa-paper-plane'));
      enviar.addEventListener('click', async () => {
        error.hidden = true; enviar.disabled = true;
        try {
          const fd = new FormData();
          const cajas = [...comps.querySelectorAll('.cc-ofi-comp')];
          cajas.forEach((caja, i) => {
            const {ruc, numero, monto, razon, foto} = caja._campos;
            const rucLimpio = ruc.value.replace(/\D/g, '');
            if (rucLimpio.length !== 11) throw Error('Comprobante ' + (i + 1) + ': escribe el RUC de 11 dígitos.');
            if (!numero.value.trim()) throw Error('Comprobante ' + (i + 1) + ': escribe el número de boleta o factura.');
            if (!(Number(monto.value.replace(',', '.')) > 0)) throw Error('Comprobante ' + (i + 1) + ': escribe el monto gastado.');
            if (!foto.files.length) throw Error('Comprobante ' + (i + 1) + ': adjunta la foto de la boleta o factura.');
            fd.append('comp_ruc', rucLimpio); fd.append('comp_numero', numero.value.trim());
            fd.append('comp_monto', monto.value.trim()); fd.append('comp_razon', razon.value.trim());
            for (const archivo of foto.files) fd.append('comp_foto_' + i, archivo);
          });
          if (!evidencia.files.length) throw Error('Adjunta al menos una foto de evidencia del gasto.');
          for (const archivo of evidencia.files) fd.append('evidencia', archivo);
          const r = await fetch('/api/caja-chica/' + sol.id + '/oficina/item/' + item.id + '/rendir',
            {method: 'POST', headers: {'X-CSRF-Token': csrfToken()}, body: fd});
          const j = await r.json().catch(() => ({}));
          if (!r.ok) throw Error(j.error || 'No se pudo guardar la rendición.');
          const i = solicitudes.findIndex(s => s.id === sol.id);
          if (i >= 0) solicitudes[i] = j.solicitud;
          dlg.close();
          const quedan = (j.solicitud.items || []).some(x => ['POR_RENDIR', 'RECHAZADO'].includes(x.estado));
          if (!quedan) { tab = 'revision'; filtros = {}; busquedas = {}; try { localStorage.setItem('cc-tab', tab); } catch (_) {} }
          pintar();
          avisar('Rendición del ítem ' + item.numero + ' enviada a Revisión.');
        } catch (err) {
          error.textContent = err.message; error.hidden = false;
        } finally { enviar.disabled = false; }
      });
      sec.append(comps, mas, evidenciaAdjunta.caja, error, enviar);
      form.append(sec);
    });
    const pie = el('nav', 'cc-motivo-pie');
    const cancelar = el('button', 'cc-motivo-cancelar', 'Cerrar'); cancelar.type = 'button';
    cancelar.addEventListener('click', () => dlg.close());
    pie.append(cancelar); form.append(pie); dlg.append(form);
    dlg.addEventListener('close', () => dlg.remove());
    document.body.append(dlg); dlg.showModal();
  }
  $('cc-solicitar')?.addEventListener('click', e => { e.preventDefault(); abrirSolicitudOficina(); });

  // Los filtros de columna se aplican a la etapa elegida: al cambiar de etapa se limpian.
  document.querySelectorAll('.cc-tab').forEach(b => b.addEventListener('click', () => {
    tab = b.dataset.tab; filtros = {}; busquedas = {}; orden = null;
    filtrosTransito = {}; busquedasTransito = {}; ordenTransito = null; seleccionadas.clear();
    try { localStorage.setItem('cc-tab', tab); } catch (_) {}
    pintar();
  }));
  $('cc-buscar').addEventListener('input', () => {
    // Si en la pestaña actual no hay coincidencias, salta a la primera pestaña donde está el registro.
    if ($('cc-buscar').value.trim()) {
      const buscados = delProyecto().filter(coincideBusqueda);
      if (!buscados.some(s => enPestana(s, tab))) {
        const destino = [...document.querySelectorAll('.cc-tab')].map(b => b.dataset.tab).find(t => buscados.some(s => enPestana(s, t)));
        if (destino) { tab = destino; filtros = {}; busquedas = {}; seleccionadas.clear(); }
      }
    }
    pintar();
  });
  selectorProyecto.addEventListener('change', () => { seleccionadas.clear(); pintar(); });
  botonPendientes?.addEventListener('click', () => { soloPendientes = !soloPendientes; pintar(); });

  // Engranaje: menú de opciones. Para agregar una opción, un botón con data-accion en la
  // plantilla y su caso aquí.
  const ajustes = $('cc-ajustes-btn'), menu = $('cc-ajustes-menu');
  const cerrarMenu = () => { menu.hidden = true; ajustes.setAttribute('aria-expanded', 'false'); };
  function actualizarAntiguos() {
    const txt = $('cc-antiguos-txt');
    if (txt) txt.textContent = ocultarAntiguos ? 'Mostrar históricos' : 'Ocultar históricos';
    const icono = $('cc-antiguos-icono');
    if (icono) icono.className = 'fa-solid ' + (ocultarAntiguos ? 'fa-eye' : 'fa-eye-slash');
    const opcion = menu.querySelector('[data-accion="antiguos"]');
    if (opcion) opcion.classList.toggle('activo', ocultarAntiguos);
  }
  function actualizarRegularizacion() {
    const opcion = menu.querySelector('[data-accion="regularizacion"]');
    if (opcion) {
      opcion.classList.toggle('activo', modoRegularizacion);
      opcion.setAttribute('aria-checked', String(modoRegularizacion));
    }
  }
  ajustes.addEventListener('click', e => {
    e.stopPropagation();
    const abrir = menu.hidden; menu.hidden = !abrir; ajustes.setAttribute('aria-expanded', String(abrir));
    if (abrir) menu.querySelector('button:not(:disabled)')?.focus();
  });
  menu.addEventListener('click', async e => {
    const opcion = e.target.closest('[data-accion]'); if (!opcion) return;
    e.stopPropagation(); cerrarMenu();
    if (opcion.dataset.accion === 'catalogo') {
      location.href = opcion.dataset.url;
      return;
    }
    if (opcion.dataset.accion === 'regularizacion') {
      try {
        const r = await fetch('/api/regularizacion/' + encodeURIComponent('Caja Chica'), {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({activo: !modoRegularizacion})});
        const j = await r.json().catch(() => ({}));
        if (!r.ok || j.error) throw Error(j.error || 'No se pudo cambiar el modo regularización.');
        modoRegularizacion = !!j.activo;
        actualizarRegularizacion();
        await cargar();
        avisar(modoRegularizacion ? 'Modo regularización ACTIVADO para casos del 01/11/2026 al 15/12/2026.' : 'Modo regularización desactivado.');
      } catch (err) { avisar(err.message); }
      return;
    }
    if (opcion.dataset.accion === 'antiguos') {
      ocultarAntiguos = !ocultarAntiguos;
      try { localStorage.setItem('cc-ocultar-antiguos', ocultarAntiguos ? '1' : '0'); } catch (_) {}
      actualizarAntiguos();
      seleccionadas.clear();
      pintar();
    }
  });
  document.addEventListener('click', e => { if (!menu.hidden && !menu.contains(e.target)) cerrarMenu(); });
  document.addEventListener('keydown', e => { if (e.key === 'Escape' && !menu.hidden) { cerrarMenu(); ajustes.focus(); } });
  actualizarAntiguos();
  pintarEncabezado();
  cargar();
})();
