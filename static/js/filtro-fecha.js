/* Filtro de columnas de fecha con arbol Año > Mes > Dia, estilo Excel. */
(function () {
  'use strict';

  const MESES = ['Enero', 'Febrero', 'Marzo', 'Abril', 'Mayo', 'Junio',
    'Julio', 'Agosto', 'Septiembre', 'Octubre', 'Noviembre', 'Diciembre'];

  function normalizar(texto) {
    return String(texto ?? '').normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase();
  }

  function parseFecha(valor) {
    const s = String(valor ?? '').trim();
    let m = s.match(/^(\d{1,2})\/(\d{1,2})\/(\d{4})/);
    if (m) {
      const dia = +m[1], mes = +m[2], anio = +m[3];
      if (mes >= 1 && mes <= 12 && dia >= 1 && dia <= 31) return {anio, mes, dia};
    }
    m = s.match(/^(\d{4})-(\d{2})-(\d{2})/);
    if (m) {
      const anio = +m[1], mes = +m[2], dia = +m[3];
      if (mes >= 1 && mes <= 12 && dia >= 1 && dia <= 31) return {anio, mes, dia};
    }
    return null;
  }

  function esColumnaFecha(valores) {
    let conFecha = false;
    for (const valor of valores || []) {
      const s = String(valor ?? '').trim();
      if (!s || s === '-' || s === '—') continue;
      if (!parseFecha(s)) return false;
      conFecha = true;
    }
    return conFecha;
  }

  function nodo(tag, clase, texto) {
    const n = document.createElement(tag);
    if (clase) n.className = clase;
    if (texto !== undefined && texto !== null) n.textContent = texto;
    return n;
  }

  function construir(opciones) {
    const valores = (opciones.valores || []).map(v => String(v ?? ''));
    const marcados = opciones.marcados instanceof Set ? opciones.marcados : new Set(opciones.marcados || valores);
    const contenedor = opciones.contenedor;
    const buscar = opciones.buscar;
    const seleccion = new Set(valores.filter(v => marcados.has(v)));
    const aniosMap = new Map();
    const sueltos = [];

    for (const valor of valores) {
      const fecha = parseFecha(valor);
      if (!fecha) {
        sueltos.push({clave: 'sin-' + valor, valores: [valor], etiqueta: valor || '(vacío)', busqueda: normalizar(valor || '(vacío)')});
        continue;
      }
      let anio = aniosMap.get(fecha.anio);
      if (!anio) { anio = {anio: fecha.anio, meses: new Map()}; aniosMap.set(fecha.anio, anio); }
      let mes = anio.meses.get(fecha.mes);
      if (!mes) { mes = {anio: fecha.anio, mes: fecha.mes, dias: []}; anio.meses.set(fecha.mes, mes); }
      const claveDia = fecha.anio + '-' + fecha.mes + '-' + fecha.dia;
      let dia = mes.dias.find(d => d.clave === claveDia);
      if (!dia) {
        const etiqueta = String(fecha.dia).padStart(2, '0') + '/' + String(fecha.mes).padStart(2, '0') + '/' + fecha.anio;
        dia = {clave: claveDia, etiqueta, valores: [], busqueda: normalizar(etiqueta)};
        mes.dias.push(dia);
      }
      dia.valores.push(valor);
    }

    const anios = [...aniosMap.values()].sort((a, b) => a.anio - b.anio);
    anios.forEach(anio => {
      anio.mesesLista = [...anio.meses.values()].sort((a, b) => a.mes - b.mes);
      anio.mesesLista.forEach(mes => mes.dias.sort((a, b) => a.clave.localeCompare(b.clave)));
    });

    const hojas = [];
    const grupos = [];
    let todosCheck = null;
    let sueltosHojas = [];
    let cajaSinFecha = null;

    function estadoHoja(hoja) {
      const n = hoja.valores.filter(v => seleccion.has(v)).length;
      hoja.check.checked = n > 0 && n === hoja.valores.length;
      hoja.check.indeterminate = n > 0 && n < hoja.valores.length;
    }

    function estadoGrupo(grupo) {
      let total = 0, marcadosN = 0;
      for (const hoja of grupo.hojas) {
        for (const v of hoja.valores) { total++; if (seleccion.has(v)) marcadosN++; }
      }
      grupo.check.checked = total > 0 && marcadosN === total;
      grupo.check.indeterminate = marcadosN > 0 && marcadosN < total;
    }

    function sincronizar() {
      hojas.forEach(estadoHoja);
      grupos.forEach(estadoGrupo);
      if (todosCheck) {
        const visibles = hojas.filter(h => !h.fila.hidden);
        const total = visibles.length;
        const marcadas = visibles.filter(h => h.check.checked).length;
        todosCheck.checked = total > 0 && marcadas === total;
        todosCheck.indeterminate = marcadas > 0 && marcadas < total;
      }
    }

    function crearHoja(hoja) {
      const fila = nodo('div', 'cc-filtro-dia');
      const etiqueta = nodo('label', 'cc-filtro-opcion');
      const check = Object.assign(document.createElement('input'), {type: 'checkbox'});
      etiqueta.append(check, ' ', hoja.etiqueta);
      fila.append(etiqueta);
      hoja.fila = fila;
      hoja.check = check;
      check.addEventListener('change', () => {
        hoja.valores.forEach(v => check.checked ? seleccion.add(v) : seleccion.delete(v));
        sincronizar();
      });
      hojas.push(hoja);
      return fila;
    }

    function crearFlecha(hijos, nodoGrupo) {
      const boton = nodo('button', 'cc-filtro-flecha');
      boton.type = 'button';
      boton.title = 'Contraer o expandir';
      boton.setAttribute('aria-expanded', 'true');
      const icono = nodo('i', 'fa-solid fa-caret-down');
      boton.append(icono);
      nodoGrupo.abierto = true;
      boton.addEventListener('click', e => {
        e.preventDefault();
        e.stopPropagation();
        nodoGrupo.abierto = !nodoGrupo.abierto;
        hijos.hidden = !nodoGrupo.abierto;
        icono.className = 'fa-solid ' + (nodoGrupo.abierto ? 'fa-caret-down' : 'fa-caret-right');
        boton.setAttribute('aria-expanded', String(nodoGrupo.abierto));
      });
      nodoGrupo.abrir = () => {
        if (nodoGrupo.abierto) return;
        nodoGrupo.abierto = true;
        hijos.hidden = false;
        icono.className = 'fa-solid fa-caret-down';
        boton.setAttribute('aria-expanded', 'true');
      };
      return boton;
    }

    if (opciones.conTodos) {
      const etiquetaTodos = nodo('label', 'cc-todos');
      todosCheck = Object.assign(document.createElement('input'), {type: 'checkbox'});
      etiquetaTodos.append(todosCheck, ' Seleccionar todo');
      contenedor.append(etiquetaTodos);
      todosCheck.addEventListener('change', () => {
        const visibles = hojas.filter(h => !h.fila.hidden);
        visibles.forEach(hoja => hoja.valores.forEach(v => todosCheck.checked ? seleccion.add(v) : seleccion.delete(v)));
        sincronizar();
      });
    }

    for (const anio of anios) {
      const cajaAnio = nodo('div', 'cc-filtro-grupo cc-filtro-anio');
      const filaAnio = nodo('div', 'cc-filtro-fila');
      const hijosAnio = nodo('div', 'cc-filtro-hijos');
      const checkAnio = Object.assign(document.createElement('input'), {type: 'checkbox'});
      const etiquetaAnio = nodo('label', 'cc-filtro-opcion');
      etiquetaAnio.append(checkAnio, ' ', String(anio.anio));
      filaAnio.append(crearFlecha(hijosAnio, anio), etiquetaAnio);
      cajaAnio.append(filaAnio, hijosAnio);
      anio.caja = cajaAnio;
      anio.check = checkAnio;

      let hojasAnio = [];
      for (const mes of anio.mesesLista) {
        const cajaMes = nodo('div', 'cc-filtro-grupo cc-filtro-mes');
        const filaMes = nodo('div', 'cc-filtro-fila');
        const hijosMes = nodo('div', 'cc-filtro-hijos');
        const checkMes = Object.assign(document.createElement('input'), {type: 'checkbox'});
        const etiquetaMes = nodo('label', 'cc-filtro-opcion');
        etiquetaMes.append(checkMes, ' ', MESES[mes.mes - 1]);
        filaMes.append(crearFlecha(hijosMes, mes), etiquetaMes);
        cajaMes.append(filaMes, hijosMes);
        mes.caja = cajaMes;
        mes.check = checkMes;
        mes.textoBusqueda = normalizar(MESES[mes.mes - 1]);
        mes.dias.forEach(dia => hijosMes.append(crearHoja(dia)));
        cajaAnio.append(cajaMes);
      }

      for (const mes of anio.mesesLista) {
        hojasAnio = hojasAnio.concat(mes.dias);
        grupos.push({check: mes.check, hojas: mes.dias});
        mes.check.addEventListener('change', () => {
          mes.dias.forEach(hoja => hoja.valores.forEach(v => mes.check.checked ? seleccion.add(v) : seleccion.delete(v)));
          sincronizar();
        });
      }
      grupos.push({check: checkAnio, hojas: hojasAnio});
      checkAnio.addEventListener('change', () => {
        hojasAnio.forEach(hoja => hoja.valores.forEach(v => checkAnio.checked ? seleccion.add(v) : seleccion.delete(v)));
        sincronizar();
      });
      contenedor.append(cajaAnio);
    }

    if (sueltos.length) {
      cajaSinFecha = nodo('div', 'cc-filtro-grupo cc-filtro-sinfecha');
      cajaSinFecha.append(nodo('div', 'cc-filtro-fila cc-filtro-sintitulo', 'Sin fecha'));
      sueltos.forEach(hoja => {
        cajaSinFecha.append(crearHoja(hoja));
        sueltosHojas.push(hoja);
      });
      contenedor.append(cajaSinFecha);
    }

    function aplicarBusqueda() {
      const consulta = buscar ? normalizar(buscar.value.trim()) : '';
      for (const anio of anios) {
        const textoAnio = normalizar(String(anio.anio));
        let visibleAnio = false;
        for (const mes of anio.mesesLista) {
          let visibleMes = false;
          for (const dia of mes.dias) {
            const coincide = !consulta || textoAnio.includes(consulta)
              || mes.textoBusqueda.includes(consulta) || dia.busqueda.includes(consulta);
            dia.fila.hidden = !coincide;
            if (coincide) { visibleMes = true; visibleAnio = true; }
          }
          mes.caja.hidden = !visibleMes;
          if (visibleMes && consulta) mes.abrir();
        }
        anio.caja.hidden = !visibleAnio;
        if (visibleAnio && consulta) anio.abrir();
      }
      if (cajaSinFecha) {
        let visibles = 0;
        sueltosHojas.forEach(hoja => {
          const coincide = !consulta || hoja.busqueda.includes(consulta);
          hoja.fila.hidden = !coincide;
          if (coincide) visibles++;
        });
        cajaSinFecha.hidden = !visibles;
      }
      sincronizar();
    }

    if (buscar) buscar.addEventListener('input', aplicarBusqueda);
    sincronizar();
    return {elegidos: () => valores.filter(v => seleccion.has(v))};
  }

  window.NucleusFiltroFecha = {esColumnaFecha, construir};
})();
