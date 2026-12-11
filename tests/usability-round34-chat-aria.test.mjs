// Usability round 34, J9: a slot link's accessible name was the template «Sacar turno el {fecha} a las {hora}»
// filled with the card's day label, so a slot of tomorrow read «Sacar turno el Mañana a las 08:00» (en:
// «Book the appointment on Tomorrow at 08:00»). The server now writes each card's whole accessible name in
// the turn's language (`aria`, from the one friendly-date formatter: «mañana, viernes 4, 08:00»), and the
// widget prints it as it comes; the template stays only for a card without one.
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import vm from "node:vm";

const widgetSrc = readFileSync(new URL("../static/platform/chat-widget.mjs", import.meta.url), "utf8");

function nodo(tag) {
  return {
    tagName: tag, className: "", textContent: "", href: "", attrs: {}, children: [],
    appendChild(hijo) { this.children.push(hijo); return hijo; },
    setAttribute(k, v) { this.attrs[k] = v; },
  };
}

function cargar() {
  const inicio = widgetSrc.indexOf("function textoDeTurnos");
  const fin = widgetSrc.indexOf("\n  function addStarterChips", inicio);
  assert.ok(inicio >= 0 && fin > inicio);
  const ctx = vm.createContext({
    window: { document: { documentElement: { getAttribute: () => "es" } } },
    T(_key, vars, fallback) {
      return String(fallback).replace(/\{(\w+)\}/g, (todo, k) => (vars && vars[k] != null ? String(vars[k]) : todo));
    },
  });
  ctx.document = { createElement: nodo, createTextNode: (texto) => ({ esTexto: true, textContent: texto }) };
  ctx.msgsEl = { appendChild() {} };
  ctx.scrollAlFinal = () => {};
  ctx.guardarEstado = () => {};
  return vm.runInContext("(function () {\n" + widgetSrc.slice(inicio, fin) + "\nreturn addTurnosEnRespuesta;\n})()", ctx);
}

const links = (n) => (n.children || []).flatMap((c) => (c.tagName === "a" && c.className === "stzc-slot-time" && c.attrs["aria-label"] ? [c] : links(c)));

test("a card of tomorrow is named by the server's whole phrase, never «el Mañana»", () => {
  const add = cargar();
  const wrap = add([{ dia: "2026-12-04", hora: "08:00", href: "/service/x/book?slot=2026-12-04T08:00",
    fecha_etiqueta: "Mañana", aria: "Sacar turno mañana, viernes 4, 08:00", nombre: "Pediatría",
    centro: "CAPS Norte", servicio_href: "/service/x" }], "",
    { aria: "Sacar turno el {fecha} a las {hora}" });
  const [a] = links(wrap);
  assert.equal(a.attrs["aria-label"], "Sacar turno mañana, viernes 4, 08:00");
});

test("a card without its own phrase keeps the template", () => {
  const add = cargar();
  const wrap = add([{ dia: "2026-12-10", hora: "09:00", href: "/service/x/book?slot=2026-12-10T09:00",
    fecha_etiqueta: "Jueves 10 de diciembre", nombre: "Pediatría", centro: "CAPS Norte",
    servicio_href: "/service/x" }], "", { aria: "Sacar turno el {fecha} a las {hora}" });
  const [a] = links(wrap);
  assert.equal(a.attrs["aria-label"], "Sacar turno el Jueves 10 de diciembre a las 09:00");
});
