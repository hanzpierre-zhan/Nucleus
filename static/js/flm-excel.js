(() => {
  'use strict';
  const vista = document.getElementById('flm-excel');
  const obtener = nombre => vista.querySelector('[data-' + nombre + ']');
  const buscar = obtener('buscar'), estado = obtener('estado'), rango = obtener('rango');
  const anterior = obtener('anterior'), siguiente = obtener('siguiente');
  const tabla = vista.querySelector('table');
  const fecha = new Intl.DateTimeFormat('es-PE', {dateStyle: 'short', timeStyle: 'short', timeZone: 'America/Lima'});
  let pagina = 1, clave = '', etiqueta = '', vigente = '', solicitud, temporizador;

  function pintar(datos) {
    const titulos = document.createElement('tr');
    for (const nombre of datos.columnas) {
      const th = document.createElement('th');
      th.scope = 'col';
      th.textContent = nombre;
      titulos.append(th);
    }
    const cuerpo = document.createDocumentFragment();
    for (const valores of datos.filas) {
      const fila = document.createElement('tr');
      for (const valor of valores) fila.insertCell().textContent = valor;
      cuerpo.append(fila);
    }
    tabla.tHead.replaceChildren(titulos);
    tabla.tBodies[0].replaceChildren(cuerpo);
    pagina = datos.pagina;
    anterior.disabled = pagina <= 1;
    siguiente.disabled = pagina >= datos.paginas;
    rango.textContent = datos.total
      ? (datos.inicio + 1) + '–' + (datos.inicio + datos.filas.length) + ' de ' + datos.total
      : 'Sin resultados';
    const instante = Date.parse(datos.actualizado);
    vigente = Number.isFinite(instante) ? 'Excel actualizado ' + fecha.format(instante) : '';
    estado.textContent = vigente;
  }

  async function consultar() {
    clearTimeout(temporizador);
    solicitud?.abort();
    if (document.hidden) return;
    const activa = new AbortController();
    solicitud = activa;
    const url = new URL(vista.dataset.url, location.origin);
    url.searchParams.set('pagina', pagina);
    url.searchParams.set('q', buscar.value.trim());
    const headers = etiqueta && clave === url.search ? {'If-None-Match': etiqueta} : {};
    if (!etiqueta) estado.textContent = 'Leyendo Excel…';
    try {
      const respuesta = await fetch(url, {headers, signal: activa.signal, cache: 'no-store'});
      if ([401, 403].includes(respuesta.status) || respuesta.redirected) {
        tabla.tHead.replaceChildren();
        tabla.tBodies[0].replaceChildren();
        etiqueta = clave = vigente = rango.textContent = '';
        anterior.disabled = siguiente.disabled = true;
        throw Error('Tu sesión venció o ya no tienes acceso a este proyecto.');
      }
      if (respuesta.status === 304) { estado.textContent = vigente; return; }
      const datos = await respuesta.json().catch(() => ({}));
      if (!respuesta.ok || !Array.isArray(datos.filas)) throw Error(datos.error || 'No se pudo leer el Excel.');
      if (activa.signal.aborted) return;
      pintar(datos);
      etiqueta = respuesta.headers.get('ETag') || '';
      clave = url.search;
    } catch (error) {
      if (!activa.signal.aborted) {
        estado.textContent = (error instanceof TypeError ? 'No se recibió respuesta de Nucleus.' : error.message)
          + (etiqueta ? ' Se muestra la última lectura.' : '');
      }
    } finally {
      if (solicitud === activa) {
        solicitud = null;
        if (!document.hidden) temporizador = setTimeout(consultar, 15000);
      }
    }
  }

  buscar.addEventListener('input', () => {
    clearTimeout(temporizador);
    solicitud?.abort();
    solicitud = null;
    pagina = 1;
    temporizador = setTimeout(consultar, 250);
  });
  anterior.addEventListener('click', () => { pagina--; consultar(); });
  siguiente.addEventListener('click', () => { pagina++; consultar(); });
  obtener('actualizar').addEventListener('click', consultar);
  document.addEventListener('visibilitychange', consultar);
  consultar();
})();
