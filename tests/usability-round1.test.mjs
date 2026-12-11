// Agent usability study 2026-11-28, round 1 (six patient scenarios on the demo
// and the test site). Each fix the judge ordered is pinned here by what the
// patient reads; the form's sex control (J5) lives in dependents-runtime.
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { receiptHtml } from "./lineage/appointment-card.mjs";

const read = (p) => readFileSync(new URL("../" + p, import.meta.url), "utf8");
const service = read("app/modules/turnos/service.mjs");

// Cuts one function's source out of a module, up to the next one at the same indent.
function fn(src, name) {
  const start = src.indexOf("function " + name + "(");
  assert.ok(start >= 0, name + " exists");
  const indent = src.slice(src.lastIndexOf("\n", start) + 1, start);
  const end = src.indexOf("\n" + indent + "}", start);
  return src.slice(start, end);
}

test("J1: «Mis turnos» carries no counter (2026-11-30: a number with no action is noise)", () => {
  const account = read("static/platform/account.mjs");
  assert.doesNotMatch(account, /rail-badge|paintTurnosBadge|liveCount/);
});

test("J2: signing in or up inside a page repaints the top bar at once", () => {
  const nav = read("static/platform/nav.mjs");
  const form = read("static/platform/account-form.mjs");
  // One event name on both sides, and never the sign-OUT event.
  assert.match(nav, /var SESSION_EVENT = "stz:session-started";/);
  assert.match(nav, /on\(window, SESSION_EVENT, function \(\) \{\s*if \(alive\(token\)\) reconcile\(\);\s*\}\);/);
  assert.match(fn(form, "sessionStarted"), /new CustomEvent\("stz:session-started"\)/);
  // Both ways into a session (sign-in / sign-up, and the password reset) announce it.
  assert.match(form, /onDone: sessionStarted\(opts\.onDone\)/);
  assert.match(form, /var onDone = sessionStarted\(opts\.onDone\)/);
});

test("J3: the receipt names the center with its address, as Confirmá did", () => {
  // Both draw THE appointment card, whose center line carries the address.
  assert.match(fn(service, "Card"), /address: String\(centro\.address \|\| ""\)\.trim\(\)/);
  const html = receiptHtml({ slotDia: "2031-03-04", slotHora: "09:00", successResp: { id: 7, estado: "pendiente" } });
  assert.match(html, /<a class="pt-centro" href="\/center\/hospital">Hospital<\/a><span class="req-addr">[^]*?Shaw 250<\/span>/);
});

test("J4: an in-page link lands its target below the sticky bar", () => {
  const css = read("static/root/human-rounds.css");
  assert.match(css, /#stznav\{position:sticky;top:0;/);
  assert.match(css, /html:has\(#stznav\)\{scroll-padding-top:calc\(var\(--stznav-h,69px\) \+ 12px\);\}/);
});

test("J6: «Mis turnos» on the receipt is a link to it, in both hand-kept languages", () => {
  const contact = fn(service, "successContactHtml");
  // round 12 (J36): the link carries the new turno, so the list opens on its card
  assert.match(contact, /'<a href="' \+ misTurnosHref\(\(wiz\.successResp \|\| \{\}\)\.id\) \+ '">' \+ T\("nav\.my_appointments", null, "Mis turnos"\) \+ "<\/a>"/);
  assert.match(service, /var MIS_TURNOS = "\/my-requests";/);
  assert.match(contact, /T\("service\.time\.follow_status", \{ action: action, link: misTurnos \}, "\{action\} el estado desde \{link\}\."\)/);
  for (const lang of ["es", "en"]) {
    const text = JSON.parse(read("locales/" + lang + "/service.json"))["service.time.follow_status"];
    assert.ok(text.includes("{action}") && text.includes("{link}"), lang + ": " + text);
  }
});

test("J7: a generic guide's matcher note never reaches the card's heading", () => {
  const src = fn(read("app/modules/turnos/service-logic.mjs"), "prepTitle");
  const re = /\.replace\((\/.+\/i), ""\)/.exec(src);
  assert.ok(re, "prepTitle strips with one pattern");
  // eslint-disable-next-line no-new-func
  const pattern = new Function("return " + re[1])();
  const title = (s) => String(s).replace(pattern, "").trim();
  assert.equal(title("Ecografía (tipo no especificado)"), "Ecografía");
  assert.equal(title("Tomografía / TAC (sin especificar contraste)"), "Tomografía / TAC");
  // A real qualifier stays (twin of site_preparation._prep_title).
  assert.equal(title("Perfil lipídico (colesterol, triglicéridos)"), "Perfil lipídico (colesterol, triglicéridos)");
  assert.match(fn(service, "prepCardHtml"), /esc\(prepTitle\(entry\.nombre\)\)/);
  // The fasting note is a rule to act on: body ink, body size.
  assert.match(service, /\.wz-prep \.prep-nota\{font-size:var\(--fs-body\);color:var\(--text\);\}/);
});

test("J8: a suggestion list that does not fit under its field brings the field up", () => {
  const form = read("static/platform/account-form.mjs");
  const combo = fn(form, "wireCombo");
  const reveal = fn(combo, "revelar");
  assert.match(reveal, /getBoundingClientRect\(\)\.bottom <= alto\) return;/);
  assert.match(reveal, /scrollIntoView\(\{ block: "start" \}\)/);
  // Every opening of the list checks it, after the list is shown.
  assert.match(fn(combo, "abrir"), /list\.hidden = false;[\s\S]*?revelar\(\);/);
});
