/* Caja Chica · Refacturable (lo que cobraremos al cliente) contado como una historia.
   Abre siempre en el mes actual. Cada sección responde una pregunta con una frase y sus gráficos:
   1) cuánto se pidió, 2) de qué proyecto y en qué concepto, 3) cuánto ya se puede cobrar
   (sustentado) y 4) qué falta. Las piezas comunes están en dashboard-historia.js. */
(function () {
  'use strict';
  const H = window.DashHistoria, {$, nombre, color, nombreMes, soles, pct, ddmm, suma, html, b, mayor} = H;
  const D = JSON.parse($('cc-data').textContent);
  // Un registro por grupo de ítems: s = n.º de solicitud (para contarlas), c proyecto, d día de la solicitud,
  // g tipo (R refacturable, G gasto Cobra), k concepto, e etapa y m monto.
  const F = [];
  D.solicitudes.forEach((s, n) => s.i.forEach(([g, k, e, m]) => F.push({s: n, c: s.c, d: s.d, g, k, e, m})));
  const solicitudes = lista => new Set(lista.map(f => f.s)).size;
  // Etapa = pestaña donde está hoy el ítem en Caja chica (X anulada: no suma).
  const ETAPAS = [['S', 'Sustentado (listo para cobrar)', '#1baf7a'], ['R', 'En revisión', '#2a78d6'], ['P', 'Por rendir', '#eda100'],
    ['D', 'Por depositar', '#eb6834'], ['V', 'Por validar', '#c9ccd3']];
  const en = etapas => f => etapas.includes(f.e);
  const OTROS = 'Otros conceptos', TOP = 8;
  const recorta = t => t.length > 30 ? t.slice(0, 29) + '…' : t;

  // ── Filtros: mes (siempre arranca en el actual), proyecto y concepto ──
  const HOY = D.hoy, MES_ACTUAL = HOY.slice(0, 7);
  H.opcionesMes($('cc-mes'), HOY, D.solicitudes.map(s => s.d));
  const proyectos = [...D.proyectos, ...new Set(F.map(f => f.c).filter(c => !D.proyectos.includes(c)))];
  proyectos.forEach(c => $('cc-proyecto').append(new Option(nombre(c), c)));
  const totalK = {}; F.forEach(f => { if (f.g === 'R') totalK[f.k] = (totalK[f.k] || 0) + f.m; });
  [...new Set(F.map(f => f.k))].sort((x, y) => (totalK[y] || 0) - (totalK[x] || 0) || x.localeCompare(y))
    .forEach(k => $('cc-concepto').append(new Option(k, k)));
  const limpiar = () => { $('cc-mes').value = MES_ACTUAL; $('cc-proyecto').value = ''; $('cc-concepto').value = ''; };
  limpiar();
  ['cc-mes', 'cc-proyecto', 'cc-concepto'].forEach(id => $(id).addEventListener('change', pintar));
  $('cc-limpiar').addEventListener('click', () => { limpiar(); pintar(); });

  function pintar() {
    const mes = $('cc-mes').value, proy = $('cc-proyecto').value, con = $('cc-concepto').value, p = H.periodo(mes, HOY);
    const filtro = f => (!proy || f.c === proy) && (!con || f.k === con);
    const todoMes = F.filter(f => f.d.startsWith(mes) && filtro(f));
    const delMes = todoMes.filter(f => f.e !== 'X');
    const R = delMes.filter(f => f.g === 'R');
    const Rantes = F.filter(f => f.d.startsWith(p.mesAntes) && filtro(f) && f.g === 'R' && f.e !== 'X');
    const total = suma(R), totalAntesCorte = suma(Rantes, f => +f.d.slice(8, 10) <= p.hasta);
    const validado = suma(R, en('DPRS')), depositado = suma(R, en('PRS')), listo = suma(R, en('S'));
    const porValidar = suma(R, en('V')), porDepositar = suma(R, en('D')), porSustentar = suma(R, en('PR'));
    const gasto = suma(delMes, f => f.g === 'G'), anulado = suma(todoMes, f => f.g === 'R' && f.e === 'X');
    $('cc-rango').textContent = p.rango;

    // La historia del mes, en pocas palabras.
    html('cc-historia', total ? ['En ' + p.delMes + ' se pidieron ' + b(soles(total)) + ' de caja chica refacturable (' + solicitudes(R) + ' solicitudes)' + H.comparacion(total, totalAntesCorte, p.mesAntes) + '.',
      'Ya se depositó ' + b(soles(depositado)) + ' y ' + b(soles(listo)) + ' (' + pct(listo, total) + ' %) está sustentado: ' + b('listo para cobrar') + '.',
      'Falta validar ' + b(soles(porValidar)) + ', depositar ' + b(soles(porDepositar)) + ' y sustentar ' + b(soles(porSustentar)) + '.']
      : ['En ' + p.delMes + ' todavía no hay caja chica refacturable con estos filtros.', gasto ? 'Gasto Cobra del mes: ' + b(soles(gasto)) + '.' : '']);

    $('cc-pasos').replaceChildren(
      H.paso('1. Solicitado', 'fa-hand-holding-dollar', total, solicitudes(R) + ' solicitudes con refacturable', total, '#2a78d6'),
      H.paso('2. Validado', 'fa-user-check', validado, pct(validado, total) + ' % de lo solicitado', total, '#6250d6'),
      H.paso('3. Depositado', 'fa-building-columns', depositado, pct(depositado, total) + ' % de lo solicitado', total, '#eb6834'),
      H.paso('4. Listo para cobrar', 'fa-circle-check', listo, pct(listo, total) + ' % · ya sustentado', total, '#1baf7a', true));

    // 1) Cuánto se pidió: por día y frente al mes anterior.
    const P = proyectos.filter(c => (!proy || c === proy) && delMes.some(f => f.c === c));
    H.porDia('cc-dia', R, p, P);
    H.frenteAlAnterior('cc-acumulado', R, Rantes, mes, p);
    const diaTop = p.dias.map(d => ({d, m: suma(R, f => f.d === d)})).reduce((x, y) => (y.m > x.m ? y : x), {m: 0});
    html('cc-r1', total ? ['Van ' + b(soles(total)) + ' pedidos' + (p.enCurso ? ' al ' + ddmm(HOY) : ' en el mes') + '.',
      totalAntesCorte ? 'A la misma fecha de ' + nombreMes(p.mesAntes) + ' iban ' + b(soles(totalAntesCorte)) + '.' : '',
      diaTop.m ? 'El día con más pedido fue el ' + b(ddmm(diaTop.d)) + ' (' + soles(diaTop.m) + ').' : ''] : ['Sin refacturable pedido en este mes.']);

    // 2) De qué proyecto y en qué concepto.
    const porProy = P.map(c => ({c, m: suma(R, f => f.c === c)})), top = mayor(porProy, 'm');
    H.grafico('cc-proyectos', H.barras(P.map(nombre), [
      {label: 'Refacturable', data: P.map(c => suma(R, f => f.c === c)), backgroundColor: '#2a78d6'},
      {label: 'Gasto Cobra', data: P.map(c => suma(delMes, f => f.c === c && f.g === 'G')), backgroundColor: '#eb6834'}],
      {layout: {padding: {top: 20, right: 122}}}), {total: (v, j) => soles(porProy[j].m) + ' · ' + pct(porProy[j].m, total) + ' %', horizontal: true, dentro: true});
    // Los conceptos con más refacturable; el resto se junta en "Otros conceptos".
    const porK = {}; R.forEach(f => { porK[f.k] = (porK[f.k] || 0) + f.m; });
    const orden = Object.keys(porK).sort((x, y) => porK[y] - porK[x]);
    const K = orden.length > TOP + 1 ? [...orden.slice(0, TOP), OTROS] : orden;
    const grupoK = k => K.includes(k) ? k : OTROS;
    H.grafico('cc-conceptos', H.barras(K.map(recorta), P.map(c => ({label: nombre(c), backgroundColor: color(c), data: K.map(k => suma(R, f => f.c === c && grupoK(f.k) === k))}))),
      {total: v => soles(v), horizontal: true, dentro: true});
    html('cc-r2', total ? [nombre(top.c) + ' es el que más pide: ' + b(soles(top.m)) + ' (' + pct(top.m, total) + ' %).',
      orden.length ? 'El concepto que más pesa es ' + b(orden[0]) + ' (' + pct(porK[orden[0]], total) + ' %).' : '',
      'Gasto Cobra del mes: ' + soles(gasto) + '.', anulado ? 'Se anularon ' + soles(anulado) + ' de refacturable (no se cuentan).' : ''] : ['—']);

    // 3) Cuánto ya podemos cobrar: en qué paso está cada sol.
    const serieEtapas = (grupos, campo, de) => ETAPAS.map(([e, l, c]) => ({label: l, backgroundColor: c, data: grupos.map(g => suma(R, f => de(f[campo]) === g && f.e === e))}));
    const PR = P.filter(c => R.some(f => f.c === c));
    H.grafico('cc-avance', H.barras(PR.map(nombre), serieEtapas(PR, 'c', c => c)), {total: v => soles(v), horizontal: true, dentro: true});
    H.grafico('cc-avance-con', H.barras(K.map(recorta), serieEtapas(K, 'k', grupoK)), {total: v => soles(v), horizontal: true, dentro: true});
    const listoProy = P.map(c => ({c, m: suma(R, f => f.c === c && f.e === 'S'), base: suma(R, f => f.c === c)})).map(x => ({...x, pct: pct(x.m, x.base)}));
    const mejor = mayor(listoProy, 'pct'), revision = suma(R, en('R')), rendir = suma(R, en('P'));
    html('cc-r3', total ? ['Listo para cobrar: ' + b(soles(listo)) + ' (' + pct(listo, total) + ' % de lo pedido).',
      revision ? 'En revisión: ' + soles(revision) + ' (se valida con el correo de aprobación del cliente).' : '',
      rendir ? 'Por rendir: ' + soles(rendir) + ' (depositado, aún sin rendir).' : '',
      P.length > 1 && mejor.pct ? nombre(mejor.c) + ' es el más avanzado (' + mejor.pct + ' % listo).' : ''] : ['—']);

    // 4) Qué falta.
    const n = etapas => solicitudes(R.filter(en(etapas)));
    $('cc-falta').replaceChildren(
      H.tarjetaFalta('Falta validar', porValidar, n('V') + ' solicitudes esperando validación', P.map(c => [nombre(c), suma(R, f => f.c === c && f.e === 'V'), color(c)])),
      H.tarjetaFalta('Falta depositar', porDepositar, n('D') + ' solicitudes validadas sin depósito', P.map(c => [nombre(c), suma(R, f => f.c === c && f.e === 'D'), color(c)])),
      H.tarjetaFalta('Falta sustentar', porSustentar, n('PR') + ' solicitudes depositadas sin sustento', [['En revisión', revision, '#2a78d6'], ['Por rendir', rendir, '#eda100']]));
    html('cc-r4', total ? ['Para cobrar todo lo pedido falta validar ' + b(soles(porValidar)) + ', depositar ' + b(soles(porDepositar)) + ' y sustentar ' + b(soles(porSustentar)) + '.'] : ['—']);

    // Resumen por proyecto.
    const cols = [['Refacturable', x => suma(x, f => f.g === 'R')], ['Gasto Cobra', x => suma(x, f => f.g === 'G')],
      ...[...ETAPAS].reverse().map(([e, l]) => [e === 'S' ? 'Listo para cobrar' : l, x => suma(x, f => f.g === 'R' && f.e === e)])];
    const fila = (txt, lista, cls) => [[txt, String(solicitudes(lista.filter(f => f.g === 'R'))), ...cols.map(c => soles(c[1](lista))),
      pct(cols[6][1](lista), cols[0][1](lista)) + ' %'], cls];
    H.tabla('cc-tabla', [['', 4], ['Dónde está el refacturable', 6]], ['Proyecto', 'Solicitudes', ...cols.map(c => c[0]), '% listo'],
      [...P.map(c => fila(nombre(c), delMes.filter(f => f.c === c))), fila('Total', delMes, 'rf-total')], 8);
  }
  pintar();
  H.alCambiarTema(pintar);
})();
