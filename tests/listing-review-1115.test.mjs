/* listing-review-1115.test.mjs — the patient-site table after the
   2026-11-15 demo review (specialty page /d/<slug>, center page
   /center/<slug>, /doctors). Each test fails on the pre-review listing.mjs.

   Run:  node --test tests/listing-review-1115.test.mjs */
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

const L = await import("../static/platform/listing.mjs");
const SRC = readFileSync(new URL("../static/platform/listing.mjs", import.meta.url), "utf8") +
  "\n" + readFileSync(new URL("../static/platform/listing.css", import.meta.url), "utf8");
const ES = JSON.parse(readFileSync(new URL("../locales/es/listing.json", import.meta.url), "utf8"));
const EN = JSON.parse(readFileSync(new URL("../locales/en/listing.json", import.meta.url), "utf8"));

// D26: Manrope's tabular «1» is a «0»-wide glyph, so «12:30» read «1 2:30».
test("D26: no tabular digits anywhere in the listing", () => {
  assert.doesNotMatch(SRC, /tabular-nums/);
});

// D34/P13: icons are Icons8 files, never drawn.
test("icons: no inline svg, no «i» letter in a CSS circle", () => {
  assert.doesNotMatch(SRC, /'<svg|"<svg|data:image\/svg/);
  assert.doesNotMatch(SRC, /lst-orden-i" aria-hidden="true">i</);
  assert.doesNotMatch(SRC, /\.lst-orden-i\{[^}]*border-radius:50%/);
  for (const name of ["search", "info", "filter"]) {
    assert.match(SRC, new RegExp("\\.lst-ico--" + name + "\\{--ico:url\\(/static/icons/" + name + "-sf-regular\\.svg\\)"));
  }
});

// Main fact: dark and 16px.
test("row facts are 16px ink", () => {
  assert.match(SRC, /\.lst-table td\{[^}]*font-size:var\(--fs-body\)/);
  assert.match(SRC, /\.lst-orden\{[^}]*font-size:var\(--fs-body\);font-weight:400;color:var\(--text\)/);
  assert.match(SRC, /\.lst-time-note\{font-size:var\(--fs-body\);color:var\(--text\)/);
  assert.match(SRC, /\.lst-note,\.lst-empty\{font-size:var\(--fs-body\);color:var\(--text\)/);
  // every fact-bearing selector at 16px: headers (th/.lst-sort), avatar
  // initials and the uppercase demo tag are labels, not facts
  const small = [...SRC.matchAll(/"([^"{]*)\{[^"}]*font-size:1[345](\.5)?px/g)].map((m) => m[1].trim())
    .filter((sel) => !/^(\.lst-table th|\.lst-sort|\.lst-av|\.lst-tag|\.lst-table th,\.lst-sort)/.test(sel));
  assert.deepEqual(small, [], "13–15px print left in the table");
});

// Buttons ≥44px; ONE filled primary colour; the secondary is an outline.
test("controls are 44px; one primary fill; «Más horarios» is an outline", () => {
  assert.match(SRC, /a\.lst-time\{min-height:44px;border:none;padding:0 16px;color:var\(--btn-fg,#fff\);background:var\(--btn-bg,var\(--accent/);
  assert.match(SRC, /\.lst-more\{display:inline-flex;align-items:center;box-sizing:border-box;min-height:44px;/);
  // the outline look is the patient secondary button of human-rounds.css (2026-11-30)
  const shared = readFileSync(new URL("../static/root/human-rounds.css", import.meta.url), "utf8");
  assert.match(shared, /:is\([^)]*\.lst-more[^)]*\)\{\s*background:var\(--btn2-bg,var\(--panel\)\);[^}]*border:1\.5px solid var\(--btn2-bd,var\(--border-strong\)\)/);
  assert.match(SRC, /\.lst-orden\{[^}]*min-height:44px/);
  assert.match(SRC, /\.lst-filtros\{[^}]*min-height:44px/);
  // the wait no longer tints the button: only the walk-in status span keeps the steps
  assert.doesNotMatch(SRC, /"a" \+ c \+ "\{background:var\(--slot-c\)/);
  assert.match(SRC, /a\.lst-time--pedir\{background:var\(--btn-bg/);
});

// P37: one neutral avatar, not a palette.
test("avatars: one neutral initials style", () => {
  assert.doesNotMatch(SRC, /\.lst-av--[0-5]\{background/);
  assert.match(SRC, /\.lst-av:not\(\.lst-av--ph\)\{background:var\(--av-ph/);
});

test("a doctor with neither photo nor initials still gets initials", () => {
  assert.equal(L.iniciales("Dra. Ana María Pérez"), "AP");
  assert.equal(L.iniciales("Lic. Ñato Gómez"), "ÑG");
  assert.equal(L.iniciales("Juan"), "J");
  assert.equal(L.iniciales(""), "");
  assert.match(SRC, /r\.avatar_ini !== "" \? r\.avatar_ini : iniciales\(r\[col\.key\]\)/);
});

// P6/D17: Orden is a column on a phone too.
test("Orden is no longer hidden on a phone", () => {
  const orden = L.expandCols(["medico", "orden", "proximo"]).find((c) => c.t === "orden");
  assert.ok(!orden.hideSm);
  // 2026-12-02: a comma before «Con orden», which is the mark's own (round
  // 26, listing-line-dots.test.mjs); never a «·»
  assert.ok(SRC.includes('td.lst-col-orden:not(:empty)::before{content:",";'));
});

// The product owner, 2026-11-16 (replaces D17's own line under the button):
// the time and «Más horarios» share one row; 2026-11-18: never two
// (the layout itself: tests/e2e/listing-time-one-row.spec.mjs).
test("phone: the time and «Más horarios» share one row", () => {
  assert.match(SRC, /\.lst-timecell\{display:flex;flex-wrap:nowrap;align-items:center;gap:8px;/);
  assert.doesNotMatch(SRC, /\.lst-timecell>\.lst-more\{grid-column/);
  assert.doesNotMatch(SRC, /\.lst-timecell\{[^}]*max-width:270px/);
});

// The product owner, 2026-11-16: a card reads in lines from one left edge.
test("phone: no avatar column — no indent, no initials circle, a small photo", () => {
  assert.doesNotMatch(SRC, /tr\.lst-row-av td:not\(\.lst-col-nombre\)\{margin-left/);
  const phone = SRC.slice(SRC.indexOf("@media(max-width:900px){"));
  assert.match(phone, /\.lst-av:not\(\.lst-av--ph\)\{display:none;\}/);
  assert.match(phone, /\.lst-av\{width:32px;height:32px;margin:0;\}/);
  assert.match(phone, /\.lst-person-copy\{display:block;/);
  // «Name, Specialty» (2026-12-01: a comma, no «·»)
  // in ink: the comma is punctuation, not a piece of the link
  assert.ok(phone.includes('.lst-person-copy>span:first-child:has(+ .lst-person-specialty)::after{content:",";color:var(--text);}'));
  // A study with its glyph is a line of its own: a comma there would open
  // the next line («, Hospital de Pinamar», seen on the test site 2026-12-01).
  // The comma is the next piece's (round 26), so that piece has none.
  const ownLine = 'td.lst-col-nombre:has(.lst-linkcell--ico,.lst-under) ~ :is(td.lst-td-sub,td.lst-col-orden):not(td.lst-td-sub:not(.lst-hide-sm):not(:empty) ~ td)::before{content:none!important;}';
  assert.ok(phone.includes(ownLine));
  assert.ok(phone.includes('td.lst-col-nombre:has(.lst-linkcell--ico,.lst-under){padding-right:0!important;}'));
  assert.ok(phone.indexOf(ownLine) > phone.indexOf('::before{content:",";'));
  assert.doesNotMatch(phone, /\.lst-person-specialty::before/);
});

// A table where nobody has a photo draws no avatar at all; one photo in the
// table and the others keep initials, so the names share an edge.
test("no photo in the whole table: no initials column", () => {
  // asked of the whole list, not of what a search leaves (names do not jump)
  assert.match(SRC, /var sinFotos = hasAv && !ROWS\.some\(function \(r\) \{ return r\.avatar; \}\);/);
  assert.match(SRC, /cellHtml\(c, r, i, personSubCol, sinFotos\)/);
  assert.match(SRC, /if \(r\.avatar\) av = [^\n]*\n(\s*\/\/[^\n]*\n)*\s*else if \(!sinFotos\) \{/);
});

// D9/D20/D25: one date format, the verb on the button, no «Primer turno:».
test("one date shape and no «Primer turno:» prefix", () => {
  const pill = L.timePill("w0", "Jueves", "19 de noviembre", "08:00", "/x", "Sacar jue 19 nov, 08:00");
  assert.equal(pill, '<a class="lst-time lst-time--w0" href="/x">Sacar jue 19 nov, 08:00</a>');
});

// ui review 2026-11-16: one month rule on the whole site — the list's button
// says a day of the next six as the doctor's band does, «Sacar el vie 20»,
// further on with its month, «Sacar el vie 27 nov».
test("the list button: this week without the month, further on with it", async () => {
  const Dates = await import("../static/platform/dates.mjs");
  const hoy = Dates.hoyIsoInstalacion();
  const iso = (n) => {
    const d = new Date(hoy + "T12:00:00Z");
    d.setUTCDate(d.getUTCDate() + n);
    return d.toISOString().slice(0, 10);
  };
  const cerca = L.fechaCorta(iso(3), "08:00");
  const lejos = L.fechaCorta(iso(9), "08:00");
  // \p{Ll}: «sáb» carries an accent — the test must pass on every weekday.
  // A day of the coming week in the NEXT month says its month too
  // («Sacar el mié 2 dic», usability round 16, J4).
  const mismoMes = iso(3).slice(0, 7) === hoy.slice(0, 7);
  assert.match(cerca, mismoMes ? /^Sacar el \p{Ll}{3} \d{1,2}, 08:00$/u
    : /^Sacar el \p{Ll}{3} \d{1,2} \p{Ll}{3}, 08:00$/u);
  assert.match(lejos, /^Sacar el \p{Ll}{3} \d{1,2} \p{Ll}{3}( \d{4})?, 08:00$/u);
  assert.equal(L.fechaCorta(iso(1), "08:00"), "Sacar mañana, 08:00");
  assert.equal(L.fechaCorta(iso(0), "08:00"), "Sacar hoy, 08:00");
});

// The product owner, 2026-11-16: a «con orden» row has the SAME one primary
// button — the time; the referral is the booking step after it.
// 2026-11-18: where «Sacar …» would push «Más horarios» past the row, the
// pair fit shows the button's bare date — the same text the server writes.
test("the time button carries its bare date for a pair that does not fit", () => {
  const html = L.timePill("hoy", "Hoy", "", "08:00", "/book", "Sacar hoy, 08:00", "Hoy, 08:00");
  assert.match(html, / data-bare="Hoy, 08:00">Sacar hoy, 08:00<\/a>$/);
  assert.doesNotMatch(L.timePill("hoy", "Hoy", "", "08:00", "/book", "Sacar"), /data-bare/);
  const d = new Date(); d.setUTCDate(d.getUTCDate() + 9);
  const iso = d.toISOString().slice(0, 10);
  assert.equal("Sacar el " + L.fechaSola(iso, "08:00").replace(/^\p{Lu}/u, (c) => c.toLowerCase()),
               L.fechaCorta(iso, "08:00"));
});

test("a «con orden» row offers its time, never «Subí tu orden»", () => {
  assert.equal(L.orderPill, undefined);
  assert.doesNotMatch(SRC, /orderPill\(|listing\.upload_order|lst-time-note--when/);
});

// P8/item 8: a column uniform across the page is not repeated per row.
test("a center or specialty shared by every row collapses", () => {
  const cols = L.expandCols(["medico", "especialidad", "centro", "orden", "proximo"]);
  const row = (n, centro) => ({
    nombre: "Dr " + n, href: "/doctor/" + n, especialidad: "Cardiología", esp_href: "/d/cardio",
    centro, centro_href: "/center/" + centro, orden: true,
    proximo: { v: "Jue", kind: "turno", dia: "2026-11-19", sort: "0x" + n },
  });
  const unoSolo = [row(1, "norte"), row(2, "norte")];
  const u = L.colapso(cols, unoSolo, unoSolo);
  const skipped = cols.filter((c, i) => u.skip[i]).map((c) => c.key);
  // «Con orden» on every row (2026-11-24): said once as a sentence, not per row
  assert.deepEqual(skipped, ["especialidad", "centro", "orden"]);
  assert.deepEqual(u.tipos, ["con_orden"]);
  assert.equal(L.nota("con_orden", 2, false), "Hace falta orden médica.");
  const dos = [row(1, "norte"), row(2, "sur")];
  const v = L.colapso(cols, dos, dos);
  assert.deepEqual(cols.filter((c, i) => v.skip[i]).map((c) => c.key), ["especialidad", "orden"]);
  // one row: nothing to collapse against
  assert.deepEqual(Object.keys(L.colapso(cols, [row(1, "norte")], [row(1, "norte")]).skip), []);
});

// The product owner, 2026-11-16: a row that needs no referral draws nothing —
// only «Con orden ⓘ» is written; on a phone the empty cell leaves no «·».
test("a row without a referral says nothing in Orden", () => {
  const m = /if \(col\.t === "orden"\) \{[\s\S]*?\n      \}/.exec(SRC);
  assert.ok(m, "the Orden cell renderer must exist");
  assert.doesNotMatch(m[0], /listing\.order\.without|lst-orden-sin|Sin orden/);
  assert.match(m[0], /: "";/);
  assert.doesNotMatch(SRC, /lst-orden-sin/);
  assert.match(SRC, /\.lst-table tr td\.lst-col-orden:empty[^{]*\{display:none;\}/);
});

test("«Sin orden» on every row becomes one sentence; unknown never counts", () => {
  const cols = L.expandCols(["servicio", "orden", "proximo"]);
  const r = (o) => ({ nombre: "S", href: "/s", orden: o, proximo: { v: "x", kind: "turno", dia: "2026-11-19", sort: "0" } });
  const ordenAt = cols.findIndex((c) => c.t === "orden");
  assert.deepEqual(L.colapso(cols, [r(false), r(false)], [r(false), r(false)]).tipos, ["sin_orden"]);
  // one row says it too: the row itself no longer does
  const uno = L.colapso(cols, [r(false)], [r(false)]);
  assert.deepEqual(uno.tipos, ["sin_orden"]);
  assert.ok(uno.skip[ordenAt]);
  // no «Con orden» but an unknown row: the blank column goes, without the sentence
  const mixta = L.colapso(cols, [r(false), r(null)], [r(false), r(null)]);
  assert.deepEqual(mixta.tipos, []);
  assert.ok(mixta.skip[ordenAt]);
  // one «Con orden» row keeps the column
  const con = L.colapso(cols, [r(false), r(true)], [r(false), r(true)]);
  assert.deepEqual(con.tipos, []);
  assert.ok(!con.skip[ordenAt]);
  assert.equal(L.nota("sin_orden", 2, false), "No hace falta orden médica.");
});

// Item 9 / remedies: no turnos → the next step, never a dead end.
test("no turnos: the server's remedy wins, else the specialty, else the center", () => {
  const serverRm = L.habilitaCell({ estado: "sin_fechas", remedio: { href: "/d/x", texto: "Pedí turno con otro" } }, {});
  assert.match(serverRm, /<a class="lst-closed-next" href="\/d\/x">Pedí turno con otro<\/a>/);
  const esp = L.habilitaCell({ estado: "sin_fechas" },
    { especialidad: "Pediatría", esp_href: "/d/pediatria", centro: "CAPS", centro_href: "/center/caps" });
  // no action verb in front of the link (ui-rules), and short enough for
  // the second line at 390 in every language (two lines at most, 2026-11-19)
  assert.match(esp, /href="\/d\/pediatria">Otros médicos de la especialidad</);
  // a gendered title is never pasted into the sentence
  const titulo = L.habilitaCell({ estado: "sin_fechas" }, { especialidad: "Cardióloga", esp_href: "/d/cardio" });
  assert.doesNotMatch(titulo, /Cardióloga/);
  const centro = L.habilitaCell({ estado: "sin_fechas" }, { centro: "CAPS Norte", centro_href: "/center/caps" });
  assert.match(centro, /href="\/center\/caps">Turnos de CAPS Norte</);
  // a big tap target never adds a line under the link (product owner, 2026-11-19)
  // and a long name breaks before «el …», not inside the date (390)
  assert.match(SRC, /\.lst-closed-next\{display:block;width:fit-content;max-width:100%;position:relative;text-wrap:balance;\}/);
  // the tap zone hugs the link: it never covers the date line above, and
  // never reaches below the link — the cell does not grow for it, so it
  // spilled into the next row (1024 with the chat open, 2026-11-19)
  assert.match(SRC, /\.lst-closed-next::after\{content:"";position:absolute;left:-4px;right:-4px;top:-4px;bottom:0;\}/);
  assert.doesNotMatch(SRC, /\.lst-closed-next\{[^}]*min-height/);
  // a phone shows the way on without its date, so a long name stays on
  // the second line (product owner's hub, 2026-11-19: two lines at most)
  const corto = L.habilitaCell({ estado: "fecha", dia: "2026-12-04", hora: "08:00",
    remedio: { href: "/s/1", texto: "Hay turno con Patricia Martínez el jue 19 nov, 14:00", corto: "Hay turno con Patricia Martínez" } }, {});
  assert.match(corto, /<a class="lst-closed-next" href="\/s\/1"><span class="lst-closed-full">Hay turno con Patricia Martínez el jue 19 nov, 14:00<\/span><span class="lst-closed-short">Hay turno con Patricia Martínez<\/span><\/a>/);
  assert.match(SRC, /\.lst-closed-short\{display:none;\}/);
  // 2026-12-01: the way on opens behind «Alternativas», a line of its own,
  // so a phone reads the whole text too
  assert.doesNotMatch(SRC, /\.lst-closed-next>\.lst-closed-short\{display:inline;\}/);
  // the server sends the remedy on `proximo.remedio`, beside `proximo.habilita`
  assert.match(SRC, /habilitaCell\(p\.remedio \? Object\.assign\(\{\}, p\.habilita, \{ remedio: p\.remedio \}\) : p\.habilita, r\)/);
});

// P19: the walk-in is «sin turno, por llegada», never «por orden de llegada».
test("P19: walk-in wording never says «orden de llegada»", () => {
  for (const [k, v] of Object.entries(ES)) {
    if (/walkin/.test(k)) assert.doesNotMatch(v, /orden de llegada/, k);
  }
  assert.doesNotMatch(SRC, /"[^"]*por orden de llegada[^"]*"\)/, "no fallback string says it");
});

// P29/D34: phone filters fold behind one control; a long list gets a sort select.
test("phone: one «Filtros» control and a sort select", () => {
  assert.match(SRC, /class="lst-filtros/);
  assert.match(SRC, /data-sortsel/);
  assert.match(SRC, /\.lst-tools--filters:not\(\.lst-tools--open\) \.lst-selects\{display:none;\}/);
  assert.match(SRC, /\.lst-phonebar\{display:none;\}/);
  for (const k of ["listing.filters.toggle", "listing.filters.count", "listing.sort.by", "listing.sort.aria",
                   "listing.sort.suggested", "listing.noslots.center", "listing.noslots.other_doctors",
                   "listing.note.no_order", "listing.note.with_order"]) {
    assert.ok(ES[k], "es " + k);
    assert.ok(EN[k], "en " + k);
  }
});
