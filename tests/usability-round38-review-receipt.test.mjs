/* usability-round38-review-receipt.test.mjs — code review of usability round
   38, finding 4: `reciboTrasElChat` (cut from service.mjs and run as is).

   The chat tells the page about ANY turno it moved or cancelled, so the
   receipt redraws only when ITS request changed day, hour or state; a state
   change at the same time keeps the doctor picked in the wizard; a rejected
   request reads as rejected (with the desk's reason), never «Lo cancelaste».

   Run:  node --test tests/usability-round38-review-receipt.test.mjs   (from the root) */
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import vm from "node:vm";

const SERVICE = readFileSync(new URL("../app/modules/turnos/service.mjs", import.meta.url), "utf8");

function cut(name) {
  const start = SERVICE.indexOf("function " + name + "(");
  assert.ok(start > 0, name);
  const end = SERVICE.indexOf("\n    }\n", start);
  return SERVICE.slice(start, end + 6);
}

function harness(row) {
  const ctx = {
    T: (k, v, f) => f,
    esc: (s) => String(s).replace(/&/g, "&amp;").replace(/</g, "&lt;"),
    MIS_TURNOS: "/my-requests",
    currentStep: "success",
    wiz: {
      successResp: { id: 7, estado: "pendiente" },
      slotDia: "2026-12-10", slotHora: "08:00", preferencia: null,
      slotMedico: "Ana Mañana", slotMedicoId: "ana-manana", slotUnico: null, holdMedico: null,
    },
    host: { innerHTML: "<p>recibo</p>" },
    title: "",
    rendered: null,
    disposeCoverage() {}, setSteps() {}, setSub() {},
    setTitle(t) { ctx.title = t; },
    renderSuccess(resp) { ctx.rendered = resp; },
    fetch() {
      return Promise.resolve({ ok: true, json: () => Promise.resolve({ solicitud: row }) });
    },
  };
  vm.runInNewContext(cut("turnoDelPedido") + "\n" + cut("reciboTrasElChat") +
    "\nthis.refrescar = reciboTrasElChat;", ctx);
  return ctx;
}

const tick = () => new Promise((r) => setTimeout(r, 0));

test("review 4: another turno changed, this request did not: the receipt stays as drawn", async () => {
  const ctx = harness({ id: 7, estado: "pendiente", turno_dt: null, hold: { dia: "2026-12-10", hora: "08:00" } });
  ctx.refrescar();
  await tick(); await tick();
  assert.equal(ctx.rendered, null);
  assert.equal(ctx.wiz.slotMedico, "Ana Mañana");
  assert.equal(ctx.host.innerHTML, "<p>recibo</p>");
});

test("review 4: confirmed at the same time keeps the doctor picked in the wizard", async () => {
  const ctx = harness({ id: 7, estado: "aprobada", turno_dt: "2026-12-10T08:00:00-03:00" });
  ctx.refrescar();
  await tick(); await tick();
  assert.ok(ctx.rendered, "the new state was not drawn");
  assert.equal(ctx.rendered.estado, "aprobada");
  assert.equal(ctx.wiz.slotMedico, "Ana Mañana");
  assert.equal(ctx.wiz.slotMedicoId, "ana-manana");
});

test("review 4: a rejected request reads as rejected with its reason, never as cancelled", async () => {
  const ctx = harness({ id: 7, estado: "rechazada", motivo_rechazo: "Falta la orden <firmada>" });
  ctx.refrescar();
  await tick(); await tick();
  assert.equal(ctx.rendered, null);
  assert.equal(ctx.title, "Rechazada");
  assert.ok(!ctx.host.innerHTML.includes("Lo cancelaste"), ctx.host.innerHTML);
  assert.ok(ctx.host.innerHTML.includes("Falta la orden &lt;firmada>"), ctx.host.innerHTML);
  assert.ok(ctx.host.innerHTML.includes("/my-requests"));
});

test("review 4: a state the receipt does not know leaves the receipt alone", async () => {
  const ctx = harness({ id: 7, estado: "ausente", turno_dt: "2026-12-10T08:00:00-03:00" });
  ctx.refrescar();
  await tick(); await tick();
  assert.equal(ctx.rendered, null);
  assert.equal(ctx.host.innerHTML, "<p>recibo</p>");
});
