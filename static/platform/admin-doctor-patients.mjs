/* admin-doctor-patients.js — «Mis pacientes»: el roster LONGITUDINAL de un
   médico (Pinamar Turnos, 2026-08-01). It owns the direct
   /admin/my-patients query state.

   Contrato de API (doctor_patients.py):
     GET /api/admin/doctor-patients[?medico=<id>]
       -> {medico_id, medico, items:[{dni,nombre,nacimiento,ranking,contacto,
           salud:{tipo,items}|null,
           ultima_entrevista:{id,triage,resumen,estado,fecha}|null,
           proximo_turno:{fecha}|null}], medicos?:[{id,nombre}]}
     rol medico: siempre sus propios pacientes, el picker no aparece.
     rol admin/operador: sin ?medico= trae `medicos` (picker) e items vacío.

   A patient list, not a triage queue (product owner, 2026-11-29): the table
   copies «Mis turnos» — same type, same column order (Paciente, DNI, Edad,
   Asistencia … Contacto) — with no triage column, and «Resumen» is one line
   about the patient (their health profile), never the last interview. The
   server already sorted it: whoever comes next first, the rest by name.
*/
const MOUNTS = new WeakMap();

function plano(s) {
  return String(s == null ? "" : s).toLowerCase().normalize("NFD").replace(/[̀-ͯ]/g, "");
}

/* Rows that match what the doctor typed: a number matches the DNI by its
   digits (dots or not), words match the name in any order, accents ignored. */
export function filtrarPacientes(items, q) {
  var texto = plano(q).trim();
  if (!texto) return items || [];
  var digitos = texto.replace(/[^0-9]/g, "");
  var palabras = texto.replace(/[0-9.\s-]+/g, " ").trim().split(/\s+/).filter(Boolean);
  return (items || []).filter(function (p) {
    if (digitos && String(p.dni || "").replace(/[^0-9]/g, "").indexOf(digitos) === -1) return false;
    var nombre = plano(p.nombre);
    return palabras.every(function (w) { return nombre.indexOf(w) !== -1; });
  });
}

function diasEntre(desdeIso, hastaIso) {
  var a = /^(\d{4})-(\d{2})-(\d{2})/.exec(String(desdeIso || ""));
  var b = /^(\d{4})-(\d{2})-(\d{2})/.exec(String(hastaIso || ""));
  if (!a || !b) return null;
  return Math.round((Date.UTC(+b[1], b[2] - 1, +b[3]) - Date.UTC(+a[1], a[2] - 1, +a[3])) / 864e5);
}

/* The list's filters (2026-11-29, «reasonable filters»): each one a question
   a doctor asks of their list, answered from data the row already carries.
     turno      — hoy | semana (the next 7 days) | sin (no appointment ahead)
     asistencia — the band of the attendance ranking (as in Pacientes)
     visita     — mes (an appointment with this doctor in the last 30 days) |
                  lejos (none for 6 months); `ultimo_turno`, not the ranking's
                  last event, which counts every service and cancellations
     entrevista — con | sin (a pre-consult interview on file)
   `hoy` is the installation's day ("2026-11-29"). An empty value is no filter. */
export var FILTROS_PACIENTES = {
  turno: function (p, v, hoy) {
    var f = p.proximo_turno && p.proximo_turno.fecha;
    if (v === "sin") return !f;
    var d = f ? diasEntre(hoy, f) : null;
    if (d == null) return false;
    return v === "hoy" ? d === 0 : v === "semana" ? d >= 0 && d < 7 : true;
  },
  asistencia: function (p, v) {
    return ((p.ranking && p.ranking.banda) || "sin-historial") === v;
  },
  visita: function (p, v, hoy) {
    var d = p.ultimo_turno ? diasEntre(p.ultimo_turno, hoy) : null;
    if (d == null) return false;
    return v === "mes" ? d <= 30 : v === "lejos" ? d > 182 : true;
  },
  entrevista: function (p, v) {
    return v === "con" ? !!p.ultima_entrevista : !p.ultima_entrevista;
  }
};

export function filtrarPorCampos(items, filtros, hoy) {
  var activos = Object.keys(filtros || {}).filter(function (k) { return filtros[k] && FILTROS_PACIENTES[k]; });
  if (!activos.length) return items || [];
  return (items || []).filter(function (p) {
    return activos.every(function (k) { return FILTROS_PACIENTES[k](p, filtros[k], hoy); });
  });
}

/* The one line about a patient: the phrases of `salud` (the first field of
   the health profile that says something) joined by commas. An allergy alone
   would read as a diagnosis («Penicilina»), so `alergia(text)` words it. */
export function lineaDeSalud(salud, alergia) {
  var frases = salud && Array.isArray(salud.items) ? salud.items.filter(Boolean) : [];
  if (!frases.length) return "";
  var texto = frases.join(", ");
  return salud.tipo === "alergias" && alergia ? alergia(texto) : texto;
}

export function mountDoctorPatients(options) {
  "use strict";
  options = options || {};
  var root = options.root || document;
  var prior = MOUNTS.get(root);
  if (prior) prior();
  var disposed = false;
  var epoch = 0;
  function owns(token) { return !disposed && token === epoch; }
  var documentRef = root.ownerDocument || root;
  function host() { return root.id === "sec-mis-pacientes" ? root : root.querySelector("#sec-mis-pacientes"); }
  function importStatic(key) {
    var url = window.SANA_STATIC && window.SANA_STATIC[key];
    return window.sanaImportStatic ? window.sanaImportStatic(key) : (url ? import(url) : Promise.reject(new Error("Missing static module: " + key)));
  }

  var Dates = null;
  var datesUrl = window.SANA_STATIC && window.SANA_STATIC["platform/dates.mjs"];
  var datesReady = datesUrl ? import(datesUrl).then(function (m) { Dates = m; })
    .catch(function () { return null; }) : Promise.resolve(null);
  var Format = null;
  var formatReady = importStatic("platform/format.mjs").then(function (m) { Format = m; });
  var prefsReady = importStatic("platform/admin-preferences.mjs").then(function (m) {
    return m.load();
  });
  var sessionReady = importStatic("platform/admin-session.mjs");
  var Table = null;
  var tableReady = importStatic("platform/admin-table.mjs").then(function (m) { Table = m; return m; });
  // The shared progressive-disclosure rule (empty / no-match / data).
  var Filters = null;
  var filtersReady = importStatic("platform/admin-filter-controls.mjs").then(function (m) { Filters = m; return m; });
  // The attendance signal: the three bars of «Pacientes de hoy» and the one
  // explanation they open (attendance-forecast.mjs). Without the module the
  // cell is empty — the roster still loads.
  var Forecast = null, forecastOff = null;
  var forecastReady = importStatic("platform/attendance-forecast.mjs").then(function (m) { Forecast = m; })
    .catch(function () { return null; });

  var $ = function (s, r) { return (r || root).querySelector(s); };
  var $$ = function (s, r) { return Array.prototype.slice.call((r || root).querySelectorAll(s)); };
  var esc = function (s) {
    return String(s == null ? "" : s).replace(/[&<>"']/g, function (c) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c];
    });
  };

  var I18n = null;
    var i18nReady = importStatic("platform/i18n.mjs").then(function (m) { I18n = m; return m; });
    function T(key, vars, fallback) {
    return I18n ? I18n.t(key, vars, fallback) : (fallback || key);
  }

  // Ídem admin-patients.js: la única implementación del DNI con puntos es
  // format.mjs (Format.dni) — cargada antes que este módulo en todas las
  // páginas que lo pintan.
  var fmtDni = function (dni) { return Format.dni(dni); };

  function fmt() {
    return Format;
  }

  function nombre(v) {
    var raw = String(v == null ? "" : v).trim();
    return Format.nombre(raw);
  }

  // How often this person comes (patient_ranking.py): the three rising bars
  // of «Pacientes de hoy» in a narrow column — a button that opens the
  // explanation with this patient's line. The phone card has no header, so
  // it says the level in words next to the bars. Someone with no scored
  // visit yet has an empty cell.
  function asistenciaHtml(p) {
    var r = p.ranking;
    if (!Forecast || !Forecast.level(r)) return "";
    return '<span class="dp-asis">' + Forecast.cellHtml(r, T) + Forecast.cardWordHtml(r, T) + "</span>";
  }

  function edadDe(p) {
    return p.nacimiento ? Format.edadTexto(p.nacimiento) : "";
  }

  function saludDe(p) {
    return lineaDeSalud(p.salud, function (x) {
      // A profile written from an interview often says the word itself
      // («alergia a la penicilina»): never «Alergia a alergia a…».
      if (/^\s*(al[eé]rgi|allerg)/i.test(String(x))) return String(x);
      return T("admin.queue.doctor_patients.alergia_a", { x: x }, "Alergia a {x}");
    });
  }

  // The two dates in short words (the product owner, 2026-11-29): the last
  // interview says how long ago at any distance («35 min ago», «a week ago»,
  // «last year» — a difference of instants, the same on every clock), the
  // next appointment its short day and hour («Tomorrow, 08:20», no weekday
  // after «Tomorrow»). The server writes the appointment in the
  // installation's timezone and it is read off that text (cortaServidor),
  // never re-converted to the browser's (a UTC computer read 12:00 for 09:00).
  function fechaEntrevista(iso) {
    return iso && Dates ? Dates.antiguedad(iso) : "";
  }

  function fechaTurno(iso) {
    if (!iso) return "";
    return (Dates && Dates.cortaServidor(iso)) || String(iso).slice(0, 16).replace("T", " ");
  }

  function hoyIso() {
    return Dates && Dates.hoyIsoInstalacion ? Dates.hoyIsoInstalacion() : new Date().toISOString().slice(0, 10);
  }

  var STATE = { medicoId: null, medico: null, entrevistaActiva: false, items: [], medicos: null, rol: null, q: "", f: {} };

  function api(path, token) {
    return fetch(path, { credentials: "same-origin" }).then(function (res) {
      if (!owns(token)) throw new Error("stale");
      var boundary = (res.status === 401 || res.status === 403)
        ? sessionReady.then(function (mod) { return owns(token) ? mod.confirmar(res, undefined, function () { return owns(token); }) : false; })
        : Promise.resolve(false);
      return boundary.then(function (transitioned) {
        // Sólo un 401 que whoami confirma (o el 403 de 2FA) se lleva la
        // pantalla a otra página; uno sin confirmar (Basic Auth del sitio, un
        // proxy) termina en «No se pudo cargar. Reintentar», no en «Cargando…».
        if (transitioned) throw new Error("redirect");
        if (res.status === 401) throw new Error("401");
        return res.json().catch(function () { return {}; }).then(function (j) {
          if (!owns(token)) throw new Error("stale");
          // Un 200 con cuerpo que no es JSON, o sin la lista `items` que el
          // contrato de build_payload SIEMPRE manda (vacía incluida), no es
          // "todavía no hay pacientes": es una respuesta rota. Sin este corte
          // se pintaba como roster vacío exitoso — el catch de arriba volvía
          // un JSON roto en {} y caía justo en ese estado. Sólo se exige en
          // res.ok: los cuerpos de error nunca prometieron esta forma.
          if (res.ok && (!j || typeof j !== "object" || Array.isArray(j) || !Array.isArray(j.items))) throw new Error("malformed");
          return { ok: res.ok, status: res.status, j: j };
        });
      });
    });
  }

  function fetchRoster(medicoId, token) {
    var qs = medicoId ? "?medico=" + encodeURIComponent(medicoId) : "";
    return api("/api/admin/doctor-patients" + qs, token);
  }

  function selectedDoctorFromUrl() {
    if (STATE.rol === "medico") return null;
    return new URLSearchParams(window.location.search).get("doctor") || null;
  }

  function setDirectDoctorUrl(id) {
    var url = new URL(window.location.href);
    if (id) url.searchParams.set("doctor", id);
    else url.searchParams.delete("doctor");
    window.history.pushState({}, "", url.pathname + url.search);
  }

  function stripDoctorUrlForMedico() {
    if (STATE.rol !== "medico" || !window.location.search) return;
    window.history.replaceState({}, "", window.location.pathname);
  }

  // ---- tabla (SanaTable — mismo motor de anchos que las demás) -----------

  // The columns and their order are those of «Mis turnos» (product owner,
  // 2026-11-29): Paciente, DNI, Edad, Asistencia … Contacto, the same
  // labels (attendance is the bars of «Pacientes de hoy», 44 px), and the empty filler at the end that takes the spare
  // width so the columns stay together. There is no triage column: this is a
  // list of patients, not a queue.
  // «Resumen» is one line about the patient — the health profile — so it is a
  // column for every doctor; a list where nobody has one hides it (the engine
  // drops a column whose cells are all empty). It is cut by CSS and the whole
  // text shows in the engine's bubble on hover or tap.
  // «Última entrevista» only exists when the doctor of the list has the
  // pre-consult interview on (2026-10-27).
  // Las dos fechas nunca se cortan (ui-expert 16.11: a 1440 «Próximo turno»
  // quedaba «Mañana, martes 1…», sin día ni hora): sin `max`, se miden en una
  // línea y, si falta lugar, ceden bajando de línea (`envuelve`,
  // admin-direct.css), no con elipsis.
  function cols(entrevistaActiva) {
    var lista = [
      { key: "paciente", label: T("admin.queue.doctor_patients.col_paciente", null, "Paciente"), min: 200, max: 340, always: true, card: "title" },
      { key: "dni", label: T("admin.queue.my_appointments.col_dni", null, "DNI"), min: 92, "default": false },
      { key: "edad", label: T("admin.queue.my_appointments.col_age", null, "Edad"), min: 54, numeric: true, "default": true, card: "hide" },
      { key: "asistencia", label: T("admin.queue.my_appointments.col_attendance", null, "Asistencia"), min: 44, max: 44, barras: true, repite: true, "default": true },
      { key: "resumen", label: T("admin.queue.doctor_patients.col_resumen", null, "Resumen"), min: 240, max: 420, flex: 2, clip: true, "default": true, card: "line" }
    ];
    lista.push({ key: "turno", label: T("admin.queue.doctor_patients.col_turno", null, "Próximo turno"), min: 150, flex: 1, envuelve: true, "default": true, card: "label" });
    if (entrevistaActiva) {
      lista.push({ key: "entrevista", label: T("admin.queue.doctor_patients.col_entrevista", null, "Última entrevista"), min: 130, flex: 1, envuelve: true, "default": true, card: "label" });
    }
    lista.push({ key: "contacto", label: T("admin.queue.doctor_patients.col_contacto", null, "Contacto"), min: 136, max: 340, flex: 1, "default": true, card: "break" });
    lista.push({ key: "relleno", label: "", min: 0, always: true, relleno: true, card: "hide" });
    return lista;
  }

  // El elegidor del admin cambia de médico sin recargar la pantalla: el
  // engranaje se arma de nuevo cuando cambia si el médico tiene entrevista.
  var COLPICK = null;
  var COLPICK_ENTREVISTA = null;
  function colPick() {
    var activa = !!STATE.entrevistaActiva;
    if (COLPICK && COLPICK_ENTREVISTA !== activa) {
      COLPICK.dispose();
      COLPICK = null;
    }
    if (!COLPICK && Table) {
      COLPICK_ENTREVISTA = activa;
      // A new key with each change of the default set: a list saved on the
      // older screen would keep its choice (-2 showed DNI; since 2026-11-29
      // the DNI is off by default and stays in the gear).
      COLPICK = Table.columnas({ clave: "mis-pacientes-3", cols: cols(activa), onChange: render });
    }
    return COLPICK;
  }
  function colsActivas() {
    var p = colPick();
    return p ? p.activas() : cols(!!STATE.entrevistaActiva);
  }

  // Se mide con la tabla a su ancho natural (`dp-measuring`, como Pacientes y
  // Mis turnos): medida a 100 % el navegador repartía el sobrante entre las
  // columnas y «Próximo turno» salía con lo que le tocaba, no con lo que pide
  // «Miércoles 2 de diciembre, 14:20». The spare width is not shared out
  // (`fill: false`): it stays in the filler at the end, as in «Mis turnos».
  // When not even the minimums fit, DNI goes first, then the attendance bars,
  // the last interview (the doctor's way into the consult stays as long as
  // it can), age and the next appointment — the patient, the line
  // about them and how to reach them always stay. Under 760 px of list there
  // is no table to fit: it is the panel's card (tbl-cards).
  var DROP = ["dni", "asistencia", "entrevista", "edad", "turno"];
  var ANCHOS = null;
  function anchos() {
    if (!ANCHOS && Table) {
      ANCHOS = Table.crear({
        clave: "mis-pacientes",
        selector: "#dp-table table",
        tablas: function () { return host() ? host().querySelectorAll("#dp-table table") : []; },
        cols: colsActivas,
        medirClase: "dp-measuring",
        drop: DROP,
        fill: false,
        dropClase: function (k) { return "dp-hide-" + k; }
      });
    }
    return ANCHOS;
  }

  var CELDA = {
    // A patient we only know by document has no name to show: the cell says
    // so quietly and the document stays in its own column, never in the
    // name's place (2026-11-29: a row that read «41.234.567» twice).
    paciente: function (p) {
      var nombrePaciente = nombre(p.nombre || "");
      if (!nombrePaciente) return '<span class="dp-pac-nombre dp-sin-nombre">' + esc(T("admin.queue.doctor_patients.sin_nombre", null, "Sin nombre")) + "</span>";
      return '<span class="dp-pac-nombre">' + esc(nombrePaciente) + "</span>";
    },
    dni: function (p) {
      return p.dni ? (Format.dniHtml(p.dni) || esc(fmtDni(p.dni))) : "";
    },
    edad: function (p) { return esc(edadDe(p)); },
    asistencia: asistenciaHtml,
    contacto: function (p) {
      return p.contacto ? fmt().contactoQuienHtml(p) : "";
    },
    entrevista: function (p) {
      var iv = p.ultima_entrevista;
      var href = iv ? "/admin/consult?interview=" + encodeURIComponent(iv.id) : "";
      return iv
        ? '<a href="' + href + '" class="dp-iv-link">' + esc(fechaEntrevista(iv.fecha) || T("admin.queue.doctor_patients.ver", null, "Ver")) + "</a>"
        : "";
    },
    resumen: function (p) { return esc(saludDe(p)); },
    turno: function (p) {
      return p.proximo_turno ? esc(fechaTurno(p.proximo_turno.fecha)) : "";
    }
  };

  function filaHtml(p, activas) {
    return '<tr class="cnt-tr" data-export-dni="' + esc(String(p.dni || "").replace(/\D/g, "")) + '">' + activas.map(function (c) {
      if (c.relleno) return '<td data-col="relleno"></td>';
      var html = CELDA[c.key] ? CELDA[c.key](p) : "";
      // On the phone card, and when the age column gave way, the age goes
      // next to the name («Sofía Herrera, 73»), as in «Mis turnos».
      // Only while Edad is a chosen column: switched off in the gear, it is off here too.
      if (c.key === "paciente" && activas.some(function (a) { return a.key === "edad"; })) {
        var edad = esc(edadDe(p));
        if (edad) html += '<span class="dp-edad-junto" data-export-omit>, ' + edad + "</span>";
      }
      return Filters.cellHtml(c, html);
    }).join("") + "</tr>";
  }

  // The rows of the screen come from the panel's one Toolbar
  // (Filters.toolbarHtml): the doctor picker (when there is one) in a row of
  // its own, then the list's row — search, filters, and the column gear with
  // «Descargar» at the right end, as in Pacientes.
  function pickerHtml(conEngranaje) {
    var picker = "";
    if (STATE.rol !== "medico" && STATE.medicos) {
      // It chooses what the screen shows, it is not a filter (.adm-picker):
      // the phone never folds it behind the funnel.
      picker = Filters.toolbarHtml({
        name: "dp-picker",
        filters: Filters.select({
          className: "adm-sel adm-picker",
          label: T("admin.queue.doctor_patients.medico_label", null, "Médico"),
          value: STATE.medicoId || "",
          attrs: { id: "dp-medico" },
          options: [{ value: "", label: T("admin.queue.doctor_patients.elegir_medico", null, "Elegí un médico…") }]
            .concat(STATE.medicos.map(function (m) { return { value: m.id, label: nombre(m.nombre) }; }))
        })
      });
    }
    if (!conEngranaje) return picker;
    var p = colPick();
    var tools = p ? p.gearHtml() : "";
    // The file says whose patients they are when someone else picked the doctor.
    var elegido = STATE.rol !== "medico" && STATE.medicos ? STATE.medicos.filter(function (m) { return m.id === STATE.medicoId; })[0] : null;
    if (Table && Table.exportHtml) tools += Table.exportHtml({ scope: "#dp-table", titlePart: elegido ? nombre(elegido.nombre) : "" });
    // Same control, same words as Pacientes (usability study 2026-10-15:
    // two doctors looked for a place to type a DNI and found none). On a
    // phone the selects fold behind the funnel next to the search
    // (admin-control-fit).
    return picker + Filters.toolbarHtml({
      name: "dp-toolbar",
      search: { id: "dp-q", placeholder: T("admin.queue.patients.search_placeholder", null, "DNI o nombre"), value: STATE.q },
      filters: filtrosHtml(),
      tools: tools
    });
  }

  // The filter selects: native, the default option IS the label (as in
  // Pacientes); each one drawn by the shared builder and offered by the
  // shared rule (filtrosOfrecidos below).
  function opcionesFiltro() {
    var lista = [
      { key: "turno", label: T("admin.queue.doctor_patients.col_turno", null, "Próximo turno"), options: [
        { value: "hoy", label: T("admin.queue.doctor_patients.f_turno_hoy", null, "Hoy") },
        { value: "semana", label: T("admin.queue.doctor_patients.f_turno_semana", null, "En los próximos 7 días") },
        { value: "sin", label: T("admin.queue.doctor_patients.f_turno_sin", null, "Sin turno") }
      ] },
      // The bands are the bars' own (attendance-forecast.mjs bandOptions);
      // without that module there are no bars to filter by.
      { key: "asistencia", label: T("admin.queue.my_appointments.col_attendance", null, "Asistencia"), options: Forecast ? Forecast.bandOptions(T) : [] },
      { key: "visita", label: T("admin.queue.doctor_patients.f_visita", null, "Último turno"), options: [
        { value: "mes", label: T("admin.queue.doctor_patients.f_visita_mes", null, "En el último mes") },
        { value: "lejos", label: T("admin.queue.doctor_patients.f_visita_lejos", null, "Hace más de 6 meses") }
      ] }
    ];
    if (STATE.entrevistaActiva) {
      lista.push({ key: "entrevista", label: T("admin.queue.doctor_patients.col_entrevista", null, "Última entrevista"), options: [
        { value: "con", label: T("admin.queue.doctor_patients.f_entrevista_con", null, "Con entrevista") },
        { value: "sin", label: T("admin.queue.doctor_patients.f_entrevista_sin", null, "Sin entrevista") }
      ] });
    }
    return lista;
  }

  // A filter is offered when the list is long enough to filter and at least
  // two of its options would each keep someone (one doctor whose patients all
  // come tomorrow has no «Próximo turno» to choose) — the shared rule
  // (Filters.offerFilter). One not offered is not drawn at all: a hidden
  // select would still give the phone a funnel that opens nothing. The list
  // does not change between renders, so neither does the set.
  function filtrosOfrecidos() {
    var hoy = hoyIso();
    return opcionesFiltro().filter(function (f) {
      var cuenta = f.options.filter(function (o) {
        return STATE.items.some(function (p) { return FILTROS_PACIENTES[f.key](p, o.value, hoy); });
      }).length;
      return Filters.offerFilter(cuenta, !!STATE.f[f.key], STATE.items.length);
    });
  }

  function filtrosHtml() {
    if (!Filters) return "";
    return filtrosOfrecidos().map(function (f) {
      return Filters.select({
        className: "adm-sel dp-f" + (STATE.f[f.key] ? " on" : ""),
        label: f.label,
        value: STATE.f[f.key] || "",
        attrs: { "data-filtro": f.key },
        options: [{ value: "", label: f.label }].concat(f.options)
      });
    }).join("");
  }

  // Only the filters this screen offers apply (interviews off: no
  // «Última entrevista», whatever STATE.f still holds).
  function filtrosVigentes() {
    var out = {};
    opcionesFiltro().forEach(function (f) { if (STATE.f[f.key]) out[f.key] = STATE.f[f.key]; });
    return out;
  }

  function visiblesDe() {
    return filtrarPacientes(filtrarPorCampos(STATE.items, filtrosVigentes(), hoyIso()), STATE.q);
  }

  function hayFiltros() {
    return Object.keys(STATE.f).some(function (k) { return !!STATE.f[k]; });
  }

  // Lo que va dentro de #dp-table: la tabla, o — si la búsqueda dejó a todos
  // afuera — el estado compartido «ningún resultado» con su botón para
  // limpiarla, sin un encabezado de tabla vacío arriba.
  function resultadosHtml(activas) {
    var visibles = visiblesDe();
    if (!visibles.length) {
      return Filters.noMatchHtml({
        title: String(STATE.q || "").trim()
          ? T("admin.queue.doctor_patients.sin_resultados", { q: STATE.q }, "Ningún paciente coincide con «{q}».")
          : T("admin.queue.doctor_patients.sin_resultados_filtros", null, "Ningún paciente coincide con los filtros."),
        clearLabel: T("admin.shell.list.clear_filters", null, "Limpiar filtros")
      });
    }
    // Each <col> carries its key: a column that gives way (DROP) hides with
    // its <col>, so the cells to its right do not slide into a 0-wide column.
    var colgroup = activas.map(function (c) { return '<col data-col="' + esc(c.key) + '">'; }).join("");
    // The header cells come from the panel's one table head
    // (Filters.headHtml); the server already ordered the list, so no column
    // sorts.
    var thead = Filters.headHtml(activas.map(function (c) {
      if (c.relleno) return { key: c.key, attrs: { "aria-hidden": "true" } };
      // The bars column is 44 px: its header is the glyph itself, named for
      // a reader (the same header as «Pacientes de hoy»). The name is an
      // attribute, not hidden text: the widths engine measures a header's
      // text and would hold the column at the word's 75 px.
      if (c.barras) {
        return { key: c.key, label: c.label, html: Forecast ? Forecast.headerHtml() : null,
          attrs: { "aria-label": c.label, title: c.label, "data-export": c.label } };
      }
      return { key: c.key, label: c.label, numeric: c.numeric };
    }), null, { sortable: false });
    return '<table class="cnt-table tbl-cards"><colgroup>' + colgroup + "</colgroup><thead><tr>" + thead + "</tr></thead><tbody>"
      + visibles.map(function (p) { return filaHtml(p, activas); }).join("") + "</tbody></table>";
  }

  function hayResultados() {
    return visiblesDe().length > 0;
  }

  function marcarResultados(sec) {
    var hay = hayResultados();
    Filters.applyDisclosure(sec, hay ? "data" : "no-match");
    var a = hay ? anchos() : null;
    if (a) a.programarFit();
  }

  function pintarResultados(sec) {
    var cont = $("#dp-table", sec);
    if (!cont) return;
    // An explanation left open belongs to a row that is about to go.
    if (Forecast && forecastOff) { forecastOff(); forecastOff = Forecast.bind(documentRef, T); }
    cont.innerHTML = resultadosHtml(colsActivas());
    marcarResultados(sec);
  }

  function wireSearch(sec) {
    var input = $("#dp-q", sec);
    if (!input) return;
    input.addEventListener("input", function () {
      if (disposed || sec !== host()) return;
      STATE.q = input.value;
      pintarResultados(sec);
    });
    $$("select[data-filtro]", sec).forEach(function (el) {
      el.addEventListener("change", function () {
        if (disposed || sec !== host()) return;
        STATE.f[el.getAttribute("data-filtro")] = el.value;
        if (el.classList) el.classList.toggle("on", !!el.value);
        pintarResultados(sec);
      });
    });
    var cont = $("#dp-table", sec);
    if (cont) cont.addEventListener("click", function (e) {
      if (disposed || sec !== host()) return;
      if (!(e.target && e.target.closest && e.target.closest("[data-clear-filters]"))) return;
      STATE.q = "";
      input.value = "";
      if (hayFiltros()) {
        STATE.f = {};
        $$("select[data-filtro]", sec).forEach(function (el) {
          el.value = "";
          if (el.classList) el.classList.remove("on");
        });
      }
      pintarResultados(sec);
      if (input.focus) input.focus();
    });
  }

  function render() {
    if (disposed) return;
    var sec = host();
    if (!sec) return;
    var body = pickerHtml(false);
    // The doctor picker (non-doctor roles) is a required choice, not a data
    // tool: the states before a roster exists leave the screen unmarked, so
    // no "empty" rule of the shell can take it away — this render already
    // shows no search, gear or table there.
    if (sec.removeAttribute) sec.removeAttribute("data-disclosure");
    if (STATE.rol !== "medico" && !STATE.medicoId) {
      body += window.sanaEmptyState({ title: T("admin.queue.doctor_patients.elegir_medico_empty", null, "Elegí un médico para ver sus pacientes.") });
      sec.innerHTML = body;
      wirePicker(sec);
      return;
    }
    if (!STATE.items.length) {
      body += Filters.emptyStateHtml({ title: T("admin.queue.doctor_patients.sin_pacientes", null, "Todavía no hay pacientes referidos a este médico.") });
      sec.innerHTML = body;
      if (!$("#dp-medico", sec)) Filters.applyDisclosure(sec, "empty");
      wirePicker(sec);
      return;
    }
    body = pickerHtml(true) + '<div class="cnt-table-wrap" id="dp-table">' + resultadosHtml(colsActivas()) + "</div>";
    sec.innerHTML = body;
    marcarResultados(sec);
    wirePicker(sec);
    wireSearch(sec);
  }

  function wirePicker(sec) {
    var sel = $("#dp-medico", sec);
    if (!sel) return;
    sel.addEventListener("change", function () {
      if (disposed || sec !== host()) return;
      var id = sel.value || null;
      STATE.f = {};
      setDirectDoctorUrl(id);
      cargar(id);
    });
  }

  function cargar(medicoIdDesdeHash) {
    if (disposed) return;
    var token = ++epoch;
    var sec = host();
    if (!sec) return;
    sec.innerHTML = window.sanaEmptyState({ kind: "loading", title: T("admin.queue.common.loading", null, "Cargando…") });
    return fetchRoster(STATE.rol === "medico" ? null : medicoIdDesdeHash, token).then(function (res) {
      if (!owns(token)) return;
      if (!res.ok) throw new Error(String(res.status));
      // Another doctor's list (Back, a link) starts with no filter: a value
      // chosen for the previous list would empty this one with no select
      // on screen to explain it.
      if ((res.j.medico_id || null) !== STATE.medicoId) STATE.f = {};
      STATE.medicoId = res.j.medico_id || null;
      STATE.medico = res.j.medico || null;
      STATE.entrevistaActiva = !!res.j.entrevista_activa;
      STATE.items = res.j.items || [];
      if (res.j.medicos) STATE.medicos = res.j.medicos;
      render();
    }).catch(function (e) {
      if (!owns(token) || String(e.message) === "redirect" || String(e.message) === "stale") return;
      sec.innerHTML = String(e.message) === "403"
        ? window.sanaEmptyState({ title: T("admin.queue.common.no_permission", null, "No tenés permiso para ver esta sección.") })
        : loadErrorLine();
      var retry = sec.querySelector("[data-retry]");
      if (retry) retry.addEventListener("click", function () { cargar(selectedDoctorFromUrl()); }, { once: true });
    });
  }

  // ---- CSS propio (patrón admin-preparations.js: inyectado una vez) ------

  var cssTag = null;
  function inyectarCss() {
    if (cssTag) return;
    var css = ".dp-iv-link{display:block;}"
      // The age sits next to the name only where its own column is not shown:
      // the phone card, and the wide table once the column gave way.
      + ".dp-edad-junto{display:none;}"
      + "#sec-mis-pacientes .dp-hide-edad .dp-edad-junto{display:inline;}"
      + ".dp-sin-nombre{font-weight:400;color:var(--hint-ink);}"
      // The bars alone in the wide table (44 px, as in «Pacientes de hoy»);
      // the phone card adds the level in words (Forecast.cardWordHtml, the
      // shared card-only part).
      + ".dp-asis{display:inline-flex;align-items:center;}"
      + "@container tbl-wide (min-width:0){#sec-mis-pacientes .cnt-table :is(th,td)[data-col='asistencia']{padding-left:4px;padding-right:4px;text-overflow:clip;}}"
      + "#sec-mis-pacientes .cnt-table td[data-col='asistencia'] .forecast-bars-btn{min-height:24px;vertical-align:middle;}"
      // The phone card is the panel's one (tbl-cards and the columns' card
      // roles). What stays here is this list's own: the age rides next to the
      // name, the bars say their level in words, the section runs edge to
      // edge so its rows keep the page gutter, and the first contact icon's
      // glyph stands on the card's edge (its tap box is 32 px, 44 px on a
      // phone or touch screen, format.mjs).
      + "@container tbl-card (min-width:0){#sec-mis-pacientes .cnt-table .dp-edad-junto{display:inline;}"
      // The cell must not clip the part of the tap box that steps back past
      // it (the width engine's td{overflow:hidden}), so the box stays whole.
      + "#sec-mis-pacientes .cnt-table td[data-col='contacto']{overflow:visible;}"
      // the card role's label (a floated ::before 132 px to the left) covers the box's left edge
      + "#sec-mis-pacientes .cnt-table td[data-col='contacto']::before{pointer-events:none;}"
      + "#sec-mis-pacientes .cnt-table td[data-col='contacto']>.cnt-ico-link{position:relative;z-index:1;}"
      // the card row clips 4 px past its edge (and hit-testing stops there);
      // the tap box steps back 12 px, so this list's rows do not clip
      + "#sec-mis-pacientes .cnt-table.tbl-cards tr{overflow:visible;}"
      + "#sec-mis-pacientes .cnt-table td[data-col='contacto']>.cnt-ico-link:first-child{margin-left:-6px;}"
      + "@media(max-width:640px),(pointer:coarse){#sec-mis-pacientes .cnt-table td[data-col='contacto']>.cnt-ico-link:first-child{margin-left:-12px;}}}"
      // The content wrap drops its side padding at 720 px (admin-direct.css):
      // only from there down does the section bring the gutter back itself.
      + "@media(max-width:720px){#sec-mis-pacientes .cnt-toolbar{margin-left:var(--adm-gutter);margin-right:var(--adm-gutter);}"
      + "#sec-mis-pacientes .cnt-table.tbl-cards{--card-inset:var(--adm-gutter);}}";
    cssTag = documentRef.createElement("style");
    cssTag.textContent = css;
    documentRef.head.appendChild(cssTag);
  }

  // ---- routing propio (mismo patrón que admin-my-appointments.js) --------

  function route() {
    inyectarCss();
    if (Forecast && !forecastOff) forecastOff = Forecast.bind(documentRef, T);
    var el = host();
    if (el) el.style.display = "";
    STATE.rol = options.role || null;
    stripDoctorUrlForMedico();
    return cargar(selectedDoctorFromUrl());
  }
  function directDependencies() { return Promise.all([i18nReady, prefsReady, datesReady, formatReady, tableReady, sessionReady, filtersReady, forecastReady]); }
  function bootDirectScreen() {
    return directDependencies().then(function () { return disposed ? undefined : route(); });
  }
  function onPopstate() { if (!disposed) bootDirectScreen().catch(showLoadError); }
  // The panel's one «could not load» line (admin-shell.js); the caller wires [data-retry].
  function loadErrorLine() {
    return window.sanaLoadRetry(T("admin.content.common.load_error", null, "No se pudo cargar."),
      T("admin.content.common.reload", null, "Recargar"), { "data-retry": "1" });
  }
  function showLoadError() {
    if (disposed) return;
    var sec = host();
    if (sec) {
      sec.innerHTML = loadErrorLine();
      var retry = sec.querySelector("[data-retry]");
      if (retry) retry.addEventListener("click", function () { bootDirectScreen().catch(showLoadError); }, { once: true });
    }
  }
  window.addEventListener("popstate", onPopstate);
  var dispose = function () {
    if (disposed) return;
    disposed = true;
    epoch++;
    window.removeEventListener("popstate", onPopstate);
    if (ANCHOS) ANCHOS.dispose();
    if (COLPICK) COLPICK.dispose();
    if (forecastOff) { forecastOff(); forecastOff = null; }
    if (cssTag && cssTag.remove) cssTag.remove();
    cssTag = null;
    if (MOUNTS.get(root) === dispose) MOUNTS.delete(root);
  };
  // The page's load deadline ends when the dependencies are in; the first
  // read after that is the screen's own waiting and failure state.
  dispose.loaded = directDependencies().then(function () { return true; }, function () { return false; });
  dispose.ready = bootDirectScreen().catch(function (error) { showLoadError(); throw error; });
  MOUNTS.set(root, dispose);
  return dispose;
}
