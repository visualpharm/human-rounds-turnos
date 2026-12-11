/* admin-pendientes.mjs — «Pendientes»: the one strip at the top of Solicitudes that says what asks for
   an action (hospital meeting 2026-11-25).

   Two counters, only the non-zero ones:
     «Por confirmar N»   — requests waiting for the desk (the list below is exactly those),
     «Para reprogramar N» — approved turnos whose doctor's agenda is now closed (cierre, bloqueo, day off).
   «Para reprogramar» opens the list of those turnos (a row opens the doctor's upcoming turnos, the
   existing card) and «Reprogramar todos» opens the closing wizard (admin-close-wizard.mjs) on its
   distribution step: the same flow the desk gets right after closing days in a doctor or a service,
   here for the closures that did not come from the panel (HSI, the sync) or were left for later.
   `?reprogramar=1` opens the list straight away. The server decides; nothing here moves a turno
   without the desk's confirmation. */

const I18n = await (async () => {
  const url = window.SANA_STATIC && window.SANA_STATIC["platform/i18n.mjs"];
  return url ? import(url) : null;
})();

function T(key, vars, fallback) {
  const text = I18n && I18n.t ? I18n.t(key, vars, fallback) : fallback;
  return vars ? Object.keys(vars).reduce((s, k) => s.split("{" + k + "}").join(String(vars[k])), text) : text;
}

function esc(v) {
  return String(v == null ? "" : v).replace(/[&<>"']/g, (c) =>
    ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}

const css = `
.pend-strip{display:flex;flex-wrap:wrap;align-items:center;gap:8px 18px;margin:0 0 14px;}
.pend-strip[hidden]{display:none;}
.pend-count{appearance:none;border:0;background:transparent;padding:6px 0;font:600 16px/1.3 var(--font);color:var(--text);cursor:pointer;}
.pend-count b{font-size:20px;margin-right:4px;}
.pend-count[aria-expanded="true"]{color:var(--accent);}
.pend-all{margin-left:auto;}
.pend-list{margin:0 0 16px;padding:0;list-style:none;border-top:1px solid var(--border);}
.pend-list[hidden]{display:none;}
.pend-row{display:flex;flex-wrap:wrap;gap:2px 12px;align-items:baseline;padding:10px 0;border-bottom:1px solid var(--border);}
.pend-row .pend-when{font-weight:600;min-width:112px;}
.pend-row a{color:var(--accent);}
.pend-row .pend-sub{flex-basis:100%;color:var(--hint-ink);font-size:14px;}
#sol-pendientes,#sol-pendientes-list{padding-left:16px;padding-right:16px;}
#sol-pendientes{padding-top:12px;}
@media (max-width:520px){.pend-all{margin-left:0;}}
`;

let data = { turnos: [], total: 0, sin_lugar: 0 };
let porConfirmar = 0;
let listOpen = false;

function whenText(dia, hora) {
  const [y, m, d] = String(dia).split("-").map(Number);
  const date = new Date(Date.UTC(y, m - 1, d, 12));
  const lang = (document.documentElement.lang || "es").slice(0, 2);
  const wd = new Intl.DateTimeFormat(lang, { weekday: "short", day: "numeric", month: "short", timeZone: "UTC" }).format(date);
  return wd + " " + hora;
}

function placeText(t) {
  return [t.servicio, t.medico, t.centro].filter(Boolean).join(", ");
}

async function getJson(url) {
  const res = await fetch(url, { credentials: "same-origin" });
  if (!res.ok) throw new Error(String(res.status));
  return res.json();
}

// The strip asks only for the NUMBER on load; the list (names, an access-log row each) when it is opened,
// and the proposals (availability queries) only when the wizard opens.
async function refresh(lista) {
  const empty = { turnos: [], total: 0, sin_lugar: 0 };
  try {
    if (lista || listOpen) {
      data = await getJson("/api/admin/requests/group-reschedule").catch(() => empty);
    } else {
      const c = await getJson("/api/admin/requests/group-reschedule?solo=total").catch(() => ({ total: 0 }));
      data = { turnos: [], total: Number(c.total) || 0, sin_lugar: 0 };
    }
  } catch (e) { /* the strip simply stays hidden */ }
  render();
}

function bandSettled() {
  const sec = document.getElementById("sec-solicitudes");
  return !sec || !sec.getAttribute || sec.getAttribute("data-disclosure") !== "loading";
}

// No counter over the list it counts (critical review 2026-11-08, A2/F5): while the list below is
// the pending requests themselves (the state filter on «Pendientes», shown, folded behind the
// phone's funnel or pruned on a doctor's screen), the strip does not say «N Por confirmar». On
// another state it does: there the pending ones are not on screen.
function filterSaysPending() {
  const sel = document.getElementById("f-estado");
  return !!sel && sel.value === "pendiente";
}

// The screen also sets the filter from its own handlers (a shortcut, a restored preference): the
// strip is redrawn only when the answer changed, read once those handlers have run.
let filterSaid = false;
let recheckTimer = null;
function recheckFilter() {
  if (recheckTimer) return;
  recheckTimer = setTimeout(() => {
    recheckTimer = null;
    if (filterSaysPending() !== filterSaid) render();
  }, 0);
}

function render() {
  const strip = document.getElementById("sol-pendientes");
  const list = document.getElementById("sol-pendientes-list");
  if (!strip || !list) return;
  const reprog = data.total || 0;
  // Drawn only once the screen's filter band has settled (data-disclosure leaves «loading»): drawn
  // before, it jumped ~160px down under the arriving filters and a click on «Reprogramar todos» missed
  // (usability, 2026-11-26).
  filterSaid = filterSaysPending();
  const confirmar = filterSaid ? 0 : porConfirmar;
  strip.hidden = !bandSettled() || !(confirmar || reprog);
  const parts = [];
  if (confirmar) {
    parts.push('<button type="button" class="pend-count" data-pend="confirmar"><b>' + porConfirmar + "</b>"
      + esc(T("admin.queue.pendientes.por_confirmar", null, "Por confirmar")) + "</button>");
  }
  if (reprog) {
    parts.push('<button type="button" class="pend-count" data-pend="reprogramar" aria-expanded="' + listOpen
      + '" aria-controls="sol-pendientes-list"><b>' + reprog + "</b>"
      + esc(T("admin.queue.pendientes.para_reprogramar", null, "Para reprogramar")) + "</button>");
    parts.push('<button type="button" class="btn btn-accent pend-all" data-pend="todos">'
      + esc(T("admin.queue.pendientes.reprogramar_todos", { n: reprog }, "Reprogramar todos ({n})")) + "</button>");
  }
  strip.innerHTML = parts.join("");
  list.hidden = strip.hidden || !(listOpen && reprog);
  list.innerHTML = (data.turnos || []).map((t) => {
    const who = t.medico_id
      ? '<a href="/admin/solicitudes?medico=' + encodeURIComponent(t.medico_id) + '&estado=aprobada&proximos=1">' + esc(t.paciente) + "</a>"
      : esc(t.paciente);
    return '<li class="pend-row"><span class="pend-when">' + esc(whenText(t.dia, t.hora)) + "</span>" + who
      + '<span class="pend-sub">' + esc(placeText(t)) + "</span></li>";
  }).join("");
}

// The wizard is loaded when it is asked for: the strip itself costs one small request per screen.
let opening = false;
async function openWizard() {
  const url = window.SANA_STATIC && window.SANA_STATIC["platform/admin-close-wizard.mjs"];
  if (!url || opening) return;
  opening = true;
  try {
    const Wizard = await import(url);
    await Wizard.open({ step: "lista", onDone: () => refresh() });
  } finally {
    opening = false;
  }
}

function boot() {
  const strip = document.getElementById("sol-pendientes");
  if (!strip) return;
  const style = document.createElement("style");
  style.textContent = css;
  document.head.appendChild(style);
  strip.addEventListener("click", (ev) => {
    const b = ev.target.closest("[data-pend]");
    if (!b) return;
    if (b.dataset.pend === "todos") openWizard();
    else if (b.dataset.pend === "reprogramar") { listOpen = !listOpen; if (listOpen) refresh(true); else render(); }
    else if (b.dataset.pend === "confirmar") {
      const list = document.getElementById("list");
      if (list) list.scrollIntoView({ behavior: "smooth", block: "start" });
    }
  });
  if (new URLSearchParams(location.search).get("reprogramar") === "1") listOpen = true;
  // «Por confirmar» is the number the screen already counts (admin-app.js counts() announces it).
  porConfirmar = Number(window.SANA_PEND_COUNT) || 0;
  document.addEventListener("sana:pendientes", (ev) => { porConfirmar = Number(ev.detail && ev.detail.n) || 0; render(); recheckFilter(); });
  document.addEventListener("change", recheckFilter);
  document.addEventListener("click", recheckFilter);
  // The wizard moved turnos: the count and the open list are read again while its last step is still up.
  document.addEventListener("sana:turnos-movidos", () => refresh());
  const sec = document.getElementById("sec-solicitudes");
  if (sec && typeof MutationObserver === "function" && !bandSettled()) {
    const mo = new MutationObserver(() => { if (bandSettled()) { mo.disconnect(); render(); } });
    mo.observe(sec, { attributes: true, attributeFilter: ["data-disclosure"] });
  }
  refresh();
}

if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", boot);
else boot();

export { refresh };
