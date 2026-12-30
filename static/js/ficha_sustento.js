/* Ficha de sustento para Operaciones (mismos datos y endpoints que Cotizaciones).
   Al finalizar desde Operaciones (Culminado) el caso pasa a Documentado. */
(() => {
  'use strict';
  const $ = id => document.getElementById(id);
  const el = (tag, cls, texto) => { const n = document.createElement(tag); if (cls) n.className = cls; if (texto !== undefined) n.textContent = texto; return n; };
  const icono = nombre => { const i = el('i', 'fa-solid ' + nombre); i.setAttribute('aria-hidden', 'true'); return i; };
  const dinero = v => 'S/ ' + Number(v || 0).toLocaleString('es-PE', {minimumFractionDigits: 2, maximumFractionDigits: 2});
  const avisar = m => (window.nucleusAlert || alert)(m);
  const CLIENTES = {CLARO: 'Claro', ENTEL: 'Entel', INTEGRATEL: 'Integratel', PEXT: 'PEXT'};
  const fetchOriginal = window.fetch.bind(window);
  function fetchCot(url, opciones = {}) {
    const h = new Headers(opciones.headers || {});
    h.set('X-Nucleus-Vista', 'cot-new');
    h.set('X-Nucleus-Operaciones', '1');
    return fetchOriginal(url, {...opciones, headers: h});
  }

  const OP_CAMPOS = [['ajb_ejb', 'AJB / EJB'], ['expense', 'Expense'], ['site_name', 'Nombre del sitio', true], ['site_id', 'Código del sitio'],
    ['site_type', 'Tipo de site'], ['site_address', 'Ubicación del sitio', true], ['district', 'Distrito'], ['province', 'Provincia'], ['region', 'Región']];
  const OP_RESPALDO = {site_name: ['NOMBRE SITE'], site_id: ['CODIGO SITE'], site_address: ['DIRECCION'], site_type: ['TIPO SITE'],
    district: ['DISTRITO'], province: ['PROVINCIA'], region: ['REGION', 'DEPARTAMENTO']};
  const OP_FASES = [['before', 'Antes'], ['during', 'Durante'], ['after', 'Después']];

  const aLocal = s => { const m = String(s || '').match(/^(\d{4})-(\d{2})-(\d{2})[ T](\d{2}):(\d{2})/); return m ? m[1] + '-' + m[2] + '-' + m[3] + 'T' + m[4] + ':' + m[5] : ''; };
  const deLocal = s => s ? s.replace('T', ' ') + ':00' : '';
  async function leerJson(r) { return r.json().catch(() => ({})); }
  function campo(form, etiqueta, control, clase) {
    const l = el('label', 'cc-pendiente-campo' + (clase ? ' ' + clase : ''));
    l.append(el('span', null, etiqueta), control); form.append(l); return control;
  }
  function errorCaja() { const e = el('p', 'cc-alerta'); e.hidden = true; return e; }
  const conErrorEn = (caja, fn) => async () => {
    if (caja.dataset.procesando === '1') return;
    caja.dataset.procesando = '1';
    caja.hidden = true;
    const acciones = $('cn-dialogo-acciones');
    const botones = [...acciones.querySelectorAll('.cn-redondo')];
    botones.forEach(b => { b.disabled = true; });
    try { await fn(); }
    catch (e) {
      caja.textContent = e.message || 'No se pudo completar la acción.';
      caja.hidden = false;
      avisar(caja.textContent);
    } finally {
      delete caja.dataset.procesando;
      botones.forEach(b => { b.disabled = false; });
    }
  };
  function ficha(iconoNombre, titulo, filas) {
    const caja = el('section', 'cc-ficha'), cabeza = el('h4', 'cc-ficha-titulo');
    cabeza.append(icono(iconoNombre), el('span', null, titulo));
    const lista = el('dl', 'cc-ficha-datos');
    for (const [k, v] of filas) { if (!v) continue; const f = el('div', 'cc-ficha-fila'); f.append(el('dt', null, k), el('dd', null, v)); lista.append(f); }
    caja.append(cabeza, lista); return caja;
  }
  function descargar(blob, nombre) {
    const a = el('a'); a.href = URL.createObjectURL(blob); a.download = nombre;
    document.body.append(a); a.click(); a.remove();
    setTimeout(() => URL.revokeObjectURL(a.href), 1000);
  }
  function botonRedondo([titulo, clase, simbolo, fn], tamano) {
    const b = el('button', (tamano ? 'cc-dialogo-icono cn-redondo ' : 'cc-rapida cn-redondo ') + clase + (tamano ? ' ' + tamano : '')); b.type = 'button';
    b.title = titulo; b.setAttribute('aria-label', titulo); b.append(icono(simbolo));
    b.addEventListener('click', async e => { e.stopPropagation(); b.disabled = true; try { await fn(); } finally { b.disabled = false; } });
    return b;
  }
  const valorItem = v => { const s = String(v ?? '').trim(); if (!s) return null; const n = Number(s.replace(',', '.')); return Number.isFinite(n) ? n : null; };
  const redondear = n => Math.round(n * 100) / 100;
  function montosItem(i) {
    const unitario = valorItem(i.valor_unitario_final) ?? valorItem(i.valor_unitario);
    let subtotal = valorItem(i.valor_final);
    if (subtotal === null && unitario !== null) subtotal = redondear((valorItem(i.cantidad) ?? 0) * unitario);
    let total = valorItem(i.valor_total);
    if (total === null && subtotal !== null) total = redondear(subtotal * (1 + (valorItem(i.fee) ?? 0) / 100));
    return {unitario, subtotal, fee: total !== null && subtotal !== null ? redondear(total - subtotal) : null, total};
  }
  function itemsDeCotizacion(d) {
    try {
      const raw = d.ITEMS_JSON;
      const items = Array.isArray(raw) ? raw : JSON.parse(raw || '[]');
      return Array.isArray(items) ? items.filter(x => x && typeof x === 'object') : [];
    } catch (_) { return []; }
  }
  function fichaItems(d, monto) {
    const items = itemsDeCotizacion(d);
    const caja = el('section', 'cc-ficha cn-items');
    const t = el('h4', 'cc-ficha-titulo'); t.append(icono('fa-list-check'), el('span', null, 'Ítems de la cotización (' + items.length + ')'));
    const tabla = el('table', 'cn-items-tabla');
    const cab = el('tr'); ['Descripción', 'Und', 'Cant.', 'V. unitario', 'Sub total', 'FEE', 'Sub total + FEE'].forEach((h, n) => cab.append(el('th', n > 1 ? 'cc-num' : null, h)));
    tabla.append(cab);
    const suma = {subtotal: 0, fee: 0};
    const plata = v => v === null ? '' : dinero(v);
    for (const i of items) {
      const m = montosItem(i), tr = el('tr');
      suma.subtotal += m.subtotal || 0; suma.fee += m.fee || 0;
      tr.append(el('td', null, i.texto || i.descripcion || '-'), el('td', null, i.und || ''), el('td', 'cc-num', i.cantidad || ''),
        el('td', 'cc-num', plata(m.unitario)), el('td', 'cc-num', plata(m.subtotal)), el('td', 'cc-num', plata(m.fee)), el('td', 'cc-num', plata(m.total)));
      tabla.append(tr);
    }
    if (!items.length) { const tr = el('tr'); const td = el('td', 'cc-nota', 'Sin ítems registrados.'); td.colSpan = 7; tr.append(td); tabla.append(tr); }
    const parciales = el('div', 'cn-subtotales');
    if (items.length) {
      const linea = (texto, valor) => { const s = el('span', null, texto + ' '); s.append(el('strong', null, dinero(redondear(valor)))); return s; };
      parciales.append(linea('Sub total sin FEE', suma.subtotal), linea('FEE', suma.fee));
    }
    const total = el('div', 'cn-total'); total.append(el('span', null, 'Sub total + FEE'), el('strong', null, dinero(monto)));
    const envoltura = el('div', 'cn-items-scroll');
    envoltura.append(tabla);
    caja.append(t, envoltura, parciales, total);
    return caja;
  }
  function avisoBloqueo(b) {
    const motivo = b && b.motivo;
    const textos = {
      aprobado: 'El sustento de esta cotización ya fue aprobado: la ficha está en solo lectura. Un administrador puede devolverla a Sustentar para agregar o corregir fotos.',
      wo_aprobado: 'La evidencia de este WO ya fue aprobada en su FLM, por eso no se puede modificar desde aquí.',
      otra_cotizacion: 'Este WO ya tiene el sustento aprobado en la cotización ' + ((b && b.cotizacion) || 'de otra cotización') + '. Devuélvelo a Sustentar desde esa cotización para poder editarlo aquí.',
      enviado_aprobacion: 'Este WO fue enviado a aprobación y tu rol no puede modificar su evidencia.',
    };
    return el('p', 'cc-nota', textos[motivo] || 'Esta ficha se abrió en solo lectura.');
  }

  let guardarAlCerrar = null;
  const dialogoGlobal = $('cc-solicitud-dialogo');
  if (dialogoGlobal) {
    const cerrarFicha = evento => {
      if (!guardarAlCerrar) return;
      evento.preventDefault();
      guardarAlCerrar();
    };
    dialogoGlobal.querySelector('form[method="dialog"]')?.addEventListener('submit', cerrarFicha);
    dialogoGlobal.addEventListener('cancel', cerrarFicha);
    dialogoGlobal.addEventListener('close', () => {
      if (!dialogoGlobal.open) {
        guardarAlCerrar = null;
        // El interruptor "Adjuntar PDF" es solo de la ficha; no debe quedar para otros cuadros.
        dialogoGlobal.querySelectorAll('.cn-modo-pdf').forEach(n => n.remove());
      }
    });
  }

  function ventanaFicha(titulo, contenido, botones) {
    const dialogo = $('cc-solicitud-dialogo');
    $('cc-solicitud-titulo').textContent = titulo;
    const acciones = $('cn-dialogo-acciones');
    acciones.querySelectorAll('.cn-redondo').forEach(b => b.remove());
    acciones.prepend(...botones.map(b => botonRedondo(b, 'cn-grande')));
    const cols = el('div', 'cc-validacion-columnas cc-una-columna cn-operaciones');
    cols.append(contenido);
    $('cc-solicitud-contenido').replaceChildren(cols);
    if (!dialogo.open) dialogo.showModal();
  }

  async function abrir(c, opciones = {}) {
    const dialogo = $('cc-solicitud-dialogo');
    guardarAlCerrar = null;
    const r = await fetchCot('/api/cotizacion/sustento?key=' + encodeURIComponent(c.key));
    const j = await leerJson(r);
    if (!r.ok || !j.success) { avisar(j.error || 'No se pudo cargar el sustento.'); return; }
    const cotData = j.cotizacion_data || {};
    const familia = String(c.cliente || cotData.CLIENTE || '').toUpperCase();
    if (familia.includes('PEXT') || (j.wos || []).some(w => String(w.proyecto_nombre || '').toUpperCase().includes('PEXT'))) {
      avisar('PEXT usa el reporte fotográfico simple.');
      if (opciones.alFallbackPext) opciones.alFallbackPext();
      return;
    }
    const lista = j.wos.length ? j.wos : [{wo: '', encontrado: true, wo_data: cotData, bloqueado: j.sustento_aprobado}];
    const i = opciones.indice ?? lista.findIndex(w => w.encontrado);
    if (i < 0) { avisar('Primero registra los WO en el FLM correspondiente.'); return; }
    const entry = lista[i], datos = entry.wo_data || {}, manual = datos._SUSTENTO_MANUAL || {};
    const soloLectura = !!opciones.soloLectura;
    const enDocumento = c.estado === 'documentado';
    const enOperacionesCulminado = opciones.contexto === 'operaciones'
      && (c.estado === 'culminado' || !!c.regularizable)
      && opciones.editable !== false && !soloLectura;
    const editable = enOperacionesCulminado
      || (!soloLectura && opciones.editable !== false && !enDocumento && !j.sustento_aprobado && !entry.bloqueado);
    const bloqueo = entry.bloqueo || (j.sustento_aprobado ? {motivo: 'aprobado', cotizacion: ''} : {motivo: '', cotizacion: ''});
    const ctx = {subiendo: 0};
    const entrada = (valor, tipo) => { const x = Object.assign(el('input'), {type: tipo || 'text', value: valor || '', disabled: !editable}); return x; };

    const datosForm = el('form', 'cc-ficha cn-op-form'); datosForm.noValidate = true;
    const h1 = el('h4', 'cc-ficha-titulo'); h1.append(icono('fa-location-dot'), el('span', null, 'Datos del trabajo y del sitio')); datosForm.append(h1);
    const rejilla = el('div', 'cn-op-rejilla cn-op-4'); datosForm.append(rejilla);
    campo(rejilla, 'N.° presupuesto', Object.assign(entrada(c.cotizacion || c.key), {disabled: true}));
    const campoWo = campo(rejilla, 'N.° WO', Object.assign(entrada(manual.wo ?? entry.wo), {maxLength: 100}));
    const valores = {};
    for (const [k, t, ancho] of OP_CAMPOS) {
      const inicial = manual[k] ?? (OP_RESPALDO[k] || [k.toUpperCase()]).map(x => datos[x] || cotData?.[x]).find(Boolean) ?? '';
      valores[k] = campo(rejilla, t, Object.assign(entrada(inicial), {maxLength: k === 'site_address' ? 2000 : 300}), ancho ? 'cn-ancho' : '');
    }
    const responsable = campo(rejilla, 'Responsable del trabajo', Object.assign(entrada(manual.work_responsible), {maxLength: 300}));
    const listaResp = el('datalist'); listaResp.id = 'cn-op-responsables'; responsable.setAttribute('list', listaResp.id); rejilla.append(listaResp);
    fetchCot('/api/cotizacion/sustento/responsables').then(leerJson).then(x => (x.opciones || []).forEach(o => listaResp.append(new Option(o)))).catch(() => {});
    const inicio = campo(rejilla, 'Fecha de inicio', entrada(aLocal(datos['INICIO EJECUCION']), 'datetime-local'));
    const fin = campo(rejilla, 'Fecha de fin', entrada(aLocal(datos['FIN EJECUCION']), 'datetime-local'));
    valores.work_responsible = responsable;

    const desc = el('form', 'cc-ficha cn-op-form'); desc.noValidate = true;
    const h2 = el('h4', 'cc-ficha-titulo'); h2.append(icono('fa-align-left'), el('span', null, 'Descripción del trabajo')); desc.append(h2);
    const bitacora = {}, rejillaDesc = el('div', 'cn-op-rejilla cn-op-3'); desc.append(rejillaDesc);
    [['INICIO', 'Antecedentes'], ['PROCESO', 'Objetivos'], ['CIERRE', 'Detalles del trabajo realizado']].forEach(([fase, t]) => {
      bitacora[fase] = campo(rejillaDesc, t, Object.assign(el('textarea'), {rows: 3, value: datos['_BITACORA_' + fase] || '', placeholder: t, disabled: !editable}));
    });

    const estado = el('p', 'cc-nota'); estado.setAttribute('role', 'status');
    const ubic = el('section', 'cc-ficha');
    const h3 = el('h4', 'cc-ficha-titulo'); h3.append(icono('fa-image'), el('span', null, 'Foto de la ubicación del sitio')); ubic.append(h3);
    const zonaUbic = el('label', 'cc-validacion-zona cn-op-ubicacion');
    const archivoUbic = Object.assign(el('input'), {type: 'file', accept: 'image/jpeg,image/png,image/webp,image/heic,image/heif', hidden: true, disabled: !editable});
    let fotoUbic = manual.location_picture || '';
    function pintarUbic() {
      zonaUbic.replaceChildren(archivoUbic);
      if (fotoUbic) {
        const img = el('img'); img.src = fotoUbic; img.alt = 'Ubicación del sitio'; zonaUbic.append(img);
        if (editable) {
          const quitar = el('button', 'cn-op-quitar'); quitar.type = 'button'; quitar.title = 'Eliminar foto de ubicación'; quitar.append(icono('fa-xmark'));
          quitar.addEventListener('click', async e => {
            e.preventDefault(); e.stopPropagation();
            if (!await (window.nucleusConfirm ? window.nucleusConfirm('¿Eliminar la foto de ubicación?') : confirm('¿Eliminar la foto?'))) return;
            const x = await fetchCot('/api/cotizacion/sustento/foto/eliminar', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({key: c.key, wo: entry.wo, url: fotoUbic})});
            const y = await leerJson(x); if (!x.ok || !y.success) { estado.textContent = y.error || 'No se pudo eliminar.'; return; }
            fotoUbic = ''; pintarUbic();
          });
          zonaUbic.append(quitar);
        }
      } else zonaUbic.append(icono('fa-camera'), el('strong', null, editable ? 'Seleccionar foto de ubicación' : 'Sin foto de ubicación'), el('small', null, 'JPG, PNG o WebP · máximo 20 MB'));
    }
    archivoUbic.addEventListener('change', async () => {
      const f = archivoUbic.files[0]; if (!f) return;
      ctx.subiendo++; estado.textContent = 'Guardando foto de ubicación…';
      try {
        const cuerpo = new FormData(); cuerpo.append('key', c.key); cuerpo.append('wo', entry.wo); cuerpo.append('foto', f);
        const x = await fetchCot('/api/cotizacion/sustento/ubicacion', {method: 'POST', body: cuerpo}); const y = await leerJson(x);
        if (!x.ok || !y.success) throw Error(y.error || 'No se pudo subir la foto.');
        fotoUbic = y.url; pintarUbic(); estado.textContent = 'Foto de ubicación guardada.';
      } catch (e) { estado.textContent = e.message; } finally { ctx.subiendo--; archivoUbic.value = ''; }
    });
    pintarUbic(); ubic.append(zonaUbic);

    const evid = el('section', 'cc-ficha');
    const h4 = el('h4', 'cc-ficha-titulo'); h4.append(icono('fa-list-check'), el('span', null, 'Evidencia de los ítems (' + (j.items || []).length + ')')); evid.append(h4);
    if (!editable && puedeEditarOriginal(opciones) && !j.sustento_aprobado && !entry.bloqueado && !enDocumento) evid.append(avisoBloqueo(bloqueo));
    else if (editable && bloqueo.motivo === 'otra_cotizacion') evid.append(el('p', 'cc-nota',
      'Este WO también figura aprobado en la cotización ' + (bloqueo.cotizacion || 'de otra cotización') + '. Esta ficha se sustenta por separado.'));
    if (!(j.items || []).length) evid.append(el('p', 'cc-nota', 'La cotización no tiene ítems. Agrégalos al generar la cotización.'));
    const fotosItems = manual.item_photos || {}, detalles = manual.item_details || {}, lecturas = [];
    for (const item of (j.items || [])) {
      const caja = el('details', 'cn-op-item'); const previo = detalles[item.key] || {};
      caja.open = true;
      const cabeza = el('summary'); const cuenta = el('small');
      cabeza.append(el('span', null, 'Ítem ' + item.numero + ' · ' + item.texto), cuenta); caja.append(cabeza);
      const codigo = previo.unique_code || item.unique_code || '8828126757', fila = (j.lpu || []).find(x => x.code === codigo);
      const campos = el('div', 'cn-op-rejilla cn-op-3');
      const sel = el('select'); sel.disabled = !editable;
      (j.lpu || []).forEach(x => sel.add(new Option(x.code, x.code))); if (!(j.lpu || []).some(x => x.code === codigo)) sel.add(new Option(codigo, codigo)); sel.value = codigo;
      campo(campos, 'Código único', sel);
      const v = (k, def) => (previo.unique_code ? previo[k] : undefined) ?? def;
      const unidad = campo(campos, 'Unidad', entrada(v('unit', fila?.unit ?? item.und ?? '')));
      const obs = campo(campos, 'Comentario', entrada(previo.remarks === item.texto ? '' : (previo.remarks || '')));
      const esp = campo(campos, 'Descripción de la partida (Esp)', Object.assign(el('textarea'), {rows: 2, value: v('description_es', fila?.description_es ?? item.texto ?? ''), disabled: !editable}));
      const eng = campo(campos, 'LPU description (Eng)', Object.assign(el('textarea'), {rows: 2, value: v('description_en', fila?.description_en ?? ''), disabled: !editable}));
      const act = campo(campos, 'Descripción de la actividad', Object.assign(el('textarea'), {rows: 2, value: v('activity', fila?.activity || fila?.description_es || ''), disabled: !editable}));
      sel.addEventListener('change', () => { const x = (j.lpu || []).find(y => y.code === sel.value); if (!x) return; unidad.value = x.unit || ''; esp.value = x.description_es || ''; eng.value = x.description_en || ''; act.value = x.activity || x.description_es || ''; });
      caja.append(campos);
      lecturas.push(() => [item.key, {unique_code: sel.value, unit: unidad.value, description_es: esp.value, description_en: eng.value, activity: act.value, remarks: obs.value}]);
      const fases = el('div', 'cn-op-fases'); caja.append(fases);
      const pintarFotos = () => {
        const fotos = fotosItems[item.key] || [];
        cuenta.textContent = fotos.length + ' foto' + (fotos.length === 1 ? '' : 's');
        fases.replaceChildren(...OP_FASES.map(([fase, t]) => {
          const s = el('div', 'cn-op-fase'); s.append(el('strong', 'cn-op-fase-titulo', t));
          const tira = el('div', 'cn-op-tira');
          fotos.forEach((f, n) => {
            if ((f.phase || 'before') !== fase) return;
            const fig = el('figure'), a = el('a'), img = el('img'); a.href = f.url; a.target = '_blank'; a.rel = 'noopener'; img.src = f.url; img.loading = 'lazy'; img.alt = t + ' · ítem ' + item.numero; a.append(img); fig.append(a);
            if (editable) {
              const q = el('button', 'cn-op-quitar'); q.type = 'button'; q.title = 'Eliminar foto'; q.append(icono('fa-xmark'));
              q.addEventListener('click', async () => {
                if (!await (window.nucleusConfirm ? window.nucleusConfirm('¿Eliminar esta foto?') : confirm('¿Eliminar esta foto?'))) return;
                const x = await fetchCot('/api/cotizacion/sustento/foto/eliminar', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({key: c.key, wo: entry.wo, item_key: item.key, url: f.url})});
                const y = await leerJson(x); if (!x.ok || !y.success) { estado.textContent = y.error || 'No se pudo eliminar.'; return; }
                fotosItems[item.key] = y.photos || []; pintarFotos();
              });
              fig.append(q);
            }
            tira.append(fig);
          });
          if (editable) {
            const add = el('label', 'cn-op-agregar' + (tira.children.length ? '' : ' vacio')); const inp = Object.assign(el('input'), {type: 'file', accept: 'image/*', multiple: true, hidden: true});
            add.append(icono('fa-plus'), el('span', null, 'Subir foto'), inp);
            inp.addEventListener('change', async () => {
              ctx.subiendo++; estado.textContent = 'Guardando fotos…';
              try {
                for (const f of inp.files) {
                  const cuerpo = new FormData(); cuerpo.append('key', c.key); cuerpo.append('wo', entry.wo); cuerpo.append('item_key', item.key); cuerpo.append('phase', fase); cuerpo.append('foto', f);
                  const x = await fetchCot('/api/cotizacion/sustento/item-foto', {method: 'POST', body: cuerpo}); const y = await leerJson(x);
                  if (!x.ok || !y.success) throw Error(y.error || 'No se pudo guardar la foto.');
                  fotosItems[item.key] = y.photos;
                }
                estado.textContent = 'Fotos guardadas.';
              } catch (e) { estado.textContent = e.message; } finally { ctx.subiendo--; pintarFotos(); }
            });
            tira.append(add);
          }
          s.append(tira); return s;
        }));
      };
      pintarFotos(); evid.append(caja);
    }
    const itemsActuales = new Set((j.items || []).map(item => item.key));
    const fotosAnteriores = Object.entries(fotosItems)
      .filter(([clave, fotos]) => !itemsActuales.has(clave) && Array.isArray(fotos))
      .flatMap(([, fotos]) => fotos);
    const anteriores = el('div', 'cn-op-tira');
    for (const foto of fotosAnteriores) {
      if (!foto?.url) continue;
      let url;
      try { url = new URL(foto.url, window.location.origin); } catch (_) { continue; }
      if (url.protocol !== 'http:' && url.protocol !== 'https:') continue;
      const enlace = el('a');
      enlace.href = url.href; enlace.target = '_blank'; enlace.rel = 'noopener';
      const img = el('img');
      img.src = url.href; img.loading = 'lazy'; img.alt = 'Foto de un ítem modificado o retirado';
      const figura = el('figure');
      enlace.append(img); figura.append(enlace); anteriores.append(figura);
    }
    if (anteriores.childElementCount) {
      const seccion = el('section', 'cn-op-fase');
      seccion.append(el('h4', null, 'Evidencias de ítems modificados o retirados'), anteriores);
      evid.append(seccion);
    }
    const previas = (() => {
      const fotos = entry && entry.fotos_urls && typeof entry.fotos_urls === 'object' ? entry.fotos_urls : {};
      const ya = new Set();
      if (manual.location_picture) ya.add(String(manual.location_picture).trim());
      Object.values(manual.item_photos || {}).forEach(lista => Array.isArray(lista) && lista.forEach(f => { if (f && f.url) ya.add(String(f.url).trim()); }));
      const fases = [['inicio', 'Inicio'], ['proceso', 'Proceso'], ['cierre', 'Cierre']];
      const grupos = fases.map(([clave, titulo]) => ({
        titulo, urls: Array.isArray(fotos[clave]) ? fotos[clave].filter(u => typeof u === 'string' && u.trim() && !ya.has(u.trim())) : [],
      })).filter(x => x.urls.length);
      if (!grupos.length) return null;
      const caja = el('section', 'cc-ficha');
      const h = el('h4', 'cc-ficha-titulo'); h.append(icono('fa-images'), el('span', null, 'Evidencias anteriores')); caja.append(h);
      grupos.forEach(({titulo, urls}) => {
        const grupo = el('div', 'cn-op-fase'); grupo.append(el('strong', 'cn-op-fase-titulo', titulo));
        const tira = el('div', 'cn-op-tira');
        urls.forEach(url => {
          const fig = el('figure'), a = el('a'), img = el('img');
          a.href = url; a.target = '_blank'; a.rel = 'noopener';
          img.src = url; img.loading = 'lazy'; img.alt = 'Evidencia ' + titulo;
          a.append(img); fig.append(a); tira.append(fig);
        });
        grupo.append(tira); caja.append(grupo);
      });
      return caja;
    })();


    const columna = el('div', 'cn-op-columna');
    columna.append(datosForm, ubic, desc, fichaItems(cotData, c.monto), evid);
    if (previas) columna.append(previas);

    if (cotData['OBSERVACION SUSTENTO']) columna.append(ficha('fa-triangle-exclamation', 'Observación anterior', [['Motivo', cotData['OBSERVACION SUSTENTO']]]));
    columna.append(estado);

    const leerManual = () => ({wo: campoWo.value.trim(), ...Object.fromEntries(Object.entries(valores).map(([k, x]) => [k, x.value])), item_details: Object.fromEntries(lecturas.map(f => f()))});
    const leerEvidencia = () => ({_BITACORA_INICIO: bitacora.INICIO.value, _BITACORA_PROCESO: bitacora.PROCESO.value, _BITACORA_CIERRE: bitacora.CIERRE.value,
      'INICIO EJECUCION': deLocal(inicio.value), 'FIN EJECUCION': deLocal(fin.value)});
    const baseManual = leerManual(), vista = leerEvidencia();
    const baseEvidencia = Object.fromEntries(Object.keys(vista).map(k => [k, datos[k] || '']));
    async function guardar(finalizar) {
      if (!editable) return;
      if (ctx.subiendo) throw Error('Espera a que termine la carga de fotos.');
      if ([inicio, fin].some(x => x.validity.badInput)) throw Error('Completa la fecha y la hora de inicio y de fin.');
      const ahora = leerEvidencia(), evidencia = Object.fromEntries(Object.entries(ahora).filter(([k, x]) => x !== vista[k]));
      const cuerpo = {key: c.key, wo: entry.wo, evidencia, base_evidencia: baseEvidencia, manual: leerManual(), base_manual: baseManual, modo_pdf: conmutadorPdf.checked};
      if (finalizar) cuerpo.operaciones = true;
      const x = await fetchCot(finalizar ? '/api/cotizacion/sustento/guardar' : '/api/cotizacion/sustento/wo', {method: 'POST', headers: {'Content-Type': 'application/json'},
        body: JSON.stringify(cuerpo)});
      const y = await leerJson(x);
      if (!x.ok || !y.success) throw Error(y.error || 'No se pudo guardar el sustento.');
      Object.assign(vista, ahora); Object.assign(baseManual, leerManual());
      Object.keys(evidencia).forEach(k => { baseEvidencia[k] = y.wo_data?.[k] || ''; });
      if (y.wo !== undefined) entry.wo = y.wo;
    }
    const error = errorCaja(); columna.append(error);
    const botones = [];
    if ((j.items || []).length) botones.push(['Generar expediente (Excel)', 'cn-azul', 'fa-file-excel', conErrorEn(error, async () => {
      await guardar(false);
      const x = await fetchCot('/api/cotizacion/sustento/expediente?' + new URLSearchParams({key: c.key, wo: entry.wo}));
      if (!x.ok) throw Error((await leerJson(x)).error || 'No se pudo generar el expediente.');
      const nombre = (x.headers.get('Content-Disposition') || '').match(/filename\*?=(?:UTF-8'')?"?([^";]+)/i)?.[1];
      descargar(await x.blob(), nombre ? decodeURIComponent(nombre) : 'Expediente_' + (c.cotizacion || c.key) + '.xlsx');
    })]);
    if (editable) botones.push(['Guardar', 'cn-neutro', 'fa-floppy-disk', conErrorEn(error, async () => { await guardar(false); estado.textContent = 'Sustento guardado.'; })]);
    if (editable) botones.push(['Enviar a Documentado', 'cn-verde', 'fa-file-circle-check', conErrorEn(error, async () => {
      const ok = window.nucleusConfirm
        ? await window.nucleusConfirm('Se guardará el sustento y el caso pasará a la pestaña Documentado.', 'Enviar a Documentado', {okText: 'Enviar', circular: true})
        : confirm('¿Enviar el caso a Documentado?');
      if (!ok) return;
      await guardar(true);
      dialogo.close();
      if (opciones.alDocumentar) await opciones.alDocumentar(c);
      avisar('Caso enviado a Documentado: ' + (c.cotizacion || c.key));
    })]);
    ventanaFicha('Ficha de sustento · ' + (c.cotizacion || c.key) + (c.cliente_nombre || c.cliente ? ' · ' + (c.cliente_nombre || CLIENTES[c.cliente] || c.cliente) : ''), columna, botones);

    const cabeceraFicha = $('cn-dialogo-acciones');
    cabeceraFicha.querySelectorAll('.cn-modo-pdf').forEach(n => n.remove());
    const conmutadorPdf = Object.assign(el('input'), {type: 'checkbox', checked: cotData._SUSTENTO_MODO === 'pdf' && !!cotData._SUSTENTO_PDF, disabled: !editable});
    const etiquetaPdf = el('label', 'cn-modo-pdf');
    etiquetaPdf.title = 'Apagado: se genera la ficha. Encendido: se adjunta la ficha ya hecha en PDF o Excel.';
    etiquetaPdf.append(conmutadorPdf, el('span', 'cn-switch-pista'), el('span', 'cn-modo-pdf-texto', 'Adjuntar PDF/Excel'));
    cabeceraFicha.prepend(etiquetaPdf);
    const seccionPdf = el('section', 'cc-ficha');
    const hPdf = el('h4', 'cc-ficha-titulo'); hPdf.append(icono('fa-file-pdf'), el('span', null, 'Ficha de sustento (PDF o Excel)')); seccionPdf.append(hPdf);
    seccionPdf.append(el('p', 'cc-nota', 'Adjunta la ficha ya hecha en PDF o Excel. Vale igual que la ficha generada y cuenta como reporte fotográfico.'));
    const enlacePdf = el('a', 'cc-codigo-link'); enlacePdf.target = '_blank'; enlacePdf.rel = 'noopener';
    const quitarPdf = el('button', 'cn-pdf-quitar'); quitarPdf.type = 'button';
    quitarPdf.append(icono('fa-trash-can'), el('span', null, ' Quitar archivo'));
    quitarPdf.addEventListener('click', async () => {
      const ok = window.nucleusConfirm
        ? await window.nucleusConfirm('¿Quitar la ficha adjuntada? Luego podrás adjuntar la correcta.', 'Quitar archivo', {okText: 'Quitar', circular: true})
        : confirm('¿Quitar el archivo adjuntado?');
      if (!ok) return;
      const x = await fetchCot('/api/cotizacion/sustento/pdf/eliminar', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({key: c.key})});
      const y = await leerJson(x);
      if (!x.ok || !y.success) { estado.textContent = y.error || 'No se pudo quitar el archivo.'; return; }
      delete cotData._SUSTENTO_PDF; delete cotData._SUSTENTO_MODO; pintarPdf(); estado.textContent = 'Archivo quitado. Adjunta el correcto.';
    });
    const archivoPdf = Object.assign(el('input'), {type: 'file', accept: '.pdf,.xls,.xlsx,application/pdf,application/vnd.ms-excel,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet', hidden: true, disabled: !editable});
    const zonaPdf = el('label', 'cn-pdf-zona'); zonaPdf.tabIndex = 0;
    const textoPdf = el('small', null, '');
    const ayudaPdf = el('span', 'cn-pdf-ayuda');
    ayudaPdf.append(icono('fa-file-pdf'), el('strong', null, 'Adjuntar ficha en PDF o Excel'), textoPdf);
    zonaPdf.append(archivoPdf, ayudaPdf);
    const pintarPdf = () => {
      const url = cotData._SUSTENTO_PDF || '';
      enlacePdf.replaceChildren(icono('fa-eye'), el('span', null, ' Ver archivo cargado'));
      enlacePdf.href = url || '#'; enlacePdf.hidden = !url;
      quitarPdf.hidden = !url || !editable;
      textoPdf.textContent = url ? 'Toca para cambiar el archivo' : (editable ? 'Toca para elegir el PDF o Excel, o arrástralo aquí' : 'Sin archivo adjunto');
      zonaPdf.classList.toggle('con-foto', !!url);
      zonaPdf.style.cursor = editable ? 'pointer' : 'default';
    };
    pintarPdf();
    async function subirPdf(f) {
      if (!editable || !f) return;
      const ext = (String(f.name || '').match(/\.[^.]+$/) || [''])[0].toLowerCase();
      if (!['.pdf', '.xls', '.xlsx'].includes(ext)) { avisar('Selecciona un archivo PDF o Excel.'); return; }
      estado.textContent = 'Subiendo ficha…';
      try {
        const cuerpoPdf = new FormData(); cuerpoPdf.append('key', c.key); cuerpoPdf.append('adjunto', f);
        const x = await fetchCot('/api/cotizacion/subir_sustento_pdf', {method: 'POST', body: cuerpoPdf}); const y = await leerJson(x);
        if (!x.ok || y.error) throw Error(y.error || 'No se pudo subir el archivo.');
        cotData._SUSTENTO_PDF = y.url; cotData._SUSTENTO_MODO = 'pdf'; pintarPdf(); estado.textContent = 'Ficha guardada.';
      } catch (e) { estado.textContent = e.message; } finally { archivoPdf.value = ''; }
    }
    archivoPdf.addEventListener('change', () => subirPdf(archivoPdf.files[0]));
    zonaPdf.addEventListener('keydown', e => { if (editable && (e.key === 'Enter' || e.key === ' ')) { e.preventDefault(); archivoPdf.click(); } });
    zonaPdf.addEventListener('dragover', e => { if (editable) { e.preventDefault(); zonaPdf.classList.add('arrastrando'); } });
    zonaPdf.addEventListener('dragleave', () => zonaPdf.classList.remove('arrastrando'));
    zonaPdf.addEventListener('drop', e => { if (editable) { e.preventDefault(); zonaPdf.classList.remove('arrastrando'); subirPdf(e.dataTransfer.files?.[0]); } });
    const filaPdf = el('div', 'cn-pdf-acciones'); filaPdf.append(enlacePdf, quitarPdf);
    seccionPdf.append(zonaPdf, filaPdf);
    seccionPdf.hidden = !conmutadorPdf.checked;
    columna.append(seccionPdf);
    const aplicarModoPdf = () => {
      const pdf = conmutadorPdf.checked;
      [...columna.children].forEach(n => { if (n !== seccionPdf && n !== estado && n !== error) n.hidden = pdf; });
      seccionPdf.hidden = !pdf;
    };
    conmutadorPdf.addEventListener('change', aplicarModoPdf);
    aplicarModoPdf();    if (editable) {
      let cerrando = false;
      guardarAlCerrar = async () => {
        if (cerrando) return;
        cerrando = true;
        guardarAlCerrar = null;
        columna.inert = true;
        try {
          if (ctx.subiendo || [inicio, fin].some(campo => campo.validity.badInput)
              || JSON.stringify(leerManual()) !== JSON.stringify(baseManual)
              || JSON.stringify(leerEvidencia()) !== JSON.stringify(vista)) {
            await guardar(false);
          }
          dialogo.close();
        } catch (e) {
          error.textContent = e.message;
          error.hidden = false;
          guardarAlCerrar = () => { dialogo.close(); };
        } finally {
          columna.inert = false;
          cerrando = false;
        }
      };
    }
    const wos = el('nav', 'cn-op-wos');
    if (lista.length > 1) {
      lista.forEach((w, n) => {
        const b = el('button', n === i ? 'activo' : '', w.wo || 'Sin WO'); b.type = 'button'; b.disabled = !w.encontrado;
        if (!w.encontrado) b.title = 'WO no registrado en su FLM';
        b.addEventListener('click', async () => { if (n === i) return; try { await guardar(false); window.NucleusFichaSustento.abrir(c, {...opciones, indice: n}); } catch (e) { error.textContent = e.message; error.hidden = false; } });
        wos.append(b);
      });
      $('cc-solicitud-contenido').prepend(wos);
    }
  }

  function puedeEditarOriginal(opciones) { return opciones.editable !== false && !opciones.soloLectura; }

  window.NucleusFichaSustento = {abrir};
})();
