/* prep.mjs — canonical browser preparation model: which sections a
   preparation has and what they are called.

   Espejo exacto de prep_modelo.py (mismos títulos, mismo orden, mismas
   reglas). Lo consumen service.js (wizard), upload-order.js y my-requests.js:
   antes cada uno tenía su propia versión y ninguna sabía de las secciones
   nuevas. Este módulo no dibuja nada — devuelve el MODELO y cada superficie
   pone sus clases, que son distintas a propósito (wz-prep-* en el wizard,
   ms-prep-* en Mis solicitudes, prep-* en las páginas).

   test/prep-modelo.test.mjs imports this file and runs the Python twin against
   the same inputs: if one changes, the other must change too. */

  var I18n = await (
      (typeof window !== "undefined" && window.SANA_STATIC && window.SANA_STATIC["platform/i18n.mjs"])
        ? import(window.SANA_STATIC["platform/i18n.mjs"])
        : import(new URL("./i18n.mjs", import.meta.url))
    );
    function T(key, vars, fallback) {
    return I18n ? I18n.t(key, vars, fallback) : (fallback || key);
  }
    // Number agreement through i18n.mjs tn() — «1 libre», never «1 libres».
    function Tn(key, n, vars, one, other) {
      if (I18n && I18n.tn) return I18n.tn(key, n, vars, one, other);
      var single = Number(n) === 1 && typeof one === "string", all = Object.assign({ n: n }, vars), text = T(single ? key + "_one" : key, null, single ? one : other);
      return Object.keys(all).reduce(function (s, k) { return s.split("{" + k + "}").join(String(all[k])); }, text);
    }

  // Las claves ("antes", "traer"...) son el contrato con prep_model.py y con
  // el JSON del paquete — quedan iguales. Los TÍTULOS son idioma de interfaz,
  // así que pasan por T(): el mirror de Python (prep_model.py) no traduce
  // (test/prep-modelo.test.mjs lo corre sin ventana ni SanaI18n, así que T()
  // devuelve el mismo castellano de siempre y la paridad no se rompe).
  var SECCIONES = [
    ["antes", T("upload.prep.section.antes", null, "Antes de venir"), "normal"],
    ["traer", T("upload.prep.section.traer", null, "Qué llevar"), "normal"],
    ["avisar", T("upload.prep.section.avisar", null, "Avisá al llegar si"), "aviso"],
    ["no_hace_falta", T("upload.prep.section.no_hace_falta", null, "No hace falta"), "no"],
    ["despues", T("upload.prep.section.despues", null, "Después"), "normal"]
  ];

  var SIN_NADA = T("upload.prep.sin_nada", null, "No necesita preparación especial.");

  function norm(s) {
    return String(s == null ? "" : s).normalize("NFD")
      .replace(/[̀-ͯ]/g, "").toLowerCase().split(/\s+/).join(" ").trim();
  }

  function lista(e, clave) {
    var v = e && e[clave];
    if (!Array.isArray(v)) return [];
    return v.map(function (x) { return String(x == null ? "" : x); })
            .filter(function (x) { return x.trim(); });
  }

  /* `antes` se llamó `preparacion` hasta 2026-07-29 y ese nombre sigue vivo
     dentro del ai_json de las solicitudes viejas. */
  function antes(e) {
    var a = lista(e, "antes");
    return a.length ? a : lista(e, "preparacion");
  }

  function resumen(e) {
    return String((e && e.resumen) || "").trim();
  }

  // "Water" as a whole word in the ten languages: the same pattern, letter for
  // letter, as prep_model.WATER_RE (no lookbehind: older Safari).
  var WATER_RE = /(?:^|[^a-z\u0400-\u04ff])(?:(?:agua|water|eau|acqua|wasser)[sx]?(?![a-z])|\u0432\u043e\u0434)|\u6c34(?!\u66dc)/;

  /* El ayuno se anuncia sólo cuando ES un requisito: si no hace falta, el dato
     ya viaja como ítem de `no_hace_falta`. La nota se conserva siempre. */
  function ayuno(e) {
    var ay = (e && e.ayuno) || {};
    var nota = String(ay.nota || "").trim();
    if (!ay.required) return { hay: false, texto: "", nota: nota };
    var texto = ay.horas
      ? Tn("upload.ayuno.hours", ay.horas, { horas: ay.horas }, "Ayuno de {horas} hora.", "Ayuno de {horas} horas.")
      : T("upload.ayuno.fasting", null, "Se hace en ayunas.");
    // The note's own water rule wins too (round 4 J53: «Agua, hasta 2 horas antes»).
    // The note may come in any of the ten languages.
    var hablaDeAgua = function (s) { return WATER_RE.test(norm(s)); };
    var mencionaAgua = hablaDeAgua(nota) || antes(e).some(hablaDeAgua);
    if (!mencionaAgua) {
      if (ay.agua_permitida === true) texto += " " + T("upload.ayuno.water_ok", null, "Podés tomar agua.");
      else if (ay.agua_permitida === false) texto += " " + T("upload.ayuno.water_not", null, "Tampoco tomes agua.");
    }
    return { hay: true, texto: texto, nota: nota };
  }

  // Service modes that attend only with an order (catalog.SERVICE_MODES).
  var ORDER_MODES = ["solicitud_con_orden", "walkin_con_orden"];

  function ordenLinea(e, requerida) {
    var o = e && e.orden;
    if (!o || typeof o !== "object" || Array.isArray(o)) return "";
    return String(o[requerida ? "requerida" : "opcional"] || "").trim();
  }

  /* «Qué llevar» with the guide's order line (its own pack field `orden`
     {opcional, requerida}): required and FIRST on a service that attends only
     with an order, optional and last anywhere else (round 5 J3). */
  function traer(e, ordenRequerida) {
    var items = lista(e, "traer");
    var linea = ordenLinea(e, !!ordenRequerida);
    if (!linea) return items;
    return ordenRequerida ? [linea].concat(items) : items.concat([linea]);
  }

  /* The entry as a service of mode `modo` shows it: `traer` already carries
     the right order line and `orden` is gone. With the service's catalog row
     (`servicio`) the guide is read for THAT service (paraServicio, usability
     round 47); an empty row (a service the catalog does not know) reads
     nothing. `dni`: whether «Qué llevar» gets the owner's DNI here — paraLista
     adds it once for a list of guides. Twin of prep_model.para_modo. */
  function paraModo(e, modo, servicio, dni) {
    if (!e || typeof e !== "object") return e;
    var out = e;
    if (e.orden && typeof e.orden === "object" && !Array.isArray(e.orden)) {
      out = {};
      Object.keys(e).forEach(function (k) { if (k !== "orden") out[k] = e[k]; });
      out.traer = traer(e, ORDER_MODES.indexOf(modo) >= 0);
    }
    return conServicio(servicio) ? paraServicio(out, servicio, dni !== false) : out;
  }

  function conServicio(servicio) {
    return !!servicio && typeof servicio === "object" && !Array.isArray(servicio) && Object.keys(servicio).length > 0;
  }

  /* `paraModo` over the guides of ONE appointment (a multi-study order): «Tu
     DNI» goes once, at the head of the first guide that had a «Qué llevar»,
     never under every study (code review of round 47, R6). `para`: the given
     name of the person the turno is for when that is not the account holder;
     then the line is «DNI de Benjamín y el tuyo» and a guide's DNI-only line
     goes in any wording (usability round 48, J5; its review, R2), a DNI line
     that says more stays under the named one. Twin of prep_model.para_lista. */
  function paraLista(entradas, modo, servicio, para) {
    entradas = Array.isArray(entradas) ? entradas : [];
    var out = entradas.map(function (e) { return paraModo(e, modo, servicio, false); });
    if (!conServicio(servicio)) return out;
    var dni = para ? T("upload.prep.bring_dni_for", { nombre: para }, "DNI de {nombre} y el tuyo")
      : T("upload.prep.bring_dni", null, "Tu DNI");
    var guia = function (e) { return e && typeof e === "object"; };
    if (para) {
      // the guide's DNI-only line goes in any wording or language (code
      // review of round 48, R2); a line that says more stays
      var vocab = dniVocab();
      out = out.map(function (e) {
        if (!guia(e) || !("traer" in e)) return e;
        var items = lista(e, "traer");
        var quedan = items.filter(function (x) { return !soloDni(x, vocab); });
        if (quedan.length === items.length) return e;
        var copia = {};
        Object.keys(e).forEach(function (k) { copia[k] = e[k]; });
        copia.traer = quedan;
        return copia;
      });
      // whose DNI is said once, by the named line itself
      var clave = pliegue(dni);
      if (out.some(function (e) { return guia(e) && lista(e, "traer").some(function (x) { return pliegue(x) === clave; }); })) return out;
    } else if (out.some(function (e) { return guia(e) && tieneDni(lista(e, "traer"), dni); })) return out;
    for (var i = 0; i < out.length; i++) {
      var e = out[i];
      if (e && typeof e === "object" && entradas[i] && typeof entradas[i] === "object" && lista(entradas[i], "traer").length) {
        var copia = {};
        Object.keys(e).forEach(function (k) { copia[k] = e[k]; });
        copia.traer = [dni].concat(lista(e, "traer"));
        out[i] = copia;
        break;
      }
    }
    return out;
  }

  // Every list section of a guide, and the service's own words a line is
  // checked against — the same as prep_model._LIST_KEYS / _SERVICE_TEXT.
  var LIST_KEYS = ["antes", "preparacion", "traer", "avisar", "no_hace_falta", "despues"];
  var SERVICE_TEXT = ["descripcion", "cartel", "nota", "horario_nota"];
  // The species a service is for: the catalog's `especie` values (the same
  // closed set as prep_model.ESPECIES and service.mjs especieDelServicio).
  var ESPECIES = ["perro", "gato"];

  // `s` folded for comparing: compatibility forms unfolded (fullwidth brackets
  // and digits), marks off, lowercase, one space, in every script. The same
  // fold as prep_model._pliegue (code review of round 48, N2).
  function pliegue(s) {
    return String(s == null ? "" : s).normalize("NFKD").replace(/\p{Mn}/gu, "").toLowerCase()
      .split(/\s+/).join(" ").trim();
  }

  // Words of `s` folded, letters and digits of any script (prep_model._palabras).
  function palabras(s) {
    return pliegue(s).split(/[^\p{L}\p{N}]+/u).filter(Boolean);
  }
  var esNumero = function (w) { return /^[0-9]+$/.test(w); };

  // [[words it leans on, number, w1, w2, sentence]] — every «<number> <word>
  // <word>» the service's own text states, read clause by clause (code review
  // of round 48, R1): the words of its own clause (split on «,» and «;») and,
  // across a colon, those of the heading right before it when that heading
  // states no number of its own. Twin of prep_model._tiempos_del_servicio.
  function tiemposDelServicio(servicio) {
    var out = [];
    SERVICE_TEXT.forEach(function (k) {
      String(servicio[k] == null ? "" : servicio[k]).split(/[.!?]+(?:\s|$)/).forEach(function (oracion, nOr) {
        oracion.split(/[,;]/).forEach(function (clausula) {
          var previa = [];
          clausula.split(":").forEach(function (trozo) {
            var ws = palabras(trozo);
            var todo = previa.concat(ws);
            for (var i = Math.max(previa.length, 1); i < todo.length - 2; i++) {
              if (esNumero(todo[i]) && !esNumero(todo[i - 1]) && !esNumero(todo[i + 1])) {
                out.push([todo, todo[i], todo[i + 1], todo[i + 2], k + "\n" + nOr]);
              }
            }
            previa = ws.some(esNumero) ? [] : ws;
          });
        });
      });
    });
    return out;
  }

  // «Llegá» and «llegada»: the same first four letters (and no digit).
  function mismaRaiz(a, b) {
    return a.length >= 4 && b.length >= 4 && a.slice(0, 4) === b.slice(0, 4) && !esNumero(a);
  }

  /* `linea` with the service's number when it is the clause the service's own
     text states with another number («Llegá 10 minutos antes.» under «…
     llegada 30 minutos antes» reads «Llegá 30 minutos antes.», R1); the same
     clause only (R5): the guide's verb has the root of a word of the clause
     the service's number is in, whatever verb says the number («orden de
     llegada: vení 30 minutos antes», usability round 48, J2); a sentence
     that states the clause with another number for the same two words too,
     or with the guide's own, leaves the line as written (its review, R1).
     Twin of prep_model._con_tiempo_del_servicio. */
  function conTiempoDelServicio(linea, tiempos) {
    var texto = String(linea == null ? "" : linea);
    if (!tiempos.length || /[,;:]/.test(texto.trim().replace(/\.+$/, ""))) return linea;
    var ws = palabras(texto);
    if (ws.length < 4 || !esNumero(ws[1])) return linea;
    var mismoPar = function (t) { return t[2] === ws[2] && t[3] === ws[3]; };
    var oraciones = tiempos.filter(function (t) {
      return mismoPar(t) && t[0].some(function (w) { return mismaRaiz(ws[0], w); });
    }).map(function (t) { return t[4]; });
    var nums = [];
    tiempos.forEach(function (t) {
      if (mismoPar(t) && oraciones.indexOf(t[4]) !== -1 && nums.indexOf(t[1]) === -1) nums.push(t[1]);
    });
    if (nums.length !== 1 || nums[0] === ws[1]) return linea;
    // no lookbehind (older Safari): the character before the number is kept
    return texto.replace(new RegExp("(^|[^0-9])" + ws[1] + "(?![0-9])"), "$1" + nums[0]);
  }

  function raiz(w) {
    w = /s$/.test(w) ? w.slice(0, -1) : w;
    return /[ao]$/.test(w) ? w.slice(0, -1) : w;
  }

  function deOtraEspecie(linea, otras) {
    var primera = String(linea == null ? "" : linea).split(/[,;:.]/)[0];
    return palabras(primera).some(function (w) { return otras.indexOf(raiz(w)) !== -1; });
  }

  function tieneDni(items, dni) {
    var clave = pliegue(dni);
    return items.some(function (x) { return palabras(x).indexOf("dni") !== -1 || pliegue(x) === clave; });
  }

  // The words a DNI-only line is made of: «DNI» and the catalog's «Tu DNI» in
  // the UI language and in Spanish (prep_model._dni_vocab).
  function dniVocab() {
    var vocab = ["dni"];
    ["Tu DNI", T("upload.prep.bring_dni", null, "Tu DNI")].forEach(function (x) {
      palabras(x).forEach(function (w) { if (vocab.indexOf(w) === -1) vocab.push(w); });
    });
    return vocab;
  }

  // True when `linea`, glosses in brackets aside, says nothing but the DNI
  // (prep_model._solo_dni).
  function soloDni(linea, vocab) {
    var ws = palabras(pliegue(linea).replace(/\([^()]*\)/g, " "));
    return ws.length > 0 && ws.every(function (w) { return vocab.indexOf(w) !== -1; });
  }

  /* Whose turno it is, as the «Qué llevar» line names it: the given name of
     the patient (the first word of `nombre`, written as `formato` writes a
     name) when the turno is not the account holder's own, "" when it is or
     the name is unknown. The DNIs compare as digits («12.345.678» is
     12345678). One source with send._para_quien (code review of round 48, N1). */
  function paraQuien(paciente, titularDni, formato) {
    var digitos = function (x) { return String(x == null ? "" : x).replace(/[^0-9]/g, ""); };
    var dni = digitos(paciente && paciente.dni), titular = digitos(titularDni);
    if (!dni || !titular || dni === titular) return "";
    var nombre = String((paciente && paciente.nombre) || "");
    var escrito = typeof formato === "function" ? String(formato(nombre) || "") : nombre;
    return escrito.trim().split(/\s+/)[0] || "";
  }

  /* The guide as ONE service shows it (usability round 47 and its review):
     the one-clause arrival line the service's own text states with another
     number says the service's number (J3, R1, R5); on a service for one
     species (`especie`, one of ESPECIES) a line whose first clause names
     another species goes (J4, R4), and, with `dni`, a «Qué llevar» with no
     DNI line starts with «Tu DNI». Twin of prep_model.para_servicio. */
  function paraServicio(e, servicio, dni) {
    if (!e || typeof e !== "object" || !servicio || typeof servicio !== "object") return e;
    var tiempos = tiemposDelServicio(servicio);
    var especie = String(servicio.especie || "").trim().toLowerCase();
    var otras = (e.animales && ESPECIES.indexOf(especie) !== -1)
      ? ESPECIES.filter(function (x) { return x !== especie; }).map(raiz) : [];
    var out = {};
    Object.keys(e).forEach(function (k) { out[k] = e[k]; });
    LIST_KEYS.forEach(function (k) {
      if (!(k in e)) return;
      var items = lista(e, k);
      var quedan = items.filter(function (x) { return !(otras.length && deOtraEspecie(x, otras)); })
        .map(function (x) { return conTiempoDelServicio(x, tiempos); });
      if (quedan.length !== items.length || quedan.some(function (x, i) { return x !== items[i]; })) out[k] = quedan;
    });
    if (dni !== false && lista(e, "traer").length) {
      var texto = T("upload.prep.bring_dni", null, "Tu DNI");
      if (!tieneDni(lista(out, "traer"), texto)) out.traer = [texto].concat(lista(out, "traer"));
    }
    return out;
  }

  function secciones(e) {
    if (!e || typeof e !== "object") return [];
    var out = [];
    SECCIONES.forEach(function (s) {
      var items = s[0] === "antes" ? antes(e) : s[0] === "traer" ? traer(e) : lista(e, s[0]);
      if (items.length) out.push({ clave: s[0], titulo: s[1], items: items, tono: s[2] });
    });
    return out;
  }

  function vacia(e) {
    if (!e || typeof e !== "object") return true;
    var ay = ayuno(e);
    return !(secciones(e).length || ay.hay || ay.nota || resumen(e));
  }

  // Python's html.escape(quote=True), byte for byte: the parity test compares
  // this markup with prep_model.cuerpo_html.
  function esc(s) {
    return String(s == null ? "" : s).replace(/&/g, "&amp;").replace(/</g, "&lt;")
      .replace(/>/g, "&gt;").replace(/"/g, "&quot;").replace(/'/g, "&#x27;");
  }

  /* How a whole preparation is DRAWN — the summary, the fasting, then each
     section as a bold heading over its list (one item = a sentence). The same
     markup as the service page (prep_model.cuerpo_html, pinned by
     test/prep-modelo.test.mjs); the `prep-*` classes are styled once, in the
     page CSS. The product owner 26.10: the wizard's own lighter variant made «Antes de
     venir» and «Qué llevar» read like body text. */
  /* `trasAyuno`: markup the caller puts right under the fasting hours (the
     «seguí tu orden» line, usability round 9 J122) — only when there are any. */
  function cuerpoHtml(e, trasAyuno) {
    if (!e) return "";
    var partes = [];
    var res = resumen(e);
    if (res) partes.push('<p class="prep-resumen">' + esc(res) + "</p>");
    var ay = ayuno(e);
    if (ay.hay) partes.push('<div class="prep-key">' + esc(ay.texto) + "</div>");
    if (ay.hay && trasAyuno) partes.push(trasAyuno);
    if (ay.nota) partes.push('<p class="prep-nota">' + esc(ay.nota) + "</p>");
    var secs = secciones(e).map(function (s) {
      var items = s.items.length === 1
        ? '<p class="prep-single prep-single--' + s.tono + '">' + esc(s.items[0]) + "</p>"
        : '<ul class="prep-list">' + s.items.map(function (i) { return "<li>" + esc(i) + "</li>"; }).join("") + "</ul>";
      return '<section class="prep-sec prep-sec--' + s.tono + '"><h3 class="prep-sec-h">' + esc(s.titulo) + "</h3>" + items + "</section>";
    });
    if (secs.length) partes.push('<div class="prep-cols">' + secs.join("") + "</div>");
    return partes.join("");
  }

  /* «Qué llevar» as ONE line — «Tu DNI y la orden médica» — from the list a
     request row carries (`llevar`, send.bring_items): the Mis turnos card
     (appointment-card.mjs) and the wizard's receipt (service.mjs) say it with
     this one join (usability round 46 J5; round 56 J7). '' for no items. */
  function llevarTexto(items, lang) {
    var lista = (Array.isArray(items) ? items : [])
      .map(function (x) { return String(x == null ? "" : x).trim(); })
      .filter(Boolean);
    if (!lista.length) return "";
    try {
      return new Intl.ListFormat(lang || "es", { style: "long", type: "conjunction" }).format(lista);
    } catch (e) {
      return lista.join(", ");
    }
  }

export { SECCIONES, SIN_NADA, ORDER_MODES, antes, traer, paraModo, paraLista, paraServicio, paraQuien, resumen, ayuno, secciones, vacia, cuerpoHtml, llevarTexto };

export default {
  SECCIONES: SECCIONES,
  SIN_NADA: SIN_NADA,
  ORDER_MODES: ORDER_MODES,
  antes: antes,
  traer: traer,
  paraModo: paraModo,
  paraLista: paraLista,
  paraServicio: paraServicio,
  paraQuien: paraQuien,
  resumen: resumen,
  ayuno: ayuno,
  secciones: secciones,
  vacia: vacia,
  cuerpoHtml: cuerpoHtml,
  llevarTexto: llevarTexto
};
