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
  const site = $('mat-movil-site');
  const ticket = $('mat-movil-ticket');
  const valorSite = () => (site?.value.trim() || '');
  const valorTicket = () => (ticket?.value.trim() || '');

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
      const disponible = opcion?.dataset.disponible || '';
      const tieneStock = !!disponible;
      unidad.textContent = medida ? 'Unidad: ' + medida : 'según la unidad del material';
      cantidad.placeholder = medida ? '0 ' + medida : '0';
      if (codigoDato) codigoDato.textContent = opcion?.dataset.codigo || '—';
      if (tipoDato) tipoDato.textContent = opcion?.dataset.tipo || '—';
      if (unidadDato) unidadDato.textContent = medida || '—';
      if (disponibleDato) {
        disponibleDato.textContent = opcion?.value
          ? (tieneStock ? disponible + (medida ? ' ' + medida : '') : 'Sin stock')
          : '—';
      }
      if (tieneStock) cantidad.max = disponible;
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
    datos.append('site', valorSite());
    datos.append('ticket', valorTicket());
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
      const disponible = seleccion.selectedOptions[0]?.dataset.disponible || '';
      if (disponible && cantidadNumero > Number(disponible) + 1e-9) {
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

  // ── Site y CM / PM / PLM: desplegables con búsqueda y texto libre ──
  const combo = (input, cargar) => {
    if (!input) return null;
    const caja = input.closest('[data-mat-combo]');
    const boton = caja?.querySelector('[data-combo-toggle]');
    const lista = caja?.querySelector('[data-combo-lista]');
    if (!caja || !lista) return null;
    let turno = 0, temporizador = null;
    const cerrar = () => {
      lista.hidden = true;
      caja.classList.remove('abierto');
      input.setAttribute('aria-expanded', 'false');
    };
    const pintar = (valores, texto) => {
      lista.replaceChildren();
      const termino = texto.trim();
      if (!valores.length) {
        const vacio = document.createElement('p');
        vacio.className = 'mat-combo-vacio';
        vacio.textContent = termino
          ? 'No está en la lista. Puedes dejarlo escrito.'
          : 'Sin resultados para tu proyecto.';
        lista.append(vacio);
        return;
      }
      for (const valor of valores) {
        const opcion = document.createElement('button');
        opcion.type = 'button';
        opcion.setAttribute('role', 'option');
        opcion.textContent = valor;
        opcion.addEventListener('mousedown', (evento) => evento.preventDefault());
        opcion.addEventListener('click', () => {
          input.value = valor;
          cerrar();
          input.dispatchEvent(new Event('change', {bubbles: true}));
        });
        lista.append(opcion);
      }
    };
    const abrir = async () => {
      lista.hidden = false;
      caja.classList.add('abierto');
      input.setAttribute('aria-expanded', 'true');
      const t = ++turno, texto = input.value.trim();
      const cargando = document.createElement('p');
      cargando.className = 'mat-combo-vacio';
      cargando.textContent = 'Buscando…';
      lista.replaceChildren(cargando);
      let valores = [];
      try { valores = await cargar(texto) || []; } catch (_) {}
      if (t !== turno) return;
      pintar(valores, texto);
    };
    input.addEventListener('focus', abrir);
    input.addEventListener('input', () => {
      clearTimeout(temporizador);
      temporizador = setTimeout(abrir, 250);
    });
    input.addEventListener('keydown', (evento) => {
      if (evento.key === 'Escape') cerrar();
      if (evento.key === 'ArrowDown' && lista.hidden) abrir();
    });
    boton?.addEventListener('click', (evento) => {
      evento.preventDefault();
      if (!lista.hidden) { cerrar(); return; }
      input.focus();
      if (lista.hidden) abrir();
    });
    document.addEventListener('click', (evento) => {
      if (!caja.isConnected) return;
      if (!caja.contains(evento.target)) cerrar();
    });
    return {cerrar};
  };

  const cargarSites = async (texto) => {
    const url = new URL('/mobile/material/sites', window.location.origin);
    if (texto) url.searchParams.set('q', texto);
    const respuesta = await fetch(url, { headers: { Accept: 'application/json' } });
    if (!respuesta.ok) return [];
    const datos = await respuesta.json();
    return datos.sitios || [];
  };

  const cargarTickets = async (texto) => {
    const url = new URL('/mobile/material/tickets', window.location.origin);
    const sitio = valorSite();
    if (sitio) url.searchParams.set('site', sitio);
    if (texto) url.searchParams.set('q', texto);
    const respuesta = await fetch(url, { headers: { Accept: 'application/json' } });
    if (!respuesta.ok) return [];
    const datos = await respuesta.json();
    return datos.tickets || [];
  };

  combo(site, cargarSites);
  combo(ticket, cargarTickets);
})();
