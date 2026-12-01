// Menú lateral: plegar, modo noche, grupos, menú de usuario y contador de Caja Chica.
(function () {
  const barra = document.querySelector('.app-sidebar.sb');
  if (!barra) return;
  const leer = (clave, defecto) => { try { return localStorage.getItem(clave) ?? defecto; } catch (_) { return defecto; } };
  const guardar = (clave, valor) => { try { localStorage.setItem(clave, valor); } catch (_) {} };

  // Plegar / desplegar (se recuerda en el navegador)
  const plegar = document.getElementById('sidebar-collapse');
  const iconoPlegar = () => {
    plegar.querySelector('i').className = document.body.classList.contains('sidebar-collapsed') ? 'fa-solid fa-chevron-right' : 'fa-solid fa-chevron-left';
  };
  if (leer('nucleus-sidebar') === 'collapsed') document.body.classList.add('sidebar-collapsed');
  iconoPlegar();
  plegar.addEventListener('click', () => {
    const cerrado = document.body.classList.toggle('sidebar-collapsed');
    guardar('nucleus-sidebar', cerrado ? 'collapsed' : 'expanded');
    iconoPlegar();
    window.dispatchEvent(new Event('resize'));
  });

  // Modo noche (interruptor)
  const noche = document.getElementById('theme-toggle');
  const pintarNoche = () => {
    const oscuro = document.body.classList.contains('dark-mode');
    noche.setAttribute('aria-checked', String(oscuro));
    noche.querySelector('i').className = oscuro ? 'fa-solid fa-sun' : 'fa-solid fa-moon';
  };
  pintarNoche();
  noche.addEventListener('click', () => {
    const oscuro = document.body.classList.toggle('dark-mode');
    guardar('nucleus-theme', oscuro ? 'dark' : 'light');
    pintarNoche();
  });

  // Grupos: se recuerda cuáles están abiertos; el que tiene la página actual se abre solo.
  let abiertos = {};
  try { abiertos = JSON.parse(leer('nucleus-sb-grupos-v2', '{}')) || {}; } catch (_) {}
  barra.querySelectorAll('.sb-grupo').forEach(grupo => {
    const boton = grupo.querySelector('.sb-grupo-btn');
    const clave = grupo.dataset.grupo;
    const activo = grupo.querySelector('.sidebar-link.active');
    // data-cerrado: grupo contraído por defecto (p. ej. Backup) hasta que el usuario lo abra.
    const porDefecto = !grupo.dataset.cerrado;
    boton.setAttribute('aria-expanded', String(Boolean(activo) || (clave in abiertos ? abiertos[clave] !== false : porDefecto)));
    boton.addEventListener('click', () => {
      const abrir = boton.getAttribute('aria-expanded') !== 'true';
      boton.setAttribute('aria-expanded', String(abrir));
      abiertos[clave] = abrir;
      guardar('nucleus-sb-grupos-v2', JSON.stringify(abiertos));
    });
  });

  // Secciones del menú (Indicadores, Operación FLM, Personal…): el título las contrae o despliega.
  // Empiezan contraídas, salvo la de la página actual e Indicadores / Operación FLM; se recuerda lo que abre o cierra cada usuario.
  let secciones = {};
  try { secciones = JSON.parse(leer('nucleus-sb-secciones-2', '{}')) || {}; } catch (_) {}
  const nav = barra.querySelector('.sidebar-nav');
  if (nav) [...nav.querySelectorAll(':scope > .sidebar-section-label')].forEach(titulo => {
    const items = document.createElement('div'); items.className = 'sb-seccion-items';
    let sig = titulo.nextElementSibling;
    while (sig && !sig.classList.contains('sidebar-section-label')) { const actual = sig; sig = sig.nextElementSibling; items.append(actual); }
    if (!items.children.length) { titulo.remove(); return; }
    titulo.after(items);
    const clave = titulo.textContent.trim().toLowerCase();
    const flecha = document.createElement('i'); flecha.className = 'fa-solid fa-chevron-down sb-seccion-flecha'; flecha.setAttribute('aria-hidden', 'true');
    titulo.append(flecha); titulo.classList.add('sb-seccion-btn');
    titulo.setAttribute('role', 'button'); titulo.tabIndex = 0;
    // Indicadores y Operación FLM se ven abiertas por defecto (si el usuario no las cerró).
    const abiertaPorDefecto = /^(indicadores|operaci[oó]n flm)$/.test(clave);
    const abierta = Boolean(items.querySelector('.sidebar-link.active')) || (clave in secciones ? secciones[clave] === true : abiertaPorDefecto);
    const poner = abrir => { titulo.setAttribute('aria-expanded', String(abrir)); items.classList.toggle('sb-seccion-cerrada', !abrir); };
    poner(abierta);
    const alternar = () => {
      const abrir = titulo.getAttribute('aria-expanded') !== 'true';
      poner(abrir); secciones[clave] = abrir; guardar('nucleus-sb-secciones-2', JSON.stringify(secciones));
    };
    titulo.addEventListener('click', alternar);
    titulo.addEventListener('keydown', e => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); alternar(); } });
  });

  // Menú del usuario
  const usuario = document.getElementById('sb-usuario-btn'), menuUsuario = document.getElementById('sb-usuario-menu');
  const cerrarUsuario = () => { menuUsuario.hidden = true; usuario.setAttribute('aria-expanded', 'false'); };
  usuario.addEventListener('click', e => {
    e.stopPropagation();
    const abrir = menuUsuario.hidden;
    menuUsuario.hidden = !abrir; usuario.setAttribute('aria-expanded', String(abrir));
  });
  document.addEventListener('click', e => { if (!menuUsuario.hidden && !menuUsuario.contains(e.target)) cerrarUsuario(); });
  document.addEventListener('keydown', e => { if (e.key === 'Escape' && !menuUsuario.hidden) { cerrarUsuario(); usuario.focus(); } });

})();
