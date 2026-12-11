// static/platform/appointment-card.mjs is THE card of a patient's appointment.
// This story calls its real create(env).cardHtml() for a pending and an
// approved turno, never copied markup.
import * as Card from "../static/platform/appointment-card.mjs";

export default {
  title: "Public site/Tarjeta de turno",
  parameters: { layout: "padded" },
};

const day = (n) => {
  const d = new Date(Date.now() + n * 24 * 60 * 60 * 1000);
  return d.toISOString().slice(0, 10) + "T10:30:00-03:00";
};

function card(row) {
  Card.injectCss(document);
  const api = Card.create({
    center: () => ({ name: "Centro Costa Ficticio", address: "Calle 1 100" }),
  });
  const host = document.createElement("div");
  host.innerHTML = api.cardHtml(row, {});
  return host;
}

export const Aprobado = () =>
  card({ id: 1, estado: "aprobada", servicio_nombre: "Clínica general", turno: day(7) });
export const Pendiente = () =>
  card({ id: 2, estado: "pendiente", servicio_nombre: "Odontología", turno: day(10) });
