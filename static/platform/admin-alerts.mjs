/* admin-alerts.mjs — campanita de alertas de triage ROJO con propiedad nativa
   del ciclo de vida (2026-09-07). Es el reemplazo lifecycle de
   admin-alerts.js: mismo widget, misma UI y copy, misma semántica de negocio
   (conteo barato ~60s, lista completa sólo al abrir, ack por fila) — pero
   como módulo ESM nativo. El único booteo es explícito: mountAlerts({role,
   root}) devuelve dispose(); nada se exporta por window y el import solo no
   toca el DOM. El cascarón es quien hace el cutover atómico de consumidor.

   Visible para admin y medico (mismo criterio que «Mis pacientes»): un chat
   de entrevista previa que el análisis califica ROJO es la única señal de
   este panel que no puede esperar a que alguien entre a mirar una tabla.
   Vive en .adm-h1row del root (por defecto el documento), el encabezado que
   persiste sea cual sea la pantalla activa.

   Contrato de API (modules/intake/intake_admin.py):
     GET  /api/admin/intake/alerts/count -> {count}
     GET  /api/admin/intake/alerts       -> {items:[{id,triage,paciente,dni,
       contacto,servicio,medico_id,medico,fecha,request_id}]}
     POST /api/admin/intake/alerts/<id>/ack -> {ok}
   Todas con admin_auth.require_admin(permitir_medico=True): un rol medico
   sólo ve/ackea las suyas (404 en una ajena), admin/operador ven todas.
   Ese gate del servidor es la autorización real; el chequeo de rol de acá
   sólo decide si el widget existe.
*/
const POLL_MS = 60000;
const mounts = new WeakMap();

function esc(s) {
  return String(s == null ? "" : s).replace(/[&<>"']/g, function (c) {
    return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c];
  });
}

function css() {
  return ".alert-bell-wrap{position:relative;margin-left:auto;}"
    // A hidden bell leaves no empty flex item behind: its row gap pushed a
    // right-pinned title button 12px off the content's right edge.
    + ".alert-bell-wrap:has(> .alert-bell[hidden]){display:none;}"
    // An icon and a link, not a filled button: the title row keeps one button,
    // the screen's own action. The count rides in the line, after the words.
    + ".alert-bell{display:inline-flex;align-items:center;justify-content:center;"
    + "min-height:36px;gap:6px;padding:0;border:0;background:none;cursor:pointer;color:var(--danger);font-weight:700;font-size:15px;font-family:inherit;}"
    + ".alert-bell::before{content:\"\";flex:0 0 22px;width:22px;height:22px;background-color:currentColor;"
    + "-webkit-mask:url(/static/icons/error-sf-regular.svg) center/contain no-repeat;mask:url(/static/icons/error-sf-regular.svg) center/contain no-repeat;}"
    + ".alert-bell:hover{opacity:.8;}"
    + ".alert-bell[hidden]{display:none;}"
    + ".alert-bell-label{white-space:nowrap;}"
    + ".alert-bell-badge{min-width:18px;height:18px;padding:0 5px;"
    + "border-radius:9px;background:var(--danger);color:#fff;font:700 13px/18px var(--font);text-align:center;}"
    + ".alert-bell-panel{position:absolute;top:44px;right:0;width:min(560px,90vw);max-height:70vh;overflow:auto;"
    + "background:var(--panel);border:1px solid var(--border);border-radius:10px;box-shadow:var(--shadow-pop);z-index:40;}"
    // Beside the screen's title, before the demo stamp (the product owner, 2026-11-29).
    + ".alert-bell-wrap:has(+ .queue-demo-stamp){margin-left:16px;}"
    + ".alert-bell-wrap:has(+ .queue-demo-stamp) .alert-bell-panel{right:auto;left:0;}"
    + "@media(max-width:640px){.alert-bell-panel{position:fixed;top:auto;left:8px!important;right:8px!important;width:auto;margin-top:8px;}}"
    // The menu: no heading (the button already says what it is), one row per
    // alert, the whole row a link, the × at its end. Three sizes: 15 the row,
    // 13 the time, the count's 13 on the button.
    + ".alert-bell-head{display:none;}"
    + ".alert-bell-body{padding:4px 0;}"
    + ".alert-row{display:flex;align-items:flex-start;border-bottom:1px solid var(--border);}"
    + ".alert-row:last-child{border-bottom:0;}"
    + ".alert-row-link{flex:1 1 auto;min-width:0;display:block;padding:10px 4px 10px 14px;color:var(--text);text-decoration:none;font-size:15px;line-height:1.4;}"
    + ".alert-row-link:hover{background:var(--hover-bg);}"
    + ".alert-row-top{display:flex;align-items:baseline;gap:8px;}"
    + ".alert-row-pac{flex:1 1 auto;min-width:0;font-weight:650;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;}"
    + ".alert-row-age{font-weight:400;}"
    + ".alert-row-when{flex:none;color:var(--hint-ink);font-size:13px;white-space:nowrap;}"
    // The whole text, never cut (the product owner, 2026-11-30: «plenty of room to write
    // the notification whole»): the menu grows and scrolls inside itself.
    + ".alert-row-sum{display:block;margin-top:2px;text-wrap:pretty;}"
    + ".alert-mark{padding:0 2px;border-radius:3px;font-weight:650;color:var(--text);background:color-mix(in srgb,var(--danger) 22%,transparent);}"
    // the x is the shared close (.hr-x, human-rounds.css); only its place here
    + ".alert-row-ack{margin:2px 2px 0 0;}"
    + ".alert-row-ack::before{width:18px;height:18px;}"
    + ".alert-empty{padding:16px;color:var(--hint-ink);font-size:15px;}";
}

export function mountAlerts(options) {
  options = options || {};
  var role = options.role;
  var root = options.root !== undefined ? options.root
    : (typeof document !== "undefined" ? document : null);
  if (!root) throw new Error("Alerts root is required");
  // Propiedad idempotente por root: un remount siempre destrona al dueño
  // anterior antes de wiring propio.
  if (mounts.has(root)) mounts.get(root)();

  var host = root.querySelector ? root.querySelector(".adm-h1row") : null;

  function quitarWraps(hostEl) {
    if (!hostEl || !hostEl.querySelectorAll) return;
    var viejos = hostEl.querySelectorAll(".alert-bell-wrap");
    for (var i = 0; i < viejos.length; i += 1) viejos[i].remove();
  }

  if (role !== "admin" && role !== "medico") {
    // Mismo apagado silencioso del arranque legacy para todo rol que no es
    // admin/medico: sin markup, sin polling, sin listeners — y nunca el gate
    // de sesión por un widget secundario.
    quitarWraps(host);
    var apagado = false;
    function disposeInactivo() {
      if (apagado) return;
      apagado = true;
      if (mounts.get(root) === disposeInactivo) mounts.delete(root);
    }
    disposeInactivo.ready = Promise.resolve();
    mounts.set(root, disposeInactivo);
    return disposeInactivo;
  }

  var disposed = false;
  var pollTimer = null;
  var pollPendiente = false;
  var cargandoLista = false;
  var abierto = false;
  var ITEMS = [];
  var acksPendientes = {};
  var controllers = [];
  var wrap = null, bell = null, badge = null, panel = null, body = null;

  function alive() { return !disposed && (!host || host.isConnected !== false); }

  function dispose() {
    if (disposed) return;
    disposed = true;
    if (pollTimer !== null) { clearInterval(pollTimer); pollTimer = null; }
    document.removeEventListener("click", onOutsideClick);
    document.removeEventListener("click", onAckClick);
    document.removeEventListener("keydown", onKeydown);
    for (var i = 0; i < controllers.length; i += 1) {
      try { controllers[i].abort(); } catch (err) { /* ya abortado */ }
    }
    controllers.length = 0;
    if (wrap && wrap.remove) wrap.remove();
    wrap = null; bell = null; badge = null; panel = null; body = null;
    ITEMS = [];
    abierto = false;
    if (mounts.get(root) === dispose) mounts.delete(root);
  }

  function importStatic(name) {
    var url = (typeof window !== "undefined" && window.SANA_STATIC && window.SANA_STATIC[name]);
    return url ? import(url) : Promise.reject(new Error("Missing Alerts dependency: " + name));
  }

  var sessionReady = importStatic("platform/admin-session.mjs");
  var I18n = null;
  var i18nReady = importStatic("platform/i18n.mjs").then(function (m) { I18n = m; return m; });
  function T(key, vars, fallback) {
    return I18n ? I18n.t(key, vars, fallback) : (fallback || key);
  }
  // Number agreement through i18n.mjs tn() — «1 libre», never «1 libres».
  function Tn(key, n, vars, one, other) {
    if (I18n && I18n.tn) return I18n.tn(key, n, vars, one, other);
    var single = Number(n) === 1 && typeof one === "string", all = Object.assign({ n: n }, vars), text = T(single ? key + "_one" : key, null, single ? one : other);
    return Object.keys(all).reduce(function (s, k) { return s.split("{" + k + "}").join(String(all[k])); }, text);
  }
  function applyVars(text, vars) {
    return Object.keys(vars || {}).reduce(function (s, k) { return s.split("{" + k + "}").join(String(vars[k])); }, String(text));
  }
  var Format = null;
  var formatReady = importStatic("platform/format.mjs").then(function (m) { Format = m; return m; });
  var Dates = null;
  // dates degrada como en el arranque legacy: una fila sin «hace 20 minutos»
  // sigue siendo una fila válida, así que su falta nunca bloquea el widget.
  var datesReady = importStatic("platform/dates.mjs").then(function (m) { Dates = m; return m; })
    .catch(function () { return null; });

  function toast(m) {
    if (typeof window !== "undefined" && window.toast) window.toast(m);
  }

  function api(path, opts) {
    opts = opts || {};
    opts.credentials = "same-origin";
    var ctl = typeof AbortController !== "undefined" ? new AbortController() : null;
    if (ctl) { opts.signal = ctl.signal; controllers.push(ctl); }
    function liberar() {
      if (!ctl) return;
      var at = controllers.indexOf(ctl);
      if (at !== -1) controllers.splice(at, 1);
    }
    return fetch(path, opts).then(function (res) {
      if (!alive()) throw new Error("alerts owner gone");
      if (res.status === 401 || res.status === 403) {
        return sessionReady.then(function (mod) {
          if (!alive() || !mod) return false;
          // Se comparte sólo el chequeo de vigencia, nunca la autoridad para
          // navegar: una vez dispuesto, isCurrent() es false y confirmar no
          // redirige por este dueño.
          return mod.confirmar(res, undefined, alive);
        }).then(function (transitioned) {
          if (!alive()) throw new Error(String(res.status));
          // La frontera de sesión confirmó una caducidad (y ya redirigió):
          // este dueño se apaga solo — sin toast, sin markup zombi.
          if (transitioned) dispose();
          // Un rol sin acceso nunca debería llegar acá — mountAlerts no
          // arranca el polling para él — pero si pasa, apagamos en silencio
          // en vez de mostrar el gate por un widget secundario.
          if (transitioned || res.status !== 403) throw new Error(String(res.status));
          // La demo de solo lectura rechaza el «visto» con su código: el
          // catch lo lee con apiError (TASK-48) en vez de «No se pudo marcar».
          return res.json().catch(function () { return {}; }).then(function (j) {
            throw new Error(j && j.error === "demo_solo_lectura" ? j.error : "403");
          });
        });
      }
      return res.json().catch(function () { return {}; }).then(function (j) {
        if (!alive()) throw new Error("alerts owner gone");
        if (!res.ok) throw new Error(j.error || "error");
        return j;
      });
    }).then(function (j) { liberar(); return j; },
      function (err) { liberar(); throw err; });
  }

  function inyectarCss() {
    if (document.getElementById("alert-bell-css")) return;
    var tag = document.createElement("style");
    tag.id = "alert-bell-css";
    tag.textContent = css();
    document.head.appendChild(tag);
  }

  // El markup se construye con referencias propias (nunca se adopta un wrap
  // ajeno: el que haya, se saca) y se arma DESPUÉS de que i18n resolvió —
  // una etiqueta congelada antes de la traducción es el defecto de siempre.
  function construir() {
    quitarWraps(host);
    var etiqueta = T("admin.system.alerts.aria_label", null, "Alertas de triage rojo");
    wrap = document.createElement("div");
    wrap.className = "alert-bell-wrap";
    bell = document.createElement("button");
    bell.id = "alert-bell";
    bell.className = "alert-bell";
    bell.type = "button";
    bell.setAttribute("aria-haspopup", "dialog");
    bell.setAttribute("aria-expanded", "false");
    bell.setAttribute("aria-label", etiqueta);
    bell.hidden = true;
    var label = document.createElement("span");
    label.className = "alert-bell-label";
    label.textContent = T("admin.system.alerts.label", null, "Triage rojo");
    badge = document.createElement("span");
    badge.id = "alert-bell-badge";
    badge.className = "alert-bell-badge";
    badge.hidden = true;
    badge.textContent = "0";
    panel = document.createElement("div");
    panel.id = "alert-bell-panel";
    panel.className = "alert-bell-panel";
    panel.setAttribute("role", "dialog");
    panel.setAttribute("aria-label", etiqueta);
    panel.hidden = true;
    var head = document.createElement("div");
    head.className = "alert-bell-head";
    var titulo = document.createElement("b");
    titulo.textContent = T("admin.system.alerts.panel_head", null, "Triage rojo sin ver");
    head.appendChild(titulo);
    body = document.createElement("div");
    body.id = "alert-bell-body";
    body.className = "alert-bell-body";
    bell.appendChild(label);
    bell.appendChild(badge);
    panel.appendChild(head);
    panel.appendChild(body);
    wrap.appendChild(bell);
    wrap.appendChild(panel);
    // Right after the screen's title, before the demo stamp (2026-11-29).
    var stamp = host.querySelector ? host.querySelector(":scope > .queue-demo-stamp") : null;
    if (stamp) host.insertBefore(wrap, stamp); else host.appendChild(wrap);
    bell.addEventListener("click", togglePanel);
  }

  function actualizarBadge(n) {
    if (!alive() || !badge) return;
    if (bell) bell.title = "";
    if (n > 0) { badge.textContent = n > 99 ? "99+" : String(n); badge.hidden = false; }
    else badge.hidden = true;
    if (bell) {
      bell.hidden = !(n > 0);
      bell.setAttribute("aria-label", n > 0
        ? Tn("admin.system.alerts.aria_label_count", n, null, "{n} alerta de triage rojo sin ver", "{n} alertas de triage rojo sin ver")
        : T("admin.system.alerts.aria_label", null, "Alertas de triage rojo"));
    }
    if (!(n > 0) && abierto) cerrarPanel();
  }

  function poll() {
    if (!alive() || pollPendiente) return;
    pollPendiente = true;
    // Coalescing: un conteo colgado no apila el tick siguiente encima.
    api("/api/admin/intake/alerts/count").then(function (j) {
      if (!j || !Number.isInteger(j.count) || j.count < 0) throw new Error("Invalid alert count response");
      if (alive()) actualizarBadge(j.count);
    }).catch(function (error) {
      // Unknown is not zero: retain the last count and keep list/retry access.
      if (error && (error.message === "401" || error.message === "403")) return;
      if (alive() && bell) {
        bell.hidden = false;
        bell.title = T("admin.system.alerts.load_error", null, "No se pudo cargar.");
      }
    }).then(function () { pollPendiente = false; });
  }

  // The summary with its key phrases marked (the same phrases the day's queue
  // marks): each phrase, found verbatim in the text, over the red marker.
  function resumenMarcado(texto, claves) {
    var s = String(texto || "");
    var trozos = [];
    (Array.isArray(claves) ? claves : []).forEach(function (c) {
      c = String(c || "").split(/\s+/).filter(Boolean).join(" ");
      var i = c ? s.indexOf(c) : -1;
      if (i >= 0 && !trozos.some(function (t) { return i < t[1] && i + c.length > t[0]; })) trozos.push([i, i + c.length]);
    });
    trozos.sort(function (x, y) { return x[0] - y[0]; });
    var out = "", desde = 0;
    trozos.forEach(function (t) {
      out += esc(s.slice(desde, t[0])) + '<mark class="alert-mark">' + esc(s.slice(t[0], t[1])) + "</mark>";
      desde = t[1];
    });
    return out + esc(s.slice(desde));
  }

  // One row per alert (the product owner, 2026-11-29): who («Name, age»),
  // what happened (the summary, its key phrases marked, at most two lines)
  // and when (quiet, at the end of the name's line); the whole row opens the
  // interview, the × at its end marks it seen. The triage word, the doctor,
  // the service and the buttons went: the menu is red triage by its name,
  // and the doctor reading it is the doctor named.
  // The row's «when» stays a quiet relative time (2026-11-29): past six hours
  // Dates.relativo() spells the whole date, which outweighed the row.
  function cuandoCorto(iso) {
    var d = new Date(String(iso == null ? "" : iso).replace(" ", "T"));
    var h = isNaN(d.getTime()) ? 0 : Math.round((Date.now() - d.getTime()) / 3600000);
    if (h >= 6 && h < 48) return Tn("date.hours_ago", h, { h: h }, "hace {n} hora", "hace {h} horas");
    return (Dates && Dates.relativo && Dates.relativo(iso)) || "";
  }

  function filaHtml(a) {
    var consultaHref = "/admin/consult?interview=" + encodeURIComponent(a.id);
    var nombre = a.dni && a.paciente === "DNI " + a.dni
      ? applyVars(T("admin.system.alerts.dni", { dni: a.dni }, "DNI {dni}"), { dni: a.dni })
      : (Format.nombre(a.paciente) || T("admin.system.alerts.sin_nombre", null, "Sin nombre"));
    // «Name, 45» as the day's queue says it (admin-queue.mjs nombreEdad): the
    // bare years, under one year the months with their unit; the name bold.
    var cumplidos = a.nacimiento && Format.edad ? Format.edad(a.nacimiento) : 0;
    var anios = cumplidos > 0 ? String(cumplidos)
      : (a.nacimiento && Format.edadFrase ? Format.edadFrase(a.nacimiento) : "");
    var junto = anios ? applyVars(T("admin.queue.table.nombre_edad", { nombre: nombre, edad: anios }, "{nombre}, {edad}"),
      { nombre: nombre, edad: anios }) : nombre;
    var donde = junto.indexOf(nombre);
    var quien = donde >= 0 && junto.length > donde + nombre.length
      ? esc(junto.slice(0, donde + nombre.length)) + '<span class="alert-row-age">' + esc(junto.slice(donde + nombre.length)) + "</span>"
      : esc(junto);
    var aviso = T("ai.notice.clinical", null,
      "Contenido elaborado con inteligencia artificial. Revisá las fuentes antes de confirmar o usarlo en la atención.");
    var cuando = cuandoCorto(a.fecha);
    var visto = T("admin.system.alerts.mark_seen", null, "Marcar como visto");
    return '<div class="alert-row" data-alert-row="' + esc(a.id) + '">'
      + '<a class="alert-row-link" href="' + consultaHref + '">'
      + '<span class="alert-row-top"><span class="alert-row-pac">' + quien + "</span>"
      + (cuando ? '<span class="alert-row-when">' + esc(cuando) + "</span>" : "") + "</span>"
      // The AI wrote the summary: its notice rides on the text (Decreto 742/2026).
      + (a.resumen ? '<span class="alert-row-sum" data-ai-notice="clinical" title="'
        + esc(String(a.resumen) + "\n\n" + aviso) + '">' + resumenMarcado(a.resumen, a.resumen_claves) + "</span>" : "")
      + "</a>"
      + '<button type="button" class="alert-row-ack hr-x" data-ack="' + esc(a.id) + '" aria-label="' + esc(visto) + '" title="' + esc(visto) + '"></button>'
      + "</div>";
  }

  function renderPanel() {
    if (!alive() || !body) return;
    if (!ITEMS.length) {
      body.innerHTML = '<p class="alert-empty">' + esc(T("admin.system.alerts.empty", null, "No hay alertas de triage rojo pendientes.")) + "</p>";
      return;
    }
    body.innerHTML = ITEMS.map(filaHtml).join("");
  }

  function cargarLista() {
    if (cargandoLista) return;
    cargandoLista = true;
    var destino = body;
    if (destino) destino.innerHTML = '<p class="alert-empty">' + esc(T("admin.system.common.loading", null, "Cargando…")) + "</p>";
    api("/api/admin/intake/alerts").then(function (j) {
      if (!alive()) return;
      if (!j || !Array.isArray(j.items)) throw new Error("Invalid alert list response");
      ITEMS = j.items;
      renderPanel();
    }).catch(function (error) {
      // Un dueño vivo reporta su fallo de lista; uno muerto ya no tiene
      // pantalla que informar — el rechazo tardío se traga en silencio.
      if (alive()) {
        if (typeof console !== "undefined" && console.error) console.error("[admin-alerts] list:", error);
        if (destino) destino.innerHTML = '<p class="alert-empty">' + esc(T("admin.system.alerts.load_error", null, "No se pudo cargar.")) + "</p>";
      }
    }).then(function () { cargandoLista = false; });
  }

  function abrirPanel() {
    if (!alive() || !panel || !bell) return;
    panel.hidden = false;
    bell.setAttribute("aria-expanded", "true");
    abierto = true;
    cargarLista();
  }

  function cerrarPanel() {
    if (panel) panel.hidden = true;
    if (bell) bell.setAttribute("aria-expanded", "false");
    abierto = false;
  }

  function togglePanel(e) {
    if (e && e.stopPropagation) e.stopPropagation();
    if (!alive()) return;
    if (abierto) cerrarPanel(); else abrirPanel();
  }

  function onOutsideClick(e) {
    if (!abierto || !alive()) return;
    var t = e.target;
    if (!(t && t.closest && t.closest(".alert-bell-wrap"))) cerrarPanel();
  }

  function onKeydown(e) {
    if (abierto && alive() && e.key === "Escape") cerrarPanel();
  }

  function onAckClick(e) {
    if (!alive()) return;
    var t = e.target;
    var b = t && t.closest ? t.closest("[data-ack]") : null;
    if (!b || !wrap || !wrap.contains(b)) return;
    var id = b.getAttribute("data-ack");
    var clave = String(id);
    // Coalescing de acks duplicados: un POST por alerta hasta que resuelva.
    if (acksPendientes[clave]) return;
    acksPendientes[clave] = true;
    b.disabled = true;
    api("/api/admin/intake/alerts/" + encodeURIComponent(id) + "/ack", { method: "POST" }).then(function (result) {
      if (!result || result.ok !== true) throw new Error("Invalid alert acknowledgement");
      delete acksPendientes[clave];
      if (!alive()) return;
      ITEMS = ITEMS.filter(function (a) { return String(a.id) !== clave; });
      renderPanel();
      poll();
      toast(T("admin.system.alerts.marked_seen", null, "Marcada como vista."));
    }).catch(function (err) {
      delete acksPendientes[clave];
      if (!alive()) return;
      if (b && b.isConnected !== false) b.disabled = false;
      var base = T("admin.system.alerts.mark_error", null, "No se pudo marcar. Reintentá.");
      var demo = err && err.message === "demo_solo_lectura";
      toast(demo && I18n && I18n.apiError ? I18n.apiError(err, base) : base);
    });
  }

  mounts.set(root, dispose);
  dispose.ready = Promise.all([i18nReady, formatReady, datesReady, sessionReady]).then(function () {
    if (!alive()) return;
    // Sin .adm-h1row no hay widget que mostrar: nada que escuchar ni
    // temporizar (el encabezado existe en todas las pantallas del cascarón).
    if (!host) return;
    inyectarCss();
    construir();
    document.addEventListener("click", onOutsideClick);
    document.addEventListener("click", onAckClick);
    document.addEventListener("keydown", onKeydown);
    poll();
    pollTimer = setInterval(poll, POLL_MS);
  }).catch(function (error) {
    // Una dependencia que no resolvió deja el dueño muerto y el informe
    // visible para quien llamó — nunca un widget mudo en pantalla.
    dispose();
    if (typeof console !== "undefined" && console.error) console.error("[admin-alerts] dependencies:", error);
    if (options.onError) options.onError(error);
    throw error;
  });
  return dispose;
}
