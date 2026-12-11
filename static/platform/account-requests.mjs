/* my-requests.js — estado de las solicitudes de turno del paciente.

   Session-first: sacar turno ahora requiere cuenta, así que la lista se pide con
   la cookie de sesión (GET /api/requests SIN ?dni= — el backend resuelve el
   paciente por la sesión; contrato del agente dueño de esa ruta: la sesión gana,
   ?dni= sólo se honra sin sesión). Sin sesión → invitamos a ingresar montando el
   componente de auth (native Account, cargado on-demand). */
/* Canonical Account Requests controller.  The Account shell owns mounting; this
 * module owns only work and listeners created for its current host. */
// ---- "avisame si se libera un turno antes" (checkbox, toggle en el
// momento) — vive en la tarjeta de Mis turnos con fecha concreta (wireCards la
// monta en .pt-wl; it.lista_espera_activo trae el estado real) y en el
// comprobante del turno recién pedido (service.mjs, round 21 J5: «no encontré
// cómo activar un aviso»). `deps.T` traduce; `deps.alive` dice si el host
// sigue montado. ----
export function waitlistToggle(host, it, deps) {
  "use strict";
  deps = deps || {};
  var T = deps.T || function (key, vars, fallback) { return fallback || key; };
  var alive = deps.alive || function () { return !!host && host.isConnected !== false; };
  var activo = !!it.lista_espera_activo;
  function render() {
    host.innerHTML =
      // label de una sola línea arriba del umbral móvil (white-space:nowrap
      // en .pt-wl label, responsable del producto 2026-09-15): centrado checkbox-texto, sin el
      // margin-top:2px de la era en que la etiqueta envolvía.
      '<label style="display:flex;align-items:center;gap:8px;font-size:var(--fs-body);line-height:21px;color:var(--text);cursor:pointer;">' +
      '<input type="checkbox" data-le' + (activo ? " checked" : "") +
      ' style="width:16px;height:16px;margin:0;flex:0 0 auto;accent-color:var(--accent);"> ' +
      T("account.mine.requests.waitlist_toggle", null, "Avisame si se libera un turno antes") + '</label>' +
      '<div data-le-msg style="margin-top:6px;font-size:var(--fs-body);color:var(--text);"></div>';
    host.querySelector("[data-le]").addEventListener("change", function (ev) { toggle(ev.target.checked); });
  }
  function setMsg(text, isError) {
    if (!alive()) return;
    var m = host.querySelector("[data-le-msg]");
    if (!m) return;
    m.innerHTML = "";
    m.style.color = isError ? "#a3352f" : "var(--text)";
    m.appendChild(document.createTextNode(text));
  }
  function toggle(nuevoValor) {
    if (!alive()) return;
    setMsg(T("account.mine.requests.saving", null, "Guardando…"));
    fetch("/api/requests/" + encodeURIComponent(it.id) + "/waitlist", {
      method: "POST", credentials: "same-origin",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ activo: nuevoValor })
    }).then(function (r) {
      return r.json().catch(function () { return {}; }).then(function (j) { return { ok: r.ok, j: j }; });
    }).then(function (res) {
      if (!alive()) return;
      var cb = host.querySelector("[data-le]");
      if (res.ok) {
        activo = nuevoValor;
        // the row keeps the saved state: a card drawn again from it agrees (round 23 J1)
        it.lista_espera_activo = activo;
        setMsg(activo
          ? T("account.mine.requests.waitlist_on", null, "Listo, te avisamos por email si se libera un turno antes.")
          : T("account.mine.requests.waitlist_off", null, "Listo, ya no te avisamos."));
      } else if (res.j && res.j.error === "falta_email") {
        if (cb) cb.checked = !nuevoValor;
        var m = host.querySelector("[data-le-msg]");
        if (m) {
          m.innerHTML = "";
          m.style.color = "#a3352f";
          m.appendChild(document.createTextNode(T("account.mine.requests.waitlist_needs_email", null, "Para esto necesitás cargar un email. ")));
          var a = document.createElement("a");
          a.href = "/account"; a.className = "stz-link";
          a.textContent = T("account.mine.requests.waitlist_needs_email_cta", null, "Cargalo en Mi cuenta");
          m.appendChild(a);
        }
      } else {
        if (cb) cb.checked = !nuevoValor;
        setMsg(T("account.mine.requests.save_error", null, "No pudimos guardarlo. Probá de nuevo."), true);
      }
    }).catch(function () {
      if (!alive()) return;
      var cb = host.querySelector("[data-le]");
      if (cb) cb.checked = !nuevoValor;
      setMsg(T("account.mine.requests.save_error", null, "No pudimos guardarlo. Probá de nuevo."), true);
    });
  }
  render();
}

const mounts = new WeakMap();
export function mount(host, options) {
  "use strict";
  options = options || {};
  if (!host) return function () {};
  if (mounts.has(host)) mounts.get(host)();
  var disposed = false;
  var closeOverlays = new Set();
  var timers = new Set();
  function alive() { return !disposed && host && host.isConnected !== false; }
  var Dates = null;
  var datesUrl = staticUrl("platform/dates.mjs");
  var datesReady = datesUrl ? import(datesUrl).then(function (m) { Dates = m; })
    : Promise.reject(new Error("platform/dates.mjs is not present in window.SANA_STATIC"));
  var Prep = null;
  var prepUrl = staticUrl("platform/prep.mjs");
  var prepReady = prepUrl ? import(prepUrl).then(function (m) { Prep = m; })
    : Promise.reject(new Error("platform/prep.mjs is not present in window.SANA_STATIC"));
  // The relationship's wording (`vinculoMeta`), the same module the account's
  // «Personas a cargo» already loads. Never blocks the list: without it a
  // card names the person and leaves the relationship out.
  var Dependents = null;
  var dependentsUrl = (typeof window !== "undefined" && window.SANA_STATIC && window.SANA_STATIC["platform/dependents.mjs"]) || null;
  // The list is painted without it; when it lands it words the lines already
  // on screen in place (`wordRelationships`), never a second paint.
  if (dependentsUrl) {
    import(dependentsUrl).then(function (m) { Dependents = m; wordRelationships(); }).catch(function () {});
  }
  // THE appointment card: one render function for every state of a turno
  // (platform/appointment-card.mjs). Its helpers are read when a card is drawn.
  var Cards = null, Card = null;
  var cardsUrl = staticUrl("platform/appointment-card.mjs");
  var cardsReady = cardsUrl ? import(cardsUrl).then(function (m) {
    Cards = m;
    Card = m.create({
      T: T, esc: esc,
      dates: function () { return Dates; },
      prep: function () { return Prep; },
      dependents: function () { return Dependents; },
      serviceName: nombreServicio,
      center: function (it) { return centroInfo[it.centro_slug] || {}; },
    });
  }) : Promise.reject(new Error("platform/appointment-card.mjs is not present in window.SANA_STATIC"));

  var I18n = null;
    var i18nReady = (typeof window !== "undefined" && window.SANA_STATIC && window.SANA_STATIC["platform/i18n.mjs"])
      ? import(window.SANA_STATIC["platform/i18n.mjs"]).then(function (m) { I18n = m; return m; })
      : Promise.reject(new Error("platform/i18n.mjs is not present in window.SANA_STATIC"));
  var ready = Promise.all([i18nReady, datesReady, prepReady, cardsReady]).catch(function (error) {
    return i18nReady.catch(function () {}).then(function () { throw error; });
  });
  ready.catch(function () {});
    function T(key, vars, fallback) {
    return I18n ? I18n.t(key, vars, fallback) : (fallback || key);
  }

  function esc(s) {
    return String(s == null ? "" : s).replace(/[&<>"]/g, function (c) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c];
    });
  }

  // Ya conocemos el DNI de este navegador (se guardó en un login/registro
  // anterior, incluso si después cerró sesión) — no hacerlo tipear de nuevo.
  function loadIdent() {
    try { return JSON.parse(localStorage.getItem("st_identity") || "null") || {}; } catch (e) { return {}; }
  }

  var svcName = {};
  // El primer pintado usa `window.__ACCOUNT_REQUESTS__` (embebido por el
  // servidor, sin esperar red) para no repetir el viejo waterfall — pero ESE
  // pintado corría con svcName todavía vacío, así que la tarjeta mostraba el
  // id crudo del servicio ("medicina-general-riverside-clinic") hasta que este
  // fetch resolvía; con la red lenta (o el catch silencioso de abajo tragando
  // un fallo) se quedaba así para siempre, sin ningún error en consola (bug
  // real, demo, 2026-08-05). `svcNamesReady` deja que nombreServicio() sepa
  // si todavía está esperando el catálogo — en ese caso NUNCA cae al id.
  var svcNamesReady = false;
  function loadServicios() {
    return fetch("/api/services").then(function (r) { return r.json(); }).then(function (j) {
      (j.servicios || []).forEach(function (s) { svcName[s.id] = s.nombre; });
    }).catch(function () {}).then(function () { svcNamesReady = true; });
  }

  // "medicina-general-riverside-clinic" -> "Medicina general riverside clinic": último
  // recurso cuando el catálogo YA cargó y el id sigue sin aparecer (servicio
  // borrado, o una fila de otro pack) — mismo criterio que catalog.py:
  // _humanize() del lado admin (2026-08-01, "un slug nunca debe llegar a la
  // pantalla de nadie"). Nunca el slug crudo, ni acá ni ahí.
  function humanizeId(id) {
    var t = String(id || "").replace(/[-_]+/g, " ").trim();
    return t ? t.charAt(0).toUpperCase() + t.slice(1) : "";
  }

  // Nombre a mostrar para una solicitud: catálogo (id->nombre, /api/services)
  // primero, `servicio_nombre` de la propia fila después (las filas
  // importadas de HSI sólo traen esto, ver booking_patient.patient_rows) —
  // y mientras el catálogo TODAVÍA no cargó, un placeholder neutro en vez del
  // id (el bug de arriba). `fallback` es lo que ya decía cada call site
  // cuando ni el id estaba.
  function nombreServicio(it, fallback) {
    if (svcName[it.servicio_id]) return svcName[it.servicio_id];
    if (it.servicio_nombre) return it.servicio_nombre;
    if (!it.servicio_id) return fallback;
    if (!svcNamesReady) return T("account.mine.requests.loading_name", null, "…");
    return humanizeId(it.servicio_id) || fallback;
  }

  // Dirección + link de Maps del centro, para la tarjeta "Tu próximo turno"
  // (2026-07-19). Mismo patrón que loadServicios: un mapa cargado una vez,
  // best-effort — sin esto la tarjeta simplemente no muestra la línea de
  // dirección, nunca rompe el resto.
  var centroInfo = {};
  function loadCentros() {
    return fetch("/api/centers").then(function (r) { return r.json(); }).then(function (j) {
      (j.centros || []).forEach(function (c) { centroInfo[c.slug] = c; });
    }).catch(function () {});
  }

  // The list holds turnos of more than one person: then the holder's own
  // cards say «Para vos» (the card decides how, appointment-card.mjs).
  var listaMixta = false;
  function wordRelationships() {
    if (!alive() || !Dependents || typeof Dependents.vinculoMeta !== "function") return;
    Array.prototype.forEach.call(host.querySelectorAll("[data-vinculo]"), function (el) {
      var vinculo = Dependents.vinculoMeta(el.getAttribute("data-vinculo"));
      el.setAttribute("data-vinculo", "");
      if (vinculo) el.textContent = (el.textContent || "") + ", " + vinculo;
    });
  }
  // platform/directory.mjs and platform/account-form.mjs are fingerprinted
  // (core/static_fingerprint.py, CLIENT_LOADED). A served file cannot know its
  // current URL, so the shell emits it in window.SANA_STATIC and staticUrl()
  // resolves it there. This fails closed (null plus console.error, never a
  // fixed fallback URL), matching resolveUrl() in islands.mjs. Without an
  // entry, dynamic import rejects and the existing visible failure path runs.
  function staticUrl(name) {
    var m = (typeof window !== "undefined") && window.SANA_STATIC;
    var u = m && m[name];
    if (!u && typeof console !== "undefined" && console.error) console.error("[static] " + name + " is not in window.SANA_STATIC (the shell must emit static_fingerprint.manifest_script())");
    return u || null;
  }

  function importStatic(name) {
    var u = staticUrl(name);
    return u ? import(u) : Promise.reject(new Error(name + " is not present in window.SANA_STATIC"));
  }

  var directoryModule = null;
  var accountFormReady = null;
  function loadAccountForm() {
    if (!accountFormReady) {
      accountFormReady = importStatic("platform/account-form.mjs").then(function (m) {
        return m;
      }, function (err) {
        accountFormReady = null;
        throw err;
      });
    }
    return accountFormReady;
  }

  // El directorio inline (mismas cards que la home) — no un link pelado.
  function mountDirectorio(elId) {
    if (!directoryModule) {
      directoryModule = importStatic("platform/directory.mjs");
      directoryModule.catch(function () {});
    }
    directoryModule.then(function (mod) {
      if (!alive()) return;
      var el = document.getElementById(elId);
      if (el) mod.render(el, { compact: false });
    }).catch(function () {
      if (!alive()) return;
      var el = document.getElementById(elId);
      if (el) el.textContent = T("upload.result.load_error", null,
        "No pudimos cargar esta pantalla. Recargá para intentar de nuevo.");
    });
  }

  function renderLogin() {
    if (!alive()) return;
    // An embedded Requests view cannot authenticate a different person while
    // leaving the surrounding Account profile owned by the previous session.
    if (options.onUnauthorized) { options.onUnauthorized(); return; }
    // texto plano — nada de cajas blancas que parecen inputs (ui-rules 2026-07-08)
    host.style.minHeight = "";
    host.innerHTML =
      '<p style="margin:0 0 4px;font-size:var(--fs-body);color:var(--text-2);">' +
      T("account.mine.requests.login_lede", null, "Ingresá para ver tus solicitudes. Sacar un turno necesita una cuenta.") + '</p>' +
      '<div id="ms-auth"></div>' +
      '<div id="ms-dir"></div>';
    loadAccountForm().then(function (Account) {
      if (!alive()) return;
      var authHost = document.getElementById("ms-auth");
      if (authHost) {
        Account.renderAuth(authHost, {
          defaultMode: "login",
          heading: false,
          prefill: loadIdent(),
          onDone: function () { load(); }
        });
      }
    }).catch(function () {
      if (!alive()) return;
      var authHost = document.getElementById("ms-auth");
      if (authHost) {
        authHost.innerHTML = '<p style="font-size:var(--fs-body);"><a class="stz-link" href="/account">' +
          T("account.mine.requests.my_account", null, "Mi cuenta") + '</a></p>';
      }
    });
    mountDirectorio("ms-dir");
  }

  function renderLoadError(error) {
    if (!alive()) return;
    console.error("[my-requests] canonical module load:", error);
    host.style.minHeight = "";
    // A reload that fails (a cancel, the chat, the menu read the list again and
    // the server answered 502) keeps the list already on screen and says so in
    // one line above it, with a button that reads it again (usability round 52,
    // J2: the list emptied into a single sentence). Only a page that never drew
    // its list gets the sentence alone. Only a failed READ (network, HTTP: `load`
    // tags it `lectura`) keeps the list; a list that fails to draw is not
    // something «Reintentar» fixes (round 52 review, R5).
    var wrap = error && error.lectura && Array.isArray(lastItems) && host.querySelector ? host.querySelector(".mt-wrap") : null;
    var ref = wrap && (wrap.querySelector(".req-list") || wrap.querySelector(".mt-empty"));
    if (ref && !wrap.querySelector(".req-loading") && typeof document !== "undefined") {
      if (avisoLista || canceladoAqui != null) {
        // A cancel the server already accepted (or answered «ya no se puede»)
        // caused this read: its card is drawn in its true state and ITS notice
        // is the one on screen, never «Cancelando…» left under the finger nor
        // the focus on an older notice (round 52 review, R1).
        // It was cancelled just now: when the server's time is missing (the
        // list was read before), the card still leads «Cancelados» (round 53
        // review, R4).
        var hecho = canceladoAqui, ahora = new Date().toISOString();
        renderList(lastItems.map(function (it) {
          return hecho != null && String(it.id) === String(hecho)
            ? Object.assign({}, it, { estado: "cancelada", cancelada_por: "paciente",
                cancelada_en: it.cancelada_en || ahora }) : it;
        }));
        wrap = host.querySelector(".mt-wrap");
        ref = wrap && (wrap.querySelector(".req-list") || wrap.querySelector(".mt-empty"));
        if (!ref) return;
      }
      // With no cancel behind the read, an earlier notice stays as true as the
      // list under it, and nothing takes the focus (removing a focused notice
      // would drop the keyboard to the page).
      var vieja = wrap.querySelector(".mt-recarga");
      if (vieja) vieja.remove();
      // The live region enters the page EMPTY and gets its words after: one
      // inserted already speaking is not announced (round 52 review, R6).
      var caja = document.createElement("div");
      caja.className = "mt-recarga";
      caja.setAttribute("role", "alert");
      wrap.insertBefore(caja, ref);
      caja.innerHTML = '<p class="mt-recarga-p" style="margin:0 0 8px;font-size:var(--fs-body);color:var(--text);"></p>' +
        '<button type="button" class="req-btn" data-reintentar-lista style="margin:0 0 12px;">' +
        esc(T("account.mine.requests.retry", null, "Reintentar")) + "</button>";
      var dice = caja.querySelector(".mt-recarga-p");
      if (dice) dice.textContent = T("account.mine.requests.refresh_error", null, "No pudimos actualizar tus turnos.");
      var otra = caja.querySelector("[data-reintentar-lista]");
      if (otra) otra.addEventListener("click", function () { caja.remove(); load(); });
      return;
    }
    host.innerHTML = '<p role="alert" style="margin:0;font-size:var(--fs-body);color:var(--text);">' +
      esc(T("account.mine.requests.load_error", null,
        "No pudimos cargar tus solicitudes. Recargá para intentar de nuevo.")) + "</p>";
  }

  function waitlistUi(host, it) { waitlistToggle(host, it, { T: T, alive: alive }); }

  // ---- the list's own stylesheet: the page around the cards (title row,
  // section headings, the empty state, the cancel question, the interview
  // side panel). The card and its buttons bring theirs (`Cards.injectCss`).
  var MT_CSS_ID = "mt-cards-style";
  function injectCardsStyle() {
    if (document.getElementById(MT_CSS_ID)) return;
    // the card's own sheet first (shared with «Mis animales»), the list's after it
    Cards.injectCss(document);
    var css =
      ".mt-titlerow{display:flex;align-items:center;justify-content:space-between;gap:14px 20px;flex-wrap:wrap;margin:0 0 26px;}" +
      ".mt-h1{font-size:var(--fs-display);font-weight:700;color:var(--text);letter-spacing:-.02em;line-height:1.05;margin:0;}" +
      ".mt-titleacts{display:flex;gap:10px;align-items:center;flex-wrap:wrap;}" +
      ".req-loading{margin:0;font-size:var(--fs-body);color:var(--text);}" +
      ".mt-sacar{display:inline-flex;align-items:center;gap:7px;font-size:var(--fs-body);padding:10px 17px;white-space:nowrap;}" +
      // Empty state: text of 18px or more and one filled, full-width button.
      ".mt-empty{display:flex;flex-direction:column;gap:20px;max-width:560px;}" +
      ".mt-empty-p{margin:0;font-size:var(--fs-block);line-height:1.5;color:var(--text);}" +
      ".mt-empty-cta{justify-content:center;width:100%;min-height:58px;font-size:var(--fs-block);padding:14px 22px;box-sizing:border-box;}" +
      ".req-list{display:flex;flex-direction:column;gap:16px;}" +
      ".mt-sec-note{margin:2px 0 0;font-size:var(--fs-body);line-height:1.5;color:var(--text);max-width:60ch;}" +
      // The interview inside the account: a side panel, the list stays.
      ".iv-side-shade{position:fixed;inset:0;z-index:410;background:rgba(25,22,17,.32);}" +
      ".iv-side-panel{position:absolute;inset:0 0 0 auto;width:min(470px,100%);background:var(--bg);" +
        "box-shadow:-18px 0 50px rgba(0,0,0,.18);}" +
      ".iv-side-frame{display:block;width:100%;height:100%;border:0;background:var(--bg);}" +
      // «Hoy» / «Próximos» / «Anteriores»: section headings in dark ink.
      ".mt-hist{font-size:var(--fs-block);font-weight:var(--section-h-weight,650);color:var(--text);" +
        "letter-spacing:-.01em;line-height:1.3;margin:12px 0 -4px;}" +
      ".mt-hist:first-child{margin-top:0;}" +
      // The cancel question grows where the button that opened it was.
      ".mt-confirm{display:flex;flex-direction:column;align-items:flex-start;gap:12px;}" +
      ".mt-confirm-q{margin:0;font-size:var(--fs-body);font-weight:600;line-height:1.4;color:var(--text);}" +
      ".mt-confirm-btns{display:flex;gap:10px;flex-wrap:wrap;}" +
      ".mt-confirm-note{margin:0;font-size:var(--fs-body);color:var(--text);}" +
      ".mt-confirm-fail{margin:0;font-size:var(--fs-body);color:var(--danger);}";
    var el = document.createElement("style"); el.id = MT_CSS_ID; el.textContent = css;
    document.head.appendChild(el);
  }

  // What a turno is and how its card looks live in platform/appointment-card.mjs;
  // the list only asks.
  function turnoDt(it) { return Card.turnoDt(it); }
  function esAprob(it) { return Card.esAprob(it); }
  function esPasado(it) { return Card.esPasado(it); }
  function fechaConcreta(it) { return Card.fechaConcreta(it); }
  function turnoTexto(t) { return Card.turnoTexto(t); }

  // La pregunta nombra lo que se cancela (2026-11-10): una aprobada es un
  // turno, una pendiente todavía es una solicitud. Dos botones de verdad,
  // el lleno dice la acción entera — mismo patrón que la cola del panel
  // (admin-queue cancelarConfirmHtml: «Sí, cancelar el turno» / «No»).
  // The question names the turno it cancels (usability round 8, J110): on a
  // phone the card's service, doctor and day are scrolled out of view when
  // «¿Cancelar…?» shows at its bottom. `que` is turnoQue(it), the same words
  // the notice after the cancel says.
  function cancelConfirmHtml(it, que) {
    var e = String(it.estado || "").toLowerCase();
    var turno = e === "aprobada" || e === "aprobado";
    var q = que
      ? (turno
        ? T("account.mine.requests.confirm_cancel_what", { que: que }, "¿Cancelar el turno de {que}?")
        : T("account.mine.requests.confirm_cancel_request_what", { que: que }, "¿Cancelar la solicitud de {que}?"))
      : (turno
        ? T("account.mine.requests.confirm_cancel", null, "¿Cancelar el turno?")
        : T("account.mine.requests.confirm_cancel_request", null, "¿Cancelar la solicitud?"));
    var si = turno
      ? T("account.mine.requests.confirm_yes_appointment", null, "Sí, cancelar el turno")
      : T("account.mine.requests.confirm_yes_request", null, "Sí, cancelar la solicitud");
    return '<div class="mt-confirm" role="group" aria-label="' + esc(q) + '">' +
      '<p class="mt-confirm-q">' + esc(q) + "</p>" +
      '<div class="mt-confirm-btns">' +
        '<button type="button" class="req-btn req-btn-danger-fill" data-si>' + esc(si) + "</button>" +
        '<button type="button" class="req-btn" data-no>' + T("account.mine.requests.no", null, "No") + "</button>" +
      "</div></div>";
  }

  function openInterviewSide(url, actualizar) {
    if (!alive()) return;
    var shade = document.createElement("div");
    shade.className = "iv-side-shade";
    var joiner = url.indexOf("?") === -1 ? "?" : "&";
    var src = url + joiner + "embed=1" + (actualizar ? "&actualizar=1" : "");
    var ivTitle = T("account.mine.requests.interview_title", null, "Contale al médico cómo te sentís");
    shade.innerHTML = '<div class="iv-side-panel" role="dialog" aria-modal="true" aria-label="' + esc(ivTitle) + '">' +
      '<iframe class="iv-side-frame" title="' + esc(ivTitle) + '" src="' + esc(src) + '"></iframe></div>';
    document.body.appendChild(shade);
    var previousOverflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    function close() {
      if (!closeOverlays.delete(close)) return;
      window.removeEventListener("message", onMessage);
      document.removeEventListener("keydown", onKey);
      document.body.style.overflow = previousOverflow;
      shade.remove();
    }
    function onMessage(e) {
      if (e.origin === location.origin && e.data === "humanrounds:close-intake") close();
    }
    function onKey(e) { if (e.key === "Escape") close(); }
    shade.addEventListener("click", function (e) { if (e.target === shade) close(); });
    closeOverlays.add(close);
    window.addEventListener("message", onMessage);
    document.addEventListener("keydown", onKey);
  }

  // Acciones de cada tarjeta: entrevista lateral, Cancelar (confirmación en
  // la MISMA fila de acciones, ui-rules) y el desplegable
  // de preparacion (label que alterna, mockup: "Como preparar" /
  // "Ocultar preparacion").
  function wireCards(root, itemsInOrder) {
    root.querySelectorAll(".req").forEach(function (card) {
      var it = itemsInOrder[Number(card.getAttribute("data-idx"))];
      if (!it) return;
      var ivBtn = card.querySelector("[data-entrevista]");
      if (ivBtn) ivBtn.addEventListener("click", function () {
        openInterviewSide(ivBtn.getAttribute("data-entrevista"), ivBtn.getAttribute("data-actualizar") === "1");
      });
      var exp = card.querySelector("[data-exp]");
      if (exp) exp.addEventListener("click", function () {
        if (!alive()) return;
        var box = card.querySelector(".pt-expand");
        if (!box) return;
        box.hidden = !box.hidden;
        exp.classList.toggle("abierto", !box.hidden);
        exp.innerHTML = Card.prepToggleLabel(!box.hidden);
      });
      var wlHost = card.querySelector("[data-wl]");
      if (wlHost) waitlistUi(wlHost, it);
      var cBtn = card.querySelector("[data-cancel]");
      if (!cBtn) return;
      cBtn.addEventListener("click", function () {
        if (!alive()) return;
        var cell = cBtn.parentElement;
        cell.innerHTML = cancelConfirmHtml(it, turnoQue(it));
        var noBtn = cell.querySelector("[data-no]");
        noBtn.addEventListener("click", function () { renderList(lastItems); });
        // The button that opened the question is gone: keep the keyboard on
        // the safe answer instead of dropping focus to the page.
        if (typeof noBtn.focus === "function") noBtn.focus();
        // The server's answer decides what the patient reads (TASK-55, 26.10):
        // a request no longer active (cancelled in another tab, resolved) is
        // read again and said so above the list; any other failure leaves a
        // «Reintentar» that sends the cancel again — before, the button turned
        // into «No se pudo. Reintentá.» with nothing to press.
        function cancelar() {
          if (!alive()) return;
          // La región viva entra al DOM VACÍA y después recibe su texto: una
          // región insertada ya hablando no se anuncia (spec aria-live). El
          // foco cae en la región, no en el <body>, porque el botón que la
          // abrió ya no está.
          cell.innerHTML = '<div class="mt-confirm" aria-live="polite" tabindex="-1"><p class="mt-confirm-note"></p></div>';
          var viva = cell.querySelector(".mt-confirm");
          var nota = cell.querySelector(".mt-confirm-note");
          if (nota) nota.textContent = T("account.mine.requests.cancelling", null, "Cancelando…");
          if (viva && typeof viva.focus === "function") viva.focus();
          fetch("/api/requests/" + encodeURIComponent(it.id) + "/cancel", { method: "POST", credentials: "same-origin" })
            .then(function (r) {
              // «Ya no te avisamos…» only when the server says the notice is
              // off now (`aviso_apagado`, round 53 review, R6)
              if (r.ok) return r.json().catch(function () { return {}; }).then(function (j) { return { ok: true, aviso: !!(j && j.aviso_apagado) }; });
              return r.json().catch(function () { return {}; }).then(function (j) { return { ok: false, code: j && j.error }; });
            })
            .then(function (res) {
              if (!alive()) return;
              if (res.ok) {
                // Said where the patient looks after the list reflows: the
                // cancelled turno moved to «Anteriores» and other cards now
                // sit under the finger (usability round 7, J101).
                canceladoAqui = it.id;
                avisoLista = cancelacionTexto(res.aviso ? it : Object.assign({}, it, { lista_espera_activo: false }));
                Promise.resolve(load()).then(mostrarAviso);
                return;
              }
              if (res.code === "no_cancelable" || res.code === "turno_pasado") {
                avisoLista = res.code === "turno_pasado"
                  ? T("account.mine.requests.already_past", null, "Ese turno ya pasó: no hace falta cancelarlo.")
                  : T("account.mine.requests.already_cancelled", null, "Esta solicitud ya estaba cancelada o resuelta.");
                Promise.resolve(load()).then(mostrarAviso);
                return;
              }
              fallo();
            })
            .catch(function () { if (alive()) fallo(); });
        }
        function fallo() {
          // Misma región viva que al cancelar: vacía al entrar, texto después.
          cell.innerHTML = '<div class="mt-confirm" aria-live="polite"><p class="mt-confirm-fail"></p>' +
            '<div class="mt-confirm-btns"><button type="button" class="req-btn" data-reintentar>' +
            T("account.mine.requests.retry", null, "Reintentar") + '</button></div></div>';
          var nota = cell.querySelector(".mt-confirm-fail");
          if (nota) nota.textContent = T("account.mine.requests.cancel_failed_short", null, "No se pudo cancelar.");
          var otra = cell.querySelector("[data-reintentar]");
          if (otra) {
            otra.addEventListener("click", cancelar);
            if (typeof otra.focus === "function") otra.focus();
          }
        }
        cell.querySelector("[data-si]").addEventListener("click", cancelar);
      });
    });
  }

  // Suscripción al feed de calendario (todos los turnos aprobados futuros, se
  // actualiza solo cuando el hospital confirma uno nuevo) — link plano con
  // ícono, visible sólo si el feed existe. El link YA NO navega al .ics
  // (responsable del producto, 2026-07-17: descargar el archivo era el comportamiento incorrecto —
  // un feed se SUSCRIBE): abre un popup con la dirección del feed e
  // instrucciones por app de calendario — Google Calendar por defecto,
  // Apple Calendar, Outlook y "otra app" en un <select> (ui-rules: elección
  // única = dropdown, nunca pills). Cada app con botón de un toque donde hay
  // deep link (addbyurl / webcal: / addfromweb) + la dirección copiable como
  // plan B universal.
  var MS_FEED_CSS_ID = "ms-feed-style";
  function injectFeedStyle() {
    if (document.getElementById(MS_FEED_CSS_ID)) return;
    var css =
      // Botón secundario (responsable del producto, 2026-07-18): vive junto a "Sacar turno" en la
      // misma fila, así que necesita chrome propio de botón para no leerse
      // como un link perdido — pero bordeado/panel, nunca accent, para no
      // competir con la acción primaria. ≥44px de alto para el toque.
      // Su aspecto es el botón secundario común de human-rounds.css.
      ".ms-feed-link{display:inline-flex;align-items:center;gap:8px;padding:10px 16px;min-height:44px;" +
        "font-size:var(--fs-body);white-space:nowrap;}" +
      ".ms-feed-link svg{flex-shrink:0;}" +
      ".ms-cal-overlay{position:fixed;inset:0;background:rgba(25,22,17,.45);z-index:220;display:flex;align-items:center;justify-content:center;padding:16px;}" +
      ".ms-cal-pop{position:relative;background:var(--bg);border-radius:14px;max-width:540px;width:100%;max-height:90vh;overflow-y:auto;padding:24px 26px 22px;box-shadow:0 18px 50px rgba(0,0,0,.28);}" +
      ".ms-cal-x{position:absolute;top:8px;right:8px;}" +
      ".ms-cal-h{margin:0 0 6px;font-size:var(--fs-block);font-weight:700;color:var(--text);}" +
      ".ms-cal-lede{margin:0 0 16px;font-size:var(--fs-body);line-height:1.5;color:var(--text-2);}" +
      ".ms-cal-row{display:flex;align-items:center;gap:10px;flex-wrap:wrap;margin:0 0 16px;}" +
      ".ms-cal-lbl{font-size:var(--fs-body);color:var(--text-2);}" +
      ".ms-cal-sel{padding:9px 12px;font:inherit;font-size:var(--fs-body);color:var(--text);background:var(--panel);border:1px solid var(--border-strong);border-radius:10px;cursor:pointer;}" +
      ".ms-cal-btn{display:inline-block;padding:11px 18px;font-size:var(--fs-body);}" +
      ".ms-cal-steps{margin:14px 0 0;padding-left:22px;font-size:var(--fs-body);line-height:1.5;color:var(--text-2);}" +
      ".ms-cal-steps li{margin:0 0 6px;}" +
      ".ms-cal-nota{margin:12px 0 0;font-size:var(--fs-body);line-height:1.5;color:var(--text-3);}" +
      ".ms-cal-urlrow{display:flex;gap:8px;margin-top:16px;}" +
      ".ms-cal-url{flex:1;min-width:0;padding:10px 12px;font:inherit;font-size:var(--fs-body);color:var(--text-2);background:var(--panel);border:1px solid var(--border);border-radius:10px;}" +
      ".ms-cal-copy{padding:10px 14px;font-size:var(--fs-body);white-space:nowrap;}" +
      ".ms-cal-once{margin:14px 0 0;font-size:var(--fs-body);line-height:1.5;color:var(--text-2);}";
    var el = document.createElement("style");
    el.id = MS_FEED_CSS_ID;
    el.textContent = css;
    document.head.appendChild(el);
  }

  // Instrucciones por app. `href(url)` arma el deep link que deja el feed ya
  // cargado; "otro" no tiene deep link universal — sólo copiar y pegar.
  // `copyFirst:true` = la app NO tiene deep link que precargue la dirección,
  // así que el botón la copia al portapapeles antes de abrir la app (queda
  // lista para pegar de una).
  var MS_CAL_APPS = {
    google: {
      // Google DESACTIVÓ el deep link que precargaba el feed (responsable del producto, 2026-07-18:
      // "no pre-fill"): `render?cid=` dejó de funcionar (Google Issue Tracker
      // 442619500, 2025-09) y `addbyurl?cid=<url ics>` ni precarga — tira
      // "No se pudo agregar el calendario. Revisá la URL". No hay forma de
      // precargar la dirección por URL. Entonces: copiamos el feed al
      // portapapeles y abrimos la página "Agregar desde una URL" limpia; la
      // persona sólo pega y confirma.
      nombre: "Google Calendar", // nombre de marca, no se traduce
      btn: T("account.mine.requests.cal_google_btn", null, "Copiar la dirección y abrir Google Calendar"),
      href: function () { return "https://calendar.google.com/calendar/u/0/r/settings/addbyurl"; },
      copyFirst: true,
      pasos: [
        T("account.mine.requests.cal_google_step1", null, "Tocá el botón: copiamos la dirección y se abre Google Calendar en “Agregar desde una URL”."),
        T("account.mine.requests.cal_google_step2", null, "Pegá la dirección (Ctrl+V o ⌘V) en el campo."),
        T("account.mine.requests.cal_google_step3", null, "Confirmá con “Agregar calendario”.")
      ],
      nota: T("account.mine.requests.cal_google_note", null,
        "¿No se pegó sola? Copiala con el botón de acá abajo y pegala en Configuración → Agregar calendario → Desde una URL.")
    },
    apple: {
      nombre: T("account.mine.requests.cal_apple_name", null, "Apple Calendar (iPhone, iPad o Mac)"),
      btn: T("account.mine.requests.cal_apple_btn", null, "Agregar a Apple Calendar"),
      href: function (url) { return url.replace(/^https?:/, "webcal:"); },
      pasos: [
        T("account.mine.requests.cal_apple_step1", null, "Tocá el botón: se abre la app Calendario."),
        T("account.mine.requests.cal_apple_step2", null, "Confirmá con “Suscribirse”.")
      ]
    },
    outlook: {
      nombre: "Outlook", // nombre de marca, no se traduce
      btn: T("account.mine.requests.cal_outlook_btn", null, "Agregar a Outlook"),
      href: function (url) {
        return "https://outlook.live.com/calendar/0/addfromweb?url=" + encodeURIComponent(url) + "&name=" +
          encodeURIComponent(T("account.mine.requests.calendar_name", null, "Mis turnos"));
      },
      pasos: [
        T("account.mine.requests.cal_outlook_step1", null, "Tocá el botón: se abre Outlook con la dirección ya cargada."),
        T("account.mine.requests.cal_outlook_step2", null, "Confirmá con “Importar”.")
      ],
      nota: T("account.mine.requests.cal_outlook_note", null,
        "Si usás Outlook del trabajo, la opción está en Agregar calendario → Suscribirse desde la web: pegá la dirección de acá abajo.")
    },
    otro: {
      nombre: T("account.mine.requests.cal_other_name", null, "Otra app de calendario"),
      pasos: [
        T("account.mine.requests.cal_other_step1", null, "Copiá la dirección de acá abajo."),
        T("account.mine.requests.cal_other_step2", null, "En tu app buscá “Suscribirse a un calendario” o “Agregar calendario por URL”."),
        T("account.mine.requests.cal_other_step3", null, "Pegá la dirección.")
      ]
    }
  };

  // Copia `text` al portapapeles (best-effort, cae a execCommand); devuelve
  // una promesa que resuelve siempre (nunca rechaza) para no romper el flujo.
  function copyToClipboard(text, inputEl) {
    return new Promise(function (resolve) {
      function fallback() {
        try { if (inputEl) { inputEl.select(); document.execCommand("copy"); } } catch (e) {}
        resolve();
      }
      if (navigator.clipboard && navigator.clipboard.writeText) {
        navigator.clipboard.writeText(text).then(resolve, fallback);
      } else {
        fallback();
      }
    });
  }

  // The address is a credential (whoever has it reads the patient's
  // appointments), so the server shows it in full only when it is created or
  // replaced, and the last 4 characters afterwards (alembic 0040). It is asked
  // for when the popup opens, never on render, and kept for this page only.
  var feedAddr = null;
  function loadFeed(regen) {
    var req = regen
      ? fetch("/api/calendar/feed/regenerate", { method: "POST", credentials: "same-origin" })
      : fetch("/api/calendar/feed", { credentials: "same-origin" });
    return req.then(function (r) { return r.ok ? r.json() : null; })
      .then(function (j) {
        if (!j || !(j.url || j.hint)) return null;
        feedAddr = { url: j.url || null, hint: j.hint || "" };
        return feedAddr;
      })
      .catch(function () { return null; });
  }

  function openCalPopup() {
    if (!alive()) return;
    var overlay = document.createElement("div");
    overlay.className = "ms-cal-overlay";
    overlay.innerHTML =
      '<div class="ms-cal-pop" role="dialog" aria-modal="true" aria-labelledby="ms-cal-h">' +
        '<button type="button" class="ms-cal-x hr-x" aria-label="' + T("account.mine.requests.close", null, "Cerrar") + '"></button>' +
        '<h3 class="ms-cal-h" id="ms-cal-h">' + T("account.mine.requests.cal_popup_title", null, "Tus turnos en tu calendario") + '</h3>' +
        '<div id="ms-cal-main"><p class="ms-cal-lede">' +
          esc(T("account.mine.requests.cal_loading", null, "Preparando tu dirección…")) + "</p></div>" +
      "</div>";
    document.body.appendChild(overlay);
    var main = overlay.querySelector("#ms-cal-main");
    function shown() { return alive() && closeOverlays.has(close); }

    function paintAddress(feedUrl) {
      main.innerHTML =
        '<p class="ms-cal-lede">' + T("account.mine.requests.cal_popup_lede", null,
          "Suscribite una sola vez: cada turno confirmado aparece solo en tu calendario, y si cambia se actualiza.") + '</p>' +
        '<div class="ms-cal-row"><label class="ms-cal-lbl" for="ms-cal-sel">' +
          T("account.mine.requests.cal_which", null, "¿Qué calendario usás?") + '</label>' +
        '<select class="ms-cal-sel" id="ms-cal-sel">' +
          '<option value="google">Google Calendar</option>' +
          '<option value="apple">Apple Calendar</option>' +
          '<option value="outlook">Outlook</option>' +
          '<option value="otro">' + T("account.mine.requests.cal_other_option", null, "Otra app") + '</option>' +
        "</select></div>" +
        '<div id="ms-cal-body"></div>' +
        '<div class="ms-cal-urlrow"><input class="ms-cal-url" id="ms-cal-url" type="text" readonly value="' + esc(feedUrl) + '">' +
        '<button type="button" class="ms-cal-copy" id="ms-cal-copy">' + T("account.mine.requests.copy", null, "Copiar") + '</button></div>' +
        '<p class="ms-cal-once">' + esc(T("account.mine.requests.cal_once", null,
          "Agregala a tu calendario ahora: por seguridad, esta dirección no se vuelve a mostrar.")) + "</p>";

      function paint(key) {
        var app = MS_CAL_APPS[key] || MS_CAL_APPS.otro;
        var html = "";
        if (app.href) {
          html += '<a class="ms-cal-btn" href="' + esc(app.href(feedUrl)) + '" target="_blank" rel="noopener">' + esc(app.btn) + "</a>";
        }
        html += '<ol class="ms-cal-steps">' + app.pasos.map(function (p) { return "<li>" + esc(p) + "</li>"; }).join("") + "</ol>";
        if (app.nota) html += '<p class="ms-cal-nota">' + esc(app.nota) + "</p>";
        var body = main.querySelector("#ms-cal-body");
        body.innerHTML = html;
        // Apps sin deep link que precargue (Google): el botón copia el feed al
        // portapapeles en el mismo gesto del click y deja que el link abra la app.
        if (app.copyFirst) {
          var btnEl = body.querySelector(".ms-cal-btn");
          if (btnEl) btnEl.addEventListener("click", function () { copyToClipboard(feedUrl, main.querySelector("#ms-cal-url")); });
        }
      }
      paint("google");
      main.querySelector("#ms-cal-sel").addEventListener("change", function () { paint(this.value); });

      var urlInput = main.querySelector("#ms-cal-url");
      urlInput.addEventListener("focus", function () { this.select(); });
      main.querySelector("#ms-cal-copy").addEventListener("click", function () {
        var btn = this;
        copyToClipboard(feedUrl, urlInput).then(function () {
          if (!alive()) return;
          btn.textContent = T("account.mine.requests.copied", null, "Copiada");
          var timer = setTimeout(function () { timers.delete(timer); if (alive()) btn.textContent = T("account.mine.requests.copy", null, "Copiar"); }, 2000);
          timers.add(timer);
        });
      });
    }

    // The address exists and only its last 4 characters are known: nothing to
    // do if the calendar is already subscribed; a new one replaces it.
    function paintHint(hint, failed) {
      main.innerHTML =
        '<p class="ms-cal-lede">' + esc(T("account.mine.requests.cal_exists", { hint: hint },
          "Ya tenés una dirección de calendario, la que termina en {hint}. Si tus turnos aparecen en tu calendario, no hace falta nada más.")
          .split("{hint}").join(hint)) + "</p>" +
        '<p class="ms-cal-lede">' + esc(T("account.mine.requests.cal_hidden", null,
          "Por seguridad no se vuelve a mostrar. Para agregarlos ahora o en otro calendario, creá una dirección nueva: la anterior deja de actualizarse.")) + "</p>" +
        (failed ? '<p class="ms-cal-lede" role="alert">' + esc(T("account.mine.requests.cal_regen_retry", null,
          "No pudimos crearla ahora. Probá de nuevo en un momento.")) + "</p>" : "") +
        '<button type="button" class="ms-cal-btn" id="ms-cal-regen">' +
          esc(T("account.mine.requests.cal_regenerate", null, "Crear una dirección nueva")) + "</button>";
      var btn = main.querySelector("#ms-cal-regen");
      btn.addEventListener("click", function () {
        btn.disabled = true;
        loadFeed(true).then(function (a) {
          if (!shown()) return;
          if (a && a.url) paintAddress(a.url);
          else paintHint(hint, true);
        });
      });
    }

    function paintState(a) {
      if (!shown()) return;
      if (a && a.url) paintAddress(a.url);
      else if (a && a.hint) paintHint(a.hint, false);
      else main.innerHTML = '<p class="ms-cal-lede" role="alert">' + esc(T("account.mine.requests.cal_load_retry", null,
        "No pudimos traer tu dirección ahora. Cerrá y probá de nuevo en un momento.")) + "</p>";
    }

    function close() {
      if (!closeOverlays.delete(close)) return;
      document.removeEventListener("keydown", onKey);
      overlay.remove();
    }
    function onKey(e) { if (e.key === "Escape") close(); }
    overlay.querySelector(".ms-cal-x").addEventListener("click", close);
    overlay.addEventListener("click", function (e) { if (e.target === overlay) close(); });
    closeOverlays.add(close);
    document.addEventListener("keydown", onKey);

    if (feedAddr && feedAddr.url) paintState(feedAddr);
    else loadFeed(false).then(paintState);
  }

  function renderFeed(elId) {
    var el = document.getElementById(elId);
    if (!el) return;
    injectFeedStyle();
    // Boton outline junto a "Sacar turno" (mockup): suscribe TODOS los
    // turnos de una vez, de ahi el nombre. La dirección se pide recién al
    // abrir el popup: el servidor la muestra entera una sola vez.
    el.innerHTML = '<button type="button" class="req-btn ms-feed-link">' + Cards.ico("calendar-plus-sf-regular.svg", 18) +
      T("account.mine.requests.add_all_to_calendar", null, "Agregar todos al calendario") + "</button>";
    el.querySelector(".ms-feed-link").addEventListener("click", function () { openCalPopup(); });
  }

  var lastItems = null;
  // One line said once above the list after a reload it caused (TASK-55).
  var avisoLista = "";
  // The id of a request the server just cancelled, until a list is drawn: a
  // reload that fails still draws its card as cancelled (round 52 review, R1).
  var canceladoAqui = null;
  // What a cancel is about, in the words both the question and the notice
  // after it say (usability round 8, J110): the service, for whom when it is
  // not the account holder, the professional, and the day and time.
  function turnoQue(it) {
    var e = String(it.estado || "").toLowerCase();
    var turno = e === "aprobada" || e === "aprobado";
    // A request names the time it asked for: two pending kinesiology
    // requests are told apart by it.
    var pedida = it.hold && it.hold.dia && it.hold.hora ? { fecha: it.hold.dia, hora: it.hold.hora }
      : (String(it.turno_pedido || "").length >= 16 ? it.turno_pedido : null);
    var cuando = turnoTexto(turno ? turnoDt(it) : pedida);
    var quien = it.paciente_vinculo != null ? String(it.paciente_nombre || "").trim() : "";
    var medico = String(it.medico_asignado || it.medico_pedido || "").trim();
    var que = nombreServicio(it, T("account.mine.requests.default_name", null, "Solicitud"));
    if (quien) que = T("account.mine.requests.what_for", { que: que, nombre: quien }, "{que} para {nombre}");
    if (medico) que = T("account.mine.requests.what_doctor", { que: que, medico: medico }, "{que}, con {medico}");
    if (cuando) que = T("account.mine.requests.what_when", { que: que, when: cuando }, "{que}: {when}");
    return que;
  }
  function cancelacionTexto(it) {
    var e = String(it.estado || "").toLowerCase();
    var vars = { que: turnoQue(it) };
    var dice = e === "aprobada" || e === "aprobado"
      ? T("account.mine.requests.cancelled_turno_what", vars, "Cancelaste el turno de {que}.")
      : T("account.mine.requests.cancelled_request_what", vars, "Cancelaste la solicitud de {que}.");
    // The earlier-slot notice ends with the turno (the server turns it off on every cancel): one
    // line says so, only when it was on (usability round 53, J4).
    if (it.lista_espera_activo) {
      dice += " " + T("account.mine.requests.cancelled_waitlist_off", null, "Ya no te avisamos si se libera un turno antes.");
    }
    return dice;
  }
  // The notice a cancel caused takes the view and the focus once rendered.
  function mostrarAviso() {
    // A reload that drew no list (an error, the login) drops the notice: it
    // must not surface later, after another action.
    avisoLista = "";
    if (!alive()) return;
    var el = host.querySelector(".mt-aviso");
    if (!el) return;
    if (typeof el.scrollIntoView === "function") el.scrollIntoView({ block: "center" });
    if (typeof el.focus === "function") el.focus({ preventScroll: true });
  }
  function avisoHtml() {
    // «Cambiar día» (service.mjs) left the new day in the session; it is read
    // when the list renders, once the catalog is loaded, and said once.
    var cambiado = "";
    try {
      cambiado = window.sessionStorage.getItem("st_turno_cambiado") || "";
      if (cambiado) window.sessionStorage.removeItem("st_turno_cambiado");
    } catch (e) {}
    var t = avisoLista || (cambiado
      ? T("account.mine.requests.changed", { when: cambiado }, "Listo, tu turno cambió: {when}.") : "");
    avisoLista = "";
    return t ? '<p class="mt-aviso" role="status" tabindex="-1" style="margin:0 0 12px;font-size:var(--fs-body);color:var(--text);">' + esc(t) + "</p>" : "";
  }
  // Fila de titulo del mockup: h1 "Mis turnos" (el de la pestaña) + acciones ("Sacar turno"
  // primero, despues el feed — orden del handoff 2026-07-21). Vive DENTRO de
  // la columna de contenido: la seccion se titula sola, a la derecha del menu.
  function titleRowHtml(sinSacar) {
    // Lista vacía: el único botón lleno es el del cuerpo (instrucción + CTA);
    // el secundario «Sacar turno» de la fila no se repite.
    return '<div class="mt-titlerow"><h1 class="mt-h1">' + T("account.dash.nav_turnos", null, "Mis turnos") + '</h1>' +
      '<div class="mt-titleacts">' + (sinSacar ? "" : '<a class="mt-sacar" href="/">' + Cards.ico("plus-sf-regular.svg", 17) +
      T("account.mine.requests.book_appointment", null, "Sacar turno") + "</a>") +
      '<span id="ms-feed"></span></div></div>';
  }
  function renderList(items) {
    if (!alive()) return;
    lastItems = items;
    canceladoAqui = null;
    // The shell's «Mis turnos» counter follows the list it sits next to: a
    // cancel or a change reloads the list, and the number must agree with it.
    if (typeof options === "object" && options && options.onItems) options.onItems(items || []);
    injectCardsStyle();
    // The account shell paints before its catalogs resolve. Keep the footer
    // below the initial viewport, then swap the reserve and final cards in a
    // single task so patients never see the page jump while it loads.
    host.style.minHeight = "";
    if (!items || !items.length) {
      // Estado vacio = instruccion con su boton (patient-flow-design): que
      // hacer ahora, en las palabras de la persona, y UN boton lleno grande.
      // El directorio completo solo en la pagina standalone (hoy redirigida
      // a /account, se conserva por si vuelve).
      var vacio = '<div class="mt-empty">' +
        '<p class="mt-empty-p">' +
        T("account.mine.requests.empty_text", null, "Todav\u00eda no ten\u00e9s turnos. Para sacar el primero, eleg\u00ed una especialidad y un horario.") + '</p>' +
        '<a class="req-btn req-btn-primary mt-empty-cta" href="/">' +
        T("account.mine.requests.empty_book", null, "Sacar un turno") + '</a></div>';
      host.innerHTML = '<div class="mt-wrap">' + titleRowHtml(true) + avisoHtml() + vacio +
        (host.getAttribute("data-embedded") ? "" : '<div id="ms-dir"></div>') + "</div>";
      if (!host.getAttribute("data-embedded")) mountDirectorio("ms-dir");
      return;
    }
    // Actuales: aprobadas futuras por fecha ascendente, despues las
    // pendientes (orden de llegada) — todas con la MISMA tarjeta rica; la
    // primera aprobada por venir (la mas cercana en el tiempo) dice "Tu
    // proximo turno" en su propio titulo y trae su preparacion abierta.
    // Anteriores: pasadas/resueltas, en tarjetas apagadas.
    // «Hoy» on top (2026-11-10): today's approved visits — the one still to
    // come and the one that already happened this morning — are one group of
    // their own, never mixed into «Anteriores» a few rows down; under the
    // heading the card says just the time, the heading already says the day.
    // Una sola pasada por la lista: el día de cada turno se calcula una vez.
    listaMixta = items.some(function (it) { return it && it.paciente_vinculo != null; }) &&
      items.some(function (it) { return it && it.paciente_vinculo == null && !it.animal_nombre; });
    // The card's own state decides the group: one switch for the heading and the card.
    var hoy = [], futuros = [], pendientes = [], pasados = [];
    var estados = new Map();
    items.forEach(function (it) {
      var st = Card.state(it);
      estados.set(it, st);
      (st === "today" ? hoy : st === "previous" ? pasados : st === "upcoming" ? futuros : pendientes).push(it);
    });
    var porTurno = function (a, b) { return String(turnoDt(a) || "").localeCompare(String(turnoDt(b) || "")); };
    hoy.sort(porTurno);
    futuros.sort(porTurno);
    // Sin confirmar no se mezcla con «Próximos» (revisión 2026-11-15): las
    // pendientes tienen su propio encabezado y UNA sola nota debajo, en vez
    // de repetir el aviso gris en cada tarjeta.
    // The same request asked and cancelled again (same service, person or animal, time and who
    // cancelled) is one card in «Anteriores», not four identical ones (2026-11-28); the list comes
    // newest first, so the latest stays.
    function sinRepetidas(lista) {
      var vistas = {};
      return lista.filter(function (it) {
        var e = String(it.estado || "").toLowerCase();
        // Only a cancelled request with its own time: two «Mañana» requests months apart stay two.
        var hora = it.turno_dt || it.turno_pedido;
        if ((e !== "cancelada" && e !== "cancelado") || !hora) return true;
        var clave = [it.servicio_id, it.centro_slug, it.paciente_dni, it.animal_nombre,
          hora, it.cancelada_por].map(String).join("|");
        if (vistas[clave]) return false;
        vistas[clave] = true;
        return true;
      });
    }
    // A cancelled turno whose day is still ahead is not history (usability round 47, J6): it has
    // its own «Cancelados» group, after what is still to come and before «Anteriores». Only one
    // with a day: a cancelled request that never had one is history (code review of round 47, R3 —
    // the server's turno_pasado is false for it forever). A request cancelled while still pending
    // has no booked day but the time it asked for, `turno_pedido`: it goes by that day (usability
    // round 48, J1), read against today — the server's flag never looks at it.
    var hoyDia = Card.hoyIso();
    function canceladoAdelante(it) {
      var e = String(it.estado || "").toLowerCase();
      if (e !== "cancelada" && e !== "cancelado") return false;
      var dia = Card.diaTurno(it);
      if (dia && typeof it.turno_pasado === "boolean") return !it.turno_pasado;
      dia = dia || Card.diaPedido(it);
      return !!dia && !!hoyDia && dia >= hoyDia;
    }
    var cancelados = sinRepetidas(pasados.filter(canceladoAdelante));
    // The most recent cancellation first (usability round 53, J3: a turno cancelled a minute ago
    // sat under one cancelled days before, the group went by the turno's own day). By the time it
    // was cancelled, `cancelada_en`, compared as the instant it is; a row without it (one read on
    // its own) keeps the server's order — newest request first — after the ones that carry it.
    var canceladaEn = function (it) { var t = Date.parse(it.cancelada_en || ""); return isNaN(t) ? null : t; };
    cancelados.sort(function (a, b) {
      var x = canceladaEn(a), y = canceladaEn(b);
      if (x == null || y == null) return x == null && y == null ? 0 : x == null ? 1 : -1;
      return y - x;
    });
    pasados = sinRepetidas(pasados.filter(function (it) { return !canceladoAdelante(it); }));
    var orden = hoy.concat(futuros, pendientes, cancelados, pasados);
    // «Tu próximo turno» es el primer aprobado que TODAVÍA no pasó — puede
    // ser el de hoy a la tarde, aunque el de hoy a la mañana ya esté apagado.
    var proximo = null;
    orden.forEach(function (it) { if (!proximo && esAprob(it) && !esPasado(it)) proximo = it; });
    // Round 12 (J36): arriving from a booking (?turno=<id>) lands on that
    // turno's card, and only its preparation is open; the rest stay folded.
    var nuevo = turnoDelEnlace(orden);
    var abierto = nuevo || proximo;
    var html = titleRowHtml() + avisoHtml() + '<div class="req-list">';
    function seccion(key, fallback) { return '<h2 class="mt-hist">' + T(key, null, fallback) + "</h2>"; }
    orden.forEach(function (it, i) {
      if (hoy.length && it === hoy[0]) html += seccion("account.mine.requests.today", "Hoy");
      if ((hoy.length || pendientes.length) && futuros.length && it === futuros[0]) html += seccion("account.mine.requests.upcoming", "Próximos");
      if (pendientes.length && it === pendientes[0]) {
        html += seccion("account.mine.requests.awaiting", "Esperan confirmación") +
          '<p class="mt-sec-note">' + T("account.mine.requests.pending_note", null,
            "Te avisamos por acá apenas te confirmemos el día y la hora.") + "</p>";
      }
      if (cancelados.length && it === cancelados[0]) html += seccion("account.mine.requests.cancelled", "Cancelados");
      if (pasados.length && it === pasados[0]) html += seccion("account.mine.requests.previous", "Anteriores");
      html += Card.cardHtml(it, { idx: i, expanded: it === abierto, mixed: listaMixta, state: estados.get(it) });
    });
    html += "</div>";
    host.innerHTML = '<div class="mt-wrap">' + html + "</div>";
    wireCards(host, orden);
    // «Agregar todos al calendario» only when there is an appointment to add
    // (the product owner 26.10): a list of past or rejected requests offers nothing.
    if (orden.some(fechaConcreta)) renderFeed("ms-feed");
    // a notice on top (a cancel just done) keeps the view where it is
    if (nuevo && !renderList.turnoVisto && html.indexOf('class="mt-aviso"') < 0) irAlTurno(nuevo);

    // The booking receipt links to /my-requests?turno=<id> (the redirect keeps
    // it on /account?turno=<id>#turnos). Its card stays the open one on every
    // redraw, but the view moves to it only once, so a later reload (a
    // cancel, a change) keeps the patient where they are.
    function turnoDelEnlace(lista) {
      var search = typeof window !== "undefined" && window.location ? String(window.location.search || "") : "";
      var m = /[?&]turno=(\d+)(?:&|$)/.exec(search);
      if (!m) return null;
      var hallado = null;
      lista.forEach(function (it) { if (!hallado && String(it.id) === m[1] && !esPasado(it)) hallado = it; });
      return hallado;
    }
    function irAlTurno(it) {
      var el = host.querySelector ? host.querySelector("#turno-" + String(it.id)) : null;
      if (!el) return;
      renderList.turnoVisto = true;
      if (typeof el.scrollIntoView === "function") el.scrollIntoView({ block: "start" });
    }
  }

  // Each catalog is fetched once per page: a request whose service was deleted
  // never finds its name, and the list is read again on every chat booking and
  // every menu choice (code review of round 32, finding 8). The list waits for
  // the names at most NOMBRES_ESPERA_MS, then draws, and draws again when they
  // arrive — only if no later read has drawn since (`lecturaN`).
  var catalogoPedido = { servicios: null, centros: null };
  var NOMBRES_ESPERA_MS = 1200;
  var lecturaN = 0;

  function load() {
    if (!alive()) return Promise.resolve();
    var n = ++lecturaN;
    return fetch("/api/requests", { credentials: "same-origin" })
      .then(function (r) {
        if (r.status === 401 || r.status === 403) { renderLogin(); return null; }
        if (!r.ok) throw Object.assign(new Error("Requests lookup failed"), { lectura: true });
        return r.json();
      }, function (e) {
        // the network failed: a READ failure, the kind that keeps the list (R5)
        throw Object.assign(e && typeof e === "object" ? e : new Error(String(e)), { lectura: true });
      })
      .then(function (j) {
        if (!alive()) return;
        if (j == null) return; // ya mostramos el login
        var items = Array.isArray(j) ? j : (j.solicitudes || j.items || []);
        // The names came with the page for the requests it had; a turno
        // booked since (the chat, on this same page) names a service or a
        // centre the page never carried. The card waits for them, so the
        // card inserted live is the card a reload draws — never the id
        // humanized, never a centre without its address (usability round 32, J5).
        var nombres = nombresQueFaltan(items);
        function dibujar() { if (alive() && n === lecturaN) renderList(items); }
        var llegaron = new Promise(function (resolve) {
          var timer = setTimeout(function () { timers.delete(timer); resolve(false); }, NOMBRES_ESPERA_MS);
          timers.add(timer);
          nombres.then(function () { clearTimeout(timer); timers.delete(timer); resolve(true); });
        });
        return llegaron.then(function (a_tiempo) {
          dibujar();
          if (!a_tiempo) nombres.then(dibujar);
        });
      })
      // a read a later one already replaced says nothing, like its success (round 52 review, R3)
      .catch(function (e) { if (n === lecturaN) renderLoadError(e); });
  }

  function nombresQueFaltan(items) {
    var faltan = [];
    if (items.some(function (it) { return it.servicio_id && !svcName[it.servicio_id] && !it.servicio_nombre; })) {
      catalogoPedido.servicios = catalogoPedido.servicios || loadServicios();
      faltan.push(catalogoPedido.servicios);
    }
    if (items.some(function (it) { return it.centro_slug && !centroInfo[it.centro_slug]; })) {
      catalogoPedido.centros = catalogoPedido.centros || loadCentros();
      faltan.push(catalogoPedido.centros);
    }
    return Promise.all(faltan);
  }

  // The list reads itself again when the chat books a turno on this same page
  // and every time «Mis turnos» is chosen from the menu: the card the chat
  // just made is there without a reload (usability round 31, J2).
  function escucharCambios(target, leer) {
    if (!target || typeof target.addEventListener !== "function") return function () {};
    function alCambiar() { leer(); }
    function alElegir(ev) {
      var d = ev && ev.detail;
      if (d && d.tab === "turnos") leer();
    }
    target.addEventListener("stz:turnos-changed", alCambiar);
    target.addEventListener("stz:account-tab", alElegir);
    return function () {
      target.removeEventListener("stz:turnos-changed", alCambiar);
      target.removeEventListener("stz:account-tab", alElegir);
    };
  }

  if (host) {
    closeOverlays.add(escucharCambios(typeof window !== "undefined" ? window : null, load));
    ready.then(function () {
    if (!alive()) return;
    var preloaded = options.requests;
    // Un solo pintado con datos completos (regla "async refresh en UN solo
    // paint", ui-rules) — antes se pintaba dos veces: apenas montaba (con
    // svcName/centroInfo todavía vacíos) y de nuevo cuando loadServicios()/
    // loadCentros() resolvían. Ese segundo host.innerHTML de reemplazo total
    // pisaba cualquier interacción abierta en la tarjeta (el "¿Cancelar el
    // turno? Sí/No" desaparecía a mitad de click, bug real, 2026-08-05 —
    // ver test/e2e/cancel-waitlist.e2e.mjs). El catálogo SÍ aporta datos que
    // el primer pintado no tenía (nombre del servicio, dirección del centro),
    // así que no alcanza con pintar antes: se espera a que ambos catálogos
    // respondan y se pinta una única vez, con un "Cargando…" mientras tanto
    // (mismo patrón que lab-results.js/admin-*.js) — nunca dos pintados
    // completos en sucesión.
    if (host.getAttribute("data-embedded")) {
      host.style.minHeight = "min(760px, calc(100vh - 180px))";
    }
    // The page already carries the names this person's requests need
    // (`options.catalogo`, from the server's bootstrap): with them the list
    // is drawn at once, no catalog fetch. Without them the title and the
    // actions are on screen from the start and only the cards wait (a quiet
    // placeholder, never a «Cargando…» over the whole screen).
    var cat = options.catalogo;
    var catalogReady;
    var catDelServidor = !!(cat && cat.servicios && cat.centros);
    if (catDelServidor) {
      Object.keys(cat.servicios).forEach(function (id) { svcName[id] = cat.servicios[id]; });
      Object.keys(cat.centros).forEach(function (slug) { centroInfo[slug] = cat.centros[slug]; });
      svcNamesReady = true;
      catalogReady = Promise.resolve();
    } else {
      catalogoPedido.servicios = loadServicios();
      catalogoPedido.centros = loadCentros();
      catalogReady = Promise.all([catalogoPedido.servicios, catalogoPedido.centros]);
    }
    // While the list is on its way the card area says so in words: two grey
    // skeleton boxes read as an empty list (usability round 13, J6). Only a
    // list that comes with its names is drawn without the line.
    if (!(Array.isArray(preloaded) && catDelServidor)) {
      injectCardsStyle();
      host.innerHTML = '<div class="mt-wrap">' + titleRowHtml(false) +
        '<div class="req-list" aria-busy="true" role="status"><p class="req-loading">' +
        esc(T("account.mine.requests.loading_list", null, "Cargando tus turnos…")) + "</p></div></div>";
    }
    if (Array.isArray(preloaded)) {
      Promise.all([catalogReady, datesReady, prepReady]).then(function () { renderList(preloaded); })
        .catch(renderLoadError);
    } else {
      Promise.all([catalogReady, datesReady, prepReady]).then(load)
        .catch(renderLoadError);
    }
    }).catch(renderLoadError);
  }
  function dispose() {
    if (disposed) return;
    disposed = true;
    closeOverlays.forEach(function (close) { close(); });
    timers.forEach(clearTimeout); timers.clear();
    if (mounts.get(host) === dispose) mounts.delete(host);
  }
  mounts.set(host, dispose);
  return dispose;
}
