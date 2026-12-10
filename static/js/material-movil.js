/* Material en Nucleus Mobile: un material por envío, con foto obligatoria. */
(() => {
  'use strict';
  const $ = (id) => document.getElementById(id);
  const formulario = $('mat-movil-form');
  if (!formulario) return;

  const foto = $('mat-movil-foto');
  const previa = $('mat-movil-previa');
  const textoFoto = $('mat-movil-foto-texto');
  const mensaje = $('mat-movil-mensaje');
  const lista = $('mat-movil-registros');
  const buscar = $('mat-movil-buscar');
  const seleccion = $('mat-movil-material');

  buscar?.addEventListener('input', () => {
    const texto = buscar.value.trim().toLowerCase();
    for (const opcion of seleccion.options) {
      if (!opcion.value) continue;
      opcion.hidden = Boolean(texto) && !(opcion.dataset.texto || opcion.textContent.toLowerCase()).includes(texto);
    }
    if (seleccion.selectedOptions[0]?.hidden) seleccion.value = '';
  });

  // La cantidad se pide en la unidad del material (kg, paquete de 100, UND…).
  const unidadNota = $('mat-movil-unidad');
  const detalleMaterial = $('mat-movil-material-detalle');
  const cantidad = $('mat-movil-cantidad');
  const actualizarUnidad = () => {
    const opcion = seleccion.selectedOptions[0];
    const unidad = opcion?.dataset.unidad || '';
    if (unidadNota) unidadNota.textContent = unidad ? 'Unidad: ' + unidad : 'según la unidad del material';
    if (cantidad) cantidad.placeholder = unidad ? '0 ' + unidad : '0';
    if (detalleMaterial) {
      detalleMaterial.textContent = opcion?.value
        ? opcion.textContent.trim()
        : 'Elige un material para ver su detalle.';
    }
  };
  seleccion?.addEventListener('change', actualizarUnidad);
  actualizarUnidad();

  const avisar = (texto, tipo) => {
    if (!mensaje) return;
    mensaje.hidden = !texto;
    mensaje.textContent = texto || '';
    mensaje.className = 'mat-movil-mensaje' + (tipo ? ' ' + tipo : '');
  };

  foto?.addEventListener('change', () => {
    const archivo = foto.files && foto.files[0];
    if (!archivo) {
      previa.hidden = true;
      previa.removeAttribute('src');
      textoFoto.textContent = '📷 Tomar o elegir foto';
      return;
    }
    textoFoto.textContent = archivo.name.length > 42 ? archivo.name.slice(0, 39) + '…' : archivo.name;
    const url = URL.createObjectURL(archivo);
    previa.src = url;
    previa.hidden = false;
    previa.onload = () => URL.revokeObjectURL(url);
  });

  // Sugerencias de site (todos los del proyecto) y CM/PM asociado al site.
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

  const fecha = (texto) => {
    // 'AAAA-MM-DD' → 'DD/MM/AAAA'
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
    sub.textContent = registro.site || '';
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

  formulario.addEventListener('submit', async (evento) => {
    evento.preventDefault();
    if (!formulario.reportValidity()) return;
    const boton = formulario.querySelector('button[type="submit"]');
    const original = boton ? boton.innerHTML : '';
    if (boton) {
      boton.disabled = true;
      boton.textContent = 'Guardando…';
    }
    avisar('', '');
    try {
      const respuesta = await fetch(formulario.action, {
        method: 'POST',
        body: new FormData(formulario),
        headers: { Accept: 'application/json' },
      });
      const datos = await respuesta.json().catch(() => ({}));
      if (respuesta.status === 401) {
        avisar(datos.error || 'Tu sesión venció. Vuelve a ingresar.', 'error');
        return;
      }
      if (!respuesta.ok || !datos.success) {
        avisar(datos.error || 'No se pudo guardar el material.', 'error');
        return;
      }
      agregarRegistro(datos.registro || {}, datos.foto);
      avisar('Material agregado. Puedes registrar otro.', 'ok');
      // Se limpia el material y la foto; la fecha, CM/PM y el site se conservan
      // porque normalmente se liquidan varios materiales del mismo trabajo.
      formulario.querySelector('select[name="material"]').value = '';
      formulario.querySelector('input[name="cantidad"]').value = '';
      if (buscar) buscar.value = '';
      for (const opcion of seleccion.options) opcion.hidden = false;
      actualizarUnidad();
      foto.value = '';
      previa.hidden = true;
      previa.removeAttribute('src');
      textoFoto.textContent = '📷 Tomar o elegir foto';
    } catch (_) {
      avisar('No hay conexión. Revisa tu señal e intenta de nuevo.', 'error');
    } finally {
      if (boton) {
        boton.disabled = false;
        boton.innerHTML = original;
      }
    }
  });
})();
