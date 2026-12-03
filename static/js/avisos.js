(() => {
  const formulario = document.getElementById('aviso-config-form');
  formulario?.addEventListener('input', () => {
    formulario.querySelector('[data-previa-titulo]').textContent = formulario.elements.titulo.value;
    formulario.querySelector('[data-previa-mensaje]').textContent = formulario.elements.mensaje.value;
  });
  const cerrar = aviso => {
    if (aviso instanceof HTMLDialogElement && aviso.open) aviso.close();
    else aviso.hidden = true;
  };
  for (const aviso of document.querySelectorAll('.aviso-nucleus[data-vence]')) {
    const vence = Date.parse(aviso.dataset.vence);
    const esperar = () => {
      const restante = vence - Date.now();
      if (restante <= 0) cerrar(aviso);
      else setTimeout(esperar, Math.min(restante, 2_147_483_647));
    };
    if (!Number.isFinite(vence) || vence <= Date.now()) {
      cerrar(aviso);
      continue;
    }
    esperar();
    if (!aviso.dataset.aviso) continue;
    const modal = aviso instanceof HTMLDialogElement;
    const clave = 'aviso-nucleus:' + (modal ? 'movil:' : 'web:') + aviso.dataset.aviso;
    try { if (sessionStorage.getItem(clave)) continue; } catch (_) { /* Almacenamiento no disponible. */ }
    const recordar = () => {
      try { sessionStorage.setItem(clave, '1'); } catch (_) { /* Almacenamiento no disponible. */ }
    };
    if (modal) {
      aviso.addEventListener('close', recordar, {once: true});
      aviso.showModal();
    } else {
      aviso.hidden = false;
      aviso.querySelector('[data-cerrar-aviso]').addEventListener('click', () => {
        recordar();
        cerrar(aviso);
      });
    }
  }
})();
