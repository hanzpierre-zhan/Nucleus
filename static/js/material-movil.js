/* Material en Nucleus Mobile: varios materiales por envío, cada uno con su foto. */
(() => {
  'use strict';
  const $ = (id) => document.getElementById(id);
  const formulario = $('mat-movil-form');
  if (!formulario) return;

  const itemsCaja = $('mat-movil-items');
  const plantilla = $('mat-movil-item-plantilla');
  const mensaje = $('mat-movil-mensaje');
  const lista = $('mat-movil-registros');
  const agregarBoton = $('mat-movil-agregar');

  const avisar = (texto, tipo) => {
    if (!mensaje) return;
    mensaje.hidden = !texto;
    mensaje.textContent = texto || '';
    mensaje.className = 'mat-movil-mensaje' + (tipo ? ' ' + tipo : '');
  };

  const fecha = (texto) => {
    if (!texto || texto.length < 10) return texto || '';
    return texto.slice(8, 10) + '/' + texto.slice(5, 7) + '/' + texto.slice(0, 4);
  };

  const agregarRegistro = (registro, urlFoto) => {
    const articulo = document.createElement('article');
    articulo.className = 'card mat-movil-registro';
    const caja = document.createElement('div');
    const titulo = document.createElement('strong');
    titulo.textContent = registro.descripcion || '';
    const detalle = document.createElement('span');
    detalle.textContent = `${registro.cantidad_texto || registro.cantidad} ${registro.unidad || ''} · ${registro.tipo_mtto || ''} · ${fecha(registro.fecha)}`;
    const sub = document.createElement('small');
    sub.textContent = [registro.site, registro.ticket].filter(Boolean).join(' · ');
    caja.append(titulo, detalle, sub);
    articulo.appendChild(caja);
    if (urlFoto) {
      const enlace = document.createElement('a');
      enlace.href = urlFoto;
      enlace.target = '_blank';
      enlace.rel = 'noopener';
      enlace.textContent = 'Ver foto';
      articulo.appendChild(enlace);
    }
    $('mat-movil-vacio')?.remove();
    lista.prepend(articulo);
    while (lista.children.length > 20) lista.lastElementChild.remove();
  };

  function renumerar() {
    const nodos = [...itemsCaja.children];
    nodos.forEach((nodo, i) => {
      nodo.querySelector('[data-item-titulo]').textContent = 'Material ' + (i + 1);
      const quitar = nodo.querySelector('[data-item-quitar]');
      quitar.hidden = nodos.length === 1;
    });
  }

  function crearItem() {
    const nodo = plantilla.content.firstElementChild.cloneNode(true);
    const seleccion = nodo.querySelector('[data-item-material]');
    const cantidad = nodo.querySelector('[data-item-cantidad]');
    const unidad = nodo.querySelector('[data-item-unidad]');
    const codigoDato = nodo.querySelector('[data-item-codigo]');
    const tipoDato = nodo.querySelector('[data-item-tipo]');
    const unidadDato = nodo.querySelector('[data-item-unidad-dato]');
    const disponibleDato = nodo.querySelector('[data-item-disponible]');
    const foto = nodo.querySelector('[data-item-foto]');
    const textoFoto = nodo.querySelector('[data-item-foto-texto]');
    const previa = nodo.querySelector('[data-item-previa]');

    const actualizar = () => {
      const opcion = seleccion.selectedOptions[0];
      const medida = opcion?.dataset.unidad || '';
      unidad.textContent = medida ? 'Unidad: ' + medida : 'según la unidad del material';
      cantidad.placeholder = medida ? '0 ' + medida : '0';
      if (codigoDato) codigoDato.textContent = opcion?.dataset.codigo || '—';
      if (tipoDato) tipoDato.textContent = opcion?.dataset.tipo || '—';
      if (unidadDato) unidadDato.textContent = medida || '—';
      if (disponibleDato) {
        disponibleDato.textContent = opcion?.dataset.disponible !== undefined
          ? (opcion.dataset.disponible + (medida ? ' ' + medida : '')) : '—';
      }
      if (opcion?.dataset.disponible !== undefined) cantidad.max = opcion.dataset.disponible;
      else cantidad.removeAttribute('max');
    };

    seleccion.addEventListener('change', actualizar);

    foto.addEventListener('change', () => {
      const archivo = foto.files && foto.files[0];
      if (!archivo) {
        previa.hidden = true;
        previa.removeAttribute('src');
        textoFoto.textContent = '📷 Tomar o elegir foto';
        return;
      }
      textoFoto.textContent = archivo.name.length > 40 ? archivo.name.slice(0, 37) + '…' : archivo.name;
      const url = URL.createObjectURL(archivo);
      previa.src = url;
      previa.hidden = false;
      previa.onload = () => URL.revokeObjectURL(url);
    });

    nodo.querySelector('[data-item-quitar]').addEventListener('click', () => {
      if (itemsCaja.children.length === 1) return;
      nodo.remove();
      renumerar();
    });

    itemsCaja.appendChild(nodo);
    renumerar();
    actualizar();
    return nodo;
  }

  agregarBoton?.addEventListener('click', () => {
    const nodo = crearItem();
    nodo.querySelector('[data-item-material]')?.focus();
    nodo.scrollIntoView({block: 'center', behavior: 'smooth'});
  });
  crearItem();

  formulario.addEventListener('submit', async (evento) => {
    evento.preventDefault();
    if (!formulario.reportValidity()) return;
    const boton = formulario.querySelector('button[type="submit"]');
    const original = boton ? boton.innerHTML : '';
    const nodos = [...itemsCaja.querySelectorAll('[data-mat-item]')];
    const datos = new FormData();
    datos.append('csrf', formulario.querySelector('input[name="csrf"]').value);
    datos.append('fecha', formulario.querySelector('input[name="fecha"]').value);
    const tipo = formulario.querySelector('input[name="tipo_mtto"]:checked');
    datos.append('tipo_mtto', tipo ? tipo.value : '');
    datos.append('site', formulario.querySelector('input[name="site"]').value);
    datos.append('ticket', formulario.querySelector('input[name="ticket"]').value);
    const items = [];
    const usados = new Set();
    for (const nodo of nodos) {
      const seleccion = nodo.querySelector('[data-item-material]');
      const entradaCantidad = nodo.querySelector('[data-item-cantidad]');
      const material = seleccion.value;
      const cantidadTexto = String(entradaCantidad.value || '').replace(',', '.');
      const cantidadNumero = Number(cantidadTexto);
      if (!material || !(cantidadNumero > 0)) {
        avisar('Completa el material y una cantidad mayor a cero.', 'error');
        return;
      }
      if (usados.has(material)) {
        avisar('El mismo material está repetido; úsalo una sola vez.', 'error');
        return;
      }
      usados.add(material);
      const disponible = Number(seleccion.selectedOptions[0]?.dataset.disponible || 0);
      if (cantidadNumero > disponible + 1e-9) {
        avisar(`Solo tienes ${disponible} disponible de ${seleccion.selectedOptions[0]?.textContent || 'ese material'}.`, 'error');
        return;
      }
      items.push({material, cantidad: String(entradaCantidad.value).trim()});
    }
    nodos.forEach((nodo, i) => {
      const archivo = nodo.querySelector('[data-item-foto]').files[0];
      if (archivo) datos.append('foto_' + i, archivo);
    });
    datos.append('items', JSON.stringify(items));

    if (boton) {
      boton.disabled = true;
      boton.textContent = 'Guardando…';
    }
    avisar('', '');
    try {
      const respuesta = await fetch(formulario.action, {
        method: 'POST',
        body: datos,
        headers: { Accept: 'application/json' },
      });
      const resultado = await respuesta.json().catch(() => ({}));
      if (respuesta.status === 401) {
        avisar(resultado.error || 'Tu sesión venció. Vuelve a ingresar.', 'error');
        return;
      }
      if (!respuesta.ok || !resultado.success) {
        avisar(resultado.error || 'No se pudieron guardar los materiales.', 'error');
        return;
      }
      (resultado.registros || []).forEach((registro, i) => {
        agregarRegistro(registro, (resultado.fotos || [])[i]);
      });
      // Vuelve al inicio de Nucleus Mobile con el aviso de registro.
      window.location.assign('/mobile?ok=liquidacion');
      return;
    } catch (_) {
      avisar('No hay conexión. Revisa tu señal e intenta de nuevo.', 'error');
    } finally {
      if (boton) {
        boton.disabled = false;
        boton.innerHTML = original;
      }
    }
  });

  // ── Sitios del proyecto y CM/PM sugerido ──
  const site = $('mat-movil-site');
  const sugerencias = $('mat-sites-movil');
  const ticket = $('mat-movil-ticket');
  const sugerenciasTicket = $('mat-tickets-movil');

  const cargarSites = async (texto) => {
    try {
      const url = new URL('/mobile/material/sites', window.location.origin);
      if (texto) url.searchParams.set('q', texto);
      const respuesta = await fetch(url, { headers: { Accept: 'application/json' } });
      if (!respuesta.ok) return;
      const datos = await respuesta.json();
      sugerencias.replaceChildren();
      for (const nombre of datos.sitios || []) {
        const opcion = document.createElement('option');
        opcion.value = nombre;
        sugerencias.appendChild(opcion);
      }
    } catch (_) { /* sin conexión: el campo sigue libre */ }
  };

  const cargarTickets = async (sitio, llenar) => {
    if (!ticket || !sugerenciasTicket) return;
    try {
      const url = new URL('/mobile/material/tickets', window.location.origin);
      if (sitio) url.searchParams.set('site', sitio);
      const respuesta = await fetch(url, { headers: { Accept: 'application/json' } });
      if (!respuesta.ok) return;
      const datos = await respuesta.json();
      sugerenciasTicket.replaceChildren();
      for (const numero of datos.tickets || []) {
        const opcion = document.createElement('option');
        opcion.value = numero;
        sugerenciasTicket.appendChild(opcion);
      }
      if (llenar && !ticket.value.trim() && (datos.tickets || []).length) {
        ticket.value = datos.tickets[0];
      }
    } catch (_) { /* sin conexión */ }
  };

  if (site && sugerencias) {
    let ultimo = null;
    let temporizador = null;
    site.addEventListener('focus', () => {
      if (ultimo === '') return;
      ultimo = '';
      cargarSites('');
    });
    site.addEventListener('input', () => {
      clearTimeout(temporizador);
      temporizador = setTimeout(() => {
        const texto = site.value.trim();
        if (texto === ultimo) return;
        ultimo = texto;
        cargarSites(texto);
        cargarTickets(texto, true);
      }, 250);
    });
  }
  if (ticket && sugerenciasTicket) {
    let temporizador = null;
    ticket.addEventListener('focus', () => cargarTickets(site?.value.trim() || '', false));
    ticket.addEventListener('input', () => {
      clearTimeout(temporizador);
      temporizador = setTimeout(() => cargarTickets(site?.value.trim() || '', false), 250);
    });
  }
})();
