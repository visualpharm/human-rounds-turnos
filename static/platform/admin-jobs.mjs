// admin-jobs.mjs — a staff action that ran as a background job (core/admin_jobs.py; the owner, 2026-11-30:
// heavy work never in the web process). Where the server answers {estado: "trabajando", lectura}, the screen
// asks GET /api/admin/trabajos/<lectura> every CADA_MS until the action's own answer, for at most TOPE_MS.
// Any other answer is the action's own, as before.
//
// Módulo ES canónico. Los consumidores importan su namespace.

export var CADA_MS = 2000, TOPE_MS = 300000;

/** GET a JSON answer of the panel for a screen with no api() of its own; throws on an error status. */
export function pedirJson(url) {
  return fetch(url, { credentials: 'same-origin' }).then(function (r) {
    return r.json().catch(function () { return {}; }).then(function (j) {
      if (!r.ok) throw new Error(j.error || String(r.status));
      return j;
    });
  });
}

/** `j`: the action's answer. `pedir(url)`: the screen's own api() — it parses the JSON and throws on an
 *  error status, so the job's own error reaches the screen the way the action's did. Resolves the final
 *  answer; past the ceiling rejects with Error(o.mensaje). o: {cada, tope, mensaje} (tests, the text). */
export function esperarTrabajo(j, pedir, o) {
  if (!(j && j.estado === 'trabajando' && j.lectura)) return Promise.resolve(j);
  o = o || {};
  var cada = o.cada != null ? o.cada : CADA_MS;
  var tope = o.tope != null ? o.tope : TOPE_MS;
  var hasta = Date.now() + tope;
  var hecho = null;
  function vuelta() {
    if (Date.now() >= hasta) return Promise.reject(new Error(o.mensaje || 'tiempo'));
    return new Promise(function (ok) { setTimeout(ok, cada); }).then(function () {
      return pedir('/api/admin/trabajos/' + encodeURIComponent(j.lectura));
    }).then(function (r) {
      if (!(r && r.estado === 'trabajando')) return r;
      // A job that tells its progress (a group move, an invitation per doctor) and moved on keeps the
      // wait alive: the ceiling counts again from each step done.
      if (r.hecho != null && r.hecho !== hecho) { hecho = r.hecho; hasta = Date.now() + tope; }
      return vuelta();
    });
  }
  return vuelta();
}

/** A download a staff job may prepare (the patient-data zip, the door poster's PDF): asks `url` how it comes
 *  (`como=trabajo`) — `{directo: true}`: `url` itself downloads, as before; else the job's id: waits for it
 *  and downloads its file (/api/admin/trabajos/<id>/archivo). `ir(url)`: the navigation. o: {pedir, cada,
 *  tope, mensaje} (tests, the text). Rejects with the job's error; nothing downloads then. */
export function descargar(url, ir, o) {
  o = o || {};
  var pedir = o.pedir || pedirJson;
  ir = ir || function (u) { window.location.assign(u); };
  return pedir(url + (url.indexOf('?') >= 0 ? '&' : '?') + 'como=trabajo').then(function (j) {
    if (j && j.directo) { ir(url); return; }
    return esperarTrabajo(j, pedir, o).then(function () {
      ir('/api/admin/trabajos/' + encodeURIComponent(j.lectura) + '/archivo');
    });
  });
}
