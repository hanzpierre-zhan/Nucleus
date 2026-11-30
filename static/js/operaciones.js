/* Operaciones: tablero de técnicos (resumen, gráficos con su número fijo, tabla por zona y mapeo con Dataper). */
(() => {
  const D = JSON.parse(document.getElementById('op-data').textContent);
  const csrf = document.currentScript.dataset.csrf;
  const $ = id => document.getElementById(id);
  const el = (tag, cls, texto) => { const n = document.createElement(tag); if (cls) n.className = cls; if (texto != null) n.textContent = texto; return n; };
  const icono = nombre => { const i = el('i', 'fa-solid ' + nombre); i.setAttribute('aria-hidden', 'true'); return i; };
  const leer = (k, def) => { try { return localStorage.getItem(k) ?? def; } catch (_) { return def; } };
  const guardar = (k, v) => { try { localStorage.setItem(k, v); } catch (_) {} };

  const ESTADOS = ['Sin ticket', 'Asignado', 'Aceptado', 'En ruta', 'En sitio'];
  const CLASE_ESTADO = {'Sin ticket': 'rojo', 'Asignado': 'gris', 'Aceptado': 'azul', 'En ruta': 'azul', 'En sitio': 'verde'};
  const CLASE_ALERTA = {'Sin trabajo': 'rojo', '+24 h': 'rojo', 'Lento': 'ambar'};
  let soloAlertas = leer('op-solo-alertas', '0') === '1';
  let quitarFuera = leer('op-quitar-fuera', '0') === '1';

  // ── Filtros ──
  const zonas = [...new Set(D.filas.map(f => f.zona))].sort((a, b) => a.localeCompare(b, 'es'));
  zonas.forEach(z => $('op-zona').append(new Option(z, z)));
  $('op-zona').value = leer('op-zona', '');
  if (!zonas.includes($('op-zona').value)) $('op-zona').value = '';
  const marcar = (b, v) => b.setAttribute('aria-pressed', String(v));
  marcar($('op-solo-alertas'), soloAlertas); marcar($('op-quitar-fuera'), quitarFuera);
  $('op-solo-alertas').addEventListener('click', () => { soloAlertas = !soloAlertas; guardar('op-solo-alertas', soloAlertas ? '1' : '0'); marcar($('op-solo-alertas'), soloAlertas); pintar(); });
  $('op-quitar-fuera').addEventListener('click', () => { quitarFuera = !quitarFuera; guardar('op-quitar-fuera', quitarFuera ? '1' : '0'); marcar($('op-quitar-fuera'), quitarFuera); pintar(); });
  $('op-zona').addEventListener('change', () => { guardar('op-zona', $('op-zona').value); pintar(); });
  $('op-buscar').addEventListener('input', pintar);

  const base = () => {
    const zona = $('op-zona').value, q = $('op-buscar').value.trim().toUpperCase();
    return D.filas.filter(f => (!zona || f.zona === zona) && (!quitarFuera || f.en_dataper)
      && (!q || [f.nombre, f.ticket, f.site, f.cargo].join(' ').toUpperCase().includes(q)));
  };

  // ── Resumen ──
  function kpis(filas) {
    const n = filas.length, hoy = filas.reduce((t, f) => t + f.hoy, 0);
    const cuenta = a => filas.filter(f => f.alerta === a).length;
    const datos = [
      ['Técnicos', n, ''], ['Sin trabajo', cuenta('Sin trabajo'), 'rojo'], ['Ticket +24 h', cuenta('+24 h'), 'rojo'],
      ['Lento (≥ ' + D.umbral.lento + ' h)', cuenta('Lento'), 'ambar'], ['Atendidos hoy', hoy, 'verde'],
      ['Promedio hoy por técnico', n ? (hoy / n).toFixed(1) : '0', ''],
    ];
    $('op-kpis').replaceChildren(...datos.map(([t, v, c]) => { const k = el('div', 'op-kpi ' + c); k.append(el('span', null, t), el('strong', null, String(v))); return k; }));
  }

  function barras(titulo, items, color) {
    const card = el('article', 'op-card op-grafico');
    card.append(el('h2', null, titulo));
    const max = Math.max(1, ...items.map(i => i[1]));
    const lista = el('div', 'op-barras');
    items.forEach(([etiqueta, valor, clase]) => {
      const fila = el('div', 'op-barra');
      const pista = el('span', 'op-pista'), relleno = el('span', 'op-relleno ' + (clase || color || ''));
      relleno.style.width = (valor / max * 100) + '%';
      pista.append(relleno);
      fila.append(el('span', 'op-etiqueta', etiqueta), pista, el('b', null, String(valor)));
      lista.append(fila);
    });
    if (!items.length) lista.append(el('p', 'op-vacio', 'Sin datos.'));
    card.append(lista);
    return card;
  }

  function graficos(filas) {
    const porEstado = ESTADOS.map(e => [e, filas.filter(f => f.estado === e).length, e === 'Sin ticket' ? 'rojo' : 'azul']);
    const conTicket = filas.filter(f => f.horas_max != null);
    const tiempos = [
      ['Menos de ' + D.umbral.lento + ' h', conTicket.filter(f => f.horas_max < D.umbral.lento).length, 'verde'],
      [D.umbral.lento + ' a ' + D.umbral.limite + ' h', conTicket.filter(f => f.horas_max >= D.umbral.lento && f.horas_max < D.umbral.limite).length, 'ambar'],
      ['Más de ' + D.umbral.limite + ' h', conTicket.filter(f => f.horas_max >= D.umbral.limite).length, 'rojo'],
    ];
    const hoyZona = {};
    filas.forEach(f => { hoyZona[f.zona] = (hoyZona[f.zona] || 0) + f.hoy; });
    const zonasHoy = Object.entries(hoyZona).sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0], 'es')).map(([z, v]) => [z, v, 'azul']);
    $('op-graficos').replaceChildren(barras('Técnicos por estado', porEstado), barras('Ticket más antiguo abierto', tiempos), barras('Atendidos hoy por zona', zonasHoy));
  }

  // ── Tabla por zona ──
  const pastilla = (texto, clase) => el('span', 'op-pill ' + clase, texto);
  function pintar() {
    let filas = base();
    kpis(filas); graficos(filas);
    if (soloAlertas) filas = filas.filter(f => f.alerta);
    const cuerpo = $('op-filas');
    cuerpo.replaceChildren();
    if (!filas.length) { const tr = el('tr'); const td = el('td', 'op-vacio', 'Ningún técnico coincide con los filtros.'); td.colSpan = 9; tr.append(td); cuerpo.append(tr); return; }
    const grupos = new Map();
    filas.forEach(f => { if (!grupos.has(f.zona)) grupos.set(f.zona, []); grupos.get(f.zona).push(f); });
    for (const [zona, lista] of grupos) {
      lista.forEach((f, i) => {
        const tr = el('tr', (f.alerta ? 'op-alerta-' + CLASE_ALERTA[f.alerta] : '') + (i === 0 ? ' op-inicio-zona' : ''));
        if (i === 0) { const z = el('th', 'op-zona', zona); z.scope = 'rowgroup'; z.rowSpan = lista.length; tr.append(z); }
        const nombre = el('td', 'op-nombre');
        nombre.append(el('span', null, f.nombre));
        if (!f.en_dataper) nombre.append(pastilla('No está en Dataper', 'gris'));
        const ticket = el('td');
        if (f.ticket) {
          ticket.append(el('span', 'op-ticket', f.ticket), el('small', null, [f.tipo, f.site].filter(Boolean).join(' · ')));
          if (f.suspendido) ticket.append(pastilla('Suspendido', 'gris'));
        } else ticket.append(el('small', null, f.ultimo_cierre ? 'Último cierre: ' + f.ultimo_cierre : 'Sin tickets recientes'));
        const tiempo = el('td', 'op-tiempo');
        if (f.ticket) {
          tiempo.append(el('span', f.horas >= D.umbral.limite ? 'rojo' : f.horas >= D.umbral.lento ? 'ambar' : '', f.tiempo));
          if (f.abiertos > 1 && f.tiempo_max !== f.tiempo) tiempo.append(el('small', null, 'Más antiguo: ' + f.tiempo_max));
        } else if (f.libre) tiempo.append(el('span', 'rojo', 'Libre ' + f.libre));
        const alerta = el('td');
        if (f.alerta) alerta.append(pastilla(f.alerta, CLASE_ALERTA[f.alerta]));
        tr.append(nombre, el('td', 'op-cargo', f.cargo || '—'), (() => { const td = el('td'); td.append(pastilla(f.estado, CLASE_ESTADO[f.estado])); return td; })(),
          ticket, tiempo, el('td', 'op-num-celda', String(f.abiertos)), el('td', 'op-num-celda', String(f.hoy)), alerta);
        cuerpo.append(tr);
      });
    }
  }

  // ── Mapeo con Dataper ──
  const porTexto = new Map(D.personas.map(p => [p.nombre + ' · ' + p.documento, p.documento]));
  async function enviar(nombre, documento, boton) {
    boton.disabled = true;
    try {
      const r = await fetch('/analytics/operaciones/mapeo', {method: 'POST', headers: {'Content-Type': 'application/json', 'X-CSRF-Token': csrf}, body: JSON.stringify({nombre, documento})});
      const j = await r.json().catch(() => ({}));
      if (!r.ok) throw new Error(j.error || 'No se pudo guardar. Actualiza la página e intenta de nuevo.');
      location.reload();
    } catch (e) { boton.disabled = false; alert(e.message); }
  }
  function mapeo() {
    const cuerpo = $('op-mapeo-cuerpo');
    cuerpo.replaceChildren();
    D.sin_cruzar.forEach(nombre => {
      const fila = el('div', 'op-mapeo-fila');
      const entrada = Object.assign(el('input'), {type: 'search', placeholder: 'Buscar persona en Dataper'});
      entrada.setAttribute('list', 'op-personas'); entrada.setAttribute('aria-label', 'Persona de Dataper para ' + nombre);
      const error = el('small', 'op-error');
      const ok = el('button', 'op-boton verde'); ok.type = 'button'; ok.append(icono('fa-link'), ' Mapear');
      ok.addEventListener('click', () => {
        const doc = porTexto.get(entrada.value.trim());
        if (!doc) { error.textContent = 'Elige una persona de la lista.'; entrada.focus(); return; }
        enviar(nombre, doc, ok);
      });
      entrada.addEventListener('input', () => { error.textContent = ''; });
      const fuera = el('button', 'op-boton'); fuera.type = 'button'; fuera.append(icono('fa-user-slash'), ' No es nuestro');
      fuera.addEventListener('click', () => { if (confirm(nombre + ' no volverá a salir en Operaciones. ¿Continuar?')) enviar(nombre, '__fuera__', fuera); });
      fila.append(el('span', 'op-mapeo-nombre', nombre), entrada, ok, fuera, error);
      cuerpo.append(fila);
    });
    if (!D.sin_cruzar.length) cuerpo.append(el('p', 'op-vacio', 'Todos los técnicos de los tickets están en Dataper.'));
    const extra = (titulo, items, texto, accion) => {
      if (!items.length) return;
      const det = el('details', 'op-mapeo-extra');
      det.append(el('summary', null, titulo + ' (' + items.length + ')'));
      items.forEach(item => {
        const fila = el('div', 'op-mapeo-fila');
        const b = el('button', 'op-boton'); b.type = 'button'; b.append(icono('fa-rotate-left'), ' ' + accion);
        b.addEventListener('click', () => enviar(item.nombre || item, '', b));
        fila.append(el('span', 'op-mapeo-nombre', texto(item)), b);
        det.append(fila);
      });
      cuerpo.append(det);
    };
    extra('Ya mapeados', D.mapeados, m => m.nombre + ' → ' + (m.persona || m.documento), 'Quitar mapeo');
    extra('Marcados como no nuestros', D.ocultos, n => n, 'Volver a mostrar');
  }
  $('op-mapeo-plegar').addEventListener('click', e => {
    const b = e.currentTarget, abierto = b.getAttribute('aria-expanded') === 'true';
    b.setAttribute('aria-expanded', String(!abierto)); $('op-mapeo-cuerpo').hidden = abierto;
    b.querySelector('i').className = 'fa-solid ' + (abierto ? 'fa-chevron-down' : 'fa-chevron-up');
  });

  mapeo();
  pintar();
})();
