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
      datos.append('site', formulario.querySelector('input[name="site"]').value);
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

  // Sugerencia de sites del proyecto (si hay conexión).
  const site = $('mat-pedido-site');
  const lista = $('mat-pedido-sites');
  if (site && lista) {
    let temporizador = null;
    const cargar = async (texto) => {
      try {
        const url = new URL('/mobile/material/sites', window.location.origin);
        if (texto) url.searchParams.set('q', texto);
        const r = await fetch(url, {headers: {Accept: 'application/json'}});
        if (!r.ok) return;
        const datos = await r.json();
        lista.replaceChildren();
        for (const nombre of datos.sitios || []) {
          const op = document.createElement('option');
          op.value = nombre;
          lista.appendChild(op);
        }
      } catch (_) { /* sin conexión */ }
    };
    site.addEventListener('focus', () => cargar(site.value.trim()));
    site.addEventListener('input', () => {
      clearTimeout(temporizador);
      temporizador = setTimeout(() => cargar(site.value.trim()), 250);
    });
  }
})();
