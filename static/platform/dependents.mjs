/* static/platform/dependents.mjs — personas menores a cargo, reutilizable en
   /cuenta y en el wizard de turnos. Identidad clínica = DNI + nombre +
   nacimiento + sexo; el vínculo se declara una vez desde la cuenta del adulto.
   Módulo ES canónico (2026-09-05): antes era el IIFE raíz dependents.js con
   global window.SanaDependents; ese archivo se borró y éste es el dueño único.
   Named exports; sin global de navegador, sin gemelo clásico, sin wrapper
   CommonJS. Vive en static/platform/ y se carga por window.SANA_STATIC.

   Named API:
     renderCuenta(host)                       — panel de /account (#deps)
     renderSelector(host, {usuario, onSelect})— selector titular + a cargo
     renderAgregar(host, {heading, lede, onAdded, onCancel})
     renderElegir(host, {aptos, lede, onSelect})
     plan / aptosPorEdad / esPediatrico       — ruteo por edad del wizard

   Top-level await SOLO de platform/i18n.mjs (misma forma que
   account-form.mjs): un consumidor que espera este módulo también espera su
   traducción. La dependencia de account-form.mjs (el control de fecha de
   nacimiento) queda en cambio como promesa NO bloqueante a nivel de módulo:
   el formulario tiene que pintarse y ser cancelable MIENTRAS ese módulo
   sigue en vuelo (test/e2e/account-delayed.e2e.mjs), y su rechazo se
   recupera en pantalla — ver wireForm(). */
  // platform/i18n.mjs and platform/account-form.mjs travel with a content
  // hash (core/static_fingerprint.py, CLIENT_LOADED). A served file cannot
  // know its live URL, so the shell publishes window.SANA_STATIC and
  // importDep() resolves through that map — fail-closed in the browser
  // (reject + console.error, never a hardcoded fallback URL), the same
  // shape as listing.mjs. Node tests import the sibling files by URL.
  // Account form stays a NON-blocking module-level promise: the form must
  // paint and stay cancellable while that module is still in flight.
  function importDep(name, nodeUrl) {
    if (typeof window !== "undefined") {
      var u = (window.SANA_STATIC && window.SANA_STATIC[name]) || null;
      if (!u) {
        if (typeof console !== "undefined" && console.error) {
          console.error("[static] " + name + " is not in window.SANA_STATIC (the shell must emit static_fingerprint.manifest_script())");
        }
        return Promise.reject(new Error("[static] " + name + " is not in window.SANA_STATIC"));
      }
      return import(u);
    }
    return import(nodeUrl);
  }

  // Interface strings go through the catalog. The third argument is the
  // Spanish this call site replaced, so with no catalog loaded — a
  // single-language installation, a Storybook story, a node test — every
  // one of these renders exactly what it rendered before.
  var I18n = await importDep("platform/i18n.mjs", new URL("./i18n.mjs", import.meta.url));
  function T(key, vars, fallback) {
    return I18n ? I18n.t(key, vars, fallback) : (fallback || key);
  }
  // Mismo gate que account-form.mjs (responsable del producto, 2026-09-11): el idioma ACTIVO del
  // visitante — wire value del bootstrap del server, nunca texto renderizado
  // — decide si se le pide DNI a la persona a cargo. En otro idioma el campo
  // no se muestra y el server acuña la clave sintética.
  function sinDniVisitante() {
    var lang = I18n && typeof I18n.activeLang === "function" ? I18n.activeLang() : "es";
    return lang.split("-")[0] !== "es";
  }
  // La clave sintética no se muestra (un número inventado no se le enseña a
  // una persona): meta de DNI vacía para esas filas.
  // `copiable`: el número se copia con un toque (Format.dniHtml); dentro de un
  // botón no, ahí el toque es del botón.
  // The big choice buttons shared by every patient form (who the person is,
  // sex): native radios, so the submit reads `:checked` as before.
  var deps = await Promise.all([
    importDep("platform/choice-tiles.mjs", new URL("./choice-tiles.mjs", import.meta.url)),
    importDep("platform/format.mjs", new URL("./format.mjs", import.meta.url)).catch(function () { return null; })
  ]);
  var Tiles = deps[0], Format = deps[1];
  function dniMeta(p, copiable) {
    if (!p || !p.dni || p.identity_kind === "synthetic") return "";
    if (copiable && Format && Format.dniHtml) return Format.dniHtml(p.dni, "DNI ") || "";
    return "DNI " + esc(fmtDni(p.dni));
  }
  var ROOT = (typeof window !== "undefined") ? window : globalThis;
  var Account = null;
  var accountLoadError = null;
  var accountReady = importDep("platform/account-form.mjs", new URL("./account-form.mjs", import.meta.url)).then(function (m) {
    if (!m || typeof m.parseFlexibleDate !== "function" || typeof m.dobField !== "function") {
      throw new Error("[dependents] Account form does not expose the required date controls");
    }
    Account = m;
    return m;
  }).catch(function (err) {
    // A dependent can never silently degrade to a second date parser. Keep the
    // form recoverable, but make the unavailable native control explicit.
    accountLoadError = err;
    return null;
  });
  var $ = function (s, r) { return (r || document).querySelector(s); };
  function esc(s) { return String(s == null ? "" : s).replace(/[&<>"]/g, function (c) { return {"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}[c]; }); }
  function dni(s) { return String(s || "").replace(/\D/g, ""); }
  function fmtDni(s) { var d=dni(s); return d ? d.replace(/\B(?=(\d{3})+(?!\d))/g, ".") : ""; }
  function age(iso, now) {
    var m = String(iso || "").match(/^(\d{4})-(\d{2})-(\d{2})/); if (!m) return null;
    var n = (now instanceof Date) ? now : new Date(), a = n.getFullYear() - (+m[1]);
    if ((n.getMonth() + 1 < +m[2]) || (n.getMonth() + 1 === +m[2] && n.getDate() < +m[3])) a--;
    return a;
  }
  // Icons8 SF Regular files in static/icons, painted by mask with the
  // text colour (review 2026-11-15: nothing drawn by hand in the account).
  function depIco(file, px, color) {
    return '<span aria-hidden="true" style="display:inline-block;flex:none;vertical-align:middle;width:' + px + 'px;height:' + px + 'px;' +
      'background-color:' + (color || 'currentColor') + ';-webkit-mask:url(/static/icons/' + file + ') center/contain no-repeat;' +
      'mask:url(/static/icons/' + file + ') center/contain no-repeat;"></span>';
  }
  var CAL_ICON = depIco("calendar-sf-regular.svg", 18);
  function inject() {
    Tiles.injectStyle(document);
    if (document.getElementById("dep-style")) return;
    var css =
      ".dep{max-width:560px}.dep h2{font-size:var(--fs-block);font-weight:700;color:var(--text);letter-spacing:-.01em;margin:0 0 4px}.dep-lede{margin:0 0 14px;color:var(--text);font-size:var(--fs-body);line-height:1.5}"+
      // Encabezado del panel "Personas a cargo": glyph mint 44×44 + título/
      // subtítulo/contenido a la derecha (mockup Claude Design 2026-07-16).
      ".dep-head{display:flex;align-items:flex-start;gap:14px}.dep-icon{width:44px;height:44px;border-radius:12px;background:var(--accent-soft);display:flex;align-items:center;justify-content:center;flex-shrink:0}.dep-body{flex:1;min-width:0}"+
      ".dep-list{display:flex;flex-direction:column;gap:9px}.dep-choice{display:flex;width:100%;align-items:center;justify-content:space-between;gap:12px;text-align:left;padding:14px 16px;border:1.5px solid var(--border-strong);border-radius:12px;background:var(--panel);color:var(--text);font:inherit;cursor:pointer}"+
      ".dep-choice:hover{border-color:var(--hover-bd-strong)}.dep-name{display:block;font-size:var(--fs-body);font-weight:680}.dep-meta{display:block;margin-top:2px;color:var(--text-2);font-size:var(--fs-body)}.dep-chevron{color:var(--text-3);font-size:var(--fs-title)}"+
      ".dep-row{display:flex;align-items:baseline;justify-content:space-between;gap:14px;padding:12px 0;border-top:1px solid var(--border)}.dep-row:first-child{border-top:0}.dep-remove{color:var(--accent);font-size:var(--fs-body);text-decoration:none;white-space:nowrap}.dep-acts{display:flex;flex-wrap:wrap;justify-content:flex-end;gap:6px 16px}"+
      ".dep-add{display:inline-flex;align-items:center;gap:9px;margin-top:4px;padding:11px 18px;border:1.5px solid var(--accent);border-radius:10px;background:transparent;color:var(--accent);font:500 var(--fs-body) var(--font);cursor:pointer}.dep-add:hover{background:var(--hover-bg)}.dep-list+.dep-add,.dep-rows+.dep-add{margin-top:14px}.dep-remove:hover{color:var(--accent-hover);}"+
      ".dep-form{margin-top:14px;padding-top:16px}.dep-form h3{font-size:var(--fs-block);margin:0 0 14px}.dep-field{margin-bottom:16px}.dep-field>label{display:block;margin-bottom:6px;color:var(--text);font-size:var(--fs-body);font-weight:600}.dep-in{width:100%;max-width:300px;font:inherit;font-size:var(--fs-body);padding:10px 12px;border:1.5px solid var(--border-strong);border-radius:9px;background:var(--panel);color:var(--text)}.dep-dni{max-width:12ch;font-family:ui-monospace,monospace}.dep-date{max-width:13ch}.dep-field-err{margin-top:6px}.dep-field-err:empty{display:none}"+
      // flex:0 0 auto: en la fila flex el checkbox no debe achicarse si el
      // texto de declaración jurada es largo.
      ".dep-declare{display:flex;align-items:flex-start;gap:10px;margin:16px 0 18px;font-size:var(--fs-body);line-height:1.45;color:var(--text)}.dep-declare input{margin-top:3px;flex:0 0 auto;width:20px;height:20px;accent-color:var(--accent)}.dep-actions{display:flex;gap:14px;align-items:center}.dep-save{font-size:var(--fs-body);padding:12px 18px}.dep-cancel{color:var(--accent);text-decoration:none}.dep-msg{margin-top:10px;font-size:var(--fs-body);color:var(--text-2)}.dep-msg.err{color:var(--danger,#a3352f)}.dep-field-err:empty{display:none}.dep-msg a{color:var(--accent);font-weight:600}.dep-salida{margin:18px 0 0;font-size:var(--fs-body)}"+
      // Nacimiento = input flexible + botón de calendario (mismo control que
      // Datos personales); el botón (.sc-calbtn) y el eco (.sc-echo) los estila
      // account-form.mjs.
      ".dep-dob-wrap{display:flex;gap:7px;align-items:stretch;max-width:300px}.dep-dob-wrap .dep-in{flex:1 1 auto;width:auto;min-width:0;max-width:none}"+
      // 2026-11-28: one column of questions, the label over its field (no
      // 118px label gutter), «¿Quién es?» and sex as big buttons, two short
      // fields side by side where they fit.
      ".dep-form .dep-in{max-width:none}.dep-form .dep-dni{max-width:12ch}.dep-form .dep-dob-wrap{max-width:220px}"+
      ".dep-pair{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:0 14px;max-width:520px}.dep-pair-wide{grid-template-columns:repeat(auto-fit,minmax(200px,1fr))}"+
      ".dep-q{margin-bottom:18px}.dep-q-lab{font-size:var(--fs-body);font-weight:600;color:var(--text);margin-bottom:8px}"+
      ".dep-q .ct-tiles{max-width:520px}.dep-form #dep-sexo-seg{max-width:360px}"+
      "@media(max-width:520px){.dep-choice{padding:14px}.dep-row{align-items:flex-start}"+
      // The panel's picture goes above the title on a phone, so the form
      // keeps the whole width instead of starting 58px in.
      ".dep-head{display:block}.dep-icon{margin-bottom:10px}.dep-save{flex:1;padding:15px 18px;font-size:var(--fs-body)}}";
    var st = document.createElement("style"); st.id = "dep-style"; st.textContent = css; document.head.appendChild(st);
  }
  function api(url, opts) {
    opts = opts || {}; opts.credentials = "same-origin";
    if (opts.body) opts.headers = {"Content-Type":"application/json"};
    return fetch(url, opts).then(function (r) { return r.json().catch(function(){return {};}).then(function(j){return {ok:r.ok,status:r.status,j:j};}); });
  }
  function load() { return api("/api/account/dependents").then(function (r) { return r.ok ? (r.j.dependientes || []) : []; }); }
  // Singular/plural en dos claves separadas (una frase entera cada una, con
  // {n}) — pegarle un sufijo al número no sobrevive la traducción al inglés
  // ("1 years" vs "1 year").
  function edadTexto(a) {
    return a === 1
      ? T("account.mine.dependents.age_one", { n: a }, "{n} año")
      : T("account.mine.dependents.age_other", { n: a }, "{n} años");
  }
  function label(p) { var a = age(p.nacimiento); return [p.nombre, p.apellido].filter(Boolean).join(" ") + (a == null ? "" : ", " + edadTexto(a)); }
  // Etiquetas del vínculo: mismas dos primeras en el <select> del alta y en
  // el meta del selector; "otro" difiere de contexto (opción del formulario
  // vs. resumen de una fila ya cargada), así que tiene una clave cada uno.
  // The relationships a person picks, in the order of the tiles; every one
  // has its icon in VINCULO_ICONS below.
  var VINCULOS = ["hijo", "nieto", "sobrino", "madre", "padre", "abuelo", "pareja", "tutoriado", "otro"];
  function vinculoLabel(v) {
    if (v === "hijo" || v === "hija") return T("account.mine.dependents.rel_child", null, "Hijo/a");
    if (v === "madre") return T("account.mine.dependents.rel_mother", null, "Madre");
    if (v === "padre") return T("account.mine.dependents.rel_father", null, "Padre");
    if (v === "abuelo") return T("account.mine.dependents.rel_grandparent", null, "Abuelo/a");
    // A grandparent books for a grandchild: «Abuelo/a» is the reverse link (usability round 3, J43).
    if (v === "nieto") return T("account.mine.dependents.rel_grandchild", null, "Nieto/a");
    if (v === "sobrino") return T("account.mine.dependents.rel_nephew", null, "Sobrino/a");
    if (v === "pareja") return T("account.mine.dependents.rel_partner", null, "Pareja");
    if (v === "tutoriado" || v === "tutelado" || v === "tutelada") return T("account.mine.dependents.rel_ward", null, "Tutelado/a");
    return T("account.mine.dependents.rel_other_meta", null, "Persona a cargo");
  }
  // The relationship as it is shown next to a saved person: the card of
  // «Personas a cargo», the wizard's pickers and Confirmá (usability round 5,
  // #32: «no aparece que sea mi madre»). «otro» — or no value — says nothing
  // the name does not, so it is empty, never «Otro»/«Persona a cargo»; the
  // same for a value this list does not know (a legacy row): nothing.
  var VINCULOS_CON_NOMBRE = VINCULOS.filter(function (v) { return v !== "otro"; }).concat(["hija", "tutelado", "tutelada"]);
  function vinculoMeta(v) {
    var k = String(v || "").trim().toLowerCase();
    return VINCULOS_CON_NOMBRE.indexOf(k) < 0 ? "" : vinculoLabel(k);
  }
  // Meta line of a dependent in a picker: relationship first, then the DNI.
  function choiceMeta(p) {
    return [esc(vinculoMeta(p && p.vinculo)), dniMeta(p)].filter(Boolean).join(", ");
  }
  // Who the person is, as big buttons with a picture (Ivan, 2026-11-28: a
  // choice is a tap, not a list to open). Same values the <select> sent.
  var VINCULO_ICONS = {
    hijo: "family-sf-regular.svg", nieto: "baby-sf-regular.svg", sobrino: "boy-sf-regular.svg",
    madre: "standing-woman-sf-regular.svg", padre: "standing-man-sf-regular.svg",
    abuelo: "elderly-person-sf-regular.svg", pareja: "couple-sf-regular.svg",
    tutoriado: "girl-sf-regular.svg", otro: "walking-sf-regular.svg"
  };
  function vinculoTiles() {
    return Tiles.tilesHtml({ name: "dep-vinculo", id: "dep-vinculo", labelledBy: "dep-vinculo-lab",
      label: T("account.mine.dependents.who", null, "¿Quién es?"),
      options: VINCULOS.map(function (v) {
        return { value: v, icon: VINCULO_ICONS[v],
          label: v === "otro" ? T("account.mine.dependents.rel_other_short", null, "Otro/a") : vinculoLabel(v) };
      }) });
  }
  function formHtml(edit) {
    function f(l, x, cls) { return '<div class="dep-field' + (cls ? " " + cls : "") + '"><label>'+l+'</label><div>'+x+'</div></div>'; }
    // Each field's own error line, right under it (usability round 6 J85: the
    // reason sat under the button, a screen away on a phone).
    function fieldErr(id) { return '<div class="dep-msg err dep-field-err" id="' + id + '" aria-live="polite"></div>'; }
    var sinDni = sinDniVisitante();
    var sexLabel = sinDni ? T("account.mine.dependents.field_sex_plain", null, "Sexo") : T("account.mine.dependents.field_sex", null, "Sexo según DNI");
    return '<form class="dep-form" id="dep-form" novalidate><h3>' +
      (edit ? T("account.mine.dependents.edit", null, "Corregir datos")
        : T("account.mine.dependents.form_title", null, "Agregar persona a cargo")) + '</h3>'+
      '<div class="dep-q"><div class="dep-q-lab" id="dep-vinculo-lab">' + T("account.mine.dependents.who", null, "¿Quién es?") + '</div>' +
        vinculoTiles() + '<div class="dep-msg err dep-field-err" id="dep-vinculo-err" aria-live="polite"></div></div>' +
      '<div class="dep-pair">' +
        f(T("account.mine.dependents.field_name", null, "Nombre"),'<input class="dep-in" id="dep-nombre" autocomplete="off">')+
        f(T("account.mine.dependents.field_surname", null, "Apellido"),'<input class="dep-in" id="dep-apellido" autocomplete="off">' + fieldErr("dep-name-err"))+
      '</div>' +
      // DNI + Nacimiento: wider minimum so on a phone the date field (with its
      // calendar button) gets the full row and "DD/MM/AAAA" is never clipped.
      '<div class="dep-pair dep-pair-wide">' +
      // No sample number in the box: an elderly parent read it as already filled (J85).
      (sinDni ? "" : f("DNI",'<input class="dep-in dep-dni" id="dep-dni" inputmode="numeric" autocomplete="off">' + fieldErr("dep-dni-err")))+
      // Nacimiento con el MISMO control que Datos personales: texto flexible +
      // calendario año-primero + eco en palabras (Account.dobField). Antes
      // era un input pelado sin feedback ni calendario y "no entraba" (responsable del producto
      // 2026-07-18). Las clases sc-* las estila account-form.mjs (injectStyles).
      f(T("account.mine.dependents.field_birth", null, "Nacimiento"),
        '<div class="dep-dob-wrap">'+
          '<input class="dep-in dep-date" id="dep-nac" inputmode="numeric" autocomplete="bday" placeholder="' +
          T("account.mine.dependents.dob_mask", null, "DD/MM/AAAA") + '">'+
          '<button type="button" class="sc-calbtn" id="dep-calbtn" aria-label="' +
          T("account.mine.dependents.pick_in_calendar", null, "Elegir en el calendario") + '">'+CAL_ICON+'</button>'+
        '</div>'+
        '<div id="dep-cal-host"></div>'+
        '<span class="sc-echo" id="dep-nac-echo"></span>' + fieldErr("dep-nac-err"))+
      '</div>' +
      '<div class="dep-q"><div class="dep-q-lab" id="dep-sexo-lab">' + sexLabel + '</div>' +
        Tiles.tilesHtml({ name: "dep-sexo", id: "dep-sexo-seg", labelledBy: "dep-sexo-lab", label: sexLabel, options: [
          { value: "F", label: T("account.mine.dependents.sex_f", null, "Femenino") },
          { value: "M", label: T("account.mine.dependents.sex_m", null, "Masculino") },
          { value: "X", label: T("account.mine.dependents.sex_x", null, "Otro") }] }) +
        '<div class="dep-msg err dep-field-err" id="dep-sexo-err" aria-live="polite"></div></div>' +
      '<label class="dep-declare"><input type="checkbox" id="dep-ddjj"><span>' +
      T("account.mine.dependents.declaration", null,
        "Declaro que soy responsable o estoy autorizado para pedir atención para esta persona, y que los datos son correctos.") +
      '</span></label>' + fieldErr("dep-ddjj-err") +
      '<div class="dep-actions"><button class="dep-save" type="submit">' +
      (edit ? T("account.mine.dependents.edit_submit", null, "Guardar") : T("account.mine.dependents.submit", null, "Agregar")) +
      '</button><a class="dep-cancel" href="#">' + T("account.mine.dependents.cancel", null, "Cancelar") +
      '</a></div><div class="dep-msg" id="dep-msg" aria-live="polite"></div></form>';
  }
  // «Corregir datos» opens the add form with the person's data in it (usability
  // round 10 J4: «Quitar» was the only thing a wrong DNI could get).
  function prefill(host, p) {
    function put(sel, v) { var el = $(sel, host); if (el && v) el.value = v; }
    if (/^\d{7,8}$/.test(dni(p.dni))) put("#dep-dni", dni(p.dni));
    put("#dep-nombre", p.nombre);
    put("#dep-apellido", p.apellido);
    var m = /^(\d{4})-(\d{2})-(\d{2})/.exec(String(p.nacimiento || ""));
    var nac = $("#dep-nac", host);
    if (m && nac) { nac.value = m[3] + "/" + m[2] + "/" + m[1]; nac.dataset.iso = m[0]; }
    var sx = p.sexo && $('input[name="dep-sexo"][value="' + String(p.sexo).toUpperCase() + '"]', host);
    if (sx) sx.checked = true;
    // The saved link checks its button; an older spelling goes to its button
    // («hija» → Hijo/a, «tutoriado» → Tutelado/a), an unknown one to «Otro/a».
    var v = String(p.vinculo || "").trim().toLowerCase();
    if (v === "hija") v = "hijo";
    if (v === "tutelado" || v === "tutelada") v = "tutoriado";
    var rel = v && ($('input[name="dep-vinculo"][value="' + v + '"]', host) || $('input[name="dep-vinculo"][value="otro"]', host));
    if (rel) rel.checked = true;
  }
  function wireForm(host, onAdded, onCancel, edit) {
    var form = $("#dep-form", host), cancel = $(".dep-cancel", host), msg = $("#dep-msg", host);
    var save = $(".dep-save", host), calBtn = $("#dep-calbtn", host);
    if (edit) prefill(host, edit);
    var active = true, ready = false, accountModule = null, saveController = null;
    // The cancellation route is deliberately available while the native
    // control is loading. A late import must not paint into a replaced form.
    if (save) save.disabled = true;
    if (calBtn) calBtn.disabled = true;
    function ownsForm() { return active && !!form && host.contains(form); }
    function setMessage(text, isError) {
      if (!ownsForm() || !msg) return;
      msg.className = "dep-msg" + (isError ? " err" : "");
      msg.textContent = text;
    }
    function unavailable() {
      if (!ownsForm() || !msg) return;
      if (save) save.disabled = true;
      if (calBtn) calBtn.disabled = true;
      msg.className = "dep-msg err";
      msg.textContent = T("account.mine.dependents.birth_control_unavailable", null,
        "No pudimos cargar el control de fecha. Recargá la página antes de continuar.") + " ";
      var reload = document.createElement("a");
      reload.href = window.location.href;
      reload.textContent = T("account.mine.dependents.reload", null, "Recargar la página");
      msg.appendChild(reload);
    }
    // Mismo control de fecha que Datos personales: eco en palabras + calendario.
    setMessage(T("account.mine.dependents.loading_birth_control", null,
      "Preparando el control de fecha de nacimiento…"), false);
    accountReady.then(function (mod) {
      if (!ownsForm()) return;
      if (!mod) { unavailable(); return; }
      try {
        mod.dobField({ input: $("#dep-nac", host), echo: $("#dep-nac-echo", host),
          calBtn: calBtn, calHost: $("#dep-cal-host", host) });
        // Same help as the adult form: the first name ticks the sex until
        // the person chooses by hand.
        if (mod.wireSexoDelNombre) mod.wireSexoDelNombre(host, "#dep-nombre", "#dep-sexo-seg");
        accountModule = mod;
        ready = true;
        if (save) save.disabled = false;
        if (calBtn) calBtn.disabled = false;
        setMessage("", false);
      } catch (err) {
        accountLoadError = err;
        unavailable();
      }
    });
    var relTiles = $("#dep-vinculo", host);
    if (relTiles) relTiles.addEventListener("change", function () {
      var relErr = $("#dep-vinculo-err", host);
      if (relErr) relErr.textContent = "";
    });
    var sexSeg = $("#dep-sexo-seg", host);
    if (sexSeg) ["change", "stz:sexo-auto"].forEach(function (ev) {
      sexSeg.addEventListener(ev, function () {
        var sexErr = $("#dep-sexo-err", host);
        if (sexErr) sexErr.textContent = "";
      });
    });
    // A corrected field drops its own error line as the person types.
    var errDe = { "dep-dni": "#dep-dni-err", "dep-nombre": "#dep-name-err", "dep-apellido": "#dep-name-err",
      "dep-nac": "#dep-nac-err", "dep-ddjj": "#dep-ddjj-err" };
    ["input", "change"].forEach(function (ev) {
      form.addEventListener(ev, function (e) {
        var id = errDe[e && e.target && e.target.id];
        var x = id && $(id, host);
        if (x) x.textContent = "";
      });
    });
    cancel.addEventListener("click", function(e){
      active=false;
      if (saveController) saveController.abort();
      e.preventDefault();
      onCancel();
    });
    form.addEventListener("submit", function(e){
      e.preventDefault();
      if (!ready || !accountModule) {
        // Do not replace the unavailable state with plain text: it carries the
        // only recoverable action (a real reload link) after a failed import.
        if (accountLoadError) unavailable();
        else setMessage(T("account.mine.dependents.loading_birth_control", null,
          "Preparando el control de fecha de nacimiento…"), true);
        return;
      }
      var nacEl = $("#dep-nac",host);
      // dobField leaves the canonical ISO in dataset.iso. The same native
      // parser owns handwritten input too; no local regex may diverge.
      var iso = (nacEl && nacEl.dataset.iso) || accountModule.parseFlexibleDate(nacEl.value); var sex = $('input[name="dep-sexo"]:checked',host);
      var dniEl = $("#dep-dni",host);
      var body = {nombre:$("#dep-nombre",host).value.trim(),apellido:$("#dep-apellido",host).value.trim(),nacimiento:iso||"",sexo:sex?sex.value:"",vinculo:(function(){var v=$('input[name="dep-vinculo"]:checked',host);return v?v.value:"";})(),declaracion_jurada:$("#dep-ddjj",host).checked};
      // Sin campo de DNI (visitante no hispanohablante) la key no viaja: el
      // server acuña la sintética. Con campo, el DNI se manda como siempre.
      if (dniEl) body.dni = dni(dniEl.value);
      else if (edit) body.dni = dni(edit.dni);
      if (edit && edit.dni) body.dni_anterior = dni(edit.dni);
      // Every field is checked here, in the person's words, before the server
      // answers in its own («sexo inválido (M, F o X)», usability study
      // 2026-11-26, round 2): the first one missing says so and takes focus.
      var sexErr = $("#dep-sexo-err", host), relErr = $("#dep-vinculo-err", host);
      ["#dep-sexo-err", "#dep-vinculo-err", "#dep-dni-err", "#dep-name-err", "#dep-nac-err", "#dep-ddjj-err"].forEach(function (id) {
        var x = $(id, host);
        if (x) x.textContent = "";
      });
      // Said at the field it is about (round 6 J85); the general line only
      // when that field's line is missing.
      function falta(el, errId, text) {
        var at = $(errId, host);
        if (at) { setMessage("", false); at.textContent = text; }
        else setMessage(text, true);
        if (el && el.focus) el.focus();
      }
      // «¿Quién es?» is the form's first question: an empty one is said at
      // the buttons, in the server's own words for the same rule.
      if (!body.vinculo) {
        setMessage("", false);
        var relFirst = $('input[name="dep-vinculo"]', host);
        if (relErr) relErr.textContent = T("account.mine.dependents.err_rel", null, "Elegí quién es esta persona para vos.");
        if (relFirst && relFirst.focus) relFirst.focus();
        return;
      }
      if (dniEl && !/^\d{7,8}$/.test(body.dni)) {
        falta(dniEl, "#dep-dni-err", T("account.mine.dependents.err_dni", null, "Escribí el DNI con 7 u 8 números."));
        return;
      }
      if (!body.nombre || !body.apellido) {
        falta($(body.nombre ? "#dep-apellido" : "#dep-nombre", host), "#dep-name-err",
          T("account.mine.dependents.err_name", null, "Completá el nombre y el apellido."));
        return;
      }
      if (!iso) {
        falta(nacEl, "#dep-nac-err", T("account.mine.dependents.err_birth", null, "Revisá la fecha de nacimiento (DD/MM/AAAA)."));
        return;
      }
      if (!body.sexo) {
        // Said at the field, not under the button a screen away from it.
        setMessage("", false);
        var sexFirst = $('input[name="dep-sexo"]', host);
        if (sexErr) sexErr.textContent = T("account.mine.dependents.err_sex", null, "Elegí el sexo.");
        if (sexFirst && sexFirst.focus) sexFirst.focus();
        return;
      }
      if (!body.declaracion_jurada) {
        falta($("#dep-ddjj", host), "#dep-ddjj-err", T("account.mine.dependents.err_declare", null,
          "Marcá la casilla de que los datos son correctos."));
        return;
      }
      var btn=$(".dep-save",host); btn.disabled=true; setMessage(T("account.mine.dependents.saving", null, "Guardando…"), false);
      saveController = typeof AbortController === "function" ? new AbortController() : null;
      api("/api/account/dependents",{method:"POST",body:JSON.stringify(body),signal:saveController && saveController.signal}).then(function(r){
        // The network can win the cancel race (or an older browser cannot
        // abort it). A detached/cancelled form must never advance its owning
        // wizard after that response arrives.
        if (!ownsForm()) return;
        if(r.ok&&r.j.dependiente){onAdded(r.j.dependiente);return;}
        btn.disabled=false;
        // The server's refusal goes to the field it names, as the form's own checks do (J85).
        var err = String(r.j.error || "");
        var campo = /dni/i.test(err) ? ["#dep-dni-err", dniEl] :
          /nombre|apellido/i.test(err) ? ["#dep-name-err", $("#dep-nombre", host)] :
          /nacimiento/i.test(err) ? ["#dep-nac-err", nacEl] : null;
        var texto = err || T("account.mine.dependents.err_save", null, "No pudimos agregarla. Probá de nuevo.");
        if (campo) falta(campo[1], campo[0], texto);
        else setMessage(texto, true);
      }).catch(function(){
        if (!ownsForm()) return;
        btn.disabled=false;
        setMessage(T("account.mine.dependents.err_network", null, "Error de red. Probá de nuevo."), true);
      });
    });
  }
  /* --- planificación del paciente del wizard (service.js la consume) ---
     El titular sigue siendo el camino directo cuando corresponde por edad.
     Si no corresponde (pediatría, geriatría u otro límite), buscamos personas
     a cargo aptas: 0 -> agregar, 1 -> selección automática, 2+ -> elegir. */
  function esPediatrico(servicio) {
    var e = (servicio && servicio.edad) || {};
    var max = e.max == null ? null : Number(e.max);
    return max != null && !isNaN(max) && max < 18;
  }
  function _apto(dep, servicio, now) {
    var e = (servicio && servicio.edad) || {};
    var a = age(dep && dep.nacimiento, now);
    if (a == null) return true;
    if (e.min != null && a < Number(e.min)) return false;
    if (e.max != null && a > Number(e.max)) return false;
    return true;
  }
  function aptosPorEdad(deps, servicio, now) {
    return (Array.isArray(deps) ? deps : []).filter(function (d) { return _apto(d, servicio, now); });
  }
  // A holder with no birth date (a portal account) cannot be shown to fit a
  // children's service, and nobody can say she does not: she is never the
  // patient by default — the wizard asks «¿Para quién es la atención?», her
  // among the answers (usability round 9 J121, round 26 J3 and its review).
  // Anywhere else an unknown age does not block.
  function titularSinEdad(usuario, servicio, now) {
    return esPediatrico(servicio) && age(usuario && usuario.nacimiento, now) == null;
  }
  // Everyone of this account the service attends, the holder first: the one
  // list behind every «¿Para quién es la atención?». An unknown age stays in
  // it; a known age outside the range does not.
  function pacientesAptos(usuario, deps, servicio, now) {
    return (usuario && _apto(usuario, servicio, now) ? [usuario] : []).concat(aptosPorEdad(deps, servicio, now));
  }
  function plan(deps, servicio, usuario, now) {
    if (titularSinEdad(usuario, servicio, now)) return { paciente: null, paso: "elegir" };
    if (_apto(usuario, servicio, now)) return { paciente: usuario || null, paso: null };
    var aptos = aptosPorEdad(deps, servicio, now);
    if (!aptos.length) return { paciente: null, paso: "agregar" };
    if (aptos.length === 1) return { paciente: aptos[0], paso: null };
    return { paciente: null, paso: "elegir" };
  }

  /* --- pantalla completa "agregar" (alta obligatoria, sin volver atrás salvo
     que opts.onCancel lo permita) --- */
  function renderAgregar(host, opts) {
    inject(); opts = opts || {};
    host.innerHTML = '<section class="dep">' +
      (opts.heading ? "<h2>" + esc(opts.heading) + "</h2>" : "") +
      (opts.lede ? '<p class="dep-lede">' + esc(opts.lede) + "</p>" : "") +
      formHtml() +
      // Nobody of this account can be picked: the form still has a way out,
      // the page of the service it came from.
      (opts.salida ? '<p class="dep-salida"><a class="stz-link" href="' + esc(opts.salida.href) + '">' +
        esc(opts.salida.texto) + "</a></p>" : "") + "</section>";
    wireForm(host,
      function (p) { if (opts.onAdded) opts.onAdded(p); },
      function () { if (opts.onCancel) opts.onCancel(); });
    if (!opts.onCancel) { var c = host.querySelector(".dep-cancel"); if (c) c.style.display = "none"; }
  }

  /* --- pantalla completa "elegir" entre 2+ personas aptas por edad --- */
  function renderElegir(host, opts) {
    inject(); opts = opts || {};
    var aptos = opts.aptos || [];
    function paint(showForm) {
      var choices = aptos.map(function (p, i) {
        var meta = choiceMeta(p);
        return '<button type="button" class="dep-choice" data-i="' + i + '"><span><span class="dep-name">' +
          esc(label(p) || opts.sinNombre || "") + (meta ? '<span class="dep-meta">' + meta + "</span>" : "") +
          "</span></span><span class=\"dep-chevron\">›</span></button>";
      }).join("");
      host.innerHTML = '<section class="dep">' +
        (opts.lede ? '<p class="dep-lede">' + esc(opts.lede) + "</p>" : "") +
        '<div class="dep-list">' + choices + "</div>" +
        '<button type="button" class="dep-add">' +
        T("account.mine.dependents.add_button", null, "Agregar persona a cargo") + '</button>' +
        (showForm ? formHtml() : "") + "</section>";
      host.querySelectorAll(".dep-choice").forEach(function (b) {
        b.addEventListener("click", function () { opts.onSelect(aptos[+b.dataset.i]); });
      });
      var addBtn = host.querySelector(".dep-add");
      if (addBtn) addBtn.addEventListener("click", function () { paint(true); });
      if (showForm) wireForm(host, function (p) { opts.onSelect(p); }, function () { paint(false); });
    }
    paint(false);
  }

  // glyph mint del panel (mismo trazo que el ítem "Personas a cargo" del riel)
  // + el "+" del botón "Agregar…" (mockup Claude Design 2026-07-16).
  var DEP_ICON = depIco("user-group-sf-regular.svg", 24, "var(--accent)");
  var PLUS_ICON = depIco("plus-sf-regular.svg", 17);

  function renderCuenta(host) {
    inject(); load().then(function(items){
      function paint(showForm, edit){
        // Vacío = una línea + el botón, nada más (sin fila "todavía no agregaste
        // a nadie": es un dead-end que sólo agrega ruido). El responsable del producto 2026-07-12.
        var rows=items.map(function(p, i){return '<div class="dep-row"><span><b>'+esc([p.nombre,p.apellido].join(" "))+'</b><span class="dep-meta">'+[esc(vinculoMeta(p.vinculo)), dniMeta(p, true), esc(edadTexto(age(p.nacimiento)))].filter(Boolean).join(", ")+'</span></span><span class="dep-acts">' +
          '<a class="dep-remove dep-edit" href="#" data-i="'+i+'">' + T("account.mine.dependents.edit", null, "Corregir datos") + '</a>' +
          '<a class="dep-remove dep-quitar" href="#" data-dni="'+esc(p.dni)+'">' +
          T("account.mine.dependents.remove", null, "Quitar") + '</a></span></div>';}).join("");
        host.innerHTML='<section class="dep"><div class="dep-head"><span class="dep-icon">'+DEP_ICON+'</span><div class="dep-body">'+
          '<h2>' + T("account.mine.dependents.title", null, "Personas a cargo") + '</h2>'+
          '<p class="dep-lede">' + T("account.mine.dependents.lede", null,
            "Agregalos una vez y después pedís turnos para ellos desde tu cuenta, sin volver a cargar los datos.") + '</p>'+
          (rows?'<div class="dep-rows">'+rows+'</div>':"") +
          (showForm?formHtml(edit):'<button type="button" class="dep-add">'+PLUS_ICON+
            T("account.mine.dependents.add_button", null, "Agregar persona a cargo") + '</button>')+
        '</div></div></section>';
        if(!showForm)$(".dep-add",host).addEventListener("click",function(e){e.preventDefault();paint(true);});
        host.querySelectorAll(".dep-edit").forEach(function(a){a.addEventListener("click",function(e){e.preventDefault();paint(true, items[+a.dataset.i]);var f=$("#dep-form",host);if(f&&f.scrollIntoView)f.scrollIntoView({block:"start"});});});
        host.querySelectorAll(".dep-quitar").forEach(function(a){a.addEventListener("click",function(e){e.preventDefault();if(!ROOT.confirm(T("account.mine.dependents.confirm_remove", null, "¿Quitar esta persona de tu cuenta?")))return;api("/api/account/dependents/delete",{method:"POST",body:JSON.stringify({dni:a.dataset.dni})}).then(function(){items=items.filter(function(x){return x.dni!==a.dataset.dni;});paint(false);});});});
        if(showForm)wireForm(host,function(p){
          if(edit)items=items.filter(function(x){return x.dni!==edit.dni&&x.dni!==p.dni;});
          items.push(p);paint(false);},function(){paint(false);}, edit);
      } paint(false);
    });
  }
  function renderSelector(host, opts) {
    inject(); opts=opts||{}; var u=opts.usuario||{};
    load().then(function(items){
      function paint(showForm){
        // The account holder goes by name, not "Me" — on a shared computer
        // "Me" does not say whose session is open (same rule as the wizard's
        // patient picker, service.js).
        var choices=[u].concat(items).map(function(p,i){var nom=i===0?([p.nombre,p.apellido].filter(Boolean).join(" ")||T("account.mine.dependents.myself", null, "Yo")):label(p);var meta=i===0?dniMeta(p):choiceMeta(p);return '<button type="button" class="dep-choice" data-i="'+i+'"><span><span class="dep-name">'+esc(nom)+(meta?'<span class="dep-meta">'+meta+'</span>':"")+'</span><span class="dep-chevron">›</span></button>';}).join("");
        host.innerHTML='<section class="dep"><p class="dep-lede">' + T("account.mine.dependents.selector_lede", null, "Elegí quién va a recibir la atención.") +
          '</p><div class="dep-list">'+choices+'</div>'+(showForm?formHtml():'<button type="button" class="dep-add">' +
          T("account.mine.dependents.add_button", null, "Agregar persona a cargo") + '</button>')+'</section>';
        host.querySelectorAll(".dep-choice").forEach(function(b){b.addEventListener("click",function(){opts.onSelect([u].concat(items)[+b.dataset.i]);});});
        if(!showForm)$(".dep-add",host).addEventListener("click",function(e){e.preventDefault();paint(true);});
        if(showForm)wireForm(host,function(p){items.push(p);opts.onSelect(p);},function(){paint(false);});
      } paint(false);
    });
  }
  export { renderCuenta, renderSelector, renderAgregar, renderElegir,
    plan, aptosPorEdad, pacientesAptos, titularSinEdad, esPediatrico, vinculoMeta };
