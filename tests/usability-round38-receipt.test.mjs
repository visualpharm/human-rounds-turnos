/* usability-round38-receipt.test.mjs — usability round 38, J3 (c1): the chat
   beside the receipt moved the turno («sí» → «Listo, tu turno pasó al …») and
   the receipt under it kept the old day, hour and doctor until a reload. The
   chat already tells the page (`stz:turnos-changed`, held server-side by
   tests/test_usability_round38_chat.py); only «Mis turnos» listened. This pins
   the wizard side: `reciboTrasElChat` (cut from service.mjs and run as is)
   reads the request again and redraws the receipt from the server's row — new
   day, hour, the server's doctor — and a cancelled request stops showing a
   receipt at all. Outside the receipt it reads nothing.

   Run:  node --test tests/usability-round38-receipt.test.mjs   (from the root) */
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

function harness(step, row) {
  const calls = [];
  const ctx = {
    T: (k, v, f) => f,
    MIS_TURNOS: "/my-requests",
    currentStep: step,
    wiz: {
      successResp: { id: 7, estado: "pendiente" },
      slotDia: "2026-12-10", slotHora: "08:00", preferencia: null,
      slotMedico: "Ana Mañana", slotMedicoId: "ana-manana", slotUnico: null, holdMedico: null,
    },
    host: { innerHTML: "" },
    title: "",
    rendered: null,
    fetched: [],
    disposeCoverage() {}, setSteps() {}, setSub() {},
    setTitle(t) { ctx.title = t; },
    renderSuccess(resp) { ctx.rendered = resp; },
    fetch(url) {
      ctx.fetched.push(url);
      return Promise.resolve({ ok: true, json: () => Promise.resolve({ solicitud: row }) });
    },
  };
  vm.runInNewContext(cut("turnoDelPedido") + "\n" + cut("reciboTrasElChat") +
    "\nthis.refrescar = reciboTrasElChat;", ctx);
  return { ctx, calls };
}

const tick = () => new Promise((r) => setTimeout(r, 0));

test("J3: a turno the chat moved redraws the receipt with the new day, hour and doctor", async () => {
  const { ctx } = harness("success", {
    id: 7, estado: "pendiente", turno_dt: null, hold: { dia: "2026-12-11", hora: "15:20" },
    medico_asignado: "Bruno Tarde",
  });
  ctx.refrescar();
  await tick(); await tick();
  assert.deepEqual(ctx.fetched, ["/api/requests/7"]);
  assert.ok(ctx.rendered, "the receipt was not redrawn");
  assert.equal(ctx.wiz.slotDia, "2026-12-11");
  assert.equal(ctx.wiz.slotHora, "15:20");
  // the doctor picked with the old time gives way to the server's
  assert.equal(ctx.wiz.slotMedico, null);
  assert.equal(ctx.rendered.medico_asignado, "Bruno Tarde");
});

test("J3: a confirmed turno reads its own time", async () => {
  const { ctx } = harness("success", { id: 7, estado: "aprobada", turno_dt: "2026-12-14T09:40:00-03:00" });
  ctx.refrescar();
  await tick(); await tick();
  assert.equal(ctx.wiz.slotDia, "2026-12-14");
  assert.equal(ctx.wiz.slotHora, "09:40");
  assert.equal(ctx.rendered.estado, "aprobada");
});

test("J3: a turno the chat cancelled is no longer shown as a receipt", async () => {
  const { ctx } = harness("success", { id: 7, estado: "cancelada" });
  ctx.refrescar();
  await tick(); await tick();
  assert.equal(ctx.rendered, null);
  assert.equal(ctx.title, "Turno cancelado");
  assert.ok(ctx.host.innerHTML.includes("/my-requests"));
  assert.ok(!ctx.host.innerHTML.includes("08:00"));
});

test("J3: outside the receipt nothing is read", async () => {
  const { ctx } = harness("horario", { id: 7, estado: "pendiente" });
  ctx.refrescar();
  await tick();
  assert.deepEqual(ctx.fetched, []);
});

test("J3: the wizard listens to the chat's event", () => {
  assert.match(SERVICE, /window\.addEventListener\("stz:turnos-changed", reciboTrasElChat\)/);
});
