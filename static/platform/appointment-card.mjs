/* appointment-card.mjs — THE card of a patient's appointment.

   One render function, `create(env).cardHtml(it, opts)`, for every place a
   patient is shown an appointment of theirs: «Mis turnos» (Hoy, Próximos,
   Esperan confirmación, Anteriores), a dependent's turno included, the
   booking wizard's Confirmá (the turno about to be asked for, state
   `draft`) and its receipt, and an animal's turno in «Mis animales». What
   differs between those places is DATA and a few options, never markup:
   the card's state (`state(it)`: today / upcoming / pending / previous,
   or the host's `draft`) decides which lines and actions are present, and
   a class on the root (`req-st-<state>`, plus `req-rich` or `req-muted`)
   decides its weight. What belongs to one surface only (Confirmá's choice
   of who attends, the receipt's patient row, an animal's «what to bring»)
   stays beside the card, in the host.

   Before 2026-11-29 the account drew three markups (a rich card, a muted one,
   and the muted one again for a turno of today whose hour had passed), so
   today's visit could show less than next week's: no address, no room, no
   way to get there. `tests/appointment-card.test.mjs` holds the ratchet: no
   other file builds an appointment card.

   `env` is read at call time (the host loads its helpers lazily):
     T(key, vars, fallback), esc(text)
     dates()       -> platform/dates.mjs or null
     prep()        -> platform/prep.mjs or null
     dependents()  -> platform/dependents.mjs or null
     serviceName(it, fallback) -> the service's name for the row
     center(it)    -> { name, address } of the row's center, or {}
   The row is the server's `PatientRequest` (booking_requests._public_row). */

function defaultEsc(s) {
  return String(s == null ? "" : s).replace(/[&<>"]/g, function (c) {
    return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c];
  });
}

// Icons8 SF Regular files from static/icons/, painted with currentColor
// through a mask: the tone comes from the text next to it.
export function ico(file, px) {
  return '<span class="mt-ico" aria-hidden="true" style="width:' + px + 'px;height:' + px +
    'px;-webkit-mask-image:url(/static/icons/' + file + ');mask-image:url(/static/icons/' + file + ');"></span>';
}

// The card's own stylesheet (buttons included: the card's actions and the
// host's confirm question are the same buttons). The host wraps the cards in
// `.mt-wrap`: the phone layout is a container query on it, because the card
// lives both full-width and beside the account's menu.
export const css =
  ".mt-wrap{container-type:inline-size;container-name:mt;}" +
  // The look of both buttons is the one patient pair of human-rounds.css.
  ".req-btn{display:inline-flex;align-items:center;gap:7px;font-size:var(--fs-body);padding:9px 15px;white-space:nowrap;min-height:44px;}" +
  ".req-btn svg{flex-shrink:0;}" +
  ".mt-ico{display:inline-block;flex-shrink:0;background:currentColor;-webkit-mask-position:center;mask-position:center;" +
    "-webkit-mask-size:contain;mask-size:contain;-webkit-mask-repeat:no-repeat;mask-repeat:no-repeat;}" +
  // The one filled button: the clinical conversation.
  // Cancel is a real action in dark ink; red only on hover.
  ".req-btn-danger{color:var(--btn2-fg,var(--text));border-color:var(--border-strong);}" +
  ".req-btn-danger:hover{background:var(--danger-soft);border-color:var(--danger);color:var(--danger);}" +
  ".req-btn-danger-fill{background:var(--danger);border-color:var(--danger);color:#fff;font-weight:700;}" +
  ".req-btn-danger-fill:hover{background:var(--danger);background-image:var(--hover-fill);border-color:var(--danger);color:#fff;}" +
  // The card
  ".req{background:var(--panel);border:1px solid var(--border);border-radius:16px;padding:24px 26px;" +
    "box-shadow:0 12px 40px -34px rgba(14,26,18,.5);}" +
  ".pt-top{display:grid;grid-template-columns:minmax(0,1fr) auto;gap:20px;align-items:start;}" +
  ".pt-lead{display:flex;gap:16px;align-items:flex-start;min-width:0;flex:1;}" +
  ".pt-txt{min-width:0;}" +
  ".pt-av{width:64px;height:64px;aspect-ratio:1/1;border-radius:50%;object-fit:cover;flex-shrink:0;background:var(--border-soft);}" +
  ".pt-av-sprite{display:block;background-repeat:no-repeat;background-size:cover;background-position:center;}" +
  ".pt-av-init{width:64px;height:64px;border-radius:50%;flex-shrink:0;display:flex;align-items:center;" +
    "justify-content:center;font:650 var(--fs-title) var(--font);}" +
  ".pt-ico{width:64px;height:64px;border-radius:50%;display:flex;align-items:center;justify-content:center;flex-shrink:0;}" +
  ".req-icon-pend{background:var(--warn-soft);color:#b67a1e;}" +
  ".req-icon-off{background:#eff1ef;color:var(--hint-ink);}" +
  ".req-icon-ok{background:var(--accent-soft);color:var(--accent-hover);}" +
  ".pt-title{display:block;font-size:var(--fs-block);font-weight:700;color:var(--text);letter-spacing:-.02em;" +
    "line-height:1.12;hyphens:auto;overflow-wrap:break-word;}" +
  ".pt-medico{font-size:var(--fs-body);margin-top:7px;}" +
  // Who the turno is for, right under the service: the datum that tells a
  // caregiver's own turno from her mother's.
  ".pt-para{font-size:var(--fs-body);font-weight:600;color:var(--text);margin-top:6px;line-height:1.4;overflow-wrap:break-word;}" +
  ".pt-estado{font-weight:600;}" +
  ".pt-medico a{color:var(--text);font-weight:400;text-decoration:none;}" +
  ".pt-medico a:hover{color:var(--hover-link);}" +
  // Center and address on the same line.
  ".pt-lugar{display:flex;align-items:center;gap:4px 14px;flex-wrap:wrap;margin-top:5px;}" +
  ".pt-centro{display:inline-flex;align-items:center;min-height:24px;font-size:var(--fs-body);font-weight:400;color:var(--accent);text-decoration:none;}" +
  ".pt-centro:hover{color:var(--accent-hover);}" +
  // In the wizard the names are not links: the center reads as text.
  ".pt-centro-plain,.pt-centro-plain:hover{color:var(--text);}" +
  ".pt-orden{font-size:var(--fs-body);margin-top:5px;}" +
  ".req-addr{display:inline-flex;align-items:center;gap:6px;font-size:var(--fs-body);font-weight:400;color:var(--text);min-height:24px;}" +
  ".pt-when{min-width:0;text-align:right;}" +
  // Date over «Al calendario», not beside it.
  ".pt-when-row{display:flex;flex-direction:column;align-items:flex-end;gap:6px;}" +
  ".pt-cuando{font-size:var(--fs-body);font-weight:700;color:var(--text);letter-spacing:-.01em;white-space:nowrap;}" +
  ".pt-calendar-link{display:inline-flex;align-items:center;gap:5px;color:var(--accent);font-size:var(--fs-body);" +
    "font-weight:600;text-decoration:none;white-space:nowrap;min-height:24px;}" +
  ".pt-calendar-link:hover{color:var(--accent-hover);}" +
  ".pt-pref-row{display:flex;align-items:center;gap:10px;flex-wrap:wrap;margin-top:10px;}" +
  ".req-pref{font-size:var(--fs-body);color:var(--text);margin-top:0;}" +
  ".req-status{font-size:var(--fs-body);margin-top:6px;line-height:1.45;}" +
  ".req-status-rejected{color:var(--danger);}" +
  ".req-status-off{color:var(--hint-ink);}" +
  // Actions start at the text's edge (64 portrait + 16 gap).
  ".pt-footer{display:flex;flex-direction:column;align-items:flex-start;gap:12px;margin-top:20px;margin-left:80px;}" +
  ".pt-acts{display:flex;gap:10px;flex-wrap:wrap;align-items:center;flex-shrink:0;}" +
  // «Cómo preparar» is a line of its own at the text's edge, right over
  // what it opens: it discloses, the buttons above it act.
  ".pt-prep{margin:10px 0 0 80px;}" +
  ".pt-expand{margin:6px 0 0 80px;}" +
  // «Qué llevar: Tu DNI» at the text's edge, over the actions (round 46 J5).
  ".pt-bring{margin:14px 0 0 80px;font-size:var(--fs-body);line-height:1.45;color:var(--text);text-wrap:pretty;}" +
  ".pt-bring-h{font-weight:700;}" +
  // the checkbox on its own line and «Listo, te avisamos…» under it, never
  // glued beside the label (usability round 23 J2; receipt and card alike)
  ".pt-wl{display:flex;flex-direction:column;align-items:flex-start;}" +
  ".pt-wl label{display:inline-flex;align-items:center;gap:8px;min-height:44px;white-space:nowrap;}" +
  ".pt-wl input{width:24px!important;height:24px!important;min-width:24px;min-height:24px;}" +
  ".req-expand{display:inline-flex;align-items:center;gap:6px;background:none;border:0;padding:9px 6px 9px 0;min-height:44px;cursor:pointer;" +
    "color:var(--accent);font:600 var(--fs-body) var(--font);}" +
  ".req-expand .mt-ico{transition:transform .18s;}" +
  ".req-expand.abierto .mt-ico{transform:rotate(180deg);}" +
  // «Cómo prepararte»
  ".mt-prepbox{background:#fbf4e4;border:1px solid #eadfb8;border-radius:12px;padding:14px 16px;}" +
  ".mt-prepbox-h{display:flex;align-items:center;gap:8px;font-size:var(--fs-body);font-weight:700;color:#6f4f0c;}" +
  ".mt-prepbox ul{margin:10px 0 0;padding:0;list-style:none;display:flex;flex-direction:column;gap:8px;}" +
  ".mt-prepbox li{display:flex;gap:9px;font-size:var(--fs-body);line-height:1.45;color:#7a5410;}" +
  ".mt-prepbox-sub{margin:14px 0 0;font-size:var(--fs-body);font-weight:700;color:#6f4f0c;}" +
  ".mt-prepdot{width:5px;height:5px;border-radius:50%;background:#c9a14a;flex-shrink:0;margin-top:7px;}" +
  // Today: the hour is the datum the patient came for.
  ".req-st-today .pt-cuando{font-size:var(--fs-title);letter-spacing:-.02em;line-height:1.05;}" +
  // Today, after its hour: a state of its own — the hour is said as past,
  // in the body size; where to go stays.
  ".req-today-after .pt-cuando{font-size:var(--fs-body);font-weight:400;letter-spacing:0;line-height:1.4;}" +
  // Previous: the same card, quieter — smaller portrait and title, no shadow.
  ".req-muted{background:#fafaf9;border-color:#eceeec;box-shadow:none;border-radius:14px;padding:20px 22px;}" +
  ".req-muted .pt-av,.req-muted .pt-av-init,.req-muted .pt-ico{width:44px;height:44px;}" +
  ".req-muted .pt-av-init{font-size:var(--fs-body);}" +
  ".req-muted .pt-title{font-size:var(--fs-body);font-weight:600;letter-spacing:0;line-height:1.3;}" +
  ".req-muted .pt-medico,.req-muted .pt-para{font-size:var(--fs-body);font-weight:400;margin-top:2px;line-height:1.4;}" +
  ".req-muted .pt-lugar{margin-top:2px;}" +
  ".req-muted .pt-centro{font-size:var(--fs-body);color:var(--text);}" +
  ".req-muted .pt-cuando{font-size:var(--fs-body);font-weight:400;letter-spacing:0;}" +
  ".req-muted .pt-footer{margin-top:15px;margin-left:60px;}" +
  "@container mt (max-width:640px){" +
    // One left edge on a phone: the portrait keeps its own column and every
    // line, the date right under the service and the actions, starts at the
    // text's edge.
    ".pt-top{grid-template-columns:48px minmax(0,1fr);column-gap:14px;row-gap:0;}" +
    ".pt-lead,.pt-txt{display:contents;}" +
    ".pt-top>.pt-lead>.pt-av,.pt-top>.pt-lead>.pt-av-init,.pt-top>.pt-lead>.pt-ico{grid-column:1;grid-row:1 / span 12;width:48px;height:48px;}" +
    ".pt-top>.pt-lead>.pt-av-init{font-size:var(--fs-body);}" +
    ".pt-txt>*{grid-column:2;order:3;}" +
    ".pt-txt>.pt-title{order:1;}" +
    ".pt-when{grid-column:2;order:2;text-align:left;margin-top:6px;}" +
    ".pt-when-row{align-items:flex-start;}" +
    ".pt-cuando{white-space:normal;}" +
    ".pt-prep,.pt-expand,.pt-bring,.pt-footer,.req-muted .pt-footer{margin-left:62px;}" +
    ".req-muted .pt-top>.pt-lead>.pt-av,.req-muted .pt-top>.pt-lead>.pt-av-init,.req-muted .pt-top>.pt-lead>.pt-ico{width:44px;height:44px;}" +
  "}" +
  "@container mt (max-width:420px){" +
    ".pt-wl label{white-space:normal;}" +
    // The actions stay at the text's edge (one left edge) and each button
    // keeps its own width, wrapping onto the next line: cancel never grows
    // to the primary's size and a history button never reads as a bar.
    ".pt-acts{align-items:flex-start;}" +
  "}";

// The card's stylesheet, once per document whichever panel draws a card first
// («Mis turnos» and «Mis animales» are both mounted on /account).
// Without the shared strings the Spanish fallback still gets its values:
// «Fue a las {hora}» never reaches the page with the braces.
function fillVars(text, vars) {
  return String(text).replace(/\{(\w+)\}/g, function (all, name) {
    return vars && Object.prototype.hasOwnProperty.call(vars, name) ? String(vars[name]) : all;
  });
}

export function injectCss(doc) {
  if (!doc || typeof doc.getElementById !== "function" || doc.getElementById("pt-card-style")) return;
  var el = doc.createElement("style");
  el.id = "pt-card-style";
  el.textContent = css;
  doc.head.appendChild(el);
}

// Icon files already asked for on this page (warmReceipt).
var WARMED = {};

export function create(env) {
  env = env || {};
  var esc = env.esc || defaultEsc;
  function T(key, vars, fallback) { return env.T ? env.T(key, vars, fallback) : fillVars(fallback || key, vars); }
  function Dates() { return (env.dates && env.dates()) || null; }
  function Prep() { return (env.prep && env.prep()) || null; }
  function Dependents() { return (env.dependents && env.dependents()) || null; }
  function centerOf(it) { return (env.center && env.center(it)) || {}; }
  function nameOf(it) {
    var fallback = T("account.mine.requests.default_name", null, "Solicitud");
    return env.serviceName ? env.serviceName(it, fallback) : (it.servicio_nombre || fallback);
  }

  // ---- what the row says ---------------------------------------------------
  function estadoDe(it) { return String((it && it.estado) || "").toLowerCase(); }
  function turnoDt(it) { return it.turno_dt || it.turno || it.fecha_turno; }
  function esAprob(it) {
    var e = estadoDe(it);
    return e === "aprobada" || e === "aprobado";
  }
  // History is a display category, not a claim that care was completed.
  // The server compares concrete appointment times in the hospital timezone.
  function esPasado(it) {
    var e = estadoDe(it);
    if (e === "rechazada" || e === "rechazado" || e === "cancelada" || e === "cancelado") return true;
    if (typeof it.turno_pasado === "boolean") return it.turno_pasado;
    // Older embedded payloads may lack the flag. Only parse an explicit
    // offset; treating a hospital wall-clock value as browser-local is wrong.
    var raw = String(turnoDt(it) || "");
    if (/T.*(?:Z|[+-]\d{2}:\d{2})$/.test(raw)) {
      var time = Date.parse(raw);
      if (Number.isFinite(time)) return time <= Date.now();
    }
    return false;
  }
  // Can still be cancelled: pending, or approved with the turno ahead.
  function esActivo(it) {
    if (it.hsi_imported || esPasado(it)) return false;
    var e = estadoDe(it);
    return e === "pendiente" || e === "aprobada" || e === "aprobado";
  }
  // A CONCRETE day and time to put in a calendar: approved and ahead, or
  // pending with the slot picked in the wizard still held.
  function fechaConcreta(it) {
    var e = estadoDe(it);
    if ((e === "aprobada" || e === "aprobado") && turnoDt(it) && !esPasado(it)) return true;
    if (e === "pendiente" && !esPasado(it) && it.hold && it.hold.dia && it.hold.hora) return true;
    return false;
  }
  // Wall-clock day of an appointment in the installation's calendar, or "".
  function diaTurno(it) { return diaDe(turnoDt(it)); }
  // The day a request asked for (`turno_pedido`), what a request cancelled
  // before it got a date still has (usability round 48, J1), or "".
  function diaPedido(it) { return diaDe(it && it.turno_pedido); }
  function diaDe(raw) {
    if (!raw || typeof raw !== "string") return "";
    var D = Dates();
    var pared = D && typeof D.paredInstalacion === "function" && D.paredInstalacion(raw);
    if (pared) return pared.dia;
    var m = /^(\d{4}-\d{2}-\d{2})/.exec(raw);
    return m ? m[1] : "";
  }
  function hoyIso() {
    var D = Dates();
    return D && typeof D.hoyIsoInstalacion === "function" ? D.hoyIsoInstalacion() : "";
  }
  function esDeHoy(it) {
    var hoy = hoyIso();
    return !!hoy && esAprob(it) && diaTurno(it) === hoy;
  }
  // The card's state — the ONE switch every difference hangs from.
  //   today     an approved turno of today, before or after its hour
  //   upcoming  approved, ahead
  //   pending   asked for, the desk has not answered
  //   previous  past, rejected or cancelled
  function state(it) {
    if (esDeHoy(it)) return "today";
    if (esPasado(it)) return "previous";
    return esAprob(it) ? "upcoming" : "pending";
  }
  // The hour alone («09:00») of a turno whose day something else already says.
  function horaDe(t) {
    if (!t) return "";
    if (typeof t === "object") return String(t.hora || "");
    var D = Dates();
    if (!D || typeof D.paredInstalacion !== "function") return "";
    var pared = D.paredInstalacion(t);
    return pared ? pared.hora : "";
  }
  function horaTurno(it) { return horaDe(turnoDt(it)); }
  function fechaAmigable(diaIso, hora) {
    var D = Dates();
    if (D) { var d = D.amigable(diaIso, hora); if (d) return d; }
    return String(diaIso || "") + (hora ? " " + hora : "");
  }
  function turnoTexto(t) {
    if (!t) return "";
    if (typeof t === "string") {
      // turno_dt is an ISO datetime; Dates.delServidor reads the literal day
      // and hour off the string, never through Date (no timezone drift).
      var D = Dates();
      return D ? (D.delServidor(t) || t) : t.slice(0, 16).replace("T", " ");
    }
    var bits = [];
    var f = t.fecha ? fechaAmigable(t.fecha, t.hora) : (t.hora || "");
    if (f) bits.push(f);
    if (t.centro) bits.push(t.centro);
    return bits.join(", ");
  }
  // «Pedida el 3 de noviembre» / «Pedida hoy», in the installation's calendar.
  function pedidaTexto(it) {
    var D = Dates();
    if (!D || typeof D.paredInstalacion !== "function" || typeof D.pasada !== "function" ||
      typeof D.hoyIsoInstalacion !== "function" || !it || !it.created) return "";
    var pared = D.paredInstalacion(it.created);
    if (!pared || !pared.dia) return "";
    if (pared.dia === D.hoyIsoInstalacion()) return T("account.mine.requests.asked_today", null, "Pedida hoy");
    var dia = D.pasada(pared.dia);
    if (!dia) return "";
    return T("account.mine.requests.asked_on", { when: dia }, "Pedida el {when}");
  }
  // Who cancelled, as the server says it; with no datum, «Cancelada» alone.
  function cancelledLabel(it) {
    var por = it && it.cancelada_por;
    if (por === "paciente") return T("account.mine.requests.status_cancelled_by_patient", null, "Cancelada por vos");
    if (por === "centro") return T("account.mine.requests.status_cancelled_by_center", null, "Cancelada por el centro");
    return T("account.mine.requests.status_cancelled", null, "Cancelada");
  }
  // A title is not a name: "Dra. Lucía Martín" → LM, not DL. The same
  // count as format.py `initials` (tests/doctor-initials.test.mjs).
  var TITLES = ["dr", "dra", "dr/dra", "lic", "prof", "esp", "od", "enf", "klgo", "klga",
    "psic", "nutr", "bioq", "mg", "fga", "fgo", "obst", "farm"];
  function initialsOf(nombre) {
    var partes = String(nombre || "").trim().split(/\s+/).filter(function (p) {
      return /^\p{L}/u.test(p) && TITLES.indexOf(p.toLowerCase().replace(/\.+$/, "").replace("./", "/")) < 0;
    });
    if (!partes.length) return "";
    return (Array.from(partes[0])[0] + (partes.length > 1 ? Array.from(partes[partes.length - 1])[0] : "")).toUpperCase();
  }
  // The doctor's uploaded portrait as the server names it; "" when there is
  // none: the card then shows the initials and asks the server for nothing.
  function doctorPhotoUrl(it) {
    var url = String((it && it.medico_foto_url) || "");
    return /^\/doctor-photo\/[^/?#]+(\?v=\d+)?$/.test(url) ? url : "";
  }

  // ---- parts ---------------------------------------------------------------
  // Portrait of whoever attends; without a doctor an icon that says the
  // state: calendar (approved), clock (waiting), warning (rejected), cross
  // (cancelled). Never an empty circle.
  // The doctor's portrait as the wizard has it (one cell of the shared atlas,
  // avatar_sprite.py, or the portrait's own file): an inline style of
  // background declarations only, its image on this same site.
  function spriteStyle(it) {
    var s = String((it && it.medico_foto_style) || "");
    return /^(?:background-[a-z-]+:[^;"<>]*;?)+$/.test(s) && /url\('?\/(?!\/)[^'"()]+'?\)/.test(s) ? s : "";
  }
  function avatarHtml(it, past, draft) {
    var e = estadoDe(it);
    var px = past ? 22 : 30;
    if (draft || e === "aprobada" || e === "aprobado") {
      var ini = initialsOf(it.medico_asignado);
      var url = doctorPhotoUrl(it);
      var sprite = spriteStyle(it);
      if (sprite) return '<span class="pt-av pt-av-sprite" aria-hidden="true" style="' + esc(sprite) + '"></span>';
      // The wizard shows a face only when there is one: no portrait, the
      // calendar (product owner 2026-11-19: never initials there).
      if (draft) return '<span class="pt-ico req-icon-ok">' + ico("calendar-sf-regular.svg", 22) + "</span>";
      if (url) {
        return '<img class="pt-av" src="' + esc(url) + '" alt="" width="64" height="64" ' +
          'onerror="this.outerHTML=\'<span class=&quot;pt-av-init&quot;>' + esc(ini) + '</span>\'">';
      }
      if (ini) return '<span class="pt-av-init">' + esc(ini) + "</span>";
      return '<span class="pt-ico req-icon-ok">' + ico("calendar-sf-regular.svg", 22) + "</span>";
    }
    if (e === "pendiente") return '<span class="pt-ico req-icon-pend">' + ico("clock-sf-regular.svg", px) + "</span>";
    if (e === "rechazada" || e === "rechazado") return '<span class="pt-ico req-icon-off">' + ico("error-sf-regular.svg", 22) + "</span>";
    return '<span class="pt-ico req-icon-off">' + ico("cancel-sf-regular.svg", 20) + "</span>";
  }
  // Who the turno is for: «Para Elsa Prueba · Madre». The holder's own rows
  // say «Para vos» only when the list also holds someone else's (`mixed`).
  function paraLineaHtml(it, mixed) {
    if (!it || it.animal_nombre) return "";
    if (it.paciente_vinculo == null) {
      return mixed ? '<div class="pt-para">' + T("account.mine.requests.for_you", null, "Para vos") + "</div>" : "";
    }
    var nombre = String(it.paciente_nombre || "").trim();
    if (!nombre) return "";
    var Dep = Dependents();
    var loaded = Dep && typeof Dep.vinculoMeta === "function";
    var vinculo = loaded ? Dep.vinculoMeta(it.paciente_vinculo) : "";
    // Not loaded yet: the line carries the saved relationship for the host to word later.
    var pendiente = loaded ? "" : ' data-vinculo="' + esc(it.paciente_vinculo) + '"';
    return '<div class="pt-para"' + pendiente + ">" + esc(T("account.mine.requests.for_person", { nombre: nombre }, "Para {nombre}")) +
      (vinculo ? ", " + esc(vinculo) : "") + "</div>";
  }
  // «Qué llevar» as the patient's row says it (usability round 46 J5): the
  // DNI, the order when the turno has one or its service asks for one, and
  // the guide's own things — the list the WhatsApp reminder joins
  // (send.bring_items, one source). Empty for a row from before the field.
  function llevarDeFila(it) {
    return (Array.isArray(it.llevar) ? it.llevar : [])
      .map(function (x) { return String(x == null ? "" : x).trim(); })
      .filter(Boolean);
  }
  // A card with nothing to prepare still says what to bring, on one line
  // anyone sees without opening anything.
  function bringLineHtml(it) {
    var items = llevarDeFila(it);
    if (!items.length) return "";
    var lang = (typeof document !== "undefined" && document.documentElement && document.documentElement.lang) || "es";
    // the one join, shared with the wizard's receipt (prep.mjs llevarTexto)
    var P = Prep();
    var lista = P && P.llevarTexto ? P.llevarTexto(items, lang) : items.join(", ");
    return '<div class="pt-bring"><span class="pt-bring-h">' + esc(T("account.mine.requests.prep_bring", null, "Qué llevar")) +
      ":</span> " + esc(lista) + "</div>";
  }
  // «Cómo prepararte»: the entries of it.preparacion flattened into ONE list
  // of steps, fasting first, then what to bring.
  function prepBoxHtml(it) {
    var P = Prep();
    if (!P) return "";
    var entries = it.preparacion || [];
    var pasos = [], llevar = [];
    var ordenDicha = false;
    entries.forEach(function (e) {
      var ay = P.ayuno(e);
      if (ay.hay) {
        // Only a note that is itself the fasting instruction stands in for the hours.
        var horas = ay.nota && /^\s*ayuno\b/i.test(ay.nota);
        pasos.push(horas ? ay.nota : ay.texto);
        // The service's guide stands in for the order that was sent: the
        // order's own fasting wins. Said once, under the first study that fasts.
        if (it.prep_de_servicio && !ordenDicha && (ordenDicha = true)) pasos.push(T("account.mine.requests.order_fasting_wins", null, "Si tu orden indica otro ayuno, seguí tu orden."));
        if (!horas && ay.nota) pasos.push(ay.nota);
      } else if (ay.nota) {
        pasos.push(ay.nota);
      }
      P.antes(e).forEach(function (paso) { pasos.push(paso); });
      P.traer(e).forEach(function (cosa) { if (llevar.indexOf(cosa) < 0) llevar.push(cosa); });
    });
    var fila = llevarDeFila(it);
    // Nothing to do before coming: what to bring is one visible line (bringLineHtml).
    if (fila.length && !pasos.length) return "";
    if (fila.length) llevar = fila.map(function (x) { return x.charAt(0).toUpperCase() + x.slice(1); });
    if (!pasos.length && !llevar.length) return "";
    var li = function (x) { return '<li><span class="mt-prepdot"></span><span>' + esc(x) + "</span></li>"; };
    return '<div class="mt-prepbox"><div class="mt-prepbox-h">' + ico("clock-sf-regular.svg", 17) +
      T("account.mine.requests.prep_heading", null, "Cómo prepararte") + "</div>" +
      (pasos.length ? "<ul>" + pasos.map(li).join("") + "</ul>" : "") +
      (llevar.length ? '<div class="mt-prepbox-sub">' + esc(T("account.mine.requests.prep_bring", null, "Qué llevar")) + "</div><ul>" +
        llevar.map(li).join("") + "</ul>" : "") +
      "</div>";
  }
  // The toggle's words, also for the host that flips it.
  function prepToggleLabel(open) {
    return (open
      ? T("account.mine.requests.hide_prep", null, "Ocultar preparación ")
      : T("account.mine.requests.show_prep", null, "Cómo preparar ")) + ico("expand-arrow-sf-regular.svg", 15);
  }
  function prepToggleHtml(prep, open) {
    if (!prep) return "";
    return '<button type="button" class="req-expand' + (open ? " abierto" : "") + '" data-exp>' + prepToggleLabel(open) + "</button>";
  }
  // «Cambiar día»: a turno with a day moves in the service's own time grid.
  function cambiarDiaHtml(it) {
    if (it.id == null || !it.servicio_id || it.hsi_imported || esPasado(it)) return "";
    var conDia = fechaConcreta(it) || (it.hold && it.hold.dia && it.hold.hora) || it.turno_pedido;
    if (!conDia) return "";
    return '<a class="req-btn" data-cambiar href="/service/' + encodeURIComponent(it.servicio_id) +
      "/book?slots=1&change=" + encodeURIComponent(it.id) + '">' +
      ico("calendar-sf-regular.svg", 16) + T("account.mine.requests.change_day", null, "Cambiar día u hora") + "</a>";
  }
  // «Cómo llegar»: the center's own page, where the route lives (product
  // owner, 2026-11: links lead to our pages, not to Google Maps).
  function comoLlegarHtml(it, centro) {
    if (!centro.name || !it.centro_slug) return "";
    return '<a class="req-btn" data-llegar href="/center/' + esc(it.centro_slug) + '">' +
      ico("marker-sf-regular.svg", 16) + T("account.mine.requests.directions", null, "Cómo llegar") + "</a>";
  }
  // «Al calendario»: ONE element wherever a turno has a concrete day and
  // hour, confirmed or still waiting.
  function calendarLinkHtml(it) {
    if (it.id == null || !fechaConcreta(it)) return "";
    return '<a class="pt-calendar-link" href="/api/appointment/' + encodeURIComponent(it.id) + '.ics">' +
      ico("calendar-plus-sf-regular.svg", 16) + T("account.mine.requests.to_calendar", null, "Al calendario") + "</a>";
  }
  // What a pending request asked for, without what the card already says.
  function pedidoTexto(it, medNombre) {
    var pref = String(it.preferencia_horario || "").trim();
    // «Pediste: <doctor> · <when>» under the line that names that doctor: the when alone.
    var cab = medNombre ? String(medNombre).trim() + " · " : "";
    if (cab && pref.toLowerCase().indexOf(cab.toLowerCase()) === 0) pref = pref.slice(cab.length).trim();
    // «Cualquier horario» is the desk's contract for a request with no time,
    // never the patient's choice: the card says only what they said.
    [T("service.time.any_time", null, "Cualquier horario"), "Cualquier horario"].forEach(function (cual) {
      var head = String(cual || "").trim() + " · ";
      if (head.length > 3 && pref.toLowerCase().indexOf(head.toLowerCase()) === 0) pref = pref.slice(head.length).trim();
      if (pref.toLowerCase() === String(cual || "").trim().toLowerCase()) pref = "";
    });
    return pref;
  }

  // ---- THE card ------------------------------------------------------------
  // opts: idx (the host's index for wiring), expanded (preparation open),
  // mixed (the list holds turnos of more than one person), and for the
  // surfaces outside «Mis turnos»:
  //   state: "draft"   the turno the wizard is about to ask for: nothing sent,
  //                    names as plain text (a link would leave the wizard)
  //   when             the date line's words, instead of the row's
  //   whenAction       html under the date, instead of «Al calendario»
  //   placeAction      html at the end of the center's line
  //   whom: false      who it is for is said beside the card (no «Para …»,
  //                    no «Animal: …»)
  //   doctorNamed      the page's title already names the doctor: the
  //                    portrait stays, the name line goes
  //   assignedByCenter true/false overrides «El profesional lo asigna el
  //                    centro» for a turno that names nobody
  //   actions: false   no action row and no preparation (the host says what
  //                    comes next); waitlist: true still leaves the
  //                    «Avisame…» host (`[data-wl]`) of a concrete time
  //   manage           the href where the turno is changed or cancelled:
  //                    the actions are «Cómo llegar» and that link
  //   standalone       no «Hoy» heading above the card (today's turno says its
  //                    day) and no `id="turno-…"` (that anchor is «Mis turnos»'s)
  function cardHtml(it, opts) {
    opts = opts || {};
    var e = estadoDe(it);
    // the host that already grouped its rows by state hands it over (one read of today per list)
    var st = opts.state || state(it);
    var draft = st === "draft";
    var past = st === "previous";
    // names are links while the turno is ahead, never in the history nor in the wizard
    var plain = past || draft;
    // Today's turno whose hour has passed: still today's, said as past.
    var after = st === "today" && esPasado(it);
    var aprob = esAprob(it);
    var activo = esActivo(it);
    var rej = e === "rechazada" || e === "rechazado";
    var canc = e === "cancelada" || e === "cancelado";
    var centro = centerOf(it);

    var txt = '<div class="pt-txt"><span class="pt-title">' + esc(nameOf(it)) + "</span>";
    if (opts.whom !== false) {
      txt += paraLineaHtml(it, !!opts.mixed);
      if (it.animal_nombre) {
        txt += '<div class="pt-medico">' + esc(T("account.mine.requests.animal", { nombre: it.animal_nombre }, "Animal: {nombre}")) + "</div>";
      }
    }
    // The doctor the patient picked with the time counts as named.
    var medNombre = it.medico_asignado || it.medico_pedido;
    var medId = it.medico_asignado ? it.medico_asignado_id : it.medico_pedido_id;
    var sinNadie = typeof opts.assignedByCenter === "boolean" ? opts.assignedByCenter
      : !it.animal_nombre && (e === "pendiente" || aprob) && it.turno_pasado !== true &&
        !it.hsi_imported && !!(it.turno_dt || String(it.turno_pedido || "").length >= 16);
    if (medNombre) {
      // In the history the name is plain text: a doctor of years ago may no
      // longer have a public page (disabled doctors never reach one).
      if (!opts.doctorNamed) {
        txt += '<div class="pt-medico">' + (medId && !plain
          ? '<a href="/doctor/' + encodeURIComponent(medId) + '">' + esc(medNombre) + "</a>"
          : esc(medNombre)) + "</div>";
      }
    } else if (sinNadie) {
      // A turno with a time and nobody named yet: the card says who decides.
      txt += '<div class="pt-medico">' + esc(T("account.mine.requests.assigned_by_center", null, "El profesional lo asigna el centro.")) + "</div>";
    }
    if (centro.name) {
      var lugar = draft
        ? '<span class="pt-centro pt-centro-plain">' + esc(centro.name) + "</span>"
        : '<a class="pt-centro" href="/center/' + esc(it.centro_slug) + '">' + esc(centro.name) + "</a>";
      // In the wizard «Cambiar centro» stands beside the name (one line less
      // on a phone); the address follows.
      if (draft && opts.placeAction) lugar += opts.placeAction;
      // Where to go: the address and the room, while there is somewhere to
      // go — today (also after the hour: someone running late) and ahead.
      if (!past && centro.address) {
        lugar += '<span class="req-addr">' + ico("marker-sf-regular.svg", 16) + esc(centro.address) +
          (it.consultorio ? ", " + esc(it.consultorio) : "") + "</span>";
      } else if (!past && it.consultorio) {
        lugar += '<span class="req-addr">' + esc(it.consultorio) + "</span>";
      }
      txt += '<div class="pt-lugar">' + lugar + (draft ? "" : opts.placeAction || "") + "</div>";
    }
    // The order the patient uploaded, one tap away while the turno is ahead.
    if (it.tiene_orden && it.id != null && it.turno_pasado !== true && !past && (e === "pendiente" || aprob)) {
      txt += '<div class="pt-orden"><a href="/api/requests/' + encodeURIComponent(it.id) +
        '/order" target="_blank" rel="noopener">' + T("account.mine.requests.your_order", null, "Tu orden") + "</a></div>";
    }
    // The state, in one slot: «Confirmado» (only next to its day and time),
    // «Pediste: …», or how it ended.
    if (aprob && activo && turnoTexto(turnoDt(it))) {
      txt += '<div class="pt-pref-row"><div class="req-pref pt-estado">' +
        T("account.mine.requests.confirmed", null, "Confirmado") + "</div></div>";
    }
    if (!aprob && !past) {
      var pref = pedidoTexto(it, medNombre);
      // To the calendar before it is confirmed too, when a concrete slot was picked.
      var cal = calendarLinkHtml(it);
      if (pref || cal) {
        txt += '<div class="pt-pref-row">';
        if (pref) txt += '<div class="req-pref">' + T("account.mine.requests.you_asked_for", null, "Pediste: ") + esc(pref) + "</div>";
        txt += cal + "</div>";
      }
    }
    if (past) {
      if (rej) {
        txt += '<div class="req-status req-status-rejected"><strong>' +
          T("account.mine.requests.rejected_label", null, "Rechazada:") + "</strong> " + esc(it.motivo_rechazo || "") + "</div>";
      }
      if (canc) txt += '<div class="req-status req-status-off">' + cancelledLabel(it) + "</div>";
      if (e === "pendiente") txt += '<div class="req-status req-status-off">' + T("account.mine.requests.past_unconfirmed", null, "No llegó a confirmarse") + "</div>";
      // The day it was asked for belongs to the request, not to the turno.
      if (!aprob) {
        var pedida = pedidaTexto(it);
        if (pedida) txt += '<div class="req-status req-status-off">' + esc(pedida) + "</div>";
      }
    }
    txt += "</div>";

    // When: today the hour alone (the heading says the day); ahead, the whole
    // date; in the history, the turno it was or the one it asked for.
    var cuando = "";
    if (after && horaTurno(it)) cuando = T("account.mine.requests.was_at", { hora: horaTurno(it) }, "Fue a las {hora}");
    else if (st === "today") cuando = (opts.standalone ? "" : horaTurno(it)) || turnoTexto(turnoDt(it));
    else if (past) cuando = turnoTexto(turnoDt(it) || (it.hold && { fecha: it.hold.dia, hora: it.hold.hora }) || it.turno_pedido);
    else if (aprob) cuando = turnoTexto(turnoDt(it)) || T("account.mine.requests.to_confirm", null, "A confirmar");
    else if (draft) cuando = turnoTexto(turnoDt(it));
    if (opts.when != null) cuando = String(opts.when);
    var when = "";
    if (cuando) {
      when = '<div class="pt-when"><div class="pt-when-row"><div class="pt-cuando">' + esc(cuando) + "</div>";
      if (opts.whenAction) when += opts.whenAction;
      // nothing to put on a calendar once its hour has passed
      else if (aprob && !after) when += calendarLinkHtml(it);
      when += "</div></div>";
    }

    // Actions: what can still be done with THIS turno.
    var acts = "";
    var prep = "";
    // what to bring, on one line, when there is nothing else to prepare (round 46 J5)
    var bring = "";
    var waitlist = "";
    if (draft || opts.actions === false) {
      // the host says what comes next; the earlier-turno notice still has its place
      if (opts.waitlist && activo && fechaConcreta(it)) waitlist = '<div class="pt-wl" data-wl></div>';
    } else if (opts.manage) {
      // changed or cancelled where the patient's turnos live
      if (!past) {
        // what to bring here too: one source with every upcoming card (review of round 46, N4)
        if (!after) bring = bringLineHtml(it);
        acts += comoLlegarHtml(it, centro) + '<a class="req-btn" data-manage href="' + esc(opts.manage) + '">' +
          ico("calendar-sf-regular.svg", 16) + T("account.mine.requests.change_or_cancel", null, "Cambiar o cancelar") + "</a>";
      }
    } else if (aprob && activo) {
      prep = prepBoxHtml(it);
      bring = prep ? "" : bringLineHtml(it);
      if (it.entrevista && it.entrevista.ofrecer && it.entrevista.url) {
        acts += '<button type="button" class="req-btn req-btn-primary" data-entrevista="' +
          esc(it.entrevista.url) + '" data-actualizar="' + (it.entrevista.completada ? "1" : "0") + '">' +
          (it.entrevista.completada
            ? T("account.mine.requests.update_symptoms", null, "Actualizar síntomas")
            : T("account.mine.requests.tell_symptoms", null, "Contar síntomas")) + "</button>";
      }
      acts += comoLlegarHtml(it, centro);
      acts += cambiarDiaHtml(it);
      acts += '<button type="button" class="req-btn req-btn-danger req-btn-cancel" data-cancel>' +
        ico("cancel-sf-regular.svg", 16) + T("account.mine.requests.cancel_appointment", null, "Cancelar turno") + "</button>";
      if (fechaConcreta(it)) waitlist = '<div class="pt-wl" data-wl></div>';
    } else if (st === "today" || st === "upcoming") {
      // Today after its hour, or a turno the site cannot move (loaded from
      // HSI): nothing to move or cancel here, still somewhere to go — and,
      // before its hour, what to bring (review of round 46, N4).
      if (!after) bring = bringLineHtml(it);
      acts += comoLlegarHtml(it, centro);
    } else if (st === "pending" && it.id != null) {
      // A pending request already knows how to prepare.
      prep = prepBoxHtml(it);
      bring = prep ? "" : bringLineHtml(it);
      acts += cambiarDiaHtml(it) +
        '<button type="button" class="req-btn req-btn-danger req-btn-cancel" data-cancel>' +
        ico("cancel-sf-regular.svg", 16) + T("account.mine.requests.cancel_request", null, "Cancelar solicitud") + "</button>";
      // a pending request with a picked time waits for an earlier one too (round 21 J5)
      if (fechaConcreta(it)) waitlist = '<div class="pt-wl" data-wl></div>';
    } else if (past && it.servicio_id && !it.hsi_imported) {
      // The history is never a dead end: the same service, again.
      acts += '<a class="req-btn" data-again href="/service/' + encodeURIComponent(it.servicio_id) + '/book">' +
        ico("refresh-sf-regular.svg", 17) + T("account.mine.requests.request_again", null, "Volver a solicitar") + "</a>";
    }
    var rows = "";
    if (bring) rows += bring;
    if (acts || waitlist) {
      rows += '<div class="pt-footer">' + (acts ? '<div class="pt-acts">' + acts + "</div>" : "") + waitlist + "</div>";
    }
    if (prep) {
      rows += '<div class="pt-prep">' + prepToggleHtml(prep, opts.expanded) + "</div>" +
        '<div class="pt-expand"' + (opts.expanded ? "" : " hidden") + ">" + prep + "</div>";
    }

    return '<section class="req ' + (past ? "req-muted" : "req-rich") + " req-st-" + st + (after ? " req-today-after" : "") +
      '" data-state="' + st + '"' + (after ? ' data-phase="after"' : "") +
      (opts.idx != null ? ' data-idx="' + esc(String(opts.idx)) + '"' : "") +
      (it.id != null && !opts.standalone ? ' id="turno-' + esc(String(it.id)) + '"' : "") + ">" +
      '<div class="pt-top"><div class="pt-lead">' + avatarHtml(it, past, draft) + txt + "</div>" + when + "</div>" +
      rows +
      "</section>";
  }
  // The receipt the wizard shows once the request is sent: this card with no
  // actions, on a page of its own.
  function receiptHtml(it, opts) {
    return cardHtml(it, Object.assign({ actions: false, waitlist: true, whom: false, standalone: true }, opts || {}));
  }
  // Every icon file the receipt of this turno may draw, whichever way the
  // request ends — read off those receipts themselves, never a list kept by
  // hand: still waiting with its time held, waiting for a date, confirmed.
  function receiptIcons(it) {
    it = it || {};
    var m = /^(\d{4}-\d{2}-\d{2})T(\d{2}:\d{2})/.exec(String(turnoDt(it) || ""));
    var hold = it.hold || (m ? { dia: m[1], hora: m[2] } : null);
    // the receipt has the request's number, which the draft has not yet
    var base = Object.assign({}, it, { id: it.id != null ? it.id : 0, turno_pasado: false });
    var files = [];
    [Object.assign({}, base, { estado: "pendiente", turno_dt: null, hold: hold }),
      Object.assign({}, base, { estado: "pendiente", turno_dt: null, hold: null }),
      Object.assign({}, base, { estado: "aprobada" })].forEach(function (fila) {
      receiptHtml(fila).replace(/mask-image:url\(\/static\/icons\/([a-z0-9-]+\.svg)\)/g, function (_all, f) {
        if (files.indexOf(f) < 0) files.push(f);
        return "";
      });
    });
    return files;
  }
  // Those icons are CSS masks, fetched only when their element paints, so the
  // receipt stood for a moment with an empty circle (usability round 25, J6).
  // Confirmá asks for them while the person reads: one image request per
  // file, once per page; the mask then comes from the browser's cache.
  function warmReceipt(it) {
    var files = receiptIcons(it);
    if (typeof Image !== "function") return files;
    files.forEach(function (f) {
      if (WARMED[f]) return;
      WARMED[f] = true;
      new Image().src = "/static/icons/" + f;
    });
    return files;
  }

  return {
    cardHtml: cardHtml, state: state,
    receiptHtml: receiptHtml, receiptIcons: receiptIcons, warmReceipt: warmReceipt,
    turnoDt: turnoDt, esAprob: esAprob, esPasado: esPasado, esActivo: esActivo, esDeHoy: esDeHoy,
    fechaConcreta: fechaConcreta, diaTurno: diaTurno, diaPedido: diaPedido, hoyIso: hoyIso,
    horaDe: horaDe, horaTurno: horaTurno, turnoTexto: turnoTexto,
    initialsOf: initialsOf, prepToggleLabel: prepToggleLabel,
  };
}

// The pages the server draws around one turno (the reminder's «¿Vas a poder
// venir?», the waitlist offer) show it as THIS card too: the page leaves
// `{item, center, state}` as JSON in `data-appt-card` over a line of text,
// which stays when this module cannot load. The card there is read-only:
// the page's own question is the action. Returns how many it drew.
export function hydrate(doc, env) {
  env = env || {};
  if (!doc || typeof doc.querySelectorAll !== "function") return 0;
  var drawn = 0;
  Array.prototype.slice.call(doc.querySelectorAll("[data-appt-card]")).forEach(function (host) {
    var data = null;
    try { data = JSON.parse(host.getAttribute("data-appt-card") || ""); } catch (e) { data = null; }
    if (!data || typeof data !== "object" || !data.item || typeof data.item !== "object") return;
    var centro = data.center && typeof data.center === "object" ? data.center : {};
    var card = create({
      T: env.T, esc: env.esc, dates: env.dates,
      center: function () { return { name: String(centro.name || ""), address: String(centro.address || "").trim() }; },
    });
    var opts = { whom: false, standalone: true, actions: false };
    if (data.state === "draft") opts.state = "draft";
    host.innerHTML = card.cardHtml(data.item, opts);
    if (host.classList) host.classList.add("mt-wrap");
    drawn++;
  });
  if (drawn && doc.head && typeof doc.createElement === "function") injectCss(doc);
  return drawn;
}

// The server's card host loads this module and calls hydratePage: it brings
// the shared strings and date formatter and draws. A page with no host loads
// nothing; a formatter that fails to load leaves the plain line; strings that
// fail to load leave the Spanish.
export function hydratePage(doc) {
  if (!doc || typeof doc.querySelector !== "function" || !doc.querySelector("[data-appt-card]")) return Promise.resolve(0);
  var urls = (typeof window !== "undefined" && window.SANA_STATIC) || {};
  if (!urls["platform/dates.mjs"]) return Promise.resolve(0);
  var i18n = urls["platform/i18n.mjs"] ? import(urls["platform/i18n.mjs"]).catch(function () { return null; }) : Promise.resolve(null);
  return Promise.all([import(urls["platform/dates.mjs"]), i18n]).then(function (mods) {
    var D = mods[0], I = mods[1];
    return hydrate(doc, {
      T: I && I.t ? function (key, vars, fallback) { return I.t(key, vars, fallback); } : undefined,
      dates: function () { return D; },
    });
  }, function () { return 0; });
}
