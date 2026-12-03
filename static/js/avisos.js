(() => {
  const formulario = document.getElementById('aviso-config-form');
  if (formulario) {
    const campos = formulario.elements;
    const titulo = document.getElementById('aviso-previa-titulo');
    const mensaje = document.querySelector('[data-previa-mensaje]');
    const fecha = document.querySelector('[data-previa-fecha]');
    const canal = document.getElementById('aviso-previa-canal');
    const contador = document.getElementById('aviso-config-contador');
    const estado = document.getElementById('aviso-config-estado');
    const ventana = document.getElementById('aviso-previa-dialogo');
    const cerrarPrevia = document.getElementById('aviso-previa-cerrar');
    const reabrir = document.getElementById('aviso-previa-reabrir');
    const formatear = new Intl.DateTimeFormat('es-PE', {
      timeZone: 'America/Lima', day: '2-digit', month: '2-digit', year: 'numeric',
      hour: '2-digit', minute: '2-digit', hourCycle: 'h23',
    });
    const formatearFecha = new Intl.DateTimeFormat('es-PE', {
      timeZone: 'America/Lima', day: '2-digit', month: '2-digit', year: 'numeric',
    });
    const actualizar = () => {
      const desde = new Date(campos.inicio.value + '-05:00');
      const hasta = new Date(campos.fin.value + '-05:00');
      const fechasValidas = Number.isFinite(+desde) && Number.isFinite(+hasta);
      const ahora = Date.now();
      titulo.textContent = campos.titulo.value.trim() || 'Título del aviso';
      mensaje.textContent = campos.mensaje.value.trim() || 'Escribe el mensaje para verlo aquí.';
      contador.textContent = campos.mensaje.value.length + ' / 2000';
      fecha.hidden = !Number.isFinite(+hasta);
      if (!fecha.hidden) {
        fecha.dateTime = hasta.toISOString();
        fecha.textContent = campos.mostrar_hora.checked
          ? formatear.format(hasta) + ' h (Perú)' : formatearFecha.format(hasta);
      }
      canal.hidden = campos.movil.checked;
      estado.textContent = !campos.activo.checked ? 'Desactivado'
        : !campos.movil.checked && !campos.web.checked ? 'Sin canales'
        : !fechasValidas || hasta <= desde ? 'Revisa las fechas'
        : ahora < desde ? 'Programado' : ahora >= hasta ? 'Vencido' : 'Activo';
      estado.classList.toggle('activo', estado.textContent === 'Activo');
    };
    cerrarPrevia.addEventListener('click', () => {
      ventana.hidden = true;
      reabrir.hidden = false;
      reabrir.focus();
    });
    reabrir.addEventListener('click', () => {
      reabrir.hidden = true;
      ventana.hidden = false;
      cerrarPrevia.focus();
    });
    formulario.addEventListener('input', actualizar);
    actualizar();
  }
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
