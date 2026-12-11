// «Historial de cambios» (2026-11-25): who changed a patient's name, birth date, sex, phone or email,
// when, and what it was before — with «Restaurar». ONE component for the three places that show it
// (the queue's turno card, the doctor-calendar's turno card and the patient file in «Pacientes»);
// each host gives its own helpers and the two URLs. Closed until asked: the rows are read (and the read
// is logged by the server) only when the desk opens it.
//
// create(ctx) -> { boxHtml, rowsHtml, load, restore, click }
//   ctx.T, ctx.esc, ctx.applyVars, ctx.fechaHora, ctx.errText   the host's own formatters (fechaHora(day, "HH:MM"))
//   ctx.toast(msg), ctx.announce(msg)                            feedback (announce optional)
//   ctx.alive()                                                  false once the screen is gone
//   ctx.fetchJson(url, opts) -> Promise<{res, body}>             optional: the host's session-aware fetch
//   ctx.restored()                                               called after a restore landed
// The host passes `urls = { list: "<url>", restore: function (changeId) { return "<url>"; } }`.

var CAMPOS = {
  nombre: ["admin.queue.hist.campo.nombre", "Nombre"], apellido: ["admin.queue.hist.campo.apellido", "Apellido"],
  nacimiento: ["admin.queue.hist.campo.nacimiento", "Fecha de nacimiento"], sexo: ["admin.queue.hist.campo.sexo", "Sexo"],
  contacto: ["admin.queue.hist.campo.contacto", "Teléfono"], email: ["admin.queue.hist.campo.email", "Email"]
};

// The wire carries the instant in the installation's own zone (`2026-11-25T14:03:00-03:00`): the day
// and the clock are read from the text as written, never through the browser's zone. One formatter.
export function whenParts(at) {
  var m = /^(\d{4}-\d{2}-\d{2})[T ](\d{2}:\d{2})/.exec(String(at || ""));
  return m ? [m[1], m[2]] : null;
}

export function create(ctx) {
  var T = ctx.T, esc = ctx.esc;
  function alive() { return !ctx.alive || ctx.alive(); }
  function fetchJson(url, opts) {
    if (ctx.fetchJson) return ctx.fetchJson(url, opts);
    return fetch(url, opts).then(function (res) {
      return res.json().catch(function () { return {}; }).then(function (j) { return { res: res, body: j }; });
    });
  }
  function aviso(msg, rol) { return '<p class="solmod-cancel-q" role="' + rol + '">' + esc(msg) + "</p>"; }

  // The closed box: one button.
  function boxHtml() {
    return '<div class="solmod-hist" data-hist-box><button type="button" class="solmod-link" data-hist>'
      + esc(T("admin.queue.hist.boton", null, "Historial")) + "</button></div>";
  }

  function rowsHtml(items) {
    if (!items.length) return aviso(T("admin.queue.hist.vacio", null, "Nadie cambió los datos de este paciente."), "status");
    var restaurados = {}, ultimaPalabra = {}, vistos = {};
    items.forEach(function (c) {
      if (c.restores_id != null) restaurados[c.restores_id] = true;
      // Newest first: the first row of a (copy, field) is the latest word on it, the only one the
      // server lets be undone; a row of the same field above it is a later edit or a restore.
      var clave = c.target + "|" + (c.request_id == null ? "" : c.request_id) + "|" + c.field;
      if (!vistos[clave]) { vistos[clave] = true; ultimaPalabra[c.id] = true; }
    });
    return '<ul class="solmod-hist-list">' + items.map(function (c) {
      var def = CAMPOS[c.field] || ["", c.field];
      var campo = def[0] ? T(def[0], null, def[1]) : def[1];
      var quien = c.operator || T("admin.queue.hist.alguien", null, "Alguien");
      var vars = { quien: quien, campo: campo, antes: c.old || "—", despues: c.new || "—" };
      var txt = ctx.applyVars(T("admin.queue.hist.fila", vars, "{quien} cambió {campo}: “{antes}” → “{despues}”"), vars);
      var restaurable = c.restores_id == null && c.old && !restaurados[c.id] && ultimaPalabra[c.id];
      var w = whenParts(c.at);
      var cuando = w ? ctx.fechaHora(w[0], w[1]) : String(c.at || "");
      return '<li><span class="solmod-hist-when">' + esc(cuando) + '</span> <span class="solmod-hist-what">' + esc(txt) + "</span>"
        + (restaurable ? ' <button type="button" class="btn btn-quiet" data-hist-restore="' + esc(String(c.id)) + '">'
          + esc(T("admin.queue.hist.restaurar", null, "Restaurar")) + "</button>" : "") + "</li>";
    }).join("") + "</ul>";
  }

  function load(box, urls) {
    if (!alive()) return;
    box.innerHTML = aviso(T("admin.queue.hist.cargando", null, "Buscando los cambios…"), "status");
    fetchJson(urls.list, { credentials: "same-origin" }).then(function (r) {
      if (!alive() || !box.isConnected) return;
      if (!r.res.ok) { box.innerHTML = aviso(ctx.errText(r.body, T("admin.queue.hist.error", null, "No se pudo leer el historial.")), "alert"); return; }
      box.innerHTML = rowsHtml(r.body.items || []);
    }).catch(function (e) {
      if (!alive() || !box.isConnected || (e && e.message === "redirect")) return;
      box.innerHTML = aviso(T("admin.queue.hist.error", null, "No se pudo leer el historial."), "alert");
    });
  }

  function restore(box, changeId, urls) {
    if (!alive()) return;
    var botones = box.querySelectorAll("button");
    botones.forEach(function (b) { b.disabled = true; });
    fetchJson(urls.restore(changeId), {
      method: "POST", credentials: "same-origin", headers: { "Content-Type": "application/json" }, body: "{}"
    }).then(function (r) {
      if (!alive()) return;
      if (!r.res.ok) {
        var msg = ctx.errText(r.body, T("admin.queue.hist.error_restaurar", null, "No se pudo restaurar el dato."));
        ctx.toast(msg); if (ctx.announce) ctx.announce(msg);
        botones.forEach(function (b) { b.disabled = false; });
        return;
      }
      var hecho = T("admin.queue.hist.restaurado", null, "Dato restaurado");
      ctx.toast(hecho); if (ctx.announce) ctx.announce(hecho);
      // A host that repaints the whole screen itself answers `true`: its repaint reloads the list.
      var repinta = ctx.restored ? ctx.restored() : false;
      if (repinta !== true && box.isConnected) load(box, urls);
    }).catch(function (e) {
      if (!alive() || (e && e.message === "redirect")) return;
      ctx.toast(T("admin.queue.attendance.save_error_network", null, "No se pudo guardar. Revisá tu conexión."));
      botones.forEach(function (b) { b.disabled = false; });
    });
  }

  // One click handler for the host: true when the click was the history's (so the host stops there).
  function click(e, urls) {
    var box = e.target.closest && e.target.closest("[data-hist-box]");
    if (!box) return false;
    var rb = e.target.closest("[data-hist-restore]");
    if (rb) restore(box, rb.getAttribute("data-hist-restore"), urls);
    else if (e.target.closest("[data-hist]")) load(box, urls);
    return true;
  }

  return { boxHtml: boxHtml, rowsHtml: rowsHtml, load: load, restore: restore, click: click };
}
