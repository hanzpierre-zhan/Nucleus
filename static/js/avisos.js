(() => {
  // ── Lista de avisos: búsqueda, detalle y edición ──
  const tabla = document.querySelector('[data-aviso-tabla]');
  const detalle = document.getElementById('aviso-detalle');
  if (tabla && detalle) {
    const filas = [...tabla.querySelectorAll('tr[data-aviso]')];
    const buscar = document.getElementById('aviso-buscar');
    const vacio = document.querySelector('[data-aviso-vacio]');
    const conteo = document.querySelector('[data-aviso-conteo]');
    const normalizar = (texto) => String(texto || '')
      .normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase();

    const filtrar = () => {
      const texto = normalizar(buscar?.value || '').trim();
      let visibles = 0;
      for (const fila of filas) {
        const coincide = !texto || normalizar(fila.dataset.titulo + ' ' + fila.dataset.mensaje).includes(texto);
        fila.hidden = !coincide;
        if (coincide) visibles += 1;
      }
      if (vacio) vacio.hidden = visibles > 0 || !filas.length;
      if (conteo) {
        conteo.textContent = visibles === filas.length
          ? filas.length + ' aviso(s)'
          : visibles + ' de ' + filas.length + ' aviso(s)';
      }
    };
    buscar?.addEventListener('input', filtrar);

    const campo = (nombre) => detalle.querySelector('[data-detalle-' + nombre + ']');
    const abrir = (fila) => {
      campo('titulo').textContent = fila.dataset.titulo;
      campo('mensaje').textContent = fila.dataset.mensaje;
      campo('inicio').textContent = fila.dataset.inicio;
      campo('fin').textContent = fila.dataset.fin;
      campo('canales').textContent = fila.dataset.canales;
      campo('activo').textContent = fila.dataset.activo;
      const estado = campo('estado');
      estado.textContent = fila.dataset.estado;
      estado.className = 'aviso-pill estado-' + fila.dataset.estado.toLowerCase();
      const editar = campo('editar');
      editar.href = '/configuracion/avisos?aviso=' + encodeURIComponent(fila.dataset.clave);
      const eliminar = campo('eliminar');
      eliminar.hidden = fila.dataset.base === 'Sí';
      eliminar.querySelector('input[name="aviso"]').value = fila.dataset.clave;
      detalle.showModal();
    };

    filas.forEach((fila) => {
      fila.addEventListener('click', (evento) => {
        if (evento.target.closest('a, button, form')) return;
        abrir(fila);
      });
      fila.querySelector('[data-aviso-ver]')?.addEventListener('click', (evento) => {
        evento.stopPropagation();
        abrir(fila);
      });
    });
    detalle.querySelectorAll('[data-detalle-cerrar]').forEach((boton) =>
      boton.addEventListener('click', () => detalle.close()));
    detalle.addEventListener('click', (evento) => {
      if (evento.target === detalle) detalle.close();
    });
  }

  // ── Ventana de edición: contador y estado en vivo ──
  const formulario = document.getElementById('aviso-config-form');
  if (formulario) {
    const campos = formulario.elements;
    const contador = document.getElementById('aviso-config-contador');
    const estado = document.getElementById('aviso-config-estado');
    const ventana = document.getElementById('aviso-editar');
    const actualizar = () => {
      const desde = new Date(campos.inicio.value + '-05:00');
      const hasta = new Date(campos.fin.value + '-05:00');
      const fechasValidas = Number.isFinite(+desde) && Number.isFinite(+hasta);
      const ahora = Date.now();
      if (contador) contador.textContent = campos.mensaje.value.length + ' / 2000';
      if (estado) {
        estado.textContent = !campos.activo.checked ? 'Desactivado'
          : !campos.movil.checked && !campos.web.checked ? 'Sin canales'
          : !fechasValidas || hasta <= desde ? 'Revisa las fechas'
          : ahora < desde ? 'Programado' : ahora >= hasta ? 'Vencido' : 'Activo';
        estado.className = 'aviso-pill estado-' + estado.textContent.toLowerCase();
      }
    };
    formulario.addEventListener('input', actualizar);
    actualizar();
    if (ventana?.hasAttribute('data-abrir') && !ventana.open) ventana.showModal();
    ventana?.querySelectorAll('[data-cerrar-editar]').forEach((boton) =>
      boton.addEventListener('click', () => ventana.close()));
    ventana?.addEventListener('click', (evento) => {
      if (evento.target === ventana) ventana.close();
    });
  }

  // ── Avisos vigentes (web y móvil): cierre y vencimiento ──
  const pendientes = [];
  const programarVencimiento = (vence, cerrar) => {
    let timer;
    const esperar = () => {
      const restante = vence - Date.now();
      if (restante <= 0) cerrar();
      else timer = setTimeout(esperar, Math.min(restante, 2_147_483_647));
    };
    esperar();
    return () => clearTimeout(timer);
  };

  for (const aviso of document.querySelectorAll('.aviso-nucleus[data-vence]')) {
    const vence = Date.parse(aviso.dataset.vence);
    if (!Number.isFinite(vence)) continue;
    if (!aviso.dataset.aviso) {
      programarVencimiento(vence, () => { aviso.hidden = true; });
      continue;
    }
    const modal = aviso instanceof HTMLDialogElement;
    const clave = 'aviso-nucleus:' + (modal ? 'movil:' : 'web:') + aviso.dataset.aviso;
    try { if (sessionStorage.getItem(clave)) continue; } catch (_) { /* Almacenamiento no disponible. */ }
    pendientes.push({aviso, modal, clave, vence});
  }

  function mostrarSiguiente() {
    while (pendientes.length && pendientes[0].vence <= Date.now()) pendientes.shift();
    if (!pendientes.length) return;
    const {aviso, modal, clave, vence} = pendientes.shift();
    const terminar = () => {
      cancelarVencimiento();
      aviso.hidden = true;
      try { sessionStorage.setItem(clave, '1'); } catch (_) { /* Almacenamiento no disponible. */ }
      mostrarSiguiente();
    };
    if (modal) {
      aviso.addEventListener('close', terminar, {once: true});
      aviso.showModal();
    } else {
      aviso.hidden = false;
      aviso.querySelector('[data-cerrar-aviso]').addEventListener('click', terminar, {once: true});
    }
    const cancelarVencimiento = programarVencimiento(vence, () => {
      if (modal) aviso.close();
      else queueMicrotask(terminar);
    });
  }

  mostrarSiguiente();
})();
