/* static/platform/listing.mjs — unique listing/table engine for the patient
   site. Pages pass {cols, rows, options}; this module draws the columns.

   Canonical ES module (audit rows 1.1/4.1). Named exports; no browser
   global, no classic twin, no CommonJS wrapper. Lives under
   static/platform/ and is loaded through window.SANA_STATIC /
   sanaImportStatic. Top-level await on platform/i18n.mjs, hours.mjs,
   dates.mjs and platform/search.mjs so a consumer that awaits this
   module also awaits those dependencies — T() is live, walk-in enrichment
   uses Hours, popularity ranking uses Search, and date labels use Dates
   from the first render. Never fall back to unsorted rows or raw
   translation keys.

   Reglas (skills table-design + patient-flow-design + ui-rules):
   - un dato por celda; valores cortos en una sola línea;
   - orden canónico entidad-primero (responsable del producto, 2026-07-12): entidad · contexto ·
     centro · Orden · Próxima disponibilidad (la pastilla ES el botón cuando
     hay turno reservable; texto verde plano "Abre..." cuando es walk-in);
   - reservable SIEMPRE antes que walk-in en el sort por próxima (tiers ORDEN);
   - columna uniforme (todas las filas dicen el mismo texto genérico) colapsa
     a UNA nota al pie de la lista (responsable del producto, 2026-07-12) — ver colapsoUniforme;
   - encabezados SIEMPRE ordenables (responsable del producto, 2026-07-11); >15 filas → búsqueda; filtros perfilados
     (público/sexo/facetas) pre-cargados desde la cuenta;
   - links con estilo de link, pills sólo para estado/tags, texto ≥16px.

   Uso servidor: <div data-listado><div class="lst-slot"></div>
     <script>fitPlaceCols, cut from this file (see its marks)</script>
     <script type="application/json" class="lst-data">{…}</script></div>
     + <script type="module" src="…/listing.<hash>.mjs"></script>
   Uso cliente:  import { render } from the fingerprinted module URL */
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

var I18n = await importDep("platform/i18n.mjs", new URL("./i18n.mjs", import.meta.url));
var Hours = await importDep("platform/hours.mjs", new URL("./hours.mjs", import.meta.url));
var Dates = await importDep("platform/dates.mjs", new URL("./dates.mjs", import.meta.url));
var Search = await importDep("platform/search.mjs", new URL("./search.mjs", import.meta.url));
// The block below ships inside pages in every language, comments included:
// they name no button label or other visible copy (test_servicio_info).
// pair-fit:start — site_shell inlines this block, as is, into a page whose
// server markup already holds a list, so the pair fits before this module
// arrives; one run per page (the flag).
// The time and the more-times button never take two lines (the product owner,
// 2026-11-18). Where the pair is wider than its row (a 320px phone, German
// or Ukrainian at 390) the time button says the bare date of its data-bare
// (weekday, day, hour), and if that is still too wide both buttons give up some
// side padding (.lst-timecell--tight). Measured with the full label on,
// again when the list's box changes width (the chat panel narrows the page
// with no window resize), on every row a render adds, and once the web font
// is in.
(function () {
  if (typeof window === "undefined" || typeof document === "undefined" ||
      !document.documentElement || typeof document.querySelectorAll !== "function" ||
      window.__stzPairFit) return;
  window.__stzPairFit = true;
  function over(cell) { return cell.scrollWidth > cell.clientWidth + 1; }
  function fit(cell) {
    var a = cell.querySelector(":scope>a.lst-time[data-bare]");
    if (!a) return;
    if (a.hasAttribute("data-full")) {
      a.textContent = a.getAttribute("data-full");
      a.removeAttribute("data-full");
    }
    cell.classList.remove("lst-timecell--tight");
    if (!over(cell)) return;
    a.setAttribute("data-full", a.textContent);
    a.textContent = a.getAttribute("data-bare");
    if (over(cell)) cell.classList.add("lst-timecell--tight");
  }
  // line-fit: the comma between two pieces of a stacked row belongs to the
  // piece after it (listing.css) and a piece that opens a line has none. The
  // row's clip hides it where a line starts at the row's edge; this marks
  // every such piece (.lst-ls), wherever its line starts. A piece opens a
  // line when the last box of the cell drawn before it is not on its line.
  // Every row's boxes are READ first and the classes written after, in one
  // pass: a write between two reads makes the browser lay the page out again
  // for each row. A row with no box (filtered out, folded) is measured when
  // it is shown: its marks are from the layout it was last seen in.
  // line-fit:start
  function lineMarks(tr) {
    var before = null, marks = [], drawn = false;
    Array.prototype.forEach.call(tr.children, function (td) {
      var boxes = Array.prototype.filter.call(td.getClientRects(), function (b) { return b.width > 0; });
      if (!boxes.length) return;
      drawn = true;
      if (td.matches("td.lst-td-sub,td.lst-col-orden")) {
        var a = boxes[0];
        marks.push([td, !before || Math.min(before.bottom, a.bottom) - Math.max(before.top, a.top) < 4 ||
          before.right > a.left + 1]);
      }
      before = boxes[boxes.length - 1];
    });
    return drawn ? marks : null;
  }
  var unseen = typeof IntersectionObserver === "function" ? new IntersectionObserver(function (entries) {
    var shown = [];
    entries.forEach(function (e) {
      if (!e.isIntersecting) return;
      unseen.unobserve(e.target);
      shown.push(e.target);
    });
    if (shown.length) lineStarts(shown, true);
  }) : null;
  function lineStarts(rows, shownNow) {
    var read = Array.prototype.map.call(rows, lineMarks);
    read.forEach(function (marks, i) {
      if (!marks) {
        if (unseen && !shownNow) unseen.observe(rows[i]);
        return;
      }
      marks.forEach(function (m) { m[0].classList.toggle("lst-ls", m[1]); });
    });
  }
  // line-fit:end
  var widths = new WeakMap();
  var ro = window.ResizeObserver ? new ResizeObserver(function (entries) {
    entries.forEach(function (e) {
      var w = Math.round(e.contentRect.width);
      if (widths.get(e.target) === w) return;
      widths.set(e.target, w);
      Array.prototype.forEach.call(e.target.querySelectorAll(".lst-timecell"), fit);
      lineStarts(e.target.querySelectorAll(".lst-table tbody tr"));
    });
  }) : null;
  function watch(box) {
    // the list's box: its width follows the page, not the label it holds
    if (ro && box && !widths.has(box)) { widths.set(box, -1); ro.observe(box); }
  }
  function take(root) {
    var cells = root.matches && root.matches(".lst-timecell") ? [root] : root.querySelectorAll(".lst-timecell");
    Array.prototype.forEach.call(cells, function (cell) {
      fit(cell);
      watch(cell.closest(".lst-scroll") || cell.parentNode);
    });
    var row = root.closest && root.closest(".lst-table tbody tr");
    var rows = row ? [row] : root.querySelectorAll(".lst-table tbody tr");
    lineStarts(rows);
    Array.prototype.forEach.call(rows, function (tr) {
      watch(tr.closest(".lst-scroll") || tr.parentNode);
    });
  }
  take(document);
  if (!ro) window.addEventListener("resize", function () { take(document); });
  if (window.MutationObserver) {
    new MutationObserver(function (records) {
      records.forEach(function (r) {
        Array.prototype.forEach.call(r.addedNodes, function (n) { if (n.nodeType === 1) take(n); });
      });
    }).observe(document.documentElement, { childList: true, subtree: true });
  }
  if (document.fonts && document.fonts.ready) document.fonts.ready.then(function () { take(document); });
})();
// pair-fit:end
// What the list shows, above how many rows: a search box of its own and, on a
// phone, a sort select. The server draws the same table (app/patient_web/
// site_listing_render.py keeps the same two numbers, pinned equal by
// tests/test_listing_ssr_numbers.py) — this is the one place the module reads.
// <fit-place-cols> — the server inlines this block, verbatim, as a classic
// script right after each table it draws (site_listing.py), so the first
// paint already carries the measured one-line classes and adopting the table
// changes nothing: a guess from the names' length alone put «Más horarios»
// under the button whenever the time cell named a later day (every evening),
// and the rows jumped once this module measured (2026-11-18). Self-contained:
// DOM only, no state of this module.
function fitPlaceCols(tbl) {
  var cols = ["area", "centro", "lugar"];
  cols.forEach(function (c) { tbl.classList.remove("lst-nw-" + c); });
  // A section's columns have fixed widths: a one-line place would run over
  // its neighbour instead of widening the table.
  if (tbl.classList.contains("lst-table--sec")) return;
  // The CSS sits in the desktop media query; beside the open chat the
  // page's container query may stack the rows at that window width.
  if (!window.matchMedia || !window.matchMedia("(min-width:1121px)").matches ||
      getComputedStyle(tbl).display !== "table") return;
  var box = tbl.parentNode;
  // The text height of every other cell: a neighbour that wraps to give a
  // place its line must leave the row's height as it was.
  var others = tbl.querySelectorAll("tbody td:not(.lst-col-area):not(.lst-col-centro):not(.lst-col-lugar)");
  var range = document.createRange();
  var heights = function () {
    return Array.prototype.map.call(others, function (td) {
      range.selectNodeContents(td);
      return range.getBoundingClientRect().height;
    });
  };
  var base = heights();
  cols.forEach(function (c) {
    if (!tbl.querySelector("tbody td.lst-col-" + c)) return;
    tbl.classList.add("lst-nw-" + c);
    // Only the one-line class is measured: the gutters are the table's own
    // (10px, CSS), never a class the server's first paint lacks. Kept while
    // no row grew and the table stays in its box.
    var now = heights();
    var grew = now.some(function (h, i) { return h > base[i] + 1; });
    if (grew || box.scrollWidth > box.clientWidth + 1) tbl.classList.remove("lst-nw-" + c);
    else base = now;
  });
}
// The sheet is in: Chrome sets `link.sheet` on load, Firefox at once, its
// cssRules throwing InvalidAccessError until the load (a cross-origin sheet
// throws SecurityError for good: loaded, only unreadable).
function cssReady(link) {
  var sheet = link.sheet;
  if (!sheet) return false;
  try { return !!sheet.cssRules; } catch (e) { return !!e && e.name === "SecurityError"; }
}
// </fit-place-cols>

var METRICS = {
  "rules": {"searchAbove": 15, "phoneSortAbove": 5}
};
function T(key, vars, fallback) {
  return I18n ? I18n.t(key, vars, fallback) : (fallback || key);
}
  function esc(s) {
    return String(s == null ? "" : s).replace(/[&<>"]/g, function (c) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c];
    });
  }
  // robots.txt closes /service/*/book: a link to a booking step is drawn
  // rel=nofollow (twin of nofollow() in site_listing_render.py).
  function nofollow(href) {
    return href && String(href).indexOf("/book") >= 0 ? ' rel="nofollow"' : "";
  }
  function norm(s) {
    return String(s || "").toLowerCase().normalize("NFD").replace(/[̀-ͯ]/g, "");
  }
  // Ancho real de un texto en la tipografía de un control (canvas: no toca el
  // DOM ni fuerza reflow por medición).
  var _mctx = null;
  function textWidth(txt, font) {
    if (!_mctx) _mctx = document.createElement("canvas").getContext("2d");
    _mctx.font = font;
    return _mctx.measureText(String(txt || "")).width;
  }
  function ageFrom(iso) {
    var m = /^(\d{4})-(\d{2})-(\d{2})/.exec(String(iso || ""));
    if (!m) return null;
    var b = new Date(+m[1], +m[2] - 1, +m[3]), n = new Date();
    var a = n.getFullYear() - b.getFullYear();
    if (n.getMonth() < b.getMonth() || (n.getMonth() === b.getMonth() && n.getDate() < b.getDate())) a--;
    return a >= 0 && a < 130 ? a : null;
  }
  // "hoy" por el reloj de la instalación (el mismo que usa Dates.corta para Hoy/Mañana),
  // como Date local a medianoche; sin dates.mjs, el del navegador.
  function hoyInstalacion() {
    var h = /^(\d{4})-(\d{2})-(\d{2})$/.exec(
      (Dates && Dates.hoyIsoInstalacion && Dates.hoyIsoInstalacion()) || "");
    return h ? new Date(+h[1], +h[2] - 1, +h[3]) : new Date();
  }
  // días de espera hasta una fecha ISO (0 = hoy, 1 = mañana); null si no parsea
  function diasHasta(iso) {
    var m = /^(\d{4})-(\d{2})-(\d{2})/.exec(String(iso || ""));
    if (!m) return null;
    var n = hoyInstalacion();
    return Math.round((new Date(+m[1], +m[2] - 1, +m[3]) -
      new Date(n.getFullYear(), n.getMonth(), n.getDate())) / 864e5);
  }
  // The short date the public site offers, inside a sentence: «mañana, 08:00»
  // / «el vie 20, 08:00» / «el mié 2 dic, 08:00» (es), «tomorrow, 08:00» /
  // «Fri 20, 08:00» (en). A day of the next six goes without its month, as on
  // the doctor's and the service's button (ui review 2026-11-16: one month
  // rule on the whole site). «Hoy» / «Mañana» go lower in every language —
  // same criterion as withWeekdayArticle. Twin of
  // site_schedule._short_date_in_phrase (review 2026-11-15, P21).
  function fechaEnFrase(iso, hora, sinArticulo) {
    var corta = Dates && (Dates.cortaSemana || Dates.corta);
    if (!corta) return "";
    var label = corta(iso, hora);
    if (!label) return "";
    var hoy = T("date.today", null, "Hoy"), man = T("date.tomorrow", null, "Mañana");
    var low = label.charAt(0).toLowerCase() + label.slice(1);
    // «Hoy, 08:00» — or «今日 08:00»: ja/zh put a space before the hour
    var rel = function (w) { return label === w || label.indexOf(w + ",") === 0 || label.indexOf(w + " ") === 0; };
    if (rel(hoy) || rel(man)) return low;
    if (!T("date.article", null, "el")) return label;
    // the weekday lowered only where the catalog writes it so mid-phrase
    // (es «el vie 20», de «am Fr. 20») — as _friendly_date_in_phrase
    if (String(T("date.tomorrow_dated", null, "Mañana, {day_lower} {n}")).indexOf("{day_lower}") < 0) low = label;
    // after a preposition of the phrase's own the date goes bare (code
    // review of round 50, R2)
    if (sinArticulo) return low;
    return T("date.weekday_with_article", { day: low }, "el " + low);
  }
  // «Sacar el vie 20, 08:00» — the one booking button of a list row.
  function fechaCorta(iso, hora) {
    var w = fechaEnFrase(iso, hora);
    return w ? T("listing.book_verb", null, "Sacar") + " " + w : "";
  }
  // «Vie 20, 08:00» — the same button where «Sacar …» would push «Más
  // horarios» past the row (a 320px phone, German or Ukrainian at 390): the
  // pair stays on one row and the button says less (2026-11-18). Twin of
  // site_listing_render._fecha_sola; swapped in by site_shell _FIT_JS.
  function fechaSola(iso, hora) {
    var corta = Dates && (Dates.cortaSemana || Dates.corta);
    return (corta && corta(iso, hora)) || "";
  }
  // «08:00» → «8», «08:30» → «8:30»: an hour inside a phrase, as the
  // hospital writes it (twin of format.py _hour_short).
  function horaBreve(h) {
    var m = /^(\d{1,2}):(\d{2})$/.exec(String(h == null ? "" : h).trim());
    return !m ? String(h == null ? "" : h) : m[2] === "00" ? String(+m[1]) : +m[1] + ":" + m[2];
  }
  // The next walk-in window as ONE phrase: «Hoy de 18 a 21», «Mañana de 8 a
  // 12»; a sign with no closing hour, «Hoy desde las 16»; no hour, the day.
  // Never «Abre …» (the product owner, 2026-12-01). Twin of
  // site_listing_render.walkin_window().
  function walkinWindow(dia, desde, hasta) {
    if (!desde) return dia;
    var d = horaBreve(desde);
    if (!hasta) return T("listing.walkin.window_from", { day: dia, desde: d, desde_hm: desde }, "".concat(dia, " desde las ", d));
    var h = horaBreve(hasta);
    return T("listing.walkin.window", { day: dia, desde: d, hasta: h, desde_hm: desde, hasta_hm: hasta },
      "".concat(dia, " de ", d, " a ", h));
  }
  // The day's name where dates.mjs is missing (same index as Date.getDay(),
  // 0 = Sunday). Every T() with a literal key and fallback so
  // i18n-fallbacks.test.mjs checks this call site too.
  function diaNombre(i) {
    return [
      T("date.day.sun", null, "Domingo"),
      T("date.day.mon", null, "Lunes"),
      T("date.day.tue", null, "Martes"),
      T("date.day.wed", null, "Miércoles"),
      T("date.day.thu", null, "Jueves"),
      T("date.day.fri", null, "Viernes"),
      T("date.day.sat", null, "Sábado")
    ][i];
  }
  // What a closed walk-in sign says about its next opening, from hours.mjs
  // estado(): {iso, hora, dow}. ONE way to say it (the product owner,
  // 2026-12-01): the day the booking buttons write and the hours to come in
  // — «Hoy de 18 a 21» / «Vie 20 de 8 a 12» — never «Abre …». e.fecha comes
  // from the monthly recurrences and from a weekly opening 7+ days away
  // (holidays on the way); otherwise the date is today + off. Twin of
  // site_listing_render.walkin_state(); tests/copy-lint.test.mjs compares
  // the two on every walk-in sign of the example pack.
  // The day of the next walk-in window: the booking buttons' short date
  // («Hoy», «Lun 7»), and tomorrow with its weekday and number plus the
  // separator the short date puts before an hour («Mañana, viernes 4,»;
  // ja/zh none) — a bare «Mañana de 8 a 13» read as «mornings» (usability
  // round 35, F8). Twin of site_listing_render._walkin_day.
  // the separator before an hour only when an hour follows (code review of
  // round 35, finding 7): «Mañana, viernes 4», never «Mañana, viernes 4,»
  function diaWalkin(iso, conHoraDespues) {
    var corta = fechaSola(iso, "");
    if (!corta || corta !== T("date.tomorrow", null, "Mañana") || !Dates || !Dates.diaFechado) return corta;
    if (!conHoraDespues) return Dates.diaFechado(iso);
    var conHora = fechaSola(iso, "0");
    return Dates.diaFechado(iso) + conHora.slice(corta.length, -1).replace(/\s+$/, "");
  }
  function walkinAbre(e, hoy) {
    var iso = e.fecha;
    if (!iso) {
      var d = new Date(hoy.getFullYear(), hoy.getMonth(), hoy.getDate() + e.off);
      iso = d.getFullYear() + "-" + String(d.getMonth() + 1).padStart(2, "0") +
        "-" + String(d.getDate()).padStart(2, "0");
    }
    var hora = e.min == null ? "" : Hours.hora(e.min);
    var dia = diaWalkin(iso, !!hora) || (e.off === 0 ? T("date.today", null, "Hoy")
      : e.off === 1 ? T("date.tomorrow", null, "Mañana") : diaNombre(e.dia));
    var dow = walkinWindow(dia, hora, hora && e.fin != null ? Hours.hora(e.fin) : "");
    // only noted hours ahead: who they are for (round 21, J4)
    if (e.nota) dow += " (" + e.nota + ")";
    // every closed day it skipped, in date order (usability round 37, J8;
    // round 50, J1); a long run of them as one range (code review of round
    // 50, R2)
    var cerrados = saltados(e, hoy);
    if (cerrados.length) dow = cerradosTexto(cerrados) + "; " + dow;
    return { iso: iso, hora: hora, dow: dow };
  }
  // From how many closed days in a row a run reads as one range, «Lun 7
  // cerrado hasta el vie 25 dic» (code review of round 50, R2: a three-week
  // leave printed fifteen «cerrado» parts); fewer stay named one by one.
  // Twin of site_listing_render._RANGE_FROM.
  var RANGO_DESDE = 3;
  // Consecutive closed days a reading skipped, in date order, as the listing
  // says them. Twin of site_listing_render._closed_run.
  function cerradosTexto(isos) {
    if (isos.length < RANGO_DESDE) return isos.map(function (s) {
      var cerrado = diaWalkin(s, false);
      return T("listing.walkin.closed_day", { day: cerrado }, "".concat(cerrado, " cerrado"));
    }).join("; ");
    var fin = isos[isos.length - 1];
    var dia = diaWalkin(isos[0], false), hasta = fechaEnFrase(fin);
    return T("listing.walkin.closed_through", { day: dia, last: hasta, last_date: fechaEnFrase(fin, undefined, true) },
      "".concat(dia, " cerrado hasta ", hasta));
  }
  // The closed days a reading skipped (Hours.estado `saltas`, else its one
  // `salta`), as ISO dates in date order. Twin of
  // site_listing_render._skipped_days.
  function saltados(e, hoy) {
    var offs = e.saltas != null ? e.saltas : e.salta != null ? [e.salta] : [];
    return offs.map(function (o) {
      var s = new Date(hoy.getFullYear(), hoy.getMonth(), hoy.getDate() + o);
      return s.getFullYear() + "-" + String(s.getMonth() + 1).padStart(2, "0") +
        "-" + String(s.getDate()).padStart(2, "0");
    });
  }
  // A walk-in open now, in the listing's words — the ONE builder of the label
  // every cell prints: «Abierta las 24 horas» for a sign open round the clock
  // (`siempre`, usability round 37, J1), else «Atiende ahora» and its closing
  // hour. `p`: {siempre, hasta} (hasta already «13:00»). Twin of
  // site_listing_render.walkin_open_text.
  function abiertaPartes(p) {
    if (p.siempre) return [T("listing.walkin.open_24h", null, "Abierta las 24 horas"), ""];
    return [T("listing.walkin.open_now", null, "Atiende ahora"),
      p.hasta ? T("listing.walkin.until", { hora: p.hasta }, "hasta las " + p.hasta) : ""];
  }
  function abiertaTexto(p) {
    var a = abiertaPartes(p || {});
    return a[0] + (a[1] ? " " + a[1] : "");
  }
  // The walk-in sign read once (usability round 36, J4): {e, otros} — the
  // window of the group `pide(nota)` asks for when the sign has one, else the
  // sign's own window and the next window of each other group its hours are
  // for («odontopediatría»): a parent read «Hoy» from the adults' morning.
  // Twin of site_listing_render.walkin_state; null when it is no schedule.
  function walkinLectura(horario, now, cerrados, cerrado, pide) {
    // a sign open round the clock is open now, unless its own source is shut
    // today (usability round 37, J1)
    if (Search && Search.todoElDia && Search.todoElDia(horario)) {
      var dia = Hours.diaInstalacion ? Hours.diaInstalacion(now) : "";
      if (dia && Array.from(cerrado || []).some(function (x) { return String(x).slice(0, 10) === dia; })) return null;
      var siempre = { abierto: true, proxima: null, siempre: true };
      return { e: siempre, otros: [], ventanas: [siempre] };
    }
    var grupos = Hours.notas ? Hours.notas(horario) : [];
    var pedida = pide ? grupos.filter(function (n) { return pide(n); })[0] : null;
    var ep = pedida != null ? Hours.estado(horario, now, cerrados, cerrado, pedida) : null;
    if (ep) return { e: ep, otros: [], ventanas: [ep] };
    var e = Hours.estado(horario, now, cerrados, cerrado);
    if (!e) return null;
    var otros = pedida != null ? [] : grupos.filter(function (n) { return n !== (e.nota || null); })
      .map(function (n) { return Hours.estado(horario, now, cerrados, cerrado, n); })
      .filter(function (o) {
        return o && (o.abierto || o.dia != null) && !mismaVentana(o, e);
      });
    return { e: e, otros: otros, ventanas: porFecha([e].concat(otros)), horario: horario, cerrados: cerrados };
  }
  // The windows of a sign by date — open now first, then the day ahead, then
  // the hour — each keeping its group: «Lun 7 … (odontopediatría); Jue 10 …»,
  // never the sign's own window before an earlier one of another group (code
  // review of round 43, finding 9). A tie keeps the sign's own first. Twin of
  // site_listing_render._by_date.
  function porFecha(vs) {
    var clave = function (v) { return [v.abierto ? -1 : Number(v.off) || 0, v.min == null ? -1 : Number(v.min)]; };
    return vs.map(function (v, i) { return { v: v, i: i, k: clave(v) }; })
      .sort(function (a, b) { return a.k[0] - b.k[0] || a.k[1] - b.k[1] || a.i - b.i; })
      .map(function (x) { return x.v; });
  }
  // «Próxima atención» of a sign: its windows by date, in the listing's
  // words, one sentence for every surface that prints them; a sign with
  // groups reads one line, the reading open now first (code review of round
  // 49, R3).
  function walkinVentanas(lect, hoy) {
    var vs = lect.ventanas || [lect.e].concat(lect.otros || []);
    if (lect.horario && lect.e && lect.otros && lect.otros.length) {
      return walkinLinea(lect.horario, vs, hoy, lect.cerrados);
    }
    return vs.map(function (v) { return walkinFrase(v, hoy); }).join("; ");
  }
  // The windows of a sign with groups as ONE line in date order, a reading
  // open now first (code review of round 49, R3): each closed day a reading skipped said once, at its date, and each
  // day a reading lands on with EVERY window of that day, the group's ones
  // with their note — «Mañana, lunes 7 cerrado; Mar 8 cerrado; Mié 9 de 8 a
  // 11:30; Mar 15 dic de 8 a 11:30 (odontopediatría) y de 13 a 16:30»
  // (usability round 49, J2). `vs` by date (porFecha). Twin of
  // site_listing_render._walkin_line.
  function walkinLinea(horario, vs, hoy, cerrados) {
    var abiertas = [], partes = {}, dias = {}, orden = [], cerrado = {};
    vs.forEach(function (v) {
      if (v.abierto) { abiertas.push(walkinFrase(v, hoy)); return; }
      saltados(v, hoy).forEach(function (iso) { cerrado[iso] = 1; });
    });
    // by date, so a day's first reading is its earliest: today, nothing before
    // it is still ahead; another day, every window of it is
    vs.forEach(function (v) {
      if (v.abierto) return;
      var iso = walkinAbre(v, hoy).iso;
      if (!dias[iso]) { dias[iso] = v; orden.push(iso); }
    });
    orden.forEach(function (iso) {
      var v = dias[iso], sin = Object.assign({}, v, { salta: null, saltas: null });
      var ops = v.min == null || !Hours.masTarde ? []
        : Hours.masTarde(horario, iso, v.off === 0 ? v.min - 1 : -1, cerrados, true);
      if (!ops.length) { partes[iso] = walkinAbre(sin, hoy).dow; return; }
      var primera = Object.assign(sin, { min: ops[0].start, fin: ops[0].end, nota: ops[0].nota || null });
      partes[iso] = yVentanas(walkinAbre(primera, hoy).dow, ops.slice(1));
    });
    // the closed days between the days it reads, each run said once (R2)
    var corrida = [];
    Object.keys(partes).concat(Object.keys(cerrado)).filter(function (iso, i, a) { return a.indexOf(iso) === i; })
      .sort().concat([null]).forEach(function (iso) {
        if (iso != null && cerrado[iso] && partes[iso] == null) { corrida.push(iso); return; }
        if (corrida.length) { partes[corrida[0]] = cerradosTexto(corrida); corrida = []; }
      });
    return abiertas.concat(Object.keys(partes).sort().map(function (iso) { return partes[iso]; })).join("; ");
  }
  // `out` followed by each later window of its day, one whole phrase around
  // the reading so far, `{when}` (code review of round 47, N1); a group's
  // window with its note. Twin of site_listing_render._and_windows.
  function yVentanas(texto, ops) {
    return ops.reduce(function (out, op) {
      var aHm = Hours.hora(op.start), a = horaBreve(aHm), b, bHm;
      if (op.end == null) {
        out = T("listing.walkin.and_from", { when: out, desde: a, desde_hm: aHm }, "".concat(out, " y desde las ", a));
      } else {
        bHm = Hours.hora(op.end); b = horaBreve(bHm);
        out = T("listing.walkin.and_window", { when: out, desde: a, hasta: b, desde_hm: aHm, hasta_hm: bHm },
          "".concat(out, " y de ", a, " a ", b));
      }
      return op.nota ? out + " (" + op.nota + ")" : out;
    }, texto);
  }
  // The cell of a sign not open now: walkinVentanas, and when the sign reads
  // one window of a weekly day with an hour, every later window of that day,
  // «Mar 8 de 8 a 10:30 y de 16 a 20» — the list said only the morning while
  // the service page named the afternoon too (usability round 48, J4). Each
  // window one whole phrase around the reading so far (`{when}`). Twin of
  // site_listing_render.enrich_walkins + walkin_rest_of_day.
  function walkinCelda(lect, hoy, horario, cerrados) {
    var texto = walkinVentanas(lect, hoy), e = lect && lect.e;
    if (!e || e.abierto || e.min == null || (lect.otros && lect.otros.length) || !Hours.masTarde) return texto;
    return yVentanas(texto, Hours.masTarde(horario, walkinAbre(e, hoy).iso, e.min, cerrados));
  }
  // Whether a row reads «Abierta las 24 horas» in its own cell: the same
  // walkinLectura over the row's own hours and its own closures, so the home
  // search lifts a walk-in only when the row itself says it is open round the
  // clock (Search.abiertaAntes; code review of round 37, finding 9: a Guardia
  // shut today went up while its cell read «Hoy cerrado»).
  function abiertaSiempre(r) {
    if (!r || r.modo !== "walkin") return false;
    var p = r.proximo || {};
    if (p.kind === "cerrado") return false;
    var lect = walkinLectura(p.horario || r.horario, undefined, null, p.cerrado);
    return !!(lect && lect.e && lect.e.siempre);
  }
  // When a walk-in row next sees people, as a number that sorts (open now
  // first, then days ahead, then the hour), read by the same walkinLectura
  // its cell prints — the site holidays (`cerrados`, else the page's) and
  // the row's own closures skipped, so «Mar 8 cerrado; Mar 15» sorts as the
  // 15th. null for a row that is no walk-in or has no reading (usability
  // round 44, D).
  function aperturaWalkin(r, now, cerrados) {
    if (!r || (r.modo !== "walkin" && r.modo !== "walkin_con_orden")) return null;
    var p = r.proximo || {};
    if (p.kind === "cerrado" || p.admision) return null;
    var lect = walkinLectura(p.horario || r.horario, now,
      cerrados != null ? cerrados : (Hours && Hours.closedDays ? Hours.closedDays() : null), p.cerrado);
    var e = lect && lect.ventanas && lect.ventanas[0];
    if (!e) return null;
    if (e.abierto) return -1;
    return (Number(e.off) || 0) * 1440 + (e.min == null ? 0 : Number(e.min));
  }
  // Two readings of one sign are the same window when every bound matches:
  // two groups open now until different hours are two windows (code review
  // of round 36, finding 8). Twin of site_listing_render._WINDOW_KEYS.
  var WINDOW_KEYS = ["abierto", "off", "dia", "min", "hasta", "fin"];
  function mismaVentana(a, b) {
    return WINDOW_KEYS.every(function (k) {
      var x = a[k] == null ? null : a[k], y = b[k] == null ? null : b[k];
      return x === y;
    });
  }
  // One window of a sign in the listing's words: «Atiende ahora hasta las 11:30
  // (odontopediatría)» or walkinAbre's «Mié 9 de 8 a 11:30 (odontopediatría)».
  function walkinFrase(e, hoy) {
    if (!e.abierto) return walkinAbre(e, hoy).dow;
    return abiertaTexto({ siempre: e.siempre, hasta: e.hasta != null ? Hours.hora(e.hasta) : "" }) +
      (e.nota ? " (" + e.nota + ")" : "");
  }

  // Icons are Icons8 files from /static/icons (same SF-regular pack as the
  // rest of the site), painted through a mask so they take the text colour —
  // never an inline <svg> or a letter in a CSS circle (review 2026-11-15).
  function icon(name, cls) {
    return '<span class="lst-ico lst-ico--' + name + (cls ? " " + cls : "") + '" aria-hidden="true"></span>';
  }
  var SEARCH_ICON = icon("search");

  // The rows a page marks `lead` (a specialty opened from a center page lists
  // that center first, round 6 #39) on top, each part in its given order —
  // the same as site_listing_render.Listing.visible.
  function leadFirst(rows) {
    return rows.filter(function (r) { return r && r.lead; })
      .concat(rows.filter(function (r) { return !(r && r.lead); }));
  }

  // The rows of the word a shortened sentence left out (`luego`,
  // Search.reducirQuery's `mas.tambien`) go after the rows its words found,
  // as on the home: sorting them together put them above (code review of
  // usability round 25). `pagina` — a list that keeps the page's own order (a
  // section, sub-headings): its rows stay in that order, both parts merged
  // into it, when the rows found were in it.
  function tambienDespues(rows, luego, pagina) {
    if (!luego || !luego.length) return rows;
    if (pagina) {
      var pos = new Map();
      pagina.forEach(function (r, i) { pos.set(r, i); });
      var enOrden = rows.every(function (r, i) { return !i || pos.get(rows[i - 1]) < pos.get(r); });
      if (enOrden) {
        return rows.concat(luego).sort(function (a, b) { return pos.get(a) - pos.get(b); });
      }
    }
    return rows.concat(luego);
  }

  // Two initials of a person's name, titles skipped («Dra. Ana Pérez» →
  // «AP»); the server's avatar_ini wins when it sends one. The same count
  // as format.py `initials` (tests/doctor-initials.test.mjs).
  var TITULOS = ["dr", "dra", "dr/dra", "lic", "prof", "esp", "od", "enf", "klgo", "klga",
    "psic", "nutr", "bioq", "mg", "fga", "fgo", "obst", "farm"];
  function iniciales(nombre) {
    var partes = String(nombre || "").trim().split(/\s+/).filter(function (w) {
      return /^\p{L}/u.test(w) && TITULOS.indexOf(w.toLowerCase().replace(/\.+$/, "").replace("./", "/")) < 0;
    });
    if (!partes.length) return "";
    var a = Array.from(partes[0])[0], b = partes.length > 1 ? Array.from(partes[partes.length - 1])[0] : "";
    return (a + b).toUpperCase();
  }

  // kind del estado/próximo -> clase de color (flexible: sirve a próximo y a estado)
  // walkin -> muted (responsable del producto, 2026-07-11 12:27): lo reservable es lo prominente;
  // todo walk-in va atenuado, también su texto genérico sin pastilla.
  var KIND = {
    turno: "strong", ok: "ok", green: "ok", verde: "ok",
    solicitud: "muted", walkin: "muted", gray: "muted", muted: "muted",
    amber: "warn", warn: "warn", accent: "accent", strong: "strong"
  };
  function kindCls(k) { return KIND[k] || "muted"; }

  // ---- calibración de orden y color (responsable del producto, 2026-07-11 12:27) ----------------
  // ORDEN: el tier "0" es EXCLUSIVO de los turnos reservables (kind=turno, por
  // fecha) — "con turno" va SIEMPRE antes que cualquier walk-in. TODO walk-in
  // vive en el tier "1": abierto-ahora primero ("1!"), después la apertura más
  // próxima por fecha ("1"+iso), después los genéricos sin horario parseable
  // ("1a" vení en el día / "1b" por orden de llegada); "2" = te confirma el
  // centro. (Revoca "abierto gana a cualquier fecha", que mezclaba con/sin
  // turno en el orden.)
  // COLOR (responsable del producto, 2026-10-19, llamada con la contraparte técnica): TODOS los turnos son verde, sin
  // dorado ni rojo — para no confundir. La lejanía sólo vira el verde de a poco
  // hacia un azul ("el aire no es transparente"): 11 pasos de 3 días, w0 = hoy o
  // mañana, w10 = 30 días o más (o fecha desconocida). Las pastillas walk-in
  // usan una única variante atenuada. Mismo criterio en site_studies._cta_bucket.
  var ORDEN = {
    abierto: function (base) { return "1!" + (base || ""); }, // "!" < dígitos/letras
    abre: function (iso, hora) { return "1" + (iso || "") + (hora || ""); },
    bucket: function (dd) {
      return "w" + (dd == null ? 10 : Math.max(0, Math.min(10, Math.round(dd / 3))));
    }
  };

  // ---- registro canónico de columnas (single source of truth, responsable del producto 2026-07-11) --
  // Cada superficie de listado del sitio (home, /doctors, /center/<slug>, /d/<cluster>,
  // /study/<cid>/<slug>, my-requests) le pasa a listing.js su lista de columnas
  // como CLAVES de este registro (string) — el spec completo (tipo, dato, href, label,
  // avatar, hideSm, right) vive UNA sola vez acá. Un objeto {preset:"clave", ...} pisa
  // puntualmente algún campo (p.ej. hideSm sólo en una tabla); un objeto crudo sin
  // `preset` se usa tal cual (compat con columnas ad-hoc como "enviada"/"detalle" en
  // my-requests, que no tienen equivalente canónico). El ORDEN de salida es
  // SIEMPRE el canónico de abajo, sin importar en qué orden vengan las claves.
  // Orden canónico entidad-primero (responsable del producto, 2026-07-12 — revoca la columna "Turno"
  // separada): entidad (Servicio/Estudio/Médico) · contexto (Especialidad/Área) ·
  // Centro · Orden · Próxima disponibilidad. La pastilla de Próxima disponibilidad
  // ES el botón cuando hay turno reservable (link directo, con un link secundario
  // "más horarios" a la página informativa); walk-in es texto verde plano, nunca
  // clickeable — no hay sistema de turnos que accionar.
  function presets() {
    return {
    servicio:     { t: "link", key: "nombre", href: "href", label: T("listing.col.servicio", null, "Servicio") },
    // `ico`: the row's own Icons8 glyph in a round chip before the name, the
    // same chip the home page gives each area (owner, 2026-11-29).
    estudio:      { t: "link", key: "nombre", href: "href", ico: "icono", label: T("listing.col.estudio", null, "Estudio") },
    medico:       { t: "link", key: "nombre", href: "href", label: T("listing.col.medico", null, "Médico"), avatar: true },
    especialidad: { t: "link", key: "especialidad", href: "esp_href", same: "esp_otros_href", label: T("listing.col.especialidad", null, "Especialidad"), hideSm: true, sub: true },
    area:         { t: "text", key: "area", label: T("listing.col.area", null, "Área"), hideSm: true, sub: true },
    centro:       { t: "link", key: "centro", href: "centro_href", label: T("listing.col.centro", null, "Centro"), sub: true },
    // Estudios (2026-07-18): link al centro con más horas semanales + "+N" a
    // los demás (popover "También se hace en") — mismo lenguaje que
    // Especialidad/Centro en Médicos, ya no texto plano ni "3 centros".
    lugar:        { t: "lugar", key: "lugar", href: "lugar_href", extra: "lugar_mas", label: T("listing.col.centro", null, "Centro"), sub: true },
    estado:       { t: "estado", key: "estado", label: T("listing.col.estado", null, "Estado") },
    proximo:      { t: "proximo", key: "proximo", href: "turno_href", more: "info_href", label: T("listing.col.proximo", null, "Próxima disponibilidad") },
    // Orden stays on a phone (review 2026-11-15, P6/D17): a compact line
    // under the name with Centro — a patient must know BEFORE tapping that
    // the visit needs a referral.
    orden:        { t: "orden", key: "orden", label: T("listing.col.orden", null, "Orden") },
    accion:       { t: "action", key: "accion", href: "accion_href", label: T("listing.col.action", null, "Acción"), right: true, sortable: false }
    };
  }
  var COL_ORDER = ["servicio", "estudio", "medico", "especialidad", "area",
    "centro", "lugar", "estado", "orden", "proximo", "accion"];

  // ---- colapso de columnas uniformes (responsable del producto, 2026-07-12) --------------------
  // Si TODAS las filas visibles dicen exactamente lo mismo en una columna
  // informativa, repetirlo fila por fila es ruido (ui-rules: cada dato aparece
  // UNA vez): la columna se esconde y la explicación sale una sola vez como
  // nota al pie, redactada como oración completa que además aclara QUÉ
  // confirma el centro — el fragmento "Te confirma el centro" repetido no lo
  // decía. Sólo colapsan los textos genéricos conocidos (sin fecha ni
  // apertura); una celda con dato real (pastilla) nunca colapsa. La columna
  // Próxima disponibilidad colapsa cuando TODA la lista es walk-in genérico
  // ("Por orden de llegada" / "Vení en el día" n veces) o el mismo texto de
  // "te confirma el centro" — la pastilla-botón reservable jamás colapsa.
  // Which generic "next availability" texts collapse into a single footnote.
  // Keyed on `kind`, the wire value the server sends, NOT on the rendered
  // text: the text is translated now, and a Spanish lookup table would stop
  // matching the moment a visitor switched language (2026-08-04). Rows still
  // have to say the SAME thing to collapse — `p.v === p0.v` below — so
  // "Vení en el día" and "Por orden de llegada" never merge into one note
  // just because both are walk-in.
  var COLAPSA = { solicitud: "solicitud", walkin: "walkin" };

  // "el martes"/"Tuesday": castellano antepone artículo y baja el día a
  // minúscula mid-frase; inglés capitaliza el día SIEMPRE y no antepone nada
  // (mismo criterio que hours.mjs:frase() y week.js:bloques() — el responsable del producto,
  // 2026-08-04/05). `d` ya viene con la mayúscula correcta del catálogo
  // (date.day.*), así que sólo se toca si el idioma activo lo pide: bajarla
  // siempre (como hacía antes) rompía el inglés ("Book saturday" en vez de
  // "Book Saturday").
  function withWeekdayArticle(d) {
    var esGram = !!T("date.article", null, "el");
    if (!esGram) return T("date.weekday_with_article", { day: d }, "" + d);
    // the case of the day is the language's own (Hours.lowersWeekdays):
    // German says «am Montag», never «am montag» (round 32, J7)
    var lowered = Hours.lowersWeekdays() ? d.charAt(0).toLowerCase() + d.slice(1) : d;
    return T("date.weekday_with_article", { day: lowered }, "el " + lowered);
  }

  // `admision` (the appointment is given at an admission desk) never folds
  // under the «sin turno, por llegada» sentence: the row keeps its own text.
  function esPlano(p) { return !!p && !p.dia && !p.open && !p.abre && !p.habilita && !p.admision; }
  // `all` (optional): every row of the page, filter or search aside — a
  // context column hides only when the PAGE is uniform, never because a
  // search happened to leave two rows of one specialty.
  function colapsoUniforme(cols, rows, all, section, keepContext) {
    var skip = {}, tipos = [];
    // A section folds nothing: its place is its rows' identity, and every
    // section keeps the same columns so the times line up page-wide.
    if (section) return { skip: skip, tipos: tipos };
    var pagina = all && all.length ? all : rows;
    if (rows && rows.length) cols.forEach(function (c, i) {
      var tipo = null;
      // A context column no shown row fills says nothing: not drawn. A search
      // on the hospital's page left three rows at the hospital itself under
      // a «Centro» column kept for one row at another venue (usability round
      // 50, J4; twin of site_listing_render.colapso_uniforme). A «+N
      // centros» control (`extra`) fills it too (code review of round 50, R5).
      if (c.sub && !rows.some(function (r) {
        return r[c.key] || (r[c.key + "_todas"] || []).length || (c.extra && (r[c.extra] || []).length);
      })) {
        skip[i] = 1; return;
      }
      if (c.t === "proximo") {
        var p0 = rows[0][c.key] || {};
        var t0 = COLAPSA[p0.kind];
        if (t0 && rows.every(function (r) {
          var p = r[c.key] || {};
          return esPlano(p) && p.v === p0.v;
        })) tipo = t0;
      }
      // A context column (specialty, center, area) naming the same place on
      // every row says what the page title already says: hidden, no note.
      // Same place = same href (gendered labels share one) — or the field
      // the column names in `same` (the specialty: its cell links to the
      // one service a row books, the place is still the specialty); a row listing
      // several («_todas») is never uniform.
      // `keepContext` (opts.keepContext): search results have no page title
      // to say it, so the specialty stays on every row (usability round 3).
      if (!keepContext && c.sub && (c.t === "link" || c.t === "text") && pagina.length > 1) {
        // The line under the place counts too: two venues of one center
        // are two places.
        var lugarId = function (r) {
          return String(r[c.same || ""] || r[c.href || ""] || r[c.key] || "") + "|" + String(r[c.key + "_sub"] || "");
        };
        var id0 = pagina[0][c.same || ""] || pagina[0][c.href || ""] || pagina[0][c.key] ? lugarId(pagina[0]) : "";
        if (id0 && pagina.every(function (r) {
          var todas = r[c.key + "_todas"];
          return !(todas && todas.length > 1) && lugarId(r) === id0;
        })) { skip[i] = 1; return; }
      }
      // «Sin orden» on every row, even a single one: one sentence above the
      // table instead (a row without a referral draws nothing, the product
      // owner 2026-11-16). Only an explicit false counts — a row that doesn't
      // say is never «sin orden»; with an explicit «sin orden» but no «Con
      // orden» row the column is blank, so it goes without a sentence. A page
      // where no row says anything keeps the column as it always did.
      if (c.t === "orden" && pagina.length && !pagina.some(function (r) { return r[c.key]; })
          && pagina.some(function (r) { return r[c.key] === false; })) {
        if (pagina.every(function (r) { return r[c.key] === false; })) tipo = "sin_orden";
        else { skip[i] = 1; return; }
      }
      // «Con orden» on every row of a page with several rows (the product
      // owner's meeting 2026-11-24): said once above the table, like the
      // specialty column that hides when it is the same on every row.
      if (c.t === "orden" && pagina.length > 1 && pagina.every(function (r) { return r[c.key] === true; })) tipo = "con_orden";
      if (tipo) { skip[i] = 1; if (tipos.indexOf(tipo) < 0) tipos.push(tipo); }
    });
    return { skip: skip, tipos: tipos };
  }
  // True when the list compares places: a centre/place column is DRAWN (not
  // in `skip`), so the collapse note may say «Elegí dónde atenderte» (code
  // review of round 50, R6: a search that dropped the empty «Centro» column
  // still invited choosing a place). Twin of site_listing_render.elige_lugar.
  function eligeLugar(cols, skip) {
    return cols.some(function (c, i) { return !(skip && skip[i]) && (c.key === "centro" || c.key === "lugar"); });
  }
  // nota única al pie: con varias filas y columna de centro invita a elegir
  // ("apply to a medical center and they will confirm and assign the time").
  function notaColapso(tipo, n, elegir) {
    if (tipo === "sin_orden")
      return T("listing.note.no_order", null, "No hace falta orden médica.");
    if (tipo === "con_orden")
      return T("listing.note.with_order", null, "Hace falta orden médica.");
    if (tipo === "solicitud")
      return n > 1 && elegir
        ? T("listing.note.request_choose", null,
            "Elegí dónde atenderte: el centro te confirma la fecha y la hora del turno.")
        : T("listing.note.request_one", null,
            "El centro te confirma la fecha y la hora del turno.");
    return n > 1
      ? T("listing.note.walkin_many", null, "Se atienden sin turno, por llegada.")
      : T("listing.note.walkin_one", null, "Se atiende sin turno, por llegada.");
  }
  var COL_RANK = {};
  COL_ORDER.forEach(function (k, i) { COL_RANK[k] = i; });
  function cloneCol(o) { var c = {}; for (var k in o) c[k] = o[k]; return c; }
  // expande UNA columna del payload (string preset | {preset,...override} | objeto
  // crudo) a su spec completa + el rank canónico que decide su posición.
  function expandCol(item, idx) {
    var col, rank;
    if (typeof item === "string") {
      col = cloneCol(presets()[item] || { t: "text", key: item, label: item });
      rank = COL_RANK[item] != null ? COL_RANK[item] : COL_ORDER.length + idx;
    } else if (item && item.preset) {
      col = cloneCol(presets()[item.preset] || {});
      for (var k in item) if (k !== "preset") col[k] = item[k];
      rank = COL_RANK[item.preset] != null ? COL_RANK[item.preset] : COL_ORDER.length + idx;
    } else {
      col = item; // objeto crudo sin equivalente canónico: al final, orden de llegada
      rank = COL_ORDER.length + idx;
    }
    return { col: col, rank: rank };
  }
  // ordena SIEMPRE por rank canónico (estable: dos columnas sin preset conocido
  // conservan el orden en que llegaron entre sí).
  function expandCols(list) {
    return (list || [])
      .map(function (item, idx) { return expandCol(item, idx); })
      .sort(function (a, b) { return a.rank - b.rank; })
      .map(function (x) { return x.col; });
  }

  // ---- pastillas puras (responsable del producto, 2026-07-12) — sin estado, testeables directo ---
  // botón reservable: LA pastilla ES el botón — <a> con el href de la acción de
  // la fila, y dice el VERBO (mockup el responsable del producto 2026-07-14): "Sacar mañana, 13:00" /
  // "Sacar el martes 14 de julio, 15:00" — un botón dice lo que hace, no sólo
  // la fecha. Partes en spans para separadores correctos; sin nota (la nota
  // walk-in vive en openText).
  function timePill(bucket, dow, fecha, hora, href, shortLabel, bareLabel) {
    var d = String(dow || "");
    // "el martes" / "Tuesday": UNA frase de catálogo (date.weekday_with_article),
    // no el artículo pegado al día a mano — un idioma sin artículo (inglés)
    // deja ese key vacío, y pegar "" + " " + día a mano deja un espacio
    // colgando (2026-08-05: PR13 lo hacía así, chocó con date.article de PR14
    // y el listado en inglés salía con doble espacio, "Sacar  Tuesday").
    // "Hoy"/"Mañana" no llevan artículo en ningún idioma; la minúscula de
    // "hoy"/"today" es la MISMA en los dos idiomas (no es gramática del
    // castellano), así que esa rama sigue bajando la inicial sin condición
    // — sólo el día de semana necesita el criterio de withWeekdayArticle
    // (2026-08-05: bajaba SIEMPRE y el inglés salía "Book saturday").
    var relative = d === T("date.today", null, "Hoy") || d === T("date.tomorrow", null, "Mañana");
    var dl = d ? d.charAt(0).toLowerCase() + d.slice(1) : d;
    var when = relative ? dl : (d ? withWeekdayArticle(d) : d);
    var full = T("listing.book_verb", null, "Sacar") + " " + when
      + (fecha ? " " + fecha : "") + (hora ? ", " + hora : "");
    // ONE date format at every width (review 2026-11-15, D20/P21): the short
    // label «Sacar jue 19 nov, 08:00» — the long «el miércoles 18 de
    // noviembre» desktop form is gone, so the column never mixes two shapes.
    var label = shortLabel || full;
    var bare = bareLabel && bareLabel !== label ? ' data-bare="' + esc(bareLabel) + '"' : "";
    return '<a class="lst-time lst-time--' + bucket + '" href="' + esc(href || "#") + '"' + nofollow(href) + bare + ">" +
      esc(label) + "</a>";
  }

  // A row «con orden» has the SAME one button as any other — the time
  // («Sacar hoy, 11:10»). The product owner, 2026-11-16: «Subí tu orden» next
  // to «Hoy, 11:10» read as uploading the referral in order to be seen today;
  // the time is chosen first and the referral is the wizard's next step. That
  // replaces the «Subí tu orden» button of 19/10 (orderPill, removed); «Con
  // orden ⓘ» beside the center still says a referral is needed.

  // Track of each column in the 901–1120 doctors' grid (tableHtml writes
  // the row template into --lst-av-grid from the columns a table shows).
  var AV_TRACK = {
    nombre: "minmax(150px,1.25fr)",
    centro: "minmax(96px,.78fr)",
    orden: "minmax(72px,.55fr)",
    proximo: "minmax(max-content,1.45fr)",
    _: "minmax(96px,.78fr)"
  };

  // Servicio reservable que todavía no abrió turnos (contraparte técnica, llamada 19/10):
  // en vez de un «Sacar turno» que termina en «escribinos», el mensaje —
  // cuándo se habilitan, o que la agenda no tiene fechas nuevas. `ap` viene del
  // server (site_availability._habilita). Texto plano: no hay nada que accionar acá.
  // «No hay turnos» and ONE dotted link that opens the rest in place (the
  // product owner, 2026-12-01; replaces the one phrase with the date of
  // 2026-11-19): «Cuándo hay» when the opening date is known, «Alternativas»
  // when there is only a way on, nothing when there is neither. Native
  // <details>, no script. Twin of site_listing_render.habilita_cell().
  function habilitaCell(ap, row) {
    var cuando = "";
    if (ap && ap.estado === "fecha" && ap.dia) {
      var w = fechaEnFrase(ap.dia, ap.hora || "") || ap.dia;
      cuando = T("service.noslots.opens_from_when", { when: w }, "Se habilitan desde " + w);
    }
    var salida = remedioHtml(ap, row);
    var head = '<span class="lst-closed-head">' + esc(T("service.noslots.short", null, "No hay turnos")) + "</span>";
    if (!cuando && !salida) return '<span class="lst-closed">' + head + "</span>";
    var label = cuando ? T("listing.closed.when", null, "Cuándo hay") : T("listing.closed.options", null, "Alternativas");
    return '<span class="lst-closed">' + head + '<details class="lst-closed-more">' +
      '<summary class="link-more">' + esc(label) + '</summary><span class="lst-closed-body">' +
      (cuando ? '<span class="lst-closed-when">' + esc(cuando) + "</span>" : "") +
      salida + "</span></details></span>";
  }

  // The patient gets the next step, never only «no hay turnos» (remedies
  // rule; review 2026-11-15 item 9). The server's own remedy wins
  // (`ap.remedio` = {href, texto}); without one, the row's specialty — or its
  // center, when the page already IS that specialty — is the way on.
  function remedioHtml(ap, row) {
    var rm = ap && ap.remedio;
    if (rm && rm.href && rm.texto) {
      // `corto` (no date) stays in the markup, hidden: since 2026-12-01 the
      // opened part shows the long form with its date on a phone too
      var inner = rm.corto
        ? '<span class="lst-closed-full">' + esc(rm.texto) + '</span><span class="lst-closed-short">' + esc(rm.corto) + "</span>"
        : esc(rm.texto);
      return ' <a class="lst-closed-next" href="' + esc(rm.href) + '">' + inner + "</a>";
    }
    if (!row) return "";
    var here = "";
    try { here = (typeof location !== "undefined" && location.pathname) || ""; } catch (e) { here = ""; }
    // never the row's title in the sentence: `especialidad` is the doctor's
    // gendered title («Cardióloga»), sometimes with what the row books
    var esp = "esp_otros_href" in row ? row.esp_otros_href : row.esp_href;
    if (esp && esp !== here) {
      return ' <a class="lst-closed-next" href="' + esc(esp) + '">' +
        esc(T("listing.noslots.other_doctors", null, "Otros médicos de la especialidad")) + "</a>";
    }
    if (row.centro_href && row.centro_href !== here && row.centro) {
      return ' <a class="lst-closed-next" href="' + esc(row.centro_href) + '">' +
        esc(T("listing.noslots.center", { centro: row.centro }, "Turnos de " + row.centro)) + "</a>";
    }
    return "";
  }

  // texto walk-in: verde plano, SIN pastilla — nunca clickeable, no hay turno
  // que sacar. `nota` = sufijo ("sin turno, por llegada").
  // The whole week of a walk-in row with hours: its page (the product
  // owner, 2026-11-24: today's hours, and a way to the full schedule).
  function horasLink(p, href) {
    if (!p || !p.horario || !href) return "";
    var h = href.indexOf("#") < 0 ? href + "#horarios" : href;
    return ' <a class="stz-link lst-hours" href="' + esc(h) + '">' + esc(T("listing.walkin.hours_link", null, "Horarios")) + "</a>";
  }
  function walkinCell(p) {
    return !!p && !p.dia && !p.action && !p.admision && (p.kind === "walkin" || p.open || !!p.abre);
  }
  // group id -> true when every row of it is walk-in
  function gruposWalkin(rows, pcol) {
    var out = {};
    if (!pcol) return out;
    rows.forEach(function (r) {
      if (!r.grupo) return;
      var id = r.grupo.id, w = walkinCell(r[pcol.key]);
      out[id] = id in out ? out[id] && w : w;
    });
    return out;
  }
  function grupoConNota(g, walkin) {
    if (!walkin || g.secondary) return g;
    return Object.assign({}, g, { secondary: T("listing.walkin.order_note", null, "sin turno, por llegada") });
  }
  // The notice a walk-in service's page opens with, one more line of its
  // cell (`aviso`, the notice's title): it is said WITH the hours — a notice
  // has no field that says the service is not being given.
  function noticeHtml(p) {
    return p && p.aviso ? '<span class="lst-notice">' + esc(p.aviso) + "</span>" : "";
  }
  function openText(texto, nota) {
    return '<span class="lst-open">' + esc(texto) + "</span>" +
      (nota ? '<span class="lst-open-note"> ' + esc(nota) + "</span>" : "");
  }

  // «Turno en admisión de <centro>» with the desk's name as the link to its
  // center page ("" when the cell carries no desk link): the text is the
  // server's own translated phrase, only the name inside it becomes the link
  // — a plain <a>: the theme's base link look at the sentence's own size (no
  // .lst-name, whose 17px phone rules would jump mid-sentence). Twin of
  // site_catalog.admission_link.
  function admisionText(p) {
    var v = String((p && p.v) || "");
    var c = p && p.admision && p.admision_href && p.admision_centro ? String(p.admision_centro) : "";
    var i = c ? v.indexOf(c) : -1;
    if (i < 0) return "";
    return esc(v.slice(0, i)) + '<a href="' + esc(p.admision_href) + '">' +
      esc(c) + "</a>" + esc(v.slice(i + c.length));
  }

  // The plain «Vení en el día» cell, and under it whom to ask the hours when
  // the walk-in states none anywhere (`pregunta`, a link to the centre's
  // WhatsApp or phone; usability round 56, J1). Twin of
  // site_listing_render.when_or_ask.
  function whenOrAsk(p) {
    p = p || {};
    var when = '<span class="lst-when lst-when--' + kindCls(p.kind) + '">' + (admisionText(p) || esc(p.v || "")) + "</span>";
    if (!p.pregunta) return when;
    var ask = p.pregunta_href
      ? '<a href="' + esc(p.pregunta_href) + '">' + esc(p.pregunta) + "</a>"
      : esc(p.pregunta);
    return '<span class="lst-timecell">' + when + '<span class="lst-time-note">' + ask + "</span></span>";
  }

  // link secundario "más horarios" — suprimido si no hay destino propio o es
  // igual al href de la acción (nada nuevo que mostrar).
  // An outline secondary button in ink next to the one filled primary
  // (review 2026-11-15; replaces 2026-07-14's «same colour as the button»).
  function moreLink(infoHref, href, bucket) {
    if (!infoHref || infoHref === href) return "";
    return '<a class="lst-more' + (bucket ? " lst-more--" + bucket : "") +
      '" href="' + esc(infoHref) + '"' + nofollow(infoHref) + ">"
      + esc(T("listing.more_times", null, "Más horarios")) + "</a>";
  }

  // Búsqueda sin resultados en la página de un centro: el paso siguiente es la
  // misma consulta en la búsqueda de todos los centros (regla remedies: al
  // paciente se le da la solución, no una caja vacía).
  function searchAllHtml(q, href) {
    q = String(q || "").trim();
    if (!q || !href) return "";
    return '<p class="lst-empty"><a href="' + esc(href + "?q=" + encodeURIComponent(q)) + '">' +
      esc(T("listing.search_all", { q: q }, "Buscar «{q}» en todos los centros")) + "</a></p>";
  }

  // The other way out of a center's empty search: the same page without the
  // query (its other parameters, ?lang= among them, kept) — the center's
  // whole list, of services or of professionals (usability round 13, J2).
  function centerAllHtml(q, href) {
    if (!String(q || "").trim() || !href || typeof location === "undefined") return "";
    var p = new URLSearchParams(location.search || "");
    p.delete("q");
    var rest = p.toString();
    return '<p class="lst-empty"><a class="lst-clear-q" href="' + esc(location.pathname + (rest ? "?" + rest : "")) + '">' +
      esc(T("listing.center_all", null, "Borrar la búsqueda")) + "</a></p>";
  }

  // Fila de grupo (responsable del producto, 2026-08-05 — «Resultados de laboratorio»): un
  // encabezado de sección DENTRO del <tbody> (fecha + laboratorio de un
  // informe), no una columna más. Genérico: cualquier row puede traer
  // `grupo:{id,primary,secondary}` — tableHtml() abre una fila nueva cada
  // vez que el `id` cambia respecto de la anterior; una tabla cuyas filas
  // nunca traen `grupo` (todas las de hoy) no dibuja ni un solo
  // <tr class="lst-grp"> y su CSS no cambia (las reglas nuevas están todas
  // bajo `:has(tr.lst-grp)`, ver injectStyle).
  function grupoRowHtml(g, colspan) {
    // `href` (opts.groupHeads, a place as the heading): the name links to it.
    return '<tr class="lst-grp' + (g.head || g.href ? " lst-grp--head" : "") + '"><th colspan="' + colspan + '"><span class="lst-grp-d">' +
      (g.href ? '<a href="' + esc(g.href) + '">' + esc(g.primary || "") + "</a>" : esc(g.primary || "")) +
      "</span>" +
      (g.secondary ? '<span class="lst-grp-l"> ' + esc(g.secondary) + "</span>" : "") +
      "</th></tr>";
  }

  // ---- una instancia por mount -------------------------------------------
  // Registro de grupos de búsqueda (opts.searchGroup): group -> [{mount, apply}].
  // El driver difunde su query a los demás miembros del grupo. Vive a nivel de
  // módulo para que un listado alcance a sus hermanos de la misma página.
  var GROUPS = {};
  // A jump to a listing of the pair («17 servicios» on a center page) shows
  // ALL of it: the query of the box over the pair is cleared first, else
  // the link landed on the same empty search (usability round 12, J28).
  if (typeof document !== "undefined" && document.addEventListener) {
    document.addEventListener("click", function (e) {
      var a = e.target && e.target.closest && e.target.closest("a[data-lst-clear]");
      if (!a) return;
      var dest = document.getElementById(String(a.getAttribute("href") || "").replace(/^#/, ""));
      var box = dest && dest.closest && dest.closest(".lst-pair");
      var inp = box && box.querySelector("input.lst-search");
      if (!inp || !inp.value) return;
      inp.value = "";
      inp.dispatchEvent(new Event("input", { bubbles: true }));
    });
    // «Borrar la búsqueda» under an empty search clears the box it stands
    // under and keeps the person there — the link reloaded the page at its
    // top, far from the list (usability round 14, J4). Without the box (no
    // script yet, another tab) the link still opens the unfiltered page.
    document.addEventListener("click", function (e) {
      var a = e.target && e.target.closest && e.target.closest("a.lst-clear-q");
      if (!a || e.ctrlKey || e.metaKey || e.shiftKey || e.button) return;
      var mount = a.closest("[data-listado]");
      var box = mount && (mount.closest(".lst-pair") || mount);
      var inp = box && box.querySelector("input.lst-search");
      if (!inp) {
        // a listener of a search group: the box is its driver's, on the page
        var all = document.querySelectorAll("input.lst-search");
        inp = all.length === 1 ? all[0] : null;
      }
      if (!inp) return;
      e.preventDefault();
      inp.value = "";
      inp.dispatchEvent(new Event("input", { bubbles: true }));
      try { inp.focus({ preventScroll: true }); } catch (_) { inp.focus(); }
      if (inp.scrollIntoView) inp.scrollIntoView({ block: "center" });
    });
  }

  function initMount(mount, payload) {
    var opts = payload.options || {};
    // opts.section (2026-11-19): one section of a grouped page — its title
    // under the page's one search box, no header row, the same column
    // widths in every section so the times line up.
    var SECTION = opts.section === true;
    // A list drawn as the result of a search has no page title to name the
    // place its rows share: two services of one centre still say which centre
    // (usability round 25, J9 — «Vacunatorio» exists at three).
    var KEEP_CONTEXT = opts.keepContext === true || opts.searchResults === true;
    var TITLE = opts.title && !SECTION ? '<h2 class="lst-h">' + esc(opts.title) + "</h2>" : "";
    var COLS = expandCols(payload.cols);
    var ROWS = payload.rows || [];
    // Ranking por popularidad = horas semanales de atención (responsable del producto, 2026-07-14:
    // "a las páginas de listado también"). MISMA implementación que la búsqueda
    // de la home — platform/search.mjs, una sola vez — cuando opts.rank ===
    // "popularidad": agrupa por nombre, grupos por horas totales desc, filas
    // por horas desc. Native Search is required: never fall back to the
    // unsorted input if the module is missing.
    // Deja el orden por defecto en "ninguno" para respetarlo; los encabezados
    // siguen reordenando al click (p.ej. por próxima disponibilidad). Las
    // superficies "elegí el centro que te atiende antes" (estudio-centros,
    // cluster-centros) NO lo piden: ahí manda la espera, no la popularidad.
    var RANKED = opts.rank === "popularidad";
    if (RANKED) {
      if (!Search || typeof Search.ordenarPorPopularidad !== "function") {
        throw new Error("[listing] popularity ranking requires native Search");
      }
      ROWS = Search.ordenarPorPopularidad(ROWS);
    }
    // El host se limpia SIEMPRE antes de dibujar: un caller de api.render()
    // puede haber dejado adentro un "Cargando…" (o un render anterior) — sin
    // esto, initMount APPENDEABA su .lst-slot al lado de lo que ya hubiera,
    // así que el spinner viejo quedaba flotando bajo la tabla nueva para
    // siempre (2026-08-05: bug real en prod, lab-results.js). El camino de
    // auto-init server-side (boot(), [data-listado]) ya leyó su `.lst-data`
    // en `payload` antes de llegar acá, así que perder ese <script> es seguro.
    // The server's slot (`data-ssr`) already holds the table this module would
    // draw (app/patient_web/site_listing_render.py): it is ADOPTED, not
    // replaced — the first draw below builds its own markup, compares it with
    // the slot's and, when they agree, keeps the DOM and only wires it up
    // (`data-ssr-match="1"`; "0" = they differed and it was drawn again).
    // Nothing is drawn twice, so nothing moves while the page loads
    // (2026-11-17; before, a reserve of height held the place for a table
    // that arrived later). A client re-render draws a new payload into a
    // fresh slot.
    var slot = mount.querySelector(".lst-slot[data-ssr]");
    var adopting = !!slot;
    if (adopting) {
      [].slice.call(mount.children).forEach(function (ch) { if (ch !== slot) mount.removeChild(ch); });
      slot.removeAttribute("data-ssr");
    } else {
      mount.innerHTML = "";
      slot = document.createElement("div");
      slot.className = "lst-slot";
      mount.appendChild(slot);
    }

    // walk-in con horario del cartel → estado real (horarios.js): abierto ahora
    // u hora de la próxima apertura. El sort queda SIEMPRE en el tier walk-in
    // ("1…", ver ORDEN): un walk-in nunca desplaza a un turno reservable.
    (function enrichWalkins() {
      if (!Hours) return;
      // the site holidays the shell printed, read once for every row
      var cerrados = Hours.closedDays ? Hours.closedDays() : null;
      // the walk-in form of a doctor who also books appointments (`sin_turno`,
      // drawn by a search for that service) reads its hours the same way
      var filas = [];
      ROWS.forEach(function (r) {
        filas.push(r);
        (r.sin_turno || []).forEach(function (a) { if (a && a.fila) filas.push(a.fila); });
      });
      filas.forEach(function (r) {
        COLS.forEach(function (c) {
          if (c.t !== "proximo" && c.t !== "estado") return;
          var p = r[c.key];
          if (!p || p.dia || !p.horario) return;
          // the group a search asks for (opts.walkinPide), else each group's
          // next window after the sign's own (usability round 36, J4)
          var lect = walkinLectura(p.horario, undefined, cerrados, p.cerrado, opts.walkinPide || null);
          if (!lect) return;
          var e = lect.e;
          var hoy = hoyInstalacion();
          // the other groups as one line by date, each closed day once (code
          // review of round 49, R3; twin of walkin_state's `otros`)
          var otros = lect.otros.length && lect.horario
            ? "; " + walkinLinea(lect.horario, porFecha(lect.otros), hoy, lect.cerrados) : "";
          if (e.abierto) {
            p.open = true;
            if (e.hasta != null) {
              p.hasta = Hours.hora(e.hasta);
            }
            if (e.siempre) p.siempre = true;
            // open now for some patients only: who (code review of round 21)
            p.paraQuien = (e.nota ? " (" + e.nota + ")" : "") + otros;
            p.sort = ORDEN.abierto(p.sort); // primero entre los walk-in, nunca sobre un turno
          } else if (e.dia != null) {
            // e.fecha viene de las recurrencias mensuales ("el primer día hábil
            // de cada mes") y de una apertura semanal a 7 días o más (feriados
            // en el camino); si no, se deriva de off.
            var a = walkinAbre(e, hoy);
            // every window by date, each with its group (round 43 review, 9),
            // and every window of that day (usability round 48, J4)
            p.abre = { off: e.off, hora: "", fecha: "", dow: walkinCelda(lect, hoy, p.horario, cerrados) };
            // apertura por fecha dentro del tier walk-in: antes que los
            // genéricos "1a"/"1b" (el año "2…" ordena antes que la letra),
            // después de "abierto ahora", y NUNCA sobre un turno reservable.
            p.sort = ORDEN.abre(a.iso, a.hora);
          }
        });
      });
    })();
    // The slot's markup: the server's own, when it was adopted and agrees.
    function draw(html) {
      if (adopting) {
        adopting = false;
        var probe = document.createElement("div");
        probe.innerHTML = html;
        // The server's guess of the place columns' one-line classes (fitPlaces below
        // decides the real ones) is not part of the comparison, nor is what the
        // pair fit (pair-fit above) already did to it: compared as served.
        var served = slot.cloneNode(true);
        [].forEach.call(served.querySelectorAll("a.lst-time[data-full]"), function (a) {
          a.textContent = a.getAttribute("data-full");
          a.removeAttribute("data-full");
        });
        [].forEach.call(served.querySelectorAll(".lst-timecell--tight"), function (c) {
          c.classList.remove("lst-timecell--tight");
        });
        // line-fit's marks (.lst-ls) are layout, not markup: the module's own
        // pass wrote them onto the adopted rows before this comparison.
        [].forEach.call(served.querySelectorAll(".lst-ls"), function (c) {
          c.classList.remove("lst-ls");
        });
        var same = probe.innerHTML === served.innerHTML.replace(/ lst-nw-(?:area|centro|lugar)/g, "");
        slot.setAttribute("data-ssr-match", same ? "1" : "0");
        if (same) return;
      }
      slot.innerHTML = html;
    }
    if (!ROWS.length) {
      draw(TITLE +
        '<p class="lst-empty">'
        + esc(opts.empty || T("listing.empty", null, "No hay resultados.")) + "</p>");
      return;
    }

    var filters = opts.filters || [];
    function hasF(t) { return filters.some(function (f) { return f.t === t; }); }
    var FACETS = filters.filter(function (f) { return f.t === "facet"; });

    // opts.groupHeads (2026-11-29): the rows come grouped under headings (a
    // study list by center, `grupo` on every row) — the page's order is kept,
    // no column sorts, and the rows carry no field labels on a phone.
    var HEADS = opts.groupHeads === true;
    var WANT_SORT = opts.sort !== false && !SECTION && !HEADS;
    var WANT_SEARCH = opts.search === true || (opts.search !== false && ROWS.length > METRICS.rules.searchAbove);
    var WANT_FILTERS = filters.length > 0;
    // On a phone the table has no header to tap: a long list gets a sort
    // select instead (review D34). Short lists don't need one.
    var WANT_PHONE_SORT = WANT_SORT && ROWS.length > METRICS.rules.phoneSortAbove;

    // Grupo de búsqueda (responsable del producto, 2026-07-23): en una página con dos tablas
    // (cluster = servicios + médicos; centro = médicos + servicios) UN solo
    // buscador filtra AMBAS. El listado con el buscador (WANT_SEARCH) es el
    // "driver"; los otros del mismo opts.searchGroup son "listeners" sin caja
    // propia. Al tipear, el driver difunde la query a los listeners; cada
    // listener sin resultados con query activa se OCULTA entero (título
    // incluido), así "Echegaray" muestra solo la tabla de médicos y "Urgencias"
    // solo la de servicios — nunca una tabla vacía debajo del buscador.
    var GROUP = opts.searchGroup || null;
    var IS_DRIVER = !!(GROUP && WANT_SEARCH);
    var IS_LISTENER = !!(GROUP && !WANT_SEARCH);

    // identidad de orden de una columna: dos columnas pueden leer el MISMO
    // dato — `id` distingue dos columnas que leyeran el mismo campo, para el sort.
    function sid(col) { return col.id || col.key; }

    // orden por defecto: la columna próximo si existe, si no la primera.
    // opts.defaultSort === false (responsable del producto, 2026-07-12) desactiva el auto-sort por
    // completo — deja defKey en false, que no matchea ninguna columna, así
    // sortVal(null, r) devuelve "" para todas las filas y el sort estable de
    // JS conserva el orden de entrada (usado por la búsqueda de la home para
    // respeta Search.ordenarPorPopularidad).
    var defKey = opts.defaultSort;
    // rankeado por popularidad → sin auto-sort por columna, se respeta el orden
    // que dejó Search (igual que defaultSort:false en la búsqueda de la home).
    if (defKey == null && RANKED) defKey = false;
    if (defKey == null) {
      var pc = COLS.filter(function (c) { return c.t === "proximo"; })[0];
      defKey = pc ? sid(pc) : (COLS[0] && sid(COLS[0]));
    }
    var state = { q: "", publico: "todos", sexo: null,
                  facet: {}, sortKey: defKey, sortDir: 1, filtrosAbiertos: false };
    FACETS.forEach(function (f) { state.facet[f.key] = ""; });
    // La clave de columna interna (facet.key, p.ej. "especialidad") puede diferir
    // del nombre del param en la URL (p.ej. "specialty") — sólo el lado URL se
    // tradujo al inglés (2026-07-17); el key interno queda igual.
    var FACET_URL_KEY = { especialidad: "specialty" };
    function facetUrlKey(f) { return FACET_URL_KEY[f.key] || f.key; }
    // preselección por query param (p.ej. /doctors?specialty=Medicina%20general
    // desde el subtítulo de la página de un médico) — sólo si el valor existe
    // entre las filas, para no dejar el filtro en un estado sin resultados.
    try {
      var qp = new URLSearchParams(location.search);
      FACETS.forEach(function (f) {
        var v = qp.get(facetUrlKey(f));
        if (v && ROWS.some(function (r) { return rowHasFacet(r, f.key, v); })) state.facet[f.key] = v;
      });
      // opts.urlState (responsable del producto, 2026-07-17): cada búsqueda/filtro de un listado es
      // una URL propia, compartible y bookmarkeable. Leemos ?q= al montar (las
      // facetas ya se leían arriba) y lo REESCRIBIMOS al cambiar — ver writeUrl.
      // Sólo se activa en páginas de UN listado (medicos/estudios); en páginas
      // con dos tablas (centro) pisaría el ?q= de la otra.
      if (opts.urlState) { var qq = qp.get("q"); if (qq) state.q = qq; }
    } catch (e) {}

    // Escribe el estado propio de ESTE listado (q + facetas) a la URL, sin tocar
    // otros params ni el hash. replaceState: la URL siempre queda compartible sin
    // llenar el historial tecla por tecla.
    function writeUrl() {
      if (!opts.urlState) return;
      try {
        var p = new URLSearchParams(location.search);
        if (state.q) p.set("q", state.q); else p.delete("q");
        FACETS.forEach(function (f) {
          var uk = facetUrlKey(f);
          if (state.facet[f.key]) p.set(uk, state.facet[f.key]); else p.delete(uk);
        });
        var qs = p.toString();
        history.replaceState(null, "", location.pathname + (qs ? "?" + qs : "") + location.hash);
      } catch (e) {}
    }

    // perfil desde la cuenta: pre-carga público (edad) y sexo (ocultar el otro sexo)
    // The list is drawn (the server's, adopted) at once; the profile only
    // redraws it when it changes the age or the sex filter (before, the first
    // draw waited for this request and held the place with a reserve).
    render();
    if (opts.profile !== false && (hasF("publico") || hasF("sexo"))) {
      fetch("/api/account/me", { credentials: "include" })
        .then(function (r) { return r.ok ? r.json().catch(function () { return null; }) : null; })
        .then(function (j) {
          var u = j && (j.usuario || j.user || (j.dni ? j : null));
          var before = state.publico + "|" + state.sexo;
          if (u) {
            var edad = ageFrom(u.nacimiento);
            if (edad != null && hasF("publico")) state.publico = edad < 18 ? "ninos" : "adultos";
            var sx = String(u.sexo || "").toUpperCase();
            if ((sx === "M" || sx === "F") && hasF("sexo")) state.sexo = sx;
          }
          if (state.publico + "|" + state.sexo !== before) render();
        }).catch(function () {});
    }

    function colByKey(k) { for (var i = 0; i < COLS.length; i++) if (sid(COLS[i]) === k) return COLS[i]; return null; }

    function searchText(r) {
      var parts = [];
      COLS.forEach(function (c) {
        if (c.t === "link" || c.t === "text") parts.push(r[c.key], r[c.key + "_sub"]);
      });
      FACETS.forEach(function (f) { parts.push(r[f.key]); });
      // Patient-language aliases are searchable without becoming another
      // visible table column.
      if (Array.isArray(r.palabras)) parts = parts.concat(r.palabras);
      return norm(parts.filter(Boolean).join(" "));
    }
    // A doctor who books appointments and also attends a walk-in service
    // (`sin_turno`), found by that service alone, is drawn with their walk-in
    // days and hours (Search.filasSinTurno); the row's identity in `visible()`
    // stays the catalog's. Asked with the queries visible() searches with.
    function conSinTurno(rows) {
      var q = norm(state.q);
      if (!q || !Search.filasSinTurno) return rows;
      var qt = Search.sinTiempo ? Search.sinTiempo(state.q) : null;
      return Search.filasSinTurno(rows, [qt && norm(qt), q, reduccion && reduccion.q3], function (r) {
        return { principal: [r.nombre || ""], resto: [searchText(r)] };
      });
    }

    // Los valores de una faceta en una fila: casi siempre uno (r[key]); una
    // fila con varios (un médico con dos especialidades) trae la lista en
    // r[key + "_todas"] y entra en el filtro por cualquiera de ellos.
    function rowFacetVals(r, key) {
      var all = r[key + "_todas"];
      if (Array.isArray(all) && all.length) return all;
      return r[key] ? [r[key]] : [];
    }
    function rowHasFacet(r, key, v) { return rowFacetVals(r, key).indexOf(v) >= 0; }

    function facetVals(key) {
      var seen = {}, out = [];
      ROWS.forEach(function (r) {
        rowFacetVals(r, key).forEach(function (v) { if (v && !seen[v]) { seen[v] = 1; out.push(v); } });
      });
      return out.sort();
    }

    function facetRows() {
      return ROWS.filter(function (r) {
        if (hasF("sexo") && state.sexo && r.sexo && r.sexo !== state.sexo) return false;
        if (hasF("publico") && state.publico !== "todos" && r.publico && r.publico !== "todos" && r.publico !== state.publico) return false;
        for (var k in state.facet) if (state.facet[k] && !rowHasFacet(r, k, state.facet[k])) return false;
        return true;
      });
    }
    // The best relevance of this listing for the query (Search tiers: lower is
    // closer), null when nothing matches; `nombre` = by the row's name alone.
    function bestScore(nombre) {
      var q = norm(state.q);
      if (!q || !Search.buscarConPuntaje) return null;
      var top = Search.buscarConPuntaje(facetRows(), q, function (r) {
        return { principal: [r.nombre || ""], resto: nombre ? [] : [searchText(r)] };
      })[0];
      return top ? top.score : null;
    }
    // a list of people (its rows carry a portrait column)
    var CON_PERSONAS = COLS.some(function (c) { return c.avatar; });
    var reduccion = null, contado = null;
    function visible() {
      var q = norm(state.q);
      var rows = facetRows(), luego = [], todas = rows;
      if (q) {
        // «pediatra martes»: the weekday says when, not what — the list is
        // searched without it when the rest finds something, as on the home
        // (usability round 13, J1)
        var qt = Search.sinTiempo ? Search.sinTiempo(state.q) : null;
        var porTema = qt ? porConsulta(rows, norm(qt)) : [];
        rows = porTema.length ? porTema : porConsulta(rows, q);
        // A whole sentence in a list's own box («quiero sacarme sangre el
        // jueves temprano» on a center page) is read by the words that name
        // something in THIS list, as the home does (usability round 14).
        if (!rows.length && q.indexOf(" ") > 0 && Search.reducirQuery && Search.buscarConPuntaje) {
          // visible() runs several times a keystroke (render, the group's
          // counts): the shortened sentence is worked out once per query
          var filtros = JSON.stringify([state.sexo, state.publico, state.facet]);
          var clave = q + "|" + filtros;
          if (!reduccion || reduccion.clave !== clave) {
            // what each word finds is kept while the filters stay: the next
            // keystroke asks again about the same words (the rows of a list
            // never change after it is drawn)
            if (!contado || contado.filtros !== filtros || contado.m.size > 400) {
              contado = { filtros: filtros, m: new Map() };
            }
            var m = contado.m, mas = {};
            reduccion = { clave: clave, q3: Search.reducirQuery(q, function (w) {
              if (m.has(w)) return m.get(w);
              var hits = Search.buscarConPuntaje(todas, w, function (r) {
                return { principal: [r.nombre || ""], resto: [searchText(r)] };
              });
              var tier = hits.length ? hits[0].score : null;
              // a word found in a professional's name (tiers 0-2) is a
              // coincidence in a sentence, as on the home: «a mil» is not
              // Milagros (usability round 9). `filas`: the rows found, so
              // words that share none are never searched together.
              var c = { n: hits.length, tier: tier, persona: CON_PERSONAS && tier != null && tier <= 2,
                        filas: hits.map(function (h) { return h.row; }) };
              m.set(w, c);
              return c;
            }, null, mas), tambien: mas.tambien };
          }
          if (reduccion.q3) rows = porConsulta(todas, norm(reduccion.q3));
          // the word that names a row and stayed out of the words read
          // together comes after them, as on the home (usability round 25)
          if (reduccion.q3 && reduccion.tambien) {
            var ya = new Set(rows);
            luego = porConsulta(todas, norm(reduccion.tambien)).filter(function (r) { return !ya.has(r); });
          }
        }
      }
      // A section's rows come in the page's order (its sub-headings with
      // their rows, soonest first inside each): never re-sorted.
      if (luego.length && (SECTION || HEADS)) return tambienDespues(rows, luego, todas);
      if (SECTION || HEADS) return rows;
      // sorted each on its own: the rows of the word left out stay under the
      // group's, whatever the sort (code review of round 25)
      return tambienDespues(ordenar(rows), luego.length ? ordenar(luego) : luego);
    }
    function porConsulta(rows, q) {
      if (!RANKED) {
        // The same word-start matcher as the ranked catalogs (a table that
        // keeps its own order, e.g. a center's doctors): «per mar» finds
        // Maria Perez. The literal phrase still matches, as it always did.
        var okRows = new Set(Search.buscar(rows, q, function (r) {
          return { principal: [r.nombre || ""], resto: [searchText(r)] };
        }));
        rows = rows.filter(function (r) { return okRows.has(r) || searchText(r).indexOf(q) >= 0; });
      }
      if (RANKED) {
        // Public entity catalogs (/doctors, specialties and centers) use the
        // same name/initials matcher as home. Apply facets first, so matching
        // never brings back rows excluded by the person's chosen filters.
        // Keep literal phrase matches too (including stopword-only queries)
        // that the former substring filter accepted. Other tables retain
        // their existing filtering and ordering contract.
        var matched = Search.buscar(rows, q, function (r) {
          return { principal: [r.nombre], resto: [searchText(r)] };
        });
        var seen = new Set(matched);
        rows = rows.filter(function (r) {
          return !seen.has(r) && searchText(r).indexOf(q) >= 0;
        }).concat(matched);
      }
      return rows;
    }
    function ordenar(rows) {
      var col = colByKey(state.sortKey);
      var porProximo = !!col && col.t === "proximo";
      rows.sort(function (a, b) {
        var av = sortVal(col, a), bv = sortVal(col, b);
        if (av === bv && porProximo) {
          // At the same opening, the row a person without an order can use
          // goes first (usability study 2026-11-28, J97); mirror of
          // site_listing_render.visible().
          return (a.orden ? 1 : 0) - (b.orden ? 1 : 0);
        }
        return (av < bv ? -1 : av > bv ? 1 : 0) * state.sortDir;
      });
      // `lead` rows (the center a specialty was opened from, round 6 #39)
      // stay on top under any sort, the rest below in that sort's order.
      return leadFirst(rows);
    }
    function sortVal(col, r) {
      if (!col) return "";
      if (col.t === "proximo") return (r[col.key] || {}).sort || "";
      if (col.t === "orden") return r[col.key] ? 1 : 0;
      return norm(r[col.key] || "");
    }

    // ---- render ----------------------------------------------------------
    function render() {
      var rows = conSinTurno(visible());
      // Driver de un grupo sin resultados y con query activa: NO dibuja "no hay
      // resultados" (el match puede estar en la tabla hermana) — sólo la caja.
      var vacioDriver = IS_DRIVER && state.q && rows.length === 0;
      var tools = (WANT_SEARCH || WANT_FILTERS || WANT_PHONE_SORT) ? toolsHtml() : "";
      // a center's one box searches doctors AND services: over both, not
      // under the doctors' title (usability round 12, J29)
      draw(
        (opts.groupLead ? tools + TITLE : TITLE + tools) +
        (vacioDriver ? driverEmptyBody() : tableHtml(rows)) +
        (opts.note ? '<p class="lst-note">' + esc(opts.note) + "</p>" : ""));
      wire(rows);
      tituloSegun(rows);
      fitSelects();
      // Listener sin resultados con query activa: se oculta entero.
      if (IS_LISTENER) mount.style.display = (state.q && rows.length === 0) ? "none" : "";
      // Measured after the mount is shown again: a hidden control has no width.
      fitSort();
      fitPlacesSoon(true);
    }

    // Un <select> nativo se dimensiona por su opción MÁS LARGA, no por la que
    // está elegida: el filtro "Área" ocupaba 129px para mostrar la palabra
    // "Área". Con tres filtros eso desperdiciaba espacio suficiente para mandar
    // el tercero a otra línea aun cuando los tres valores visibles entraban.
    // Medimos el texto REALMENTE visible y mantenemos el grupo en una sola fila
    // hasta que esos tres valores ya no entren; recién entonces apilamos TODO el
    // grupo, nunca 2+1 por un breakpoint arbitrario.
    function fitSelects() {
      var box = slot.querySelector(".lst-selects");
      if (!box) return;
      var sels = [].slice.call(box.querySelectorAll(".lst-select"));
      if (!sels.length) return;
      box.classList.remove("lst-selects--stacked");
      if (!window.matchMedia("(max-width:900px)").matches && window.CSS && CSS.supports &&
          CSS.supports("field-sizing", "content")) {
        sels.forEach(function (s) { s.style.width = ""; });
        return;
      }
      var total = 0, quiere = [];
      sels.forEach(function (s) {
        s.style.width = "";
        var cs = getComputedStyle(s);
        var opt = s.options[s.selectedIndex];
        var w = Math.ceil(
          textWidth(opt ? opt.text : "", cs.fontWeight + " " + cs.fontSize + " " + cs.fontFamily) +
          parseFloat(cs.paddingLeft) + parseFloat(cs.paddingRight) +
          parseFloat(cs.borderLeftWidth) + parseFloat(cs.borderRightWidth) + 2);
        quiere.push(w);
        s.style.width = w + "px";
        total += w;
      });
      // En el layout angosto los filtros ocupan una fila propia. Se compara
      // contra el padre porque un flex child con contenido intrínseco puede
      // reportar un ancho mayor al espacio real y esconder el desborde.
      var gaps = (parseFloat(getComputedStyle(box).columnGap) || 0) * (sels.length - 1);
      var avail = box.parentNode.clientWidth;
      if (window.matchMedia("(max-width:900px)").matches && total + gaps > avail + 1) {
        box.classList.add("lst-selects--stacked");
        sels.forEach(function (s) { s.style.width = ""; });
      }
    }
    // A list with no row under a query shows no title: «Médicos y
    // profesionales» stood over «En este centro no encontramos «donar»» on a
    // centre's page (usability round 50, J4). The box and the empty sentence
    // stay; the title is back with the first row.
    function tituloSegun(rows) {
      var h = TITLE && slot.querySelector(".lst-h");
      if (h) h.hidden = !!(state.q && rows.length === 0);
    }
    // Un listener aplica la query difundida por el driver (misma caja lógica).
    function applyGroupQuery(q) { state.q = q || ""; render(); }
    /* A center's search (opts.groupLead, on the doctors' listing that drives
       it): a service found by its own words comes before doctors found only
       through their specialty — «memoria» showed two geriatricians and the
       memory workshop under them (usability study 2026-11-29, round 11 J20).
       The listener is not moved in the DOM: the group's box becomes a flex
       column and the order puts it between the search box and the doctors'
       rows, so each listing keeps its own nodes and handlers. */
    function arrangeGroup() {
      var box = mount.parentNode;
      if (!opts.groupLead || !box || !box.classList || !box.classList.contains("lst-pair")) return;
      var lead = null;
      if (state.q && bestScore(true) == null) {
        var mine = bestScore(false);
        (GROUPS[GROUP] || []).forEach(function (g) {
          if (g.mount === mount || lead) return;
          var s = g.best();
          if (s != null && (mine == null || s <= mine)) lead = g.mount;
        });
      }
      mount.classList.add("lst-drv");
      (GROUPS[GROUP] || []).forEach(function (g) {
        if (g.mount !== mount) g.mount.classList.toggle("lst-lead", g.mount === lead);
      });
      box.classList.toggle("lst-pair--lead", !!lead);
    }
    if (GROUP) {
      (GROUPS[GROUP] = GROUPS[GROUP] || []).push({
        mount: mount, apply: applyGroupQuery, count: function () { return visible().length; },
        best: function () { return bestScore(false); },
        arrange: IS_DRIVER ? arrangeGroup : null
      });
      // A listener that arrives after the driver (a query in the address)
      // takes its place at once.
      if (IS_LISTENER) (GROUPS[GROUP] || []).forEach(function (g) { if (g.arrange) g.arrange(); });
    }
    // Driver sin match propio: el resultado puede estar en la tabla hermana;
    // sólo si NINGUNA del grupo tiene filas se ofrece la búsqueda general.
    function groupAllEmpty() {
      return (GROUPS[GROUP] || []).every(function (g) { return g.count() === 0; });
    }
    // Nothing on the whole page: say so before the way out — the bare link
    // under the box read as nothing having happened (usability round 12, J28)
    function driverEmptyInner() {
      if (!groupAllEmpty()) return "";
      return '<p class="lst-empty">' + esc(emptyQueryText(String(state.q || "").trim())) + "</p>" +
        searchAllHtml(state.q, opts.searchAllHref) + centerAllHtml(state.q, opts.searchAllHref);
    }
    // What an empty search says: the area by its name («En Estudios no
    // encontramos…», usability round 14, J3), a center's page «En este
    // centro», any other list just that nothing was found.
    function emptyQueryText(qv) {
      if (opts.scopeName) {
        return T("listing.scope_empty", { q: qv, scope: opts.scopeName }, "En {scope} no encontramos «{q}».");
      }
      return opts.searchAllHref
        ? T("listing.center_empty", { q: qv }, "En este centro no encontramos «{q}».")
        : T("listing.empty_query", { q: qv }, "No encontramos «{q}».");
    }
    function driverEmptyBody() { return '<div class="lst-body">' + driverEmptyInner() + "</div>"; }
    // El breakpoint cambia tipografía y padding de los selects: hay que volver
    // a medirlos o el ancho queda calculado para el ancho anterior.
    window.addEventListener("resize", fitSelects);

    // The phone sort control says the full «Ordenar por …» when it fits,
    // otherwise «Por …», otherwise only the column name — never a word cut
    // in half. Its accessible name («Ordenar la lista») stays.
    function fitSort() {
      var sel = slot.querySelector("[data-sortsel]");
      if (!sel || !sel.clientWidth) return;
      var cs = getComputedStyle(sel);
      var font = cs.fontWeight + " " + cs.fontSize + " " + cs.fontFamily;
      var room = sel.clientWidth - parseFloat(cs.paddingLeft) - parseFloat(cs.paddingRight) - 2;
      var cur = sel.options[sel.selectedIndex];
      var pick = "short";
      if (cur) {
        var kinds = ["full", "mid", "short"];
        for (var i = 0; i < kinds.length; i++) {
          var t = cur.getAttribute("data-" + kinds[i]);
          if (t && textWidth(t, font) <= room) { pick = kinds[i]; break; }
        }
      }
      [].slice.call(sel.options).forEach(function (o) {
        var t = o.getAttribute("data-" + pick);
        if (t) o.text = t;
      });
    }
    window.addEventListener("resize", fitSort);
    // The first measure may run on the fallback font; the web font is wider.
    if (document.fonts && document.fonts.ready) document.fonts.ready.then(fitSort);

    // Desktop: a place column (Área, Centro) is as wide as its longest
    // name, on one line, while the table still fits its box (the product
    // owner's hub, 2026-11-16: «Traumatología / y kinesiología» broke in two
    // with room to spare). Column by column, left to right: `lst-nw-<col>`
    // keeps it on one line and the name column keeps a floor (CSS), so a
    // place never wins its line by squeezing the service's name; a column
    // that would push the table past its box (unusually long names, the
    // page narrowed beside the chat) wraps as before, and so does one that
    // would make any row taller (its line won by wrapping a neighbour, the
    // service's name; the time cell never wraps, 2026-11-18). Measured on
    // every width change of the list's own box, not the window's: the chat
    // narrows the page by a CSS transition, with no resize event.
    // (The first render() runs above, before these lines: no state here
    // may depend on an initialiser.)
    var placesW, placesFrame, placesTbl;
    // The sheet in: everything measured on the default styles measures again
    // (the selects' and the sort's widths too). One function per list, so
    // whenListingCss keeps one entry for it however often it asks.
    function cssLanded() {
      fitSelects();
      fitSort();
      fitPlacesSoon(true);
    }
    function fitPlaces() {
      var tbl = slot.querySelector(".lst-table");
      if (!tbl) return;
      watchPlaces(tbl);
      // A table measured before listing.css is the browser's default table:
      // the one-line classes fit there and then push the styled table past
      // its box (a client render on a page without the sheet links it from
      // injectStyle, ~50 ms after the first measure). Measured once it lands.
      if (whenListingCss(cssLanded)) return;
      var w = slot.clientWidth;
      if (w === placesW) return;
      placesW = w;
      fitPlaceCols(tbl);
    }
    // On the next frame, once per frame: a search keystroke, a resize and
    // each step of the chat's width transition all ask, the table is
    // measured once — and never inside a ResizeObserver delivery, where
    // rewrapping rows changes the observed box's height (the browser's
    // «ResizeObserver loop» error, as admin-table.mjs notes). `force`
    // measures again at the same width: new rows, the web font, crossing
    // the desktop breakpoint while the list's box keeps its width.
    function fitPlacesSoon(force) {
      if (force) placesW = null;
      if (placesFrame) return;
      var next = window.requestAnimationFrame || function (f) { return setTimeout(f, 16); };
      placesFrame = next(function () { placesFrame = 0; fitPlaces(); });
    }
    // The table's own width: a one-line class is never kept on a table that
    // left its box after the measure (a late stylesheet, a font, a style
    // change at the same width) — the next frame measures again and drops it.
    var placesRO = typeof ResizeObserver === "function" && new ResizeObserver(function () {
      var tbl = placesTbl;
      if (!tbl || !/\blst-nw-/.test(tbl.className)) return;
      var box = tbl.parentNode;
      if (box && box.scrollWidth > box.clientWidth + 1) fitPlacesSoon(true);
    });
    function watchPlaces(tbl) {
      if (tbl === placesTbl || !placesRO) return;
      if (placesTbl) placesRO.unobserve(placesTbl);
      placesTbl = tbl;
      placesRO.observe(tbl);
    }
    if (typeof ResizeObserver === "function") {
      new ResizeObserver(function () { fitPlacesSoon(false); }).observe(slot);
    } else {
      window.addEventListener("resize", function () { fitPlacesSoon(false); });
    }
    var deskQuery = window.matchMedia && window.matchMedia("(min-width:1121px)");
    if (deskQuery && deskQuery.addEventListener) deskQuery.addEventListener("change", function () { fitPlacesSoon(true); });
    if (document.fonts && document.fonts.ready) document.fonts.ready.then(function () { fitPlacesSoon(true); });

    function toolsHtml() {
      var search = WANT_SEARCH
        ? '<div class="lst-searchgroup"><div class="lst-searchbox">' + SEARCH_ICON +
          '<input class="lst-search" type="search" inputmode="search" aria-label="' +
          esc(opts.searchLabel || opts.searchPlaceholder
              || T("listing.search.aria", null, "Buscar")) + '" placeholder="' +
          esc(opts.searchPlaceholder
              || T("listing.search.placeholder", null, "Servicio, estudio o especialidad"))
          // a phone of 400 px or less cut the default placeholder: it gets
          // a short one there (usability round 30, J17; `wire`)
          + (opts.searchPlaceholder ? "" : '" data-placeholder-short="' +
             esc(T("listing.search.placeholder_short", null, "Buscar servicio")))
          + '" value="' +
          esc(state.q) + '" autocomplete="off"></div>' +
          ((opts.searchExamples || []).length
            ? '<p class="lst-examples"' + (state.q ? " hidden" : "") + "><span>"
              + esc(T("listing.examples.label", null, "Probá:")) + "</span>" +
              opts.searchExamples.map(function (q) {
                return '<a href="?q=' + encodeURIComponent(q) + '" data-search-example="' +
                  esc(q) + '">' + esc(q) + "</a>";
              }).join("") + "</p>"
            : "") + "</div>"
        : "";
      var blocks = "";
      // Filtros de selección única = dropdowns, NUNCA pills (ui-rules 2026-07-14:
      // "cada vez que dibujás una pill, confirmá que DEBE ser pill"; una elección
      // mutuamente exclusiva es un <select>). El valor por defecto del dropdown ES
      // la etiqueta del campo — "Área", "Para" — no un "Todos" genérico ni el viejo
      // "Área · todos" (the product owner, 2026-07-15).
      filters.forEach(function (f) {
        if (f.t === "publico") {
          // "Todas las edades" ES el valor por defecto (no un "Para" genérico,
          // Responsable del producto 2026-07-18: dos dropdowns leyendo "Para…" confundía cuál era
          // cuál) — pre-cargado desde la cuenta (niño/adulto) cuando se puede.
          var popts = [["todos", T("listing.age.all", null, "Todas las edades")],
                       ["adultos", T("listing.age.adults", null, "Adultos")],
                       ["ninos", T("listing.age.children", null, "Niños")]].map(function (o) {
            return '<option value="' + o[0] + '"' + (state.publico === o[0] ? " selected" : "") + ">" + esc(o[1]) + "</option>";
          }).join("");
          blocks += '<select aria-label="' + esc(T("listing.age.aria", null, "Edad del paciente"))
            + '" class="lst-select' + (state.publico !== "todos" ? " on" : "") + '" data-pubk>' + popts + "</select>";
        } else if (f.t === "sexo") {
          // Dropdown, no checkbox (the product owner, 2026-07-18: "gender must be an
          // unambiguous dropdown") — dice a QUIÉN atiende el servicio/médico,
          // no el sexo del profesional ("Para mujeres" = atiende mujeres,
          // p.ej. ginecología). Siempre visible cuando el filtro está
          // declarado; pre-cargado desde la cuenta (F/M) igual que antes.
          var sopts = [["", T("listing.audience.all", null, "Para todos")],
                       ["F", T("listing.audience.women", null, "Para mujeres")],
                       ["M", T("listing.audience.men", null, "Para varones")]].map(function (o) {
            return '<option value="' + o[0] + '"' + ((state.sexo || "") === o[0] ? " selected" : "") + ">" + esc(o[1]) + "</option>";
          }).join("");
          blocks += '<select aria-label="' + esc(T("listing.audience.aria", null, "A quién atiende"))
            + '" class="lst-select' + (state.sexo ? " on" : "") + '" data-sexok>' + sopts + "</select>";
        } else if (f.t === "facet") {
          var vals = facetVals(f.key);
          if (vals.length < 2) return;
          var optionsH = '<option value="">' + esc(f.label || "Todos") + "</option>" +
            vals.map(function (v) {
              return '<option value="' + esc(v) + '"' + (state.facet[f.key] === v ? " selected" : "") + ">" + esc(v) + "</option>";
            }).join("");
          blocks += '<select aria-label="' + esc(f.label || "Filtrar") + '" class="lst-select' + (state.facet[f.key] ? " on" : "") + '" data-facetk="' + esc(f.key) + '">' + optionsH + "</select>";
        }
      });
      // Los filtros van en su propio contenedor para poder tratarlos como UN
      // grupo (hook de layout de controles relacionados): una fila entera o
      // nada — nunca dos en una línea y el tercero colgando abajo.
      // Phone (≤900px): the filters fold behind ONE «Filtros» control, open
      // while any of them is set, and the sort select sits next to it.
      var activos = filtrosActivos();
      var abiertos = state.filtrosAbiertos || activos > 0;
      var toggle = blocks
        ? '<button type="button" class="lst-filtros' + (activos ? " on" : "") + '" aria-expanded="' +
          (abiertos ? "true" : "false") + '" data-filtros' +
          (activos ? ' aria-label="' + esc(T("listing.filters.count", { n: activos }, "Filtros (" + activos + ")")) + '"' : "") +
          ">" + icon("filter") + esc(T("listing.filters.toggle", null, "Filtros")) +
          // the count is a badge, not «(1)» in the word (the product owner's meeting 2026-11-24)
          (activos ? '<span class="lst-filtros-n" aria-hidden="true">' + activos + "</span>" : "") + "</button>"
        : "";
      var sortSel = WANT_PHONE_SORT ? sortSelectHtml() : "";
      var phonebar = toggle || sortSel ? '<div class="lst-phonebar">' + toggle + sortSel + "</div>" : "";
      return '<div class="lst-tools' + (blocks ? " lst-tools--filters" : "") +
        (abiertos ? " lst-tools--open" : "") + '">' + search + phonebar +
        (blocks ? '<div class="lst-selects">' + blocks + "</div>" : "") + "</div>";
    }
    function filtrosActivos() {
      var n = 0;
      if (hasF("publico") && state.publico !== "todos") n++;
      if (hasF("sexo") && state.sexo) n++;
      for (var k in state.facet) if (state.facet[k]) n++;
      return n;
    }
    // «Ordenar por …»: the sortable columns the table shows, plus the
    // suggested order of a ranked list.
    function sortSelectHtml() {
      var u = colapsoUniforme(COLS, ROWS, ROWS, false, KEEP_CONTEXT);
      var cols = COLS.filter(function (c, i) { return !u.skip[i] && c.sortable !== false && c.label; });
      if (!cols.length) return "";
      var opciones = (defKey === false
        ? '<option value=""' + (state.sortKey === false ? " selected" : "") + ">" +
          esc(T("listing.sort.suggested", null, "Ordenar: sugerido")) + "</option>"
        : "") + cols.map(function (c) {
          var k = sid(c), col = String(c.label);
          var lbl = col.charAt(0).toLowerCase() + col.slice(1);
          var full = T("listing.sort.by", { col: lbl }, "Ordenar por " + lbl);
          // fitSort() swaps in a shorter wording when the full one does not
          // fit the phone bar beside «Filtros» (demo review 2026-11-16: «Ordenar
          // por próxima disponibilidad» was cut mid-word at 390px).
          return '<option value="' + esc(k) + '"' + (state.sortKey === k ? " selected" : "") +
            ' data-full="' + esc(full) + '" data-mid="' + esc(T("listing.sort.by_short", { col: lbl }, "Por " + lbl)) +
            '" data-short="' + esc(col) + '">' + esc(full) + "</option>";
        }).join("");
      return '<select class="lst-select lst-sortsel" aria-label="' +
        esc(T("listing.sort.aria", null, "Ordenar la lista")) + '" data-sortsel>' + opciones + "</select>";
    }
    function colCls(col) {
      // lst-td-<tipo>/lst-td-sub quedan como hooks de estilo aunque mobile
      // (<640px, responsable del producto 2026-07-12) ya no arma tarjeta — es tabla real con
      // scroll horizontal, así que sólo lst-hide-sm/lst-r importan ahí.
      var c = [
        "lst-td-" + (col.t === "estado" ? "proximo" : col.t),
        "lst-col-" + sid(col)
      ];
      if (col.sub) c.push("lst-td-sub");
      if (col.right) c.push("lst-r");
      if (col.hideSm) c.push("lst-hide-sm");
      return ' class="' + c.join(" ") + '"';
    }
    function th(col) {
      var cls = colCls(col);
      if (!WANT_SORT || col.sortable === false)
        return "<th" + cls + ">" + esc(col.label || "") + "</th>";
      var on = state.sortKey === sid(col);
      var caret = on ? (state.sortDir > 0 ? " ↑" : " ↓") : "";
      return "<th" + cls + '><button type="button" class="lst-sort' + (on ? " on" : "") +
        '" data-sort="' + esc(sid(col)) + '">' + esc(col.label || "") + caret + "</button></th>";
    }

    // pastilla vieja usada SÓLO por la columna "estado" (my-requests.js:
    // status de una SOLICITUD, no de un servicio/médico) — se mantiene
    // byte-idéntica al comportamiento anterior, sin <a> ni link secundario.
    function estadoPill(bucket, dow, fecha, hora, nota) {
      var h = '<span class="lst-time lst-time--' + bucket + '">' +
        '<span class="lst-time-d">' + esc(dow) + "</span>" +
        (fecha ? '<span class="lst-time-sep"> </span><span class="lst-time-f">' + esc(fecha) + "</span>" : "") +
        (hora ? '<span class="lst-time-sep">, </span><span class="lst-time-h">' + esc(hora) + "</span>" : "") +
        "</span>";
      if (nota) h += '<span class="lst-time-note">' + esc(nota) + "</span>";
      return '<span class="lst-timecell">' + h + "</span>";
    }

    // true while drawing a group whose rows are all walk-in: the group's
    // title already says «sin turno, por llegada» (2026-11-24)
    var notaEnGrupo = false;
    function cellHtml(col, r, idx, personSubCol, sinFotos) {
      if (col.t === "action") {
        var actionHref = r[col.href || "accion_href"] || "";
        var actionLabel = r[col.key] || "";
        if (!actionHref || !actionLabel) return "";
        return '<a class="lst-action" href="' + esc(actionHref) + '">' +
          esc(actionLabel) + "</a>";
      }
      if (col.t === "estado") {
        var p = r[col.key] || {};
        if (p.dia) {
          var diaTxt = (Dates && Dates.dia(p.dia)) || "";
          if (!diaTxt) {
            diaTxt = String(p.v || "");
            var ci = diaTxt.lastIndexOf(", ");
            if (ci > 0 && p.hora) diaTxt = diaTxt.slice(0, ci);
            // El servidor escribe «Mañana, sábado 11»: la pastilla usa la palabra sola.
            var manana = T("date.tomorrow", null, "Mañana");
            if (diaTxt.indexOf(manana + ", ") === 0) diaTxt = manana;
          }
          var bucket = ORDEN.bucket(diasHasta(p.dia));
          var sp = diaTxt.indexOf(" ");
          return estadoPill(bucket, sp > 0 ? diaTxt.slice(0, sp) : diaTxt,
            sp > 0 ? diaTxt.slice(sp + 1) : "", p.hora || "", "");
        }
        var nota0 = p.nota || "";
        if (p.open) {
          var ab = abiertaPartes(p);
          return estadoPill("walkin", ab[0], ab[1] + (p.paraQuien || ""), "", nota0);
        }
        if (p.abre) return estadoPill("walkin",
          p.abre.dow, p.abre.fecha || "", p.abre.hora, nota0);
        return whenOrAsk(p);
      }
      // the notice of its service's page when the row carries one
      // (site_availability.with_notice), then the cell: the notice's title
      // leads and the hours follow it (usability round 27), never instead
      if (col.t === "proximo") return noticeHtml(r[col.key]) + proximoCell(col, r);
      function proximoCell(col, r) {
        var p = r[col.key] || {};
        // slot_href (si la fila lo trae) lleva ESE turno preseleccionado al
        // wizard (?slot=…): clic en la hora = hora elegida, sin re-mostrar la
        // grilla (responsable del producto, 2026-07-14). El href pelado queda para el nombre/fila.
        var href = r.slot_href || r[col.href || "href"] || "";
        var infoHref = r[col.more || "info_href"] || "";
        // Servicios de acceso directo (telemedicina, zoonosis, donación):
        // ocupan la misma columna de acción que un turno, con la promesa de
        // valor como etiqueta y una disponibilidad breve al lado.
        if (p.action && href) {
          return '<span class="lst-timecell">' +
            '<a class="lst-time lst-time--ya" href="' + esc(href) + '"' + nofollow(href) + ">" +
            esc(p.action) + '</a>' +
            (p.nota ? '<span class="lst-time-note">' + esc(p.nota) + '</span>' : '') +
            '</span>';
        }
        // Turno con fecha real → la pastilla ES el botón, en formato amigable
        // ("Hoy, 14:40" / "Martes 14 de julio, 15:00") color-codeada por
        // cercanía calibrada a hospital público (responsable del producto, 2026-07-11): ≤7 días
        // verde, 8-30 ámbar, >30 gris (ver ORDEN.bucket). + link "más horarios".
        if (p.dia) {
          var diaTxt = (Dates && Dates.dia(p.dia)) || "";
          if (!diaTxt) {
            diaTxt = String(p.v || "");
            var ci = diaTxt.lastIndexOf(", ");
            if (ci > 0 && p.hora) diaTxt = diaTxt.slice(0, ci);
            // El servidor escribe «Mañana, sábado 11»: la pastilla usa la palabra sola.
            var manana = T("date.tomorrow", null, "Mañana");
            if (diaTxt.indexOf(manana + ", ") === 0) diaTxt = manana;
          }
          var bucket = ORDEN.bucket(diasHasta(p.dia));
          var sp = diaTxt.indexOf(" ");
          var dow = sp > 0 ? diaTxt.slice(0, sp) : diaTxt;
          var fecha = sp > 0 ? diaTxt.slice(sp + 1) : "";
          return '<span class="lst-timecell">' +
            timePill(bucket, dow, fecha, p.hora || "", href, fechaCorta(p.dia, p.hora || ""),
              fechaSola(p.dia, p.hora || "")) +
            moreLink(infoHref, href, bucket) + "</span>";
        }
        // Walk-in con horario del cartel → texto verde plano SIN pastilla,
        // "Atiende ahora hasta las X" (abierto) / "Abre..." (futuro) + sufijo
        // muted fijo "por orden de llegada" (responsable del producto, 2026-07-12: la info de modo
        // que vivía en la columna Turno ahora vive acá).
        if (p.open) {
          var t1 = abiertaTexto(p) + (p.paraQuien || "");
          return openText(t1, notaEnGrupo ? "" : T("listing.walkin.order_note", null, "sin turno, por llegada")) +
            horasLink(p, infoHref || href);
        }
        if (p.abre) {
          var t2 = p.abre.dow + (p.abre.fecha ? " " + p.abre.fecha : "") + (p.abre.hora ? ", " + p.abre.hora : "");
          return openText(t2, notaEnGrupo ? "" : T("listing.walkin.order_note", null, "sin turno, por llegada")) +
            horasLink(p, infoHref || href);
        }
        // Sin fecha ni horario parseable pero RESERVABLE → botón en TINTA
        // "Sacar turno" con la aclaración al lado como texto plano ("La fecha
        // la confirma el centro") — mockup el responsable del producto 2026-07-14: el botón dice la
        // acción, la nota es información y no viste chrome de botón.
        // Sin "más horarios": no hay horarios que mostrar.
        // the server's next step rides on `proximo.remedio`, beside `habilita`
        if (p.kind === "solicitud" && p.habilita) {
          return habilitaCell(p.remedio ? Object.assign({}, p.habilita, { remedio: p.remedio }) : p.habilita, r);
        }
        if (p.kind === "solicitud" && href) {
          return '<span class="lst-timecell">' +
            '<a class="lst-time lst-time--pedir" href="' + esc(href) + '"' + nofollow(href) + ">"
            + esc(T("listing.book", null, "Sacar turno")) + "</a>" +
            '<span class="lst-time-note">'
            + esc(T("listing.date_confirmed", null, "La fecha la confirma el centro"))
            + "</span></span>";
        }
        // «Turno en admisión de <centro>»: the desk is often at ANOTHER
        // center than the one that sees the patient (Fonoaudiología: seen at
        // CAPS Ostende, appointment at CAPS Valeria del Mar), so its name is
        // the link to that center's page — the address the patient needs
        // (the product owner's hub, 2026-11-16).
        // Walk-in sin horario → texto de siempre, y a quién preguntar (ronda 56).
        return whenOrAsk(p);
      }
      if (col.t === "link") {
        var href = r[col.href] || "";
        // Jerarquía (responsable del producto, 2026-07-11): la ENTIDAD (servicio/médico/estudio) es
        // el link prominente en accent; el contexto secundario (especialidad,
        // centro) se atenúa con `sub` — link gris con subrayado punteado, menos
        // visible que la entidad y la acción "Sacar turno", sin dejar de leerse
        // como link (accent-is-link: subrayado = afordancia de link a reposo).
        var nameCls = "lst-name" + (col.sub ? " lst-name--sub" : "");
        // médico/agenda demo (responsable del producto, 2026-07-10): tag chico junto al NOMBRE (la
        // celda con avatar), dentro del mismo link — no es un link aparte.
        var demoTag = r.demo && col.avatar ? '<span class="lst-tag lst-tag--demo">demo</span>' : "";
        if (col.avatar) {
          // avatar + nombre = UN solo link (accent-is-link: un link por celda, sin
          // anchors anidados); el avatar clickeable es parte del mismo <a>.
          // En filas de profesionales, la especialidad forma una sola identidad
          // visual con el nombre. Se mantiene dentro de esta celda para que el
          // retrato centre contra el bloque completo, no contra una línea suelta.
          var av = "";
          if (r.avatar) av = '<span class="lst-av lst-av--ph" style="' + esc(r.avatar) + '"></span>';
          // no photo: the SAME neutral initials for every doctor (review P37),
          // derived from the name when a payload did not send them. They only
          // keep the names of a mixed table on one edge: a table where nobody
          // has a photo draws none (`sinFotos`), and a phone card never does
          // (CSS) — no photo, no column (the product owner, 2026-11-16).
          else if (!sinFotos) {
            var ini = r.avatar_ini != null && r.avatar_ini !== "" ? r.avatar_ini : iniciales(r[col.key]);
            if (ini) av = '<span class="lst-av">' + esc(ini) + "</span>";
          }
          var personSub = personSubCol && r[personSubCol.key]
            ? '<span class="lst-person-specialty">' + esc(r[personSubCol.key]) + "</span>"
            : "";
          // `pista`: what the specialty means, on its own line (front desk, 2026-12-01)
          var personHint = r.pista ? '<span class="lst-person-hint">' + esc(r.pista) + "</span>" : "";
          return '<a class="lst-linkcell lst-linkcell--av" href="' + esc(href || "#") + '">' + av +
            '<span class="lst-person-copy"><span class="' + nameCls + '">' + esc(r[col.key] || "") +
            "</span>" + personSub + personHint + "</span>" + demoTag + "</a>";
        }
        // `<key>_sub` (+ `<key>_sub_href`): the unit or venue inside the
        // place, on its own line under it — «Hospital de Pinamar» /
        // «Oncología, Hospital de Día», never one long line joined by «·»
        // (the product owner, 2026-11-24). Twin of site_listing_render.
        var subTxt = r[col.key + "_sub"] || "";
        var subHref = r[col.key + "_sub_href"] || "";
        var under = !subTxt ? "" : subHref
          ? '<a class="stz-link lst-under" href="' + esc(subHref) + '">' + esc(subTxt) + "</a>"
          : '<span class="lst-under">' + esc(subTxt) + "</span>";
        if (!href) {
          if (!r[col.key]) return "";
          var txt = '<span class="lst-txt' + (col.sub ? " lst-txt--sub" : "") + '">' + esc(r[col.key]) + "</span>";
          return under ? '<span class="lst-linkcell lst-linkcell--two">' + txt + under + "</span>" : txt;
        }
        // `<href>_ext`: a link out of the site (the address → Google Maps), new tab.
        var ext = r[col.href + "_ext"] ? ' target="_blank" rel="noopener noreferrer"' : "";
        var link = '<a class="' + nameCls + '" href="' + esc(href) + '"' + ext + ">" + esc(r[col.key] || "") + "</a>" + under;
        // `col.ico`: the row's glyph in a chip; name (+ under) beside it.
        var ico = col.ico && r[col.ico] ? r[col.ico] : "";
        if (ico) {
          // The chip is a tap target too (the name's twin link, out of the tab order).
          return '<span class="lst-linkcell lst-linkcell--ico"><a class="lst-glyph" href="' + esc(href) + '"' + ext +
            ' tabindex="-1" aria-hidden="true"><img src="' + esc(ico) +
            '" alt="" width="26" height="26" loading="lazy"></a><span class="lst-linkcell' +
            (under ? " lst-linkcell--two" : "") + '">' + link + "</span></span>";
        }
        return '<span class="lst-linkcell' + (under ? " lst-linkcell--two" : "") + '">' + link + "</span>";
      }
      if (col.t === "orden") {
        // "Con orden" ya no es pill (ui-rules 2026-07-14: pill sólo si DEBE ser
        // pill): texto en tinta + icono ⓘ, y el conjunto sigue siendo el botón
        // que abre el popover que explica la orden (mismo data-orden). A row
        // that needs no referral says nothing (the product owner, 2026-11-16:
        // absence draws nothing); every row without one still collapses into the
        // sentence above the table (colapsoUniforme).
        return r[col.key]
          ? '<button type="button" class="lst-orden" data-orden="' + idx + '">'
            + esc(T("listing.order.with", null, "Con orden")) + icon("info", "lst-orden-i") + "</button>"
          : "";
      }
      if (col.t === "lugar") {
        // Estudios (responsable del producto, 2026-07-18): el centro con más horas, linkeado igual
        // que Especialidad/Centro (dashed-underline .lst-name--sub) — ya no
        // "3 centros" en texto plano. Cuando hay más de un centro, un botón de
        // texto "+N" al lado abre el popover "También se hace en" con el
        // resto (también linkeados). El "+N" es <button>, así que el click
        // nunca dispara el link de la fila (tr[data-href] ya ignora a/button).
        var lhref = r[col.href] || "";
        var lnombre = r[col.key] || "";
        var extra = r[col.extra] || [];
        // Nothing to name (Kinesiología's own row on a center page): an empty
        // cell, so no «·» and no gap hang before «Con orden».
        if (!lnombre && !extra.length) return "";
        var lhtml = lhref
          ? '<a class="lst-name lst-name--sub" href="' + esc(lhref) + '">' + esc(lnombre) + "</a>"
          : '<span class="lst-txt lst-txt--sub">' + esc(lnombre) + "</span>";
        if (extra.length) {
          lhtml += ' <button type="button" class="lst-masbtn" data-lugarmas="' + idx + '">+' + extra.length + "</button>";
        }
        return '<span class="lst-linkcell">' + lhtml + "</span>";
      }
      if (col.t === "dot") {
        // valor booleano genérico + punto de estado: r[col.key] = {ok, label}
        // (label ya viene traducido por el caller — el motor no conoce
        // vocabulario de ninguna pantalla puntual). Usado hoy por
        // account.mine.lab (En rango/Fuera de rango); cualquier otra tabla
        // que necesite "punto + texto de estado" reusa el mismo tipo.
        var dv = r[col.key] || {};
        return '<span class="lst-dot lst-dot--' + (dv.ok ? "ok" : "out") + '">' +
          '<span class="lst-dot-i"></span>' + esc(dv.label || "") + "</span>";
      }
      // outKey (genérico, responsable del producto 2026-08-05): un valor de texto que se pinta en
      // el color de alerta cuando el dato que acompaña está fuera de lo
      // esperado (r[col.outKey] truthy) — sin acoplar el motor a NINGÚN
      // vocabulario de pantalla puntual (hoy: el resultado de un análisis
      // fuera de rango). Ninguna columna existente pasa outKey, así que esto
      // no mueve un solo píxel de una tabla que no lo pida.
      var outCls = (col.outKey && r[col.outKey]) ? " lst-txt--out" : "";
      return '<span class="lst-txt' + (col.sub ? " lst-txt--sub" : "") + outCls + '">' + esc(r[col.key] || "") + "</span>";
    }

    function tableHtml(rows) {
      if (!rows.length) {
        // A query that finds nothing with no filter set never asks to remove
        // a filter; on a center's page it names the center and offers the
        // whole site's search and the center's own full list (round 13, J2)
        var qv = String(state.q || "").trim();
        var vacio = qv && !filtrosActivos()
          ? emptyQueryText(qv)
          : (opts.emptyFilter || T("listing.empty_filtered", null, "No hay resultados. Probá quitar un filtro."));
        return '<div class="lst-body"><p class="lst-empty">' + esc(vacio) + "</p>" +
          searchAllHtml(state.q, opts.searchAllHref) + centerAllHtml(state.q, opts.searchAllHref) + "</div>";
      }
      // columnas uniformes (todas las filas dicen lo mismo) colapsan a una
      // nota única al pie — ver colapsoUniforme arriba.
      var u = colapsoUniforme(COLS, rows, ROWS, SECTION, KEEP_CONTEXT);
      var RCOLS = COLS.filter(function (c, i) { return !u.skip[i]; });
      // lst-row-av: la fila tiene columna con avatar (médico) → en mobile el botón
      // y el centro se alinean DEBAJO del nombre, no del avatar (responsable del producto, 2026-07-15).
      var hasAv = RCOLS.some(function (c) { return c.avatar; });
      // En pantallas angostas la especialidad forma parte de la identidad visual
      // del profesional: nombre y especialidad comparten celda y el avatar se
      // centra contra ambas líneas. En escritorio ancho, la misma especialidad
      // vuelve a su columna canónica para que la tabla sea más fácil de escanear.
      // CSS muestra una sola de las dos representaciones en cada breakpoint.
      var personSubCol = hasAv
        ? RCOLS.find(function (c) { return c.key === "especialidad"; })
        : null;
      var TCOLS = RCOLS;
      // Asked of the WHOLE list, not of the rows a search leaves: names must
      // not jump sideways while the person types.
      var sinFotos = hasAv && !ROWS.some(function (r) { return r.avatar; });
      // Etiqueta de campo en mobile (data-l -> content:attr(data-l), sólo
      // consumida por el CSS de :has(tr.lst-grp)): la PRIMERA columna es la
      // identidad de la fila (el mockup la agranda y no la etiqueta, igual
      // que .lst-name en toda otra tabla del sitio) — las demás sí llevan
      // su etiqueta, porque en una tabla agrupada no hay encabezado visible
      // que las distinga (mobile esconde el <thead> entero).
      var hasGrupos = rows.some(function (r) { return r.grupo; });
      // A section's group rows are sub-headings, not lab reports: no field labels.
      if (SECTION || HEADS) hasGrupos = false;
      var lastGrupoId;
      var walkinG = gruposWalkin(rows, TCOLS.filter(function (c) { return c.t === "proximo"; })[0]);
      var body = rows.map(function (r, i) {
        var grpHtml = "";
        if (r.grupo && r.grupo.id !== lastGrupoId) {
          lastGrupoId = r.grupo.id;
          grpHtml = grupoRowHtml(grupoConNota(r.grupo, walkinG[r.grupo.id]), TCOLS.length);
        }
        notaEnGrupo = !!(r.grupo && walkinG[r.grupo.id] && !r.grupo.secondary);
        // fila-link (opts.rowHref): toda la línea lleva al destino de la fila
        // (sacar turno); los links internos (especialidad) siguen siendo suyos.
        var rh = opts.rowHref && r[opts.rowHref];
        var trc = ((rh ? "lst-rowlink " : "") +
          (hasAv ? "lst-row-av" : "")).trim();
        return grpHtml + "<tr" + (trc ? ' class="' + trc + '"' : "") + (rh ? ' data-href="' + esc(rh) + '"' : "") + ">" +
          TCOLS.map(function (c, ci) {
            var label = (hasGrupos && ci > 0) ? ' data-l="' + esc(c.label || "") + '"' : "";
            return "<td" + colCls(c) + label + ">" + cellHtml(c, r, i, personSubCol, sinFotos) + "</td>";
          }).join("") + "</tr>";
      }).join("");
      notaEnGrupo = false;
      // Search results are a mix: a lone «No hace falta orden médica.» under
      // them belongs to no row, and a row without an order draws nothing
      // (usability round 11, J17).
      // The home draws its results already searched (opts.searchResults): no
      // query of its own, the same rule (usability round 12, J30).
      var buscado = !!norm(state.q) || opts.searchResults === true;
      // A note a list above on the same page already says (opts.notesSaid,
      // site_page_doctors._order_note_said) is not said again (round 12).
      // Under a query the list above may be filtered empty, so the note is
      // said here again rather than nowhere.
      var dichas = norm(state.q) ? [] : (opts.notesSaid || []);
      // ¿la lista compara centros? sólo con la columna dibujada (R6)
      var elegir = eligeLugar(COLS, u.skip);
      var notas = u.tipos.filter(function (t) { return !(t === "sin_orden" && buscado) && dichas.indexOf(t) < 0; }).map(function (t) {
        return '<p class="lst-note">' + esc(notaColapso(t, rows.length, elegir)) + "</p>";
      }).join("");
      // 901–1120 a doctors' table is ONE grid, its rows on subgrid (CSS), so
      // the time column is as wide as its widest pair in every row. Its tracks are
      // the columns this table actually shows — the specialty sits inside the
      // name cell there — so a column the page dropped (no Centro on a
      // center's page) or a uniform one collapsed into a note leaves no empty
      // track. Both CSS copies (here and chat-widget.mjs) read --lst-av-grid.
      var avGrid = hasAv ? TCOLS.filter(function (c) { return sid(c) !== "especialidad"; })
        .map(function (c) { return AV_TRACK[sid(c)] || AV_TRACK._; }).join(" ") : "";
      if (SECTION)
        return '<div class="lst-body">' +
          (opts.title ? '<h2 class="lst-h lst-h--sec">' + esc(opts.title) + "</h2>" : "") +
          '<div class="lst-scroll"><table class="lst-table lst-table--sec"><colgroup>' +
          TCOLS.map(function (c) { return '<col class="lst-c-' + esc(sid(c)) + '">'; }).join("") +
          "</colgroup><tbody>" + body + "</tbody></table></div>" + notas + "</div>";
      return '<div class="lst-body"><div class="lst-scroll"><table class="lst-table"' +
        (avGrid ? ' style="--lst-av-grid:' + avGrid + '"' : "") + "><thead><tr>" +
        TCOLS.map(th).join("") + "</tr></thead><tbody>" + body + "</tbody></table></div>" +
        notas + "</div>";
    }

    // ---- interacción -----------------------------------------------------
    function wire(rows) {
      var s = slot.querySelector(".lst-search");
      if (s) {
        placeholderPorAncho(s);
        s.addEventListener("input", function () {
          state.q = s.value;
          writeUrl();
          // The examples are for an empty box: under a typed query they are
          // noise (usability round 8 J114).
          var ejemplos = slot.querySelector(".lst-examples");
          if (ejemplos) ejemplos.hidden = !!state.q;
          var rows2 = conSinTurno(visible());
          var wrap = slot.querySelector(".lst-body");
          // Driver de grupo sin match propio: cuerpo vacío (el resultado puede
          // estar en la tabla hermana) — no el cartel "no hay resultados".
          var driverVacio = IS_DRIVER && state.q && rows2.length === 0;
          var tmp = document.createElement("div");
          tmp.innerHTML = driverVacio ? '<div class="lst-body"></div>' : tableHtml(rows2);
          if (wrap) wrap.replaceWith(tmp.firstChild);
          bindTable(rows2);
          tituloSegun(rows2);
          // Difundir a las tablas hermanas del grupo (filtran y se ocultan si
          // quedan vacías) — la caja de ESTE listado conserva foco y cursor.
          if (IS_DRIVER) (GROUPS[GROUP] || []).forEach(function (g) { if (g.mount !== mount) g.apply(s.value); });
          if (IS_DRIVER) arrangeGroup();
          // Con las hermanas ya filtradas: si nadie del grupo tiene filas, el link.
          if (driverVacio) {
            var vacio = slot.querySelector(".lst-body");
            if (vacio) vacio.innerHTML = driverEmptyInner();
          }
          logSearch(s.value, rows2.length);
        });
        s.addEventListener("blur", function () { flushSearchLog(s.value, visible().length); });
        s.addEventListener("keydown", function (e) {
          if (e.key === "Enter") flushSearchLog(s.value, visible().length);
        });
        slot.querySelectorAll("[data-search-example]").forEach(function (a) {
          a.addEventListener("click", function (e) {
            e.preventDefault();
            s.value = a.getAttribute("data-search-example") || "";
            s.dispatchEvent(new Event("input", { bubbles: true }));
            s.focus();
          });
        });
      }
      var pubSel = slot.querySelector("[data-pubk]");
      if (pubSel) pubSel.addEventListener("change", function () { state.publico = pubSel.value; writeUrl(); render(); });
      var sexSel = slot.querySelector("[data-sexok]");
      if (sexSel) sexSel.addEventListener("change", function () { state.sexo = sexSel.value || null; writeUrl(); render(); });
      FACETS.forEach(function (f) {
        slot.querySelectorAll("[data-facet-" + f.key + "]").forEach(function (b) {
          b.addEventListener("click", function () { state.facet[f.key] = b.getAttribute("data-facet-" + f.key); writeUrl(); render(); });
        });
      });
      slot.querySelectorAll("[data-facetk]").forEach(function (sel) {
        sel.addEventListener("change", function () { state.facet[sel.getAttribute("data-facetk")] = sel.value; writeUrl(); render(); });
      });
      var filtrosBtn = slot.querySelector("[data-filtros]");
      if (filtrosBtn) filtrosBtn.addEventListener("click", function () {
        var tools = slot.querySelector(".lst-tools");
        var abrir = !tools.classList.contains("lst-tools--open");
        state.filtrosAbiertos = abrir;
        tools.classList.toggle("lst-tools--open", abrir);
        filtrosBtn.setAttribute("aria-expanded", abrir ? "true" : "false");
        if (abrir) fitSelects();
      });
      var sortSel = slot.querySelector("[data-sortsel]");
      if (sortSel) sortSel.addEventListener("change", function () {
        state.sortKey = sortSel.value || defKey;
        state.sortDir = 1;
        render();
      });
      bindTable(rows);
    }
    function bindTable(rows) {
      slot.querySelectorAll("[data-sort]").forEach(function (b) {
        b.addEventListener("click", function () {
          var k = b.getAttribute("data-sort");
          if (state.sortKey === k) state.sortDir *= -1; else { state.sortKey = k; state.sortDir = 1; }
          render();
        });
      });
      slot.querySelectorAll("[data-orden]").forEach(function (b) {
        b.addEventListener("click", function (e) { e.preventDefault(); openOrden(b); });
      });
      slot.querySelectorAll("[data-lugarmas]").forEach(function (b) {
        b.addEventListener("click", function (e) {
          e.preventDefault();
          var i = parseInt(b.getAttribute("data-lugarmas"), 10);
          openLugarMas(b, rows[i]);
        });
      });
      slot.querySelectorAll("tr[data-href]").forEach(function (tr) {
        tr.addEventListener("click", function (e) {
          if (e.target.closest("a,button,summary,details")) return;
          location.href = tr.getAttribute("data-href");
        });
      });
    }

    // popover de la orden médica
    var openPop = null;
    function openOrden(anchor) {
      closePop();
      var link = opts.orden_link || "/d/clinica";
      var p = document.createElement("div");
      p.className = "lst-pop";
      p.innerHTML =
        "<p>" + T("listing.order.what", null,
          "Necesitás una <b>orden médica de derivación</b> (con PAMI, la OME — Orden Médica Electrónica).")
        + "</p><p>" + T("listing.order.how", null,
          "La hace tu médico de cabecera o un clínico. Subís la foto de la orden cuando pedís el turno.")
        + "</p>" +
        '<a class="lst-poplink" href="' + esc(link) + '">'
        + esc(T("listing.order.get", null, "Conseguir la orden en Medicina General")) + "</a>";
      document.body.appendChild(p);
      var r = anchor.getBoundingClientRect();
      p.style.top = (window.scrollY + r.bottom + 6) + "px";
      p.style.left = Math.max(10, window.scrollX + r.left) + "px";
      openPop = p;
      setTimeout(function () { document.addEventListener("click", onDoc, true); }, 0);
      function onDoc(e) { if (!p.contains(e.target) && e.target !== anchor) closePop(); }
      p._onDoc = onDoc;
    }
    function closePop() {
      if (openPop) { document.removeEventListener("click", openPop._onDoc, true); openPop.remove(); openPop = null; }
    }

    // popover "También se hace en" (columna lugar, estudios en más de un
    // centro) — mismo mecanismo que openOrden (un solo popover a la vez,
    // cierra con click afuera). 2+ centros = lista real, un link por línea
    // (ui-rules: nunca una sola línea unida por ' · ').
    function openLugarMas(anchor, r) {
      closePop();
      var extra = (r && r.lugar_mas) || [];
      if (!extra.length) return;
      var p = document.createElement("div");
      p.className = "lst-pop";
      p.innerHTML = '<p class="lst-pop-title">'
        + esc(T("listing.also_at", null, "También se hace en")) + "</p>" +
        '<ul class="lst-pop-list">' + extra.map(function (c) {
          return '<li><a class="lst-poplink" href="' + esc(c.href) + '">' + esc(c.nombre) + "</a></li>";
        }).join("") + "</ul>";
      document.body.appendChild(p);
      var rr = anchor.getBoundingClientRect();
      p.style.top = (window.scrollY + rr.bottom + 6) + "px";
      p.style.left = Math.max(10, window.scrollX + rr.left) + "px";
      openPop = p;
      setTimeout(function () { document.addEventListener("click", onDoc, true); }, 0);
      function onDoc(e) { if (!p.contains(e.target) && e.target !== anchor) closePop(); }
      p._onDoc = onDoc;
    }
  }

  // ---- estilos (una vez) ----------------------------------------------------
  // The stylesheet is a FILE (static/platform/listing.css), not a string this
  // module injects: the server page links it in the head of the slot it draws
  // (`<link data-lst-css>`, site_listing._listing_block) so the table is
  // styled from the first paint. A client caller on a page that has no such
  // link (the account's lab results, the order upload) gets it from here, once.
  function injectStyle() {
    if (document.querySelectorAll("link[data-lst-css]").length) return;
    var url = (typeof window !== "undefined" && window.SANA_STATIC && window.SANA_STATIC["platform/listing.css"]) || "";
    if (!url || !document.head) return;
    var link = document.createElement("link");
    link.rel = "stylesheet"; link.href = url;
    link.setAttribute("data-lst-css", "");
    document.head.appendChild(link);
  }

  // A listing stylesheet still on its way: `then` runs when it loads, fails,
  // or after CSS_WAIT_MS (a link that failed before anyone listened never
  // says so), and the answer is true; false when every sheet is in or
  // settled. A sheet that loads after the cap runs every `then` that measured
  // without it once more, the lists that asked after the cap too. One pair
  // of listeners per link, however many lists ask.
  var CSS_WAIT_MS = 3000;
  var cssIn = false;
  function listenCss(link) {
    var timer;
    var run = function (fns) { if (fns) fns.forEach(function (f) { f(); }); };
    // Loaded or failed. After the cap the lists already measured on the
    // default styles: a late load has them measure again on the styled table.
    var settle = function () {
      clearTimeout(timer);
      link.__lstSettled = true;
      var fns = link.__lstWait, late = link.__lstLate;
      link.__lstWait = link.__lstLate = null;
      run(fns || (cssReady(link) ? late : null));
    };
    var giveUp = function () {
      var fns = link.__lstWait;
      link.__lstWait = null;
      // no list waits on it again; a late load still calls these back
      link.__lstLate = fns.slice();
      run(fns);
    };
    link.__lstWait = [];
    link.addEventListener("load", settle, { once: true });
    link.addEventListener("error", settle, { once: true });
    timer = setTimeout(giveUp, CSS_WAIT_MS);
  }
  function whenListingCss(then) {
    if (cssIn || typeof document === "undefined" || !document.querySelectorAll) return false;
    var links = document.querySelectorAll("link[data-lst-css]");
    var late = false;
    for (var i = 0; i < links.length; i++) {
      var l = links[i];
      if (l.__lstSettled || cssReady(l)) continue;
      if (l.__lstLate) {
        // given up: measure now, and again if it ever loads
        if (l.__lstLate.indexOf(then) < 0) l.__lstLate.push(then);
        late = true;
        continue;
      }
      if (!l.__lstWait) listenCss(l);
      if (l.__lstWait.indexOf(then) < 0) l.__lstWait.push(then);
      return true;
    }
    // Every sheet in or failed: the document is not asked again (a page
    // without a link yet may still get one from injectStyle).
    cssIn = links.length > 0 && !late;
    return false;
  }

  // ---- the short placeholder of a narrow phone (usability round 30, J17) ---
  // «Servicio, estudio o especialidad» was cut at 390 px: a box that carries
  // `data-placeholder-short` shows that one at 400 px or less, the long one
  // above, and follows a rotation. One media listener for every box.
  var NARROW_SEARCH = "(max-width:400px)";
  var _narrowQuery = null;

  function _applyPlaceholder(inp, narrow) {
    var corto = inp.getAttribute("data-placeholder-short");
    if (!corto) return;
    if (!inp.hasAttribute("data-placeholder-long")) {
      inp.setAttribute("data-placeholder-long", inp.getAttribute("placeholder") || "");
    }
    inp.setAttribute("placeholder", narrow ? corto : inp.getAttribute("data-placeholder-long"));
  }

  function placeholderPorAncho(inp) {
    if (typeof window === "undefined" || !window.matchMedia) return;
    if (!_narrowQuery) {
      _narrowQuery = window.matchMedia(NARROW_SEARCH);
      var alCambiar = function () {
        var todos = document.querySelectorAll("input[data-placeholder-short]");
        for (var i = 0; i < todos.length; i++) _applyPlaceholder(todos[i], _narrowQuery.matches);
      };
      if (_narrowQuery.addEventListener) _narrowQuery.addEventListener("change", alCambiar);
      else if (_narrowQuery.addListener) _narrowQuery.addListener(alCambiar);
    }
    _applyPlaceholder(inp, _narrowQuery.matches);
  }

  // ---- logging de búsquedas (analytics para un futuro reporte admin) --------
  // Compartido por TODO buscador del sitio que use listado.js (el .lst-search
  // que se dibuja solo con >15 filas, en médicos/estudios/centros/etc.). Loguea
  // la query FINAL asentada — 1500ms sin tipear — nunca cada tecla, y una sola
  // vez por valor distinto (dedup contra la última logueada). blur/Enter la
  // asientan de una. Cero impacto en la búsqueda si el beacon falla: el envío
  // va en try/catch silencioso y nunca bloquea ni demora el render.
  var _logTimer = null;
  var _logLastQ = null;
  // Random id of this page load (kept nowhere): lets the report glue the
  // prefixes of one typing session into the longest query.
  var SEARCH_SID = Math.random().toString(36).slice(2, 12) + Date.now().toString(36);

  function _sendSearchLog(q, resultados) {
    var origen = (typeof location !== "undefined" && location.pathname) || "";
    var jid = "";
    try { jid = (typeof sessionStorage !== "undefined" && sessionStorage.getItem("hr_jid")) || ""; } catch (e) { /* sin sesión */ }
    var payload = JSON.stringify({ q: q, resultados: resultados, origen: origen, sid: SEARCH_SID, jid: jid });
    try {
      if (typeof navigator !== "undefined" && navigator.sendBeacon) {
        navigator.sendBeacon("/api/search-log", new Blob([payload], { type: "application/json" }));
        return;
      }
    } catch (e) { /* sigue al fallback */ }
    try {
      if (typeof fetch === "function") {
        fetch("/api/search-log", {
          method: "POST", headers: { "Content-Type": "application/json" },
          body: payload, keepalive: true
        }).catch(function () {});
      }
    } catch (e) { /* analytics: nunca debe romper la búsqueda */ }
  }

  function logSearch(q, resultados) {
    q = String(q || "").trim();
    if (_logTimer) { clearTimeout(_logTimer); _logTimer = null; }
    if (q.length < 2 || q === _logLastQ) return;
    _logTimer = setTimeout(function () {
      _logTimer = null;
      _logLastQ = q;
      _sendSearchLog(q, resultados);
    }, 1500);
  }

  function flushSearchLog(q, resultados) {
    q = String(q || "").trim();
    if (_logTimer) { clearTimeout(_logTimer); _logTimer = null; }
    if (q.length < 2 || q === _logLastQ) return;
    _logLastQ = q;
    _sendSearchLog(q, resultados);
  }

  // ---- buscador arriba con el teclado abierto -------------------------------
  // En el teléfono, el teclado en pantalla se come la mitad de abajo y iOS
  // centra el input enfocado: la caja queda al medio y los resultados, abajo
  // del teclado, invisibles mientras se tipea (responsable del producto, 2026-09-02). Al enfocar
  // CUALQUIER input[type=search] del sitio paciente (los .lst-search y el #q
  // de la portada — por eso vive acá y no en wire(): un listener global cubre
  // también los buscadores propios de las páginas que cargan listado.js), la
  // página se desplaza para dejar la caja pegada abajo de la nav, con los
  // resultados a la vista en el espacio que el teclado deja libre. El retardo
  // deja terminar el auto-scroll + teclado de iOS, que si no pisa el nuestro.
  function pinSearchTop(el) {
    if (typeof window === "undefined" || !window.matchMedia) return;
    if (!window.matchMedia("(max-width:900px)").matches) return;
    var box = (el.closest && el.closest(".lst-searchbox,.searchbox")) || el;
    setTimeout(function () {
      if (document.activeElement !== el) return;
      var nav = parseFloat(getComputedStyle(document.documentElement)
        .getPropertyValue("--stznav-h")) || 0;
      var y = window.scrollY + box.getBoundingClientRect().top - nav - 10;
      window.scrollTo({ top: Math.max(y, 0), behavior: "smooth" });
    }, 350);
  }

  // ---- boot -----------------------------------------------------------------
  function boot() {
    injectStyle();
    document.querySelectorAll("[data-listado]").forEach(function (m) {
      if (m.__lst) return; m.__lst = 1;
      var raw = m.querySelector(".lst-data");
      if (!raw) return;
      var p; try { p = JSON.parse(raw.textContent); } catch (e) { return; }
      initMount(m, p);
    });
    // every box with a short placeholder, the home's own #q included
    var cortos = document.querySelectorAll("input[data-placeholder-short]");
    for (var i = 0; i < cortos.length; i++) placeholderPorAncho(cortos[i]);
  }
  if (typeof document !== "undefined") {
    var startBoot = function () { boot(); };
    if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", startBoot);
    else startBoot();
    document.addEventListener("focusin", function (e) {
      var t = e.target;
      if (t && t.matches && t.matches('input[type="search"]')) pinSearchTop(t);
    });
  }

  function render(el, payload) {
    injectStyle();
    el.setAttribute("data-listado", "");
    el.__lst = 1;
    initMount(el, payload);
    // Drawn on the client before listing.css is in, the table would paint as
    // the browser's default one, a «Sacar…» a bare link for a moment: it stays
    // unpainted (its place kept) until the sheet lands, fails, or CSS_WAIT_MS
    // passes (no-flash, 2026-11-19).
    if (el.style && whenListingCss(function () { el.style.visibility = ""; })) el.style.visibility = "hidden";
  }

export {
  render,
  METRICS as metrics,
  ORDEN as orden,
  expandCols,
  colapsoUniforme as colapso,
  notaColapso as nota,
  eligeLugar,
  timePill,
  fechaCorta,
  fechaSola,
  habilitaCell,
  iniciales,
  withWeekdayArticle,
  walkinWindow,
  walkinAbre,
  walkinLectura,
  walkinVentanas,
  walkinCelda,
  abiertaSiempre,
  aperturaWalkin,
  abiertaTexto,
  horaBreve,
  openText,
  admisionText,
  whenOrAsk,
  moreLink,
  searchAllHtml,
  centerAllHtml,
  grupoRowHtml as grupoRow,
  horasLink,
  noticeHtml,
  gruposWalkin,
  grupoConNota,
  logSearch,
  flushSearchLog,
  pinSearchTop,
  leadFirst,
  tambienDespues
};
