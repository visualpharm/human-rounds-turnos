/* static/platform/admin-create-appointment.mjs — desk booking overlay.

   Canonical ES module (2026-09-05 cutover, behavior-frozen from the classic
   IIFE). Named export `abrir`; no compatibility global, no classic twin, no
   hardcoded fallback URL. Loaded through window.SANA_STATIC / import() by
   admin-app.js (Requests title button), admin-queue.js (day-queue doctor and
   free-slot actions, including the title-band button), and admin-content.js
   (doctor calendar "Crear turno"). Consumers hold an early click until this
   module resolves, then open once with the latest doctor/day/hour intent;
   a rejected import shows localized recovery on the still-current host.

   Top-level await, one block per dependency, preserving the classic failure
   semantics of the old dep-promise prologue: i18n, search and session are
   awaited fail-closed (a rejected dependency rejects this module's import, so
   every consumer's load-error path runs); dates.mjs and format.mjs stay
   fail-open to null (friendly datetime and person-name fall back to the raw
   string, the same soft dependencies as the classic file). Because the module
   body evaluates AFTER i18n and Search resolve, the first overlay paint is
   live T() and the service typeahead can search immediately.

   Overlay, not a section: the operator is mid-counter or mid-phone and
   returns to the same screen on close. Three steps appear as needed:
   patient → service → slot. The proposed slot is the FIRST free one;
   "Ver todos los horarios" opens the month calendar. An overbooking slot
   is never the automatic proposal.

   Patients from /api/admin/patients?q=, services from
   /api/admin/content/services, slots from /api/admin/appointment-slots
   (free slots match the patient grid; overbooking is desk-only), create via
   POST /api/admin/appointments. A successful save refreshes the still-current
   owner (day queue, requests list, doctor calendar) without a full reload.
*/
"use strict";

function importDep(name, nodeUrl) {
  if (typeof window !== "undefined") {
    var u = (window.SANA_STATIC && window.SANA_STATIC[name]) || null;
    if (!u) {
      if (typeof console !== "undefined" && console.error) {
        console.error("[static] " + name + " is not in window.SANA_STATIC");
      }
      return Promise.reject(new Error("[static] " + name + " is not in window.SANA_STATIC"));
    }
    return import(u);
  }
  return import(nodeUrl);
}

var Dates = await importDep("platform/dates.mjs", new URL("./dates.mjs", import.meta.url))
  .catch(function () { return null; });
var Format = await importDep("platform/format.mjs", new URL("./format.mjs", import.meta.url))
  .catch(function () { return null; });
// The sex is filled from the given names (RENAPER dictionary); fail-open: without it the field is asked as before.
var GivenNames = await importDep("platform/given-names.mjs", new URL("./given-names.mjs", import.meta.url))
  .catch(function () { return null; });
var Search = await importDep("platform/search.mjs", new URL("./search.mjs", import.meta.url));
var Session = await importDep("platform/admin-session.mjs", new URL("./admin-session.mjs", import.meta.url));
var I18n = await importDep("platform/i18n.mjs", new URL("./i18n.mjs", import.meta.url));
// «Turno creado» draws the panel's one HSI control.
var HsiSync = await importDep("platform/hsi-sync.mjs", new URL("./hsi-sync.mjs", import.meta.url));
// «Médico» is the panel's one typeable combo, never a browser select.
var Combo = await importDep("platform/admin-combo.mjs", new URL("./admin-combo.mjs", import.meta.url));

  var $ = function (s, r) { return (r || document).querySelector(s); };
  var $$ = function (s, r) { return Array.prototype.slice.call((r || document).querySelectorAll(s)); };
  var esc = function (s) {
    return String(s == null ? "" : s).replace(/[&<>"']/g, function (c) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c];
    });
  };
  function toast(m) { if (window.toast) window.toast(m); }
  // The panel's one empty state (admin-shell.js), as a line inside a step.
  function vacio(title, kind) { return window.sanaEmptyState({ kind: kind, inline: true, title: title }); }
  function T(key, vars, fallback) {
    return I18n ? I18n.t(key, vars, fallback) : (fallback || key);
  }
  // Number agreement through i18n.mjs tn() — «1 libre», never «1 libres».
  function Tn(key, n, vars, one, other) {
    if (I18n && I18n.tn) return I18n.tn(key, n, vars, one, other);
    var single = Number(n) === 1 && typeof one === "string", all = Object.assign({ n: n }, vars), text = T(single ? key + "_one" : key, null, single ? one : other);
    return Object.keys(all).reduce(function (s, k) { return s.split("{" + k + "}").join(String(all[k])); }, text);
  }
  // A failed call reads through i18n.mjs apiError, never the raw code (TASK-48).
  function errText(raw, fallback) { return I18n && I18n.apiError ? I18n.apiError(raw, fallback) : fallback; }
  // Sustituye {var} en lo que devolvió T(): esa rama NO pasa por i18n.t()
  // (quien hace el reemplazo real) cuando window.SanaI18n todavía no existe —
  // hoy es el caso de admin.html, que no carga i18n.js. Reaplicar acá es
  // inofensivo cuando SanaI18n YA sustituyó: no queda ningún "{var}" que
  // encontrar (mismo motivo que dates.mjs hace su propio fmt(), documentado
  // en su encabezado).
  function applyVars(text, vars) {
    if (!vars) return text;
    var out = text;
    for (var k in vars) {
      if (Object.prototype.hasOwnProperty.call(vars, k)) out = out.split("{" + k + "}").join(String(vars[k]));
    }
    return out;
  }

  // Nombres de mes en castellano: SÓLO como literal de `fallback` de T() más
  // abajo (el contrato del shim exige el texto exacto en el call site) — el
  // dato de verdad sale de locales/*/date.json (namespace compartido de
  // dates.mjs/calendar-grid.mjs, PR14 2026-08-04), nunca de una tabla propia.
  var MESES_FALLBACK = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio",
    "agosto", "septiembre", "octubre", "noviembre", "diciembre"];
  // Iniciales de día para el calendario (Do/Lu/Ma/Mi/Ju/Vi/Sá): date.json ya
  // trae day_narrow (una letra: D/L/M/M/J/V/S) y day_short (Dom/Lun/Mar…),
  // pero ninguno es este formato de DOS letras — son claves propias de esta
  // pantalla, namespace admin.queue. Siete llamadas con clave escrita entera
  // (no una sola concatenada con el índice): el escaneo de claves y el test
  // de fallbacks sólo reconocen una clave literal completa en el call site —
  // una armada por concatenación se les escapa a los dos.
  function dowLabels() {
    return [
      T("admin.queue.create_appt.dow_sun", null, "Do"),
      T("admin.queue.create_appt.dow_mon", null, "Lu"),
      T("admin.queue.create_appt.dow_tue", null, "Ma"),
      T("admin.queue.create_appt.dow_wed", null, "Mi"),
      T("admin.queue.create_appt.dow_thu", null, "Ju"),
      T("admin.queue.create_appt.dow_fri", null, "Vi"),
      T("admin.queue.create_appt.dow_sat", null, "Sá")
    ];
  }

  // «Hoy» de la instalación (dates.mjs), no el del navegador: cerca de medianoche en otro
  // huso el calendario marcaba otro día.
  function hoyISO() {
    if (Dates && Dates.hoyIsoInstalacion) return Dates.hoyIsoInstalacion();
    var d = new Date();
    return d.getFullYear() + "-" + String(d.getMonth() + 1).padStart(2, "0") + "-" + String(d.getDate()).padStart(2, "0");
  }

  // "Mañana, 07:30" / "Martes 29 de julio, 13:00" — el mismo idioma con el que
  // el sitio le habla al paciente, así el operador lee en voz alta lo que el
  // paciente después va a ver en su mail. Delegado a dates.mjs: esa capa
  // ya sabe hablar el idioma de la página (día/mes vía T()) — reimplementarlo
  // acá adentro fue justo el bug que mandó "Sacar on mañana, 08:00" a demo.
  function cuandoLargo(dia, hora) {
    return Dates ? Dates.amigable(dia, hora) : (dia + ", " + hora);
  }

  // "Julio 2026" del encabezado del calendario: mismo patrón que
  // calendar-grid.mjs (applyVars(T("date.month_full."+n, ...), ...)), sin repetir una tabla de
  // meses propia — sólo el literal de fallback, que el contrato de T() exige.
  function mesAnioLabel(y, m) {
    var nombre = T("date.month_full." + (m + 1), null, MESES_FALLBACK[m]);
    return nombre.charAt(0).toUpperCase() + nombre.slice(1) + " " + y;
  }

  var CSS = [
    ".ct-back{position:fixed;inset:0;background:rgba(15,23,32,.5);display:flex;align-items:flex-start;justify-content:center;padding:40px 16px;z-index:70;overflow:hidden;}",
    // The window never grows past the screen (2026-11-16: with the calendar
    // open it measured 977 px on a 900 px screen and «Crear turno» sat below
    // the edge): the steps scroll inside, the button stays in a fixed foot.
    ".ct-modal{background:var(--panel);border-radius:16px;box-shadow:0 24px 60px rgba(0,0,0,.28);width:min(680px,100%);padding:26px 28px 24px;box-sizing:border-box;display:flex;flex-direction:column;max-height:calc(100vh - 80px);max-height:calc(100dvh - 80px);overflow:auto;}",
    ".ct-modal>*{flex:none;}",
    // the negative margin keeps the focus rings of the fields inside the
    // scrolling box; the bottom shade says there is more below
    ".ct-modal>.ct-cuerpo{flex:1 1 auto;min-height:0;overflow:auto;margin:0 -6px;padding:4px 6px 0;"
      + "background:linear-gradient(rgba(255,255,255,0),var(--panel) 70%) 0 100%/100% 28px no-repeat local,"
      + "radial-gradient(farthest-side at 50% 100%,rgba(0,0,0,.16),rgba(0,0,0,0)) 0 100%/100% 12px no-repeat scroll;}",
    ".ct-pie{padding-top:14px;}",
    ".ct-pie .ct-acciones{margin-top:0;}",
    ".ct-pie .ct-err{margin:0 0 10px;}",
    ".ct-head{display:flex;align-items:baseline;justify-content:space-between;gap:16px;margin-bottom:18px;}",
    ".ct-head h2{margin:0;font-size:21px;}",
    ".ct-close{background:none;border:0;font-size:14px;color:var(--accent);cursor:pointer;padding:4px;}",
    ".ct-close:hover{color:var(--accent-hover);}",
    ".ct-paso{margin-bottom:20px;}",
    ".ct-lbl{display:block;font-size:13.5px;color:var(--hint-ink,var(--text-2));margin-bottom:6px;}",
    ".ct-in{font:inherit;font-size:16px;padding:9px 11px;border:1px solid var(--border);border-radius:9px;background-color:var(--panel);color:var(--text);width:min(34ch,100%);}",
    // A choice is the panel's dropdown (.adm-sel): its text clears the chevron.
    "select.ct-in.adm-sel{padding-right:36px;}",
    ".ct-in:focus{outline:none;border-color:var(--focus-border);box-shadow:0 0 0 3px var(--focus-ring);}",
    ".ct-sug{list-style:none;margin:6px 0 0;padding:0;border:1px solid var(--border);border-radius:10px;overflow:hidden;max-width:min(46ch,100%);}",
    ".ct-sug:empty{display:none;border:0;}",
    ".ct-sug li{padding:9px 12px;cursor:pointer;font-size:14px;border-top:1px solid var(--border-soft);}",
    ".ct-sug li:first-child{border-top:0;}",
    ".ct-sug li:hover{background:var(--hover-bg);}",
    ".ct-sug li.on{background:var(--accent-soft);}",
    ".ct-sug .ct-sub{color:var(--hint-ink);font-size:13px;}",
    ".ct-svc-libre{display:inline-block;font-size:14px;color:var(--text);}",
    ".ct-svc-med{display:block;margin-top:2px;font-size:14px;color:var(--text);}",
    ".ct-cal-med{margin:14px 0 0;font-size:14px;font-weight:600;color:var(--text);}",
    // lo ya elegido se lee como un dato resuelto, no como un control
    // the name on its line, what tells it apart under it (2026-11-16: name,
    // centre and doctors were three glued columns, five lines on a phone)
    ".ct-elegido{display:flex;align-items:baseline;gap:12px;font-size:15px;}",
    ".ct-elegido-txt{min-width:0;flex:1 1 auto;overflow-wrap:anywhere;}",
    ".ct-elegido > .ct-cambiar{flex:none;white-space:nowrap;}",
    ".ct-elegido b{font-weight:600;}",
    ".ct-det{display:block;margin-top:2px;font-size:14px;color:var(--text);}",
    // every «Cambiar»/«Quitar»/«Cancelar» of the window stays a link at the
    // size of the window's other links, with an invisible 44×44 target
    // around it that moves nothing (2026-11-16: 13px, 17px tall on a phone)
    ".ct-cambiar{position:relative;font:inherit;font-size:14px;color:var(--accent);background:none;border:0;cursor:pointer;padding:0;}",
    ".ct-cambiar::after{content:\"\";position:absolute;left:50%;top:50%;width:max(100%,44px);height:44px;transform:translate(-50%,-50%);}",
    ".ct-cambiar:hover{color:var(--accent-hover);}",
    ".ct-prop{border:1px solid var(--accent);background:var(--accent-soft);border-radius:12px;padding:14px 16px;}",
    ".ct-prop-cuando{font-size:18px;font-weight:600;}",
    ".ct-prop-med{font-size:13.5px;color:var(--hint-ink);margin-top:2px;}",
    ".ct-med-turno{display:grid;gap:6px;margin-top:12px;max-width:min(40ch,100%);}",
    ".ct-med-turno .ct-falta{border-color:var(--danger);outline:2px solid var(--danger);outline-offset:1px;}",
    // the combo at the size of the window's other fields
    ".ct-med-turno .cmb{display:flex;width:100%;max-width:100%;}",
    ".ct-med-turno .cmb-list{max-width:min(440px,calc(100vw - 48px));}",
    ".ct-med-turno .cmb-in{width:100%!important;min-width:0;font-size:16px;padding:9px 30px 9px 11px;background-color:var(--panel);}",
    // the window's text size on a desktop; phones keep the shared combo's rows
    "@media(min-width:721px) and (pointer:fine){.ct-med-turno .cmb-it,.ct-med-turno .cmb-none{font-size:15px;padding:9px 12px;}}",
    ".ct-falta-txt{color:var(--danger);}",
    ".ct-vermas{margin-top:10px;display:inline-block;font-size:14px;color:var(--accent);background:none;border:0;padding:0;cursor:pointer;}",
    ".ct-vermas:hover{color:var(--accent-hover);}",
    // calendario: un mes, los días con lugar en verde; al elegir uno se
    // despliegan sus horarios
    ".ct-cal{margin-top:12px;}",
    ".ct-cal-nav{display:flex;align-items:center;gap:12px;margin-bottom:8px;font-size:14px;}",
    ".ct-cal-nav button{background:none;border:1px solid var(--border);border-radius:8px;padding:3px 9px;cursor:pointer;font:inherit;}",
    ".ct-cal-nav button[disabled]{opacity:.35;cursor:default;}",
    ".ct-cal-grid{display:grid;grid-template-columns:repeat(7,1fr);gap:4px;}",
    ".ct-cal-dow{font-size:13px;color:var(--hint-ink,var(--text-2));text-align:center;padding-bottom:2px;}",
    // alto fijo cómodo para el dedo (44px) en vez de aspect-ratio:1 — cuadrados,
    // el mes medía 500px de alto y empujaba los horarios abajo del pliegue
    ".ct-cal-dia{min-height:44px;border:1px solid var(--border);border-radius:8px;background:none;font:inherit;font-size:13px;cursor:pointer;display:flex;flex-direction:column;align-items:center;justify-content:center;gap:1px;padding:2px;}",
    ".ct-cal-dia[disabled]{border-color:var(--border-soft);color:var(--text-4);cursor:default;}",
    ".ct-cal-dia.tiene{border-color:var(--accent);color:var(--text);}",
    ".ct-cal-dia .ct-cal-n{font-size:13px;color:var(--accent);}",
    ".ct-cal-dia.on{background:var(--accent);color:#fff;border-color:var(--accent);}",
    ".ct-cal-dia.on .ct-cal-n{color:#fff;}",
    ".slot-times{display:flex;flex-wrap:wrap;gap:8px;margin-top:12px;}",
    ".slot-time{border:1px solid var(--border);border-radius:9px;padding:8px 12px;background:var(--panel);font:inherit;font-size:14px;cursor:pointer;}",
    ".slot-time:hover{border-color:var(--hover-bd-strong);}",
    ".slot-time.on{background:var(--accent);color:#fff;border-color:var(--accent);}",
    // el sobreturno se ve distinto del lugar libre: es una excepción, no una
    // opción más de la grilla
    ".ct-cal-dia.solo-sobre{border-style:dashed;}",
    ".ct-sobre-lbl{font-size:13px;color:var(--hint-ink,var(--text-2));margin:14px 0 0;}",
    ".slot-time--over{border-style:dashed;}",
    ".slot-time--over.on{background:var(--text);border-color:var(--text);border-style:solid;color:#fff;}",
    ".ct-prop--sobre{border-style:dashed;background:none;}",
    ".ct-busca-hint{margin:6px 0 0;font-size:13.5px;color:var(--hint-ink);}",
    ".ct-acciones{display:flex;align-items:center;gap:14px;margin-top:22px;}",
    ".ct-err{color:var(--danger);font-size:13.5px;margin:10px 0 0;}",
    ".ct-hsi-linea{margin:14px 0 0;font-size:15px;color:var(--text);}",
    // quién y qué: dato clave, en tinta (no el gris del médico propuesto)
    ".ct-creado-quien{font-size:15px;color:var(--text);margin-top:4px;}",
    ".ct-hsi-carga{position:relative;display:inline-block;}",
    ".ct-alta{display:grid;grid-template-columns:repeat(auto-fit,minmax(16ch,1fr));gap:10px 14px;max-width:min(64ch,100%);}",
    ".ct-alta-c{display:block;min-width:0;}",
    ".ct-alta-c .ct-in{width:100%;box-sizing:border-box;}",
    ".ct-alta-acc{display:flex;align-items:baseline;gap:16px;margin-top:12px;}",
    // «Crear turno» never breaks inside; on a phone it takes the width and
    // what is missing is said above it (2026-11-16: two lines in the button)
    ".ct-pie #ct-ok{white-space:nowrap;flex:none;}",
    "@media(max-width:560px){.ct-modal{padding:20px 16px;max-height:calc(100vh - 32px);max-height:calc(100dvh - 32px);}.ct-back{padding:16px 8px;}"
      + ".ct-pie .ct-acciones{flex-direction:column;align-items:stretch;gap:8px;}.ct-pie #ct-falta-medico{order:-1;}.ct-pie #ct-ok{width:100%;justify-content:center;text-align:center;}}"
  ].join("\n");

  function ensureCss() {
    if ($("#ct-css")) return;
    var st = document.createElement("style");
    st.id = "ct-css";
    st.textContent = CSS;
    document.head.appendChild(st);
  }

  // ---------------------------------------------------------------- estado
  var S = null;   // {paciente, servicio, slots, dia, hora, medico, mes}
  var GUARDANDO = false;
  // true from the choice of a service until its times took the focus once
  var FOCO_HORARIO = false;

  function api(path, opts) {
    opts = opts || {};
    opts.credentials = "same-origin";
    return fetch(path, opts).then(function (res) {
      var boundary = (res.status === 401 || res.status === 403)
        ? Session.confirmar(res)
        : Promise.resolve(false);
      return boundary.then(function (transitioned) {
        // "redirect" = the session module is already leaving the page; any
        // other failure, an unconfirmed 401 included, stays visible.
        if (transitioned) throw new Error("redirect");
        if (res.status === 401) throw new Error("401");
        return res.json().catch(function () { return {}; }).then(function (j) { return { ok: res.ok, status: res.status, j: j }; });
      });
    });
  }

  // La pista de la búsqueda se muestra hasta que este puesto la usa una vez.
  var PISTA_KEY = "st_ct_pista_busqueda";
  function pistaBusqueda() {
    try { return window.localStorage.getItem(PISTA_KEY) !== "1"; } catch (_) { return true; }
  }
  function pistaUsada() {
    // sin almacenamiento la pista vuelve a verse
    try { window.localStorage.setItem(PISTA_KEY, "1"); } catch (_) { void _; }
    var h = $("#ct-busca-hint");
    if (h && h.parentNode) h.parentNode.removeChild(h);
  }

  // Cuenta como "usó las primeras letras" una búsqueda con resultado donde al
  // menos una palabra tipeada es el comienzo, más corto, de una palabra del
  // nombre de la ficha («mar per», «gom»). Nombre completo o DNI no cuentan.
  function usoPrimerasLetras(q, items) {
    function norm(s) { return String(s || "").toLowerCase().normalize("NFD").replace(/[̀-ͯ]/g, ""); }
    var tokens = norm(q).split(/\s+/).filter(function (t) { return t && !/^[\d.]+$/.test(t); });
    return (items || []).some(function (p) {
      var palabras = norm((p.apellido || "") + " " + (p.nombre || "")).split(/[\s,]+/).filter(Boolean);
      return tokens.some(function (t) {
        return palabras.some(function (w) { return w.length > t.length && w.indexOf(t) === 0; });
      });
    });
  }

  // ------------------------------------------------------- paso 1: paciente
  function pasoPaciente() {
    if (S.alta) return pasoAlta();
    if (S.nota) {
      // Turno anotado a mano: no hay ficha, hay un texto. Se muestra tal cual
      // lo escribieron, para que sea reconocible en la cola del día.
      return '<div class="ct-paso"><span class="ct-lbl">' + T("admin.queue.create_appt.paciente_label", null, "Paciente") + '</span>'
        + elegidoHtml(esc(S.nota), T("admin.queue.create_appt.sin_ficha", null, "Sin ficha: queda anotado así"),
          "paciente", T("admin.queue.create_appt.cambiar", null, "Cambiar")) + "</div>";
    }
    if (S.paciente) {
      var p = S.paciente;
      return '<div class="ct-paso"><span class="ct-lbl">' + T("admin.queue.create_appt.paciente_label", null, "Paciente") + '</span>'
        + elegidoHtml(esc([p.apellido, p.nombre].filter(Boolean).join(", ")),
          applyVars(T("admin.queue.create_appt.dni_prefix", { dni: dniCopiable(p.dni) }, "DNI {dni}"), { dni: dniCopiable(p.dni) }),
          "paciente", T("admin.queue.create_appt.cambiar", null, "Cambiar")) + "</div>";
    }
    // El lector de DNI de la mesa (pistola) escribe aunque nadie toque nada:
    // se apoya el documento y listo (ver dni-scan.mjs). "Escanear DNI" abre la
    // cámara para el código del dorso; "Foto del DNI" lee el frente, el dorso o ambos.
    return '<div class="ct-paso">'
      + '<label class="ct-lbl" for="ct-pac">' + T("admin.queue.create_appt.paciente_label", null, "Paciente") + '</label>'
      + '<input class="ct-in" id="ct-pac" autocomplete="off" placeholder="' + esc(T("admin.queue.create_appt.paciente_placeholder", null, "Nombre y apellido o DNI")) + '"' + sugInputAttrs("ct-pac-sug") + ">"
      + (pistaBusqueda() ? '<p class="ct-busca-hint" id="ct-busca-hint">' + T("admin.queue.create_appt.busqueda_pista", null, "Alcanzan las primeras letras: mar per") + "</p>" : "")
      + '<div id="ct-dni-slot"></div>'
      + '<ul class="ct-sug" id="ct-pac-sug" role="listbox" aria-label="' + esc(T("admin.queue.create_appt.paciente_label", null, "Paciente")) + '"></ul></div>';
  }

  // The suggestions under «Paciente» and «Servicio» are a listbox its input
  // controls: every row is a named option (a screen reader and a keyboard
  // reach it), the arrows move the marked one and Enter takes it.
  function sugInputAttrs(listId) {
    return ' role="combobox" aria-autocomplete="list" aria-expanded="false" aria-controls="' + listId + '"';
  }
  function sugOpt(listId, n, on) {
    return ' role="option" id="' + listId + "-" + n + '" aria-selected="' + (on ? "true" : "false") + '"';
  }
  var SUG_VACIO = ' role="option" aria-disabled="true"';
  // After the list is drawn or its mark moves: the input says whether there
  // is something to choose and which option is the marked one.
  function sugSync(ul) {
    if (!ul || typeof ul.querySelector !== "function" || !ul.id) return;
    var input = document.querySelector('[aria-controls="' + ul.id + '"]');
    if (!input) return;
    var on = ul.querySelector("li.on");
    input.setAttribute("aria-expanded", ul.querySelector("li:not([data-vacio])") ? "true" : "false");
    if (on && on.id) input.setAttribute("aria-activedescendant", on.id);
    else input.removeAttribute("aria-activedescendant");
  }
  function sugMove(input, step) {
    var ul = document.getElementById(input.getAttribute("aria-controls"));
    if (!ul) return false;
    var rows = Array.prototype.slice.call(ul.querySelectorAll("li:not([data-vacio])"));
    if (!rows.length) return false;
    var at = -1;
    rows.forEach(function (li, i) { if (li.classList.contains("on")) at = i; });
    var next = at < 0 ? (step > 0 ? 0 : rows.length - 1) : (at + step + rows.length) % rows.length;
    rows.forEach(function (li, i) {
      li.classList.toggle("on", i === next);
      li.setAttribute("aria-selected", i === next ? "true" : "false");
    });
    if (typeof rows[next].scrollIntoView === "function") rows[next].scrollIntoView({ block: "nearest" });
    sugSync(ul);
    return true;
  }

  // El paciente todavía no tiene ficha: se da de alta acá mismo, con lo que
  // HSI va a pedir para empadronarlo (documento, apellido, nombre, nacimiento
  // y sexo). Un documento leído por el lector o por foto llega con todo
  // completo y sólo queda confirmar.
  // What the name put in the sex select, and whether a person chose it by hand. Re-armed by the
  // first render of a new «Nuevo paciente» (the sex arriving with the form counts as already chosen).
  var ALTA_SEXO = { auto: "", manual: false, de: null };

  function pasoAlta() {
    var a = S.alta;
    if (ALTA_SEXO.de !== a) { ALTA_SEXO = { auto: "", manual: !!a.sexo, de: a }; }
    var campo = function (id, etiqueta, valor, extra) {
      return '<label class="ct-alta-c"><span class="ct-lbl">' + esc(etiqueta) + '</span>'
        + '<input class="ct-in" id="' + id + '" autocomplete="off" value="' + esc(valor || "") + '"' + (extra || "") + "></label>";
    };
    var sexos = { "": "—", F: T("admin.queue.patients.sex.f", null, "Femenino"), M: T("admin.queue.patients.sex.m", null, "Masculino"), X: T("admin.queue.patients.sex.x", null, "X") };
    return '<div class="ct-paso"><span class="ct-lbl">' + T("admin.queue.patients.new", null, "Nuevo paciente") + '</span>'
      + '<div class="ct-alta">'
      + campo("ct-alta-dni", T("admin.queue.patients.col.dni", null, "DNI"), a.dni, ' inputmode="numeric" maxlength="9"')
      + campo("ct-alta-apellido", T("admin.queue.patient_form.last_name", null, "Apellido"), a.apellido)
      + campo("ct-alta-nombre", T("admin.queue.patient_form.first_name", null, "Nombre"), a.nombre)
      + campo("ct-alta-nac", T("admin.queue.patients.col.birth", null, "Nacimiento"), a.nacimiento, ' inputmode="numeric" placeholder="' + esc(T("admin.queue.patients.birth_placeholder", null, "DD/MM/AAAA")) + '"')
      + '<label class="ct-alta-c"><span class="ct-lbl">' + T("admin.queue.patients.col.sex", null, "Sexo") + '</span>'
      + '<select class="ct-in adm-sel" id="ct-alta-sexo">' + ["", "F", "M", "X"].map(function (v) {
        return '<option value="' + v + '"' + ((a.sexo || "") === v ? " selected" : "") + ">" + esc(sexos[v]) + "</option>";
      }).join("") + "</select></label>"
      // optional, as in Pacientes: the number the desk has in front of it
      + campo("ct-alta-tel", T("admin.queue.patients.col.phone", null, "Teléfono"), a.contacto, ' type="tel" inputmode="tel"')
      + "</div>"
      + '<p class="ct-err" id="ct-alta-err" hidden></p>'
      + '<div class="ct-alta-acc"><button type="button" class="btn btn-accent" id="ct-alta-ok">' + T("admin.queue.patient_form.create", null, "Crear paciente") + "</button>"
      + '<button type="button" class="ct-cambiar" data-cambiar="paciente">' + T("admin.queue.create_appt.cancelar", null, "Cancelar") + "</button></div></div>";
  }

  function leerAlta() {
    var v = function (id) { return String((($("#" + id) || {}).value) || "").trim(); };
    return { dni: v("ct-alta-dni").replace(/\D/g, ""), apellido: v("ct-alta-apellido"), nombre: v("ct-alta-nombre"),
      nacimiento: v("ct-alta-nac"), sexo: v("ct-alta-sexo"), contacto: v("ct-alta-tel") };
  }

  function altaErr(txt) {
    var e = $("#ct-alta-err");
    if (!e) return;
    e.textContent = txt || "";
    e.hidden = !txt;
  }

  // La fecha se entiende con EL parser compartido (account-form.
  // parseFlexibleDate), el mismo de la ficha del paciente.
  var FECHAS = null;
  function cargarFechas() {
    if (!FECHAS) FECHAS = importDep("platform/account-form.mjs", new URL("./account-form.mjs", import.meta.url));
    return FECHAS;
  }

  // El server dice por qué no creó la ficha. Un código pelado no le dice nada
  // a quien está con el paciente (un médico leía «rol_no_autorizado»): el de
  // rol se traduce con su salida, cualquier otro código cae en el genérico, y
  // una frase del server («Ya existe un paciente con ese DNI.») pasa tal cual.
  var MOTIVOS_ALTA = {
    rol_no_autorizado: function () { return T("admin.queue.create_appt.alta_rol", null, "Tu rol no puede dar de alta pacientes. Tocá «Cancelar» y elegí «Anotar» para dar el turno igual; admisión completa la ficha."); }
  };
  function motivoAlta(code) {
    if (MOTIVOS_ALTA[code]) return MOTIVOS_ALTA[code]();
    return errText(code, T("admin.queue.common.save_error", null, "No se pudo guardar."));
  }

  var ALTA_EN_CURSO = false;
  function crearPaciente() {
    if (ALTA_EN_CURSO || !S.alta) return;
    var estado = S, a = leerAlta();
    S.alta = a;   // un re-render no pierde lo tipeado
    if (!/^\d{7,9}$/.test(a.dni)) { altaErr(T("admin.queue.create_appt.alta_dni", null, "Revisá el DNI: son 7 a 9 números.")); return; }
    if (!a.apellido || !a.nombre) { altaErr(T("admin.queue.create_appt.alta_nombre", null, "Faltan apellido y nombre.")); return; }
    if (!a.nacimiento || !a.sexo) { altaErr(T("admin.queue.patient_form.missing_birth_sex", null, "Faltan fecha de nacimiento y sexo.")); return; }
    // Same rule as Pacientes (admin_patients._telefono_valido): empty is fine,
    // letters or «@» are not a number.
    if (a.contacto && (/[\p{L}@]/u.test(a.contacto) || a.contacto.replace(/\D/g, "").length < 6)) {
      // The example is the installation's own (window.SANA_PHONE_HINT, from
      // site_identity.phone_hint); none → the sentence without one (round 55).
      var ejemplo = typeof window !== "undefined" && typeof window.SANA_PHONE_HINT === "string" ? window.SANA_PHONE_HINT : "";
      altaErr(ejemplo
        ? applyVars(T("admin.queue.patient_form.phone_invalid", { example: ejemplo }, "Esto no es un teléfono. Escribí el número, por ejemplo {example}."), { example: ejemplo })
        : T("admin.queue.patient_form.phone_invalid_no_example", null, "Esto no es un teléfono. Escribí el número con el código de área."));
      return;
    }
    ALTA_EN_CURSO = true;
    altaErr("");
    cargarFechas().then(function (mod) {
      var iso = mod.parseFlexibleDate(a.nacimiento);
      if (!iso) { altaErr(applyVars(T("admin.queue.common.date_invalid", { ejemplo: "28/10/1978" }, "No entiendo esa fecha. Probá {ejemplo}."), { ejemplo: "28/10/1978" })); return null; }
      var ficha = { dni: a.dni, apellido: a.apellido, nombre: a.nombre, nacimiento: iso, sexo: a.sexo };
      if (a.contacto) ficha.contacto = a.contacto;
      return api("/api/admin/patients", { method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify(ficha) });
    }).then(function (r) {
      if (!r || S !== estado) return;
      if (!r.ok || !r.j || !r.j.ok || !r.j.item) {
        altaErr(motivoAlta(r.j && r.j.error));
        return;
      }
      S.paciente = r.j.item; S.alta = null; S.nota = "";
      render();
    }).catch(function () {
      if (S === estado) altaErr(T("admin.queue.common.save_error", null, "No se pudo guardar."));
    }).then(function () { ALTA_EN_CURSO = false; });
  }

  // Para quién es el turno: una ficha de paciente, o la nota escrita a mano.
  // Las dos alcanzan para seguir — de eso se trata la nota.
  function hayPaciente() { return !!(S.paciente || S.nota); }

  // ------------------------------------------------------- paso 2: servicio
  // A chosen step reads as one resolved line: the name, and under it what
  // tells it apart; «Cambiar» on the right edge, the same in every row.
  // `principal` and `detalle` come escaped.
  function elegidoHtml(principal, detalle, cambiar, textoCambiar) {
    return '<div class="ct-elegido"><div class="ct-elegido-txt"><b>' + principal + "</b>"
      + (detalle ? '<span class="ct-det">' + detalle + "</span>" : "") + "</div>"
      + '<button type="button" class="ct-cambiar" data-cambiar="' + cambiar + '">' + textoCambiar + "</button></div>";
  }

  var ANIMAL_CAMPOS = ["especie", "nombre", "sexo", "edad", "nota"];
  function pasoAnimal(s) {
    if (!centroPideAnimal(s.centro)) return "";
    var a = S.animal || {};
    var campo = function (k, etiqueta, extra) {
      return '<label class="ct-alta-c"><span class="ct-lbl">' + esc(etiqueta) + '</span>'
        + '<input class="ct-in" data-animal="' + k + '" autocomplete="off" maxlength="120" value="' + esc(a[k] || "") + '"' + (extra || "") + "></label>";
    };
    var sexos = { "": "\u2014", hembra: T("admin.queue.create_appt.animal_hembra", null, "Hembra"), macho: T("admin.queue.create_appt.animal_macho", null, "Macho") };
    return '<div class="ct-paso" id="ct-animal"><span class="ct-lbl">' + T("admin.queue.create_appt.animal_titulo", null, "Mascota") + '</span>'
      + '<div class="ct-alta">'
      + campo("especie", T("admin.queue.create_appt.animal_especie", null, "Especie"), ' placeholder="' + esc(T("admin.queue.create_appt.animal_especie_ph", null, "Perro, gato…")) + '"')
      + campo("nombre", T("admin.queue.create_appt.animal_nombre", null, "Nombre"))
      + '<label class="ct-alta-c"><span class="ct-lbl">' + T("admin.queue.create_appt.animal_sexo", null, "Sexo") + '</span>'
      + '<select class="ct-in adm-sel" data-animal="sexo">' + ["", "hembra", "macho"].map(function (v) {
        return '<option value="' + v + '"' + ((a.sexo || "") === v ? " selected" : "") + ">" + esc(sexos[v]) + "</option>";
      }).join("") + "</select></label>"
      + campo("edad", T("admin.queue.create_appt.animal_edad", null, "Edad"), ' placeholder="' + esc(T("admin.queue.create_appt.animal_edad_ph", null, "2 años, 6 meses…")) + '"')
      + campo("nota", T("admin.queue.create_appt.animal_nota", null, "Nota"))
      + "</div></div>";
  }
  // What the desk typed, without the empty fields; null when nothing was typed.
  function animalEscrito() {
    if (!S || !S.servicio || !centroPideAnimal(S.servicio.centro)) return null;
    var out = {}, hay = false;
    ANIMAL_CAMPOS.forEach(function (k) {
      var v = String((S.animal || {})[k] || "").trim();
      if (v) { out[k] = v; hay = true; }
    });
    return hay ? out : null;
  }

  function pasoServicio() {
    if (!hayPaciente()) return "";
    var medico = S.medicoPre
      ? '<div class="ct-paso"><span class="ct-lbl">' + T("admin.queue.create_appt.medico_label", null, "Médico") + '</span>'
        + elegidoHtml(esc(nombreMedico(S.medicoPre)), "", "medico", T("admin.queue.create_appt.quitar", null, "Quitar")) + "</div>"
      : "";
    if (S.servicio) {
      var s = S.servicio;
      // the service on its line; the centre and its doctors under it: a
      // semicolon when the doctors are a list of their own
      var meds = S.medicoPre ? [] : medicosDe(s);
      var detalle = [centroNombre(s.centro), meds.join(", ")].filter(Boolean).map(esc).join(meds.length > 1 ? "; " : ", ");
      return medico + '<div class="ct-paso"><span class="ct-lbl">' + T("admin.queue.create_appt.servicio_label", null, "Servicio") + '</span>'
        + elegidoHtml(esc(s.nombre), detalle, "servicio", T("admin.queue.create_appt.cambiar", null, "Cambiar")) + "</div>"
        + pasoAnimal(s);
    }
    // Con un médico fijado el catálogo son SUS servicios; si no tiene ninguno
    // se dice (y cómo salir), nunca se vuelve en silencio al catálogo entero.
    if (S.medicoPre && !serviciosDe(S.medicoPre).length) {
      var quien = esc(nombreMedico(S.medicoPre));
      return medico + '<div class="ct-paso"><p class="ct-sub" id="ct-sin-servicios">'
        + applyVars(T("admin.queue.create_appt.medico_sin_servicios", { medico: quien },
          "{medico} no tiene servicios con turno en su agenda. Quitá al médico para ver todo el catálogo."), { medico: quien })
        + "</p></div>";
    }
    return medico + '<div class="ct-paso">'
      + '<label class="ct-lbl" for="ct-svc">' + T("admin.queue.create_appt.servicio_input_label", null, "Servicio o especialidad") + '</label>'
      + '<input class="ct-in" id="ct-svc" autocomplete="off" placeholder="' + esc(T("admin.queue.create_appt.servicio_placeholder", null, "Cardiología, ecografía, control…")) + '"' + sugInputAttrs("ct-svc-sug") + ">"
      + '<ul class="ct-sug" id="ct-svc-sug" role="listbox" aria-label="' + esc(T("admin.queue.create_appt.servicio_input_label", null, "Servicio o especialidad")) + '"></ul></div>';
  }

  // -------------------------------------------------------- paso 3: horario
  // Lo que se va a crear: lo elegido a mano, o el primer horario libre. Un
  // sobreturno NUNCA se propone solo — es una excepción, se elige a propósito.
  // With a day chosen in the calendar the proposal is THAT day's first free
  // slot (2026-11-16: the first slot of the window stayed highlighted while
  // the desk looked at another day — one highlight, on what is chosen).
  // A minute of the pool's own agenda is never proposed with a doctor who
  // already gives it elsewhere (`medicos_ocupados`): the server would refuse
  // it as `turno_medico_tomado`.
  function elegido() {
    if (S.sel && !tomadoPor(S.sel, S.medicoTurno)) return S.sel;
    var lista = S.calendario && S.diaCal ? porDia(S.diaCal).libres : (S.libres || []);
    return lista.filter(function (t) { return !tomadoPor(t, S.medicoTurno); })[0] || null;
  }
  // «Turnos por día»: the days whose cap the web has met (the server's `topes`);
  // the desk still books them, and says so.
  function topeAlcanzado(dia) {
    return (S.topes || []).indexOf(dia) !== -1;
  }
  function tomadoPor(t, med) {
    var ocupado = med && med !== SIN_MEDICO ? (S.ocupados || {})[med] : null;
    return !!(ocupado && t && !t.medico && !t.sobreturno && ocupado[t.dia + " " + t.hora]);
  }

  // Minutos que no nombran a nadie (un servicio con agenda propia): el server
  // manda los médicos del servicio (`medicos`, el pool de la cola) y la mesa
  // elige quién da el turno — antes salía sin médico, «Médico no asignado»
  // (plan de lanzamiento P1). «A asignar» es no nombrar a nadie a propósito.
  var SIN_MEDICO = "-";
  function pideMedico(el) {
    return !!(el && !el.medico && !el.sobreturno && (S.medicosTurno || []).length);
  }
  function medicoDelTurno(el) {
    if (!el) return "";
    if (el.medico || !pideMedico(el)) return el.medico || "";
    return S.medicoTurno && S.medicoTurno !== SIN_MEDICO ? S.medicoTurno : "";
  }
  // The panel's typeable combo (admin-combo.mjs), as in the queue's «Médico»:
  // the value rides in the hidden `.ct-med-sel`, the text field is
  // #ct-med-turno (the combo's id argument, so the label's for= reaches it).
  function medicoTurnoHtml() {
    var actual = S.medicoTurno || "";
    var items = S.medicosTurno.map(function (n) { return { v: n, t: nombreMedico(n) }; })
      .concat([{ v: SIN_MEDICO, t: T("admin.queue.create_appt.medico_a_asignar", null, "A asignar (sin médico)") }]);
    var display = (items.find(function (it) { return it.v === actual; }) || {}).t || "";
    return '<div class="ct-med-turno"><label class="ct-lbl" for="ct-med-turno">' + T("admin.queue.create_appt.medico_label", null, "Médico") + "</label>"
      + Combo.html("ct-med-sel", items, actual, display, T("admin.queue.create_appt.medico_elegir", null, "Elegí quién atiende…"), "", "ct-med-turno")
      + "</div>";
  }

  function pasoHorario() {
    if (!hayPaciente() || !S.servicio) return "";
    // a failed read is not «no hours»: the error line says it, with «Recargar»
    if (S.slotsFallo) return "";
    if (S.cargandoSlots) return '<div class="ct-paso">' + vacio(T("admin.queue.create_appt.buscando_horarios", null, "Buscando horarios…"), "loading") + '</div>';
    var libres = S.libres || [], sobres = S.sobres || [];
    if (!libres.length && !sobres.length) {
      return '<div class="ct-paso"><span class="ct-lbl">' + T("admin.queue.create_appt.turno_label", null, "Turno") + '</span>'
        + vacio(T("admin.queue.create_appt.sin_horarios_mes", null, "Este servicio no tiene horarios con lugar en los próximos tres meses.")) + '</div>';
    }
    var el = elegido();
    var html = '<div class="ct-paso"><span class="ct-lbl">' + T("admin.queue.create_appt.turno_label", null, "Turno") + '</span>';
    // The first free slot is proposed on its own. When today has none left
    // the proposal used to jump to a later day in silence (TASK-54, 26.10):
    // the desk is told before it reads the date.
    if (el && !S.sel && el === libres[0] && el.dia !== hoyISO() && !libres.some(function (t) { return t.dia === hoyISO(); })) {
      html += '<p class="ct-sub" id="ct-hoy-sin-lugar">' + T("admin.queue.create_appt.hoy_sin_lugar", null, "Hoy no hay horarios libres. El primero:") + "</p>";
    }
    if (el) {
      html += '<div class="ct-prop' + (el.sobreturno ? " ct-prop--sobre" : "") + '">'
        + '<div class="ct-prop-cuando">' + esc(cuandoLargo(el.dia, el.hora)) + "</div>"
        + (el.medico ? '<div class="ct-prop-med">' + esc(el.medico) + "</div>" : "")
        + (el.sobreturno ? '<div class="ct-prop-med">' + T("admin.queue.create_appt.sobreturno_nota", null, "Sobreturno: se agrega encima de un turno ya dado.") + '</div>' : "")
        + (topeAlcanzado(el.dia) ? '<div class="ct-prop-med" data-tope>' + T("admin.queue.create_appt.tope_alcanzado", null, "Tope alcanzado: la web ya no da turnos este día. Acá se carga igual.") + '</div>' : "")
        + "</div>";
      if (pideMedico(el)) html += medicoTurnoHtml();
    } else if (!(S.calendario && S.diaCal && libres.length)) {
      // (a day of the open calendar with no free hour says so itself below)
      html += '<div class="ct-prop ct-prop--sobre"><div class="ct-prop-cuando">' + T("admin.queue.create_appt.sin_horarios_libres", null, "Sin horarios libres") + '</div>'
        + '<div class="ct-prop-med">' + T("admin.queue.create_appt.quedan_sobreturnos", null, "Quedan sobreturnos: elegí uno en el calendario.") + '</div></div>';
    }
    html += '<button type="button" class="ct-vermas" id="ct-vermas">'
      + (S.calendario ? T("admin.queue.create_appt.ocultar_calendario", null, "Ocultar el calendario") : T("admin.queue.create_appt.ver_calendario", null, "Ver todos los horarios")) + "</button>";
    if (S.calendario) html += calendarioHtml();
    html += "</div>";
    return html;
  }

  function calendarioHtml() {
    var libres = S.libres || [], sobres = S.sobres || [];
    var porDia = {}, sobrePorDia = {};
    libres.forEach(function (t) { (porDia[t.dia] = porDia[t.dia] || []).push(t); });
    sobres.forEach(function (t) { (sobrePorDia[t.dia] = sobrePorDia[t.dia] || []).push(t); });

    var base = new Date((S.mes || hoyISO().slice(0, 7)) + "-01T00:00:00");
    var y = base.getFullYear(), m = base.getMonth();
    var primero = new Date(y, m, 1);
    var dias = new Date(y, m + 1, 0).getDate();
    var hoy = hoyISO();

    // sólo se navega dentro del rango que el servicio realmente ofrece
    var mesesConTurno = {};
    libres.concat(sobres).forEach(function (t) { mesesConTurno[t.dia.slice(0, 7)] = true; });
    var mesActual = y + "-" + String(m + 1).padStart(2, "0");
    var todos = Object.keys(mesesConTurno).sort();
    var hayPrev = todos.some(function (x) { return x < mesActual; });
    var haySig = todos.some(function (x) { return x > mesActual; });

    var html = '<div class="ct-cal"><div class="ct-cal-nav">'
      + '<button type="button" data-mes="-1"' + (hayPrev ? "" : " disabled") + ' aria-label="' + esc(T("admin.queue.create_appt.mes_anterior", null, "Mes anterior")) + '">‹</button>'
      + "<span>" + esc(mesAnioLabel(y, m)) + "</span>"
      + '<button type="button" data-mes="1"' + (haySig ? "" : " disabled") + ' aria-label="' + esc(T("admin.queue.create_appt.mes_siguiente", null, "Mes siguiente")) + '">›</button>'
      + "</div><div class='ct-cal-grid'>";
    dowLabels().forEach(function (label) {
      html += '<div class="ct-cal-dow">' + esc(label) + "</div>";
    });
    for (var i = 0; i < primero.getDay(); i++) html += "<div></div>";
    for (var d = 1; d <= dias; d++) {
      var iso = y + "-" + String(m + 1).padStart(2, "0") + "-" + String(d).padStart(2, "0");
      var n = (porDia[iso] || []).length;
      var ns = (sobrePorDia[iso] || []).length;
      // el número es el lugar LIBRE; un día que sólo admite sobreturnos se
      // marca punteado, para que no se lea como si tuviera lugar
      var cls = "ct-cal-dia" + (n ? " tiene" : (ns ? " solo-sobre" : "")) + (iso === S.diaCal ? " on" : "");
      html += '<button type="button" class="' + cls + '" data-dia="' + iso + '"' + (n || ns ? "" : " disabled") + ">"
        + "<span>" + d + "</span>"
        + (n ? '<span class="ct-cal-n">' + n + "</span>" : "")
        + "</button>";
    }
    html += "</div>";

    // the highlighted time is the one the proposal shows — never a second one
    var sel = elegido() || {};
    // `med`: the pool doctor whose group the button sits in (minutes that name
    // nobody); it is lit only in the group of the doctor chosen for the turno.
    function botonHora(t, tipo, i, med) {
      // the same hour of two doctors is two buttons: only the chosen doctor's is lit
      var on = t.dia === sel.dia && t.hora === sel.hora && !!t.sobreturno === !!sel.sobreturno
        && (t.medico || "") === (sel.medico || "")
        && (!med || med === S.medicoTurno);
      var tituloSobre = tipo === "s" ? Tn("admin.queue.create_appt.sobreturno_lugar", t.restantes, null, "Quedan {n} lugar de sobreturno", "Quedan {n} lugares de sobreturno") : "";
      return '<button type="button" class="slot-time' + (tipo === "s" ? " slot-time--over" : "") + (on ? " on" : "")
        + '" data-slot="' + tipo + "|" + i + '"'
        + (med ? ' data-med="' + esc(med) + '"' : "")
        + (tipo === "s" ? ' title="' + esc(tituloSobre) + '"' : "")
        + ">" + esc(t.hora) + "</button>";
    }
    // `horas`: [{t, med}] — `med` set on a pool minute shown under that doctor
    function grupo(nombre, horas, tipo, todas) {
      return (nombre ? '<p class="ct-cal-med">' + esc(nombreMedico(nombre)) + "</p>" : "")
        + '<div class="slot-times">' + horas.map(function (x) {
          return botonHora(x.t, tipo, todas.indexOf(x.t), x.med);
        }).join("") + "</div>";
    }
    // A day's times under each doctor's name: a service with several doctors
    // interleaved their hours with nothing saying whose they were. Minutes
    // that name nobody (a service with its own schedule) are given by any of
    // the service's doctors: with two or more, each doctor's group lists the
    // minutes that doctor still has free, and a press books with that doctor
    // (2026-11-16, they came as one nameless group).
    function horasPorMedico(lista, tipo, todas) {
      var grupos = [], porNombre = {};
      var pool = tipo === "l" && (S.medicosTurno || []).length > 1 ? S.medicosTurno : null;
      function poner(k, t, med) {
        if (!porNombre[k]) { porNombre[k] = []; grupos.push(k); }
        // a doctor's named hour and the same pool minute are one button
        if (med && porNombre[k].some(function (x) { return x.t.hora === t.hora; })) return;
        porNombre[k].push({ t: t, med: med });
      }
      lista.forEach(function (t) { if (!(pool && !t.medico)) poner(t.medico || "", t, ""); });
      if (pool) {
        pool.forEach(function (n) {
          lista.forEach(function (t) { if (!t.medico && !tomadoPor(t, n)) poner(n, t, n); });
        });
        grupos.forEach(function (k) {
          porNombre[k].sort(function (a, b) { return a.t.hora < b.t.hora ? -1 : a.t.hora > b.t.hora ? 1 : 0; });
        });
      }
      var html = grupos.map(function (k) { return grupo(k, porNombre[k], tipo, todas); }).join("");
      // every pool doctor already gives each of the day's minutes elsewhere
      if (!html) html = vacio(T("admin.queue.create_appt.dia_sin_lugar", null, "Ese día no tiene lugar."));
      return html;
    }
    if (S.diaCal) {
      var delDia = porDia[S.diaCal] || [];
      var sobreDia = sobrePorDia[S.diaCal] || [];
      if (delDia.length) {
        html += horasPorMedico(delDia, "l", libres);
      } else if (!sobreDia.length) {
        html += vacio(T("admin.queue.create_appt.dia_sin_lugar", null, "Ese día no tiene lugar."));
      }
      if (sobreDia.length) {
        html += '<p class="ct-sobre-lbl">' + (delDia.length
          ? T("admin.queue.create_appt.o_sobre_turno", null, "O sobre un turno ya dado:")
          : T("admin.queue.create_appt.sin_lugar_sobreturno", null, "Sin lugar libre. Se puede agregar un sobreturno:")) + "</p>"
          + horasPorMedico(sobreDia, "s", sobres);
      }
    } else {
      html += vacio(T("admin.queue.create_appt.elegir_dia", null, "Elegí un día para ver sus horarios."));
    }
    html += "</div>";
    return html;
  }

  // ------------------------------------------------------------------ mapa
  var CENTROS = {}, CENTROS_ANIMALES = {};
  function centroNombre(slug) { return CENTROS[slug] || slug || ""; }
  // Un centro con «animales» (Zoonosis) pide, al dar el turno, los datos de la
  // mascota: cinco campos, todos opcionales (sin entrevista previa).
  function centroPideAnimal(slug) { return !!CENTROS_ANIMALES[slug]; }

  var SERVICIOS = [], MEDICOS = [];
  function nombreMedico(nombre) { return Format && Format.nombre ? Format.nombre(nombre) : String(nombre || ""); }
  // «30.009.042», igual que en la cola del día: así la mesa reconoce la ficha.
  function dniVisible(dni) { return Format && Format.dni ? Format.dni(dni) : String(dni || ""); }
  // El DNI ya elegido se copia con un toque (Format.dniHtml); en la lista de
  // búsqueda no: ahí tocar elige a la persona.
  function dniCopiable(dni) { return (Format && Format.dniHtml && Format.dniHtml(dni)) || esc(dniVisible(dni)); }
  function cargarCatalogo() {
    if (SERVICIOS.length) return Promise.resolve();
    return Promise.all([
      api("/api/admin/content/services"),
      api("/api/admin/content/centers"),
      api("/api/admin/content/doctors")
    ]).then(function (rs) {
      // A server failure is a failed read like a dropped connection: nothing
      // is kept, so «Recargar» reads all three again.
      if (rs.some(function (r) { return r.status >= 500; })) throw new Error("catalog " + rs.map(function (r) { return r.status; }).join("/"));
      // The content APIs also list disabled rows (the editors show them as
      // «Deshabilitado»); the desk offers only live services and doctors.
      // A role row (`rol`: «Técnico/a», «Administrativo.») feeds a service's
      // hours but is not a person, so it is never named as a doctor.
      SERVICIOS = ((rs[0].j || {}).items || []).filter(function (s) {
        if (s._borrado) return false;
        // sólo lo que de verdad tiene turno: un walk-in no se agenda, salvo
        // el que abre su listado el mismo día (mismo criterio que el server
        // en site_availability._offers_appointments)
        return s.modo === "solicitud" || s.modo === "solicitud_con_orden"
          || (s.apertura_mismo_dia && (s.modo === "walkin" || s.modo === "walkin_con_orden"));
      });
      ((rs[1].j || {}).items || []).forEach(function (c) { CENTROS[c.slug] = c.name; if (c.animales) CENTROS_ANIMALES[c.slug] = true; else delete CENTROS_ANIMALES[c.slug]; });
      MEDICOS = ((rs[2].j || {}).items || []).filter(function (m) { return !m._borrado && !m.rol; });
    });
  }

  // ---------------------------------------------------------------- render
  // El catálogo y los horarios llegan después de abrir el modal. Renderizar
  // reemplaza su HTML completo, así que guardamos la búsqueda que la persona
  // de admisión está escribiendo antes de pintar de nuevo. De otro modo
  // "Carla" desaparecía cuando terminaba de cargar el catálogo y había que
  // empezar otra vez.
  function capturaBusquedaPaciente() {
    if (hayPaciente()) return null;
    var input = $("#ct-pac");
    if (!input) return null;
    var lista = $("#ct-pac-sug");
    return {
      texto: input.value,
      inicio: typeof input.selectionStart === "number" ? input.selectionStart : input.value.length,
      fin: typeof input.selectionEnd === "number" ? input.selectionEnd : input.value.length,
      enfocado: document.activeElement === input,
      sugerencias: lista ? lista.innerHTML : ""
    };
  }

  function restauraBusquedaPaciente(busqueda) {
    if (!busqueda || hayPaciente()) return;
    var input = $("#ct-pac");
    if (!input) return;
    input.value = busqueda.texto;
    var lista = $("#ct-pac-sug");
    if (lista) { lista.innerHTML = busqueda.sugerencias; sugSync(lista); }
    if (busqueda.enfocado) {
      input.focus();
      if (typeof input.setSelectionRange === "function") input.setSelectionRange(busqueda.inicio, busqueda.fin);
    }
  }

  // «Turno creado»: cuándo, con quién, y cómo quedó en HSI. Con HSI
  // conectado ya se envió solo; sin conexión, «Cargar en HSI» lo carga con la
  // extensión de la mesa (que atiende el clic antes que esta página). Si el
  // clic llega acá, la extensión no está: se copia el DNI. La línea sobre los
  // botones dice dónde instalarla (contraparte técnica, 2026-10-27) hasta que la extensión
  // marca la página.
  function renderCreado() {
    var m = $("#ct-modal");
    var c = S.creado, h = c.hsi || {};
    // the centre too: it is where the desk tells the patient to go
    var quien = [c.paciente, c.servicio, c.centro, c.medico ? nombreMedico(c.medico) : ""].filter(Boolean).join(", ");
    var linea = "", accion = "";
    HsiSync.ensureCss();
    if (h.conectado) {
      // Server push: «Envío automático a HSI» turning, or «En HSI» with its
      // check — the journal resends by itself, there is nothing to press.
      linea = HsiSync.serverHtml(h.estado === "ok" ? "ok" : "pendiente", { id: c.id, linea: true });
    } else if (h.extension) {
      // The extension's hook; `auto`: this turno was just created, so with
      // «Cargar en HSI apenas apruebo o creo un turno» on it goes by itself.
      accion = '<span class="ct-hsi-carga">'
        + HsiSync.extensionHtml({ id: c.id, dia: c.dia, auto: true, primario: true, attrs: ' id="ct-hsi"' }) + '</span>';
    }
    m.innerHTML = '<div class="ct-head"><h2>' + (c.sobreturno
        ? T("admin.queue.create_appt.creado_sobreturno", null, "Sobreturno creado")
        : T("admin.queue.create_appt.creado", null, "Turno creado")) + '</h2>'
      + '<button type="button" class="ct-close" id="ct-close">' + T("admin.queue.create_appt.cerrar", null, "Cerrar") + '</button></div>'
      + '<div class="ct-prop"><div class="ct-prop-cuando">' + esc(cuandoLargo(c.dia, c.hora)) + '</div>'
      + '<div class="ct-creado-quien">' + esc(quien) + '</div></div>'
      + (linea ? '<p class="ct-hsi-linea">' + linea + '</p>' : "")
      + '<p class="ct-hsi-linea" id="ct-hsi-sin-ext" hidden></p>'
      + (accion && HsiSync.instalarHtml ? HsiSync.instalarHtml(h.instalar, { attrs: ' id="ct-hsi-instalar"' }) : "")
      + '<div class="ct-acciones">' + accion
      + '<button type="button" class="btn' + (accion ? "" : " btn-accent") + '" id="ct-listo">'
      + T("admin.queue.create_appt.listo", null, "Listo") + '</button>'
      + '<button type="button" class="btn" id="ct-otro">'
      + T("admin.queue.create_appt.crear_otro", null, "Crear otro turno") + '</button></div>';
    $("#ct-close").addEventListener("click", cerrarModal);
    $("#ct-listo").addEventListener("click", cerrarModal);
    $("#ct-otro").addEventListener("click", otroTurno);
    var cargar = $("#ct-hsi");
    if (cargar) cargar.addEventListener("click", function () { sinExtension(c); });
    ($("#ct-hsi") || $("#ct-listo")).focus();
  }

  function sinExtension(c) {
    var p = $("#ct-hsi-sin-ext");
    if (p) HsiSync.sinExtension($("#ct-hsi"), { dni: c.dni, tienda: c.hsi.instalar ? null : c.hsi.extension, aviso: p });
  }

  // A day or an hour pressed in the calendar redraws the body, and what sits
  // above it can change height (the proposal, «Hoy no hay…»): the pressed
  // button is put back where it was on the screen, not left to jump.
  var ancla = null;
  function claveCal(el) {
    return (el.getAttribute("data-dia") || "") + "|" + (el.getAttribute("data-slot") || "") + "|" + (el.getAttribute("data-med") || "");
  }
  function anclar(el) { ancla = { clave: claveCal(el), top: el.getBoundingClientRect().top }; }
  function volverAlAncla(cuerpo, a) {
    if (!a || !cuerpo) return;
    var mismo = Array.prototype.filter.call(cuerpo.querySelectorAll("[data-dia],[data-slot]"), function (el) {
      return claveCal(el) === a.clave;
    })[0];
    if (mismo) cuerpo.scrollTop += mismo.getBoundingClientRect().top - a.top;
  }

  // Which calendar button holds the keyboard focus, so the same button is
  // found after the redraw; null for anything else. A pool service draws the
  // same minute once per doctor: the doctor is part of what "the same" means.
  function claveFoco(m) {
    var FOCO_ATTRS = ["data-slot", "data-dia", "data-mes"];
    var el = document.activeElement;
    if (!el || !el.getAttribute || !m.contains(el)) return null;
    if (el.id === "ct-vermas") return { vermas: true };
    for (var i = 0; i < FOCO_ATTRS.length; i++) {
      var v = el.getAttribute(FOCO_ATTRS[i]);
      if (v) return { attr: FOCO_ATTRS[i], val: v, med: el.getAttribute("data-med") || "" };
    }
    return null;
  }
  function mismoFoco(m, k) {
    if (!k) return null;
    if (k.vermas) return $("#ct-vermas");
    return Array.prototype.filter.call(m.querySelectorAll("[" + k.attr + "]"), function (el) {
      return el.getAttribute(k.attr) === k.val && (el.getAttribute("data-med") || "") === k.med;
    })[0] || null;
  }

  function render() {
    var a = ancla;
    ancla = null;
    var m = $("#ct-modal");
    if (!m) return;
    if (S.creado) return renderCreado();
    var busquedaPaciente = capturaBusquedaPaciente();
    var tenia = claveFoco(m);
    var listo = hayPaciente() && S.servicio && !!elegido();
    // Falta sólo el médico: el botón no se apaga (un botón apagado no avisa
    // nada al tocarlo y se ve igual que uno prendido); dice qué falta al lado
    // y, si lo tocan igual, lleva a la elección (faltaMedicoAviso).
    var faltaMedico = listo && pideMedico(elegido()) && !S.medicoTurno;
    // the body is redrawn on every choice: where the desk had scrolled to stays
    var previo = $("#ct-cuerpo");
    var scroll = previo ? previo.scrollTop : 0;
    m.innerHTML = '<div class="ct-head"><h2>' + T("admin.queue.create_appt.crear_turno", null, "Crear turno") + '</h2>'
      + '<button type="button" class="ct-close" id="ct-close">' + T("admin.queue.create_appt.cerrar", null, "Cerrar") + '</button></div>'
      + '<div class="ct-cuerpo" id="ct-cuerpo">' + pasoPaciente() + pasoServicio() + pasoHorario() + "</div>"
      + '<div class="ct-pie"><p class="ct-err" id="ct-err" hidden></p>'
      // Con el alta abierta hay UNA acción en pantalla: crear al paciente.
      + (S.alta ? "" : '<div class="ct-acciones">'
      + '<button type="button" class="btn btn-accent" id="ct-ok"' + (listo ? "" : " disabled")
      + (faltaMedico ? ' aria-disabled="true" aria-describedby="ct-falta-medico"' : "") + ">"
      + T("admin.queue.create_appt.crear_turno", null, "Crear turno") + "</button>"
      + (faltaMedico ? '<span class="ct-sub" id="ct-falta-medico">'
        + T("admin.queue.create_appt.falta_medico", null, "Elegí el médico para crear el turno.") + "</span>" : "")
      + "</div>") + "</div>";
    var cuerpo = $("#ct-cuerpo");
    if (cuerpo && scroll) cuerpo.scrollTop = scroll;
    volverAlAncla(cuerpo, a);
    wire();
    // the new-patient form keeps its one action; the word is back after it
    if (!S.alta && S.catalogoFallo) avisoCarga("ct-cat-retry", S.catalogoReintento, reintentarCatalogo);
    else if (!S.alta && S.slotsFallo && S.slotsMotivo) errorMsg(motivoTexto(S.slotsMotivo));
    else if (!S.alta && S.slotsFallo) avisoCarga("ct-slots-retry", S.slotsReintento, reintentarSlots);
    restauraBusquedaPaciente(busquedaPaciente);
    var foco = $("#ct-pac") || $("#ct-svc");
    if (foco && (!busquedaPaciente || !busquedaPaciente.enfocado)) foco.focus();
    // The redraw replaced every button, so the keyboard focus fell on the
    // page behind (staff usability rounds 2 and 3). A calendar button that
    // had it (a time, a day, a month arrow, «Ver todos los horarios») gets it
    // back; a service just chosen hands it, ONCE, to «Ver todos los horarios»
    // when its times arrive. Never to «Crear turno»: a redraw (a failed save,
    // a scanned DNI) would leave Enter or Space one press away from booking.
    else if (!foco && !S.alta && !m.contains(document.activeElement)) {
      var sigue = mismoFoco(m, tenia);
      if (!sigue || sigue.disabled) sigue = (tenia || FOCO_HORARIO) ? $("#ct-vermas") : null;
      if (sigue) FOCO_HORARIO = false;
      if (sigue && sigue.focus) sigue.focus({ preventScroll: true });
    }
    if (GUARDANDO) marcarGuardando();
  }

  function errorMsg(txt) {
    var e = $("#ct-err");
    if (!e) return;
    e.textContent = txt || "";
    e.hidden = !txt;
  }

  // The catalog or the hours did not arrive: the same word and «Recargar» the
  // panel shows when the window itself fails to load (admin-app.js).
  function avisoCarga(id, reintentando, alReintentar) {
    var e = $("#ct-err");
    if (!e) return;
    // announced once per failure, not again on every redraw: the live region
    // is set before its text so a screen reader hears the change
    if (S.cargaAnunciar) { e.setAttribute("role", "alert"); S.cargaAnunciar = false; }
    e.innerHTML = window.sanaLoadRetry(T("admin.queue.create_appt.load_failed", null, "No se pudo cargar."),
      T("admin.queue.create_appt.recargar", null, "Recargar"), { id: id, disabled: !!reintentando }, false);
    e.hidden = false;
    $("#" + id, e).addEventListener("click", alReintentar);
  }

  // -------------------------------------------------------- sugerencias
  var TIMER = null;
  var ULTIMA_BUSQUEDA = null;   // el texto que produjo la lista visible
  var PACIENTES_REQUEST = 0;

  function sugerirPacientes(q) {
    var estado = S, request = ++PACIENTES_REQUEST;
    // Un request que estaba en vuelo no puede escribir en el nodo que el
    // render del catálogo ya reemplazó, ni reemplazar una búsqueda posterior.
    // El input actual es la fuente de verdad: se vuelve a buscar recién ahí.
    if (q.length < 2) {
      var vacia = $("#ct-pac-sug"), entradaVacia = $("#ct-pac");
      if (S === estado && entradaVacia && entradaVacia.value.trim() === q && vacia) { vacia.innerHTML = ""; sugSync(vacia); }
      return Promise.resolve();
    }
    return api("/api/admin/patients?q=" + encodeURIComponent(q)).then(function (r) {
      if (!r.ok || S !== estado || request !== PACIENTES_REQUEST) return;
      var entrada = $("#ct-pac"), ul = $("#ct-pac-sug");
      if (!entrada || entrada.value.trim() !== q || !ul) return;
      var items = (r.j.items || []).filter(function (p) { return p.activo !== false; }).slice(0, 8);
      // Última opción SIEMPRE, haya o no fichas que coincidan (responsable del producto,
      // 2026-07-27): anotar el turno con lo que se escribió y seguir. Mientras
      // hay gente esperando, un turno anotado a mano vale más que uno que no
      // se cargó porque faltaba dar de alta la ficha.
      var notaLi = '<li data-nota="1"' + sugOpt("ct-pac-sug", "nota", false) + "><b>" + applyVars(T("admin.queue.create_appt.anotar_texto", { q: esc(q) }, "Anotar «{q}»"), { q: esc(q) }) + '</b>'
        + ' <span class="ct-sub">' + T("admin.queue.create_appt.sin_ficha_paciente", null, "sin ficha de paciente") + '</span></li>';
      // Sin ficha que coincida, lo primero que se ofrece es darlo de alta con
      // los datos que HSI va a pedir; anotar a mano sigue siendo la última.
      var altaLi = items.length ? "" : '<li data-alta="1" class="on"' + sugOpt("ct-pac-sug", "alta", true) + "><b>" + T("admin.queue.patients.new", null, "Nuevo paciente") + '</b>'
        + ' <span class="ct-sub">' + esc(q) + "</span></li>";
      ul.innerHTML = (items.length
        ? items.map(function (p, i) {
            var nombreCompleto = [p.apellido, p.nombre].filter(Boolean).join(", ");
            return '<li data-dni="' + esc(p.dni) + '"' + (i === 0 ? ' class="on"' : "") + sugOpt("ct-pac-sug", i, i === 0) + ">"
              + (nombreCompleto ? esc(nombreCompleto) : T("admin.queue.create_appt.sin_nombre", null, "(sin nombre)"))
              + ' <span class="ct-sub">' + applyVars(T("admin.queue.create_appt.dni_prefix", { dni: esc(dniVisible(p.dni)) }, "DNI {dni}"), { dni: esc(dniVisible(p.dni)) }) + "</span></li>";
          }).join("")
        : '<li class="ct-sub" data-vacio="1"' + SUG_VACIO + ">" + T("admin.queue.create_appt.ningun_paciente", null, "Ningún paciente con ese dato.") + '</li>' + altaLi) + notaLi;
      sugSync(ul);
      if (usoPrimerasLetras(q, items)) pistaUsada();
      PAC_CACHE = {};
      items.forEach(function (p) { PAC_CACHE[String(p.dni)] = p; });
      NOTA_PENDIENTE = q;
    }).catch(function () {});
  }
  var PAC_CACHE = {};
  var NOTA_PENDIENTE = "";   // lo tipeado que produjo la lista visible

  function sugerirServicios(q) {
    var ul = $("#ct-svc-sug");
    if (!ul) return Promise.resolve();
    if (q.length < 2) { ul.innerHTML = ""; sugSync(ul); return Promise.resolve(); }
    // El mismo buscador del sitio: entiende "cardiólogo" para Cardiología y
    // ordena por relevancia, no alfabéticamente (platform/search.mjs).
    // Un médico abierto desde su agenda no es sólo una pista para los horarios:
    // define qué servicios puede elegir la mesa. Al quitarlo se vuelve al
    // catálogo completo, pero mientras está fijado nunca se filtra contra otro
    // profesional por accidente.
    var catalogo = S.medicoPre ? serviciosDe(S.medicoPre) : SERVICIOS;
    var filas = catalogo.map(function (s) {
      var medicos = medicosDe(s);
      return { s: s, medicos: medicos, principal: [s.nombre],
        resto: [s.categoria, centroNombre(s.centro), medicos.join(" "), (s.palabras || []).join(" ")] };
    });
    var res = Search.buscar(filas, q, function (f) { return f; });
    var items = res.slice(0, 8);
    ul.innerHTML = items.length
      ? items.map(function (f, i) {
          var s = f.s;
          return '<li data-svc="' + esc(s.id) + '"' + (i === 0 ? ' class="on"' : "") + sugOpt("ct-svc-sug", i, i === 0) + ">"
            + esc(s.nombre) + ' <span class="ct-sub">' + esc(centroNombre(s.centro)) + "</span>"
            + ' <span class="ct-svc-libre" data-libre="' + esc(s.id) + '">' + esc(primeroLibreTexto(s.id)) + "</span>"
            + (f.medicos.length ? '<span class="ct-svc-med">' + esc(f.medicos.join(", ")) + "</span>" : "") + "</li>";
        }).join("")
      : '<li class="ct-sub" data-vacio="1"' + SUG_VACIO + ">" + T("admin.queue.create_appt.ningun_servicio", null, "Ningún servicio con turno coincide.") + '</li>';
    sugSync(ul);
    pedirPrimerosLibres(items.map(function (f) { return f.s.id; }));
    return Promise.resolve();
  }

  // The first free time of each suggested service, beside its center (staff round 3 H3: the same
  // service at three centers had to be opened one by one to find the earliest). Asked from the
  // endpoint the times themselves come from, once the typing rests; an answer is kept for a
  // minute, and the rows never move when it arrives.
  var PRIMERO_LIBRE = {};
  var PRIMERO_TIMER = null;
  var PRIMERO_VIGENCIA_MS = 60000;
  function primeroLibreKey(id, estado) { estado = estado || S; return id + "|" + (estado && estado.medicoPre || ""); }
  function primeroLibre(id) {
    var hit = PRIMERO_LIBRE[primeroLibreKey(id)];
    return hit && Date.now() - hit.at < PRIMERO_VIGENCIA_MS ? hit : null;
  }
  function primeroLibreTexto(id) {
    var hit = primeroLibre(id);
    if (!hit) return "";
    return hit.turno ? cuandoLargo(hit.turno.dia, hit.turno.hora)
      : T("admin.queue.create_appt.sug_sin_libres", null, "sin horarios libres");
  }
  function pedirPrimerosLibres(ids) {
    if (PRIMERO_TIMER) clearTimeout(PRIMERO_TIMER);
    PRIMERO_TIMER = null;
    var faltan = ids.filter(function (id) { return !primeroLibre(id); });
    if (!faltan.length) return;
    var estado = S;
    PRIMERO_TIMER = setTimeout(function () {
      PRIMERO_TIMER = null;
      faltan.forEach(function (id) {
        var key = primeroLibreKey(id, estado);
        api("/api/admin/appointment-slots?servicio_id=" + encodeURIComponent(id)
          + (estado.medicoPre ? "&medico=" + encodeURIComponent(estado.medicoPre) : "")).then(function (r) {
          // An answer cut short for a reason (the doctor is not of this service) is not «no free times».
          if (!r.ok || (r.j && r.j.motivo)) return;
          var libres = (r.j && r.j.libres) || [];
          PRIMERO_LIBRE[key] = { at: Date.now(), turno: libres[0] ? { dia: libres[0].dia, hora: libres[0].hora } : null };
          if (S !== estado) return;
          $$("#ct-svc-sug [data-libre]").forEach(function (el) {
            if (el.getAttribute("data-libre") === id) el.textContent = primeroLibreTexto(id);
          });
        }).catch(function () {
          // the suggestion stays without its date
        });
      });
    }, 300);
  }

  var SLOTS_REQUEST = 0;
  function limpiarSlots() {
    SLOTS_REQUEST += 1;
    S.cargandoSlots = false; S.libres = []; S.sobres = []; S.sel = null; S.diaCal = null;
    S.medicosTurno = []; S.medicoTurno = ""; S.ocupados = {};
    S.slotsFallo = false; S.slotsReintento = false; S.slotsMotivo = "";
  }

  // After a failed read «Recargar» keeps the word while the same hours are
  // read again, with «Recargar» off; another service starts clean.
  function reintentarSlots() {
    if (!S || !S.slotsFallo || S.slotsReintento || !S.servicio) return;
    cargarSlots(true);
  }

  function cargarSlots(reintento) {
    var estado = S, request = ++SLOTS_REQUEST;
    S.slotsReintento = !!(reintento && S.slotsFallo);
    if (!S.slotsReintento) S.slotsFallo = false;
    S.slotsMotivo = "";
    S.cargandoSlots = true; S.libres = []; S.sobres = []; S.sel = null; S.diaCal = null;
    S.medicosTurno = []; S.medicoTurno = ""; S.ocupados = {};
    render();
    // calendario=1: every day of the desk's window, for the month calendar
    var url = "/api/admin/appointment-slots?servicio_id=" + encodeURIComponent(S.servicio.id) + "&calendario=1"
      + (S.medicoPre ? "&medico=" + encodeURIComponent(S.medicoPre) : "");
    return api(url).then(function (r) {
      if (S !== estado || request !== SLOTS_REQUEST) return;
      // A refused or failed read is never «no hours»: the server's own word
      // when it gave one (a service gone meanwhile), else «Recargar».
      if (!r.ok) return fallaSlots(estado, request, null, r.status < 500 && r.status !== 429 && r.j && r.j.error);
      S.slotsFallo = false; S.slotsReintento = false;
      var j = r.j || {};
      S.libres = (j.libres || []).map(function (t) {
        return { dia: t.dia, hora: t.hora, medico: t.medico || "" };
      });
      S.sobres = (j.sobreturnos || []).map(function (t) {
        return { dia: t.dia, hora: t.hora, medico: t.medico || "", restantes: t.restantes || 1, sobreturno: true };
      });
      // Con un solo médico del servicio, ése; con varios, nadie hasta que se elija.
      S.topes = Array.isArray(j.topes) ? j.topes : [];
      S.medicosTurno = (Array.isArray(j.medicos) ? j.medicos : []).filter(Boolean);
      S.medicoTurno = S.medicosTurno.length === 1 ? S.medicosTurno[0] : "";
      // {doctor: {"dia hora": true}}: minutes that doctor already has elsewhere
      var ocupados = j.medicos_ocupados || {};
      Object.keys(ocupados).forEach(function (n) {
        var o = S.ocupados[n] = {};
        (ocupados[n] || []).forEach(function (k) { o[k] = true; });
      });
      S.cargandoSlots = false;
      var primero = S.libres[0] || S.sobres[0];
      if (primero) {
        // el día que pidió quien abrió el modal (el calendario de un médico)
        // manda sobre el primero libre: es el día del que están hablando
        var pre = S.diaPre && (porDia(S.diaPre).libres.length || porDia(S.diaPre).sobres.length) ? S.diaPre : null;
        S.diaCal = pre || primero.dia;
        S.mes = S.diaCal.slice(0, 7);
        // sin ningún libre no hay nada que proponer: el calendario se abre
        // solo, que es donde viven los sobreturnos
        if (pre || !S.libres.length) S.calendario = true;
        // Si vinieron por un día concreto, la propuesta tiene que ser DE ESE
        // día: proponer el primer libre del mes que viene, con el calendario
        // parado en otra fecha, hace que "Crear turno" cargue el turno
        // equivocado. Sin lugar libre ese día no se propone nada — el
        // sobreturno se elige a mano.
        if (pre) S.sel = porDia(pre).libres[0] || null;
        // Y si además vinieron por una HORA concreta (el hueco que clickearon
        // en Pacientes de hoy), esa gana sobre el primer libre del día.
        if (pre && S.horaPre) {
          var exacto = porDia(pre).libres.filter(function (t) { return t.hora === S.horaPre; })[0];
          if (exacto) { S.sel = exacto; S.calendario = false; }
        }
      }
      S.diaPre = null;
      S.horaPre = "";
      render();
    }, function (e) { fallaSlots(estado, request, e); });
  }

  // Only the read's own failure: an error after a good read stays a reported
  // error. "redirect": the session module is already leaving the page.
  function fallaSlots(estado, request, e, motivo) {
    if (S !== estado || request !== SLOTS_REQUEST || (e && e.message === "redirect")) return;
    S.cargandoSlots = false;
    S.slotsFallo = true;
    S.slotsMotivo = motivo ? String(motivo) : "";
    S.slotsReintento = false;
    S.cargaAnunciar = true;
    render();
  }

  // {libres, sobres} de un día — el calendario y la propuesta miran lo mismo
  function porDia(dia) {
    return {
      libres: (S.libres || []).filter(function (t) { return t.dia === dia; }),
      sobres: (S.sobres || []).filter(function (t) { return t.dia === dia; })
    };
  }

  // ------------------------------------------------- escaneo del DNI (mesa)
  // Dos caminos al mismo dato, según lo que haya en el mostrador: el lector de
  // teclado (escribe el PDF417 en el campo con foco) y la foto del documento
  // (zxing-wasm, el mismo módulo que ya usa el registro del paciente).
  // dni-scan.mjs and dni-barcode.mjs are fingerprinted
  // (core/static_fingerprint.py, CLIENT_LOADED). A served file cannot know its
  // current URL, so the shell (templates/admin/base.html) emits it in
  // window.SANA_STATIC and importDep() resolves it there. This fails closed
  // (rejected import plus console.error, never a fixed fallback URL), matching
  // resolveUrl() in islands.mjs. The catches below already cover that path
  // (reader: null module; photo: existing user-facing error).
  var SCAN = null;      // promise of platform/dni-scan.mjs
  function cargarScan() {
    if (!SCAN) SCAN = importDep("platform/dni-scan.mjs", new URL("./dni-scan.mjs", import.meta.url)).catch(function () { return null; });
    return SCAN;
  }

  function scanMsg(txt) {
    var e = $("#ct-scan-msg");
    if (!e) return;
    e.textContent = txt || "";
    e.hidden = !txt;
  }

  // Lo leído del documento entra por el mismo camino que lo tipeado: se busca
  // la ficha por DNI. Si no existe, el nombre del documento queda listo como
  // nota — la mesa igual puede dar el turno y completar la ficha después.
  function usarDniLeido(patient) {
    // A document read while the turno is being saved, or over «Turno creado»,
    // belongs to the next turno: this window is not a form any more.
    if (GUARDANDO || !S || S.creado) return Promise.resolve();
    var nombre = [patient.apellido, patient.nombres].filter(Boolean).join(", ");
    scanMsg(nombre
      ? applyVars(T("admin.queue.create_appt.leido_nombre", { nombre: nombre }, "Leído: {nombre}"), { nombre: nombre })
      : applyVars(T("admin.queue.create_appt.leido_dni", { dni: patient.dni }, "Leído: DNI {dni}"), { dni: patient.dni }));
    // Con un paciente ya elegido el buscador no está en pantalla: el escaneo
    // lo reemplaza por el del documento, como si lo hubieran escrito.
    // A phone already typed in «Nuevo paciente» survives the scan: the
    // document does not carry one.
    var telefono = S.alta ? (($("#ct-alta-tel") || {}).value || S.alta.contacto || "") : "";
    if (!$("#ct-pac") && S) { S.paciente = null; S.nota = ""; S.alta = null; render(); }
    var inp = $("#ct-pac");
    if (inp) inp.value = patient.dni;
    ULTIMA_BUSQUEDA = patient.dni;
    return sugerirPacientes(patient.dni).then(function () {
      var ficha = PAC_CACHE[patient.dni];
      if (ficha) { S.paciente = ficha; S.nota = ""; render(); return; }
      // Sin ficha: el alta se abre con TODO lo que dice el documento.
      return Promise.all([cargarScan(), cargarFechas().catch(function () { return null; })]).then(function (mods) {
        var legible = (mods[0] && mods[0].nombreLegible) || function (v) { return v; };
        var arg = mods[1] && mods[1].isoToArg ? mods[1].isoToArg(patient.nacimiento) : "";
        S.alta = { dni: patient.dni, apellido: legible(patient.apellido), nombre: legible(patient.nombres),
          nacimiento: arg || patient.nacimiento || "", sexo: patient.sexo || "", contacto: telefono };
        S.paciente = null; S.nota = "";
        render();
      });
    });
  }

  // El lector de teclado se oye en TODA la ventana, con el foco donde esté
  // (el buscador, el servicio, un botón): una ráfaga con forma de DNI se lee
  // y el campo que tenía el foco recupera lo que tenía. Se ata una vez al
  // contenedor, que render() no reemplaza (sí su contenido).
  function wireLector(modal) {
    if (!modal || modal._ctLector) return;
    modal._ctLector = true;
    cargarScan().then(function (mod) {
      if (mod && mod.escucharLectorEnFormulario) mod.escucharLectorEnFormulario(modal, usarDniLeido);
    });
  }

  // Los dos botones («Escanear DNI», «Foto del DNI») son el control compartido de
  // dni-scan.mjs; acá sólo se decide qué hacer con lo leído. Lo leído de varias
  // fotos se junta en FOTO.acum (sobrevive al redibujo de la pantalla).
  var FOTO = { acum: null };
  var CTL_DNI = null;

  function wireEscaneoFoto() {
    var slot = $("#ct-dni-slot");
    if (!slot) return;
    cargarScan().then(function (mod) {
      if (!mod || !mod.botonesDniHtml || $("#ct-dni-slot") !== slot || slot.firstChild) return;
      slot.innerHTML = mod.botonesDniHtml("ct", function (k, es) { return T(k, null, es); });
      CTL_DNI = mod.cablearBotonesDni(slot, {
        prefix: "ct", estado: FOTO,
        t: function (k, es) { return T(k, null, es); },
        barcode: function () { return importDep("platform/dni-barcode.mjs", new URL("./dni-barcode.mjs", import.meta.url)); },
        post: function (dataUrl) {
          return api("/api/admin/dni-photo", { method: "POST", headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ imageDataUrl: dataUrl }) });
        },
        onRead: usarDniLeido,
      });
    });
  }

  // ------------------------------------------------------------------ wire
  function wire() {
    // Los controles concretos (cerrar, buscadores) se re-atan en cada render
    // porque son elementos nuevos; el delegado del modal, no (ver más abajo).
    var cerrar = $("#ct-close");
    if (cerrar) cerrar.addEventListener("click", cerrarModal);

    var pac = $("#ct-pac");
    if (pac) {
      pac.addEventListener("input", function () {
        clearTimeout(TIMER);
        var v = pac.value.trim();
        TIMER = setTimeout(function () { ULTIMA_BUSQUEDA = v; sugerirPacientes(v); }, 220);
      });
    }
    wireLector($("#ct-modal"));
    wireEscaneoFoto();
    var medTurno = $(".ct-med-turno .ct-med-sel");
    if (medTurno) {
      var medIn = $("#ct-med-turno");
      // the list opens inside the scrolling body, low on a phone: bring it up
      medIn.addEventListener("focus", function () {
        requestAnimationFrame(function () {
          var list = $(".ct-med-turno .cmb-list");
          if (list && !list.hidden && list.scrollIntoView) list.scrollIntoView({ block: "nearest" });
        });
      });
      medTurno.addEventListener("change", function () { S.medicoTurno = medTurno.value; render(); });
    }
    var animalEls = document.querySelectorAll("#ct-modal [data-animal]");
    for (var ai = 0; ai < animalEls.length; ai++) {
      (function (el) {
        var guardar = function () {
          if (!S) return;
          S.animal = S.animal || {};
          S.animal[el.getAttribute("data-animal")] = el.value;
        };
        el.addEventListener("input", guardar);
        el.addEventListener("change", guardar);
      })(animalEls[ai]);
    }
    var svc = $("#ct-svc");
    if (svc) {
      svc.addEventListener("input", function () {
        clearTimeout(TIMER);
        var v = svc.value.trim();
        TIMER = setTimeout(function () { ULTIMA_BUSQUEDA = v; sugerirServicios(v); }, 160);
      });
    }

    // Enter elige la primera sugerencia (responsable del producto, 2026-07-24). OJO: no alcanza
    // con mirar la lista, porque el operador tipea un DNI de corrido y aprieta
    // Enter ANTES de que corra el debounce de 220 ms — la lista todavía está
    // vacía y el Enter no hacía nada. Así que Enter cancela el debounce,
    // dispara la búsqueda en el momento y elige recién cuando llegó.
    function elegirPrimera(inp, buscar) {
      clearTimeout(TIMER);
      var q = inp.value.trim();
      // The marked option of this field's own list (the first one until the
      // arrows move the mark).
      var lista = document.getElementById(inp.getAttribute("aria-controls")) || undefined;
      var yaEsta = $("li.on:not([data-vacio])", lista) || $("li:not([data-vacio])", lista);
      if (yaEsta && q === ULTIMA_BUSQUEDA) { yaEsta.click(); return; }
      inp.disabled = true;
      ULTIMA_BUSQUEDA = q;
      Promise.resolve(buscar(q)).then(function () {
        inp.disabled = false;
        var primera = $("li:not([data-vacio])", document.getElementById(inp.getAttribute("aria-controls")) || undefined);
        if (primera) primera.click(); else inp.focus();
      }).catch(function () { inp.disabled = false; });
    }
    [[pac, sugerirPacientes], [svc, sugerirServicios]].forEach(function (par) {
      var inp = par[0];
      if (!inp) return;
      inp.addEventListener("keydown", function (e) {
        if (e.key === "ArrowDown" || e.key === "ArrowUp") {
          // Not while an input method composes, and only over the list of the
          // text on screen: before the debounce redraws it the rows are stale.
          if (e.isComposing || inp.value.trim() !== ULTIMA_BUSQUEDA) return;
          if (sugMove(inp, e.key === "ArrowDown" ? 1 : -1)) e.preventDefault();
          return;
        }
        if (e.key !== "Enter") return;
        e.preventDefault();
        elegirPrimera(inp, par[1]);
      });
    });

    var m = $("#ct-modal");
    // El delegado se ata UNA vez: render() reemplaza el innerHTML y volvía a
    // atarlo, así que cada click corría N veces — "Ver todos los horarios"
    // alternaba dos veces y el calendario nunca llegaba a abrirse.
    // OJO CON EL ORDEN: todo lo que se ata a un ELEMENTO concreto va ARRIBA de
    // este guard. Puesto abajo, el segundo render (el que corre cuando llega
    // el catálogo) salía por el return y el input nuevo se quedaba sin su
    // listener — así se perdió el Enter del buscador de pacientes.
    if (m._ctWired) return;
    m._ctWired = true;
    // «Nuevo paciente»: the sex follows the NAME field (never the surname) while the select is empty or still
    // holds the value put there from the name; a choice made by hand, or one that arrived with a scanned
    // document, is never replaced. The select stays visible and editable.
    m.addEventListener("input", function (e) {
      if (!GivenNames || !e.target || e.target.id !== "ct-alta-nombre") return;
      var sel = $("#ct-alta-sexo");
      if (!sel || ALTA_SEXO.manual) return;
      if (sel.value && sel.value !== ALTA_SEXO.auto) { ALTA_SEXO.manual = true; return; }
      var guess = GivenNames.sexFor(e.target.value);
      sel.value = guess;
      ALTA_SEXO.auto = guess;
    });
    m.addEventListener("change", function (e) {
      if (e.target && e.target.id === "ct-alta-sexo") ALTA_SEXO.manual = true;
    });
    m.addEventListener("click", function (e) {
      var li = e.target.closest("li[data-dni]");
      if (li) { S.paciente = PAC_CACHE[li.getAttribute("data-dni")]; S.nota = ""; render(); return; }
      var la = e.target.closest("li[data-alta]");
      if (la) {
        var escrito = (($("#ct-pac") || {}).value || "").trim();
        var numeros = escrito.replace(/[.\s]/g, "");
        S.alta = /^\d{6,9}$/.test(numeros) ? { dni: numeros } : { apellido: escrito };
        S.paciente = null; S.nota = "";
        render();
        var primero = $(S.alta.dni ? "#ct-alta-apellido" : "#ct-alta-dni");
        if (primero && primero.focus) primero.focus();
        return;
      }
      if (e.target.closest("#ct-alta-ok")) { crearPaciente(); return; }
      var ln = e.target.closest("li[data-nota]");
      if (ln) {
        var inp = $("#ct-pac");
        S.nota = ((inp && inp.value.trim()) || NOTA_PENDIENTE || "").slice(0, 80);
        S.paciente = null;
        if (S.nota) render();
        return;
      }
      var ls = e.target.closest("li[data-svc]");
      if (ls) {
        var id = ls.getAttribute("data-svc");
        S.servicio = SERVICIOS.filter(function (x) { return String(x.id) === id; })[0];
        FOCO_HORARIO = true;
        cargarSlots(); return;
      }
      var cam = e.target.closest("[data-cambiar]");
      if (cam) {
        FOCO_HORARIO = false;
        var q = cam.getAttribute("data-cambiar");
        if (q === "paciente") { S.paciente = null; S.nota = ""; S.alta = null; }
        if (q === "medico") {
          S.medicoPre = "";
          if (S.servicio) { cargarSlots(); return; }
          limpiarSlots();
        }
        if (q === "servicio" || q === "paciente") { S.servicio = null; S.animal = null; limpiarSlots(); }
        render(); return;
      }
      if (e.target.closest("#ct-vermas")) { S.calendario = !S.calendario; render(); return; }
      var mes = e.target.closest("[data-mes]");
      if (mes) {
        var d = new Date((S.mes || hoyISO().slice(0, 7)) + "-01T00:00:00");
        d.setMonth(d.getMonth() + (+mes.getAttribute("data-mes")));
        S.mes = d.getFullYear() + "-" + String(d.getMonth() + 1).padStart(2, "0");
        render(); return;
      }
      var dia = e.target.closest("[data-dia]");
      if (dia) {
        S.diaCal = dia.getAttribute("data-dia");
        // a time chosen on another day is let go: the proposal follows the day
        if (S.sel && S.sel.dia !== S.diaCal) S.sel = null;
        anclar(dia);
        render(); return;
      }
      var hora = e.target.closest("[data-slot]");
      if (hora) {
        var partes = hora.getAttribute("data-slot").split("|");
        var lista = partes[0] === "s" ? (S.sobres || []) : (S.libres || []);
        S.sel = lista[+partes[1]] || null;
        // a time under a doctor's name books with that doctor
        var med = hora.getAttribute("data-med");
        if (med) S.medicoTurno = med;
        anclar(hora);
        render(); return;
      }
      if (e.target.closest("#ct-ok")) crear();
    });

  }

  // Los códigos del server dicen POR QUÉ no se puede la excepción; el
  // operador tiene que leer qué hacer, no el código.
  var MOTIVOS = {
    sobreturno_requiere_medico: function () { return T("admin.queue.create_appt.motivo_sobreturno_requiere_medico", null, "Un sobreturno necesita un médico asignado."); },
    sobreturno_requiere_turno_previo: function () { return T("admin.queue.create_appt.motivo_sobreturno_requiere_turno_previo", null, "Ese horario quedó libre: sacá el turno normal."); },
    sobreturno_no_configurado: function () { return T("admin.queue.create_appt.motivo_sobreturno_no_configurado", null, "La agenda de ese médico no tiene sobreturnos habilitados."); },
    sobreturno_cupo_agotado: function () { return T("admin.queue.create_appt.motivo_sobreturno_cupo_agotado", null, "Se agotó el cupo de sobreturnos de esta agenda."); },
    sobreturno_sin_agenda: function () { return T("admin.queue.create_appt.motivo_sobreturno_sin_agenda", null, "Ese médico no tiene agenda cargada en ese horario."); },
    sobreturno_fuera_de_agenda: function () { return T("admin.queue.create_appt.motivo_sobreturno_fuera_de_agenda", null, "Ese horario queda fuera de la agenda del médico."); },
    sobreturno_horario_cerrado: function () { return T("admin.queue.create_appt.motivo_sobreturno_horario_cerrado", null, "Ese día el médico no atiende."); },
    sobreturno_horario_bloqueado: function () { return T("admin.queue.create_appt.motivo_sobreturno_horario_bloqueado", null, "Ese horario está bloqueado en la agenda."); },
    turno_medico_tomado: function () { return T("admin.queue.create_appt.motivo_turno_medico_tomado", null, "Ese médico ya tiene un turno a esa hora."); },
    medico_no_atiende_servicio: function () { return T("admin.queue.create_appt.motivo_medico_no_atiende_servicio", null, "Ese médico no atiende este servicio. Elegí uno de la lista del servicio."); },
    paciente_no_encontrado: function () { return T("admin.queue.create_appt.motivo_paciente_no_encontrado", null, "No encontramos a ese paciente. Cargalo primero en Pacientes."); }
  };
  // Un turno normal fuera de la agenda del médico vuelve con los códigos de la
  // aprobación (`_doctor_appointment_in_schedule`); el motivo es el mismo que
  // el del sobreturno, así que se lee con la misma frase.
  MOTIVOS.turno_medico_sin_agenda = MOTIVOS.sobreturno_sin_agenda;
  MOTIVOS.turno_medico_fuera_de_agenda = MOTIVOS.sobreturno_fuera_de_agenda;
  MOTIVOS.turno_medico_horario_cerrado = MOTIVOS.sobreturno_horario_cerrado;
  MOTIVOS.turno_medico_horario_bloqueado = MOTIVOS.sobreturno_horario_bloqueado;
  function motivoTexto(code) {
    var f = MOTIVOS[code];
    return f ? f() : errText(code, T("admin.queue.create_appt.motivo_generico", null, "No se pudo crear el turno."));
  }

  // «Crear turno» tocado sin elegir médico: nada se guarda; el foco va a la
  // elección y se marca, con la frase de al lado.
  function faltaMedicoAviso() {
    var sel = $("#ct-med-turno");
    if (sel) { sel.classList.add("ct-falta"); sel.focus(); }
    var aviso = $("#ct-falta-medico");
    if (aviso) aviso.classList.add("ct-falta-txt");
  }

  function crear() {
    var el = elegido();
    if (!hayPaciente() || !S.servicio || !el || GUARDANDO) return;
    if (pideMedico(el) && !S.medicoTurno) { faltaMedicoAviso(); return; }
    var btn = $("#ct-ok");
    btn.disabled = true;
    errorMsg("");
    var estado = S;
    var payload = {
      servicio_id: S.servicio.id,
      dia: el.dia, hora: el.hora,
      medico: medicoDelTurno(el),
      sobreturno: !!el.sobreturno
    };
    // Uno de los dos, nunca los dos: una ficha de paciente, o la nota suelta.
    if (S.paciente) payload.dni = S.paciente.dni; else payload.nota = S.nota;
    var animal = animalEscrito();
    if (animal) payload.animal = animal;
    GUARDANDO = true;
    // The window stays where it is while the server answers and becomes
    // «Turno creado» in place: closed and reopened, the desk pressed something
    // else in between and never saw the confirmation (usability round 2).
    marcarGuardando();
    api("/api/admin/appointments", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload)
    }).then(function (r) {
      GUARDANDO = false;
      if (S !== estado) return;
      if (!r.ok || !r.j || r.j.ok !== true) {
        S = estado;
        mostrarModal();
        if (r.j && r.j.error === "turno_tomado") {
          toast(T("admin.queue.create_appt.horario_ocupado", null, "Ese horario se ocupó recién."));
          // Not returned into this chain: the booking was refused for sure,
          // so a fault in the re-read is reported, never «outcome unknown».
          cargarSlots().then(function () {
            // hours that did not arrive keep their own word and «Recargar»
            if (S === estado && !S.slotsFallo) errorMsg(T("admin.queue.create_appt.horario_ocupado_elegir_otro", null, "Ese horario se ocupó recién. Elegí otro."));
          });
          return;
        }
        if (r.ok && (!r.j || r.j.ok !== false)) {
          var unconfirmed = T("admin.queue.create_appt.save_outcome_unknown", null, "No se pudo confirmar el turno. Revisá la cola antes de volver a intentarlo.");
          errorMsg(unconfirmed);
          toast(unconfirmed);
        } else {
          errorMsg(motivoTexto(r.j && r.j.error));
          // En la demo el aviso es su frase única (TASK-48), no «No se guardó».
          toast(r.j && r.j.error === "demo_solo_lectura" ? motivoTexto(r.j.error)
            : T("admin.queue.create_appt.no_guardado", null, "No se guardó el turno."));
        }
        return;
      }
      // Con ficha (DNI) el modal queda abierto en «Turno creado» y dice cómo
      // quedó en HSI (contraparte técnica, 2026-10-19: la mesa no encontraba la sincro).
      // Una nota suelta no va a HSI: se cierra como siempre.
      var creado = (estado.paciente && r.j.hsi) ? {
        id: r.j.id, dia: el.dia, hora: el.hora, sobreturno: !!el.sobreturno,
        paciente: [estado.paciente.apellido, estado.paciente.nombre].filter(Boolean).join(", "),
        dni: estado.paciente.dni, servicio: estado.servicio.nombre || "",
        centro: CENTROS[estado.servicio.centro] || "", medico: payload.medico,
        hsi: r.j.hsi
      } : null;
      if (creado) { S = { creado: creado, desde: estado, raiz: estado.raiz || estado }; mostrarModal(); }
      else cerrarModal();
      toast((el.sobreturno
        ? T("admin.queue.create_appt.sobreturno_creado", null, "Sobreturno creado: ")
        : T("admin.queue.create_appt.turno_creado", null, "Turno creado: ")) + cuandoLargo(el.dia, el.hora) + ".");
      // la cola, las solicitudes y el calendario del médico muestran el turno
      // recién cargado sin que nadie tenga que recargar la página
      // Refresh belongs to the mounted caller, not a retired screen global.
      // A refresh failure must never turn a successful POST into a save error.
      if (estado.onCreated) {
        Promise.resolve().then(function () { return estado.onCreated(payload, r.j); }).catch(function (error) {
          console.error("[create-appointment] owner refresh failed", error);
        });
      }
      if (window.sanaShowSolicitudes) window.sanaShowSolicitudes();
      if (window.cargarSolicitudes) window.cargarSolicitudes();
    }).catch(function (e) {
      GUARDANDO = false;
      if (S !== estado) return;
      if (String(e.message) === "redirect") { quitarModal(true); return; }
      S = estado;
      mostrarModal();
      var unconfirmed = T("admin.queue.create_appt.save_outcome_unknown", null, "No se pudo confirmar el turno. Revisá la cola antes de volver a intentarlo.");
      errorMsg(unconfirmed);
      toast(unconfirmed);
    });
  }

  // While the turno is being saved nothing in the window can be changed and
  // the button says so; `render` calls this too, so hours arriving late do
  // not hand the button back.
  function marcarGuardando() {
    var m = $("#ct-modal"), cuerpo = $("#ct-cuerpo"), btn = $("#ct-ok");
    if (!m) return;
    m.setAttribute("aria-busy", "true");
    if (cuerpo) cuerpo.inert = true;
    if (btn) {
      btn.disabled = true;
      btn.textContent = T("admin.queue.create_appt.saving", null, "Guardando…");
    }
  }

  // The answer arrived: the open window is redrawn in place; closed by hand
  // meanwhile, it comes back with the outcome.
  function mostrarModal() {
    var m = $("#ct-modal");
    if (!m) { montarModal(); return; }
    m.removeAttribute("aria-busy");
    render();
  }

  function quitarModal(limpiar) {
    var b = $("#ct-back");
    if (b) b.remove();
    document.removeEventListener("keydown", onEsc);
    if (limpiar !== false) { SLOTS_REQUEST += 1; S = null; }
  }

  // Closed while saving, the state is kept: the answer still has to say
  // whether the turno was created.
  function cerrarModal() { quitarModal(!GUARDANDO); devolverFoco(); }

  // Round 5 (J4): closing hands the keyboard back to what opened the window.
  // A free hour that was just booked is redrawn away: then the same control
  // drawn again (same id, same data-* hook), else the screen's own «Crear
  // turno», else the screen title — never <body>. The owner's refresh can
  // redraw the opener after the close, so the hand-back is checked again then.
  var OPENER = null;
  function usable(el) {
    if (!el || !el.isConnected || el.disabled || el === document.body || !(el.tabIndex >= 0)) return false;
    if (el.closest && el.closest("#ct-back")) return false;
    return !el.getClientRects || el.getClientRects().length > 0;
  }
  function huellaDe(el) {
    if (!el || !el.getAttribute) return null;
    // The module's own CSS string shadows window.CSS: quote by hand.
    function q(v) { return '"' + String(v).replace(/\\/g, "\\\\").replace(/"/g, '\\"') + '"'; }
    if (el.id) return "[id=" + q(el.id) + "]";
    var attrs = el.attributes || [];
    var sel = "";
    for (var i = 0; i < attrs.length; i++) {
      var n = attrs[i].name;
      if (n.indexOf("data-") === 0 && n !== "data-hold-click") {
        sel += "[" + n + "=" + q(attrs[i].value) + "]";
      }
    }
    return sel ? el.tagName.toLowerCase() + sel : null;
  }
  function destinoFoco() {
    var o = OPENER;
    if (!o) return null;
    if (usable(o.el)) return o.el;
    var again = o.huella && document.querySelector(o.huella);
    if (usable(again)) return again;
    var stable = document.querySelectorAll("#adm-crear-turno, #pac-crear-turno, [data-crear-turno-opener]");
    for (var i = 0; i < stable.length; i++) if (usable(stable[i])) return stable[i];
    var h1 = document.getElementById("adm-h1");
    if (h1 && h1.isConnected) {
      if (!h1.hasAttribute("tabindex")) h1.setAttribute("tabindex", "-1");
      return h1;
    }
    return null;
  }
  function enfocar() {
    if ($("#ct-back")) return;
    var a = document.activeElement;
    if (a && a !== document.body && a.isConnected) return;
    var el = destinoFoco();
    if (el) el.focus({ preventScroll: true });
  }
  function devolverFoco() {
    if ($("#ct-back") || !OPENER) return;
    var el = destinoFoco();
    if (el) el.focus({ preventScroll: true });
    // The owner's redraw lands later and can take the focused control with it:
    // for two seconds a focus left on the page is placed again, unless the
    // person has pressed somewhere meanwhile.
    var o = OPENER, vueltas = 0;
    function suelta() { if (OPENER === o) OPENER = null; }
    document.addEventListener("pointerdown", suelta, { once: true, capture: true });
    function vigila() {
      if (OPENER !== o || $("#ct-back") || ++vueltas > 20) {
        document.removeEventListener("pointerdown", suelta, true);
        return;
      }
      enfocar();
      setTimeout(vigila, 100);
    }
    setTimeout(vigila, 100);
  }

  // El catálogo se carga de forma asíncrona. Si se cerró y se volvió a abrir el
  // modal antes de que responda, su callback no puede elegir un servicio ni
  // pintar sobre el estado de la apertura nueva.
  function modalSigueActivo(estado) { return S === estado && !!$("#ct-back"); }

  // Escape on the «Médico» combo's open list closes only the list: the combo
  // stops that press in the capture phase (admin-combo), so it never gets
  // here. The next Escape, list closed, closes the window from any field.
  function onEsc(e) {
    if (e.key !== "Escape") return;
    cerrarModal();
  }

  function montarModal() {
    if ($("#ct-back") || !S) return;
    var back = document.createElement("div");
    back.className = "ct-back";
    back.id = "ct-back";
    back.innerHTML = '<div class="ct-modal" id="ct-modal" role="dialog" aria-modal="true" aria-label="Crear turno"></div>';
    back.addEventListener("mousedown", function (e) { if (e.target === back) cerrarModal(); });
    document.body.appendChild(back);
    document.addEventListener("keydown", onEsc);
    render();
  }

  function abrir(pre, options) {
    FOCO_HORARIO = false;
    ensureCss();
    if ($("#ct-back") || GUARDANDO) return;
    PRIMERO_LIBRE = {};
    FOTO.acum = null;
    pre = pre || {};
    options = options || {};
    // El control apretado gana cuando quien llama pasa su contenedor (el
    // calendario del médico): al cerrar, el foco vuelve al botón, no al título.
    var activo = document.activeElement;
    var desde = options.opener || activo;
    if (desde && activo && desde !== activo && activo !== document.body
        && desde.contains && desde.contains(activo)) desde = activo;
    OPENER = desde && desde !== document.body && !(desde.closest && desde.closest("#ct-back"))
      ? { el: desde, huella: huellaDe(desde) } : { el: null, huella: null };
    // pre.medico (Pacientes de hoy, calendario del médico): filtra los
    // horarios a los de esa persona — es de quien están hablando — y es lo
    // que habilita el sobreturno, que vive en la agenda de un médico concreto.
    // pre.dia: el día que estaba mirando quien abrió el modal.
    // pre.hora: el hueco concreto que clickearon en Pacientes de hoy — llega
    // ya elegido, así lo único que falta es decir quién es el paciente.
    // pre.paciente ({dni, apellido, nombre}): la ficha de Pacientes al
    // reprogramar un turno cancelado — el paciente ya está elegido.
    var pacPre = pre.paciente && pre.paciente.dni ? pre.paciente : null;
    S = { paciente: pacPre, servicio: null, libres: [], sobres: [], calendario: false,
          onCreated: typeof options.onCreated === "function" ? options.onCreated : null,
          medicoPre: pre.medico || "", diaPre: pre.dia || "", horaPre: pre.hora || "", pre: pre };
    S.raiz = S;
    SLOTS_REQUEST += 1;
    montarModal();
    seguirConCatalogo(S, pre);
    var estado = S;
    // pre.documento ({dni, apellido, nombres, sexo, nacimiento}): lo que leyó
    // el lector con el modal todavía cerrado (Pacientes de hoy) — el paciente
    // entra como si se hubiera escaneado ya adentro.
    if (pre.documento && pre.documento.dni) {
      cargarCatalogo().then(function () {
        if (modalSigueActivo(estado)) usarDniLeido(pre.documento);
      }, function () {});
    }
    // the owner left the screen: its window goes for good, a save still in flight included
    return function () { if (S === estado || (S && (S.desde === estado || S.raiz === estado))) quitarModal(true); };
  }

  // «Crear otro turno» (round 5 J4): the same window starts the next booking
  // with the doctor and day it was opened for; the patient and the hour are
  // the new booking's to choose. Same owner, same refresh, same hand-back.
  function otroTurno() {
    var prev = S && S.desde;
    if (!prev || GUARDANDO) return;
    var raiz = S.raiz || prev;
    var base = raiz.pre || {};
    var pre = { medico: base.medico || "", dia: base.dia || "" };
    if (base.servicio_id) pre.servicio_id = base.servicio_id;
    FOCO_HORARIO = false;
    FOTO.acum = null;
    S = { paciente: null, servicio: null, libres: [], sobres: [], calendario: false,
          onCreated: prev.onCreated, medicoPre: pre.medico, diaPre: pre.dia, horaPre: "",
          pre: pre, raiz: raiz };
    SLOTS_REQUEST += 1;
    render();
    seguirConCatalogo(S, pre);
  }

  // The catalog read can fail (Safari: «A network error occurred.»): the open
  // window says so with «Recargar» (render keeps the word while
  // S.catalogoFallo); a window already closed stays quiet.
  // Only the read's own failure is handled here: a bug in what follows it
  // stays an error the panel reports, never «No se pudo cargar».
  function seguirConCatalogo(estado, pre) {
    cargarCatalogo().then(function () {
      if (!modalSigueActivo(estado)) return;
      S.catalogoFallo = false;
      S.catalogoReintento = false;
      if (pre.servicio_id) {
        var uno = SERVICIOS.filter(function (s) { return String(s.id) === String(pre.servicio_id); })[0];
        var permitidos = pre.medico ? serviciosDe(pre.medico) : SERVICIOS;
        if (uno && permitidos.some(function (s) { return String(s.id) === String(uno.id); })) { S.servicio = uno; cargarSlots(); return; }
      }
      if (pre.medico) {
        var suyos = serviciosDe(pre.medico);
        if (suyos.length === 1) { S.servicio = suyos[0]; cargarSlots(); return; }
      }
      render();
    }, function (e) {
      // "redirect": the session module is already leaving the page.
      if (!modalSigueActivo(estado) || (e && e.message === "redirect")) return;
      S.catalogoFallo = true;
      S.catalogoReintento = false;
      S.cargaAnunciar = true;
      S.catalogoPre = pre;
      render();
    });
  }

  // The word stays while the read runs again, «Recargar» off: the window
  // never goes back to an empty step that says nothing.
  function reintentarCatalogo() {
    if (!S || !S.catalogoFallo || S.catalogoReintento) return;
    S.catalogoReintento = true;
    render();
    // the doctor the desk may have removed meanwhile is not brought back
    seguirConCatalogo(S, Object.assign({}, S.catalogoPre, { medico: S.medicoPre }));
  }

  // Los servicios en los que atiende ese médico: el catálogo de servicios no
  // lista profesionales, así que el vínculo se lee del lado del médico
  // (cluster + centro, la misma regla que usa la web para armar la agenda).
  // The doctors who see a service at its center, the inverse of serviciosDe
  // (contraparte técnica, 2026-10-19: «les ahorraría tiempo si le aparecieran el nombre del
  // profesional además del caps y los horarios»).
  // El vínculo médico ↔ servicio NO se recalcula acá (2026-10-23): el servidor
  // lo manda en cada médico como `_servicios_pool` (schedule_policy.belongs —
  // etiqueta de la franja, o cluster + centro, y la especialidad en los
  // clusters comodín), la misma regla con la que ofrece la web, bloquea el
  // calendario y asigna la cola. Sin ese dato no se adivina: ningún servicio.
  function enPool(m, s) {
    return (m._servicios_pool || []).some(function (id) { return String(id) === String(s.id); });
  }

  function medicosDe(s) {
    return (MEDICOS || []).filter(function (m) {
      return m.nombre && !m._borrado && !m.rol && enPool(m, s);
    }).map(function (m) { return nombreMedico(m.nombre); });
  }

  function serviciosDe(nombre) {
    var med = (MEDICOS || []).filter(function (m) {
      return String(m.nombre || "").toLocaleLowerCase("es") === String(nombre).toLocaleLowerCase("es");
    })[0];
    if (!med) return [];
    return SERVICIOS.filter(function (s) { return enPool(med, s); });
  }

export { abrir };
