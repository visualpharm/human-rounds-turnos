/* static/platform/search.mjs — match + ranking for home search (and every
   consumer that used to load root search.js). Canonical ES module (audit
   rows 1.1/4.1). Named exports; no browser global, no classic twin, no
   CommonJS wrapper. Lives under static/platform/ and is loaded through
   window.SANA_STATIC / sanaImportStatic. Top-level await on
   platform/i18n.mjs so a consumer that awaits this module also awaits
   its translation dependency — T() is live from the first servRow call.

   DOS piezas:

   1. ordenarPorPopularidad(rows) — ranking por horas semanales de atención
      (the product owner, 2026-07-12: "medicina gene" → "Medicina general" pelado primero).
      Lo consume listing.js (opts.rank:"popularidad") en los catálogos SIN query.

   2. buscar(rows, q, getCampos) — la búsqueda con query (home). Reglas del
      estudio de búsqueda 2026-07-16 (responsable del producto: "si escribo gine me da resultados
      equivocados"):

      a) STEMMING de profesiones: la gente busca el PROFESIONAL y el catálogo
         nombra la ESPECIALIDAD — "ginecólogo" tiene que encontrar "Ginecología",
         "pediatra" → "Pediatría", "obstetra" → "Obstetricia". Cada palabra del
         query genera variantes morfológicas (-ólogo→-olog, -iatra→-iatr,
         singular/plural, mapa de irregulares) y matchea si CUALQUIER variante
         aparece. Sin esto, "ginecólogo"/"cardiólogo"/"obstetra" daban CERO.

      b) TIERS de relevancia: un match en el NOMBRE del servicio vale más que
         un match en sus sinónimos (`palabras`). Sin tiers, "gine" mostraba 6×
         "Medicina general" (que lista "ginecología" entre sus palabras y tiene
         más horas) ANTES que el servicio Ginecología. Por palabra del query:
           0 = el nombre EMPIEZA con la palabra ("pediatra" → "Pediatría")
           1 = arranque de otra palabra del nombre ("pediatra" → "Demanda
               espontánea pediatría"; "obstetra" → "Ecografía obstétrica")
           2 = substring del nombre            ("cardio" en "Electrocardiograma")
           3 = arranque de palabra del resto   ("gine" en palabra "ginecología")
           4 = substring del resto             ("sicolog" en "psicología")
           5 = across-word initials of the name (Cyrillic "IB" → "Ilya Belov" in Cyrillic,
               Latin "IB" → "Ilya Belov", 2026-10-21) — only when the word matched
               nothing else, 2+ letters, consecutive words, same script
               (no transliteration).
         Puntaje de la fila = suma de tiers (menor = mejor). TODAS las palabras
         del query deben matchear en algún lado (AND), como siempre.

      c) La popularidad (horas) ordena SOLO dentro de cada puntaje — desempata
         entre igual de relevantes, nunca entierra a un más relevante.

   3. buscarConPuntaje(rows, q, getCampos) — igual que buscar() pero devuelve
      [{row, score}] en vez de sólo las filas: lo usa admin-reports.js
      (sub-reporte "Búsquedas", 2026-07-22) para comparar el mejor match de
      un catálogo contra otro (servicios vs médicos) sin reescribir buscar().

   4. servRow(s, centrosBySlug, opts) — la fila de listing.js para un servicio,
      MISMO row-builder que consume la home (index.html) y "Subí tu orden"
      (upload-order.js) — un solo builder, no dos copias que divergen (responsable del producto,
      2026-07-16). opts.extraQuery (p.ej. "orden=<token>") se anexa SOLO a los
      hrefs que van al wizard (href cuando es reservable, slot_href, y el
      info_href de un turno real, que desde 2026-11-18 es la grilla del
      wizard, ?slots=1) — nunca a la página informativa del servicio ni del
      walk-in.

   5. sugerirQuery(catalogos, q) — "quizás quisiste decir…" (responsable del producto, 2026-08-04:
      "como hace Google" con un typo). Si buscar() da cero, acerca cada
      palabra del query a la más parecida que SÍ existe en el catálogo real
      (distancia de edición, nunca un diccionario genérico) y devuelve el
      query corregido. El llamador (home) vuelve a correr buscar() con ese
      query y sólo lo ofrece si esta vez trae resultados — nunca se corrige
      a ciegas.

   6. Morfología en INGLÉS (2026-08-04, unit 2 del batch de i18n): "if the
      page is in English, the chips are in English, searches in English, and
      results in English" (responsable del producto). UN SOLO motor — buscar()/puntuar()/
      tierPalabra()/variantes() ahora reciben un `lang` opcional ("es"/"en");
      sin él se autodetecta con activeLang() (document.documentElement.lang,
      si no window.SANA_I18N.active, si no "es" — nunca rompe en Node, que no
      tiene ninguno de los dos). El vocabulario español (STOP_ES/META_ES/
      IRREGULARES_ES/variantesEs) es BYTE-IDÉNTICO al de siempre; el inglés
      vive en su propio STOP_EN/META_EN/IRREGULARES_EN/variantesEn, con sus
      propias reglas de sufijo (-ologist/-ology→"olog", -iatrician/-iatrics→
      "iatr", -graphy/-grapher→"graph", plural -s/-es/-ies) y un fold de
      grafía británica→americana (paediatrics/gynaecology/orthopaedics/
      haematology) aplicado solo del lado del query. sugerirQuery() (arriba)
      tokeniza con el mismo palabrasQuery(q, lang) que puntuar() — el "quizás
      quisiste decir" también respeta el idioma activo. */
"use strict";

var I18n = await (
  (typeof window !== "undefined")
    ? ((window.SANA_STATIC && window.SANA_STATIC["platform/i18n.mjs"])
      ? import(window.SANA_STATIC["platform/i18n.mjs"])
      : Promise.reject(new Error("[static] platform/i18n.mjs is not in window.SANA_STATIC")))
    : import(new URL("./i18n.mjs", import.meta.url))
);
function T(key, vars, fallback) {
  return I18n ? I18n.t(key, vars, fallback) : (fallback || key);
}

  function norm(s) {
    return String(s || "").toLowerCase().normalize("NFD").replace(/[̀-ͯ]/g, "")
      .replace(/\s+/g, " ").trim();
  }

  function ordenarPorPopularidad(rows) {
    rows = rows || [];
    var groups = {}, order = [];
    rows.forEach(function (r, i) {
      var key = norm(r.nombre);
      if (!groups[key]) { groups[key] = { total: 0, items: [], first: i }; order.push(key); }
      var h = Number(r.horas) || 0;
      groups[key].total += h;
      groups[key].items.push({ r: r, i: i, horas: h });
    });
    var glist = order.map(function (k) { return groups[k]; });
    glist.sort(function (a, b) { return b.total - a.total || a.first - b.first; });
    var out = [];
    glist.forEach(function (g) {
      var items = g.items.slice().sort(function (a, b) { return b.horas - a.horas || a.i - b.i; });
      items.forEach(function (it) { out.push(it.r); });
    });
    return out;
  }

  // ---- matching ------------------------------------------------------------

  /* Idioma activo de la página (unit 2, 2026-08-04: "if the page is in
     English, the chips are in English, searches in English, and results in
     English" — el responsable del producto). NO fork del matcher: un motor, dos vocabularios de
     STOP/META/variantes elegidos acá según el idioma detectado.

     Se lee de document.documentElement.lang (lo que i18n.py resuelve una vez
     por request y estampa en <html lang>) o, en su ausencia, de
     window.SANA_I18N.active (el bootstrap que inyecta {{i18n_bootstrap}}).
     Node (scripts/search_probe.mjs corre este módulo sin window/document) no
     tiene ninguno de los dos → degrada a español, que es el comportamiento de
     SIEMPRE: una instalación de un solo idioma no puede notar esta pieza. */
  // "en", "pt" (Spanish rules plus its own words, see IRREGULARES_PT) or "es".
  function reglasDe(code) {
    var p = String(code).slice(0, 2).toLowerCase();
    return p === "en" || p === "pt" ? p : "es";
  }
  // The page's own language code, before reglasDe folds French, Italian and
  // the rest into the Spanish rules: "" when nothing says (Node, tests).
  function idiomaPagina() {
    try {
      if (typeof document !== "undefined" && document && document.documentElement
          && document.documentElement.lang) {
        return String(document.documentElement.lang);
      }
      if (typeof window !== "undefined" && window && window.SANA_I18N
          && window.SANA_I18N.active) {
        return String(window.SANA_I18N.active);
      }
    } catch (e) { /* host sin document/window (Node) → español, nunca rompe */ }
    return "";
  }
  // Spanish itself, not a language that only borrows its rules.
  function enCastellano(lang) {
    var pagina = idiomaPagina();
    return lang === "es" && (!pagina || pagina.slice(0, 2).toLowerCase() === "es");
  }
  function activeLang() {
    var pagina = idiomaPagina();
    return pagina ? reglasDe(pagina) : "es";
  }

  // artículos/preposiciones + "dr/dra" (la gente escribe "dr lopez")
  var STOP_ES = ["de", "del", "la", "las", "el", "los", "un", "una", "y", "o",
              "para", "con", "en", "al", "dr", "dra", "lic",
              // the other prepositions of a spoken sentence: «… por dolor de
              // garganta y fiebre» kept «por», the paediatric phrase «control
              // por enfermedad» held it, and an adult's sore throat listed
              // children's walk-ins (usability round 46, J2). «sobre», «entre»,
              // «contra», «tras» open other words («sobrepeso», «trastorno»).
              // «a» and «sin» are read elsewhere (META_ES); «bajo» is «bajo peso».
              "por", "sobre", "entre", "hasta", "hacia", "contra", "tras", "segun"];
  // palabras sobre el TRÁMITE, no sobre el servicio ("turno con cardiólogo"
  // busca cardiólogo — acá todo es sacable): se ignoran sólo si queda algo más.
  // The filler of a spoken sentence goes the same way («quiero castrar a mi
  // gata»): «mi» and «quiero» decide nothing. «a» stays a word: it names
  // things («hepatitis A», «vitamina A»). «tiene», «problema(s)» and «persona»
  // frame a worry, never name its service («tiene problemas de memoria» led
  // to an addiction group, usability study 2026-11-26).
  var META_ES = ["turno", "turnos", "sacar", "pedir", "cita", "hora", "consulta",
              "mi", "mis", "quiero", "necesito", "tengo", "busco",
              "tiene", "problema", "problemas", "persona", "todo", "cosas", "algo",
              // How a sentence tells the pain, never what hurts («me duele
              // muchísimo una muela desde anoche»: «desde» matched «atención
              // desde casa» and the toothache found only Telemedicina,
              // usability study 2026-11-27, round 7).
              "me", "te", "se", "le", "que", "muy", "mucho", "mucha", "muchos",
              "muchas", "muchisimo", "muchisima", "bastante", "desde", "hace",
              "anoche", "ayer", "hoy", "ahora", "siempre", "estoy",
              // «me quedo sin voz»: «sin» opened the doctor «Singh» and won the
              // shortened sentence over «voz» (usability study 2026-11-28,
              // round 7); «sin orden» still searches «orden»
              "sin", "quedo", "quede", "queda",
              // when it hurts is not what: «dolor de muela cuando toma algo
              // frío o come helado» read «toma» as «toma de presión» of the
              // Guardia (usability round 16, J1). «toma de muestras» still
              // finds its service by «muestras».
              "cuando", "toma", "tomo", "tomar", "come", "como", "comer",
              // how it happened, never what hurts: «me duele la rodilla desde
              // que me caí» kept «caí» (a name starting so) and lost
              // Traumatología (usability round 17, J2); «caída» stays a word
              "cai", "caiste", "cayo", "caimos",
              // «me lesioné la rodilla jugando al hockey» kept «lesione»
              // (Cirugía plástica's «lesiones») over «rodilla» (usability
              // round 20, author's check); «lesiones» stays a word
              "lesione", "lesiono", "lastime", "lastimo",
              // which side, never what: «se me dobló el tobillo derecho…
              // sigue hinchado» kept «derecho» (one hit, Trabajo Social's
              // rights) over «tobillo» and lost Traumatología (usability
              // round 19); «derechos» alone still searches
              "derecho", "derecha", "izquierdo", "izquierda",
              // wanting is not what: «no quiere levantar el brazo, le duele
              // el codo» kept «quiere» (one Guardia phrase) and lost
              // Traumatología (usability round 19)
              "quiere", "quieren", "queria",
              // where and is are not what: «donde retiro los analisis»
              // kept «donde» and «…y esta hinchada» kept «esta», each with
              // one stray hit (usability round 20)
              "donde", "esta", "estan",
              // «this» points, never names: «me caí dos veces este año…» was
              // shortened to «este», which opened «Testeo» and «Esteban»
              // (usability round 22, J2); alone it is still the start of a name
              "este", "estos", "estas", "esto",
              // how much and how often, never what: «…ayuden a no caerme
              // más» kept «mas» (Mastología, «más») and the pair found only
              // Oncología (usability round 23, author's check)
              "mas", "menos", "vez", "veces", "otra", "otro", "seguido"];
  // why and whether, never what: «quiero ponerme la antitetánica porque no sé
  // si la tengo al día» kept «porque» and «si», each with a stray phrase of
  // Telemedicina («si no podés venir»), and lost the Vacunatorio (usability
  // round 24, J2). Spanish only — META_ES is read for every language but
  // English, and «no», «si» are other words there — and never the last word,
  // which may be one being typed («testeo si» is sífilis, «no» is nódulo):
  // palabrasQuery.
  var FRASE_ES = ["ponerme", "ponerle", "ponerse", "poner", "porque", "no", "si"];
  // the pronouns and pointers of a spoken sentence, a subset of META_ES: they
  // give way even to another filler word (palabrasQuery)
  var CLITICOS_ES = ["me", "te", "se", "le", "que",
                     "este", "esta", "estos", "estas", "esto"];
  // «médico de los pulmones», «doctora de niños», «especialista en piel»:
  // before «de/en/para» the word says a doctor and what follows says which —
  // with it the sentence reached Oncología alone (usability round 14). Any
  // other place keeps it: «médico general», «clínica médica» name a service.
  var OFICIO_ES = ["medico", "medica", "medicos", "medicas", "doctor", "doctora",
                   "doctores", "especialista", "especialistas"];
  var OFICIO_ANTES_DE = ["de", "del", "en", "para"];
  // a word that says something hurts, never where: in a sentence it never
  // stands for the whole query alone («dolor de espalda» listed the dental
  // emergency for its «dolor de muela», round 7, 2026-11-27)
  // «control» and «consulta» open a score of names: in «necesito un clínico
  // para un control» they say what kind of visit, the other word says which
  // (usability study 2026-11-29, round 12)
  var VISITA_ES = ["control", "controles", "consulta", "consultas"];
  // the building, never the service: in a sentence it narrows the word that
  // says what and stands for it only when no other word does (reducirQuery)
  var LUGAR_ES = ["hospital", "hospitales", "salita", "salitas", "caps"];
  // words of WHEN, never of what: kept out of the narrowing pair
  var TIEMPO_ES = ["lunes", "martes", "miercoles", "jueves", "viernes", "sabado",
                   "domingo", "manana", "tarde", "noche", "hoy", "semana", "finde",
                   "temprano", "semanas", "proximo", "proxima",
                   // «tos y fiebre hace tres días» was shortened to «dias
                   // fiebre» (usability round 16); «día» is one only where
                   // the sentence says so («al día», «todo el día»), never in
                   // «Hospital de día»: tiempoDe()
                   "dias",
                   // «lo repito todos los años, antes de fin de año»: «todos»
                   // paired with «todos los días» of a timetable and kept only
                   // Medicina general for a Pap (usability round 21, J2)
                   "todos", "todas", "antes", "fin"];
  var GENERICOS_ES = ["dolor", "dolores", "duele", "duelen", "molestia",
              "molestias", "malestar"].concat(VISITA_ES);
  // who a sentence is about; skipped only when reducirQuery shortens one
  // («abuelo» stays out: it reaches geriatrics on purpose, IRREGULARES_ES)
  var QUIEN_ES = ["mama", "papa", "madre", "padre", "hijo", "hija",
              "nieto", "nieta", "esposo", "esposa", "marido", "senora", "senor",
              // an age says who, not what: «mi nene de 7 años» found only
              // the one timetable that says «años» and lost the
              // nutritionist (usability round 14)
              // («ano» and «edad» stay: a body part, «tercera edad»)
              "anos", "anito", "anitos", "mes", "meses", "nene", "nena"];
  // an age group says whom the doctor sees, never which service: «que me vea
  // un médico de adultos» made «adultos» the destination and listed the one
  // row whose lay words say «adulto», a smoking group (usability round 46,
  // J1). Read ONLY by the destination finder (derivacionCruda): elsewhere the
  // word still tells «Psicología adultos» from «Psicología infantil» (code
  // review of round 46, R5). A child's word stays out: «médico de niños» is
  // paediatrics; «mayores» reaches geriatrics (IRREGULARES_ES).
  var GRUPO_EDAD_ES = ["adulto", "adulta", "adultos", "adultas"];

  // profesión → tronco compartido con la especialidad, para los que no salen
  // por regla ("obstetra"/"obstetricia" comparten "obstetr", no un sufijo).
  var IRREGULARES_ES = {
    obstetra: "obstetr", obstetras: "obstetr", obstetricia: "obstetr",
    medico: "medic", medica: "medic", medicos: "medic", medicas: "medic",
    diabetes: "diabet", diabetico: "diabet", diabetica: "diabet",
    diabeticos: "diabet", diabeticas: "diabet",
    enfermero: "enfermer", enfermera: "enfermer", enfermeria: "enfermer",
    enfermeros: "enfermer", enfermeras: "enfermer",
    // Nobody types the name of the place: they type what is happening.
    // «urgencias»/«emergencia» also reach the «Guardia» (usability study
    // 2026-10-15: two patients searched and found nothing). A variant, never a
    // replacement — «urgencias odontológicas» still matches its own service.
    urgencia: "guardia", urgencias: "guardia",
    emergencia: "guardia", emergencias: "guardia",
    // The same for age and for a check-up (usability study 2026-11-26: «un
    // médico para gente grande» found nothing): the words people use for old
    // age reach geriatrics, «chequeo» reaches the controls.
    anciano: "geriatr", anciana: "geriatr", ancianos: "geriatr", ancianas: "geriatr",
    abuelo: "geriatr", abuela: "geriatr", abuelos: "geriatr", abuelas: "geriatr",
    viejo: "geriatr", vieja: "geriatr", viejos: "geriatr", viejas: "geriatr",
    jubilado: "geriatr", jubilada: "geriatr", jubilados: "geriatr", jubiladas: "geriatr",
    grande: "geriatr", grandes: "geriatr", mayor: "geriatr", mayores: "geriatr",
    chequeo: "control", chequeos: "control",
    // How people say what worries them (usability study 2026-11-26, round 2:
    // «problemas de memoria en una persona de 93 años» reached an addiction
    // group, «control anual de la mujer» the children's check-up).
    memoria: "geriatr", olvido: "geriatr", olvidos: "geriatr", demencia: "geriatr",
    olvida: "geriatr", olvidar: "geriatr",
    // «me duele la muela» reaches what says «dolor de muela» (round 7)
    duele: "dolor", duelen: "dolor", dolores: "dolor", dolorido: "dolor",
    dolorida: "dolor",
    alzheimer: "geriatr",
    // What a low mood sounds like in a search box («duermo mal, me despierto
    // a las 4 y no tengo ganas de nada» found nothing, usability round 2,
    // 2026-11-28): it reaches psychology.
    duermo: "psicolog", dormir: "psicolog", insomnio: "psicolog", desvelo: "psicolog",
    triste: "psicolog", tristeza: "psicolog", angustia: "psicolog",
    angustiado: "psicolog", angustiada: "psicolog", ansiedad: "psicolog",
    ansioso: "psicolog", ansiosa: "psicolog", nervios: "psicolog",
    nervioso: "psicolog", nerviosa: "psicolog", depresion: "psicolog",
    deprimido: "psicolog", deprimida: "psicolog", desanimado: "psicolog",
    desanimada: "psicolog", estres: "psicolog", panico: "psicolog",
    mujer: "ginecolog", mujeres: "ginecolog", papanicolaou: "ginecolog",
    papanicolau: "ginecolog", pap: "ginecolog",
    // Falling is said with the verb, the service names the noun: «me caí dos
    // veces… no caerme», «me caigo» found nothing or a stray name (usability
    // round 22, J2). Every form of «caer» reaches «caída(s)»; «cai» stays a
    // filler inside a longer sentence (META_ES, round 17), so «me duele la
    // rodilla desde que me caí» still searches the knee.
    cai: "caid", caigo: "caid", caes: "caid", cae: "caid", caemos: "caid",
    caen: "caid", caer: "caid", caerme: "caid", caerse: "caid", caerte: "caid",
    caiste: "caid", cayo: "caid", caimos: "caid", cayeron: "caid", caia: "caid",
    caiga: "caid", caigas: "caid", cayendo: "caid", caida: "caid", caidas: "caid",
    // What a foot problem is called reaches the foot-care service (usability
    // round 56, J2: «callos», «uña encarnada», «pies», «juanete» found no
    // Podología). «uña» is not here: without its accent it is «una».
    callo: "podolog", callos: "podolog", callosidad: "podolog", callosidades: "podolog",
    juanete: "podolog", juanetes: "podolog", encarnada: "podolog", encarnadas: "podolog",
    encarnado: "podolog", encarnados: "podolog", pie: "podolog", pies: "podolog"
  };

  // equivalentes en inglés (2026-08-04, unit 2): mismo rol que los de arriba,
  // vocabulario propio del idioma. "dr" se frena igual que en español
  // ("dr smith" busca "smith"); "doctor" NO está acá — a diferencia de "dr"
  // puede ser justo la palabra que el catálogo usa, frenarlo sin condición
  // vaciaría queries legítimos.
  var STOP_EN = ["the", "a", "an", "of", "for", "with", "in", "on", "at",
              "to", "and", "or", "dr"];
  var META_EN = ["appointment", "appointments", "book", "booking",
              "schedule", "scheduling", "visit", "get", "make"];

  // irregulares en inglés: pares profesión↔especialidad que ninguna regla de
  // sufijo cubre (ver stemEn) — mismo criterio que IRREGULARES_ES.
  var IRREGULARES_EN = {
    obstetrician: "obstetr", obstetricians: "obstetr",
    obstetrics: "obstetr", obstetric: "obstetr",
    diabetes: "diabet", diabetic: "diabet", diabetics: "diabet",
    nurse: "nurs", nurses: "nurs", nursing: "nurs",
    physician: "physic", physicians: "physic"
  };

  // Grafía británica → americana ("paediatrics"→"pediatrics",
  // "gynaecology"→"gynecology", "orthopaedics"→"orthopedics",
  // "haematology"→"hematology"): un visitante escribe cualquiera de las dos,
  // el catálogo probablemente sólo tiene una. Sólo se aplica del lado del
  // QUERY (variantesEn) — nunca al texto del catálogo, que no se toca acá.
  function foldBritish(w) {
    return w.replace(/ae/g, "e").replace(/oe/g, "e");
  }

  // sufijos propios del inglés médico (mismo espíritu que las reglas
  // españolas de arriba, ver docstring del módulo):
  //   -ologist(s)/-ology(ies)        → tronco+"olog"   (gynecologist/gynecology)
  //   -iatrician(s)/-iatric(s)/-iatry → tronco+"iatr"   (pediatrician/pediatrics)
  //   -graphy(ies)/-grapher(s)        → tronco+"graph"  (radiography/radiographer)
  //   plural -ies/-(s|x|z|ch|sh)es/-s → singular
  function stemEn(w) {
    var out = [], m;
    if ((m = w.match(/^(.{2,})olog(?:y|ies|ist|ists)$/))) out.push(m[1] + "olog");
    if ((m = w.match(/^(.{2,})iatr(?:ician|icians|ics|ic|y)$/))) out.push(m[1] + "iatr");
    if ((m = w.match(/^(.{2,})graph(?:y|ies|er|ers)$/))) out.push(m[1] + "graph");
    if ((m = w.match(/^(.{3,})ies$/))) out.push(m[1] + "y"); // biopsies→biopsy
    else if (w.length > 4 && /(?:[sxz]|ch|sh)es$/.test(w)) out.push(w.slice(0, -2)); // boxes→box
    else if (w.length > 3 && /s$/.test(w) && !/ss$/.test(w)) out.push(w.slice(0, -1)); // tests→test
    return out;
  }

  /* Variantes morfológicas de UNA palabra del query (ya normalizada) en
     ESPAÑOL: siempre la palabra tal cual; + tronco profesión↔especialidad —
     las DOS direcciones, porque el dato puede nombrar cualquiera de las dos
     formas ("ginecólogo"→"ginecolog" ⊂ "ginecología", y "cardiología"→
     "cardiolog" ⊂ "cardiólogo"; "pediatra"→"pediatr" ⊂ "pediatría",
     "psiquiatría"→"psiquiatr" ⊂ "psiquiatra"); + singular si vino en plural. */
  function variantesEs(w) {
    var out = [w], m;
    if (IRREGULARES_ES[w]) out.push(IRREGULARES_ES[w]);
    // {2,}: "urólogo" es ur+ólogo — el prefijo más corto del catálogo
    if ((m = w.match(/^(.{2,})olog(?:[oa]s?|ias?)$/))) out.push(m[1] + "olog");
    if ((m = w.match(/^(.{2,})iatr(?:as?|ias?)$/))) out.push(m[1] + "iatr");
    // ecografía/ecografista/radiografía comparten "-graf"
    if ((m = w.match(/^(.{2,})graf(?:ias?|istas?)$/))) out.push(m[1] + "graf");
    // adjetivo ↔ sustantivo: "clínico" ⊂ "clínica" (médico clínico → Clínica Médica)
    if ((m = w.match(/^(.{4,})ic[oa]s?$/))) out.push(m[1] + "ic");
    // verbo → sustantivo: "castrar" → "castrac" ⊂ "castración", "vacunar" →
    // "vacunac" ⊂ "vacunación". The «-ac» keeps an adjective in -ar
    // («escolar», «celular») from reaching «escoliosis» or «celulitis».
    if ((m = w.match(/^(.{4,})ar(?:l[oa]s?|me)?$/))) out.push(m[1] + "ac");
    // the same for -ir, only where Spanish makes the noun so: «prevenir» →
    // «prevenc» ⊂ «prevención», «reducir» → «reducc» ⊂ «reducción»,
    // «conducir» → «conducc» (usability round 22, J2: «quiero prevenir
    // caídas» found nothing by its verb). Any other -ir («escribir» →
    // «escribc», «decir» → «decc») makes no such noun and stays out.
    if ((m = w.match(/^(.{2,}(?:uc|en))ir(?:l[oa]s?|me|se)?$/))) out.push(m[1] + "c");
    // adjective in -ente ↔ noun in -encia, both directions, as whole words:
    // «adolescente» → «adolescencia», «incontinencia» → «incontinente». A
    // family service that lists «adolescencia» shared no row with «nieto
    // adolescente», so the sentence about family fights with a teenager lost
    // it (usability round 42, F1). The whole word, never the root plus «ent»:
    // «presencia» → «present» reached «presentación» (review of round 42,
    // finding 4). Four letters before the ending keep «diente», «gente»,
    // «urgente» — and «demencia», whose root has three — as they were.
    if ((m = w.match(/^(.{4,})entes?$/))) out.push(m[1] + "encia");
    if ((m = w.match(/^(.{4,})encias?$/))) out.push(m[1] + "ente");
    if (w.length > 4 && /[a-z]es$/.test(w)) out.push(w.slice(0, -2)); // papeles→papel
    if (w.length > 3 && /[aeiou]s$/.test(w)) out.push(w.slice(0, -1)); // vacunas→vacuna
    return out;
  }

  /* Idem en INGLÉS: la palabra tal cual, su grafía americana si vino en
     británico, y los troncos de stemEn/IRREGULARES_EN aplicados a AMBAS
     grafías (así "gynaecologist" matchea por el mismo tronco que
     "gynecologist"). */
  function variantesEn(w) {
    var out = [w], folded = foldBritish(w);
    if (IRREGULARES_EN[w]) out.push(IRREGULARES_EN[w]);
    if (folded !== w) {
      out.push(folded);
      if (IRREGULARES_EN[folded]) out.push(IRREGULARES_EN[folded]);
    }
    out = out.concat(stemEn(w));
    if (folded !== w) out = out.concat(stemEn(folded));
    return out;
  }

  /* Variantes de UNA palabra del query según el idioma activo (default:
     autodetectado — ver activeLang()). Firma retrocompatible: todo llamador
     que ya pasaba una sola palabra (tests, código existente) sigue viendo el
     comportamiento español de siempre cuando no pasa `lang`. */
  function variantes(w, lang) {
    lang = lang || activeLang();
    if (lang === "en") return variantesEn(w);
    var out = variantesEs(w);
    return lang === "pt" && IRREGULARES_PT[w] ? out.concat(IRREGULARES_PT[w]) : out;
  }

  /* Portuguese rides on the Spanish rules (the catalog's translated names keep
     the Spanish stems: «Ecografia abdominal», «Pediatria»), plus its own
     articles and the lay words a Brazilian or Portuguese patient types for
     them (usability round 23 J6, 2026-11-30: «ultrassom da barriga» found
     only the emergency room — «ultrassom» is not a stem of «ecografia» and
     «barriga» only appeared in «dor de barriga»). A variant, never a
     replacement: «barriga» still finds «dor de barriga». */
  var STOP_PT = ["da", "do", "das", "dos", "na", "nas", "nos", "em", "um",
                 "uma", "uns", "umas", "ao", "aos", "pela", "pelo", "com", "e",
                 "o", "os", "as", "para", "por",
                 // «cortei a mão e não para de sangrar» was read as «nao» and
                 // listed whatever keyword holds one («não consegue levantar
                 // o braço», before usability round 26)
                 "nao"];
  var IRREGULARES_PT = {
    ultrassom: ["ecograf", "ultrasson"], ultrassons: ["ecograf", "ultrasson"],
    ultrasom: ["ecograf", "ultrasson"], ultrassonografia: ["ecograf"],
    ultrassonografias: ["ecograf"],
    barriga: ["abdom"], barrigas: ["abdom"], ventre: ["abdom"],
    abdome: ["abdom"], abdomen: ["abdom"]
  };

  function stopDe(lang) {
    if (lang === "en") return STOP_EN;
    return lang === "pt" ? STOP_ES.concat(STOP_PT) : STOP_ES;
  }

  /* The filler of a spoken sentence in the visitor's own language: the
     possessives, pronouns, auxiliaries, articles and prepositions that say
     nothing of a service. French, Italian and German run on the Spanish rules
     and had no list at all: in «mon fils Léo de 4 ans s'est brûlé le bras avec
     de l'eau bouillante, son bras est rouge…» the words «mon», «s'est» and
     «est» were the ones that matched («mon» opens «Monitoring»), and a child's
     burn showed «Monitoring fœtal» alone (usability round 28, J8). Read like
     META_ES — a filler word gives way only when another word is left, so typed
     alone it still searches — and by the page's own language (codigoDe), never
     in Spanish. Words as norm() leaves them; function words only: a word that
     can name a thing in that language stays out. */
  var RELLENO_DE = {
    fr: ["le", "les", "des", "du", "au", "aux", "une", "et", "ou", "mon", "ma", "mes", "ton", "tes",
         "son", "sa", "ses", "notre", "nos", "votre", "vos", "leur", "leurs", "je", "tu", "il", "elle",
         "on", "nous", "vous", "ils", "elles", "ce", "cet", "cette", "ces", "qui", "que", "quoi", "dont",
         "est", "sont", "suis", "etait", "ete", "ai", "as", "avons", "avez", "ont", "avait", "avec",
         "pour", "dans", "chez", "par", "ne", "pas", "plus", "tres", "beaucoup", "trop", "aussi", "mais",
         "donc", "car", "lui", "moi", "veux", "voudrais", "besoin", "faut", "dois", "peux", "cherche",
         "fait", "peut", "quand", "comme", "depuis", "hier"],
    it: ["il", "lo", "gli", "uno", "una", "del", "della", "dello", "dei", "degli", "delle", "nel", "nella",
         "sul", "sulla", "dal", "dalla", "alla", "allo", "agli", "alle", "per", "tra", "fra", "che", "chi",
         "non", "mio", "mia", "miei", "mie", "tuo", "tua", "suo", "sua", "suoi", "sue", "nostro", "nostra",
         "io", "lui", "lei", "noi", "voi", "loro", "si", "mi", "ti", "ci", "ho", "ha", "hai", "sono",
         "siamo", "hanno", "abbiamo", "aveva", "era", "stato", "stata", "molto", "molta", "tanto", "tanta",
         "troppo", "anche", "pero", "perche", "come", "quando", "vorrei", "voglio", "devo", "posso", "cerco",
         "bisogno", "questo", "questa", "ieri", "oggi", "piu", "gia", "fatto"],
    de: ["der", "die", "das", "den", "dem", "des", "ein", "eine", "einen", "einem", "einer", "eines", "und",
         "oder", "ist", "sind", "war", "hat", "habe", "haben", "hatte", "bin", "sich", "mich", "mir", "dich",
         "dir", "ihm", "ihn", "ihr", "ihre", "ihren", "ihrem", "sein", "seine", "seinen", "seinem", "mein",
         "meine", "meinen", "meinem", "meiner", "unser", "unsere", "unseren", "unserem", "ich", "du", "er",
         "es", "wir", "sie", "mit", "fur", "von", "vom", "zum", "zur", "bei", "beim", "auf", "aus", "nach",
         "im", "am", "an", "zu", "sehr", "viel", "nicht", "auch", "aber", "weil", "dass", "wie", "wenn",
         "brauche", "mochte", "will", "suche", "kann", "muss", "seit", "heute", "gestern", "schon", "noch",
         "nur", "voller"],
    pt: ["meu", "minha", "meus", "minhas", "seu", "sua", "seus", "suas", "nosso", "nossa", "eu", "ele",
         "ela", "eles", "elas", "voce", "esta", "estao", "estou", "tem", "tenho", "temos", "tinha", "foi",
         "sao", "era", "muito", "muita", "muitos", "muitas", "tambem", "mas", "porque", "quando", "como",
         "quero", "preciso", "procuro", "esse", "essa", "isso", "isto", "hoje", "ontem", "mais", "ainda",
         "ja"],
    en: ["my", "his", "her", "our", "their", "your", "its", "he", "she", "it", "we", "they", "him", "them",
         "is", "are", "was", "were", "am", "has", "have", "had", "been", "that", "this", "who", "which",
         "very", "much", "really", "so", "but", "because", "when", "since", "not", "from", "by", "need",
         "want", "wants", "looking", "please", "can", "could", "would", "should", "does", "did", "do",
         "got", "also", "just", "and", "i"]
  };
  // The page's own language as a two-letter code: an explicit one that is not
  // Spanish, else the page's (French and Italian run on the Spanish rules, so
  // `lang` alone says «es» for them), else Spanish.
  function codigoDe(lang) {
    var cod = lang && lang !== "es" ? lang : (idiomaPagina() || lang || "es");
    return String(cod).slice(0, 2).toLowerCase();
  }
  // «s'est», «j'ai», «c'est»: an elided word whose every part is filler
  function esRelleno(w, lista) {
    if (lista.indexOf(w) !== -1) return true;
    if (!APOSTROFO.test(w)) return false;
    return w.split(APOSTROFO).filter(Boolean).every(function (p) {
      return lista.indexOf(p) !== -1 || ELISION.indexOf(p) !== -1;
    });
  }

  // texto con separadores uniformes para detectar arranques de palabra
  function bordes(s) { return bordesDe(norm(s)); }
  // the same, of text norm() already gave
  function bordesDe(n) {
    return " " + n.replace(/[^a-z0-9]+/g, " ") + " ";
  }

  /* Concatenated initials of every word of the principal field:
     Cyrillic "Ilya Belov" → "ib", "Clínica Médica" → "cm". The initials of any
     CONSECUTIVE run of words (Cyrillic "Petrovich Belov" → "pb") are a contiguous
     substring of this string, which is how tierPalabra() matches them. */
  function inicialesDe(n) {
    // Unicode letters/numbers define words, not arbitrary non-ASCII bytes:
    // punctuation, emoji and hyphens must not become a person's initials.
    // No transliteration: Cyrillic and Latin remain distinct alphabets.
    // `n` is text norm() already gave.
    return (n.match(/[\p{L}\p{N}]+/gu) || []).map(function (word) {
      return Array.from(word)[0];
    }).join("");
  }

  function dentro(v) {
    return v.length >= 4 || !/^[a-z0-9]+$/.test(v);
  }

  /* Tier de una palabra del query contra {principal, resto} pre-normalizados
     por prepararCampos(). null = no matchea con ninguna variante. */
  /* A name is found however its hyphen is typed (before usability round 26).
     The catalog side reads «Pronto-Socorro» as two words (bordes()); the typed
     side kept «pronto-soccorso» as ONE word, which only matched a name written
     with the same hyphen: the Italian «Pronto Soccorso» was not found by it,
     and «pronto-socorro» ranked the row called so no better than one that
     mentions it. A typed word with a hyphen, an apostrophe or a slash inside
     is also read as its parts — every part must match, the tiers add up as
     for separate words — and the better reading counts. */
  /* What the parts may and may not do (code review of that change):
     - a possessive («men's», «parents'») is the word as typed and nothing
       else: «men» + «s» ranked «Mental health services» over «Men's health»;
     - an elided article before an apostrophe («l'hôpital», «all'ospedale»,
       «d'urgence») is no part of the word: the rest is read alone, so the
       article that matches nothing no longer throws the reading away;
     - a part that is a number makes no parts: «15/12» is a date, and «15» and
       «12» looked up apart found timetables and addresses;
     - a one-letter part is a whole word («rayos-x» → «rayos x»), never the
       first letter of another one;
     - a hyphen typed inside a name also reads as nothing («check-up» finds
       «Checkup», «covid-19» finds «Covid19») — a hyphen, never a slash, and
       only in a word that has a letter.
     The best reading counts. `formas` are all the forms a row's excluded
     words are checked against (puntuar): «colposcopia/pap» says «pap». */
  var UNION = /[-'’\/]+/;
  var APOSTROFO = /['’]/;
  var ELISION = ["l", "d", "j", "m", "n", "s", "t", "c", "qu", "un", "all", "dell", "nell", "sull",
                 "dall", "coll", "quell"];
  var lecturas = new Map();
  function lecturaDe(w) {
    var l = lecturas.get(w);
    if (l) return l;
    l = { resto: null, partes: null, junta: null, formas: [w] };
    var todas = w.split(UNION).filter(Boolean);
    todas.forEach(function (p) { if (l.formas.indexOf(p) === -1) l.formas.push(p); });
    var posesivo = /[a-z]['’]s$|[a-z]s['’]$/.test(w);
    var ap = w.search(APOSTROFO);
    if (!posesivo && ap > 0 && ELISION.indexOf(w.slice(0, ap)) !== -1 && w.length - ap > 2) {
      l.resto = w.slice(ap + 1).replace(/^['’]+/, "");
      if (l.formas.indexOf(l.resto) === -1) l.formas.push(l.resto);
    } else if (!posesivo && todas.length > 1) {
      if (!todas.some(function (p) { return /^\d+$/.test(p); })) l.partes = todas;
      if (w.indexOf("/") === -1 && /[^\d\-'’]/.test(w)) {
        l.junta = todas.join("");
        if (l.formas.indexOf(l.junta) === -1) l.formas.push(l.junta);
      }
    }
    if (lecturas.size > 500) lecturas.clear();
    lecturas.set(w, l);
    return l;
  }
  // a one-letter part: a word by itself in the row, or nothing
  function tierLetra(c, campos) {
    var p = campos.pb.indexOf(" " + c + " ");
    if (p === 0) return 0;
    if (p > 0) return 1;
    return campos.rb.indexOf(" " + c + " ") >= 0 ? 3 : null;
  }
  function tierPalabra(w, campos, lang) {
    var t = tierEntera(w, campos, lang);
    if (!UNION.test(w)) return t;
    var l = lecturaDe(w), otro;
    var mejor = function (x) { if (x != null && (t == null || x < t)) t = x; };
    // the rest is one word: «qu'est-ce» is not «est» and «ce» to look up
    if (l.resto) mejor(tierEntera(l.resto, campos, lang));
    if (l.partes) {
      var suma = 0;
      for (var i = 0; i < l.partes.length && suma != null; i++) {
        otro = /^[a-z]$/.test(l.partes[i]) ? tierLetra(l.partes[i], campos)
                                            : tierEntera(l.partes[i], campos, lang);
        suma = otro == null ? null : suma + otro;
      }
      mejor(suma);
    }
    if (l.junta) mejor(tierEntera(l.junta, campos, lang));
    return t;
  }

  /* The other grammatical gender of a Spanish word: «gata» → «gato», «perro»
     → «perra», «niñas» → «niños». A rule, not a list (usability round 35, F9:
     «castrar a mi gata» tied the dog's castration with the cat's because the
     catalog says «gato»). Read ONLY as a whole word of the row (tierEntera),
     so «gata» never reaches «gatillo» nor «casa» a «caso…» start. */
  function otroGenero(w) {
    var m = w.match(/^([a-z]{3,})([ao])(s?)$/);
    return m ? m[1] + (m[2] === "a" ? "o" : "a") + m[3] : "";
  }

  function tierEntera(w, campos, lang) {
    var vs = variantes(w, lang), i, p;
    for (i = 0; i < vs.length; i++) {
      p = campos.pb.indexOf(" " + vs[i]);
      if (p === 0) return 0;
      if (p > 0) return 1;
    }
    var g = (lang || activeLang()) === "en" ? "" : otroGenero(w);
    if (g) {
      p = campos.pb.indexOf(" " + g + " ");
      if (p === 0) return 0;
      if (p > 0) return 1;
    }
    // Written together («prontosocorro», «prenatal», «xray», «covid19»): the
    // start of a hyphenated word of the catalog read with no hyphen (`pj`,
    // `rj` — empty when the text has no such word). A word start, as above.
    if (campos.pj) {
      for (i = 0; i < vs.length; i++) {
        p = campos.pj.indexOf(" " + vs[i]);
        if (p === 0) return 0;
        if (p > 0) return 1;
      }
    }
    // Inside a word (tiers 2 and 4) only from four letters on: a short word
    // is the start of a word, never a piece of one («tos» listed «Psicología
    // adultos» and the seniors' gym, usability study 2026-11-27, round 7).
    // Other scripts keep the piece: bordes() sees no word starts in them.
    // A person's name is found by its words and their starts, never by a
    // piece inside one: «aula» is not Paula Arias (usability study
    // 2026-11-28, round 9). Other scripts keep the piece, as above.
    for (i = 0; i < vs.length; i++) {
      if (campos.persona && /^[a-z0-9]+$/.test(vs[i])) continue;
      if (dentro(vs[i]) && campos.pt.indexOf(vs[i]) >= 0) return 2;
    }
    for (i = 0; i < vs.length; i++) if (campos.rb.indexOf(" " + vs[i]) >= 0) return 3;
    if (g && campos.rb.indexOf(" " + g + " ") >= 0) return 3;
    if (campos.rj) {
      for (i = 0; i < vs.length; i++) if (campos.rj.indexOf(" " + vs[i]) >= 0) return 3;
    }
    for (i = 0; i < vs.length; i++) if (dentro(vs[i]) && campos.rt.indexOf(vs[i]) >= 0) return 4;
    // Tier 5, initials across the words of the name, fires ONLY when the
    // word matched nothing else — every existing score stays as it was and
    // initials always rank below exact (0), word-start (1) and substring (2)
    // matches. 2+ letters only: a single letter is the plain prefix search
    // of always. Consecutive word initials in the SAME script, no
    // transliteration (Cyrillic «IB»→«Ilya Belov», Latin «IB»→«Ilya Belov», never across).
    if (w.length >= 2 && campos.pi && campos.pi.indexOf(w) !== -1) return 5;
    return null;
  }

  // The text with its hyphenated words written together («Pronto-Socorro» →
  // « prontosocorro »), as bordes() gives it, or "" when it has none. A hyphen
  // between spaces («Enfermería - control») separates and joins nothing.
  // Two numbers stay two («8-12 h», «0-6 años»: «812» and «06» are nobody's
  // word); a letter on either side joins («covid-19», «x-ray», «T-score»).
  // `n` is text norm() already gave: a row's fields are normalised once.
  var CON_GUION = /([a-z0-9])-(?=[a-z0-9])/g;
  function juntas(n) {
    if (n.indexOf("-") === -1) return "";
    var j = n.replace(CON_GUION, function (m, a, pos, todo) {
      return /\d/.test(a) && /\d/.test(todo.charAt(pos + 2)) ? m : a;
    });
    return j === n ? "" : bordesDe(j);
  }

  // The entries of a field normalised in ONE norm() call and still apart
  // (`SEP` survives norm() and is no letter): the text of always is their
  // join, and enteraDe() reads them one by one.
  var SEP = "\u0001";
  function entradasDe(lista) {
    var l = (lista || []).filter(function (x) { return x && String(x).trim(); });
    if (!l.length) return { crudas: l, e: [], texto: "" };
    var e = norm(l.join(" " + SEP + " ")).split(SEP).map(function (x) { return x.trim(); });
    return { crudas: l, e: e, texto: e.filter(Boolean).join(" ") };
  }

  function prepararCampos(c) {
    var pe = entradasDe(c.principal), re = entradasDe(c.resto);
    var p = pe.texto, r = re.texto;
    var exc = (c.excluidas || []).map(norm).filter(Boolean);
    // the curated words among the rest (`enteras`, the row's own `palabras`):
    // found by identity, so nothing is normalised twice
    var ee = [];
    if (c.enteras && c.enteras.length && re.e.length === re.crudas.length) {
      re.crudas.forEach(function (x, i) { if (c.enteras.indexOf(x) !== -1) ee.push(re.e[i]); });
    }
    return { pt: p, pb: bordesDe(p), pi: inicialesDe(p), rt: r, rb: bordesDe(r),
             pj: juntas(p), rj: juntas(r),
             pe: pe.e, ee: ee,
             persona: !!c.persona,
             exc: exc.filter(function (e) { return e.indexOf(" ") === -1; }),
             frases: exc.filter(function (e) { return e.indexOf(" ") !== -1; })
               .map(function (e) { return bordes(e).trim(); }) };
  }

  /* Una exclusión de VARIAS palabras («fiebre con confusión», «tose
     sangre» — las de guardia) tapa la fila sólo cuando el query la dice
     entera, o cuando un query de dos palabras o más ya la está escribiendo.
     Probarla palabra por palabra tapaba «fiebre» y «tos» sueltas y sacaba a
     Telemedicina de la búsqueda de síntomas (contraparte técnica, 2026-10-19). */
  function fraseExcluida(q, frases) {
    var qs = bordes(q).trim();
    if (!qs) return false;
    for (var i = 0; i < frases.length; i++) {
      var f = frases[i];
      if ((" " + qs).indexOf(" " + f) !== -1) return true;
      if (qs.indexOf(" ") !== -1 && f.indexOf(qs) === 0) return true;
    }
    return false;
  }

  /* Palabras EXCLUIDAS de la fila (reunión municipal 2026-07-17: "podés elegir
     que su consultorio no aparezca a PAP" — el profesional no hace esa
     práctica y no quiere aparecer en esa búsqueda). Si CUALQUIER palabra del
     query cae en la lista de exclusión, la fila desaparece de ESA búsqueda.
     Prefijo en las dos direcciones: la exclusión "pap" tapa el query "pap" y
     también "papanicolaou" (mínimo 3 letras del query para la dirección
     query⊂exclusión, así "p" suelto no tapa nada). La lista viene curada del
     admin (`palabras_excluidas`), nunca del usuario. */
  function excluida(w, exc, lang) {
    var vs = variantes(w, lang);
    for (var i = 0; i < vs.length; i++) {
      for (var j = 0; j < exc.length; j++) {
        var e = exc[j];
        if (vs[i].indexOf(e) === 0) return true;
        if (vs[i].length >= 3 && e.indexOf(vs[i]) === 0) return true;
      }
    }
    return false;
  }

  // palabras "de contenido" del query: sin stopwords, y sin meta-palabras
  // salvo que sean lo único que quedó ("turno" a secas sigue buscando
  // "turno"). `lang` fija el idioma ("es"/"en"); sin él se autodetecta
  // (activeLang()) — el vocabulario de stop/meta-palabras que elige es el
  // mismo que puntuar() usa para matchear, así sugerirQuery() (unit "quizás
  // quisiste decir") tokeniza igual que la búsqueda real sin duplicar la
  // lista acá.
  // The one tokenisation of a query: every word, in order, stop words too.
  // «fiebre, tos»: la coma separa, no es parte de la palabra.
  function tokensDe(q) {
    return norm(q).replace(/[.,;:!?¿¡()"“”«»]+/g, " ").trim().split(" ").filter(Boolean);
  }
  function palabrasQuery(q, lang) {
    lang = lang || activeLang();
    var STOPW = stopDe(lang);
    var METAW = lang === "en" ? META_EN : META_ES;
    var todas = tokensDe(q);
    var words = todas.filter(function (w, i) {
      if (lang !== "en" && OFICIO_ES.indexOf(w) !== -1 && i + 2 < todas.length &&
          OFICIO_ANTES_DE.indexOf(todas[i + 1]) !== -1) return false;
      return STOPW.indexOf(w) === -1;
    });
    // «derecho» is a side («tobillo derecho») unless a right follows it
    // («derecho a la salud», «derecho al aborto»): then it is the word that
    // finds the rights service (review of usability round 19).
    // «de/del» only after a word that makes it a noun («el derecho del
    // paciente»): «el costado derecho del abdomen» stays a side (code review
    // of round 20).
    var derecho = {};
    todas.forEach(function (w, i) {
      var sig = todas[i + 1] || "", prev = todas[i - 1] || "";
      if (w === "derecho" && (/^(a|al)$/.test(sig) ||
          (/^(del|de)$/.test(sig) && /^(el|mi|tu|su|un|ese|este|tengo|tiene)$/.test(prev)))) derecho[w] = true;
    });
    var sinMeta = words.filter(function (w) { return METAW.indexOf(w) === -1 || derecho[w]; });
    // The filler of the page's own language (RELLENO_DE), and the word that
    // closes an age after its unit («4 years old», «4 Jahre alt»: «old» opened
    // «Older adult care» for a boy of four). Round 28, J8.
    var cod = codigoDe(lang), relleno = RELLENO_DE[cod];
    if (relleno) {
      var L = NINO_DE[cod] || {}, deEdad = {};
      todas.forEach(function (w, i) {
        var unidad = todas[i - 1] || "";
        if ((L.edad || []).indexOf(w) !== -1 &&
            ((L.anos || []).indexOf(unidad) !== -1 || (L.meses || []).indexOf(unidad) !== -1)) deEdad[w] = true;
      });
      var dicen = sinMeta.filter(function (w) { return !deEdad[w] && !esRelleno(w, relleno); });
      if (dicen.length) sinMeta = dicen;
    }
    // «porque», «no», «si» inside a Spanish sentence (FRASE_ES) give way to
    // any word that says what; the last word of the query stays, and so does
    // one that is all the query says.
    if (enCastellano(lang)) {
      var ultima = todas[todas.length - 1];
      var sinFrase = sinMeta.filter(function (w) { return w === ultima || FRASE_ES.indexOf(w) === -1; });
      if (sinFrase.some(function (w) { return FRASE_ES.indexOf(w) === -1; })) sinMeta = sinFrase;
    }
    if (sinMeta.length) return sinMeta;
    // All filler: a clitic beside another word still decides nothing («me
    // caí» searches «caí», usability round 22, J2); alone it is the query
    // («me» is the start of «medicina»).
    var sinClitico = lang === "en" ? words : words.filter(function (w) {
      return CLITICOS_ES.indexOf(w) === -1;
    });
    return sinClitico.length ? sinClitico : words;
  }

  /* Puntaje de una fila para el query: suma de tiers por palabra (menor =
     más relevante), o null si alguna palabra no matchea en ningún campo.
     `lang` fija el idioma ("es"/"en"); sin él se autodetecta (activeLang()) —
     así el llamador de siempre (que nunca pasaba idioma) sigue funcionando
     tal cual, y en el navegador la página en inglés stemea en inglés sola. */
  function puntuar(campos, q, lang) {
    lang = lang || activeLang();
    var tiers = tiersFila(campos, palabrasQuery(q, lang), q, lang);
    if (!tiers) return null;
    var score = 0;
    for (var i = 0; i < tiers.length; i++) score += tiers[i];
    return score;
  }
  // The tier of each word of the query in this row, or null when the row is
  // not a result. buscar() reads the words once per search and the tiers once
  // per row (code review before round 26: it scored some words twice).
  // True when the row's curated exclusions cover a word of the query, or a
  // phrase it says: the row is then no result for that query. One check for
  // the main search and for the rows a key word joins (sinTurnoNoTapa, code
  // review of usability round 53).
  function excluyeLaQuery(campos, words, q, lang) {
    var i, j;
    if (campos.exc && campos.exc.length) {
      for (j = 0; j < words.length; j++) {
        // the word, and every part a hyphen, an apostrophe or a slash gives:
        // «colposcopia/pap» says «pap» too
        var formas = UNION.test(words[j]) ? lecturaDe(words[j]).formas : [words[j]];
        for (i = 0; i < formas.length; i++) if (excluida(formas[i], campos.exc, lang)) return true;
      }
    }
    return !!(campos.frases && campos.frases.length && fraseExcluida(q, campos.frases));
  }
  function tiersFila(campos, words, q, lang) {
    if (!words.length) return null;
    if (excluyeLaQuery(campos, words, q, lang)) return null;
    var i, tiers = [], largas = false;
    for (i = 0; i < words.length && !largas; i++) largas = words[i].length > 1;
    for (i = 0; i < words.length; i++) {
      var t = tierPalabra(words[i], campos, lang);
      // a single Latin letter beside a longer word («castrar a mi gata»,
      // «hepatitis B») ranks the row when it names something and never
      // drops it — the last word too: «hepatitis B» lists every row
      // «hepatitis» lists (usability round 53, J2). Never another script
      // (one CJK character is a whole word there). In a query of single
      // letters only every letter but the last does so, as before round 53:
      // «b c» lists what «c» lists (code review of round 53).
      if (t == null && (largas || i < words.length - 1) && /^[a-z]$/.test(words[i])) t = 6;
      if (t == null) return null;
      tiers.push(t);
    }
    return tiers;
  }

  /* Búsqueda completa: filtra + ordena. getCampos(row) devuelve
     {principal: [nombre...], resto: [especialidad/categoria/palabras/centro...],
      excluidas: [palabras_excluidas...] (opcional)}.
     Orden final: por puntaje asc; dentro de cada puntaje, popularidad.
     `lang` opcional ("es"/"en") — sin él se autodetecta del documento activo
     (ver activeLang()); todo llamador existente sigue sin pasarlo.
     `opts.edad`: the age the page knows of the person (the signed-in
     account's birth date), read by popularidadSinEdadAtras(). */
  function buscar(rows, q, getCampos, lang, opts) {
    lang = lang || activeLang();
    // `opts.ajena`: `q` is what reducirQuery kept of a sentence in which
    // someone else asks for it (pedidoDeOtro) — see enteraDe()
    var ajena = !!(opts && opts.ajena);
    var words = palabrasQuery(q, lang);
    var que = sinOficio(words, lang);
    var qtok = tokensEnteros(words, null);
    // enteraDe(): the rows whose NAME is the query lead every other row; among
    // the rest, inside one score, the rows one of whose curated words is the
    // query lead (the bucket's key is the score, then that)
    var grupos = [{ buckets: {}, scores: [] }, { buckets: {}, scores: [] }];
    (rows || []).forEach(function (r) {
      var campos = prepararCampos(getCampos(r));
      var tiers = tiersFila(campos, words, q, lang);
      if (!tiers) return;
      var s = 0, i;
      for (i = 0; i < tiers.length; i++) s += tiers[i];
      var entera = enteraDe(campos, qtok, lang);
      if (ajena && entera === 1) entera = 2;
      var g = grupos[entera === 0 ? 0 : 1];
      var buckets = g.buckets;
      s = s * 2 + (entera === 2 ? 1 : 0);
      if (!buckets[s]) { buckets[s] = []; g.scores.push(s); }
      // the tiers in hand, for the words that are no «médico»
      var suma = 0;
      if (que) {
        for (i = 0; i < que.idx.length; i++) suma += tiers[que.idx[i]];
        for (i = 0; i < que.sueltas.length; i++) {
          var t = tierPalabra(que.sueltas[i], campos, lang);
          suma += t == null ? 6 : t;
        }
      }
      // read in its descriptions alone (no word in its name) and asked for
      // only with an order: see conOrdenAtras()
      var atras = Math.min.apply(null, tiers) >= 3 && pideOrden(r);
      buckets[s].push({ r: r, que: suma, atras: atras });
    });
    var out = [];
    var porPopularidad = popularidadSinEdadAtras(q, lang, opts && opts.edad);
    grupos.forEach(function (g) {
      var buckets = g.buckets;
      g.scores.sort(function (a, b) { return a - b; });
      g.scores.forEach(function (s) {
        conOrdenAtras(buckets[s]).forEach(function (lista) {
          if (!que) {
            porPopularidad(lista.map(function (x) { return x.r; })).forEach(function (r) { out.push(r); });
            return;
          }
          var sub = {}, orden = [];
          lista.forEach(function (x) {
            if (!sub[x.que]) { sub[x.que] = []; orden.push(x.que); }
            sub[x.que].push(x.r);
          });
          orden.sort(function (a, b) { return a - b; });
          orden.forEach(function (k) {
            porPopularidad(sub[k]).forEach(function (r) { out.push(r); });
          });
        });
      });
    });
    return sinVarianteAjena(out, rows, words, lang);
  }

  /* A family's qualified row the sentence never asks for (usability round
     47, J1): «médico de adultos … renovar la receta de las pastillas de la
     presión» listed «Medicina general - Anticoncepción» above the GP — the
     rows of one family (`grupo`) hold the same lay words, every one of them
     tied, and the hours ordered them. A row whose qualifier (`variante`) the
     sentence does not say is dropped when a row of its family the sentence
     does reach is listed: said = a word of the sentence starts a word of the
     qualifier (or shares its first seven letters), or reaches a word the
     row holds and none of its plain
     siblings does («aborto» for the women's-health rows). The walk-in mode
     (the words of page.group.walkin, «Demanda espontánea») is a way to be
     seen, not a subject: such a row is plain — by the words of the label in
     the visitor's language and in the catalog's Spanish, so a UI in English
     keeps its walk-in rows (code review of round 47, R7). Rows with no family
     stay. Only a sentence (three words or more, the threshold the visit
     reading uses) drops them; a short search names the family itself
     («medicina general», «ginecología») and keeps them, each after the last
     row of its family the search reaches (R7). */
  function sinVarianteAjena(out, rows, words, lang) {
    if (out.length < 2 || !words.length) return out;
    var modo = Object.create(null);
    var ES_WALKIN = "Sin turno — demanda espontánea";
    tokensDe(T("page.group.walkin", null, "Sin turno — demanda espontánea")).concat(tokensDe(ES_WALKIN))
      .forEach(function (w) { modo[w] = true; });
    var sujeto = function (r) {
      var v = r && r.grupo && r.variante ? tokensDe(r.variante) : [];
      return v.length && v.some(function (w) { return !modo[w]; }) ? v : null;
    };
    var familias = Object.create(null);
    out.forEach(function (r) { if (r && r.grupo && sujeto(r)) familias[r.grupo] = true; });
    if (!Object.keys(familias).length) return out;
    // the words of each family's plain rows, in the whole catalog
    var llanas = Object.create(null);
    (rows || []).forEach(function (r) {
      if (!r || !familias[r.grupo] || sujeto(r)) return;
      var ws = llanas[r.grupo] || (llanas[r.grupo] = Object.create(null));
      [r.nombre || ""].concat(r.palabras || []).forEach(function (f) { tokensDe(f).forEach(function (w) { ws[w] = true; }); });
    });
    var dicha = function (r) {
      var ws = llanas[r.grupo] || {};
      var propias = [];
      (r.palabras || []).forEach(function (f) { tokensDe(f).forEach(function (w) { if (!ws[w]) propias.push(w); }); });
      var campos = prepararCampos({ principal: [r.variante], resto: propias });
      var raices = tokensDe(r.variante).filter(function (t) { return t.length >= 7; })
        .map(function (t) { return t.slice(0, 7); });
      return words.some(function (w) {
        if (w.length < 3) return false;
        // one root, another ending: «anticonceptivas» says «Anticoncepción»
        if (w.length >= 7 && raices.indexOf(w.slice(0, 7)) !== -1) return true;
        var t = tierPalabra(w, campos, lang);
        return t != null && t !== 2 && t <= 3;
      });
    };
    var fuera = [], alcanzadas = Object.create(null);
    out.forEach(function (r) {
      if (!r || !familias[r.grupo]) return;
      if (sujeto(r) && !dicha(r)) fuera.push(r);
      else alcanzadas[r.grupo] = true;
    });
    fuera = fuera.filter(function (r) { return alcanzadas[r.grupo]; });
    if (!fuera.length) return out;
    var quedan = out.filter(function (r) { return fuera.indexOf(r) === -1; });
    if (words.length >= 3) return quedan;
    fuera.forEach(function (r) {
      var tras = -1;
      quedan.forEach(function (q, i) { if (q && q.grupo === r.grupo) tras = i; });
      quedan.splice(tras + 1, 0, r);
    });
    return quedan;
  }

  // a row that is asked for only with an order: the catalog's mode, or the
  // flag servRow() gives a row it built
  function pideOrden(r) {
    return !!r && (r.orden === true || /_con_orden$/.test(String(r.modo || "")));
  }
  // a row that serves only some ages (its data says a bound)
  function conEdad(r) {
    var e = (r && r.edad) || {};
    return (e.min != null && e.min !== "") || (e.max != null && e.max !== "");
  }
  /* The order inside one score (usability round 38, J9): «algo abierto las 24
     horas», with nothing saying the patient is a child, listed the children's
     guard above the all-ages Guardia — both read the words in their hours,
     and popularity and catalog order alone ordered the tie. When the sentence
     says no age (edadLeida) and no child (deUnChico, nor a children's word of
     a row's name, DE_CHICOS), the rows for every age lead the rows the
     catalog bounds by age (conEdad), each part by popularity; a sentence
     about someone's age keeps the plain order, and porEdad() orders it. A
     language with no words of a child read here (ja, zh: idiomaDelChico "")
     cannot tell a sentence about a child, so it keeps the plain order too
     (review of round 38, finding 9).
     A KNOWN age (usability round 39, D3) — the page's (`edad`, the signed-in
     person's) or the one the sentence says (edadLeida), the sentence's
     winning — puts the rows whose range holds it (enRango) above the rows
     whose range leaves it out, each part by popularity: an adult read the
     children's variant of a specialty first. For a child (under 15, as
     deUnChico reads one) the children's rows (filaDeChicos) lead the rows
     for every age that also hold the age. */
  function enRango(r, edad) {
    var e = (r && r.edad) || {};
    if (e.min != null && e.min !== "" && edad < Number(e.min)) return false;
    return !(e.max != null && e.max !== "" && edad > Number(e.max));
  }
  function popularidadSinEdadAtras(q, lang, edad) {
    var cod = idiomaDelChico(lang);
    var n = norm(q || "");
    var leida = cod ? edadLeida(n.split(" ").filter(Boolean), cod) : null;
    // the account's age is the reader's own: never over a sentence about a
    // child, nor one whose language reads no child word (ja, zh) — round 38
    // orders those (code review of round 39, finding 3)
    var deOtro = !cod || deUnChico(n, lang) || DE_CHICOS.test(n);
    var cuenta = !deOtro && typeof edad === "number" && isFinite(edad) && edad >= 0 ? edad : null;
    var sabida = leida != null ? leida : cuenta;
    if (sabida != null) {
      return function (rows) {
        var partes = [[], [], []];
        (rows || []).forEach(function (r) {
          // a child's age is the one boundary of filaDeChicos: 15 still is
          // (code review of round 43, finding 3)
          partes[!enRango(r, sabida) ? 2 : (sabida <= HASTA_CHICOS && !filaDeChicos(r) ? 1 : 0)].push(r);
        });
        return partes.reduce(function (out, p) {
          return p.length ? out.concat(ordenarPorPopularidad(p)) : out;
        }, []);
      };
    }
    if (!cod) return ordenarPorPopularidad;
    var dicha = deUnChico(n, lang);
    if (dicha || DE_CHICOS.test(n)) return ordenarPorPopularidad;
    return function (rows) {
      var todas = (rows || []).filter(function (r) { return !conEdad(r); });
      if (!todas.length || todas.length === rows.length) return ordenarPorPopularidad(rows);
      return ordenarPorPopularidad(todas).concat(ordenarPorPopularidad(rows.filter(conEdad)));
    };
  }
  /* Among rows of one score that no word names (every word read in their
     descriptions), the one asked for without an order leads the one that
     needs it (usability round 36, J9): «estoy embarazada» listed both
     ultrasounds above Obstetricia on hours alone. Not when a row of the tie
     serves only some ages: «nutricionista» never opens on the children's
     service, and porEdad() orders the ages when the sentence says one. The
     entries of one bucket in the lists to read in turn. */
  function conOrdenAtras(lista) {
    var atras = lista.filter(function (x) { return x.atras; });
    if (!atras.length || atras.length === lista.length ||
        lista.some(function (x) { return conEdad(x.r); })) return [lista];
    return [lista.filter(function (x) { return !x.atras; }), atras];
  }

  /* A word that sits only in the description of the rows a sentence found
     never hides the row whose NAME another word of it starts (usability round
     36, J9). «estoy embarazada, primer control con obstetra en el hospital»
     found only «Ecografía obstétrica», which needs an order: its keyword
     «primer trimestre» holds «primer», and Obstetricia at the hospital holds
     every other word, «obstetra» the start of its name. The query without
     that word, or null when the sentence reads as typed:
       - three words or more that search (palabrasQuery): a short query is
         what was typed;
       - the sentence finds rows, and one is lost for that word alone while
         another word of the sentence starts its name;
       - the word sits in no name of the rows found (tiers 0-2): «ecografía
         obstétrica en el hospital» keeps the exam it names.
     When several words would do, the one that brings back most rows. */
  function sinPalabraSuelta(rows, q, getCampos, lang) {
    lang = lang || activeLang();
    var words = palabrasQuery(q, lang);
    if (words.length < 3) return null;
    var halladas = [], nombres = Object.create(null), sueltas = [];
    (rows || []).forEach(function (r) {
      var c = prepararCampos(getCampos(r));
      var tiers = words.map(function (w) { return tierPalabra(w, c, lang); });
      var faltan = [];
      tiers.forEach(function (t, i) { if (t == null) faltan.push(i); });
      if (!faltan.length) {
        if (tiersFila(c, words, q, lang)) { halladas.push(tiers); nombres[c.pt] = true; }
        return;
      }
      if (faltan.length !== 1 || tiers.indexOf(0) === -1) return;
      var resto = words.filter(function (_, i) { return i !== faltan[0]; });
      if (!tiersFila(c, resto, resto.join(" "), lang)) return;
      sueltas.push({ nombre: c.pt, falta: faltan[0] });
    });
    // a service the sentence already lists is not hidden: the word that
    // leaves out its other places («… en el hospital») is what was asked
    var perdidas = Object.create(null);
    sueltas.forEach(function (x) {
      if (!nombres[x.nombre]) perdidas[x.falta] = (perdidas[x.falta] || 0) + 1;
    });
    if (!halladas.length) return null;
    var mejor = null;
    Object.keys(perdidas).forEach(function (k) {
      if (halladas.some(function (t) { return t[k] <= 2; })) return;
      if (mejor == null || perdidas[k] > perdidas[mejor]) mejor = k;
    });
    if (mejor == null) return null;
    return words.filter(function (_, i) { return String(i) !== mejor; }).join(" ");
  }

  /* The row that IS what was typed leads the rows that only say it (usability
     round 26, J4). «urgência» listed «Urgências odontológicas» first — its
     name starts with the word — and the emergency room, whose own search word
     «urgências» is the whole query, sixth; in Spanish «urgencia» reached the
     name «Guardia» only through IRREGULARES_ES, and the dental rows still led
     on hours of attention. A name with more words than the query is a
     narrower thing; a name, or a curated word, that is the query entire is
     the thing itself.
       0 — the name is the whole query («guardia» → «Guardia», not «Guardia
           pediátrica»; «cardiólogo» → «Cardiología»): above every other row;
       1 — one of the row's curated words is (`enteras`: its `palabras`, never
           the category, the center or the timetable, which many rows share):
           first among the rows of its own score, never above a better score —
           «caerme» keeps «Prevención de caídas», which says it in its name,
           above Geriatría, whose word «caídas» is the whole query;
       2 — every other row, in the order of always.
     Level 1 is for the visitor's own word. The word that reducirQuery kept
     of a sentence in which someone else asks («en la cocina de un geriátrico
     me piden la libreta», derivacionDe's `origen`) is that someone's word,
     and who asks says which of the rows it is: Pediatría, whose word
     «libreta» is the child's health booklet, led Medicina general, which
     signs the food handler's one. The caller that searches such a rest says
     so (`opts.ajena`, from pedidoDeOtro) and level 1 stays out; the name
     (level 0) still leads. «me duele…» and «los chicos tienen fiebre» name
     no one else and keep it.
     Whole =the same words, the filler apart, in any order, each equal by its
     variants («urgencia» ~ «urgências», a hyphen typed or not). The rule
     holds no word of any language: every translated catalog gets it from its
     own names and words. Scores and what is found stay as they were. */
  var variantesDeEntrada = new Map();
  function variantesCache(t, lang) {
    var k = lang + "|" + t, v = variantesDeEntrada.get(k);
    if (v) return v;
    v = variantes(t, lang);
    if (variantesDeEntrada.size > 4000) variantesDeEntrada.clear();
    variantesDeEntrada.set(k, v);
    return v;
  }
  // the words of a query or of an entry: hyphens and slashes apart, no filler
  function tokensEnteros(lista, STOPW) {
    var out = [];
    (lista || []).forEach(function (w) {
      bordesDe(w).split(" ").forEach(function (t) {
        if (t && (!STOPW || STOPW.indexOf(t) === -1)) out.push(t);
      });
    });
    return out;
  }
  function mismaPalabra(a, b, lang) {
    if (a === b) return true;
    var va = variantesCache(a, lang), vb = variantesCache(b, lang);
    for (var i = 0; i < va.length; i++) if (vb.indexOf(va[i]) !== -1) return true;
    return false;
  }
  function entradaEntera(entrada, qtok, STOPW, lang) {
    if (!entrada) return false;
    var toks = tokensEnteros([entrada], STOPW);
    if (toks.length !== qtok.length) return false;
    var usada = [];
    for (var i = 0; i < qtok.length; i++) {
      var j = 0;
      for (; j < toks.length; j++) {
        if (!usada[j] && mismaPalabra(qtok[i], toks[j], lang)) { usada[j] = true; break; }
      }
      if (j === toks.length) return false;
    }
    return true;
  }
  function enteraDe(campos, qtok, lang) {
    if (!qtok.length) return 2;
    var STOPW = stopDe(lang), i;
    for (i = 0; i < campos.pe.length; i++) {
      var pe = campos.pe[i];
      if (entradaEntera(pe, qtok, STOPW, lang)) return 0;
      // «Papanicolaou (PAP)»: either side of the parenthesis is the name too
      if (pe.indexOf("(") === -1) continue;
      var lados = pe.split(/[()]/);
      for (var k = 0; k < lados.length; k++) if (entradaEntera(lados[k].trim(), qtok, STOPW, lang)) return 0;
    }
    for (i = 0; i < campos.ee.length; i++) if (entradaEntera(campos.ee[i], qtok, STOPW, lang)) return 1;
    return 2;
  }
  // The rows whose name, or one of whose own curated words, IS the word (the
  // first two levels of enteraDe): reducirQuery tells a row that names what
  // the sentence says («tiroides», «hipotiroidismo» → Endocrinología) from a
  // row whose long phrases hold the words by chance (usability round 51, J3).
  // `rows` is what the word already found, so this reads no other row.
  function filasEnteras(rows, w, getCampos, lang) {
    return enterasEn(rows, w, function (r) { return camposPreparados(r, getCampos); }, lang);
  }
  function enterasEn(rows, w, prep, lang) {
    lang = lang || activeLang();
    var qtok = tokensEnteros(palabrasQuery(w, lang), null);
    if (!qtok.length) return [];
    return (rows || []).filter(function (r) { return enteraDe(prep(r), qtok, lang) <= 1; });
  }
  /* The prepared fields of a row (prepararCampos), kept per row object while
     what getCampos gives for it stays the same: the catalog's rows are
     prepared once, not once per key word per keystroke (code review of
     usability round 53, R7). The fields themselves are the key, so a row
     whose words change, or a centre list the home reloads, prepares anew. */
  var CAMPOS_CACHE = typeof WeakMap === "function" ? new WeakMap() : null;
  function camposPreparados(r, getCampos) {
    var c = getCampos(r);
    if (!CAMPOS_CACHE || !r || typeof r !== "object") return prepararCampos(c);
    var firma = JSON.stringify([c.principal, c.resto, c.enteras, c.excluidas, !!c.persona]);
    var hit = CAMPOS_CACHE.get(r);
    if (hit && hit.firma === firma) return hit.campos;
    var campos = prepararCampos(c);
    CAMPOS_CACHE.set(r, { firma: firma, campos: campos });
    return campos;
  }
  /* The words of a sentence that say what it asks for — the words
     reducirQuery may let stand for it: three letters or more, no digit, no
     place the sentence says no to, and (Spanish) not who it is for
     («mamá»), when («martes»), a trade or whoever sent the patient («el
     médico», «la pediatra dijo…», derivacionDe), a generic complaint
     («dolor») nor «obra social» (code review of usability round 53, R2). */
  function palabrasQueDicen(q, lang) {
    lang = lang || activeLang();
    var words = palabrasQuery(q, lang);
    var negados = lugaresNegados(q, lang);
    var es = lang !== "en";
    var tiempo = es ? tiempoDe(q, lang) : [];
    var origen = es ? derivacionDe(q, lang).origen : [];
    return words.filter(function (w, i) {
      if (w.length < 3 || /\d/.test(w) || negados.indexOf(w) !== -1) return false;
      if (!es) return true;
      if (/^obras?$/.test(w) && /^social(es)?$/.test(words[i + 1] || "")) return false;
      if (/^social(es)?$/.test(w) && /^obras?$/.test(words[i - 1] || "")) return false;
      return QUIEN_ES.indexOf(w) === -1 && tiempo.indexOf(w) === -1 && OFICIO_ES.indexOf(w) === -1 &&
        origen.indexOf(w) === -1 && GENERICOS_ES.indexOf(w) === -1;
    });
  }

  /* A first row with no turno to offer now never hides the rows that do the
     same job (usability round 53, J1): «control ginecologico y papanicolaou
     en la salita de Valeria del Mar con turno» — no row holds every word, and
     reducirQuery's largest group («ginecologico papanicolaou valeria mar»)
     is held by Ginecología at Valeria alone, whose turnos open only on a later
     date; the bookable «Medicina general - Salud de la mujer» there, one of
     whose own words is «papanicolaou», was not listed. When the first row's
     `proximo` says it has nothing to take now (closed, or turnos that open on
     a date), the rows of which a key word of the query is a whole curated
     word or the name join: the key words are the words that say what the
     sentence asks for (palabrasQueDicen) the first row holds so (what it is
     found for), else those that name another row so — never who sent the
     patient. A row whose curated exclusions cover the query never joins.
     Among them, the more words of the query a row holds, the better their
     tiers, the sooner. They follow every row the query found, the bookable
     ones at the first row's centre first (code review of round 53). A first
     row with turnos, or with no `proximo`, keeps the list as it was. */
  function sinTurnoAhora(r) {
    var p = r && r.proximo;
    return !!p && (p.kind === "cerrado" || (p.kind === "solicitud" && !!p.habilita));
  }
  function conTurnoAhora(r) {
    var p = r && r.proximo;
    return !!p && !sinTurnoAhora(r) && (p.kind === "turno" || p.kind === "walkin" || p.kind === "solicitud");
  }
  function sinTurnoNoTapa(rows, todas, q, getCampos, lang) {
    if (!rows || !rows.length || !sinTurnoAhora(rows[0])) return rows;
    lang = lang || activeLang();
    var words = palabrasQuery(q, lang);
    if (!words.length) return rows;
    // each row's fields read and prepared once for this call (R7)
    var leidos = new Map();
    var prep = function (r) {
      if (!leidos.has(r)) leidos.set(r, camposPreparados(r, getCampos));
      return leidos.get(r);
    };
    var top = rows[0], claves = [], otrasClaves = [];
    // read once: they find the joined rows and score them (code review of
    // usability round 54, R4)
    var dicen = palabrasQueDicen(q, lang);
    dicen.forEach(function (w) {
      if (claves.indexOf(w) !== -1 || otrasClaves.indexOf(w) !== -1) return;
      if (enterasEn([top], w, prep, lang).length) claves.push(w);
      else otrasClaves.push(w);
    });
    if (!claves.length) claves = otrasClaves;
    var ya = new Set(rows), extra = [];
    claves.forEach(function (w) {
      enterasEn(todas, w, prep, lang).forEach(function (r) {
        if (ya.has(r)) return;
        ya.add(r);
        // a row whose curated exclusions cover the query is no result for it
        // here either (R1)
        if (!excluyeLaQuery(prep(r), words, q, lang)) extra.push(r);
      });
    });
    if (!extra.length) return rows;
    // scored by the words that say what the sentence asks for: «dias» of
    // «hace unos dias» met «diabetes» in Medicina general and put it above
    // the Salud de la mujer the «papanicolau» asked for (usability round 54,
    // J1). A row joins only through one of these words, so there is always
    // at least one here.
    var nota = new Map();
    extra.forEach(function (r, i) {
      var campos = prep(r), n = 0, s = 0;
      dicen.forEach(function (w) {
        var t = tierPalabra(w, campos, lang);
        if (t != null) { n++; s += t; }
      });
      nota.set(r, { n: n, s: s, i: i });
    });
    extra.sort(function (a, b) {
      var x = nota.get(a), y = nota.get(b);
      return y.n - x.n || x.s - y.s || x.i - y.i;
    });
    // the bookable rows at the first row's centre that score the same: the
    // sooner first date leads, by the key the tables sort the next date by
    // (`proximo.sort`), then the order above (round 54, J1)
    var cerca = extra.filter(function (r) { return r.centro === top.centro && conTurnoAhora(r); });
    var clave = function (r) { return String(r.proximo.sort || "9"); };
    cerca.sort(function (a, b) {
      var x = nota.get(a), y = nota.get(b);
      if (y.n !== x.n || x.s !== y.s) return y.n - x.n || x.s - y.s;
      var ka = clave(a), kb = clave(b);
      return ka < kb ? -1 : ka > kb ? 1 : 0;
    });
    var lejos = extra.filter(function (r) { return cerca.indexOf(r) === -1; });
    // after every row the query found: a row reached only through a curated
    // word leads only within its own score (round 26), so it never goes above
    // a found row (code review of usability round 53, R3)
    return rows.concat(cerca, lejos);
  }

  /* «médico clínico» listed three Medicina general rows and the hospital's
     Clínica after them (before usability round 26): one says «medic…» in its
     name and «clínico» in a keyword, the other the reverse, the scores tie and
     the hours of attention decided. «médico», «doctora», «especialista» say
     that it is a doctor; the OTHER word says which. Among rows of one score
     the one that other word matches better leads; the score itself, and so
     every row found, stays as it was. Null when the query has no such word,
     or nothing but such words: then the order is the one of always. */
  /* `words` are the query's words (palabrasQuery). The answer names them by
     position — `idx`, whose tiers the row's one scoring pass already has — and
     `sueltas`, the other parts of a word typed with a hyphen beside the doctor
     («médico-clínico» is the same two words), scored apart. */
  function sinOficio(words, lang) {
    if (lang === "en") return null;
    var idx = [], sueltas = [], oficios = 0;
    words.forEach(function (w, i) {
      if (!UNION.test(w)) {
        if (OFICIO_ES.indexOf(w) === -1) idx.push(i);
        else oficios++;
        return;
      }
      var partes = w.split(UNION).filter(Boolean);
      var otras = partes.filter(function (p) { return OFICIO_ES.indexOf(p) === -1; });
      if (otras.length === partes.length) { idx.push(i); return; }
      oficios++;
      otras.forEach(function (p) { sueltas.push(p); });
    });
    return oficios && idx.length + sueltas.length ? { idx: idx, sueltas: sueltas } : null;
  }

  /* Variante de buscar() que expone el PUNTAJE de cada fila en vez de sólo
     el orden final — para el sub-reporte admin "Búsquedas" (2026-07-22), que
     necesita comparar el mejor match entre DOS catálogos (servicios vs
     médicos) para decidir a cuál pertenece cada búsqueda: menor puntaje =
     más relevante. Devuelve [{row, score}, ...] ordenado por puntaje asc
     (empate: más horas primero) — buscar() NO se reescribe sobre esto para
     no tocar su agrupado por nombre+popularidad ya cubierto por los tests. */
  function buscarConPuntaje(rows, q, getCampos, lang) {
    var out = [];
    (rows || []).forEach(function (r) {
      var s = puntuar(prepararCampos(getCampos(r)), q, lang);
      if (s == null) return;
      out.push({ row: r, score: s });
    });
    out.sort(function (a, b) {
      return a.score - b.score || (Number(b.row.horas) || 0) - (Number(a.row.horas) || 0);
    });
    return out;
  }

  /* Búsqueda de una FRASE de orden médica ("Ergometría de 12 derivaciones"):
     buscar() es AND entre palabras, así que la letra del médico alrededor del
     nombre del estudio suele dar cero. Se degrada por la COLA (la orden nombra
     el estudio primero) y gana el nivel con MEJOR tier promedio — no el primer
     nivel que devuelve algo: "Ergometría de 12" matchea Cardiología por la
     palabra clave "ergometría" en `palabras` + "12" en el horario (tiers 4+4),
     y frenar ahí enterraba al servicio Ergometría, que con la query degradada
     "Ergometría" matchea por NOMBRE (tier 0). Empate de promedio → gana la
     query más larga (más específica). */
  function buscarFrase(rows, q, getCampos, lang) {
    var words = norm(q).split(" ").filter(Boolean);
    var best = null;
    while (words.length) {
      var query = words.join(" ");
      var buckets = {}, scores = [], n = 0;
      (rows || []).forEach(function (r) {
        var s = puntuar(prepararCampos(getCampos(r)), query, lang);
        if (s == null) return;
        if (!buckets[s]) { buckets[s] = []; scores.push(s); }
        buckets[s].push(r);
      });
      if (scores.length) {
        scores.sort(function (a, b) { return a - b; });
        var out = [];
        scores.forEach(function (s) {
          ordenarPorPopularidad(buckets[s]).forEach(function (r) { out.push(r); });
        });
        var avg = scores[0] / words.length; // tier promedio del MEJOR match
        if (best === null || avg < best.avg) best = { rows: out, avg: avg };
      }
      words.pop();
    }
    return best ? best.rows : [];
  }

  /* A sentence in the person's own words («un médico para gente grande, tengo
     79 años») names the service in one or two of its words; the rest matches
     nothing and, because every word must match, empties the result. Returns
     the shorter query made of the words that DO find something — all of them
     together when that still finds something, else the best single word —
     or null. `contar(query)` is the caller's own search: how many results,
     or `{n, tier}` with the best tier among them (puntuar(): 0 = the name).
     The best single word is the one that matches a NAME, not a description:
     «mujer» names «Salud de la mujer», «anual» only sits in the children's
     check-up timetable (usability study 2026-11-26, round 2); among equals,
     the one with fewer results, then the later one (a sentence says what
     worries the person at its end). */
  /* The query without its words of time («pediatra martes» → «pediatra»), or
     null when it has none or has nothing else: a weekday or «mañana» only
     matches a timetable and would keep the one row whose hours name it
     (usability round 13). */
  /* A sentence about a child («psicóloga para mi hija de 9 años») lists the
     children's service first: «Psicología adultos» ranked above «Psicología
     infantil» on popularity alone (usability round 15, J7). A child is an
     age under 15 years (or in months), or a child's word when no age says
     otherwise («mi hijo de 30 años» is an adult). Stable: the rest keep
     their order, an adults' service goes last. Spanish only. */
  var NINO_ES = ["nene", "nena", "nenes", "nenas", "nino", "nina", "ninos", "ninas",
                 "bebe", "bebes", "hijo", "hija", "hijos", "hijas", "chiquito", "chiquita",
                 // «mi nieto está con sobrepeso» listed the adults' Nutrición
                 // first (usability round 25)
                 "nieto", "nieta", "nietos", "nietas", "pibe", "piba", "pibes"];
  // «nutricionista para chicos» is about children (round 25); «chicos» and
  // «chicas» are also small things and young women («lunares chicos»,
  // «porciones chicas», «ginecóloga para chicas»), so only where the words
  // before say children (code review of round 25)
  function chicosSonNinos(words, i) {
    var prev = words[i - 1] || "";
    if (words[i] === "chicos") return /^(para|de|los|mis)$/.test(prev);
    return words[i] === "chicas" && prev === "mis";
  }
  /* The same reading in the visitor's own language (usability round 27, J13:
     «mio figlio di 9 anni…» was nobody's child, and an Italian emergency
     sentence about a boy listed the adults' guard alone). Per page language,
     words as norm() leaves them (lower case, no accents):
       `nino`   the words of a child;
       `con`    a word of `nino` that is an everyday word of another shipped
                language, with the words that must stand before it: «son» is
                «cuáles son los horarios» typed on an English page, and a
                child after «my», «our», «old»… (code review of round 27;
                tests/usability-round27-review-search.test.mjs checks every
                list against the texts of the ten languages);
       `anos` / `meses`  the units of an age;
       `hace`   the words before the number that say how long, not how old
                («da 3 mesi», «depuis 2 ans», «il y a 3 mois»: an entry may be
                the two words before);
       `tras`   the same, after the unit («3 months ago», «3 mesi fa», «5
                months pregnant»);
       `tiene`  the verb before the number that says somebody's age in years
                («tiene 9 años», «tem 9 anos»). Not Italian «ha» nor French
                «a»: Portuguese «há 3 anos» is three years ago, and «a» is a
                word of every language;
       `edad`   the word after the unit that says it («9 years old», «9 Jahre
                alt»).
     Japanese and Chinese have no entry: their sentences come as one unbroken
     word. */
  var NINO_DE = {
    es: { nino: NINO_ES, anos: ["ano", "anos"], meses: ["mes", "meses"],
          hace: ["hace", "hacen", "desde", "durante", "por", "hasta", "cada", "en", "unos", "unas", "mas",
                 "menos", "llevo", "lleva", "llevamos"],
          tras: ["atras", "seguidos", "embarazo", "gestacion"], tiene: ["tiene"] },
    it: { nino: ["figlio", "figlia", "figli", "figlie", "bambino", "bambina", "bambini", "bambine",
                 "bimbo", "bimba", "bimbi", "neonato", "neonata", "nipotino", "nipotina"],
          anos: ["anno", "anni"], meses: ["mese", "mesi"],
          hace: ["da", "per", "ogni", "circa", "fra", "tra", "ultimi", "sono", "oltre"],
          tras: ["fa", "orsono", "gravidanza"] },
    pt: { nino: ["filho", "filha", "filhos", "filhas", "crianca", "criancas", "menino", "menina",
                 "meninos", "meninas", "neto", "neta", "netinho", "netinha"],
          anos: ["ano", "anos"], meses: ["mes", "meses"],
          hace: ["ha", "faz", "fazem", "desde", "durante", "por", "cada", "ate", "uns", "umas"],
          tras: ["atras", "gravidez", "gestacao"], tiene: ["tem"] },
    fr: { nino: ["fils", "fille", "filles", "enfant", "enfants", "garcon", "nourrisson", "gamin", "gamine"],
          anos: ["an", "ans"], meses: ["mois"],
          hace: ["depuis", "pendant", "chaque", "tous", "environ", "dans", "y a", "fait", "voila"],
          tras: ["grossesse"] },
    de: { nino: ["sohn", "tochter", "kind", "kinder", "baby", "saugling", "kleinkind", "enkel", "enkelin",
                 "madchen"],
          // «what kind of…» typed on a German page
          con: { kind: ["mein", "unser", "das", "ein", "dem", "ihr", "sein", "fur", "furs", "mit", "einem",
                        "meinem", "unserem", "krankes", "kleines"] },
          anos: ["jahr", "jahre", "jahren"], meses: ["monat", "monate", "monaten"],
          hace: ["seit", "vor", "alle", "fur", "etwa", "in", "uber"],
          tras: ["her", "lang", "schwanger"], edad: ["alt", "alter", "altes", "alte"] },
    en: { nino: ["son", "daughter", "child", "children", "kid", "kids", "baby", "toddler", "infant",
                 "newborn", "grandson", "granddaughter"],
          con: { son: ["my", "our", "her", "his", "their", "your", "old", "little", "baby", "older", "younger",
                       "youngest", "oldest", "eldest", "teenage"] },
          anos: ["year", "years", "yo"], meses: ["month", "months"],
          hace: ["for", "since", "every", "past", "last", "in", "about", "over"],
          tras: ["ago", "now", "pregnant", "back"], edad: ["old"] },
    ru: { nino: ["\u0441\u044b\u043d", "\u0441\u044b\u043d\u0430", "\u0441\u044b\u043d\u0443",
                 "\u0441\u044b\u043d\u043e\u043c", "\u0441\u044b\u043d\u043e\u043a",
                 "\u0441\u044b\u043d\u043e\u0447\u0435\u043a", "\u0434\u043e\u0447\u044c",
                 "\u0434\u043e\u0447\u0435\u0440\u0438", "\u0434\u043e\u0447\u0435\u0440\u044c\u044e",
                 "\u0434\u043e\u0447\u043a\u0430", "\u0434\u043e\u0447\u043a\u0438",
                 "\u0434\u043e\u0447\u043a\u0435", "\u0434\u043e\u0447\u043a\u0443",
                 "\u0440\u0435\u0431\u0435\u043d\u043e\u043a", "\u0440\u0435\u0431\u0435\u043d\u043a\u0430",
                 "\u0440\u0435\u0431\u0435\u043d\u043a\u0443", "\u043c\u0430\u043b\u044b\u0448",
                 "\u043c\u0430\u043b\u044b\u0448\u0430", "\u043c\u0430\u043b\u044b\u0448\u0443",
                 "\u043c\u043b\u0430\u0434\u0435\u043d\u0435\u0446",
                 "\u043c\u043b\u0430\u0434\u0435\u043d\u0446\u0430", "\u0432\u043d\u0443\u043a",
                 "\u0432\u043d\u0443\u043a\u0430", "\u0432\u043d\u0443\u043a\u0443",
                 "\u0432\u043d\u0443\u0447\u043a\u0430", "\u0432\u043d\u0443\u0447\u043a\u0438",
                 "\u0432\u043d\u0443\u0447\u043a\u0435"],
          anos: ["\u043b\u0435\u0442", "\u0433\u043e\u0434", "\u0433\u043e\u0434\u0430"],
          meses: ["\u043c\u0435\u0441\u044f\u0446", "\u043c\u0435\u0441\u044f\u0446\u0430",
                  "\u043c\u0435\u0441\u044f\u0446\u0435\u0432"],
          // «already», «about», «the last», «during», «roughly», «almost»
          hace: ["\u0443\u0436\u0435", "\u043e\u043a\u043e\u043b\u043e",
                 "\u043f\u043e\u0441\u043b\u0435\u0434\u043d\u0438\u0435",
                 "\u043f\u043e\u0441\u043b\u0435\u0434\u043d\u0438\u0445",
                 "\u0442\u0435\u0447\u0435\u043d\u0438\u0435",
                 "\u043f\u0440\u0438\u043c\u0435\u0440\u043d\u043e", "\u043f\u043e\u0447\u0442\u0438"],
          // «ago», «in a row»
          tras: ["\u043d\u0430\u0437\u0430\u0434", "\u043f\u043e\u0434\u0440\u044f\u0434"] },
    uk: { nino: ["\u0441\u0438\u043d", "\u0441\u0438\u043d\u0430", "\u0441\u0438\u043d\u0443",
                 "\u0441\u0438\u043d\u043e\u0432\u0456", "\u0441\u0438\u043d\u043e\u043a",
                 "\u0434\u043e\u0447\u043a\u0430", "\u0434\u043e\u0447\u043a\u0438",
                 "\u0434\u043e\u0447\u0446\u0456", "\u0434\u043e\u0447\u043a\u0443",
                 "\u0434\u043e\u043d\u044c\u043a\u0430", "\u0434\u043e\u043d\u044c\u043a\u0438",
                 "\u0434\u043e\u043d\u044c\u0446\u0456", "\u0434\u043e\u043d\u044c\u043a\u0443",
                 "\u0434\u0438\u0442\u0438\u043d\u0430", "\u0434\u0438\u0442\u0438\u043d\u0438",
                 "\u0434\u0438\u0442\u0438\u043d\u0456", "\u0434\u0438\u0442\u0438\u043d\u0443",
                 "\u043c\u0430\u043b\u044e\u043a", "\u043c\u0430\u043b\u044e\u043a\u0430",
                 "\u043c\u0430\u043b\u044e\u043a\u0443", "\u043d\u0435\u043c\u043e\u0432\u043b\u044f",
                 "\u043d\u0435\u043c\u043e\u0432\u043b\u044f\u0442\u0456", "\u043e\u043d\u0443\u043a",
                 "\u043e\u043d\u0443\u043a\u0430", "\u043e\u043d\u0443\u043a\u0443",
                 "\u043e\u043d\u0443\u0447\u043a\u0430", "\u043e\u043d\u0443\u0447\u043a\u0438",
                 "\u043e\u043d\u0443\u0447\u0446\u0456"],
          anos: ["\u0440\u0456\u043a", "\u0440\u043e\u043a\u0438", "\u0440\u043e\u043a\u0456\u0432"],
          meses: ["\u043c\u0456\u0441\u044f\u0446\u044c", "\u043c\u0456\u0441\u044f\u0446\u0456",
                  "\u043c\u0456\u0441\u044f\u0446\u0456\u0432"],
          hace: ["\u0432\u0436\u0435", "\u0431\u043b\u0438\u0437\u044c\u043a\u043e",
                 "\u043e\u0441\u0442\u0430\u043d\u043d\u0456",
                 "\u043e\u0441\u0442\u0430\u043d\u043d\u0456\u0445",
                 "\u043f\u0440\u043e\u0442\u044f\u0433\u043e\u043c",
                 "\u043f\u0440\u0438\u0431\u043b\u0438\u0437\u043d\u043e", "\u043c\u0430\u0438\u0436\u0435"],
          tras: ["\u0442\u043e\u043c\u0443", "\u043f\u043e\u0441\u043f\u0456\u043b\u044c"] }
  };
  // The language whose words of a child are read: an explicit one that is not
  // Spanish, else the page's own (French and Italian run on the Spanish
  // rules, so `lang` alone says «es» for them), else Spanish.
  function idiomaDelChico(lang) {
    var cod = codigoDe(lang);
    return NINO_DE[cod] ? cod : (cod === "ja" || cod === "zh" ? "" : "es");
  }
  // The lists that read a sentence on a page of language `cod`: its own, and
  // the Spanish ones in every language but English (the languages that
  // borrow the Spanish rules keep the Spanish words, as before).
  function listasDe(cod) {
    var L = NINO_DE[cod] || NINO_DE.es;
    return cod === "en" || L === NINO_DE.es ? [L] : [L, NINO_DE.es];
  }
  function enLista(listas, nombre, w) {
    return !!w && listas.some(function (L) { return (L[nombre] || []).indexOf(w) !== -1; });
  }
  // Does the sentence name a child?
  function nombraUnChico(words, cod) {
    var listas = listasDe(cod);
    return words.some(function (w, i) {
      var dicho = listas.some(function (L) {
        if (L.nino.indexOf(w) === -1) return false;
        var previas = L.con && L.con[w];
        return !previas || previas.indexOf(words[i - 1] || "") !== -1;
      });
      return dicho || (cod !== "en" && chicosSonNinos(words, i));
    });
  }
  function deUnChico(q, lang) {
    var cod = idiomaDelChico(lang || activeLang());
    if (!cod) return false;
    var words = norm(q).split(" ").filter(Boolean);
    var edad = edadLeida(words, cod);
    // a stated age is a child's while a children's row still takes it — the
    // one boundary of filaDeChicos: «mi hija adolescente de 15 años» was no
    // child, and the adults' psychology led «Psicología infantil» (to 15,
    // usability round 43, J5)
    return edad != null ? edad <= HASTA_CHICOS : nombraUnChico(words, cod);
  }
  /* The words that make a sentence about a child an emergency, per language
     (accents folded, as norm() reads them). «Mein Sohn … atmet seit einer
     Stunde sehr schwer mit einem Pfeifen» showed the Telemedizin link alone,
     and «mein Kind bekommt kaum Luft» the paediatric guard 9th (usability
     round 29, J4): what the words of the sentence find is not what a parent
     of a child who cannot breathe needs first.
     Only what says the emergency itself (code review of round 29): «turno
     urgente para mi hijo con el dentista» and «mi nene respira bien pero
     tiene tos» put the guards on top. So:
       `solas`: a word that says it alone — suffocating, a wheeze, a
         convulsion, fainting, unconscious, bleeding; an entry of two words
         needs both anywhere in the sentence («falta … aire»);
       `aire` + `cuesta`: a word of breathing only with a word of difficulty
         («le cuesta respirar», «kaum Luft», «struggling to breathe»);
       `juntas`: words in this order, one after the other («no respira»,
         «se puso morado», «turning blue»).
     «urgente», «emergencia», «dringend» say nothing of the child and are in
     no list. Like NINO_DE: a page reads its own lists and the Spanish ones,
     English only its own. Russian and Ukrainian have theirs (escapes, never
     Cyrillic in code); Japanese and Chinese none, as they have no NINO_DE:
     their sentences come as one unbroken word. */
  var URGENCIA_DE = {
    es: { solas: ["ahoga", "ahogo", "ahogando", "asfixia", "silbido", "silbidos", "silba",
                  "convulsion", "convulsiones", "convulsiona", "convulsiono", "convulsionando", "desmayo",
                  "desmayado", "desmayada", "inconsciente", "falta aire", "sangra", "sangrando",
                  "hemorragia"],
          aire: ["respira", "respirar", "respiracion", "respirando", "aire"],
          cuesta: ["cuesta", "costando", "dificultad", "mal", "apenas", "agitado", "agitada", "rapido"],
          juntas: ["no respira", "puede respirar", "labios morados", "puso morado", "puso morada",
                   "esta morado", "esta morada"] },
    pt: { solas: ["sufoca", "sufocando", "sufocado", "sufocada", "chiado", "chiando", "convulsao",
                  "convulsoes", "convulsionando", "convulsionou", "desmaiou", "desmaio", "desmaiado",
                  "desmaiada", "inconsciente", "falta ar", "sangrando", "sangramento", "hemorragia"],
          aire: ["respira", "respirar", "respirando", "respiracao", "ar"],
          cuesta: ["dificuldade", "mal", "custa", "ofegante", "rapido"],
          juntas: ["nao respira", "consegue respirar", "labios roxos", "ficou roxo", "ficou roxa"] },
    fr: { solas: ["essouffle", "essoufflee", "etouffe", "etouffer", "siffle", "sifflement",
                  "sifflements", "convulsion", "convulsions", "convulse", "evanoui", "evanouie",
                  "inconscient", "inconsciente", "saigne", "saignement", "hemorragie", "manque air"],
          aire: ["respire", "respirer", "respiration", "respirait", "souffle"],
          cuesta: ["mal", "difficulte", "difficilement", "peine", "vite"],
          juntas: ["ne respire", "respire plus", "levres bleues", "devient bleu"] },
    it: { solas: ["affanno", "affannato", "affannata", "soffoca", "soffocando", "sibilo", "sibili",
                  "fischia", "fischio", "convulsione", "convulsioni", "svenuto", "svenuta", "svenimento",
                  "incosciente", "sanguina", "emorragia"],
          aire: ["respira", "respirare", "respirazione", "respiro", "fiato"],
          cuesta: ["fatica", "difficolta", "male", "manca", "corto"],
          juntas: ["non respira", "riesce a respirare", "labbra viola"] },
    de: { solas: ["atemnot", "keucht", "pfeifen", "pfeift", "krampf", "krampfanfall", "krampfanfalle",
                  "fieberkrampf", "ohnmachtig", "bewusstlos", "blutet", "blutung"],
          aire: ["atmet", "atmen", "atmung", "atem", "luft"],
          cuesta: ["schwer", "kaum", "keine", "schlecht", "schnell", "muhe"],
          juntas: ["atmet nicht", "blaue lippen"] },
    en: { solas: ["breathless", "wheeze", "wheezing", "wheezes", "choking", "chokes", "seizure",
                  "seizures", "convulsion", "convulsions", "convulsing", "fainted", "unconscious",
                  "unresponsive", "bleeding"],
          aire: ["breathe", "breathing", "breath"],
          cuesta: ["struggling", "struggle", "hard", "trouble", "difficulty", "cannot", "catch", "short",
                   "fast", "labored"],
          juntas: ["not breathing", "can t breathe", "cant breathe", "turning blue", "blue lips"] },
    // ru: suffocates, wheezes, whistles, convulsions, turned blue, bleeding;
    // breathes / air with hard, badly, barely, often, «not enough»; «does
    // not breathe», «unconscious», «lost consciousness», «blue lips»
    ru: { solas: ["\u0437\u0430\u0434\u044b\u0445\u0430\u0435\u0442\u0441\u044f",
                  "\u0437\u0430\u0434\u044b\u0445\u0430\u0435\u043c\u0441\u044f",
                  "\u0437\u0430\u0434\u044b\u0445\u0430\u043b\u0441\u044f",
                  "\u0437\u0430\u0434\u044b\u0445\u0430\u043b\u0430\u0441\u044c",
                  "\u0445\u0440\u0438\u043f\u0438\u0442", "\u0441\u0432\u0438\u0441\u0442\u0438\u0442",
                  "\u0441\u0443\u0434\u043e\u0440\u043e\u0433\u0438", "\u0441\u0443\u0434\u043e\u0440\u043e\u0433\u0430",
                  "\u0441\u0443\u0434\u043e\u0440\u043e\u0433\u0430\u0445",
                  "\u043f\u043e\u0441\u0438\u043d\u0435\u043b", "\u043f\u043e\u0441\u0438\u043d\u0435\u043b\u0430",
                  "\u043a\u0440\u043e\u0432\u043e\u0442\u0435\u0447\u0435\u043d\u0438\u0435",
                  "\u043a\u0440\u043e\u0432\u043e\u0442\u043e\u0447\u0438\u0442"],
          aire: ["\u0434\u044b\u0448\u0438\u0442", "\u0434\u044b\u0448\u0430\u0442\u044c",
                 "\u0434\u044b\u0445\u0430\u043d\u0438\u0435", "\u0434\u044b\u0445\u0430\u043d\u0438\u0435\u043c",
                 "\u0432\u043e\u0437\u0434\u0443\u0445\u0430"],
          cuesta: ["\u0442\u044f\u0436\u0435\u043b\u043e", "\u0442\u0440\u0443\u0434\u043d\u043e",
                   "\u043f\u043b\u043e\u0445\u043e", "\u0435\u043b\u0435", "\u0447\u0430\u0441\u0442\u043e",
                   "\u0445\u0432\u0430\u0442\u0430\u0435\u0442", "\u043e\u0434\u044b\u0448\u043a\u0430"],
          juntas: ["\u043d\u0435 \u0434\u044b\u0448\u0438\u0442", "\u0431\u0435\u0437 \u0441\u043e\u0437\u043d\u0430\u043d\u0438\u044f",
                   "\u043f\u043e\u0442\u0435\u0440\u044f\u043b \u0441\u043e\u0437\u043d\u0430\u043d\u0438\u0435",
                   "\u043f\u043e\u0442\u0435\u0440\u044f\u043b\u0430 \u0441\u043e\u0437\u043d\u0430\u043d\u0438\u0435",
                   "\u0441\u0438\u043d\u0438\u0435 \u0433\u0443\u0431\u044b"] },
    // uk: the same words
    uk: { solas: ["\u0437\u0430\u0434\u0438\u0445\u0430\u0454\u0442\u044c\u0441\u044f",
                  "\u0437\u0430\u0434\u0438\u0445\u0430\u0432\u0441\u044f",
                  "\u0437\u0430\u0434\u0438\u0445\u0430\u043b\u0430\u0441\u044f",
                  "\u0445\u0440\u0438\u043f\u0438\u0442\u044c", "\u0441\u0432\u0438\u0441\u0442\u0438\u0442\u044c",
                  "\u0441\u0443\u0434\u043e\u043c\u0438", "\u0441\u0443\u0434\u043e\u043c\u0430",
                  "\u0441\u0443\u0434\u043e\u043c\u0430\u0445",
                  "\u043d\u0435\u043f\u0440\u0438\u0442\u043e\u043c\u043d\u0438\u0438",
                  "\u043d\u0435\u043f\u0440\u0438\u0442\u043e\u043c\u043d\u0430",
                  "\u0437\u043d\u0435\u043f\u0440\u0438\u0442\u043e\u043c\u043d\u0456\u0432",
                  "\u0437\u043d\u0435\u043f\u0440\u0438\u0442\u043e\u043c\u043d\u0456\u043b\u0430",
                  "\u043f\u043e\u0441\u0438\u043d\u0456\u0432", "\u043f\u043e\u0441\u0438\u043d\u0456\u043b\u0430",
                  "\u043a\u0440\u043e\u0432\u043e\u0442\u0435\u0447\u0430",
                  "\u043a\u0440\u043e\u0432\u043e\u0442\u043e\u0447\u0438\u0442\u044c"],
          aire: ["\u0434\u0438\u0445\u0430\u0454", "\u0434\u0438\u0445\u0430\u0442\u0438",
                 "\u0434\u0438\u0445\u0430\u043d\u043d\u044f", "\u0434\u0438\u0445\u0430\u043d\u043d\u044f\u043c",
                 "\u043f\u043e\u0432\u0456\u0442\u0440\u044f"],
          cuesta: ["\u0432\u0430\u0436\u043a\u043e", "\u043b\u0435\u0434\u0432\u0435", "\u043f\u043e\u0433\u0430\u043d\u043e",
                   "\u0447\u0430\u0441\u0442\u043e", "\u0431\u0440\u0430\u043a\u0443\u0454",
                   "\u0432\u0438\u0441\u0442\u0430\u0447\u0430\u0454", "\u0437\u0430\u0434\u0438\u0448\u043a\u0430"],
          juntas: ["\u043d\u0435 \u0434\u0438\u0445\u0430\u0454",
                   "\u0431\u0435\u0437 \u0441\u0432\u0456\u0434\u043e\u043c\u043e\u0441\u0442\u0456",
                   "\u0432\u0442\u0440\u0430\u0442\u0438\u0432 \u0441\u0432\u0456\u0434\u043e\u043c\u0456\u0441\u0442\u044c",
                   "\u0432\u0442\u0440\u0430\u0442\u0438\u043b\u0430 \u0441\u0432\u0456\u0434\u043e\u043c\u0456\u0441\u0442\u044c",
                   "\u0441\u0438\u043d\u0456 \u0433\u0443\u0431\u0438"] }
  };
  /* A fever is an emergency when it is HIGH: a fever word with a word that
     says high, or with a temperature of 39 to 42. A plain «mi hijo de 4 años
     tiene fiebre» keeps the order its words give — the daytime sick-child
     room, the clinics (usability round 28, J9 stays as decided). */
  var FIEBRE_DE = {
    es: { fiebre: ["fiebre", "fiebres", "temperatura"], alta: ["alta", "altisima", "altas"] },
    pt: { fiebre: ["febre", "temperatura"], alta: ["alta", "altissima"] },
    fr: { fiebre: ["fievre", "temperature"], alta: ["forte", "elevee", "haute", "grosse"] },
    it: { fiebre: ["febbre", "febbrone", "temperatura"], alta: ["alta", "altissima"] },
    de: { fiebre: ["fieber", "temperatur"], alta: ["hohes", "hohe", "hoch", "hoher", "hohem"] },
    en: { fiebre: ["fever", "temperature"], alta: ["high"] },
    // ru/uk: «temperature», «fever (heat)» with «high», «strong»
    ru: { fiebre: ["\u0442\u0435\u043c\u043f\u0435\u0440\u0430\u0442\u0443\u0440\u0430",
                   "\u0442\u0435\u043c\u043f\u0435\u0440\u0430\u0442\u0443\u0440\u0443",
                   "\u0442\u0435\u043c\u043f\u0435\u0440\u0430\u0442\u0443\u0440\u043e\u0438", "\u0436\u0430\u0440"],
          alta: ["\u0432\u044b\u0441\u043e\u043a\u0430\u044f", "\u0432\u044b\u0441\u043e\u043a\u0443\u044e",
                 "\u0432\u044b\u0441\u043e\u043a\u043e\u0438", "\u0441\u0438\u043b\u044c\u043d\u044b\u0438",
                 "\u0441\u0438\u043b\u044c\u043d\u0430\u044f"] },
    uk: { fiebre: ["\u0442\u0435\u043c\u043f\u0435\u0440\u0430\u0442\u0443\u0440\u0430",
                   "\u0442\u0435\u043c\u043f\u0435\u0440\u0430\u0442\u0443\u0440\u0443",
                   "\u0442\u0435\u043c\u043f\u0435\u0440\u0430\u0442\u0443\u0440\u043e\u044e", "\u0436\u0430\u0440"],
          alta: ["\u0432\u0438\u0441\u043e\u043a\u0430", "\u0432\u0438\u0441\u043e\u043a\u0443",
                 "\u0432\u0438\u0441\u043e\u043a\u043e\u044e", "\u0441\u0438\u043b\u044c\u043d\u0438\u0438",
                 "\u0441\u0438\u043b\u044c\u043d\u0430"] }
  };
  // Is the sentence a young child's emergency? A child (deUnChico) and what
  // URGENCIA_DE says one, or a high fever (FIEBRE_DE), in the page's language.
  function urgenciaDeChico(q, lang) {
    q = String(q == null ? "" : q);
    if (!deUnChico(q, lang)) return false;
    var cod = idiomaDelChico(lang || activeLang());
    var cods = cod === "en" || cod === "es" ? [cod] : [cod, "es"];
    var dichas = norm(q).split(/[^\p{L}\p{N}]+/u).filter(Boolean);
    var dice = function (w) { return dichas.indexOf(w) !== -1; };
    var seguidas = " " + dichas.join(" ") + " ";
    var enOrden = function (e) { return seguidas.indexOf(" " + e + " ") !== -1; };
    var grados = dichas.some(function (w) { return /^(39|40|41|42)$/.test(w); });
    return cods.some(function (c) {
      var F = FIEBRE_DE[c], U = URGENCIA_DE[c];
      if (F && F.fiebre.some(dice) && (grados || F.alta.some(dice))) return true;
      if (!U) return false;
      return U.solas.some(function (e) { return e.split(" ").every(dice); }) ||
        (U.aire.some(dice) && U.cuesta.some(dice)) || U.juntas.some(enOrden);
    });
  }
  // The ONE reading of the age a sentence states, in years: the first number
  // followed by «años», or by «meses» (an age of 0 years). null when it
  // states none. deUnChico() decides with it and porEdad() ranks with it: read
  // twice, «mi bebé de 8 meses…, yo tengo 30 años» was a child by its months
  // and 30 years old for the rows (code review of round 26).
  // A number with its unit is an age only where the sentence says whose: it
  // names a child, or says the age itself («tiene 9 años», «9 years old»).
  // And never where a word on either side says how long («hace 3 meses», «3
  // months ago», «il y a 2 ans», «5 months pregnant»): «my knee pain started
  // 3 months ago» was a baby's sentence (code review of round 27).
  // `cod`: the language of the lists (NINO_DE), Spanish when not given.
  function edadLeida(words, cod) {
    var listas = listasDe(cod);
    var es = function (nombre, w) { return enLista(listas, nombre, w); };
    var nombrado = null;
    for (var i = 0; i + 1 < words.length; i++) {
      if (!/^\d{1,3}$/.test(words[i])) continue;
      var meses = es("meses", words[i + 1]);
      if (!meses && !es("anos", words[i + 1])) continue;
      var antes = words[i - 1] || "";
      if (es("hace", antes) || es("hace", (words[i - 2] || "") + " " + antes)) continue;
      if (es("tras", words[i + 2]) || es("tras", words[i + 3])) continue;
      if (!es("edad", words[i + 2]) && !(!meses && es("tiene", antes))) {
        if (nombrado == null) nombrado = nombraUnChico(words, cod);
        if (!nombrado) continue;
      }
      return meses ? 0 : Number(words[i]);
    }
    return null;
  }
  // The ONE rule of what a children's row is by its data: it ends at 15 or
  // before. The ranking, the sibling of a cluster and the walk-in pair read
  // this and nothing else (they read `<= 15` and `< 15`: code review of
  // round 27).
  var HASTA_CHICOS = 15;
  function filaDeChicos(r) {
    var max = r && r.edad ? r.edad.max : null;
    return max != null && max !== "" && Number(max) <= HASTA_CHICOS;
  }
  // The name says it too, for a pack that gives its rows no ages.
  var DE_CHICOS = /infantil|infanto|pediatr|\bnin[oa]s?\b|adolesc|juvenil|\bbebes?\b/;
  /* Which group of a walk-in sign's hours («odontopediatría») the sentence
     asks for: a function of the note, for listing.mjs walkinLectura (the
     `walkinPide` option the home search hands it). A note is asked for when
     the sentence says it, or when the sentence is about a child (deUnChico)
     and the note names children the way a row's name does (DE_CHICOS).
     usability round 36, J4: «a mi hijo de 9 años … dentista para chicos»
     read «Hoy de 8 a 11:30», the adults' morning. null when it asks none. */
  function notaPedida(q, lang) {
    var dicho = " " + norm(q || "") + " ";
    if (!dicho.trim()) return null;
    // A stated age asks for a sign's children's group only under 15: the
    // group carries no ages of its own, and the chat reads it so
    // (hours_parse.CHILD_UNDER, site_listing_render.walkin_state). The one
    // boundary of deUnChico orders rows; it does not choose this window
    // (code review of round 43, finding 4: «mi hijo de 15 años necesita
    // dentista sin turno» read the children's morning).
    var cod = idiomaDelChico(lang || activeLang());
    var edad = cod ? edadLeida(norm(q || "").split(" ").filter(Boolean), cod) : null;
    var chico = edad != null ? edad < HASTA_CHICOS : deUnChico(q || "", lang);
    return function (nota) {
      var n = norm(nota || "");
      return !!n && (dicho.indexOf(" " + n + " ") !== -1 || (chico && DE_CHICOS.test(n)));
    };
  }
  function porEdad(rows, q, nombreDe, lang, hallados) {
    if (!rows || rows.length < 2 || !deUnChico(q, lang)) return rows;
    var cod = idiomaDelChico(lang || activeLang());
    // The ages a row carries say it too (usability round 26, J5: a sports
    // certificate for a son listed the adults' «Clínica» among the
    // children's rows): a row that starts at 15 or later is an adults' row
    // whatever its name, and when the sentence says the age, so is a row
    // that ends before it («Neonatología» for a child of 9).
    var edad = edadLeida(norm(q).split(" ").filter(Boolean), cod);
    var chicos = [], resto = [], adultos = [];
    rows.forEach(function (r) {
      var n = norm(nombreDe(r) || "");
      var e = (r && r.edad) || {};
      var min = e.min != null && e.min !== "" ? Number(e.min) : null;
      var max = e.max != null && e.max !== "" ? Number(e.max) : null;
      var fuera = (min != null && min >= 15) || (edad != null && max != null && max < edad);
      // a children's row whatever its name says, and in whatever language it
      // says it (round 27, J13)
      var deChicos = filaDeChicos(r) || DE_CHICOS.test(n);
      (fuera ? adultos : deChicos ? chicos : /\badult/.test(n) ? adultos : resto).push(r);
    });
    var orden = chicos.length || adultos.length ? chicos.concat(resto, adultos) : rows;
    // The age words narrow the age; they never push what the words found
    // behind what they did not. `hallados`: the rows the sentence's words
    // found, before conVariantes added the children's rows of their cluster.
    // When every row found is an adults' one, the sentence asks for help for
    // the adults it names («…con mi nieto adolescente y queremos ayuda para la
    // familia»): those rows lead and the children's rows the age brought follow
    // — except the children's version of a row found, which still goes
    // first: a row of its `cluster` (the link conVariantes brings it by) whose
    // ages meet the found row's — one ends where the other starts, or a side
    // gives none — («Odontopediatría» to 14 for «Odontología adultos» from 15:
    // review of round 42, finding 3), or one that shares a word of its name
    // («Psiquiatría infantil» for «Psiquiatría adultos»). Usability round 42,
    // F1: «Fortalecimiento familiar» (from 18) ended below five children's rows
    // of salud mental (to 14 and 15) the words never found.
    if (hallados && hallados.length && adultos.length) {
      var halladas = new Set(hallados);
      var todosAdultos = rows.every(function (r) { return !halladas.has(r) || adultos.indexOf(r) !== -1; });
      if (todosAdultos && rows.some(function (r) { return halladas.has(r); })) {
        var raiz = function (r) {
          return norm(nombreDe(r) || "").split(/[^\p{L}\p{N}]+/u).filter(function (w) {
            return w.length >= 5 && !DE_CHICOS.test(w) && !/^adult/.test(w);
          }).map(function (w) { return w.slice(0, 5); });
        };
        var deLosHallados = [];
        hallados.forEach(function (h) { deLosHallados = deLosHallados.concat(raiz(h)); });
        var tope = function (r, k) {
          var v = r && r.edad ? r.edad[k] : null;
          return v != null && v !== "" ? Number(v) : null;
        };
        var deSuGrupo = function (r) {
          return !!(r && r.cluster) && hallados.some(function (h) {
            var desde = tope(h, "min"), hasta = tope(r, "max");
            return h && h.cluster === r.cluster && (desde == null || hasta == null || desde <= hasta + 1);
          });
        };
        var version = function (r) {
          return deSuGrupo(r) || raiz(r).some(function (x) { return deLosHallados.indexOf(x) !== -1; });
        };
        var primero = chicos.filter(version);
        var traidos = chicos.filter(function (r) { return !version(r); });
        var suyos = adultos.filter(function (r) { return halladas.has(r); });
        orden = primero.concat(suyos, traidos, resto, adultos.filter(function (r) { return !halladas.has(r); }));
      }
    }
    // A child's emergency: the guards lead, whatever the words found first
    // (usability round 29, J4)
    var lideres = guardiasAlFrente(orden, q, lang);
    if (lideres.length) return lideres.concat(orden.filter(function (r) { return lideres.indexOf(r) === -1; }));
    return guardiasJuntas(orden);
  }
  /* The guards a child's emergency puts on top of `rows`: none when the
     sentence says no emergency, and none when it asks for a service by its
     professional's word that one of the rows is — «mi hijo de 6 años sangra
     de la encía, necesito un dentista» keeps Odontología first (code review
     of round 29). The child's own doctor (MEDICO_DE_CHICOS) and a word that
     names a guard too do not count: in «no puede respirar, necesito un
     pediatra» the guard is the doctor asked for, on a pack whose guard is
     «Guardia» alone as on one with «Guardia pediátrica». */
  var MEDICO_DE_CHICOS = ["pediatra", "pediatras", "pediatre", "pediatres", "pediatrician",
                          "pediatricians", "paediatrician", "paediatricians", "kinderarzt", "kinderarztin"];
  function guardiasAlFrente(rows, q, lang) {
    if (!rows || !rows.length || !urgenciaDeChico(q, lang)) return [];
    var lideres = guardiasDeUrgencia(rows);
    return lideres.length && pideServicio(rows, lideres, q, lang) ? [] : lideres;
  }
  function pideServicio(rows, guardias, q, lang) {
    lang = lang || activeLang();
    var genericos = NOMBRE_GENERICO_ES.concat(NOMBRE_GENERICO_EN);
    var camposDe = function (r) {
      return prepararCampos({ principal: [r.nombre || ""], resto: [r.categoria].concat(r.palabras || []) });
    };
    var nombra = function (w, r) { return identifica(tierPalabra(w, camposDe(r), lang)); };
    var profesiones = palabrasQuery(q || "", lang).filter(function (w) {
      return w.length >= 4 && PROFESION.test(w) && genericos.indexOf(w) === -1 &&
        MEDICO_DE_CHICOS.indexOf(w) === -1 &&
        !guardias.some(function (g) { return nombra(w, g); });
    });
    if (!profesiones.length) return false;
    return rows.some(function (r) {
      return !!r && guardias.indexOf(r) === -1 && profesiones.some(function (w) { return nombra(w, r); });
    });
  }
  /* The rows a child's emergency lists first, out of `rows` in their order:
     each children's walk-in open round the clock (todoElDia) and not closed,
     followed by the general one of its center (the pair of conVariantes and
     guardiasJuntas); with no children's one open, the general ones that are.
     Never a row that starts at 15 or later. */
  function guardiasDeUrgencia(rows) {
    var abierta = function (r) {
      return !!r && r.modo === "walkin" && !!r.centro && todoElDia(r.horario) &&
        !(r.proximo && r.proximo.kind === "cerrado") && !deAdultos(r);
    };
    var abiertas = (rows || []).filter(abierta);
    var generales = abiertas.filter(function (r) { return !filaDeChicos(r); });
    var out = [];
    abiertas.filter(filaDeChicos).forEach(function (f) {
      out.push(f);
      var g = generales.find(function (r) { return r.centro === f.centro && out.indexOf(r) === -1; });
      if (g) out.push(g);
    });
    return out.length ? out : generales;
  }
  /* How many of the first rows are the guards of a child's emergency: the
     home's table lists them above the links too (templates/index.html), so
     «… atmet sehr schwer» never opens on «Telemedizin» (usability round 29,
     J4). 0 when the sentence is no child's emergency. */
  function guardiasPrimero(rows, q, lang) {
    var lideres = guardiasAlFrente(rows, q, lang), n = 0;
    while (n < lideres.length && rows[n] === lideres[n]) n++;
    return n;
  }
  /* A word of the sentence that NAMES a walk-in open round the clock brings
     that service after the rows the sentence found (usability round 36,
     J12): «guardia odontológica» listed only «Odontología - Urgencias», open
     half an hour on some mornings, and the hospital's «Guardia» came only for
     «guardia» alone. The matcher decides what a word names: the start of the
     row's name or of a word in it, lay variants included («urgencia» and
     «emergencia» reach «Guardia»), never a keyword («dolor» sits in «dolor de
     pecho» and is no emergency). The catalog's `horario` decides what is open
     round the clock. Never when the sentence already lists such a row, for a
     row that excludes a word of the sentence, nor one `apto` keeps out. */
  function conGuardia(rows, todas, q, getCampos, lang, apto) {
    if (!rows || !rows.length || !todas || !todas.length) return rows;
    lang = lang || activeLang();
    var words = palabrasQuery(q || "", lang);
    if (words.length < 2) return rows;
    var guardia = function (r) {
      return !!r && r.modo === "walkin" && todoElDia(r.horario) && !(r.proximo && r.proximo.kind === "cerrado");
    };
    if (rows.some(guardia)) return rows;
    var suma = todas.filter(function (r) {
      if (!guardia(r) || (apto && !apto(r))) return false;
      var g = getCampos(r), c = prepararCampos(g);
      var nombre = prepararCampos({ principal: g.principal || [] });
      if (!words.some(function (w) { var t = tierPalabra(w, nombre, lang); return t === 0 || t === 1; })) return false;
      if (c.exc.length && words.some(function (x) { return excluida(x, c.exc, lang); })) return false;
      return !(c.frases.length && fraseExcluida(q, c.frases));
    });
    return suma.length ? rows.concat(suma) : rows;
  }
  /* A walk-in open round the clock is open at whatever hour the sentence asks
     for, and now; a walk-in with hours opens on its windows, often another
     day. When the sentence asks for a time (a word of tiempoDe: «de noche»,
     «hoy», «mañana») or for what the round-the-clock row is (a word of the
     sentence names it, as conGuardia reads a name: «urgencia» reaches
     «Guardia»), that row goes above the first walk-in with hours (usability
     round 37, J1: «urgencia dental de noche para un chico» listed a dental
     walk-in open half an hour on weekday mornings above the 24-hour
     Guardia). Rows booked by appointment and the order of the rest stay.
     `abierta(row)`: the row's own reading (Listing.abiertaSiempre) — given,
     a row moves only when it reads open round the clock, so a Guardia whose
     sign says «Hoy cerrado» never goes up (code review of round 37,
     finding 9); absent, the raw hours as before. */
  function abiertaAntes(rows, q, getCampos, lang, abierta) {
    if (!rows || rows.length < 2) return rows;
    lang = lang || activeLang();
    var siempre = function (r) {
      if (typeof abierta === "function") return !!r && r.modo === "walkin" && abierta(r) === true;
      return !!r && r.modo === "walkin" && todoElDia(r.horario) && !(r.proximo && r.proximo.kind === "cerrado");
    };
    var conVentanas = function (r) {
      return !!r && (r.modo === "walkin" || r.modo === "walkin_con_orden") && !todoElDia(r.horario);
    };
    var primera = rows.findIndex(conVentanas);
    if (primera < 0) return rows;
    var tarde = rows.filter(function (r, i) { return i > primera && siempre(r); });
    if (!tarde.length) return rows;
    var words = palabrasQuery(q || "", lang);
    var tiempo = lang !== "en" ? tiempoDe(q, lang) : [];
    var nombra = function (w) {
      return !!getCampos && tarde.some(function (r) {
        var t = tierPalabra(w, prepararCampos({ principal: getCampos(r).principal || [] }), lang);
        return t === 0 || t === 1;
      });
    };
    if (!words.some(function (w) { return tiempo.indexOf(w) !== -1 || nombra(w); })) return rows;
    var resto = rows.filter(function (r) { return tarde.indexOf(r) === -1; });
    return resto.slice(0, primera).concat(tarde, resto.slice(primera));
  }
  /* A sentence about a person lists the services for people above the ones
     for animals (usability round 37, J5: «vacunas de los 5 años para mi hija»
     opened on the rabies vaccine and the Zoonosis link). A row is for animals
     when its center sees animals (the catalog's `animales`, the flag the
     wizard and the sign-up read, round 35 F10) or it names a species
     (`especie`). A sentence is about a person when it names who (QUIEN_ES
     without its words of age, which a pet's age shares), a child (deUnChico,
     every language with NINO_DE) or a human age (edadLeida). A sentence that
     names a species of the catalog (`todas`, else the rows) asks for the
     animal and nothing moves («mi perro tiene 5 años»). Rows keep their order
     inside each part. `centros`: [{slug, animales}]. */
  var EDAD_PALABRA = /^(anos|anito|anitos|mes|meses)$/;
  function humanosAntes(rows, q, centros, lang, todas) {
    if (!rows || rows.length < 2 || !centros || !centros.length) return rows;
    lang = lang || activeLang();
    var conAnimales = Object.create(null);
    centros.forEach(function (c) { if (c && c.slug && c.animales) conAnimales[c.slug] = true; });
    // a service says its center by `centro`; a link or a center row of the
    // results by `slug_centro` (its `centro` is the line under its name)
    var deAnimales = function (r) {
      return !!r && (!!conAnimales[String(r.slug_centro || r.centro || "")] || !!r.especie);
    };
    var suyas = rows.filter(deAnimales);
    if (!suyas.length || suyas.length === rows.length) return rows;
    var words = norm(q || "").split(" ").filter(Boolean);
    var cod = idiomaDelChico(lang);
    var persona = deUnChico(q || "", lang) || (!!cod && edadLeida(words, cod) != null) ||
      (lang !== "en" && words.some(function (w) { return !EDAD_PALABRA.test(w) && QUIEN_ES.indexOf(w) !== -1; }));
    if (!persona) return rows;
    var especies = (todas || rows).map(function (r) { return norm((r && r.especie) || ""); }).filter(Boolean);
    var raiz = function (w) { return w.length > 3 ? w.slice(0, -1) : w; };
    if (words.some(function (w) { return especies.some(function (e) { return raiz(w) === raiz(e); }); })) return rows;
    var orden = rows.filter(function (r) { return !deAnimales(r); }).concat(suyas);
    return orden.every(function (r, i) { return r === rows[i]; }) ? rows : orden;
  }
  /* A sentence that says it wants no appointment lists the walk-ins first
     (usability round 40, J5: «médico sin turno en Ostende» opened on the
     booked «Medicina general» above three walk-ins). The sentence says it
     with a word of refusal (NIEGA) followed by the word that follows one in
     a walk-in row's own name or words — «sin turno», «atención sin turno»,
     «Behandlung ohne Termin»: the catalog says how its walk-ins are asked
     for, in the page's language, and no word list grows. `todas`: the
     catalog's rows (else the rows). Rows keep their order inside each part;
     nothing moves when the sentence does not say it.
     Code review of round 40: the pair's second word is the appointment word
     — the word the page's catalog writes after a refusal in its walk-in
     note («sin turno, por llegada», «ohne Termin, nach Ankunft», «No
     appointment, first come first served») —, so «ecografía sin orden» or
     «sin cargo» move nothing (7); sentence and rows are read by the one
     tokenisation of a query, so «¿Atención sin turno?» says it too (6). */
  function palabraDeTurno() {
    var cita = Object.create(null);
    [T("listing.walkin.order_note", null, "sin turno, por llegada"),
     T("listing.next.walkin_order_note", null, "Sin turno, por llegada"), "sin turno"].forEach(function (nota) {
      var w = tokensDe(nota);
      for (var i = 0; i + 1 < w.length; i++) if (NIEGA.indexOf(w[i]) !== -1) cita[w[i + 1]] = true;
    });
    return cita;
  }
  function sinTurnoAntes(rows, q, todas) {
    if (!rows || rows.length < 2) return rows;
    var deLlegada = function (r) { return !!r && (r.modo === "walkin" || r.modo === "walkin_con_orden"); };
    var pares = Object.create(null), cita = palabraDeTurno();
    (todas || rows).forEach(function (r) {
      if (!deLlegada(r)) return;
      [r.nombre].concat(r.palabras || []).forEach(function (p) {
        var w = tokensDe(p);
        for (var i = 0; i + 1 < w.length; i++) {
          if (NIEGA.indexOf(w[i]) !== -1 && cita[w[i + 1]]) pares[w[i] + " " + w[i + 1]] = true;
        }
      });
    });
    var dichas = tokensDe(q);
    var pide = dichas.some(function (w, i) { return i + 1 < dichas.length && pares[w + " " + dichas[i + 1]]; });
    if (!pide) return rows;
    var orden = rows.filter(deLlegada).concat(rows.filter(function (r) { return !deLlegada(r); }));
    return orden.every(function (r, i) { return r === rows[i]; }) ? rows : orden;
  }
  /* A sentence that says it has no order lists the rows asked for without
     one first (usability round 44, H: «… y no tengo orden médica» opened on
     «Control de salud del adulto mayor, Con orden»). The sentence says it with
     a word of refusal (NIEGA) at most three words before the order word — the
     word the page's own listing names its order column with («Orden»,
     «Referral», «Überweisung»), so «sin orden», «no tengo orden», «I don't
     have a referral» read alike and no word list grows. Rows keep their order
     inside each part (pideOrden); nothing moves when the sentence does not
     say it.
     Code review of round 44: the refusal binds to the order itself — in the
     same clause, with no «with» word (the listing's own «Con orden», minus
     the order word) nor appointment word (palabraDeTurno) between them, so
     «atención sin turno con orden médica» has an order; an order word
     followed by the walk-in note's arrival word («sin turno, por llegada»:
     a word of four letters or more that is neither a refusal nor the
     appointment word) is the order of arrival, so «no, por orden de llegada»
     moves nothing. All of it read from the page's own strings. */
  function sinOrdenAntes(rows, q) {
    if (!rows || rows.length < 2) return rows;
    var palabra = Object.create(null), con = Object.create(null), llegada = Object.create(null);
    var cita = palabraDeTurno();
    ["orden", T("listing.col.orden", null, "Orden")].forEach(function (t) {
      tokensDe(t).forEach(function (w) { if (w.length >= 3) palabra[w] = true; });
    });
    ["Con orden", T("listing.order.with", null, "Con orden")].forEach(function (t) {
      tokensDe(t).forEach(function (w) { if (!palabra[w]) con[w] = true; });
    });
    ["sin turno, por llegada", T("listing.walkin.order_note", null, "sin turno, por llegada"),
     T("listing.next.walkin_order_note", null, "Sin turno, por llegada")].forEach(function (t) {
      tokensDe(t).forEach(function (w) {
        if (w.length >= 4 && !palabra[w] && !cita[w] && NIEGA.indexOf(w) === -1) llegada[w] = true;
      });
    });
    var dice = norm(q).split(/[.,;:!?¿¡()"“”«»]+/).some(function (parte) {
      var dichas = tokensDe(parte);
      return dichas.some(function (w, i) {
        if (!palabra[w]) return false;
        if (llegada[dichas[i + 1]] || llegada[dichas[i + 2]]) return false;
        for (var k = i - 1; k >= Math.max(0, i - 3); k--) {
          if (con[dichas[k]] || cita[dichas[k]]) return false;
          if (NIEGA.indexOf(dichas[k]) !== -1) return true;
        }
        return false;
      });
    });
    if (dice) {
      var orden = rows.filter(function (r) { return !pideOrden(r); }).concat(rows.filter(pideOrden));
      return orden.every(function (r, i) { return r === rows[i]; }) ? rows : orden;
    }
    // any form of the order word: «órdenes» folds to «orden» (code review of round 46, R3)
    var nombraOrden = tokensDe(q).some(function (w) {
      return variantes(w).some(function (v) { return palabra[v]; });
    });
    return nombraOrden ? rows : porVisita(rows, q);
  }
  /* A sentence that names the visit it comes for («para el control del
     embarazo») and says nothing of an order lists the row that holds that
     visit and needs no order ahead of the rows that need one: «… un obstetra
     para el control del embarazo» opened on Ginecología y Obstetricia (Con
     orden) because «obstetra» starts its name, and Control prenatal — whose
     lay phrase «primer control de embarazo» is the sentence's own purpose —
     came second (usability round 46, J3). A row counts when its name or one
     of its lay phrases holds a visit word the sentence says (VISITA_ES) and
     another word of the sentence (four letters or more, not filler, generic,
     a doctor word or a profession, nor a word that names a row asked for
     WITH an order — «obstetra» opens «Obstetricia», code review of round 46,
     R4): the visit alone («un control con el obstetra») is no purpose. Those
     rows move to just before the first row needing an order that stood above
     them; every other row keeps its place, and no row is added or dropped.
     Castellano only: the visit words are Spanish (enCastellano, review N3). */
  function porVisita(rows, q) {
    var lang = activeLang();
    if (!enCastellano(lang) || !rows || rows.length < 2) return rows;
    var dichas = Object.create(null);
    tokensDe(q).forEach(function (w) { variantes(w, lang).forEach(function (v) { dichas[v] = true; }); });
    var visita = VISITA_ES.filter(function (w) { return dichas[w]; });
    if (!visita.length) return rows;
    function dice(w) { return variantes(w, lang).some(function (v) { return dichas[v]; }); }
    // the words of the names of the rows asked for with an order
    var conOrden = [];
    rows.forEach(function (r) { if (pideOrden(r)) conOrden = conOrden.concat(tokensDe(r.nombre || "")); });
    function nombraConOrden(w) {
      var vs = variantes(w, lang).filter(function (v) { return v.length >= 4; });
      return conOrden.some(function (t) { return vs.some(function (v) { return t.indexOf(v) === 0; }); });
    }
    function otra(w) {
      return w.length >= 4 && !/\d/.test(w) && VISITA_ES.indexOf(w) === -1 && STOP_ES.indexOf(w) === -1 &&
        META_ES.indexOf(w) === -1 && GENERICOS_ES.indexOf(w) === -1 && QUIEN_ES.indexOf(w) === -1 &&
        NOMBRE_GENERICO_ES.indexOf(w) === -1 && OFICIO_ES.indexOf(w) === -1 && !PROFESION.test(w) &&
        !nombraConOrden(w) && dice(w);
    }
    // usability round 47, J2: the visit and its object may be two phrases of
    // the row — Cardiología holds «control cardiológico» and «corazón» — so a
    // row also counts when it holds the visit word in one and a whole lay
    // phrase of it is the sentence's other word
    function proposito(r) {
      if (pideOrden(r)) return false;
      var frases = [r.nombre || ""].concat(r.palabras || []).map(tokensDe);
      var conVisita = frases.some(function (ws) { return ws.some(function (w) { return visita.indexOf(w) !== -1; }); });
      if (!conVisita) return false;
      return frases.some(function (ws) {
        if (ws.some(function (w) { return visita.indexOf(w) !== -1; }) && ws.some(otra)) return true;
        return ws.length === 1 && otra(ws[0]);
      });
    }
    var primera = -1, mover = [];
    rows.forEach(function (r, i) {
      if (primera === -1 && pideOrden(r)) primera = i;
      else if (primera !== -1 && proposito(r)) mover.push(r);
    });
    if (!mover.length) return rows;
    var resto = rows.filter(function (r) { return mover.indexOf(r) === -1; });
    return resto.slice(0, primera).concat(mover, resto.slice(primera));
  }
  // A row that starts at 15 or later: an adults' row whatever its name.
  function deAdultos(r) {
    var min = r && r.edad ? r.edad.min : null;
    return min != null && min !== "" && Number(min) >= 15;
  }
  /* In a child's sentence the general round-the-clock walk-in of a center
     stands right after the children's one of the same center: «Urgences
     pédiatriques», then «Urgences», and only then the clinics (usability
     round 28, J9: the general guard was missing or rows below). The pair is
     the one conVariantes() makes — two walk-in rows of one center, both open
     round the clock (todoElDia), one of them a children's row. The rest keep
     their order. Only when the children's guard LEADS the list: that is how
     an urgent sentence reads («se quemó», «tiene fiebre»); «necesito un
     pediatra el martes para mi hijo» lists the clinics first and its guards
     stay where they were. */
  function guardiasJuntas(rows) {
    var abierto = function (r) { return !!r && r.modo === "walkin" && !!r.centro && todoElDia(r.horario); };
    var p = rows[0];
    if (!abierto(p) || !filaDeChicos(p)) return rows;
    var g = rows.find(function (r) {
      return abierto(r) && !filaDeChicos(r) && !deAdultos(r) && r.centro === p.centro;
    });
    if (!g || rows[1] === g) return rows;
    var out = rows.filter(function (r) { return r !== g; });
    out.splice(1, 0, g);
    return out;
  }

  /* A pack `horario` that says open 24 hours every day and nothing else, as
     site_schedule.round_the_clock reads it for the page («24 hs», «Las 24
     horas, todos los días», the reverse order). The same cases pin both
     (tests/fixtures/round_the_clock.json). */
  var TODO_EL_DIA = (function () {
    var h24 = "(?:las\\s+)?24\\s*(?:horas|hs|h)\\b\\.?", todos = "todos\\s+los\\s+d[ií]as";
    return new RegExp("^\\s*(?:" + h24 + "(?:\\s*,?\\s*" + todos + ")?|" + todos + "\\s*,?\\s*" + h24 + ")\\s*\\.?\\s*$", "i");
  })();
  function todoElDia(horario) { return TODO_EL_DIA.test(String(horario == null ? "" : horario)); }

  /* The children's service of a cluster comes with its siblings: a search
     that found «Odontología general» or «Urgencias odontológicas» lists
     «Odontopediatría» too, which the people who type «odontología», «muela»
     or a child's toothache never reached (usability round 16, J2). A
     children's service is a row of the same `cluster` that filaDeChicos()
     says is one; it goes after the rows found (porEdad then puts it first for
     a child). Only when the query is about a child, or names the cluster
     itself («odontología» for `odontologia`): a diabetic father's wound
     never lists children's nutrition. `apto(row)` keeps out what the
     visitor's own age excludes — not in a child's sentence: the age that
     counts there is the child's, and the row asked for is the child's. */
  function conVariantes(rows, todas, apto, q, lang) {
    if (!todas || !todas.length) return rows;
    // A child's emergency brings its guards whatever the words found, and
    // when they found nothing at all (usability round 29, J4: «fieber
    // stunde» found only the Telemedizin link). Each one passes what the
    // visitor may book (`apto`) or fits the child: the age the sentence says
    // within the row's ages, or with no age said, any row that is not an
    // adults' one (code review of round 29: a guard from 5 years came for a
    // child of 2). A closed one never comes (guardiasDeUrgencia). They go
    // after what the rest of this function adds and never feed its clusters:
    // a guard brought only by the urgency brings no Pediatría rows (porEdad
    // orders them).
    var urgentes = urgenciaDeChico(q || "", lang) ? guardiasDeUrgencia(todas) : [];
    if (urgentes.length && apto) {
      var edad = edadLeida(norm(q || "").split(" ").filter(Boolean), idiomaDelChico(lang || activeLang()));
      var cabe = function (r) {
        var e = (r && r.edad) || {};
        var min = e.min != null && e.min !== "" ? Number(e.min) : null;
        var max = e.max != null && e.max !== "" ? Number(e.max) : null;
        return edad == null ? !deAdultos(r) : (min == null || min <= edad) && (max == null || edad <= max);
      };
      // an age said is held to each guard's own ages, whatever the visitor
      // may book: «mi hijo de 15 años» never brings a children's guard to 14
      // (code review of round 43, finding 4)
      urgentes = urgentes.filter(function (r) { return edad != null ? cabe(r) : apto(r) || cabe(r); });
    }
    if (!rows || !rows.length) return urgentes.length ? urgentes : rows;
    var hallados = conVariantesDe(rows, todas, apto, q, lang);
    if (!urgentes.length) return hallados;
    var ya0 = new Set(hallados);
    return hallados.concat(urgentes.filter(function (r) { return !ya0.has(r); }));
  }
  function conVariantesDe(rows, todas, apto, q, lang) {
    var chico = deUnChico(q || "", lang);
    // the age the sentence says holds every row brought to its own ages: a
    // 15-year-old's «dentista» never brings Odontopediatría to 12 (code
    // review of round 43, finding 4 — deUnChico's boundary orders only)
    var cod = idiomaDelChico(lang || activeLang());
    var dicha = cod ? edadLeida(norm(q || "").split(" ").filter(Boolean), cod) : null;
    var raices = [];
    palabrasQuery(q || "", lang).forEach(function (w) {
      if (w.length >= 5) raices = raices.concat(variantes(w, lang));
    });
    function nombrado(cl) {
      var c = norm(String(cl)).replace(/[^a-z0-9]+/g, " ");
      return raices.some(function (v) { return v.length >= 5 && (" " + c).indexOf(" " + v) !== -1; });
    }
    var clusters = {}, ya = new Set(rows);
    rows.forEach(function (r) {
      if (r && r.cluster && (chico || nombrado(r.cluster))) clusters[r.cluster] = true;
    });
    // A child's sentence that found a round-the-clock service given without
    // an appointment lists the children's one of the same center too: «mi
    // hijo de 9 años se cortó y sangra mucho» found the guard by its own
    // words and never the paediatric guard next door, whose words say a fall
    // and a fever (usability round 27, J13). The pair is two walk-in rows of
    // one center that are both open round the clock, as todoElDia() reads
    // each one's hours («24 hs» pairs with «Las 24 horas, todos los días»):
    // no search word and no spelling of the hours decides it (code review of
    // round 27). A daytime room (vaccines, the sick-child room) brings none.
    var todos = rows.filter(function (r) {
      return r && r.modo === "walkin" && r.centro && todoElDia(r.horario);
    });
    var abiertos = chico ? todos : [];
    // The pair reads both ways: a sentence that found the children's one by
    // its words («enfant de 4 ans brûlé… au bras» → «lever le bras») lists the
    // general one of the same center too — porEdad() puts it right after for
    // a child (usability round 28, J9). Never one that starts at 15 or later.
    // Whoever the sentence is about: an adult's «je me suis brûlé le bras»
    // finds the children's guard by «bras» and must not end there.
    // A center whose general one was found already brings no second one.
    var deChicos = todos.filter(filaDeChicos).filter(function (f) {
      return !todos.some(function (g) { return !filaDeChicos(g) && g.centro === f.centro; });
    });
    var extra = todas.filter(function (r) {
      if (!r || ya.has(r)) return false;
      // A row whose notice closes the service is never brought as the place
      // to go (`proximo.kind` "cerrado", site_availability._closed_cell), and
      // every added row passes the visitor's own eligibility — the general
      // guard too (code review of round 28).
      var abierto = r.modo === "walkin" && todoElDia(r.horario) && !(r.proximo && r.proximo.kind === "cerrado");
      if (!(chico || !apto || apto(r))) return false;
      if (dicha != null && !enRango(r, dicha)) return false;
      if (!filaDeChicos(r)) {
        return abierto && !deAdultos(r) && deChicos.some(function (f) { return f.centro === r.centro; });
      }
      if (r.cluster && clusters[r.cluster]) return true;
      return abierto && abiertos.some(function (f) { return f.centro === r.centro; });
    });
    return extra.length ? rows.concat(extra) : rows;
  }

  /* The row at the center a sentence names goes before the same service at
     another center: «control de niño sano para mi hijo de 9 años en la salita
     de Valeria» listed «Pediatría, CAPS Ostende — no appointments» above
     «Pediatría, CAPS Valeria del Mar» with a time (usability round 28, J21).
     The rule is the chat's (chat_agent._centro_pedido_primero): a center is
     named by its whole name, or by a word of its name of four letters or more
     that no other center of the rows has and that is not what any such place
     is called (LUGAR_CUALQUIERA). In doubt nothing moves: a sentence that
     names no center or every one of them, and a part of a sentence that names
     one and says no («que no sea en…», «menos…», NIEGA). Only rows of one
     name trade places among themselves — the places the service had stay its
     places, so what the search ranked first stays first.
     `centros`: the installation's centers, [{slug, name}], in the page's
     language; a row says its center by `centro` (the slug). */
  var NIEGA = ["no", "ni", "sin", "menos", "salvo", "excepto", "tampoco", "nunca",
               "not", "t", "except", "without", "cannot", "never",
               "nao", "sem", "exceto", "non", "senza", "tranne", "pas", "sans", "sauf",
               "nicht", "kein", "keine", "ohne", "ausser",
               // ru, uk: «not» (both), «no», «except» (both), «without»
               "\u043d\u0435", "\u043d\u0456", "\u043d\u0435\u0442", "\u043a\u0440\u043e\u043c\u0435",
               "\u043a\u0440\u0456\u043c", "\u0431\u0435\u0437"];
  var LUGAR_CUALQUIERA = ["centro", "centros", "center", "centre", "salud", "health", "atencion",
                          "primaria", "municipal", "comunitario", "sanitario"];
  /* With no place named, the walk-in rows of one service at several centres
     are equal matches: the one that sees people soonest goes first, in the
     places those rows had (usability round 44, D: «test rápido de VIH y
     sífilis sin turno» listed CAPS Ostende, «Mar 8 cerrado; Mar 15», above
     CAPS Valeria, «Mié 9»). `apertura(r)`: the row's next window as a number
     (Listing.aperturaWalkin — the cell's own reading, holidays skipped), or
     null, which goes last. Booked rows and lone rows do not move. */
  function porApertura(rows, apertura) {
    var grupos = Object.create(null);
    rows.forEach(function (r, i) {
      if (!r || (r.modo !== "walkin" && r.modo !== "walkin_con_orden")) return;
      var k = norm(r.nombre || "");
      if (k) (grupos[k] = grupos[k] || []).push(i);
    });
    var out = rows.slice(), movida = false;
    Object.keys(grupos).forEach(function (k) {
      var lugares = grupos[k];
      if (lugares.length < 2) return;
      var orden = lugares.map(function (i, n) { return { r: rows[i], n: n, k: apertura(rows[i]) }; })
        .sort(function (a, b) {
          if (a.k == null || b.k == null) return a.k == null && b.k == null ? a.n - b.n : a.k == null ? 1 : -1;
          return a.k - b.k || a.n - b.n;
        });
      lugares.forEach(function (i, n) {
        if (out[i] !== orden[n].r) movida = true;
        out[i] = orden[n].r;
      });
    });
    return movida ? out : rows;
  }
  function porCentroNombrado(rows, q, centros, lang, apertura) {
    if (!rows || rows.length < 2 || !q || !centros || !centros.length) return rows;
    var palabras = function (s) { return norm(s || "").split(/[^\p{L}\p{N}]+/u).filter(Boolean); };
    // the whole name is read without the language's stopwords on both sides:
    // «el CAPS de Pinamar» names «CAPS Pinamar», neither of whose two words
    // is its own (usability round 48, J3)
    lang = lang || activeLang();
    var stop = stopDe(lang);
    var sinRelleno = function (ws) {
      var llenas = ws.filter(function (w) { return stop.indexOf(w) === -1; });
      return llenas.length ? llenas : ws;
    };
    var nombreDe = Object.create(null);
    centros.forEach(function (c) { if (c && c.slug) nombreDe[c.slug] = sinRelleno(palabras(c.name)); });
    var slugs = [];
    rows.forEach(function (r) {
      var c = (r && r.centro) || "";
      if (c && slugs.indexOf(c) === -1) slugs.push(c);
    });
    if (slugs.length < 2) return rows;
    var veces = Object.create(null);
    slugs.forEach(function (c) {
      (nombreDe[c] || []).filter(function (w, i, a) { return a.indexOf(w) === i; })
        .forEach(function (w) { veces[w] = (veces[w] || 0) + 1; });
    });
    var propias = Object.create(null);
    slugs.forEach(function (c) {
      propias[c] = (nombreDe[c] || []).filter(function (w) {
        return w.length >= 4 && veces[w] === 1 && LUGAR_CUALQUIERA.indexOf(w) === -1;
      });
    });
    var nombrados = Object.create(null), cuantos = 0, niega = false;
    String(q).split(/[.,;:!?()\n]+/).forEach(function (tramo) {
      var dichas = palabras(tramo), frase = " " + sinRelleno(dichas).join(" ") + " ";
      var aqui = slugs.filter(function (c) {
        var entero = (nombreDe[c] || []).join(" ");
        return propias[c].some(function (w) { return dichas.indexOf(w) !== -1; }) ||
          (!!entero && frase.indexOf(" " + entero + " ") !== -1);
      });
      if (aqui.length && dichas.some(function (w) { return NIEGA.indexOf(w) !== -1; })) niega = true;
      aqui.forEach(function (c) { if (!nombrados[c]) { nombrados[c] = true; cuantos++; } });
    });
    if (!niega && !cuantos && apertura) return porApertura(rows, apertura);
    if (niega || !cuantos || cuantos === slugs.length) return rows;
    // each service's own places, filled with its rows at the named center first
    var grupos = Object.create(null);
    rows.forEach(function (r, i) {
      var k = norm((r && r.nombre) || "");
      (grupos[k] = grupos[k] || []).push(i);
    });
    var out = rows.slice(), movida = false;
    Object.keys(grupos).forEach(function (k) {
      var lugares = grupos[k];
      if (!k || lugares.length < 2) return;
      var filas = lugares.map(function (i) { return rows[i]; });
      var suyas = filas.filter(function (r) { return nombrados[r.centro]; });
      var otras = filas.filter(function (r) { return !nombrados[r.centro]; });
      // ...and the same service elsewhere soonest first, by the key the
      // tables sort the next date by (`proximo.sort`; none goes last): the
      // search had left them in its order of popularity, and «Pediatría» at
      // the Maternity on 12 December came above Lakeview tomorrow (usability
      // round 29, J13). Only behind a named center: nothing else moves.
      if (suyas.length) {
        var clave = function (r) { return r && r.proximo && r.proximo.sort ? String(r.proximo.sort) : null; };
        otras = otras.map(function (r, i) { return { r: r, i: i, k: clave(r) }; }).sort(function (a, b) {
          if (a.k == null || b.k == null) return a.k == null && b.k == null ? a.i - b.i : a.k == null ? 1 : -1;
          return a.k < b.k ? -1 : a.k > b.k ? 1 : a.i - b.i;
        }).map(function (x) { return x.r; });
      }
      var orden = suyas.concat(otras);
      lugares.forEach(function (i, n) {
        if (out[i] !== orden[n]) movida = true;
        out[i] = orden[n];
      });
    });
    // ...and the services of one `cluster` (the catalog's family: «Clínica»
    // and every «Medicina general») are equal matches for what the sentence
    // asks: the ones at the named center take the family's first places, the
    // rest keep theirs in order (usability round 37, J4: «médico clínico en
    // el hospital por tos» listed eight Medicina general at the CAPS by the
    // phrase «médico clínico», and the hospital's Clínica 9th). A row at the
    // named center passes only the family's rows whose name matches the
    // sentence's words no better than its own does: «ecografía obstétrica en
    // el CAPS Norte» kept the obstetric one elsewhere above the CAPS's
    // abdominal one (code review of round 37, finding 5).
    var dichasQ = palabrasQuery(q, lang);
    var puntos = function (r) {
      var nombre = prepararCampos({ principal: [(r && r.nombre) || ""] });
      return dichasQ.filter(function (w) { var t = tierPalabra(w, nombre, lang); return t === 0 || t === 1; }).length;
    };
    var familias = Object.create(null);
    out.forEach(function (r, i) {
      var k = r && r.cluster ? String(r.cluster) : "";
      if (k) (familias[k] = familias[k] || []).push(i);
    });
    var antes = out.slice();
    Object.keys(familias).forEach(function (k) {
      var lugares = familias[k];
      if (lugares.length < 2) return;
      var filas = lugares.map(function (i) { return antes[i]; });
      var orden = filas.slice(), nota = filas.map(puntos);
      for (var p = 1; p < orden.length; p++) {
        if (!nombrados[orden[p].centro]) continue;
        for (var j = p; j > 0 && !nombrados[orden[j - 1].centro] && nota[j - 1] <= nota[j]; j--) {
          var f = orden[j]; orden[j] = orden[j - 1]; orden[j - 1] = f;
          var n = nota[j]; nota[j] = nota[j - 1]; nota[j - 1] = n;
        }
      }
      lugares.forEach(function (i, n) {
        if (out[i] !== orden[n]) movida = true;
        out[i] = orden[n];
      });
    });
    return movida ? out : rows;
  }

  /* A sentence that holds every word of a curated phrase of a row («mi papá
     es diabético y tiene una herida en el pie» holds «pie diabético» of
     Podología) finds that row, in any order, next to what its words found:
     the shortened sentence kept «herida» and showed Curaciones alone
     (usability round 16, J5). Only phrases of two or more words that are
     neither filler nor a word of pain or time; a word matches by its
     variants («diabética» ~ «diabético»). `frasesDe(row)` gives the phrases. */
  function porFrases(rows, q, frasesDe, lang) {
    lang = lang || activeLang();
    var dichas = Object.create(null);
    palabrasQuery(q, lang).forEach(function (w) {
      variantes(w, lang).forEach(function (v) { dichas[v] = true; });
    });
    // the sentence's own words of time (tiempoDe): its «al día» never stands
    // for the «día» of a phrase («internación de día»)
    var tiempo = tiempoDe(q, lang);
    function contenido(f) {
      return palabrasQuery(f, lang).filter(function (w) {
        return w.length >= 3 && !/\d/.test(w) && GENERICOS_ES.indexOf(w) === -1 &&
          tiempo.indexOf(w) === -1 && QUIEN_ES.indexOf(w) === -1;
      });
    }
    return (rows || []).filter(function (r) {
      return (frasesDe(r) || []).some(function (f) {
        var ws = contenido(f);
        return ws.length >= 2 && ws.every(function (w) {
          return variantes(w, lang).some(function (v) { return dichas[v]; });
        });
      });
    });
  }

  /* What porFrases found joins what the shortened sentence found, after any
     row whose NAME a word of the sentence says: «me dijeron que vea a un
     diabetólogo» names Diabetología («diabetólogo» ~ «diabetolog»), and the
     three Nutrición rows its «azúcar alta» phrase found came above it
     (usability round 23, J3). A row only a phrase found never outranks the
     service the patient asked for by name; otherwise the phrase rows lead,
     as before. `nombreDe(row)` gives the name.
     Only a word that names a service counts: filler (META), the kind of
     visit («control», «consulta») and the words a score of service names
     share («general», «medicina», «clínica») never promote a row — «necesito
     un control general por el azúcar alta» keeps Nutrición first (review of
     round 23). */
  var NOMBRE_GENERICO_ES = ["general", "generales", "medicina", "clinica", "clinico",
                            "clinicos", "clinicas", "medico", "medica", "medicos", "medicas",
                            "doctor", "doctora", "doctores", "especialista", "especialistas",
                            "atencion", "servicio", "servicios", "centro", "centros", "salud",
                            "consultorio", "consultorios", "hospital", "integral"];
  var NOMBRE_GENERICO_EN = ["general", "medicine", "clinic", "clinical", "doctor", "doctors",
                            "specialist", "care", "service", "services", "center", "centre",
                            "health", "hospital", "checkup", "visit", "consultation"];
  /* Who the sentence asks for and who sent the patient (usability round 25).
     `destino`: the word a referral cue points at — «que me/lo/la vea un/una
     X», «ver a un X», «me mandó / derivó a(l) X», «turno con X», «necesito
     un/una X», «la X que me pidió el médico» — is what the person asks for
     and outranks the other nouns of the sentence. `origen`: whoever said it —
     «la pediatra dijo», «el clínico me mandó», «me derivó la médica a…», «la
     ecografía que me pidió el clínico», «en el trabajo me piden» — is where
     the patient comes from, never where they go. Words as palabrasQuery reads
     them; Spanish itself (enCastellano), no other language: the cues are
     Spanish words. One answer for reducirQuery (which word stands for the
     sentence) and conFrases (which rows lead). A word of pain, of time, of
     who it is for, or the kind of visit is never a destination: «necesito un
     control» asks for nothing.
     `nombra(word)` — the caller's catalogue: does the word name or identify a
     service (a name or a lay word)? After a sending verb the first word that
     does is the destination, along the sentence: «me derivaron con urgencia
     al cardiólogo» is the cardiologist, «con una orden para kinesiología» is
     kinesiología (code review of round 25). Without `nombra` every candidate
     counts. */
  var ARTICULO_ES = ["un", "una", "el", "la", "al", "los", "las", "algun", "alguna", "unos", "unas"];
  var VER_ES = ["vea", "vean", "viera", "vieran", "ver", "verme", "verlo", "verla", "verle",
                "atienda", "atiendan", "revise", "revisen", "consultar", "consulte"];
  // sending: the verbs, and the nouns that say it («una derivación para…»)
  var MANDAR_ES = ["mando", "mandaron", "manda", "mandan",
                   "derivo", "derivaron", "deriva", "derivan", "derivado", "derivada",
                   "envio", "enviaron", "envia", "envian",
                   "derivacion", "interconsulta"];
  // saying, asking and sending: the verbs whose subject is who sent the patient
  var DECIR_ES = ["dijo", "dice", "dijeron", "dicen",
                  "indico", "indica", "indicaron", "indican",
                  "pidio", "pide", "piden", "pidieron",
                  "exige", "exigen", "recomendo", "recomendaron",
                  "sugirio", "receto", "aconsejo", "ordeno",
                  "mando", "mandaron", "manda", "mandan",
                  "derivo", "derivaron", "deriva", "derivan",
                  "envio", "enviaron", "envia", "envian"];
  var TRAMITE_ES = ["turno", "turnos", "cita", "hora", "consulta"];
  var PEDIR_ES = ["necesito", "busco", "preciso", "necesita", "necesitamos"];
  // between the cue and its noun: «me mandó a hacerme una ecografía»
  var HACER_ES = ["hacer", "hacerme", "hacerle", "hacerse", "sacar", "sacarme", "pedir"];
  // how or with what the patient was sent, never where: «con urgencia», «con
  // una orden», «a casa»
  var ADVERBIAL_ES = ["urgencia", "urgente", "urgentemente", "prioridad", "apuro", "prisa",
                      "orden", "ordenes", "derivacion", "receta", "recetas", "nota", "papel",
                      "papeles", "carta", "casa"];
  // where the clause of a sending verb ends
  var CORTE_ES = ["y", "pero", "porque", "que", "aunque", "cuando", "pues"];
  var derivacionVista = { q: null, lang: null, r: { cues: [], origen: [] } };
  // The cues of the sentence, before the catalogue is asked: `cues` — one
  // list of candidate words per cue, in the order of the sentence.
  function derivacionCruda(q, lang) {
    if (derivacionVista.q === q && derivacionVista.lang === lang) return derivacionVista.r;
    var r = { cues: [], origen: [] };
    derivacionVista = { q: q, lang: lang, r: r };
    var t = tokensDe(q), tiempo = tiempoDe(q, lang), STOPW = stopDe(lang);
    var articulo = function (w) { return ARTICULO_ES.indexOf(w) !== -1; };
    var prep = function (w) { return w === "a" || w === "al" || w === "con" || w === "para"; };
    var nombre = function (w) { return !!w && w.length >= 4 && STOPW.indexOf(w) === -1 && META_ES.indexOf(w) === -1; };
    // «necesito un médico urgente»: «médico» asks for no service by name
    var nada = function (w) {
      return /\d/.test(w) || OFICIO_ES.indexOf(w) !== -1 || GENERICOS_ES.indexOf(w) !== -1 ||
        QUIEN_ES.indexOf(w) !== -1 || GRUPO_EDAD_ES.indexOf(w) !== -1 || tiempo.indexOf(w) !== -1 ||
        FRASE_ES.indexOf(w) !== -1;
    };
    // the noun a cue points at, from position j on
    function candidato(j) {
      for (var k = j; k < t.length && k < j + 4; k++) {
        var w = t[k];
        if (STOPW.indexOf(w) !== -1 || META_ES.indexOf(w) !== -1 || HACER_ES.indexOf(w) !== -1 ||
            w.length < 3) continue;
        // «necesito un médico de cabecera», «un médico de familia»: the
        // doctor word says no service, the word after its «de» does (usability
        // round 42, F2: the cue pointed at nothing and the Telemedicina link
        // stood for the sentence). «el médico de mi hijo» says whose, not what.
        // An article may follow the «de»: «médico de la familia», «médico del
        // corazón» (review of round 42, finding 6).
        var de = t[k + 1] === "del" ? t[k + 2] : t[k + 1] === "de" ? t[k + 2] : null;
        if (t[k + 1] === "de" && articulo(de)) de = t[k + 3];
        if (OFICIO_ES.indexOf(w) !== -1 && de && nombre(de) && !nada(de)) return de;
        return nada(w) ? null : w;
      }
      return null;
    }
    function cue(ws) {
      ws = ws.filter(function (w, i) { return w && ws.indexOf(w) === i; });
      if (ws.length) r.cues.push(ws);
    }
    function origen(w) {
      if (nombre(w) && GENERICOS_ES.indexOf(w) === -1 && tiempo.indexOf(w) === -1 &&
          r.origen.indexOf(w) === -1) r.origen.push(w);
    }
    t.forEach(function (w, i) {
      var j = i + 1, k;
      if (VER_ES.indexOf(w) !== -1) {
        // «que lo vea una nutricionista», «ver a un cirujano», «consultar con
        // un cardiólogo»: an article must follow («quiero ver resultados» asks
        // for no one)
        if (t[j] === "a" || t[j] === "con") j++;
        if (articulo(t[j])) cue([candidato(j + 1)]);
      }
      if (MANDAR_ES.indexOf(w) !== -1) {
        // «me derivó la pediatra a la nutricionista»: who, then where
        if (articulo(t[j]) && prep(t[j + 2] || "")) { origen(t[j + 1]); j += 2; }
        // every «a / al / con / para …» of the clause is a candidate, in
        // order; how the patient was sent is none
        var vistos = [];
        for (k = j; k < t.length && k < i + 12 && CORTE_ES.indexOf(t[k]) === -1; k++) {
          if (!prep(t[k])) continue;
          var c = candidato(k + 1);
          if (c && ADVERBIAL_ES.indexOf(c) === -1) vistos.push(c);
        }
        cue(vistos);
      }
      if (TRAMITE_ES.indexOf(w) !== -1 && t[j] === "con") cue([candidato(j + 1)]);
      if (PEDIR_ES.indexOf(w) !== -1 && /^(un|una|algun|alguna)$/.test(t[j] || "")) cue([candidato(j + 1)]);
      // «en la guardia me vendaron y me dijeron traumatólogo»: a verb of saying
      // with its person and no «que» says where the patient goes — the
      // sentence listed the Guardia, where the patient already was, alone
      // (usability round 45, J2). «me recomendaron control» says no service
      // (candidato), «me dijo la pediatra que…» names who sent (origen).
      // Only the noun right after the verb, at most an article or «a/al»
      // between: «me dijeron en la guardia que…» names where it was said,
      // not where to go (review of round 45, R1), and «y me dijo la pediatra
      // que lo vea un neumonólogo» names who said it (R2).
      if (DECIR_ES.indexOf(w) !== -1 && MANDAR_ES.indexOf(w) === -1 &&
          /^(me|le|nos|te|les)$/.test(t[i - 1] || "")) {
        var p = j, art = !!t[p] && (articulo(t[p]) || t[p] === "a");
        if (art) p++;
        if (nombre(t[p]) && CORTE_ES.indexOf(t[p]) === -1 && t[p] !== "desde") {
          if (t[p + 1] !== "que") cue([candidato(p)]);
          else if (art) origen(t[p]);
        }
      }
      if (DECIR_ES.indexOf(w) !== -1) {
        k = i - 1;
        while (k >= 0 && /^(me|le|nos|te|lo|la|les|ya)$/.test(t[k])) k--;
        var plural = /n$/.test(w);
        if (k >= 0 && t[k] === "que") {
          // «la ecografía que me pidió el clínico»: what was asked for comes
          // before «que», who asked comes after the verb — the word before
          // «que» is never the source
          var x = t[k - 1];
          if (nombre(x) && !nada(x) && ADVERBIAL_ES.indexOf(x) === -1) cue([x]);
          if (/^(el|la|mi|los|las|mis|su)$/.test(t[i + 1] || "")) origen(t[i + 2]);
        } else if (k < 0 && /^(el|la|mi)$/.test(t[i + 1] || "") && t[i + 3] === "que") {
          // «me dijo la pediatra que lo vea una nutricionista»
          origen(t[i + 2]);
        } else if (k === 0 && !plural) {
          // «pediatra dijo que…»
          origen(t[0]);
        } else if (k >= 1) {
          // the grammatical subject, right before the verb: «la pediatra
          // dijo», «el clínico me mandó», «mi médica ya me derivó», «los
          // médicos me dijeron». «me salió un lunar y me recomendaron
          // control»: nobody is named, the lunar sent no one.
          var det = t[k - 1];
          var lugar = function (p) { return /^(en|de|desde)$/.test(t[p] || ""); };
          if (plural ? /^(los|las|mis|sus)$/.test(det) || (/^(el|la|mi)$/.test(det) && lugar(k - 2))
                     : /^(el|la|mi|un|una|su)$/.test(det)) origen(t[k]);
          // a place that asks, with one word between: «en el trabajo nuevo me
          // piden el carnet» — the job asks, it is not what the person looks for
          else if (k >= 3 && nombre(t[k]) && /^(el|la|mi)$/.test(t[k - 2]) && lugar(k - 3)) origen(t[k - 1]);
          // Said in several pieces, every piece is the place: «en el trabajo
          // nuevo en la cocina de un geriátrico me piden…» left «trabajo» as
          // the sentence's own word and Trabajo Social followed the vaccines
          // (usability round 25, J9). Only a run of pieces that OPENS its
          // clause with «en/desde» is the place: in «la ecografía de la
          // tiroides en el trabajo me piden» the piece before the job says
          // what is needed, and stays in the query.
          var fin = k, piezas = [];
          for (var b = k - 2; b >= 0 && CORTE_ES.indexOf(t[fin]) === -1; b--) {
            if (CORTE_ES.indexOf(t[b]) !== -1) break;
            if (!lugar(b) || !/^(el|la|mi|un|una)$/.test(t[b + 1])) continue;
            var sobra = fin - (b + 2);
            if (sobra < 0 || sobra > 1 || (sobra === 1 && !nombre(t[fin]))) break;
            piezas.push(b);
            fin = b - 1;
            if (fin < 0) break;
          }
          var abre = piezas.length && /^(en|desde)$/.test(t[piezas[piezas.length - 1]]) &&
            (fin < 0 || CORTE_ES.indexOf(t[fin]) !== -1);
          if (abre) piezas.forEach(function (p) { origen(t[p + 2]); });
        }
      }
    });
    return r;
  }
  // Someone else asks for the thing or sent the patient: the sentence names
  // them («en el trabajo…», `origen`) or only says so («me piden la libreta»).
  // Spanish itself, as derivacionDe.
  function pedidoDeOtro(q, lang) {
    q = String(q == null ? "" : q);
    lang = lang || activeLang();
    if (!enCastellano(lang)) return false;
    if (derivacionDe(q, lang).origen.length > 0) return true;
    return tokensDe(q).some(function (w) { return DECIR_ES.indexOf(w) !== -1; });
  }
  function derivacionDe(q, lang, nombra) {
    q = String(q == null ? "" : q);
    lang = lang || activeLang();
    var r = { destino: [], origen: [] };
    if (!enCastellano(lang)) return r;
    var cruda = derivacionCruda(q, lang);
    r.origen = cruda.origen.slice();
    cruda.cues.forEach(function (ws) {
      for (var i = 0; i < ws.length; i++) {
        // whoever sent the patient is never also where they go
        if (r.origen.indexOf(ws[i]) !== -1 || (nombra && !nombra(ws[i]))) continue;
        // nor is the building: «me duele la muela y me mandaron al hospital»
        // asks for no service by name, and with Odontología at a CAPS it
        // listed the hospital (code review before round 26). The cue falls to
        // its next word, and with none the sentence says what it says.
        if (LUGAR_ES.indexOf(ws[i]) !== -1) continue;
        if (r.destino.indexOf(ws[i]) === -1) r.destino.push(ws[i]);
        return;
      }
    });
    return r;
  }

  // the tiers of a word that names or identifies a row: a word of its name,
  // or the start of a word of its description (a lay word)
  function identifica(tier) { return tier === 0 || tier === 1 || tier === 3; }
  // the endings of a word for a professional, accents folded: es/pt/it
  // «nutricionista», «cardiólogo/a», «pediatra»; fr «dentiste», «cardiologue»,
  // «pédiatre»; de «Kinderarzt», «Kardiologin»; en «dentist», «cardiologist»,
  // «pediatrician». «especialista», «specialist» and the doctor words are
  // NOMBRE_GENERICO and never reach it.
  var PROFESION = /(?:istas?|istes?|ists?|olog[oa]s?|ologues?|iatras?|iatres?|icians?|arzt|arztin|ologe|ologin)$/;
  function conFrases(rows, frases, q, nombreDe, lang, camposDe) {
    rows = rows || [];
    if (!frases || !frases.length) return rows;
    lang = lang || activeLang();
    // the word after a referral cue names its row by any of its fields:
    // «que me vea un cirujano» is Cirugía by its lay word, and no row a
    // phrase of the sentence found («piedras en la vesícula») goes above it
    // (round 25). `camposDe(row)` gives the fields the search reads; the word
    // must identify one of the rows in hand (derivacionDe).
    var campos = new Map();
    var camposFila = function (r) {
      if (!campos.has(r)) campos.set(r, prepararCampos(camposDe(r)));
      return campos.get(r);
    };
    var pedido = camposDe ? derivacionDe(q, lang, function (w) {
      return rows.concat(frases).some(function (r) { return identifica(tierPalabra(w, camposFila(r), lang)); });
    }) : { destino: [], origen: derivacionDe(q, lang).origen };
    var fuera = lang === "en"
      ? META_EN.concat(NOMBRE_GENERICO_EN)
      : META_ES.concat(GENERICOS_ES, tiempoDe(q, lang), QUIEN_ES, NOMBRE_GENERICO_ES, pedido.origen);
    var ws = palabrasQuery(q, lang).filter(function (w) {
      return w.length >= 4 && fuera.indexOf(w) === -1;
    });
    var profesiones = ws.filter(function (w) { return PROFESION.test(w); });
    var nombrados = [], resto = [];
    rows.forEach(function (r) {
      var c = prepararCampos({ principal: [nombreDe(r)] });
      var dice = ws.some(function (w) {
        var t = tierPalabra(w, c, lang);
        return t != null && t <= 1;
      });
      if (!dice && pedido.destino.length) {
        dice = pedido.destino.some(function (w) { return identifica(tierPalabra(w, camposFila(r), lang)); });
      }
      // A word for the professional («nutricionista», «kinesióloga»,
      // «dentist») names the service it identifies, as its name would: «tengo
      // el colesterol alto y quiero una nutricionista en la salita de
      // Valeria» listed Medicina general, by its phrase «colesterol alto»,
      // above Nutrición (usability round 29, J10).
      if (!dice && camposDe) {
        dice = profesiones.some(function (w) { return identifica(tierPalabra(w, camposFila(r), lang)); });
      }
      (dice ? nombrados : resto).push(r);
    });
    var extra = frases.filter(function (r) { return nombrados.indexOf(r) === -1 && resto.indexOf(r) === -1; });
    return nombrados.concat(extra, resto);
  }

  /* Typed, «dia» is also the start of «Diabetología» — a word start in a
     name, the best class — so in «quiero ponerme la antitetánica porque no sé
     si la tengo al día» it stood for the whole sentence over the vaccine,
     which only a keyword holds (usability round 24, J2). The prefix match
     stays («dia» alone is «diabetes» being typed); a sentence that says
     «al día» stops reading «día» as what. */
  // «día» says when only after one of these («al día», «por día», «ese día»,
  // «un día»), in «hoy en día», «todo el día», and before a date («el día
  // lunes», «el día 15», «el día de mañana»).
  var ANTES_DE_DIA_ES = ["al", "por", "cada", "ese", "este", "aquel", "un", "algun", "otro",
                         "mismo", "buen", "primer", "ultimo"];
  var FECHA_ES = ["lunes", "martes", "miercoles", "jueves", "viernes", "sabado", "domingo",
                  "hoy", "manana", "siguiente", "anterior", "que"];
  function diaEsTiempo(todas, i) {
    var prev = todas[i - 1] || "", prev2 = todas[i - 2] || "", sig = todas[i + 1] || "";
    // «hospital de día», «pastilla del día después»: a thing's own name
    if (prev === "de" || prev === "del") return false;
    if (ANTES_DE_DIA_ES.indexOf(prev) !== -1) return true;
    if (prev === "en" && prev2 === "hoy") return true;
    var fecha = /^\d+$/.test(sig) || FECHA_ES.indexOf(sig) !== -1 ||
      (sig === "de" && /^(hoy|manana|ayer|la|el|mi|tu|su)$/.test(todas[i + 2] || ""));
    if (prev === "el") return prev2 === "todo" || prev2 === "durante" || fecha;
    return fecha && /^\d+$|^(lunes|martes|miercoles|jueves|viernes|sabado|domingo)$/.test(sig);
  }
  /* The words of time of THIS query: TIEMPO_ES, plus «día» when every «día»
     of the sentence says when. Anywhere else «día» is a word of what — the
     rule that held before round 24: «hospital del día», «centro terapéutico
     de día», «pastilla del día después», «pastilla día» keep it (code review
     of round 24; the first cut took «día» out unless a short list of place
     words came before it). One answer for sinTiempo, reducirQuery, porFrases
     and conFrases, from the tokens palabrasQuery reads, kept for the query in
     hand: the four are asked about the same sentence in a row. */
  /* «hace rato que no me hago un chequeo y quiero que me vea un clínico en el
     hospital»: «rato» is a piece of «laboratorio» and «preoperatorio», so it
     counted as a word of what, and the one row that held it with the others
     (Oncología) stood for the sentence (before usability round 26). It says
     how long only after one of these («hace rato», «un rato», «al rato»,
     «hace un buen rato», «todo el rato», «a cada rato»); typed alone it still
     searches, and the lists are Spanish words — Portuguese rides on these
     rules and there «um rato» is a mouse. */
  var RATO_ES = ["rato", "ratito", "ratos"];
  var ANTES_DE_RATO_ES = ["hace", "un", "al", "buen", "largo", "mucho", "tanto", "poco", "cada",
                          "ese", "este", "algun", "otro", "bastante", "a"];
  function ratoEsTiempo(todas, i) {
    var prev = todas[i - 1] || "", prev2 = todas[i - 2] || "";
    return ANTES_DE_RATO_ES.indexOf(prev) !== -1 || (prev === "el" && prev2 === "todo");
  }
  /* «tengo tos y algo de fiebre hace tres días, quiero que me vea un médico
     sin turno en Ostende»: «tres» sits in the curated phrase «bebé menor de
     tres meses con fiebre» of two rows, so the group «tos fiebre tres» was
     the largest one with the fewest results, and the sentence listed only
     those two — the walk-ins at Ostende that «tos fiebre ostende» finds were
     lost (usability round 40, J2). The word between a word that says how long
     (NINO_DE `hace`: «hace», «desde», «durante», «llevo»…) and a unit of time
     that is counted is how much time, a word of when like the unit: «hace
     tres días», «llevo dos semanas», «desde hace unos meses». A digit never
     got this far (reducirQuery). Counted: a unit whose singular and plural
     are both words of time or of an age («día/días», «semana/semanas»,
     «mes/meses», «año/años») — never «mañana», «hoy» or a weekday, so
     «dentista en valeria mañana» keeps its place (code review of round 40,
     4: the `hace` list holds «en», «por», «hasta», which lead an amount
     only before a counted unit, «en tres días», «por dos semanas»). */
  function cuantoDura(todas, i) {
    var L = NINO_DE.es, sig = todas[i + 1] || "", w = todas[i];
    if (!/^[a-zà-ÿ]+$/.test(w) || L.hace.indexOf(w) !== -1) return false;
    if (L.hace.indexOf(todas[i - 1] || "") === -1) return false;
    var unidades = TIEMPO_ES.concat("dia").concat(L.anos, L.meses);
    if (unidades.indexOf(sig) === -1) return false;
    return [sig + "s", sig + "es", sig.slice(0, -1), sig.slice(0, -2)].some(function (u) {
      return u !== sig && unidades.indexOf(u) !== -1;
    });
  }
  var tiempoVisto = { q: null, es: true, lista: TIEMPO_ES };
  function tiempoDe(q, lang) {
    q = String(q == null ? "" : q);
    // «rato» only where the sentence is Spanish: «este rato me mordeu a mão»
    // lost its mouse (code review before round 26)
    var es = enCastellano(lang || activeLang());
    if (tiempoVisto.q === q && tiempoVisto.es === es) return tiempoVisto.lista;
    var todas = tokensDe(q), visto = Object.create(null);
    todas.forEach(function (w, i) {
      var rato = es && RATO_ES.indexOf(w) !== -1;
      var cuanto = es && cuantoDura(todas, i);
      if (w !== "dia" && !rato && !cuanto) return;
      // a word of time only when every one of its uses in the sentence is
      var cuando = cuanto || (rato ? ratoEsTiempo(todas, i) : diaEsTiempo(todas, i));
      visto[w] = visto[w] === false ? false : cuando;
    });
    var mas = Object.keys(visto).filter(function (w) { return visto[w]; });
    tiempoVisto = { q: q, es: es, lista: mas.length ? TIEMPO_ES.concat(mas) : TIEMPO_ES };
    return tiempoVisto.lista;
  }

  // what may stand between «a» and its time word: «a la tarde», «a las 10»
  // («a el» is no Spanish — it is «al»: «hepatitis a el lunes» is hepatitis A)
  var ARTICULO_DE_TIEMPO = ["la", "las"];
  function sinTiempo(q, lang) {
    lang = lang || activeLang();
    if (lang === "en") return null;
    var words = palabrasQuery(q, lang);
    var tiempo = tiempoDe(q, lang);
    // The preposition that introduces a time word goes with it: «…control
    // general, a la tarde» kept «a» as its last word, which the matcher reads
    // as a word still typed — «Anticoncepción» (usability round 43, J4). Read
    // on the sentence's own words, an article between («a la tarde», «à
    // tarde»): any other letter names something — «hepatitis b el lunes»,
    // «vitamina d por la mañana» (code review of round 43, finding 1).
    var todas = tokensDe(q), lleva = {};
    todas.forEach(function (w, i) {
      if (w !== "a") return;
      var j = i + 1;
      while (ARTICULO_DE_TIEMPO.indexOf(todas[j]) !== -1) j++;
      if (tiempo.indexOf(todas[j]) !== -1) lleva[i] = true;
    });
    // `words` keeps the sentence's order: each word is found at or after the last
    var k = 0;
    var resto = words.filter(function (w) {
      while (k < todas.length && todas[k] !== w) k++;
      var suya = k < todas.length && lleva[k];
      k++;
      return tiempo.indexOf(w) === -1 && !suya;
    });
    // what is left must say what: «turno martes 15» leaves a bare number
    var dice = resto.some(function (w) { return /[a-zà-ÿ]{3,}/.test(w); });
    return dice && resto.length < words.length ? resto.join(" ") : null;
  }

  /* The places a sentence says no to: a word of place (LUGAR_ES) that a word
     of refusal (NIEGA) governs in its own clause, with only the clause's
     articles and prepositions between them («…de la salita de ostende, no el
     del hospital»). The search reads them as places refused, never as places
     asked for: «hospital» stood for the sentence over «ostende» and listed
     the hospital's Traumatología alone (usability round 41, J5). A place
     the sentence also names with no refusal stays a word; «sin turno en el
     hospital» refuses the appointment, not the hospital.
     A place left open is no place either: «puedo ir a cualquier centro»
     kept «centro» among the words, and the one row whose lay words say
     «centro cultural» stood for the sentence alone — no paediatrics for a
     child with fever (usability round 45, J1). After «cualquier(a)» the
     building words (LUGAR_ES) and the words of a centre's name
     (LUGAR_CUALQUIERA: «centro», «salud») are left out the same way; a
     service word stays («cualquier clínico», review of round 45, R3).
     «cualquier» is read in Spanish only, as the place words (LUGAR_ES). */
  function lugaresNegados(q, lang) {
    if (lang === "en") return [];
    var STOPW = stopDe(lang), no = Object.create(null), si = Object.create(null);
    // a place word only: «cualquier clínico» keeps «clinico», Clínica
    // médica's word (review of round 45, R3)
    var esLugar = function (w, abierto) {
      return LUGAR_ES.indexOf(w) !== -1 || (abierto && LUGAR_CUALQUIERA.indexOf(w) !== -1);
    };
    String(q == null ? "" : q).split(/[.,;:!?()\n]+/).forEach(function (tramo) {
      var ws = tokensDe(tramo), negado = Object.create(null);
      ws.forEach(function (w, i) {
        var abierto = /^cualquiera?$/.test(w);
        if (NIEGA.indexOf(w) === -1 && !abierto) return;
        var j = i + 1;
        while (j < ws.length && STOPW.indexOf(ws[j]) !== -1) j++;
        if (j < ws.length && esLugar(ws[j], abierto)) negado[j] = true;
      });
      ws.forEach(function (w, i) {
        if (!negado[i] && !esLugar(w, true)) return;
        if (negado[i]) no[w] = true; else si[w] = true;
      });
    });
    return Object.keys(no).filter(function (w) { return !si[w]; });
  }

  // how many words enter the groups, and how many groups are checked with the
  // caller's search before the single word stands
  var POOL_MAX = 8, CONFIRMAR_MAX = 3;
  function reducirQuery(q, contar, lang, mas) {
    lang = lang || activeLang();
    if (mas) mas.tambien = null;
    var words = palabrasQuery(q, lang);
    if (words.length < 2) return null;
    // «obra social» in a sentence says how the patient pays, never what: its
    // «social» beat «papanicolaou» on fewer hits and «no tengo obra social»
    // found Trabajo Social (usability round 21, J2)
    if (lang !== "en") {
      words = words.filter(function (w, i) {
        var obra = /^obras?$/.test(w) && /^social(es)?$/.test(words[i + 1] || "");
        var social = /^social(es)?$/.test(w) && /^obras?$/.test(words[i - 1] || "");
        return !obra && !social;
      });
      if (!words.length) return null;
    }
    // the same piece is counted at most once: the pairs below ask again
    // (a Map and prototype-less objects: the keys are words a person typed,
    // «constructor» among them)
    var contado = new Map(), contar0 = contar;
    contar = function (s) {
      if (!contado.has(s)) contado.set(s, contar0(s));
      return contado.get(s);
    };
    var cuantos = function (c) { return typeof c === "number" ? c : (c && c.n) || 0; };
    var utiles = [], datos = Object.create(null), mejor = null, generico = null, oficio = null, fuente = null,
        lugar = null, todo = null;
    var tiempo = lang !== "en" ? tiempoDe(q, lang) : [];
    var pedido = derivacionDe(q, lang);
    var negados = lugaresNegados(q, lang);
    words.forEach(function (w) {
      // a place the sentence says no to («…de ostende, no el del hospital»)
      // never stands for it (usability round 41, J5)
      if (negados.indexOf(w) !== -1) return;
      // a number or a two-letter piece («79», «de») matches an address or a
      // timetable by accident, never a service
      if (utiles.indexOf(w) !== -1 || w.length < 3 || /\d/.test(w)) return;
      // in a sentence «mamá», «abuelo», «nieto» say who it is for, not what
      // («mi mamá tiene problemas de memoria» reached Mamografía, usability
      // study 2026-11-26); typed alone they still search as always
      if (lang !== "en" && QUIEN_ES.indexOf(w) !== -1) return;
      // a word of time («martes», «mañana», «hoy») says when, never what: it
      // only matches a timetable, so in a sentence it reads with no other
      // word — read together, «pediatra el martes» kept the one pediatrician
      // whose hours say Tuesday and lost the other five (usability round 13)
      if (lang !== "en" && tiempo.indexOf(w) !== -1) return;
      var c = contar(w);
      var n = cuantos(c);
      if (!n) return;
      // a plain count ranks every word alike; an object without a tier
      // (matched only a center's address) ranks last
      var tier = typeof c === "number" ? 0 : c.tier == null ? 9 : c.tier;
      // a word of the name, first or not (tiers 0 and 1), is one class:
      // «control» opens many names, «mujer» closes one — fewer hits decides;
      // a piece inside a name word («años» in «niño sano») is no better than
      // a description (demo catalog, 2026-11-26), so tiers 2-5 are one class
      // A piece inside a word (tiers 2 and 4: «frío» inside «resfrío») ranks
      // after the start of a word in a description (tier 3: «muela» in
      // «dolor de muela»): with one class, «frío» won on fewer hits and the
      // child's toothache found only Telemedicina (usability round 16, J1).
      if (tier <= 1) tier = 0;
      else if (tier === 3) tier = 1;
      else if (tier !== 9) tier = 1.5;
      // a word found only in a person's name ranks after a description: in
      // «con la cabeza a mil, busco psicólogo» the sentence asks for the
      // psychologist, not Milagros (usability study 2026-11-28, round 9)
      if (c && c.persona && tier !== 9) tier = 2;
      utiles.push(w);
      // «dolor» says that it hurts, the other word says where: it joins the
      // others and stands for the sentence alone only when no other word
      // finds anything («me duele mucho la cabeza» with no «cabeza» in the
      // catalogue still shows what «dolor» finds)
      var cand = { w: w, n: n, tier: tier, i: utiles.length - 1,
                   filas: c && c.filas ? (c.filas instanceof Set ? c.filas : new Set(c.filas)) : null,
                   // the rows whose own curated word or name this word is
                   // (filasEnteras, usability round 51)
                   enteras: c && c.enteras ? (c.enteras instanceof Set ? c.enteras : new Set(c.enteras)) : null };
      datos[w] = cand;
      if (lang !== "en" && GENERICOS_ES.indexOf(w) !== -1) {
        cand.generico = true;
        if (!generico || tier < generico.tier || (tier === generico.tier && n <= generico.n)) generico = cand;
        return;
      }
      // «el médico me dijo que me vea un cirujano»: «médico» says who sent
      // the patient, the other word says where — it opens every general
      // practitioner and beat «cirujano» (usability round 21, author's check);
      // alone it still searches. The same for whoever the sentence says sent
      // the patient («la pediatra dijo que lo vea una nutricionista»,
      // derivacionDe, round 25).
      if (lang !== "en" && (OFICIO_ES.indexOf(w) !== -1 || pedido.origen.indexOf(w) !== -1)) {
        cand.oficio = true;
        if (!oficio || n <= oficio.n) oficio = cand;
        if (OFICIO_ES.indexOf(w) === -1 && (!fuente || n <= fuente.n)) fuente = cand;
        return;
      }
      // «hace un rato largo que no voy al clínico del hospital»: the building
      // narrows a word that says what when one row holds both, and never
      // stands for the sentence over it — where no clinic is at the hospital
      // the sentence listed the whole hospital (before usability round 26).
      // With no other word it still does. It gives way ONLY to a word that
      // says a service by the start of a word of its name or its description:
      // a piece inside a word («habilitación» in «rehabilitación»: «tengo que
      // pedir la habilitación en el hospital» showed Kinesiología alone) and
      // a person's name («llegué de milagro al hospital» → Milagros) leave
      // the sentence as it read before — `todo`, the best word of them all
      // (code review before round 26).
      if (!todo || tier < todo.tier || (tier === todo.tier && n <= todo.n)) todo = cand;
      if (lang !== "en" && LUGAR_ES.indexOf(w) !== -1) {
        if (!lugar || n <= lugar.n) lugar = cand;
        return;
      }
      if (!mejor || tier < mejor.tier || (tier === mejor.tier && n <= mejor.n)) mejor = cand;
    });
    if (!utiles.length) return null;
    if (lugar && !(mejor && mejor.tier <= 1)) mejor = todo;
    // The rows of each word, when the caller's `contar` gives them (`filas`):
    // words that share no row find nothing together, so that search is never
    // run — a sentence of twelve words costs its words and a handful of
    // checks, not a search per pair (code review of round 25).
    var comunes = function (ws) {
      var sets = [];
      for (var i = 0; i < ws.length; i++) {
        if (!datos[ws[i]].filas) return null;
        sets.push(datos[ws[i]].filas);
      }
      sets.sort(function (a, b) { return a.size - b.size; });
      var out = new Set();
      sets[0].forEach(function (r) {
        for (var j = 1; j < sets.length; j++) if (!sets[j].has(r)) return;
        out.add(r);
      });
      return out;
    };
    // 1 when a row the group's words share has at least one of them as its
    // own whole curated word or its name (the caller's `enteras`); 0 when
    // every word only sits inside the shared rows' phrases, or the caller
    // gives no `enteras` (then every group ties, as before)
    var anclada = function (ws) {
      var filas = comunes(ws);
      if (!filas || !filas.size) return 0;
      for (var k = 0; k < ws.length; k++) {
        var e = datos[ws[k]].enteras;
        if (!e || !e.size) continue;
        var hay = false;
        filas.forEach(function (r) { if (!hay && e.has(r)) hay = true; });
        if (hay) return 1;
      }
      return 0;
    };
    var juntasHallan = function (ws) {
      var c = comunes(ws);
      return c && !c.size ? 0 : cuantos(contar(ws.join(" ")));
    };
    // the kind of visit («control», «consulta») stays out of the words read
    // together first: with it, «clínico en Harbor Ave. para un control» kept
    // the clinic's check-ups and lost its general practitioner (round 12)
    if (lang !== "en") {
      var sinVisita = utiles.filter(function (w) { return VISITA_ES.indexOf(w) === -1; });
      if (sinVisita.length > 1 && sinVisita.length < utiles.length && juntasHallan(sinVisita)) {
        return sinVisita.join(" ");
      }
    }
    if (utiles.length > 1 && utiles.length < words.length && juntasHallan(utiles)) return utiles.join(" ");
    // All the words together find nothing: the LARGEST group of them that
    // one row holds together — «carnet vacunas» out of «en el trabajo nuevo
    // me piden el carnet de vacunas…» — whichever words make it. Until round
    // 25 only the pairs of the best single word were tried, so the sentence's
    // incidental noun («trabajo»: a name, one hit) stood for it alone.
    // Among groups: the one with the word the sentence asks for
    // (derivacionDe), then the larger one, then the one that needs no word of
    // pain, then the most specific words (names before descriptions), then
    // the fewest results, then the later words (words of time never got this
    // far).
    // Who sent the patient stands for the sentence before a bare word of pain
    // or of the kind of visit («la pediatra me pidió un control»): it gives
    // way only to a word that says what.
    var base = mejor || fuente || generico || oficio;
    // What the sentence asks for by a referral cue: a word that names or
    // identifies a service here — a word of a name, or the start of a word of
    // a description (a lay word). «con urgencia», «con una orden» are passed
    // over for the next word of the clause that does (derivacionDe).
    var pedidas = derivacionDe(q, lang, function (w) {
      var d = datos[w];
      return !!d && !d.generico && !d.oficio && d.tier <= 1;
    }).destino;
    var grupo = null;
    if (utiles.length > 2) {
      // «médico» narrows nothing: «cirujano médico» pairs with every general
      // practitioner (code review of round 20); it joins only when it is all
      // the sentence has
      var pool = utiles.filter(function (w) { return base.oficio || !datos[w].oficio; });
      if (pool.length > POOL_MAX) {
        pool = pool.slice().sort(function (a, b) {
          return (pedidas.indexOf(b) !== -1) - (pedidas.indexOf(a) !== -1) ||
            datos[a].tier - datos[b].tier || datos[a].n - datos[b].n;
        }).slice(0, POOL_MAX).sort(function (a, b) { return datos[a].i - datos[b].i; });
      }
      // A group is counted whether or not it may win: the pair a loose word
      // of pain makes («dolor codo» beside a best word that names a service)
      // never stands for the sentence, and still grows into the group that
      // does («dolor codo heridas», code review of round 25).
      var hallados = Object.create(null), candidatos = [];
      var conFilas = pool.every(function (w) { return !!datos[w].filas; });
      var nivel = pool.map(function (w) { return [w]; });
      while (nivel.length) {
        var sig = [];
        nivel.forEach(function (ws) {
          var desde = pool.indexOf(ws[ws.length - 1]) + 1;
          pool.slice(desde).forEach(function (w) {
            var junto = ws.concat(w);
            // every smaller group inside it must already be one
            if (junto.length > 2 && !junto.every(function (_, k) {
              return hallados[junto.filter(function (_, j) { return j !== k; }).join(" ")];
            })) return;
            // with the rows of each word in hand the group is the rows they
            // share; the search itself is run once, on the group that wins
            var n = conFilas ? comunes(junto).size : cuantos(contar(junto.join(" ")));
            if (!n) return;
            hallados[junto.join(" ")] = true;
            sig.push(junto);
            // «dolor» with where it hurts sits together in one row: «me duele
            // el codo … ni tirar de la red» kept «red» alone and found Trabajo
            // Social's «redes de cuidado», while «duele codo» finds
            // Traumatología (usability round 20, c2). A best word that names a
            // service («herida» → Curaciones) is never left out for it, and
            // the kind of visit («control») never makes such a pair.
            var conDolor = junto.some(function (x) { return datos[x].generico; });
            var suelto = conDolor && junto.indexOf(base.w) === -1;
            if (suelto && (base.tier <= 0 || junto.some(function (x) { return VISITA_ES.indexOf(x) !== -1; }) ||
                junto.every(function (x) { return datos[x].generico; }))) return;
            candidatos.push({
              ws: junto, n: n, suelto: suelto ? 1 : 0, anclada: anclada(junto),
              pedida: junto.some(function (x) { return pedidas.indexOf(x) !== -1; }) ? 1 : 0,
              tier: junto.reduce(function (s, x) { return s + datos[x].tier; }, 0),
              pos: junto.reduce(function (s, x) { return s + datos[x].i; }, 0)
            });
          });
        });
        nivel = sig;
      }
      // a larger group wins, except over the word the sentence asks for:
      // «…y el médico me dijo que me vea un cirujano» never trades «cirujano»
      // for two words about the stones. And a group anchored in a row they
      // share — one of its words IS that row's own curated word or its name
      // — beats a larger group whose words all sit inside longer phrases:
      // «tiroides hipotiroidismo», Endocrinología's own words, beat «control
      // cae dosis pastilla», which only the Guardia's emergency phrases hold,
      // by chance («está fuera de control», «cara caída», «sobredosis»,
      // «tomó muchas pastillas»; usability round 51, J3).
      candidatos.sort(function (a, b) {
        return b.pedida - a.pedida || b.anclada - a.anclada || b.ws.length - a.ws.length || a.suelto - b.suelto ||
          a.tier - b.tier || a.n - b.n || b.pos - a.pos;
      });
      for (var g = 0; g < candidatos.length && g < CONFIRMAR_MAX && !grupo; g++) {
        // counted from the rows the words share: the caller's own search has
        // the last word (a phrase a row excludes, an age filter)
        if (!conFilas || cuantos(contar(candidatos[g].ws.join(" ")))) grupo = candidatos[g];
      }
    }
    if (grupo && (grupo.pedida || !pedidas.length)) {
      // The word that names a service and is left out of the group is still
      // searched, after it: «mi papá es diabético y tiene una herida en el
      // pie» reads «diabético pie» (Podología) and keeps Curaciones, which
      // «herida» names. `mas.tambien` tells the caller; nothing to add when a
      // referral cue said what the sentence asks for.
      if (mas && !pedidas.length && mejor && mejor.tier === 0 && grupo.ws.indexOf(mejor.w) === -1) {
        mas.tambien = mejor.w;
      }
      return grupo.ws.join(" ");
    }
    // the word asked for stands alone before any other («…que lo vea una
    // nutricionista»: never «pediatra», who sent the child); the later one
    // when the sentence has two
    if (pedidas.length) return pedidas[pedidas.length - 1];
    return base.w;
  }

  // ---- "quizás quisiste decir…" (Google-style did-you-mean) ----------------

  /* Distancia de edición entre dos strings ya normalizados: Levenshtein plus
     the swap of two adjacent letters as ONE edit (optimal string alignment).
     A swap is the commonest slip on a phone keyboard: «clincia», «vacnua»
     reach clínica / vacuna within a tolerance of one (usability round 56,
     review R1), while «callos» is still two edits from «colpos». */
  function distancia(a, b) {
    if (a === b) return 0;
    var m = a.length, n = b.length;
    if (!m) return n;
    if (!n) return m;
    var prev2 = [], prev = [], cur = [], i, j;
    for (j = 0; j <= n; j++) prev[j] = j;
    for (i = 1; i <= m; i++) {
      cur[0] = i;
      var ca = a.charAt(i - 1);
      for (j = 1; j <= n; j++) {
        var cb = b.charAt(j - 1);
        var d = Math.min(prev[j] + 1, cur[j - 1] + 1,
          prev[j - 1] + (ca === cb ? 0 : 1));
        if (i > 1 && j > 1 && ca === b.charAt(j - 2) && a.charAt(i - 2) === cb && ca !== cb) {
          d = Math.min(d, prev2[j - 2] + 1);
        }
        cur[j] = d;
      }
      var tmp = prev2; prev2 = prev; prev = cur; cur = tmp;
    }
    return prev[n];
  }

  // tolerancia según largo: una palabra corta perdona menos letras mal que
  // una larga, si no "pap" corrige a cualquier cosa de 3 letras. Up to seven
  // letters, two slips are another word, not a typo: «callos» became
  // «colpos(copia)» and «cálculos» (usability round 56, J3) — that search now
  // gets the no-results help. Eight letters and up keep two.
  function tolerancia(w) { return w.length <= 7 ? 1 : (w.length <= 9 ? 2 : 3); }

  // vocabulario real del catálogo (principal + resto de cada fila, de cada
  // catálogo pasado): sólo contra ESO tiene sentido corregir, nunca contra
  // un diccionario genérico. `lang` elige qué lista de stopwords filtra
  // (STOP_ES/STOP_EN se separaron en la morfología en inglés, unit 2 del
  // batch de i18n — antes había una sola `STOP`).
  function vocabularioDe(catalogos, lang) {
    var STOPW = stopDe(lang || activeLang());
    var set = {};
    (catalogos || []).forEach(function (cat) {
      (cat.rows || []).forEach(function (r) {
        var c = cat.getCampos(r) || {};
        (c.principal || []).concat(c.resto || []).forEach(function (v) {
          norm(v).split(/[^a-z0-9]+/).forEach(function (w) {
            if (w.length >= 3 && STOPW.indexOf(w) === -1) set[w] = true;
          });
        });
      });
    });
    return Object.keys(set);
  }

  /* Distancia entre `w` y `v`, probando también PREFIJOS de `v` del largo de
     `w` (± tolerancia). Cubre el caso muy común de escribir sólo el
     PRINCIPIO de una palabra larga ("otori" para "otorrino"/
     "otorrinolaringología") — comparar contra la palabra COMPLETA la
     penaliza por todas las letras que el usuario ni llegó a escribir
     (the product owner, 2026-08-04: "otori" daba CERO). */
  function distanciaConPrefijo(w, v, max) {
    var best = distancia(w, v);
    var hi = Math.min(v.length, w.length + max);
    for (var k = Math.max(0, w.length - max); k <= hi; k++) {
      var d = distancia(w, v.slice(0, k));
      if (d < best) best = d;
    }
    return best;
  }

  // palabra más cercana del vocabulario dentro de tolerancia, o null si la
  // palabra ya existe tal cual (nada que corregir) o nada calza lo bastante.
  function corregirPalabra(w, vocab) {
    // Three letters or fewer are never corrected: at that length an acronym
    // and a typo cannot be told apart, and the prefix completion turned
    // «DIU» into «die-ta» (usability round 44, G). PAP, ECG, VIH stay theirs.
    if (w.length <= 3) return null;
    var max = tolerancia(w), mejor = null, mejorD = max + 1;
    for (var i = 0; i < vocab.length; i++) {
      var v = vocab[i];
      if (v === w) return null;
      // corte rápido: ni de largo comparable ni lo bastante larga para dar
      // un prefijo del largo de w — ninguna de las dos formas puede calzar.
      if (Math.abs(v.length - w.length) > max && v.length < w.length - max) continue;
      // A short word whose first letter changed is a typo by one letter at
      // most: «bista», «ombro», «jeso» still reach vista, hombro, yeso, while
      // two changed letters of five, the first one included, are another
      // word («habla» became «talla», a baby's weight check — round 4 J56).
      var d = distanciaConPrefijo(w, v, max);
      if (w.length <= 5 && v.charAt(0) !== w.charAt(0) && d > 1) continue;
      if (d < mejorD) { mejorD = d; mejor = v; }
    }
    return mejor;
  }

  /* Query corregido palabra por palabra contra el vocabulario real de
     `catalogos` ([{rows, getCampos}, ...]), o null si no hay nada para
     corregir. El llamador decide si el query corregido sirve — acá sólo se
     acerca cada palabra a la más parecida que SÍ existe en el catálogo
     (responsable del producto, 2026-08-04: "como hace Google" — nunca se muestra a ciegas, el
     llamador vuelve a buscar con el query corregido y sólo lo ofrece si esta
     vez trae resultados). */
  function sugerirQuery(catalogos, q, lang) {
    var words = palabrasQuery(q, lang);
    if (!words.length) return null;
    var vocab = vocabularioDe(catalogos, lang);
    var cambio = false;
    var corregidas = words.map(function (w) {
      var c = corregirPalabra(w, vocab);
      if (c) { cambio = true; return c; }
      return w;
    });
    return cambio ? corregidas.join(" ") : null;
  }

  // ---- servRow: fila de listado.js para un servicio (compartida) -----------
  function appendQuery(href, extra) {
    if (!extra) return href;
    return href + (href.indexOf("?") >= 0 ? "&" : "?") + extra;
  }
  function servRow(s, centrosBySlug, opts) {
    opts = opts || {};
    var CENT = centrosBySlug || {};
    var c = CENT[s.centro] || {};
    // El centro como jerarquía, nunca una línea larga con «·» (responsable
    // del producto, 2026-11-24): el lugar al que se va arriba y, debajo, la
    // unidad que aloja («Hospital de Pinamar» / «Oncología, Hospital de
    // Día») o la sede del servicio — sin ella, dos "Medicina general" del
    // mismo centro son indistinguibles. Espejo de site_centers.center_cell.
    var host = c.host && CENT[c.host] ? CENT[c.host] : null;
    var top = host || c;
    var subs = [];
    if (host) subs.push(c.sub_name || c.name || "");
    if (s.sede) { if (top.name) subs.push(s.sede); }
    var centro = top.name || (s.sede || "");
    // La acción va DERECHO al wizard (/service/<id>/book) en los modos con
    // solicitud; los walk-in a su página informativa (responsable del producto 2026-07-12).
    var esWizard = s.modo === "solicitud" || s.modo === "solicitud_con_orden";
    var accion = esWizard ? "/service/" + s.id + "/book" : "/service/" + s.id;
    // Mismo texto/clave que site_availability._next_from() (fase 3b, listing.next.*)
    // — reuso, no una segunda copia (CLAUDE.md: un formatter por dato).
    var row = { proximo: s.proximo || { v: T("listing.next.confirmed_by_center", null,
                 "Te confirma el centro"), kind: "solicitud", sort: "2" },
             // a group's sub-type by the sub-type alone, as its center lists
             // it (format.service_short_names, sent by /api/services)
             // the name opens the service's page, booking stays on the time
             // button (usability study 2026-11-29, round 12); with an order
             // already in hand (extraQuery) the name keeps the wizard
             nombre: s.nombre_corto || s.nombre,
             href: esWizard && opts.extraQuery ? accion : "/service/" + s.id,
             turno_href: esWizard ? accion : "", info_href: "/service/" + s.id,
             centro: centro, centro_href: top.slug ? "/center/" + top.slug : "",
             orden: s.modo === "walkin_con_orden" || s.modo === "solicitud_con_orden",
             horas: s.horas || 0 };
    // what the specialty means, one line under the name (front desk, 2026-12-01)
    if (s.pista) row.nombre_sub = s.pista;
    if (subs.length) {
      row.centro_sub = subs.join(", ");
      if (host && c.slug) row.centro_sub_href = "/center/" + c.slug;
    }
    // Turno real: la pastilla lleva ESE turno al wizard (?slot=… — clic en la
    // hora = hora elegida, sin re-mostrar la grilla) y "más horarios" abre la
    // grilla (responsable del producto, 2026-07-14). Espejo de _slot_fields en site_listing.py.
    if (esWizard && s.proximo && s.proximo.kind === "turno" && s.proximo.dia && s.proximo.hora) {
      row.slot_href = accion + "?slot=" + s.proximo.dia + "T" + s.proximo.hora;
      // ?slots=1: the grid first, the referral after the time (2026-11-18)
      row.info_href = accion + "?slots=1";
    }
    if (esWizard && opts.extraQuery) {
      row.href = appendQuery(row.href, opts.extraQuery);
      row.turno_href = appendQuery(row.turno_href, opts.extraQuery);
      if (row.slot_href) {
        row.slot_href = appendQuery(row.slot_href, opts.extraQuery);
        row.info_href = appendQuery(row.info_href, opts.extraQuery);
      }
    }
    // the centre cell opens this service at this centre, as the name does
    // (servCols; usability round 41, J6). A row with no booking is the
    // exception: its name already opens the service page, so its centre opens
    // the centre's own page, where the hours and the way to ask are
    // (usability round 56, J8: the walk-in «Puericultura» reopened itself).
    row.centro_servicio_href = esWizard || !row.centro_href ? row.href : row.centro_href;
    return row;
  }

  /* The columns of a table of the rows servRow builds — the home's search
     results, the order upload's services — in one place. The centre of a
     service row opens that service at that centre (its own page), never the
     centre's whole page, where the person had to find the service again
     (usability round 41, J6: round 40's rule for the /d/ lists,
     site_listing._place_cols). A result that is not a service (a link, a
     centre) has no `centro_servicio_href`: its place stays plain text. The
     place is still the centre (`same`), so a column naming one centre on
     every row folds away as before. `centro`: what one table adds to that
     column (the home's label). */
  function servCols(centro) {
    var col = { preset: "centro", href: "centro_servicio_href", same: "centro_href" };
    for (var k in centro || {}) col[k] = centro[k];
    return ["servicio", col, "orden", "proximo"];
  }

  /* Centers are searchable by their own name and address (usability study
     2026-10-15: «hospital» found nothing that said where the hospital is).
     Only the name and the address — never the description — so a center
     appears when the person names the place, not on every symptom.
     centroCampos() reads a centroRow(), the shape buscar() ranks. */
  function centroCampos(row) {
    return { principal: [row.nombre], resto: [row.centro] };
  }
  function centroRow(c) {
    // `href`: the center's canonical page when it is not /center/<slug>
    // (Zoonosis → /zoonosis, site_centers._centers_web()).
    var href = c.href || "/center/" + c.slug;
    // The address is plain text: the name opens the center's page, which has
    // the route (the product owner, 2026-11-19: no Google Maps links outside it).
    return { nombre: c.name, href: href, info_href: href, centro: c.address || "", slug_centro: c.slug || "",
             centro_href: "", centro_href_ext: false,
             orden: null, horas: 0,
             proximo: { v: "", kind: "info", sort: "0" } };
  }

  /* A doctor who books appointments in one service AND sees patients by
     arrival in another is ONE row (`sin_turno`: [{servicio, fila}], built by
     site_listing._walkin_alternatives). A search that the row itself does not
     answer but the walk-in service's name does («demanda espontánea») shows
     the row the way that service draws it: its own walk-in days and hours
     instead of the appointment button (hospital report, 2026-12-01).
     The walk-in names are among the row's `palabras`: the row is asked
     again without them, then with one of them. `qs`: the query, or the
     queries the caller searched with (the typed one, the one without its
     weekday, the shortened sentence) — the first that decides wins. */
  function filasSinTurno(rows, qs, getCampos, lang) {
    qs = (Array.isArray(qs) ? qs : [qs]).filter(Boolean);
    return (rows || []).map(function (m) {
      var alts = m && m.sin_turno;
      if (!alts || !alts.length || !qs.length) return m;
      var nombres = alts.map(function (a) { return a.servicio; });
      var sin = function (deja) {
        return Object.assign({}, m, { palabras: (m.palabras || []).filter(function (p) {
          return p === deja || nombres.indexOf(p) === -1;
        }) });
      };
      var halla = function (fila) {
        return qs.some(function (q) { return buscar([fila], q, getCampos, lang).length; });
      };
      if (halla(sin(null))) return m;
      var suya = alts.filter(function (a) { return halla(sin(a.servicio)); })[0];
      return suya ? Object.assign({}, m, suya.fila) : m;
    });
  }

  /* The services a link stands for: a link that is a centre's own page
     (`slug_centro`: Zoonosis → its centre) speaks for that centre's
     services, so finding it never hides them. A predicate over service rows
     (`centro`, the slug), or null when no link found is a centre's page.
     Usability round 43, J2: «tengo que vacunar a mi perro contra la rabia»
     found the Zoonosis link, and the shorter retry that finds the vaccine ran
     only when nothing at all was found. A link of its own («Donar sangre»)
     stays alone: its words would only find rows it does not stand for. */
  function serviciosDeEnlaces(lnks) {
    // only a link row (`enlace`, the page's enlaceRow) stands for its centre:
    // a centre row carries `slug_centro` too, and «hospital» found by its
    // name must not read the sentence again for the hospital's services
    // (code review of round 43, finding 5)
    var slugs = (lnks || []).map(function (l) { return l && l.enlace && l.slug_centro; }).filter(Boolean);
    if (!slugs.length) return null;
    return function (s) { return !!s && slugs.indexOf(s.centro) !== -1; };
  }

  /* The link pass, ONE for the home page and its test mirror (code review of
     round 43, finding 8): when what was found is links alone and one of them
     is a centre's own page, the sentence's words are read again for that
     centre's services (reducirQuery), and the services they find join the
     links. `r`: {svs, mds, otras, lnks}; `todo(w, ajena)`: what a word finds,
     the same shape; `serv`/`campo`: the services and their fields; `ajena`:
     the sentence asks for someone else (pedidoDeOtro). Returns {r, q} — the
     results and the words read — or null when the pass does not apply or
     finds nothing. It never says the sentence missed: the search log's miss
     is the first shortened retry's alone (finding 2). */
  function conServiciosDeEnlaces(r, q, todo, serv, campo, ajena) {
    if (!r || (r.svs || []).length || (r.mds || []).length || (r.otras || []).length) return null;
    if (!(r.lnks || []).length) return null;
    var suyos = serviciosDeEnlaces(r.lnks);
    if (!suyos) return null;
    var deEllos = function (xs) { return (xs || []).filter(suyos); };
    var cuentas = new Map(), mas = {};
    var q5 = reducirQuery(q, function (w) {
      if (cuentas.has(w)) return cuentas.get(w);
      var x = todo(w, false), sv = deEllos((x.svs || []).concat(x.otras || []));
      var top = sv.length && buscarConPuntaje(deEllos(serv), w, campo)[0];
      var c = { n: sv.length, tier: top ? top.score : null, persona: false, filas: sv };
      cuentas.set(w, c);
      return c;
    }, null, mas);
    if (!q5) return null;
    var r5 = todo(q5, ajena), svs = r5.svs || [], otras = r5.otras || [];
    if (mas.tambien) {
      var r6 = todo(mas.tambien, ajena), junta = function (a, b) {
        return a.concat(b.filter(function (x) { return a.indexOf(x) === -1; }));
      };
      svs = junta(svs, r6.svs || []);
      otras = junta(otras, r6.otras || []);
    }
    svs = deEllos(svs);
    otras = deEllos(otras);
    if (!svs.length && !otras.length) return null;
    return { r: { svs: svs, mds: [], otras: otras, lnks: r.lnks }, q: q5 };
  }

export {
  filasSinTurno,
  serviciosDeEnlaces,
  conServiciosDeEnlaces,
  centroCampos,
  centroRow,
  ordenarPorPopularidad,
  buscar,
  buscarConPuntaje,
  filasEnteras,
  camposPreparados,
  sinTurnoNoTapa,
  buscarFrase,
  sugerirQuery,
  reducirQuery,
  lugaresNegados,
  sinTiempo,
  sinPalabraSuelta,
  conGuardia,
  abiertaAntes,
  humanosAntes,
  sinTurnoAntes,
  sinOrdenAntes,
  palabrasQuery,
  deUnChico,
  porEdad,
  notaPedida,
  conVariantes,
  porCentroNombrado,
  urgenciaDeChico,
  guardiasPrimero,
  filaDeChicos,
  todoElDia,
  NINO_DE as ninoDe,
  porFrases,
  conFrases,
  derivacionDe,
  pedidoDeOtro,
  puntuar,
  variantes,
  norm,
  servRow,
  servCols,
  activeLang,
};
