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
  const vistaTecnico = document.getElementById('mat-vista-tecnico');
  const panelTabla = document.querySelector('.mat-panel');
  const mostrarPantalla = (nombre) => {
    vistaTecnico?.querySelectorAll('[data-mat-pantalla]').forEach((pantalla) => {
      pantalla.hidden = pantalla.dataset.matPantalla !== nombre;
    });
    vistaTecnico?.querySelector('.mat-phone-pantalla')?.scrollTo({top: 0});
  };
  document.querySelectorAll('[data-mat-preview]').forEach((boton) =>
    boton.addEventListener('click', () => {
      if (!vistaTecnico) return;
      vistaTecnico.hidden = false;
      if (panelTabla) panelTabla.hidden = true;
      mostrarPantalla('inicio');
    }));
  document.querySelectorAll('[data-mat-preview-cerrar]').forEach((boton) =>
    boton.addEventListener('click', () => {
      if (vistaTecnico) vistaTecnico.hidden = true;
      if (panelTabla) panelTabla.hidden = false;
    }));
  document.querySelectorAll('[data-mat-ir-material]').forEach((boton) =>
    boton.addEventListener('click', () => mostrarPantalla('material')));
  document.querySelectorAll('[data-mat-ir-inicio]').forEach((boton) =>
    boton.addEventListener('click', () => mostrarPantalla('inicio')));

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
      accion.hidden = marcados === 0;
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

  // ── Ventana de registro: liquidación / requerimiento / ingreso ──
  const movimiento = document.getElementById('mat-movimiento-dialogo');
  if (movimiento) {
    const bloques = {
      liquidacion: movimiento.querySelectorAll('.mat-solo-liquidacion'),
      ingreso: movimiento.querySelectorAll('.mat-solo-ingreso'),
    };
    const tecnicoLista = movimiento.querySelector('.mat-tecnico-lista');
    const tecnicoLibre = movimiento.querySelector('.mat-tecnico-libre');
    const foto = movimiento.querySelector('input[name="foto"]');
    const site = movimiento.querySelector('input[name="site"]');
    const guia = movimiento.querySelector('input[name="guia"]');
    const oc = movimiento.querySelector('input[name="oc"]');
    const selectTecnico = movimiento.querySelector('select[name="tecnico"]');
    const libre = movimiento.querySelector('input[name="tecnico_nombre"]');

    const pintarTipo = () => {
      const tipo = movimiento.querySelector('input[name="accion"]:checked')?.value || 'liquidacion';
      bloques.liquidacion.forEach((bloque) => { bloque.hidden = tipo === 'ingreso'; });
      bloques.ingreso.forEach((bloque) => { bloque.hidden = tipo !== 'ingreso'; });
      if (site) site.required = tipo !== 'ingreso';
      if (foto) foto.required = tipo === 'liquidacion';
      if (guia) guia.required = tipo === 'ingreso';
      if (oc) oc.required = tipo === 'ingreso';
      const esIngreso = tipo === 'ingreso';
      if (tecnicoLista) tecnicoLista.hidden = esIngreso;
      if (tecnicoLibre) tecnicoLibre.hidden = !esIngreso;
      if (selectTecnico) selectTecnico.required = !esIngreso;
      if (libre) libre.required = esIngreso;
      const titulo = movimiento.querySelector('#mat-movimiento-titulo');
      if (titulo) {
        titulo.textContent = tipo === 'ingreso' ? 'Nuevo ingreso'
          : tipo === 'requerimiento' ? 'Nuevo requerimiento' : 'Nueva liquidación';
      }
    };
    movimiento.querySelectorAll('input[name="accion"]').forEach((radio) =>
      radio.addEventListener('change', pintarTipo));
    pintarTipo();

    const filtro = movimiento.querySelector('.mat-buscar-material');
    const seleccion = movimiento.querySelector('.mat-material');
    filtro?.addEventListener('input', () => {
      const texto = filtro.value.trim().toLowerCase();
      let visibles = 0;
      for (const opcion of seleccion.options) {
        if (!opcion.value) continue;
        const coincide = !texto || (opcion.dataset.texto || opcion.textContent.toLowerCase()).includes(texto);
        opcion.hidden = !coincide;
        if (coincide) visibles += 1;
      }
      if (visibles === 1) {
        const unica = [...seleccion.options].find((opcion) => opcion.value && !opcion.hidden);
        if (unica) seleccion.value = unica.value;
      }
    });
  }

  // ── Sugerencias de site con el maestro SITE ──
  const campo = document.querySelector('input[name="site"][list="mat-sites"]');
  const lista = document.getElementById('mat-sites');
  if (campo && lista) {
    let ultima = '';
    let temporizador = null;
    const cargar = async () => {
      const texto = campo.value.trim();
      if (texto.length < 2 || texto === ultima) return;
      ultima = texto;
      try {
        const respuesta = await fetch('/api/material/sites?q=' + encodeURIComponent(texto), {
          headers: { Accept: 'application/json' },
        });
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
    campo.addEventListener('input', () => {
      clearTimeout(temporizador);
      temporizador = setTimeout(cargar, 250);
    });
  }
})();
