/* Cotizaciones · Refacturable (lo que cobraremos al cliente) contado como una historia.
   Abre siempre en el mes actual. Cada sección responde una pregunta con una frase y sus gráficos:
   1) cuánto aprobaron, 2) de qué proyecto y con qué interacción, 3) cuánto ya se puede cobrar
   (pagado y ejecutado) y 4) qué falta. Las piezas comunes están en dashboard-historia.js. */
(function () {
  'use strict';
  const H = window.DashHistoria, {$, nombre, color, nombreMes, soles, pct, ddmm, suma, html, b, mayor} = H;
  const D = JSON.parse($('rf-data').textContent);
  const cuenta = (lista, f = () => true) => lista.filter(f).length;
  const AT = {C: 'Caja chica', T: 'Tránsito', P: 'Proveedor', '': 'Sin interacción'};
  const COLOR_AT = {C: '#16a34a', T: '#0891b2', P: '#7c3aed', '': '#b4b2a9'};
  // Avance: pagado y ejecutado (listo), solo ejecutado, solo pagado, nada.
  const ESTADOS = [['listo', 'Pagado y ejecutado (listo para cobrar)', '#1baf7a'], ['ejecutado', 'Ejecutado, falta pagar', '#2a78d6'],
    ['pagado', 'Pagado, falta ejecutar', '#eda100'], ['nada', 'Falta pagar y ejecutar', '#c9ccd3']];
  const estadoDe = f => f.p && f.e ? 'listo' : f.e ? 'ejecutado' : f.p ? 'pagado' : 'nada';

  // ── Filtros: mes (siempre arranca en el actual), proyecto e interacción ──
  const HOY = D.hoy, MES_ACTUAL = HOY.slice(0, 7);
  H.opcionesMes($('rf-mes'), HOY, D.aprobadas.map(f => f.d));
  const proyectos = [...D.proyectos, ...new Set(D.aprobadas.map(f => f.c).filter(c => !D.proyectos.includes(c)))];
  proyectos.forEach(c => $('rf-proyecto').append(new Option(nombre(c), c)));
  const limpiar = () => { $('rf-mes').value = MES_ACTUAL; $('rf-proyecto').value = ''; $('rf-atencion').value = ''; };
  limpiar();
  ['rf-mes', 'rf-proyecto', 'rf-atencion'].forEach(id => $(id).addEventListener('change', pintar));
  $('rf-limpiar').addEventListener('click', () => { limpiar(); pintar(); });

  function pintar() {
    const mes = $('rf-mes').value, proy = $('rf-proyecto').value, at = $('rf-atencion').value, p = H.periodo(mes, HOY);
    const filtro = f => (!proy || f.c === proy) && (!at || f.a === at);
    const delMes = D.aprobadas.filter(f => f.d.startsWith(mes) && filtro(f));
    const R = delMes.filter(f => f.g === 'R');
    const Rantes = D.aprobadas.filter(f => f.d.startsWith(p.mesAntes) && filtro(f) && f.g === 'R');
    const total = suma(R), totalAntesCorte = suma(Rantes, f => +f.d.slice(8, 10) <= p.hasta);
    const pagado = suma(R, f => f.p), ejecutado = suma(R, f => f.e), listo = suma(R, f => f.p && f.e);
    const gasto = suma(delMes, f => f.g === 'G'), sinTipo = suma(delMes, f => f.g === 'S');
    const espera = D.espera.filter(f => f.g === 'R' && (!proy || f.c === proy));
    $('rf-rango').textContent = p.rango;

    // La historia del mes, en pocas palabras.
    html('rf-historia', total ? ['En ' + p.delMes + ' los clientes aprobaron ' + b(soles(total)) + ' para cobrar (' + cuenta(R) + ' cotizaciones)' + H.comparacion(total, totalAntesCorte, p.mesAntes) + '.',
      'De eso, ' + b(soles(listo)) + ' (' + pct(listo, total) + ' %) ya está pagado y ejecutado: ' + b('listo para cobrar') + '.',
      'Falta pagar ' + b(soles(total - pagado)) + ' y falta ejecutar ' + b(soles(total - ejecutado)) + '.']
      : ['En ' + p.delMes + ' todavía no hay refacturable aprobado con estos filtros.', espera.length ? 'El cliente tiene por responder ' + b(soles(suma(espera))) + '.' : '']);

    $('rf-pasos').replaceChildren(
      H.paso('1. Aprobado por el cliente', 'fa-user-check', total, cuenta(R) + ' cotizaciones refacturables', total, '#2a78d6'),
      H.paso('2. Pagado', 'fa-money-bill-wave', pagado, pct(pagado, total) + ' % de lo aprobado', total, '#6250d6'),
      H.paso('3. Ejecutado en campo', 'fa-screwdriver-wrench', ejecutado, pct(ejecutado, total) + ' % de lo aprobado', total, '#eb6834'),
      H.paso('4. Listo para cobrar', 'fa-circle-check', listo, pct(listo, total) + ' % · pagado y ejecutado', total, '#1baf7a', true));

    // 1) Cuánto aprobaron: por día y frente al mes anterior.
    const P = proyectos.filter(c => (!proy || c === proy) && delMes.some(f => f.c === c));
    H.porDia('rf-dia', R, p, P);
    H.frenteAlAnterior('rf-acumulado', R, Rantes, mes, p);
    const diaTop = p.dias.map(d => ({d, m: suma(R, f => f.d === d)})).reduce((x, y) => (y.m > x.m ? y : x), {m: 0});
    html('rf-r1', total ? ['Van ' + b(soles(total)) + ' aprobados' + (p.enCurso ? ' al ' + ddmm(HOY) : ' en el mes') + '.',
      totalAntesCorte ? 'A la misma fecha de ' + nombreMes(p.mesAntes) + ' iban ' + b(soles(totalAntesCorte)) + '.' : '',
      diaTop.m ? 'El día con más aprobado fue el ' + b(ddmm(diaTop.d)) + ' (' + soles(diaTop.m) + ').' : ''] : ['Sin aprobaciones en este mes.']);

    // 2) De qué proyecto y con qué interacción.
    const porProy = P.map(c => ({c, m: suma(R, f => f.c === c)})), top = mayor(porProy, 'm');
    H.grafico('rf-proyectos', H.barras(P.map(nombre), [
      {label: 'Refacturable', data: P.map(c => suma(R, f => f.c === c)), backgroundColor: '#2a78d6'},
      {label: 'Gasto Cobra', data: P.map(c => suma(delMes, f => f.c === c && f.g === 'G')), backgroundColor: '#eb6834'},
      {label: 'Sin tipo de gasto', data: P.map(c => suma(delMes, f => f.c === c && f.g === 'S')), backgroundColor: '#c9ccd3'}],
      {layout: {padding: {top: 20, right: 122}}}), {total: (v, j) => soles(porProy[j].m) + ' · ' + pct(porProy[j].m, total) + ' %', horizontal: true, dentro: true});
    const ATS = ['C', 'T', 'P', ''];
    H.grafico('rf-interaccion', H.barras(P.map(nombre), ATS.map(a => ({label: AT[a], backgroundColor: COLOR_AT[a], data: P.map(c => suma(R, f => f.c === c && f.a === a))}))), {total: v => soles(v), horizontal: true, dentro: true});
    const porAt = ATS.map(a => ({a, m: suma(R, f => f.a === a)})), topAt = mayor(porAt, 'm');
    html('rf-r2', total ? [nombre(top.c) + ' es el que más aporta: ' + b(soles(top.m)) + ' (' + pct(top.m, total) + ' %).',
      topAt.m ? 'La mayor parte se atiende con ' + b(AT[topAt.a].toLowerCase()) + ' (' + pct(topAt.m, total) + ' %).' : '',
      'Gasto Cobra del mes: ' + soles(gasto) + '.', sinTipo ? 'Hay ' + soles(sinTipo) + ' sin tipo de gasto (no se suman al refacturable).' : ''] : ['—']);

    // 3) Cuánto ya podemos cobrar.
    const serieEstados = (grupos, campo) => ESTADOS.map(([k, l, c]) => ({label: l, backgroundColor: c, data: grupos.map(g => suma(R, f => f[campo] === g && estadoDe(f) === k))}));
    H.grafico('rf-avance', H.barras(P.map(nombre), serieEstados(P, 'c')), {total: v => soles(v), horizontal: true, dentro: true});
    const ATR = ATS.filter(a => R.some(f => f.a === a));
    H.grafico('rf-avance-at', H.barras(ATR.map(a => AT[a]), serieEstados(ATR, 'a')), {total: v => soles(v), horizontal: true, dentro: true});
    const listoProy = P.map(c => ({c, m: suma(R, f => f.c === c && f.p && f.e), base: suma(R, f => f.c === c)})).map(x => ({...x, pct: pct(x.m, x.base)}));
    const mejor = mayor(listoProy, 'pct');
    html('rf-r3', total ? ['Listo para cobrar: ' + b(soles(listo)) + ' (' + pct(listo, total) + ' % de lo aprobado).',
      'Ejecutado pero sin pagar: ' + soles(ejecutado - listo) + '. Pagado pero sin ejecutar: ' + soles(pagado - listo) + '.',
      P.length > 1 && mejor.pct ? nombre(mejor.c) + ' es el más avanzado (' + mejor.pct + ' % listo).' : ''] : ['—']);

    // 4) Qué falta.
    $('rf-falta').replaceChildren(
      H.tarjetaFalta('Falta pagar', total - pagado, cuenta(R, f => !f.p) + ' cotizaciones aprobadas sin pago registrado', ATS.map(a => [AT[a], suma(R, f => !f.p && f.a === a), COLOR_AT[a]])),
      H.tarjetaFalta('Falta ejecutar', total - ejecutado, cuenta(R, f => !f.e) + ' cotizaciones sin ejecución terminada', P.map(c => [nombre(c), suma(R, f => !f.e && f.c === c), color(c)])),
      H.tarjetaFalta('Esperando que el cliente apruebe', suma(espera), espera.length + ' cotizaciones enviadas sin respuesta (todos los meses)',
        proyectos.filter(c => !proy || c === proy).map(c => [nombre(c), suma(espera, f => f.c === c), color(c)])));
    html('rf-r4', total || espera.length ? ['Para cobrar todo lo aprobado falta pagar ' + b(soles(total - pagado)) + ' y ejecutar ' + b(soles(total - ejecutado)) + '.',
      espera.length ? 'Además, el cliente aún no responde ' + b(soles(suma(espera))) + ' en ' + espera.length + ' cotizaciones.' : ''] : ['—']);

    // Resumen por proyecto.
    const cols = [['Refacturable', x => suma(x, f => f.g === 'R')], ['Gasto Cobra', x => suma(x, f => f.g === 'G')],
      ['Caja chica', x => suma(x, f => f.g === 'R' && f.a === 'C')], ['Tránsito', x => suma(x, f => f.g === 'R' && f.a === 'T')], ['Proveedor', x => suma(x, f => f.g === 'R' && f.a === 'P')],
      ['Pagado', x => suma(x, f => f.g === 'R' && f.p)], ['Ejecutado', x => suma(x, f => f.g === 'R' && f.e)], ['Listo para cobrar', x => suma(x, f => f.g === 'R' && f.p && f.e)]];
    const fila = (txt, lista, cls) => [[txt, String(cuenta(lista, f => f.g === 'R')), ...cols.map(c => soles(c[1](lista))),
      pct(cols[7][1](lista), cols[0][1](lista)) + ' %'], cls];
    H.tabla('rf-tabla', [['', 4], ['Refacturable por interacción', 3], ['Avance del refacturable', 4]],
      ['Proyecto', 'Cotizaciones', ...cols.map(c => c[0]), '% listo'], [...P.map(c => fila(nombre(c), delMes.filter(f => f.c === c))), fila('Total', delMes, 'rf-total')], 9);

    pintarDetalle(R);
  }

  function pintarDetalle(lista) {
    const tabla = $('rf-detalle'), pie = $('rf-detalle-pie');
    if (!tabla) return;
    const filas = [...lista].sort((a, b) => String(b.d || '').localeCompare(String(a.d || '')) || String(a.n || '').localeCompare(String(b.n || '')));
    const cabecera = ['Fecha aprobación', 'Cotización', 'Proyecto', 'Interacción', 'Voucher', 'Estado de pago', 'Fecha pago', 'Monto', 'Ejecutado'];
    tabla.replaceChildren();
    const thead = H.el('thead'), tr = H.el('tr');
    cabecera.forEach(txt => tr.append(H.el('th', /Monto/.test(txt) ? 'num' : '', txt)));
    thead.append(tr); tabla.append(thead);
    const tbody = H.el('tbody');
    if (!filas.length) {
      const vacio = H.el('tr'), celda = H.el('td', 'rf-detalle-vacio', 'Sin cotizaciones refacturables aprobadas con estos filtros.');
      celda.colSpan = cabecera.length; vacio.append(celda); tbody.append(vacio);
    } else {
      filas.forEach(f => {
        const row = H.el('tr');
        const celdas = [
          f.d ? f.d.split('-').reverse().join('/') : '—',
          f.n || '—',
          nombre(f.c),
          AT[f.a] || 'Sin interacción',
          f.v ? 'Cargado' : 'Pendiente',
          f.ep || '—',
          f.fp ? f.fp.split('-').reverse().join('/') : '—',
          soles(f.m),
          f.e ? 'Sí' : 'No',
        ];
        celdas.forEach((txt, i) => {
          const td = H.el('td', i === 7 ? 'num' : '', txt);
          if (i === 3) td.style.setProperty('--c', COLOR_AT[f.a] || COLOR_AT['']);
          if (i === 3) td.classList.add('rf-detalle-at');
          if (i === 4) td.classList.add(f.v ? 'rf-detalle-ok' : 'rf-detalle-pend');
          row.append(td);
        });
        tbody.append(row);
      });
    }
    tabla.append(tbody);
    const conVoucher = cuenta(filas, f => f.v);
    pie.textContent = filas.length
      ? filas.length + ' cotización(es) · ' + soles(suma(filas)) + ' · ' + conVoucher + ' con voucher cargado · ' + (filas.length - conVoucher) + ' pendiente(s)'
      : '0 cotizaciones';
  }
  pintar();
  H.alCambiarTema(pintar);
})();
