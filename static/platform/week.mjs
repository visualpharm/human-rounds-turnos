/* static/platform/week.mjs — canonical weekly schedule renderer.
 *
 * Named ES-module exports only: no browser global, CommonJS wrapper, or
 * root-level twin. The module awaits its canonical Hours and I18n dependencies
 * before it can render, so a cold page never paints a Spanish/fallback grid
 * and later changes it after hydration.
 */
"use strict";

async function importDep(name, nodeUrl) {
  if (typeof window === "undefined") return import(nodeUrl);
  const url = window.SANA_STATIC && window.SANA_STATIC[name];
  if (!url) throw new Error("[static] " + name + " is not in window.SANA_STATIC");
  return import(url);
}

const [I18n, Hours] = await Promise.all([
  importDep("platform/i18n.mjs", new URL("./i18n.mjs", import.meta.url)),
  importDep("platform/hours.mjs", new URL("./hours.mjs", import.meta.url)),
]);

function T(key, vars, fallback) { return I18n.t(key, vars, fallback); }

function activeLang() {
  const page = typeof document !== "undefined" ? document
    : (typeof window !== "undefined" ? window.document : null);
  const html = page && page.documentElement;
  return String((html && html.getAttribute("lang")) || I18n.lang || "es").toLowerCase();
}

const DIAS = ["Lunes", "Martes", "Miércoles", "Jueves", "Viernes", "Sábado", "Domingo"];
const DAY_KEYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"];
const GETDAY = [1, 2, 3, 4, 5, 6, 0];

function dayName(pos) { return T("date.day." + DAY_KEYS[pos], null, DIAS[pos]); }
// «08:00», the one hour formatter of the patient site (hours.mjs), never a
// copy here (demo review 2026-11-16: «8:00» here, «08:00» everywhere else).
const fmt = Hours.hora;

function horas(list) {
  const sorted = (list || []).slice().sort((a, b) => a.start - b.start);
  // «08:00 (odontopediatría)»: who an opening is for stays next to it (round 21, J4)
  const nota = (op) => op.nota ? " (" + op.nota + ")" : "";
  return sorted.map((op) => (op.end != null ? Hours.ventana(op.start, op.end) : fmt(op.start)) + nota(op));
}

// One hour that opens and names no closing time: its line is the catalog's
// whole phrase, «Martes, a las 14:00» (`frase`).
function unaSola(list) { return (list || []).length === 1 && list[0].end == null; }

// A block as a phrase: «Lunes a viernes, de 8 a 12», and for one hour with no
// closing time the whole catalog entry `date.day_at` with its day and its hour
// as placeholders — the key the server says the same line from
// (site_schedule._line_phrase). Never a translated word glued to an hour: a
// language that says the hour first moves both pieces (round 27 review).
function frase(b, day, hours) {
  if (b.solo) return T("date.day_at", { day: day, time: hours }, "{day}, a las {time}");
  return day + ", " + hours;
}

// [0, 1, 2, 4] (Monday-first positions) -> "Lunes a miércoles y viernes":
// runs of three or more contract with "a", the rest are listed; Spanish
// lowercases every name after the first. Twin of the server's
// site_schedule._days_text, so the doctor card and this grid say it alike.
function diasTexto(pos) {
  const tramos = [];
  for (const p of pos) {
    const last = tramos[tramos.length - 1];
    if (last && p === last[last.length - 1] + 1) last.push(p);
    else tramos.push([p]);
  }
  // mid-phrase lowercase follows the language's own casing of a weekday, like
  // the server's _days_text and listing.mjs (Spanish/French yes, English/German
  // no — German has a day article and still capitalises, round 32, J7)
  const lower = Hours.lowersWeekdays();
  const nombre = (p, first) => {
    const n = dayName(p);
    return lower && !first ? n.charAt(0).toLowerCase() + n.slice(1) : n;
  };
  const partes = [];
  for (const t of tramos) {
    if (t.length >= 3) {
      partes.push(nombre(t[0], !partes.length) + " " + T("date.to", null, "a ").trim() + " " + nombre(t[t.length - 1], false));
    } else for (const p of t) partes.push(nombre(p, !partes.length));
  }
  if (partes.length === 1) return partes[0];
  return partes.slice(0, -1).join(", ") + " " + T("date.and", null, "y ").trim() + " " + partes[partes.length - 1];
}

// Only the days with hours, one line per set of hours: days with the same
// hours share a line whether they follow each other or not, lines in the
// order of their first day. A closed day has no line at all (the product
// owner, 2026-11-16: «when he does not see patients, show nothing»).
function bloques(week) {
  const porHoras = new Map();
  for (let i = 0; i < 7; i++) {
    const dia = (week || {})[GETDAY[i]];
    const hs = horas(dia);
    if (!hs.length) continue;
    const solo = unaSola(dia);
    const k = hs.join("|") + (solo ? "|solo" : "");
    if (!porHoras.has(k)) porHoras.set(k, { pos: [], horas: hs, solo });
    porHoras.get(k).pos.push(i);
  }
  // `solo` only on the block that is one: every other block keeps its shape
  return [...porHoras.values()].map((b) => Object.assign(
    { label: diasTexto(b.pos), horas: b.horas }, b.solo ? { solo: true } : null));
}

function esc(s) {
  return String(s == null ? "" : s).replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
}

// One card, one line per set of hours, «Lunes a viernes · 08:00 – 13:00»,
// the same lines as the doctor card (site_shell .mp-ag-l). Full width on a
// phone like the cards around it; capped on a wide screen, so one short line
// no longer sits in a box that spans 1440 (demo review 2026-11-16).
const CSS =
  ".sem-t{margin:30px 0 10px;font-size:var(--fs-body);font-weight:650;letter-spacing:-.01em;color:var(--text);}" +
  ".sem-grid{display:grid;gap:2px;box-sizing:border-box;max-width:30rem;" +
  "padding:14px 18px;border:1px solid var(--border);border-radius:13px;background:var(--panel);}" +
  ".sem-b{font-size:var(--fs-body);line-height:1.45;color:var(--text);}" +
  // Hours are key data: full ink (hr-patient r2 #3).
  ".sem-h{font-variant-numeric:tabular-nums;white-space:nowrap;}";

function ensureCss(doc) {
  if (doc.getElementById("sem-css")) return;
  const style = doc.createElement("style");
  style.id = "sem-css";
  style.textContent = CSS;
  doc.head.appendChild(style);
}

function render(el, parseSchedule = Hours.parse) {
  if (!el || typeof parseSchedule !== "function") return false;
  const week = parseSchedule(el.getAttribute("data-horario"));
  if (!week) return false;
  const bs = bloques(week);
  if (!bs.length) return false;
  ensureCss(el.ownerDocument);
  const titulo = el.getAttribute("data-titulo");
  // the dot sticks to the text before it: a wrapped line never opens with «·»
  el.innerHTML = (titulo ? '<h2 class="sem-t">' + esc(titulo) + "</h2>" : "") +
    '<div class="sem-grid">' +
    // the phrase is the catalog's: its own text is escaped, then the two
    // pieces take their markup
    bs.map((b) => '<div class="sem-b">' + esc(frase(b, "\u0001", "\u0002"))
      .replace("\u0001", () => '<span class="sem-d">' + esc(b.label) + "</span>")
      .replace("\u0002", () => '<span class="sem-h">' + esc(b.horas.join(", ")) + "</span>") +
      "</div>").join("") +
    "</div>";
  return true;
}

function init(root) {
  root = root || (typeof document !== "undefined" ? document : null);
  if (!root || !root.querySelectorAll) return 0;
  let rendered = 0;
  for (const el of root.querySelectorAll("[data-semana]")) if (render(el)) rendered++;
  return rendered;
}

function boot() {
  if (typeof document === "undefined") return;
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", () => init(), { once: true });
  else init();
}

boot();

export { CSS, activeLang, bloques, init, render };
