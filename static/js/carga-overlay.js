/* Overlay de carga reutilizable para exportaciones y procesos que tardan. */
(() => {
  'use strict';
  let caja = null;
  function crear() {
    if (caja) return caja;
    caja = document.createElement('div');
    caja.className = 'nx-carga';
    caja.setAttribute('role', 'status');
    caja.setAttribute('aria-live', 'polite');
    caja.hidden = true;
    const interior = document.createElement('div');
    interior.className = 'nx-carga-caja';
    const icono = document.createElement('i');
    icono.className = 'fa-solid fa-spinner fa-spin';
    icono.setAttribute('aria-hidden', 'true');
    const titulo = document.createElement('strong');
    const nota = document.createElement('small');
    nota.textContent = 'Puede tardar unos segundos. No cierres la página.';
    interior.append(icono, titulo, nota);
    caja.append(interior);
    document.body.append(caja);
    caja._titulo = titulo;
    caja._nota = nota;
    return caja;
  }
  window.NucleusCarga = {
    mostrar(texto, detalle) {
      const c = crear();
      c._titulo.textContent = texto || 'Cargando…';
      c._nota.textContent = detalle || 'Puede tardar unos segundos. No cierres la página.';
      c.hidden = false;
    },
    ocultar() {
      if (caja) caja.hidden = true;
    },
  };
})();
