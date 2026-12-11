// dni-scan.mjs — leer el DNI argentino sin tipearlo, en la mesa de admisión.
//
// El hospital ya trabaja así: "llegó el tipo y le escaneás el DNI, le ponés
// nuevo y te levanta el apellido" (reunión 2026-07-24). Los lectores que usan
// son de teclado: apoyás el documento y el aparato ESCRIBE el contenido del
// PDF417 en el campo que tenga el foco, terminando en Enter. Por eso acá no
// hay integración con ningún driver — alcanza con reconocer ese texto cuando
// aparece en un input y quedarse con el DNI.
//
// Este módulo es el dueño ÚNICO del parseo de ese texto: lo usa el lector de
// teclado (mesa) y también dni-barcode.mjs, que decodifica el mismo PDF417
// desde una FOTO con zxing-wasm cuando no hay lector (registro del paciente
// en su casa, o un teléfono en el mostrador). Una sola gramática del payload,
// dos formas de conseguirlo.
//
// Módulo ES canónico. Todos los consumidores importan su namespace; no
// publica un segundo contrato global.

// Fechas: el DNI nuevo trae DD/MM/AAAA; el lector escribe «-» en lugar de «/»
// cuando su teclado y el de Windows no coinciden (la tecla de la barra del
// teclado de EE.UU. es el guion del español); el DNI de tarjeta anterior trae
// «25 FEB 1970». También se acepta AAAA-MM-DD.
const DATE_RE = /^(\d{1,2})[\/\-.\s]+(\d{1,2})[\/\-.\s]+(\d{4})$/;
const ISO_RE = /^(\d{4})[\/\-.](\d{1,2})[\/\-.](\d{1,2})$/;
const TEXT_DATE_RE = /^(\d{1,2})[\s\-\/.]*(\p{L}{3,10})\.?[\s\-\/.]*(\d{4})$/u;
const MESES = { ene: 1, jan: 1, feb: 2, mar: 3, abr: 4, apr: 4, may: 5, jun: 6, jul: 7, ago: 8, aug: 8, sep: 9, set: 9, oct: 10, nov: 11, dic: 12, dec: 12 };
const clean = (s) => (s == null ? '' : String(s)).trim();
// Un campo viene a veces entre comillas ("PEREZ"): las comillas no son parte.
const unquote = (s) => clean(s).replace(/^"+|"+$/g, '').trim();
// La Ñ: un lector con otra distribución que la de Windows la escribe con la
// tecla de «;» («ñ») o «:» («Ñ») del teclado de EE.UU.; en un nombre ninguno de
// los dos puede ser otra cosa.
function repairName(s) { return clean(s).replace(/[;:]/g, 'Ñ').replace(/ñ/g, 'Ñ'); }
const cleanName = (s) => repairName(s).replace(/\s+/g, ' ').replace(/[\x00-\x1f\x7f]/g, '').trim().toUpperCase();

function ymd(y, mo, d) {
  const now = new Date().getFullYear();
  if (mo < 1 || mo > 12 || d < 1 || d > 31 || y < 1880 || y > now + 1) return null;
  return String(y) + '-' + String(mo).padStart(2, '0') + '-' + String(d).padStart(2, '0');
}

function toIso(s) {
  const t = unquote(s);
  let m = DATE_RE.exec(t);
  if (m) return ymd(Number(m[3]), Number(m[2]), Number(m[1]));
  m = ISO_RE.exec(t);
  if (m) return ymd(Number(m[1]), Number(m[2]), Number(m[3]));
  m = TEXT_DATE_RE.exec(t);
  if (m) {
    const mes = MESES[m[2].toLowerCase().normalize('NFD').replace(/[̀-ͯ]/g, '').slice(0, 3)];
    return mes ? ymd(Number(m[3]), mes, Number(m[1])) : null;
  }
  return null;
}
const isDate = (s) => toIso(s) !== null;
const yearOf = (s) => { const iso = toIso(s); return iso ? Number(iso.slice(0, 4)) : 0; };

function normSex(s) { const v = unquote(s).toUpperCase(); return (v === 'M' || v === 'F' || v === 'X') ? v : null; }

// Un lector de teclado escribe con la distribución del sistema, no la suya:
// con el teclado en español, las arrobas del documento salen como comillas, y
// el DNI de tarjeta (campos entre comillas) llega con tres seguidas. Los vacíos
// no cuentan: los campos se buscan por su forma.
function splitFields(text) {
  const t = text.replace(/[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]/g, '');
  if (t.indexOf('@') !== -1) return t.split('@').map(unquote).filter(Boolean);
  if (t.split('"').length >= 4) return t.split('"').map(clean).filter(Boolean);
  const alt = t.split(/[|\t\r\n]+/).map(clean).filter((x) => x.length);
  return alt.length > 1 ? alt : [t];
}

// Búsqueda por FORMA, no por posición (el orden de los campos cambia entre
// tandas y entre el DNI nuevo y el de tarjeta anterior): el DNI es el numérico
// de 7-8 dígitos, el trámite el de 9 o más, el sexo la M/F/X suelta que no es
// el ejemplar (la letra pegada después del DNI), y la fecha de nacimiento la
// más vieja.
export function parsePayload(raw) {
  const text = clean(raw);
  if (!text) return null;
  const p = splitFields(text);

  const dates = [], numerics = [];
  for (let j = 0; j < p.length; j++) {
    if (isDate(p[j])) dates.push(j);
    else if (/^\d{6,}$/.test(unquote(p[j]))) numerics.push(j);
  }
  let dniIdx = -1;
  for (let k = 0; k < numerics.length; k++) {
    const len = unquote(p[numerics[k]]).length;
    if (len >= 7 && len <= 8 && dniIdx === -1) dniIdx = numerics[k];
  }
  if (dniIdx === -1 && numerics.length) dniIdx = numerics[0];
  if (dniIdx === -1) return null;

  // el ejemplar (A, B, ...) va siempre justo después del DNI y a veces es M/F/X
  let ejemplarIdx = dniIdx + 1 < p.length && /^[A-Za-z]$/.test(unquote(p[dniIdx + 1])) ? dniIdx + 1 : -1;
  let sexIdx = -1;
  for (let i = 0; i < p.length; i++) { if (i !== ejemplarIdx && normSex(p[i])) { sexIdx = i; break; } }
  // un formato con el sexo pegado al DNI: sin otro campo de sexo, esa letra es el sexo
  if (sexIdx === -1 && ejemplarIdx !== -1 && normSex(p[ejemplarIdx])) { sexIdx = ejemplarIdx; ejemplarIdx = -1; }
  if (sexIdx === -1) return null;

  const names = [];
  for (let n = 0; n < p.length; n++) {
    if (n === sexIdx || n === ejemplarIdx) continue;
    const v = repairName(unquote(p[n]));
    if (v.length >= 2 && /\p{L}/u.test(v) && !/\d/.test(v) && !isDate(v)) names.push(v);
  }
  const byYear = dates.slice().sort((a, b) => yearOf(p[a]) - yearOf(p[b]));

  const dni = unquote(p[dniIdx]).replace(/\D/g, '');
  const sexo = normSex(p[sexIdx]);
  if (!sexo || !/^\d{6,9}$/.test(dni)) return null;

  return {
    dni,
    apellido: names[0] ? cleanName(names[0]) : '',
    nombres: names[1] ? cleanName(names[1]) : '',
    sexo,
    nacimiento: byYear.length ? toIso(p[byYear[0]]) : null
  };
}

// El documento trae los nombres en MAYÚSCULAS; en pantalla y en la ficha van
// como se escribe un nombre.
export function nombreLegible(s) {
  return clean(s).toLowerCase().replace(/(^|[\s'-])([a-záéíóúüñ])/g,
    (m, sep, c) => sep + c.toUpperCase());
}

// ¿Lo que apareció en el input lo escribió un lector, o una persona? El payload
// del DNI trae varios campos separados por "@" y es largo; nadie tipea eso. Se
// pregunta ANTES de parsear para no tratar como escaneo un apellido con arroba.
export function pareceBarcode(text) {
  const t = clean(text);
  if (t.length < 20) return false;
  return t.split('@').length >= 4 || /\d{7,8}/.test(t) && t.split(/[|\t"]/).filter(Boolean).length >= 4;
}

// Un lector escribe el documento tecla por tecla, de corrido, y casi siempre
// cierra con Enter. Mientras sigue escribiendo el texto ya "parece" un
// documento pero está incompleto: se espera a que termine (Enter, o una pausa)
// antes de leerlo. Cortarlo antes daba un DNI trunco y ninguna fecha.
const RAFAGA_MS = 150;
const PAUSA_MS = 200;
const reloj = (opts) => ({
  ahora: (opts && opts.ahora) || (() => Date.now()),
  esperar: (opts && opts.esperar) || ((fn, ms) => setTimeout(fn, ms)),
  cancelar: (opts && opts.cancelar) || ((id) => clearTimeout(id)),
});

// Engancha un input al lector de teclado. Cuando el texto que entra es un
// payload de DNI completo, lo parsea, LIMPIA el input (el operador no tiene
// por qué ver el chorizo del código) y avisa. Devuelve la función para
// desengancharlo.
//
// `onDni(patient)` recibe {dni, apellido, nombres, sexo, nacimiento}.
export function escucharLector(input, onDni, opts) {
  if (!input) return function () {};
  const r = reloj(opts);
  let pendiente = null;
  const leer = function () {
    if (pendiente != null) { r.cancelar(pendiente); pendiente = null; }
    const v = input.value;
    if (!pareceBarcode(v)) return false;
    const patient = parsePayload(v);
    if (!patient) return false;
    input.value = patient.dni;
    onDni(patient);
    return true;
  };
  const onInput = function () {
    if (pendiente != null) { r.cancelar(pendiente); pendiente = null; }
    if (pareceBarcode(input.value)) pendiente = r.esperar(leer, PAUSA_MS);
  };
  // El Enter del lector cierra el documento: no es el Enter de quien eligió
  // una sugerencia, así que no sigue viaje.
  const onKeydown = function (e) {
    if (!e || e.key !== 'Enter' || !leer()) return;
    if (e.preventDefault) e.preventDefault();
    if (e.stopImmediatePropagation) e.stopImmediatePropagation();
  };
  input.addEventListener('input', onInput);
  input.addEventListener('keydown', onKeydown, true);
  return function () {
    if (pendiente != null) { r.cancelar(pendiente); pendiente = null; }
    input.removeEventListener('input', onInput);
    input.removeEventListener('keydown', onKeydown, true);
  };
}

// El mismo lector, en un formulario entero: el documento se lee con el foco en
// cualquier campo. Un lector escribe decenas de teclas seguidas y cierra con
// Enter; una persona no. Se junta lo tecleado de corrido y, si resulta ser un
// documento, el campo que tenía el foco recupera el valor que tenía antes y
// `onDni(patient)` recibe los datos. Devuelve la función para desengancharlo.
export function escucharLectorEnFormulario(root, onDni, opts) {
  if (!root) return function () {};
  const r = reloj(opts);
  let buffer = '', ultima = 0, campo = null, previo = '', pendiente = null;
  const soltar = function () {
    if (pendiente != null) { r.cancelar(pendiente); pendiente = null; }
    buffer = ''; campo = null; previo = '';
  };
  const leer = function () {
    const patient = pareceBarcode(buffer) ? parsePayload(buffer) : null;
    const destino = campo, valor = previo;
    soltar();
    if (!patient) return false;
    if (destino && 'value' in destino) destino.value = valor;
    onDni(patient);
    return true;
  };
  const handler = function (e) {
    const key = e && e.key;
    if (typeof key !== 'string') return;
    const t = r.ahora();
    if (buffer && t - ultima > RAFAGA_MS) soltar();
    if (key === 'Enter') {
      // El Enter que cierra el documento no sigue viaje: ni el Enter del campo
      // que tenía el foco (elegir sugerencia, enviar) ni un botón lo ven.
      if (leer()) {
        if (e.preventDefault) e.preventDefault();
        if (e.stopPropagation) e.stopPropagation();
      }
      return;
    }
    if (key.length !== 1) return;
    // Los nombres traen espacios: con el foco en un botón o una casilla, el
    // espacio de la ráfaga lo accionaría. Se frena sólo cuando lo tipeado ya
    // lleva dos separadores del documento (@ o comillas): una persona que
    // escribe un nombre con espacios no pasa por ahí.
    if (key === ' ' && buffer.split(/[@"]/).length >= 3 && e.preventDefault) e.preventDefault();
    if (!buffer) {
      campo = e.target || null;
      // keydown llega antes de que la tecla entre al campo: ese es su valor previo
      previo = campo && 'value' in campo ? String(campo.value == null ? '' : campo.value) : '';
    }
    buffer += key;
    ultima = t;
    // un lector configurado sin Enter final: la pausa cierra el documento
    if (pendiente != null) r.cancelar(pendiente);
    pendiente = r.esperar(leer, PAUSA_MS);
  };
  root.addEventListener('keydown', handler, true);
  return function () { soltar(); root.removeEventListener('keydown', handler, true); };
}

// ---- los dos botones de la mesa: «Escanear DNI» y «Foto del DNI» ------------
// Un solo control para todas las pantallas donde la mesa carga a una persona
// («Crear turno», «Pacientes › Nuevo paciente»). La pistola no necesita botón
// (escucharLectorEnFormulario); «Escanear DNI» abre la cámara para el código del
// dorso y «Foto del DNI» acepta el frente, el dorso o los dos. Cada imagen se
// intenta primero como código de barras (en el navegador, sin red); si no hay
// código, el frente lo lee el servidor (la foto no se guarda). Lo que sale de
// varias fotos se junta: el código manda, y sólo se llenan los campos leídos.
var CAMPOS_DNI = ['dni', 'apellido', 'nombres', 'sexo', 'nacimiento'];

export function juntarLeido(base, nuevo, nuevoManda) {
  var out = {};
  // otro documento no se mezcla con el anterior: una foto de otra persona empieza de cero
  var dA = base && String(base.dni || '').replace(/\D/g, ''), dB = nuevo && String(nuevo.dni || '').replace(/\D/g, '');
  if (dA && dB && dA !== dB) base = null;
  CAMPOS_DNI.forEach(function (k) {
    var a = base && base[k], b = nuevo && nuevo[k];
    out[k] = nuevoManda ? (b || a || '') : (a || b || '');
  });
  return out;
}

var CSS_BOTONES = [
  '.dni-btns{display:flex;flex-wrap:wrap;gap:8px;margin-top:10px;}',
  '.dni-btn{display:inline-flex;align-items:center;gap:8px;min-height:44px;padding:0 14px;font:inherit;font-size:var(--fs-body);color:var(--text);background:var(--surface,#fff);border:1px solid var(--border,var(--line));border-radius:10px;cursor:pointer;}',
  '.dni-btn:hover{border-color:var(--hover-bd);background:var(--hover-bg);}',
  '.dni-btn-ico{width:20px;height:20px;flex:none;background:currentColor;-webkit-mask:var(--ico) center/contain no-repeat;mask:var(--ico) center/contain no-repeat;}',
  '.dni-msg{margin:6px 0 0;font-size:var(--fs-body);color:var(--hint-ink);}',
].join('');

function estilosBotones(d) {
  if (!d || !d.head || !d.createElement || (d.getElementById && d.getElementById('dni-btns-css'))) return;
  var st = d.createElement('style');
  st.id = 'dni-btns-css';
  st.textContent = CSS_BOTONES;
  d.head.appendChild(st);
}

/** HTML de los dos botones, los dos selectores de archivo y la línea de aviso.
 *  prefix → ids `<prefix>-scan`, `<prefix>-foto`, `<prefix>-scan-file`, `<prefix>-foto-file`, `<prefix>-scan-msg`.
 *  t(key, español) devuelve el texto en el idioma activo. */
export function botonesDniHtml(prefix, t) {
  var ico = function (n) { return '<span class="dni-btn-ico" style="--ico:url(/static/icons/' + n + '-sf-regular.svg)" aria-hidden="true"></span>'; };
  return '<div class="dni-btns">'
    + '<button type="button" class="dni-btn" id="' + prefix + '-scan">' + ico('barcode') + t('admin.queue.create_appt.escanear_dni_btn', 'Escanear DNI') + '</button>'
    + '<button type="button" class="dni-btn" id="' + prefix + '-foto">' + ico('camera') + t('admin.queue.create_appt.foto_dni_btn', 'Foto del DNI') + '</button></div>'
    + '<input type="file" id="' + prefix + '-scan-file" accept="image/*" capture="environment" hidden>'
    + '<input type="file" id="' + prefix + '-foto-file" accept="image/*" multiple hidden>'
    + '<p class="dni-msg" id="' + prefix + '-scan-msg" hidden></p>';
}

/** Escribe en la línea de aviso de los botones. */
export function avisoDni(root, prefix, txt) {
  var e = root && root.querySelector && root.querySelector('#' + prefix + '-scan-msg');
  if (!e) return;
  e.textContent = txt || '';
  e.hidden = !txt;
}

// reduce la foto del teléfono: 1600 px de lado largo alcanzan para leer el frente
function imagenParaLeer(file) {
  return new Promise(function (resolve, reject) {
    var url = URL.createObjectURL(file), img = new Image();
    img.onload = function () {
      var k = Math.min(1, 1600 / Math.max(img.width, img.height));
      var c = document.createElement('canvas');
      c.width = Math.round(img.width * k); c.height = Math.round(img.height * k);
      c.getContext('2d').drawImage(img, 0, 0, c.width, c.height);
      URL.revokeObjectURL(url);
      resolve(c.toDataURL('image/jpeg', 0.85));
    };
    img.onerror = function () { URL.revokeObjectURL(url); reject(new Error('imagen')); };
    img.src = url;
  });
}

/* La lectura de la foto como trabajo en segundo plano (el dueño, 2026-11-30: lo pesado nunca en el
   proceso web). Donde el servidor la deja al worker, la subida contesta {estado: "leyendo", lectura};
   se pregunta GET `<url>/<lectura>` cada LECTURA_CADA_MS hasta LECTURA_TOPE_MS y después se sigue
   como con el lector caído (el formulario a mano, nunca un error distinto). Mismo plazo que la orden. */
var LECTURA_CADA_MS = 2000, LECTURA_TOPE_MS = 60000;

/** `r` = {ok, j} de la subida; devuelve {ok, j} con lo leído (o el lector no disponible). */
export function esperarLecturaDni(r, url) {
  var j = (r && r.j) || {};
  if (!(r && r.ok && j.estado === 'leyendo' && j.lectura)) return Promise.resolve(r);
  var hasta = Date.now() + LECTURA_TOPE_MS;
  var sinLector = { ok: true, j: { ok: false, motivo: 'ia_no_disponible' } };
  function vuelta() {
    if (Date.now() >= hasta) return Promise.resolve(sinLector);
    return new Promise(function (ok) { setTimeout(ok, LECTURA_CADA_MS); }).then(function () {
      return fetch(url + '/' + encodeURIComponent(j.lectura), { credentials: 'same-origin', headers: { 'Accept': 'application/json' } });
    }).then(function (res) {
      return res.json().catch(function () { return {}; }).then(function (b) { return { ok: res.ok, j: b }; });
    }).then(function (p) {
      if (p.ok && p.j && p.j.estado === 'listo') return p;
      if (p.ok && p.j && p.j.estado === 'leyendo') return vuelta();
      return sinLector;
    }, function () { return sinLector; });
  }
  return vuelta();
}

/** Ata los botones de `botonesDniHtml` dentro de `root`.
 *  o: { prefix, t(key, español), barcode() → Promise<módulo dni-barcode>,
 *       post(dataUrl) → Promise<{ok, j}> (lectura del frente en el servidor; si contesta
 *       «leyendo», se espera en GET /api/admin/dni-photo/<lectura>),
 *       onRead(paciente, {foto: true}) → lo leído, listo para usar,
 *       estado: objeto {acum} opcional que sobrevive al redibujo }.
 *  Devuelve { reset() } (olvida lo leído de fotos anteriores). */
export function cablearBotonesDni(root, o) {
  var p = o.prefix, t = o.t;
  var q = function (s) { return root.querySelector('#' + p + '-' + s); };
  var scan = q('scan'), foto = q('foto'), scanFile = q('scan-file'), fotoFile = q('foto-file');
  // lo leído de las fotos vive en `o.estado` (la pantalla puede redibujar los botones entre fotos)
  var st = o.estado || { acum: null };
  var ctl = { reset: function () { st.acum = null; } };
  if (!scan || !foto || !scanFile || !fotoFile) return ctl;
  estilosBotones(root.ownerDocument || (typeof document !== 'undefined' ? document : null));
  // en el escritorio no hay cámara trasera: el selector de archivos acepta varias fotos
  var tactil = typeof window !== 'undefined' && window.matchMedia && window.matchMedia('(pointer:coarse)').matches;
  if (!tactil) scanFile.removeAttribute('capture'); else fotoFile.setAttribute('capture', 'environment');

  function leerUna(file) {
    return Promise.resolve(o.barcode()).then(function (mod) { return mod.readDni(file); })
      .catch(function () { return null; }).then(function (codigo) {
        if (codigo) return { leido: codigo, codigo: true, sinIA: false };
        return imagenParaLeer(file).then(o.post).then(function (r) {
          return esperarLecturaDni(r, '/api/admin/dni-photo');
        }).then(function (r) {
          var j = (r && r.j) || {};
          if (r && r.ok && j.ok && j.patient) return { leido: j.patient, codigo: false, sinIA: false };
          return { leido: null, codigo: false, sinIA: j.motivo === 'ia_no_disponible' };
        }).catch(function () { return { leido: null, codigo: false, sinIA: false }; });
      });
  }

  function leerFotos(files) {
    avisoDni(root, p, t('admin.queue.create_appt.leyendo_documento', 'Leyendo el documento…'));
    var sinIA = false, alguna = false, cadena = Promise.resolve();
    Array.prototype.slice.call(files).forEach(function (f) {
      cadena = cadena.then(function () {
        return leerUna(f).then(function (r) {
          sinIA = sinIA || r.sinIA;
          if (!r.leido) return;
          alguna = true;
          st.acum = juntarLeido(st.acum, r.leido, r.codigo);
        });
      });
    });
    return cadena.then(function () {
      if (!alguna) {
        avisoDni(root, p, sinIA
          ? t('admin.queue.create_appt.frente_no_disponible', 'El frente no se puede leer acá. Sacá la foto del dorso (código de barras) o escribí el dato.')
          : t('admin.queue.create_appt.dni_no_leido_codigo', 'No se pudo leer el código del DNI. Probá de nuevo o escribí el dato.'));
        return;
      }
      return o.onRead(st.acum, { foto: true });
    });
  }

  var alLeer = function (inp) {
    return function () {
      var fs = inp.files;
      if (!fs || !fs.length) return;
      leerFotos(fs).catch(function () {
        avisoDni(root, p, t('admin.queue.create_appt.dni_no_leido_documento', 'No se pudo leer el documento. Escribí el dato.'));
      }).then(function () { inp.value = ''; });
    };
  };
  scan.addEventListener('click', function () { scanFile.click(); });
  foto.addEventListener('click', function () { fotoFile.click(); });
  scanFile.addEventListener('change', alLeer(scanFile));
  fotoFile.addEventListener('change', alLeer(fotoFile));
  return ctl;
}
