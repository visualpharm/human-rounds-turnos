// Agent usability study 2026-11-28, round 4. Each fix the judge ordered is
// pinned here by what the patient reads.
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { card, prepBox, receiptHtml } from "./lineage/appointment-card.mjs";
import * as S from "../static/platform/search.mjs";
import * as P from "../static/platform/prep.mjs";

const read = (p) => readFileSync(new URL("../" + p, import.meta.url), "utf8");
const json = (p) => JSON.parse(read(p));
const service = read("app/modules/turnos/service.mjs");
const SERV = json("packs/example-town/servicios.json").servicios;

const campo = (s) => ({ principal: [s.nombre], resto: [s.categoria].concat(s.palabras || []),
                        excluidas: s.palabras_excluidas || [] });

test("J56: «habla» is not a typo of «talla», and a child who does not talk finds speech therapy", () => {
  const rows = [{ nombre: "Control de talla" }];
  assert.equal(S.buscar(rows, "habla", (r) => ({ principal: [r.nombre] }), "es").length, 0);
  // A typo that keeps its first letter still matches.
  assert.equal(S.buscar([{ nombre: "Odontología" }], "odontologa", (r) => ({ principal: [r.nombre] }), "es").length, 1);
  const out = S.buscar(SERV, "habla", campo, "es").map((r) => r.nombre);
  assert.ok(out.length && out.every((n) => /fonoaudiolog/i.test(n)), out.join(" ; "));
});

test("J53: a fasting note that sets its own water rule is not contradicted above it", () => {
  const e = { ayuno: { required: true, horas: 8, agua_permitida: true, nota: "Agua, hasta 2 horas antes." } };
  const a = P.ayuno(e);
  assert.doesNotMatch(a.texto, /Podés tomar agua/);
  const sin = P.ayuno({ ayuno: { required: true, horas: 8, agua_permitida: true } });
  assert.match(sin.texto, /Podés tomar agua/);
  // the note can be in English too
  const en = P.ayuno({ ayuno: { required: true, horas: 8, agua_permitida: true, nota: "Water up to 2 hours before." } });
  assert.doesNotMatch(en.texto, /Podés tomar agua/);
  const py = read("app/modules/turnos/prep_model.py");
  const words = (src, re) => (src.match(re) || [""])[0];
  // one pattern, letter for letter, in both mirrors
  const pyRe = (py.match(/WATER_RE = r"([^"\n]+)"/) || [])[1];
  const jsRe = (read("static/platform/prep.mjs").match(/var WATER_RE = \/([^\n]+)\/;/) || [])[1];
  assert.ok(pyRe);
  assert.equal(jsRe, pyRe);
  // a word that only contains «water» is not a water rule: ru «is carried out», ja «Wednesday», fr «a lot»
  for (const nota of ["\u043f\u0440\u043e\u0432\u043e\u0434\u0438\u0442\u0441\u044f \u0443\u0442\u0440\u043e\u043c", "\u6c34\u66dc\u65e5", "Beaucoup", "Aguardar en la sala"]) {
    assert.match(P.ayuno({ ayuno: { required: true, horas: 8, agua_permitida: true, nota } }).texto, /Podés tomar agua/, nota);
  }
  for (const nota of ["\u0412\u043e\u0434\u0443 \u043c\u043e\u0436\u043d\u043e", "\u6c34\u306f2\u6642\u9593\u524d\u307e\u3067", "L'eau, 2 heures avant"]) {
    assert.doesNotMatch(P.ayuno({ ayuno: { required: true, horas: 8, agua_permitida: true, nota } }).texto, /Podés tomar agua/, nota);
  }
  assert.ok(words(py, /not _mentions_water\(nota\)/));
});

test("J49: the sign-in step never paints empty, and the header's sign-in keeps the chosen turn", () => {
  assert.match(service, /authLayoutHtml\('<div class="wz-spin"><i><\/i> ' \+\s*T\("service\.auth\.loading_form"/);
  for (const lang of ["es", "en"]) {
    assert.ok(json("locales/" + lang + "/service.json")["service.auth.loading_form"], lang);
  }
  const nav = read("static/platform/nav.mjs");
  assert.match(nav, /\/\\\/book\$\/\.test\(path\) && \/\[\?&\]slot=\/\.test\(search\)/);
  assert.match(nav, /\["ingresar", "registrarse"\]\.forEach/);
  // our form, the portal and RENAPER alike
  assert.match(nav, /u\.searchParams\.set\("next", back\)/);
});

test("J54: an animal's turno names its professional when there is one, and never «lo asigna el centro»", () => {
  // The named doctor shows on Confirmá and the receipt; without one, an animal's turno says nothing
  // of who sees it — nobody wonders (Ivan's hub, 2026-11-28, after round 4).
  assert.match(service, /\(conHora && !wiz\.slotMedico && !confirmaAlEnviar && !centroAnimales\(\)\)/);
  // The receipt over the real card: the animal's named professional, and no
  // «lo asigna el centro» without one.
  const sent = { slotDia: "2031-03-04", slotHora: "09:00", animalSel: { nombre: "Firulais" }, successResp: { id: 7, estado: "pendiente" } };
  const animales = { centroAnimales: () => true };
  assert.doesNotMatch(receiptHtml(sent, animales), /lo asigna el centro/);
  assert.match(receiptHtml({ ...sent, slotMedico: "Dra. Vet", slotMedicoId: "vet" }, animales), /<div class="pt-medico"><a href="\/doctor\/vet">Dra\. Vet<\/a><\/div>/);
  // Mis turnos, on the real card: the animal, its professional when named, and no «lo asigna el centro».
  const draw = (it) => card({ dates: null }).cardHtml(
    { id: 1, estado: "pendiente", servicio_id: "svc", turno_pedido: "2031-03-04T09:00:00-03:00", ...it }, { idx: 0 });
  assert.match(draw({}), /lo asigna el centro/);
  assert.doesNotMatch(draw({ animal_nombre: "Firulais" }), /lo asigna el centro/);
  assert.match(draw({ animal_nombre: "Firulais", medico_pedido: "Dra. Vet" }),
    /<div class="pt-medico">Animal: Firulais<\/div><div class="pt-medico">Dra\. Vet<\/div>/);
});

test("J55: a pending request shows how to prepare while it waits", () => {
  // The real card: the toggle is a line of its own, out of the row of
  // buttons and right over the box it opens, closed until asked.
  const Prep = { ayuno: () => ({ hay: false }), antes: (e) => e.antes || [], traer: () => [] };
  const row = { id: 5, estado: "pendiente", servicio_id: "svc", turno_pedido: "2031-03-04T09:00:00-03:00",
    preparacion: [{ antes: ["Vení con la vejiga llena."] }] };
  const C = card({ dates: null, prep: Prep });
  const html = C.cardHtml(row, { idx: 0 });
  assert.match(html, /<div class="pt-acts"><a class="req-btn" data-cambiar /);
  assert.doesNotMatch(html, /<div class="pt-acts">(?:(?!<\/div>)[^])*data-exp/, 'never among the buttons');
  assert.match(html, /<div class="pt-prep"><button type="button" class="req-expand" data-exp>Cómo preparar [^]*?<\/button><\/div><div class="pt-expand" hidden><div class="mt-prepbox">[^]*?Vení con la vejiga llena\./);
  const open = C.cardHtml(row, { idx: 0, expanded: true });
  assert.match(open, /<button type="button" class="req-expand abierto" data-exp>Ocultar preparación /);
  assert.match(open, /<div class="pt-expand"><div class="mt-prepbox">/);
  assert.doesNotMatch(C.cardHtml({ ...row, preparacion: [] }, { idx: 0 }), /data-exp|pt-expand/);
});

test("J48: the slot step reads the service's declared days and hours over the grid", () => {
  // never over one doctor's grid: the service's hours could contradict the doctor's own
  assert.match(service, /data\.horario_linea && !PREFERRED_MEDICO && !soloMedico \? '<p class="wz-svc-hours">' \+ esc\(data\.horario_linea\)/);
  assert.match(service, /\.wz-svc-hours(,\.wz-quienes)?\{[^}]*font-size:var\(--fs-body\);[^}]*color:var\(--text\)/);
  assert.match(read("app/patient_web/site_page_service.py"), /"horario_linea": _wizard_hours_line\(s\)/);
});

test("J59: an order read in the chat travels to the wizard under its token", () => {
  const widget = read("static/platform/chat-widget.mjs");
  assert.match(widget, /if \(cuerpo\.orden && cuerpo\.orden\.token\) \{\s*try \{\s*sessionStorage\.setItem\("st_order_pending"/);
  const hand = widget.slice(widget.indexOf('setItem("st_order_pending"'), widget.indexOf('setItem("st_order_pending"') + 300);
  assert.doesNotMatch(hand, /ts: Date\.now\(\)/);
  assert.match(read("app/modules/chat/api_models.py"), /orden: dict \| None = None/);
});
