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
    liquidaciones: {t: 'Liquidación'},
  };

  // Campos de control con las etiquetas de Nucleus, agrupados por módulo de origen.
  const COLUMNAS = [
    // Identificación (columnas fijas)
    {k: 'presupuesto', t: 'N.º de cotización', grupo: 'identificacion'},
    {k: 'expense', t: 'N.º Expense', campo: 'numero_expense', input: 'text', grupo: 'identificacion'},
    {k: 'anexo', t: 'Código AJB/EJB', campo: 'codigo_ajb_ejb', input: 'text', grupo: 'identificacion'},
    {k: 'modulo', t: 'Módulo actual', grupo: 'identificacion'},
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
    {k: 'correo_asunto', t: 'Correo o asunto', grupo: 'cotizaciones'},
    {k: 'creado_por', t: 'Cotizador', grupo: 'cotizaciones'},
    {k: 'fecha_creacion', t: 'Fecha de creación', grupo: 'cotizaciones'},
    {k: 'facturas', t: 'Total sin FEE', money: true, grupo: 'cotizaciones'},
    {k: 'fee', t: 'FEE (%)', porcentaje: true, grupo: 'cotizaciones'},
    {k: 'total_fee', t: 'Total con FEE', money: true, grupo: 'cotizaciones'},
    // Proveedor
    {k: 'numero_factura', t: 'N.º de factura', detalle: 'factura', grupo: 'proveedor'},
    {k: 'po', t: 'N.º OC', detalle: 'oc', grupo: 'proveedor'},
    {k: 'total_facturado', t: 'Total facturado', money: true, grupo: 'proveedor'},
    {k: 'valor_faltante', t: 'Diferencia', money: true, grupo: 'proveedor'},
    {k: 'estado_oc', t: 'Estado de la OC', grupo: 'proveedor'},
    // Operación FLM
    {k: 'responsable', t: 'Responsable', grupo: 'flm'},
    {k: 'gestor_culmino', t: 'Gestor que culminó', grupo: 'flm'},
    {k: 'inicio_ejecucion', t: 'Fecha de programación', grupo: 'flm'},
    {k: 'fin_ejecucion', t: 'Fecha culminado', grupo: 'flm'},
    {k: 'estatus_op', t: 'Estatus', grupo: 'flm'},
    {k: 'bitacora', t: 'Bitácora', grupo: 'flm'},
    // Liquidaciones: documentos primero, luego el estado y los datos de control
    {k: 'reporte_si', t: 'Reporte fotográfico', grupo: 'liquidaciones'},
    {k: 'comprobante', t: 'Comprobante', grupo: 'liquidaciones'},
    {k: 'cotizacion', t: 'Cotización', grupo: 'liquidaciones'},
    {k: 'correo_ppto', t: 'Correo de validación PPTO', grupo: 'liquidaciones'},
    {k: 'documentacion', t: 'Documentación', porcentaje: true, grupo: 'liquidaciones'},
    {k: 'status', t: 'Estado de liquidación', campo: 'estado_liquidacion', grupo: 'liquidaciones'},
    {k: 'repositorio', t: 'Repositorio', detalle: 'expediente', grupo: 'liquidaciones'},
    {k: 'mes', t: 'Mes de cierre', campo: 'mes_cierre', input: 'month', grupo: 'liquidaciones'},
    {k: 'observaciones', t: 'Observaciones', campo: 'observacion', input: 'text', grupo: 'liquidaciones'},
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
  let filasPorPagina = 50;
  const columnasDocumentos = new Set();
  const indiceBusqueda = new WeakMap();
  const formatoMoneda = new Intl.NumberFormat('es-PE', {minimumFractionDigits: 2, maximumFractionDigits: 2});
  let orden, pagina = 0, temporizadorBusqueda;
  function estadoOc(fila) {
    if (fila.estado_oc) return fila.estado_oc;
    const tieneOc = Boolean(String(fila.po || '').trim())
      || (Array.isArray(fila.detalle_oc) && fila.detalle_oc.length > 0);
    if (!tieneOc) return 'Pendiente';
    const texto = String(fila.valor_faltante ?? '').trim().replace(',', '.');
    const diferencia = texto === '' ? null : Number(texto);
    return Number.isFinite(diferencia) && diferencia < 0 ? 'Observado' : 'Cargada';
  }
  const valorColumna = (col, fila) => col.k === 'estado_oc' ? estadoOc(fila) : fila[col.k];
  const mostrar = (col, fila) => formato(col, valorColumna(col, fila));
  const comparar = new Intl.Collator('es', {numeric: true, sensitivity: 'base'}).compare;
  function texto(fila) {
    if (!indiceBusqueda.has(fila)) indiceBusqueda.set(fila, plano(COLUMNAS.map(col => valorColumna(col, fila)).join(' ')));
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
    const esquinaAcciones = el('th', 'lqc-col-acciones lqc-grupo-vacio');
    esquinaAcciones.setAttribute('aria-hidden', 'true');
    filaGrupos.append(esquinaAcciones);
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
    const cabeceraAcciones = el('th', 'lqc-col-acciones');
    cabeceraAcciones.scope = 'col';
    cabeceraAcciones.textContent = 'Acciones';
    fila.append(cabeceraAcciones);
    let grupoAnterior = '', primerGrupo = true;
    for (const col of visiblesColumnas) {
      const grupo = col.grupo || 'liquidaciones';
      const th = el('th', 'lqc-g-' + grupo + (!primerGrupo && grupo !== grupoAnterior ? ' lqc-grupo-inicio' : ''));
      primerGrupo = false;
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

  function tonoReporte(valor) {
    const estado = plano(valor);
    if (estado === 'completo') return 'lqc-ok';
    if (estado === 'parcial') return 'lqc-pendiente';
    if (estado === 'pendiente') return 'lqc-alerta';
    return tono(valor);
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

  // Proyecto con su insignia y color oficiales, igual que en el resto de Nucleus.
  function datosProyecto(valor) {
    const texto = String(valor || '').trim();
    const clave = plano(texto).replace(/^flm\s*-\s*/, '').trim();
    const nombres = {claro: 'Claro', entel: 'Entel', integratel: 'Integratel', pext: 'PEXT'};
    return {clave: Object.hasOwn(nombres, clave) ? clave : '', nombre: nombres[clave] || texto || '-'};
  }
  function nombreProyecto(valor) {
    return datosProyecto(valor).nombre;
  }
  function chipProyecto(valor) {
    const {clave, nombre} = datosProyecto(valor);
    return el('span', clave ? 'project-badge project-badge--' + clave : 'lqc-proy', nombre);
  }

  // Detalle: misma ventana que Cotizaciones y Caja Chica, con registros en tablas y descargas con iconos.
  let turnoDetalle = 0;
  function botonDetalle([titulo, clase, icono, accion]) {
    const boton = el('button', 'cc-dialogo-icono lqc-redondo ' + clase);
    boton.type = 'button';
    boton.title = titulo;
    boton.setAttribute('aria-label', titulo);
    boton.append(el('i', 'fa-solid ' + icono));
    boton.addEventListener('click', () => accion(boton));
    return boton;
  }
  const abrirEnPestana = url => () => window.open(url, '_blank', 'noopener');
  let menuDescarga = null, anclaDescarga = null;
  function cerrarMenuDescarga() {
    if (menuDescarga) { menuDescarga.remove(); menuDescarga = null; }
    anclaDescarga = null;
  }
  function opcionesDescarga(caso) {
    const ruta = '/liquidaciones/api/registros/' + caso.id;
    const conReporte = !!caso.reporte_fotografico && caso.reporte_fotografico !== 'Pendiente';
    return [
      ['Expediente', ruta + '/expediente', 'fa-file-zipper', true],
      ['Cotización', ruta + '/pdf', 'fa-file-pdf', !!caso.cotizacion_generada],
      ['Reporte', ruta + '/expediente?documentos=reporte', 'fa-images', conReporte],
      ['Correo', caso.correo_adjunto || '', 'fa-envelope', !!caso.correo_adjunto],
    ];
  }
  function abrirMenuDescarga(caso, boton, etiqueta) {
    // Un segundo clic en el mismo botón cierra el menú.
    if (menuDescarga && anclaDescarga === boton) { cerrarMenuDescarga(); return; }
    cerrarMenuDescarga();
    const menu = el('div', 'cn-menu');
    menu.setAttribute('role', 'menu');
    menu.setAttribute('aria-label', 'Entregables de ' + etiqueta);
    for (const [texto, url, icono, disponible] of opcionesDescarga(caso)) {
      const opcion = el('button', 'cn-menu-item');
      opcion.type = 'button';
      opcion.setAttribute('role', 'menuitem');
      opcion.title = texto;
      opcion.disabled = !disponible;
      const icoOpcion = el('i', 'fa-solid ' + icono);
      icoOpcion.setAttribute('aria-hidden', 'true');
      opcion.append(icoOpcion, el('span', null, texto));
      if (disponible) opcion.addEventListener('click', evento => {
        evento.stopPropagation();
        cerrarMenuDescarga();
        const enlace = el('a'); enlace.href = url; enlace.download = '';
        document.body.append(enlace); enlace.click(); enlace.remove();
      });
      menu.append(opcion);
    }
    const dialogo = $('cc-solicitud-dialogo');
    const contenedor = dialogo && dialogo.open ? dialogo : document.body;
    contenedor.append(menu);
    // Mismo posicionamiento que los menús de Entregables y Acciones de Cotizaciones/Operaciones.
    const rect = boton?.getBoundingClientRect?.() || {top: 80, bottom: 80, left: innerWidth / 2, right: innerWidth / 2};
    const caja = menu.getBoundingClientRect();
    const zoom = menu.offsetWidth ? (caja.width / menu.offsetWidth) : 1;
    let left = rect.right + 6;
    if (left + caja.width > innerWidth - 8) left = rect.left - caja.width - 6;
    left = Math.max(8, Math.min(left, innerWidth - caja.width - 8));
    const top = Math.max(8, Math.min(rect.top + rect.height / 2 - caja.height / 2, innerHeight - caja.height - 8));
    menu.style.top = (top / zoom) + 'px';
    menu.style.left = (left / zoom) + 'px';
    menuDescarga = menu;
    anclaDescarga = boton;
  }
  document.addEventListener('click', evento => {
    if (menuDescarga && !menuDescarga.contains(evento.target)) cerrarMenuDescarga();
  });
  document.addEventListener('keydown', evento => {
    if (evento.key === 'Escape') cerrarMenuDescarga();
  });
  window.addEventListener('resize', cerrarMenuDescarga);
  document.addEventListener('scroll', cerrarMenuDescarga, true);
  function iconoEnlace(titulo, url, icono, clase) {
    const enlaceIcono = el('a', 'lqc-icono ' + (clase || 'lqc-azul'));
    enlaceIcono.href = url;
    enlaceIcono.target = '_blank';
    enlaceIcono.rel = 'noopener';
    enlaceIcono.title = titulo;
    enlaceIcono.setAttribute('aria-label', titulo);
    enlaceIcono.append(el('i', 'fa-solid ' + icono));
    return enlaceIcono;
  }
  function celdaDetalle(valor, num) {
    const td = el('td', num ? 'num' : null);
    if (valor instanceof Node) td.append(valor);
    else td.textContent = valor ?? '-';
    return td;
  }
  // cabeceras: [texto, esNumero]. Cada fila es un registro con sus valores en el mismo orden.
  function tablaDetalle(titulo, icono, cabeceras, filas, vacio, pie) {
    const caja = el('section', 'cc-ficha');
    const cabeza = el('h4', 'cc-ficha-titulo');
    cabeza.append(el('i', 'fa-solid ' + icono), el('span', null, titulo));
    caja.append(cabeza);
    if (!filas.length) {
      caja.append(el('p', 'cc-nota', vacio));
      return caja;
    }
    const tabla = el('table', 'lqc-registros');
    const cabecera = el('tr');
    cabeceras.forEach(([texto, num]) => cabecera.append(el('th', num ? 'num' : null, texto)));
    tabla.append(el('thead'), el('tbody'));
    tabla.querySelector('thead').append(cabecera);
    for (const valores of filas) {
      const fila = el('tr');
      valores.forEach((valor, i) => fila.append(celdaDetalle(valor, cabeceras[i]?.[1])));
      tabla.querySelector('tbody').append(fila);
    }
    if (pie) {
      const tfoot = el('tfoot');
      const fila = el('tr');
      pie.forEach((valor, i) => fila.append(celdaDetalle(valor, cabeceras[i]?.[1])));
      tfoot.append(fila);
      tabla.append(tfoot);
    }
    const envoltura = el('div', 'lqc-tabla-ficha');
    envoltura.append(tabla);
    caja.append(envoltura);
    return caja;
  }
  function ventanaDetalle(titulo, izquierda, derecha, botones) {
    const dialogo = $('cc-solicitud-dialogo');
    $('cc-solicitud-titulo').textContent = titulo;
    const acciones = $('lqc-dialogo-acciones');
    acciones.querySelectorAll('.lqc-redondo').forEach(boton => boton.remove());
    acciones.prepend(...botones.map(botonDetalle));
    const columnas = el('div', 'cc-validacion-columnas' + (derecha ? '' : ' cc-una-columna'));
    columnas.append(izquierda);
    if (derecha) columnas.append(derecha);
    $('lqc-detalle-contenido').replaceChildren(columnas);
    if (!dialogo.open) dialogo.showModal();
  }

  // Evidencia por ítem, igual que la ficha de Cotizaciones (solo lectura).
  function campoLectura(contenedor, etiqueta, control, clase) {
    const label = el('label', 'cc-pendiente-campo' + (clase ? ' ' + clase : ''));
    label.append(el('span', null, etiqueta), control);
    contenedor.append(label);
    return control;
  }

  function construirEvidenciaItems(items, lpu, manual, legacy, comentarios) {
    const evid = el('section', 'cc-ficha');
    const titulo = el('h4', 'cc-ficha-titulo');
    const ico = el('i', 'fa-solid fa-list-check');
    ico.setAttribute('aria-hidden', 'true');
    titulo.append(ico, el('span', null, 'Evidencia de los ítems (' + items.length + ')'));
    evid.append(titulo);
    if (!items.length) {
      evid.append(el('p', 'cc-nota', 'La cotización no tiene ítems.'));
      for (const [fase, nombre] of [['inicio', 'Inicio'], ['proceso', 'Proceso'], ['cierre', 'Cierre']]) {
        if (comentarios?.[fase]) evid.append(el('p', 'cc-nota', nombre + ': ' + comentarios[fase]));
      }
      return evid;
    }
    const fotosItems = {...(manual.item_photos || {})};
    const hayFotosItems = Object.values(fotosItems).some(grupo => Array.isArray(grupo) && grupo.length);
    if (!hayFotosItems && legacy) {
      const fotos = [];
      for (const [fase, nombre] of [['inicio', 'before'], ['proceso', 'during'], ['cierre', 'after']]) {
        for (const url of (legacy[fase] || [])) if (url) fotos.push({url, phase: nombre});
      }
      if (fotos.length) fotosItems[items[0].key] = fotos;
    }
    const detalles = manual.item_details || {};
    for (const item of items) {
      const caja = el('details', 'cn-op-item');
      caja.open = true;
      const fotos = (fotosItems[item.key] || []).filter(f => f && f.url);
      const cabeza = el('summary');
      const cuenta = el('small', fotos.length + (fotos.length === 1 ? ' foto' : ' fotos'));
      cabeza.append(el('span', null, 'Ítem ' + item.numero + ' · ' + item.texto), cuenta);
      caja.append(cabeza);
      const previo = detalles[item.key] || {};
      const codigo = previo.unique_code || item.unique_code || '8828126757';
      const fila = (lpu || []).find(x => x.code === codigo);
      const campos = el('div', 'cn-op-rejilla cn-op-3');
      const sel = el('select');
      sel.disabled = true;
      (lpu || []).forEach(x => sel.add(new Option(x.code, x.code)));
      if (!(lpu || []).some(x => x.code === codigo)) sel.add(new Option(codigo, codigo));
      sel.value = codigo;
      campoLectura(campos, 'Código único', sel);
      const v = (k, def) => (previo.unique_code ? previo[k] : undefined) ?? def;
      const textoInput = valor => {
        const input = el('input');
        input.type = 'text';
        input.value = valor ?? '';
        input.disabled = true;
        return input;
      };
      const textoArea = valor => {
        const area = el('textarea');
        area.rows = 2;
        area.value = valor ?? '';
        area.disabled = true;
        return area;
      };
      campoLectura(campos, 'Unidad', textoInput(v('unit', fila?.unit ?? item.und ?? '')));
      campoLectura(campos, 'Comentario', textoInput(previo.remarks === item.texto ? '' : (previo.remarks || '')));
      campoLectura(campos, 'Descripción de la partida (Esp)',
        textoArea(v('description_es', fila?.description_es ?? item.texto ?? '')));
      campoLectura(campos, 'LPU description (Eng)', textoArea(v('description_en', fila?.description_en ?? '')));
      campoLectura(campos, 'Descripción de la actividad',
        textoArea(v('activity', fila?.activity || fila?.description_es || '')));
      caja.append(campos);
      const fases = el('div', 'cn-op-fases');
      for (const [fase, nombre] of [['before', 'Antes'], ['during', 'Durante'], ['after', 'Después']]) {
        const s = el('div', 'cn-op-fase');
        s.append(el('strong', 'cn-op-fase-titulo', nombre));
        const tira = el('div', 'cn-op-tira');
        fotos.forEach(foto => {
          if ((foto.phase || 'before') !== fase) return;
          const figura = el('figure');
          const a = el('a');
          a.href = foto.url;
          a.target = '_blank';
          a.rel = 'noopener';
          a.className = 'lqc-miniatura';
          const img = el('img');
          img.src = foto.url;
          img.loading = 'lazy';
          img.alt = nombre + ' · Ítem ' + item.numero;
          a.append(img);
          figura.append(a);
          tira.append(figura);
        });
        s.append(tira);
        fases.append(s);
      }
      caja.append(fases);
      evid.append(caja);
    }
    return evid;
  }

  const OP_CAMPOS = [['ajb_ejb', 'AJB / EJB'], ['expense', 'Expense'], ['site_name', 'Nombre del sitio', true],
    ['site_id', 'Código del sitio'], ['site_type', 'Tipo de site'], ['site_address', 'Ubicación del sitio', true],
    ['district', 'Distrito'], ['province', 'Provincia'], ['region', 'Región']];
  const OP_RESPALDO = {site_name: ['NOMBRE SITE'], site_id: ['CODIGO SITE'], site_address: ['DIRECCION'],
    site_type: ['TIPO SITE'], district: ['DISTRITO'], province: ['PROVINCIA'], region: ['REGION', 'DEPARTAMENTO']};
  const valorItemCot = v => {
    const s = String(v ?? '').trim();
    if (!s) return null;
    const n = Number(s.replace(',', '.'));
    return Number.isFinite(n) ? n : null;
  };
  const redondearCot = n => Math.round(n * 100) / 100;
  function montosItemCot(item) {
    const unitario = valorItemCot(item.valor_unitario_final) ?? valorItemCot(item.valor_unitario);
    let subtotal = valorItemCot(item.valor_final);
    if (subtotal === null && unitario !== null) subtotal = redondearCot((valorItemCot(item.cantidad) ?? 0) * unitario);
    let total = valorItemCot(item.valor_total);
    if (total === null && subtotal !== null) total = redondearCot(subtotal * (1 + (valorItemCot(item.fee) ?? 0) / 100));
    return {unitario, subtotal, fee: total !== null && subtotal !== null ? redondearCot(total - subtotal) : null, total};
  }
  const aLocalCot = valor => {
    const m = String(valor || '').trim().match(/^(\d{4}-\d{2}-\d{2})[ T](\d{2}:\d{2})/);
    return m ? m[1] + 'T' + m[2] : '';
  };
  function tablaItemsCotizacion(items, totalCaso) {
    const seccion = el('section', 'cc-ficha');
    const titulo = el('h4', 'cc-ficha-titulo');
    const ico = el('i', 'fa-solid fa-list-check');
    ico.setAttribute('aria-hidden', 'true');
    titulo.append(ico, el('span', null, 'Ítems de la cotización (' + items.length + ')'));
    seccion.append(titulo);
    if (!items.length) {
      seccion.append(el('p', 'cc-nota', 'Sin ítems registrados.'));
      return seccion;
    }
    const tabla = el('table', 'cn-items-tabla');
    const cab = el('tr');
    ['Descripción', 'Und', 'Cant.', 'V. unitario', 'Sub total', 'FEE', 'Sub total + FEE']
      .forEach((h, n) => cab.append(el('th', n > 1 ? 'cc-num' : null, h)));
    tabla.append(cab);
    const suma = {subtotal: 0, fee: 0};
    const plata = v => v === null ? '' : dinero(v);
    for (const item of items) {
      const m = montosItemCot(item);
      const tr = el('tr');
      const desc = el('td', null, item.texto || item.descripcion || '-');
      tr.append(desc, el('td', null, item.und || ''), el('td', 'cc-num', item.cantidad || ''),
        el('td', 'cc-num', plata(m.unitario)), el('td', 'cc-num', plata(m.subtotal)),
        el('td', 'cc-num', plata(m.fee)), el('td', 'cc-num', plata(m.total)));
      tabla.append(tr);
      suma.subtotal += m.subtotal || 0;
      suma.fee += m.fee || 0;
    }
    const parciales = el('div', 'cn-subtotales');
    const linea = (texto, valor) => {
      const s = el('span', null, texto + ' ');
      s.append(el('strong', null, dinero(redondearCot(valor))));
      return s;
    };
    parciales.append(linea('Sub total sin FEE', suma.subtotal), linea('FEE', suma.fee));
    const totalNum = Number(totalCaso);
    const total = totalCaso !== '' && totalCaso != null && Number.isFinite(totalNum)
      ? totalNum : redondearCot(suma.subtotal + suma.fee);
    const pie = el('div', 'cn-total');
    pie.append(el('span', null, 'Sub total + FEE'), el('strong', null, dinero(total)));
    const envoltura = el('div', 'cn-items-scroll');
    envoltura.append(tabla);
    seccion.append(envoltura, parciales, pie);
    return seccion;
  }

  function construirFichaOperaciones(caso, registro, entry) {
    const columna = el('div', 'cn-op-columna');
    const cotData = registro.cotizacion_data || {};
    const datos = entry.wo_data || {};
    const manual = datos._SUSTENTO_MANUAL || {};
    const item = (valor, tipo) => {
      const input = el('input');
      input.type = tipo || 'text';
      if (tipo === 'datetime-local') input.value = aLocalCot(valor);
      else input.value = valor ?? '';
      input.disabled = true;
      return input;
    };

    // Datos del trabajo y del sitio
    const datosForm = el('form', 'cc-ficha cn-op-form');
    datosForm.noValidate = true;
    const h1 = el('h4', 'cc-ficha-titulo');
    const ico1 = el('i', 'fa-solid fa-location-dot');
    ico1.setAttribute('aria-hidden', 'true');
    h1.append(ico1, el('span', null, 'Datos del trabajo y del sitio'));
    datosForm.append(h1);
    const rejilla = el('div', 'cn-op-rejilla cn-op-4');
    datosForm.append(rejilla);
    campoLectura(rejilla, 'N.º presupuesto', item(cotData['N° COTIZACION'] || caso.presupuesto || ''));
    campoLectura(rejilla, 'N.º WO', item(manual.wo ?? entry.wo));
    for (const [k, etiqueta, ancho] of OP_CAMPOS) {
      let inicial = manual[k];
      if (inicial === undefined || inicial === null || inicial === '') {
        inicial = (OP_RESPALDO[k] || [k.toUpperCase()]).map(x => datos[x] || cotData[x]).find(Boolean);
      }
      if (!inicial && k === 'ajb_ejb') inicial = caso.anexo || '';
      if (!inicial && k === 'expense') inicial = caso.expense || '';
      campoLectura(rejilla, etiqueta, item(inicial || ''), ancho ? 'cn-ancho' : '');
    }
    campoLectura(rejilla, 'Responsable del trabajo', item(manual.work_responsible || ''));
    campoLectura(rejilla, 'Fecha de inicio', item(datos['INICIO EJECUCION'] || '', 'datetime-local'));
    campoLectura(rejilla, 'Fecha de fin', item(datos['FIN EJECUCION'] || '', 'datetime-local'));
    columna.append(datosForm);

    // Foto de la ubicación del sitio
    const ubic = el('section', 'cc-ficha');
    const h2 = el('h4', 'cc-ficha-titulo');
    const ico2 = el('i', 'fa-solid fa-image');
    ico2.setAttribute('aria-hidden', 'true');
    h2.append(ico2, el('span', null, 'Foto de la ubicación del sitio'));
    ubic.append(h2);
    const zona = el('div', 'cc-validacion-zona cn-op-ubicacion');
    if (manual.location_picture) {
      const img = el('img');
      img.src = manual.location_picture;
      img.alt = 'Ubicación del sitio';
      zona.append(img);
    } else {
      const cam = el('i', 'fa-solid fa-camera');
      cam.setAttribute('aria-hidden', 'true');
      zona.append(cam, el('strong', null, 'Sin foto de ubicación'), el('small', null, 'No se adjuntó foto de ubicación.'));
    }
    ubic.append(zona);
    columna.append(ubic);

    // Descripción del trabajo
    const desc = el('section', 'cc-ficha cn-op-form');
    const h3 = el('h4', 'cc-ficha-titulo');
    const ico3 = el('i', 'fa-solid fa-align-left');
    ico3.setAttribute('aria-hidden', 'true');
    h3.append(ico3, el('span', null, 'Descripción del trabajo'));
    desc.append(h3);
    const rejillaDesc = el('div', 'cn-op-rejilla cn-op-3');
    desc.append(rejillaDesc);
    for (const [fase, etiqueta] of [['INICIO', 'Antecedentes'], ['PROCESO', 'Objetivos'], ['CIERRE', 'Detalles del trabajo realizado']]) {
      const area = el('textarea');
      area.rows = 3;
      area.value = datos['_BITACORA_' + fase] || '';
      area.placeholder = etiqueta;
      area.disabled = true;
      campoLectura(rejillaDesc, etiqueta, area);
    }
    columna.append(desc);

    columna.append(tablaItemsCotizacion(registro.items_tabla || [], caso.total_fee));

    const legacy = entry.fotos_urls && Object.values(entry.fotos_urls).some(a => Array.isArray(a) && a.length)
      ? entry.fotos_urls : registro.fotos;
    columna.append(construirEvidenciaItems(registro.items || [], registro.lpu || [], manual, legacy,
      entry.bitacoras || registro.comentarios));
    return columna;
  }

  async function detalle(caso, tipo, titulo, clave) {
    const turno = ++turnoDetalle;
    const ruta = '/liquidaciones/api/registros/' + caso.id;
    const cabezaCaso = titulo + ' · ' + caso.repositorio;
    const botones = [];

    if (tipo === 'wo') {
      const izquierda = tablaDetalle('Tickets asociados', 'fa-ticket', [['N.º de WO'], ['FM oficina']],
        caso.detalle_wo.map(wo => [wo.numero, wo.fm_office ? 'FM ' + wo.fm_office : '-']), 'Sin tickets asociados.');
      ventanaDetalle(cabezaCaso, izquierda, null, botones);
      return;
    }
    if (tipo === 'factura') {
      const izquierda = tablaDetalle('Facturas del proveedor', 'fa-file-invoice', [['N.º de factura'], ['N.º OC'], ['Subtotal', true], ['Abrir', true]],
        caso.facturas_detalle.map(f => [f.factura || '-', f.oc || '-', f.subtotal ? dinero(f.subtotal) : 'Sin subtotal',
          f.adjunto ? iconoEnlace('Ver factura ' + f.factura, f.adjunto, 'fa-file-pdf') : '-']),
        'Sin facturas registradas.',
        caso.facturas_detalle.length ? ['Total', '', caso.total_facturado ? dinero(caso.total_facturado) : '-', ''] : null);
      ventanaDetalle(cabezaCaso, izquierda, null, botones);
      return;
    }
    if (tipo === 'oc') {
      const izquierda = tablaDetalle('Órdenes de compra', 'fa-file-invoice-dollar', [['N.º de OC'], ['Importe', true], ['Factura', true]],
        caso.detalle_oc.map(oc => {
          const importe = oc.monto || oc.monto_facturado;
          const adjuntos = el('span', 'lqc-iconos');
          adjuntos.append(...oc.adjuntos.map((url, n) => iconoEnlace('Ver factura ' + (n + 1), url, 'fa-file-pdf')));
          return [oc.numero || '-', importe ? dinero(importe) : 'Sin importe', oc.adjuntos.length ? adjuntos : '-'];
        }),
        'Sin OC registradas.',
        caso.detalle_oc.length ? ['Total facturado', '', caso.total_facturado ? dinero(caso.total_facturado) : '-'] : null);
      ventanaDetalle(cabezaCaso, izquierda, null, botones);
      return;
    }
    if (tipo === 'caja') {
      const izquierda = tablaDetalle('Solicitudes de Caja Chica', 'fa-cash-register',
        [['Código'], ['Técnico'], ['Estado'], ['Monto', true], ['Depósito', true]],
        caso.solicitudes_caja_chica.map(sol => [sol.codigo, sol.tecnico, sol.estado, sol.monto ? dinero(sol.monto) : '-',
          sol.foto?.startsWith('/mobile/caja-chica/foto/') ? iconoEnlace('Ver depósito', sol.foto, 'fa-camera', 'lqc-verde') : '-']),
        'Sin solicitudes de Caja Chica.');
      if (caso.solicitudes_caja_chica.length) {
        botones.push(['Descargar expedientes de Caja Chica', 'lqc-azul', 'fa-file-zipper', boton => descargarZip(boton,
          '/liquidaciones/api/v2/caja-chica/expedientes', caso.solicitudes_caja_chica.map(sol => sol.id))]);
      }
      ventanaDetalle(cabezaCaso, izquierda, null, botones);
      return;
    }

    if (tipo === 'reporte') {
      const claveCliente = plano(caso.cliente).replace(/^flm\s*-\s*/, '').replace(/^flm/, '').trim();
      const nombreCliente = ({claro: 'Claro', entel: 'Entel', integratel: 'Integratel', pext: 'PEXT'})[claveCliente]
        || caso.cliente || '';
      const tituloOperaciones = 'Operaciones · ' + (caso.presupuesto || caso.repositorio)
        + (nombreCliente ? ' · ' + nombreCliente : '');
      botones.push(['Descargar expediente (ZIP)', 'lqc-azul', 'fa-file-zipper', abrirEnPestana(ruta + '/expediente')]);
      if (caso.cotizacion_generada) {
        botones.push(['Ver cotización (PDF)', 'lqc-morado', 'fa-file-pdf', abrirEnPestana(ruta + '/pdf')]);
      }
      if (caso.reporte_fotografico !== 'Pendiente') {
        botones.push(['Descargar reporte fotográfico (ZIP)', 'lqc-verde', 'fa-images', abrirEnPestana(ruta + '/expediente?documentos=reporte')]);
      }
      const cuerpoReporte = el('div', 'lqc-apilado');
      cuerpoReporte.append(el('p', 'cc-nota', 'Cargando la ficha del reporte…'));
      ventanaDetalle(tituloOperaciones, cuerpoReporte, null, botones);
      try {
        const respuesta = await fetch(ruta + '/sustento');
        if (!respuesta.ok) throw Error('No se pudo cargar el reporte fotográfico.');
        const {registro} = await respuesta.json();
        if (turno !== turnoDetalle) return;
        const lista = (registro.wos || []).filter(w => w && w.encontrado);
        const wos = lista.length ? lista : [{wo: '', wo_data: {}}];
        const selector = el('div', 'cn-op-wos');
        const cont = el('div');
        const pintar = indice => {
          cont.replaceChildren(construirFichaOperaciones(caso, registro, wos[indice] || {}));
        };
        if (wos.length > 1) {
          wos.forEach((w, i) => {
            const boton = el('button', i === 0 ? 'activo' : '', w.wo || 'Sin WO');
            boton.type = 'button';
            boton.addEventListener('click', () => {
              selector.querySelectorAll('button').forEach(x => x.classList.toggle('activo', x === boton));
              pintar(i);
            });
            selector.append(boton);
          });
          cuerpoReporte.replaceChildren(selector, cont);
        } else {
          cuerpoReporte.replaceChildren(cont);
        }
        pintar(0);
      } catch (error) {
        if (turno === turnoDetalle) cuerpoReporte.replaceChildren(el('p', 'cc-nota', error.message));
      }
      return;
    }
    // Expediente y reporte fotográfico: documentos arriba y el reporte con sus fotos a la derecha.
    if (tipo === 'expediente') {
      botones.push(['Descargar expediente (ZIP)', 'lqc-azul', 'fa-file-zipper', abrirEnPestana(ruta + '/expediente')]);
      if (caso.cotizacion_generada) botones.push(['Ver cotización (PDF)', 'lqc-morado', 'fa-file-pdf', abrirEnPestana(ruta + '/pdf')]);
      if (caso.correo_adjunto) botones.push(['Ver correo adjunto', 'lqc-neutro', 'fa-envelope', abrirEnPestana(caso.correo_adjunto)]);
      caso.archivos_factura.forEach((url, i) => botones.push(['Ver factura adjunta ' + (i + 1), 'lqc-verde', 'fa-file-invoice', abrirEnPestana(url)]));
    }
    if (caso.reporte_fotografico !== 'Pendiente') {
      botones.push(['Descargar reporte fotográfico (ZIP)', 'lqc-verde', 'fa-images', abrirEnPestana(ruta + '/expediente?documentos=reporte')]);
    }
    let izquierda;
    if (tipo === 'expediente') {
      const requisito = (campo, etiqueta, aplica) => [etiqueta, editor({k: campo, t: etiqueta, campo: 'no_aplica_' + campo,
        opciones: [['0', 'Aplica'], ['1', 'No aplica']]}, {...caso, [campo]: aplica})];
      izquierda = tablaDetalle('Documentos que aplican', 'fa-list-check', [['Documento'], ['Aplica']], [
        requisito('sustento', 'Reporte fotográfico', caso.aplicabilidad.sustento),
        requisito('factura', 'Factura', caso.aplicabilidad.factura),
        requisito('correo', 'Correo de validación', caso.aplicabilidad.correo),
        requisito('cotizacion', 'Cotización', caso.aplicabilidad.cotizacion),
      ], '');
    } else {
      izquierda = tablaDetalle('Datos del caso', 'fa-circle-info', [['Repositorio'], ['Cotización'], ['Reporte fotográfico']],
        [[caso.repositorio, caso.presupuesto, caso.reporte_fotografico]], '');
    }
    const cuerpoFoto = el('div', 'lqc-reporte');
    cuerpoFoto.append(el('p', 'cc-nota', 'Cargando el reporte fotográfico…'));
    const derecha = el('section', 'cc-ficha');
    const cabeza = el('h4', 'cc-ficha-titulo');
    cabeza.append(el('i', 'fa-solid fa-camera'), el('span', null, 'Reporte fotográfico'));
    derecha.append(cabeza, cuerpoFoto);
    const contenido = el('div', 'lqc-apilado');
    contenido.append(izquierda, derecha);
    ventanaDetalle(cabezaCaso, contenido, null, botones);

    try {
      const respuesta = await fetch(ruta + '/sustento');
      if (!respuesta.ok) throw Error('No se pudo cargar el reporte fotográfico.');
      const {registro} = await respuesta.json();
      if (turno !== turnoDetalle) return;
      // Solo lectura, con el mismo diseño de "Evidencia de los ítems" en Cotizaciones.
      const total = ['inicio', 'proceso', 'cierre'].reduce((n, clave) => n + (registro.fotos[clave] || []).length, 0);
      const tarjeta = el('details', 'cn-op-item');
      tarjeta.open = true;
      const cabeza = el('summary');
      cabeza.append(el('span', null, 'Evidencia del reporte'), el('small', null, total + (total === 1 ? ' foto' : ' fotos')));
      tarjeta.append(cabeza);
      const fases = el('div', 'cn-op-fases');
      for (const [clave, nombre] of [['inicio', 'Inicio'], ['proceso', 'Proceso'], ['cierre', 'Cierre']]) {
        const archivos = registro.fotos[clave] || [];
        const comentario = registro.comentarios[clave];
        const fase = el('div', 'cn-op-fase');
        fase.append(el('strong', 'cn-op-fase-titulo', nombre));
        if (comentario) fase.append(el('p', 'cc-nota', comentario));
        const tira = el('div', 'cn-op-tira');
        archivos.forEach((archivo, n) => {
          const titulo = nombre + ' - foto ' + (n + 1);
          const figura = el('figure');
          const a = enlace('', archivo);
          a.className = 'lqc-miniatura';
          a.title = titulo;
          a.setAttribute('aria-label', titulo);
          const img = el('img');
          img.src = archivo; img.alt = titulo; img.loading = 'lazy';
          img.addEventListener('error', () => figura.remove());
          a.append(img);
          figura.append(a);
          tira.append(figura);
        });
        if (!archivos.length) tira.append(el('span', 'cc-nota', 'Sin fotos'));
        fase.append(tira);
        fases.append(fase);
      }
      tarjeta.append(fases);
      cuerpoFoto.replaceChildren(tarjeta);
    } catch (error) {
      if (turno === turnoDetalle) cuerpoFoto.replaceChildren(el('p', 'cc-nota', error.message));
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
    if (col.k === 'cliente') return nombreProyecto(valor);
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

  // Paginación común de Nucleus: rango, tamaño de página y « ‹ páginas › ».
  function pintarPaginas(total, paginas, inicio, fin) {
    $('lqc-paginacion').hidden = total === 0;
    $('lqc-pagina').textContent = (total ? inicio + 1 : 0) + '–' + fin + ' de ' + total;
    const boton = (texto, titulo, destino, {activo = false, deshabilitado = false} = {}) => {
      const b = el('button', activo ? 'activo' : '', texto);
      b.type = 'button';
      b.title = titulo;
      b.setAttribute('aria-label', titulo);
      b.disabled = deshabilitado;
      if (activo) b.setAttribute('aria-current', 'page');
      if (!activo && !deshabilitado) {
        b.addEventListener('click', () => {
          pagina = destino;
          pintarFilas();
          $('lqc-tabla').parentElement.scrollTop = 0;
        });
      }
      return b;
    };
    const ventana = [];
    for (let n = Math.max(0, pagina - 2); n <= Math.min(paginas - 1, pagina + 2); n++) ventana.push(n);
    $('lqc-paginas').replaceChildren(
      boton('«', 'Primera página', 0, {deshabilitado: pagina === 0}),
      boton('‹', 'Anterior', pagina - 1, {deshabilitado: pagina === 0}),
      ...ventana.map(n => boton(String(n + 1), 'Página ' + (n + 1), n, {activo: n === pagina})),
      boton('›', 'Siguiente', pagina + 1, {deshabilitado: pagina >= paginas - 1}),
      boton('»', 'Última página', paginas - 1, {deshabilitado: pagina >= paginas - 1}));
  }

  function pintarFilas() {
    cerrarMenuDescarga();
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
      const celdaAcciones = el('td', 'lqc-col-acciones');
      const botonEntregables = el('button', 'lqc-icono lqc-azul lqc-entregables-btn');
      botonEntregables.type = 'button';
      botonEntregables.title = 'Entregables';
      botonEntregables.setAttribute('aria-label', 'Entregables');
      const icoEntregables = el('i', 'fa-solid fa-download');
      icoEntregables.setAttribute('aria-hidden', 'true');
      botonEntregables.append(icoEntregables);
      botonEntregables.addEventListener('click', evento => {
        evento.stopPropagation();
        abrirMenuDescarga(c, botonEntregables, 'Entregables');
      });
      celdaAcciones.append(botonEntregables);
      f.append(celdaAcciones);
      let grupoAnterior = '', primerGrupo = true;
      for (const col of columnas) {
        const valor = valorColumna(col, c);
        const grupo = col.grupo || 'liquidaciones';
        const celda = el('td', 'lqc-g-' + grupo + (!primerGrupo && grupo !== grupoAnterior ? ' lqc-grupo-inicio' : '')
          + (col.money || col.porcentaje ? ' num' : ''));
        primerGrupo = false;
        grupoAnterior = grupo;
        fijarIdentificador(celda, col);
        const texto = formato(col, valor);
        celda.title = texto;
        if (col.k === 'correo_asunto') {
          // Sin correo o sin asunto queda Pendiente; con asunto se descarga el correo del cliente.
          if (c.correo_asunto) {
            if (c.correo_adjunto) {
              const enlaceCorreo = el('a', 'lqc-correo-boton');
              enlaceCorreo.href = c.correo_adjunto;
              enlaceCorreo.download = '';
              enlaceCorreo.title = 'Descargar correo de validación del cliente';
              enlaceCorreo.setAttribute('aria-label', 'Descargar correo de validación del cliente: ' + c.correo_asunto);
              const icoCorreo = el('i', 'fa-solid fa-envelope');
              icoCorreo.setAttribute('aria-hidden', 'true');
              enlaceCorreo.append(icoCorreo, el('span', 'lqc-correo-texto', c.correo_asunto));
              celda.replaceChildren(enlaceCorreo);
            } else {
              celda.textContent = c.correo_asunto;
            }
            celda.title = c.correo_asunto;
          } else if (c.correo_leer_asunto) {
            celda.textContent = 'Leyendo…';
          } else {
            celda.replaceChildren(el('span', 'lqc-insignia lqc-pendiente', 'Pendiente'));
          }
        } else if (col.campo) celda.append(editor(col, c));
        else if (col.detalle && (col.detalle === 'oc' ? c.po : col.detalle === 'caja' ? c.caja_chica : col.detalle === 'factura' ? c.numero_factura : valor)) {
          const etiqueta = col.k === 'total_oc' && !valor ? 'Ver importes de OC' : texto;
          const estado = col.k === 'presupuesto' ? c.status : col.detalle === 'reporte' ? valor : '';
          const claseTono = col.detalle === 'reporte' ? tonoReporte(valor) : tono(estado);
          const boton = el('button', 'lqc-detalle-btn ' + claseTono, etiqueta);
          boton.type = 'button';
          if (col.k === 'presupuesto' && estado) boton.title = texto + ' · ' + estado;
          if (col.detalle === 'expediente') boton.title = 'Ver documentos del expediente ' + texto;
          boton.addEventListener('click', () => detalle(c, col.detalle, col.t, col.k));
          celda.append(boton);
        } else celda.textContent = col.k === 'po' && !valor ? '' : texto;
        if (col.k === 'presupuesto') celda.classList.add('lqc-codigo');
        if (col.k === 'cliente') celda.replaceChildren(chipProyecto(valor));
        if (col.k === 'estado_oc') {
          const clase = valor === 'Cargada' ? 'lqc-ok' : valor === 'Pendiente' ? 'lqc-pendiente' : 'lqc-alerta';
          celda.replaceChildren(el('span', 'lqc-insignia ' + clase, texto));
        }
        if (columnasDocumentos.has(col.k)) {
          const presente = Number(valor) === 1;
          celda.replaceChildren(el('span', 'lqc-insignia ' + (presente ? 'lqc-ok' : 'lqc-pendiente'), texto));
        }
        if (col.k === 'documentacion') {
          const avance = Math.max(0, Math.min(100, Number(valor) || 0));
          const barra = el('span', 'lqc-avance' + (avance >= 100 ? ' lqc-avance-completo' : ''));
          barra.setAttribute('role', 'meter');
          barra.setAttribute('aria-valuemin', '0');
          barra.setAttribute('aria-valuemax', '100');
          barra.setAttribute('aria-valuenow', String(avance));
          const relleno = el('span', 'lqc-avance-relleno');
          relleno.style.width = avance + '%';
          barra.append(relleno);
          const caja = el('span', 'lqc-avance-caja');
          caja.append(barra, el('span', 'lqc-avance-texto', avance + ' %'));
          celda.replaceChildren(caja);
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
    pintarPaginas(filas.length, paginas, inicio, fin);
    const suma = filas.reduce((s, c) => s + (Number(c.total_fee) || 0), 0);
    const cuenta = $('lqc-cuenta');
    if (cuenta) cuenta.textContent = filas.length + ' caso(s) · S/ ' + formatoMoneda.format(suma);
    $('lqc-estado').textContent = filas.length ? '' : 'No hay casos con estos filtros.';
    $('lqc-estado').style.display = filas.length ? 'none' : '';
    pintarResumen();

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
    const total = filas.length;
    const suma = campo => filas.reduce((acum, c) => acum + (Number(c[campo]) || 0), 0);
    const con = campo => filas.filter(c => Number(c[campo]) > 0).length;
    // Contraste: total de casos / casos que tienen el documento.
    const contraste = (id, campo, nombre) => {
      const n = con(campo);
      const nodo = $(id);
      nodo.textContent = total + '/' + n;
      nodo.title = n + ' con ' + nombre + ' de ' + total + ' registro(s)';
    };
    $('lqc-kpi-expenses').textContent = String(total);
    $('lqc-kpi-planilla').textContent = 'S/ ' + formatoMoneda.format(suma('total_fee'));
    contraste('lqc-kpi-foto', 'reporte_si', 'reporte fotográfico');
    contraste('lqc-kpi-comprobantes', 'comprobante', 'comprobante');
    contraste('lqc-kpi-cotizacion', 'cotizacion', 'cotización');
    contraste('lqc-kpi-correo', 'correo_ppto', 'correo de validación PPTO');
    const documentacion = total
      ? Math.round(filas.reduce((acum, c) => acum + (Number(c.documentacion) || 0), 0) / total)
      : 0;
    $('lqc-kpi-documentacion').textContent = documentacion.toLocaleString('es-PE') + ' %';
  }


  function exportar() {
    if (typeof XLSX === 'undefined') { (window.nucleusAlert || alert)('Librería de exportación no disponible.'); return; }
    const filas = visibles().map(c => Object.fromEntries(COLUMNAS.map(col => {
      const valor = valorColumna(col, c);
      return [col.t, col.money || col.porcentaje ? (valor == null || valor === '' ? null : Number(valor)) : valor];
    })));
    const libro = XLSX.utils.book_new();
    XLSX.utils.book_append_sheet(libro, XLSX.utils.json_to_sheet(filas, {header: COLUMNAS.map(col => col.t)}), 'Expenses');
    XLSX.writeFile(libro, 'Control_Refacturables.xlsx');
  }

  const fechaActual = new Date();
  const periodoActual = fechaActual.getFullYear() + '-' + String(fechaActual.getMonth() + 1).padStart(2, '0');
  const formatoPeriodo = new Intl.DateTimeFormat('es-PE', {month: 'long', year: 'numeric', timeZone: 'UTC'});
  function actualizarPeriodos() {
    const select = $('lqc-produccion');
    const actual = select.value;
    const periodos = new Set(registros.map(fila => fila.periodo || 'sin-periodo'));
    periodos.add(periodoActual);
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
    } else if (!periodoControl.value) {
      // Sin período indicado en la URL, abre siempre en el mes actual.
      periodoControl.value = periodoActual;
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
  $('lqc-por-pagina').addEventListener('change', () => {
    filasPorPagina = Number($('lqc-por-pagina').value) || 50;
    pagina = 0;
    pintarFilas();
  });
  const btnAjustes = $('lqc-ajustes-btn'), menuAjustes = $('lqc-ajustes-menu');
  const cerrarAjustes = () => { menuAjustes.hidden = true; btnAjustes.setAttribute('aria-expanded', 'false'); };
  btnAjustes.addEventListener('click', evento => {
    evento.stopPropagation();
    const abrir = menuAjustes.hidden;
    menuAjustes.hidden = !abrir;
    btnAjustes.setAttribute('aria-expanded', String(abrir));
  });
  $('lqc-columnas-accion').addEventListener('click', evento => {
    evento.stopPropagation();
    $('lqc-columnas').hidden = !$('lqc-columnas').hidden;
  });
  document.addEventListener('click', evento => {
    if (!menuAjustes.contains(evento.target) && evento.target !== btnAjustes && !btnAjustes.contains(evento.target)) cerrarAjustes();
  });
  $('lqc-excel').addEventListener('click', () => { cerrarAjustes(); exportar(); });
  $('lqc-zip').addEventListener('click', evento => descargarZip(evento.currentTarget,
    '/liquidaciones/api/registros/expedientes?documentos=liquidacion', [...seleccion]));
  cargar().catch(() => { $('lqc-estado').textContent = 'No se pudo cargar el control.'; });
})();
