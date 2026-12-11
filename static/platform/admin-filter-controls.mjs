/* One native-select builder for staff filters, and the one progressive-
   disclosure rule every staff list follows (empty → no data tools).

   Queue and request filters share a small ESM boundary rather than a browser
   global. It keeps their escaping, selected-value behavior, and native-select
   affordance consistent while each screen keeps its own data semantics. */
function esc(value) {
  return String(value == null ? "" : value).replace(/[&<>"']/g, function (ch) {
    return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[ch];
  });
}

export function select(spec) {
  var options = (spec.options || []).map(function (option) {
    return '<option value="' + esc(option.value) + '"'
      + (String(option.value) === String(spec.value == null ? "" : spec.value) ? " selected" : "") + ">"
      + esc(option.label) + "</option>";
  }).join("");
  return '<select class="' + esc(spec.className || "adm-sel") + '"'
    + (spec.label ? ' aria-label="' + esc(spec.label) + '"' : "") + attrText(spec.attrs) + ">" + options + "</select>";
}

export function fill(selectEl, options, value, labelFor) {
  if (!selectEl) return "";
  var current = value == null ? selectEl.value : String(value);
  var first = selectEl.querySelector("option");
  var items = first ? [{ value: first.value, label: first.textContent }] : [];
  (options || []).forEach(function (option) {
    if (option && typeof option === "object") {
      items.push({ value: String(option.value || ""), label: option.label == null ? String(option.value || "") : String(option.label) });
    } else {
      items.push({ value: option, label: labelFor ? labelFor(option) : option });
    }
  });
  selectEl.innerHTML = items.map(function (option) {
    return '<option value="' + esc(option.value) + '">' + esc(option.label) + "</option>";
  }).join("");
  selectEl.value = current;
  return selectEl.value;
}

/* Progressive disclosure for every staff list (the product owner, 2026-10-26: «if there's
   no content, why to show all the ui? all over the admin panel»).

   Three states, decided once per render from the data, never from the DOM:
     · "empty"    — the screen has no rows at all: no search, no filters, no
                    column picker, no table header, no counters, no AI notice.
                    The title, ONE empty state that says what will appear here
                    and from where, and the screen's primary action remain.
     · "no-match" — there ARE rows, the filters hid them all: filters stay,
                    the empty state says so and offers «Quitar filtros».
     · "data"     — rows on screen.
   A screen marks its root with `data-disclosure` (applyDisclosure); the shell
   CSS (admin-direct.css) hides the toolbar band and the AI notice from that
   attribute, and each renderer simply skips its header row when nothing is
   listed. */
export function disclosure(o) {
  o = o || {};
  if (!(o.total > 0)) return "empty";
  if (!(o.shown > 0) && o.filtered) return "no-match";
  return "data";
}

export function applyDisclosure(root, state) {
  if (root && root.setAttribute) root.setAttribute("data-disclosure", state);
  return state;
}

/** Real choices a select offers: options with a non-empty value. */
export function choiceCount(selectEl) {
  if (!selectEl) return 0;
  return Array.prototype.filter.call(selectEl.querySelectorAll("option"), function (option) {
    return String(option.value || "") !== "";
  }).length;
}

/* Filters only for a list worth filtering (the product owner, 05.09 C1, again 21.10 and
   26.10: «fewer than ~10 records — do not draw filters at all… one shared
   helper»). A list shorter than FILTER_MIN_ROWS is read at a glance: no
   filter selects and no phone «Filtros» toggle. The search box is not a
   filter and is not governed by this. This is the ONE threshold — a screen
   passes its row count, never its own number. */
export var FILTER_MIN_ROWS = 10;

export function filtersWorth(rows) {
  return Number(rows) >= FILTER_MIN_ROWS;
}

/* The one decision for every staff filter: offered when the list is worth
   filtering (`rows`, see FILTER_MIN_ROWS) AND the data gives it at least two
   values to choose between (one doctor → no doctor filter). A filter that is
   already set is always offered, so it can be cleared. `rows` omitted = a
   choice that is not over a list (the state select that leads to the
   history): only the two-values rule applies. */
export function offerFilter(count, isSet, rows) {
  if (isSet) return true;
  return count >= 2 && (rows == null || filtersWorth(rows));
}

/* offerFilter() applied to a rendered select (sets `hidden`). `count`
   defaults to the select's own non-empty options; pass it when the options
   are a fixed list and the data decides how many of them can match. */
export function showIfChoice(selectEl, count, defaultValue, rows) {
  if (!selectEl) return false;
  var n = count == null ? choiceCount(selectEl) : count;
  var set = String(selectEl.value || "") !== String(defaultValue == null ? "" : defaultValue);
  var show = offerFilter(n, set, rows);
  selectEl.hidden = !show;
  return show;
}

/* ---- Empty state ---------------------------------------------------------
   THE line that stands where content would be (2026-11-30, the product
   owner: «one and the same code for every repeated thing in the panel»):
   nothing here yet, the filters hid every row, still loading, could not
   load. Every screen of the panel writes it HERE and nowhere else;
   `tests/admin-empty-one-source.test.mjs` scans the panel for one written
   by hand. Its look is one rule set in admin-direct.css (`.adm-empty-state`).

   Two mirrors, compared with this block by the same test: the shell's
   `window.sanaEmptyState` (static/root/admin-shell.js — a line drawn before
   any module arrived, or by a screen's inline script) and the Jinja macro
   of templates/admin/partials/empty.html (a line the server renders).

   o.kind    "empty" (nothing here yet, the default) · "no-match" (the
             filters hid every row) · "loading" · "error" (could not load,
             not found, no permission). Loading says role=status, error
             role=alert, unless `attrs` names a role of its own.
   o.title   the one line.
   o.text    a second line, only when the first cannot say it alone.
   o.link    { href, label, attrs }: a way out, at the end of the line
             (`attrs`: the data-* its screen's click handler reads).
   o.action  { label, attrs, accent, quiet, href }: the one button under it
             (with `href`, the same button as a link to another screen).
   o.inline  true inside a card, a panel or a table cell (no block padding).
   o.attrs   attributes of the root (id, hidden, data-*); a `class` is a
             hook for selectors, never a look of its own. */
var EMPTY_ROLE = { loading: "status", error: "alert" };

function emptyButtonHtml(a) {
  var attrs = Object.assign({}, a.attrs || {});
  var extra = attrs["class"];
  delete attrs["class"];
  var cls = 'class="btn' + (a.accent ? " btn-accent" : "") + (a.quiet ? " btn-quiet" : "")
    + (extra ? " " + esc(extra) : "") + '"';
  return a.href
    ? '<a ' + cls + ' href="' + esc(a.href) + '"' + attrText(attrs) + ">" + esc(a.label) + "</a>"
    : '<button type="button" ' + cls + attrText(attrs) + ">" + esc(a.label) + "</button>";
}

/** The empty state: what will appear here, and from where. */
export function emptyStateHtml(o) {
  o = o || {};
  var kind = o.kind || "empty";
  var attrs = {};
  if (EMPTY_ROLE[kind]) attrs.role = EMPTY_ROLE[kind];
  Object.assign(attrs, o.attrs || {});
  var extra = attrs["class"];
  delete attrs["class"];
  var linkAttrs = Object.assign({}, (o.link && o.link.attrs) || {});
  delete linkAttrs["class"];
  var link = o.link ? ' <a href="' + esc(o.link.href) + '"' + attrText(linkAttrs) + ">" + esc(o.link.label) + "</a>" : "";
  return '<div class="adm-empty-state' + (o.inline ? " adm-empty-inline" : "") + (extra ? " " + esc(extra) : "")
    + '" data-empty-state="' + esc(kind) + '"' + attrText(attrs) + ">"
    + '<p class="adm-empty-title">' + esc(o.title) + link + "</p>"
    + (o.text ? '<p class="adm-empty-text">' + esc(o.text) + "</p>" : "")
    + (o.action ? emptyButtonHtml(o.action) : "") + "</div>";
}

/** Filters hid every row: say so and offer the way back (the list's own
    «Quitar filtros»; a list with only a search box has no button). */
export function noMatchHtml(o) {
  o = o || {};
  return emptyStateHtml({
    kind: "no-match",
    title: o.title,
    inline: o.inline,
    attrs: o.attrs,
    action: o.clearLabel
      ? { label: o.clearLabel, attrs: Object.assign({ "data-clear-filters": "" }, o.clearAttrs || {}) }
      : null
  });
}

/** An empty state as the one row of a table body: one cell across every
    column. */
export function emptyRowHtml(colspan, o) {
  return '<tr><td colspan="' + esc(colspan) + '">' + emptyStateHtml(Object.assign({ inline: true }, o || {})) + "</td></tr>";
}

/* The AI notice (Decreto 742/2026, core/ai_register.py) goes with the content
   the AI produced, right before it — never as a plaque over a screen that has
   none. The screen decides `hasContent`; this owns the markup. */
export function aiNoticeHtml(o) {
  o = o || {};
  if (!o.hasContent) return "";
  return '<p class="adm-ai-notice" data-ai-notice="' + esc(o.kind || "clinical") + '">' + esc(o.text) + "</p>";
}

/** Return one stable, human-labelled option for every non-empty raw value. */
export function uniqueOptions(rows, valueFor, labelFor) {
  var values = new Map();
  (rows || []).forEach(function (row) {
    var value = String(valueFor(row) || "").trim();
    if (value && !values.has(value)) values.set(value, String(labelFor(row, value) || value));
  });
  return Array.from(values, function (entry) { return { value: entry[0], label: entry[1] }; })
    .sort(function (a, b) { return a.label.localeCompare(b.label, "es"); });
}

/* THE toolbar of a staff list (2026-11-29, the product owner: «I want one
   component for the toolbar, and you edit it»). Every list's row — search,
   filters, then the list's tools (column gear, export, icon buttons) — is
   emitted HERE and nowhere else; `tests/admin-toolbar-one-source.test.mjs`
   scans the panel for a row built by hand. A change to the markup, a class
   or an attribute of the row is made once in this block and reaches every
   screen; its styles live once in admin-direct.css (`.cnt-toolbar`).

   It lives in this module, not a file of its own, because every list already
   loads it: a separate file is one more request and one more loader per
   screen, and there is no CDN.

   A server-rendered row (Solicitudes) comes out of the Jinja mirror of this
   block, templates/admin/partials/toolbar.html; the same test renders both
   and compares them, so a change here is repeated there or it is red.

   The rows still written by hand (the queue's first paint on the server, the
   queue in its module) are counted in that test's
   PENDING ratchet, which only goes down. */
function attrText(attrs) {
  if (!attrs) return "";
  if (typeof attrs === "string") return attrs ? " " + attrs : "";
  return Object.keys(attrs).map(function (key) {
    var value = attrs[key];
    if (value === false || value == null) return "";
    return value === true ? " " + key : " " + key + '="' + esc(value) + '"';
  }).join("");
}

/** The one search input of a list. `label` names it for a screen reader and
    defaults to the placeholder; `attrs` carries the screen's own hooks. */
export function searchHtml(o) {
  o = o || {};
  var placeholder = o.placeholder == null ? "" : String(o.placeholder);
  var label = o.label == null ? placeholder : String(o.label);
  return '<input class="adm-search cnt-search" type="search" autocomplete="off"'
    + (o.id ? ' id="' + esc(o.id) + '"' : "")
    + ' value="' + esc(o.value == null ? "" : o.value) + '"'
    + ' placeholder="' + esc(placeholder) + '"'
    + (label ? ' aria-label="' + esc(label) + '"' : "")
    + attrText(o.attrs) + ">";
}

/** An icon-only tool of the row (same button as the column gear). */
export function toolHtml(o) {
  o = o || {};
  return '<button type="button" class="cnt-gear-btn"' + attrText(o.attrs)
    + ' aria-label="' + esc(o.label) + '" title="' + esc(o.label) + '">'
    + '<span class="adm-icon adm-icon-' + esc(o.icon) + '" aria-hidden="true"></span></button>';
}

/** The row. `search` is a searchHtml spec (or falsy for a list too short to
    search), `filters` and `tools` are markup the screen built with select()
    and the table engine's gear/export; `name` is the screen's own hook class
    (selectors and tests), never a place for layout of its own. */
export function toolbarHtml(o) {
  o = o || {};
  return '<div class="cnt-toolbar' + (o.name ? " " + esc(o.name) : "") + '"' + attrText(o.attrs) + ">"
    + '<div class="cnt-toolbar-filters">'
    + (o.search ? searchHtml(o.search) : "") + (o.filters || "")
    + "</div>"
    + '<div class="cnt-toolbar-right">' + (o.tools || "") + "</div></div>";
}

/* ---- Table head ----------------------------------------------------------
   The second part of the same request («the same about tables»): the header
   of a panel table, its sortable cell with the one arrow and `aria-sort`, the
   step of the sort and the reading of a sort gesture (click, Enter, Space)
   are written HERE; `tests/admin-table-one-source.test.mjs` scans the panel
   for a header cell built by hand. The width engine (admin-table.mjs) touches
   the document when it loads and a screen may run without it, so the markup
   lives in this module, which every list loads and a test imports as is. */

/** One header cell. `c` is a column `{ key, label, numeric, sortable, cls,
    attrs }`; `sort` is `{ key, dir }` with dir 1 (ascending) or -1; a column
    with `sortable: false`, or a table with `opts.sortable === false`, gets a
    plain cell. */
export function headCellHtml(c, sort, opts) {
  c = c || {};
  var sortable = !(opts && opts.sortable === false) && c.sortable !== false && !!c.key;
  // A table too short to sort still says which column orders its rows.
  var sorted = !!c.key && c.sortable !== false && !!sort && sort.key === c.key;
  var on = sortable && sorted;
  var asc = sorted && Number(sort.dir) > 0;
  return '<th scope="col"' + (c.key ? ' data-col="' + esc(c.key) + '"' : "")
    + (sortable ? ' data-sort="' + esc(c.key) + '" aria-sort="' + (on ? (asc ? "ascending" : "descending") : "none") + '" tabindex="0"' : "")
    + ' class="cnt-th' + (c.numeric ? " cnt-numeric" : "") + (sortable ? " cnt-th-sortable" : "") + (on ? " on" : "")
    + (c.cls ? " " + esc(c.cls) : "") + '"' + attrText(c.attrs) + ">"
    + (c.html != null ? c.html : esc(c.label == null ? "" : c.label)) + (sorted ? (asc ? " ▲" : " ▼") : "") + "</th>";
}

/** Moves the sorted column's mark in a header that stays in the page (its
    focus and the engine's resize handles stay with it): `row` is the header
    row, `sort` the new `{ key, dir }`. */
export function markSorted(row, sort) {
  if (!row || !row.querySelectorAll) return;
  Array.prototype.forEach.call(row.querySelectorAll("th[data-sort]"), function (th) {
    var on = !!sort && sort.key === th.getAttribute("data-sort");
    var asc = on && Number(sort.dir) > 0;
    th.setAttribute("aria-sort", on ? (asc ? "ascending" : "descending") : "none");
    if (th.classList) th.classList.toggle("on", on);
    var text = th.firstChild;
    if (text && text.nodeType === 3) {
      text.nodeValue = String(text.nodeValue).replace(/ [▲▼]$/, "") + (on ? (asc ? " ▲" : " ▼") : "");
    }
  });
}

/** The header cells of a table, in column order. */
export function headHtml(cols, sort, opts) {
  return (cols || []).map(function (c) { return headCellHtml(c, sort, opts); }).join("");
}

/** The roles a cell can take in the panel's ONE phone card (the `tbl-cards`
    rule in admin-direct.css): `title` is the card's own first line, `end`
    stands at the right end of that line, `line` is a whole line of text right
    under it, `label` reads «Label value», `break` starts the card's last
    line, `hide` is not on the card. A column without one is a plain datum of
    the facts line. */
export var CARD_ROLES = ["title", "end", "line", "label", "break", "hide"];

/** A body cell: `data-label` is the column's name (the phone card prints it
    only for a `card: "label"` column), `data-card` its role on the phone card
    (CARD_ROLES), so a table never needs a second template for phones. `inner`
    is markup the screen already escaped. */
export function cellHtml(c, inner) {
  c = c || {};
  return "<td" + (c.key ? ' data-col="' + esc(c.key) + '"' : "") + ' data-label="' + esc(c.label == null ? "" : c.label) + '"'
    + (c.card && CARD_ROLES.indexOf(c.card) !== -1 ? ' data-card="' + c.card + '"' : "")
    + (c.numeric ? ' class="cnt-numeric"' : "") + ">" + (inner == null ? "" : inner) + "</td>";
}

/** The sort after a gesture on `key`: the same column flips, a new one starts
    ascending. */
export function nextSort(sort, key) {
  return sort && sort.key === key ? { key: key, dir: Number(sort.dir) > 0 ? -1 : 1 } : { key: key, dir: 1 };
}

/** The column a click or a key press asks to sort by, or "" when the event is
    not a sort gesture: only Enter and Space sort from the keyboard (and the
    page does not scroll), and the resize handle inside a header never sorts. */
export function sortKeyOf(e) {
  var t = e && e.target;
  if (!t || !t.closest) return "";
  var keyed = e.key != null;
  if (keyed && e.key !== "Enter" && e.key !== " ") return "";
  var th = t.closest("th[data-sort]");
  if (!th || t.closest("[data-tbl-res]")) return "";
  if (keyed && e.preventDefault) e.preventDefault();
  return th.getAttribute("data-sort") || "";
}
