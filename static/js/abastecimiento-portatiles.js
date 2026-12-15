(() => {
  'use strict';
  const panel = document.getElementById('ab-generadores-excel');
  if (!panel) return;
  const estado = panel.querySelector('[data-excel-estado]');
  const paginas = panel.querySelector('[data-excel-paginas]');
  const rango = panel.querySelector('[data-excel-rango]');
  const anterior = panel.querySelector('[data-excel-anterior]');
  const siguiente = panel.querySelector('[data-excel-siguiente]');
  const actualizarBoton = panel.querySelector('[data-excel-actualizar]');
  const tabla = panel.querySelector('table');
  const tabs = [...panel.querySelectorAll('[data-gen-tab]')];
  const buscarGeneral = document.getElementById('cc-buscar');
  const fecha = new Intl.DateTimeFormat('es-PE', {dateStyle: 'short', timeStyle: 'short', timeZone: 'America/Lima'});
  const porPagina = 25;
  const plano = valor => valor.normalize('NFD').replace(/\p{M}/gu, '').toLowerCase();
  let enlaces = {};
  try { enlaces = JSON.parse(panel.dataset.enlaces || '{}'); } catch (_) { enlaces = {}; }
  const estados = new Map();
  let proyecto = (tabs.find(tab => tab.getAttribute('aria-selected') === 'true') || tabs[0])?.dataset.genTab || 'claro';
  let controlador = null, temporizador = null, turno = 0;

  const datosProyecto = clave => {
    if (!estados.has(clave)) {
      estados.set(clave, {columnas: [], filas: [], etiqueta: '', texto: '', pagina: 0, sinEnlace: false, error: ''});
    }
    return estados.get(clave);
  };

  function pintar() {
    const datos = datosProyecto(proyecto);
    const consulta = plano((buscarGeneral?.value || '').trim());
    const visibles = consulta ? datos.filas.filter(fila => fila.texto.includes(consulta)) : datos.filas;
    datos.pagina = Math.max(0, Math.min(datos.pagina, Math.ceil(visibles.length / porPagina) - 1));
    const inicio = datos.pagina * porPagina;
    const fin = Math.min(inicio + porPagina, visibles.length);

    const cabecera = document.createElement('tr');
    for (const titulo of datos.columnas) {
      const th = document.createElement('th');
      th.scope = 'col';
      th.textContent = titulo;
      cabecera.append(th);
    }
    tabla.tHead.replaceChildren();
    if (datos.columnas.length) tabla.tHead.append(cabecera);

    const cuerpo = document.createDocumentFragment();
    if (!datos.columnas.length) {
      const fila = document.createElement('tr');
      const celda = document.createElement('td');
      celda.className = 'ab-gen-vacio';
      celda.textContent = datos.error || (datos.sinEnlace ? 'Sin enlace configurado para este proyecto.' : 'Cargando datos…');
      fila.append(celda);
      cuerpo.append(fila);
    } else {
      for (const fila of visibles.slice(inicio, fin)) {
        const tr = document.createElement('tr');
        for (const valor of fila.celdas) {
          const celda = document.createElement('td');
          celda.textContent = valor;
          tr.append(celda);
        }
        cuerpo.append(tr);
      }
      if (!visibles.length) {
        const fila = document.createElement('tr');
        const celda = document.createElement('td');
        celda.className = 'ab-gen-vacio';
        celda.colSpan = Math.max(1, datos.columnas.length);
        celda.textContent = 'Sin coincidencias.';
        fila.append(celda);
        cuerpo.append(fila);
      }
    }
    tabla.tBodies[0].replaceChildren(cuerpo);
    paginas.hidden = !datos.filas.length;
    rango.textContent = visibles.length ? (inicio + 1) + '-' + fin + ' de ' + visibles.length : 'Sin coincidencias';
    anterior.disabled = datos.pagina === 0;
    siguiente.disabled = fin >= visibles.length;

    const cuenta = panel.querySelector(`[data-gen-cuenta="${proyecto}"]`);
    if (cuenta) cuenta.textContent = datos.columnas.length ? String(datos.filas.length) : '—';
    estado.textContent = datos.error || datos.texto;
  }

  async function actualizar() {
    clearTimeout(temporizador);
    if (document.hidden) return;
    const actual = proyecto;
    const datos = datosProyecto(actual);
    const miTurno = ++turno;
    controlador?.abort();
    const control = new AbortController();
    controlador = control;
    actualizarBoton.disabled = true;
    if (!datos.columnas.length && !datos.sinEnlace) {
      estado.textContent = 'Leyendo Excel…';
      pintar();
    }
    try {
      const url = new URL(panel.dataset.excel, location.origin);
      url.searchParams.set('proyecto', actual);
      const headers = datos.etiqueta ? {'If-None-Match': datos.etiqueta} : {};
      const respuesta = await fetch(url, {headers, cache: 'no-store', signal: control.signal});
      if (miTurno !== turno) return;
      if (respuesta.status === 304) {
        pintar();
        return;
      }
      const cuerpo = await respuesta.json().catch(() => ({}));
      if (!respuesta.ok) {
        if (respuesta.status === 503 && cuerpo.sin_enlace) {
          datos.columnas = [];
          datos.filas = [];
          datos.etiqueta = '';
          datos.texto = '';
          datos.sinEnlace = true;
          datos.error = '';
          pintar();
          return;
        }
        throw Error(cuerpo.error || 'No se pudo leer el Excel de Generadores portátiles.');
      }
      datos.columnas = Array.isArray(cuerpo.columnas) ? cuerpo.columnas : [];
      datos.filas = (Array.isArray(cuerpo.filas) ? cuerpo.filas : []).map(celdas => ({
        celdas, texto: plano(celdas.join(' ')),
      }));
      datos.etiqueta = respuesta.headers.get('ETag') || '';
      datos.sinEnlace = false;
      datos.error = '';
      datos.pagina = 0;
      const instante = Date.parse(cuerpo.actualizado || '');
      datos.texto = datos.filas.length + ' fila' + (datos.filas.length === 1 ? '' : 's')
        + (Number.isFinite(instante) ? ' · Actualizado ' + fecha.format(instante) : '');
      pintar();
    } catch (error) {
      if (error?.name === 'AbortError' || miTurno !== turno) return;
      datos.error = error instanceof TypeError ? 'Se perdió la conexión con Nucleus.' : error.message;
      pintar();
    } finally {
      if (miTurno === turno) {
        controlador = null;
        actualizarBoton.disabled = false;
        if (!document.hidden) temporizador = setTimeout(actualizar, 15000);
      }
    }
  }

  tabs.forEach(tab => tab.addEventListener('click', () => {
    const clave = tab.dataset.genTab;
    if (!clave || clave === proyecto) return;
    proyecto = clave;
    tabs.forEach(otro => {
      const activo = otro === tab;
      otro.classList.toggle('activa', activo);
      otro.setAttribute('aria-selected', String(activo));
    });
    clearTimeout(temporizador);
    actualizar();
  }));

  document.addEventListener('visibilitychange', () => {
    clearTimeout(temporizador);
    if (!document.hidden) actualizar();
  });
  actualizarBoton.addEventListener('click', actualizar);
  buscarGeneral?.addEventListener('input', () => {
    datosProyecto(proyecto).pagina = 0;
    pintar();
  });
  anterior.addEventListener('click', () => { datosProyecto(proyecto).pagina--; pintar(); });
  siguiente.addEventListener('click', () => { datosProyecto(proyecto).pagina++; pintar(); });
  pintar();
  actualizar();
})();
