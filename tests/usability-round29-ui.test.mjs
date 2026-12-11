// usability-round29-ui.test.mjs — the front-end findings of usability round 29.
//   J12: «24 Stunden» beside «Sprechstunde per Telemedizin nutzen» at 390 was cut
//        at the row's edge: a note that does not fit beside its button goes
//        under it, whole, in the listing and in the widget's copy of the rule.
//   J14: on the booking flow's steps the inline «Chateá con IA» stood right
//        under «Cambiar el turno» as a second filled button. The step has ONE
//        filled action; the inline launcher wears the site's secondary look.
//   J8:  the floating launcher, faded out because content was under it, stayed
//        a pressable-looking control for assistive tech and automation (the
//        press timed out twice). Every faded-out state is also invisible:
//        `visibility:hidden` takes it out of the accessibility tree, the tab
//        order and the hit test, and comes back with the fade.
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

const widget = readFileSync(new URL("../static/platform/chat-widget.mjs", import.meta.url), "utf8");
const boot = readFileSync(new URL("../templates/_chat_bootstrap.html", import.meta.url), "utf8");
const listing = readFileSync(new URL("../static/platform/listing.css", import.meta.url), "utf8");

// The widget's CSS is one JS string built with `" + "`; join it back.
const widgetCss = widget.replace(/"\s*\+\s*(?:\/\/[^\n]*\n\s*)*"/g, "");
const flat = (css) => css.replace(/\s*([{};,~>])\s*/g, "$1").replace(/;}/g, "}");

/** Every declaration block whose selector list contains `needle`. */
function blocks(css, needle) {
  const out = [];
  const re = /([^{}]+)\{([^{}]*)\}/g;
  let m;
  while ((m = re.exec(flat(css)))) if (m[1].includes(needle)) out.push({ sel: m[1], body: m[2] });
  return out;
}

test("J12: a note that does not fit beside its button goes under it, at phone widths", () => {
  const rule = ".lst-timecell:has(>.lst-time-note){flex-wrap:wrap";
  const phone = flat(listing).slice(flat(listing).indexOf("@media(max-width:900px){"));
  assert.ok(phone.includes(rule), "listing.css (≤900px) lacks the wrap rule for a cell with a note");
  assert.ok(flat(widgetCss).includes(rule), "the widget's copy of the phone listing lacks it");
});

test("J14: the inline launcher of the booking flow wears the secondary look, not a second fill", () => {
  for (const [name, css] of [["bootstrap", boot], ["widget", widgetCss]]) {
    const inline = blocks(css, "#stz-chat-launcher.stzc-booking-inline").filter((b) => !b.sel.includes(" img"));
    const body = inline.map((b) => b.body).join(";");
    assert.match(body, /background:var\(--btn2-bg,var\(--panel\)\)/, name + ": no secondary fill");
    assert.match(body, /color:var\(--btn2-fg,var\(--text\)\)/, name + ": no secondary ink");
    assert.match(body, /border:1\.5px solid var\(--btn2-bd,var\(--border-strong\)\)/, name + ": no secondary border");
    assert.match(body, /box-shadow:none/, name + ": still lifted like the floating button");
    const icon = blocks(css, "#stz-chat-launcher.stzc-booking-inline img").map((b) => b.body).join(";");
    assert.match(icon, /filter:brightness\(0\)(?! invert)/, name + ": the icon stays white on a light button");
  }
});

test("J8: every faded-out state of the floating launcher is invisible to assistive tech and the pointer", () => {
  const hiding = blocks(widgetCss, "#stz-chat-launcher").filter((b) => /opacity:0(?![.\d])/.test(b.body));
  assert.ok(hiding.length >= 3, "expected the chat-open, aside and typing states");
  for (const b of hiding) {
    assert.match(b.body, /visibility:hidden/, "faded out but still exposed: " + b.sel);
  }
  const base = blocks(widgetCss, "#stz-chat-launcher").find((b) => b.sel === "#stz-chat-launcher");
  assert.match(base.body, /transition:[^;]*visibility \.16s/, "the fade-out must keep it visible until the fade ends");
});
