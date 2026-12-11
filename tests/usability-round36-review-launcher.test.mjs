/* usability-round36-review-launcher.test.mjs — code review of usability round
   36, finding 9: between 480 and 1100 px the chat launcher goes inline (the
   home and the booking page put it in their anchor), and with the site nav
   expanded the nav's own «Chateá con IA» shows too: two chat buttons. The
   inline launcher now yields to the nav's chat button exactly as the floating
   one does (eval 13), and its anchor gives its room back, on every page that
   loads the bootstrap (home and booking alike); the bootstrap and the widget
   module carry the same rules.

   Run:  node --test tests/usability-round36-review-launcher.test.mjs   (from the root) */
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

const BOOTSTRAP = readFileSync(new URL("../templates/_chat_bootstrap.html", import.meta.url), "utf8");
const WIDGET = readFileSync(new URL("../static/platform/chat-widget.mjs", import.meta.url), "utf8");

const NAV_CHAT = "body:has(#stznav:not(.stznav--collapsed):not(.stznav--compact) .stznav-btn--chat:not([hidden]))";
const RULES = [
  NAV_CHAT + " #stz-chat-launcher.stzc-booking-inline{display:none;}",
  NAV_CHAT + " .stzc-booking-launcher-anchor:not(.stzc-booking-recovery){min-height:0;margin:0;}",
];

test("finding 9: the inline launcher yields to the nav's visible chat button", () => {
  for (const rule of RULES) {
    assert.ok(BOOTSTRAP.includes(rule), "_chat_bootstrap.html: " + rule);
    assert.ok(WIDGET.includes(rule), "chat-widget.mjs: " + rule);
  }
});

test("finding 9: a burger nav (collapsed or compact) keeps the inline launcher", () => {
  // the rule names only the expanded nav: on a phone the nav is a burger and
  // the inline launcher is the one chat entry in view
  for (const rule of RULES) assert.match(rule, /:not\(\.stznav--collapsed\):not\(\.stznav--compact\)/);
});
