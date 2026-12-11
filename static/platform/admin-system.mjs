/* admin-system.js — sección «Sistema» del panel: página de setup / estado de
 * la integración. Muestra, agrupado en clusters, qué está conectado y qué falta
 * (aplicación, dominio, WhatsApp, email, almacenamiento, OpenRouter).
 *
 * It is loaded by the direct System screen and injects its own CSS once.
 *
 * Datos: GET /api/admin/system (solo_admin). Cada cluster: {clave,titulo,estado,
 * resumen,items:[{label,valor,estado,detalle?}]}. estado ∈ ok|warn|error|na. */
const mounts = new WeakMap();
export function mount(host, options = {}) {
  if (!host) throw new Error("System host is required");
  if (mounts.has(host)) mounts.get(host)();
  var disposed = false;
  var request = null;
  var badge = document.getElementById("nav-sistema-badge");
  function alive() { return !disposed && host.isConnected !== false; }
  function dispose() {
    disposed = true;
    if (request) request.abort();
    if (mounts.get(host) === dispose) mounts.delete(host);
  }
  function importStatic(name) {
    var url = window.SANA_STATIC && window.SANA_STATIC[name];
    return url ? import(url) : Promise.reject(new Error("Missing System dependency: " + name));
  }
  var sessionReady = importStatic("platform/admin-session.mjs");
  var Dates = null;
  var datesReady = window.SANA_STATIC && window.SANA_STATIC["platform/dates.mjs"]
    ? importStatic("platform/dates.mjs").then(function (m) { Dates = m; })
    : Promise.resolve();
  // The HSI centers row draws the panel's one centers list (hsi-sync.mjs
  // centrosHtml, also /admin/hsi and Conectores). Optional: without it the
  // row keeps the server's plain-text reading.
  var HsiSync = null;
  var hsiSyncReady = window.SANA_STATIC && window.SANA_STATIC["platform/hsi-sync.mjs"]
    ? importStatic("platform/hsi-sync.mjs").then(function (m) { HsiSync = m; }, function () { HsiSync = null; })
    : Promise.resolve();

  // Group headings come from the panel's one renderer (admin-title.mjs groupHtml).
  var Title = null;
  var titleReady = importStatic("platform/admin-title.mjs").then(function (m) { Title = m; return m; });
  var I18n = null;
  var i18nReady = importStatic("platform/i18n.mjs").then(function (m) { I18n = m; return m; });
  function T(key, vars, fallback) {
    return I18n ? I18n.t(key, vars, fallback) : (fallback || key);
  }

  function inyectarCss() {
    if (document.getElementById("sistema-css")) return;
    var st = document.createElement("style");
    st.id = "sistema-css";
    st.textContent = [
      ".sis-card{background:var(--panel);border:1px solid var(--border,#e4e4e0);border-radius:12px;padding:18px 20px;margin:0 0 16px;}",
      // Everything healthy: one closed line at the end of the screen.
      ".sis-rest{border-top:1px solid var(--border,#e4e4e0);}",
      ".sis-rest>summary{cursor:pointer;padding:12px 0;min-height:44px;box-sizing:border-box;font-size:17px;font-weight:650;color:var(--text,#1c1c1c);}",
      ".sis-rest[open]>summary{margin-bottom:8px;}",
      ".sis-dot{display:inline-block;width:9px;height:9px;border-radius:50%;flex:0 0 auto;}",
      ".sis-dot--ok{background:var(--done);}",
      ".sis-dot--warn{background:var(--warn);}",
      ".sis-dot--error{background:var(--danger);}",
      ".sis-dot--na{background:var(--text-4);}",
      // table-layout:fixed + ancho FIJO en la columna de etiqueta para que
      // TODAS las tarjetas (dominio, WhatsApp, email, almacenamiento…) alineen
      // el valor en la misma x. Con el viejo width:1%+nowrap cada tabla ajustaba
      // su etiqueta a su propio label más largo ("Dominio definitivo" vs
      // "API key") y los valores quedaban desalineados de una tarjeta a la otra.
      ".sis-tabla{width:100%;border-collapse:collapse;table-layout:fixed;}",
      ".sis-tabla td{padding:7px 6px;vertical-align:top;border-top:1px solid var(--border,#eee);}",
      ".sis-tabla tr:first-child td{border-top:0;}",
      // La etiqueta envuelve dentro de sus 200px: una larga («Consulta pública
      // de respaldo») baja de línea en vez de cortarse o pisar el valor.
      ".sis-td-lab{color:var(--hint-ink,var(--text-2));width:200px;padding-right:20px;overflow-wrap:break-word;}",
      ".sis-td-val{color:var(--text,#1c1c1c);}",
      ".sis-td-val .sis-dot{margin-right:8px;position:relative;top:-1px;}",
      ".sis-detalle{display:block;color:var(--text,#20231f);font-size:16px;margin-top:2px;overflow-wrap:anywhere;}",
      // Its own line, at body size, with the panel's base link look.
      ".sis-fix{display:block;width:fit-content;margin-top:4px;font-size:16px;}",
      // The centers list keeps its own table rows inside the card's table
      // (whose td/tr rules, block on a phone, would otherwise reach it).
      ".sis-centros{margin-top:6px;}.sis-centros .cnt-table-wrap{margin:0;}",
      ".sis-centros .cnt-table tr{display:table-row;padding:0;border-top:0;}",
      ".sis-centros .cnt-table :is(td,th){display:table-cell;padding:7px 12px 7px 0;border-top:0;vertical-align:top;}",
      "@media(max-width:640px){.sis-tabla td{display:block;border-top:0;padding:2px 0;}",
      ".sis-tabla tr{display:block;border-top:1px solid var(--border,#eee);padding:8px 0;}",
      ".sis-tabla tr:first-child{border-top:0;}.sis-td-lab{width:auto;padding-right:0;}",
      ".sis-td-val,.sis-fix{overflow-wrap:anywhere;}}",
    ].join("");
    document.head.appendChild(st);
  }

  function esc(s) {
    return String(s == null ? "" : s).replace(/[&<>"]/g, function (c) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c];
    });
  }
  // Only a warning or an error carries a dot; green and «not applicable» are plain text.
  function dot(estado) {
    return estado === "warn" || estado === "error" ? '<span class="sis-dot sis-dot--' + estado + '"></span>' : "";
  }
  function asks(estado) { return estado === "warn" || estado === "error"; }
  function sameAsTitle(it, c) {
    return String(it.label || "").trim().toLowerCase() === String(c.titulo || "").trim().toLowerCase();
  }

  function actualizarBadge(data) {
    if (!alive() || !badge || badge.isConnected === false || !data) return;
    var total = Number(data.total || (data.clusters || []).length || 0);
    var ok = Number(data.ok || 0);
    var pct = total ? Math.round(ok * 100 / total) : 0;
    badge.textContent = pct + "%";
    badge.title = T("admin.system.sistema.badge_title", { ok: ok, total: total }, "{ok} de {total} integraciones en verde");
    badge.setAttribute("aria-label", badge.title);
    badge.style.display = "";
  }

  function render(data) {
    var sec = host;
    if (!alive()) return;
    if (!data) { sec.innerHTML = window.sanaEmptyState({ kind: "loading", title: T("admin.system.common.loading", null, "Cargando…") }); return; }
    var clusters = data.clusters || [];
    actualizarBadge(data);
    // The screen opens on what asks for something: each cluster with a
    // warning or an error shows those rows only, errors first. Everything
    // healthy waits behind ONE closed line at the end. No «N de M en verde» counter and no
    // dot on a green row: the only marks are the ones that need a hand.
    var top = [], rest = [];
    clusters.forEach(function (c) {
      var filas = (c.items || []).map(function (it) {
        var detail = it.detalle || "";
        if (Dates && it.backup && it.backup.last_success) {
          detail = Dates.relativo(it.backup.last_success) + (detail ? ", " + detail : "");
        }
        // `cuando` is an instant with the installation's offset: «hace 5
        // minutos» while fresh, then the installation's day and hour — never
        // the reader's clock; the server's plain date is the fallback.
        var valor = it.valor;
        if (Dates && Dates.instanteServidor && it.cuando) valor = Dates.instanteServidor(it.cuando) || it.valor;
        var det = detail ? '<span class="sis-detalle">' + esc(detail) + "</span>" : "";
        var lista = Array.isArray(it.centros) && HsiSync && HsiSync.centrosHtml
          ? HsiSync.centrosHtml(it.centros, { marcar: !!it.marcar }) : "";
        if (lista) det = '<div class="sis-centros">' + lista + "</div>";
        // Un item en rojo/amarillo con un campo de Settings detrás: link
        // directo a ese campo, no sólo el nombre del problema (responsable del producto, fase 4:
        // "cada item en rojo linkea a su campo de Settings").
        var settingsHref = "/admin/settings?field=" + encodeURIComponent(it.campo || "");
        // The link sits on its own line under the value and its detail, never
        // glued to the reading it fixes.
        var link = (it.campo && it.estado !== "ok")
          ? '<a class="sis-fix" href="' + settingsHref + '">' + esc(T("admin.system.sistema.configure_link", null, "Configurar")) + '</a>' : "";
        if (it.ai_register) link = '<a class="sis-fix" href="/admin/ai-register">' + esc(T("ai.register.title", null, "Registro de IA")) + '</a>';
        // A row may name the screen that shows it in full: a same-site admin
        // path with its text, both from the server.
        if (it.enlace && /^\/admin\/[a-z0-9/-]*$/.test(it.enlace.href || "") && it.enlace.texto) {
          link = '<a class="sis-fix" href="' + esc(it.enlace.href) + '">' + esc(it.enlace.texto) + '</a>';
        }
        var value = "<td class='sis-td-val'" + (sameAsTitle(it, c) ? " colspan='2'" : "") + ">" +
          dot(it.estado) + esc(valor) + det + link + "</td>";
        // A row labelled like its own cluster («Dominio» under «Dominio»)
        // keeps only the value.
        return "<tr>" + (sameAsTitle(it, c) ? "" : "<td class='sis-td-lab'>" + esc(it.label) + "</td>") + value + "</tr>";
      });
      function table(rows) { return '<table class="sis-tabla"><tbody>' + rows.join("") + "</tbody></table>"; }
      // Only the title: the cluster's `resumen` repeated what its own rows
      // already say («Email sin conectar» over «Sin configurar») — critical
      // review 08.11, D10 (responsable del producto: no small print under titles).
      // ONE element per cluster carries `data-cluster` (the cluster itself);
      // the healthy half folded away from a flagged cluster is marked
      // `data-cluster-rest`, so `[data-cluster="hsi"]` always finds one card.
      function card(rows, attr) {
        return '<div class="sis-card" ' + (attr || "data-cluster") + '="' + esc(c.clave || "") + '">' +
          Title.groupHtml({ text: c.titulo }) + table(rows) + "</div>";
      }
      // A cluster's flagged rows go on top under its title; its healthy rows
      // wait in «Sin novedades» under the same title (ui-expert review 16.11:
      // five healthy rows of a flagged cluster stood above the first one that
      // asks for a hand). Healthy means green («ok»): a neutral row («na»,
      // like «Modo: Desactivado» over the HSI centers' warning) is the
      // context of the flag and stays with it. A cluster flagged as a whole
      // with no flagged row keeps all its rows on top. Errors first.
      var items = c.items || [];
      var pick = function (want) { return filas.filter(function (_, i) { return (items[i].estado !== "ok") === want; }); };
      var askRows = pick(true), okRows = pick(false);
      if (items.some(function (it) { return asks(it.estado); })) {
        top.push({ rank: (c.estado === "error" || items.some(function (it) { return it.estado === "error"; })) ? 0 : 1, html: card(askRows) });
        if (okRows.length) rest.push(card(okRows, "data-cluster-rest"));
      } else if (asks(c.estado)) {
        top.push({ rank: c.estado === "error" ? 0 : 1, html: card(filas) });
      } else {
        rest.push(card(filas));
      }
    });
    // Array#sort is stable: errors first, each group in the server's order.
    top = top.sort(function (a, b) { return a.rank - b.rank; })
      .map(function (t) { return t.html; });
    sec.innerHTML = top.join("") + (rest.length
      ? '<details class="sis-rest"' + (top.length ? "" : " open") + "><summary>" +
        esc(T("admin.system.sistema.rest", null, "Sin novedades")) + "</summary>" + rest.join("") + "</details>"
      : "");
  }

  function cargar(session) {
    if (!alive()) return;
    var sec = host;
    if (!sec.innerHTML) sec.innerHTML = window.sanaEmptyState({ kind: "loading", title: T("admin.system.common.loading", null, "Cargando…") });
    request = new AbortController();
    return fetch("/api/admin/system", { credentials: "same-origin", signal: request.signal })
      .then(function (r) {
        if (!alive()) return null;
        var boundary = (r.status === 401 || r.status === 403)
          ? session.confirmar(r, undefined, alive)
          : Promise.resolve(false);
        return boundary.then(function (transitioned) {
          if (!alive()) return null;
          if (transitioned) { dispose(); return null; }
          if (!r.ok) throw new Error("System request failed");
          return r.json();
        });
      })
      .then(function (j) {
        if (!alive()) return;
        if (!j || !Array.isArray(j.clusters)) throw new Error("Invalid System response");
        render(j);
      });
  }

  mounts.set(host, dispose);
  var dependencies = Promise.all([sessionReady, i18nReady, titleReady, datesReady, hsiSyncReady]);
  // The page's load deadline ends when the dependencies are in; the first
  // reads after that are the screen's own waiting and failure states.
  dispose.loaded = dependencies.then(function () { return true; }, function () { return false; });
  dispose.ready = dependencies.then(function (modules) {
    if (!alive()) return;
    inyectarCss();
    host.style.display = "";
    return cargar(modules[0]);
  }).catch(function (error) {
    if (!alive()) return;
    if (options.onError) options.onError(error);
    else host.innerHTML = window.sanaEmptyState({ kind: "error", title: T("admin.system.sistema.load_error", null, "No se pudo cargar el estado del sistema.") });
  });
  return dispose;
}
