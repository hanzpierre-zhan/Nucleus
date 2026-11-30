/* Ventana de cargo: guarda el cargo en Dataper o la deja para más tarde. Si algo falla, igual se puede cerrar. */
(() => {
  const velo = document.getElementById('cargo-movil');
  if (!velo) return;
  const form = document.getElementById('cargo-movil-form'), select = document.getElementById('cargo-movil-select');
  const error = document.getElementById('cargo-movil-error'), csrf = () => document.getElementById('csrf')?.value || '';
  const enviar = cuerpo => fetch('/form-pruebas/cargo', {method: 'POST', headers: {'Content-Type': 'application/json', 'X-CSRF-Token': csrf()}, body: JSON.stringify(cuerpo)});
  const cerrar = () => velo.remove();
  document.getElementById('cargo-movil-luego').addEventListener('click', () => { enviar({mas_tarde: true}).catch(() => {}); cerrar(); });
  form.addEventListener('submit', async ev => {
    ev.preventDefault();
    error.hidden = true;
    if (!select.value) { error.textContent = 'Elige tu cargo de la lista.'; error.hidden = false; select.focus(); return; }
    const boton = form.querySelector('[type=submit]'); boton.disabled = true;
    try {
      const r = await enviar({cargo: select.value});
      const j = await r.json().catch(() => ({}));
      if (!r.ok) throw new Error(j.error || 'No se pudo guardar. Puedes intentarlo más tarde.');
      location.reload();
    } catch (e) {
      boton.disabled = false; error.textContent = e.message; error.hidden = false;
    }
  });
  select.focus();
})();
