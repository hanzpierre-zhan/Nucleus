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

  document.querySelectorAll('[data-mat-declarar]').forEach((boton) =>
    boton.addEventListener('click', () => abrirDialogo(document.getElementById('mat-declarar-dialogo'))));
  document.querySelectorAll('[data-mat-nuevo]').forEach((boton) =>
    boton.addEventListener('click', () => abrirDialogo(document.getElementById('mat-movimiento-dialogo'))));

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

  // ── Ventana de Nuevo stock ──
  const movimiento = document.getElementById('mat-movimiento-dialogo');
  if (movimiento) {
    const seleccion = movimiento.querySelector('.mat-material');
    const codigo = movimiento.querySelector('[data-mat-codigo]');
    const tipo = movimiento.querySelector('[data-mat-tipo-dato]');
    const unidadDato = movimiento.querySelector('[data-mat-unidad-dato]');
    const actualizarUnidad = () => {
      const opcion = seleccion?.selectedOptions[0];
      const unidad = opcion?.dataset.unidad || '';
      if (codigo) codigo.textContent = opcion?.dataset.codigo || '—';
      if (tipo) tipo.textContent = opcion?.dataset.tipo || '—';
      if (unidadDato) unidadDato.textContent = unidad || '—';
      listaTecnicos?.querySelectorAll('[data-mat-tecnico-cantidad]').forEach((entrada) => {
        entrada.placeholder = unidad ? '0 ' + unidad : '0';
      });
    };

    // Foto opcional con vista previa, como en los demás módulos.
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

    // Técnicos asignados: uno o más por guía, con saldo.
    const guia = movimiento.querySelector('input[name="guia"]');
    const totalInput = movimiento.querySelector('[data-mat-total]');
    const saldoInput = movimiento.querySelector('[data-mat-saldo]');
    const listaTecnicos = movimiento.querySelector('[data-mat-tecnicos-lista]');
    const plantillaTecnico = document.getElementById('mat-tecnico-plantilla');
    const agregarTecnico = movimiento.querySelector('[data-mat-agregar-tecnico]');
    const jsonTecnicos = movimiento.querySelector('[data-mat-tecnicos-json]');
    const sinAsignar = movimiento.querySelector('[data-mat-sin-asignar]');
    const sinAsignarNota = movimiento.querySelector('[data-mat-sin-asignar-nota]');
    const cabTecnicos = movimiento.querySelector('.mat-tecnicos-pie');
    let guiaExistente = null;
    let usadoGuia = 0;

    const pintarSinAsignar = () => {
      const activo = Boolean(sinAsignar?.checked);
      if (listaTecnicos) listaTecnicos.hidden = activo;
      if (cabTecnicos) cabTecnicos.hidden = activo;
      if (sinAsignarNota) sinAsignarNota.hidden = !activo;
      pintarSaldo();
    };
    sinAsignar?.addEventListener('change', pintarSinAsignar);

    const numero = (valor) => {
      const n = parseFloat(String(valor ?? '').replace(',', '.'));
      return Number.isFinite(n) ? n : 0;
    };
    const sumaAsignada = () => {
      if (sinAsignar?.checked) return 0;
      return [...(listaTecnicos?.querySelectorAll('[data-mat-tecnico-cantidad]') || [])]
        .reduce((total, entrada) => total + numero(entrada.value), 0);
    };
    const totalGuia = () => numero(totalInput?.value);
    const pintarSaldo = () => {
      if (!saldoInput) return;
      const total = totalGuia();
      const saldo = Math.max(total - usadoGuia - sumaAsignada(), 0);
      saldoInput.value = total ? String(Math.round(saldo * 1000) / 1000) : '';
    };

    const crearFilaTecnico = () => {
      if (!plantillaTecnico || !listaTecnicos) return null;
      const fila = plantillaTecnico.content.firstElementChild.cloneNode(true);
      const select = fila.querySelector('[data-mat-tecnico-select]');
      const cantidad = fila.querySelector('[data-mat-tecnico-cantidad]');
      const caja = fila.querySelector('[data-mat-tecnico-datos]');
      const unidad = seleccion?.selectedOptions[0]?.dataset.unidad || '';
      if (unidad) cantidad.placeholder = '0 ' + unidad;
      const pintarDatos = () => {
        const opcion = select.selectedOptions[0];
        if (!opcion || !opcion.value) { caja.hidden = true; return; }
        caja.hidden = false;
        caja.querySelector('[data-mat-doc]').textContent = opcion.dataset.doc || '—';
        caja.querySelector('[data-mat-sup]').textContent = opcion.dataset.sup || '—';
        caja.querySelector('[data-mat-proy]').textContent = opcion.dataset.proy || '—';
      };
      select.addEventListener('change', pintarDatos);
      cantidad.addEventListener('input', pintarSaldo);
      fila.querySelector('[data-mat-quitar-tecnico]')?.addEventListener('click', () => {
        if (listaTecnicos.children.length <= 1) return;
        fila.remove();
        pintarSaldo();
      });
      listaTecnicos.appendChild(fila);
      pintarDatos();
      return fila;
    };

    agregarTecnico?.addEventListener('click', () => {
      const fila = crearFilaTecnico();
      fila?.querySelector('[data-mat-tecnico-select]')?.focus();
    });
    crearFilaTecnico();

    let temporizadorGuia = null;
    const cargarSaldo = async () => {
      const textoGuia = (guia?.value || '').trim();
      const codigoMaterial = seleccion?.value || '';
      if (!textoGuia || !codigoMaterial) {
        guiaExistente = null;
        usadoGuia = 0;
        pintarSaldo();
        return;
      }
      try {
        const url = new URL('/api/material/stock-saldo', window.location.origin);
        url.searchParams.set('guia', textoGuia);
        url.searchParams.set('material', codigoMaterial);
        const respuesta = await fetch(url, { headers: { Accept: 'application/json' } });
        if (!respuesta.ok) return;
        const datos = await respuesta.json();
        const info = datos.saldo || {};
        if (info.existe) {
          guiaExistente = { total: Number(info.total) || 0, usado: Number(info.usado) || 0,
                            saldo: Number(info.saldo) || 0 };
          usadoGuia = Number(info.usado) || 0;
          if (totalInput) totalInput.value = info.total;
        } else {
          guiaExistente = null;
          usadoGuia = 0;
        }
        pintarSaldo();
      } catch (_) { /* sin conexión: el servidor valida al guardar */ }
    };
    guia?.addEventListener('input', () => {
      clearTimeout(temporizadorGuia);
      temporizadorGuia = setTimeout(cargarSaldo, 250);
    });
    guia?.addEventListener('change', cargarSaldo);
    seleccion?.addEventListener('change', () => { actualizarUnidad(); cargarSaldo(); });
    totalInput?.addEventListener('input', pintarSaldo);
    totalInput?.addEventListener('change', pintarSaldo);

    movimiento.querySelector('form')?.addEventListener('submit', (evento) => {
      const total = totalGuia();
      let asignaciones;
      const disponible = Math.max(total - usadoGuia, 0);
      if (sinAsignar?.checked) {
        const cantidad = disponible;
        if (!total || cantidad <= 0) {
          evento.preventDefault();
          (window.nucleusAlert || alert)(!total
            ? 'Selecciona el material e indica el total de la guía u OC.'
            : 'La guía ya no tiene saldo disponible para ingresar.');
          return;
        }
        asignaciones = [{ documento: '', nombre: 'ALMACÉN', cantidad: String(cantidad) }];
      } else {
        const filas = [...(listaTecnicos?.querySelectorAll('[data-mat-tecnico-fila]') || [])];
        asignaciones = filas.map((fila) => {
          const select = fila.querySelector('[data-mat-tecnico-select]');
          const opcion = select?.selectedOptions[0];
          return {
            documento: select?.value || '',
            nombre: opcion?.dataset.nombre || '',
            cantidad: fila.querySelector('[data-mat-tecnico-cantidad]')?.value || '',
          };
        }).filter((asignacion) => asignacion.documento || asignacion.nombre);
        if (!asignaciones.length) {
          evento.preventDefault();
          (window.nucleusAlert || alert)('Agrega al menos un técnico con su cantidad o marca "Ingresar sin asignar".');
          return;
        }
        if (total > 0 && sumaAsignada() > disponible + 1e-6) {
          evento.preventDefault();
          (window.nucleusAlert || alert)('La cantidad asignada supera el saldo de la guía (' + disponible + ').');
          return;
        }
        if (total > 0 && total + 1e-6 < usadoGuia) {
          evento.preventDefault();
          (window.nucleusAlert || alert)('El total de la guía no puede ser menor que lo ya asignado (' + usadoGuia + ').');
          return;
        }
      }
      if (jsonTecnicos) jsonTecnicos.value = JSON.stringify(asignaciones);
    });

    actualizarUnidad();
    pintarSinAsignar();
  }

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
