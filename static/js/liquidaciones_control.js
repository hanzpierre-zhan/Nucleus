/* Liquidaciones · Vista Control (Excel). Control y seguimiento de expedientes. */
(() => {
  'use strict';
  const $ = id => document.getElementById(id);
  const el = (tag, cls, texto) => { const n = document.createElement(tag); if (cls) n.className = cls; if (texto !== undefined) n.textContent = texto; return n; };
  const plano = t => String(t ?? '').normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase();
  const dinero = v => (v === '' || v == null) ? '—' : 'S/ ' + formatoMoneda.format(v);
  const crudo = v => (v === '' || v == null) ? '—' : String(v);

  // Grupo de origen de cada columna: módulo del que se jala el dato.
  const GRUPOS = {
    identificacion: {t: 'Identificación'},
    cotizaciones: {t: 'Cotizaciones'},
    proveedor: {t: 'Proveedor'},
    cajachica: {t: 'Caja Chica'},
    flm: {t: 'Operación FLM'},
    liquidaciones: {t: 'Liquidaciones'},
  };

  // Campos de control con las etiquetas de Nucleus, agrupados por módulo de origen.
  const COLUMNAS = [
    // Identificación (columnas fijas)
    {k: 'presupuesto', t: 'N.º de cotización', grupo: 'identificacion'},
    {k: 'expense', t: 'N.º Expense', campo: 'numero_expense', input: 'text', grupo: 'identificacion'},
    {k: 'anexo', t: 'Código AJB/EJB', campo: 'codigo_ajb_ejb', input: 'text', grupo: 'identificacion'},
    // Cotizaciones
    {k: 'cliente', t: 'Proyecto', grupo: 'cotizaciones'},
    {k: 'gestor_hw', t: 'Nombre del cliente', grupo: 'cotizaciones'},
    {k: 'site_id', t: 'Código site', grupo: 'cotizaciones'},
    {k: 'site', t: 'Nombre site', grupo: 'cotizaciones'},
    {k: 'region', t: 'Región', grupo: 'cotizaciones'},
    {k: 'tipo', t: 'Tipo de cotización', grupo: 'cotizaciones'},
    {k: 'subtipo', t: 'Subtipo de cotización', grupo: 'cotizaciones'},
    {k: 'descripcion', t: 'Descripción', grupo: 'cotizaciones'},
    {k: 'ticket', t: 'N.º de WO', detalle: 'wo', grupo: 'cotizaciones'},
    {k: 'facturas', t: 'Total de cotización sin FEE', money: true, grupo: 'cotizaciones'},
    {k: 'fee', t: 'FEE (%)', porcentaje: true, grupo: 'cotizaciones'},
    {k: 'total_fee', t: 'Total con FEE', money: true, grupo: 'cotizaciones'},
    {k: 'cotizacion', t: 'Cotización', grupo: 'cotizaciones'},
    {k: 'correo_ppto', t: 'Correo de validación de PPTO', grupo: 'cotizaciones'},
    {k: 'correo_asunto', t: 'Correo o asunto', grupo: 'cotizaciones'},
    {k: 'creado_por', t: 'Cotizador', grupo: 'cotizaciones'},
    {k: 'fecha_creacion', t: 'Fecha de creación', grupo: 'cotizaciones'},
    // Proveedor
    {k: 'numero_factura', t: 'N.º de factura', grupo: 'proveedor'},
    {k: 'po', t: 'N.º OC', detalle: 'oc', grupo: 'proveedor'},
    {k: 'subtotal_factura', t: 'Subtotal factura', money: true, grupo: 'proveedor'},
    {k: 'total_oc', t: 'Total de OC', money: true, detalle: 'oc', grupo: 'proveedor'},
    // Caja Chica
    {k: 'caja_chica', t: 'Solicitudes Caja Chica', detalle: 'caja', grupo: 'cajachica'},
    {k: 'monto_caja_chica', t: 'Monto solicitado Caja Chica', money: true, detalle: 'caja', grupo: 'cajachica'},
    // Operación FLM
    {k: 'fm_office', t: 'FM Oficina', grupo: 'flm'},
    {k: 'fecha_ejecucion', t: 'Fecha de ejecución', grupo: 'flm'},
    {k: 'periodo', t: 'Período de ejecución', campo: 'periodo_ejecucion', input: 'month', grupo: 'flm'},
    {k: 'reporte_fotografico', t: 'Reporte fotográfico', detalle: 'reporte', grupo: 'flm'},
    {k: 'correo_reporte', t: 'Correo de validación del reporte', grupo: 'flm'},
    {k: 'documentador', t: 'Documentador Responsable', grupo: 'flm'},
    // Liquidaciones
    {k: 'condicion', t: 'Condición', grupo: 'liquidaciones'},
    {k: 'lpus', t: 'LPU asociado', vacia: true, grupo: 'liquidaciones'},
    {k: 'cotizaciones_asociadas', t: 'Cotizaciones asociadas', grupo: 'liquidaciones'},
    {k: 'valor_faltante', t: 'Diferencia', money: true, grupo: 'liquidaciones'},
    {k: 'comprobante', t: 'Comprobante', grupo: 'liquidaciones'},
    {k: 'documentacion', t: 'Documentación', porcentaje: true, grupo: 'liquidaciones'},
    {k: 'status', t: 'Estado de liquidación', campo: 'estado_liquidacion', grupo: 'liquidaciones'},
    {k: 'repositorio', t: 'Repositorio', detalle: 'expediente', grupo: 'liquidaciones'},
    {k: 'mes', t: 'Mes de cierre', campo: 'mes_cierre', input: 'month', grupo: 'liquidaciones'},
    {k: 'observaciones', t: 'Observaciones', campo: 'observacion', input: 'text', grupo: 'liquidaciones'},
    {k: 'estado_correo', t: 'Estado de correo de validación', campo: 'estado_correo', grupo: 'liquidaciones'},
  ];

  const identificadores = ['presupuesto', 'expense', 'anexo'];
  const seleccionadas = new Set(COLUMNAS.map(col => col.k));
  let registros = [], estadosLiquidacion = [], estadosCorreo = [];
  const seleccion = new Set();
  let casillaTodos = null;
  let idsPaginaActual = [];
  let filasPagina = [];
  let cargandoAsuntos = false;
  const busquedas = new Map();
  const filtros = new Map();
  const filtro = $('lqc-filtro');
  const filasPorPagina = 50;
  const columnasDocumentos = new Set(['cotizacion', 'correo_ppto', 'correo_reporte']);
  const indiceBusqueda = new WeakMap();
  const formatoMoneda = new Intl.NumberFormat('es-PE', {minimumFractionDigits: 2, maximumFractionDigits: 2});
  let orden, pagina = 0, temporizadorBusqueda;
  const mostrar = (col, fila) => formato(col, fila[col.k]);
  const comparar = new Intl.Collator('es', {numeric: true, sensitivity: 'base'}).compare;
  function texto(fila) {
    if (!indiceBusqueda.has(fila)) indiceBusqueda.set(fila, plano(COLUMNAS.map(col => fila[col.k]).join(' ')));
    return indiceBusqueda.get(fila);
  }
  const visibles = (omitirFiltro) => {
    const q = plano($('lqc-buscar').value.trim());
    const cliente = $('lqc-cliente').value;
    const estado = $('lqc-liquidacion').value;
    const periodo = $('lqc-produccion').value;
    const activas = COLUMNAS.filter(col => seleccionadas.has(col.k)).map(col => ({
      col, consulta: plano((busquedas.get(col.k) || '').trim()),
      valores: col.k === omitirFiltro ? null : filtros.get(col.k),
    })).filter(({consulta, valores}) => consulta || valores);
    const filas = registros.filter(c => (!cliente || c.cliente === cliente) && (!estado || c.status === estado)
      && (!periodo || (periodo === 'sin-periodo' ? !c.periodo : c.periodo === periodo))
      && (!q || texto(c).includes(q))
      && activas.every(({col, consulta, valores}) => {
        const mostrado = mostrar(col, c);
        return (!valores || valores.has(mostrado)) && (!consulta || plano(mostrado).includes(consulta));
      }));
    if (orden) {
      const {col, direccion} = orden;
      filas.sort((a, b) => direccion * (col.money && a[col.k] && b[col.k]
        ? Number(a[col.k]) - Number(b[col.k]) : comparar(mostrar(col, a), mostrar(col, b))));
    }
    return filas;
  };

  function abrirFiltro(col, boton) {
    const valores = [...new Set(visibles(col.k).map(c => mostrar(col, c)))].sort(comparar);
    const buscar = el('input');
    Object.assign(buscar, {type: 'search', placeholder: 'Buscar en ' + col.t.toLowerCase()});
    const lista = el('div', 'cc-filtro-valores');
    const opciones = valores.map(valor => {
      const etiqueta = el('label');
      const check = el('input');
      check.type = 'checkbox';
      check.checked = filtros.get(col.k)?.has(valor) ?? true;
      etiqueta.append(check, ' ', valor);
      lista.append(etiqueta);
      return {etiqueta, check, valor};
    });
    buscar.addEventListener('input', () => {
      for (const {etiqueta, valor} of opciones) etiqueta.hidden = !plano(valor).includes(plano(buscar.value));
    });
    const pie = el('div', 'cc-filtro-pie');
    const limpiar = el('button', '', 'Limpiar');
    const aplicar = el('button', '', 'Aplicar');
    limpiar.addEventListener('click', () => {
      filtros.delete(col.k);
      filtro.hidden = true;
      pagina = 0;
      pintar();
    });
    aplicar.addEventListener('click', () => {
      const elegidos = opciones.filter(opcion => opcion.check.checked).map(opcion => opcion.valor);
      if (elegidos.length === valores.length) filtros.delete(col.k);
      else filtros.set(col.k, new Set(elegidos));
      filtro.hidden = true;
      pagina = 0;
      pintar();
    });
    pie.append(limpiar, aplicar);
    filtro.replaceChildren(buscar, lista, pie);
    filtro.hidden = false;
    const rect = boton.getBoundingClientRect();
    filtro.style.left = Math.max(8, Math.min(rect.left, window.innerWidth - filtro.offsetWidth - 8)) + 'px';
    filtro.style.top = Math.max(8, Math.min(rect.bottom + 4, window.innerHeight - filtro.offsetHeight - 8)) + 'px';
    buscar.focus();
  }

  function fijarIdentificador(celda, columna) {
    const visibles = identificadores.filter(clave => seleccionadas.has(clave));
    const posicion = visibles.indexOf(columna.k);
    if (posicion < 0) return;
    celda.classList.add('lqc-fija');
    if (posicion === visibles.length - 1) celda.classList.add('lqc-fija-final');
    celda.style.setProperty('--lqc-posicion', posicion);
  }

  function pintar() {
    const visiblesColumnas = COLUMNAS.filter(col => seleccionadas.has(col.k));
    // Fila superior: banda de grupos con el módulo del que sale cada columna.
    const filaGrupos = el('tr', 'lqc-grupos');
    const esquina = el('th', 'lqc-seleccion lqc-grupo-vacio');
    esquina.setAttribute('aria-hidden', 'true');
    filaGrupos.append(esquina);
    for (let i = 0; i < visiblesColumnas.length;) {
      const grupo = visiblesColumnas[i].grupo || 'liquidaciones';
      let j = i + 1;
      while (j < visiblesColumnas.length && (visiblesColumnas[j].grupo || 'liquidaciones') === grupo) j++;
      const banda = el('th', 'lqc-grupo-band lqc-g-' + grupo, (GRUPOS[grupo] || GRUPOS.liquidaciones).t);
      if (visiblesColumnas.slice(i, j).every(col => identificadores.includes(col.k))) {
        banda.classList.add('lqc-grupo-fijo');
      }
      banda.colSpan = j - i;
      banda.scope = 'colgroup';
      filaGrupos.append(banda);
      i = j;
    }
    const fila = el('tr', 'lqc-columnas');
    const cabeceraSeleccion = el('th', 'lqc-seleccion');
    cabeceraSeleccion.scope = 'col';
    casillaTodos = el('input');
    casillaTodos.type = 'checkbox';
    casillaTodos.title = 'Seleccionar todo (ZIP)';
    casillaTodos.setAttribute('aria-label', 'Seleccionar todos los expedientes de esta página');
    casillaTodos.addEventListener('change', () => {
      if (casillaTodos.checked) idsPaginaActual.forEach(id => seleccion.add(id));
      else idsPaginaActual.forEach(id => seleccion.delete(id));
      pintarFilas();
    });
    cabeceraSeleccion.append(casillaTodos);
    fila.append(cabeceraSeleccion);
    let grupoAnterior = '';
    for (const col of visiblesColumnas) {
      const grupo = col.grupo || 'liquidaciones';
      const th = el('th', 'lqc-g-' + grupo + (grupo !== grupoAnterior ? ' lqc-grupo-inicio' : ''));
      grupoAnterior = grupo;
      th.scope = 'col';
      fijarIdentificador(th, col);
      const direccion = orden?.col === col ? orden.direccion : 0;
      th.setAttribute('aria-sort', direccion === 1 ? 'ascending' : direccion === -1 ? 'descending' : 'none');
      const cabecera = el('div', 'cc-th');
      const titulo = el('div', 'cc-th-fila');
      const nombre = el('span', 'cc-th-nombre', col.t);
      nombre.title = col.t;
      const ordenar = el('button', 'cc-th-btn' + (direccion ? ' activo' : ''));
      ordenar.type = 'button';
      ordenar.setAttribute('aria-label', 'Ordenar por ' + col.t);
      ordenar.append(el('i', 'fa-solid ' + (direccion === 1 ? 'fa-sort-up' : direccion === -1 ? 'fa-sort-down' : 'fa-sort')));
      ordenar.addEventListener('click', () => {
        orden = direccion === -1 ? null : {col, direccion: direccion === 1 ? -1 : 1};
        pagina = 0;
        pintar();
      });
      const embudo = el('button', 'cc-th-btn' + (filtros.has(col.k) ? ' activo' : ''));
      embudo.type = 'button';
      embudo.setAttribute('aria-label', 'Filtrar ' + col.t);
      embudo.append(el('i', 'fa-solid fa-filter'));
      embudo.addEventListener('click', evento => {
        evento.stopPropagation();
        abrirFiltro(col, embudo);
      });
      const buscar = el('input', 'cc-th-buscar');
      Object.assign(buscar, {type: 'search', placeholder: 'Buscar…', value: busquedas.get(col.k) || ''});
      buscar.setAttribute('aria-label', 'Buscar en ' + col.t);
      buscar.addEventListener('input', () => {
        busquedas.set(col.k, buscar.value);
        programarBusqueda();
      });
      titulo.append(nombre, ordenar, embudo);
      cabecera.append(titulo, buscar);
      th.append(cabecera);
      fila.append(th);
    }
    $('lqc-tabla').tHead.replaceChildren(filaGrupos, fila);
    pintarFilas();
  }

  function tono(valor) {
    const estado = plano(valor);
    if (['aprobado', 'completo', 'con po', 'culminado', 'validado'].includes(estado)) return 'lqc-ok';
    if (['rechazado', 'observado'].includes(estado)) return 'lqc-alerta';
    if (['pendiente', 'parcial', 'en revision'].includes(estado)) return 'lqc-pendiente';
    if (['en borrador', 'borrador', 'stand by'].includes(estado)) return 'lqc-borrador';
    return '';
  }

  function enlace(texto, ruta) {
    const link = el('a', 'lqc-enlace', texto);
    link.href = ruta;
    link.target = '_blank';
    link.rel = 'noopener';
    return link;
  }

  // Proyecto con su color, como en el resto de Nucleus.
  function chipProyecto(valor) {
    const texto = String(valor || '').trim();
    const clave = plano(texto).replace(/^flm\s*-\s*/, '').trim();
    const colores = {claro: 'lqc-proy-claro', entel: 'lqc-proy-entel',
      integratel: 'lqc-proy-integratel', pext: 'lqc-proy-pext'};
    return el('span', 'lqc-proy ' + (colores[clave] || ''), texto || '—');
  }

  async function detalle(caso, tipo, titulo, clave) {
    const dialogo = $('lqc-detalle');
    const cuerpo = $('lqc-detalle-contenido');
    const ruta = '/liquidaciones/api/registros/' + caso.id;
    $('lqc-detalle-titulo').textContent = titulo + ' · ' + caso.repositorio;
    cuerpo.replaceChildren();
    if (!dialogo.open) dialogo.showModal();

    const bloque = (encabezado, clase) => {
      const seccion = el('section', 'lqc-bloque' + (clase ? ' ' + clase : ''));
      if (encabezado) seccion.append(el('h3', '', encabezado));
      cuerpo.append(seccion);
      return seccion;
    };
    const botonEnlace = (texto, url, icono) => {
      const a = enlace(texto, url);
      a.className = 'lqc-accion';
      if (icono) a.prepend(el('i', 'fa-solid ' + icono));
      return a;
    };

    if (tipo === 'wo') {
      const caja = bloque('Tickets asociados');
      if (!caso.detalle_wo.length) {
        caja.append(el('p', 'lqc-vacio', 'Sin tickets asociados.'));
      } else {
        const lista = el('ul', 'lqc-chips');
        for (const wo of caso.detalle_wo) {
          const chip = el('li', 'lqc-chip', wo.numero);
          if (wo.fm_office) chip.append(el('small', '', 'FM ' + wo.fm_office));
          lista.append(chip);
        }
        caja.append(lista);
      }
    } else if (tipo === 'oc') {
      const caja = bloque(clave === 'total_oc' ? 'Importes de la OC' : 'Órdenes de compra');
      if (clave === 'total_oc') {
        const total = caso.total_oc && caso.total_oc !== '—' ? dinero(caso.total_oc) : '';
        caja.append(el('p', 'lqc-total', 'Total: ' + (total || 'Sin importe registrado')));
      }
      if (!caso.detalle_oc.length) {
        caja.append(el('p', 'lqc-vacio', 'Sin OC registradas.'));
      } else {
        const tabla = el('table', 'lqc-mini');
        const cab = el('tr');
        cab.append(el('th', '', 'N.º de OC'), el('th', 'num', 'Importe'));
        tabla.append(cab);
        for (const oc of caso.detalle_oc) {
          const fila = el('tr');
          fila.append(el('td', '', oc.numero || '—'), el('td', 'num', oc.monto ? dinero(oc.monto) : 'Sin importe'));
          tabla.append(fila);
        }
        caja.append(tabla);
      }
      if (caso.archivos_oc.length) {
        const acciones = el('div', 'lqc-acciones');
        for (const [i, url] of caso.archivos_oc.entries()) {
          acciones.append(botonEnlace('Ver archivo de OC ' + (i + 1), url, 'fa-paperclip'));
        }
        caja.append(acciones);
      }
    } else if (tipo === 'caja') {
      const caja = bloque('Solicitudes de Caja Chica');
      if (!caso.solicitudes_caja_chica.length) {
        caja.append(el('p', 'lqc-vacio', 'Sin solicitudes de Caja Chica.'));
      } else {
        if (caso.solicitudes_caja_chica.length) {
          const zip = el('button', 'lqc-boton', 'Descargar expedientes de Caja Chica');
          zip.type = 'button';
          zip.addEventListener('click', () => descargarZip(zip, '/liquidaciones/api/v2/caja-chica/expedientes',
            caso.solicitudes_caja_chica.map(sol => sol.id)));
          caja.append(zip);
        }
        const lista = el('ul', 'lqc-detalle-lista');
        for (const sol of caso.solicitudes_caja_chica) {
          const item = el('li', '', [sol.codigo, sol.tecnico, sol.estado, sol.monto ? dinero(sol.monto) : ''].filter(Boolean).join(' · '));
          if (sol.foto?.startsWith('/mobile/caja-chica/foto/')) item.append(' ', enlace('Ver depósito', sol.foto));
          lista.append(item);
        }
        caja.append(lista);
      }
    } else {
      // Expediente y reporte fotográfico: acciones arriba y el reporte con sus fotos.
      const acciones = el('div', 'lqc-acciones');
      if (tipo === 'expediente') {
        acciones.append(botonEnlace('Descargar expediente (ZIP)', ruta + '/expediente', 'fa-file-zipper'));
        if (caso.cotizacion_generada) acciones.append(botonEnlace('Ver cotización (PDF)', ruta + '/pdf', 'fa-file-pdf'));
        if (caso.correo_adjunto) acciones.append(botonEnlace('Ver correo adjunto', caso.correo_adjunto, 'fa-envelope'));
        for (const [i, archivo] of caso.archivos_factura.entries()) {
          acciones.append(botonEnlace('Ver factura adjunta ' + (i + 1), archivo, 'fa-file-invoice'));
        }
      }
      if (caso.reporte_fotografico !== 'Pendiente') {
        acciones.append(botonEnlace('Descargar reporte fotográfico (ZIP)', ruta + '/expediente?documentos=reporte', 'fa-images'));
      }
      if (acciones.childElementCount) cuerpo.append(acciones);
      if (tipo === 'expediente') {
        const requisitos = el('details', 'lqc-requisitos');
        requisitos.append(el('summary', '', 'Documentos que aplican al expediente'));
        for (const [claveDoc, tituloDoc] of Object.entries({
          sustento: 'Reporte fotográfico', factura: 'Factura', correo: 'Correo de validación', cotizacion: 'Cotización',
        })) {
          const campo = {k: claveDoc, t: tituloDoc, campo: 'no_aplica_' + claveDoc,
            opciones: [['0', 'Aplica'], ['1', 'No aplica']]};
          const etiqueta = el('label', 'lqc-oc-manual', tituloDoc);
          etiqueta.append(editor(campo, {...caso, [claveDoc]: caso.aplicabilidad[claveDoc]}));
          requisitos.append(etiqueta);
        }
        cuerpo.append(requisitos);
      }
      const aviso = el('p', 'lqc-vacio', 'Cargando el reporte fotográfico…');
      cuerpo.append(aviso);
      try {
        const respuesta = await fetch(ruta + '/sustento');
        if (!respuesta.ok) throw Error('No se pudo cargar el reporte fotográfico.');
        const {registro} = await respuesta.json();
        const reporte = el('div', 'lqc-reporte');
        for (const [fase, archivos] of Object.entries(registro.fotos)) {
          const comentario = registro.comentarios[fase];
          if (!archivos.length && !comentario) continue;
          const seccion = el('section', 'lqc-fase');
          seccion.append(el('h3', '', fase));
          if (comentario) seccion.append(el('p', 'lqc-comentario', comentario));
          if (archivos.length) {
            const galeria = el('div', 'lqc-galeria');
            for (const [i, archivo] of archivos.entries()) {
              const figura = el('figure', 'lqc-foto');
              const a = enlace('', archivo);
              a.title = fase + ' · foto ' + (i + 1);
              const img = el('img');
              img.src = archivo; img.alt = fase + ' foto ' + (i + 1); img.loading = 'lazy';
              a.append(img);
              figura.append(a, el('figcaption', '', 'Foto ' + (i + 1)));
              galeria.append(figura);
            }
            seccion.append(galeria);
          }
          reporte.append(seccion);
        }
        aviso.replaceWith(reporte);
        if (!reporte.childElementCount) cuerpo.append(el('p', 'lqc-vacio', 'El reporte fotográfico está vacío.'));
      } catch (error) {
        aviso.textContent = error.message;
      }
    }
  }

  async function descargarZip(boton, ruta, ids) {
    boton.disabled = true;
    try {
      const respuesta = await fetch(ruta, {
        method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({ids}),
      });
      if (!respuesta.ok) throw Error((await respuesta.json().catch(() => ({}))).error || 'No se pudo preparar el ZIP.');
      const url = URL.createObjectURL(await respuesta.blob());
      const link = el('a');
      link.href = url;
      link.download = 'Expedientes.zip';
      document.body.append(link);
      link.click();
      link.remove();
      setTimeout(() => URL.revokeObjectURL(url), 4000);
    } catch (error) {
      (window.nucleusAlert || alert)(error.message);
    } finally {
      boton.disabled = boton.id === 'lqc-zip' && !seleccion.size;
    }
  }

  function editor(col, caso) {
    let anterior = String(caso[col.k] ?? '');
    const control = el(col.input ? 'input' : 'select', 'lqc-editor' + (col.input ? '' : ' ' + tono(anterior)));
    if (col.input) {
      control.type = col.input;
      if (col.input === 'number') Object.assign(control, {min: '0', step: '0.01', placeholder: 'S/ —'});
      if (col.input === 'text') Object.assign(control, {maxLength: col.k === 'observaciones' ? 4000 : 200, placeholder: 'Ingresar'});
    } else {
      const opciones = col.k === 'estado_correo' ? estadosCorreo : estadosLiquidacion;
      const pares = col.opciones || [...new Set([...opciones, anterior].filter(Boolean))].map(v => [v, v]);
      control.append(...pares.map(([valor, texto]) => new Option(texto, valor)));
    }
    control.value = anterior;
    control.setAttribute('aria-label', col.t + ' · ' + caso.repositorio);
    control.addEventListener('change', async () => {
      if (!control.reportValidity()) { control.value = anterior; return; }
      control.disabled = true;
      try {
        const respuesta = await fetch('/liquidaciones/api/registros/' + caso.id + '?control=1', {
          method: 'PATCH', headers: {'Content-Type': 'application/json'},
          body: JSON.stringify({[col.campo]: control.value}),
        });
        const resultado = await respuesta.json();
        if (!respuesta.ok) throw Error(resultado.error || 'No se pudo guardar el cambio.');
        const actual = resultado.registro;
        const original = registros.find(fila => fila.id === caso.id);
        if (original?.correo_asunto && actual.correo_adjunto === original.correo_adjunto && !actual.correo_asunto) {
          actual.correo_asunto = original.correo_asunto;
          actual.correo_leer_asunto = false;
        }
        anterior = control.value;
        registros = registros.map(fila => fila.id === caso.id ? actual : fila);
        if (actual.periodo !== original?.periodo) actualizarPeriodos();
        pintarFilas();
      } catch (error) {
        control.value = anterior;
        (window.nucleusAlert || alert)(error.message);
      } finally {
        control.disabled = false;
      }
    });
    return control;
  }

  function formato(col, valor) {
    if (col.vacia) return '';
    if (columnasDocumentos.has(col.k)) return Number(valor) === 1 ? 'Sí' : 'Pendiente';
    if (col.money) return dinero(valor);
    if (col.porcentaje && valor != null && valor !== '') return Number(valor).toLocaleString('es-PE') + ' %';
    return crudo(valor);
  }

  function programarBusqueda() {
    clearTimeout(temporizadorBusqueda);
    temporizadorBusqueda = setTimeout(cambiarFiltro, 150);
  }

  function cambiarFiltro() {
    clearTimeout(temporizadorBusqueda);
    pagina = 0;
    pintarFilas();
  }

  function pintarFilas() {
    const filas = visibles();
    const paginas = Math.max(1, Math.ceil(filas.length / filasPorPagina));
    pagina = Math.min(pagina, paginas - 1);
    const inicio = pagina * filasPorPagina;
    const fin = Math.min(inicio + filasPorPagina, filas.length);
    const fragmento = document.createDocumentFragment();
    const columnas = COLUMNAS.filter(col => seleccionadas.has(col.k));
    const cuerpo = $('lqc-tabla').tBodies[0];
    for (const c of filas.slice(inicio, fin)) {
      const f = el('tr');
      const elegir = el('input');
      elegir.type = 'checkbox';
      elegir.checked = seleccion.has(c.id);
      elegir.setAttribute('aria-label', 'Seleccionar expediente ' + c.repositorio);
      elegir.addEventListener('change', () => {
        if (elegir.checked) seleccion.add(c.id);
        else seleccion.delete(c.id);
        sincronizarTodos();
      });
      const celdaSeleccion = el('td', 'lqc-seleccion');
      celdaSeleccion.append(elegir);
      f.append(celdaSeleccion);
      let grupoAnterior = '';
      for (const col of columnas) {
        const valor = c[col.k];
        const grupo = col.grupo || 'liquidaciones';
        const celda = el('td', 'lqc-g-' + grupo + (grupo !== grupoAnterior ? ' lqc-grupo-inicio' : '')
          + (col.money || col.porcentaje ? ' num' : ''));
        grupoAnterior = grupo;
        fijarIdentificador(celda, col);
        const texto = formato(col, valor);
        celda.title = texto;
        if (col.k === 'correo_asunto') {
          // El asunto se lee solo: si aún no llegó, se muestra mientras carga.
          celda.textContent = c.correo_asunto || (c.correo_leer_asunto ? 'Leyendo…' : '—');
        } else if (col.campo) celda.append(editor(col, c));
        else if (col.detalle && (col.detalle === 'oc' ? c.po : col.detalle === 'caja' ? c.caja_chica : valor)) {
          const etiqueta = col.k === 'total_oc' && !valor ? 'Ver importes de OC' : texto;
          const estado = col.k === 'presupuesto' ? c.status : col.detalle === 'reporte' ? valor : '';
          const boton = el('button', 'lqc-detalle-btn ' + tono(estado), etiqueta);
          boton.type = 'button';
          if (col.k === 'presupuesto' && estado) boton.title = texto + ' · ' + estado;
          boton.addEventListener('click', () => detalle(c, col.detalle, col.t, col.k));
          celda.append(boton);
        } else celda.textContent = col.k === 'po' && !valor ? '' : texto;
        if (col.k === 'presupuesto') celda.classList.add('lqc-codigo');
        if (col.k === 'cliente') celda.replaceChildren(chipProyecto(valor));
        if (columnasDocumentos.has(col.k)) {
          const presente = Number(valor) === 1;
          celda.replaceChildren(el('span', 'lqc-insignia ' + (presente ? 'lqc-ok' : 'lqc-pendiente'), texto));
        }
        if (col.k === 'documentacion') {
          const avance = Number(valor);
          celda.replaceChildren(el('span', 'lqc-insignia ' + (avance >= 100 ? 'lqc-ok' : 'lqc-pendiente'), texto));
        }
        if (col.k === 'valor_faltante' && valor !== '' && valor != null) {
          celda.classList.add(Number(valor) === 0 ? 'lqc-ok' : Number(valor) > 0 ? 'lqc-pendiente' : 'lqc-alerta');
        }
        f.append(celda);
      }
      fragmento.append(f);
    }
    cuerpo.replaceChildren(fragmento);
    filasPagina = filas.slice(inicio, fin);
    idsPaginaActual = filasPagina.map(c => c.id);
    sincronizarTodos();
    $('lqc-paginacion').hidden = paginas <= 1;
    $('lqc-pagina').textContent = (filas.length ? inicio + 1 : 0) + '–' + fin + ' de ' + filas.length;
    $('lqc-anterior').disabled = pagina === 0;
    $('lqc-siguiente').disabled = pagina >= paginas - 1;
    const suma = filas.reduce((s, c) => s + (Number(c.total_fee) || 0), 0);
    const cuenta = $('lqc-cuenta');
    if (cuenta) cuenta.textContent = filas.length + ' caso(s) · S/ ' + formatoMoneda.format(suma);
    $('lqc-estado').textContent = filas.length ? '' : 'No hay casos con estos filtros.';
    $('lqc-estado').style.display = filas.length ? 'none' : '';
    pintarResumen();
    pintarEstados();
    cargarAsuntosVisibles();
  }

  // El asunto del correo se lee solo para la página visible: sin botones en la tabla.
  async function cargarAsuntosVisibles() {
    if (cargandoAsuntos) return;
    const pendientes = filasPagina.filter(c => c.correo_leer_asunto);
    if (!pendientes.length) return;
    cargandoAsuntos = true;
    const cola = [...pendientes];
    try {
      await Promise.all(Array.from({length: Math.min(4, cola.length)}, async () => {
        while (cola.length) {
          const caso = cola.shift();
          caso.correo_leer_asunto = false;
          try {
            const respuesta = await fetch('/liquidaciones/api/control/asunto/' + caso.id);
            const datos = await respuesta.json();
            if (respuesta.ok) {
              caso.correo_asunto = datos.asunto || '';
              indiceBusqueda.delete(caso);
            }
          } catch (_) { /* sin asunto legible */ }
        }
      }));
    } finally {
      cargandoAsuntos = false;
    }
    pintarFilas();
  }

  function sincronizarTodos() {
    const zip = $('lqc-zip');
    if (zip) zip.disabled = !seleccion.size;
    if (!casillaTodos) return;
    const marcados = idsPaginaActual.filter(id => seleccion.has(id)).length;
    casillaTodos.checked = idsPaginaActual.length > 0 && marcados === idsPaginaActual.length;
    casillaTodos.indeterminate = marcados > 0 && marcados < idsPaginaActual.length;
  }

  // Tarjetas con los totales del filtro actual.
  function pintarResumen() {
    const filas = visibles();
    const suma = campo => filas.reduce((total, c) => total + (Number(c[campo]) || 0), 0);
    const monto = valor => 'S/ ' + formatoMoneda.format(valor);
    $('lqc-kpi-diferencia').textContent = monto(suma('valor_faltante'));
    $('lqc-kpi-sin-fee').textContent = monto(suma('facturas'));
    $('lqc-kpi-con-fee').textContent = monto(suma('total_fee'));
  }

  // Pestañas por estado de liquidación (el select se mantiene oculto para no duplicar).
  function pintarEstados() {
    const contenedor = $('lqc-estados');
    const actual = $('lqc-liquidacion').value;
    const cliente = $('lqc-cliente').value;
    const estados = [...new Set([...estadosLiquidacion, ...registros.map(c => c.status)].filter(Boolean))];
    const opciones = [['', 'Todos'], ...estados.map(estado => [estado, estado])];
    contenedor.replaceChildren(...opciones.map(([valor, nombre]) => {
      const boton = el('button', 'lqc-estado-tab' + (actual === valor ? ' activo' : ''));
      boton.type = 'button';
      boton.setAttribute('role', 'tab');
      boton.setAttribute('aria-selected', String(actual === valor));
      const cuenta = registros.filter(c => (!cliente || c.cliente === cliente) && (!valor || c.status === valor)).length;
      boton.append(el('span', null, nombre), el('span', 'lqc-estado-cuenta', String(cuenta)));
      boton.addEventListener('click', () => {
        $('lqc-liquidacion').value = valor;
        pagina = 0;
        pintarFilas();
      });
      return boton;
    }));
  }

  function exportar() {
    if (typeof XLSX === 'undefined') { (window.nucleusAlert || alert)('Librería de exportación no disponible.'); return; }
    const filas = visibles().map(c => Object.fromEntries(COLUMNAS.map(col => {
      const valor = c[col.k];
      return [col.t, col.money || col.porcentaje ? (valor == null || valor === '' ? null : Number(valor)) : valor];
    })));
    const libro = XLSX.utils.book_new();
    XLSX.utils.book_append_sheet(libro, XLSX.utils.json_to_sheet(filas, {header: COLUMNAS.map(col => col.t)}), 'Expenses');
    XLSX.writeFile(libro, 'Control_Refacturables.xlsx');
  }

  const formatoPeriodo = new Intl.DateTimeFormat('es-PE', {month: 'long', year: 'numeric', timeZone: 'UTC'});
  function actualizarPeriodos() {
    const select = $('lqc-produccion');
    const actual = select.value;
    const periodos = new Set(registros.map(fila => fila.periodo || 'sin-periodo'));
    if (actual) periodos.add(actual);
    const opciones = [...periodos].filter(periodo => /^\d{4}-(0[1-9]|1[0-2])$/.test(periodo))
      .sort().reverse().map(periodo => new Option(formatoPeriodo.format(new Date(periodo + '-01T00:00:00Z')), periodo));
    if (periodos.has('sin-periodo')) opciones.push(new Option('Sin período de producción', 'sin-periodo'));
    select.replaceChildren(select.options[0], ...opciones);
    select.value = actual;
  }

  async function cargar() {
    const r = await fetch('/liquidaciones/api/control/registros');
    const j = await r.json().catch(() => ({}));
    if (!r.ok) { $('lqc-estado').textContent = j.error || 'No se pudo cargar.'; return; }
    registros = j.registros || [];
    estadosLiquidacion = j.estados || [];
    estadosCorreo = j.estados_correo || [];
    const clientes = [...new Set(registros.map(c => c.cliente).filter(Boolean))].sort();
    const select = $('lqc-cliente');
    const proyectoActual = select.value;
    select.replaceChildren(select.options[0], ...clientes.map(v => new Option(v, v)));
    select.value = clientes.includes(proyectoActual) ? proyectoActual : '';
    const estados = [...new Set([...estadosLiquidacion, ...registros.map(c => c.status)].filter(Boolean))].sort();
    const estado = $('lqc-liquidacion');
    const estadoActual = estado.value;
    estado.replaceChildren(estado.options[0], ...estados.map(v => new Option(v, v)));
    estado.value = estados.includes(estadoActual) ? estadoActual : '';
    actualizarPeriodos();
    const periodoSolicitado = new URLSearchParams(location.search).get('periodo');
    const periodoControl = $('lqc-produccion');
    if (periodoSolicitado && [...periodoControl.options].some(opcion => opcion.value === periodoSolicitado)) {
      periodoControl.value = periodoSolicitado;
    }
    pintar();
  }

  let grupoLista = '';
  for (const col of COLUMNAS) {
    const grupo = col.grupo || 'liquidaciones';
    if (grupo !== grupoLista) {
      grupoLista = grupo;
      const titulo = el('div', 'lqc-columnas-grupo lqc-g-' + grupo,
        (GRUPOS[grupo] || GRUPOS.liquidaciones).t);
      $('lqc-columnas').append(titulo);
    }
    const etiqueta = el('label');
    const check = el('input');
    check.type = 'checkbox';
    check.checked = seleccionadas.has(col.k);
    check.disabled = identificadores.includes(col.k);
    check.addEventListener('change', () => {
      if (check.checked) seleccionadas.add(col.k);
      else seleccionadas.delete(col.k);
      pintar();
    });
    etiqueta.append(check, col.t);
    $('lqc-columnas').append(etiqueta);
  }

  document.addEventListener('click', evento => {
    if (!filtro.contains(evento.target)) filtro.hidden = true;
  });
  document.addEventListener('keydown', evento => {
    if (evento.key === 'Escape' && !filtro.hidden) filtro.hidden = true;
  });
  $('lqc-liquidacion').addEventListener('change', cambiarFiltro);
  $('lqc-buscar').addEventListener('input', programarBusqueda);
  $('lqc-cliente').addEventListener('change', cambiarFiltro);
  $('lqc-produccion').addEventListener('change', cambiarFiltro);
  for (const [id, paso] of [['lqc-anterior', -1], ['lqc-siguiente', 1]]) {
    $(id).addEventListener('click', () => {
      pagina += paso;
      pintarFilas();
      $('lqc-tabla').parentElement.scrollTop = 0;
    });
  }
  $('lqc-excel').addEventListener('click', exportar);
  $('lqc-zip').addEventListener('click', evento => descargarZip(evento.currentTarget,
    '/liquidaciones/api/registros/expedientes?documentos=liquidacion', [...seleccion]));
  cargar().catch(() => { $('lqc-estado').textContent = 'No se pudo cargar el control.'; });
})();
