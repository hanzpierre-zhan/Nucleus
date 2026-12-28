/* Pedir material desde Nucleus Mobile: varios materiales por pedido. */
(() => {
  'use strict';
  const $ = id => document.getElementById(id);
  const formulario = $('mat-pedido-form');
  if (!formulario) return;
  const caja = $('mat-pedido-items');
  const plantilla = $('mat-pedido-item-plantilla');
  const mensaje = $('mat-pedido-mensaje');
  const avisar = (texto, tipo) => {
    if (!mensaje) return;
    mensaje.hidden = !texto;
    mensaje.textContent = texto || '';
    mensaje.className = 'mat-movil-mensaje' + (tipo ? ' ' + tipo : '');
  };
  const renumerar = () => {
    const nodos = [...caja.querySelectorAll('[data-pedido-item]')];
    nodos.forEach((nodo, i) => {
      nodo.querySelector('[data-pedido-titulo]').textContent = 'Material ' + (i + 1);
      nodo.querySelector('[data-pedido-quitar]').hidden = nodos.length === 1;
    });
  };
  const crearItem = () => {
    const nodo = plantilla.content.firstElementChild.cloneNode(true);
    const select = nodo.querySelector('[data-pedido-material]');
    const unidad = nodo.querySelector('[data-pedido-unidad]');
    const cantidad = nodo.querySelector('[data-pedido-cantidad]');
    const actualizar = () => {
      const op = select.selectedOptions[0];
      const u = op?.dataset.unidad || '';
      unidad.textContent = u ? 'Unidad: ' + u : 'según la unidad del material';
      cantidad.placeholder = u ? '0 ' + u : '0';
    };
    select.addEventListener('change', actualizar);
    nodo.querySelector('[data-pedido-quitar]').addEventListener('click', () => {
      if (caja.querySelectorAll('[data-pedido-item]').length > 1) {
        nodo.remove();
        renumerar();
      }
    });
    caja.appendChild(nodo);
    renumerar();
    actualizar();
    return nodo;
  };
  $('mat-pedido-agregar')?.addEventListener('click', () => {
    const nodo = crearItem();
    nodo.querySelector('[data-pedido-material]')?.focus();
  });
  crearItem();

  formulario.addEventListener('submit', async (evento) => {
    evento.preventDefault();
    if (!formulario.reportValidity()) return;
    const items = [];
    const vistos = new Set();
    for (const nodo of caja.querySelectorAll('[data-pedido-item]')) {
      const select = nodo.querySelector('[data-pedido-material]');
      const cantidad = nodo.querySelector('[data-pedido-cantidad]');
      const material = select.value;
      const numero = Number(String(cantidad.value || '').replace(',', '.'));
      if (!material || !(numero > 0)) {
        avisar('Completa el material y una cantidad mayor a cero.', 'error');
        return;
      }
      if (vistos.has(material)) {
        avisar('El mismo material está repetido; úsalo una sola vez.', 'error');
        return;
      }
      vistos.add(material);
      items.push({material, cantidad: String(cantidad.value).trim()});
    }
    const boton = formulario.querySelector('button[type="submit"]');
    const original = boton ? boton.innerHTML : '';
    if (boton) { boton.disabled = true; boton.textContent = 'Enviando…'; }
    avisar('', '');
    try {
      const datos = new FormData();
      datos.append('csrf', formulario.querySelector('input[name="csrf"]').value);
      datos.append('fecha', formulario.querySelector('input[name="fecha"]').value);
      datos.append('site', valorSite());
      datos.append('nota', formulario.querySelector('input[name="nota"]').value);
      datos.append('items', JSON.stringify(items));
      const respuesta = await fetch(formulario.action, {method: 'POST', body: datos, headers: {Accept: 'application/json'}});
      const resultado = await respuesta.json().catch(() => ({}));
      if (respuesta.status === 401) { avisar(resultado.error || 'Tu sesión venció. Vuelve a ingresar.', 'error'); return; }
      if (!respuesta.ok || !resultado.success) { avisar(resultado.error || 'No se pudo enviar el pedido.', 'error'); return; }
      const url = new URL(window.location.href);
      url.searchParams.set('ok', '1');
      window.location.assign(url.toString());
    } catch (_) {
      avisar('No hay conexión. Revisa tu señal e intenta de nuevo.', 'error');
    } finally {
      if (boton) { boton.disabled = false; boton.innerHTML = original; }
    }
  });

  // Desplegable de sites del proyecto; permite escribir uno fuera de la lista.
  const site = $('mat-pedido-site');
  const valorSite = () => (site?.value.trim() || '');
  if (site) {
    const caja = site.closest('[data-mat-combo]');
    const boton = caja?.querySelector('[data-combo-toggle]');
    const lista = caja?.querySelector('[data-combo-lista]');
    let turno = 0, temporizador = null;
    const cerrar = () => { if (lista) lista.hidden = true; caja?.classList.remove('abierto'); site.setAttribute('aria-expanded', 'false'); };
    const pintar = (valores, texto) => {
      if (!lista) return;
      lista.replaceChildren();
      if (!valores.length) {
        const vacio = document.createElement('p');
        vacio.className = 'mat-combo-vacio';
        vacio.textContent = texto.trim() ? 'No está en la lista. Puedes dejarlo escrito.' : 'Sin resultados para tu proyecto.';
        lista.append(vacio);
        return;
      }
      for (const valor of valores) {
        const opcion = document.createElement('button');
        opcion.type = 'button';
        opcion.setAttribute('role', 'option');
        opcion.textContent = valor;
        opcion.addEventListener('mousedown', (evento) => evento.preventDefault());
        opcion.addEventListener('click', () => { site.value = valor; cerrar(); });
        lista.append(opcion);
      }
    };
    const abrir = async () => {
      if (!lista) return;
      lista.hidden = false; caja.classList.add('abierto'); site.setAttribute('aria-expanded', 'true');
      const t = ++turno, texto = site.value.trim();
      const cargando = document.createElement('p');
      cargando.className = 'mat-combo-vacio'; cargando.textContent = 'Buscando…';
      lista.replaceChildren(cargando);
      let valores = [];
      try {
        const url = new URL('/mobile/material/sites', window.location.origin);
        if (texto) url.searchParams.set('q', texto);
        const r = await fetch(url, {headers: {Accept: 'application/json'}});
        if (r.ok) valores = (await r.json()).sitios || [];
      } catch (_) {}
      if (t !== turno) return;
      pintar(valores, texto);
    };
    site.addEventListener('focus', abrir);
    site.addEventListener('input', () => { clearTimeout(temporizador); temporizador = setTimeout(abrir, 250); });
    site.addEventListener('keydown', (evento) => { if (evento.key === 'Escape') cerrar(); });
    boton?.addEventListener('click', (evento) => {
      evento.preventDefault();
      if (lista && !lista.hidden) { cerrar(); return; }
      site.focus();
      if (lista?.hidden) abrir();
    });
    document.addEventListener('click', (evento) => { if (caja?.isConnected && !caja.contains(evento.target)) cerrar(); });
  }
})();
