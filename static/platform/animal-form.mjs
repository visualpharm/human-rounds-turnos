/* static/platform/animal-form.mjs — the one form of an animal (Zoonosis), in the booking wizard
   (turnos/service.mjs) and in «Mis animales» (account-animals.mjs).

   Ivan, 2026-11-28: livelier and shorter. The species is two big buttons with a dog and a cat (and
   «Otro»), the sex two buttons, every field as wide as what goes in it, the weight on one line
   «Peso [__] kg». Who does not know the weight says «No sé» and gets the height at the withers with a
   small picture of where it is measured; who does not know that either picks a size, which is saved
   as a height (no new field). No frame around the form. «Raza (si la sabés)»: optional, no hint.

   Built on choice-tiles.mjs (the patient forms' big buttons), passed in by the caller: platform
   modules load each other only through window.SANA_STATIC. No imports, no globals.

   API (prefix p = "wz-an" in the wizard, "an" in the account; ids keep their old names #<p>-nombre…)
     formHtml({prefix, T, Tiles, animal?, especie?, castrado?})  the fields (no button, no frame)
       especie: the service's species — a hidden input, no question.
       castrado: the «Ya está castrado» box's own HTML ("" = none: the castration service).
     wire(host, prefix, {Tiles, Breeds?, onSex?})  «No sé», the size buttons, the breed list
     read(host, prefix)  → the POST body's animal fields, or {error} naming what is missing
     SIZES, injectStyle(doc?)
*/

/* A size turned into a height (cm at the withers): a middle value of each size of the species. */
export var SIZES = {
  perro: { chico: 30, mediano: 45, grande: 60 },
  gato: { chico: 20, mediano: 25, grande: 30 },
  otro: { chico: 20, mediano: 40, grande: 60 }
};

function escHtml(s) {
  return String(s == null ? "" : s).replace(/[&<>"]/g, function (c) {
    return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c];
  });
}
function num(v) { return v == null || v === "" ? "" : String(v).replace(".", ","); }
function icono(especie) { return especie === "gato" ? "cat-sf-regular.svg" : especie === "otro" ? "paw-sf-regular.svg" : "dog-sf-regular.svg"; }

export function formHtml(o) {
  var p = o.prefix, T = o.T, Tiles = o.Tiles, a = o.animal || {};
  var fija = o.especie || "";
  var especie = fija || a.especie || "";
  function lab(id, text) { return '<label class="af-lab" for="' + p + "-" + id + '">' + text + "</label>"; }
  // The visible question names the tiles (aria-labelledby), as in «Mi familia».
  function grupo(text, inner, cls, qid) { return '<div class="af-row' + (cls ? " " + cls : "") + '"><p class="af-lab"' + (qid ? ' id="' + qid + '"' : "") + ">" + text + "</p>" + inner + "</div>"; }
  var sinPeso = a.peso_kg == null && a.altura_cm != null;
  var html =
    (fija ? '<input type="hidden" id="' + p + '-especie" value="' + escHtml(fija) + '">'
      : grupo(T("account.animals.species", null, "¿Qué animal es?"), Tiles.tilesHtml({
          name: p + "-especie", size: "lg", value: a.especie || null, id: p + "-especie-tiles",
          labelledBy: p + "-especie-q",
          options: [
            { value: "perro", label: T("account.animals.species.dog", null, "Perro"), icon: icono("perro") },
            { value: "gato", label: T("account.animals.species.cat", null, "Gato"), icon: icono("gato") },
            { value: "otro", label: T("account.animals.species.other", null, "Otro"), icon: icono("otro") }]
        }), "af-species", p + "-especie-q")) +
    '<div class="af-row">' + lab("nombre", T("account.animals.name", null, "Nombre")) +
      '<input class="af-in af-name" id="' + p + '-nombre" type="text" maxlength="40" autocomplete="off" value="' + escHtml(a.nombre || "") + '"></div>' +
    grupo(T("account.animals.sex", null, "Sexo"), Tiles.tilesHtml({
      name: p + "-sexo", value: a.sexo || null, labelledBy: p + "-sexo-q",
      options: [{ value: "macho", label: T("account.animals.sex.male", null, "Macho") },
        { value: "hembra", label: T("account.animals.sex.female", null, "Hembra") }]
    }), "af-sex", p + "-sexo-q") +
    // The age in years or in months: a puppy or a kitten is «8 meses», never «0,67».
    '<div class="af-row af-inline">' + lab("edad", T("account.animals.age_label", null, "Edad")) +
      '<input class="af-in af-num" id="' + p + '-edad" type="text" inputmode="numeric" maxlength="2" autocomplete="off" value="' +
      escHtml(num(a.edad_meses != null ? a.edad_meses : a.edad_anios)) + '">' +
      '<select class="af-in af-unit" id="' + p + '-edad-unidad" aria-label="' + escHtml(T("account.animals.age_unit", null, "Años o meses")) + '">' +
      '<option value="anios"' + (a.edad_meses == null ? " selected" : "") + ">" + escHtml(T("account.animals.age_years", null, "años")) + "</option>" +
      '<option value="meses"' + (a.edad_meses != null ? " selected" : "") + ">" + escHtml(T("account.animals.age_months", null, "meses")) + "</option></select></div>" +
    '<div class="af-row">' + lab("raza", T("account.animals.breed_optional", null, "Raza (si la sabés)")) +
      '<input class="af-in af-breed" id="' + p + '-raza" type="text" maxlength="60" autocomplete="off" list="' + p + '-razas" value="' +
      escHtml(a.raza || "") + '"><datalist id="' + p + '-razas"></datalist></div>' +
    '<div class="af-row">' + Tiles.unitRowHtml({ id: p + "-peso", label: T("account.animals.weight_short", null, "Peso"),
      unit: T("account.animals.kg", null, "kg"), maxlength: 4, value: num(a.peso_kg),
      unknownLabel: T("account.animals.dont_know", null, "No sé") }) + "</div>" +
    // Without the weight: the height at the withers, with where it is measured; without it, a size.
    '<div class="af-height" id="' + p + '-alto"' + (sinPeso ? "" : " hidden") + ">" +
      '<img class="af-cruz" src="/static/animals/altura-cruz.webp" width="160" height="120" alt="' +
      escHtml(T("account.animals.withers_alt", null, "La altura se mide del piso a la cruz, arriba de los hombros")) + '">' +
      '<div class="af-row">' + Tiles.unitRowHtml({ id: p + "-altura", label: T("account.animals.height_withers", null, "Altura hasta la cruz"),
        unit: T("account.animals.cm", null, "cm"), maxlength: 3, value: num(a.altura_cm),
        unknownLabel: T("account.animals.dont_know", null, "No sé") }) + "</div>" +
      '<div class="af-row af-sizes" id="' + p + '-tamanos" hidden>' + '<p class="af-lab" id="' + p + '-tamano-q">' + T("account.animals.size", null, "¿Qué tamaño tiene?") + "</p>" +
        tamanosHtml(p, T, Tiles, especie) + "</div>" +
    "</div>" +
    (o.castrado || "");
  return '<div class="af-form" id="' + p + '-campos">' + html + "</div>";
}

function tamanosHtml(p, T, Tiles, especie) {
  var ico = icono(especie || "perro");
  return Tiles.tilesHtml({
    name: p + "-tamano", labelledBy: p + "-tamano-q",
    options: [{ value: "chico", label: T("account.animals.size.small", null, "Chico"), icon: ico },
      { value: "mediano", label: T("account.animals.size.medium", null, "Mediano"), icon: ico },
      { value: "grande", label: T("account.animals.size.large", null, "Grande"), icon: ico }]
  });
}

function q(host, sel) { return host.querySelector(sel); }
function especieDe(host, p) {
  var fija = q(host, "#" + p + "-especie");
  if (fija) return fija.value || "";
  var r = q(host, 'input[name="' + p + '-especie"]:checked');
  return r ? r.value : "";
}

export function wire(host, p, deps) {
  deps = deps || {};
  var Tiles = deps.Tiles;
  Tiles.wireUnitRow(host, p + "-peso");
  Tiles.wireUnitRow(host, p + "-altura");
  var alto = q(host, "#" + p + "-alto"), tamanos = q(host, "#" + p + "-tamanos");
  var pesoNo = q(host, "#" + p + "-peso-unknown"), alturaNo = q(host, "#" + p + "-altura-unknown");
  if (alto && alto.hidden === false && pesoNo) { pesoNo.checked = true; q(host, "#" + p + "-peso").disabled = true; }
  if (pesoNo) pesoNo.addEventListener("change", function () {
    alto.hidden = !pesoNo.checked;
    if (pesoNo.checked) { var a = q(host, "#" + p + "-altura"); if (a && !a.disabled && a.focus) a.focus(); }
  });
  if (alturaNo) alturaNo.addEventListener("change", function () { tamanos.hidden = !alturaNo.checked; });
  // The size buttons and the breed list follow the species as it is chosen.
  function porEspecie() {
    var e = especieDe(host, p);
    host.querySelectorAll('input[name="' + p + '-tamano"]+.ct-face .ct-ico').forEach(function (i) {
      var url = "url(/static/icons/" + icono(e || "perro") + ")";
      i.style.webkitMaskImage = url; i.style.maskImage = url;
    });
    var lista = q(host, "#" + p + "-razas");
    if (deps.Breeds && lista) lista.innerHTML = deps.Breeds.breedOptionsHtml(e || "perro", deps.T);
  }
  // The saved breed reads in the visitor's language; what they type goes back to the stored (Spanish) name.
  var razaIn = q(host, "#" + p + "-raza");
  if (razaIn && deps.Breeds && deps.T) {
    razaIn.value = deps.Breeds.breedLabel(razaIn.value, deps.T);
    razaIn.canon = function (text) { return deps.Breeds.breedValue(text, deps.T); };
  }
  porEspecie();
  host.querySelectorAll('input[name="' + p + '-especie"]').forEach(function (r) { r.addEventListener("change", porEspecie); });
  if (deps.onSex) host.querySelectorAll('input[name="' + p + '-sexo"]').forEach(function (r) {
    r.addEventListener("change", function () { deps.onSex(r.value); });
  });
}

/* The animal's fields as the server takes them (POST /api/account/animals), or {error}. */
export function read(host, p, T) {
  function v(id) { var el = q(host, "#" + p + "-" + id); return el && !el.disabled ? String(el.value || "").trim() : ""; }
  function radio(name) { var r = q(host, 'input[name="' + p + "-" + name + '"]:checked'); return r ? r.value : ""; }
  var especie = especieDe(host, p);
  if (!especie) return { error: T("account.animals.error.species", null, "Elegí si es perro, gato u otro animal") };
  var razaEl = q(host, "#" + p + "-raza");
  function razaStored() { return razaEl && razaEl.canon ? razaEl.canon(v("raza")) : v("raza"); }
  var enMeses = v("edad-unidad") === "meses";
  var pesoNo = q(host, "#" + p + "-peso-unknown"), alturaNo = q(host, "#" + p + "-altura-unknown");
  // The height is sent whenever its field holds one (hidden with a known weight, still the saved
  // value), so editing another field of an animal never wipes its height.
  var altura = v("altura");
  if (pesoNo && pesoNo.checked && alturaNo && alturaNo.checked) {
    var t = radio("tamano");
    altura = t ? String((SIZES[especie] || SIZES.perro)[t]) : "";
  }
  return {
    especie: especie, nombre: v("nombre"), raza: razaStored(), sexo: radio("sexo"),
    edad_anios: enMeses ? "" : v("edad"), edad_meses: enMeses ? v("edad") : "",
    peso_kg: pesoNo && pesoNo.checked ? "" : v("peso"), altura_cm: altura
  };
}

export var CSS =
  ".af-form{display:flex;flex-direction:column;gap:18px}" +
  ".af-row{display:flex;flex-direction:column;gap:8px;align-items:flex-start}" +
  ".af-row>.ct-tiles{width:100%}" +
  ".af-species .ct-tiles.ct-lg{grid-template-columns:repeat(3,minmax(0,1fr));max-width:420px}" +
  ".af-sex .ct-tiles{grid-template-columns:repeat(2,minmax(0,140px))}" +
  ".af-inline{flex-direction:row;flex-wrap:wrap;align-items:center;gap:10px 12px}" +
  ".af-lab{margin:0;font-size:var(--fs-body);font-weight:600;line-height:1.3;color:var(--text)}" +
  ".af-in{font:inherit;font-size:var(--fs-block);padding:10px 12px;border:1.5px solid var(--border-strong);border-radius:10px;background:var(--panel);color:var(--text);box-sizing:border-box;max-width:100%}" +
  ".af-name{width:16em}.af-breed{width:15em}.af-num{width:calc(2ch + 26px);text-align:center;padding:10px 8px}.af-unit{width:auto}" +
  ".af-height{display:flex;flex-direction:column;gap:14px}.af-height[hidden],.af-sizes[hidden]{display:none}" +
  ".af-cruz{display:block;width:160px;height:auto;mix-blend-mode:multiply}" +
  ".af-sizes .ct-tiles{grid-template-columns:repeat(3,minmax(0,110px))}" +
  ".af-sizes .ct-tile:nth-child(1) .ct-ico{width:20px;height:20px}" +
  ".af-sizes .ct-tile:nth-child(2) .ct-ico{width:28px;height:28px}" +
  ".af-sizes .ct-tile:nth-child(3) .ct-ico{width:38px;height:38px}" +
  ".af-sizes .ct-face{justify-content:flex-end}";

export function injectStyle(doc) {
  var d = doc || (typeof document !== "undefined" ? document : null);
  if (!d || d.getElementById("af-style")) return;
  var st = d.createElement("style");
  st.id = "af-style";
  st.textContent = CSS;
  (d.head || d.documentElement).appendChild(st);
}
