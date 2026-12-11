/* modules/turnos/service.mjs — página de servicio de Pinamar Turnos.
   Canonical ES module owned by modules/turnos. One named idempotent boot().
   No window.WzUpload, no classic twin. Direct native upload imports.
   Para servicios `solicitud_con_orden` (y `solicitud`, sin orden — arranca en
   "Elegí un turno") arma un WIZARD por pasos (wizard-design,
   2026-07-10: cada paso REEMPLAZA al anterior y muestra sólo el contexto del
   proceso + lo que ese paso necesita; nada de filas vacías ni referencia).
   Antes del primer paint, el servidor elimina del contador los pasos ya
   resueltos por la URL o la sesión. El orden completo posible es:
     1) Tu orden   — subís la orden (foto, archivo o pegada con Ctrl/⌘V); la
                     analizamos (Gemini Flash vía POST /api/analyze-order).
                     ¿Parece una orden válida — o el análisis no está disponible
                     (cuota/red)? → pasamos DERECHO al paso siguiente, sin
                     pantalla intermedia (una persona la revisa igual). ¿NO
                     parece una orden? → pantalla de duda: mensaje + preview +
                     3 acciones (subir otra con el MISMO control / "estoy
                     seguro" / "no tengo la orden").
     2) Cuándo     — turnos online reales si hay agenda, si no franja preferida.
     3) Tu cuenta  — GET /api/account/me: logueado salta; si no, native Account.
     4) Confirmá   — resumen + gate por edad → POST /api/requests.
   Fechas en formato amigable (dates.mjs): "Hoy, 14:40" / "Mañana, miércoles 11,
   14:40" / "Martes 14 de julio, 14:40". Para el resto de los modos (walkin /
   walkin_con_orden) sólo muestra, si hace falta, el aviso por edad. Estático:
   sin datos por página más allá del <script id="svc-data">.
   El control de subida (wz-upload.mjs) llega en opts.upload: lo importa el
   arranque de la página por su URL con huella. Un import relativo desde la
   URL con huella de este archivo pediría el wz-upload.mjs sin huella, que una
   puesta en marcha cambia debajo de una página vieja (2026-11-18). */

var booted = false;
var pendingUploadFile = null;
export function boot(opts) {
  if (booted) return;
  booted = true;
  opts = opts || {};
  if (!opts.upload || !opts.logic) {
    // Una página vieja (de antes del 2026-11-18) llega a este archivo por el
    // alias sin huella y no entrega el control de subida (ni la lógica pura,
    // service-logic.mjs): se piden como los pedía el import relativo de
    // entonces, y si tampoco llegan, la línea.
    booted = false;
    return Promise.all([
      opts.upload || import("/static/modules/turnos/wz-upload.mjs"),
      opts.logic || import("/static/modules/turnos/service-logic.mjs"),
    ]).then(function (m) {
      return boot(Object.assign({}, opts, { upload: m[0], logic: m[1] }));
    }, loadFailed);
  }
  // La lógica pura (sin DOM) vive en service-logic.mjs y se prueba con node.
  var L = opts.logic;
  var Upload = opts.upload;
  var uploadCss = Upload.css, zoneHtml = Upload.zoneHtml, wireUploadControl = Upload.wire,
    adoptPaintedInput = Upload.adoptPaintedInput, fileToOrden = Upload.fileToOrden,
    analyzeHeaders = Upload.analyzeHeaders;
  // El arranque de la página pide una vez más, un segundo después, un módulo
  // que no llegó (site_listing._TURNOS_BOOT_JS); sin él, un import() simple.
  var importUrl = typeof opts.importUrl === "function" ? opts.importUrl : function (u) { return import(u); };
  // La línea única de «no cargó» con «Recargar la página», del arranque. Sin
  // él (una página vieja que llega a este archivo por el alias sin huella,
  // static_fingerprint._LEGACY_ASSET_ALIASES): la línea de antes, nunca el
  // esqueleto vacío.
  function loadFailed(error) {
    pendingUploadFile = null;
    if (typeof opts.loadFailed === "function") return opts.loadFailed(error);
    if (typeof opts.uploadUnavailable === "function") opts.uploadUnavailable();
    if (typeof console !== "undefined" && console.error) console.error("[turnos] module load:", error);
    var h = document.getElementById("svc-form-host") || document.getElementById("svc-gate-host");
    if (h) h.innerHTML = '<div class="sec"><p class="svc-alert" role="alert">' +
      // no esc(): this runs before the logic module is there (L unset), and the text holds no markup
      String(T("upload.result.load_error", null, "No pudimos cargar esta pantalla. Recargá para intentar de nuevo.")).replace(/[&<>"]/g, function (c) {
        return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c];
      }) + "</p></div>";
  }
  pendingUploadFile = (opts && opts.pendingFile) || null;
  function takePendingUploadFile() {
    var queued = typeof opts.takePendingFile === "function"
      ? opts.takePendingFile()
      : pendingUploadFile;
    pendingUploadFile = null;
    return queued;
  }
  function uploadUnavailable() {
    pendingUploadFile = null;
    if (typeof opts.uploadUnavailable === "function") opts.uploadUnavailable();
  }
  var I18n = null;
    var i18nReady = (typeof window !== "undefined" && window.SANA_STATIC && window.SANA_STATIC["platform/i18n.mjs"])
      ? importUrl(window.SANA_STATIC["platform/i18n.mjs"], "platform/i18n.mjs").then(function (m) { I18n = m; return m; })
      : Promise.resolve(null);
    function T(key, vars, fallback) {
    return I18n ? I18n.t(key, vars, fallback) : (fallback || key);
  }
  // Number agreement through i18n.mjs tn() — «1 día más», never «1 días más».
  function Tn(key, n, vars, one, other) {
    if (I18n && I18n.tn) return I18n.tn(key, n, vars, one, other);
    var all = Object.assign({ n: n }, vars), text = Number(n) === 1 ? one : other;
    return Object.keys(all).reduce(function (s, k) { return s.split("{" + k + "}").join(String(all[k])); }, text);
  }
  var $ = function (s, r) { return (r || document).querySelector(s); };
  function esc(s) { return L.esc(s); }

  var raw = $("#svc-data");
  if (!raw) { uploadUnavailable(); return; }
  var data = {};
  try { data = JSON.parse(raw.textContent); } catch (e) { uploadUnavailable(); return; }
  var servicio = data.servicio || {};
  // The chat opened on this page answers for this page's service, and knows
  // the request just made here: the widget posts both with each message
  // (chat-widget.mjs cuerpoDelMensaje, usability round 39, D1).
  function paginaDelChat(solicitudId) {
    var raiz = document.documentElement;
    if (!raiz) return;
    if (servicio.id) raiz.setAttribute("data-chat-servicio", String(servicio.id));
    if (solicitudId) raiz.setAttribute("data-chat-solicitud", String(solicitudId));
    else if (solicitudId === null) raiz.removeAttribute("data-chat-solicitud");
  }
  paginaDelChat();
  // How the steps name the service: a group's sub-type by the sub-type alone
  // (the server resolves it against the page's center list). After
  // setServicioCentro moves to another center's service, whose list may
  // shorten it differently, the full name is the safe one.
  function servicioNombre() {
    return (data.servicio_corto && servicio.id === (data.servicio || {}).id
      ? data.servicio_corto : servicio.nombre) || "";
  }
  // Portrait of each doctor the schedule names (medico_id → inline style), for
  // the turn card: the booking reads as an appointment WITH that person
  // (product owner, 2026-11-19). Seeded from the doctor a ?slot=&medico= link
  // names, filled from every /api/service-slots block; no portrait, no entry.
  var MEDICO_FOTO = {};
  if (data.medico && data.medico.id && data.medico.avatar) MEDICO_FOTO[data.medico.id] = data.medico.avatar;
  // Who sees patients in a service whose grid names nobody (server
  // `profesionales`): Confirmá offers the choice for a time that came in a
  // ?slot= link too, not only the grid (usability study 2026-11-28, J118).
  var PROFESIONALES = [];
  // The one person who sees patients in the service (server
  // `profesional_unico`): a time from the unnamed grid is theirs (round 10 J8).
  var UNICO = null;
  function conocerFotos(d) {
    // a grid of another service or center that offers no choice clears the
    // previous list (code review of round 20)
    if (d && Array.isArray(d.profesionales)) PROFESIONALES = d.profesionales;
    else if (d && d.medicos) PROFESIONALES = [];
    // every grid answer says it again: a grid that names nobody clears it
    if (d && d.medicos) UNICO = d.profesional_unico && d.profesional_unico.id ? d.profesional_unico : null;
    ((d && d.medicos) || []).forEach(function (m) {
      if (m && m.medico_id && m.avatar) MEDICO_FOTO[m.medico_id] = m.avatar;
    });
  }
  // The tab says what the H1 says: «Turno con <médico> · <servicio> | marca»
  // once a doctor is chosen, the server's «Sacar turno · …» otherwise.
  var TAB_TAIL = data.tab_tail || "";
  // Anonymous step counter (platform/analytics.mjs, only when the installation turns the stream on): the
  // step name and the public service slug, nothing the patient typed. Never throws.
  function evStep(name) {
    try { (window.__hrq = window.__hrq || []).push({ t: "step", step: name, service: servicio.id || "" }); } catch (e) { /* statistics never break the wizard */ }
  }
  var centro = data.centro || {};
  var centroNombre = centro.name || "";
  // "password" | "renaper" | "portal" (patient_web/site_*.py lo escribe
  // server-side): una sesión del portal no se cambia con nuestro logout.
  var AUTH_MODE = data.auth_mode || "password";
  // age.mjs (el ruteo por edad) es un módulo ES canónico servido con huella
  // (core/static_fingerprint.py, CLIENT_LOADED): un archivo servido no puede
  // conocer su URL vigente, así que el shell la publica como window.SANA_STATIC
  // y staticUrl() resuelve a través de ese mapa — fail-closed (null +
  // console.error, nunca una URL fallback hardcodeada), la misma forma que
  // islands.mjs's resolveUrl(). importStatic() rechaza ante una entrada ausente
  // exactamente igual que un import() que falló en cargar.
  function staticUrl(name) {
    var m = (typeof window !== "undefined") && window.SANA_STATIC;
    var u = m && m[name];
    if (!u && typeof console !== "undefined" && console.error) console.error("[static] " + name + " is not in window.SANA_STATIC (the shell must emit static_fingerprint.manifest_script())");
    return u || null;
  }
  function importStatic(name) {
    var u = staticUrl(name);
    return u ? importUrl(u, name) : Promise.reject(new Error("[static] " + name + " is not in window.SANA_STATIC"));
  }
  // UNA sola promesa de módulo de edad, arrancada con la evaluación de ESTE
  // script. Antes el UMD se cargaba con `defer` ANTES de service.js, así que
  // su API existía antes de cualquier arranque que dependiera de ella;
  // esa garantía la reproduce edadLista antes de arrancar cualquiera de los
  // dos boots (el wizard o el gate de los modos sin formulario). Si el
  // import falla — red, hash viejo, manifiesto ausente — Edad queda null y
  // todo el ruteo por edad toma el camino fail-open de siempre: sin edad
  // conocida no se bloquea nada (gateHtml/renderGateOnly ya lo trataban así).
  var Edad = null;
  var edadLista = importStatic("platform/age.mjs").then(function (m) { Edad = m; })
    .catch(function () { /* fail-open: sin módulo no hay gate por edad */ });
  // La grilla mensual compartida (calendar-grid.mjs) es el segundo módulo ES
  // canónico que este wizard resuelve por manifiesto — el UMD global que antes
  // llegaba con `defer` se retiró. Misma forma que edadLista: la
  // promesa arranca con la evaluación de este script y el boot del formulario
  // espera ambas, así injectStyle/renderSlots ven el módulo tan seguro como lo
  // veían cuando el script defer corría antes. Si el import falla, Cal queda
  // null y "Otras fechas" simplemente no se ofrece — el wizard sigue (fail-open,
  // el mismo trato que ya le daba el guard del módulo anterior).
  var Cal = null;
  var calLista = importStatic("platform/calendar-grid.mjs").then(function (m) { Cal = m; })
    .catch(function () { /* fail-open: sin grilla no hay "Otras fechas" */ });
  var Dates = null;
  var datesLista = importStatic("platform/dates.mjs").then(function (m) { Dates = m; })
    .catch(function () { /* fail-open: el texto conserva su fallback */ });
  // Teléfonos, mails y nombres: el módulo canónico se resuelve por el mismo
  // manifiesto inmutable y antes de cualquier primer render.
  var Format = null;
  var formatLista = importStatic("platform/format.mjs").then(function (m) {
    Format = m;
  });
  var Prep = null;
  var prepLista = importStatic("platform/prep.mjs").then(function (m) {
    Prep = m;
  });
  // Account form is loaded lazily at mountAuth (after the chosen slot is
  // already painted), never at wizard boot — delaying the module must not
  // block slot picking. Cached so returning to auth does not re-import.
  var Account = null;
  var accountReady = null;
  function loadAccountForm() {
    if (!accountReady) {
      accountReady = importStatic("platform/account-form.mjs").then(function (m) {
        Account = m;
        return m;
      }, function (err) {
        accountReady = null;
        throw err;
      });
    }
    return accountReady;
  }
  // platform/dependents.mjs (personas a cargo) es el módulo canónico.
  // Se carga RECIÉN cuando el wizard tiene que decidir para quién es la
  // atención (afterCuenta / startOrdenConEdad / elegir-agregar): sin esa
  // decisión el turno sale directo y el módulo nunca viaja. Cacheado igual
  // que Account; si el import falla, cada paso muestra su recuperación
  // localizada (dependentsNoDisponibles) en vez de avanzar en silencio.
  var Dependents = null;
  var dependentsReady = null;
  function loadDependents() {
    if (!dependentsReady) {
      dependentsReady = importStatic("platform/dependents.mjs").then(function (m) {
        Dependents = m;
        return m;
      }, function (err) {
        dependentsReady = null;
        throw err;
      });
    }
    return dependentsReady;
  }
  // El widget de Turnstile (turnstile.mjs, canónico desde el cutover físico):
  // misma forma que los anteriores — una sola promesa por evaluación de ESTE
  // script y el boot del wizard la espera antes del primer wireUploadZone. Si
  // el import falla, TS queda null y el POST viaja sin token: el camino
  // fail-open que ya tomaba el script defer cuando no cargaba.
  var TS = null;
  var tsLista = importStatic("platform/turnstile.mjs").then(function (m) { TS = m; })
    .catch(function () { /* fail-open: sin widget no hay token */ });
  // THE card of a patient's appointment (platform/appointment-card.mjs, the
  // one «Mis turnos» draws): Confirmá shows the turno about to be asked for
  // with it, the receipt the turno just asked for. Its stylesheet goes in
  // once, with the wizard's. Without it the turno is said in one line.
  var Cards = null;
  var cardLista = importStatic("platform/appointment-card.mjs").then(function (m) { Cards = m; })
    .catch(function () { /* fail-open: the turno in one line of text */ });

  var IDENT_KEY = "st_identity";
  function loadIdent() {
    try { return JSON.parse(localStorage.getItem(IDENT_KEY) || "null") || {}; } catch (e) { return {}; }
  }
  function saveIdent(o) {
    try {
      var cur = loadIdent();
      localStorage.setItem(IDENT_KEY, JSON.stringify(Object.assign(cur, o)));
    } catch (e) {}
  }

  var todosServicios = null; // para alternativas por edad
  var todosCentros = null;
  function fetchServicios() {
    if (todosServicios) return Promise.resolve(todosServicios);
    return fetch("/api/services").then(function (r) { return r.json(); })
      .then(function (j) { todosServicios = (j && j.servicios) || []; return todosServicios; })
      .catch(function () { todosServicios = []; return todosServicios; });
  }
  function fetchCentros() {
    if (todosCentros) return Promise.resolve(todosCentros);
    return fetch("/api/centers").then(function (r) { return r.json(); })
      .then(function (j) { todosCentros = (j && j.centros) || []; return todosCentros; })
      .catch(function () { todosCentros = []; return todosCentros; });
  }

  /* --- ruteo por edad: devuelve el HTML del aviso (o "") --- */
  function gateHtml(edadNum) {
    if (!Edad || edadNum == null) return "";
    var ap = Edad.aptoPorEdad(servicio, edadNum);
    if (ap.ok) return "";
    var alt = Edad.alternativaPorEdad(todosServicios || [], servicio, edadNum);
    var linkHtml = "";
    if (alt && alt.servicio) {
      var altLink = '<a class="stz-link" href="/service/' + esc(alt.servicio.id) + '">' + esc(alt.servicio.nombre) + "</a>";
      var altMotivo = esc(alt.motivo);
      linkHtml = ' ' + T("service.gate.suggestion", { link: altLink, motivo: altMotivo }, "Te puede servir {link} ({motivo}).");
    }
    return '<div class="gate"><b>' + T("service.gate.title", null, "No podés pedir este turno para esta persona.") + '</b> ' +
      '<span><b>' + esc(servicio.nombre) + "</b> " + esc(ap.motivo) + ".</span>" +
      linkHtml + '<span> ' + T("service.gate.note", null, "Si el turno es para una persona a tu cargo, agregala y elegila.") + '</span></div>';
  }

  /* ------------------------------------------------------------------ *
   *  ESTILOS DEL WIZARD (inyectados desde JS)                          *
   * ------------------------------------------------------------------ */
  var WZ_CSS_ID = "wz-style";
  function injectStyle() {
    if (document.getElementById(WZ_CSS_ID)) return;
    var css =
      (Cal ? Cal.css : "") +
      (Cards ? Cards.css : "") +
      uploadCss +
      /* contador de pasos numerado (1·2·3·4): el nombre del paso vive en el H1
         de la página (#svc-title); acá sólo el progreso — círculos + conectores
         (responsable del producto 2026-07-12: "un mejor contador uno-dos-tres", sin el rótulo). */
      ".wz-steps{margin:0 0 16px;}" +
      ".wz-stepper{display:flex;align-items:center;margin:0;padding:0;list-style:none;}" +
      ".wz-st{position:relative;display:flex;align-items:center;}" +
      ".wz-st:not(:first-child){margin-left:34px;}" +
      ".wz-st:not(:first-child):before{content:'';position:absolute;right:100%;top:50%;transform:translateY(-50%);width:34px;height:2px;background:var(--border);}" +
      ".wz-st:not(:first-child).on:before,.wz-st:not(:first-child).done:before{background:color-mix(in oklch,var(--accent) 55%,var(--border));}" +
      ".wz-st-n{box-sizing:border-box;flex:none;width:31px;height:31px;border-radius:50%;display:flex;align-items:center;justify-content:center;" +
        "background:var(--panel);border:2px solid var(--border);color:var(--text-3);font:700 var(--fs-body) var(--font);" +
        "transition:background .15s,border-color .15s,color .15s;}" +
      ".wz-st-n svg{width:15px;height:15px;}" +
      ".wz-st.done .wz-st-n{background:color-mix(in oklch,var(--accent) 55%,var(--border));border-color:transparent;color:#fff;}" +
      ".wz-st.on .wz-st-n{background:var(--accent);border-color:var(--accent);color:#fff;}" +
      /* la CSS de la zona de subida vive en wz-upload.js (control compartido) */
      /* pantalla de duda: mensaje + preview (al costado en desktop, grande — hay
         que poder LEER el documento para decidir) + acciones */
      /* La columna de 300px es PARA la foto: sin foto (un PDF no la tiene) el
         grid igual se la reservaba y el contenido quedaba en 284px, apretado
         contra el borde izquierdo (responsable del producto, 2026-07-27). Mismo idioma que
         .wz-card--photo en Confirmá: la variante de dos columnas se pide. */
      "@media(min-width:640px){.wz-err--foto{grid-template-columns:minmax(0,1fr) 300px;align-items:start;}" +
        ".wz-err--foto .wz-err-img-btn{grid-column:2;grid-row:1/span 2;}.wz-err--foto .wz-err-img{max-height:520px;}" +
        ".wz-err--foto .wz-warn,.wz-err--foto .wz-err-act{grid-column:1;}}" +
      /* --- texto-link secundario "no tengo la orden" --- */
      ".wz-altcard{display:inline-block;margin-top:18px;cursor:pointer;}" +
      ".wz-altcard-txt{display:inline;}" +
      ".wz-altcard-t{font-size:var(--fs-body);color:inherit;}" +
      ".wz-altcard-s{display:none;}" +
      ".wz-altcard svg{display:none;}" +
      /* --- the computer's code for the phone (order_pairing.py); the same
         rules as site_shell's first paint, which paints the block empty so the
         link below does not jump when the code arrives --- */
      ".wz-pair{display:none;}" +
      "@media(hover:hover) and (pointer:fine){.wz-pair{display:grid;grid-template-columns:148px minmax(0,1fr);gap:20px;align-items:center;margin-top:24px;}}" +
      "@media(hover:hover) and (pointer:fine) and (max-width:559px){.wz-pair{grid-template-columns:minmax(0,1fr);}}" +
      ".wz-pair-qr{width:148px;height:148px;box-sizing:border-box;padding:4px;background:#fff;border:1px solid var(--border);border-radius:11px;}" +
      ".wz-pair-qr svg{display:block;width:100%;height:100%;}" +
      ".wz-pair-txt p{margin:0 0 8px;font-size:var(--fs-body);line-height:1.5;color:var(--text);text-wrap:pretty;}" +
      ".wz-pair-txt p:last-child{margin-bottom:0;}" +
      ".wz-pair-url{min-height:1.5em;}" +
      ".wz-pair-link{overflow-wrap:anywhere;}" +
      ".wz-pair-end{margin:0;font-size:var(--fs-block);line-height:1.5;color:var(--text);text-wrap:pretty;}" +
      /* --- explicador \"cómo conseguir la orden\" --- */
      ".wz-h2{margin:6px 0 0;font-size:var(--fs-title);line-height:1.15;font-weight:700;letter-spacing:-.02em;color:var(--text);}" +
      ".wz-steplist{display:flex;flex-direction:column;gap:16px;margin:22px 0 4px;}" +
      ".wz-step{display:flex;gap:15px;align-items:flex-start;}" +
      ".wz-step-n{flex-shrink:0;width:38px;height:38px;border-radius:50%;background:var(--accent);color:#fff;" +
        "font-size:var(--fs-block);font-weight:700;display:flex;align-items:center;justify-content:center;}" +
      ".wz-step-t{padding-top:5px;font-size:var(--fs-block);line-height:1.45;color:var(--text);}" +
      /* --- entrevista previa (modules/intake/) en el éxito: con el médico
         habilitado es LA acción primaria del flujo — botón grande (carve-out
         de patient-flow-design regla 5; responsable del producto, 2026-08-01, reemplaza el link
         de texto de la fase 2). --- */
      ".wz-entrevista-lead{margin:18px 2px 0;font-size:var(--fs-body);line-height:1.5;color:var(--text);}" +
      /* --- tarjeta \"cómo prepararte\" (derivada de la orden) --- */
      /* Los paneles hermanos nunca se tocan: el contenedor reutilizable deja
         una separación constante, incluso si la orden trae varios estudios. */
      ".wz-panel-stack{display:flex;flex-direction:column;gap:10px;}" +
      ".wz-panel-stack>.wz-prep{margin:0;}" +
      /* The receipt's guides sit in a wrapper that lays them straight into the
         stack: its 10px gap only, and none for an empty one (round 51 review, R3). */
      "#wz-success-prep{display:contents;}" +
      "#wz-success-prep>.wz-prep{margin:0;}" +
      // «Qué llevar: Tu DNI y la orden médica» on a receipt with no guide (round 56, J7)
      "#wz-success-prep>.wz-bring{margin:0;font-size:var(--fs-body);line-height:1.45;color:var(--text);text-wrap:pretty;}" +
      "#wz-confirm-prep>.wz-prep{margin:18px 0 0;}" +
      ".wz-prep{background:var(--panel);border:1px solid var(--border);border-radius:14px;padding:16px 18px;margin:2px 0 16px;}" +
      ".wz-prep-h{font-size:var(--fs-block);font-weight:700;color:var(--text);margin:0 0 12px;letter-spacing:-.01em;}" +
      /* The body is the page's own `prep-*` markup (Prep.cuerpoHtml), styled
         once in the page CSS; in a card it gets its padding, not the page's
         column gap. */
      ".wz-prep .prep-resumen{font-size:var(--fs-body);margin:0 0 14px;}" +
      ".wz-prep .prep-cols{column-gap:28px;}" +
      /* The fasting note is a rule the patient acts on (usability round 1, J7): body ink and size. */
      ".wz-prep .prep-nota{font-size:var(--fs-body);color:var(--text);}" +
      ".wz-prep-line{font-size:var(--fs-body);line-height:1.5;color:var(--text);margin:0 0 7px;padding-left:17px;position:relative;}" +
      ".wz-prep-line:last-child{margin-bottom:0;}" +
      ".wz-prep-line:before{content:'';position:absolute;left:3px;top:9px;width:6px;height:6px;border-radius:50%;background:var(--accent);}" +
      ".wz-upbox{border:1.5px dashed var(--border-strong);border-radius:14px;padding:26px 20px;background:var(--bg);text-align:center;}" +
      ".wz-upbox .f-hint{margin-top:11px;}" +
      ".wz-card--slots{max-width:none;padding:22px 28px 24px;}" +
      ".wz-svc-hours,.wz-quienes{margin:0 0 12px;font-size:var(--fs-body);line-height:1.4;color:var(--text);}" +
      ".wz-limite-aviso{margin:0 0 12px;font-size:var(--fs-body);line-height:1.4;color:var(--text);}" +
      // A refusal of the hour the person picked is what they must read, not a hint: full text colour.
      ".wz-horario-aviso{color:var(--text);}" +
      ".wz-k{color:var(--text-2);white-space:normal;}" +
      ".wz-v{color:var(--text);word-break:break-word;}" +
      ".wz-actions{display:flex;flex-wrap:wrap;gap:10px;margin-top:16px;}" +
      ".wz-actions .stz-cta{padding:11px 18px;font-size:var(--fs-body);}" +
      ".stz-cta.ghost{background:transparent;color:var(--text-2);border:1px solid var(--border-strong);font-weight:400;}" +
      ".stz-cta.ghost:hover{background:var(--hover-bg);color:var(--hover-ink);filter:none;}" +
      /* --- paso Confirmá (mockup "Pinamar Turnos Confirmar Turno", 2026-07-28) ---
         El TURNO va arriba de todo, en su propia tarjeta verde: es lo que la
         persona viene a confirmar. Debajo, para quién es; después cómo la
         avisamos. La frase corrida de antes (servicio + centro + nombre + DNI
         en un párrafo) queda sólo dentro de esa tarjeta, repartida en las
         líneas que le corresponden. */
      ".wz-confirm-main{min-width:0;}" +
      /* Página blanca, un solo nivel de recuadros (responsable del producto, 2026-10-27: «tiene
         muchos marcos; una página blanca, una sola capa»). El paso no va en
         una tarjeta: el único recuadro es el del turno. Sin el margen de
         `.sec`, que con la tarjeta de fondo leía como borde y en blanco deja
         un hueco de 70px bajo los pasos. */
      "body.wz-pagina-blanca{background:var(--panel);}" +
      /* En el teléfono Confirmá no repite las migas: centro y servicio están
         en la tarjeta del turno justo debajo, y las dos líneas bajaban
         «Pedir el turno» del primer pantallazo de 390 x 844 (2026-11-10). */
      "@media(max-width:600px){body.wz-pagina-blanca .svc-crumb{display:none;}}" +
      // 20px under the title: at 0 the H1 sat on the card (review 2026-11-15).
      ".sec:has(>.wz-card--confirm){margin-top:20px;}" +
      ".wz-card.wz-card--confirm{max-width:none;background:none;border:0;border-radius:0;padding:0;margin-top:0;}" +
      // OJO: la mezcla va `in srgb`. En oklch, mezclar un color con el blanco
      // (acromático) devuelve `hue:none` y el navegador lo pinta rosa — el
      // verde de la tarjeta salía salmón.
      ".wz-limite-aviso--main{background:color-mix(in srgb,var(--accent-soft) 55%,var(--panel));" +
        "border:1px solid var(--accent-bd);border-radius:14px;padding:15px 18px 16px;font-size:var(--fs-body);}" +
      // The doctor's portrait beside a person's name (Autorizá); the turno
      // card draws its own (platform/appointment-card.mjs).
      ".wz-con-foto{display:flex;align-items:flex-start;gap:14px;}" +
      ".wz-con-foto-body{flex:1 1 auto;min-width:0;}" +
      ".wz-medico-foto{flex:0 0 auto;width:56px;height:56px;border-radius:50%;background-color:var(--border);background-repeat:no-repeat;}" +
      ".wz-booking-summary .wz-medico-foto{width:48px;height:48px;margin-top:10px;}" +
      // «Cambiar día u hora» sits right under the date, «Cambiar centro»
      // after the place (product owner, 2026-07-28: pegado a lo que cambia).
      ".wz-turno-card .wz-change-link,.wz-pac .wz-change-link,.wz-avisos .wz-change-link{font-size:var(--fs-body);flex-shrink:0;}" +
      ".wz-soft.wz-sin-orden{margin:12px 0 0;padding:0;background:none;border:0;border-radius:0;color:var(--text,#111);}" +
      ".wz-pref-note{margin:6px 0 0;font-size:var(--fs-body);line-height:1.4;color:var(--text-2);}" +
      // what is said beside the card (who attends, the no-time note) stands clear of its frame
      ".wz-turno-card>.req~*{margin-top:12px;}" +
      ".wz-cambio-note{margin:10px 0 14px;font-size:var(--fs-body);line-height:1.45;color:var(--text);}" +
      ".wz-pac{display:flex;align-items:baseline;gap:10px;flex-wrap:wrap;margin-top:24px;font-size:var(--fs-body);color:var(--text);}" +
      ".wz-pac b{font-weight:700;}" +
      ".wz-pac-dni{color:var(--text);}" +
      /* "¿Cómo te avisamos?" y sus datos: una sección sin recuadro, título y
         datos juntos (responsable del producto, 2026-10-27 — antes era un recuadro dentro de la
         tarjeta). */
      ".wz-avisos{margin-top:24px;}" +
      ".wz-avisos-h{display:flex;align-items:center;gap:12px;flex-wrap:wrap;}" +
      ".wz-sec-t{font-size:var(--fs-body);font-weight:600;color:var(--text);margin:0;}" +
      // Round 12 (J37): what we promise to write is read, not skimmed: body size, dark ink.
      ".wz-sec-p{font-size:var(--fs-body);line-height:1.5;color:var(--text);margin:6px 0 0;}" +
      // WhatsApp y email en UNA línea, cada uno con su ícono en vez de su
      // rótulo (responsable del producto, 2026-10-27); en el teléfono el email baja entero a la
      // línea siguiente, nunca partido. Un dato en edición es un campo con
      // su rótulo y ocupa el ancho que necesita.
      ".wz-cuenta{display:flex;flex-wrap:wrap;align-items:flex-end;gap:12px 28px;margin-top:12px;}" +
      ".wz-cuenta>div{min-width:0;}" +
      ".wz-cuenta>.wz-dato-col--edit{flex:1 1 240px;}" +
      // First and last name are peers: two equal columns, not tel + email.
      ".wz-cuenta--par{display:grid;grid-template-columns:1fr 1fr;align-items:start;}" +
      // El dato y su "Cambiar" viajan juntos: el link nunca se va al margen
      // derecho (hook de proximidad, responsable del producto 2026-07-28).
      ".wz-dato{display:flex;align-items:baseline;gap:10px;flex-wrap:wrap;min-width:0;}" +
      ".wz-ico{width:20px;height:20px;flex-shrink:0;align-self:center;margin-right:-2px;}" +
      ".wz-dato-col{min-width:0;}" +
      ".wz-lab{display:block;font-size:var(--fs-body);font-weight:500;color:var(--text-2);margin-bottom:4px;}" +
      ".wz-val{font-size:var(--fs-body);color:var(--text);overflow-wrap:anywhere;}" +
      ".wz-val a{color:var(--link,var(--accent));}" +
      ".wz-val a:hover{color:var(--accent-hover);}" +
      ".wz-mono{font-variant-numeric:tabular-nums;}" +
      /* El contacto de escape entra a la tarjeta, abajo del botón (responsable del producto,
         2026-07-28): el `<p class="wizard-help">` del shell se esconde y su
         contenido se repinta acá — una sola frase, nunca dos. */
      ".wz-ayuda{margin:16px 0 0;font-size:var(--fs-body);line-height:1.45;color:var(--text-2);}" +
      ".wz-ayuda a{color:var(--link,var(--accent));}" +
      ".wz-ayuda .help-num{color:var(--text);}" +
      ".wz-ayuda a:hover{color:var(--accent-hover);}" +
      // El botón puede llevar una segunda línea (el aviso del último minuto):
      // apilado y centrado, sin que la etiqueta principal se mueva de lugar.
      ".wz-cta-send{flex-direction:column;gap:2px;line-height:1.2;margin-top:20px;}" +
      ".wz-send-aviso{font-size:var(--fs-body);font-weight:400;opacity:.92;}" +
      ".wz-send-aviso:empty{display:none;}" +
      ".wz-confirm-summary{margin:0;font-size:var(--fs-block);line-height:1.48;color:var(--text);}" +
      ".wz-confirm-summary strong{font-weight:700;}" +
      ".wz-confirm-dni{font-weight:650;font-variant-numeric:tabular-nums;white-space:nowrap;}" +
      // Peso normal: es un link, no un rótulo que compita con el dato que
      // cambia (the product owner, 2026-07-28: "Cambiar, don't make them bold").
      ".wz-change-link{appearance:none;padding:0;border:0;background:transparent;color:var(--accent);font:400 var(--fs-body)/1.35 var(--font);text-decoration:none;white-space:nowrap;cursor:pointer;}" +
      ".wz-change-link:hover{color:var(--accent-hover);}" +
      ".wz-editin{box-sizing:border-box;display:block;width:100%;max-width:none;font-size:var(--fs-body);padding:9px 11px;" +
        "border:1.5px solid var(--border-strong);border-radius:9px;background:var(--panel);color:var(--text);font-family:inherit;}" +
      ".wz-editin:focus{outline:none;border-color:var(--focus-border);box-shadow:0 0 0 3px var(--focus-ring);}" +
      ".wz-editin::placeholder{color:var(--text-4);}" +
      ".wz-editin--tel{width:22ch;max-width:100%;}" +
      ".wz-contact-error{margin:8px 0 0;font-size:var(--fs-body);line-height:1.35;color:var(--accent);}" +
      ".wz-contact-error:empty{margin:0;}" +
      // «Guardar también en mi cuenta»: la tilde se opera con el pulgar (caja
      // de 24px, fila de 44px) y se lee a 16px.
      ".wz-guardar-cuenta:not(:empty){margin-top:14px;}" +
      ".wz-guardar-op{display:flex;align-items:center;gap:12px;min-height:44px;font-size:var(--fs-body);line-height:1.35;color:var(--text);cursor:pointer;}" +
      ".wz-guardar-op input{width:24px;height:24px;margin:0;flex:0 0 auto;accent-color:var(--accent);}" +
      ".wz-guardar-nota{font-size:var(--fs-body);margin-top:2px;}" +
      ".wz-preference{display:flex;align-items:baseline;justify-content:space-between;gap:10px;margin-top:14px;font-size:var(--fs-body);line-height:1.4;color:var(--text);}" +
      ".wz-preference>span{min-width:0;}" +
      ".wz-slot-detail{display:block;margin-top:2px;}" +
      ".wz-sub-when{color:var(--text);}" +
      ".wz-auth-layout{display:grid;grid-template-columns:minmax(0,480px) 260px;grid-template-areas:'main summary';gap:36px;align-items:start;}" +
      ".wz-auth-main{grid-area:main;min-width:0;}" +
      ".wz-booking-summary{grid-area:summary;background:var(--panel);border:1px solid var(--border);" +
        "border-radius:14px;padding:18px 20px;box-shadow:var(--shadow-card);}" +
      ".wz-booking-summary-k{font-size:var(--fs-body);font-weight:700;color:var(--text-3);}" +
      ".wz-booking-summary-service{display:block;margin-top:10px;font-size:var(--fs-block);line-height:1.3;color:var(--text);}" +
      ".wz-booking-summary .wz-slot-detail{font-size:var(--fs-body);line-height:1.45;}" +
      ".wz-booking-summary .wz-change-link{margin-top:12px;}" +
      "@media(max-width:720px){.wz-auth-layout{grid-template-columns:1fr;grid-template-areas:'summary' 'main';gap:18px;}" +
        ".wz-booking-summary{padding:15px 17px;}}" +
      ".wz-confirm-note{margin:14px 0 0;font-size:var(--fs-body);line-height:1.45;color:var(--text-2);}" +
      /* The new-animal form: the fields spaced by the wizard's own .wz-cuenta, no box inside the step's box. */
      ".wz-an-step{margin-top:24px;}" +
      ".wz-an-saved{display:flex;flex-direction:column;gap:12px;margin-top:14px;}" +
      ".wz-an-pick{gap:12px;}" +
      ".wz-an-ico{flex:none;width:28px;height:28px;background-color:currentColor;-webkit-mask-size:contain;mask-size:contain;-webkit-mask-repeat:no-repeat;mask-repeat:no-repeat;-webkit-mask-position:center;mask-position:center;}" +
      ".wz-an-form{margin:18px 0 0;}.wz-an-form .wz-check{margin:0;}.wz-an-form .wz-contact-error:empty{display:none;}.wz-an-form #wz-an-guardar{margin-top:20px;}" +
      ".wz-center-picker{margin:14px 0 0;padding:14px;border:1px solid var(--border);border-radius:12px;}" +
      ".wz-center-picker legend{padding:0 4px;font-size:var(--fs-body);color:var(--text-2);}" +
      ".wz-center-choice{display:block;width:100%;margin:8px 0 0;padding:11px 12px;border:1.5px solid var(--border-strong);border-radius:9px;background:var(--panel);color:var(--text);font:600 var(--fs-body)/1.35 var(--font);text-align:left;cursor:pointer;}" +
      ".wz-center-choice:hover{border-color:var(--hover-bd-strong);}" +
      ".wz-center-choice.is-on{border-color:var(--text);box-shadow:inset 0 0 0 1px var(--text);}" +
      ".wz-center-choice[aria-disabled=true]{color:var(--text-2);background:var(--bg);}" +
      ".wz-check{display:flex;align-items:center;gap:10px;margin:12px 0;font:500 var(--fs-body)/1.35 var(--font);}.wz-check input{width:22px;height:22px;}" +
      ".wz-center-cancel{margin-top:12px;}" +
      ".wz-center-otra{margin-right:18px;}" +
      ".wz-success{width:100%;max-width:680px;}" +
      ".wz-success-state{background:color-mix(in srgb,var(--accent-soft) 55%,var(--panel));" +
        "border:1px solid var(--accent-bd);border-radius:14px;padding:18px 20px;}" +
      ".wz-success-state p{margin:0;font-size:var(--fs-body);line-height:1.5;color:var(--text);}" +
      ".wz-success-state strong{font-weight:720;}" +
      // the receipt's turno is THE appointment card; what only the receipt
      // says (patient, case, order) sits under it in label/value rows
      ".wz-success-turno{margin-top:14px;}" +
      ".wz-success-rows{margin-top:14px;display:grid;grid-template-columns:fit-content(40%) minmax(0,1fr);" +
        "gap:13px 14px;align-items:baseline;}" +
      // One label column for every row, as wide as the longest label of the
      // language on screen (capped, then it wraps): a fixed 118px ran
      // Portuguese «Encaminhamento» into its value (usability round 22, J5).
      ".wz-success-row{display:contents;}" +
      ".wz-success-lab{font-size:var(--fs-body);font-weight:600;color:var(--text-2);overflow-wrap:break-word;}" +
      ".wz-success-val{min-width:0;font-size:var(--fs-body);line-height:1.4;color:var(--text);overflow-wrap:anywhere;}" +
      ".wz-success>.wz-cta-lg{margin-top:16px;}" +
      ".wz-success .wz-btnstack{margin-top:14px;}" +
      /* Visibilidad de donación de sangre, discreta (reunión hospital
         2026-08-27): un renglón de texto después de la acción principal, no
         una pastilla ni un cartel — mismo lenguaje que .wz-confirm-note. */
      ".wz-donate-note{margin:16px 2px 0;font-size:var(--fs-body);line-height:1.5;color:var(--text-2);}" +
      ".wz-donate-note a{color:var(--link,var(--accent));}" +
      ".wz-donate-note a:hover{color:var(--accent-hover);}" +
      ".sr-only{position:absolute;width:1px;height:1px;padding:0;margin:-1px;overflow:hidden;clip:rect(0,0,0,0);white-space:nowrap;border:0;}" +
      /* foto de la orden grande junto al resumen (al costado en desktop) */
      ".wz-card--photo{max-width:none;min-width:0;}" +
      ".wz-confirm-main,.wz-card--photo>*{min-width:0;max-width:100%;}" +
      ".wz-confirm-photo{display:block;width:100%;margin-top:18px;padding:0;border:0;background:none;cursor:zoom-in;}" +
      ".wz-confirm-photo img{display:block;width:100%;max-height:340px;object-fit:contain;" +
        "border-radius:12px;border:1px solid var(--border);background:var(--bg-2);}" +
      "@media(min-width:640px){.wz-card--photo{display:grid;grid-template-columns:minmax(0,1fr) 280px;gap:24px;align-items:start;}" +
        ".wz-card--photo .wz-confirm-photo{grid-column:2;margin-top:0;}" +
        ".wz-card--photo .wz-confirm-photo img{max-height:460px;}}" +
      /* chip de documento: reemplaza el nombre de archivo pelado cuando la
         orden es un PDF, o cuando la miniatura del servidor no cargó
         (ver ordenSummary/stepConfirm) */
      ".wz-orden-doc{display:flex;align-items:center;gap:12px;margin-top:14px;padding:13px 15px;" +
        "border:1px solid var(--border);border-radius:12px;background:var(--bg-2);}" +
      ".wz-orden-doc-icon{flex:0 0 auto;width:26px;height:26px;color:var(--text-3);}" +
      ".wz-orden-doc-name{flex:1 1 auto;min-width:0;font-size:var(--fs-body);line-height:1.35;color:var(--text);overflow-wrap:anywhere;}" +
      ".wz-orden-doc .wz-change-link{flex:0 0 auto;}" +
      ".wz-processing{min-height:230px;display:flex;flex-direction:column;align-items:center;justify-content:center;text-align:center;gap:17px;padding:24px 12px;}" +
      ".wz-processing-sheet{position:relative;width:70px;height:88px;box-sizing:border-box;border:2px solid var(--border-strong);border-radius:10px;background:var(--panel);overflow:hidden;box-shadow:0 10px 30px color-mix(in oklch,var(--text) 9%,transparent);animation:wzfloat 1.8s ease-in-out infinite;}" +
      ".wz-processing-sheet:before,.wz-processing-sheet:after{content:'';position:absolute;left:14px;right:14px;height:3px;border-radius:3px;background:var(--border);}" +
      ".wz-processing-sheet:before{top:25px;box-shadow:0 13px 0 var(--border),0 26px 0 var(--border);}" +
      ".wz-processing-sheet:after{top:-8px;left:0;right:0;height:12px;background:linear-gradient(180deg,transparent,color-mix(in oklch,var(--accent) 35%,transparent),transparent);animation:wzscan 1.6s ease-in-out infinite;}" +
      ".wz-processing-h{margin:0;font-size:var(--fs-title);line-height:1.2;font-weight:720;letter-spacing:-.02em;color:var(--text);}" +
      ".wz-processing-p{margin:0;max-width:420px;font-size:var(--fs-body);line-height:1.5;color:var(--text-2);}" +
      "@keyframes wzscan{0%{transform:translateY(0)}50%,100%{transform:translateY(92px)}}" +
      "@keyframes wzfloat{0%,100%{transform:translateY(0)}50%{transform:translateY(-5px)}}" +
      "@media(prefers-reduced-motion:reduce){.wz-processing-sheet,.wz-processing-sheet:after{animation:none}}" +
      ".wz-opt{font-weight:400;color:var(--text-3);}" +
      ".wz-seg{display:flex;flex-wrap:wrap;gap:8px;margin-top:6px;}" +
      ".wz-seg-opt{flex:1 1 auto;min-width:96px;padding:13px 16px;font:inherit;font-size:var(--fs-body);color:var(--text);" +
        "background:var(--bg);border:1.5px solid var(--border-strong);border-radius:11px;cursor:pointer;transition:border-color .12s,background .12s;}" +
      ".wz-seg-opt:hover{border-color:var(--hover-bd-strong);}" +
      ".wz-seg-opt.on{border-color:var(--accent);background:color-mix(in oklch,var(--accent) 12%,var(--bg));color:var(--text);font-weight:600;}" +
      /* «Ahora no hay turnos» (contraparte técnica, 2026-10-17): tres opciones apiladas,
         cada una con su título; el texto libre copia el borde/foco de los
         campos del wizard. */
      ".wz-noslots-opt+.wz-noslots-opt{margin-top:18px;padding-top:16px;border-top:1px solid var(--border);}" +
      ".wz-noslots-h{margin:0 0 4px;font-size:var(--fs-body);font-weight:700;line-height:1.35;color:var(--text);}" +
      ".wz-noslots-h label{font:inherit;color:inherit;}" +
      ".wz-noslots-val{margin:0;font-size:var(--fs-block);font-weight:600;line-height:1.4;color:var(--text);}" +
      ".wz-noslots-txt{margin:0;font-size:var(--fs-body);line-height:1.5;color:var(--text);text-wrap:pretty;}" +
      ".wz-noslots-urgent{margin-top:6px;font-weight:600;}" +
      ".wz-caso{box-sizing:border-box;display:block;width:100%;margin-top:10px;min-height:7.5em;resize:vertical;font-size:var(--fs-body);line-height:1.5;padding:10px 12px;" +
        "border:1.5px solid var(--border-strong);border-radius:9px;background:var(--panel);color:var(--text);font-family:inherit;}" +
      ".wz-caso[hidden]{display:none;}" +
      ".wz-caso:focus{outline:none;border-color:var(--focus-border);box-shadow:0 0 0 3px var(--focus-ring);}" +
      ".wz-caso-echo{white-space:pre-line;overflow-wrap:anywhere;color:var(--text);}" +
      /* «Contanos tu caso» como conversación (responsable del producto, 2026-11-07): los mismos
         pedazos de chat-ui.mjs que la entrevista previa (prefijo wzc), dentro
         de la tarjeta del paso — burbujas, opciones tocables y el campo. */
      // min-height: el lugar de la primera pregunta con sus opciones y el
      // campo, reservado antes de que llegue (sin salto del botón Continuar).
      // Medido 07.11: la primera pregunta con sus tres opciones y el campo
      // ocupa ~540px a 390 de ancho y ~425px desde 600 (tarjeta de 560).
      ".wzc{margin-top:12px;display:flex;flex-direction:column;min-height:460px;}" +
      ".wzc[hidden]{display:none;}" +
      "@media(min-width:600px){.wzc{min-height:390px;}}" +
      ".wzc-msgs{display:flex;flex-direction:column;gap:10px;margin-bottom:12px;}" +
      ".wzc-msg{max-width:88%;padding:11px 15px;font-size:var(--fs-body);line-height:1.45;white-space:pre-wrap;overflow-wrap:break-word;}" +
      ".wzc-msg--asst{align-self:flex-start;background:var(--bg-2);color:var(--text);border-radius:15px 15px 15px 4px;}" +
      ".wzc-msg--user{align-self:flex-end;background:var(--accent-soft);color:var(--text);border-radius:15px 15px 4px 15px;}" +
      ".wzc-typing{align-self:flex-start;padding:14px 17px;background:var(--bg-2);border-radius:15px 15px 15px 4px;display:flex;gap:5px;align-items:center;}" +
      ".wzc-typing span{width:7px;height:7px;border-radius:50%;background:var(--text-3);animation:wzc-bounce 1.1s infinite ease-in-out;}" +
      ".wzc-typing span:nth-child(2){animation-delay:.15s;}" +
      ".wzc-typing span:nth-child(3){animation-delay:.3s;}" +
      "@keyframes wzc-bounce{0%,80%,100%{transform:translateY(0);opacity:.5;}40%{transform:translateY(-4px);opacity:1;}}" +
      "@media(prefers-reduced-motion:reduce){.wzc-typing span{animation:none;opacity:.75;}}" +
      ".wzc-chips{display:flex;flex-wrap:wrap;gap:9px;align-self:flex-start;max-width:100%;}" +
      ".wzc-chip{min-height:46px;padding:0 16px;border-radius:12px;border:1.5px solid var(--border-strong);background:var(--panel);" +
        "color:var(--accent-hover);font:600 var(--fs-body) var(--font);cursor:pointer;text-align:left;}" +
      ".wzc-chip:hover{border-color:var(--hover-bd-strong);background:var(--hover-bg-soft);}" +
      ".wzc-chip:disabled{opacity:.55;cursor:default;}" +
      ".wzc-composer{margin-top:auto;padding:9px 10px;border:1.5px solid var(--border-strong);border-radius:14px;background:var(--panel);display:flex;flex-direction:column;gap:6px;}" +
      ".wzc-composer[hidden]{display:none;}" +
      ".wzc-composer:focus-within{border-color:var(--focus-border);box-shadow:0 0 0 3px var(--focus-ring);}" +
      ".wzc-input{flex:0 0 auto;display:block;width:100%;min-width:0;min-height:28px;max-height:140px;box-sizing:border-box;padding:1px 2px;border:0;outline:0;" +
        "background:transparent;color:var(--text);font:400 var(--fs-body)/1.4 var(--font);resize:none;overflow-y:auto;}" +
      ".wzc-input:disabled{opacity:.6;}" +
      ".wzc-compose-row{display:flex;flex-wrap:wrap;align-items:center;gap:6px;min-width:0;}" +
      ".wzc-compose-status{order:-1;flex:1 0 100%;min-width:0;font-size:var(--fs-body);line-height:1.35;color:var(--text-2);}" +
      ".wzc-compose-status:empty{display:none;}" +
      ".wzc-attach,.wzc-mic{flex-shrink:0;width:44px;height:44px;border-radius:10px;border:0;background:transparent;cursor:pointer;display:flex;align-items:center;justify-content:center;}" +
      ".wzc-attach[hidden],.wzc-mic[hidden]{display:none;}" +
      ".wzc-attach img,.wzc-mic img{width:21px;height:21px;opacity:.78;}" +
      ".wzc-mic[aria-pressed=true]{background:var(--accent-soft);}" +
      ".wzc-send{flex-shrink:0;margin-left:auto;width:44px;height:44px;border:0;border-radius:50%;background:var(--btn-bg,var(--accent));color:var(--btn-fg,#fff);" +
        "cursor:pointer;display:flex;align-items:center;justify-content:center;}" +
      ".wzc-send:disabled,.wzc-mic:disabled{opacity:.5;cursor:default;}" +
      ".wzc-send img{width:22px;height:22px;filter:brightness(0) invert(1);}" +
      ".wz-date-echo{min-height:18px;margin-top:6px;font-size:var(--fs-body);color:var(--text-2);}" +
      ".wz-date-echo.err{color:var(--accent);}" +
      ".wz-medico{padding:2px 0 14px;margin-bottom:16px;}" +
      ".wz-medico:last-child{margin-bottom:4px;}" +
      ".wz-medico-head{display:flex;align-items:baseline;flex-wrap:wrap;column-gap:10px;row-gap:2px;margin:0 0 8px;}" +
      // Nombre + especialidad/centro comparten una línea cuando entran. Si no,
      // el bloque secundario baja entero y conserva juntos sus dos datos.
      ".wz-medico-lugar{font-size:var(--fs-body);color:var(--text);margin:0;line-height:1.35;white-space:nowrap;max-width:100%;}" +
      ".wz-medico-lugar a{color:var(--link,var(--accent));}" +
      ".wz-medico-lugar a:hover{color:var(--accent-hover);}" +
      ".wz-medico-n{display:block;width:fit-content;font-weight:700;font-size:var(--fs-block);line-height:1.3;color:var(--accent);margin:0;}" +
      ".wz-medico-n--plain{color:var(--text);}" +
      "a.wz-medico-n:hover{color:var(--accent-hover);}" +
      ".wz-day{margin-top:10px;}" +
      // A day's date stays under the site's sticky header while its own hours
      // scroll, and leaves with them (usability round 56, J6: a long day showed
      // bare hours with no date). Opaque, so hours never read through it; the
      // padding/margin pair keeps the at-rest geometry (site_shell .wzk-day-head).
      ".wz-day-head{display:flex;align-items:baseline;column-gap:12px;margin:-6px 0;padding:6px 0;" +
        "position:sticky;top:var(--stznav-h,69px);z-index:2;background:var(--panel);}" +
      // The day of the appointment is key data: the full text ink, not the
      // descriptive grey scale (2026-09-16 rule, ui review 2026-11-16).
      ".wz-day-h{font-size:var(--fs-body);font-weight:600;line-height:1.35;color:var(--text);margin:0;}" +
      // "Otras fechas" comes after every visible date and time. It is the
      // fallback only once the offered slots have been considered.
      ".wz-otras-row{margin-top:16px;}" +
      ".wz-otras{font:inherit;font-size:var(--fs-body);line-height:1.35;padding:0;border:0;background:none;color:var(--accent);cursor:pointer;text-decoration:none;}" +
      ".wz-otras:hover{color:var(--accent-hover);}" +
      // One grid of equal columns per day: every time button has the same
      // width, so a lone «11:40» never stretches across a row of its own.
      // A phone: 4 columns. From 600px the hours fill the card up to its
      // right edge: --wz-cols (set on the doctor's block: its fullest day,
      // from 3 hours) equal columns across the whole row, never narrower than
      // 100px, so 6 hours are 6 wide buttons and 20 hours wrap at 6 (768) or
      // 9 (1440). A doctor with 1–2 hours a day has no --wz-cols: ordinary
      // 100px buttons and the rest of the row empty (ui review 2026-11-16).
      // The 8.5px (gap + half a pixel) keeps rounding from dropping a column.
      ".wz-day .wz-seg{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));}" +
      "@media(min-width:600px){.wz-day .wz-seg{grid-template-columns:repeat(auto-fill,minmax(max(100px,calc((100% + 8px) / var(--wz-cols,99) - 8.5px)),1fr));}}" +
      ".wz-day .wz-seg-opt{min-width:0;padding:13px 4px;text-align:center;font-variant-numeric:tabular-nums;}" +
      ".wz-calendar{margin:0 0 22px;padding:16px 16px 2px;border:1px solid var(--border);border-radius:12px;background:var(--bg);}" +
      // abierto entre la fecha y sus horarios: pegado al link que lo abrió
      ".wz-day .wz-calendar{margin:2px 0 12px;}" +
      ".wz-calendar[hidden]{display:none;}" +
      ".wz-calendar .medcal-grids{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:18px 28px;margin-bottom:10px;}" +
      ".wz-calendar .medcal-mes{min-width:0;width:auto;max-width:none;}" +
      ".wz-calendar .medcal-mes-h{font-size:var(--fs-body);margin-bottom:10px;}" +
      ".wz-calendar .medcal-grid{grid-template-columns:repeat(7,minmax(0,1fr));gap:4px;}" +
      ".wz-calendar .medcal-dow{font-size:var(--fs-body);line-height:1.8;}" +
      ".wz-calendar .medcal-dia{height:42px;line-height:42px;font-size:var(--fs-body);}" +
      ".wz-calendar-key{margin:0 0 12px;font-size:var(--fs-body);color:var(--text-2);}" +
      ".wz-calendar-next{margin:0 0 12px;font-size:var(--fs-body);line-height:1.45;color:var(--text);text-wrap:pretty;}" +
    ".wz-calendar-dia p{margin:0 0 12px;font-size:var(--fs-body);line-height:1.45;color:var(--text);text-wrap:pretty;}" +
      ".wz-calendar-wl{margin:0 0 12px;}" +
      ".wz-calendar-key i{display:inline-block;width:11px;height:11px;margin-right:7px;border-radius:3px;background:var(--state-done-bg);border:1px solid color-mix(in oklch,var(--done) 35%,transparent);vertical-align:-1px;}" +
      "@media(max-width:700px){.wz-calendar .medcal-grids{grid-template-columns:minmax(0,1fr);gap:18px;}.wz-calendar .medcal-mes{max-width:420px;}}" +
      "@media(max-width:640px){.wz-cta-lg{font-size:var(--fs-body);}.wz-cuenta{grid-template-columns:1fr;gap:10px 24px;}" +
        ".wz-editin--tel{width:100%;}.wz-success-rows{grid-template-columns:minmax(0,1fr);}" +
        ".wz-success-row{display:grid;grid-template-columns:minmax(0,1fr);gap:3px;}" +
        // Phone: every contact's «Cambiar» goes under its value, the same for
        // WhatsApp and email — the email alone never fits beside it, and one
        // row may not differ from the other (hr-patient r2 #4).
        ".wz-dato{display:grid;grid-template-columns:20px minmax(0,1fr);column-gap:10px;row-gap:2px;align-items:center;}" +
        ".wz-dato .wz-change-link{grid-column:2;justify-self:start;}" +
        // Confirmá keeps «Pedir el turno» on the first screen of a 390 x 844 phone:
        // the turno card and the sections breathe less in height, nothing is hidden.
        ".wz-turno-card .req{padding:12px 16px;}.wz-turno-card .wz-quienes{margin-bottom:0;}" +
        ".wz-turno-card .pt-lugar{margin-top:2px;}" +
        ".wz-pac{margin-top:12px;row-gap:2px;}.wz-avisos{margin-top:12px;}.wz-cuenta{row-gap:6px;}}" +
      "@media(max-width:600px){.wz-card{border-radius:12px;padding:16px 14px 18px;}.wz-card--slots{padding:16px 12px 18px;}.wz-medico-n{font-size:var(--fs-block);}.wz-confirm-summary{font-size:var(--fs-block);}.wz-calendar{padding:13px 8px 2px;}}";
    var el = document.createElement("style");
    el.id = WZ_CSS_ID;
    el.textContent = css;
    document.head.appendChild(el);
  }

  var SVG_CHEV = '<svg width="26" height="26" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"><path d="M9 6l6 6-6 6"></path></svg>';
  var CHECK_ICON = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="3" stroke-linecap="round" stroke-linejoin="round"><path d="M5 12.5l4.5 4.5L19 7"></path></svg>';
  /* ---- preparación del estudio: se deriva de lo que dice la ORDEN (o del
     servicio como respaldo). Dataset estático en /webdata; matcheo por palabra
     clave más específica. Nunca bloquea el envío; desconocido → línea segura. ---- */
  var prepData = null, prepPromise = null;
  function loadPrep() {
    if (prepPromise) return prepPromise;
    // /api/preparation-studies, no el JSON estático: el endpoint trae las ediciones
    // del panel encima del archivo base (preparation.py).
    prepPromise = fetch("/api/preparation-studies")
      .then(function (r) { return r.ok ? r.json() : null; })
      .then(function (j) { prepData = (j && j.estudios) || []; return prepData; })
      .catch(function () { prepData = []; return prepData; });
    return prepPromise;
  }
  /* A promise with a deadline: rejects after `ms` when it has not settled (and runs `alVencer`, which
     aborts the request). The grid of times and the first screen never stay an empty skeleton for good
     (owner path, round 6z: the castration grid stayed blank 16 s twice while a deploy was landing). */
  function conPlazo(promesa, ms, alVencer) { return L.conPlazo(promesa, ms, alVencer); }
  /* The agenda of a service: one request with a short deadline and, when it fails, hangs or the server
     answers 5xx, ONE more a moment later with a long one (`plazo2Ms`: an agenda that is only slow still
     arrives); a second failure rejects, and the caller shows the way out it always had. A 4xx is an
     answer (an empty agenda), never retried. */
  function pedirSlots(url, pedir, plazoMs, pausaMs, plazo2Ms) {
    return L.pedirSlots(url, pedir, plazoMs, pausaMs, plazo2Ms);
  }
  function normTxt(s) { return L.normTxt(s); }
  function mismoNombre(a, b) { return L.mismoNombre(a, b); }
  /* Preparation matching (picksUpResults, keywordIn, matchPrep, prepTitle) is service-logic.mjs, the
     twin of site_preparation / prep_model; tests/service-prep-parity.test.mjs pins both on one fixture. */
  function picksUpResults(text) { return L.picksUpResults(text); }
  function matchPrep(text, animales) { return L.matchPrep(prepData, text, animales); }
  function prepTitle(nombre) { return L.prepTitle(nombre); }
  /* `ordenGana`: the patient sent an order but this guide is the service's own,
     not read off it — the order's fasting wins, and the line says so (usability
     round 5 J70). */
  function prepCardHtml(entry, ordenGana) {
    if (!entry) {
      return '<div class="wz-prep"><div class="wz-prep-h">' + T("service.prep_heading", null, "Cómo prepararte") + '</div>' +
        '<div class="wz-prep-line">' + T("service.prep.center_confirms", null, "El centro te indica la preparación cuando confirme el turno.") + '</div></div>';
    }
    // Qué secciones tiene una preparación y cómo se llaman lo decide prep.mjs,
    // el mismo modelo que la página del servicio, "Subí tu
    // orden" y los emails. `sin_preparacion` significa "no hay ayuno ni dieta",
    // NO "no hay nada que decirte": las indicaciones (ropa cómoda, sin cremas)
    // son lo único que distingue un estudio de otro, y taparlas dejaba dos
    // tarjetas distintas idénticas (responsable del producto, 2026-07-12).
    // The markup is the service page's own (Prep.cuerpoHtml, twin of
    // prep_model.cuerpo_html): bold section headings, a list per section
    // (the product owner 26.10: the subheadings did not even look bold).
    var P = Prep;
    // The order's fasting wins: said right under the hours it overrides
    // (round 9 J122), not after «Qué llevar».
    var gana = ordenGana ? '<p class="prep-nota prep-orden-gana">' +
      esc(T("service.prep.order_fasting_wins", null, "Si tu orden indica otro ayuno, seguí tu orden.")) + "</p>" : "";
    var lines = P.cuerpoHtml(entry, gana);
    if (!lines) lines = '<div class="wz-prep-line">' + esc(P.SIN_NADA) + "</div>";
    var entryNombre = esc(prepTitle(entry.nombre));
    return '<div class="wz-prep"><div class="wz-prep-h">' +
      T("service.prep.title_for", { nombre: entryNombre }, "Cómo prepararte: {nombre}") + "</div>" + lines + "</div>";
  }
  /* Elige el estudio a preparar: lo que dice la orden (rule 8: gana el documento)
     y si no, el servicio de la página. */
  function prepFor(wiz, servicio, animales) { return L.prepFor(prepData, wiz, servicio, animales); }

  /* ------------------------------------------------------------------ *
   *  WIZARD                                                            *
   * ------------------------------------------------------------------ */
  function Wizard(host, opts) {
    var wiz = { ai: null, token: null, ordenRaw: null, ordenPreview: null, ordenFilename: null, ordenNoEsFoto: null, usuario: null, paciente: null, dependientes: null, preferencia: null, slotMedico: null, slotMedicoId: null, slotCuando: null, holdToken: null, slotDia: null, slotHora: null,
      // por bloque de horarios (clave = médico): qué día quedó filtrado y si
      // su calendario está abierto — ver renderSlots; and the greyed days
      // its calendar explains, by date (usability round 33, J3)
      slotFilterDia: {}, calendarOpen: {}, diasGrises: {}, diaGrisAbierto: {} };
    // Soft-lock del turno elegido (2026-07-16, ver reservas.py): el token del
    // hold en curso se guarda para que un F5 a mitad del wizard no se
    // autoconflictúe pidiendo un token nuevo por el MISMO slot. Vive en
    // localStorage, no en sessionStorage: abrir el propio link del paso 2 en
    // OTRA pestaña dejaba al paciente sin su token y su propio hold le
    // aparecía como "ya no está disponible" (journey 2026-09-16). El token
    // sigue siendo secreto del cliente — nunca viaja en la URL de una página.
    var HOLD_KEY = "st_hold_token";
    function holdStore() {
      try { if (window.localStorage) return window.localStorage; } catch (e) {}
      try { return window.sessionStorage; } catch (e) { return null; }
    }
    try { var hs0 = holdStore(); wiz.holdToken = (hs0 && hs0.getItem(HOLD_KEY)) || null; } catch (e) {}
    function saveHoldToken(t) {
      wiz.holdToken = t || null;
      try {
        var hs = holdStore();
        if (!hs) return;
        if (t) hs.setItem(HOLD_KEY, t); else hs.removeItem(HOLD_KEY);
        // Restos del esquema viejo por pestaña: que no ganen sobre el nuevo.
        try { if (window.sessionStorage && hs !== window.sessionStorage) window.sessionStorage.removeItem(HOLD_KEY); } catch (e2) {}
      } catch (e) {}
    }
    // Toma (o renueva) el hold de (dia,hora) para el token en curso.
    // true = lo consiguió (y wiz.holdToken/sessionStorage quedan al día);
    // false = SÓLO cuando el servidor confirmó 409 (otra persona lo tiene) —
    // cualquier hiccup de red/servidor (timeout, 5xx) resuelve a true: nunca
    // dejar a alguien varado por un problema nuestro, no suyo.
    //
    // holdGen cuenta las veces que se soltó el hold: un pedido (sobre todo la
    // renovación fire-and-forget) que sale antes de un holdLiberar() y contesta
    // después ya es viejo — no guarda el token ni la hora y suelta lo que
    // volvió a tomar, en vez de retener un horario que el paciente dejó.
    var holdGen = 0;
    var holdMotivo = "taken", holdAviso = "";
    // The doctor the booking will ask for at this time (`slot_medico_id`):
    // the one the time was picked with, the service's one person, else in
    // «Cambiar día» the approved turno's own doctor (`_moved_to_doctor` keeps
    // it while it holds the minute). The hold sends the same preference, so
    // the doctor it names is the one the booking resolves (code review of
    // usability round 22). "" = no preference.
    function medicoDelTurnoPedido(medicoId) {
      if (medicoId) return String(medicoId);
      if (UNICO && UNICO.id) return String(UNICO.id);
      if (!cambio || cambio.estado !== "aprobada") return "";
      // stored by name only: the id the grid gives that name (medicoFijoDelCambio)
      return String(cambio.medico_asignado_id || medicoFijoDelCambio() || "");
    }
    // `renovar`: a keep-alive of the time already held — the server names no
    // doctor then, and the one the take named stays.
    function holdTomar(dia, hora, medicoId, renovar) {
      var g = holdGen;
      return fetch("/api/slot-hold", {
        method: "POST", credentials: "include",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ servicio_id: servicio.id, dia: dia, hora: hora, token: wiz.holdToken || undefined,
          medico_id: medicoDelTurnoPedido(medicoId) || undefined, renovar: renovar ? true : undefined })
      }).then(function (r) {
        return r.json().catch(function () { return {}; }).then(function (j) { return { status: r.status, j: j }; });
      }).then(function (res) {
        if (g !== holdGen) {
          // Hubo un holdLiberar() después de disparar este pedido: si el
          // servidor lo tomó igual, soltarlo (409 = no se tomó nada).
          if (res.status === 200 && res.j && res.j.token) {
            fetch("/api/slot-hold/" + encodeURIComponent(res.j.token), { method: "DELETE", credentials: "include" }).catch(function () {});
          }
          return true;
        }
        // Why it was refused decides the notice: only turno_tomado was taken by
        // another person. A time that already passed, or a day whose agenda is
        // not open yet, was taken by nobody: the server's sentence says why and
        // names the next free time.
        holdMotivo = res.status === 409 && res.j && res.j.error && res.j.error !== "turno_tomado" ? "gone" : "taken";
        holdAviso = holdMotivo === "gone" ? avisoDelServidor(res.j) : "";
        if (res.status === 409) return false;
        if (res.j && res.j.token) saveHoldToken(res.j.token);
        // The doctor a turno that confirms itself will carry at this time:
        // Confirmá names them, as the receipt will (usability round 22, J6).
        var med = res.j && res.j.medico;
        if (!renovar) wiz.holdMedico = med && med.nombre ? { dia: dia, hora: hora, nombre: String(med.nombre), id: med.id ? String(med.id) : null } : null;
        // Hasta cuándo lo tenemos guardado: Confirmá lo muestra como cuenta
        // regresiva ("Te reservamos el horario 12:04"). El TTL lo dice el
        // servidor — nunca hardcodear 15 acá y prometer un minuto que no es.
        if (res.j && res.j.ttl_min) wiz.holdHasta = Date.now() + res.j.ttl_min * 60000;
        return true;
      }).catch(function () { return true; });
    }
    function holdLiberar() {
      holdGen++;
      if (!wiz.holdToken) return;
      var t = wiz.holdToken;
      wiz.holdHasta = null;
      wiz.holdMedico = null;
      saveHoldToken(null);
      fetch("/api/slot-hold/" + encodeURIComponent(t), { method: "DELETE", credentials: "include" }).catch(function () {});
    }
    // 'orden' = upload an order first; 'turno' = book a live online slot, no order.
    var MODE = (opts && opts.mode) || "orden";
    var TURNOS = (opts && opts.turnos) || null;
    var PREFERRED_MEDICO = "";
    // The account inside /api/account/me's answer ({usuario: {...}}): the one
    // reader of that shape in the wizard.
    function usuarioDe(j) { return (j && (j.usuario || j.user || (j.dni ? j : null))) || null; }
    try { PREFERRED_MEDICO = new URLSearchParams(window.location.search).get("medico") || ""; } catch (e) {}
    // "Más horarios" (?slots=1): el paciente viene a ELEGIR el turno, así
    // que "Cuándo" pasa al frente y la orden se sube después. Sin el flag ese
    // link caía en "Subí tu orden" — lo contrario de lo que prometía
    // (the product owner, 2026-07-15).
    var ELEGIR_PRIMERO = MODE === "orden" && /[?&]slots=1(?:&|$)/.test(window.location.search);
    /* «Cambiar día» (Mis turnos and the confirmation email, ?change=<id>,
       usability finding 35): the same grid picks the new time of a turno the
       person already has. Two steps — the time, then one confirmation — and
       no referral, account or patient: they come with the request. The move
       itself is the server's (POST /api/requests/<id>/reprogramar): the old
       time stays theirs until the new one is written. */
    var CAMBIO = (/[?&]change=(\d+)(?:&|$)/.exec(window.location.search) || [])[1] || "";
    var cambio = null;  // the request being moved, once read
    /* «Sacale una foto con el celular» (order_pairing.py, usability finding 19).
       PAIR: this is the phone, opened from the computer's code (/photo/<code>
       → ?pair=<code>). It only uploads the order through the same zone and
       hands its token back: no hold, no login, no other step. PAIR_DESK: a
       computer on «Subí tu orden», which shows the code and waits for it. */
    var PAIR = MODE === "orden" ? ((/[?&]pair=([A-Za-z0-9-]+)/.exec(window.location.search) || [])[1] || "") : "";
    var PAIR_DESK = !PAIR && MODE === "orden" && !!(window.matchMedia &&
      window.matchMedia("(hover:hover) and (pointer:fine)").matches);
    // La orden puede llegar YA analizada desde "Subí tu orden" (upload-order.js:
    // subís la orden ahí, elegimos a qué turno te lleva, y el link al wizard
    // lleva ?order=<token> + el handoff en sessionStorage st_order_pending —
    // el mismo token es la prueba de que es ESTE navegador el que la subió,
    // nunca un token ajeno adivinado por la URL). El wizard no vuelve a
    // pedirla: arranca en "Cuándo" como si fuera MODE "turno" (responsable del producto,
    // 2026-07-16). Token que no coincide (otra pestaña, sessionStorage
    // limpiado, expiró) → se ignora, sigue el flujo normal de subida.
    /* El MISMO handoff lo escribe el wizard apenas analiza una orden, porque
       el ingreso federado (/auth/sso?next=…) es una navegación de página
       COMPLETA: al volver, el wizard arranca de cero y la orden, que sólo
       vivía en `wiz`, se había perdido — te la volvía a pedir después de
       loguearte (responsable del producto, 2026-07-27). Con el token en sessionStorage y en la
       URL, la vuelta del SSO se reconstruye sola: `next` incluye el search,
       así que el ?order= vuelve con vos. La foto NO se guarda (es base64 de
       megas): Confirmá muestra el nombre del archivo, que es lo que ya hacía
       la llegada desde "Subí tu orden". */
    function guardarOrdenHandoff() {
      if (!wiz.token) return;
      try {
        sessionStorage.setItem("st_order_pending", JSON.stringify({
          token: wiz.token, ai: wiz.ai, filename: wiz.ordenFilename || ""
        }));
      } catch (e) {}
      ponerOrdenEnUrl(wiz.token);
    }
    function olvidarOrdenHandoff() {
      try { sessionStorage.removeItem("st_order_pending"); } catch (e) {}
      ponerOrdenEnUrl(null);
    }
    function ponerOrdenEnUrl(token) { ponerEnUrl("order", token); }
    /* El horario elegido viaja por el MISMO camino, y por la misma razón: al
       volver del SSO la URL mandaba, así que el ?slot= viejo (el que ofrecía
       el listado) pisaba el que la persona había elegido a mano — y si ese ya
       no estaba libre, aterrizaba de nuevo en la grilla. El hold es de este
       navegador (st_hold_token), así que la grilla se lo sigue mostrando y lo
       vuelve a tomar sin pelearse consigo mismo. */
    function recordarSlotEnUrl(dia, hora) {
      ponerEnUrl("slot", dia && hora ? dia + "T" + hora : null);
    }
    function ponerEnUrl(clave, valor) {
      try {
        var u = new URL(window.location.href);
        if (valor) u.searchParams.set(clave, valor);
        else u.searchParams.delete(clave);
        history.replaceState(history.state, "", u.pathname + u.search + u.hash);
      } catch (e) {}
    }

    var ordenPrecargada = null;
    if (MODE === "orden" && !PAIR) {
      var mOrden = /[?&]order=([^&]+)/.exec(window.location.search);
      if (mOrden) {
        try {
          var pendRaw = sessionStorage.getItem("st_order_pending");
          var pend = pendRaw ? JSON.parse(pendRaw) : null;
          if (pend && pend.token && pend.token === decodeURIComponent(mOrden[1])) ordenPrecargada = pend;
        } catch (e) {}
      } else {
        // «Subí tu orden» read the order and recognised nothing, so it sent the
        // person to search; the service they then picked gets that same order
        // instead of asking for the photo again (usability round 2, J21). Only
        // that page stamps `ts`; only an unrecognised reading, half an hour.
        try {
          var sub = JSON.parse(sessionStorage.getItem("st_order_pending") || "null");
          var leido = (sub && sub.ai && sub.ai.campos) || {};
          var nada = !((leido.practicas && leido.practicas.valor) || []).length &&
            !(leido.especialidad && leido.especialidad.valor);
          if (sub && sub.token && sub.ts && nada && Date.now() - sub.ts < 30 * 60 * 1000) {
            ordenPrecargada = sub;
            ponerOrdenEnUrl(sub.token);
          }
        } catch (e) {}
      }
    }
    if (ordenPrecargada) {
      wiz.token = ordenPrecargada.token || null;
      wiz.ai = ordenPrecargada.ai || null;
      wiz.ordenFilename = ordenPrecargada.filename || null;
      // This route already has its accepted order and starts at the schedule.
      // The bootstrap bridge is only for the interval before an upload control
      // takes ownership; retaining it here would swallow unrelated later
      // image pastes even though this journey never mounts that control.
      uploadUnavailable();
    }
    // "Paciente" ya NO es un paso fijo del contador: la mayoría de los
    // servicios no son pediátricos y ese paso no aplicaba a nadie (responsable del producto
    // 2026-07-12). Ahora lo decide dependientes.js:plan() en afterCuenta() —
    // si hace falta preguntar, la pantalla reusa el hueco de "Tu cuenta" en
    // el contador (stepHeader("cuenta")) en vez de sumar un paso propio.
    var KEY_TITLE = {
      orden: T("service.step.your_order", null, "Tu orden"),
      horario: T("service.step.when", null, "Cuándo"),
      cuenta: T("service.step.your_account", null, "Tu cuenta"),
      confirm: T("service.step.confirm_short", null, "Confirmá")
    };
    var STEP_ORDER = (MODE === "turno" || ordenPrecargada)
      ? ["horario", "cuenta", "confirm"]
      : ELEGIR_PRIMERO
        ? ["horario", "orden", "cuenta", "confirm"]
        : ["orden", "horario", "cuenta", "confirm"];
    var STEP_KEYS = Array.isArray(data.pasos_estimados)
      ? data.pasos_estimados.filter(function (key) { return STEP_ORDER.indexOf(key) >= 0; })
      : STEP_ORDER.slice();
    if (STEP_KEYS.indexOf("confirm") < 0) STEP_KEYS.push("confirm");
    // The phone has one screen to do: no counter.
    if (PAIR) STEP_KEYS = ["orden"];
    if (CAMBIO) { STEP_ORDER = ["horario", "confirm"]; STEP_KEYS = STEP_ORDER.slice(); }
    /* The server estimates the happy path before first paint. If that estimate
       becomes stale (session expired, slot disappeared), restore the newly
       necessary step in its natural position instead of lying in the counter. */
    function ensureStep(key) {
      if (STEP_KEYS.indexOf(key) >= 0) return;
      var rank = STEP_ORDER.indexOf(key);
      var at = STEP_KEYS.length;
      for (var i = 0; i < STEP_KEYS.length; i++) {
        if (STEP_ORDER.indexOf(STEP_KEYS[i]) > rank) { at = i; break; }
      }
      STEP_KEYS.splice(at, 0, key);
    }
    // El nombre del paso ahora ES el H1 de la página (#svc-title): breadcrumb
    // arriba, título = la acción del paso actual. El contador numerado ya no lo
    // repite (the product owner 2026-07-12).
    var STEP_TITLE = {
      orden: T("page.wizard.upload_order", null, "Subí tu orden"),
      horario: CAMBIO
        ? T("page.wizard.change_pick", null, "Elegí el nuevo día y horario")
        : MODE === "turno"
          ? T("page.wizard.pick_slot", null, "Elegí un turno")
          : T("service.step.pick_time", null, "Elegí un horario"),
      // Titled by what the visitor does there (usability round 47, J7), not «Autorizá».
      cuenta: T("page.wizard.authorize", null, "Creá tu cuenta o ingresá"),
      confirm: CAMBIO
        ? T("page.wizard.confirm_change", null, "Confirmá el cambio")
        : T("page.wizard.confirm", null, "Confirmá tu solicitud")
    };
    var TITLE_EL = document.getElementById("svc-title");
    function setTitle(t) { if (TITLE_EL && t) TITLE_EL.textContent = t; }
    // Once a time with a doctor is chosen, the account step and Confirmá are titled
    // with that person (product owner, 2026-11-19: «as if you were
    // signing up with him»); the server paints the same H1 on the first frame
    // (site_page_service._h1_wizard).
    function turnoConTitulo(key) {
      if ((key !== "cuenta" && key !== "confirm") || !wiz.slotMedico || !wiz.slotCuando) return "";
      return T("page.wizard.turno_con", { nombre: wiz.slotMedico }, "Turno con " + wiz.slotMedico);
    }
    function setTab(head) {
      if (TAB_TAIL && (head || data.titulo)) document.title = (head || data.titulo) + TAB_TAIL;
    }
    // El contador de pasos sigue inmediatamente al título (#svc-steps); el
    // subtítulo queda debajo, en la misma columna.
    var STEPS_EL = document.getElementById("svc-steps");
    var SUB_EL = document.getElementById("svc-sub");
    function setSteps(html) { if (STEPS_EL) STEPS_EL.innerHTML = html || ""; }
    function setSub(html, alto) {
      if (!SUB_EL) return;
      SUB_EL.style.minHeight = "";
      SUB_EL.innerHTML = html || "";
      // `alto`: the height the line had while the schedule loaded. A shorter
      // line keeps it, so the form below does not jump up (booking-first-paint).
      if (alto && alto > SUB_EL.offsetHeight) SUB_EL.style.minHeight = alto + "px";
    }

    function slotIntro() {
      // One line under the H1: what happens after the pick, never the H1
      // again in other words (hr-patient r2 #6).
      // A service that confirms on its own does not promise a confirmation
      // step, with or without an order (usability study 2026-11-26); same
      // rule as booking_create._step_auto_confirmation.
      // «Cambiar día»: the line names the turno being moved instead.
      if (CAMBIO && cambio && cambioAntes()) {
        return T("service.change.intro", { when: cambioAntes() }, "Tu turno ahora: {when}.");
      }
      if (servicio.auto_confirmar || servicio.apertura_mismo_dia) {
        return T("service.slots.pick_note_auto", null, "Lo pedís con tu cuenta y queda confirmado.");
      }
      return MODE === "turno"
        ? T("service.slots.pick_note_account", null, "Lo pedís con tu cuenta y te lo confirmamos.")
        : T("service.slots.pick_note_order", null, "Te lo confirmamos con tu orden.");
    }
    function finishScheduleBoot() {
      host.classList.remove("svc-form-host--schedule-boot", "svc-form-host--schedule-fallback",
        "svc-form-host--schedule-recovery");
      host.removeAttribute("data-skel");
    }
    // An empty agenda is a real next step, not an empty loading region.  Keep
    // the measured first-screen geometry while its actual preference form is
    // mounted, so the support/footer do not jump up into the viewport.
    function settleScheduleFallback() {
      if (host.classList.contains("svc-form-host--schedule-boot")) {
        host.classList.remove("svc-form-host--schedule-boot");
        host.removeAttribute("data-skel");
        host.classList.add("svc-form-host--schedule-fallback");
      } else {
        finishScheduleBoot();
      }
    }
    // The server paints the first grid as a skeleton of the same size
    // (site_page_service._schedule_skeleton): while it is on the page the
    // wizard keeps it instead of a spinner, and the grid replaces it in place.
    function hasScheduleSkeleton() {
      return host.hasAttribute("data-skel") && !!host.querySelector(".svc-first-schedule[data-skel]");
    }
    // Los pasos con una foto de la orden al costado (pantalla de duda, confirmá)
    // necesitan más ancho que el resto del wizard para que la foto se lea de
    // verdad en desktop; el resto de los pasos vuelve al ancho angosto normal.
    // "full": the page's own content width, the same right edge as every
    // other page (the slot grid; hr-patient review 15.11, #20).
    function widenHost(px) { host.style.maxWidth = px === "full" ? "none" : px ? px + "px" : ""; }
    /* Confirmá es una página blanca con un solo nivel de recuadros: la
       tarjeta del turno (responsable del producto, 2026-10-27). El fondo es el del <body>, así
       que el paso lo pide con una clase y cualquier otro paso la saca. */
    function paginaBlanca(on) {
      var b = typeof document !== "undefined" && document.body;
      if (b && b.classList) b.classList.toggle("wz-pagina-blanca", !!on);
    }

    /* ---------- arranque sin parpadeo (responsable del producto, 2026-07-27) ----------
       Llegar con el turno ya elegido (?slot=) y la sesión abierta significa que
       los pasos "Cuándo" y "Tu cuenta" se resuelven SOLOS: la persona no toca
       nada, sólo espera dos fetches. Pintar el cromo completo de cada uno de
       esos pasos (título + contador + spinner propio) hacía aparecer dos
       pantallas enteras durante una fracción de segundo antes de Confirmá.
       Mientras el wizard avanza sin pedirle nada a nadie se muestra UNA sola
       pantalla de espera y el título de la página no cambia; el primer paso
       que de verdad necesita a la persona la reemplaza. Todo paso que pinta
       pasa por stepHeader(), así que ahí se apaga el modo espera. */
    // a move with its time chosen (J34) confirms straight away too
    var avanzandoSolo = !!slotParam() && (MODE === "turno" || ELEGIR_PRIMERO || !!ordenPrecargada || !!CAMBIO);
    function pantallaEspera() {
      if (!avanzandoSolo) return false;
      if (!host.querySelector(".wz-boot")) {
        host.innerHTML = '<div class="sec"><div class="wz-card wz-boot">' +
          '<div class="wz-spin"><i></i> ' + T("service.wait.preparing", null, "Preparando tu solicitud…") + '</div></div></div>';
      }
      return true;
    }

    /* Lo que el arranque automático va a necesitar sí o sí, pedido EN PARALELO
       con los turnos en vez de en cadena: sin esto la espera era la suma de
       tres viajes al servidor (turnos → sesión → personas a cargo). */
    var sesionPrefetch = null, depsPrefetch = null;
    function fetchSesion() {
      return fetch("/api/account/me", { credentials: "include" })
        .then(function (r) { return r.ok ? r.json().catch(function () { return null; }) : null; })
        .catch(function () { return null; });
    }

    /* ---------- historial: cada pantalla del wizard es un back-stop real
       (the product owner, 2026-07-15: "check that the back button works for all the
       wizard steps"). La MISMA url (nunca cambia dentro del wizard, salvo el
       cambio de centro): la primera pantalla reemplaza la entrada de la
       navegación real (replaceState), cada pantalla NUEVA suma una entrada
       (pushState), un refresco de la MISMA pantalla (ej. re-render tras
       editar un campo) no suma nada. popstate vuelve a invocar la función del
       paso — todo lo que necesita ya vive en `wiz`, sin volver a pedirle nada
       al servidor salvo turnos (cacheados en wiz.turnosData). El envío final
       usa replaceState (no pushState): "Atrás" desde "Solicitud enviada"
       nunca puede reaparecer en Confirmá con el botón Enviar habilitado. */
    var currentStep = null, historyInited = false, replaying = false;
    var coverageDispose = null, receiptHistory = null;
    function disposeCoverage() { if (coverageDispose) coverageDispose(); coverageDispose = null; }
    function setStep(name) {
      if (name !== "success") disposeCoverage();
      if (replaying) { currentStep = name; return; }
      if (name === currentStep) return;
      currentStep = name;
      var url = location.pathname + location.search;
      try {
        if (!historyInited) { historyInited = true; history.replaceState({ wzStep: name }, "", url); }
        else history.pushState({ wzStep: name }, "", url);
      } catch (e) {}
    }
    function markSuccess() {
      currentStep = "success";
      if (replaying) return;
      try { history.replaceState({ wzStep: "success", wzRequestId: Number((wiz.successResp || {}).id) || null }, "", location.pathname + location.search); } catch (e) {}
    }
    function replayStep(name) {
      replaying = true;
      // When going back to a step before slots, clear the ?slot= parameter (issue 4)
      if (name !== "slots" && slotParam()) {
        recordarSlotEnUrl(null, null);
      }
      try {
        switch (name) {
          case "orden": stepOrden(); break;
          case "no-orden": stepNoOrden(); break;
          case "doc-dudoso": stepDocDudoso(); break;
          case "slots": if (wiz.turnosData && !grillaVencida(wiz.turnosData)) renderSlots(wiz.turnosData); else stepHorario(); break;
          case "franja": stepFranja(); break;
          case "auth": mountAuth(); break;
          case "paciente-agregar":
            stepAgregarPaciente(function (dep) { if (dep) wiz.paciente = dep; stepConfirm(); });
            break;
          case "paciente-elegir":
            stepElegirPaciente(wiz.dependientes || [], function (dep) { elegirPaciente(dep); stepConfirm(); });
            break;
          case "ofrecer-hijo": stepOfrecerHijo(); break;
          case "confirm": stepConfirm(); break;
          case "cambio": if (cambio && wiz.slotDia && wiz.slotHora) stepCambio(); else stepHorario(); break;
          case "sin-horarios": sinHorariosCambio(); break;
          case "success": renderSuccess(); break;
          default: break;
        }
      } finally { replaying = false; }
    }
    window.addEventListener("popstate", function (e) {
      if (receiptHistory) { receiptHistory(e); return; }
      var st = e && e.state;
      if (st && st.wzStep) replayStep(st.wzStep);
    });

    var pasoPintado = null;
    function stepHeader(key) {
      var title = KEY_TITLE[key];
      var n = STEP_KEYS.indexOf(key) + 1;
      avanzandoSolo = false;  // esta pantalla la mira una persona: se acabó la espera
      // A new step opens at its title: «Continuar» at the foot of the long
      // case chat opened the upload step at the chat's offset, its title and
      // «Seguir sin la orden» above the screen (usability round 17, J3). A
      // repaint of the same step keeps the place.
      if (key !== pasoPintado && typeof window !== "undefined" && typeof window.scrollTo === "function") {
        window.scrollTo(0, 0);
      }
      pasoPintado = key;
      // El reloj del hold vive sólo en Confirmá: cualquier pintura lo apaga y
      // Confirmá lo vuelve a prender (si no, tickea contra un nodo que ya no está).
      holdTickerStop();
      var conMedico = turnoConTitulo(key);
      setTitle(conMedico || STEP_TITLE[key] || title);
      setTab(conMedico);
      setSub("");  // el paso que tenga subtítulo lo re-pone después
      // El contacto de escape vive adentro de la tarjeta sólo en Confirmá.
      ayudaEnShell(key !== "confirm");
      paginaBlanca(key === "confirm");
      /* "1 de 1" no informa nada. Two or more estimated interaction steps
         remain visible throughout; skipped transport/fetch stages never get
         their own circles. */
      if (STEP_KEYS.length < 2) { setSteps(""); return ""; }
      var items = "";
      for (var i = 1; i <= STEP_KEYS.length; i++) {
        var cls = i === n ? "on" : (i < n ? "done" : "");
        var mark = i < n ? CHECK_ICON : String(i);
        items += '<li class="wz-st ' + cls + '"><span class="wz-st-n">' + mark + "</span></li>";
      }
      setSteps('<ol class="wz-stepper" aria-label="' +
        esc(T("service.step.aria", { n: n, total: STEP_KEYS.length }, "Paso {n} de {total}")) +
        '">' + items + "</ol>");
      return "";  // el contador ya no vive dentro del cuerpo (#svc-steps al lado del título)
    }

    /* ---------- utilidades de nombre / teléfono / dni ---------- */
    function splitNombre(full) { return L.splitNombre(full); }
    function normPhone(s) { return L.normPhone(s); }
    function onlyDigits(s) { return Format.digits(s); }
    function formatDni(s) {
      return Format.dni(s);
    }
    /* Cómo se escribe un teléfono lo decide format.mjs para TODO el sitio
       (responsable del producto, 2026-07-28) — el wizard tenía su propia versión, que era la
       quinta copia y además cortaba el característico en 4 dígitos siempre.
       El primer render espera formatLista, así que no existe una copia local. */
    function formatPhone(s) {
      return Format.telTexto(s);
    }

    function ageSignature(s) { return L.ageSignature(s); }
    function equivalentCentros() {
      return Promise.all([fetchServicios(), fetchCentros()]).then(function (all) {
        var servicios = all[0], centros = all[1], bySlug = {}, seen = {};
        centros.forEach(function (c) { bySlug[c.slug] = c; });
        return servicios.filter(function (s) {
          if (!s || s.id === servicio.id || s.modo !== servicio.modo || ageSignature(s) !== ageSignature(servicio)) return false;
          if (normTxt(s.nombre) !== normTxt(servicio.nombre)) return false;
          var same = !servicio.cluster || !s.cluster || s.cluster === servicio.cluster;
          if (!same || seen[s.centro]) return false;
          seen[s.centro] = true;
          return true;
        }).map(function (s) { return { servicio: s, centro: bySlug[s.centro] || { slug: s.centro, name: s.centro } }; });
      });
    }
    function setServicioCentro(nextServicio, nextCentro) {
      servicio = nextServicio;
      paginaDelChat(null);
      centro = nextCentro || {};
      centroNombre = centro.name || "";
      // the room read for the first service is not the other center's room
      data.consultorio = "";
      var crumb = document.querySelector(".svc-crumb"), serviceHref = "/service/" + encodeURIComponent(servicio.id), centroHref = "/center/" + encodeURIComponent(centro.slug || servicio.centro || "");
      var cluster = data.cluster || {}, clusterHref = "/d/" + encodeURIComponent(servicio.cluster || cluster.id || "");
      // an area named like its center is said once (site_page_service._service_breadcrumb)
      var areaIsCenter = mismoNombre(cluster.nombre, centroNombre);
      var areaNombre = areaIsCenter ? "" : cluster.nombre;
      if (crumb) {
        crumb.innerHTML = (centroNombre ? '<a href="' + esc(centroHref) + '">' + esc(centroNombre) + "</a>" : "") +
          (centroNombre ? ' <span class="svc-crumb-sep">›</span> ' : "") +
          (areaNombre ? '<a href="' + esc(clusterHref) + '">' + esc(areaNombre) + "</a>" : "") +
          (areaNombre ? ' <span class="svc-crumb-sep">›</span> ' : "") +
          '<a href="' + esc(serviceHref) + '">' + esc(servicioNombre()) + "</a>";
      }
      // replaceState con state:null pisaría el wzStep de la entrada actual
      // (quedaría un back-stop mudo, sin pantalla que reproducir al volver) —
      // se preserva el paso en curso, sólo cambia la URL al nuevo centro.
      try { window.history.replaceState({ wzStep: currentStep }, "", serviceHref + "/turno"); } catch (e) {}
    }

    function buildPrefill() {
      // La orden puede pertenecer a un hijo. Nunca usar su identidad para crear
      // accidentalmente la cuenta del adulto; el titular se prellena sólo con
      // lo que este navegador ya conoce.
      var p = {};
      var ident = loadIdent();
      ["dni", "nombre", "apellido", "nacimiento", "sexo", "contacto"].forEach(function (k) {
        if (ident[k]) p[k] = ident[k];
      });
      return p;
    }

    /* =================== PASO 1 · Tu orden =================== */
    /* Control de subida ÚNICO (wizard-design regla 6): el mismo markup en el
       paso 1 y en la pantalla de duda — vive en wz-upload.js (compartido con
       preparacion.js), acá sólo se invoca. */
    function uploadZoneHtml() {
      return zoneHtml();
    }
    function wireUploadZone() {
      // /api/analyze-order está detrás de abuso.py: sin widget montado, el
      // análisis se come un 403 y la IA queda muerta en producción. Montarlo
      // antes de entregar el archivo retenido también conserva su nodo: analyze
      // reemplaza host.innerHTML de forma síncrona.
      var ts = $("#wz-ts", host);
      // Every step replaces host.innerHTML. Keep the exact rendered upload
      // step that started this mount, so a delayed provider result cannot
      // paint recovery or submit a file after the user left it.
      var uploadStep = host.firstElementChild;
      var mountFailed = false;
      var mountPending = false;
      var pendingAtMount = null;
      function uploadStepIsCurrent() {
        return !!(uploadStep && host.contains(uploadStep) && ts &&
          ts.isConnected && uploadStep.contains(ts));
      }
      function mountTurnstile() {
        if (!ts || !TS) return Promise.resolve(false);
        try { return Promise.resolve(TS.mount(ts)); }
        catch (e) { return Promise.resolve(false); }
      }
      var turnstileReady = mountTurnstile();
      var tickWait = 0;
      function showTurnstileMountError(msg) {
        var result = $("#wz-result", host);
        if (!result) {
          result = document.createElement("div");
          result.id = "wz-result";
          host.appendChild(result);
        }
        result.innerHTML = '<div class="wz-warn" role="alert">' +
          esc(msg || T("service.analyze.turnstile_fail", null, "No pudimos verificar que sos una persona. Volvé a subir la orden.")) + "</div>";
      }
      // Round 21 J6: Cloudflare asked for its checkbox and the patient read
      // «subí la orden de nuevo». The file stays chosen: once the box is
      // ticked, the order is read with no second upload.
      function waitForTick(file) {
        var mine = ++tickWait;
        showTurnstileMountError(T("service.analyze.turnstile_tick", null,
          "Marcá la casilla de verificación para confirmar que sos una persona. Tu orden ya está cargada."));
        TS.token(180000).then(function (t) {
          if (mine !== tickWait || !uploadStepIsCurrent()) return;
          if (t) { analyze(file, t); return; }
          // The box was never ticked: the usual error, and a fresh widget to try again.
          showTurnstileMountError();
          TS.reset();
        });
      }
      function analyzeWhenReady(file) {
        if (!file || !uploadStepIsCurrent()) return;
        // A native chooser can deliver several change/paste events before
        // Turnstile finishes mounting. One analysis is enough: the newest
        // file is the user's current choice.
        pendingAtMount = file;
        tickWait++;
        if (mountPending) return;
        mountPending = true;
        if (mountFailed) {
          mountFailed = false;
          turnstileReady = mountTurnstile();
        }
        turnstileReady.then(async function (mounted) {
          mountPending = false;
          var currentFile = pendingAtMount;
          pendingAtMount = null;
          if (!currentFile || !uploadStepIsCurrent()) return;
          if (TS && TS.activo() && !mounted) {
            mountFailed = true;
            showTurnstileMountError();
            return;
          }
          mountPending = true;
          try {
            var tsToken = TS ? await TS.requireToken({onWait:function() {
              var result = $("#wz-result", host);
              if (result && uploadStepIsCurrent()) result.textContent = T("account.form.verifying", null, "Verificando…");
            }}) : "";
            if (uploadStepIsCurrent()) analyze(pendingAtMount || currentFile, tsToken);
          } catch (e) {
            var waiting = pendingAtMount || currentFile;
            if (TS && mounted && uploadStepIsCurrent()) waitForTick(waiting);
            else {
              if (uploadStepIsCurrent()) showTurnstileMountError();
              if (TS) TS.reset();
            }
          } finally { mountPending = false; pendingAtMount = null; }
        });
      }
      wireUploadControl(host, analyzeWhenReady);
      // A file the patient chose anew wins: the one kept for the retry is dropped with it.
      var retryFile = takeTurnstileRetry();
      var queued = takePendingUploadFile() || retryFile;
      if (queued) analyzeWhenReady(queued);
    }
    var TS_BOX = '<div id="wz-ts" style="margin-top:16px;display:none;"></div>';

    function stepOrden() {
      ensureStep("orden");
      setStep("orden");
      widenHost(0);
      // The server may have painted the schedule first (?order= that this
      // browser cannot prove): its reservation is not the upload's.
      finishScheduleBoot();
      // A chooser the patient already opened on the server-painted input
      // answers to that node: carry it into the zone rendered below.
      var paintedInput = $("#wz-file[data-first-paint]", host);
      host.innerHTML =
        '<div class="sec">' + stepHeader("orden") +
        uploadZoneHtml() +
        TS_BOX +
        (PAIR_DESK ? pairShellHtml() : "") +
        (PAIR ? "" : casoSinOrden()
          // the case is already written: going on without the paper sends it
          // as it is (round 14, J5), never the «you need an order» remedy
          ? '<a class="wz-altcard" id="wz-sinorden" href="#" role="button">' +
              '<span class="wz-altcard-txt">' +
                '<span class="wz-altcard-t">' + T("service.order.case_skip", null, "Seguir sin la orden") + "</span>" +
              "</span>" + SVG_CHEV +
            "</a>"
          : '<a class="wz-altcard" id="wz-noorden" href="#" role="button">' +
          '<span class="wz-altcard-txt">' +
            '<span class="wz-altcard-t">' + T("service.order.dont_have", null, "No tengo la orden todavía") + '</span>' +
            '<span class="wz-altcard-s">' + T("service.order.explain", null, "Te explico cómo conseguirla") + '</span>' +
          "</span>" + SVG_CHEV +
        "</a>") +
        '<div id="wz-result"></div>' +
        (PAIR ? "" : '<div id="wz-orden-prep" style="margin-top:24px;"></div>') + '</div>';
      setSub(PAIR ? T("service.pair.phone_sub", null, "Después seguís en la computadora.") : subOrden());
      adoptPaintedInput(host, paintedInput);
      wireUploadZone();
      var sinOrden = $("#wz-sinorden", host);
      if (sinOrden) sinOrden.addEventListener("click", function (e) { e.preventDefault(); stepCuenta(); });
      var noOrden = $("#wz-noorden", host);
      if (noOrden) noOrden.addEventListener("click", function (e) { e.preventDefault(); stepNoOrden(); });
      if (PAIR_DESK) pairStart();
      if (!PAIR) ordenPrep();
    }
    /* «Cómo prepararte» of this service under the upload, when the service has
       a guide: the patient reads the fasting before looking for the paper, not
       only after sending. No guide, no card (never the "the center will tell
       you" line here), and the phone half of a pairing only takes the photo. */
    function ordenPrep() {
      loadPrep().then(function () {
        var box = $("#wz-orden-prep", host);
        if (!box || currentStep !== "orden") return;
        var entry = prepFor(null, servicio, centroAnimales());
        // Shown under the upload of an order: the order's fasting wins (round 8 J104).
        if (entry) box.innerHTML = prepCardHtml(Prep ? Prep.paraModo(entry, servicio && servicio.modo, servicio) : entry, true);
      });
    }

    /* ---- The computer's code: the phone takes the photo, the computer goes on ----
       One pairing per visit, reused while it has more than a minute left; a
       quiet poll while this step is on screen; an expired code is replaced
       without a word; a code that cannot be made simply is not shown. */
    var pairTimer = null;
    function pairRemove() {
      var el = $("#wz-pair", host);
      if (el && el.parentNode) el.parentNode.removeChild(el);
    }
    // The same markup as the first paint (site_page_service._phone_pair_shell):
    // the code and the link fill fixed boxes, so nothing below moves.
    function pairShellHtml() {
      return '<div class="wz-pair" id="wz-pair"><div class="wz-pair-qr" aria-hidden="true"></div>' +
        '<div class="wz-pair-txt">' +
          "<p>" + esc(T("service.pair.desk_lead", null, "Si la tenés en papel, sacale una foto con el celular: apuntá la cámara a este código.")) + "</p>" +
          "<p>" + esc(T("service.pair.desk_link", null, "O abrí este enlace en el celular:")) + "</p>" +
          '<p class="wz-pair-url"><a class="wz-pair-link"></a></p>' +
        "</div></div>";
    }
    function pairPaint(el, p) {
      var qr = $(".wz-pair-qr", el), link = $(".wz-pair-link", el);
      if (qr) qr.innerHTML = p.qr_svg;  // server-made SVG (segno), never patient input
      if (link) { link.setAttribute("href", p.link); link.textContent = p.link_text; }
    }
    // What the server holds for this computer's code: {state: waiting|ready|expired}.
    function pairAsk(p) {
      return fetch("/api/order-pairing/" + encodeURIComponent(p.code) + "/status", {
        method: "POST", credentials: "include", headers: analyzeHeaders(),
        body: JSON.stringify({ desk: p.desk })
      }).then(function (r) { return r.ok ? r.json() : {}; });
    }
    function pairStart() {
      var el = $("#wz-pair", host);
      if (!el) return;
      var p = wiz.pair;
      // The phone's order came while this step was off screen: it is taken now.
      if (p && p.ready) { wiz.pair = null; pairAdopt(p.ready); return; }
      if (p && p.until - Date.now() > 60000) { pairPaint(el, p); pairPoll(); return; }
      // A code about to expire may already carry the order: ask before replacing it.
      if (p) {
        pairAsk(p).then(function (j) {
          if (wiz.pair !== p) return;
          if (j && j.state === "ready") p.ready = j; else wiz.pair = null;
          pairStart();
        }).catch(function () { if (wiz.pair === p) { wiz.pair = null; pairStart(); } });
        return;
      }
      fetch("/api/order-pairing", {
        method: "POST", credentials: "include", headers: analyzeHeaders(),
        body: JSON.stringify({ servicio_id: servicio.id })
      }).then(function (r) { return r.ok ? r.json() : null; }).then(function (j) {
        var now = $("#wz-pair", host);
        if (!now) return;
        if (!j || !j.ok || !j.code || !j.qr_svg) { pairRemove(); return; }
        wiz.pair = { code: j.code, desk: j.desk, link: j.link, link_text: j.link_text, qr_svg: j.qr_svg,
          until: Date.now() + (j.expires_in || 0) * 1000 };
        pairPaint(now, wiz.pair);
        pairPoll();
      }).catch(pairRemove);
    }
    function pairPoll() {
      if (pairTimer) clearTimeout(pairTimer);
      pairTimer = setTimeout(pairTick, 3000);
    }
    function pairTick() {
      pairTimer = null;
      var p = wiz.pair;
      if (!p || !$("#wz-pair", host)) return;  // the step was left: stop
      if (document.hidden) { pairPoll(); return; }
      pairAsk(p).then(function (j) {
        if (wiz.pair !== p) return;
        // An answer that finds the step gone keeps the order for the next entry.
        if (j && j.state === "ready") {
          p.ready = j;
          if ($("#wz-pair", host)) { wiz.pair = null; pairAdopt(j); }
          return;
        }
        if (!$("#wz-pair", host)) return;
        if ((j && j.state === "expired") || p.until <= Date.now()) { wiz.pair = null; pairStart(); return; }
        pairPoll();
      }).catch(pairPoll);
    }
    // The phone's order becomes this computer's exactly as its own upload would.
    function pairAdopt(j) {
      wiz.token = j.token || null;
      wiz.ai = j.ai || null;
      wiz.ordenFilename = j.filename || null;
      wiz.ordenRaw = null; wiz.ordenPreview = null; wiz.ordenNoEsFoto = null;
      var ai = wiz.ai || {};
      if (!j.confirmed && ai.documento && ai.documento.es_orden === false) stepDocDudoso();
      else { guardarOrdenHandoff(); afterOrden(); }
    }

    /* An accepted order: the computer goes on; the phone hands it back. */
    function ordenAceptada(confirmed) {
      if (PAIR) { pairAttach(!!confirmed); return; }
      wiz.pair = null;  // this computer's own order: the phone's code is over
      guardarOrdenHandoff();
      afterOrden();
    }
    /* The phone has nothing to hand back without the stored order's token. It
       is missing when /api/analyze-order answered without one — a file over
       the size limit (413), one that is not an image or a PDF (400), a save
       that failed or a gateway error — or when the request never arrived. The
       computer goes on regardless (it sends the file again with the request);
       the phone says what to do next. */
    function pairSinGuardar(status) {
      if (status === 413) return T("service.pair.too_large", null, "Esa foto pesa demasiado. Sacala de nuevo con la cámara del celular, sin zoom.");
      if (status === 400) return T("service.analyze.cant_read", null, "No pudimos leer el archivo. Probá con otra foto.");
      return T("service.pair.order_missing", null, "No pudimos guardar la foto. Sacala de nuevo.");
    }
    function pairSinConexion() {
      return T("service.pair.no_connection", null, "El celular no tiene conexión. Revisá el wifi o los datos y sacá la foto de nuevo.");
    }
    function pairAttach(confirmed) {
      var missing = pairSinGuardar(0);
      if (!wiz.token) { showUploadError(missing); return; }
      fetch("/api/order-pairing/" + encodeURIComponent(PAIR) + "/order", {
        method: "POST", credentials: "include", headers: analyzeHeaders(),
        body: JSON.stringify({ token: wiz.token, confirmed: confirmed })
      }).then(function (r) {
        return r.json().catch(function () { return {}; }).then(function (j) { return { ok: r.ok, status: r.status, j: j || {} }; });
      }).then(function (res) {
        if (res.ok && res.j.ok) {
          pairEnd(T("service.pair.done_title", null, "Listo — seguí en la computadora"),
            T("service.pair.done_text", null, "La orden ya está en la computadora. Podés cerrar esta página."));
          return;
        }
        if (res.j.error === "pair_expired" || res.j.error === "pair_used") {
          pairEnd(T("service.pair.expired_title", null, "Ese código venció"),
            T("service.pair.expired_next", null, "Volvé a la computadora y escaneá el nuevo."));
          return;
        }
        showUploadError(res.j.mensaje || missing);
      }).catch(function () { showUploadError(pairSinConexion()); });
    }
    function pairEnd(title, text) {
      setTitle(title);
      setTab(title);
      setSteps("");
      setSub("");
      host.innerHTML = '<div class="sec"><p class="wz-pair-end">' + esc(text) + "</p></div>";
    }

    /* ---- Explicador: "No tengo la orden todavía" → cómo pedir la derivación ---- */
    function stepNoOrden() {
      // The time taken on arrival goes back to the agenda: nobody is booking it.
      if (slotPrevio) { slotPrevio = false; olvidarSlot(); holdLiberar(); }
      setStep("no-orden");
      widenHost(0);
      var svc = servicio.nombre || T("service.order.generic_study", null, "el estudio");
      var svcLow = svc.charAt(0).toLowerCase() + svc.slice(1);
      var clinicoHref = data.clinico_href || (centro.slug ? "/center/" + centro.slug : "/");
      function step(n, inner) {
        return '<div class="wz-step"><div class="wz-step-n">' + n + '</div><div class="wz-step-t">' + inner + "</div></div>";
      }
      setTitle(T("service.order.need_title", null, "Necesitás una orden médica"));
      setSteps("");
      var svcEsc = esc(svcLow);
      // One whole phrase with the service's name as the catalog writes it:
      // «Para hacerte la {svc}» glued an article to any name («hacerte la
      // dermatología», usability round 38, J11).
      setSub(servicio.nombre
        ? T("service.order.need_sub_book", { service: esc(servicio.nombre) },
          "Para pedir un turno de {service}, primero un médico de Medicina General tiene que darte la orden de derivación. Es rápido:")
        : T("service.order.need_sub_this", null,
          "Para pedir este turno, primero un médico de Medicina General tiene que darte la orden de derivación. Es rápido:"));
      // A service of the same need at this centre that asks for no order
      // comes first, Medicina General stays below it (usability round 46, J4:
      // Ginecología y Obstetricia sent a pregnant patient for a referral while
      // Control prenatal, there, needed none). site_page_service.no_order_sibling.
      var sib = data.sin_orden && data.sin_orden.href ? data.sin_orden : null;
      // its line and its button together, above the steps toward the order
      var sibHtml = sib
        ? '<p>' + T("service.order.sibling_line", { service: "<b>" + esc(sib.nombre) + "</b>" },
            "{service}, en este mismo centro, no pide orden.") + "</p>" +
          '<div class="wz-btnstack"><a class="wz-cta-lg" href="' + esc(sib.href) + '">' +
            T("service.order.book_sibling", { service: esc(sib.nombre) }, "Sacar turno de {service}") + "</a></div>"
        : "";
      host.innerHTML =
        '<div class="sec">' + sibHtml +
        '<div class="wz-steplist">' +
          step(1, T("service.order.step1", null, "Sacá un turno con <b>Medicina General</b>.")) +
          step(2, T("service.order.step2", { svc: svcEsc }, "Pedile la <b>orden para {svc}</b>.")) +
          step(3, T("service.order.step3", null, "Volvé acá y <b>subí la orden</b>.")) +
        "</div>" +
        '<div class="wz-btnstack">' +
          '<a class="' + (sib ? "wz-cta-sec" : "wz-cta-lg") + '" href="' + esc(clinicoHref) + '">' + T("service.order.book_general", null, "Sacar turno con Medicina General") + '</a>' +
          '<button type="button" class="wz-cta-sec" id="wz-hasorden">' + T("service.order.have_it", null, "Ya tengo la orden") + '</button>' +
        "</div></div>";
      $("#wz-hasorden", host).addEventListener("click", stepOrden);
    }

    function analyze(file, tsToken) {
      // El análisis REEMPLAZA el paso (wizard-design regla 3): nada se apila
      // debajo del control que lo produjo.
      host.innerHTML =
        '<div class="sec"><div class="wz-processing" role="status" aria-live="polite">' +
          '<div class="wz-processing-sheet" aria-hidden="true"></div>' +
          '<p class="wz-processing-h">' + T("service.analyze.reading", null, "Estamos leyendo tu orden") + '</p>' +
          '<p class="wz-processing-p">' + T("service.analyze.checking", null, "Revisamos los datos y el estudio pedido. Puede tardar unos segundos.") + '</p>' +
        "</div></div>";
      fileToOrden(file).then(function (orden) {
        if (!orden) { showUploadError(T("service.analyze.cant_read", null, "No pudimos leer el archivo. Probá con otra foto.")); return null; }
        wiz.ordenRaw = orden;
        wiz.ordenFilename = orden.filename;
        wiz.ordenPreview = /^image\//.test(orden.mime) ? ("data:" + orden.mime + ";base64," + orden.data_b64) : null;
        return Promise.resolve(tsToken).then(function (tsToken) {
          return fetch("/api/analyze-order", {
            method: "POST", headers: analyzeHeaders(),
            body: JSON.stringify({
              servicio_id: servicio.id, especialidad: servicio.nombre,
              orden: orden, turnstile_token: tsToken
            })
          });
        }).then(function (r) {
          return r.json().catch(function () { return {}; }).then(function (j) { return { ok: r.ok, status: r.status, j: j }; });
        });
      }).then(function (res) {
        if (!res) return;
        // Errores del GATE (no de la IA): se los mostramos y reintenta en el
        // mismo control. Tragárselos dejaba el análisis muerto sin que nadie
        // lo viera (docs/solutions/ai/turnstile-mata-el-analisis-de-orden.md).
        if (res.status === 403 && res.j && res.j.error === "turnstile") {
          if (TS) TS.reset();
          // One automatic second try with the same file and a fresh token; a
          // second refusal asks for a new upload, never a loop.
          if (!turnstileRetried) { turnstileRetried = true; turnstileRetryFile = file; }
          showUploadError(T("service.analyze.turnstile_fail", null, "No pudimos verificar que sos una persona. Volvé a subir la orden."));
          return;
        }
        turnstileRetried = false;
        if (res.status === 429) {
          showUploadError((res.j && res.j.mensaje) || T("service.analyze.rate_limited", null, "Hiciste varias consultas seguidas. Esperá un rato y volvé a intentar."));
          return;
        }
        if (TS) TS.reset(); // el token es de un solo uso, aunque haya andado
        if (res.ok && res.j && res.j.ok) {
          wiz.token = res.j.token || null;
          wiz.ai = res.j.ai || null;
        } else {
          // el análisis falló (cuota/red): no bloqueamos ni se lo contamos al
          // paciente — la orden se guarda igual y una persona la revisa.
          wiz.token = null; wiz.ai = null;
        }
        // The phone only exists to hand the stored order back: without it, it
        // stays on the upload with the next thing to do.
        if (PAIR && !wiz.token) { showUploadError(pairSinGuardar(res.status)); return; }
        // Orden válida (o análisis no disponible) → DERECHO al paso siguiente
        // (wizard-design regla 4: sin pantalla intermedia de "esto leímos").
        // Sólo frenamos cuando el modelo SÍ leyó y no parece una orden médica.
        // El handoff se guarda cuando la orden queda ACEPTADA, no apenas se
        // analiza: un documento que frenó en la pantalla de duda todavía no es
        // la orden de nadie, y persistirlo haría que un refresh se la atribuya.
        var ai = wiz.ai || {};
        if (ai.documento && ai.documento.es_orden === false) stepDocDudoso();
        else ordenAceptada(false);
      }).catch(function () {
        wiz.token = null; wiz.ai = null;
        // The phone has nothing to hand back without its token: it tries again here.
        if (PAIR) showUploadError(pairSinConexion());
        else afterOrden();
      });
    }

    function showUploadError(msg) {
      var retry = !!turnstileRetryFile;
      stepOrden(); // mismo control para reintentar
      var result = $("#wz-result", host);
      if (result && !retry) result.innerHTML = '<div class="wz-warn" role="alert">' + esc(msg) + "</div>";
    }
    var turnstileRetryFile = null, turnstileRetried = false;
    function takeTurnstileRetry() {
      var f = turnstileRetryFile;
      turnstileRetryFile = null;
      return f;
    }

    /* ---- Pantalla de duda: el documento no parece una orden médica ----
       Sólo el mensaje + la preview (al costado en desktop) + 3 acciones:
       subir otra (MISMO control), "estoy seguro", "no tengo la orden".
       Sin filas de campos vacías, sin preparación, sin contactos. */
    function stepDocDudoso() {
      setStep("doc-dudoso");
      widenHost(wiz.ordenPreview ? 900 : 0);
      setTitle(T("service.doc.title", null, "¿Es la orden correcta?"));
      setSteps(""); setSub("");
      var tipo = wiz.ai && wiz.ai.documento && wiz.ai.documento.tipo;
      var tipoTexto = String(tipo || T("service.doc.unknown_type", null, "otro tipo de documento")).trim();
      var tipoConArticulo = /^(?:un|una|otro|otra)\b/i.test(tipoTexto)
        ? tipoTexto : "una " + tipoTexto;
      var tipoConArticuloHtml = "<strong>" + esc(tipoConArticulo) + "</strong>";
      host.innerHTML =
        '<div class="sec"><div class="wz-err' + (wiz.ordenPreview ? " wz-err--foto" : "") + '">' +
        '<div class="wz-warn">' + T("service.doc.warning", { tipo: tipoConArticuloHtml },
          "Este documento parece ser {tipo}, no una orden médica. Por favor, subí la orden médica.") + "</div>" +
        (wiz.ordenPreview ?
          '<a class="wz-err-img-btn" href="' + esc(wiz.ordenPreview) + '" download="order-image" aria-label="' + esc(T("service.doc.zoom_aria", null, "Ampliar lo que subiste")) + '" ' +
            'data-photozoom data-photozoom-src="' + esc(wiz.ordenPreview) + '" data-photozoom-alt="' + esc(T("service.doc.zoom_alt", null, "Lo que subiste")) + '">' +
            '<img class="wz-err-img" src="' + esc(wiz.ordenPreview) + '" alt="' + esc(T("service.doc.zoom_alt", null, "Lo que subiste")) + '"></a>' : "") +
        '<div class="wz-err-act">' +
          uploadZoneHtml() + TS_BOX +
          '<div class="wz-btnstack">' +
            '<button type="button" class="wz-cta-sec" id="wz-seguro">' + T("service.doc.confirm_yes", null, "Estoy seguro: es la orden correcta") + '</button>' +
            (PAIR ? "" : '<button type="button" class="wz-cta-sec" id="wz-sinorden">' + T("service.doc.dont_have", null, "Todavía no tengo la orden") + '</button>') +
          "</div>" +
        "</div></div></div>";
      wireUploadZone();
      // "Estoy seguro": recién ahí ese documento pasa a ser SU orden.
      $("#wz-seguro", host).addEventListener("click", function () {
        ordenAceptada(true);
      });
      if (!PAIR) $("#wz-sinorden", host).addEventListener("click", function () {
        wiz.ai = null; wiz.token = null; wiz.ordenRaw = null; wiz.ordenPreview = null; wiz.ordenFilename = null; wiz.ordenNoEsFoto = null; olvidarOrdenHandoff();
        stepNoOrden();
      });
    }

    /* Fechas amigables (fechas.js / wizard-design regla 8): "Hoy" / "Mañana,
       miércoles 11" / "Martes 14 de julio" para MOSTRAR (mañana con su día:
       sobre las horas de la mañana «Mañana» solo se leía «a la mañana»);
       `larga` (siempre absoluta) para el texto que se GUARDA como
       preferencia — lo relativo se pudre en el admin. Un día de los próximos
       seis va sin el mes («Viernes 20»), como el botón de la banda (una sola
       regla del mes en todo el sitio, 2026-11-16). */
    var F = Dates;
    function friendlyDia(iso) { return L.friendlyDia(F, iso); }
    function slotGuardado(iso, hora) { return L.slotGuardado(F, iso, hora); }

    /* La agenda real (Mi Salud Digital) decide si mostramos turnos concretos o
       la preferencia por franja. Sin agenda online → franja (solicitud c/orden). */
    // Notificación de un solo uso que renderSlots muestra arriba de la grilla
    // (p.ej. "otra persona tomó ese horario") y se limpia sola al mostrarse.
    var horarioNotice = null;
    // A slot the person had chosen and lost (taken by someone else, or gone
    // from the agenda): the notice names it, and the grid opens on that day
    // so the neighbouring times are the first thing offered — never a reset
    // to the first day of the agenda.
    var diaPerdido = "";
    var DIAS_VISIBLES = 2;
    /* The booking limit, said over the grid BEFORE the person fills in the
       rest (usability round 5, J73): a signed-in patient who already holds
       as many open turnos of this service as one person may (`limite_turnos`,
       null when a doctor sets its own number) reads it here, with the way
       out — «Cambiar día» of the one they hold, «Mis turnos» — instead of
       finding out on Confirmar. It never blocks: the turno may be for a
       person in their care, and the server still decides. Read once. */
    var limiteLectura = null;
    function turnosAbiertos() {
      if (limiteLectura) return limiteLectura;
      var limite = Number(data.limite_turnos) || 0;
      if (!limite || CAMBIO || PAIR) return (limiteLectura = Promise.resolve(null));
      var dni = "";
      // The list only once a session with a DNI is known: an anonymous
      // visitor costs no request at all.
      limiteLectura = Promise.resolve(sesionPrefetch || fetchSesion())
        .then(function (j) {
          // /api/account/me answers {usuario: {...}}: one reader for it
          // (round 6 J82 — a top-level `dni` never existed, so the notice
          // never showed).
          var u = usuarioDe(j);
          dni = u && u.dni ? onlyDigits(u.dni) : "";
          if (!dni) return null;
          return fetch("/api/requests", { credentials: "same-origin" })
            .then(function (r) { return r.ok ? r.json() : null; });
        })
        .then(function (j) {
          return L.turnosAbiertosDe(j, dni, servicio.id, limite, onlyDigits);
        }).catch(function () { return null; });
      return limiteLectura;
    }
    /* A grid that names nobody, in a service two or more people attend: who
       they are, each a link to that person's own grid (usability study
       2026-11-28, J91 — a patient who wants a woman could not choose her).
       The rest of the query (an order token, a change) stays on the link. */
    function quienLink(medicoId, texto) {
      var q;
      try { q = new URLSearchParams(window.location.search); } catch (e) { q = null; }
      if (!q) return "";
      q.set("slots", "1");
      // «Cualquiera» on a move keeps an empty medico=, so the move does not
      // put the request's own doctor back on the grid (cambio flow below).
      if (medicoId) q.set("medico", medicoId); else if (q.has("change")) q.set("medico", ""); else q.delete("medico");
      q.delete("slot");
      return '<a class="stz-link" href="/service/' + encodeURIComponent(servicio.id) + "/book?" + esc(q.toString()) + '">' +
        esc(texto) + "</a>";
    }
    /* The days someone else attends and the marked person does not: the
       calendar of one person's grid greys them, and «Cualquiera» says how
       many it opens (usability round 28, J20 — a change of day opened on its
       doctor, whose calendar was mostly off, with no word that others attend
       the other days). From each person's days of the whole window (`dias`,
       what the calendar is drawn over), or their first days' hours in an
       older answer; 0 when they came without either. */
    function quienesHtml(gente, elegido) {
      if (!Array.isArray(gente) || gente.length < 2) return "";
      var enlace = quienLink;
      function diasDeMas() {
        var suyos = {}, otros = {};
        gente.forEach(function (p) {
          (Array.isArray(p.dias) ? p.dias : Array.isArray(p.horas) ? p.horas : []).forEach(function (h) {
            var dia = String(h).slice(0, 10);
            if (dia) (p.id === elegido ? suyos : otros)[dia] = true;
          });
        });
        return Object.keys(otros).filter(function (dia) { return !suyos[dia]; }).length;
      }
      // The grid opened for one person (search, «Más horarios», a move) marks
      // them and keeps the others and «Cualquiera» in reach (round 8 J108).
      var hayElegido = !!elegido && gente.some(function (p) { return p.id === elegido; });
      var links = gente.map(function (p) {
        if (hayElegido && p.id === elegido) return '<strong aria-current="true">' + esc(p.nombre) + "</strong>";
        return enlace(p.id, p.nombre);
      }).filter(Boolean);
      // With nobody chosen the grid is everyone's: «Cualquiera» is marked
      // from the first render, so the line says whose hours these are
      // (round 9, J123).
      var mas = hayElegido ? diasDeMas() : 0;
      if (hayElegido) {
        links.push(enlace("", mas
          ? Tn("service.slots.pick_any_more", mas, null, "Cualquiera ({n} día más)", "Cualquiera ({n} días más)")
          : T("service.slots.pick_any", null, "Cualquiera")));
      } else if (links.length) links.push('<strong aria-current="true">' + esc(T("service.slots.pick_any", null, "Cualquiera")) + "</strong>");
      links = links.filter(Boolean);
      if (!links.length) return "";
      return '<p class="wz-quienes">' + esc(T("service.slots.pick_doctor", null, "Podés elegir quién te atiende:")) + " " + links.join(", ") + "</p>";
    }
    /* «Cambiar día»: is the turno held to its own doctor? The screen offers
       exactly what the server takes (`booking_patient._reschedule_core`): a
       request, and a confirmed turno not yet in the EMR, move to any doctor
       who holds the new time; only a confirmed turno already in the EMR
       (`mismo_profesional` on the row, or the server's 409 of that name)
       stays with its own (usability round 24, J1 — the grid used to hold
       every confirmed turno to its doctor). Held is held whether the row
       names the doctor by id or by name only. */
    function cambioFijo() { return L.cambioFijo(cambio); }
    function mismaPersona(a, b) { return L.mismaPersona(a, b); }
    // Is this person the doctor of the turno being moved? By id; a turno
    // stored by name only compares names, as `_moved_to_doctor` does.
    function esSuMedico(id, nombre) { return L.esSuMedico(cambio, id, nombre); }
    /* The id of the doctor a held turno stays with, "" when the turno is not
       held or nobody of the grid is that doctor. A row with the name only
       gets the id the grid gives that name: the server keeps such a turno
       with the holder of the minute who bears the name, and the id sent
       with the hold and the move makes it pick that holder among several. */
    function medicoFijoDelCambio(d) { return L.medicoFijoDelCambio(cambio, d || wiz.turnosData || {}); }
    /* The blocks of a grid «Cambiar día» offers. A held turno gets only the
       minutes its own doctor really holds — the ones the server accepts:
       that doctor's named block, else the times of the unnamed grid that
       are theirs (the one person of the service, or the person's own
       `horas` in `profesionales`). A minute nobody is known to hold is not
       offered: the server would give it to whoever holds it and refuse. */
    function bloquesDelCambio(d) { return L.bloquesDelCambio(cambio, d, wiz.turnosData || {}); }
    // A held turno's grid is asked for its own doctor, whatever `medico=` the
    // link carried (by name when the row has no id: the server resolves both).
    // true = the grid on hand was someone else's.
    function fijarEnSuMedico() {
      var suyo = String(cambio.medico_asignado_id || cambio.medico_asignado || "");
      var otro = PREFERRED_MEDICO !== suyo;
      PREFERRED_MEDICO = suyo;
      ponerEnUrl("medico", null);
      return otro;
    }
    // Whose times a held turno moves among: the one sentence of the grid's
    // line and of the notice after the server's 409. "" = no name to say.
    function fraseSuMedico() {
      return cambio && cambio.medico_asignado
        ? T("service.change.same_doctor", { medico: cambio.medico_asignado },
            "Este turno se cambia solo a otro horario con {medico}.")
        : "";
    }
    // In the picker's place on such a turno, where the service has someone else.
    function soloSuMedicoHtml(gente) {
      var frase = fraseSuMedico();
      if (!Array.isArray(gente) || gente.length < 2 || !frase) return "";
      return '<p class="wz-quienes">' + esc(frase) + "</p>";
    }
    // The people whose own hours hold the picked time (server
    // `profesionales[].horas`); one without `horas` is taken to hold any.
    function quienesTienenLaHora() { return L.quienesTienenLaHora(PROFESIONALES, wiz.slotDia, wiz.slotHora); }
    /* Who a confirmed turno will be with after the move, when that is not its
       own doctor — what `_moved_to_doctor` will do. { nombre, id }: the block
       the time was picked in, else the one holder of an unnamed time
       (`wiz.slotUnico`, set by the card), else the doctor the slot hold named.
       { centro: true }: several hold the time, its own doctor is not one of
       them and nobody is named (a service the desk confirms: the hold names
       nobody) — the server gives it to one of them. null: it keeps its own
       (a held turno always; an unnamed time its own doctor holds too). */
    function medicoNuevoDelCambio() { return L.medicoNuevoDelCambio(cambio, wiz, PROFESIONALES); }
    // «Jueves 3, 08:00» of a held turno, in the installation's time: the
    // approved time, else the one asked for, else the hold; "" when none.
    function cuandoDe(it) { return L.cuandoDe(Dates, it); }
    function paredDe(it) { return L.paredDe(Dates, it); }
    function limiteAvisoHtml(info, enBoton) {
      var nombre = servicioNombre();
      var uno = info.abiertas.length === 1 ? info.abiertas[0] : null;
      // The notice names the turno she holds (round 7 J95): day, time and
      // who attends — not a generic «tu turno». A request not yet confirmed
      // says what she asked for, never «tu turno».
      var cuando = info.limite === 1 ? cuandoDe(uno) : "";
      var texto = L.limiteTexto(info, nombre, cuando, T);
      var links = [];
      // The same turno «Mis turnos» offers to move: ahead, with a day and a
      // time. On Confirmá it is the main button instead (round 9, J120).
      var cambio = cambioDelLimite(info);
      // enBoton: the href the main button already carries — not repeated.
      if (cambio && cambio !== enBoton) {
        links.push('<a class="stz-link" href="' + esc(cambio) + '">' + esc(T("service.slots.limit_change_day", null, "Cambiar día u hora")) + "</a>");
      }
      if (enBoton !== "/account#turnos") {
        links.push('<a class="stz-link" href="/account#turnos">' + esc(T("service.slots.limit_my_turnos", null, "Mis turnos")) + "</a>");
      }
      return esc(texto) + (links.length ? " " + links.join(", ") : "");
    }
    // Where «Cambiar día» of the one held turno leads, or "" (several held,
    // one imported from HSI, one past, one with no day yet).
    function cambioDelLimite(info) { return L.cambioDelLimite(info, servicio.id); }
    // The main button names the turno it moves: «Cambiar tu turno del lunes
    // 30», not a bare «Cambiar día» under a time she cannot ask for (J2).
    function textoCambioDelLimite(info) { return L.textoCambioDelLimite(Dates, info, T); }
    // On Confirmá the time she just chose is where the held turno moves: the
    // button names it and the change screen opens on it, with the same doctor
    // (usability round 11, J16) — not a grid that forgot both.
    function elegidoDelLimite() { return L.elegidoDelLimite(wiz); }
    function cambioAlElegido(cambio, el) { return L.cambioAlElegido(cambio, el); }
    function textoMoverAlElegido(el) { return L.textoMoverAlElegido(Dates, el, T); }
    function mostrarLimite(dest) {
      // The notice says the held turno's day: the dates module first.
      Promise.all([turnosAbiertos(), datesLista]).then(function (r) {
        var info = r[0];
        if (!info || !dest || dest.isConnected === false || $(".wz-limite-aviso", dest)) return;
        // Over the grid; on Confirmá when the time came picked from a doctor's
        // page or a search row, which skip the grid (usability round 8 J107).
        var card = $(".wz-card--slots", dest) || $(".wz-confirm-main", dest);
        if (!card) return;
        var enConfirma = /\bwz-confirm-main\b/.test(String(card.className || ""));
        // On Confirmá a send that the limit refuses is not offered: the main
        // button moves the turno she holds, or opens her turnos (round 9, J120).
        var envio = enConfirma ? $("#wz-send", dest) : null;
        var cambio = cambioDelLimite(info);
        var elegido = envio && cambio ? elegidoDelLimite() : null;
        var destino = elegido ? cambioAlElegido(cambio, elegido) : cambio;
        var p = document.createElement("p");
        p.className = "wz-limite-aviso";
        // With the chosen time on the button, «Cambiar día» stays as the way
        // to another day; without it the button already is that link.
        p.innerHTML = limiteAvisoHtml(info, envio ? (destino || "/account#turnos") : "");
        // On Confirmá the turno she holds is the main card: the time the
        // limit refuses is not shown as if it could be asked for (round 10, J2).
        var bloqueado = enConfirma ? $(".wz-turno-card", card) : null;
        if (bloqueado && bloqueado.parentNode) {
          p.className += " wz-limite-aviso--main";
          bloqueado.parentNode.replaceChild(p, bloqueado);
        } else if (enConfirma) card.insertBefore(p, card.firstChild || null);
        else card.parentNode.insertBefore(p, card);
        if (envio && envio.parentNode) {
          var a = document.createElement("a");
          a.className = "wz-cta-lg wz-cta-send";
          a.id = "wz-limit-cta";
          a.href = destino || "/account#turnos";
          a.innerHTML = "<span>" + esc(elegido ? textoMoverAlElegido(elegido) : cambio ? textoCambioDelLimite(info)
            : T("service.slots.limit_my_turnos", null, "Mis turnos")) + "</span>";
          envio.parentNode.replaceChild(a, envio);
        }
      });
    }
    function perdido(dia, hora, motivo, texto) {
      diaPerdido = dia || "";
      var when = dia ? slotGuardado(dia, hora) : "";
      // The server's own answer (a time that passed names the next free one).
      if (texto) {
        horarioNotice = texto;
      } else if (motivo === "taken") {
        horarioNotice = when
          ? T("service.slots.notice_taken_when", { when: when }, "{when}: otra persona acaba de tomar ese turno. Elegí otro horario de ese día o de los siguientes.")
          : T("service.slots.notice_taken", null, "Ese horario lo acaba de tomar otra persona. Elegí otro.");
      } else {
        horarioNotice = when
          ? T("service.slots.notice_gone_when", { when: when }, "{when}: ese turno ya no está libre. Elegí otro horario de ese día o de los siguientes.")
          : T("service.slots.notice_gone", null, "El horario que habías elegido ya no está disponible. Elegí otro.");
      }
    }
    /* A refusal from the server (a time that passed, a day the agenda does
       not open yet) that names the next free time keeps it apart: `proximo`
       {dia, hora, cuando}, `detalle_corto` without that sentence, `accion.url`
       the link that picks it (booking_horizon._offer_next). */
    function avisoDelServidor(j) {
      j = j || {};
      if (!j.proximo || !j.detalle_corto) return j.detalle || "";
      return { texto: j.detalle || "", corto: j.detalle_corto, proximo: j.proximo, url: (j.accion || {}).url || "" };
    }
    function chipVisible(raiz, dia, hora) {
      if (!dia || !hora) return false;
      return Array.prototype.some.call(raiz.querySelectorAll(".wz-seg-opt[data-slot]"), function (b) {
        return b.getAttribute("data-dia") === dia && b.getAttribute("data-hora") === hora && !b.closest("[hidden]");
      });
    }
    // When the next free hour is already a chip of the grid right under the
    // message, «El próximo libre: …» would repeat the first button: the message
    // stops before it (ui review, 2026-11-16). Otherwise the hour is a plain
    // link — its look comes from the theme's base rule, nothing of its own.
    function avisoHtml(aviso, raiz) {
      if (!aviso || typeof aviso === "string") return esc(aviso || "");
      var p = aviso.proximo || {};
      if (chipVisible(raiz, p.dia, p.hora)) return esc(aviso.corto);
      var texto = aviso.texto, i = p.cuando && aviso.url ? texto.indexOf(p.cuando) : -1;
      if (i < 0) return esc(texto);
      return esc(texto.slice(0, i)) + '<a href="' + esc(aviso.url) + '">' + esc(p.cuando) + "</a>" +
        esc(texto.slice(i + p.cuando.length));
    }
    function slotsUrl() {
      // ?hold=<token>: si este cliente ya tiene un slot tomado, que la grilla
      // se lo siga mostrando a ÉL (soft-lock, 2026-07-16).
      return L.slotsUrl(servicio.id, wiz.holdToken, PREFERRED_MEDICO);
    }
    /* A grid is true until its earliest hour comes: the server says how long
       (`refrescar_en`, seconds, from booking_horizon.elapsed — the one test of
       «already passed»). While the grid stays on screen it is re-read then,
       quietly; «Atrás» to a grid past that moment reads it again. The wizard
       never compares clocks itself. */
    var grillaTimer = null, tomandoHorario = false, refrescando = false;
    function grillaVencida(d) { return L.grillaVencida(d, Date.now()); }
    function refrescarGrilla(d, card) {
      clearTimeout(grillaTimer); grillaTimer = null;
      if (!d || !d.refrescar_en) return;
      if (!d.venceEn) d.venceEn = Date.now() + d.refrescar_en * 1000;
      var vigente = function () { return currentStep === "slots" && wiz.turnosData === d && host.contains(card) && !tomandoHorario; };
      grillaTimer = setTimeout(function () {
        grillaTimer = null;
        if (!vigente()) return;
        fetch(slotsUrl(), { credentials: "include" })
          .then(function (r) { return r.ok ? r.json().catch(function () { return null; }) : null; })
          .then(function (nd) {
            // A failed read (a deploy's 502, a 429) keeps the grid on screen.
            if (!nd || !vigente()) return;
            refrescando = true;
            try { if (nd.medicos && nd.medicos.length) renderSlots(nd); else stepFranja(nd); }
            finally { refrescando = false; }
          })
          .catch(function () {});
      }, Math.max(0, d.venceEn - Date.now()));
      if (grillaTimer && grillaTimer.unref) grillaTimer.unref();
    }
    function stepHorario() {
      // Slot selection ends at 1000px on desktop. Keep that geometry from
      // the server-owned shell through the API-backed grid.
      widenHost("full");
      if (!pantallaEspera()) {
        if (hasScheduleSkeleton()) {
          stepHeader("horario");
        } else {
          host.innerHTML = '<div class="sec">' + stepHeader("horario") +
            '<div class="wz-card"><div class="wz-spin"><i></i> ' + T("service.slots.loading", null, "Buscando turnos disponibles…") + '</div></div></div>';
        }
        setSub(slotIntro());
      }
      pedirSlots(slotsUrl(), function (u, o) { return fetch(u, o); }, 8000, 1200, 30000)
        .then(function (d) {
          if (d && d.medicos && d.medicos.length) {
            // Turno ya elegido en el listado (?slot=) y todavía libre → lo
            // tomamos y vamos derecho al paso siguiente (responsable del producto, 2026-07-14). Si
            // justo lo tomó otra persona, se muestra la grilla igual — nunca
            // avanzar sin el hold en mano.
            var pre = !slotSaltado && slotEnAgenda(d, slotParam());
            // El turno que traía la URL ya no está en la agenda (lo tomaron, o
            // el médico cambió su agenda). Sin decirlo, la grilla aparece de la
            // nada y parece que se hubiera ignorado lo que la persona eligió.
            if (!pre && !slotSaltado && slotParam()) {
              slotSaltado = true;
              perdido(String(slotParam()).split("T")[0], String(slotParam()).split("T")[1] || "", "gone");
            }
            if (pre) {
              slotSaltado = true;
              holdTomar(pre.dia, pre.hora, pre.medico_id).then(function (ok) {
                if (!ok) {
                  perdido(pre.dia, pre.hora, holdMotivo, holdAviso);
                  renderSlots(d);
                  return;
                }
                anotarSlot(pre);
                afterHorario();
              });
              return;
            }
            renderSlots(d);
          } else stepFranja(d);
        })
        .catch(stepFranja);
    }

    /* Los listados y la página del servicio ofrecen un turno concreto como botón
       (?slot=YYYY-MM-DDTHH:MM). Llega acá YA elegido: el paso de horarios NO se
       vuelve a mostrar — derecho al paso siguiente (the product owner, 2026-07-14: "don't
       show the times again, show the thing I already chose"; revoca el
       comportamiento 2026-07-12 de mostrar la grilla igual). La grilla queda
       para "más horarios" / "Cambiar". Si el slot ya no existe (la agenda
       cambió), se muestra la grilla normal sin preselección. */
    // «Mis turnos» from a receipt opens on that request's card (round 12, J36).
    function misTurnosHref(id) { return L.misTurnosHref(id); }
    function slotParam() { return L.slotParam(window.location.search); }

    // ¿el ?slot= sigue libre en la agenda? Devuelve los datos del turno o null.
    function slotEnAgenda(d, want) {
      if (!want || !d || !d.medicos) return null;
      conocerFotos(d);
      // The same minute in a named block and in the shared one is that
      // person's: the named block wins, wherever it sits (round 9, J118).
      // a held turno («Cambiar día»): only among its own doctor's minutes
      return L.slotEnAgenda(bloquesDelCambio(d), want, slotGuardado);
    }
    var slotSaltado = false; // el ?slot= salta la grilla UNA sola vez ("Cambiar" sí la muestra)
    // What the wizard records of a held time that came in ?slot=.
    function anotarSlot(pre) {
      wiz.preferencia = pre.preferencia; wiz.sinTurno = false;
      wiz.slotMedico = pre.medico;
      wiz.slotMedicoId = pre.medico_id || null;
      wiz.slotCuando = pre.cuando;
      wiz.slotDia = pre.dia;
      wiz.slotHora = pre.hora;
      nombrarUnico();
    }
    // A time from the unnamed grid of a service one person attends is that
    // person's: named in Confirmá, sent as the slot's doctor, so the receipt
    // and «Mis turnos» name them too (usability round 10, J8).
    function nombrarUnico() {
      // every caller has just picked a time of the grid
      if (wiz.slotMedico || !UNICO) return;
      wiz.slotMedico = UNICO.nombre;
      wiz.slotMedicoId = UNICO.id;
    }
    function olvidarSlot() {
      wiz.preferencia = null; wiz.slotMedico = null; wiz.slotMedicoId = null;
      wiz.slotCuando = null; wiz.slotDia = null; wiz.slotHora = null;
      wiz.holdMedico = null;
    }
    // Who sees the patient at the chosen time — the ONE answer Confirmá and
    // the receipt both give (usability round 22, J6): the doctor the time was
    // picked with, the one the server put on a confirmed turno, the one person
    // whose own hours hold the time, else the one a turno that confirms
    // itself will carry (the slot hold names them, from the same server
    // resolution as the confirmation). A request still waiting for the desk
    // names nobody from the hold: the desk may assign anyone. "" = nobody known.
    function profesionalDelTurno(respuesta) { return L.profesionalDelTurno(wiz, respuesta); }

    /* Con ?slots=1 los pasos se invierten, así que "qué sigue" depende de
       qué FALTA, no de un orden fijo: tras elegir el turno falta la orden si
       todavía no se subió; tras la orden falta el turno si aún no se eligió. */
    function afterHorario() {
      // The first-paint reservation belongs only to the schedule, including
      // its empty-agenda fallback. Later steps own their natural geometry.
      finishScheduleBoot();
      if (CAMBIO) { stepCambio(); return; }
      if (MODE === "orden" && !wiz.token && !wiz.ordenRaw) stepOrden();
      else stepCuenta();
    }
    function afterOrden() {
      // The time chosen in the listing is still being taken: wait for it, so
      // the step after the referral is the account, not the grid again — but
      // never longer than a few seconds: a stalled agenda request must not
      // hold a referral that was already read. Past that, the grid.
      if (holdPrevio && !holdPrevioListo) {
        var seguir = function () {
          if (!seguir) return;
          seguir = null;
          if (!holdPrevioListo) { holdPrevioListo = true; slotSaltado = true; }
          afterOrden();
        };
        holdPrevio.then(function () { if (seguir) seguir(); });
        var espera = setTimeout(function () { if (seguir) seguir(); }, 6000);
        if (espera && espera.unref) espera.unref();
        return;
      }
      // Looking for the paper can outlast the hold: take it again before
      // skipping the grid, and say so there if someone else has the time now.
      if (wiz.preferencia && slotPrevio && wiz.slotDia && wiz.slotHora) {
        slotPrevio = false;
        var dia = wiz.slotDia, hora = wiz.slotHora;
        holdTomar(dia, hora, wiz.slotMedicoId).then(function (ok) {
          if (ok) { stepCuenta(); return; }
          olvidarSlot();
          perdido(dia, hora, holdMotivo, holdAviso);
          stepHorario();
        });
        return;
      }
      if (wiz.preferencia) stepCuenta();
      else stepHorario();
    }

    /* A «con orden» row offers its TIME, like every other row (the product
       owner, 2026-11-16: first the time, then the referral as the next
       step). The patient lands on «Subí tu orden» with ?slot= already chosen,
       so that time is taken (held) while they look for the paper, the step
       names it, and after the upload the wizard goes straight to the account
       and Confirmá. A time that is gone by then is said on the grid that
       follows the upload (perdido), never by swapping the screen under a
       person who is choosing a file. No agenda answer (network, a service
       without online times) leaves the old path: the grid after the upload. */
    var holdPrevio = null, holdPrevioListo = false, slotPrevio = false;
    function tomarSlotElegido() {
      if (holdPrevio || MODE !== "orden" || ELEGIR_PRIMERO || ordenPrecargada || !slotParam()) return;
      holdPrevio = fetch(slotsUrl(), { credentials: "include" })
        .then(function (r) { return r.ok ? r.json().catch(function () { return {}; }) : {}; })
        .then(function (d) {
          if (holdPrevioListo || slotSaltado || wiz.preferencia || !(d && d.medicos && d.medicos.length)) return null;
          var want = slotParam();
          var pre = slotEnAgenda(d, want);
          slotSaltado = true;
          if (!pre) {
            perdido(String(want).split("T")[0], String(want).split("T")[1] || "", "gone");
            return null;
          }
          return holdTomar(pre.dia, pre.hora, pre.medico_id).then(function (ok) {
            if (!ok) { perdido(pre.dia, pre.hora, holdMotivo, holdAviso); return; }
            // The wait ran out and the grid is on screen, or the person left
            // for «No tengo la orden»: that time is not theirs any more.
            if (holdPrevioListo || currentStep === "no-orden") { holdLiberar(); return; }
            anotarSlot(pre);
            slotPrevio = true;
          });
        })
        .catch(function () {})
        .then(function () {
          holdPrevioListo = true;
          if (currentStep === "orden") setSub(subOrden());
        });
    }
    // The line under «Subí tu orden»: with a time already chosen it says
    // which one, so the upload reads as the next step of THAT appointment.
    // The date and time are key data: they read dark, like the time in the
    // «Tu turno» card of the next step, not in the line's grey (2026-11-16;
    // key data never light grey, decision of 2026-09-16).
    // The request is the patient's case with no time (written before the
    // referral, ?slots=1 from «Contanos tu caso»): the referral may follow.
    function casoSinOrden() {
      return MODE === "orden" && !!wiz.sinTurno && !!wiz.caso && !wiz.token && !wiz.ordenRaw;
    }
    // After «Contanos tu caso» the order is an attachment, not the door
    // (usability round 14, J5): the hospital reads the case either way.
    function subOrden() {
      var cuando = wiz.slotCuando || "";
      if (!cuando && holdPrevio && !holdPrevioListo && !slotSaltado && slotParam()) {
        var p = String(slotParam()).split("T");
        cuando = slotGuardado(p[0], p[1] || "");
      }
      if (casoSinOrden()) return T("service.order.case_sub", null, "Si ya la tenés, subila: nos ayuda a evaluar tu caso.");
      return cuando
        ? T("service.order.upload_sub_when", { when: '<span class="wz-sub-when">' + esc(cuando) + "</span>" }, "Turno elegido: {when}. Revisamos la orden y te lo confirmamos.")
        : T("service.order.upload_sub", null, "La revisamos y te confirmamos el turno.");
    }

    /* Qué es y dónde atiende, bajo el nombre: "Médico general · CAPS Pinamar"
       (responsable del producto, 2026-07-28). La especialidad es lo que dice si esa persona es
       quien corresponde — el nombre solo no alcanza para elegir. Las dos van
       linkeadas a su página, como en los listados: revierte la decisión del
       2026-07-27 de dejar el lugar como texto suelto. La sede queda texto:
       no tiene página propia. */
    function quienDonde(m) { return L.quienDonde(m, centro); }

    // The days of one block's calendar (usability round 33, J3: «Otras fechas»
    // greyed every day but one without a word): the free days green, and each
    // day the server explains (`dias_grises` — full, or when it opens) a live
    // day that carries its reason as its name and says it when touched. A day
    // the block offers is never one of them. A holiday or a day with no time
    // to ask for (round 35, F6) is its own kind: grey, yet it answers a tap.
    function diasDelCalendario(libres, grises) { return L.diasDelCalendario(libres, grises, T); }
    // The greyed days the calendar draws: the explained ones the block does
    // not offer. Only these answer a touch with their reason (review of round
    // 33): a day drawn green filters the slots, whatever the server listed.
    function grisesDibujados(libres, grises) { return L.grisesDibujados(libres, grises); }
    // A re-render (a refresh of the grid, another date picked) rebuilds the
    // calendar: the greyed day the person had open says why again, with its
    // waitlist toggle; a day no longer grey is forgotten.
    function restaurarDiasGrises(host) {
      var abiertos = wiz.diaGrisAbierto || {};
      Array.prototype.forEach.call(host.querySelectorAll(".wz-medico[data-key]"), function (bloque) {
        var key = bloque.getAttribute("data-key");
        var dia = abiertos[key];
        if (!dia) return;
        var gris = (wiz.diasGrises[key] || {})[dia];
        var day = gris && bloque.querySelector('[data-slot-date="' + dia + '"]');
        if (!day) {
          delete abiertos[key];
          return;
        }
        mostrarDiaGris(day, gris);
      });
    }
    // What a touched greyed day says, inside the calendar: its reason, and for
    // a full day the waitlist where the wizard offers it — a move to an
    // earlier day mounts the turno's own «Avisame si se libera un turno
    // antes» (`data-wl`); a new booking is told the receipt offers it.
    function diaGrisHtml(gris, turnoDia) { return L.diaGrisHtml(gris, turnoDia, T); }
    // `tocado`: the patient's own touch of the day; a re-render
    // (`restaurarDiasGrises`) puts the reason back without moving the page
    function mostrarDiaGris(day, gris, tocado) {
      var panel = day.closest(".wz-calendar");
      var caja = panel && panel.querySelector(".wz-calendar-dia");
      if (!caja) return;
      var turnoDia = CAMBIO && cambio ? String(cambio.turno_dt || cambio.turno_pedido || "").slice(0, 10) : "";
      caja.innerHTML = diaGrisHtml(gris, turnoDia);
      // the reason is said once (round 34, J10): while the box says when the day opens, the line under
      // the calendar carrying the same sentence steps aside; any other touched day brings it back
      var dicho = gris && gris.estado === "abre" && gris.texto ? String(gris.texto) : "";
      Array.prototype.forEach.call(panel.querySelectorAll(".wz-calendar-next"), function (p) {
        p.hidden = !!dicho && String(p.textContent || "").indexOf(dicho) >= 0;
      });
      // on a phone the box sits under the fold: bring it into view after the touch, only the touch
      // (review of round 34, finding 10: a re-render scrolled the page under the patient)
      if (tocado === true && typeof caja.scrollIntoView === "function") caja.scrollIntoView({ block: "nearest" });
      var wl = caja.querySelector("[data-wl]");
      if (!wl) return;
      // one state for the turno's waitlist across touches: the toggle writes it back
      var it = wiz.cambioEspera || (wiz.cambioEspera = { id: Number(CAMBIO), lista_espera_activo: !!cambio.lista_espera_activo });
      importStatic("platform/account-requests.mjs").then(function (m) {
        if (!wl.isConnected) return;
        m.waitlistToggle(wl, it, { T: T, alive: function () { return wl.isConnected; } });
      }).catch(function () { wl.remove(); });
    }

    /* A date picked under «Otras fechas» redraws its block with that one day,
       but the calendar sits below the times: the day's heading was off screen
       above and the page looked unchanged (usability round 44, C). It comes
       back under the site's sticky header; already in view, nothing moves. */
    function mostrarDiaElegido(key) {
      if (!key || typeof window.scrollTo !== "function") return;
      var cajas = host.querySelectorAll(".wz-medico"), head = null;
      for (var i = 0; i < cajas.length; i++) {
        if (cajas[i].getAttribute("data-key") === key) head = cajas[i].querySelector(".wz-day-h");
      }
      if (!head || !head.getBoundingClientRect) return;
      var nav = document.getElementById("stznav");
      var tope = (nav && nav.getBoundingClientRect ? Math.max(0, nav.getBoundingClientRect().bottom) : 0) + 16;
      var caja = head.getBoundingClientRect();
      if (caja.top >= tope && caja.bottom <= (window.innerHeight || 0)) return;
      window.scrollTo(0, Math.max(0, (window.pageYOffset || 0) + caja.top - tope));
    }
    function renderSlots(d) {
      ensureStep("horario");
      // A turno held to its doctor (cambioFijo) is offered only the minutes
      // that doctor holds (bloquesDelCambio); none of them: the turno stays.
      var soloMedico = cambioFijo();
      var medicos = bloquesDelCambio(d);
      if (soloMedico && !medicos.length) {
        sinHorariosCambio();
        return;
      }
      if (!refrescando) evStep("slots_shown"); // a silent refresh is not a new visit of the step
      setStep("slots");
      widenHost("full");
      finishScheduleBoot();
      wiz.turnosData = d; // cache: el back button reproduce este paso sin volver a pedirlo al servidor
      conocerFotos(d);
      var want = slotParam(), picked = false;  // dos médicos pueden tener el MISMO horario: preselecciona uno solo
      // Volver acá con "Atrás" después de haber elegido un turno (wiz.slotCuando
      // ya cargado) tiene que resaltar ESE turno, no sólo el de ?slot= inicial.
      var wantMedico = wiz.slotMedico, wantCuando = wiz.slotCuando;
      if (PREFERRED_MEDICO) {
        var preferidoExiste = medicos.some(function (m) { return m.medico_id === PREFERRED_MEDICO; });
        // Entrar desde la página de una persona significa ver SUS horarios.
        // La agenda genérica del servicio no tiene profesional asignado y no
        // debe aparecer como un segundo bloque anónimo llamado "Horarios".
        if (preferidoExiste) {
          medicos = medicos.filter(function (m) { return m.medico_id === PREFERRED_MEDICO; });
        }
        medicos.sort(function (a, b) {
          return (b.medico_id === PREFERRED_MEDICO ? 1 : 0) -
            (a.medico_id === PREFERRED_MEDICO ? 1 : 0);
        });
      }
      var blocks = medicos.map(function (m, idx) {
        // Los turnos derivados de la agenda vienen SIN médico (el hospital lo
        // asigna al aprobar): sin nombre no va el encabezado ni el " · " suelto.
        var medico = m.medico || "";
        // Cada bloque tiene SU calendario: el filtro es de esa agenda, no del
        // paso (the product owner, 2026-07-28: "add it to all the doctors"). Con uno solo y
        // global, elegir un día que otra persona no atiende le borraba el
        // bloque entero de la pantalla.
        var key = m.medico_id || medico || "bloque-" + idx;
        var byDay = {};
        (m.turnos || []).forEach(function (t) { (byDay[t.dia] = byDay[t.dia] || []).push(t); });
        // The first screen offers the first DIAS_VISIBLES agenda days, starting
        // from the day the person was already on (a slot just lost, a slot
        // chosen before «Atrás», the listing's ?slot=); «Otras fechas» opens
        // the calendar for the rest. Picking a date there shows that one day.
        // Without a calendar every day stays listed — nothing may become
        // unreachable.
        var allDays = Object.keys(byDay).sort();
        var filtro = wiz.slotFilterDia[key] || "";
        var ancla = diaPerdido || wiz.slotDia || String(want || "").split("T")[0] || "";
        var desde = 0;
        if (ancla) {
          for (var ai = 0; ai < allDays.length; ai++) { if (allDays[ai] >= ancla) { desde = ai; break; } }
        }
        var visibleDays = filtro
          ? allDays.filter(function (dia) { return dia === filtro; })
          : (Cal ? allDays.slice(desde, desde + DIAS_VISIBLES) : allDays);
        if (!visibleDays.length) visibleDays = allDays.slice(0, DIAS_VISIBLES);
        var abierto = !!wiz.calendarOpen[key];
        var calId = "wz-calendar-" + idx;
        // only the days the calendar draws grey answer with a reason
        var grises = Cal && allDays.length ? grisesDibujados(allDays, m.dias_grises) : [];
        wiz.diasGrises[key] = {};
        grises.forEach(function (g) { wiz.diasGrises[key][g.dia] = g; });
        var calendar = Cal && allDays.length
          ? Cal.gridHtml(diasDelCalendario(allDays, grises), {
              selected: filtro || wiz.slotDia || "",
              dateAttr: "data-slot-date",
              trimLeading: true,
              fromToday: true,
              disableMissing: true,
              // ends on the last day it can explain (usability round 36, J10)
              trimTrailing: true
            })
          : "";
        // The calendar follows its trigger at the end of the offered slots.
        var calendarPanel = calendar
          ? '<div class="wz-calendar" id="' + calId + '"' + (abierto ? "" : " hidden") + ">" +
              // what a touched greyed day says, right under the days (round 33, J3)
              calendar + '<div class="wz-calendar-dia" role="status"></div>' +
              '<p class="wz-calendar-key"><i></i>' + T("service.slots.calendar_key", null, "Verde: hay turnos disponibles.") + "</p>" +
              // the greyed days past the window say when they open (usability round 14, J2)
              (m.siguiente && m.siguiente.texto ? '<p class="wz-calendar-next">' + esc(m.siguiente.texto) +
                // the later days of the other people, one tap away (round 19, J2)
                // never on a turno held to its doctor: the server would refuse them
                (m.siguiente.otros && !soloMedico ? " " + quienLink("", T("service.slots.see_any", null, "Ver con cualquiera")) : "") +
                "</p>" +
                // the other people's opening date is its own sentence, on its own line (round 20, J4)
                (m.siguiente.despues ? '<p class="wz-calendar-next">' + esc(m.siguiente.despues) + "</p>" : "") : "") +
              "</div>"
          : "";
        var days = visibleDays.map(function (dia) {
          var chips = byDay[dia].map(function (t) {
            var cuando = slotGuardado(dia, t.hora);
            var slot = medico ? medico + " · " + cuando : cuando;
            var preQuery = !picked && want && want === dia + "T" + t.hora;
            // a time of the unnamed grid named after its one person (J8) is still that chip
            var prePrev = !picked && !want && wantCuando && cuando === wantCuando &&
              (medico === (wantMedico || "") || (!medico && UNICO && wantMedico === UNICO.nombre));
            var pre = preQuery || prePrev;
            if (pre) {
              picked = true;
              wiz.preferencia = slot; wiz.sinTurno = false;
              wiz.slotMedico = medico;
              wiz.slotMedicoId = m.medico_id || null;
              wiz.slotCuando = cuando;
              nombrarUnico();
            }
            return '<button type="button" class="wz-seg-opt' + (pre ? " on" : "") + '" data-slot="' + esc(slot) +
              '" data-medico="' + esc(medico) + '" data-medico-id="' + esc(m.medico_id || "") +
              '" data-cuando="' + esc(cuando) +
              '" data-dia="' + esc(dia) + '" data-hora="' + esc(t.hora) + '">' + esc(t.hora) + "</button>";
          }).join("");
          return '<div class="wz-day"><div class="wz-day-head"><div class="wz-day-h">' +
            esc(friendlyDia(dia)) + "</div></div>" + '<div class="wz-seg">' +
            chips + "</div></div>";
        }).join("");
        if (!days) return "";
        var otras = calendarPanel
          ? '<div class="wz-otras-row"><button type="button" class="wz-otras" data-cal="' + esc(calId) + '" aria-controls="' +
            esc(calId) + '" aria-expanded="' + (abierto ? "true" : "false") + '">' + T("service.slots.other_dates", null, "Otras fechas") + '</button></div>'
          : "";
        var nombre = medico
          ? (m.medico_href
            ? '<a class="wz-medico-n" href="' + esc(m.medico_href) + '">' + esc(medico) + "</a>"
            : '<div class="wz-medico-n wz-medico-n--plain">' + esc(medico) + "</div>")
          : "";
        // From 600px a doctor's days share one column count: the fullest of
        // its first DIAS_VISIBLES agenda days, from 3 hours up (1–2 hours keep
        // ordinary buttons). Those fixed days, not the visible ones: picking a
        // date in «Otras fechas» or an anchored ?slot= keeps the button width,
        // and the server skeleton (site_page_service) shows the same days. Not
        // the whole agenda: one long day further on left the first screen's
        // rows half empty (live demo, 2026-11-17).
        var cols = Math.max.apply(null, allDays.slice(0, DIAS_VISIBLES).map(function (dia) { return byDay[dia].length; }));
        var colsStyle = cols >= 3 ? ' style="--wz-cols:' + cols + '"' : "";
        return '<div class="wz-medico" data-key="' + esc(key) + '"' + colsStyle + '><div class="wz-medico-head">' + nombre +
          quienDonde(m) + "</div>" + days + otras + calendarPanel + "</div>";
      }).filter(Boolean).join("");

      var aviso = horarioNotice;
      horarioNotice = null;  // se muestra una sola vez
      host.innerHTML = '<div class="sec">' + stepHeader("horario") +
        (aviso ? '<div class="wz-soft wz-horario-aviso"></div>' : "") +
        // The service's declared days and hours, one line over the grid (round 4 J48);
        // not over one doctor's grid, whose own hours may be fewer.
        (data.horario_linea && !PREFERRED_MEDICO && !soloMedico ? '<p class="wz-svc-hours">' + esc(data.horario_linea) + "</p>" : "") +
        // «Cambiar día» of a confirmed turno offers the same people as a new
        // booking, opening on its own doctor (usability round 24, J1); a held
        // one says whose times these are, once (the 409's notice says it too)
        (soloMedico ? (aviso && aviso === fraseSuMedico() ? "" : soloSuMedicoHtml(d.profesionales))
          : quienesHtml(d.profesionales, PREFERRED_MEDICO)) +
        '<div class="wz-card wz-card--slots">' +
          '<div class="wz-slot-blocks">' + blocks + "</div>" +
        "</div></div>";
      restaurarDiasGrises(host);
      // Filled once the grid is on the page: whether the next free hour is
      // already a chip under the message decides what the message says.
      var avisoEl = $(".wz-horario-aviso", host);
      if (avisoEl) {
        avisoEl.innerHTML = avisoHtml(aviso, host);
        // The hour in the message is a real link (new tab, no JS), but a plain
        // click stays in this wizard: reloading the page would drop what the
        // person already filled in. It takes the hour the way ?slot= does.
        var avisoLink = avisoEl.querySelector("a");
        if (avisoLink) avisoLink.addEventListener("click", function (e) {
          var p = aviso.proximo || {};
          if (e.button || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey || !p.dia || !p.hora) return;
          e.preventDefault();
          recordarSlotEnUrl(p.dia, p.hora);
          slotSaltado = false;
          stepHorario();
        });
      }
      setSub(slotIntro());
      mostrarLimite(host);

      // Elegir un horario ES la acción del paso: al tocarlo se avanza solo,
      // sin un "Continuar" de más (wizard-design regla 4, responsable del producto 2026-07-15).
      // El click primero toma el hold del slot (soft-lock, 2026-07-16): si
      // otra persona lo tomó justo antes, NO se avanza — se avisa y se
      // refresca la grilla con los horarios que sigan libres.
      var card = $(".wz-card", host);
      refrescarGrilla(d, card);
      card.addEventListener("click", function (e) {
        // "Otras fechas" abre (o cierra) el calendario de ESE médico.
        var trigger = e.target.closest(".wz-otras");
        if (trigger) {
          var panel = document.getElementById(trigger.getAttribute("data-cal"));
          if (!panel) return;
          var bloque = trigger.closest(".wz-medico");
          var key = bloque ? bloque.getAttribute("data-key") : "";
          var abrir = panel.hidden;
          panel.hidden = !abrir;
          if (key) wiz.calendarOpen[key] = abrir;
          trigger.setAttribute("aria-expanded", abrir ? "true" : "false");
          if (abrir) {
            var foco = panel.querySelector(".is-selected") || panel.querySelector(".medcal-libre");
            if (foco) foco.focus();
          }
          return;
        }
        var day = e.target.closest("[data-slot-date]");
        if (day) {
          if (day.disabled) return;
          var caja = day.closest(".wz-medico");
          var dkey = caja ? caja.getAttribute("data-key") : "";
          // a greyed day answers why, and stays on this calendar
          var gris = dkey && (wiz.diasGrises[dkey] || {})[day.getAttribute("data-slot-date")];
          if (gris) {
            wiz.diaGrisAbierto[dkey] = gris.dia;
            mostrarDiaGris(day, gris, true);
            return;
          }
          if (dkey) {
            delete wiz.diaGrisAbierto[dkey];
            wiz.slotFilterDia[dkey] = day.getAttribute("data-slot-date");
            wiz.calendarOpen[dkey] = false;
          }
          renderSlots(d);
          mostrarDiaElegido(dkey);
          return;
        }
        var b = e.target.closest("[data-slot]"); if (!b || b.disabled) return;
        var dia = b.getAttribute("data-dia"), hora = b.getAttribute("data-hora");
        var slot = b.getAttribute("data-slot"), medico = b.getAttribute("data-medico"),
            medicoId = b.getAttribute("data-medico-id"),
            cuando = b.getAttribute("data-cuando");
        b.disabled = true;
        tomandoHorario = true;
        holdTomar(dia, hora, medicoId).then(function (ok) {
          tomandoHorario = false;
          if (!ok) {
            perdido(dia, hora, holdMotivo, holdAviso);
            stepHorario();  // grilla fresca (?hold= sigue mostrando lo que este cliente ya tenga)
            return;
          }
          wiz.preferencia = slot; wiz.sinTurno = false;
          wiz.slotMedico = medico;
          wiz.slotMedicoId = medicoId || null;
          wiz.slotCuando = cuando;
          wiz.slotDia = dia;
          wiz.slotHora = hora; diaPerdido = "";
          nombrarUnico();
          recordarSlotEnUrl(dia, hora);
          // the server titles a reload / SSO return from ?medico=: it names
          // whoever holds THIS time, not the doctor the link first named
          ponerEnUrl("medico", medicoId || null);
          card.querySelectorAll(".wz-seg-opt").forEach(function (el) { el.classList.toggle("on", el === b); });
          b.disabled = false;
          afterHorario();
        });
      });
    }

    /* Sin turnos libres (contraparte técnica, hospital, 2026-10-17: «Ahora no hay turnos y
       tres opciones»). Reemplaza la franja + «A partir de», que se leían como
       una promesa: (1) cuándo vuelve a haber turnos, calculado en el server
       con la anticipación real y las agendas; (2) «Contanos tu caso» — texto
       libre que viaja con la
       misma solicitud sin horario de siempre y la mesa lo lee en la cola.
       Cada opción que no tiene un dato real se omite, nunca se inventa. */
    /* «Contanos tu caso» como conversación (responsable del producto, 2026-11-07; contraparte técnica 19.10:
       «evaluamos tu caso»): el motor de la entrevista previa hace 1-3
       preguntas (qué necesita, desde cuándo, cuánto puede esperar) y la mesa
       recibe la síntesis más el chat. El token vive en `wiz`, así que volver
       a este paso retoma la misma conversación. Sin IA, sin base o sin red
       el server dice `disponible:false` y queda el campo de siempre
       (`sinChat`): la solicitud se manda igual. */
    // The timing answers of the case chat, the same words as
    // intake/case_chat._TIMING (accents stripped before the test).
    var PLAZO_RE = /^\W*(esta semana|hoy|manana|ya mismo|cuanto antes|urgente|este mes|proximo mes|en unas semanas|puede esperar|no es urgente|sin apuro|this week|today|asap|this month|can wait|no rush)\W*$/i;
    // The same timings inside a typed sentence; «no es urgente» before
    // «urgente», the label is what the card prints after «Pediste».
    // «antes de fin de año, en estas dos semanas» (round 18, J2) said
    // nothing the list knew, so the card fell back to «Cualquier horario».
    var PLAZO_LIBRE_RE = /\b(esta semana|cuanto antes|lo antes posible|no es urgente|este mes|fin de mes|proximo mes|en unas semanas|dos semanas|fin de ano|puede esperar|sin apuro|this week|as soon as possible|asap|this month|two weeks|end of the year|can wait|no rush)\b/g;
    var PLAZO_ETIQUETA = {
      "fin de mes": "Este mes", "dos semanas": "En dos semanas", "fin de ano": "Antes de fin de año",
      "two weeks": "In two weeks", "end of the year": "Before the end of the year",
      "esta semana": "Esta semana", "cuanto antes": "Cuanto antes", "lo antes posible": "Cuanto antes",
      "no es urgente": "Puede esperar", "este mes": "Este mes", "proximo mes": "El próximo mes",
      "en unas semanas": "En unas semanas", "puede esperar": "Puede esperar", "sin apuro": "Puede esperar",
      "this week": "This week", "as soon as possible": "ASAP", "asap": "ASAP", "this month": "This month",
      "can wait": "Can wait", "no rush": "Can wait"
    };
    var PLAZO_CUENTA_RE = /\b(en|dentro de|within|in)(?: (?:las|los|unas|unos|the|next))*(?: (?:proximas|proximos|next))? (\d{1,2}|un|una|dos|tres|cuatro|cinco|seis|siete|ocho|nueve|diez|quince|veinte|treinta|a|one|two|three|four|five|six|seven|eight|nine|ten|fifteen) (dias?|semanas?|mes|meses|days?|weeks?|months?)\b/g;
    function plazoCuenta(hit) {
      var en = /^(within|in)$/.test(hit[1]);
      var n = /^(a|un|una)$/.test(hit[2]) ? (en ? "a" : hit[3] === "semana" || hit[3] === "semanas" ? "una" : "un") : hit[2];
      return (en ? "In " : "En ") + n + " " + hit[3].replace(/^dia/, "día");
    }
    function casoChatStart(host, casoMsg, sinChat, alCambiar) {
      alCambiar = alCambiar || function () {};
      var box = $("#wz-casochat", host), msgs = $("#wz-casochat-msgs", host), form = $("#wz-casochat-form", host);
      var lista = null, comp = null, activo = false, ocupado = false;
      function apagar() { activo = false; box.hidden = true; box.classList.remove("wzc--cargando"); sinChat(); }
      function opciones(arr) {
        if (!lista || !arr || !arr.length || wiz.casoChatFin) return;
        lista.addOpciones(arr, function (etq) { enviar(etq); });
      }
      function respuesta(j) {
        lista.addBubble("assistant", j.texto || "");
        wiz.casoChatLog.push({ role: "assistant", texto: j.texto || "", opciones: j.opciones || null });
        if (j.fin) {
          wiz.casoChatFin = true;
          form.hidden = true;
          // the last answer pushed the way on below the fold (round 18, J4)
          var sigue = $("#wz-horario-next", host);
          if (sigue && sigue.scrollIntoView) sigue.scrollIntoView({ block: "nearest", behavior: "smooth" });
        } else {
          opciones(j.opciones);
        }
      }
      function enviar(texto) {
        texto = String(texto || "").trim();
        if (!texto || ocupado || wiz.casoChatFin || !wiz.casoChatToken) return;
        ocupado = true;
        casoMsg.textContent = "";
        msgs.querySelectorAll(".wzc-chips").forEach(function (r) { r.remove(); });
        lista.addBubble("user", texto);
        wiz.casoChatLog.push({ role: "user", texto: texto });
        alCambiar();
        if (comp) { comp.setValue(""); comp.setDisabled(true); }
        lista.setTyping(true);
        fetch("/api/intake/case/" + encodeURIComponent(wiz.casoChatToken) + "/message", {
          method: "POST", credentials: "include",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ texto: texto })
        }).then(function (r) {
          return r.json().catch(function () { return {}; }).then(function (j) { return { ok: r.ok, status: r.status, j: j }; });
        }).then(function (res) {
          lista.setTyping(false);
          if (res.status === 409) { wiz.casoChatFin = true; form.hidden = true; return; }
          if (!res.ok) throw new Error(String(res.status));
          respuesta(res.j);
        }).catch(function () {
          lista.setTyping(false);
          casoMsg.textContent = T("service.noslots.case_chat_retry", null, "No se pudo enviar. Probá de nuevo.");
        }).then(function () {
          ocupado = false;
          if (comp) { comp.setDisabled(false); if (!wiz.casoChatFin) comp.focus(); }
        });
      }
      function pintar() {
        activo = true;
        box.hidden = false;
        return chatUi().then(function (Ui) {
          if (!Ui) { apagar(); return; }
          box.classList.remove("wzc--cargando");
          msgs.textContent = "";
          lista = Ui.crearLista(msgs, { prefix: "wzc" });
          wiz.casoChatLog.forEach(function (m) { lista.addBubble(m.role, m.texto); });
          var ultimo = wiz.casoChatLog[wiz.casoChatLog.length - 1];
          if (ultimo && ultimo.role === "assistant") opciones(ultimo.opciones);
          comp = Ui.crearComposer(form, {
            prefix: "wzc", attach: false, maxLength: 1000, rows: 2,
            placeholder: T("service.noslots.case_chat_placeholder", null, "Escribí tu respuesta…"),
            onEnviar: function (texto) { enviar(texto); }
          });
          form.hidden = !!wiz.casoChatFin;
        });
      }
      if (wiz.casoChatToken && wiz.casoChatLog && wiz.casoChatLog.length) {
        pintar();
      } else if (wiz.caso && !wiz.casoChatToken) {
        // Ya escribió su caso en el campo (volvió atrás): sigue el campo.
        sinChat();
      } else {
        activo = true;
        // El lugar del chat se reserva ya (min-height en .wzc) con los
        // puntos de «escribiendo»: la primera pregunta llega sin correr
        // el botón Continuar (CLS de booking-first-paint).
        box.hidden = false;
        box.classList.add("wzc--cargando");
        chatUi().then(function (Ui) {
          if (Ui && !lista && box.classList.contains("wzc--cargando")) Ui.crearLista(msgs, { prefix: "wzc" }).setTyping(true);
        });
        fetch("/api/intake/case/start", {
          method: "POST", credentials: "include",
          headers: { "Content-Type": "application/json" }, body: "{}"
        }).then(function (r) { return r.ok ? r.json() : { disponible: false }; })
          .catch(function () { return { disponible: false }; })
          .then(function (j) {
            if (!host.contains(box)) return;
            if (!j || !j.disponible || !j.token) { apagar(); return; }
            wiz.casoChatToken = j.token;
            wiz.casoChatFin = !!j.fin;
            wiz.casoChatLog = [{ role: "assistant", texto: j.texto || "", opciones: j.opciones || null }];
            pintar();
          });
      }
      return {
        activo: function () { return activo; },
        focus: function () { if (comp) comp.focus(); },
        palabras: function () {
          return (wiz.casoChatLog || []).filter(function (m) { return m.role === "user"; })
            .map(function (m) { return m.texto; }).join(" · ").slice(0, 1000);
        },
        // The timing option the person tapped («Esta semana»): the account
        // card says it after «Pediste», as the receipt does (round 15, J2).
        plazo: function () {
          var log = wiz.casoChatLog || [], out = null;
          log.forEach(function (m, i) {
            var prev = log[i - 1];
            if (m.role !== "user" || !prev || !Array.isArray(prev.opciones)) return;
            if (prev.opciones.indexOf(m.texto) === -1) return;
            if (PLAZO_RE.test(String(m.texto || "").normalize("NFD").replace(/[̀-ͯ]/g, ""))) out = m.texto;
          });
          if (out) return out;
          // Typed instead of tapped («lo necesito esta semana»): the same
          // timing, said in a sentence (round 16, J3: the card said
          // «Pediste: Cualquier horario»). Only unambiguous phrases — «hoy»
          // in a sentence is usually when the pain started.
          var cuenta = null;
          log.forEach(function (m, i) {
            if (m.role !== "user") return;
            var txt = String(m.texto || "").toLowerCase().normalize("NFD").replace(/[̀-ͯ]/g, ""), hit;
            PLAZO_LIBRE_RE.lastIndex = 0;
            while ((hit = PLAZO_LIBRE_RE.exec(txt))) out = PLAZO_ETIQUETA[hit[1]] || out;
            // «dentro de las proximas 3 semanas» said a count the list
            // above never knew, and the card said no timing at all (round
            // 19, J6). Only after «en / dentro de / within» («hace 3
            // semanas» is when it started) and only in the answer to the
            // timing question, the one that offered the timing options:
            // «bajé 5 kilos en 2 meses» elsewhere is the story, not a
            // deadline, and a named timing anywhere wins over a count.
            var prev = log[i - 1];
            var preguntaPlazo = prev && prev.role === "assistant" && Array.isArray(prev.opciones) &&
              prev.opciones.some(function (o) { return PLAZO_RE.test(String(o || "").normalize("NFD").replace(/[̀-ͯ]/g, "")); });
            if (!preguntaPlazo) return;
            PLAZO_CUENTA_RE.lastIndex = 0;
            hit = PLAZO_CUENTA_RE.exec(txt);
            if (hit) cuenta = plazoCuenta(hit);
          });
          return out || cuenta;
        },
        // La síntesis se calcula una vez al cerrar; Confirmá la espera un
        // rato (casoChatListo) antes de mandar la solicitud.
        terminar: function () {
          wiz.casoChatFinish = pedirSintesisCaso(wiz.casoChatToken, Date.now() + CASO_SINTESIS_TOPE_MS).catch(function () {});
        }
      };
    }
    var chatUiPromise = null;
    function chatUi() {
      if (!chatUiPromise) chatUiPromise = importStatic("platform/chat-ui.mjs").catch(function () { return null; });
      return chatUiPromise;
    }
    var CASO_SINTESIS_TOPE_MS = 15000, CASO_SINTESIS_CADA_MS = 2000;
    // Where the server writes the summary in the background it answers «preparando»: ask again until it is
    // stored, within the same 15 s Confirmá waits (casoChatListo) — after that the request takes the
    // deterministic summary, as before.
    function pedirSintesisCaso(t, hasta) {
      return fetch("/api/intake/case/" + encodeURIComponent(t) + "/finish", {
        method: "POST", credentials: "include",
        headers: { "Content-Type": "application/json" }, body: "{}"
      }).then(function (r) { return r.json().catch(function () { return {}; }); }).then(function (j) {
        if (!(j && j.estado === "preparando") || Date.now() >= hasta) return j;
        return new Promise(function (ok) { setTimeout(ok, CASO_SINTESIS_CADA_MS); }).then(function () {
          return pedirSintesisCaso(t, hasta);
        });
      });
    }
    function casoChatListo() {
      if (!wiz.casoChat || !wiz.casoChatFinish) return Promise.resolve();
      return Promise.race([wiz.casoChatFinish, new Promise(function (ok) { setTimeout(ok, CASO_SINTESIS_TOPE_MS); })]);
    }

    function stepFranja(d) {
      // Moving a turno needs a free time to move it to: no request without one.
      // A failed load is not «no free time»: it says so and offers the retry.
      if (CAMBIO) { sinHorariosCambio(d instanceof Error); return; }
      ensureStep("horario");
      setStep("franja");
      settleScheduleFallback();
      if (d && typeof d === "object" && !(d instanceof Error)) wiz.sinTurnos = d.sin_turnos || null;
      var info = wiz.sinTurnos || {};
      var opciones = [];
      var ap = info.apertura || null;
      if (ap && ap.estado === "fecha" && ap.dia) {
        // The whole date with its month (round 15, J6: «Martes 1, 08:00» read
        // as a week's shorthand): this is a value line, not a button label.
        // Today and tomorrow keep their word in front («Mañana, martes 1 de
        // diciembre, 08:00»), as the server line under the calendar says it.
        var cuando = (Dates && Dates.larga && Dates.larga(ap.dia, ap.hora)) || ap.dia;
        var relDia = Dates && Dates.dia ? Dates.dia(ap.dia) : "";
        if (relDia && cuando.indexOf(relDia) !== 0) {
          // a weekday mid-sentence is lowercase except where the language capitalises it
          var docLang = (typeof document !== "undefined" && document.documentElement &&
            String(document.documentElement.lang || "")) || "es";
          cuando = relDia + ", " + (/^(en|de)/i.test(docLang) ? cuando : cuando.charAt(0).toLowerCase() + cuando.slice(1));
        }
        // Contraparte técnica, 19/10: «Cuándo vuelve» se leía como la fecha del turno;
        // es la fecha en que se HABILITA la carga — cero ambigüedad.
        // The lead above the card (setSub below) already says there are no
        // turnos; the option holds only the date (TASK-15: said once).
        opciones.push('<div class="wz-noslots-opt" id="wz-noslots-when">' +
          '<p class="wz-noslots-txt">' + T("service.noslots.opens_from", null, "Se habilitan a partir de:") + "</p>" +
          '<p class="wz-noslots-val">' + esc(cuando) + "</p></div>");
      }
      // Con la orden ya subida, la solicitud se sostiene sola: el caso suma
      // contexto pero no es obligatorio. Sin orden, el caso ES la solicitud.
      // Before the referral (?slots=1, «Contanos tu caso» on a band) a
      // written case makes the referral optional (round 14, J5, casoSinOrden).
      var casoOpcional = MODE === "orden";
      opciones.push('<div class="wz-noslots-opt" id="wz-noslots-case">' +
        '<h3 class="wz-noslots-h"><label for="wz-caso">' + T("service.noslots.case_label", null, "Contanos tu caso") +
          (casoOpcional ? ' <span class="wz-opt">' + T("service.common.optional", null, "(opcional)") + "</span>" : "") +
        "</label></h3>" +
        '<p class="wz-noslots-txt">' + T("service.noslots.case_hint", null, "Si necesitás un sobreturno, contanos qué te pasa y por qué no podés esperar al próximo turno disponible. Lo leemos y te contactamos para evaluarlo.") + "</p>" +
        '<p class="wz-noslots-txt wz-noslots-urgent">' + T("service.noslots.urgency", null, "Si es una urgencia, llamá al 107 o acercate a la guardia.") + "</p>" +
        // La conversación (responsable del producto, 2026-11-07): el hospital pregunta en vez de
        // dejar un papel en blanco. Sin IA el campo de siempre (casoChatStart).
        '<div class="wzc" id="wz-casochat" hidden><div class="wzc-msgs" id="wz-casochat-msgs" aria-live="polite"></div>' +
          '<form class="wzc-composer" id="wz-casochat-form"></form></div>' +
        '<textarea id="wz-caso" class="wz-caso" rows="4" maxlength="1000" hidden></textarea>' +
        '<div class="wz-date-echo err" id="wz-caso-msg" aria-live="polite"></div>' +
        '<div class="wz-btnstack">' +
          // Round 12 (J31): without a free time the button goes on towards a
          // request for an extra appointment, so it says so (the request is
          // sent on Confirmá, not here); until the case has words it rests in
          // the off look (aria-disabled, still clickable to say why).
          '<button type="button" class="wz-cta-lg" id="wz-horario-next">' + (casoOpcional
            ? T("service.common.continue", null, "Continuar →")
            : T("service.noslots.continue_extra", null, "Seguir con el sobreturno →")) + "</button>" +
        "</div></div>");
      var subAlto = SUB_EL ? SUB_EL.offsetHeight : 0;
      host.innerHTML = '<div class="sec">' + stepHeader("horario") +
        '<div class="wz-card wz-card--noslots">' + opciones.join("") + "</div></div>";
      setSub(T("service.noslots.lead", null, "Ahora no hay turnos."), subAlto);

      var caso = $("#wz-caso", host), casoMsg = $("#wz-caso-msg", host);
      caso.value = wiz.caso || "";
      var nextBtn = $("#wz-horario-next", host);
      var chat = null;
      function pintarListo() {
        if (casoOpcional || !chat) return;
        var texto = chat.activo() ? chat.palabras() : String(caso.value || "").trim();
        if (texto) nextBtn.removeAttribute("aria-disabled");
        else nextBtn.setAttribute("aria-disabled", "true");
      }
      caso.addEventListener("input", function () { casoMsg.textContent = ""; pintarListo(); });
      chat = casoChatStart(host, casoMsg, function () { caso.hidden = false; pintarListo(); }, pintarListo);
      pintarListo();
      nextBtn.addEventListener("click", function () {
        var enChat = chat.activo();
        var texto = enChat ? chat.palabras() : String(caso.value || "").trim();
        if (!texto && !casoOpcional) {
          casoMsg.textContent = enChat
            ? T("service.noslots.case_chat_required", null, "Contestá en la conversación para que podamos evaluar tu caso.")
            : T("service.noslots.case_required", null, "Escribí tu caso para que lo podamos evaluar.");
          if (enChat) chat.focus(); else caso.focus();
          return;
        }
        wiz.caso = texto || null;
        wiz.casoChat = enChat && texto ? wiz.casoChatToken : null;
        if (wiz.casoChat) chat.terminar();
        wiz.sinTurno = true;
        // El contrato de la solicitud sin horario no cambia: la mesa sigue
        // recibiendo «Cualquier horario» y el caso viaja aparte, entero.
        // The tapped timing answer goes after « · », the segment the desk's
        // band parser already skips (reports._band_from_preference).
        var plazo = enChat && texto && chat.plazo ? chat.plazo() : null;
        wiz.preferencia = T("service.time.any_time", null, "Cualquier horario") + (plazo ? " · " + plazo : "");
        // no time, so no «Turno con <médico>»: the hospital calls back
        wiz.slotMedico = null; wiz.slotMedicoId = null; wiz.slotCuando = null;
        afterHorario();
      });
    }

    // Keep-alive del hold: re-postea el MISMO slot+token para estirar el TTL
    // (15 min) cada vez que se entra a un paso que puede tardar en llenarse —
    // gente mayor completando cuenta/confirmación no debería perder el
    // horario por tardar en escribir. Fire-and-forget: si falla (alguien más
    // lo tomó justo en el medio, rarísimo) el 409 de submit() lo atrapa igual.
    function holdRenovar() {
      if (wiz.slotDia && wiz.slotHora) holdTomar(wiz.slotDia, wiz.slotHora, wiz.slotMedicoId, true);
    }

    /* =================== PASO 3 · Tu cuenta =================== */
    // La espera de la sesión ya es la pantalla de ingreso: el turno elegido
    // a un costado y el aviso en el lugar del formulario, que lo reemplaza
    // en su sitio. Antes pasaba por tres pantallas distintas (aviso solo →
    // resumen con el formulario vacío → formulario) (no-flash, 2026-11-19).
    function stepCuenta() {
      holdRenovar();
      if (!pantallaEspera()) {
        widenHost(840);
        host.innerHTML = authLayoutHtml('<div class="wz-spin"><i></i> ' +
          T("service.auth.checking_session", null, "Verificando tu sesión…") + '</div>');
        wireAuthChange();
      }
      var espera = host.firstElementChild;
      var pedido = sesionPrefetch || fetchSesion();
      sesionPrefetch = null;  // una sesión recién creada no puede salir del cache
      // El formulario viaja EN PARALELO con la sesión y mountAuth() pinta
      // cuando llegó (o falló: entonces muestra su recuperación sin volver a
      // pedirlo). Si mientras tanto la persona cambió de horario o volvió
      // atrás, la espera ya no está y no se pinta nada encima.
      var formulario = loadAccountForm();
      formulario.catch(function () {});  // con sesión abierta nadie lo espera
      function ingresar() {
        function pintar() { if (host.firstElementChild === espera) mountAuth(formulario); }
        formulario.then(pintar, pintar);
      }
      pedido
        .then(function (j) {
          // «Cambiar horario» works on the wait screen too: once it was used
          // the answer no longer owns the host.
          if (host.firstElementChild !== espera) return;
          var u = usuarioDe(j);
          if (u && u.dni) { wiz.usuario = u; if (wiz.paciente) stepConfirm(); else afterCuenta(false); return; }
          ingresar();
        })
        .catch(ingresar);
    }

    // El turno elegido queda como resumen lateral en desktop (patrón de
    // checkout) y arriba del formulario en mobile. No duplica datos dentro
    // del formulario de autorización. `inner` va en el lugar del formulario.
    function authLayoutHtml(inner) {
      var authAria = esc(T("service.auth.chosen_aria", null, "Turno elegido"));
      var authK = T("service.auth.your_appointment", null, "Tu turno");
      // Titled «Turno con <médico>» (turnoConTitulo): the summary drops the
      // name line and shows the portrait beside what was chosen.
      var conH1 = !!turnoConTitulo("cuenta");
      var fotoAuth = conH1 && wiz.slotMedicoId ? MEDICO_FOTO[wiz.slotMedicoId] : "";
      var resumen = '<strong class="wz-booking-summary-service">' + esc(servicioNombre()) + "</strong>" +
          '<span class="wz-slot-detail">' + esc(wiz.slotCuando || "") + "</span>" +
          (wiz.slotMedico && !conH1 ? '<span class="wz-slot-detail">' + esc(wiz.slotMedico) + "</span>" : "") +
          (centroNombre ? '<span class="wz-slot-detail">' + esc(centroNombre) + "</span>" : "");
      var turnoElegido = wiz.slotCuando
        ? '<aside class="wz-booking-summary" aria-label="' + authAria + '">' +
          '<div class="wz-booking-summary-k">' + authK + "</div>" +
          (fotoAuth
            ? '<div class="wz-con-foto"><span class="wz-medico-foto" aria-hidden="true" style="' + esc(fotoAuth) + '"></span>' +
                '<div class="wz-con-foto-body">' + resumen + "</div></div>"
            : resumen) +
          '<button type="button" class="wz-change-link" id="wz-auth-change-time">' + T("service.auth.change_time", null, "Cambiar horario") + '</button></aside>'
        : '<aside class="wz-booking-summary" aria-label="' + authAria + '"><div class="wz-booking-summary-k">' + authK + "</div>" +
          '<strong class="wz-booking-summary-service">' + esc(servicioNombre()) + "</strong></aside>";
      return '<div class="sec">' + stepHeader("cuenta") +
        '<div class="wz-auth-layout"><div class="wz-auth-main" id="wz-auth">' + inner + "</div>" + turnoElegido + "</div></div>";
    }

    function wireAuthChange() {
      var cambio = $("#wz-auth-change-time", host);
      if (cambio) cambio.addEventListener("click", function () {
        // "Cambiar horario" means choose again, not immediately reuse the
        // held slot and reopen authentication. Clearing this state also makes
        // any still-pending Account import stale by construction.
        holdLiberar();
        wiz.preferencia = null; wiz.slotMedico = null; wiz.slotMedicoId = null; wiz.slotCuando = null;
        wiz.slotDia = null; wiz.slotHora = null; recordarSlotEnUrl(null, null);
        stepHorario();
      });
    }

    // Usability round 51, J6: after the order upload the sign-in step opened
    // with no word on the order, and the patient wondered what became of it.
    // With an order the server stored (its token) the step's line starts with
    // one short receipt of it; a file only read in the browser, its upload
    // failed, is not received (round 51 review, R2).
    function conOrdenRecibida(linea) {
      if (!wiz.token) return linea;
      var ok = T("service.order.received", null, "Recibimos tu orden.");
      return linea ? ok + " " + linea : ok;
    }

    // The step's line. On a children-only service — the rule is the one of
    // dependents.mjs, SD, never a copy of it — the account is of whoever asks:
    // say whose details these are and that the child's come next (usability
    // round 25, J4). Nobody's age is known before the sign-in and plan() gives
    // the turno to a holder the service attends, so the line never calls the
    // reader an adult. Without the module, the plain line.
    function authSub(SD) {
      return SD && SD.esPediatrico(servicio)
        ? T("service.auth.sub_minor", null, "Ingresá con tus datos. Si el turno es para un menor, los suyos van después.")
        : T("service.auth.sub", null, "Ingresá para autorizar el turno con tu identidad.");
    }

    // formulario: el import que stepCuenta() ya esperó (llegado o fallado), así
    // un módulo que no llegó no se vuelve a pedir antes de la recuperación.
    function mountAuth(formulario) {
      ensureStep("cuenta");
      setStep("auth");
      widenHost(840);
      // The form paints once the account module and its settings arrive; until
      // then a line holds its place, never an empty step (usability round 4
      // J49: a patient took the blank step for a dead end and left the turn).
      host.innerHTML = authLayoutHtml('<div class="wz-spin"><i></i> ' +
        T("service.auth.loading_form", null, "Cargando el formulario…") + '</div>');
      // Only a service with a top age can be a children's one: for it the
      // line waits for the module that knows (the next step needs it anyway).
      var conTope = !!servicio && !!servicio.edad && servicio.edad.max != null;
      setSub(conOrdenRecibida(conTope && !Dependents ? "" : authSub(Dependents)));
      if (conTope && !Dependents) {
        loadDependents().then(function (SD) { if (currentStep === "auth") setSub(conOrdenRecibida(authSub(SD))); },
          function () { if (currentStep === "auth") setSub(conOrdenRecibida(authSub(null))); });
      }
      wireAuthChange();
      var authHost = $("#wz-auth", host);
      (formulario || loadAccountForm()).then(function (mod) {
        // The user can choose another time while the module is still loading.
        // Never resurrect an auth screen into that now-detached host, and never
        // advance the wizard from callbacks owned by that stale step.
        if (currentStep !== "auth" || !host.contains(authHost) || $("#wz-auth", host) !== authHost) return;
        mod.renderAuth(authHost, {
          prefill: buildPrefill(),
          defaultMode: "registro",
          heading: false,
          // an animal has no coverage: its sign-up asks none (round 35, F10)
          sinCobertura: centroAnimales(),
          // el booleano marca "vino de crear cuenta / loguearse ACÁ mismo" vs "ya
          // tenía sesión abierta" — sólo se ofrece el nudge de stepOfrecerHijo()
          // cuando pasó por esta pantalla DENTRO del wizard, nunca con sesión ya
          // abierta (afterCuenta(false) desde stepCuenta).
          onDone: function (usuario) {
            if (currentStep !== "auth" || !host.contains(authHost) || $("#wz-auth", host) !== authHost) return;
            wiz.usuario = usuario || null; if (usuario) saveIdent(usuario); if (wiz.paciente) stepConfirm(); else afterCuenta(true);
          }
        });
      }).catch(function () {
        if (currentStep !== "auth" || !host.contains(authHost) || $("#wz-auth", host) !== authHost) return;
        var authLinkText = T("service.auth.link_text", null, "creá tu cuenta o ingresá");
        authHost.innerHTML = '<div class="wz-soft">' + T("service.auth.no_account",
          { link: '<a class="stz-link" href="/account">' + authLinkText + '</a>' },
          "Para continuar, {link} y volvé a esta página.") + '</div>';
      });
    }

    /* =================== ¿Para quién es la atención? ===================
       Ya no es un paso fijo del contador: dependientes.js:plan() decide si
       hace falta preguntar. No pediátrico -> siempre el titular, directo a
       Confirmá. Pediátrico sin hijos aptos -> alta obligatoria. Pediátrico
       con 1 hijo apto -> auto-selección, sin pantalla. Pediátrico con 2+ ->
       elegir entre ellos. */
    function fetchDependientes() {
      return fetch("/api/account/dependents", { credentials: "include" })
        .then(function (r) { return r.ok ? r.json().catch(function () { return {}; }) : {}; })
        .then(function (j) { return (j && j.dependientes) || []; })
        .catch(function () { return []; });
    }

    /* El módulo de personas a cargo no cargó (red, hash viejo, manifiesto
       ausente). En cualquier paso que necesitaba DECIDIR para quién es la
       atención eso es bloqueante: sin el módulo no hay forma segura de
       elegir al paciente, y mandar al titular derecho a Confirmá manda un
       adulto a un 400 del server en pediatría. Recuperación localizada con
       recarga — el skip silencioso del guard global de antes no vuelve. */
    function dependentsNoDisponibles() {
      widenHost(0);
      host.innerHTML = '<div class="sec">' + stepHeader("cuenta") +
        '<div class="wz-soft" role="alert">' +
        T("service.dependent.load_error", null, "No pudimos cargar la selección de paciente.") +
        ' <a class="stz-link" href="' + esc(location.href) + '">' +
        T("account.mine.dependents.reload", null, "Recargar la página") + '</a></div></div>';
      setTitle(T("service.who.title", null, "¿Para quién es la atención?"));
      setSub("");
    }

    function afterCuenta(viaAuth) {
      // A pets center (Zoonosis): the person who asks is the account holder and the one who is
      // attended is the animal, chosen in Confirmá — never a person in their care.
      if (centroAnimales()) { wiz.paciente = wiz.usuario; wiz.dependientes = []; stepConfirm(); return; }
      // Quien acaba de crear la cuenta o loguearse ACÁ no puede leer el prefetch
      // (se pidió sin sesión, o con la de otra persona): sólo vale cuando la
      // sesión ya estaba abierta al entrar.
      var stillHere = host.firstElementChild;
      var pedido = (!viaAuth && depsPrefetch) || fetchDependientes();
      depsPrefetch = null;
      pedido.then(function (deps) {
        if (stillHere && !host.contains(stillHere)) return;
        wiz.dependientes = deps;
        loadDependents().then(function (SD) {
          if (stillHere && !host.contains(stillHere)) return;
          var p = SD.plan(deps, servicio, wiz.usuario);
          var pediatrico = SD.esPediatrico(servicio);
          if (p.paso === "agregar") {
            if (pediatrico) {
              // Paediatric service, a holder of known age and nobody to pick:
              // the form with the reason, the service page as its way out
              // (a holder of unknown age gets the question instead).
              stepAgregarPaciente(function (dep) { wiz.paciente = dep || wiz.usuario; stepConfirm(); }, T("service.who.pediatric_lede", { servicio: servicioNombre() }, "{servicio} atiende a menores: agregalo para pedir el turno."), true);
            } else {
              // Non-paediatric service: ask first, then go to form
              stepOfrecerHijo(pacienteElegido);
            }
            return;
          }
          if (p.paso === "elegir") {
            stepElegirPaciente(deps, function (dep) { elegirPaciente(dep); stepConfirm(); });
            return;
          }
          wiz.paciente = p.paciente || wiz.usuario;
          // servicio NO pediátrico + recién creó/logueó su cuenta acá + todavía
          // no tiene hijos cargados -> un único ofrecimiento, skippeable, nunca
          // insistente (responsable del producto 2026-07-12: "no bloquear a nadie con esto").
          if (viaAuth && !pediatrico && !deps.length) { stepOfrecerHijo(); return; }
          stepConfirm();
        }).catch(function () {
          if (stillHere && !host.contains(stillHere)) return;
          dependentsNoDisponibles();
        });
      });
    }

    function stepEdadAntesDeOrden(usuario, deps) {
      // No upload control exists while the patient eligibility gate is open.
      // Release the bootstrap bridge now; when an eligible person is chosen,
      // stepOrden installs the native control that owns subsequent pastes.
      uploadUnavailable();
      ensureStep("cuenta");
      setStep("paciente-elegir");
      widenHost(680);
      wiz.usuario = usuario;
      wiz.dependientes = deps || [];
      wiz.paciente = usuario;
      var edadNum = Edad ? Edad.edadDesde(usuario && usuario.nacimiento) : null;
      host.innerHTML = '<div class="sec">' + stepHeader("cuenta") +
        '<div class="wz-card"><div class="wz-age-before-order">' + gateHtml(edadNum) + '</div>' +
        '<button type="button" class="wz-cta-lg" id="wz-age-add" style="margin-top:18px;">' +
        T("service.age.add_dependent", null, "Agregar persona a cargo") + '</button></div></div>';
      setTitle(T("service.who.title", null, "¿Para quién es la atención?"));
      setSub(T("service.who.before_order_sub", null, "Elegí a la persona antes de subir una orden."));
      $("#wz-age-add", host).addEventListener("click", function () {
        stepAgregarPaciente(function (dep) {
          if (!dep) { stepEdadAntesDeOrden(usuario, wiz.dependientes || []); return; }
          wiz.paciente = dep;
          var edadDep = Edad ? Edad.edadDesde(dep.nacimiento) : null;
          if (Edad && !Edad.aptoPorEdad(servicio, edadDep).ok) {
            stepEdadAntesDeOrden(usuario, wiz.dependientes || []);
            return;
          }
          stepOrden();
        });
      });
    }

    function startOrdenConEdad() {
      var limites = (servicio && servicio.edad) || {};
      if (!Edad || (limites.min == null && limites.max == null)) { stepOrden(); return; }
      var stillHere = host.firstElementChild;
      fetchSesion().then(function (usuario) {
        if (stillHere && !host.contains(stillHere)) return;
        if (!usuario) { stepOrden(); return; }
        return fetchDependientes().then(function (deps) {
          if (stillHere && !host.contains(stillHere)) return;
          wiz.usuario = usuario;
          saveIdent(usuario);
          wiz.dependientes = deps;
          var edadTitular = Edad.edadDesde(usuario.nacimiento);
          // An unknown age stops nobody, except on a children-only service
          // (the limit Dependents.esPediatrico reads): there the holder
          // answers «¿Para quién es la atención?» first (round 9 J121, round
          // 26 J3). Everywhere else she goes straight on, with no module to
          // wait for and none whose failure could block her.
          var soloChicos = limites.max != null && Number(limites.max) < 18;
          if (edadTitular == null ? !soloChicos : Edad.aptoPorEdad(servicio, edadTitular).ok) {
            wiz.paciente = usuario;
            stepOrden();
            return;
          }
          loadDependents().then(function (SD) {
            if (stillHere && !host.contains(stillHere)) return;
            var p = SD.plan(deps, servicio, usuario);
            if (p.paciente) {
              wiz.paciente = p.paciente;
              stepOrden();
            } else if (p.paso === "elegir") {
              stepElegirPaciente(deps, function (dep) { elegirPaciente(dep); stepOrden(); });
            } else {
              stepEdadAntesDeOrden(usuario, deps);
            }
          }).catch(function () {
            if (stillHere && !host.contains(stillHere)) return;
            dependentsNoDisponibles();
          });
        });
      }).catch(stepOrden);
    }

    /* The form always keeps «Cancelar». `salida`: nobody of this account can
       be picked instead, so it also names the page of the service — the way
       out that does not end in a turno (review of usability round 26). */
    function stepAgregarPaciente(onDone, customLede, salida) {
      ensureStep("cuenta");
      widenHost(0);
      host.innerHTML = '<div class="sec">' + stepHeader("cuenta") + '<div id="wz-paciente"></div></div>';
      setTitle(T("service.who.title", null, "¿Para quién es la atención?"));
      setStep("paciente-agregar"); // recién acá hay una pantalla real que reproducir con "Atrás"
      var pacHost = $("#wz-paciente", host);
      loadDependents().then(function (SD) {
        // El usuario puede elegir otro horario o volver con "Atrás" mientras
        // el módulo sigue en vuelo: nunca pintar el alta sobre un host ya
        // reemplazado ni avanzar el wizard desde un paso abandonado (mismo
        // guard de staleness que mountAuth).
        if (currentStep !== "paciente-agregar" || !host.contains(pacHost) || $("#wz-paciente", host) !== pacHost) return;
        SD.renderAgregar(pacHost, {
          lede: customLede || T("service.who.add_lede", null, "Agregalo una vez para pedir turnos a su nombre."),
          onAdded: function (dep) { wiz.dependientes = (wiz.dependientes || []).concat([dep]); onDone(dep); },
          onCancel: function () { onDone(null); },
          salida: salida ? { href: "/service/" + encodeURIComponent(servicio.id), texto: servicioNombre() } : null
        });
      }).catch(function () {
        if (currentStep !== "paciente-agregar" || !host.contains(pacHost) || $("#wz-paciente", host) !== pacHost) return;
        dependentsNoDisponibles();
      });
    }

    /* `deps` son las personas a cargo SIN filtrar: el filtro por edad lo hace
       el propio módulo (pacientesAptos) cuando ya cargó — es su decisión, no
       la de este paso. The holder is in the list whenever the module cannot
       say she does not fit. */
    function stepElegirPaciente(deps, onDone) {
      ensureStep("cuenta");
      widenHost(0);
      host.innerHTML = '<div class="sec">' + stepHeader("cuenta") + '<div id="wz-paciente"></div></div>';
      setTitle(T("service.who.title", null, "¿Para quién es la atención?"));
      setStep("paciente-elegir");
      var pacHost = $("#wz-paciente", host);
      loadDependents().then(function (SD) {
        if (currentStep !== "paciente-elegir" || !host.contains(pacHost) || $("#wz-paciente", host) !== pacHost) return;
        SD.renderElegir(pacHost, {
          aptos: SD.pacientesAptos(wiz.usuario, deps || [], servicio),
          sinNombre: T("service.patient.myself", null, "Yo"),
          lede: T("service.who.choose_lede", null, "Elegí quién va a recibir la atención."),
          onSelect: function (dep) { onDone(dep); }
        });
      }).catch(function () {
        if (currentStep !== "paciente-elegir" || !host.contains(pacHost) || $("#wz-paciente", host) !== pacHost) return;
        dependentsNoDisponibles();
      });
    }

    /* The person answered «¿Para quién es la atención?»: the one writer of
       who the turno is for once somebody chose. `titularElegido` is the
       holder's own word — what lets Confirmá be drawn in her name on a
       children's service that cannot be shown to attend her. */
    function elegirPaciente(p) {
      wiz.paciente = p || wiz.usuario;
      wiz.titularElegido = p === wiz.usuario;
    }

    /* The patient of this turno, once «¿El turno es para otra persona?» is
       answered: the person just added, or the holder. */
    function pacienteElegido(dep) {
      wiz.paciente = dep || wiz.usuario;
      stepConfirm();
    }

    /* «¿El turno es para otra persona?» — one screen for both ways in (the
       holder the service can't attend, and the nudge right after signing up).
       `onDone(dep)` gets the person added, or null for «No, es para mí».
       Whoever she just added is who this turno is for (usability round 5
       J68: a mother added her baby and Confirmá still said "Para" her). A
       person the service cannot attend by age never becomes the patient, and
       the turno never silently goes in the holder's name instead (review of
       round 23 J7): the question comes back with one line saying so, its two
       answers being the way forward. */
    function stepOfrecerHijo(onDone, aviso) {
      onDone = onDone || pacienteElegido;
      ensureStep("cuenta");
      setStep("ofrecer-hijo");
      widenHost(0);
      host.innerHTML = '<div class="sec">' + stepHeader("cuenta") +
        (aviso ? '<p class="wz-hijo-edad" role="status">' + aviso + "</p>" : "") +
        '<div class="wz-btnstack">' +
          '<button type="button" class="wz-cta-lg" id="wz-hijo-si">' + T("service.dependent.ask_other", null, "Sí, para un hijo u otra persona") + '</button>' +
          '<button type="button" class="wz-cta-sec" id="wz-hijo-no">' + T("service.dependent.ask_self", null, "No, es para mí") + '</button>' +
        "</div></div>";
      // Usability round 23 J7: the old question about booking for children,
      // answered «Ahora no», hid that it books the turno in the holder's name.
      setTitle(T("service.dependent.ask_title", null, "¿El turno es para otra persona?"));
      setSub(T("service.dependent.ask_sub", null, "Agregala una vez y la próxima vez el turno sale directo, sin volver a cargar sus datos."));
      $("#wz-hijo-no", host).addEventListener("click", function () { onDone(null); });
      $("#wz-hijo-si", host).addEventListener("click", function () {
        stepAgregarPaciente(function (dep) {
          var fuera = dep && Dependents && typeof Dependents.aptosPorEdad === "function" &&
            !Dependents.aptosPorEdad([dep], servicio).length;
          if (fuera) { stepOfrecerHijo(onDone, edadNoAtiende(dep)); return; }
          onDone(dep);
        });
      });
    }

    /* One short line: this service does not attend that person's age. */
    function edadNoAtiende(dep) {
      return T("service.dependent.age_out", { servicio: esc(servicioNombre()), name: esc(personName(dep || {})) },
        "{servicio} no atiende a {name} por su edad.");
    }

    /* =================== PASO 4 · Confirmá =================== */
    /* Vacío si la persona no tiene nombre (una cuenta del portal todavía no lo
       tiene): quien lo dibuja decide qué decir en su lugar, nunca un guion. */
    function personName(u) { return L.personName(u); }
    /* A dependent's relationship («Madre», «Pareja»), with the one label
       dependents.mjs owns; "" for «otro» or while that module is not loaded. */
    function vinculoDe(p) {
      if (!p || !Dependents || typeof Dependents.vinculoMeta !== "function") return "";
      return Dependents.vinculoMeta(p.vinculo);
    }
    /* El paciente del turno. Cuando es el titular, siempre es la cuenta de
       AHORA: la sesión se vuelve a leer (o se guarda el nombre que acaba de
       escribir) y wiz.usuario pasa a ser otro objeto, mientras wiz.paciente
       seguía siendo la copia vieja, todavía sin nombre. */
    function pacienteDelTurno() {
      var r = L.pacienteDelTurno(wiz);
      if (r.adopta) wiz.paciente = r.paciente;
      return r.paciente;
    }
    /* The given name of the person the turno is for when that is not the
       account holder (a son), "" otherwise — «Qué llevar» then names whose
       DNI (usability round 48, J5). One rule with the mail: Prep.paraQuien,
       twin of send._para_quien (its code review, N1). */
    function paraQuien() {
      var u = wiz.usuario;
      if (!Prep || typeof Prep.paraQuien !== "function") return "";
      return Prep.paraQuien(wiz.paciente, u && u.dni, Format && Format.nombre);
    }
    /* El contacto de escape ("¿Te trabás en algún paso? Escribile a…") entra a
       la tarjeta, abajo del botón (responsable del producto, 2026-07-28: "make it below Enviar
       solicitud, but on the white rectangle"). Lo escribe el server una sola
       vez, en el `<p class="wizard-help">` del shell: acá se lee de ahí y se
       reimprime adentro, y el original se esconde — así sigue habiendo UNA
       sola frase y los otros pasos del wizard la conservan donde estaba. */
    var HELP_EL = document.querySelector(".wizard-help");
    var HELP_HTML = HELP_EL ? HELP_EL.innerHTML : "";
    function ayudaHtml() {
      return HELP_HTML ? '<p class="wz-ayuda">' + HELP_HTML + "</p>" : "";
    }
    function ayudaEnShell(mostrar) {
      if (HELP_EL) HELP_EL.hidden = !mostrar;
    }

    /* La tarjeta del turno: arriba de todo, porque ES lo que se viene a
       confirmar. Fecha y hora grandes (la hora en mono, se lee de un vistazo)
       con su "Cambiar día u hora" pegado al lado, y debajo qué es y dónde
       — cada dato con su "Cambiar" junto al dato que cambia. */

    /* NO hay reloj a la vista (responsable del producto, 2026-07-28: "don't show this ticker
       because it will only distract"). Confirmar lleva segundos y el 99% de la
       gente termina muy antes de que el hold importe; un contador corriendo
       arriba de la pantalla sólo apura a quien no necesita apurarse. El aviso
       aparece SÓLO en el último minuto, y aparece en el botón — el único lugar
       donde ya se está mirando cuando queda algo por hacer. */
    function enLetras(n) { return L.enLetras(n); }
    function segundosTexto(n) { return L.segundosTexto(n); }
    function holdRestante() { return L.holdRestante(wiz, Date.now()); }
    // Segunda línea del botón Enviar. Vacía casi siempre; en el último minuto
    // dice cuánto le queda guardado el horario, y al vencerse lo dice también
    // en vez de callarse — el envío se intenta igual, porque la palabra final
    // es el 409 de /api/requests, que sabe volver a la grilla sin perder nada.
    function holdAvisoTexto() {
      // the number is spelled in Spanish (lang-coupled algorithm, see service-logic.mjs)
      return L.holdAvisoTexto(holdRestante(), T);
    }
    var holdTicker = null;
    function holdTickerStop() { if (holdTicker) { clearInterval(holdTicker); holdTicker = null; } }
    function holdTickerStart() {
      holdTickerStop();
      if (holdRestante() == null) return;
      holdTicker = setInterval(function () {
        var el = $("#wz-send-aviso", host);
        if (!el) { holdTickerStop(); return; }
        var txt = holdAvisoTexto();
        if (el.textContent !== txt) el.textContent = txt;
        if (holdRestante() <= 0) holdTickerStop();
      }, 1000);
    }
    /* The turno is drawn by THE appointment card (platform/appointment-card.mjs,
       the one «Mis turnos» draws), the same on Confirmá (state `draft`: nothing
       sent yet, names as text) and on the receipt (the request just saved).
       What only one of them says stays beside the card: who attends when the
       time names nobody, «Tu caso», the patient, the order. «Al calendario»
       lives after sending (the saved request's file) and in «Mis turnos»;
       before sending there is nothing to put in a calendar (plan 2026-11-10). */
    var cardApi = null;
    function Card() {
      if (!Cards) return null;
      if (!cardApi) {
        cardApi = Cards.create({
          T: T, esc: esc,
          dates: function () { return Dates; },
          prep: function () { return Prep; },
          serviceName: function () { return servicioNombre(); },
          center: function () {
            return { name: centroNombre || centro.name || "", address: String(centro.address || "").trim() };
          },
        });
      }
      return cardApi;
    }
    // The turno as the card reads it (the server's PatientRequest shape),
    // from what the wizard holds: service, center, room, the doctor of the
    // picked time and that doctor's portrait.
    function turnoFila(extra) {
      var fila = {
        servicio_id: servicio.id, servicio_nombre: servicioNombre(), centro_slug: servicio.centro,
        consultorio: data.consultorio || "",
        medico_asignado: wiz.slotMedico || null, medico_asignado_id: wiz.slotMedicoId || null,
        medico_foto_style: (wiz.slotMedicoId && MEDICO_FOTO[wiz.slotMedicoId]) || "",
      };
      Object.keys(extra || {}).forEach(function (k) { fila[k] = extra[k]; });
      return fila;
    }
    function turnoCardHtml() {
      if (!wiz.preferencia) return "";
      // The doctor is the H1 («Turno con …», turnoConTitulo): the card does
      // not repeat the name, it keeps the person's portrait next to the time.
      var conH1 = !!turnoConTitulo("confirm");
      var conHora = !!(wiz.slotDia && wiz.slotHora);
      // Sin turno real: el rótulo no puede sonar a horario confirmado (responsable del producto
      // 2026-07-11: "no overpromise") — dice lo que pasa después.
      var cuando = conHora ? friendlyDia(wiz.slotDia) + ", " + wiz.slotHora
        : T("service.noslots.card_head", null, "Te contactamos");
      // "Cambiar día u hora" (one name with Mis turnos, usability round 26 J6) va pegado a la fecha (responsable del producto, 2026-07-28).
      var cambiar = '<button type="button" class="wz-change-link" id="wz-change-time">' + (conHora
        ? T("service.common.change_datetime", null, "Cambiar día u hora")
        : T("service.common.change", null, "Cambiar")) + "</button>";
      var cambiarCentro = data.puede_cambiar_centro && !CAMBIO
        ? '<button type="button" class="wz-change-link wz-change-centro" id="wz-change-centro">' + T("service.common.change_center", null, "Cambiar centro") + "</button>"
        : "";
      var nota = conHora ? ""
        : (wiz.caso
          ? '<p class="wz-pref-note wz-caso-echo">' + esc(T("service.noslots.card_case", { texto: wiz.caso }, "Tu caso: {texto}")) + "</p>"
          : "") +
          '<p class="wz-pref-note">' + (wiz.caso
            ? T("service.noslots.card_note_case", null, "Leemos tu caso y te contactamos para darte la fecha.")
            : T("service.noslots.card_note", null, "Te contactamos para darte la fecha.")) + "</p>";
      // A time taken from the service's shared agenda names nobody: the card
      // says who decides, instead of leaving the patient to guess which of the
      // service's doctors it is (usability round 2, J24). A turno that confirms
      // itself gets its doctor from the server on sending, so «lo asigna el
      // centro» is never said here (round 3, J33); the hold names that doctor
      // in advance when it knows them (round 22, J6, below).
      var confirmaAlEnviar = !!(servicio.auto_confirmar || servicio.apertura_mismo_dia);
      // A time that names nobody, in a service two or more people attend
      // with their own hours: the choice of who attends, each one opening
      // that person's grid, instead of «lo asigna el centro» (round 9, J118).
      // An animal's turno says nothing of who sees it: nobody wonders (Ivan, 2026-11-28).
      // Only the people whose own hours hold the time picked: one of them is
      // named, not offered with the others (usability round 20, J3 — «Podés
      // elegir…» listed three cardiologists for a time only one of them had).
      // The one person is kept on the wizard: the request carries them and
      // the receipt names them as Confirmá did (code review of round 20).
      // A turno that confirms itself names the doctor the server will put on
      // it (the slot hold says who, usability round 22, J6), through the same
      // `profesionalDelTurno` the receipt reads, so the two never disagree.
      // «Cambiar día» of a confirmed turno says what the server will do with
      // an unnamed time: a held turno stays with its own doctor and offers
      // nobody else; one free to move stays with its own doctor while that
      // doctor holds the time too (`_moved_to_doctor`; code review of round 24).
      var elegir = "";
      wiz.slotUnico = null;
      if (conHora && !wiz.slotMedico && !centroAnimales()) {
        var conHoraDe = quienesTienenLaHora();
        var fijo = cambioFijo();
        var suyo = cambio && cambio.estado === "aprobada"
          ? conHoraDe.filter(function (p) { return esSuMedico(p.id, p.nombre); })[0] : null;
        // its own doctor among the holders: sent with the move, so the server
        // keeps the turno with them and not with another holder of the minute
        if (suyo) wiz.slotUnico = suyo;
        else if (conHoraDe.length === 1 && !fijo) wiz.slotUnico = conHoraDe[0];
        var nombrado = fijo ? String(cambio.medico_asignado || "")
          : conHoraDe.length > 1 ? (suyo ? suyo.nombre : "") : profesionalDelTurno();
        elegir = nombrado
          ? '<p class="wz-pref-note">' + T("service.slots.attended_by", { name: "<strong>" + esc(nombrado) + "</strong>" },
              "Te atiende {name}.") + "</p>"
          : fijo ? "" : quienesHtml(conHoraDe, "");
      }
      var asigna = elegir || ((conHora && !wiz.slotMedico && !confirmaAlEnviar && !centroAnimales())
        ? '<p class="wz-pref-note">' + T("service.assigned_by_center", null, "El profesional lo asigna el centro.") + "</p>"
        : "");
      var C = Card();
      var borrador = C ? turnoFila(conHora ? { turno_dt: wiz.slotDia + "T" + wiz.slotHora } : {}) : null;
      var tarjeta = C
        ? C.cardHtml(borrador, {
            state: "draft", when: cuando, whenAction: cambiar, placeAction: cambiarCentro,
            // who attends when the time names nobody is said beside the card
            whom: false, doctorNamed: conH1, assignedByCenter: false,
          })
        // without the card module: the turno in one line, its «Cambiar» buttons beside it
        : '<p class="wz-pref-note">' + esc([servicioNombre(), cuando].filter(Boolean).join(", ")) + " " + cambiar +
          (cambiarCentro ? " " + cambiarCentro : "") + "</p>";
      // the receipt's icons travel while the person reads Confirmá (round 25, J6)
      if (C) C.warmReceipt(borrador);
      return '<div class="wz-turno-card mt-wrap">' + tarjeta + asigna + nota + "</div>";
    }
    function sinOrdenNota() {
      if (wiz.ordenPreview || wiz.token || wiz.ordenFilename) return "";
      return servicio.modo === "solicitud" && !centroAnimales()
        ? '<div class="wz-soft wz-sin-orden">' + esc(T("service.success.no_order", null,
            "Este turno no pide orden. Si tenés una derivación, llevala el día del turno.")) + "</div>"
        : "";
    }
    function ordenSummary() {
      // Con foto al costado no hace falta esta fila — la preview alcanza
      // (responsable del producto 2026-07-12). Eso incluye la orden que llegó YA analizada desde
      // "Subí tu orden" o de vuelta del SSO (sólo el token, sin los bytes en
      // memoria: service.js:512-528): stepConfirm prueba la miniatura que
      // sirve el servidor ahí mismo, al costado, así que esta fila se queda
      // afuera mientras esa prueba está en curso (wiz.ordenNoEsFoto null).
      // Si el servidor confirmó que NO es una imagen (PDF, o la miniatura
      // falló) degradamos con gracia: chip de documento + "Cambiar" que
      // vuelve a subirla (replaya stepOrden) — nunca un nombre de archivo
      // pelado.
      if (wiz.ordenPreview) return "";
      if (wiz.token && !wiz.ordenNoEsFoto) return "";
      if (!wiz.ordenFilename && !wiz.token) {
        // No order and none needed: the receipt's line, said before sending
        // too — a patient who lost the paper could not tell he would be
        // seen until the request was sent (usability round 17, J5)
        // On Confirmá it stands under «Pedir el turno» (sinOrdenNota): it is
        // not needed to decide, and over the button it pushed it off the
        // first screen of a phone.
        return "";
      }
      var nombre = wiz.ordenFilename ? esc(wiz.ordenFilename) : T("service.order.uploaded_fallback", null, "Orden subida");
      return '<div class="wz-orden-doc">' +
        '<svg class="wz-orden-doc-icon" viewBox="0 0 24 24" fill="none" aria-hidden="true">' +
          '<path d="M6 2h8l6 6v13a1 1 0 0 1-1 1H6a1 1 0 0 1-1-1V3a1 1 0 0 1 1-1Z" stroke="currentColor" stroke-width="1.6" stroke-linejoin="round"/>' +
          '<path d="M14 2v6h6" stroke="currentColor" stroke-width="1.6" stroke-linejoin="round"/>' +
        "</svg>" +
        '<span class="wz-orden-doc-name">' + nombre + "</span>" +
        '<button type="button" class="wz-change-link" id="wz-change-orden">' + T("service.common.change", null, "Cambiar") + '</button></div>';
    }
    // URL de la miniatura que sirve el servidor para una orden que sólo
    // llegó por token (booking_requests._orden_preview): posesión del token
    // ES la autorización, igual que orden_token en /api/requests — nunca
    // pedimos sesión para esto. Devuelve 404 si no es imagen (PDF).
    function ordenPreviewUrl() {
      return wiz.token ? "/api/orden-preview/" + encodeURIComponent(wiz.token) : null;
    }
    function dniMismatchNote(u) {
      // Sin DNI real detrás de la cuenta la comparación no tiene sentido: la
      // orden trae el documento de la persona, la clave de la cuenta no es un
      // documento — la nota "otro DNI" sería siempre un falso positivo.
      if (!u || u.identity_kind === "synthetic") return "";
      var ordenDni = wiz.ai && wiz.ai.campos && wiz.ai.campos.dni && wiz.ai.campos.dni.valor;
      ordenDni = ordenDni ? onlyDigits(ordenDni) : "";
      var sesDni = u.dni ? onlyDigits(u.dni) : "";
      if (ordenDni && sesDni && ordenDni !== sesDni) {
        var dniEsc = esc(formatDni(ordenDni));
        return '<div class="wz-soft">' + T("service.order.dni_mismatch", { dni: dniEsc }, "La orden trae otro DNI ({dni}) — la revisa una persona.") + "</div>";
      }
      return "";
    }

    /* "¿Cómo te avisamos?" — los datos SON los de la cuenta, así que se leen,
       no se completan: quien ya los tiene cargados no vuelve a tipearlos
       (mockup 2026-07-28). Se pasan a editables cuando faltan (si no, no habría
       forma de avisarle a nadie) o cuando la persona toca "Cambiar" — el flujo
       nunca la manda a Mi cuenta a mitad del trámite. */
    var CONTACTO_LAB = { tel: "WhatsApp", email: "Email" };
    // Qué campo está en modo edición: "", "tel", "email" o "todo". Por campo y
    // no global, porque "Cambiar" vive al lado del dato que cambia — abrir los
    // dos al tocar uno haría del link una mentira (hook de proximidad).
    var contactoEditando = "";
    function editando(kind) {
      return contactoEditando === "todo" || contactoEditando === kind;
    }
    /* El teléfono del TURNO es el que se escribe en este paso (wiz.contactoTurno).
       El de la cuenta sólo cambia si la persona tilda «Guardar también en mi
       cuenta»; una cuenta SIN teléfono lo completa, que no pisa nada. Regla de
       El responsable del producto, hub, 2026-10-23: el teléfono de la cuenta no se pisa sin el
       consentimiento del paciente. La cuenta es siempre la de quien saca el
       turno (`u`), también cuando el paciente es un hijo. */
    function telefonoDelTurno(u) { return L.telefonoDelTurno(wiz, u); }
    function mismoTelefono(a, b) { return L.mismoTelefono(Format, a, b); }
    function ofreceGuardarTelefono(u) { return L.ofreceGuardarTelefono(Format, wiz, u); }
    function telefonoParaCuenta(u, guardar) { return L.telefonoParaCuenta(Format, wiz, u, guardar); }
    /* Lo que Confirmá le manda a la cuenta, o null si el paso no cambia nada
       de ella (el número del turno solo no es un cambio de la cuenta). */
    function cuentaAActualizar(u, nombre, apellido, email, guardarTel) {
      return L.cuentaAActualizar(Format, wiz, u, nombre, apellido, email, guardarTel);
    }
    function guardarTelefonoHtml(u) {
      if (!ofreceGuardarTelefono(u)) return "";
      return '<label class="wz-guardar-op" for="wz-guardar-tel"><input type="checkbox" id="wz-guardar-tel"' +
        (wiz.guardarTelCuenta ? " checked" : "") + "><span>" +
        T("service.contact.save_to_account", null, "Guardar también en mi cuenta") + "</span></label>" +
        '<p class="wz-sec-p wz-guardar-nota">' +
        T("service.contact.this_turn_only", { tel: esc(Format.telTexto(u.contacto)) },
          "Este número es para este turno. Tu cuenta sigue con el {tel}.") + "</p>";
    }
    function contactField(kind, value) {
      var isTel = kind === "tel";
      var display = isTel ? Format.telTexto(value) : String(value || "").trim();
      return '<div class="wz-dato-col wz-dato-col--edit"><label class="wz-lab" for="wz-contact-' + kind + '">' + CONTACTO_LAB[kind] + "</label>" +
        '<input class="wz-editin' + (isTel ? " wz-editin--tel" : "") + '" id="wz-contact-' + kind + '" type="' +
        (isTel ? "tel" : "email") + '" inputmode="' + (isTel ? "tel" : "email") + '" autocomplete="' +
        (isTel ? "tel" : "email") + '" value="' + esc(display) + '" placeholder="' +
        (isTel ? esc(telPista()) : esc(T("service.contact.email_placeholder", null, "vos@ejemplo.com"))) + '"></div>';
    }
    // The phone field's example is the installation's own (window.SANA_PHONE_HINT,
    // site_identity.phone_hint via the page's boot script); none → no example,
    // never another installation's area code (usability round 55).
    function telPista() {
      var h = typeof window !== "undefined" ? window.SANA_PHONE_HINT : "";
      return typeof h === "string" ? h : "";
    }
    /* El dato, linkeado, y su "Cambiar" a 10px — nunca contra el margen
       derecho (responsable del producto, 2026-07-28). El teléfono va a WhatsApp y el mail a
       mailto: es lo que la persona quiere hacer si lo ve mal, y en el panel el
       hospital ya lo tiene así (format.mjs, el MISMO módulo). Sin rótulo: el
       ícono dice qué es (responsable del producto, 2026-10-27), y su alt lo dice en voz alta. */
    var CONTACTO_ICO = { tel: "/static/icons/whatsapp-sf-regular.svg", email: "/static/icons/email-sf-regular.svg" };
    function contactValue(kind, value) {
      var isTel = kind === "tel";
      var html = isTel
        ? Format.telHtml(value)
        : Format.emailHtml(value);
      return '<div class="wz-dato-col"><div class="wz-dato">' +
        '<img class="wz-ico" src="' + CONTACTO_ICO[kind] + '" alt="' + CONTACTO_LAB[kind] + '" width="20" height="20">' +
        '<span class="wz-val">' + html + "</span>" +
        '<button type="button" class="wz-change-link" data-contact-edit="' + kind + '">' + T("service.common.change", null, "Cambiar") + '</button></div></div>';
    }
    /* Título y datos en una sección sin recuadro (responsable del producto, 2026-10-27). La cuenta
       verificada ya no lleva sello: ocupaba una línea entera y no le pide
       nada a la persona. */
    function contactoSection(u) {
      var tel = telefonoDelTurno(u);
      var email = u.email || "";
      // Un dato que falta se pide en el acto; el que está, se muestra.
      var editTel = editando("tel") || !tel;
      var editEmail = editando("email") || !email;
      return '<div class="wz-avisos">' +
        '<div class="wz-avisos-h"><div class="wz-sec-t">' + T("service.contact.how_title", null, "¿Cómo te avisamos?") + "</div></div>" +
        // A service that confirms by itself has nobody left to confirm it
        // (usability study 2026-11-26): the promise is only «if it changes».
        // Same rule as the server (booking_create._step_auto_confirmation):
        // only a concrete time confirms by itself; band-only stays pending.
        '<p class="wz-sec-p">' + ((servicio.auto_confirmar || servicio.apertura_mismo_dia) && wiz.slotDia && wiz.slotHora
          ? T("service.contact.notice_auto", null, "Te escribimos si algo cambia.")
          : T("service.contact.notice_when", null,
            "Te escribimos cuando te confirmemos el turno, y si algo cambia.")) + "</p>" +
        '<div class="wz-cuenta" id="wz-cuenta">' +
          (editTel ? contactField("tel", tel) : contactValue("tel", tel)) +
          (editEmail ? contactField("email", email) : contactValue("email", email)) +
        "</div>" +
        '<div class="wz-guardar-cuenta" id="wz-guardar-cuenta" aria-live="polite">' + guardarTelefonoHtml(u) + "</div>" +
        '<p class="wz-contact-error" id="wz-contact-error" aria-live="polite"></p></div>';
    }

    /* An account that came from the municipal portal has no name yet (the
       portal sends none): the first booking asks for it, right here, and it
       is saved with the contact — never a detour to Mi cuenta. */
    function faltaNombre(u) {
      return !String(u.nombre || "").trim() || !String(u.apellido || "").trim();
    }
    /* `paraOtro`: the turno is for a person in care. Right under «Para Lucía
       Prueba · Hijo/a» a bare «¿Cómo te llamás?» read as asking the
       daughter's name (usability round 7, #46): the title then says it is
       the holder's own. */
    function nombreSection(u, paraOtro) {
      function campo(key, label, auto) {
        return '<div class="wz-dato-col wz-dato-col--edit"><label class="wz-lab" for="wz-name-' + key + '">' + label + "</label>" +
          '<input class="wz-editin" id="wz-name-' + key + '" type="text" autocomplete="' + auto + '" value="' +
          esc(u[key] || "") + '"></div>';
      }
      return '<div class="wz-avisos">' +
        '<div class="wz-avisos-h"><div class="wz-sec-t">' + (paraOtro
          ? T("service.confirm.name_title_holder", null, "Y vos, ¿cómo te llamás?")
          : T("service.confirm.name_title", null, "¿Cómo te llamás?")) + "</div></div>" +
        '<div class="wz-cuenta wz-cuenta--par">' +
          campo("nombre", T("service.confirm.first_name", null, "Nombre"), "given-name") +
          campo("apellido", T("service.confirm.last_name", null, "Apellido"), "family-name") +
        "</div>" +
        '<p class="wz-contact-error" id="wz-name-error" aria-live="polite"></p></div>';
    }

    /* ---- Animals (Zoonosis): «¿Para qué animal?» in Confirmá --------------------------------
       The animals belong to the account (/api/account/animals), apart from the people. The person
       picks one of theirs or adds one; the castration service never takes one already neutered. */
    function centroAnimales() { return !!(data.centro && data.centro.animales); }
    function esCastracion() { return !!servicio.castracion; }
    function fetchAnimales() {
      return fetch("/api/account/animals", { credentials: "include" })
        .then(function (r) { return r.ok ? r.json() : null; })
        .then(function (j) { if (j && j.preguntas) wiz.preguntas = j.preguntas; return j && j.animales ? j.animales : null; })
        .catch(function () { return null; });
    }
    /* The species the service is for, read from the catalog field `especie` and from nothing else (never
       guessed from the service's name); "" when the catalog does not say. */
    function especieDelServicio() { return L.especieDelServicio(servicio); }
    /* The new-animal form of the step. Only what can be booked here is asked: a service for one species
       takes that species without a question, and the castration service has no «Ya está castrado» box. */
    function animalFormHtml(F, Tiles) {
      return '<div class="wz-an-form" id="wz-an-form">' +
        F.formHtml({ prefix: "wz-an", T: T, Tiles: Tiles, especie: especieDelServicio(),
          castrado: esCastracion() ? "" : '<label class="wz-check"><input type="checkbox" id="wz-an-castrado"> <span id="wz-an-castrado-text">' +
            T("account.animals.neutered", null, "Ya está castrado") + "</span></label>" }) +
        '<p class="wz-contact-error" id="wz-an-error" aria-live="polite"></p>' +
        // Secondary on purpose: «Pedir el turno» stays the one filled button of the screen.
        '<button type="button" class="wz-cta-sec" id="wz-an-guardar"><span>' + T("account.animals.save", null, "Guardar el animal") + "</span></button>" +
        "</div>";
    }
    /* The questions of the castration service, asked for the chosen animal (Zoonosis). Radio buttons, one
       question at a time apart from the others, the options as large as the rest of the wizard; the answers
       are kept in `wiz.respuestas` and travel with the request, nothing is refused here. */
    function preguntasDe(a) {
      return L.preguntasDe(esCastracion(), wiz.preguntas, a);
    }
    function preguntasHtml(a) {
      var qs = preguntasDe(a);
      if (!qs.length) return "";
      return '<div class="wz-an-questions">' + qs.map(function (q) {
        return '<fieldset class="wz-center-picker wz-an-q" data-q="' + esc(q.id) + '"><legend>' + esc(q.texto) + "</legend>" +
          q.opciones.map(function (o) {
            return '<label class="wz-check"><input type="radio" name="wz-q-' + esc(q.id) + '" value="' + esc(o) + '"' +
              (wiz.respuestas && wiz.respuestas[q.id] === o ? " checked" : "") + "> " + esc(o) + "</label>";
          }).join("") + "</fieldset>";
      }).join("") + "</div>";
    }
    /* The first required question without an answer, or null when all are answered. */
    function preguntaFaltante() {
      return L.preguntaFaltante(preguntasDe(wiz.animalSel), wiz.respuestas);
    }
    /* The unanswered question says so itself and comes into view with its first option focused: the
       message next to the button is off screen once the page scrolls up to the question (usability
       round 3, J37: «Pedir el turno» looked like it did nothing). */
    function marcarPreguntaFaltante(q, texto) {
      var cajas = host.querySelectorAll(".wz-an-q"), caja = null;
      for (var i = 0; i < cajas.length; i++) if (cajas[i].getAttribute("data-q") === String(q.id)) caja = cajas[i];
      if (!caja) return;
      var nota = caja.querySelector(".wz-an-q-falta");
      if (!nota) {
        nota = document.createElement("p");
        nota.className = "wz-pref-note wz-an-q-falta";
        nota.style.color = "var(--accent)";
        caja.appendChild(nota);
      }
      nota.textContent = texto;
      if (caja.scrollIntoView) caja.scrollIntoView({ block: "center" });
      var primera = caja.querySelector("input[type=radio]");
      if (primera && primera.focus) primera.focus({ preventScroll: true });
    }
    /* `?animal=<id>`: the animal «Mis animales» sent here («Pedir turno de …»).
       Chosen once in Confirmá when it can still be booked for this service; otherwise the usual choice. */
    var animalPedidoLeido = false;
    function animalPedido() {
      if (animalPedidoLeido) return "";
      animalPedidoLeido = true;
      try { return L.animalParam(window.location.search); } catch (e) { return ""; }
    }
    /* The saved animals the step offers: those that can still be booked for the service — its species
       when the catalog names one; castration: not neutered yet; no open booking of its own. The others
       are simply not offered, with no sentence about them: nobody needs to be told that a neutered cat
       is not booked for castration (Ivan, 2026-11-28). */
    function animalesDelPaso(animales, servicioId, castra, especie) {
      return L.animalesDelPaso(animales, servicioId, castra, especie);
    }
    /* After an animal is chosen the step gets much shorter: bring its start back under the site's sticky
       header — the title too when the animal's box still fits below it, else the box alone. */
    function mostrarPasoAnimal(box) {
      if (!box || !box.getBoundingClientRect || typeof window.scrollTo !== "function") return;
      var nav = document.getElementById("stznav");
      var tope = (nav && nav.getBoundingClientRect ? Math.max(0, nav.getBoundingClientRect().bottom) : 0) + 16;
      var caja = box.getBoundingClientRect();
      var titulo = TITLE_EL && TITLE_EL.getBoundingClientRect ? TITLE_EL.getBoundingClientRect() : null;
      var alto = window.innerHeight || 0;
      var desde = titulo && caja.bottom - titulo.top <= alto - tope ? titulo.top : caja.top;
      if (desde >= tope && caja.bottom <= alto) return;  // already in full view: nothing moves
      window.scrollTo(0, Math.max(0, (window.pageYOffset || 0) + desde - tope));
    }
    /* «Elegí tu animal…» / «Falta responder…» under the send button are about the animal step: once the
       person chooses the animal or answers, the line goes away (it stayed in red on the phone, where the
       step is a screen above the button). A message of the send itself is not touched. */
    function avisoAnimal(texto) {
      var aviso = $("#wz-msg", host);
      aviso.style.display = "block"; aviso.style.color = "var(--accent)";
      aviso.textContent = texto;
      aviso.setAttribute("data-animal-msg", "1");
      var caja = $("#wz-animal", host);
      if (caja && caja.scrollIntoView) caja.scrollIntoView({ block: "center" });
    }
    function limpiarAvisoAnimal() {
      var aviso = $("#wz-msg", host);
      if (!aviso || !aviso.getAttribute("data-animal-msg")) return;
      aviso.textContent = ""; aviso.style.display = "none";
      aviso.removeAttribute("data-animal-msg");
    }
    function mountAnimal(animales) {
      var box = $("#wz-animal", host);
      if (!box) return;
      // «Continuar con Toby»: a saved animal that can still be booked for this service — it fills the
      // animal and its earlier answers. No candidate: the new-animal form alone, as for an account
      // with no animals.
      var candidatos = animalesDelPaso(animales, servicio.id, esCastracion(), especieDelServicio());
      var pedidoId = wiz.animalId ? "" : animalPedido();
      if (pedidoId) {
        var pedido = candidatos.filter(function (x) { return String(x.id) === pedidoId; })[0];
        if (pedido) { wiz.animalId = pedido.id; wiz.respuestas = Object.assign({}, pedido.respuestas || {}); }
      }
      var elegido = wiz.animalId ? animales.filter(function (x) { return x.id === wiz.animalId; })[0] : null;
      wiz.animalSel = elegido || null;
      if (elegido) limpiarAvisoAnimal();
      // «Continuar con Toby» and «Agregar otro animal»: equal big buttons; the form only after the second
      // (Ivan, 2026-11-28). No saved animal that fits: the form at once.
      var formAbierto = !elegido && (wiz.animalNuevo || !candidatos.length);
      function ico(file) { return '<span class="wz-an-ico" aria-hidden="true" style="-webkit-mask-image:url(/static/icons/' + file + ');mask-image:url(/static/icons/' + file + ')"></span>'; }
      var continuar = !elegido && candidatos.length
        ? '<div class="wz-an-saved">' + candidatos.map(function (a) {
            return '<button type="button" class="wz-cta-sec wz-an-pick" data-animal="' + a.id + '">' +
              ico(a.especie === "gato" ? "cat-sf-regular.svg" : a.especie === "otro" ? "paw-sf-regular.svg" : "dog-sf-regular.svg") + "<span>" +
              T("service.animal.continue_with", { nombre: esc(a.nombre) }, "Continuar con {nombre}") + "</span></button>";
          }).join("") +
          (formAbierto ? "" : '<button type="button" class="wz-cta-sec wz-an-pick" id="wz-an-agregar">' + ico("plus-sf-regular.svg") + "<span>" +
            T("service.animal.add_new", null, "Agregar otro animal") + "</span></button>") + "</div>"
        : "";
      var elegidoHtml = elegido
        ? '<p class="wz-an-chosen"><span>' + T("service.animal.for", { nombre: "<b>" + esc(elegido.nombre) + "</b>" }, "Para {nombre}") + "</span> " +
          '<button type="button" class="wz-change-link" id="wz-an-nuevo">' + T("service.animal.change", null, "Cambiar") + "</button></p>" + preguntasHtml(elegido)
        : "";
      // A section of the step like «¿Cómo te avisamos?»: its title, no frame (little room on a phone).
      box.innerHTML = '<div class="wz-an-step"><div class="wz-sec-t">' + T("service.animal.title", null, "¿Para qué animal es el turno?") + "</div>" +
        continuar + elegidoHtml + '<div id="wz-an-slot"></div></div>';
      var agregar = $("#wz-an-agregar", box);
      // «Agregar» opens the form for this mount only: coming back to the step later shows the two
      // choices again instead of an empty form that grabs the focus.
      if (agregar) agregar.addEventListener("click", function () { wiz.animalNuevo = true; mountAnimal(animales); wiz.animalNuevo = false; });
      box.querySelectorAll("[data-animal]").forEach(function (b) {
        b.addEventListener("click", function () {
          var a = animales.filter(function (x) { return String(x.id) === b.getAttribute("data-animal"); })[0];
          if (!a) return;
          wiz.animalId = a.id;
          wiz.respuestas = Object.assign({}, a.respuestas || {});
          wiz.animalNuevo = false;
          mountAnimal(animales);
          mostrarPasoAnimal($("#wz-animal", host));
        });
      });
      box.querySelectorAll(".wz-an-q input[type=radio]").forEach(function (r) {
        r.addEventListener("change", function () {
          wiz.respuestas = wiz.respuestas || {};
          wiz.respuestas[r.closest(".wz-an-q").getAttribute("data-q")] = r.value;
          var faltaba = r.closest(".wz-an-q").querySelector(".wz-an-q-falta");
          if (faltaba) faltaba.remove();
          limpiarAvisoAnimal();
        });
      });
      function abrirForm(enfocar) {
        var slot = $("#wz-an-slot", box);
        // The form is the shared animal form on the shared big buttons; the breed list is a convenience.
        Promise.all([importStatic("platform/animal-form.mjs"), importStatic("platform/choice-tiles.mjs"),
          importStatic("platform/animal-breeds.mjs").catch(function () { return null; })]).then(function (mods) {
          var F = mods[0], Tiles = mods[1];
          if (!slot.isConnected) return;
          Tiles.injectStyle(document); F.injectStyle(document);
          slot.innerHTML = animalFormHtml(F, Tiles);
          F.wire(slot, "wz-an", { Tiles: Tiles, Breeds: mods[2], T: T, onSex: function (sexo) {
            var t = $("#wz-an-castrado-text", slot);
            if (t) t.textContent = sexo === "hembra" ? T("account.animals.neutered_f", null, "Ya está castrada") : T("account.animals.neutered", null, "Ya está castrado");
          } });
          var nombre = $("#wz-an-nombre", slot);
          if (enfocar && nombre && nombre.focus) nombre.focus({ preventScroll: true });
          $("#wz-an-guardar", slot).addEventListener("click", function () { guardar(F); });
        }).catch(function () { if (slot.isConnected) slot.textContent = T("account.error.formulario", null, "No se pudo cargar el formulario. Recargá la página."); });
        function guardar(F) {
          var err = $("#wz-an-error", slot), g = $("#wz-an-guardar", slot);
          var datos = F.read(slot, "wz-an", T);
          if (datos.error) { err.textContent = datos.error; return; }
          datos.castrado = !!($("#wz-an-castrado", slot) || {}).checked;
          g.disabled = true;
          fetch("/api/account/animals", {
            method: "POST", credentials: "include", headers: { "Content-Type": "application/json" },
            body: JSON.stringify(datos)
          }).then(function (r) { return r.json().catch(function () { return {}; }).then(function (j) { return { ok: r.ok, j: j }; }); })
            .then(function (res) {
              g.disabled = false;
              if (!res.ok || !res.j.animal) { err.textContent = (res.j && res.j.error) || T("service.animal.save_error", null, "No pudimos guardar el animal. Probá de nuevo."); return; }
              var nuevo = res.j.animal;
              var todos = animales.concat([nuevo]);
              wiz.animalId = nuevo.id;
              wiz.respuestas = {};
              wiz.animalNuevo = false;
              mountAnimal(todos);
              mostrarPasoAnimal($("#wz-animal", host));
            }).catch(function () { g.disabled = false; err.textContent = T("service.submit.network_error", null, "Error de red. Probá de nuevo."); });
        }
      }
      var cambiar = $("#wz-an-nuevo", box);
      if (cambiar) cambiar.addEventListener("click", function () { wiz.animalId = null; wiz.respuestas = {}; wiz.animalNuevo = false; mountAnimal(animales); });
      // The form opens by itself only when there is no saved animal to continue with (no focus grab, the
      // page is still being read); after «Agregar otro animal» it takes the focus.
      if (formAbierto) abrirForm(!!wiz.animalNuevo);
    }

    /* Who «Cambiar paciente» offers: only the people the service attends by
       age, holder included (usability round 26, J3). The rule is the one of
       dependents.mjs; without that module, the ages that are known. */
    function conLimiteDeEdad() { return L.conLimiteDeEdad(servicio); }
    function pacienteOptions(u, deps) {
      if (Dependents && typeof Dependents.pacientesAptos === "function") return Dependents.pacientesAptos(u, deps, servicio);
      return [u].concat(deps || []).filter(function (p) {
        return !Edad || Edad.aptoPorEdad(servicio, Edad.edadDesde(p && p.nacimiento)).ok;
      });
    }

    /* "Para" pasa a poder cambiarse desde Confirmá (Yo / cada hijo / alta
       nueva) — mismo patrón "Cambiar" + picker inline que ya usan el horario
       y el centro (wz-change-link + fieldset). IMPORTANTE: este bloque queda
       SIEMPRE visible, incluso cuando el gate de edad bloquea al paciente
       actual — si no, alguien que cambia a un paciente que no entra por edad
       queda sin forma de volver a elegir a otra persona. */
    function confirmSentence(paciente) {
      // Servicio y centro ya los dice la tarjeta del turno: acá queda sólo
      // PARA QUIÉN es, que es el otro dato que se puede haber elegido mal.
      // Sin nombre (cuenta del portal): «Para vos» si es el titular; de otra
      // persona sin nombre no hay nada que decir, queda sólo su DNI.
      if (centroAnimales()) return "";  // the animal is asked right below, not a person
      var pacienteNombreHtml = "<b>" + esc(personName(paciente)) + "</b>";
      var paraHtml = personName(paciente)
        ? T("service.patient.for_label", { nombre: pacienteNombreHtml }, "Para {nombre}")
        : (paciente === wiz.usuario ? T("service.patient.for_you", null, "Para vos") : "");
      // «Para Rosa Prueba · Madre»: a dependent carries the relationship.
      var relHtml = paraHtml && paciente !== wiz.usuario ? vinculoDe(paciente) : "";
      if (relHtml) paraHtml += ", " + esc(relHtml);
      // La clave sintética (alta sin DNI del visitante no hispanohablante)
      // jamás se muestra: no es el documento de nadie.
      var mostrarDni = !!paciente.dni && paciente.identity_kind !== "synthetic";
      return '<div class="wz-pac">' + (paraHtml ? "<span>" + paraHtml + "</span>" : "") +
        (mostrarDni ? '<span class="wz-pac-dni">DNI <span class="wz-mono">' +
          esc(formatDni(paciente.dni)) + "</span></span>" : "") +
        '<button type="button" class="wz-change-link wz-change-paciente" id="wz-change-paciente">' + T("service.patient.change", null, "Cambiar paciente") + '</button></div>';
    }
    function wirePacienteChange(u, deps) {
      var change = $("#wz-change-paciente", host);
      if (!change) return;
      change.addEventListener("click", function () {
        var picker = $("#wz-paciente-picker", host);
        if (!picker) return;
        // The relationship label and the age rule belong to dependents.mjs:
        // with a dependent to list or an age limit to keep, wait for that
        // module (already cached on most paths); if it cannot load, the
        // picker still paints, names only.
        if (Dependents || (!(deps || []).length && !conLimiteDeEdad())) { paintPicker(picker); return; }
        // The person may leave Confirmá (or re-render it) while the module is
        // in flight: never paint over a step that is gone (same staleness
        // guard as stepAgregarPaciente / stepElegirPaciente).
        var step = currentStep;
        function paintIfStillHere() {
          if (currentStep !== step || !host.contains(picker) || $("#wz-paciente-picker", host) !== picker) return;
          paintPicker(picker);
        }
        loadDependents().then(paintIfStillHere, paintIfStillHere);
      });
      function paintPicker(picker) {
        var opciones = pacienteOptions(u, deps);
        picker.innerHTML = '<fieldset class="wz-center-picker"><legend>' + T("service.who.title", null, "¿Para quién es la atención?") + '</legend>' +
          opciones.map(function (p, i) {
            // The account holder is shown by name, not as "Me": on a shared
            // computer (family, a phone-both PC) "Me" does not say WHOSE
            // session is open, and the name gives away "this is not my account".
            var nom = personName(p);
            if (!nom) nom = p === u ? T("service.patient.myself", null, "Yo") : "DNI " + formatDni(p.dni);
            var rel = p === u ? "" : vinculoDe(p);
            return '<button type="button" class="wz-center-choice" data-i="' + i + '">' + esc(nom) + (rel ? ", " + esc(rel) : "") + "</button>";
          }).join("") +
          '<button type="button" class="wz-center-choice" id="wz-paciente-agregar">' + T("service.dependent.add_child_ellipsis", null, "Agregar un hijo o persona a cargo…") + '</button>' +
          // A portal session is the portal's: our logout could not switch it.
          (AUTH_MODE === "portal" ? "" :
            '<button type="button" class="wz-change-link wz-center-cancel wz-center-otra" id="wz-paciente-otra-cuenta">' + T("service.patient.switch_account", null, "Ingresá con otra cuenta") + '</button>') +
          '<button type="button" class="wz-change-link wz-center-cancel" id="wz-paciente-cancel">' + T("service.common.cancel", null, "Cancelar") + '</button></fieldset>';
        picker.querySelectorAll("[data-i]").forEach(function (b) {
          b.addEventListener("click", function () { elegirPaciente(opciones[+b.dataset.i]); stepConfirm(); });
        });
        $("#wz-paciente-agregar", picker).addEventListener("click", function () {
          stepAgregarPaciente(function (dep) { if (dep) wiz.paciente = dep; stepConfirm(); });
        });
        // Neither the holder nor a dependent → end this session and sign in
        // with the person's own account, coming back to THIS turn (slot and
        // all): volver carries pathname+search, and the ?slot= that
        // recordarSlotEnUrl() left in the URL survives the account switch
        // (the hold is per-browser; _logout never touches localStorage —
        // see cuentas/accounts.py).
        var otra = $("#wz-paciente-otra-cuenta", picker);
        if (otra) otra.addEventListener("click", function () {
          otra.disabled = true;
          var volver = location.pathname + location.search;
          fetch("/api/account/logout", { method: "POST", credentials: "same-origin" })
            .then(function (r) {
              // fetch only rejects on a network failure, so a 4xx/5xx lands
              // here too. A non-success means the session did NOT end: do not
              // redirect as if the switch succeeded. Restore the control and
              // leave the current session usable so the person can retry.
              if (!r.ok) { otra.disabled = false; return; }
              location.href = "/account?mode=login&next=" + encodeURIComponent(volver);
            })
            .catch(function () { otra.disabled = false; });
        });
        $("#wz-paciente-cancel", picker).addEventListener("click", function () { picker.innerHTML = ""; });
      }
    }

    /* =================== «Cambiar día» (?change=<id>) =================== */
    var MIS_TURNOS = "/my-requests";
    // What Mis turnos says once, after the move («Tu turno pasó al …»).
    var CAMBIO_AVISO_KEY = "st_turno_cambiado";
    function startCambio() {
      fetch("/api/requests/" + encodeURIComponent(CAMBIO), { credentials: "same-origin" })
        .then(function (r) { return r.ok ? r.json().catch(function () { return null; }) : null; })
        .catch(function () { return null; })
        .then(function (j) {
          var s = j && j.solicitud;
          // Not theirs, no session, already past or decided: Mis turnos shows
          // what there is (and asks for the login when there is none).
          if (!s || s.turno_pasado || ["pendiente", "aprobada"].indexOf(s.estado) < 0 ||
              String(s.servicio_id) !== String(servicio.id)) {
            window.location.replace(MIS_TURNOS);
            return;
          }
          cambio = s;
          // The doctor the patient picked stays the one the grid offers:
          // moving the day is not choosing someone else (usability round 6 J81).
          // A turno booked with «Cualquiera» keeps any doctor: the one the
          // system assigned was never the patient's choice (round 44, A).
          var suMedico = s.cualquiera ? "" : (s.estado === "aprobada" && s.medico_asignado_id) || s.medico_pedido_id;
          var medicoEnUrl = false;
          try { medicoEnUrl = new URLSearchParams(window.location.search).has("medico"); } catch (e) {}
          // A held turno opens on its own doctor whatever the link says; the
          // page's grid, drawn for someone else, is read again.
          var otraGrilla = cambioFijo() && fijarEnSuMedico();
          if (!PREFERRED_MEDICO && !medicoEnUrl && suMedico) PREFERRED_MEDICO = String(suMedico);
          // A time already chosen (the limit's «Mover tu turno al …», J16) is
          // taken and confirmed directly, as a listing's ?slot= is.
          if (TURNOS && !slotParam() && !otraGrilla) renderSlots(TURNOS); else stepHorario();
        });
    }
    /* A time taken from the any-doctor grid: the request says the patient
       took «Cualquiera», so a later change keeps every doctor of the service
       open (usability round 44, A). The one holder of the minute
       (`wiz.slotUnico`) still travels as `slot_medico_id`: it is who holds
       the time, not whom the patient chose. */
    function eligioCualquiera() {
      return !!(wiz.slotDia && wiz.slotHora && !wiz.slotMedicoId);
    }
    function cambioAntes() {
      var antes = String((cambio && (cambio.turno_dt || cambio.turno_pedido)) || "");
      return antes.length >= 16 ? slotGuardado(antes.slice(0, 10), antes.slice(11, 16)) : "";
    }
    // No free time to move to: the turno stays, and the screen says so.
    function sinHorariosCambio(fallo) {
      setStep("sin-horarios");
      finishScheduleBoot();
      widenHost(680);
      var antes = cambioAntes();
      var texto = fallo
        ? T("service.change.load_failed", null, "No pudimos cargar los horarios. Tu turno sigue como estaba.")
        : antes
          ? T("service.change.none_when", { when: antes }, "No hay otro horario libre por ahora. Tu turno sigue igual: {when}.")
          : T("service.change.none", null, "No hay otro horario libre por ahora. Tu turno sigue como estaba.");
      host.innerHTML = '<div class="sec">' + stepHeader("horario") +
        '<div class="wz-card"><p class="wz-cambio-note">' + esc(texto) + "</p>" +
        (fallo
          ? '<a class="wz-cta-lg" href="' + esc(window.location.pathname + window.location.search) + '">' +
            T("service.change.retry", null, "Probar de nuevo") + "</a>"
          : '<a class="wz-cta-lg" href="' + MIS_TURNOS + '">' + T("service.change.back", null, "Volver a Mis turnos") + "</a>") +
        "</div></div>";
    }
    function stepCambio() {
      holdRenovar();
      setStep("cambio");
      widenHost(680);
      var antes = cambioAntes();
      // The card first: it finds the one holder of an unnamed time (wiz.slotUnico).
      var tarjeta = turnoCardHtml();
      // The new time is another doctor's: say so before they confirm (usability round 2, J24).
      // Several hold it and nobody is named: the center decides, in the card's own words,
      // once (the card says it itself where the desk confirms and nobody can be picked).
      var nuevo = medicoNuevoDelCambio();
      var loAsigna = T("service.assigned_by_center", null, "El profesional lo asigna el centro.");
      var otroMedico = !nuevo ? ""
        : nuevo.nombre
          ? '<p class="wz-cambio-note">' + esc(T("service.change.other_doctor",
              { medico: nuevo.nombre, antes: cambio.medico_asignado },
              "El nuevo horario es con {medico}; el turno anterior era con {antes}.")) + "</p>"
          : tarjeta.indexOf(loAsigna) === -1 ? '<p class="wz-cambio-note">' + loAsigna + "</p>" : "";
      host.innerHTML = '<div class="sec">' + stepHeader("confirm") +
        '<div class="wz-card wz-card--confirm" id="wz-confirm"><div class="wz-confirm-main">' +
          tarjeta +
          (antes ? '<p class="wz-cambio-note">' + esc(T("service.change.replaces", { when: antes }, "Reemplaza al turno anterior: {when}.")) + "</p>" : "") +
          otroMedico +
          '<button type="button" class="wz-cta-lg wz-cta-send" id="wz-send"><span>' +
            T("service.change.send", null, "Cambiar el turno") + "</span></button>" +
          '<div class="f-msg" id="wz-msg" aria-live="polite"></div>' +
        "</div></div></div>";
      window.scrollTo(0, 0);
      var btn = $("#wz-send", host), msg = $("#wz-msg", host);
      function elegirOtro() {
        wiz.preferencia = null; wiz.slotMedico = null; wiz.slotMedicoId = null; wiz.slotCuando = null;
        wiz.slotDia = null; wiz.slotHora = null; recordarSlotEnUrl(null, null);
        stepHorario();
      }
      var otro = $("#wz-change-time", host);
      if (otro) otro.addEventListener("click", function () { holdLiberar(); elegirOtro(); });
      btn.addEventListener("click", function () {
        var dia = wiz.slotDia, hora = wiz.slotHora;
        btn.disabled = true;
        msg.style.display = "none";
        fetch("/api/requests/" + encodeURIComponent(CAMBIO) + "/reprogramar", {
          method: "POST", credentials: "include",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ dia: dia, hora: hora, hold_token: wiz.holdToken || undefined, preferencia: wiz.preferencia || undefined,
            // the doctor the card showed, as a new booking sends it; a held
            // turno stored by name sends the id the grid gave that name
            slot_medico_id: wiz.slotMedicoId || (wiz.slotUnico && wiz.slotUnico.id) || medicoFijoDelCambio() || undefined })
        }).then(function (r) {
          return r.json().catch(function () { return {}; }).then(function (j) { return { status: r.status, j: j || {} }; });
        }).then(function (res) {
          if (res.status === 200) {
            // The server already let go of the hold on the new time: only the
            // browser's token goes, nothing to release.
            holdGen++;
            saveHoldToken(null);
            try { window.sessionStorage.setItem(CAMBIO_AVISO_KEY, slotGuardado(dia, hora)); } catch (e) {}
            window.location.assign(MIS_TURNOS);
            return;
          }
          var error = res.j.error || "";
          // No session, or the turno is no longer hers to move (the desk decided it, it passed,
          // it is gone): Mis turnos shows what there is; a retry here would never succeed.
          if (res.status === 401 || res.status === 404 || error === "no_reprogramable" || error === "turno_pasado") {
            holdLiberar();
            window.location.assign(MIS_TURNOS);
            return;
          }
          if (res.status === 409 && error === "mismo_horario") {
            btn.disabled = false;
            msg.style.display = "block";
            msg.textContent = T("service.change.same", null, "Ese es el horario que ya tenés. Elegí otro.");
            return;
          }
          if (res.status === 409 && error === "mismo_profesional") {
            // A turno already loaded in the hospital's system keeps its professional (it got
            // there while this screen was open): from here on it is a held turno. The grid
            // opens again on its own doctor, whatever medico= the URL had, and its notice says
            // whose times to pick (usability round 21, J1; code review of round 24).
            cambio.mismo_profesional = true;
            fijarEnSuMedico();
            perdido(dia, hora, "gone", fraseSuMedico());
            holdLiberar();
            elegirOtro();
            return;
          }
          if (res.status === 409) {
            // Someone else took it, or the agenda changed: the turno is where
            // it was, and the grid opens on that day.
            perdido(dia, hora, error === "turno_tomado" || error === "turno_medico_tomado" ? "taken" : "gone", avisoDelServidor(res.j));
            holdLiberar();
            elegirOtro();
            return;
          }
          btn.disabled = false;
          msg.style.display = "block";
          msg.textContent = T("service.change.failed", null, "No pudimos cambiar el turno. Sigue como estaba: probá de nuevo o miralo en Mis turnos.");
        }).catch(function () {
          btn.disabled = false;
          msg.style.display = "block";
          msg.textContent = T("service.change.failed", null, "No pudimos cambiar el turno. Sigue como estaba: probá de nuevo o miralo en Mis turnos.");
        });
      });
    }

    /* The guide of this turno, the same one Confirmá and the receipt show.
       R4: preferí el match del server (preparacion.match_estudios contra lo
       que el modelo leyó de LA ORDEN, puede traer más de un estudio); si el
       ai_json no lo trae (cache viejo, ruta legacy), el match local de un
       solo texto sigue de respaldo. */
    function prepDelTurnoHtml() {
      var hayDelServer = !!(wiz.ai && Array.isArray(wiz.ai.preparacion) && wiz.ai.preparacion.length);
      var prepEntries = hayDelServer
        ? wiz.ai.preparacion
        : (function () { var pe = prepFor(wiz, servicio, centroAnimales()); return pe ? [pe] : []; })();
      // Every guide is the catalog's, even one matched off the order: the
      // order's own fasting wins whenever one was sent (round 8 J104).
      var ordenGana = !!(wiz.token || wiz.ordenRaw || (wiz.ai && wiz.ai.preparacion_de_servicio));
      // «Qué llevar» says the order is required on a service that asks for one,
      // and the guide is read for this service: its arrival time, its species,
      // the owner's DNI once for the whole list (usability round 47, J3 + J4,
      // and its code review, R6). A turno for someone else names whose DNI:
      // «DNI de Benjamín y el tuyo» (usability round 48, J5).
      var guias = Prep ? Prep.paraLista(prepEntries, servicio && servicio.modo, servicio, paraQuien()) : prepEntries;
      return guias.map(function (e) { return prepCardHtml(e, ordenGana); }).join("");
    }
    // Confirmá keeps the guide the patient read under the upload, «Qué llevar»
    // included: sending is when it matters (usability round 11, J18). No
    // guide, no card.
    function confirmPrep() {
      loadPrep().then(function () {
        var box = $("#wz-confirm-prep", host);
        if (!box || currentStep !== "confirm") return;
        box.innerHTML = prepDelTurnoHtml();
      });
    }
    /* The holder is about to be the patient of a children's service that
       cannot be shown to attend her (no birth date) without having said so:
       Confirmá is never drawn in her name by a default — the question «¿Para
       quién es la atención?» comes first, her among the answers (usability
       round 26, J3 and its review). Once she answered it for herself
       (`titularElegido`) Confirmá is hers. A turno being moved keeps its
       patient; a pets center has none. */
    function titularSinLugar() {
      if (cambio || centroAnimales() || !wiz.usuario || wiz.titularElegido) return false;
      if (!Dependents || typeof Dependents.titularSinEdad !== "function") return false;
      return pacienteDelTurno() === wiz.usuario && Dependents.titularSinEdad(wiz.usuario, servicio);
    }

    function stepConfirm() {
      if (titularSinLugar()) { wiz.paciente = null; afterCuenta(false); return; }
      holdRenovar();
      setStep("confirm");
      // Certeza (bytes en memoria) vs. "probemos" (sólo token: no sabemos si
      // es una foto hasta que el <img> del servidor cargue o falle — ver
      // ordenPreviewUrl/wiz.ordenNoEsFoto). Mientras la prueba está en
      // curso la tratamos como foto: es el caso más común (handoff de
      // "Subí tu orden") y evita el parpadeo de layout si carga bien.
      var ordenFotoSrc = wiz.ordenPreview;
      var ordenTalVezFoto = !ordenFotoSrc && !!wiz.token && !wiz.ordenNoEsFoto;
      var mostrarComoFoto = !!(ordenFotoSrc || ordenTalVezFoto);
      widenHost(mostrarComoFoto ? 900 : 680);
      var u = wiz.usuario || {};
      var deps = wiz.dependientes || [];
      var paciente = pacienteDelTurno();

      // gate por edad del paciente ACTUALMENTE seleccionado
      var edadNum = Edad ? Edad.edadDesde(paciente.nacimiento) : null;
      var g = gateHtml(edadNum);

      var restHtml = g ? "" : (
        (centroAnimales() ? '<div id="wz-animal"></div>' : "") +
        (faltaNombre(u) ? nombreSection(u, paciente !== wiz.usuario) : "") +
        contactoSection(u) +
        ordenSummary() +
        dniMismatchNote(paciente) +
        '<button type="button" class="wz-cta-lg wz-cta-send" id="wz-send">' +
          "<span>" + T("service.confirm.send", null, "Pedir el turno") + "</span>" +
          '<span class="wz-send-aviso" id="wz-send-aviso" aria-live="polite">' + esc(holdAvisoTexto()) + "</span>" +
        "</button>" +
        '<div class="f-msg" id="wz-msg"></div>' +
        sinOrdenNota() +
        '<div id="wz-confirm-prep"></div>' +
        ayudaHtml()
      );

      var mainHtml =
        '<div class="wz-confirm-main">' +
          (g ? "" : turnoCardHtml()) +
          confirmSentence(paciente) +
          (!g ? '<div id="wz-centro-picker"></div>' : "") +
          '<div id="wz-paciente-picker"></div>' +
          (g ? '<div class="wz-card" style="margin-top:14px;padding:0;border:0;">' + g + "</div>" : restHtml) +
        "</div>";
      var zoomAria = esc(T("service.confirm.zoom_order_aria", null, "Ampliar la orden que subiste"));
      var ordenAlt = esc(T("service.confirm.order_alt", null, "Orden médica subida"));
      var photoHtml = ordenFotoSrc ?
        '<a class="wz-confirm-photo" href="' + esc(ordenFotoSrc) + '" download="order-image" aria-label="' + zoomAria + '" ' +
          'data-photozoom data-photozoom-src="' + esc(ordenFotoSrc) + '" data-photozoom-alt="' + ordenAlt + '">' +
          '<img src="' + esc(ordenFotoSrc) + '" alt="' + ordenAlt + '"></a>' :
        ordenTalVezFoto ?
          '<a class="wz-confirm-photo" id="wz-orden-thumb-btn" href="' + esc(ordenPreviewUrl()) + '" download="order-image" aria-label="' + zoomAria + '" ' +
            'data-photozoom data-photozoom-src="' + esc(ordenPreviewUrl()) + '" data-photozoom-alt="' + ordenAlt + '">' +
            '<img id="wz-orden-thumb-img" src="' + esc(ordenPreviewUrl()) + '" alt="' + ordenAlt + '"></a>' : "";
      host.innerHTML = '<div class="sec">' + stepHeader("confirm") +
        '<div class="wz-card wz-card--confirm' + (mostrarComoFoto ? " wz-card--photo" : "") + '" id="wz-confirm">' +
        mainHtml + photoHtml + "</div></div>";
      window.scrollTo(0, 0);
      holdTickerStart();

      // La miniatura del servidor puede resultar un PDF (404): reintentamos
      // el paso completo tratándolo como documento, no como foto rota.
      if (ordenTalVezFoto) {
        var thumbImg = $("#wz-orden-thumb-img", host);
        if (thumbImg) thumbImg.addEventListener("error", function () {
          wiz.ordenNoEsFoto = true;
          stepConfirm();
        }, { once: true });
      }

      wirePacienteChange(u, deps);
      if (!g) confirmPrep();
      // The limit before «Pedir el turno», when the turno is for the person
      // signed in (the grid's notice reads their own turnos; usability round 8 J107).
      if (!g && !centroAnimales() && (paciente === u || (paciente.dni && String(paciente.dni) === String(u.dni)))) mostrarLimite(host);
      if (centroAnimales() && !g) {
        var stillConfirm = host.firstElementChild;
        fetchAnimales().then(function (animales) {
          if (stillConfirm && !host.contains(stillConfirm)) return;
          // The list could not be read: say so, never open a form that would add a duplicate.
          if (animales === null) {
            var caja = $("#wz-animal", host);
            if (caja) caja.innerHTML = '<p class="wz-err" role="alert">' + T("account.animals.load_error", null, "No pudimos mostrar tus animales ahora. Volvé a intentar en un rato.") + "</p>";
            return;
          }
          mountAnimal(animales);
        });
      }
      // Con el gate por edad no se pinta la tarjeta completa (ni el botón, ni
      // el contacto de escape): la frase del shell tiene que seguir visible.
      if (g) { ayudaEnShell(true); return; }

      // «Guardar también en mi cuenta»: aparece sólo mientras el número del
      // turno difiere del de la cuenta, y se repinta al escribir o al guardar.
      var guardarPintado = guardarTelefonoHtml(u);
      function pintarGuardarTel() {
        var caja = $("#wz-guardar-cuenta", host);
        if (!caja) return;
        caja.innerHTML = guardarPintado = guardarTelefonoHtml(u);
        var tilde = $("#wz-guardar-tel", caja);
        if (tilde) tilde.addEventListener("change", function () { wiz.guardarTelCuenta = tilde.checked; });
      }
      function actualizarGuardarTel() {
        // Sin diferencia no hay nada que tildar: una tilde vieja no vale.
        if (!ofreceGuardarTelefono(u)) wiz.guardarTelCuenta = false;
        if (guardarTelefonoHtml(u) !== guardarPintado) pintarGuardarTel();
      }
      pintarGuardarTel();
      var telEscrito = $("#wz-contact-tel", host);
      if (telEscrito) telEscrito.addEventListener("input", function () {
        wiz.contactoTurno = telEscrito.value;
        actualizarGuardarTel();
      });

      var contactSavePromise = null;
      function guardarContactos(blur) {
        // «Enviar» no se conforma con un guardado a medias de otro campo: espera
        // y vuelve a mirar (la tilde y el número pueden haber cambiado en el
        // medio); salir de un campo no reintenta.
        if (contactSavePromise) {
          return blur ? contactSavePromise : contactSavePromise.then(function () { return guardarContactos(false); });
        }
        var telInput = $("#wz-contact-tel", host), emailInput = $("#wz-contact-email", host);
        var error = $("#wz-contact-error", host);
        // El número escrito es del turno; se recuerda aunque la cuenta no cambie.
        if (telInput) wiz.contactoTurno = telInput.value;
        var guardarInput = $("#wz-guardar-tel", host);
        if (guardarInput) wiz.guardarTelCuenta = guardarInput.checked;
        var telVal = normPhone(telefonoDelTurno(u));
        var emailVal = String(emailInput ? emailInput.value : u.email || "").trim();
        var nombreInput = $("#wz-name-nombre", host), apellidoInput = $("#wz-name-apellido", host);
        var nombreVal = String(nombreInput ? nombreInput.value : u.nombre || "").trim();
        var apellidoVal = String(apellidoInput ? apellidoInput.value : u.apellido || "").trim();
        var nameError = $("#wz-name-error", host);
        if (nombreInput && (!nombreVal || !apellidoVal)) {
          // Leaving the phone field must not scold about a name not typed yet.
          if (blur) return Promise.resolve(false);
          if (nameError) nameError.textContent = T("service.confirm.name_needed", null, "Escribí tu nombre y apellido.");
          return Promise.resolve(false);
        }
        if (nameError) nameError.textContent = "";
        if (!telVal && !emailVal) {
          if (error) error.textContent = T("service.contact.need_one", null, "Dejá al menos un teléfono o un email para poder avisarte de tus turnos.");
          return Promise.resolve(false);
        }
        if (error) error.textContent = "";
        // Sólo se toca la cuenta si este paso cambia algo de ELLA (nombre que
        // faltaba, email, teléfono que no tenía o el que la persona manda
        // guardar); el número del turno solo no es un cambio de la cuenta.
        // La tilde se cumple recién en «Enviar», cuando ya es definitiva:
        // salir de un campo no escribe un teléfono que después se destilda.
        var cuerpo = cuentaAActualizar(u, nombreVal, apellidoVal, emailVal, !blur && !!wiz.guardarTelCuenta);
        if (!cuerpo) return Promise.resolve(true);
        contactSavePromise = fetch("/api/account/update", {
          method: "POST", credentials: "include",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(cuerpo)
        }).then(function (r) {
          return r.json().catch(function () { return {}; }).then(function (j) { return { ok: r.ok, j: j }; });
        }).then(function (res) {
          if (res.ok && res.j && res.j.usuario) {
            // The holder chosen as patient is the same account: the name just
            // saved here is the receipt's «Paciente» too, never the copy
            // taken before it had one (the product owner 26.10: «Paciente —»).
            var titular = paciente === u || (paciente && paciente.dni && paciente.dni === u.dni);
            u = res.j.usuario; wiz.usuario = u;
            if (titular) { paciente = u; wiz.paciente = u; }
            saveIdent({ nombre: u.nombre, apellido: u.apellido, contacto: u.contacto, email: u.email });
            if (telInput) telInput.value = formatPhone(telefonoDelTurno(u) || u.contacto);
            actualizarGuardarTel();
            return true;
          }
          if (error) error.textContent = (res.j && res.j.error) || T("service.contact.save_error", null, "No pudimos guardar. Probá de nuevo.");
          return false;
        }).catch(function () {
          if (error) error.textContent = T("service.contact.network_error_short", null, "Error de red. Probá de nuevo.");
          return false;
        }).then(function (ok) {
          contactSavePromise = null;
          return ok;
        });
        return contactSavePromise;
      }
      host.querySelectorAll("#wz-contact-tel,#wz-contact-email").forEach(function (input) {
        input.addEventListener("blur", function () { guardarContactos(true); });
      });
      // Cada "Cambiar" abre SU campo: el link está al lado de ese dato y no de
      // otro (hook de proximidad, responsable del producto 2026-07-28).
      host.querySelectorAll("[data-contact-edit]").forEach(function (b) {
        b.addEventListener("click", function () {
          var kind = b.getAttribute("data-contact-edit");
          contactoEditando = kind;
          stepConfirm();
          var input = $("#wz-contact-" + kind, host);
          if (input) input.focus();
        });
      });

      var timeChange = $("#wz-change-time", host);
      if (timeChange) timeChange.addEventListener("click", function () {
        holdLiberar();
        wiz.preferencia = null; wiz.slotMedico = null; wiz.slotMedicoId = null; wiz.slotCuando = null;
        wiz.slotDia = null; wiz.slotHora = null; recordarSlotEnUrl(null, null);
        stepHorario();
      });
      var ordenChange = $("#wz-change-orden", host);
      if (ordenChange) ordenChange.addEventListener("click", function () {
        wiz.ai = null; wiz.token = null; wiz.ordenRaw = null; wiz.ordenPreview = null; wiz.ordenFilename = null; wiz.ordenNoEsFoto = null; olvidarOrdenHandoff();
        stepOrden();
      });
      var centerChange = $("#wz-change-centro", host);
      if (centerChange) centerChange.addEventListener("click", function () {
        var picker = $("#wz-centro-picker", host);
        var servicioNombreEsc = esc(servicio.nombre);
        var chooseCenterTitle = esc(T("service.center.choose_title", { servicio: servicioNombreEsc }, "Elegí otro centro para {servicio}"));
        picker.innerHTML = '<fieldset class="wz-center-picker"><legend>' + chooseCenterTitle + '</legend><div class="wz-spin"><i></i> ' + T("service.center.searching", null, "Buscando centros…") + '</div></fieldset>';
        equivalentCentros().then(function (options) {
          if (!options.length) {
            var centroNombreEsc = esc(centroNombre);
            picker.innerHTML = '<fieldset class="wz-center-picker"><legend>' + chooseCenterTitle + "</legend>" +
              '<p class="wz-confirm-note">' + T("service.center.only_at", { centro: centroNombreEsc }, "Este estudio sólo se hace en {centro}.") + "</p>" +
              '<button type="button" class="wz-change-link wz-center-cancel" id="wz-center-cancel">' + T("service.common.close", null, "Cerrar") + '</button></fieldset>';
            $("#wz-center-cancel", picker).addEventListener("click", function () { picker.innerHTML = ""; });
            return;
          }
          picker.innerHTML = '<fieldset class="wz-center-picker"><legend>' + chooseCenterTitle + "</legend>" +
            options.map(function (o) { return '<button type="button" class="wz-center-choice" data-service="' + esc(o.servicio.id) + '">' + esc(o.centro.name) + "</button>"; }).join("") +
            '<button type="button" class="wz-change-link wz-center-cancel" id="wz-center-cancel">' + T("service.common.cancel", null, "Cancelar") + '</button></fieldset>';
          picker.querySelectorAll("[data-service]").forEach(function (choice) {
            choice.addEventListener("click", function () {
              var match = options.filter(function (o) { return o.servicio.id === choice.getAttribute("data-service"); })[0];
              if (!match) return;
              holdLiberar();
              setServicioCentro(match.servicio, match.centro);
              wiz.preferencia = null; wiz.slotMedico = null; wiz.slotMedicoId = null; wiz.slotCuando = null;
              wiz.slotDia = null; wiz.slotHora = null; recordarSlotEnUrl(null, null);
              stepHorario();
            });
          });
          $("#wz-center-cancel", picker).addEventListener("click", function () { picker.innerHTML = ""; });
        });
      });

      $("#wz-send", host).addEventListener("click", function () {
        if (centroAnimales() && !wiz.animalId) {
          avisoAnimal(T("service.animal.required", null, "Elegí tu animal, o agregalo, para pedir el turno."));
          return;
        }
        var falta = centroAnimales() ? preguntaFaltante() : null;
        if (falta) {
          avisoAnimal(T("service.animal.question_required", { pregunta: falta.texto }, "Falta responder: {pregunta}"));
          marcarPreguntaFaltante(falta, T("service.animal.pick_option", null, "Elegí una opción."));
          return;
        }
        guardarContactos().then(function (ok) { if (ok) submit(u, paciente); });
      });
    }

    function successContactHtml(lowercase) {
      var u = wiz.usuario || {};
      var email = String(u.email || "").trim();
      var tel = telefonoDelTurno(u).trim();
      var lead = lowercase
        ? T("service.success.notify_lower", null, "te avisamos")
        : T("service.success.notify_cap", null, "Te avisamos");
      // The channels the confirmation will actually use come with the server's answer (`avisos`, the
      // notices' own rule): WhatsApp only where the installation's notices reach it, both named when both
      // write — never «por email» alone to someone who typed a WhatsApp that will be written to (round 7z,
      // 72). An answer without it (an older server) keeps email first.
      var avisos = (wiz.successResp || {}).avisos;
      if (Array.isArray(avisos)) {
        if (avisos.indexOf("email") < 0) email = "";
        if (avisos.indexOf("whatsapp") < 0) tel = "";
      } else if (email) {
        tel = "";
      }
      // «Mis turnos» is the place itself, so it is a link to it (usability round 1, J6) — and every
      // variant carries it: with a notice on its way the patient still changes the day from there (round 2).
      // Round 12 (J36): the link lands on the new turno's card.
      var misTurnos = '<a href="' + misTurnosHref((wiz.successResp || {}).id) + '">' + T("nav.my_appointments", null, "Mis turnos") + "</a>";
      function seguir(action) {
        return T("service.time.follow_status", { action: action, link: misTurnos }, "{action} el estado desde {link}.");
      }
      var tambien = " " + seguir(T("service.success.can_follow_cap", null, "Podés seguir"));
      if (email && tel) {
        return T("service.success.notify_both", { lead: lead, tel: Format.telHtml(tel), email: Format.emailHtml(email) },
          "{lead} por WhatsApp al {tel} y por email a {email}.") + tambien;
      }
      if (email) {
        var emailHtml = Format.emailHtml(email);
        return T("service.success.notify_email", { lead: lead, email: emailHtml }, "{lead} por email a {email}.") + tambien;
      }
      if (tel) {
        var telHtml = Format.telHtml(tel);
        return T("service.success.notify_whatsapp", { lead: lead, tel: telHtml }, "{lead} por WhatsApp al {tel}.") + tambien;
      }
      return seguir(lowercase
        ? T("service.success.can_follow_lower", null, "podés seguir")
        : T("service.success.can_follow_cap", null, "Podés seguir"));
    }

    // The receipt: the turno just asked for, drawn by THE appointment card as
    // «Mis turnos» will show it (a pending request says «Pediste: …» with «Al
    // calendario», a confirmed one its date), then what only the receipt says.
    function successSummaryHtml() {
      var respuesta = wiz.successResp || {};
      var paciente = pacienteDelTurno();
      var conHora = !!(wiz.slotDia && wiz.slotHora);
      var aprobada = respuesta.estado === "aprobada";
      var sid = Number(respuesta.id);
      // Who sees them: the person Confirmá named, by the same function
      // (usability round 22, J6) — the doctor of the chosen time, the one
      // person who holds it, the one the slot hold named for a turno that
      // confirms itself; a confirmed turno names only the doctor the server
      // put on it, as «Mis turnos» does (round 3, J33). Nobody named: the
      // center assigns one (usability round 2, J24), said only of a request
      // still waiting; a confirmed turno with nobody names nobody, and an
      // animal's turno never says it.
      var atiende = profesionalDelTurno(respuesta);
      var unico = wiz.slotDia && !wiz.slotMedico ? wiz.slotUnico : null;
      var hold = wiz.holdMedico;
      var atiendeId = !atiende ? null
        : aprobada || (!wiz.slotMedico && respuesta.medico_asignado) ? (respuesta.medico_asignado_id || null)
        : wiz.slotMedico ? (wiz.slotMedicoId || null)
        : unico && unico.nombre === atiende ? (unico.id || null)
        : hold && hold.nombre === atiende ? (hold.id || null)
        : null;
      var fila = turnoFila({
        id: Number.isSafeInteger(sid) && sid > 0 ? sid : null,
        estado: aprobada ? "aprobada" : "pendiente",
        medico_asignado: atiende || null, medico_asignado_id: atiendeId,
        medico_foto_style: (atiendeId && MEDICO_FOTO[atiendeId]) || "",
        turno_pasado: false,
        preferencia_horario: aprobada ? "" : (wiz.preferencia || ""),
      });
      // A turno the server confirmed without a time picked here (after a
      // reload, or a same-day opening) carries its date in the response.
      var delServidor = aprobada && !wiz.slotDia && respuesta.turno_dt ? String(respuesta.turno_dt) : "";
      if (conHora && aprobada) fila.turno_dt = wiz.slotDia + "T" + wiz.slotHora;
      else if (conHora) fila.hold = { dia: wiz.slotDia, hora: wiz.slotHora };
      else if (delServidor) fila.turno_dt = delServidor;
      // A confirmed turno says its whole date: the receipt is read again days
      // later. A request still waiting says «Pediste: …» like «Mis turnos»;
      // with no time at all, what happens next (no overpromise).
      var fecha = wiz.slotDia && Dates ? Dates.larga(wiz.slotDia, wiz.slotHora || "") : "";
      var cuando = null;
      if (aprobada && fecha) cuando = fecha;
      else if (delServidor) cuando = null; // the card says the row's own date
      else if (!conHora && fecha) cuando = fecha;
      else if (!conHora && wiz.sinTurno) cuando = T("service.noslots.success_when", null, "Te contactamos para darte la fecha");
      else if (!conHora) cuando = T("service.success.center_confirms_date", null, "El centro confirma la fecha");
      var C = Card();
      var tarjeta = C
        ? C.receiptHtml(fila, {
            assignedByCenter: conHora && !aprobada && !atiende && !centroAnimales(),
            when: cuando,
          })
        // without the card module: the turno in one line
        : '<p class="wz-pref-note">' + esc([servicioNombre(), cuando || fecha || wiz.preferencia || ""].filter(Boolean).join(", ")) + "</p>";
      var rows = [];
      if (centroAnimales()) {
        // After a reload the wizard no longer holds the chosen animal: the saved request names it.
        var animalNombre = (wiz.animalSel && wiz.animalSel.nombre) || respuesta.animal_nombre || "";
        if (animalNombre) rows.push([T("service.success.row_animal", null, "Animal"), animalNombre]);
      } else if (personName(paciente)) {
        // «Elsa Prueba · Madre»: the receipt names a person in care the way
        // Confirmá did (usability round 6, #41).
        var relacion = paciente !== wiz.usuario ? vinculoDe(paciente) : "";
        // the one name formatter: «ELSA PRUEBA» reads «Elsa Prueba»
        var quien = Format && typeof Format.nombre === "function" ? Format.nombre(personName(paciente)) : personName(paciente);
        rows.push([T("service.success.row_patient", null, "Paciente"), quien + (relacion ? ", " + relacion : "")]);
      }
      if (!wiz.slotDia && wiz.sinTurno && wiz.caso) {
        rows.push([T("service.noslots.success_row_case", null, "Tu caso"), wiz.caso]);
      }
      // A service booked without an order says so: a patient holding a
      // referral looked for where to attach it and left unsure whether to
      // bring it (usability round 3, J34).
      if (servicio.modo === "solicitud" && !centroAnimales()) {
        rows.push([T("service.success.row_order", null, "Orden"),
          T("service.success.no_order", null, "Este turno no pide orden. Si tenés una derivación, llevala el día del turno.")]);
      }
      return '<div class="wz-success-turno mt-wrap">' + tarjeta +
        (rows.length ? '<div class="wz-success-rows">' + rows.map(function (row) {
          return '<div class="wz-success-row"><div class="wz-success-lab">' + esc(row[0]) +
            '</div><div class="wz-success-val">' + esc(row[1]) + "</div></div>";
        }).join("") + "</div>" : "") + "</div>";
    }

    function successHtml(confirmado) {
      // Sin turnos libres: lo que viene es un llamado del hospital, no un turno
      // confirmado (contraparte técnica, 2026-10-17) — se dice así, con por dónde avisa.
      var porCaso = !confirmado && !wiz.slotDia && wiz.sinTurno && (MODE === "turno" || !!wiz.caso);
      var intro = confirmado
        ? "<strong>" + T("service.success.confirmed_title", null, "Listo, el turno ya está confirmado.") + "</strong> " + successContactHtml(false)
        : porCaso
        ? "<strong>" + T("service.noslots.success_title", null, "Te vamos a contactar para evaluar tu caso.") + "</strong> " + successContactHtml(false)
        : (MODE === "turno"
          ? "<strong>" + T("service.success.pending_title_turno", null, "Falta que te confirmemos el turno.") + "</strong> " + successContactHtml(false)
          : "<strong>" + T("service.success.pending_title_orden", null, "Ahora revisamos tu orden.") + "</strong> " +
            T("service.success.when_approved_prefix", null, "Cuando la aprobemos, ") +
            successContactHtml(true));
      // wiz.successResp: la misma respuesta del server que renderSuccess ya
      // guardó ahí (nunca un parámetro nuevo acá — un test de contrato fija
      // la firma exacta de successHtml).
      // Con la entrevista previa habilitada para este médico, contarle los
      // síntomas ES la acción primaria del éxito (responsable del producto, 2026-08-01 —
      // reemplaza el link de texto de la fase 2): botón grande, y "Ver mis
      // solicitudes" baja a secundario (una sola CTA llena por pantalla).
      // «Ver mis solicitudes» left this page (the product owner 26.10: not needed): the
      // receipt is the summary, «Mi cuenta» is in the top bar, and the one
      // button left to press is the coverage's «Guardar cobertura».
      var entrevista = (wiz.successResp || {}).entrevista;
      var acciones = (entrevista && entrevista.ofrecer && entrevista.url)
        ? '<p class="wz-entrevista-lead">' + T("service.success.entrevista_lead", null,
            "Antes de la consulta, contanos qué te pasa y dejale al médico las preguntas que tengas, por ejemplo sobre un remedio. Lo lee en la consulta y tu turno rinde más.") + "</p>" +
          '<div class="wz-btnstack">' +
            '<a class="wz-cta-lg" href="' + esc(entrevista.url) + '">' + T("service.success.entrevista_cta", null, "Contanos qué te pasa") + '</a>' +
          "</div>"
        : "";
      // Visibilidad de donación de sangre, contextual (reunión hospital
      // 2026-08-27, la contraparte técnica pidió visibilidad — el responsable del producto descartó un banner fijo):
      // un renglón discreto DESPUÉS de la acción principal, nunca antes ni
      // como pastilla — el hospital necesita donantes, no compite con el
      // trámite que la persona vino a hacer.
      var donateHtml = '<p class="wz-donate-note">' + T("service.success.donate_note",
        { link: '<a href="/blood-donation">' +
            T("service.success.donate_cta", null, "sumate como donante") + '</a>' },
        "Ya que estás: el hospital necesita donantes de sangre — {link}.") + "</p>";
      // An animal's appointment is not the hospital's: no blood-donation line there.
      return '<div class="wz-success">' +
        '<div class="wz-success-state"><p>' + intro + "</p></div>" +
        successSummaryHtml() +
        acciones +
        (centroAnimales() ? "" : donateHtml) +
        "</div>";
    }

    /* La "entrada" de este paso es replaceState, no pushState (PRG: el envío
       ya se hizo, "Atrás" desde acá NUNCA puede reaparecer en Confirmá con el
       botón Enviar habilitado — reaparecería lista para un doble envío). */
    function mountSuccessCoverage(resp) {
      if (!resp || !Number.isSafeInteger(Number(resp.id)) || Number(resp.id) <= 0) return;
      var resumen = host.querySelector(".wz-success-turno");
      // «Avisame si se libera un turno antes» in the card's own place for it,
      // the same checkbox as the Mis turnos card (round 21 J5: «no encontré
      // cómo activar un aviso»); the card leaves that place only for a
      // concrete time still ahead — nothing to bring forward otherwise.
      var wl = resumen && resumen.querySelector("[data-wl]");
      if (wl) {
        importStatic("platform/account-requests.mjs").then(function (m) {
          if (currentStep !== "success" || !wl.isConnected) return;
          m.waitlistToggle(wl, { id: Number(resp.id), lista_espera_activo: false },
            { T: T, alive: function () { return currentStep === "success" && wl.isConnected; } });
        }).catch(function () { wl.remove(); });
      }
      if (centroAnimales() || !resumen) return;  // an animal has no coverage: no insurer step
      var mount = document.createElement("section");
      resumen.insertAdjacentElement("afterend", mount);
      loadAccountForm().then(function (mod) {
        if (currentStep !== "success" || !mount.isConnected || !host.contains(mount)) return;
        coverageDispose = mod.renderPostbookingCoverage(mount, { requestId: Number(resp.id), userKey: wiz.usuario && wiz.usuario.dni });
      }).catch(function () { mount.remove(); /* Receipt actions remain available. */ });
    }

    function renderSuccess(resp) {
      disposeCoverage();
      if (resp) wiz.successResp = resp;
      resp = resp || wiz.successResp || {};
      if (resp.id) paginaDelChat(resp.id);
      markSuccess();
      widenHost(0);
      holdTickerStop();
      paginaBlanca(false);
      ayudaEnShell(true);  // el trámite terminó: la salida vuelve a su lugar
      // Confirmación automática (reunión hospital 2026-07-24): el server ya
      // aprobó el turno — no hay revisión, el mensaje dice CONFIRMADO y repite
      // el horario elegido. `resp.estado` sólo viene "aprobada" en servicios
      // con auto_confirmar.
      var confirmado = !!(resp && resp.estado === "aprobada");
      setTitle(confirmado ? T("service.success.title_confirmed", null, "Turno confirmado")
        : T("service.success.title_sent", null, "Solicitud enviada"));
      setSteps(""); setSub("");
      host.innerHTML = reciboHtml(confirmado);
      reciboPrep();
      mountSuccessCoverage(resp);
      window.scrollTo({ top: 0, behavior: "smooth" });
    }

    /* The receipt's body, ONE for both endings: a confirmed turno carries the
       same «Cómo prepararte / Qué llevar» the sent request does (usability
       round 51, J2: «Turno confirmado» had no bring-list at all). */
    function reciboHtml(confirmado) {
      return '<div class="sec wz-panel-stack">' + successHtml(confirmado) +
        '<div id="wz-success-prep">' + (prepDelTurnoHtml() || reciboBringHtml()) + "</div></div>";
    }
    // With no guide — a service with nothing to prepare — the one line
    // «Qué llevar: Tu DNI y la orden médica» the Mis turnos card of this same
    // request shows, from the list the server's answer carries (`llevar`,
    // send.bring_items; usability round 56, J7: a pending «Solicitud enviada»
    // said nothing of what to bring).
    function reciboBringHtml() {
      var texto = Prep && Prep.llevarTexto
        ? Prep.llevarTexto((wiz.successResp || {}).llevar, document.documentElement.lang || "es") : "";
      return texto ? '<p class="wz-bring"><strong>' + esc(T("upload.prep.section.traer", null, "Qué llevar")) +
        ":</strong> " + esc(texto) + "</p>" : "";
    }
    // A receipt drawn before the guides arrived (a reload straight onto it)
    // gets them once they are here, like Confirmá (`confirmPrep`).
    function reciboPrep() {
      loadPrep().then(function () {
        var box = $("#wz-success-prep", host);
        if (!box || currentStep !== "success" || box.querySelector(".wz-prep")) return;
        var html = prepDelTurnoHtml() || reciboBringHtml();
        if (html !== box.innerHTML) box.innerHTML = html;
      });
    }

    // The day and hour a request row holds, as the receipt reads them: the
    // turno's own time, else the slot hold's (reload restore and the chat's
    // change alike).
    function turnoDelPedido(request) {
      var when = request && request.turno_dt, hold = request && request.hold;
      return {
        slotDia: when ? String(when).slice(0, 10) : (hold && hold.dia) || null,
        slotHora: when ? String(when).slice(11, 16) : (hold && hold.hora) || null,
        preferencia: (request && request.preferencia_horario) || null,
      };
    }

    // The chat beside the receipt moved or cancelled this very turno
    // (usability round 38, J3): the receipt reads the request again and
    // redraws from the server's row, so the old day, hour and doctor never
    // stay on screen. Only while the receipt is what the page shows.
    function reciboTrasElChat() {
      var antes = wiz.successResp, id = antes ? Number(antes.id) : 0;
      if (currentStep !== "success" || !(id > 0)) return;
      fetch("/api/requests/" + id, { credentials: "same-origin" }).then(function (r) {
        if (!r.ok) throw new Error("unavailable");
        return r.json();
      }).then(function (data) {
        var request = data && data.solicitud;
        if (currentStep !== "success" || wiz.successResp !== antes || !request || Number(request.id) !== id) return;
        // the chat speaks of ANY turno it moved or cancelled: this receipt
        // redraws only when its own request changed day, hour or state
        var t = turnoDelPedido(request);
        var otraHora = t.slotDia !== wiz.slotDia || t.slotHora !== wiz.slotHora;
        if (!otraHora && request.estado === antes.estado) return;
        var volver = ' <a href="' + MIS_TURNOS + '">' + T("service.change.back", null, "Volver a Mis turnos") + "</a></p></div>";
        if (["cancelada", "cancelado"].indexOf(request.estado) >= 0) {
          disposeCoverage();
          setTitle(T("service.success.title_cancelled", null, "Turno cancelado"));
          setSteps(""); setSub("");
          host.innerHTML = '<div class="sec"><p>' +
            T("service.success.cancelled_in_chat", null, "Lo cancelaste desde el chat.") + volver;
          return;
        }
        if (["rechazada", "rechazado"].indexOf(request.estado) >= 0) {
          disposeCoverage();
          setTitle(T("account.mine.requests.status_rejected", null, "Rechazada"));
          setSteps(""); setSub("");
          host.innerHTML = '<div class="sec"><p><strong>' +
            T("account.mine.requests.rejected_label", null, "Rechazada:") + "</strong> " +
            esc(request.motivo_rechazo || "") + volver;
          return;
        }
        // any other state is not the chat's doing: the receipt stays
        if (["pendiente", "aprobada"].indexOf(request.estado) < 0) return;
        wiz.slotDia = t.slotDia; wiz.slotHora = t.slotHora; wiz.preferencia = t.preferencia;
        // a new time is the server's doctor's: the one picked in the wizard was
        // the old time's; the same time keeps it
        if (otraHora) { wiz.slotMedico = null; wiz.slotMedicoId = null; wiz.slotUnico = null; wiz.holdMedico = null; }
        renderSuccess(Object.assign({}, antes, request));
      }).catch(function () { /* the receipt stays; «Mis turnos» has the truth */ });
    }
    window.addEventListener("stz:turnos-changed", reciboTrasElChat);

    function submit(u, paciente) {
      var btn = $("#wz-send", host), msg = $("#wz-msg", host);
      function show(t, kind) {
        if (msg.removeAttribute) msg.removeAttribute("data-animal-msg");  // the send's own message: the animal step never clears it
        msg.style.display = "block";
        msg.style.color = kind === "err" ? "var(--accent)" : "var(--text-2)";
        msg.textContent = t;
      }
      // El turno lleva el número escrito en Confirmá; la memoria de identidad
      // del navegador sigue siendo la de la cuenta.
      var contacto = normPhone(telefonoDelTurno(u));
      saveIdent({ contacto: normPhone((u && u.contacto) || "") });
      var payload = { servicio_id: servicio.id, centro_slug: servicio.centro, contacto: contacto };
      if (paciente && paciente.dni && onlyDigits(paciente.dni) !== onlyDigits(u && u.dni)) payload.paciente_dni = onlyDigits(paciente.dni);
      if (centroAnimales() && wiz.animalId) {
        payload.animal_id = wiz.animalId;
        if (esCastracion() && wiz.respuestas) payload.respuestas = wiz.respuestas;
      }
      if (wiz.preferencia) payload.preferencia = wiz.preferencia;
      if (!wiz.slotDia && wiz.sinTurno && wiz.caso) payload.caso = wiz.caso;
      if (!wiz.slotDia && wiz.sinTurno && wiz.casoChat) payload.caso_chat = wiz.casoChat;
      if (wiz.token) payload.orden_token = wiz.token;
      else if (wiz.ordenRaw) payload.orden = wiz.ordenRaw;
      // Slot concreto elegido (soft-lock, 2026-07-16): el server vuelve a
      // chequear/tomar el hold al crear la solicitud, así que este POST es la
      // verdad final aunque el hold haya vencido en el medio.
      if (wiz.slotDia && wiz.slotHora) {
        payload.slot_dia = wiz.slotDia;
        payload.slot_hora = wiz.slotHora;
        if (wiz.holdToken) {
          payload.hold_token = wiz.holdToken;
          // Idempotencia de Confirmá (2026-08-05, data-integrity guards): el
          // mismo hold_token viaja también como idem_key — un doble tap del
          // botón o un reintento tras un timeout de red vuelve a mandar el
          // MISMO token, y el server devuelve la solicitud ya creada en vez
          // de intentar crear (o contar contra el límite) una segunda.
          payload.idem_key = wiz.holdToken;
        }
        // El médico del bloque elegido: sólo decide si el éxito ofrece la
        // entrevista previa (su override puede estar ON con el default del
        // sistema OFF) — la asignación real la sigue haciendo el hospital.
        if (wiz.slotMedicoId) payload.slot_medico_id = wiz.slotMedicoId;
        else if (wiz.slotUnico && wiz.slotUnico.id) payload.slot_medico_id = wiz.slotUnico.id;
        if (eligioCualquiera()) payload.cualquiera = true;
      }

      btn.disabled = true;
      show(T("service.submit.sending", null, "Enviando…"), "ok");
      evStep("submit");
      casoChatListo().then(function () {
        return fetch("/api/requests", {
          method: "POST", credentials: "include",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(payload)
        });
      }).then(function (r) {
        return r.json().catch(function () { return {}; }).then(function (j) { return { ok: r.ok, status: r.status, j: j }; });
      }).then(function (res) {
        if (res.ok && res.j && res.j.ok !== false) {
          saveHoldToken(null);  // ya quedó vinculado a la solicitud del lado del server
          olvidarOrdenHandoff();  // la orden ya es de la solicitud: no puede reaparecer en la próxima
          evStep("done");
          renderSuccess(res.j);
          return;
        }
        evStep("error");
        btn.disabled = false;
        if (res.status === 401) { show(T("service.submit.session_expired", null, "Se cerró tu sesión. Ingresá de nuevo."), "err"); stepCuenta(); return; }
        var medicoFuera = res.status === 400 && res.j &&
          (res.j.codigo === "medico_inexistente" || res.j.codigo === "medico_no_atiende_servicio");
        // A passed time or a day whose agenda is not open yet: back to the grid
        // with the server's sentence (when it opens, the next free time).
        var yaPaso = res.status === 409 && res.j &&
          (res.j.error === "turno_ya_paso" || res.j.error === "turno_fuera_de_anticipacion");
        if ((res.status === 409 && res.j && res.j.error === "turno_tomado") || yaPaso || medicoFuera) {
          // Justo se lo llevaron mientras completaba el resto (o el médico de
          // ese horario dejó el catálogo): se elige de nuevo el horario, todo
          // lo demás (orden/cuenta/paciente) queda cargado — nunca hacer
          // perder el formulario por esto.
          var perdidoDia = wiz.slotDia, perdidoHora = wiz.slotHora;
          wiz.preferencia = null; wiz.slotMedico = null; wiz.slotMedicoId = null; wiz.slotCuando = null;
          wiz.slotDia = null; wiz.slotHora = null; recordarSlotEnUrl(null, null); saveHoldToken(null);
          if (medicoFuera) { horarioNotice = res.j.error; diaPerdido = perdidoDia || ""; }
          else if (perdidoDia) perdido(perdidoDia, perdidoHora, yaPaso ? "gone" : "taken", yaPaso ? avisoDelServidor(res.j) : "");
          else horarioNotice = T("service.submit.slot_taken", null, "Justo alguien tomó ese horario. Elegí otro — el resto ya queda cargado.");
          stepHorario();
          return;
        }
        if (res.status === 403 && res.j && res.j.error === "bloqueado_por_ausencias") {
          // The server's text names the installation's main center (the product owner 23.10).
          show(res.j.detalle || T("service.submit.blocked_absences", null, "Por tus ausencias recientes, este turno no se puede pedir por la web. Acercate al centro de salud para que te ayudemos."), "err");
          return;
        }
        if (res.j && res.j.detalle && res.j.accion &&
            ((res.status === 409 && (res.j.error === "limite_turnos_activos" || res.j.error === "animal_ya_castrado" || res.j.error === "animal_con_turno")) ||
             (res.status === 400 && (res.j.error === "animal_requerido" || res.j.error === "animal_otra_especie")) || res.j.outcome === "unknown" ||
             (res.status === 403 && res.j.error === "paciente_no_vinculado"))) {
          // The way out lives where the patient can take it (TASK-49): the
          // server's sentence and the link to «Mis turnos» — where the one they
          // already hold is cancelled, or where a request whose save the
          // database left unknown shows up if it landed; «Mi cuenta», where a
          // person in the account's care is added. A page link, not a button.
          // Unknown outcome: the request may already exist, so «Enviar» stays
          // off — the check is «Mis turnos», not a second send.
          if (res.j.outcome === "unknown") btn.disabled = true;
          show(res.j.detalle, "err");
          // a way out, not an error: the sentence dark, only its link in the accent (round 5 J73)
          msg.style.color = "var(--text)";
          var salida = res.j.accion;
          if (salida.texto && salida.url === "/service/" + encodeURIComponent(servicio.id) &&
              (res.j.error === "animal_ya_castrado" || res.j.error === "animal_otra_especie")) {
            // «Mishi ya está castrado.» + «Elegir otro animal» (a list gone stale in another tab): the
            // step reads the animals again — the refused one is no longer offered there — with no page
            // change, the rest of the form stays.
            msg.innerHTML = esc(res.j.detalle) + ' <button type="button" class="wz-change-link" id="wz-an-otro">' +
              esc(salida.texto) + "</button>";
            $("#wz-an-otro", host).addEventListener("click", function () {
              // the choice is dropped only once the fresh list is here: a failed read keeps the
              // refusal and its button on screen, never a step that still shows the refused animal
              fetchAnimales().then(function (animales) {
                if (!animales) return;
                wiz.animalId = null; wiz.respuestas = {}; wiz.animalSel = null;
                msg.textContent = ""; msg.style.display = "none";
                mountAnimal(animales); mostrarPasoAnimal($("#wz-animal", host));
              });
            });
            return;
          }
          if (salida.url && salida.texto && /^\/(?!\/)/.test(salida.url)) {
            msg.innerHTML = esc(res.j.detalle) + ' <a class="stz-link" href="' + esc(salida.url) + '">' + esc(salida.texto) + "</a>";
          }
          return;
        }
        show((res.j && (res.j.detalle || res.j.error)) || T("service.submit.generic_error", null, "No pudimos enviar la solicitud. Probá de nuevo o llevá la orden a la mesa de admisión."), "err");
      }).catch(function () {
        btn.disabled = false;
        show(T("service.submit.network_error", null, "Error de red. Probá de nuevo o llevá la orden a la mesa de admisión."), "err");
      });
    }

    // History contains only the receipt ID. Reload reads the authorized detail
    // and current session; it NEVER returns to Confirm or repeats booking POST.
    var completedId = history.state && history.state.wzStep === "success" && Number(history.state.wzRequestId);
    if (Number.isSafeInteger(completedId) && completedId > 0) {
      currentStep = "success";
      setTitle(T("service.success.restore_title", null, "Tu solicitud")); setSteps(""); setSub("");
      host.removeAttribute("data-skel");  // the receipt takes the boot reservation, not the grid's height
      host.innerHTML = '<p role="status">' + T("service.success.restoring", null, "Consultando tu solicitud…") + '</p><a href="' + misTurnosHref(completedId) + '">' + T("service.success.view_requests", null, "Ver mis turnos") + '</a>';
      var restoreHost = host.firstChild, restoreRoute = location.href;
      var restoreController = null, restoreGeneration = 0, restoreStopped = false, restoreSuspended = false;
      // A reloaded receipt has no wizard state to replay. BFCache traversal
      // may emit popstate after pageshow: the same entry keeps its reads/UI;
      // another entry only disposes them, never paints an empty success.
      receiptHistory = function (event) {
        var state = event && event.state;
        if (state && state.wzStep === "success" && Number(state.wzRequestId) === completedId && location.href === restoreRoute) return;
        stopRestore();
      };
      function cancelRestoreRead() {
        restoreGeneration++;
        if (restoreController) restoreController.abort();
      }
      function stopRestore() {
        if (restoreStopped) return;
        restoreStopped = true; cancelRestoreRead(); restoreObserver.disconnect();
        window.removeEventListener("pagehide", hideRestore);
        window.removeEventListener("pageshow", showRestore);
        window.removeEventListener("hashchange", stopRestore);
        window.removeEventListener("storage", sessionRestore);
        window.removeEventListener("stz:session-change", sessionRestore);
      }
      function hideRestore(event) {
        if (!event.persisted) { stopRestore(); return; }
        // Keep the return listener while aborting this generation. An aborted
        // fetch must not dispose the mount that BFCache will bring back.
        restoreSuspended = true; cancelRestoreRead();
      }
      function showRestore(event) {
        if (!event.persisted || !restoreSuspended || restoreStopped) return;
        restoreSuspended = false; startRestore();
      }
      function sessionRestore(event) {
        if (event.type === "storage" && event.key && event.key !== "st_identity") return;
        if (!restoreSuspended && !restoreStopped) startRestore();
      }
      var restoreObserver = new MutationObserver(function () { if (!restoreHost.isConnected) stopRestore(); });
      restoreObserver.observe(document.body, { childList: true, subtree: true });
      window.addEventListener("pagehide", hideRestore);
      window.addEventListener("pageshow", showRestore);
      window.addEventListener("hashchange", stopRestore);
      window.addEventListener("storage", sessionRestore);
      window.addEventListener("stz:session-change", sessionRestore);
      function startRestore() {
        if (restoreStopped || restoreSuspended) return;
        if (!restoreHost.isConnected || location.href !== restoreRoute) { stopRestore(); return; }
        cancelRestoreRead();
        var generation = restoreGeneration, controller = new AbortController(), restoreHint;
        restoreController = controller;
        try { restoreHint = localStorage.getItem("st_identity"); } catch (_) {}
        function live() {
          return !restoreStopped && !restoreSuspended && generation === restoreGeneration &&
            !controller.signal.aborted && restoreHost.isConnected && location.href === restoreRoute;
        }
        Promise.all(["/api/requests/" + completedId, "/api/account/me"].map(function (url) {
          return fetch(url, { credentials: "same-origin", signal: controller.signal }).then(function (r) {
            if (!r.ok) throw new Error("unavailable"); return r.json();
          });
        })).then(function (data) {
          if (!live()) return null;
          return fetch("/api/account/me", { credentials: "same-origin", signal: controller.signal })
            .then(function (r) { if (!r.ok) throw new Error("unavailable"); return r.json(); })
            .then(function (session) {
              if (!session.usuario || !data[1].usuario || String(session.usuario.dni) !== String(data[1].usuario.dni)) throw new Error("unavailable");
              return data;
            });
        }).then(function (data) {
          if (!data || !live()) return;
          var currentHint;
          try { currentHint = localStorage.getItem("st_identity"); } catch (_) {}
          if (restoreHint !== currentHint) throw new Error("unavailable");
          var request = data[0].solicitud, user = data[1].usuario;
          if (!request || !user || request.turno_pasado || Number(request.id) !== completedId || String(request.servicio_id) !== String(servicio.id) || request.centro_slug !== servicio.centro || ["pendiente", "aprobada"].indexOf(request.estado) < 0) throw new Error("unavailable");
          wiz.usuario = user;
          wiz.paciente = { dni: request.paciente_dni, nombre: request.paciente_nombre || "", vinculo: request.paciente_vinculo || null };
          // The stand-in guide stays the service's after a reload (round 6 J83).
          wiz.ai = { preparacion: request.preparacion || [], preparacion_de_servicio: !!request.prep_de_servicio };
          var delPedido = turnoDelPedido(request);
          wiz.preferencia = delPedido.preferencia;
          wiz.slotDia = delPedido.slotDia;
          wiz.slotHora = delPedido.slotHora;
          stopRestore();
          renderSuccess(request);
        }).catch(function () {
          if (!live()) return;
          restoreHost.textContent = T("service.success.restore_unavailable", null, "Consultá el estado actual en Mis turnos. No volvimos a enviar el pedido.");
          stopRestore();
        });
      }
      startRestore();
      return;
    }

    // Con el turno ya elegido en la URL sabemos de entrada que van a hacer
    // falta la sesión y las personas a cargo: se piden junto con los turnos,
    // no uno después del otro.
    if (avanzandoSolo) { sesionPrefetch = fetchSesion(); depsPrefetch = fetchDependientes(); }
    if (CAMBIO) startCambio();
    else if (MODE === "turno") { if (TURNOS) renderSlots(TURNOS); else stepHorario(); }
    else if (PAIR) stepOrden();
    else if (ELEGIR_PRIMERO || ordenPrecargada) stepHorario();
    else { tomarSlotElegido(); startOrdenConEdad(); }
  }

  /* --- entrada del formulario (modos solicitud_con_orden / solicitud) --- */
  function renderForm(host, mode) {
    injectStyle();
    loadPrep();
    Wizard(host, { mode: mode });
  }

  /* --- aviso por edad para modos sin formulario --- */
  function renderGateOnly(host) {
    if (!Edad) return;
    var edadNum = Edad.edadDesde((loadIdent() || {}).nacimiento);
    var g = gateHtml(edadNum);
    if (g) host.innerHTML = '<div class="sec">' + g + "</div>";
  }

  var formHost = document.getElementById("svc-form-host");
  if (formHost && (servicio.modo === "solicitud_con_orden" || servicio.modo === "solicitud")) {
    // El paso de subida no depende de /api/services (sólo se usa para las
    // alternativas por edad, recién en Confirmá) — renderizamos ya y lo traemos
    // en segundo plano, sin esperar la red antes del primer paint.
    // modo `solicitud` = turno programado sin orden: el wizard arranca en
    // "Elegí un turno" (mode:"turno") y salta la subida de la orden.
    fetchServicios();
    // Los UMD anteriores terminaban de cargar antes de service.js. Esperar
    // las dos promesas una sola vez acá conserva esa garantía para TODO el
    // wizard (edad + grilla mensual), incluso si una persona toca rápido un
    // camino que consulta la edad. Los catch de edadLista/calLista resuelven
    // igual, así que una falla sigue fail-open. tsLista entra acá porque el
    // primer paso del wizard (subir la orden) monta el widget de Turnstile.
    Promise.all([i18nReady, edadLista, calLista, datesLista, formatLista, prepLista, tsLista, cardLista]).then(function () {
      renderForm(formHost, servicio.modo === "solicitud" ? "turno" : "orden");
    }).catch(function (error) {
      // The page's one recovery line replaces the server's first task in
      // its geometry (site_listing._TURNOS_BOOT_JS showLoadError).
      loadFailed(error);
    });
  } else {
    uploadUnavailable();
    // Los modos sin formulario sólo muestran, si hace falta, el aviso por
    // edad: ese gate tampoco decide antes de que el módulo de edad esté
    // (edadLista arriba) — el import fallado deja el aviso vacío, igual que
    // el camino fail-open anterior. /api/services (las alternativas por
    // edad) arranca en paralelo con el import; el render espera a ambos.
    var serviciosListos = fetchServicios();
    Promise.all([i18nReady, edadLista, datesLista, formatLista, prepLista, serviciosListos]).then(function () {
      var gateHost = document.getElementById("svc-gate-host");
      if (!gateHost) return;
      // Walk-in / demanda espontánea: se atiende por orden de llegada — NUNCA
      // proponer turnos acá aunque Mi Salud Digital tenga agenda (contradice el
      // cartel "No necesitás turno"). El modo turno del Wizard queda reservado
      // para un futuro modo "turno programado sin orden" (web/147).
      renderGateOnly(gateHost);
    }).catch(loadFailed);
  }
}
