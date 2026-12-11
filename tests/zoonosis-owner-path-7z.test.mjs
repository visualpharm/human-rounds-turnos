/* zoonosis-owner-path-7z.test.mjs — the owner's path to an animal's appointment, usability round 7z (2026-11-27).

   69: «Mis animales» gives each animal one way to its appointment — the wizard opened with it chosen.
   72: a person who wrote a WhatsApp and an email is told both, never «por email» alone.
   (71, a lapsed request is not «the appointment ahead», lives in tests/test_zoonosis_desk.py.)

   Source contract on service.mjs and account-animals.mjs (not loadable without a browser, same style as
   zoonosis-owner-path.test.mjs).

   Run:  node --test tests/zoonosis-owner-path-7z.test.mjs   (from the root) */
import "./helpers/service-logic-global.mjs";
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

const read = (rel) => readFileSync(new URL(rel, import.meta.url), "utf8");
const src = read("../app/modules/turnos/service.mjs");
const animals = read("../static/platform/account-animals.mjs");
const json = (rel) => JSON.parse(read(rel));

function body(source, name) {
  const start = source.indexOf("function " + name + "(");
  assert.ok(start > -1, name + " exists");
  let depth = 0;
  for (let i = source.indexOf("{", start); i < source.length; i++) {
    if (source[i] === "{") depth++;
    else if (source[i] === "}" && --depth === 0) return source.slice(start, i + 1);
  }
  throw new Error("unbalanced " + name);
}
const fill = (_k, vars, fallback) => fallback.replace(/\{(\w+)\}/g, (_m, k) => vars[k]);
const esc = (s) => String(s).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/"/g, "&quot;");

test("69: each animal the server can still book gets one primary link into that service's wizard", () => {
  const bookHtml = new Function("T", "esc",
    body(animals, "withAnimal") + body(animals, "bookHtml") + "; return bookHtml;")(fill, esc);
  const html = bookHtml({ id: 7, reservar: { servicio: "castracion-perro", servicio_nombre: "Castración de perro" } });
  assert.match(html, /class="an-save an-book"/, "styled as the primary button");
  assert.match(html, /href="\/service\/castracion-perro\/book\?animal=7"/, "the wizard itself, not the service's page");
  assert.match(html, />Pedir turno de Castración de perro</);
  assert.equal(bookHtml({ id: 8, reservar: null }), "", "nothing to book: no button");
  assert.ok(body(animals, "listHtml").includes("bookHtml(a)"), "the card carries it");
  assert.equal(json("../locales/es/account.json")["account.animals.book"], "Pedir turno de {servicio}");
  assert.ok(json("../locales/en/account.json")["account.animals.book"]);
});

test("69: the wizard chooses the animal named in ?animal= once, only among those it can still book", () => {
  const mount = body(src, "mountAnimal");
  assert.ok(/wiz\.animalId \? "" : animalPedido\(\)/.test(mount), "never overrides a choice already made");
  assert.ok(mount.includes("candidatos.filter("), "only a candidate: not a neutered one, not another species");
  const animalPedido = new Function("window",
    "var animalPedidoLeido = false;" + body(src, "animalPedido") + "; return animalPedido;");
  const once = animalPedido({ location: { search: "?slot=x&animal=12" } });
  assert.equal(once(), "12");
  assert.equal(once(), "", "read once per page");
  assert.equal(animalPedido({ location: { search: "?animal=1e3" } })(), "");
});

test("Mis animales: «Pedir turno» opens the wizard with that animal chosen", () => {
  const fns = new Function(body(animals, "withAnimal") + "; return { withAnimal };")();
  const back = "/service/castracion-gato/book?slot=2026-12-01T09:00";
  assert.equal(fns.withAnimal(back + "&animal=2", 4), back + "&animal=4", "the chosen animal replaces an earlier one");
  assert.equal(fns.withAnimal("/service/x", 4), "/service/x?animal=4");
  assert.doesNotMatch(animals, /backTo|bookingBack|linkedAnimalId/, "no return path: the server sends no /account?animal= link");
  assert.doesNotMatch(src, /conVuelta/);
});

test("72: the success page names the channels the server says will write, both when both do", () => {
  const fn = new Function("T", "Format", "wiz", "telefonoDelTurno",
    body(src, "misTurnosHref") + body(src, "successContactHtml") + "; return successContactHtml;");
  const Format = { telHtml: (t) => "<tel>" + t + "</tel>", emailHtml: (e) => "<em>" + e + "</em>" };
  const tel = (u) => String(u.telefono || "");
  const usuario = { email: "a@b.c", telefono: "2254 123456" };
  const said = (avisos) => fn(fill, Format, { usuario, successResp: avisos ? { avisos } : {} }, tel)(false);
  // usability round 2 (2026-11-28): every variant also says where the request
  // is followed, with the link to Mis turnos
  const sigue = ' Podés seguir el estado desde <a href="/my-requests">Mis turnos</a>.';
  assert.equal(said(["email", "whatsapp"]), "Te avisamos por WhatsApp al <tel>2254 123456</tel> y por email a <em>a@b.c</em>." + sigue);
  assert.equal(said(["whatsapp"]), "Te avisamos por WhatsApp al <tel>2254 123456</tel>." + sigue);
  assert.equal(said(["email"]), "Te avisamos por email a <em>a@b.c</em>." + sigue, "WhatsApp notices off: never promised");
  assert.match(said([]), /Mis turnos/, "nobody writes: follow it in Mis turnos");
  assert.equal(said(null), "Te avisamos por email a <em>a@b.c</em>." + sigue, "an answer without the field: email first");
  assert.ok(json("../locales/es/service.json")["service.success.notify_both"].includes("WhatsApp"));
  assert.ok(json("../locales/en/service.json")["service.success.notify_both"].includes("WhatsApp"));
});
