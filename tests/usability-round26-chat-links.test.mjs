// Usability round 26, J8: a link inside the chat's answer shows where it leads.
// The decision of what a click does to the widget is one pure function; the
// rendered behaviour at 390 and 1440 is in chat-widget-native.test.mjs.
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { planDeEnlace } from "../static/platform/chat-widget.mjs";

const HOME = "https://site.test/";
const widget = readFileSync(new URL("../static/platform/chat-widget.mjs", import.meta.url), "utf8");

test("J8: a link to another page of the site folds the chat on a phone, whatever the page", () => {
  for (const href of ["/centers", "/account#turnos", "/service/pediatria", "/doctor/perez", "https://site.test/centers/caps-ostende"]) {
    assert.deepEqual(planDeEnlace(href, "", HOME, true), { cerrar: true }, href);
    // wide: the chat is a rail beside the page, the destination is in view next to it
    assert.deepEqual(planDeEnlace(href, "", HOME, false), { cerrar: false }, href);
  }
});

test("J8: a link to the page already shown only folds the chat too — the browser navigates", () => {
  // the plan says nothing but whether the chat folds: a hash link must fire
  // hashchange (the account's tabs), a same-page link must load the page again
  // (/my-requests after the chat booked or cancelled; a wizard that restarts)
  assert.deepEqual(planDeEnlace("/", "", HOME, true), { cerrar: true });
  assert.deepEqual(planDeEnlace("/#lista", "", HOME, true), { cerrar: true });
  assert.deepEqual(planDeEnlace("#labs", "", "https://site.test/account", false), { cerrar: false });
  assert.deepEqual(planDeEnlace("/my-requests", "", "https://site.test/my-requests", true), { cerrar: true });
  assert.deepEqual(planDeEnlace("/service/x/book", "", "https://site.test/service/x/book", true), { cerrar: true });
});

test("J8: a link that leaves the site or opens another tab leaves the chat alone", () => {
  assert.equal(planDeEnlace("https://wa.me/5492254000000", "", HOME, true), null);
  assert.equal(planDeEnlace("/api/requests/7/order", "_blank", HOME, true), null);
  assert.equal(planDeEnlace("tel:107", "", HOME, true), null);
  assert.equal(planDeEnlace("mailto:a@b.test", "", HOME, true), null);
  assert.equal(planDeEnlace("", "", HOME, true), null);
  assert.equal(planDeEnlace("http://[", "", HOME, true), null);
});

test("J8: one handler reads the plan for every link of an answer; a modified click is the browser's", () => {
  const h = widget.slice(widget.indexOf("usability round 26, J8"), widget.indexOf("[data-chat-action]"));
  assert.ok(h.length > 100);
  assert.equal(widget.split('closest(".stzc-msgs a[href]")').length, 2, "one link handler");
  assert.match(h, /ev\.defaultPrevented \|\| ev\.button \|\| ev\.metaKey \|\| ev\.ctrlKey \|\| ev\.shiftKey \|\| ev\.altKey/);
  assert.match(h, /planDeEnlace\(a\.getAttribute\("href"\), a\.target, window\.location\.href, narrow\)/);
  assert.match(h, /if \(plan\.cerrar && opened\) cerrar\(\);/);
  // the handler never cancels the click nor writes the address itself
  assert.doesNotMatch(h, /preventDefault\(|replaceState|scrollTo|scrollIntoView/);
  assert.doesNotMatch(h, /indexOf\("\/service\/"\)/);
});
