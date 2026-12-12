(() => {
  'use strict';
  const panel = document.getElementById('ab-excel-portatiles');
  if (!panel) return;
  const buscar = panel.querySelector('[data-excel-buscar]');
  const estado = panel.querySelector('[data-excel-estado]');
  const paginas = panel.querySelector('[data-excel-paginas]');
  const rango = panel.querySelector('[data-excel-rango]');
  const anterior = panel.querySelector('[data-excel-anterior]');
  const siguiente = panel.querySelector('[data-excel-siguiente]');
  const actualizarBoton = panel.querySelector('[data-excel-actualizar]');
  const tabla = panel.querySelector('table');
  const fecha = new Intl.DateTimeFormat('es-PE', {dateStyle: 'short', timeStyle: 'short', timeZone: 'America/Lima'});
  const porPagina = 25;
  let filas = [], pagina = 0, etiqueta = '', controlador, temporizador;

  const plano = valor => valor.normalize('NFD').replace(/\p{M}/gu, '').toLowerCase();
  function pintar() {
    const consulta = plano(buscar.value.trim());
    const visibles = consulta ? filas.filter(fila => fila.texto.includes(consulta)) : filas;
    pagina = Math.max(0, Math.min(pagina, Math.ceil(visibles.length / porPagina) - 1));
    const inicio = pagina * porPagina;
    const fin = Math.min(inicio + porPagina, visibles.length);
    const fragmento = document.createDocumentFragment();
    for (const fila of visibles.slice(inicio, fin)) {
      const tr = document.createElement('tr');
      for (const valor of fila.celdas) tr.insertCell().textContent = valor;
      fragmento.append(tr);
    }
    tabla.tBodies[0].replaceChildren(fragmento);
    paginas.hidden = !filas.length;
    rango.textContent = visibles.length ? (inicio + 1) + '–' + fin + ' de ' + visibles.length : 'Sin coincidencias';
    anterior.disabled = pagina === 0;
    siguiente.disabled = fin >= visibles.length;
  }

  async function actualizar() {
    clearTimeout(temporizador);
    if (document.hidden || controlador) return;
    const consulta = new AbortController();
    controlador = consulta;
    actualizarBoton.disabled = true;
    if (!etiqueta) estado.textContent = 'Leyendo Excel…';
    try {
      const respuesta = await fetch(panel.dataset.excel, {
        cache: 'no-store', signal: consulta.signal, headers: etiqueta ? {'If-None-Match': etiqueta} : {},
      });
      if ([401, 403].includes(respuesta.status) || respuesta.redirected) {
        filas = [];
        etiqueta = estado.dataset.vigente = '';
        tabla.tHead.replaceChildren();
        pintar();
        throw Error('Tu sesión venció o ya no tienes acceso a la bitácora.');
      }
      if (respuesta.status !== 304) {
        const datos = await respuesta.json().catch(() => ({}));
        if (!respuesta.ok) throw Error(datos.error || 'No se pudo consultar el Excel.');
        const cabecera = document.createElement('tr');
        for (const titulo of datos.columnas) {
          const th = document.createElement('th');
          th.scope = 'col';
          th.textContent = titulo;
          cabecera.append(th);
        }
        tabla.tHead.replaceChildren(cabecera);
        filas = datos.filas.map(celdas => ({celdas, texto: plano(celdas.join(' '))}));
        etiqueta = respuesta.headers.get('ETag') || '';
        pintar();
        const instante = Date.parse(datos.actualizado);
        estado.dataset.vigente = filas.length + ' filas' + (Number.isFinite(instante) ? ' · Archivo actualizado ' + fecha.format(instante) : '');
      }
      estado.textContent = estado.dataset.vigente || '';
    } catch (error) {
      if (error.name !== 'AbortError') {
        estado.textContent = (error instanceof TypeError ? 'Se perdió la conexión con Nucleus.' : error.message)
          + (filas.length ? ' Se muestra la última lectura.' : '');
      }
    } finally {
      if (controlador === consulta) {
        controlador = null;
        actualizarBoton.disabled = false;
        if (!document.hidden) temporizador = setTimeout(actualizar, 15000);
      }
    }
  }

  document.addEventListener('visibilitychange', () => {
    if (!document.hidden) actualizar();
    else {
      clearTimeout(temporizador);
      controlador?.abort();
      controlador = null;
    }
  });
  actualizarBoton.addEventListener('click', actualizar);
  buscar.addEventListener('input', () => { pagina = 0; pintar(); });
  anterior.addEventListener('click', () => { pagina--; pintar(); });
  siguiente.addEventListener('click', () => { pagina++; pintar(); });
  actualizar();
})();
