/* Material · selección de bandeja, filtros de material y ventanas de registro. */
(() => {
  const abrirDialogo = (dialogo) => {
    if (!dialogo || dialogo.open) return;
    dialogo.showModal();
  };

  document.querySelectorAll('dialog').forEach((dialogo) => {
    dialogo.querySelectorAll('[data-mat-cerrar]').forEach((boton) =>
      boton.addEventListener('click', () => dialogo.close()));
    dialogo.addEventListener('click', (evento) => {
      if (evento.target === dialogo) dialogo.close();
    });
  });

  // Cerrar el menú de la tuerca al hacer clic fuera o pulsar Escape.
  document.addEventListener('click', (evento) => {
    if (!evento.target.closest('.mat-menu')) {
      document.querySelectorAll('.mat-menu[open]').forEach((menu) => menu.removeAttribute('open'));
    }
  });
  document.addEventListener('keydown', (evento) => {
    if (evento.key === 'Escape') {
      document.querySelectorAll('.mat-menu[open]').forEach((menu) => menu.removeAttribute('open'));
    }
  });

  document.querySelectorAll('[data-mat-declarar]').forEach((boton) =>
    boton.addEventListener('click', () => abrirDialogo(document.getElementById('mat-declarar-dialogo'))));
  document.querySelectorAll('[data-mat-nuevo]').forEach((boton) =>
    boton.addEventListener('click', () => abrirDialogo(document.getElementById('mat-movimiento-dialogo'))));
  document.querySelectorAll('[data-mat-asignar]').forEach((boton) =>
    boton.addEventListener('click', () => abrirDialogo(document.getElementById('mat-entrega-dialogo'))));

  // ── Rechazar liquidación pidiendo el motivo ──
  const rechazoDialogo = document.getElementById('mat-rechazo-dialogo');
  const abrirRechazo = (id) => {
    if (!rechazoDialogo) return;
    const campo = rechazoDialogo.querySelector('textarea[name="motivo"]');
    const ident = rechazoDialogo.querySelector('#mat-rechazo-id');
    if (ident) ident.value = id || '';
    if (campo) { campo.value = ''; setTimeout(() => campo.focus(), 30); }
    rechazoDialogo.showModal();
  };
  document.querySelectorAll('[data-mat-rechazar]').forEach((boton) =>
    boton.addEventListener('click', () => abrirRechazo(boton.dataset.id)));

  // ── Ingresos de un material: ver y eliminar un ingreso hecho por error ──
  const ingresosDialogo = document.getElementById('mat-ingresos-dialogo');
  const csrfMaterial = () => document.querySelector('input[name="csrf"]')?.value || '';
  const eliminarIngreso = async (boton) => {
    const ok = window.nucleusConfirm
      ? await window.nucleusConfirm(`¿Eliminar el ingreso del ${boton.dataset.fecha} · ${boton.dataset.cantidad} ${boton.dataset.unidad || ''}?`, 'Eliminar ingreso', {okText: 'Eliminar', circular: true})
      : confirm('¿Eliminar este ingreso?');
    if (!ok) return;
    const form = document.createElement('form');
    form.method = 'post';
    form.action = '/material/ingreso/' + boton.dataset.id + '/eliminar';
    const token = document.createElement('input'); token.type = 'hidden'; token.name = 'csrf'; token.value = csrfMaterial();
    form.append(token); document.body.append(form); form.submit();
  };
  const pintarIngresos = (codigo, descripcion, datos) => {
    const titulo = ingresosDialogo.querySelector('#mat-ingresos-titulo');
    const sub = ingresosDialogo.querySelector('#mat-ingresos-sub');
    const lista = ingresosDialogo.querySelector('#mat-ingresos-lista');
    if (titulo) titulo.textContent = 'Ingresos · ' + (descripcion || codigo);
    const r = datos.resumen || {};
    if (sub) sub.textContent = `Ingresado: ${r.ingresado ?? 0} · Entregado: ${r.entregado ?? 0} · Disponible: ${r.disponible ?? 0}`;
    lista.replaceChildren();
    const ingresos = datos.ingresos || [];
    if (!ingresos.length) {
      const vacio = document.createElement('p'); vacio.className = 'mat-nota'; vacio.textContent = 'Sin ingresos registrados.';
      lista.append(vacio); return;
    }
    for (const ing of ingresos) {
      const item = document.createElement('article'); item.className = 'mat-ingreso-item';
      const info = document.createElement('div'); info.className = 'mat-ingreso-datos';
      const tit = document.createElement('strong'); tit.textContent = `${ing.cantidad} ${ing.unidad || ''} · Guía ${ing.guia || '—'} · OC ${ing.oc || '—'}`;
      const det = document.createElement('small'); det.textContent = `${ing.fecha_texto}${ing.creado_por ? ' · ' + ing.creado_por : ''}${ing.creado_en ? ' · ' + ing.creado_en : ''}`;
      info.append(tit, det);
      if (ing.foto) {
        const ver = document.createElement('a'); ver.href = ing.foto; ver.target = '_blank'; ver.rel = 'noopener'; ver.textContent = 'Ver foto'; ver.className = 'mat-foto';
        info.append(ver);
      }
      const acciones = document.createElement('div'); acciones.className = 'mat-ingreso-acciones';
      const borrar = document.createElement('button'); borrar.type = 'button'; borrar.className = 'mat-accion-redonda mat-accion-no'; borrar.title = 'Eliminar ingreso'; borrar.setAttribute('aria-label', 'Eliminar ingreso');
      borrar.innerHTML = '<i class="fa-solid fa-trash-can" aria-hidden="true"></i>';
      Object.assign(borrar.dataset, {id: ing.id, fecha: ing.fecha_texto, cantidad: ing.cantidad, unidad: ing.unidad});
      borrar.addEventListener('click', () => eliminarIngreso(borrar));
      acciones.append(borrar);
      item.append(info, acciones);
      lista.append(item);
    }
  };
  document.querySelectorAll('[data-mat-ingresos]').forEach((boton) =>
    boton.addEventListener('click', async () => {
      if (!ingresosDialogo) return;
      try {
        const r = await fetch('/api/material/ingresos/' + encodeURIComponent(boton.dataset.codigo || ''), {headers: {Accept: 'application/json'}});
        const datos = await r.json().catch(() => ({}));
        if (!r.ok) throw Error(datos.error || 'No se pudieron cargar los ingresos.');
        pintarIngresos(boton.dataset.codigo || '', boton.dataset.descripcion || '', datos);
        if (!ingresosDialogo.open) ingresosDialogo.showModal();
      } catch (error) {
        (window.nucleusAlert || alert)(error.message || 'No se pudieron cargar los ingresos.');
      }
    }));

  // ── Ventana de validar: liquidación completa (varios materiales y sus fotos) ──
  const validarDialogo = document.getElementById('cc-solicitud-dialogo');
  const validarForm = document.getElementById('mat-validar-form');
  const validarConfirmar = document.getElementById('mat-validar-confirmar');
  const filaDato = (etiqueta, valor) => {
    const caja = document.createElement('div');
    caja.className = 'cc-ficha-fila';
    const dt = document.createElement('dt');
    dt.textContent = etiqueta;
    const dd = document.createElement('dd');
    dd.textContent = valor || '—';
    caja.append(dt, dd);
    return caja;
  };
  validarConfirmar?.addEventListener('click', () => {
    if (!validarForm) return;
    validarConfirmar.disabled = true;
    if (typeof validarForm.requestSubmit === 'function') validarForm.requestSubmit();
    else validarForm.submit();
  });
  const abrirValidar = async (id) => {
      if (!validarDialogo || !validarForm) return;
      try {
        const respuesta = await fetch('/api/material/detalle/' + encodeURIComponent(id || ''),
          {headers: {Accept: 'application/json'}});
        const datos = await respuesta.json().catch(() => ({}));
        if (!respuesta.ok || !datos.registro) throw Error(datos.error || 'No se pudo cargar el detalle.');
        const registro = datos.registro;
        const lista = validarDialogo.querySelector('#mat-validar-datos');
        const generales = [
          ['Fecha', registro.fecha],
          ['CM / PM', registro.tipo_mtto],
          ['Site', registro.site],
          ['Técnico', registro.tecnico],
          ['Documento', registro.documento],
        ];
        if (registro.ticket) generales.push(['Ticket', registro.ticket]);
        lista.replaceChildren(...generales.map(([etiqueta, valor]) => filaDato(etiqueta, valor)));

        const materiales = registro.materiales || [];
        validarDialogo.querySelector('#mat-validar-cantidad').textContent = String(materiales.length);
        const cajaMateriales = validarDialogo.querySelector('#mat-validar-materiales');
        cajaMateriales.replaceChildren();
        if (!materiales.length) {
          const aviso = document.createElement('p');
          aviso.className = 'cc-nota';
          aviso.textContent = 'Sin materiales registrados.';
          cajaMateriales.append(aviso);
        } else {
          for (const m of materiales) {
            const tarjeta = document.createElement('article');
            tarjeta.className = 'mat-validar-material';
            const foto = document.createElement('figure');
            foto.className = 'mat-validar-material-foto';
            if (m.foto) {
              const enlace = document.createElement('a');
              enlace.href = m.foto;
              enlace.target = '_blank';
              enlace.rel = 'noopener';
              const img = document.createElement('img');
              img.src = m.foto;
              img.alt = 'Foto de ' + m.material;
              enlace.append(img);
              foto.append(enlace);
            } else {
              const vacio = document.createElement('div');
              vacio.className = 'mat-validar-sin-foto';
              vacio.textContent = 'Sin foto adjunta';
              foto.append(vacio);
            }
            const datosMaterial = document.createElement('dl');
            datosMaterial.className = 'cc-ficha-datos mat-validar-material-datos';
            datosMaterial.append(
              filaDato('Código', m.codigo),
              filaDato('Material', m.material),
              filaDato('Cantidad', [m.cantidad, m.unidad].filter(Boolean).join(' '))
            );
            tarjeta.append(foto, datosMaterial);
            cajaMateriales.append(tarjeta);
          }
        }

        for (const viejo of [...validarForm.querySelectorAll('input[name="ids"]')]) viejo.remove();
        for (const ident of (registro.ids || [registro.id])) {
          const oculto = document.createElement('input');
          oculto.type = 'hidden';
          oculto.name = 'ids';
          oculto.value = String(ident);
          validarForm.append(oculto);
        }
        if (validarConfirmar) validarConfirmar.disabled = false;
        if (!validarDialogo.open) validarDialogo.showModal();
      } catch (error) {
        (window.nucleusAlert || alert)(error.message || 'No se pudo cargar el detalle.');
      }
  };
  document.querySelectorAll('[data-mat-validar]').forEach((boton) =>
    boton.addEventListener('click', () => abrirValidar(boton.dataset.id)));

  // ── Menú desplegable de acciones por fila (mismo estilo que Caja Chica / Operaciones) ──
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
    const menu = document.createElement('div');
    menu.className = 'cn-menu';
    menu.setAttribute('role', 'menu');
    menu.setAttribute('aria-label', etiqueta);
    for (const item of items) {
      const b = document.createElement('button');
      b.type = 'button'; b.className = 'cn-menu-item' + (item.clase ? ' ' + item.clase : '');
      b.setAttribute('role', 'menuitem');
      b.disabled = !item.disponible;
      b.title = item.titulo;
      const i = document.createElement('i'); i.className = 'fa-solid ' + item.icono; i.setAttribute('aria-hidden', 'true');
      const span = document.createElement('span'); span.textContent = item.titulo;
      b.append(i, span);
      if (item.disponible) b.addEventListener('click', async ev => {
        ev.stopPropagation(); cerrarDesplegable();
        try { await item.fn(); } catch (error) {
          (window.nucleusAlert || alert)(error.message || 'No se pudo completar la acción.');
        }
      });
      menu.append(b);
    }
    document.body.append(menu);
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
  document.querySelectorAll('[data-mat-menu-acciones]').forEach((boton) =>
    boton.addEventListener('click', ev => {
      ev.stopPropagation(); ev.preventDefault();
      const id = boton.dataset.id || '';
      abrirDesplegable(ev, 'Acciones', [
        {titulo: 'Validar', clase: 'cn-verde', icono: 'fa-check', disponible: true, fn: () => abrirValidar(id)},
        {titulo: 'Rechazar', clase: 'cn-rojo', icono: 'fa-xmark', disponible: true, fn: () => abrirRechazo(id)},
      ]);
    }));

  // ── Tabla: filtros por columna y ordenamiento ──
  let refrescarSeleccion = () => {};
  const tabla = document.querySelector('[data-mat-tabla]');
  if (tabla) {
    const cuerpo = tabla.querySelector('[data-mat-cuerpo]');
    const filasCuerpo = [...cuerpo.rows].filter((fila) => !fila.classList.contains('mat-fila-vacia'));
    const filtros = [...tabla.querySelectorAll('[data-mat-filtro]')];
    const avisoVacio = document.querySelector('[data-mat-vacio]');
    const conteo = document.querySelector('[data-mat-conteo]');
    const total = filasCuerpo.length;
    const normalizar = (texto) => String(texto || '')
      .normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase().trim();

    const aplicarFiltros = () => {
      let visibles = 0;
      for (const fila of filasCuerpo) {
        let mostrar = true;
        for (const entrada of filtros) {
          const texto = normalizar(entrada.value);
          if (!texto) continue;
          const celda = fila.querySelector(`td[data-col="${entrada.dataset.matFiltro}"]`);
          if (!normalizar(celda?.textContent).includes(texto)) { mostrar = false; break; }
        }
        fila.hidden = !mostrar;
        if (mostrar) visibles += 1;
      }
      if (avisoVacio) avisoVacio.hidden = visibles > 0 || total === 0;
      if (conteo) {
        if (total === 0) conteo.textContent = '0 registro(s)';
        else if (visibles === total) conteo.textContent = total + ' registro(s)';
        else conteo.textContent = visibles + ' de ' + total + ' registro(s)';
      }
      refrescarSeleccion();
    };
    filtros.forEach((entrada) => entrada.addEventListener('input', aplicarFiltros));

    // Ordenar al tocar el título de la columna.
    tabla.querySelectorAll('.mat-tabla-titulos th[data-col]').forEach((celda) => {
      celda.addEventListener('click', (evento) => {
        if (evento.target.closest('input')) return;
        if (evento.target.closest('.fa-filter')) {
          filtros.find((entrada) => entrada.dataset.matFiltro === celda.dataset.col)?.focus();
          return;
        }
        const indice = celda.dataset.col;
        const tipo = celda.dataset.tipo;
        const ascendente = celda.dataset.orden !== 'asc';
        tabla.querySelectorAll('.mat-tabla-titulos th[data-orden]').forEach((otra) => {
          delete otra.dataset.orden;
        });
        celda.dataset.orden = ascendente ? 'asc' : 'desc';
        const valor = (fila) => {
          const datos = fila.querySelector(`td[data-col="${indice}"]`)?.dataset.valor ?? '';
          if (tipo === 'numero') return parseFloat(datos) || 0;
          return normalizar(datos);
        };
        filasCuerpo.sort((a, b) => {
          const va = valor(a), vb = valor(b);
          if (va < vb) return ascendente ? -1 : 1;
          if (va > vb) return ascendente ? 1 : -1;
          return 0;
        });
        filasCuerpo.forEach((fila) => cuerpo.appendChild(fila));
        aplicarFiltros();
      });
    });
  }

  // ── Selección de la bandeja / liquidado / requerimientos ──
  const todos = document.querySelector('[data-mat-todos]');
  const filas = [...document.querySelectorAll('[data-mat-fila]')];
  const accion = document.querySelector('[data-mat-accion]');
  const contador = document.querySelector('[data-mat-seleccion]');
  const pintarSeleccion = () => {
    const visibles = filas.filter((casilla) => !casilla.closest('tr').hidden);
    const marcados = filas.filter((casilla) => casilla.checked).length;
    if (contador) contador.textContent = marcados === 1 ? '1 seleccionado' : marcados + ' seleccionados';
    if (accion) {
      accion.disabled = marcados === 0;
    }
    if (todos) {
      const todosMarcados = visibles.length > 0 && visibles.every((casilla) => casilla.checked);
      todos.checked = todosMarcados;
      todos.indeterminate = !todosMarcados && visibles.some((casilla) => casilla.checked);
    }
  };
  refrescarSeleccion = pintarSeleccion;
  if (filas.length) {
    filas.forEach((casilla) => casilla.addEventListener('change', pintarSeleccion));
    todos?.addEventListener('change', () => {
      filas.forEach((casilla) => {
        if (!casilla.closest('tr').hidden) casilla.checked = todos.checked;
      });
      pintarSeleccion();
    });
    document.querySelector('#mat-acciones')?.addEventListener('submit', (evento) => {
      if (!filas.some((casilla) => casilla.checked)) {
        evento.preventDefault();
        return;
      }
      if (accion) accion.disabled = true;
    });
    pintarSeleccion();
  }

  // ── Ventanas de Nuevo stock y Asignar material: datos, foto y varios materiales ──
  const stockDisponible = (() => {
    try { return JSON.parse(document.getElementById('mat-stock-datos')?.textContent || '{}').disponible || {}; }
    catch (_) { return {}; }
  })();
  const prepararDialogoMateriales = (movimiento) => {
    const foto = movimiento.querySelector('[data-mat-foto]');
    const fotoTexto = movimiento.querySelector('[data-mat-foto-texto]');
    const previa = movimiento.querySelector('[data-mat-previa]');
    foto?.addEventListener('change', () => {
      const archivo = foto.files && foto.files[0];
      if (!archivo) {
        if (previa) { previa.hidden = true; previa.removeAttribute('src'); }
        if (fotoTexto) fotoTexto.textContent = 'Tomar o elegir foto';
        return;
      }
      if (fotoTexto) {
        fotoTexto.textContent = archivo.name.length > 40 ? archivo.name.slice(0, 37) + '…' : archivo.name;
      }
      if (previa) {
        previa.src = URL.createObjectURL(archivo);
        previa.hidden = false;
      }
    });

    const listaMateriales = movimiento.querySelector('[data-mat-materiales-lista]');
    const plantillaMaterial = document.getElementById('mat-material-plantilla');
    const jsonMateriales = movimiento.querySelector('[data-mat-materiales-json]');
    const totalCantidad = movimiento.querySelector('[data-mat-total-cantidad]');
    const agregarMaterial = movimiento.querySelector('[data-mat-agregar-material]');

    const numero = (valor) => {
      const n = parseFloat(String(valor ?? '').replace(',', '.'));
      return Number.isFinite(n) ? n : 0;
    };
    const sumaCantidades = () => [...(listaMateriales?.querySelectorAll('[data-mat-material-cantidad]') || [])]
      .reduce((total, entrada) => total + numero(entrada.value), 0);
    const pintarTotal = () => {
      const total = sumaCantidades();
      if (totalCantidad) totalCantidad.textContent = total ? String(Math.round(total * 1000) / 1000) : '0';
    };
    const actualizarFilaMaterial = (fila) => {
      const select = fila.querySelector('[data-mat-material-select]');
      const opcion = select?.selectedOptions[0];
      const codigo = fila.querySelector('[data-mat-codigo]');
      const tipo = fila.querySelector('[data-mat-tipo-dato]');
      const unidad = fila.querySelector('[data-mat-unidad-dato]');
      const disponible = fila.querySelector('[data-mat-disponible-dato]');
      const cantidad = fila.querySelector('[data-mat-material-cantidad]');
      const unidadTexto = opcion?.dataset.unidad || '';
      if (codigo) codigo.textContent = opcion?.dataset.codigo || '—';
      if (tipo) tipo.textContent = opcion?.dataset.tipo || '—';
      if (unidad) unidad.textContent = unidadTexto || '—';
      if (disponible) {
        const valor = opcion?.dataset.codigo ? stockDisponible[opcion.dataset.codigo] : undefined;
        disponible.textContent = valor === undefined ? '—' : String(Math.round(valor * 1000) / 1000);
      }
      if (cantidad) cantidad.placeholder = unidadTexto ? '0 ' + unidadTexto : '0';
    };
    const crearFilaMaterial = () => {
      if (!plantillaMaterial || !listaMateriales) return null;
      const fila = plantillaMaterial.content.firstElementChild.cloneNode(true);
      const select = fila.querySelector('[data-mat-material-select]');
      const cantidad = fila.querySelector('[data-mat-material-cantidad]');
      select?.addEventListener('change', () => actualizarFilaMaterial(fila));
      cantidad?.addEventListener('input', pintarTotal);
      fila.querySelector('[data-mat-quitar-material]')?.addEventListener('click', () => {
        if (listaMateriales.children.length <= 1) {
          if (select) select.value = '';
          if (cantidad) cantidad.value = '';
          actualizarFilaMaterial(fila);
          pintarTotal();
          return;
        }
        fila.remove();
        pintarTotal();
      });
      listaMateriales.appendChild(fila);
      actualizarFilaMaterial(fila);
      pintarTotal();
      return fila;
    };
    agregarMaterial?.addEventListener('click', () => {
      const fila = crearFilaMaterial();
      fila?.querySelector('[data-mat-material-select]')?.focus();
    });
    crearFilaMaterial();

    movimiento.querySelector('form')?.addEventListener('submit', (evento) => {
      const filas = [...(listaMateriales?.querySelectorAll('[data-mat-material-fila]') || [])];
      const items = [];
      for (const fila of filas) {
        const select = fila.querySelector('[data-mat-material-select]');
        const cantidad = fila.querySelector('[data-mat-material-cantidad]');
        const material = select?.value || '';
        if (!material) {
          evento.preventDefault();
          (window.nucleusAlert || alert)('Selecciona el material en cada fila o elimínala.');
          select?.focus();
          return;
        }
        const valor = numero(cantidad?.value);
        if (!(valor > 0)) {
          evento.preventDefault();
          (window.nucleusAlert || alert)('Escribe una cantidad válida para ' + (select.selectedOptions[0]?.textContent || 'el material') + '.');
          cantidad?.focus();
          return;
        }
        items.push({ material, cantidad: String(cantidad.value).trim() });
      }
      if (!items.length) {
        evento.preventDefault();
        (window.nucleusAlert || alert)('Agrega al menos un material.');
        return;
      }
      if (jsonMateriales) jsonMateriales.value = JSON.stringify(items);
    });
  };
  ['mat-movimiento-dialogo', 'mat-entrega-dialogo'].forEach((id) => {
    const dialogo = document.getElementById(id);
    if (dialogo) prepararDialogoMateriales(dialogo);
  });

  // ── Interruptor de la tuerca: liquidar material sin stock asignado ──
  document.querySelectorAll('[data-mat-sin-stock]').forEach((boton) => {
    boton.addEventListener('click', async () => {
      const activo = boton.getAttribute('aria-checked') !== 'true';
      boton.disabled = true;
      try {
        const r = await fetch('/api/material/liquidacion-sin-stock', {
          method: 'POST',
          headers: {'Content-Type': 'application/json', Accept: 'application/json', 'X-CSRF-Token': csrfMaterial()},
          body: JSON.stringify({activo}),
        });
        const datos = await r.json().catch(() => ({}));
        if (!r.ok || !datos.success) throw Error(datos.error || 'No se pudo guardar la opción.');
        boton.setAttribute('aria-checked', String(!!datos.activo));
        boton.classList.toggle('activo', !!datos.activo);
      } catch (error) {
        (window.nucleusAlert || alert)(error.message || 'No se pudo guardar la opción.');
      } finally {
        boton.disabled = false;
      }
    });
  });

  // ── Materiales declarados (tuerca) ──
  const catalogoDialogo = document.getElementById('mat-catalogo-dialogo');
  document.querySelectorAll('[data-mat-catalogo]').forEach((boton) =>
    boton.addEventListener('click', () => {
      if (!catalogoDialogo) return;
      const buscar = document.getElementById('mat-catalogo-buscar');
      if (buscar) buscar.value = '';
      catalogoDialogo.querySelectorAll('#mat-catalogo-cuerpo tr').forEach((fila) => { fila.hidden = false; });
      if (!catalogoDialogo.open) catalogoDialogo.showModal();
    }));
  document.getElementById('mat-catalogo-buscar')?.addEventListener('input', (evento) => {
    const texto = evento.target.value.trim().toLowerCase();
    catalogoDialogo?.querySelectorAll('#mat-catalogo-cuerpo tr').forEach((fila) => {
      fila.hidden = Boolean(texto) && !(fila.dataset.texto || '').includes(texto);
    });
  });

  // ── Sugerencias de site (todos los del proyecto) y CM/PM según el site ──
  const campo = document.querySelector('input[name="site"][list="mat-sites"]');
  const lista = document.getElementById('mat-sites');
  const campoTicket = document.querySelector('input[name="ticket"][list="mat-tickets"]');
  const listaTickets = document.getElementById('mat-tickets');
  const proyectoActual = () => {
    const select = document.querySelector('#mat-movimiento-dialogo select[name="tecnico"]');
    return select?.selectedOptions?.[0]?.dataset.proyecto || '';
  };
  const cargarSites = async (texto) => {
    try {
      const url = new URL('/api/material/sites', window.location.origin);
      if (texto) url.searchParams.set('q', texto);
      const proyecto = proyectoActual();
      if (proyecto) url.searchParams.set('proyecto', proyecto);
      const respuesta = await fetch(url, { headers: { Accept: 'application/json' } });
      if (!respuesta.ok) return;
      const datos = await respuesta.json();
      lista.replaceChildren();
      for (const nombre of datos.sitios || []) {
        const opcion = document.createElement('option');
        opcion.value = nombre;
        lista.appendChild(opcion);
      }
    } catch (_) { /* sin conexión: el campo sigue libre */ }
  };
  if (campo && lista) {
    let ultimo = null;
    let temporizador = null;
    campo.addEventListener('focus', () => {
      if (ultimo === '') return;
      ultimo = '';
      cargarSites('');
    });
    campo.addEventListener('input', () => {
      clearTimeout(temporizador);
      temporizador = setTimeout(() => {
        const texto = campo.value.trim();
        if (texto === ultimo) return;
        ultimo = texto;
        cargarSites(texto);
        if (campoTicket && listaTickets) {
          cargarTickets(campoTicket, listaTickets, texto, proyectoActual());
        }
      }, 250);
    });
  }
  const cargarTickets = async (entrada, datalist, site, proyecto, llenar = true) => {
    try {
      const url = new URL('/api/material/tickets', window.location.origin);
      if (site) url.searchParams.set('site', site);
      if (proyecto) url.searchParams.set('proyecto', proyecto);
      const respuesta = await fetch(url, { headers: { Accept: 'application/json' } });
      if (!respuesta.ok) return [];
      const datos = await respuesta.json();
      datalist.replaceChildren();
      for (const numero of datos.tickets || []) {
        const opcion = document.createElement('option');
        opcion.value = numero;
        datalist.appendChild(opcion);
      }
      if (llenar && !entrada.value.trim() && (datos.tickets || []).length) {
        entrada.value = datos.tickets[0];
      }
      return datos.tickets || [];
    } catch (_) { return []; }
  };
  if (campoTicket && listaTickets) {
    let temporizador = null;
    campoTicket.addEventListener('focus', () => {
      const site = campo?.value.trim() || '';
      cargarTickets(campoTicket, listaTickets, site, proyectoActual(), false);
    });
    campoTicket.addEventListener('input', () => {
      clearTimeout(temporizador);
      temporizador = setTimeout(() => {
        cargarTickets(campoTicket, listaTickets, campo?.value.trim() || '', proyectoActual(), false);
      }, 250);
    });
  }
})();
