/* account-animals.mjs — «Mis animales» in the patient account (Zoonosis).
   The animals a person books for (castration, vaccine) live on the account, apart from the people in
   their care: GET/POST /api/account/animals, POST /api/account/animals/delete. The booking wizard
   (turnos/service.mjs) lets the person pick or add one while asking for the turn; this tab is where
   they are read, corrected and taken off the list. Same mount/dispose contract as account-labs.mjs. */
const mounts = new WeakMap();
export function mount(host, options) {
  "use strict";
  options = options || {};
  if (!host) return function () {};
  if (mounts.has(host)) mounts.get(host)();
  var disposed = false;
  var I18n = null;
  var i18nReady = (typeof window !== "undefined" && window.SANA_STATIC && window.SANA_STATIC["platform/i18n.mjs"])
    ? import(window.SANA_STATIC["platform/i18n.mjs"]).then(function (m) { I18n = m; return m; })
    : Promise.resolve(null);
  // The friendly date of a turn («Martes 2 de diciembre, 9:00»): the site's one formatter. Without it
  // the turn is still named, without its date.
  var Dates = null;
  var datesReady = (typeof window !== "undefined" && window.SANA_STATIC && window.SANA_STATIC["platform/dates.mjs"])
    ? import(window.SANA_STATIC["platform/dates.mjs"]).then(function (m) { Dates = m; }).catch(function () {})
    : Promise.resolve(null);
  // The animal's form is the one the booking wizard shows (animal-form.mjs on choice-tiles.mjs).
  var Form = null, Tiles = null, Breeds = null;
  function staticImport(name) {
    var S = typeof window !== "undefined" && window.SANA_STATIC;
    return S && S[name] ? import(S[name]) : Promise.reject(new Error(name));
  }
  var formReady = Promise.all([staticImport("platform/animal-form.mjs"), staticImport("platform/choice-tiles.mjs"),
    staticImport("platform/animal-breeds.mjs").catch(function () { return null; })]).then(function (m) {
    Form = m[0]; Tiles = m[1]; Breeds = m[2];
    if (typeof document !== "undefined") { Tiles.injectStyle(document); Form.injectStyle(document); }
  }).catch(function () { /* the list still shows; the form says it could not open */ });
  /* An animal's turn ahead is THE appointment card (appointment-card.mjs), the one «Mis turnos» draws,
     with the center's name and address from /api/centers. Without the module the turn is one line of
     text. */
  var Cards = null, Card = null, Prep = null, centros = {};
  var cardReady = Promise.all([staticImport("platform/appointment-card.mjs"),
    staticImport("platform/prep.mjs").catch(function () { return null; }),
    fetch("/api/centers", { credentials: "same-origin" }).then(function (r) { return r.ok ? r.json() : {}; })
      .then(function (j) { ((j && j.centros) || []).forEach(function (c) { if (c && c.slug) centros[c.slug] = c; }); })
      .catch(function () {})]).then(function (m) {
    Cards = m[0]; Prep = m[1];
    Card = Cards.create({
      T: T, esc: esc,
      dates: function () { return Dates; },
      prep: function () { return Prep; },
      serviceName: function (it, fallback) { return it.servicio_nombre || fallback; },
      center: function (it) {
        var c = centros[it.centro_slug] || {};
        return { name: c.name || "", address: String(c.address || "").trim() };
      },
    });
    // the card's styles, once for both panels of /account
    if (typeof document !== "undefined") Cards.injectCss(document);
  }).catch(function () { Cards = Card = null; /* the turn as one line of text */ });
  function T(key, vars, fallback) {
    if (I18n) return I18n.t(key, vars, fallback);
    var text = fallback || key;
    Object.keys(vars || {}).forEach(function (k) { text = text.split("{" + k + "}").join(String(vars[k])); });
    return text;
  }
  function esc(s) {
    return String(s == null ? "" : s).replace(/[&<>"]/g, function (c) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c];
    });
  }
  function alive() { return !disposed && host.isConnected !== false; }
  function $(sel, root) { return (root || host).querySelector(sel); }

  /* The controls of this screen, styled here: the wizard's own classes are not loaded on /account. Same
     shapes as «Personas a cargo» (dependents.mjs): outlined «add», filled «save», text links, 16px fields. */
  function inject() {
    if (typeof document === "undefined" || document.getElementById("an-style")) return;
    var css =
      ".an-add{display:inline-flex;align-items:center;gap:9px;margin-top:10px;padding:11px 18px;border:1.5px solid var(--accent);border-radius:10px;background:transparent;color:var(--accent);font:500 var(--fs-body) var(--font);cursor:pointer}.an-add:hover{background:var(--hover-bg)}" +
      // The turn still ahead of an animal, under its line: the appointment card (or, without it, a
      // link to «Mis turnos»), then what to bring.
      ".an-turno{margin:14px 0 0;font-size:var(--fs-body);line-height:1.4;color:var(--text)}p.an-turno a{font-weight:500}" +
      ".an-llevar{margin:6px 0 0;font-size:var(--fs-body);line-height:1.4;color:var(--text)}.an-llevar b{font-weight:600}" +
      // under the card's frame, what to bring stands clear of it
      "div.an-turno+.an-llevar{margin-top:12px}" +
      // the animal's card already frames it: no card inside a card
      "div.an-turno .req{background:none;border:0;border-radius:0;box-shadow:none;padding:0}" +
      ".an-actions{display:flex;flex-wrap:wrap;gap:8px 18px;align-items:center;margin-top:12px}" +
      ".an-save{font-size:var(--fs-body);padding:12px 18px}.an-link:disabled{opacity:.6;cursor:default}" +
      ".an-book{display:inline-flex;align-items:center;min-height:44px;box-sizing:border-box;text-decoration:none}.an-book:hover{color:var(--btn-fg,#fff)}" +
      ".an-link{border:0;background:none;padding:10px 0;min-height:44px;color:var(--accent);font:500 var(--fs-body) var(--font);cursor:pointer}.an-link:hover{color:var(--accent-hover)}" +
      // One card per animal, apart from each other and from the list's own card.
      "#an-host>.dcard+.dcard{margin-top:16px}" +
      ".an-check{display:flex;align-items:center;gap:10px;margin:4px 0 0;font:500 var(--fs-body)/1.35 var(--font);color:var(--text)}.an-check input{width:22px;height:22px;flex:none;margin:0}" +
      ".an-check-note{margin:4px 0 0 32px;font-size:var(--fs-body);line-height:1.4;color:var(--text)}";
    var st = document.createElement("style"); st.id = "an-style"; st.textContent = css; document.head.appendChild(st);
  }
  inject();

  var animals = [];
  var editing = null;   // an animal, {} for a new one, null for the list

  /* The wizard's address with this animal chosen: `animal=<id>` replaces any earlier one. */
  function withAnimal(path, id) {
    var q = path.indexOf("?");
    var base = q < 0 ? path : path.slice(0, q);
    var rest = (q < 0 ? "" : path.slice(q + 1)).split("&").filter(function (p) { return p && !/^animal=/.test(p); });
    return base + "?" + rest.concat(["animal=" + encodeURIComponent(id)]).join("&");
  }

  function sexText(code) {
    return code === "macho" ? T("account.animals.sex.male", null, "Macho")
      : code === "hembra" ? T("account.animals.sex.female", null, "Hembra") : "";
  }
  function ageText(n, months) {
    if (months != null) return months <= 1 ? T("animal.age.months_one", { n: 1 }, "{n} mes") : T("animal.age.months_many", { n: months }, "{n} meses");
    if (n == null) return "";
    return n < 1 ? T("animal.age.under_year", null, "menos de 1 año")
      : n === 1 ? T("animal.age.one", null, "1 año") : T("animal.age.many", { n: n }, "{n} años");
  }
  function speciesText(code) {
    return code === "gato" ? T("account.animals.species.cat", null, "Gato")
      : code === "otro" ? T("account.animals.species.other", null, "Otro") : T("account.animals.species.dog", null, "Perro");
  }
  /* «castrada» for a female, «castrado» for the rest (a male, or a sex nobody told us). */
  function neuteredText(a) {
    return a.sexo === "hembra" ? T("account.animals.is_neutered_f", null, "castrada") : T("account.animals.is_neutered", null, "castrado");
  }
  /* The «already neutered» box. A castration the center recorded (it has a date) cannot be unticked here,
     and the form says who ticked it instead of leaving a dead control unexplained. */
  function neuteredBoxText(sexo) {
    return sexo === "hembra" ? T("account.animals.neutered_f", null, "Ya está castrada") : T("account.animals.neutered", null, "Ya está castrado");
  }
  function neuteredCheckHtml(a) {
    var locked = !!(a.castrado && a.castrado_en);
    return '<label class="an-check"><input type="checkbox" id="an-castrado"' +
      (a.castrado ? (locked ? ' checked disabled aria-describedby="an-castrado-note"' : " checked") : "") + '> <span id="an-castrado-text">' +
      neuteredBoxText(a.sexo) + "</span></label>" +
      (locked ? '<p class="an-check-note" id="an-castrado-note">' + T("account.animals.neutered_by_center", null, "Lo marcó el centro") + "</p>" : "");
  }
  function line(a) {
    var size = a.peso_kg != null ? T("account.animals.weight_value", { n: I18n && I18n.formatNumber ? I18n.formatNumber(a.peso_kg, 2) : String(a.peso_kg).replace(".", ",") }, "{n} kg")
      : a.altura_cm != null ? T("account.animals.height_value", { n: a.altura_cm }, "{n} cm de alto") : "";
    return [speciesText(a.especie), Breeds ? Breeds.breedLabel(a.raza, T) : a.raza, sexText(a.sexo), ageText(a.edad_anios, a.edad_meses), size,
      a.castrado ? neuteredText(a) : ""].filter(Boolean).join(", ");
  }

  function formHtml(a) {
    return '<section class="dcard" id="an-form"><h2 class="dcard-h">' +
      (a.id ? T("account.animals.edit", null, "Editar animal") : T("account.animals.add", null, "Agregar un animal")) + "</h2>" +
      (Form ? Form.formHtml({ prefix: "an", T: T, Tiles: Tiles, animal: a, castrado: neuteredCheckHtml(a) })
        : '<p class="account-load-error" role="alert">' + T("account.error.formulario", null, "No se pudo cargar el formulario. Recargá la página.") + "</p>") +
      '<p class="account-load-error" id="an-error" role="alert" aria-live="polite"></p>' +
      // Without the form there is nothing to save: only «Cancelar» back to the list.
      '<div class="an-actions">' + (Form ? '<button type="button" class="an-save" id="an-save">' + T("account.animals.save", null, "Guardar el animal") + "</button>" : "") +
      '<button type="button" class="an-link" id="an-cancel">' + T("service.common.cancel", null, "Cancelar") + "</button></div></section>";
  }
  /* «Mis turnos» with this turn open: where it is changed or cancelled. */
  function manageHref(b) {
    var n = Number(b.id);
    return Number.isSafeInteger(n) && n > 0 ? "/my-requests?turno=" + n : "/account#turnos";
  }
  /* The turns still ahead of an animal: each THE appointment card (who it is for is this card's
     heading, so the card does not say it), its actions «Cómo llegar» and «Cambiar o cancelar» in «Mis
     turnos»; beside it, when the service has a guide for animals, what to bring. Without the card
     module, one whole phrase per case. */
  function turnoTexto(b) {
    var when = b.turno ? (Dates ? (Dates.delServidor(b.turno) || "") : "") : "";
    var vars = { servicio: b.servicio_nombre, when: when };
    return b.estado === "aprobada" && when ? T("account.animals.booking_at", vars, "Turno de {servicio}: {when}")
      : b.estado === "aprobada" ? T("account.animals.booking_ok", vars, "Turno de {servicio} confirmado")
      : when ? T("account.animals.booking_asked_at", vars, "Turno de {servicio} pedido para {when}, falta la confirmación")
      : T("account.animals.booking_asked", vars, "Turno de {servicio} pedido, falta la confirmación");
  }
  function turnosHtml(a) {
    return (a.turnos || []).map(function (b) {
      // The card needs the public row «Mis turnos» reads (`servicio_id` marks it): without it a
      // booking would lose its center and asked-for time, so it stays the one line of text.
      var turno = Card && b.servicio_id
        ? '<div class="an-turno mt-wrap">' + Card.cardHtml(b, { whom: false, standalone: true, manage: manageHref(b) }) + "</div>"
        : '<p class="an-turno"><a href="' + esc(manageHref(b)) + '">' + esc(turnoTexto(b)) + "</a></p>";
      return turno + ((b.llevar || []).length
        ? '<p class="an-llevar">' + esc(T("account.animals.bring", { cosas: b.llevar.join("; ") }, "Qué llevar: {cosas}")) + "</p>" : "");
    }).join("");
  }
  /* The animal's one way to a turn: the service the server says it can still be booked for (its species,
     not neutered for castration, no open booking of its own), the wizard opened with it already chosen. */
  function bookHtml(a) {
    var r = a.reservar;
    if (!r || !r.servicio) return "";
    return '<a class="an-save an-book" href="' + esc(withAnimal("/service/" + encodeURIComponent(r.servicio) + "/book", a.id)) + '">' +
      esc(T("account.animals.book", { servicio: r.servicio_nombre || "" }, "Pedir turno de {servicio}")) + "</a>";
  }
  function listHtml() {
    var cards = animals.map(function (a) {
      return '<section class="dcard" data-animal="' + a.id + '"><h2 class="dcard-h">' + esc(a.nombre) + "</h2>" +
        '<p class="dcard-p">' + esc(line(a)) + "</p>" + turnosHtml(a) +
        '<div class="an-actions">' + bookHtml(a) + '<button type="button" class="an-link" data-edit="' + a.id + '">' + T("account.animals.edit_link", null, "Editar") + "</button>" +
        '<button type="button" class="an-link" data-remove="' + a.id + '">' + T("account.animals.remove", null, "Quitar de mi cuenta") + "</button></div></section>";
    }).join("");
    return '<section class="dcard"><h2 class="dcard-h">' + T("account.animals.title", null, "Mis animales") + "</h2>" +
      (animals.length ? "" : '<p class="dcard-p">' + T("account.animals.empty", null, "Todavía no cargaste ningún animal. Agregalo una vez y lo elegís cuando pedís un turno de Zoonosis.") + "</p>") +
      '<button type="button" class="an-add" id="an-new">' + T("account.animals.add", null, "Agregar un animal") + "</button>" +
      '<p class="account-load-error" id="an-msg" role="alert" aria-live="polite"></p></section>' + cards;
  }

  function paint() {
    if (!alive()) return;
    if (editing && !Form) { formReady.then(function () { if (!alive()) return; if (Form) paint(); else { host.innerHTML = formHtml(editing); $("#an-cancel").addEventListener("click", function () { editing = null; paint(); }); } }); return; }
    host.innerHTML = editing ? formHtml(editing) : listHtml();
    if (editing) {
      // «Ya está castrada» for a female: the box follows the sex as it is chosen.
      var castradoTexto = $("#an-castrado-text");
      Form.wire(host, "an", { Tiles: Tiles, Breeds: Breeds, T: T, onSex: function (s) { if (castradoTexto) castradoTexto.textContent = neuteredBoxText(s); } });
      $("#an-nombre").focus();
      $("#an-cancel").addEventListener("click", function () { editing = null; paint(); });
      $("#an-save").addEventListener("click", save);
      return;
    }
    $("#an-new").addEventListener("click", function () { editing = {}; paint(); });
    host.querySelectorAll("[data-edit]").forEach(function (b) {
      b.addEventListener("click", function () {
        editing = animals.filter(function (a) { return String(a.id) === b.getAttribute("data-edit"); })[0] || null;
        paint();
      });
    });
    host.querySelectorAll("[data-remove]").forEach(function (b) {
      b.addEventListener("click", function () { remove(b.getAttribute("data-remove"), b); });
    });
  }

  function post(url, body) {
    return fetch(url, { method: "POST", credentials: "same-origin", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) })
      .then(function (r) {
        if (r.status === 401 && options.onUnauthorized) options.onUnauthorized();
        return r.json().catch(function () { return {}; }).then(function (j) { return { ok: r.ok, j: j }; });
      });
  }
  function save() {
    var err = $("#an-error"), button = $("#an-save");
    var datos = Form.read(host, "an", T);
    if (datos.error) { err.textContent = datos.error; return; }
    button.disabled = true;
    datos.id = editing.id || null;
    datos.castrado = $("#an-castrado").checked;
    post("/api/account/animals", datos).then(function (res) {
      if (!alive()) return;
      button.disabled = false;
      if (!res.ok || !res.j.animal) { err.textContent = (res.j && res.j.error) || T("service.animal.save_error", null, "No pudimos guardar el animal. Probá de nuevo."); return; }
      var saved = res.j.animal;
      // The save answers with the animal alone: its turns ahead stay as the list had them.
      animals = editing.id ? animals.map(function (a) { return a.id === saved.id ? Object.assign({}, saved, { turnos: a.turnos }) : a; }) : animals.concat([saved]);
      editing = null;
      paint();
    }).catch(function () {
      if (alive()) { button.disabled = false; err.textContent = T("service.submit.network_error", null, "Error de red. Probá de nuevo."); }
    });
  }
  function remove(id, button) {
    button.disabled = true;
    post("/api/account/animals/delete", { id: Number(id) }).then(function (res) {
      if (!alive()) return;
      if (res.ok) { animals = animals.filter(function (a) { return String(a.id) !== String(id); }); paint(); return; }
      button.disabled = false;
      $("#an-msg").textContent = (res.j && res.j.error) || T("account.animals.remove_error", null, "No pudimos quitar el animal. Probá de nuevo.");
    }).catch(function () { button.disabled = false; });
  }

  host.innerHTML = '<p class="dcard-p">' + T("account.animals.loading", null, "Cargando…") + "</p>";
  // the list is asked for at once; it is painted when the strings, the dates and the card are in
  var animalsReq = fetch("/api/account/animals", { credentials: "same-origin" });
  Promise.all([animalsReq, i18nReady.catch(function () {}), datesReady, cardReady]).then(function (m) {
    return m[0];
  }).then(function (r) {
    if (r.status === 401 && options.onUnauthorized) options.onUnauthorized();
    return r.ok ? r.json() : Promise.reject(new Error("animals " + r.status));
  }).then(function (j) {
    animals = (j && j.animales) || [];
    paint();
  }).catch(function () {
    if (alive()) host.innerHTML = '<p class="account-load-error" role="alert">' + T("account.animals.load_error", null, "No pudimos mostrar tus animales ahora. Volvé a intentar en un rato.") + "</p>";
  });

  var dispose = function () { disposed = true; mounts.delete(host); };
  mounts.set(host, dispose);
  return dispose;
}
