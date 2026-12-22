// Nucleus Mobile · Asistencia individual: con vehículo o a pie, con compañero o solo; foto con coordenadas.
(() => {
  const $ = id => document.getElementById(id);
  const csrf = $('csrf').value;
  const prueba = document.body.hasAttribute('data-asis-prueba');
  let ubicacion = null, flujo = null, frontal = false, objetivo = 'cuadrilla', modoRechazo = 'TODO';
  const fotos = {cuadrilla: null, frontal: null, trasera: null};
  const FOTO = {
    cuadrilla: {abrir: 'asis-camara-abrir', previa: 'asis-previa', repetir: 'asis-repetir'},
    frontal: {abrir: 'asis-frontal-abrir', previa: 'asis-frontal-previa', repetir: 'asis-frontal-repetir'},
    trasera: {abrir: 'asis-trasera-abrir', previa: 'asis-trasera-previa', repetir: 'asis-trasera-repetir'},
  };

  const dato = (titulo, valor) => { const d = document.createElement('div'); const s = document.createElement('span'); s.textContent = titulo; d.append(s, valor || '—'); return d; };
  function error(texto) { const e = document.querySelector('#asis-form .error'); e.textContent = texto || ''; e.hidden = !texto; if (texto) e.focus(); }
  function gps(texto, clase) { const g = $('asis-gps'); g.textContent = texto; g.className = 'asis-gps ' + (clase || ''); g.hidden = false; }

  function mostrarHecho(r) {
    $('asis-form-vista').hidden = true; $('asis-hecho-vista').hidden = false;
    $('asis-hecho-texto').textContent = 'Registraste tu asistencia hoy a las ' + r.hora + '.';
    $('asis-hecho-foto').src = '/mobile/asistencia/foto/' + r.id;
    $('asis-hecho-datos').replaceChildren(dato('Compañero', r.junior || 'Trabajó solo'), dato('Movilidad', r.a_pie ? 'A pie' : 'Vehículo ' + r.placa),
      dato('Ubicación', r.latitud.toFixed(6) + ', ' + r.longitud.toFixed(6)), dato('Precisión', r.precision != null ? '±' + Math.round(r.precision) + ' m' : ''));
    $('asis-hecho-titulo').focus();
  }

  async function cargar() {
    try {
      if (prueba) {
        $('asis-nombre').textContent = 'Técnico de prueba';
        $('asis-junior').append(new Option('Compañero de prueba', 'prueba'));
        $('cargando').hidden = true;
        $('asis-form-vista').hidden = false;
        return;
      }
      const r = await fetch('/mobile/asistencia/datos', {credentials: 'same-origin'});
      const j = await r.json();
      if (r.status === 401) { location.href = '/mobile/'; return; }
      if (!r.ok) throw Error(j.error || 'No se pudo cargar tu información.');
      $('cargando').hidden = true;
      if (j.hoy) { mostrarHecho(j.hoy); return; }
      modoRechazo = j.rechazo && j.rechazo.hoy ? String(j.rechazo.parte || 'TODO').toUpperCase() : 'TODO';
      if (!['TODO', 'PERSONA', 'VEHICULO'].includes(modoRechazo)) modoRechazo = 'TODO';
      const p = j.personal;
      $('asis-nombre').textContent = p.nombre;
      $('asis-doc').textContent = 'Documento ' + p.documento + (p.cargo ? ' · ' + p.cargo : '');
      $('asis-datos').replaceChildren(dato('Proyecto', p.proyecto), dato('Departamento', p.departamento), dato('Supervisor', p.supervisor), dato('Celular', p.celular));
      const sel = $('asis-junior');
      const grupos = [['Junior', j.juniors.filter(x => x.junior)], ['Técnicos del proyecto', j.juniors.filter(x => !x.junior)]];
      for (const [titulo, lista] of grupos) {
        if (!lista.length) continue;
        const g = document.createElement('optgroup'); g.label = titulo;
        lista.forEach(x => g.append(new Option(x.nombre + (x.cargo ? ' · ' + x.cargo : ''), x.id)));
        sel.append(g);
      }
      opciones();
      $('asis-form-vista').hidden = false;
    } catch (e) { $('cargando').textContent = e.message; }
  }

  function pedirUbicacion() {
    if (prueba) return;
    ubicacion = null;
    if (!navigator.geolocation) { gps('Tu celular no permite obtener la ubicación.', 'mal'); return; }
    gps('Obteniendo tu ubicación…');
    navigator.geolocation.getCurrentPosition(p => {
      ubicacion = {latitud: p.coords.latitude, longitud: p.coords.longitude, precision: p.coords.accuracy};
      gps('Ubicación: ' + ubicacion.latitud.toFixed(6) + ', ' + ubicacion.longitud.toFixed(6) + ' · ±' + Math.round(ubicacion.precision) + ' m', 'ok');
    }, () => gps('No se obtuvo tu ubicación. Activa el GPS, da permiso de ubicación y vuelve a tomar la foto.', 'mal'),
    {enableHighAccuracy: true, timeout: 20000, maximumAge: 0});
  }

  // Cámara dentro de Nucleus: no hay galería ni archivos; las fotos solo salen de este visor.
  function restaurarSlot(clave) {
    const ui = FOTO[clave];
    if (!ui) return;
    const hay = !!fotos[clave];
    $(ui.abrir).hidden = hay;
    $(ui.previa).hidden = !hay;
    $(ui.repetir).hidden = !hay;
  }
  function apagarCamara(restaurar = true) {
    if (flujo) flujo.getTracks().forEach(t => t.stop());
    flujo = null; $('asis-camara').hidden = true;
    if (restaurar && objetivo) restaurarSlot(objetivo);
  }
  async function abrirCamara(clave) {
    error(''); apagarCamara();
    objetivo = clave;
    const ui = FOTO[clave];
    if (!navigator.mediaDevices?.getUserMedia) { restaurarSlot(clave); return error('Tu navegador no permite usar la cámara. Abre Nucleus en Chrome o Safari.'); }
    try {
      flujo = await navigator.mediaDevices.getUserMedia({video: {facingMode: frontal ? 'user' : {ideal: 'environment'}, width: {ideal: 1920}, height: {ideal: 1080}}, audio: false});
    } catch (_) { restaurarSlot(clave); return error('Nucleus no tiene permiso para usar la cámara. Actívalo en los permisos del navegador y vuelve a intentar.'); }
    $('asis-video').srcObject = flujo;
    $('asis-camara').hidden = false;
    $(ui.abrir).hidden = true; $(ui.previa).hidden = true; $(ui.repetir).hidden = true;
    $('asis-camara').scrollIntoView({block: 'center', behavior: 'smooth'});
    pedirUbicacion();
  }
  for (const [clave, ui] of Object.entries(FOTO)) {
    $(ui.abrir).addEventListener('click', () => abrirCamara(clave));
    $(ui.repetir).addEventListener('click', () => { fotos[clave] = null; abrirCamara(clave); });
  }
  $('asis-girar').addEventListener('click', () => { frontal = !frontal; abrirCamara(objetivo); });
  // Guardar la tecla actual de la cámara para que al cambiar de foto no quede oculto el botón anterior.

  $('asis-disparar').addEventListener('click', () => {
    const v = $('asis-video');
    if (!v.videoWidth) return;
    const lienzo = document.createElement('canvas'); lienzo.width = v.videoWidth; lienzo.height = v.videoHeight;
    lienzo.getContext('2d').drawImage(v, 0, 0);
    lienzo.toBlob(b => {
      const clave = objetivo, ui = FOTO[clave];
      fotos[clave] = b;
      if (flujo) flujo.getTracks().forEach(t => t.stop());
      flujo = null; $('asis-camara').hidden = true;
      $(ui.previa).src = URL.createObjectURL(b); $(ui.previa).hidden = false; $(ui.repetir).hidden = false;
      pedirUbicacion();
      $(ui.previa).scrollIntoView({block: 'center', behavior: 'smooth'});
    }, 'image/jpeg', 0.9);
  });
  window.addEventListener('pagehide', () => apagarCamara(false));
  $('asis-placa').addEventListener('input', e => { e.target.value = e.target.value.toUpperCase(); });
  // A pie: no se pide placa ni fotos del vehículo. Solo: no se pide compañero.
  // Retoma parcial: si rechazaron solo la foto de la persona o solo las del vehículo, se pide solo eso.
  const elegido = nombre => document.querySelector('input[name="' + nombre + '"]:checked').value;
  function opciones() {
    const aPie = elegido('movilidad') === 'a_pie', solo = elegido('companero') === 'solo';
    const soloPersona = modoRechazo === 'PERSONA', soloVehiculo = modoRechazo === 'VEHICULO';
    $('asis-movilidad-caja').hidden = soloPersona || soloVehiculo;
    $('asis-companero-caja').hidden = soloPersona || soloVehiculo;
    $('asis-placa-caja').hidden = soloPersona || soloVehiculo || aPie;
    $('asis-vehiculo-caja').hidden = soloPersona || (!soloVehiculo && aPie);
    $('asis-junior-caja').hidden = soloPersona || soloVehiculo || solo;
    $('asis-persona-caja').hidden = soloVehiculo;
    $('asis-foto-ayuda').textContent = (soloPersona || aPie) ? 'tú en el lugar de trabajo' : 'tú en el lugar de trabajo, con la placa del vehículo visible';
    if ((aPie || soloPersona) && objetivo !== 'cuadrilla') { apagarCamara(); objetivo = 'cuadrilla'; }
  }
  document.querySelectorAll('input[name="movilidad"], input[name="companero"]').forEach(r => r.addEventListener('change', opciones));
  opciones();

  $('asis-form').addEventListener('submit', async e => {
    e.preventDefault(); error('');
    const soloPersona = modoRechazo === 'PERSONA', soloVehiculo = modoRechazo === 'VEHICULO';
    const aPie = soloPersona || (!soloVehiculo && elegido('movilidad') === 'a_pie');
    const solo = soloVehiculo || soloPersona || elegido('companero') === 'solo';
    if (!soloPersona && !soloVehiculo) {
      if (!aPie && !$('asis-placa').value.trim()) return error('Escribe la placa del vehículo o marca que vas a pie.');
      if (elegido('companero') !== 'solo' && !$('asis-junior').value) return error('Elige a tu compañero o marca que trabajas solo.');
    }
    if (!soloVehiculo && !fotos.cuadrilla) return error(soloPersona ? 'Toma tu foto de asistencia.' : 'Toma la foto de la cuadrilla.');
    if (!soloPersona && !aPie) {
      if (!fotos.frontal) return error('Toma la foto frontal del vehículo donde se vea la placa.');
      if (!fotos.trasera) return error('Toma la foto trasera del vehículo donde se vea la placa.');
    }
    if (prueba) {
      $('asis-form-vista').hidden = true;
      $('asis-hecho-vista').hidden = false;
      $('asis-hecho-texto').textContent = 'Marcación de prueba completada.';
      $('asis-hecho-foto').src = soloVehiculo ? $('asis-frontal-previa').src : $('asis-previa').src;
      $('asis-hecho-titulo').focus();
      return;
    }
    if (!ubicacion) return error('Falta tu ubicación. Activa el GPS y vuelve a tomar la foto.');
    const boton = e.target.querySelector('button[type=submit]'); boton.disabled = true;
    try {
      const datos = new FormData();
      if (!soloPersona && !soloVehiculo) {
        datos.append('movilidad', aPie ? 'a_pie' : 'vehiculo'); datos.append('companero', solo ? 'solo' : 'con');
        if (!solo) datos.append('junior', $('asis-junior').value);
        if (!aPie) datos.append('placa', $('asis-placa').value.trim());
      }
      datos.append('latitud', ubicacion.latitud); datos.append('longitud', ubicacion.longitud); datos.append('precision', ubicacion.precision);
      if (!soloVehiculo) datos.append('foto', fotos.cuadrilla, 'asistencia.jpg');
      if (!soloPersona && !aPie) {
        datos.append('foto_vehiculo_frontal', fotos.frontal, 'vehiculo-frontal.jpg');
        datos.append('foto_vehiculo_trasera', fotos.trasera, 'vehiculo-trasera.jpg');
      }
      const r = await fetch('/mobile/asistencia', {method: 'POST', credentials: 'same-origin', headers: {'X-CSRF-Token': csrf}, body: datos});
      const j = await r.json().catch(() => ({}));
      if (!r.ok || !j.success) throw Error(j.error || 'No se pudo registrar tu asistencia.');
      mostrarHecho(j.registro);
    } catch (err) { error(err.message); } finally { boton.disabled = false; }
  });

  cargar();
})();
