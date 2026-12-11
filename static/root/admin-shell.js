/* admin-shell.js — the panel's transient toast provider, extracted 2026-08-31
   from admin-app.js so the implementation lives ONCE for BOTH admin shells:
   the legacy /admin and every server-routed /admin/<screen> rendered off
   templates/admin/base.html. Loads right after i18n.js in both.

   The node is created lazily on first use (the legacy shell used to carry a
   static one; the direct screens never did — their toast calls silently did
   nothing). Same attributes the static node carried: role=status +
   aria-live=polite + aria-atomic=true — the toast is the only confirmation
   most panel actions give, and without role=status a screen reader never
   announced it (the hospital's appointments clerk is blind, reunión
   2026-07-15). One deliberate fix over the extraction: a second toast within
   2,6 s no longer gets cut short by the first one's timer. */
(function () {
  "use strict";
  var hideTimer = null;
  var showTimer = null;

  // A module that did not arrive, in the browsers' own words (Chrome «Failed
  // to fetch dynamically imported module», Firefox «error loading dynamically
  // imported module», Safari «Importing a module script failed») — the set
  // core/static_recover.js and platform/screen-boot.mjs read.
  var IMPORT_FAILED = /dynamically imported module|importing a module script failed|failed to load module script/i;
  var RETRY_AFTER_MS = 1000;
  function importFailure(error) {
    return IMPORT_FAILED.test(String((error && error.message) || error || ""));
  }

  // The words of the failure line come from the catalog the page inlines in
  // <head> (window.SANA_I18N.catalog), never from platform/i18n.mjs: the line
  // is shown exactly when a module did not load, and i18n.mjs may be the one.
  // A Spanish page carries no catalog, hence the Spanish literals.
  function catalogText(key, fallback) {
    var boot = window.SANA_I18N;
    var catalog = boot && boot.catalog;
    return catalog && Object.prototype.hasOwnProperty.call(catalog, key) ? catalog[key] : fallback;
  }

  // Sends the failure to the panel's error reporter (templates/admin/base.html),
  // once per module: a module that did not arrive as a handled `load` (the
  // person already sees the line and its button), anything else — a module
  // that threw while running, a name missing from the manifest — as an
  // ordinary error, so a code bug never reads as a flaky connection.
  var reported = {};
  function reportLoad(name, error) {
    var message = (error && error.message) || String(error || name);
    if (typeof window.sanaClientError !== "function" || reported[name + "\n" + message]) return;
    reported[name + "\n" + message] = true;
    window.sanaClientError(importFailure(error) ? "load" : "error", message, name, null, null,
      error && error.stack);
  }

  // The one failure line of a module that did not load, even after its
  // retry: the panel's shared «No se pudo cargar esta sección.» and the quiet
  // «Recargar» that reloads the page (2026-11-18). One line per page; every
  // module that failed is reported.
  function moduleError(name, error) {
    var node = document.getElementById("admin-module-load-error");
    if (!node) {
      var host = document.querySelector(".adm-content-wrap") ||
        document.querySelector("main") || document.body;
      var wrap = document.createElement("div");
      wrap.innerHTML = window.sanaLoadRetry(
        catalogText("admin.system.common.load_error", "No se pudo cargar esta sección."),
        catalogText("admin.content.common.reload", "Recargar"),
        { "data-module-reload": "" }, { id: "admin-module-load-error" });
      node = wrap.children[0];
      var button = node.querySelector("[data-module-reload]");
      if (button) button.addEventListener("click", function () { window.location.reload(); });
      host.appendChild(node);
    }
    reportLoad(name, error);
    if (typeof console !== "undefined" && console.error) {
      console.error("[admin-module] " + name, error);
    }
  }

  // A module that did not load is already reported by moduleError, so a side
  // branch may drop it quietly; any other failure is a code error and stays
  // reported.
  function markLoadFailure(error) {
    if (error && typeof error === "object") {
      try { error.sanaModuleLoad = true; } catch (_) {}
    }
    return error;
  }

  // The side branch for a load started early and awaited later: the awaiting
  // code still gets the rejection, but a failed load is not an unhandled
  // rejection meanwhile.
  window.sanaQuietLoad = function (ready) {
    ready.catch(function (error) {
      if (error && error.sanaModuleLoad) return;
      if (typeof window.reportError === "function") window.reportError(error);
      else setTimeout(function () { throw error; });
    });
    return ready;
  };

  function escHtml(s) {
    return String(s == null ? "" : s).replace(/[&<>"']/g, function (c) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c];
    });
  }
  function htmlAttrs(attrs) {
    var out = "";
    Object.keys(attrs || {}).forEach(function (name) {
      var value = attrs[name];
      if (value === false || value == null) return;
      out += " " + name + (value === true ? "" : '="' + escHtml(value) + '"');
    });
    return out;
  }

  // The panel's empty state, the mirror of emptyStateHtml in
  // static/platform/admin-filter-controls.mjs (options documented there):
  // the line a screen draws before any module of its own arrived (loading,
  // could not load) or from a template's inline script. It lives here
  // because the shell is on every panel page and needs no load;
  // tests/admin-empty-one-source.test.mjs renders both and compares them.
  var EMPTY_ROLE = { loading: "status", error: "alert" };
  window.sanaEmptyState = function (o) {
    o = o || {};
    var kind = o.kind || "empty";
    var attrs = {};
    if (EMPTY_ROLE[kind]) attrs.role = EMPTY_ROLE[kind];
    Object.assign(attrs, o.attrs || {});
    var extra = attrs["class"];
    delete attrs["class"];
    var lattrs = Object.assign({}, (o.link && o.link.attrs) || {});
    delete lattrs["class"];
    var link = o.link ? ' <a href="' + escHtml(o.link.href) + '"' + htmlAttrs(lattrs) + ">" + escHtml(o.link.label) + "</a>" : "";
    var a = o.action;
    var button = "";
    if (a) {
      var battrs = Object.assign({}, a.attrs || {});
      var bextra = battrs["class"];
      delete battrs["class"];
      var cls = 'class="btn' + (a.accent ? " btn-accent" : "") + (a.quiet ? " btn-quiet" : "") +
        (bextra ? " " + escHtml(bextra) : "") + '"';
      button = a.href
        ? "<a " + cls + ' href="' + escHtml(a.href) + '"' + htmlAttrs(battrs) + ">" + escHtml(a.label) + "</a>"
        : '<button type="button" ' + cls + htmlAttrs(battrs) + ">" + escHtml(a.label) + "</button>";
    }
    return '<div class="adm-empty-state' + (o.inline ? " adm-empty-inline" : "") + (extra ? " " + escHtml(extra) : "") +
      '" data-empty-state="' + escHtml(kind) + '"' + htmlAttrs(attrs) + ">" +
      '<p class="adm-empty-title">' + escHtml(o.title) + link + "</p>" +
      (o.text ? '<p class="adm-empty-text">' + escHtml(o.text) + "</p>" : "") +
      button + "</div>";
  };

  // The one «could not load» line of the panel whose load can be tried
  // again: the message, then the quiet «Recargar» button — the empty state
  // of kind "error" with its action. It lives here because it is shown when
  // a module failed to load, so it must not need a load of its own. The
  // screen passes both words already translated (the shell has no catalog)
  // and names the button by the attribute its click handler looks for
  // (`button`: attributes, `class` added to «btn btn-quiet»). `line`:
  // attributes of the line's root; `false` returns only the message and the
  // button, for a host that already is the error line.
  window.sanaLoadRetry = function (message, label, button, line) {
    if (line === false) {
      return escHtml(message) + " " + tagOpen('button type="button"', "btn btn-quiet", "", button) +
        escHtml(label) + "</button>";
    }
    return window.sanaEmptyState({ kind: "error", title: message, attrs: line,
      action: { label: label, quiet: true, attrs: button } });
  };
  // An opening tag: its own class, with the caller's `class` added to it.
  function tagOpen(head, base, fixed, attrs) {
    var a = Object.assign({}, attrs || {});
    var extra = a["class"];
    delete a["class"];
    return "<" + head + ' class="' + base + (extra ? " " + escHtml(extra) : "") + '"' + fixed + htmlAttrs(a) + ">";
  }

  // The portal gateway ended the session: the page is going to the portal
  // sign-in and back, so neither an error line nor a rejection (core/static_recover.js).
  function leaving() {
    return window.sanaRecoverStatic ? window.sanaRecoverStatic() : Promise.resolve(false);
  }

  // A module that did not arrive is asked for once more, a second later, at
  // its own URL with ?retry=1 (a browser may keep the failed fetch of the
  // first URL; the fingerprinted file answers the same bytes with the query).
  // A retry that loads becomes the module's URL in window.SANA_STATIC, so a
  // later import of the same name gets the same instance, not a second one.
  function retryUrl(url) {
    return url + (url.indexOf("?") < 0 ? "?" : "&") + "retry=1";
  }

  window.sanaImportStatic = function (name) {
    var url = window.SANA_STATIC && window.SANA_STATIC[name];
    if (!url) {
      var missing = new Error(name + " is not present in window.SANA_STATIC");
      moduleError(name, missing);
      return Promise.reject(markLoadFailure(missing));
    }
    function fail(error) {
      return leaving().then(function (away) {
        if (away) return new Promise(function () {});
        moduleError(name, error);
        throw markLoadFailure(error);
      });
    }
    return import(url).catch(function (error) {
      if (!importFailure(error)) return fail(error);
      return leaving().then(function (away) {
        if (away) return new Promise(function () {});
        return new Promise(function (resolve) { setTimeout(resolve, RETRY_AFTER_MS); }).then(function () {
          var again = retryUrl(url);
          return import(again).then(function (module) {
            if (window.SANA_STATIC && window.SANA_STATIC[name] === url) window.SANA_STATIC[name] = again;
            return module;
          }, fail);
        });
      });
    });
  };

  // Whatever load nobody caught — a screen's own import(), a module's lazy
  // one: instead of an unhandled error and a screen that never draws, the
  // same failure line. The rejection is marked handled (preventDefault), so
  // the reporter sends it once, as a handled load failure, from moduleError.
  // A failure already shown by sanaImportStatic is just marked handled.
  if (typeof window.addEventListener === "function") {
    window.addEventListener("unhandledrejection", function (ev) {
      var reason = ev && ev.reason;
      if (!reason || !(reason.sanaModuleLoad || importFailure(reason))) return;
      if (ev.preventDefault) ev.preventDefault();
      if (reason.sanaModuleLoad) return;
      leaving().then(function (away) { if (!away) moduleError("import", reason); });
    });
  }

  function nodo() {
    var t = document.getElementById("toast");
    if (!t) {
      t = document.createElement("div");
      t.className = "toast";
      t.id = "toast";
      t.setAttribute("role", "status");
      t.setAttribute("aria-live", "polite");
      t.setAttribute("aria-atomic", "true");
      document.body.appendChild(t);
    }
    return t;
  }

  // A live region that enters the page already holding its text is never
  // announced (NVDA + Chrome): the first toast's node goes in empty and the
  // message follows a moment later. The same words again are cleared first:
  // a region rewritten with the text it already holds says nothing.
  window.toast = function (msg) {
    var nuevo = !document.getElementById("toast");
    var t = nodo();
    var repetido = !nuevo && t.textContent === msg;
    if (repetido) { t.textContent = ""; t.classList.remove("on"); }
    function mostrar() {
      showTimer = null;
      t.textContent = msg;
      t.classList.add("on");
      if (hideTimer) clearTimeout(hideTimer);
      hideTimer = setTimeout(function () { t.classList.remove("on"); }, 2600);
    }
    if (showTimer) clearTimeout(showTimer);
    if (nuevo || repetido || showTimer) showTimer = setTimeout(mostrar, 150);
    else mostrar();
  };
})();
