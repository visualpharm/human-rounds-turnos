/* account-requests-doctor-photo.test.mjs — «Mis turnos» asks for a doctor's portrait only when one exists.

   `/doctor-photo/<id>` serves uploaded portraits and answers 404 for everyone else, so the card takes the
   address the server names (`medico_foto_url`) and, without it, draws the initials and requests nothing.

   The card is the real one (static/platform/appointment-card.mjs), in both of its weights: a turno ahead
   (`req-rich`) and one in the history (`req-muted`).

   Run:  node --test tests/account-requests-doctor-photo.test.mjs   (from the root) */
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { card } from "./lineage/appointment-card.mjs";

const src = readFileSync(new URL("../static/platform/appointment-card.mjs", import.meta.url), "utf8");
const Card = card({ dates: null });
const ROWS = {
  "req-rich": { estado: "aprobada", turno_pasado: false, turno_dt: "2031-03-04T09:00:00-03:00" },
  "req-muted": { estado: "aprobada", turno_pasado: true, turno_dt: "2021-03-04T09:00:00-03:00" },
};
// The portrait slot: what the card puts first inside `.pt-lead`, before the text.
const avatar = (html) => /<div class="pt-lead">([\s\S]*?)<div class="pt-txt">/.exec(html)[1];

for (const [weight, base] of Object.entries(ROWS)) {
  const draw = (row) => {
    const html = Card.cardHtml({ ...base, ...row }, { idx: 0 });
    assert.match(html, new RegExp('^<section class="req ' + weight + " "));
    return avatar(html);
  };

  test(weight + ": a doctor without an uploaded portrait gets the initials and no request", () => {
    const html = draw({ medico_asignado: "Laura Mendez", medico_asignado_id: "mendez-laura" });
    assert.doesNotMatch(html, /<img|doctor-photo/);
    assert.match(html, />LM<\/span>$/);
    assert.doesNotMatch(draw({ medico_asignado_id: "mendez-laura" }), /<img|doctor-photo/);
  });

  test(weight + ": the uploaded portrait is the address the server named", () => {
    const html = draw({ medico_asignado: "Laura Mendez", medico_asignado_id: "mendez-laura",
      medico_foto_url: "/doctor-photo/mendez-laura?v=1764200000000000000" });
    assert.match(html, /<img class="[a-z-]+" src="\/doctor-photo\/mendez-laura\?v=1764200000000000000"/);
  });
}

test("only a same-site portrait address is ever put in the card", () => {
  const draw = (url) => avatar(Card.cardHtml({ ...ROWS["req-rich"], medico_asignado: "Laura Mendez",
    medico_asignado_id: "mendez-laura", medico_foto_url: url }, { idx: 0 }));
  assert.match(draw("/doctor-photo/a-b?v=12"), /<img class="pt-av" src="\/doctor-photo\/a-b\?v=12"/);
  assert.match(draw("/doctor-photo/a%20b"), /<img class="pt-av" src="\/doctor-photo\/a%20b"/);
  for (const bad of ["https://evil.invalid/x.png", "//evil.invalid/doctor-photo/a", "/doctor-photo/a/b", "/doctor-photo/a?v=1&x=2",
    "javascript:alert(1)", "/doctor-photo/", "", null, undefined]) {
    const html = draw(bad);
    assert.doesNotMatch(html, /<img|doctor-photo|evil|javascript/, String(bad));
    assert.match(html, />LM<\/span>$/, String(bad));
  }
  assert.doesNotMatch(src, /"\/doctor-photo\/" \+/, "the address is never built from the doctor's id");
});
