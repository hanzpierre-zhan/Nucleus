/* Detalle de ticket FLM (modo Excel): solo lectura, organizado por módulos. */
(() => {
  'use strict';
  const el = (tag, cls, texto) => { const n = document.createElement(tag); if (cls) n.className = cls; if (texto !== undefined) n.textContent = texto; return n; };
  const icono = nombre => { const i = el('i', 'fa-solid ' + nombre); i.setAttribute('aria-hidden', 'true'); return i; };
  const plano = t => String(t ?? '').normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase();
  // PEXT puede abrirse desde su propio proyecto, desde SLA (pestaña PEXT) o desde el grupo FLM.
  function esProyectoPext(extra) {
    if (String(extra || '').toLowerCase().includes('pext')) return true;
    const pistas = [
      document.querySelector('.app-main')?.dataset.proyectoNombre,
      document.querySelector('.app-main')?.dataset.proyecto,
      document.querySelector('.sidebar-link.active')?.getAttribute('title'),
      document.querySelector('.sla-proyecto.activa')?.getAttribute('data-proyecto'),
      document.querySelector('.sla-proyecto.activa')?.textContent,
      location.pathname, location.search,
    ];
    return pistas.filter(Boolean).join(' ').toLowerCase().includes('pext');
  }

  function abrirDetalleLectura(row, opciones) {
    const data = row && typeof row.getData === 'function' ? row.getData() : row;
    if (!data || !Object.keys(data).length) return false;
    document.querySelectorAll('.fv-det-overlay').forEach(x => x.remove());
    const clave = String(data._key || data['Ticket Id'] || data['Número de WO'] || data['Numero de WO'] || data.ticket || '');
    const overlay = el('div', 'fv-det-overlay');
    const panel = el('div', 'fv-det-panel');
    overlay.append(panel);
    const cerrar = () => { overlay.remove(); document.removeEventListener('keydown', alEscape); };
    const alEscape = ev => { if (ev.key === 'Escape') cerrar(); };
    document.addEventListener('keydown', alEscape);
    overlay.addEventListener('click', ev => { if (ev.target === overlay) cerrar(); });

    // Cabecera
    const cab = el('header', 'fv-det-cab');
    const izq = el('div', 'fv-det-izq');
    const h2 = el('h2'); h2.append(icono('fa-ticket'), el('span', null, clave || 'Ticket'));
    const sub = el('div', 'fv-det-sub');
    const sitio = String(data['Site Name'] || data['Site Name(create)'] || data['Site Id Name'] || data['Nombre de Site'] || data.site || '').trim();
    const estadoTxt = String(data['Task Status'] || data['Ticket Status'] || data['Estado de la tarea (WO State)'] || data['CorrectiveMaintenance_TaskStatus(schedule )'] || data.estado_ticket || '').trim();
    const tipoTxt = String(data['Task Type'] || data['Tipo tarea'] || data['Tipo WO'] || data.tipo || '').trim().toUpperCase();
    if (sitio) sub.append(el('span', null, sitio));
    if (tipoTxt) sub.append(el('span', 'fv-det-tipo', tipoTxt));
    if (estadoTxt) sub.append(el('span', 'fv-det-estado', estadoTxt));
    izq.append(h2, sub);
    const der = el('div', 'fv-det-der');
    der.append(el('span', 'fv-det-solo', 'Solo lectura'));
    const btnCerrar = el('button', 'fv-det-cerrar'); btnCerrar.type = 'button'; btnCerrar.title = 'Cerrar'; btnCerrar.setAttribute('aria-label', 'Cerrar');
    btnCerrar.append(icono('fa-xmark')); btnCerrar.addEventListener('click', cerrar);
    der.append(btnCerrar);
    cab.append(izq, der);
    panel.append(cab);

    const esPext = esProyectoPext(opciones?.proyecto) || /pext/i.test(String(data['Project'] || data['Proyecto'] || data['PROYECTO FLM'] || ''));
    const MODULOS = [
      ['ticket', 'Ticket', 'fa-ticket'],
      ['materiales', 'Materiales', 'fa-boxes-packing'],
      ['cotizacion', 'Cotización', 'fa-hand-holding-dollar'],
      ['caja_chica', 'Caja Chica', 'fa-cash-register'],
      ['operaciones', 'Operaciones', 'fa-screwdriver-wrench'],
    ];
    if (esPext) MODULOS.push(['evidencia', 'Evidencia', 'fa-camera']);
    MODULOS.push(['sustento', 'Sustento', 'fa-paperclip']);
    const nav = el('nav', 'fv-det-tabs'); nav.setAttribute('role', 'tablist'); nav.setAttribute('aria-label', 'Módulos del ticket');
    const cuerpo = el('div', 'fv-det-cuerpo');
    panel.append(nav, cuerpo);
    let activo = 'ticket';

    const bloque = (titulo, ic) => {
      const s = el('section', 'fv-det-sec'); const h = el('h3', 'fv-det-sec-tit');
      if (ic) h.append(icono(ic)); h.append(el('span', null, titulo)); s.append(h); return s;
    };
    const vacio = texto => el('p', 'fv-det-vacio', texto);
    const cargando = () => { const p = el('p', 'fv-det-cargando'); p.append(icono('fa-spinner'), el('span', null, ' Cargando…')); return p; };
    const textoValor = v => {
      if (v === null || v === undefined) return '';
      if (typeof v === 'object') return JSON.stringify(v);
      return String(v).trim();
    };
    const tablaSimple = (columnas, filas) => {
      const wrap = el('div', 'fv-det-tabla-wrap');
      const table = el('table', 'fv-det-tabla');
      const thead = el('thead'), trh = el('tr');
      columnas.forEach(c => trh.append(el('th', null, c)));
      thead.append(trh);
      const tbody = el('tbody');
      filas.forEach(f => {
        const tr = el('tr');
        f.forEach(v => {
          const td = el('td');
          if (v && v.nodeType) td.append(v);
          else td.textContent = v === '' || v === null || v === undefined ? '—' : String(v);
          tr.append(td);
        });
        tbody.append(tr);
      });
      table.append(thead, tbody); wrap.append(table); return wrap;
    };
    const pedir = async url => {
      try {
        const r = await fetch(url, {credentials: 'same-origin'});
        let j = {}; try { j = await r.json(); } catch (_) {}
        return {ok: r.ok, json: j || {}};
      } catch (_) { return {ok: false, json: {error: 'No se pudo conectar con el servidor.'}}; }
    };

    const renderTicket = () => {
      const frag = el('div', 'fv-det-contenido');
      const grupos = [
        {t: 'Sitio', ic: 'fa-location-dot', re: /sitio|site|fm[_ ]?office|oficina|departamento|provincia|distrito|direcci|ciudad|ubicaci|latitud|longitud|coord|zona|regi/, campos: []},
        {t: 'Técnico', ic: 'fa-user-gear', re: /tecnico|fme|operator|assign|asign|contrata|supervisor|team|coordinador|personal|gestor|beneficiario/, campos: []},
        {t: 'Fechas y SLA', ic: 'fa-clock', re: /fecha|time|hour|dispatch|arrive|complete|closure|submit|create|createtime|target|pause|resume|cierre|inicio|fin|duraci|sla/, campos: []},
        {t: 'Ticket', ic: 'fa-ticket', re: /ticket|wo|task|tipo|type|status|estado|category|categor|fault|prior|level|phase|operate|servicio|motivo|solucion|requiere|correctivo|detalle|observ|operador/, campos: []},
      ];
      const otros = {t: 'Otros datos', ic: 'fa-circle-info', campos: []};
      const omitir = /^(MATERIALES|MANO_OBRA|_)/i;
      for (const [campo, valor] of Object.entries(data)) {
        if (!campo || omitir.test(campo)) continue;
        const v = textoValor(valor);
        if (!v) continue;
        if ((v.startsWith('[') && v.endsWith(']')) || (v.startsWith('{') && v.endsWith('}'))) continue;
        const n = plano(campo);
        (grupos.find(g => g.re.test(n)) || otros).campos.push([campo, v]);
      }
      for (const g of [...grupos, otros]) {
        if (!g.campos.length) continue;
        const sec = bloque(g.t, g.ic);
        const grid = el('div', 'fv-det-grid');
        g.campos.forEach(([campo, valor]) => {
          const c = el('div', 'fv-det-campo' + (valor.length > 110 ? ' fv-det-ancho' : ''));
          c.append(el('span', 'fv-det-label', campo.replace(/_/g, ' ')), el('strong', 'fv-det-valor', valor));
          grid.append(c);
        });
        sec.append(grid); frag.append(sec);
      }
      if (!frag.children.length) frag.append(vacio('Sin datos del ticket.'));
      return frag;
    };

    const pidProyecto = () => Number(document.querySelector('.app-main')?.dataset.proyectoId || 0);
    const apiModulo = async modulo => {
      const r = await pedir('/api/wo/relacionados?wo=' + encodeURIComponent(clave) + '&modulo=' + encodeURIComponent(modulo) + '&proyecto_id=' + encodeURIComponent(pidProyecto()));
      if (!r.ok) throw new Error(r.json.error || 'No se pudo consultar el módulo.');
      return Array.isArray(r.json.lista) ? r.json.lista : [];
    };
    const galeria = urls => {
      const grid = el('div', 'fv-det-fotos');
      urls.forEach(u => {
        const url = typeof u === 'string' ? u : (u && u.url) || '';
        if (!url) return;
        const a = el('a', 'fv-det-foto'); a.href = url; a.target = '_blank'; a.rel = 'noopener';
        const img = el('img'); img.src = url; img.alt = 'Foto'; img.loading = 'lazy'; a.append(img); grid.append(a);
      });
      return grid.children.length ? grid : null;
    };
    const pares = datos => {
      const caja = el('div', 'fv-det-pares');
      datos.filter(([, v]) => v !== '' && v !== null && v !== undefined)
        .forEach(([k, v]) => { const p = el('div'); p.append(el('span', null, k), el('strong', null, String(v))); caja.append(p); });
      return caja;
    };

    const renderMateriales = async () => {
      const frag = el('div', 'fv-det-contenido');
      const lista = await apiModulo('materiales');
      if (!lista.length) { frag.append(vacio('Sin materiales asociados en el módulo Material.')); return frag; }
      const sec = bloque('Materiales del módulo Material', 'fa-boxes-packing');
      sec.append(tablaSimple(['Fecha', 'Tipo', 'Material', 'Cantidad', 'Unidad', 'Guía / OC', 'Tipo Mtto', 'Técnico', 'Estado', 'Foto'],
        lista.map(m => {
          let foto = '';
          if (m.foto_url) { const a = el('a', 'fv-det-link', 'Ver foto'); a.href = m.foto_url; a.target = '_blank'; a.rel = 'noopener'; foto = a; }
          return [m.fecha || '', m.tipo || '', [m.codigo, m.descripcion].filter(Boolean).join(' · '), m.cantidad_texto || m.cantidad || '',
            m.unidad || '', [m.guia, m.oc].filter(Boolean).join(' / '), m.tipo_mtto || '', m.tecnico || '', m.estado || '', foto];
        })));
      frag.append(sec); return frag;
    };

    const renderCajaChica = async () => {
      const frag = el('div', 'fv-det-contenido');
      const lista = await apiModulo('caja_chica');
      if (!lista.length) { frag.append(vacio('Sin solicitudes de Caja Chica relacionadas a este ticket.')); return frag; }
      const sec = bloque('Solicitudes de Caja Chica', 'fa-cash-register');
      const cards = el('div', 'fv-det-cards');
      lista.forEach(s => {
        const card = el('article', 'fv-det-card');
        const head = el('div', 'fv-det-card-cab');
        head.append(el('strong', null, s.codigo || ('Solicitud #' + s.id)), el('span', 'fv-det-badge', s.estado_texto || s.estado || ''));
        card.append(head);
        card.append(pares([['Proyecto', s.proyecto], ['Técnico', s.tecnico], ['Documento', s.documento], ['Site', s.site],
          ['CM / WO', s.wo], ['Motivo', s.motivo], ['Total', s.total ? 'S/ ' + s.total : ''], ['Banco', s.banco],
          ['Cuenta', s.cuenta], ['Creado', s.creado], ['Validado por', s.validado_por], ['Depósito', s.deposito_fecha],
          ['Monto depósito', s.deposito_monto ? 'S/ ' + s.deposito_monto : '']]));
        if (Array.isArray(s.items) && s.items.length) {
          const secItems = el('div', 'fv-det-subseccion');
          secItems.append(el('h4', null, 'Detalle'));
          secItems.append(tablaSimple(['Tipo de gasto', 'Descripción', 'Monto', 'Estado', 'Comprobante', 'Gastado'],
            s.items.map(it => [it.tipo_gasto || '', it.descripcion || '', it.monto || '', it.estado || '',
              [it.ruc, it.comprobante].filter(Boolean).join(' · '), it.monto_gastado || ''])));
          card.append(secItems);
        }
        const fotos = [];
        (s.items || []).forEach(it => { (it.fotos_url || []).forEach(f => fotos.push(f)); (it.evidencias_url || []).forEach(f => fotos.push(f)); });
        (s.fotos_extra || []).forEach(f => fotos.push(f));
        const grid = galeria(fotos);
        if (grid) card.append(el('div', 'fv-det-subseccion'), grid);
        cards.append(card);
      });
      sec.append(cards); frag.append(sec); return frag;
    };

    const renderOperaciones = async () => {
      const frag = el('div', 'fv-det-contenido');
      const lista = await apiModulo('operaciones');
      if (!lista.length) { frag.append(vacio('Sin casos de Operaciones relacionados a este ticket.')); return frag; }
      const sec = bloque('Casos de Operaciones', 'fa-screwdriver-wrench');
      const cards = el('div', 'fv-det-cards');
      lista.forEach(op => {
        const card = el('article', 'fv-det-card');
        const head = el('div', 'fv-det-card-cab');
        head.append(el('strong', null, op.cotizacion || ('Caso #' + op.id)), el('span', 'fv-det-badge', op.estado_texto || op.estado || ''));
        card.append(head);
        card.append(pares([['Cliente', op.cliente_nombre || op.cliente], ['Site', op.site], ['WO', op.wo], ['Motivo', op.motivo],
          ['Monto', op.monto ? 'S/ ' + op.monto : ''], ['Estatus', op.estatus || op.subestado], ['Fecha programada', op.fecha_programada],
          ['Responsable', op.responsable], ['Fecha inicio', op.fecha_inicio], ['Fecha fin', op.fecha_fin],
          ['Observación', op.observacion], ['Casuística', op.casuistica]]));
        if (Array.isArray(op.bitacora) && op.bitacora.length) {
          const sub = el('div', 'fv-det-subseccion'); sub.append(el('h4', null, 'Bitácora'));
          const ul = el('ul', 'fv-det-lista');
          op.bitacora.forEach(ev => ul.append(el('li', null, [ev.fecha, ev.accion, ev.usuario, ev.detalle].filter(Boolean).join(' · '))));
          sub.append(ul); card.append(sub);
        }
        const grid = galeria(op.fotos || []);
        if (grid) { const sub = el('div', 'fv-det-subseccion'); sub.append(el('h4', null, 'Fotos')); sub.append(grid); card.append(sub); }
        cards.append(card);
      });
      sec.append(cards); frag.append(sec); return frag;
    };

    const renderCombustible = async () => {
      const frag = el('div', 'fv-det-contenido');
      const r = await pedir('/api/combustible/por_wo?wo=' + encodeURIComponent(clave));
      if (!r.ok && r.json.error) { frag.append(vacio(r.json.error)); return frag; }
      const movs = Array.isArray(r.json.movimientos) ? r.json.movimientos : [];
      if (!movs.length) { frag.append(vacio('Sin movimientos de combustible asociados a este ticket.')); return frag; }
      let ingreso = 0, gasto = 0;
      movs.forEach(m => {
        const g = parseFloat(String(m['GALONES'] || '0').replace(',', '.')) || 0;
        if (String(m['MOVIMIENTO'] || '').toUpperCase() === 'GASTO') gasto += g; else ingreso += g;
      });
      const sec = bloque('Movimientos de combustible', 'fa-gas-pump');
      const resumen = el('div', 'fv-det-resumen');
      [['Ingresos', ingreso.toFixed(2), '#2563eb'], ['Gastos', gasto.toFixed(2), '#dc2626'], ['Neto', (ingreso - gasto).toFixed(2), ingreso - gasto < 0 ? '#dc2626' : '#16a34a']]
        .forEach(([t, v, color]) => { const c = el('div', 'fv-det-dato'); const val = el('strong', null, v); val.style.color = color; c.append(el('span', null, t), val); resumen.append(c); });
      sec.append(resumen);
      sec.append(tablaSimple(['Fecha', 'Movimiento', 'QR', 'Técnico', 'Zona', 'Galones', 'Factura'],
        movs.map(m => [m['FECHA'] || '', m['MOVIMIENTO'] || '', m['QR ASIGNADO'] || '', m['TECNICO ASIGNADO'] || '', m['ZONA'] || '', m['GALONES'] || '', m['NUMERO FACTURA'] || ''])));
      frag.append(sec); return frag;
    };

    const renderCotizacion = async () => {
      const frag = el('div', 'fv-det-contenido');
      const [rl, rr] = await Promise.all([
        pedir('/api/cotizacion/lista?key=' + encodeURIComponent(clave)),
        pedir('/api/cotizacion/registro?key=' + encodeURIComponent(clave)),
      ]);
      const guardadas = Array.isArray(rl.json.lista) ? rl.json.lista : [];
      const registros = Array.isArray(rr.json.lista) ? rr.json.lista : [];
      if (!guardadas.length && !registros.length) {
        frag.append(vacio((rl.json && rl.json.error) || (rr.json && rr.json.error) || 'Sin cotizaciones asociadas a este ticket.'));
        return frag;
      }
      if (guardadas.length) {
        const sec = bloque('Cotizaciones guardadas', 'fa-hand-holding-dollar');
        const grid = el('div', 'fv-det-cards');
        guardadas.forEach(c => {
          const card = el('article', 'fv-det-card');
          const head = el('div', 'fv-det-card-cab');
          head.append(el('strong', null, c.numero || ('Cotización #' + c.id)));
          if (c.bloqueada) head.append(el('span', 'fv-det-badge', 'Bloqueada'));
          card.append(head);
          const datos = [['Fecha', c.fecha], ['Sitio', c.site], ['Objetivo', c.objetivo || c.nota], ['Cotizado por', c.cotizado_por],
            ['Revisado por', c.revisado_por], ['Formato', c.formato], ['Ítems', Array.isArray(c.items) ? c.items.length : ''],
            ['Materiales', Array.isArray(c.gastos) ? c.gastos.length : ''], ['Mano de obra', Array.isArray(c.mano_obra) ? c.mano_obra.length : '']]
            .filter(([, v]) => v !== '' && v !== null && v !== undefined);
          const dl = el('div', 'fv-det-pares');
          datos.forEach(([k, v]) => { const p = el('div'); p.append(el('span', null, k), el('strong', null, String(v))); dl.append(p); });
          card.append(dl);
          if (Array.isArray(c.items) && c.items.length) {
            const ul = el('ul', 'fv-det-lista');
            c.items.slice(0, 12).forEach(it => {
              const t = typeof it === 'object' && it ? [it.descripcion || it.concepto || it.item || it.nombre || '', it.cantidad, it.precio || it.total || it.importe].filter(v => v !== '' && v !== null && v !== undefined).join(' · ') || JSON.stringify(it) : String(it);
              ul.append(el('li', null, t));
            });
            card.append(ul);
          }
          grid.append(card);
        });
        sec.append(grid); frag.append(sec);
      }
      if (registros.length) {
        const sec = bloque('Cotizaciones registradas en el módulo', 'fa-file-invoice-dollar');
        sec.append(tablaSimple(['N° Cotización', 'Fecha', 'Gestor', 'Site', 'Objetivo', 'WO(s)', 'Subtotal', 'Estado'],
          registros.map(c => [c.numero || '', c.fecha || '', c.gestor || '', c.site || '', c.objetivo || '', c.wos || '', c.sub_total || '', String(c.generada || '') === '1' ? 'Generada' : 'Pendiente'])));
        frag.append(sec);
      }
      return frag;
    };

    const renderRendicion = async () => {
      const frag = el('div', 'fv-det-contenido');
      const appMain = document.querySelector('.app-main');
      const pid = Number(appMain?.dataset.proyectoId || 0);
      const r = await pedir('/api/rendicion/por_wo?key=' + encodeURIComponent(clave) + '&proyecto_id=' + encodeURIComponent(pid));
      if (!r.ok) { frag.append(vacio(r.json.error || 'No se pudieron leer las rendiciones de este ticket.')); return frag; }
      const lista = Array.isArray(r.json.lista) ? r.json.lista : [];
      if (!lista.length) { frag.append(vacio('Sin rendiciones vinculadas a este ticket.')); return frag; }
      const sec = bloque('Rendiciones vinculadas', 'fa-wallet');
      sec.append(tablaSimple(['Código / solicitud', 'Estado', 'Técnico', 'Motivo', 'Monto (S/)', 'Fecha'],
        lista.map(x => [x.codigo || '', x.estado || '', x.tecnico || '', x.motivo || '', x.monto || '', x.fecha || ''])));
      frag.append(sec); return frag;
    };

    const renderEvidencia = () => {
      const frag = el('div', 'fv-det-contenido');
      const parseArr = v => { try { const a = typeof v === 'string' ? JSON.parse(v || '[]') : v; return Array.isArray(a) ? a : []; } catch (_) { return []; } };
      let hay = false;
      [['inicio', 'Inicio', 'fa-play'], ['proceso', 'Proceso', 'fa-gears'], ['cierre', 'Cierre', 'fa-flag-checkered']].forEach(([id, label, ic]) => {
        const fotos = parseArr(data['_EVIDENCIA_' + id.toUpperCase()]).filter(Boolean);
        const bit = String(data['_BITACORA_' + id.toUpperCase()] || '').trim();
        if (!fotos.length && !bit) return;
        hay = true;
        const sec = bloque(label, ic);
        if (bit) sec.append(el('p', 'fv-det-texto', bit));
        if (fotos.length) {
          const grid = el('div', 'fv-det-fotos');
          fotos.forEach((url, i) => {
            const a = el('a', 'fv-det-foto'); a.href = String(url); a.target = '_blank'; a.rel = 'noopener';
            const img = el('img'); img.src = String(url); img.alt = 'Evidencia ' + label + ' ' + (i + 1); img.loading = 'lazy'; a.append(img); grid.append(a);
          });
          sec.append(grid);
        }
        frag.append(sec);
      });
      if (!hay) frag.append(vacio('Sin evidencia registrada para este ticket.'));
      return frag;
    };

    const renderAutin = async () => {
      const frag = el('div', 'fv-det-contenido');
      const r = await pedir('/api/autin/fotos?wo=' + encodeURIComponent(clave));
      if (!r.ok || r.json.success === false) { frag.append(vacio(r.json.error || 'No se pudieron leer las fotos de Autin.')); return frag; }
      const j = r.json;
      if (j.sin_conexion) { frag.append(vacio(j.mensaje || 'Servidor de fotos no disponible.')); return frag; }
      const grupos = j.grupos || {};
      let total = 0;
      const etiquetas = [['llegada', 'Llegada', 'fa-location-dot'], ['completado', 'Completado', 'fa-flag-checkered'], ['salida', 'Salida', 'fa-door-open'], ['suspendido', 'Suspendido', 'fa-pause'], ['otros', 'Otros', 'fa-images']];
      const fotosBase = String(j.fotos_base || '').replace(/\/+$/, ''), qs = String(j.fotos_qs || '');
      const secciones = [];
      etiquetas.forEach(([id, label, ic]) => {
        const arr = Array.isArray(grupos[id]) ? grupos[id] : [];
        if (!arr.length) return;
        total += arr.length;
        const sec = bloque(label, ic);
        const grid = el('div', 'fv-det-fotos');
        arr.forEach(rel => {
          const src = fotosBase ? fotosBase + '/' + String(rel).split('/').map(encodeURIComponent).join('/') + qs
            : '/api/autin/foto?wo=' + encodeURIComponent(clave) + '&f=' + encodeURIComponent(rel);
          const a = el('a', 'fv-det-foto'); a.href = src; a.target = '_blank'; a.rel = 'noopener'; a.title = String(rel);
          const img = el('img'); img.src = src; img.alt = String(rel).split('/').pop() || 'Foto'; img.loading = 'lazy'; a.append(img); grid.append(a);
        });
        sec.append(grid); secciones.push(sec);
      });
      if (!total) { frag.append(vacio(j.mensaje || 'Sin fotos de Autin para este ticket.')); return frag; }
      secciones.forEach(s => frag.append(s));
      return frag;
    };

    const renderSustento = () => {
      const frag = el('div', 'fv-det-contenido');
      const sec = bloque('Sustento del ticket', 'fa-paperclip');
      const wrap = el('div', 'fv-det-sustento');

      const campoTexto = el('div', 'fv-sus-campo');
      campoTexto.append(el('label', 'fv-sus-label', 'Detalle del sustento'));
      const area = el('textarea', 'fv-sus-texto');
      area.placeholder = 'Escribe el sustento o detalle que se requiera para este caso…';
      area.rows = 5; area.setAttribute('aria-label', 'Detalle del sustento');
      campoTexto.append(area);

      const campoFotos = el('div', 'fv-sus-campo');
      campoFotos.append(el('label', 'fv-sus-label', 'Fotos del sustento'));
      const grid = el('div', 'fv-sus-fotos');
      const archivos = [];
      const agregar = el('label', 'fv-sus-add');
      const input = el('input'); input.type = 'file'; input.accept = 'image/*'; input.multiple = true;
      const iconoSubir = icono('fa-cloud-arrow-up');
      agregar.append(iconoSubir, el('strong', null, 'Agregar fotos'), el('span', null, 'PNG, JPG o WEBP · una o varias'), input);

      const pintarFotos = () => {
        grid.replaceChildren();
        archivos.forEach((item, idx) => {
          const fig = el('figure', 'fv-sus-foto');
          const img = el('img'); img.src = item.url; img.alt = item.name; fig.append(img);
          const quitar = el('button'); quitar.type = 'button'; quitar.title = 'Quitar foto'; quitar.setAttribute('aria-label', 'Quitar ' + item.name);
          quitar.append(icono('fa-xmark'));
          quitar.addEventListener('click', () => { URL.revokeObjectURL(item.url); archivos.splice(idx, 1); pintarFotos(); });
          fig.append(quitar);
          grid.append(fig);
        });
        grid.append(agregar);
      };
      input.addEventListener('change', () => {
        [...input.files].filter(f => /^image\//.test(f.type)).forEach(f => archivos.push({file: f, name: f.name, url: URL.createObjectURL(f)}));
        input.value = '';
        pintarFotos();
      });
      pintarFotos();
      campoFotos.append(grid);

      wrap.append(campoTexto, campoFotos, el('p', 'fv-sus-nota', 'Vista previa del sustento. Las fotos seleccionadas se muestran aquí antes de guardar.'));
      sec.append(wrap); frag.append(sec);
      return frag;
    };

    const renderEvidenciaPext = async () => {
      const frag = el('div', 'fv-det-contenido');
      const pid = pidProyecto();
      const r = await pedir('/api/evidencia/pex?key=' + encodeURIComponent(clave) + '&proyecto_id=' + encodeURIComponent(pid));
      if (!r.ok) { frag.append(vacio(r.json.error || 'No se pudo cargar la evidencia del ticket.')); return frag; }
      const j = r.json || {};
      const estado = {
        slots: Array.isArray(j.slots) ? j.slots : [],
        fotos: (Array.isArray(j.fotos) ? j.fotos : []).map(x => String(x || '')),
        obs: (Array.isArray(j.obs) ? j.obs : []).map(x => String(x || '')),
        aplica: (Array.isArray(j.aplica) ? j.aplica : []).map(x => x !== false),
        bloqueado: !!j.bloqueado,
      };
      while (estado.fotos.length < estado.slots.length) estado.fotos.push('');
      while (estado.obs.length < estado.slots.length) estado.obs.push('');
      while (estado.aplica.length < estado.slots.length) estado.aplica.push(true);
      const editable = !estado.bloqueado;
      const sec = bloque('Evidencia fotográfica · Reporte PEXT', 'fa-camera');

      const descargarBlob = (blob, nombre) => {
        const u = URL.createObjectURL(blob), a = el('a'); a.href = u; a.download = nombre;
        document.body.append(a); a.click(); a.remove(); setTimeout(() => URL.revokeObjectURL(u), 1000);
      };
      let tMeta = null;
      const guardarMeta = (inmediato) => {
        const ejecutar = async () => {
          try {
            await fetch('/api/evidencia/pex_reporte', {
              method: 'POST', credentials: 'same-origin',
              headers: {'Content-Type': 'application/json'},
              body: JSON.stringify({key: clave, proyecto_id: pid, obs: estado.obs, aplica: estado.aplica}),
            });
          } catch (_) {}
        };
        if (tMeta) clearTimeout(tMeta);
        if (inmediato) return ejecutar();
        tMeta = setTimeout(ejecutar, 600);
      };
      const aviso = (texto) => { if (window.nucleusAlert) window.nucleusAlert(texto); else alert(texto); };
      const acciones = el('div', 'fv-evi-acciones');
      const estadoTxt = el('span', 'fv-evi-estado', estado.slots.length ? estado.slots.length + ' espacios del reporte' : 'Sin configuración del reporte');
      const botonAccion = (texto, ic, fn) => {
        const b = el('button', 'fv-evi-btn'); b.type = 'button'; b.append(icono(ic), el('span', null, texto));
        b.addEventListener('click', async () => {
          if (b.disabled) return;
          b.disabled = true;
          try { await fn(); } catch (e) { aviso(e.message || 'No se pudo completar la acción.'); }
          finally { b.disabled = false; }
        });
        return b;
      };
      const btnZip = botonAccion('Descargar fotos', 'fa-download', async () => {
        if (!estado.fotos.some(Boolean)) { aviso('No hay fotos cargadas para descargar.'); return; }
        const resp = await fetch('/api/evidencia/zip/' + pid + '/' + encodeURIComponent(clave) + '?solo_fotos=1', {credentials: 'same-origin'});
        if (!resp.ok) { let m = 'No se pudieron descargar las fotos.'; try { m = (await resp.json()).error || m; } catch (_) {} throw Error(m); }
        descargarBlob(await resp.blob(), 'evidencia_' + String(clave).replace(/[^a-zA-Z0-9_-]/g, '_') + '.zip');
      });
      const btnXlsx = botonAccion('Descargar Excel', 'fa-file-excel', async () => {
        if (!estado.fotos.some(Boolean)) { aviso('No hay fotos cargadas para generar el reporte.'); return; }
        await guardarMeta(true);
        const resp = await fetch('/api/evidencia/reporte_xlsx/' + pid + '/' + encodeURIComponent(clave), {credentials: 'same-origin'});
        if (!resp.ok) { let m = 'No se pudo generar el reporte.'; try { m = (await resp.json()).error || m; } catch (_) {} throw Error(m); }
        descargarBlob(await resp.blob(), 'reporte_fotografico_' + String(clave).replace(/[^a-zA-Z0-9_-]/g, '_') + '.xlsx');
      });
      acciones.append(estadoTxt, btnZip, btnXlsx);
      sec.append(acciones);

      const grid = el('div', 'fv-evi-grid');
      const numFoto = tit => { const m = String(tit || '').match(/FOTOGRAFIA\s+(\d+)/i); return m ? parseInt(m[1], 10) : 1000; };
      const subir = async (indice, file) => {
        if (!file) return;
        estadoTxt.textContent = 'Subiendo foto…';
        const fd = new FormData();
        fd.append('key', clave); fd.append('proyecto_id', String(pid)); fd.append('tipo', 'pex');
        fd.append('indice', String(indice)); fd.append('foto', file);
        try {
          const resp = await fetch('/api/evidencia/subir', {method: 'POST', body: fd, credentials: 'same-origin'});
          const res = await resp.json().catch(() => ({}));
          if (!resp.ok || !res.success || !res.url) throw Error(res.error || 'No se pudo subir la foto.');
          estado.fotos[indice] = res.url;
          estadoTxt.textContent = 'Foto guardada.';
          pintar();
        } catch (e) { estadoTxt.textContent = e.message; aviso(e.message); }
      };
      const eliminar = async indice => {
        estadoTxt.textContent = 'Eliminando foto…';
        try {
          const resp = await fetch('/api/evidencia/eliminar', {
            method: 'POST', credentials: 'same-origin', headers: {'Content-Type': 'application/json'},
            body: JSON.stringify({key: clave, tipo: 'pex', indice, proyecto_id: pid}),
          });
          const res = await resp.json().catch(() => ({}));
          if (!resp.ok || !res.success) throw Error(res.error || 'No se pudo eliminar la foto.');
          estado.fotos[indice] = '';
          estadoTxt.textContent = 'Foto eliminada.';
          pintar();
        } catch (e) { estadoTxt.textContent = e.message; aviso(e.message); }
      };

      const pintar = () => {
        grid.replaceChildren();
        if (!estado.slots.length) { grid.append(vacio('No hay configuración del reporte fotográfico PEXT.')); return; }
        const orden = estado.slots.map((s, i) => ({s, i}))
          .sort((a, b) => (numFoto(a.s.titulo) - numFoto(b.s.titulo)) || (a.i - b.i));
        for (const {s, i} of orden) {
          const noAplica = estado.aplica[i] === false;
          const card = el('article', 'fv-evi-slot' + (noAplica ? ' no-aplica' : ''));
          const head = el('div', 'fv-evi-slot-head');
          head.append(el('strong', null, s.titulo || ('FOTOGRAFIA ' + (i + 1))));
          if (editable) {
            const sw = el('label', 'fv-evi-aplica' + (noAplica ? '' : ' on'));
            const chk = document.createElement('input'); chk.type = 'checkbox'; chk.checked = !noAplica;
            chk.addEventListener('change', () => { estado.aplica[i] = chk.checked; guardarMeta(); pintar(); });
            sw.append(chk, el('span', null, noAplica ? 'No aplica' : 'Aplica'));
            head.append(sw);
          }
          card.append(head);
          const foto = el('div', 'fv-evi-foto' + (noAplica ? ' na' : ''));
          if (noAplica) {
            foto.append(el('span', 'fv-evi-na', 'N/A'));
          } else if (estado.fotos[i]) {
            const a = el('a'); a.href = estado.fotos[i]; a.target = '_blank'; a.rel = 'noopener';
            const img = document.createElement('img'); img.src = estado.fotos[i]; img.alt = 'Reporte ' + (i + 1); img.loading = 'lazy';
            a.append(img); foto.append(a);
            if (editable) {
              const del = el('button', 'fv-evi-del'); del.type = 'button'; del.title = 'Eliminar foto'; del.setAttribute('aria-label', 'Eliminar foto');
              del.append(icono('fa-xmark'));
              del.addEventListener('click', ev => { ev.preventDefault(); ev.stopPropagation(); eliminar(i); });
              foto.append(del);
            }
          } else {
            const add = el('label', 'fv-evi-add');
            const inp = document.createElement('input'); inp.type = 'file'; inp.accept = 'image/*'; inp.disabled = !editable;
            inp.addEventListener('change', () => { const f = inp.files && inp.files[0]; inp.value = ''; if (f) subir(i, f); });
            add.append(icono('fa-cloud-arrow-up'), el('strong', null, editable ? 'Subir foto' : 'Sin foto'), el('span', null, 'PNG, JPG o WEBP'), inp);
            foto.append(add);
          }
          card.append(foto);
          const obs = el('label', 'fv-evi-obs');
          obs.append(el('span', null, 'Observaciones'));
          const inpObs = document.createElement('input'); inpObs.type = 'text';
          inpObs.value = estado.obs[i] || s.obs || ''; inpObs.placeholder = 'Describir…';
          inpObs.disabled = !editable || noAplica;
          inpObs.addEventListener('input', () => { estado.obs[i] = inpObs.value; });
          inpObs.addEventListener('change', () => guardarMeta());
          obs.append(inpObs); card.append(obs);
          grid.append(card);
        }
        btnXlsx.disabled = !estado.fotos.some(Boolean);
        btnZip.disabled = !estado.fotos.some(Boolean);
      };
      pintar();
      sec.append(grid);
      frag.append(sec);
      return frag;
    };

    const renderTab = async tab => {
      cuerpo.replaceChildren(cargando());
      let contenido;
      try {
        if (tab === 'ticket') contenido = renderTicket();
        else if (tab === 'materiales') contenido = await renderMateriales();
        else if (tab === 'cotizacion') contenido = await renderCotizacion();
        else if (tab === 'caja_chica') contenido = await renderCajaChica();
        else if (tab === 'operaciones') contenido = await renderOperaciones();
        else if (tab === 'evidencia') contenido = await renderEvidenciaPext();
        else if (tab === 'sustento') contenido = renderSustento();
      } catch (e) { contenido = vacio('No se pudo cargar esta sección.'); }
      if (activo !== tab) return;
      cuerpo.replaceChildren(contenido || vacio('Sin datos.'));
      cuerpo.scrollTop = 0;
    };
    const tabBotones = {};
    const ir = tab => {
      activo = tab;
      Object.entries(tabBotones).forEach(([id, b]) => { const on = id === tab; b.classList.toggle('activo', on); b.setAttribute('aria-selected', String(on)); });
      renderTab(tab);
    };
    MODULOS.forEach(([id, label, ic]) => {
      const b = el('button', 'fv-det-tab'); b.type = 'button'; b.setAttribute('role', 'tab');
      b.append(icono(ic), el('span', null, label));
      b.addEventListener('click', () => ir(id));
      tabBotones[id] = b; nav.append(b);
    });
    document.body.append(overlay);
    ir('ticket');
    return true;
  }

  window.FlmDetalleLectura = {abrir: abrirDetalleLectura};
})();
