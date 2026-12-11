/* admin-close-wizard.mjs — closing days and moving the turnos they hit, in one flow, on the screen where
   the desk closes (the product owner, 2026-11-26).

   Steps, each replacing the previous one inside one dialog:
     cierre     what is closed: whole days or hours, the dates, the reason from a list;
     lista      every turno the closure hits, already distributed by the server (was → becomes);
     conflictos only the ones that need a decision — no room, another center — each solved in its row
                (another date or doctor, cancel and tell the patient, keep as an overbooking, later);
     resultado  how many moved, were cancelled, stayed; the patients were told.
   One press confirms everything. The server decides and runs it: this module only calls the group
   reschedule (GET proposal, POST movimientos) — there is no second way of moving a turno.

   The render functions are pure (string in, string out) so the node tests and the story use them as
   they are; `open()` is the only part that touches the page. */

const W = typeof window === "undefined" ? null : window;

async function load(name) {
  const url = W && W.SANA_STATIC && W.SANA_STATIC[name];
  return url ? import(url) : null;
}
const I18n = await load("platform/i18n.mjs");
const Format = await load("platform/format.mjs");
// The table head's one source; the node tests and the story read it next to this file.
const Filters = await (W && W.SANA_STATIC && W.SANA_STATIC["platform/admin-filter-controls.mjs"]
  ? load("platform/admin-filter-controls.mjs")
  : import(new URL("./admin-filter-controls.mjs", import.meta.url)));

// A staff action that ran as a background job (core/admin_jobs.py): polled until its answer.
const Jobs = await (W && W.SANA_STATIC && W.SANA_STATIC["platform/admin-jobs.mjs"]
  ? load("platform/admin-jobs.mjs")
  : import(new URL("./admin-jobs.mjs", import.meta.url)));

const API = "/api/admin/requests/group-reschedule";
// Fired on `document` once the group reschedule ran: every screen showing turnos re-reads them.
export const MOVED_EVENT = "sana:turnos-movidos";

function fill(text, vars) {
  return vars ? Object.keys(vars).reduce((s, k) => s.split("{" + k + "}").join(String(vars[k])), text) : text;
}

function T(key, vars, fallback) {
  return fill(I18n && I18n.t ? I18n.t(key, vars, fallback) : fallback, vars);
}

// `one` is the text for exactly one, `many` for the rest (the catalog key without suffix is «many»).
function Tn(key, n, vars, one, many) {
  if (I18n && I18n.tn) return fill(I18n.tn(key, n, vars, one, many), Object.assign({ n }, vars));
  return fill(Number(n) === 1 ? one : many, Object.assign({ n }, vars));
}

function esc(v) {
  return String(v == null ? "" : v).replace(/[&<>"']/g, (c) =>
    ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}

function same(a, b) {
  return String(a || "").trim().toLowerCase() === String(b || "").trim().toLowerCase();
}

function lang() {
  return ((typeof document !== "undefined" && document.documentElement.lang) || "es").slice(0, 2);
}

export function whenText(dia, hora) {
  const [y, m, d] = String(dia).split("-").map(Number);
  const date = new Date(Date.UTC(y, m - 1, d, 12));
  const text = new Intl.DateTimeFormat(lang(), { weekday: "short", day: "numeric", month: "short", timeZone: "UTC" }).format(date);
  return hora ? text + " " + hora : text;
}

function person(t) {
  return esc(Format && Format.nombre ? Format.nombre(t.paciente) : t.paciente);
}

// One person across several turnos: the record when there is one, else the name and number typed.
function personKey(t) {
  return t.dni ? "d:" + t.dni : "n:" + t.paciente + "|" + (t.telefono || "");
}

// The turnos no notice reaches, split by what the desk can do: call (`conTel`), complete the record
// (`conFicha`), or neither — a turno made with only a name (`sinFicha`). The split is per person: a
// number on any of a person's turnos is that person's number. `of(t)` is the turno that stands for the
// person of `t` (the one carrying the number), `people(rows)` how many persons the rows are.
const people = (list) => new Set(list.map(personKey)).size;

function unreached(rows) {
  const by = new Map();
  rows.forEach((t) => {
    const cur = by.get(personKey(t));
    if (!cur || (!telLink(cur) && telLink(t))) by.set(personKey(t), t);
  });
  const of = (t) => by.get(personKey(t));
  return {
    of,
    people,
    conTel: rows.filter((t) => telLink(of(t))),
    conFicha: rows.filter((t) => !telLink(of(t)) && t.dni),
    sinFicha: rows.filter((t) => !telLink(of(t)) && !t.dni),
  };
}

// A patient nobody could notify: the phone to call, as a link.
function telLink(t) {
  const tel = String(t.telefono || "").trim();
  if (!tel) return "";
  return '<a href="tel:' + esc(Format && Format.telHref ? Format.telHref(tel) : tel) + '">'
    + esc(Format && Format.telTexto ? Format.telTexto(tel) : tel) + "</a>";
}

// The name as the way into the patient's record, where the desk adds a contact. A new tab: the wizard
// stays open behind it. A turno with no person on file keeps the plain name.
function personCard(t) {
  if (!t.dni) return "<b>" + person(t) + "</b>";
  return '<a href="/admin/pacientes?patient=' + encodeURIComponent(t.dni) + '" target="_blank" rel="noopener">' + person(t) + "</a>";
}

// The reasons of a closure: one choice, stored as the text the agenda already keeps in `motivo`.
export function reasons() {
  return [
    { v: "enfermedad", l: T("admin.queue.cierre.motivo.enfermedad", null, "Enfermedad") },
    { v: "licencia", l: T("admin.queue.cierre.motivo.licencia", null, "Licencia") },
    { v: "vacaciones", l: T("admin.queue.cierre.motivo.vacaciones", null, "Vacaciones") },
    { v: "capacitacion", l: T("admin.queue.cierre.motivo.capacitacion", null, "Capacitación") },
    { v: "feriado", l: T("admin.queue.cierre.motivo.feriado", null, "Feriado") },
    { v: "otro", l: T("admin.queue.cierre.motivo.otro", null, "Otro") },
  ];
}

/* ---------- step 1: what is closed ---------- */

export function cierreHtml(form, opts) {
  const f = form || {};
  const porHoras = f.modo === "horas";
  const radio = (v, label) => '<label class="cw-radio"><input type="radio" name="cw-modo" value="' + v + '"'
    + ((porHoras ? "horas" : "dia") === v ? " checked" : "") + "> " + esc(label) + "</label>";
  const field = (label, control) => '<label class="cw-field"><span class="cw-label">' + esc(label) + "</span>" + control + "</label>";
  const date = (name, value) => '<input type="date" class="hor-in cw-date" name="' + name + '" value="' + esc(value || "") + '" required>';
  const time = (name, value) => '<input type="time" class="hor-in cw-time" name="' + name + '" value="' + esc(value || "") + '" required>';
  const motivo = '<select class="hor-sel cw-motivo" name="cw-motivo">' + reasons().map((r) =>
    '<option value="' + r.v + '"' + (r.v === (f.motivo || "enfermedad") ? " selected" : "") + ">" + esc(r.l) + "</option>").join("") + "</select>";
  const fechas = porHoras
    ? field(T("admin.queue.cierre.dia", null, "Día"), date("cw-desde", f.desde))
      + field(T("admin.queue.cierre.de", null, "De"), time("cw-hora-desde", f.hora_desde || "09:00"))
      + field(T("admin.queue.cierre.a", null, "A"), time("cw-hora-hasta", f.hora_hasta || "12:00"))
    : field(T("admin.queue.cierre.desde", null, "Desde"), date("cw-desde", f.desde))
      + field(T("admin.queue.cierre.hasta", null, "Hasta"), date("cw-hasta", f.hasta || f.desde));
  const todos = opts && opts.variosCentros
    ? '<label class="cw-radio cw-todos"><input type="checkbox" name="cw-todos"' + (f.todos === false ? "" : " checked") + "> "
      + esc(T("admin.queue.cierre.todos_centros", null, "En todos sus centros")) + "</label>"
    : "";
  return '<form class="cw-form" novalidate>'
    + '<div class="cw-row" role="radiogroup">' + radio("dia", T("admin.queue.cierre.todo_el_dia", null, "Todo el día"))
    + radio("horas", T("admin.queue.cierre.por_horas", null, "Por horas")) + "</div>"
    + '<div class="cw-row cw-row--fields">' + fechas + "</div>"
    + '<div class="cw-row cw-row--fields">' + field(T("admin.queue.cierre.motivo", null, "Motivo"), motivo) + "</div>"
    + todos
    + '<p class="cw-msg" role="status" aria-live="polite"></p>'
    + '<div class="cw-actions"><button type="submit" class="btn btn-accent" data-cw="cerrar">'
    + esc(closeLabel(f)) + "</button></div></form>";
}

// The button says what it closes (usability 2026-11-26: a bare «Cerrar» read as «close this window»).
export function closeLabel(form) {
  const f = form || {};
  if (f.modo === "horas") return T("admin.queue.cierre.cerrar_horas", null, "Cerrar ese horario");
  const day = (iso) => { const [y, m, d] = String(iso || "").split("-").map(Number); return Date.UTC(y, m - 1, d); };
  const n = Math.round((day(f.hasta || f.desde) - day(f.desde)) / 86400000) + 1;
  return Tn("admin.queue.cierre.cerrar_dias", n > 1 ? n : 1, null, "Cerrar el día", "Cerrar {n} días");
}

// The closure as the agenda stores it (the hours editor's own shape), or `{error}` naming what to fix.
export function closureOf(form) {
  const f = form || {};
  const motivo = (reasons().find((r) => r.v === f.motivo) || reasons()[0]).l;
  if (!f.desde) return { error: T("admin.queue.cierre.falta_fecha", null, "Elegí la fecha del cierre.") };
  if (f.modo === "horas") {
    if (!f.hora_desde || !f.hora_hasta || f.hora_hasta <= f.hora_desde) {
      return { error: T("admin.queue.cierre.horas_invalidas", null, "La hora de fin tiene que ser posterior a la de inicio.") };
    }
    return { tipo: "bloqueado", fecha: f.desde, desde: f.hora_desde, hasta: f.hora_hasta, motivo };
  }
  const hasta = f.hasta || f.desde;
  if (hasta < f.desde) return { error: T("admin.queue.cierre.rango_invalido", null, "La fecha «hasta» es anterior a la fecha «desde».") };
  return hasta === f.desde ? { tipo: "cerrado", fecha: f.desde, motivo }
    : { tipo: "cerrado", desde_fecha: f.desde, hasta_fecha: hasta, motivo };
}

/* ---------- steps 2 and 3: the distribution and its conflicts ---------- */

// What else changes besides the time, always as «was → now» (usability 2026-11-26: «· the new doctor»
// alone read as «the same doctor» while every patient left their own). Nothing when it stays.
export function placeChange(t, n) {
  const also = [];
  const arrow = (was, now) => (was ? was + " → " + now : now);
  if (n.medico && !same(n.medico, t.medico)) also.push(arrow(t.medico, n.medico));
  if (n.centro && !same(n.centro, t.centro)) also.push(arrow(t.centro, n.centro));
  return also.join(", ");
}

/* ---------- before the button: where the notices go and what they say ---------- */

// The turnos the confirmation tells something to (moved or cancelled), with the server's `avisos`.
function notified(prop, choices) {
  const sent = {};
  movimientos(prop, choices).forEach((m) => { sent[m.id] = m.accion; });
  return ((prop && prop.turnos) || []).filter((t) => sent[t.id] === "mover" || sent[t.id] === "cancelar");
}

// «Aviso por email a 2 y por WhatsApp a 1», «Sin aviso, llamar: <name> <phone>» and, for whoever has
// no phone either, the way to their record (usability 2026-11-26: the desk did not send «a ciegas»;
// round 5, 2026-11-27: «llamar» stood by a name with no number). `avisos` is what the server says
// reaches each patient, `telefono` the number it has for the others.
export function channelsHtml(prop, choices) {
  const list = notified(prop, choices);
  if (!list.length) return "";
  const has = (t, c) => (t.avisos || []).indexOf(c) >= 0;
  const email = people(list.filter((t) => has(t, "email")));
  const wa = people(list.filter((t) => has(t, "whatsapp")));
  // One person with two turnos is one call: the line names each person once.
  const u = unreached(list.filter((t) => !(t.avisos || []).length));
  const names = (rows, how) => Array.from(new Set(rows.map(u.of))).map(how).join(", ");
  const parts = [];
  if (email) parts.push(Tn("admin.queue.cierre.aviso.email", email, null, "por email a {n} paciente", "por email a {n} pacientes"));
  if (wa) parts.push(Tn("admin.queue.cierre.aviso.whatsapp", wa, null, "por WhatsApp a {n} paciente", "por WhatsApp a {n} pacientes"));
  let html = "";
  if (parts.length) {
    html += '<p class="cw-avisos">' + esc(T("admin.queue.cierre.aviso.va", { canales: parts.join(T("admin.queue.cierre.aviso.y", null, " y ")) },
      "Aviso {canales}.")) + "</p>";
  }
  if (u.conTel.length) {
    html += '<p class="cw-avisos cw-avisos-call">' + esc(T("admin.queue.cierre.aviso.ninguno", null, "Sin aviso, llamar:")) + " "
      + names(u.conTel, (t) => '<span class="cw-callee"><b>' + person(t) + "</b> " + telLink(t) + "</span>") + "</p>";
  }
  if (u.conFicha.length) {
    html += '<p class="cw-avisos cw-avisos-none">' + esc(T("admin.queue.cierre.aviso.sin_contacto", null,
      "Sin teléfono, cargá un contacto en su ficha:")) + " " + names(u.conFicha, personCard) + "</p>";
  }
  if (u.sinFicha.length) {
    html += '<p class="cw-avisos cw-avisos-none">' + esc(T("admin.queue.cierre.aviso.sin_ficha", null, "Sin aviso ni teléfono:"))
      + " " + names(u.sinFicha, personCard) + "</p>";
  }
  return html;
}

// The server's sample (`muestras`, built by the very code that sends) that matches what the desk chose:
// the cancellation for a turno it cancels, the move to the very option it picked. Round 5, 2026-11-27:
// with «Cancelar» chosen the preview still showed the confirmation of the move.
// A confirmation that both moves and cancels sends two kinds of message: one sample of each, the move
// first, each of a patient a notice reaches. A kind of message no notice of this confirmation carries
// has no preview: the desk would read a message nobody gets.
export function samplesFor(prop, choices) {
  const sent = {};
  movimientos(prop, choices).forEach((m) => { sent[m.id] = m; });
  const reached = {};
  ((prop && prop.turnos) || []).forEach((t) => { reached[t.id] = (t.avisos || []).length > 0; });
  const goes = {};
  Object.keys(sent).forEach((id) => { if (reached[id]) goes[sent[id].accion] = true; });
  const match = ((prop && prop.muestras) || []).filter((m) => {
    const x = sent[m.id];
    if (!x || !m.text || x.accion !== m.accion) return false;
    return m.accion === "cancelar" || (x.servicio_id === m.servicio_id && x.dia === m.dia && x.hora === m.hora && same(x.medico, m.medico));
  });
  return ["mover", "cancelar"].filter((a) => goes[a]).map((a) => match.find((m) => m.accion === a && reached[m.id]) || match.find((m) => m.accion === a))
    .filter(Boolean);
}

export function sampleFor(prop, choices) {
  return samplesFor(prop, choices)[0] || null;
}

// The message itself, folded.
export function sampleHtml(prop, choices) {
  const list = samplesFor(prop, choices);
  if (!list.length) return "";
  const viaWa = notified(prop, choices).some((x) => (x.avisos || []).indexOf("whatsapp") >= 0);
  const one = (m) => {
    const t = ((prop.turnos) || []).find((x) => String(x.id) === String(m.id));
    const paciente = t ? (Format && Format.nombre ? Format.nombre(t.paciente) : t.paciente) : (m.paciente || "");
    const who = m.accion === "cancelar"
      ? T("admin.queue.cierre.aviso.para_cancelar", { paciente, antes: m.antes || "" }, "A {paciente}: se cancela el turno del {antes}")
      : T("admin.queue.cierre.aviso.para", { paciente, antes: m.antes || "", despues: m.despues || "" }, "A {paciente}: {antes} → {despues}");
    return '<p class="cw-sample-who">' + esc(who) + "</p>"
      + '<p class="cw-sample-subject"><b>' + esc(m.subject) + "</b></p>"
      + '<div class="cw-sample-text">' + esc(m.text) + "</div>"
      + (viaWa && m.whatsapp ? '<p class="cw-sample-subject"><b>' + esc(T("admin.queue.cierre.aviso.por_whatsapp", null, "Por WhatsApp")) + "</b></p>"
        + '<div class="cw-sample-text">' + esc(m.whatsapp) + "</div>" : "");
  };
  return '<details class="cw-sample" data-cw-sample="' + esc(list.map((m) => m.accion).join(" ")) + '"><summary>'
    + esc(T("admin.queue.cierre.aviso.ver", null, "Ver el mensaje")) + "</summary>" + list.map(one).join("") + "</details>";
}

// Channels, the «WhatsApp not connected» line (the shell's one fragment, `window.sanaWaNotice`) and the
// sample — right above the button that sends.
export function noticeHtml(prop, choices, waNotice) {
  if (!notified(prop, choices).length) return "";
  return '<div class="cw-notice">' + channelsHtml(prop, choices) + (waNotice || "") + sampleHtml(prop, choices) + "</div>";
}

function waNotice() {
  return W && typeof W.sanaWaNotice === "function" ? W.sanaWaNotice() : "";
}

export function conflicts(prop) {
  return ((prop && prop.turnos) || []).filter((t) => t.conflicto);
}

function conflictText(t) {
  if (t.conflicto === "otro_centro") return T("admin.queue.cierre.conflicto.otro_centro", null, "Cambia de centro");
  if (t.en_hsi) return T("admin.queue.cierre.conflicto.hsi", null, "Sin lugar con su médico (cargado en HSI)");
  return T("admin.queue.cierre.conflicto.sin_lugar", null, "Sin lugar");
}

// What the desk decided for each conflict: `o<i>` = the i-th option, `cancelar`, `dejar`, `despues`.
// By default a turno with a proposal takes it; one with no room waits («despues» keeps it in Pendientes).
export function defaultChoices(prop) {
  const out = {};
  conflicts(prop).forEach((t) => { out[t.id] = t.nuevo && (t.opciones || []).length ? "o0" : "despues"; });
  return out;
}

function chosenMove(t, choice) {
  if (!t.conflicto) return t.nuevo || null;
  const m = /^o(\d+)$/.exec(String(choice || ""));
  return m ? (t.opciones || [])[Number(m[1])] || null : null;
}

// The body of the one POST: every turno with what happens to it; «despues» sends nothing.
export function movimientos(prop, choices) {
  const out = [];
  ((prop && prop.turnos) || []).forEach((t) => {
    const choice = t.conflicto ? (choices || {})[t.id] : "mover";
    if (choice === "cancelar" || choice === "dejar") { out.push({ id: t.id, accion: choice }); return; }
    const n = chosenMove(t, choice);
    if (n) out.push({ id: t.id, accion: "mover", servicio_id: n.servicio_id, medico: n.medico, dia: n.dia, hora: n.hora });
  });
  return out;
}

export function tally(prop, choices) {
  const c = { mover: 0, cancelar: 0, dejar: 0, despues: 0 };
  const sent = {};
  movimientos(prop, choices).forEach((m) => { sent[m.id] = m.accion; });
  ((prop && prop.turnos) || []).forEach((t) => { c[sent[t.id] || "despues"] += 1; });
  return c;
}

// The button promises a notice only when one goes: with no channel for anybody it says just the move
// (usability 2026-11-26: «y avisar a los pacientes» over two patients nobody could reach).
function confirmLabel(c, prop, choices) {
  const reaches = notified(prop, choices).some((t) => (t.avisos || []).length);
  if (c.mover && !c.cancelar && !c.dejar) {
    return reaches
      ? Tn("admin.queue.cierre.mover_n", c.mover, null, "Mover {n} y avisar al paciente", "Mover {n} y avisar a los pacientes")
      : Tn("admin.queue.cierre.mover_solo_n", c.mover, null, "Mover {n} turno", "Mover {n} turnos");
  }
  return reaches ? T("admin.queue.cierre.confirmar", null, "Confirmar y avisar a los pacientes")
    : T("admin.queue.cierre.confirmar_solo", null, "Confirmar");
}

function tallyText(c) {
  const parts = [];
  if (c.mover) parts.push(Tn("admin.queue.cierre.se_mueven", c.mover, null, "{n} se mueve", "{n} se mueven"));
  if (c.cancelar) parts.push(Tn("admin.queue.cierre.se_cancelan", c.cancelar, null, "{n} se cancela", "{n} se cancelan"));
  if (c.dejar) parts.push(Tn("admin.queue.cierre.sobreturnos", c.dejar, null, "{n} queda como sobreturno", "{n} quedan como sobreturno"));
  if (c.despues) parts.push(Tn("admin.queue.cierre.quedan", c.despues, null, "{n} queda en Pendientes", "{n} quedan en Pendientes"));
  return parts.join(", ");
}

function row(t, cells) {
  return "<tr>" + '<td class="cw-who">' + person(t) + "</td>"
    + '<td class="cw-was" data-label="' + esc(T("admin.queue.cierre.col.era", null, "Era")) + '">' + esc(whenText(t.dia, t.hora)) + "</td>"
    + cells + "</tr>";
}

function table(head, rows) {
  return '<div class="cw-scroll"><table class="cw-table"><thead><tr>'
    + Filters.headHtml(head.map((label) => ({ label })), null, { sortable: false }) + "</tr></thead><tbody>" + rows.join("") + "</tbody></table></div>";
}

export function listaHtml(prop) {
  const turnos = (prop && prop.turnos) || [];
  const nConf = conflicts(prop).length;
  const rows = turnos.map((t) => {
    if (t.conflicto && !t.nuevo) {
      return row(t, '<td class="cw-now" colspan="2"><span class="cw-flag">' + esc(conflictText(t)) + "</span></td>");
    }
    const n = t.nuevo;
    const also = placeChange(t, n);
    return row(t, '<td class="cw-now" data-label="' + esc(T("admin.queue.cierre.col.pasa", null, "Pasa a")) + '"><b>' + esc(whenText(n.dia, n.hora)) + "</b></td>"
      + '<td class="cw-where">' + esc(also) + (t.conflicto ? ' <span class="cw-flag">' + esc(conflictText(t)) + "</span>" : "") + "</td>");
  });
  const choices = defaultChoices(prop);
  const c = tally(prop, choices);
  // The notice goes where the button sends: here only when there is nothing to resolve first.
  const notice = nConf ? "" : noticeHtml(prop, choices, waNotice());
  const button = nConf
    ? '<button type="button" class="btn btn-accent" data-cw="conflictos">'
      + esc(Tn("admin.queue.cierre.resolver_n", nConf, null, "Resolver {n} conflicto", "Resolver {n} conflictos")) + "</button>"
    : '<button type="button" class="btn btn-accent" data-cw="confirmar">' + esc(confirmLabel(c, prop, choices)) + "</button>";
  return table([T("admin.queue.cierre.col.paciente", null, "Paciente"), T("admin.queue.cierre.col.era", null, "Era"),
    T("admin.queue.cierre.col.pasa", null, "Pasa a"), T("admin.queue.cierre.col.con", null, "Con")], rows)
    + notice
    + '<p class="cw-msg" role="status" aria-live="polite"></p>'
    + '<div class="cw-actions">' + button + "</div>";
}

function optionText(t, o) {
  const also = placeChange(t, o);
  return whenText(o.dia, o.hora) + (also ? ", " + also : "");
}

export function conflictosHtml(prop, choices) {
  const rows = conflicts(prop).map((t) => {
    const choice = (choices || {})[t.id];
    const opt = (v, label) => '<option value="' + v + '"' + (choice === v ? " selected" : "") + ">" + esc(label) + "</option>";
    const moves = (t.opciones || []).map((o, i) => opt("o" + i, optionText(t, o))).join("");
    const select = '<select class="hor-sel cw-choice" data-cw-choice="' + esc(t.id) + '" aria-label="'
      + esc(T("admin.queue.cierre.que_hacer", null, "Qué hacer")) + '">'
      + (moves ? '<optgroup label="' + esc(T("admin.queue.cierre.mover_a", null, "Mover a")) + '">' + moves + "</optgroup>" : "")
      + opt("cancelar", T("admin.queue.cierre.op.cancelar", null, "Cancelar y avisar"))
      + opt("dejar", T("admin.queue.cierre.op.dejar", null, "Atender igual, como sobreturno"))
      + opt("despues", T("admin.queue.cierre.op.despues", null, "Decidir después"))
      + "</select>";
    return row(t, '<td class="cw-why">' + esc(conflictText(t)) + '</td><td class="cw-do">' + select + "</td>");
  });
  const c = tally(prop, choices);
  const enviar = c.mover + c.cancelar + c.dejar;
  return table([T("admin.queue.cierre.col.paciente", null, "Paciente"), T("admin.queue.cierre.col.era", null, "Era"),
    T("admin.queue.cierre.col.conflicto", null, "Conflicto"), T("admin.queue.cierre.que_hacer", null, "Qué hacer")], rows)
    + '<p class="cw-tally">' + esc(tallyText(c)) + "</p>"
    + noticeHtml(prop, choices, waNotice())
    + '<p class="cw-msg" role="status" aria-live="polite"></p>'
    + '<div class="cw-actions"><button type="button" class="btn btn-accent" data-cw="confirmar"' + (enviar ? "" : " disabled") + ">"
    + esc(confirmLabel(c, prop, choices)) + "</button></div>";
}

/* ---------- step 4: the outcome ---------- */

// Who heard and who did not, from what the server ran (`done.resultados`) and the channels it named for
// each patient (`avisos`). Usability 2026-11-26: «Los pacientes ya fueron avisados» stood over two
// patients nobody could reach — the desk never called them. Now: by which channel the notice went, and
// the patients to call, each with the phone and where the turno is now.
export function avisadosHtml(done, prop, choices) {
  const estado = {};
  ((done && done.resultados) || []).forEach((r) => { if (r.id != null) estado[r.id] = r.estado; });
  const told = ((prop && prop.turnos) || []).filter((t) => estado[t.id] === "movido" || estado[t.id] === "cancelado");
  const has = (t, c) => (t.avisos || []).indexOf(c) >= 0;
  const email = people(told.filter((t) => has(t, "email")));
  const wa = people(told.filter((t) => has(t, "whatsapp")));
  const llamar = told.filter((t) => !(t.avisos || []).length);
  const parts = [];
  if (email) parts.push(Tn("admin.queue.cierre.aviso.email", email, null, "por email a {n} paciente", "por email a {n} pacientes"));
  if (wa) parts.push(Tn("admin.queue.cierre.aviso.whatsapp", wa, null, "por WhatsApp a {n} paciente", "por WhatsApp a {n} pacientes"));
  let html = "";
  if (parts.length) {
    html += '<p class="cw-done-note">' + esc(T("admin.queue.cierre.hecho.aviso_va", { canales: parts.join(T("admin.queue.cierre.aviso.y", null, " y ")) },
      "Se avisó {canales}.")) + "</p>";
  }
  if (!llamar.length) return html;
  const ahora = (t) => {
    const n = estado[t.id] === "movido" ? chosenMove(t, (choices || {})[t.id]) : null;
    const also = n ? placeChange(t, n) : "";
    return n ? "<b>" + esc(whenText(n.dia, n.hora)) + "</b>" + (also ? " " + esc(also) : "")
      : esc(T("admin.queue.cierre.hecho.cancelado", null, "Cancelado"));
  };
  // Whoever has a number is a call; whoever has none is a record to complete — never «llamar» by a
  // name with no number (round 5, 2026-11-27).
  const u = unreached(llamar);
  // A list where every turno was cancelled names the turno that is gone (what the desk says on the
  // phone), not «Cancelado» in each row — the panel's tables lift a repeated value out of the column.
  const last = (rows) => (rows.every((t) => estado[t.id] === "cancelado")
    ? { head: T("admin.queue.cierre.col.turno_cancelado", null, "Turno cancelado"), cell: (t) => esc(whenText(t.dia, t.hora)) }
    : { head: T("admin.queue.cierre.col.turno_nuevo", null, "Turno nuevo"), cell: ahora });
  // The titles count people, the rows are turnos: one person with two turnos is one call.
  const paciente = T("admin.queue.cierre.col.paciente", null, "Paciente");
  if (u.conTel.length) {
    const col = last(u.conTel);
    html += '<h3 class="cw-call-title">' + esc(Tn("admin.queue.cierre.hecho.llamar", u.people(u.conTel), null,
      "Sin aviso: llamar a {n} paciente", "Sin aviso: llamar a {n} pacientes")) + "</h3>"
      + table([paciente, T("admin.queue.cierre.col.telefono", null, "Teléfono"), col.head],
        u.conTel.map((t) => '<tr><td class="cw-who">' + person(t) + '</td><td class="cw-tel">' + telLink(u.of(t)) + '</td><td class="cw-new">' + col.cell(t) + "</td></tr>"));
  }
  const sinNumero = (rows, title) => {
    if (!rows.length) return;
    const col = last(rows);
    html += '<h3 class="cw-call-title cw-nocontact-title">' + esc(title) + "</h3>"
      + table([paciente, col.head],
        rows.map((t) => '<tr><td class="cw-who cw-nocontact">' + personCard(t) + '</td><td class="cw-new">' + col.cell(t) + "</td></tr>"));
  };
  sinNumero(u.conFicha, Tn("admin.queue.cierre.hecho.sin_contacto", u.people(u.conFicha), null,
    "{n} paciente sin teléfono: cargale un contacto en su ficha", "{n} pacientes sin teléfono: cargales un contacto en su ficha"));
  // Turnos the desk made with only a name: there is no record to complete.
  sinNumero(u.sinFicha, Tn("admin.queue.cierre.hecho.sin_ficha", u.people(u.sinFicha), null,
    "{n} paciente sin aviso ni teléfono", "{n} pacientes sin aviso ni teléfono"));
  return html;
}

export function resultadoHtml(done, pendientes, prop, choices) {
  const d = done || {};
  const fallan = (d.resultados || []).filter((r) => r.estado === "error").length;
  const lines = [];
  if (d.movidos) lines.push(Tn("admin.queue.cierre.hecho.movidos", d.movidos, null, "{n} turno movido", "{n} turnos movidos"));
  if (d.cancelados) lines.push(Tn("admin.queue.cierre.hecho.cancelados", d.cancelados, null, "{n} turno cancelado", "{n} turnos cancelados"));
  if (d.dejados) lines.push(Tn("admin.queue.cierre.hecho.dejados", d.dejados, null, "{n} queda como sobreturno", "{n} quedan como sobreturno"));
  const quedan = fallan + (pendientes || 0);
  return '<div class="cw-done">' + lines.map((l) => '<p class="cw-done-line">' + esc(l) + "</p>").join("")
    + avisadosHtml(d, prop, choices)
    + (fallan ? '<p class="cw-done-note cw-done-fail">' + esc(Tn("admin.queue.cierre.hecho.fallan", fallan, null,
      "{n} no se pudo mover: ese horario se ocupó recién.", "{n} no se pudieron mover: esos horarios se ocuparon recién.")) + "</p>" : "")
    + (quedan ? '<p class="cw-done-note">' + esc(Tn("admin.queue.cierre.hecho.quedan", quedan, null,
      "{n} sigue en Pendientes.", "{n} siguen en Pendientes.")) + ' <a href="/admin/solicitudes?reprogramar=1">'
      + esc(T("admin.queue.cierre.hecho.ver", null, "Ver Pendientes")) + "</a></p>" : "")
    + '</div><div class="cw-actions"><button type="button" class="btn btn-accent" data-cw="listo">'
    + esc(T("admin.queue.cierre.listo", null, "Listo")) + "</button></div>";
}

// `form` is the closing form as it stands: opened from one center, the title names that center
// until «En todos sus centros» is ticked (staff round 6 K2).
export function titleOf(step, prop, opts, form) {
  if (step === "cierre") {
    if (opts && opts.nombre && opts.centro && !(form && form.todos)) {
      return T("admin.queue.cierre.titulo_de_en", { nombre: opts.nombre, centro: opts.centro }, "Cerrar días de {nombre} en {centro}");
    }
    return opts && opts.nombre ? T("admin.queue.cierre.titulo_de", { nombre: opts.nombre }, "Cerrar días de {nombre}")
      : T("admin.queue.cierre.titulo", null, "Cerrar días");
  }
  if (step === "conflictos") {
    const n = conflicts(prop).length;
    return Tn("admin.queue.cierre.titulo_conflictos", n, null, "{n} turno para resolver", "{n} turnos para resolver");
  }
  if (step === "resultado") return T("admin.queue.cierre.titulo_hecho", null, "Listo");
  const turnos = (prop && prop.turnos) || [];
  const n = turnos.length;
  // Every turno is there because the hours changed (usability I5): the title says so.
  if (n && turnos.every((t) => t.causa === "horario")) {
    return Tn("admin.queue.cierre.titulo_horario", n, null, "{n} turno queda fuera del nuevo horario", "{n} turnos quedan fuera del nuevo horario");
  }
  return Tn("admin.queue.cierre.titulo_lista", n, null, "{n} turno para reprogramar", "{n} turnos para reprogramar");
}

/* ---------- the dialog ---------- */

export const css = `
.cw-dialog{width:min(760px,calc(100vw - 24px));max-height:calc(100vh - 32px);box-sizing:border-box;padding:20px 24px 24px;border:1px solid var(--border);border-radius:14px;background:var(--panel);color:var(--text);box-shadow:0 18px 60px rgba(0,0,0,.22);overflow:auto;}
.cw-dialog::backdrop{background:rgba(20,24,28,.42);}
.cw-head{display:flex;align-items:center;justify-content:space-between;gap:16px;margin:0 0 16px;}
.cw-head h2{margin:0;font-size:22px;line-height:1.2;text-wrap:balance;}
.cw-x{margin:-10px -12px -10px 0;}
.cw-row{display:flex;flex-wrap:wrap;align-items:flex-end;gap:8px 24px;margin:0 0 16px;}
.cw-radio{display:inline-flex;align-items:center;gap:8px;min-height:44px;font-size:16px;cursor:pointer;}
.cw-todos{margin:0 0 8px;}
.cw-field{display:flex;flex-direction:column;gap:4px;}
.cw-label{font-size:14px;font-weight:600;color:var(--text);}
.cw-form .hor-in,.cw-form .hor-sel,.cw-choice{font-size:16px;min-height:44px;}
.cw-motivo,.cw-choice{width:auto;max-width:100%;}
.cw-scroll{max-height:min(54vh,460px);overflow:auto;margin:0 0 16px;}
.cw-table{border-collapse:collapse;width:100%;}
.cw-table th{position:static;padding:0 24px 8px 0;white-space:nowrap;}
.cw-table td{padding:10px 24px 10px 0;border-top:1px solid var(--border);vertical-align:top;font-size:16px;line-height:1.35;}
.cw-table td:last-child,.cw-table th:last-child{padding-right:0;}
.cw-who{font-weight:600;}
.cw-was,.cw-now{white-space:nowrap;}
.cw-flag{color:var(--text);font-weight:600;}
.cw-flag::before{content:"";display:inline-block;width:8px;height:8px;border-radius:50%;background:var(--warn,#b45309);margin-right:8px;vertical-align:1px;}
.cw-tally{margin:0 0 8px;font-size:16px;}
.cw-notice{margin:0 0 8px;}
.cw-avisos{margin:0 0 6px;font-size:16px;line-height:1.4;}
.cw-callee{white-space:nowrap;}
.cw-notice .adm-wa-notice{margin:0 0 6px;}
.cw-sample{margin:4px 0 0;font-size:16px;}
.cw-sample summary{cursor:pointer;color:var(--accent);min-height:32px;display:inline-flex;align-items:center;}
.cw-sample-who{margin:8px 0 4px;}
.cw-sample-subject{margin:8px 0 4px;}
.cw-sample-text{white-space:pre-line;padding:12px 14px;border:1px solid var(--border);border-radius:10px;background:var(--bg,transparent);font-size:15px;line-height:1.45;max-height:260px;overflow:auto;}
.cw-msg{margin:0;min-height:22px;font-size:15px;color:var(--text);}
.cw-msg.is-error{color:var(--danger,#b3261e);}
.cw-actions{display:flex;justify-content:flex-end;margin-top:8px;}
.cw-actions .btn{min-height:44px;border-radius:var(--btn-radius,10px);}
.cw-done-line{margin:0 0 4px;font-size:20px;font-weight:600;}
.cw-done-note{margin:12px 0 0;font-size:16px;}
.cw-done-note a,.cw-tel a,.cw-avisos a,.cw-nocontact a{color:var(--accent);}
.cw-tel{white-space:nowrap;}
.cw-call-title{margin:20px 0 8px;font-size:16px;font-weight:600;line-height:1.3;}
.cw-done .cw-scroll{max-height:min(40vh,320px);margin-bottom:0;}
@media (max-width:600px){
.cw-dialog{padding:16px 16px 20px;}
.cw-head h2{font-size:20px;}
.cw-table thead{display:none;}
.cw-table tr{display:block;padding:12px 0;border-top:1px solid var(--border);}
.cw-table tbody tr:first-child{border-top:0;}
.cw-table td{display:block;padding:0 0 4px;border-top:0;white-space:normal;}
.cw-table td:empty{display:none;}
.cw-was[data-label]::before,.cw-now[data-label]::before{content:attr(data-label) " ";color:var(--hint-ink);font-weight:400;}
.cw-do{padding-top:6px;}
.cw-choice{width:100%;}
}
`;

let styled = false;
let current = null;

async function getJson(url) {
  const res = await fetch(url, { credentials: "same-origin" });
  if (!res.ok) throw new Error(String(res.status));
  return res.json();
}

function scopeQuery(scope) {
  const q = new URLSearchParams({ propuesta: "1" });
  if (scope && scope.medico_id) q.set("medico_id", scope.medico_id);
  if (scope && scope.servicio_id) q.set("servicio_id", scope.servicio_id);
  return API + "?" + q.toString();
}

function readForm(form) {
  const v = (name) => { const el = form.elements[name]; return el ? el.value : ""; };
  const modo = form.querySelector('input[name="cw-modo"]:checked');
  const todos = form.elements["cw-todos"];
  return { modo: modo ? modo.value : "dia", desde: v("cw-desde"), hasta: v("cw-hasta"), hora_desde: v("cw-hora-desde"),
    hora_hasta: v("cw-hora-hasta"), motivo: v("cw-motivo"), todos: todos ? todos.checked : true };
}

/* open({step, scope, nombre, centro, variosCentros, cerrar, onDone})
     centro  the name of the center the wizard was opened from: only it is closed unless
             «En todos sus centros» is ticked, and the title names it;
     step    "cierre" (the closing form first) or "lista" (the closure is already saved);
     scope   {medico_id} | {servicio_id} | none (every closure);
     cerrar  async (closure, {todos}) => saves the closure through the screen's own form; rejects on failure;
     onDone  called when the dialog closes after anything changed (the screen refreshes its counters).
   Resolves when the dialog closes, with {total} — 0 means the closure hit no turno and nothing was shown. */
export function open(opts) {
  const o = opts || {};
  if (current && current.open) current.close();
  if (!styled) {
    const style = document.createElement("style");
    style.textContent = css;
    document.head.appendChild(style);
    styled = true;
  }
  const dlg = document.createElement("dialog");
  dlg.className = "cw-dialog";
  dlg.innerHTML = '<div class="cw-head"><h2 class="cw-title" tabindex="-1"></h2><button type="button" class="cw-x hr-x" data-cw="x" aria-label="'
    + esc(T("admin.queue.cierre.cerrar_ventana", null, "Cerrar ventana")) + '"></button></div><div class="cw-body"></div>';
  document.body.appendChild(dlg);
  current = dlg;
  const body = dlg.querySelector(".cw-body");
  const state = { step: o.step || "lista", prop: null, choices: {}, form: { modo: "dia", motivo: "enfermedad", todos: !o.centro }, busy: false, changed: false, total: null };

  function paint() {
    // A choice repaints the step; the opened message sample stays open.
    const sampleOpen = !!body.querySelector(".cw-sample[open]");
    dlg.querySelector(".cw-title").textContent = titleOf(state.step, state.prop, o, state.form);
    if (state.step === "cierre") body.innerHTML = cierreHtml(state.form, o);
    else if (state.step === "lista") body.innerHTML = listaHtml(state.prop);
    else if (state.step === "conflictos") body.innerHTML = conflictosHtml(state.prop, state.choices);
    else body.innerHTML = resultadoHtml(state.done, state.pendientes, state.prop, state.choices);
    const sample = sampleOpen && body.querySelector(".cw-sample");
    if (sample) sample.open = true;
    dlg.scrollTop = 0;
  }
  function say(text, error) {
    const msg = body.querySelector(".cw-msg");
    if (!msg) return;
    msg.textContent = text || "";
    msg.classList.toggle("is-error", !!error);
  }
  const failText = () => T("admin.queue.cierre.error", null, "No se pudo completar. No se movió ningún turno sin confirmar; probá de nuevo.");

  async function loadProposal() {
    state.prop = await getJson(scopeQuery(o.scope));
    state.choices = defaultChoices(state.prop);
    state.total = state.prop.total || 0;
  }

  async function cerrar(form) {
    if (state.busy) return;
    state.form = readForm(form);
    const closure = closureOf(state.form);
    if (closure.error) { say(closure.error, true); return; }
    const button = form.querySelector('[data-cw="cerrar"]');
    state.busy = true; button.disabled = true;
    say(T("admin.queue.cierre.guardando", null, "Guardando el cierre…"));
    try {
      if (o.cerrar) await o.cerrar(closure, { todos: state.form.todos });
      state.changed = true;
      await loadProposal();
    } catch (e) {
      state.busy = false; button.disabled = false;
      say((e && e.cwMessage) || T("admin.queue.cierre.error_guardar", null, "No se pudo guardar el cierre. Revisá los datos y probá de nuevo."), true);
      return;
    }
    state.busy = false;
    if (!state.total) { dlg.close(); return; }     // a closure with no turno in it: nothing else to do
    state.step = "lista"; paint();
  }

  async function confirmar(button) {
    if (state.busy) return;
    const moves = movimientos(state.prop, state.choices);
    if (!moves.length) return;
    state.busy = true; button.disabled = true;
    say(T("admin.queue.cierre.moviendo", null, "Reprogramando…"));
    try {
      const res = await fetch(API, { method: "POST", credentials: "same-origin", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ movimientos: moves }) });
      let j = await res.json().catch(() => ({}));
      if (!res.ok) throw new Error(j.error || String(res.status));
      // Where the group move is a staff job: the same «Reprogramando…» until its answer.
      j = await Jobs.esperarTrabajo(j, Jobs.pedirJson);
      state.done = j;
      state.pendientes = tally(state.prop, state.choices).despues;
      state.changed = true;
      state.step = "resultado";
      state.busy = false;
      paint();
      // The screen behind re-reads what it shows of these turnos (a doctor's calendar, the request list,
      // the day strip): the outcome is never read over a calendar still holding the old minutes.
      document.dispatchEvent(new CustomEvent(MOVED_EVENT, { detail: j }));
    } catch (e) {
      state.busy = false; button.disabled = false;
      say(failText(), true);
    }
  }

  dlg.addEventListener("click", (ev) => {
    const b = ev.target.closest("[data-cw]");
    if (!b) return;
    const what = b.dataset.cw;
    if (what === "x" || what === "listo") dlg.close();
    else if (what === "conflictos") { state.step = "conflictos"; paint(); }
    else if (what === "confirmar") confirmar(b);
  });
  dlg.addEventListener("submit", (ev) => { ev.preventDefault(); if (ev.target.classList.contains("cw-form")) cerrar(ev.target); });
  dlg.addEventListener("change", (ev) => {
    const el = ev.target;
    if (el.name === "cw-modo") { state.form = readForm(el.form); paint(); return; }
    if (el.name === "cw-todos") {
      state.form = readForm(el.form);
      dlg.querySelector(".cw-title").textContent = titleOf(state.step, state.prop, o, state.form);
      return;
    }
    if (el.name === "cw-desde" && el.form.elements["cw-hasta"] && el.form.elements["cw-hasta"].value < el.value) {
      el.form.elements["cw-hasta"].value = el.value;
    }
    if (el.name === "cw-desde" || el.name === "cw-hasta") {
      const button = el.form.querySelector('[data-cw="cerrar"]');
      if (button) button.textContent = closeLabel(readForm(el.form));
    }
    if (el.dataset && el.dataset.cwChoice) {
      state.choices[el.dataset.cwChoice] = el.value;
      // Two patients never take the same minute: the other row that had it goes back to «later».
      const turnos = conflicts(state.prop);
      const mine = turnos.find((t) => String(t.id) === String(el.dataset.cwChoice));
      const pick = mine && chosenMove(mine, el.value);
      if (pick) {
        turnos.forEach((t) => {
          if (t === mine) return;
          const other = chosenMove(t, state.choices[t.id]);
          if (other && other.servicio_id === pick.servicio_id && other.dia === pick.dia && other.hora === pick.hora
            && same(other.medico, pick.medico)) state.choices[t.id] = "despues";
        });
      }
      paint();
      // The row was redrawn: the keyboard stays on the choice just made.
      const again = Array.from(body.querySelectorAll("[data-cw-choice]")).find((s) => s.dataset.cwChoice === el.dataset.cwChoice);
      if (again) again.focus();
    }
  });

  return new Promise((resolve) => {
    // `close()` on a dialog that never opened fires nothing, so the end is one function for both.
    let ended = false;
    function finish() {
      if (ended) return;
      ended = true;
      dlg.remove();
      if (current === dlg) current = null;
      const out = { total: state.total, done: state.done || null };
      if (state.changed && o.onDone) o.onDone(out);
      resolve(out);
    }
    dlg.addEventListener("close", finish);
    if (state.step === "cierre") { paint(); dlg.showModal(); return; }
    loadProposal().then(() => {
      if (!state.total) { finish(); return; }
      paint(); dlg.showModal();
    }).catch(finish);
  });
}
