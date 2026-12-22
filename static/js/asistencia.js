import { crearApi } from "./asistencia/api.mjs";
import { siglas, clave, filtrarYOrdenar } from "./asistencia/modelo.mjs";
import { abrirMovil } from "./asistencia/movil.mjs?v=6";

(() => {
  "use strict";
  const $ = (id) => document.getElementById(id),
    csrf = document.querySelector('meta[name="asistencia-csrf"]').content;
  let contexto,
    planilla,
    mesCargado,
    proyectoCargado,
    carga = 0,
    guardando = false,
    cambios = new Map(),
    elegidos = new Set(),
    orden = { campo: "nombre", direccion: 1 },
    filtro = "",
    ordenarPendientes = true,
    modoVehiculos = false;
  const el = (tag, text) => {
    const n = document.createElement(tag);
    n.textContent = text;
    return n;
  };
  const periodo = () => `${$("as-anio").value}-${$("as-mes").value}`;
  const seleccion = () =>
    new URLSearchParams({
      mes: periodo(),
      proyecto: $("as-proyecto").value,
      personal: $("as-personal").value,
    });
  const api = crearApi(csrf);
  const marcaDe = (p, d) => cambios.get(clave(p, d)) ||
    p.marcas[d] || { estado: "PENDIENTE", observacion: "", version: 0 };
  const porValidar = (marca) => marca.movil?.validacion === "PENDIENTE";
  const diasDelMes = () => Array.from({ length: planilla.dias }, (_, i) => i + 1);
  const ordenPorAntiguedad = () => filtro === "movil" && ordenarPendientes;
  const dialogoFalta = $("as-falta-automatica");
  let faltaEnRevision;
  dialogoFalta.addEventListener("close", () => {
    if (dialogoFalta.returnValue !== "aplicar" || !vigente()) return;
    const { persona, dia } = faltaEnRevision;
    marcar(persona, dia, $("as-falta-estado").value);
    dibujar();
  });
  function dibujar() {
    if (!planilla) return;
    $("as-planilla").style.setProperty("--attendance-days", planilla.dias);
    const [anio, mes] = mesCargado.split("-").map(Number),
      head = el("tr", "");
    const fijo = el("th", ""),
      todos = el("input", "");
    todos.type = "checkbox";
    todos.setAttribute("aria-label", "Seleccionar personal visible");
    todos.onchange = () => {
      for (const p of visibles())
        if (p.editar && p.activo)
          todos.checked ? elegidos.add(clave(p)) : elegidos.delete(clave(p));
      dibujar();
    };
    const vehiculos = modoVehiculos;
    document.querySelector(".attendance").classList.toggle("modo-vehiculos", vehiculos);
    if (vehiculos) {
      fijo.append(
        document.createTextNode("Vehículo / Proyecto"),
        ordenarBoton("nombre", "Vehículo"),
      );
    } else {
      fijo.append(
        todos,
        document.createTextNode(" Personal / Proyecto"),
        ordenarBoton("nombre", "Personal"),
      );
    }
    fijo.setAttribute(
      "aria-sort",
      !ordenPorAntiguedad() && orden.campo === "nombre"
        ? orden.direccion === 1
          ? "ascending"
          : "descending"
        : "none",
    );
    head.append(fijo);
    for (let d = 1; d <= planilla.dias; d++) {
      const fecha = new Date(anio, mes - 1, d),
        th = el("th", "");
      th.append(
        el(
          "small",
          [
            "ENE",
            "FEB",
            "MAR",
            "ABR",
            "MAY",
            "JUN",
            "JUL",
            "AGO",
            "SEP",
            "OCT",
            "NOV",
            "DIC",
          ][mes - 1],
        ),
        document.createTextNode(String(d).padStart(2, "0")),
      );
      th.append(
        el("small", ["Do", "Lu", "Ma", "Mi", "Ju", "Vi", "Sá"][fecha.getDay()]),
      );
      th.append(ordenarBoton(d, `día ${d}`));
      th.setAttribute(
        "aria-sort",
        !ordenPorAntiguedad() && orden.campo === d
          ? orden.direccion === 1
            ? "ascending"
            : "descending"
          : "none",
      );
      if ([0, 6].includes(fecha.getDay())) th.className = "weekend";
      head.append(th);
    }
    $("as-cabecera").replaceChildren(head);
    const filas = visibles(),
      body = document.createDocumentFragment(),
      totales = Object.fromEntries(Object.keys(siglas).map((s) => [s, 0]));
    let pendientes = 0, proyectoAnterior;
    const encontradas = buscarPersonal();
    for (const persona of encontradas) {
      for (const dia of diasDelMes()) {
        const marca = marcaDe(persona, dia);
        totales[marca.estado]++;
        if (porValidar(marca)) pendientes++;
      }
    }
    for (const p of filas) {
      if ($("as-agrupar").checked && p.proyecto !== proyectoAnterior) {
        const grupo = el("tr", ""), celda = el("td", p.proyecto);
        grupo.className = "attendance-project-row";
        celda.colSpan = planilla.dias + 1;
        grupo.append(celda);
        body.append(grupo);
        proyectoAnterior = p.proyecto;
      }
      const tr = el("tr", ""),
        nombre = el("td", "");
      if (vehiculos) {
        nombre.append(
          el("strong", p.placa),
          el("small", `${p.nombre} · ${p.proyecto}`),
        );
        nombre.title = `${p.placa} · ${p.nombre} · ${p.proyecto}`;
      } else {
        const check = el("input", "");
        check.type = "checkbox";
        check.checked = elegidos.has(clave(p));
        check.disabled = !p.editar || !p.activo;
        check.setAttribute("aria-label", `Seleccionar ${p.nombre}`);
        check.onchange = () => {
          check.checked ? elegidos.add(clave(p)) : elegidos.delete(clave(p));
        };
        nombre.append(
          check,
          el("strong", p.nombre),
          el("small", `${p.documento} · ${p.proyecto}`),
        );
        nombre.title = `${p.nombre} · ${p.proyecto}`;
      }
      tr.append(nombre);
      for (let d = 1; d <= planilla.dias; d++) {
        const marca = marcaDe(p, d),
          td = el("td", ""),
          b = el("button", siglas[marca.estado]);
        b.type = "button";
        b.dataset.state = marca.estado;
        const etiquetaFila = vehiculos ? p.placa : p.nombre;
        b.title = `${vehiculos ? p.placa + " · " : ""}${d}/${mes}/${anio}: ${contexto.estados[marca.estado]}${marca.observacion ? " · " + marca.observacion : ""}`;
        b.setAttribute(
          "aria-label",
          `${etiquetaFila}, ${d}/${mes}/${anio}, ${contexto.estados[marca.estado]}`,
        );
        // Marcado en Nucleus Mobile: abre la ventana con foto y recorrido para validar.
        const movil = !cambios.has(clave(p, d)) && marca.movil;
        // En la vista de vehículos solo se revisan y validan marcaciones de Mobile; no se marca a mano.
        b.disabled = vehiculos ? !movil : (!p.editar || (!p.activo && !p.marcas[d]));
        b.onclick = () => {
          if (!vigente()) return;
          marcar(p, d);
          dibujar();
        };
        if (movil) {
          b.classList.add("movil", `movil-${movil.validacion.toLowerCase()}`);
          b.textContent =
            siglas[marca.estado] +
            ({ PENDIENTE: "?", VALIDADA: "✓", OBSERVADA: "!", RECHAZADA: "!" }[movil.validacion] || "");
          b.title = `${d}/${mes}/${anio}: marcó en Mobile a las ${movil.hora} · ${movil.a_pie ? "a pie" : "vehículo " + movil.placa} · ${movil.companero ? "con " + movil.companero : "solo"} · ${{ PENDIENTE: "falta validar", VALIDADA: "validada", OBSERVADA: "rechazada", RECHAZADA: "rechazada" }[movil.validacion]}. Clic para ver foto y recorrido.`;
          b.disabled = false;
          b.setAttribute("aria-label", b.title);
          b.onclick = () => abrirMovil(movil.id, api, cargar, { vehiculo: vehiculos });
        } else if (marca.auto && !cambios.has(clave(p, d))) {
          b.classList.add("auto");
          b.title = `${d}/${mes}/${anio}: Falta automática · no marcó en Nucleus Mobile. Clic para cambiar.`;
          b.onclick = () => {
            if (!vigente()) return;
            faltaEnRevision = { persona: p, dia: d };
            $("as-falta-persona").textContent = `${p.nombre} · ${d}/${mes}/${anio} · Sin marcación en Nucleus Mobile`;
            $("as-falta-estado").value = "DESCANSO";
            dialogoFalta.returnValue = "";
            dialogoFalta.showModal();
          };
        }
        if (cambios.has(clave(p, d))) b.classList.add("unsaved");
        td.append(b);
        if ([0, 6].includes(new Date(anio, mes - 1, d).getDay()))
          td.className = "weekend";
        tr.append(td);
      }
      body.append(tr);
    }
    if (!filas.length) {
      const tr = el("tr", ""),
      td = el("td", filtro === "movil" ? "No hay marcaciones por validar en esta selección." : (vehiculos ? "No hay vehículos con asistencia en esta selección." : "Sin personal para esta selección."));
      td.colSpan = planilla.dias + 1;
      tr.append(td);
      body.append(tr);
    }
    $("as-filas").replaceChildren(body);
    const focoFiltro = document.activeElement?.closest("#as-totales") ? document.activeElement.dataset.filter : undefined;
    const cards = document.createDocumentFragment();
    const filtros = [
      ["", "Todos", encontradas.length, ""],
      ["movil", "Por validar", pendientes, "?"],
      ...Object.entries(siglas).map(([s, n]) => [s, contexto.estados[s], totales[s], n]),
    ];
    for (const [s, etiqueta, cantidad, sigla] of filtros) {
      const c = el("button", "");
      c.className = "attendance-stat";
      c.type = "button";
      c.dataset.filter = s;
      c.setAttribute("aria-pressed", String(filtro === s));
      if (sigla) {
        const chip = el("em", sigla);
        chip.dataset.state = s;
        c.append(chip);
      }
      c.append(el("span", etiqueta), el("b", cantidad));
      c.onclick = () => {
        filtro = s;
        ordenarPendientes = true;
        dibujar();
      };
      cards.append(c);
    }
    $("as-totales").replaceChildren(cards);
    if (focoFiltro !== undefined) {
      [...$("as-totales").children].find((b) => b.dataset.filter === focoFiltro)?.focus();
    }
    $("as-estado").textContent = vehiculos
      ? `${filas.length} vehículos · ${mesCargado} · clic en una marcación para ver fotos y validar.`
      : `${filas.length} personas · ${mesCargado} · F punteada = falta automática.`;
    botones();
  }
  async function cargar() {
    if (cambios.size) {
      $("as-estado").textContent =
        "Guarda o descarta los cambios antes de consultar otro período.";
      return;
    }
    const turno = ++carga,
      q = seleccion(),
      ruta = modoVehiculos ? "/api/asistencia/vehiculos" : "/api/asistencia/planilla";
    $("as-estado").textContent = "Consultando…";
    try {
      const j = await api(`${ruta}?${q}`);
      if (turno !== carga) return;
      planilla = j;
      elegidos.clear();
      $("as-desde").max = j.dias;
      $("as-hasta").max = j.dias;
      mesCargado = j.mes;
      proyectoCargado = q.get("proyecto");
      poblarFiltrosGeo();
      dibujar();
    } catch (e) {
      if (turno === carga) $("as-estado").textContent = e.message;
    }
  }
  function ordenarBoton(campo, nombre) {
    const b = el(
      "button",
      !ordenPorAntiguedad() && orden.campo === campo ? (orden.direccion === 1 ? "↑" : "↓") : "↕",
    );
    b.type = "button";
    b.className = "attendance-sort";
    b.title = `Ordenar ${nombre} A–Z / Z–A`;
    b.setAttribute("aria-label", b.title);
    b.onclick = () => {
      orden =
        !ordenPorAntiguedad() && orden.campo === campo
          ? { campo, direccion: -orden.direccion }
          : { campo, direccion: 1 };
      ordenarPendientes = false;
      dibujar();
    };
    return b;
  }
  function poblarFiltrosGeo() {
    if (!modoVehiculos) return;
    const depSel = $("as-departamento"), provSel = $("as-provincia");
    const filas = planilla?.registros || [];
    const depActual = depSel.value;
    const deps = [...new Set(filas.map((p) => String(p.departamento || "").trim()).filter(Boolean))]
      .sort((a, b) => a.localeCompare(b, "es"));
    depSel.replaceChildren(new Option("Todos", ""), ...deps.map((d) => new Option(d, d)));
    depSel.value = deps.includes(depActual) ? depActual : "";
    const provActual = provSel.value;
    const provs = [...new Set(filas
      .filter((p) => !depSel.value || String(p.departamento || "").trim() === depSel.value)
      .map((p) => String(p.provincia || "").trim()).filter(Boolean))]
      .sort((a, b) => a.localeCompare(b, "es"));
    provSel.replaceChildren(new Option("Todas", ""), ...provs.map((p) => new Option(p, p)));
    provSel.value = provs.includes(provActual) ? provActual : "";
  }
  function buscarPersonal() {
    const filtradas = filtrarYOrdenar(
      planilla.registros,
      $("as-buscar").value,
      orden,
      contexto.estados,
      cambios,
    );
    if (!modoVehiculos) return filtradas;
    const dep = $("as-departamento").value, prov = $("as-provincia").value;
    return filtradas.filter((p) =>
      (!dep || String(p.departamento || "").trim() === dep) &&
      (!prov || String(p.provincia || "").trim() === prov));
  }
  function visibles() {
    const dias = diasDelMes();
    const filas = buscarPersonal().filter((p) => !filtro || dias.some((d) => {
      const marca = marcaDe(p, d);
      return filtro === "movil" ? porValidar(marca) : marca.estado === filtro;
    }));
    if (ordenPorAntiguedad()) {
      const primera = (p) => {
        const dia = dias.find((d) => porValidar(marcaDe(p, d)));
        return String(dia).padStart(2, "0") + " " + (marcaDe(p, dia).movil.hora || "");
      };
      filas.sort((a, b) => primera(a).localeCompare(primera(b), "es", { numeric: true }));
    }
    if ($("as-agrupar").checked)
      filas.sort((a, b) => a.proyecto.localeCompare(b.proyecto, "es"));
    return filas;
  }
  function vigente() {
    if (
      periodo() !== mesCargado ||
      $("as-proyecto").value !== proyectoCargado
    ) {
      $("as-estado").textContent = "Consulta la selección antes de marcar.";
      return false;
    }
    return !guardando;
  }
  function botones() {
    $("as-guardar").closest(".attendance-save-group").hidden = cambios.size === 0;
    $("as-guardar").disabled = !cambios.size || guardando;
    $("as-guardar").title = cambios.size
      ? `Guardar ${cambios.size} marcas`
      : "Guardar cambios";
    $("as-guardar").setAttribute('aria-label', $("as-guardar").title);
    $("as-pendientes").textContent = cambios.size
      ? `${cambios.size} cambios sin guardar (borde azul).`
      : (modoVehiculos
          ? "Haz clic en una marcación de vehículo para ver las fotos y validar."
          : "Elige un estado y pulsa las celdas. No se guarda hasta presionar Guardar.");
  }
  function marcar(p, d, estado = $("as-pincel").value) {
    if (!p.editar || (!p.activo && !p.marcas[d])) return;
    const original = p.marcas[d] || {
        estado: "PENDIENTE",
        observacion: "",
        version: 0,
      },
      key = clave(p, d);
    if (estado === original.estado) cambios.delete(key);
    else
      cambios.set(key, {
        ...original,
        auto: false,
        observacion: original.auto ? "" : original.observacion,
        estado,
        personal_id: p.personal_id,
        proyecto_id: p.proyecto_id,
        dia: d,
      });
  }
  $("as-aplicar").onclick = () => {
    if (!vigente()) return;
    const desde = Number($("as-desde").value),
      hasta = Number($("as-hasta").value);
    if (
      !Number.isInteger(desde) ||
      !Number.isInteger(hasta) ||
      desde < 1 ||
      hasta > planilla.dias ||
      hasta < desde
    ) {
      $("as-estado").textContent = "Revisa el rango de días del mes.";
      return;
    }
    let equipo = visibles().filter((p) => elegidos.has(clave(p)));
    if (!equipo.length) {
      // Sin selección: se aplica a todo el personal visible que se pueda editar.
      equipo = visibles().filter((p) => p.editar && p.activo);
      if (!equipo.length) {
        $("as-estado").textContent =
          "No hay personal editable en esta selección para marcar.";
        return;
      }
    }
    for (const p of equipo) for (let d = desde; d <= hasta; d++) marcar(p, d);
    dibujar();
    $("as-estado").textContent = `${equipo.length} persona(s) · días ${desde} a ${hasta} · ${contexto.estados[$("as-pincel").value]}.`;
  };
  $("as-deshacer").onclick = () => {
    if (guardando) return;
    cambios.clear();
    dibujar();
  };
  $("as-guardar").onclick = async () => {
    if (!vigente() || !cambios.size) return;
    guardando = true;
    document.querySelector(".attendance").inert = true;
    botones();
    let guardados = 0;
    try {
      const dias = [...new Set([...cambios.values()].map((m) => m.dia))];
      for (const d of dias) {
        const marcas = [...cambios.values()].filter((m) => m.dia === d);
        for (let i = 0; i < marcas.length; i += 500) {
          const lote = marcas.slice(i, i + 500);
          await api(
            `/api/asistencia/dia?${new URLSearchParams({ proyecto: proyectoCargado })}`,
            {
              fecha: `${mesCargado}-${String(d).padStart(2, "0")}`,
              registros: lote,
            },
          );
          for (const m of lote) {
            const p = planilla.registros.find(
              (p) =>
                p.personal_id === m.personal_id &&
                p.proyecto_id === m.proyecto_id,
            );
            p.marcas[d] = { ...m, version: m.version + 1 };
            cambios.delete(clave(m, d));
            guardados++;
          }
        }
      }
      dibujar();
      $("as-estado").textContent =
        `${guardados} marcas guardadas con historial.`;
    } catch (e) {
      dibujar();
      $("as-estado").textContent =
        `${guardados} guardadas; ${cambios.size} pendientes. ${e.message}`;
    } finally {
      guardando = false;
      document.querySelector(".attendance").inert = false;
      botones();
    }
  };
  window.addEventListener("beforeunload", (e) => {
    if (cambios.size) {
      e.preventDefault();
      e.returnValue = "";
    }
  });
  $("as-consultar").onclick = cargar;
  $("as-vista-vehiculos").onchange = () => {
    if (cambios.size) {
      $("as-vista-vehiculos").checked = modoVehiculos;
      $("as-estado").textContent =
        "Guarda o descarta los cambios antes de cambiar de vista.";
      return;
    }
    modoVehiculos = $("as-vista-vehiculos").checked;
    filtro = "";
    orden = { campo: "nombre", direccion: 1 };
    ordenarPendientes = true;
    $("as-buscar").value = "";
    $("as-buscar").placeholder = modoVehiculos
      ? "Buscar placa, persona o proyecto…"
      : "Buscar técnico o documento…";
    $("as-personal").disabled = modoVehiculos;
    $("as-departamento-caja").hidden = $("as-provincia-caja").hidden = !modoVehiculos;
    $("as-departamento").value = "";
    $("as-provincia").replaceChildren(new Option("Todas", ""));
    document.querySelector(".attendance").classList.toggle("modo-vehiculos", modoVehiculos);
    cargar();
  };
  $("as-departamento").onchange = () => {
    poblarFiltrosGeo();
    dibujar();
  };
  $("as-provincia").onchange = dibujar;
  $("as-buscar").oninput = dibujar;
  $("as-agrupar").onchange = dibujar;
  for (const id of ["as-mes", "as-anio", "as-proyecto", "as-personal"])
    $(id).onchange = () => {
      $("as-estado").textContent =
        "Pulsa Consultar para cargar esta selección.";
    };
  $("as-exportar").onclick = () => {
    if (cambios.size) {
      $("as-estado").textContent =
        "Guarda o descarta los cambios antes de exportar.";
      return;
    }
    const q = seleccion();
    q.set("formato", "xlsx");
    location.assign(`/api/asistencia/mensual?${q}`);
  };
  (async () => {
    try {
      contexto = await api("/api/asistencia/contexto");
      const meses = [
        "Enero",
        "Febrero",
        "Marzo",
        "Abril",
        "Mayo",
        "Junio",
        "Julio",
        "Agosto",
        "Septiembre",
        "Octubre",
        "Noviembre",
        "Diciembre",
      ];
      meses.forEach((m, i) =>
        $("as-mes").append(new Option(m, String(i + 1).padStart(2, "0"))),
      );
      $("as-mes").value = contexto.hoy.slice(5, 7);
      $("as-anio").value = contexto.hoy.slice(0, 4);
      if (contexto.proyectos.length > 1)
        $("as-proyecto").append(new Option("Todos mis proyectos", "todos"));
      contexto.proyectos.forEach((p) =>
        $("as-proyecto").append(new Option(p.nombre, p.id)),
      );
      Object.keys(siglas).forEach((s) =>
        $("as-pincel").append(
          new Option(`${siglas[s]} · ${contexto.estados[s]}`, s),
        ),
      );
      $("as-falta-estado").append(...Array.from($("as-pincel").options, opcion => opcion.cloneNode(true)));
      $("as-pincel").value = "PRESENTE";
      await cargar();
    } catch (e) {
      $("as-estado").textContent = e.message;
    }
  })();
})();
