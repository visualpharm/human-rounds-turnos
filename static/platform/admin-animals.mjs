/* Native controller for /admin/animales — Zoonosis' table of animals (name, species, breed, age, sex,
   neutered, owner, visits) on the panel's one table engine, and the castration questions its admin edits.
   Import is inert. */
const mounts = new WeakMap();

export function mount(host, options) {
  if (!host) throw new Error("Animales host is required");
  if (mounts.has(host)) mounts.get(host)();
  options = options || {};
  var disposed = false, Breeds = null, I18n, Session, Table, Format, Dates, Filters, Title, table = null, rows = [], query = "", questions = [], editable = false;
  var listeners = [], css = null, saving = false;

  function alive() { return !disposed && host.isConnected !== false; }
  function w() { return (typeof window !== "undefined" && window) || globalThis; }
  function d() { return w().document || globalThis.document; }
  function t(key, fallback) { return I18n.t(key, null, fallback); }
  function esc(v) { return String(v == null ? "" : v).replace(/[&<>"']/g, function (c) { return { "&": "&amp;", "<": "&lt;", ">": "&gt;", "\"": "&quot;", "'": "&#39;" }[c]; }); }
  function add(target, event, fn) { target.addEventListener(event, fn); listeners.push([target, event, fn]); }
  function importStatic(name) { var url = w().SANA_STATIC && w().SANA_STATIC[name]; return url ? import(url) : Promise.reject(new Error("Missing Animales dependency: " + name)); }
  function fold(s) { return String(s || "").normalize("NFD").replace(/[̀-ͯ]/g, "").toLowerCase(); }
  function api(url, opts) {
    return fetch(url, Object.assign({ credentials: "same-origin" }, opts || {})).then(function (r) {
      return r.json().then(function (j) { return { r: r, j: j }; }, function () { return { r: r, j: null }; });
    }).then(function (x) {
      if (x.r.status !== 401 && x.r.status !== 403) return x;
      return Session.confirmar(x.r, x.j, alive).then(function () { return x; });
    });
  }

  function breed(v) { return Breeds && Breeds.breedLabel ? Breeds.breedLabel(v, function (key, vars, fb) { return I18n.t(key, vars, fb); }) : v; }
  function species(v) { return v === "perro" ? t("admin.animals.species.dog", "Perro") : v === "gato" ? t("admin.animals.species.cat", "Gato") : t("admin.animals.species.other", "Otro"); }
  function sex(v) { return v === "macho" ? t("admin.animals.sex.male", "Macho") : v === "hembra" ? t("admin.animals.sex.female", "Hembra") : ""; }
  function age(a) {
    if (a.edad_anios == null) return "";
    // Under a year the desk reads the months («8 meses»); an animal saved before months existed
    // keeps «Menos de 1 año».
    if (a.edad_anios < 1 && a.edad_meses != null) {
      return a.edad_meses === 1 ? t("admin.animals.age_month_one", "{n} mes").replace("{n}", 1) : t("admin.animals.age_month_many", "{n} meses").replace("{n}", a.edad_meses);
    }
    if (a.edad_anios < 1) return t("admin.animals.age_under_year", "Menos de 1 año");
    return a.edad_anios === 1 ? t("admin.animals.age_one", "{n} año").replace("{n}", 1) : t("admin.animals.age_many", "{n} años").replace("{n}", a.edad_anios);
  }
  // The visit's day is the panel's short date (platform/dates.mjs): «20 nov», the year only when it
  // is not this one. The owner's DNI comes from the one formatter (platform/format.mjs): «30.000.959».
  function day(iso) { return iso ? Dates.cortaSinDia(iso) : ""; }
  function visitsLabel(n) { return n === 1 ? t("admin.animals.visits_one", "{n} visita").replace("{n}", 1) : t("admin.animals.visits_many", "{n} visitas").replace("{n}", n); }
  function cols() { return [
    // Widths for a phone (390px shows Nombre, Dueño, Visitas): «1 visita · 27 nov» is one line in 140.
    { key: "nombre", label: t("admin.animals.col_name", "Nombre"), min: 96, flex: 1 },
    { key: "especie", label: t("admin.animals.col_species", "Especie"), min: 70, flex: 0 },
    { key: "raza", label: t("admin.animals.col_breed", "Raza"), min: 120, flex: 1 },
    { key: "edad", label: t("admin.animals.col_age", "Edad"), min: 80, flex: 0 },
    { key: "sexo", label: t("admin.animals.col_sex", "Sexo"), min: 70, flex: 0 },
    { key: "castrado", label: t("admin.animals.col_neutered", "Castrado"), min: 80, flex: 0 },
    { key: "dueno", label: t("admin.animals.col_owner", "Dueño"), min: 150, flex: 1.4 },
    { key: "visitas", label: t("admin.animals.col_visits", "Visitas"), min: 140, flex: 0.6 }
  ]; }

  function injectCss() {
    var doc = d();
    css = doc.getElementById("animals-adm-css");
    if (css) return;
    css = doc.createElement("style"); css.id = "animals-adm-css";
    css.textContent = [
      "#sec-animales .an-vis{background:none;border:0;padding:8px 0;min-height:44px;font:inherit;color:var(--link,#1d4ed8);cursor:pointer;text-align:left;white-space:normal}",
      // The name, the owner and the visits are read whole: they wrap inside their column instead of being cut at its edge.
      "#sec-animales .cnt-table td:is(.an-name,.an-owner,.an-visits){white-space:normal;overflow-wrap:anywhere}",
      "#sec-animales .an-vis span{white-space:nowrap}",
      "#sec-animales .an-hist{list-style:none;margin:0 0 8px;padding:0;white-space:normal}",
      "#sec-animales .an-hist li{padding:2px 0}",
      "#sec-animales .an-owner small{display:block;color:var(--hint-ink,#444)}",
      "#sec-animales .an-oc-castrado :is(th,td):nth-child(6){display:none}",
      "#sec-animales .an-oc-sexo :is(th,td):nth-child(5){display:none}",
      "#sec-animales .an-oc-edad :is(th,td):nth-child(4){display:none}",
      "#sec-animales .an-oc-raza :is(th,td):nth-child(3){display:none}",
      "#sec-animales .an-oc-especie :is(th,td):nth-child(2){display:none}",
      "#sec-animales .an-q{border:1px solid var(--line,#d5d5d5);border-radius:10px;padding:16px;margin:0 0 16px;max-width:760px}",
      "#sec-animales .an-q label{display:block;font-weight:650;margin:0 0 6px}",
      // The question and its options are the panel's own fields (.cnt-in, .cnt-textarea): its type, never the
      // browser's monospace textarea.
      "#sec-animales .an-q :is(input[type=text],textarea){display:block;width:100%;margin:0 0 12px}",
      "#sec-animales .an-q textarea{min-height:110px}",
      "#sec-animales .an-who{display:flex;flex-wrap:wrap;gap:6px 22px;margin:0 0 12px}",
      "#sec-animales .an-who label{display:inline-flex;gap:8px;align-items:center;min-height:44px;font-weight:400;margin:0}",
      "#sec-animales .an-actions{display:flex;flex-wrap:wrap;gap:12px;align-items:center}",
      "#sec-animales .btn{min-height:44px}",
      "#sec-animales .an-msg{min-height:1.4em}",
      "#sec-animales .an-msg--error{color:var(--danger,#9b1c1c)}"
    ].join("");
    doc.head.appendChild(css);
  }

  function matches(a) {
    if (!query) return true;
    var hay = fold([a.nombre, a.raza, breed(a.raza), species(a.especie), a.dueno.nombre, a.dueno.dni, a.dueno.contacto].join(" "));
    return query.split(/\s+/).every(function (w2) { return hay.indexOf(w2) >= 0; });
  }
  function rowHtml(a) {
    var visits = a.visitas || [], last = visits[0];
    var hist = visits.map(function (v) {
      // The marked attendance in the panel's one state vocabulary (format.mjs estadoTexto).
      var asis = Format.estadoTexto(v, { estado: false });
      return "<li>" + esc([day(v.fecha), v.servicio || ""].filter(Boolean).join(", ")) + (asis ? ", " + esc(asis) : "") + "</li>";
    }).join("");
    return '<tr><td class="an-name">' + esc(a.nombre) + "</td><td>" + esc(species(a.especie)) + "</td><td>" + esc(breed(a.raza)) + "</td><td>" + esc(age(a)) +
      "</td><td>" + esc(sex(a.sexo)) + "</td><td>" + esc(a.castrado ? t("admin.animals.yes", "Sí") : t("admin.animals.no", "No")) +
      '</td><td class="an-owner">' + esc(Format.nombre(a.dueno.nombre)) + "<small>" + Format.dniHtml(a.dueno.dni) + '</small></td><td class="an-visits">' +
      (visits.length ? '<button type="button" class="an-vis" aria-expanded="false" data-an="' + a.id + '"><span>' + esc(visitsLabel(visits.length)) + "</span>" + (last && day(last.fecha) ? ", <span>" + esc(day(last.fecha)) + "</span>" : "") + '</button><ul class="an-hist" hidden>' + hist + "</ul>" : "") + "</td></tr>";
  }
  function renderTable() {
    if (!alive()) return;
    var box = host.querySelector("#an-table"); if (!box) return;
    var shown = rows.filter(matches);
    if (table && table.dispose) table.dispose();
    table = null;
    if (!shown.length) { box.innerHTML = rows.length ? Filters.noMatchHtml({ title: t("admin.animals.no_match", "Ningún animal coincide.") }) : Filters.emptyStateHtml({ title: t("admin.animals.empty", "Todavía no hay animales cargados.") }); return; }
    box.innerHTML = '<div class="cnt-table-wrap"><table class="cnt-table"><thead><tr>' + Filters.headHtml(cols().map(function (c) { return { label: c.label }; })) + "</tr></thead><tbody>" + shown.map(rowHtml).join("") + "</tbody></table></div>";
    table = Table.crear({ clave: "animales", selector: "#sec-animales table", tablas: function () { return host.querySelectorAll("table"); }, cols: cols, apilado: function () { return false; }, drop: ["castrado", "sexo", "edad", "raza", "especie"], dropClase: function (k) { return "an-oc-" + k; } });
    if (table && table.programarFit) table.programarFit();
  }

  function questionHtml(q, i) {
    var who = function (name, list, key, label) { return '<label><input type="checkbox" data-q="' + i + '" data-k="' + key + '" value="' + name + '"' + (list.indexOf(name) >= 0 ? " checked" : "") + "> " + esc(label) + "</label>"; };
    return '<div class="an-q" data-i="' + i + '"><label for="an-t' + i + '">' + esc(t("admin.animals.q_text", "Pregunta")) + '</label><input type="text" class="cnt-in" id="an-t' + i + '" data-q="' + i + '" data-k="texto" maxlength="140" value="' + esc(q.texto) + '">' +
      '<label for="an-o' + i + '">' + esc(t("admin.animals.q_options", "Opciones, una por línea")) + '</label><textarea class="cnt-in cnt-textarea" id="an-o' + i + '" data-q="' + i + '" data-k="opciones">' + esc((q.opciones || []).join("\n")) + "</textarea>" +
      '<div class="an-who">' + who("perro", q.especies || [], "especies", t("admin.animals.species.dog", "Perro")) + who("gato", q.especies || [], "especies", t("admin.animals.species.cat", "Gato")) +
      who("hembra", q.sexos || [], "sexos", t("admin.animals.sex.female", "Hembra")) + who("macho", q.sexos || [], "sexos", t("admin.animals.sex.male", "Macho")) +
      '<label><input type="checkbox" data-q="' + i + '" data-k="requerida"' + (q.requerida !== false ? " checked" : "") + "> " + esc(t("admin.animals.q_required", "Obligatoria")) + "</label></div>" +
      '<button type="button" class="btn" data-del="' + i + '">' + esc(t("admin.animals.q_remove", "Quitar pregunta")) + "</button></div>";
  }
  function renderQuestions() {
    var box = host.querySelector("#an-questions"); if (!box || !editable) return;
    box.innerHTML = Title.groupHtml({ text: t("admin.animals.q_title", "Preguntas antes de reservar una castración") }) + questions.map(questionHtml).join("") +
      '<div class="an-actions"><button type="button" class="btn" id="an-add">' + esc(t("admin.animals.q_add", "Agregar pregunta")) + '</button><button type="button" class="btn btn-accent" id="an-save">' + esc(t("admin.animals.q_save", "Guardar")) + '</button><span class="an-msg" id="an-msg" role="status"></span></div>';
  }
  function readQuestions() {
    box_each(function (el) {
      var q = questions[+el.getAttribute("data-q")], k = el.getAttribute("data-k"); if (!q) return;
      if (k === "texto") q.texto = el.value.trim();
      else if (k === "opciones") q.opciones = el.value.split("\n").map(function (s) { return s.trim(); }).filter(Boolean);
      else if (k === "requerida") q.requerida = el.checked;
      else if (el.type === "checkbox") { var list = (q[k] || []).filter(function (x) { return x !== el.value; }); if (el.checked) list.push(el.value); q[k] = list; }
    });
  }
  function box_each(fn) { Array.prototype.forEach.call(host.querySelectorAll("#an-questions [data-q]"), fn); }
  function message(text, error) { var el = host.querySelector("#an-msg"); if (el) { el.textContent = text || ""; el.className = "an-msg" + (error ? " an-msg--error" : ""); } }
  function save() {
    if (saving) return;
    readQuestions(); saving = true; message(t("admin.animals.saving", "Guardando…"));
    api("/api/admin/animal-questions", { method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ preguntas: questions }) }).then(function (x) {
      saving = false; if (!alive()) return;
      if (x.r.ok && x.j && x.j.ok) { questions = x.j.preguntas || questions; renderQuestions(); message(t("admin.animals.saved", "Guardado.")); }
      else message(I18n.apiError(x.j, t("admin.animals.generic_error", "No se pudo guardar.")), true);
    }, function () { saving = false; message(t("admin.animals.generic_error", "No se pudo guardar."), true); });
  }

  function onClick(ev) {
    var el = ev.target && ev.target.closest ? ev.target.closest("button") : null; if (!el) return;
    if (el.classList.contains("an-vis")) {
      var list = el.nextElementSibling, open = list && list.hasAttribute("hidden");
      if (list) { if (open) list.removeAttribute("hidden"); else list.setAttribute("hidden", ""); el.setAttribute("aria-expanded", open ? "true" : "false"); }
      if (table && table.programarFit) table.programarFit();
    } else if (el.id === "an-add") {
      readQuestions(); if (questions.length >= 6) return message(t("admin.animals.q_max", "Hasta 6 preguntas."), true);
      questions.push({ texto: "", opciones: [], especies: [], sexos: [], requerida: true }); renderQuestions();
    } else if (el.id === "an-save") save();
    else if (el.hasAttribute("data-del")) { readQuestions(); questions.splice(+el.getAttribute("data-del"), 1); renderQuestions(); }
  }
  function onInput(ev) {
    if (ev.target && ev.target.id === "an-search") { query = fold(ev.target.value).trim(); renderTable(); }
  }

  function render() {
    host.innerHTML = Filters.toolbarHtml({ name: "an-bar", search: { id: "an-search", placeholder: I18n.t("admin.animals.search", null, "Animal o dueño") } })
      + '<div id="an-table"></div><div id="an-questions"></div>';
    renderTable(); renderQuestions();
  }
  function load() {
    return Promise.all([api("/api/admin/animals"), api("/api/admin/animal-questions")]).then(function (res) {
      if (!alive()) return;
      if (!res[0].r.ok) throw new Error((res[0].j && res[0].j.error) || "animals " + res[0].r.status);
      rows = (res[0].j && res[0].j.animales) || [];
      if (res[1].r.ok && res[1].j) { questions = res[1].j.preguntas || []; editable = !!res[1].j.editable; }
      render();
    });
  }

  function dispose() {
    if (disposed) return; disposed = true;
    listeners.forEach(function (x) { x[0].removeEventListener(x[1], x[2]); }); listeners = [];
    if (table && table.dispose) table.dispose();
    host.innerHTML = "";
  }
  mounts.set(host, dispose);
  var dependencies = Promise.all([importStatic("platform/i18n.mjs"), importStatic("platform/admin-session.mjs"), importStatic("platform/admin-table.mjs"), importStatic("platform/format.mjs"), importStatic("platform/dates.mjs"), importStatic("platform/animal-breeds.mjs").catch(function () { return null; }), importStatic("platform/admin-filter-controls.mjs"), importStatic("platform/admin-title.mjs")]);
  dispose.loaded = dependencies.then(function () { return true; }, function () { return false; });
  dispose.ready = dependencies.then(function (mods) {
    if (!alive()) return;
    I18n = mods[0]; Session = mods[1]; Table = mods[2]; Format = mods[3]; Dates = mods[4]; Breeds = mods[5]; Filters = mods[6]; Title = mods[7];
    injectCss(); add(host, "click", onClick); add(host, "input", onInput);
    return load();
  }).catch(function (err) {
    var wasAlive = alive(); dispose();
    if (wasAlive) { if (options.onError) options.onError(err); else host.innerHTML = window.sanaEmptyState({ kind: "error", title: err.message }); }
    throw err;
  });
  return dispose;
}
