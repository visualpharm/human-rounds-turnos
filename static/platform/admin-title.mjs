/* static/platform/admin-title.mjs — the panel's one screen header.

   templates/admin/base.html owns the markup (.adm-topbar > .adm-h1row >
   h1#adm-h1, then block title_band, then the triage bell of admin-alerts.mjs).
   Everything a screen puts into that row at runtime goes through here: the
   title text, the «Parent / Name» crumb and the actions at the right end of
   the title's line (.adm-title-action, admin-direct.css). A screen never
   builds that markup itself (tests/admin-title-one-source.test.mjs).
   groupHtml() is the same for the headings of the groups inside a screen.

   Import is inert and every function is a no-op without a document, a row or
   a title: a screen mounted outside the shell simply keeps no header. */

var ACTION = "adm-title-action";
var ROW = ".adm-h1row";
var BELL = ".alert-bell-wrap";
var OWNER = "data-title-owner";

function esc(value) {
  return String(value == null ? "" : value).replace(/[&<>"']/g, function (c) {
    return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c];
  });
}
function docOf(opts) {
  return (opts && opts.doc) || (typeof document !== "undefined" ? document : null);
}
function rowOf(opts) {
  if (opts && opts.row) return opts.row;
  var doc = docOf(opts);
  return doc && typeof doc.querySelector === "function" ? doc.querySelector(ROW) : null;
}
function remove(el) {
  if (el && el.parentNode && typeof el.parentNode.removeChild === "function") el.parentNode.removeChild(el);
}
function attr(el, name, value) {
  if (typeof el.setAttribute === "function") el.setAttribute(name, value);
  else el[name] = value;
}
function children(row) {
  return Array.prototype.slice.call(row.children || row.childNodes || []);
}
function ownerOf(el) {
  return el && typeof el.getAttribute === "function" ? el.getAttribute(OWNER) : null;
}
// What is already in the row for this id (else this owner).
function existing(opts, row) {
  var doc = docOf(opts);
  if (opts.id) {
    var byId = doc && typeof doc.getElementById === "function" ? doc.getElementById(opts.id) : null;
    return byId && byId.parentNode === row ? [byId] : [];
  }
  if (!opts.owner) return [];
  return children(row).filter(function (el) { return ownerOf(el) === opts.owner; });
}

/* One element at the right end of the title's line, before the bell.
     { href, label }   accent link          { label }   accent button
     { icon, label }   framed icon button (adm-icon-<icon>), label = its name
     { markup }        tools box: <span class="adm-title-action mt-tools">
   id       element id; a second call with the same id replaces the first
   owner    data-title-owner, what drop(owner) takes away
   keep     leave an element already there untouched and return it
   before   a child of the row to insert before; null appends; default the bell
   attrs    extra attributes; onClick  click listener
   row/doc  for a screen that is handed its title instead of finding it
   Returns the element, or null when there is no row to put it in. */
export function action(opts) {
  opts = opts || {};
  var doc = docOf(opts), row = rowOf(opts);
  if (!doc || typeof doc.createElement !== "function" || !row || typeof row.insertBefore !== "function") return null;
  var old = existing(opts, row);
  if (opts.keep && old.length) return old[0];
  old.forEach(remove);
  var tools = opts.markup != null, el;
  if (tools) {
    el = doc.createElement("span");
    el.className = ACTION + " mt-tools";
    el.innerHTML = String(opts.markup);
  } else if (opts.icon) {
    el = doc.createElement("button");
    el.type = "button";
    el.className = "cnt-gear-btn adm-tool " + ACTION;
    var name = opts.label == null ? "" : String(opts.label);
    attr(el, "aria-label", name);
    attr(el, "title", name);
    el.innerHTML = '<span class="adm-icon adm-icon-' + esc(opts.icon) + '" aria-hidden="true"></span>';
  } else if (opts.href != null) {
    el = doc.createElement("a");
    el.className = "btn btn-accent " + ACTION;
    attr(el, "href", opts.href);
    el.textContent = opts.label == null ? "" : String(opts.label);
  } else {
    el = doc.createElement("button");
    el.type = "button";
    el.className = "btn btn-accent " + ACTION;
    el.textContent = opts.label == null ? "" : String(opts.label);
  }
  if (opts.id) el.id = opts.id;
  if (opts.owner) attr(el, OWNER, opts.owner);
  Object.keys(opts.attrs || {}).forEach(function (name) { attr(el, name, opts.attrs[name]); });
  if (typeof opts.onClick === "function" && typeof el.addEventListener === "function") el.addEventListener("click", opts.onClick);
  var before = opts.before;
  if (!(before && before.parentNode === row)) {
    before = before === null ? null : (typeof row.querySelector === "function" ? row.querySelector(BELL) : null);
  }
  row.insertBefore(el, before || null);
  return el;
}

/* Takes away what action() put in the row: the element with that id, and
   every one tagged with that owner. Returns how many went. */
export function drop(key, opts) {
  var doc = docOf(opts), row = rowOf(opts), gone = [];
  if (!key) return 0;
  var byId = doc && typeof doc.getElementById === "function" ? doc.getElementById(key) : null;
  if (byId && (!row || byId.parentNode === row)) gone.push(byId);
  if (row) children(row).forEach(function (el) { if (ownerOf(el) === key && gone.indexOf(el) < 0) gone.push(el); });
  gone.forEach(remove);
  return gone.length;
}

function titleOf(opts) {
  if (opts && opts.el) return opts.el;
  var doc = docOf(opts);
  return doc && typeof doc.getElementById === "function" ? doc.getElementById("adm-h1") : null;
}
function show(h1) { if (h1.style) h1.style.display = ""; }

/* The plain title of a list or a single-view screen. */
export function set(text, opts) {
  var h1 = titleOf(opts);
  if (!h1) return null;
  show(h1);
  h1.textContent = text == null ? "" : String(text);
  return h1;
}

/* «Parent / Name»: the parent is the link back to the list. The fourth
   argument is the link's click listener, or { onClick, attrs, tail, doc, el }
   — attrs go on the link, tail is trusted markup after the name. Returns the
   link, or null without a title. */
export function crumb(parentLabel, parentHref, name, opts) {
  if (typeof opts === "function") opts = { onClick: opts };
  opts = opts || {};
  var h1 = titleOf(opts);
  if (!h1) return null;
  var attrs = Object.keys(opts.attrs || {}).map(function (key) {
    return " " + key + '="' + esc(opts.attrs[key]) + '"';
  }).join("");
  show(h1);
  h1.innerHTML = '<a class="adm-crumb" href="' + esc(parentHref) + '"' + attrs + ">" + esc(parentLabel)
    + '</a><span class="adm-crumb-sep">/</span>' + esc(name) + (opts.tail || "");
  var link = typeof h1.querySelector === "function" ? h1.querySelector("a") : null;
  if (link && typeof opts.onClick === "function" && typeof link.addEventListener === "function") link.addEventListener("click", opts.onClick);
  return link || null;
}

/* Attributes as markup: a string is trusted as is; in an object true is a
   bare attribute, null / undefined / false leave it out, the rest is escaped.
   The same rule as attrText in admin-filter-controls.mjs. */
function attrText(attrs) {
  if (!attrs) return "";
  if (typeof attrs === "string") return attrs ? " " + attrs : "";
  return Object.keys(attrs).map(function (key) {
    var value = attrs[key];
    if (value === true) return " " + key;
    if (value == null || value === false) return "";
    return " " + key + '="' + esc(value) + '"';
  }).join("");
}

/* The heading of a group inside a screen (a settings card, a report block,
   a day of an agenda…) with what acts on that group at the right edge of its
   line, at every width (.adm-group, admin-direct.css). A screen never writes
   its own h2/h3 for this (tests/admin-title-one-source.test.mjs); the server
   templates take the same markup from templates/admin/partials/group.html.
     text     the heading, escaped          html   trusted heading markup instead
     level    2 (default) or 3: only the tag; the look is one
     action   trusted markup at the right edge (a button, a link, a status)
     id       the heading's id              attrs  more attributes on the heading
     cls      extra class of the group box, for the screen's own spacing */
export function groupHtml(opts) {
  opts = opts || {};
  var tag = opts.level === 3 || opts.level === "3" ? "h3" : "h2";
  var inner = opts.html != null ? String(opts.html) : esc(opts.text);
  var action = opts.action == null || opts.action === "" ? "" : '<span class="adm-group-act">' + String(opts.action) + "</span>";
  return '<div class="adm-group' + (opts.cls ? " " + esc(opts.cls) : "") + '"><' + tag + ' class="adm-group-h"'
    + (opts.id ? ' id="' + esc(opts.id) + '"' : "") + attrText(opts.attrs) + ">" + inner + "</" + tag + ">" + action + "</div>";
}
