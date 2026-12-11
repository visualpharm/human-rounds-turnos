// Zoonosis animals, both sides of the counter: «Mis animales» in the patient account
// (account-animals.mjs) and the panel's table of animals with the castration questions
// (admin-animals.mjs). Each story answers the module's own API from a local fetch, installed in
// beforeEach and restored after the story; the real modules draw everything.
import country from "../packs/ar/country.json";
import * as AccountAnimals from "../static/platform/account-animals.mjs";
import * as AdminAnimals from "../static/platform/admin-animals.mjs";

globalThis.SANA_COUNTRY_PHONE = country.phone;

export default {
  title: "Zoonosis/Animals",
  parameters: { layout: "padded" },
  beforeEach: () => {
    const previous = window.fetch;
    const disposers = [];
    window.__ZooStory = { disposers, previous };
    return () => {
      disposers.forEach((dispose) => { try { dispose(); } catch (_) { /* already gone */ } });
      window.fetch = previous;
      delete window.__ZooStory;
    };
  },
};

const reply = (body, status = 200) => Promise.resolve(new Response(JSON.stringify(body), {
  status, headers: { "Content-Type": "application/json" },
}));

const MY_ANIMALS = [
  { id: 1, nombre: "Michi", especie: "gato", raza: "Mestizo", sexo: "hembra", edad_anios: 2, castrado: false, turnos: [] },
  { id: 2, nombre: "Rocky", especie: "perro", raza: "Labrador", sexo: "macho", edad_anios: 4, castrado: true, castrado_en: "2026-05-04", turnos: [] },
];

const PANEL_ANIMALS = [
  { id: 1, nombre: "Rocky", especie: "perro", raza: "Mestizo", sexo: "macho", castrado: false, edad_anios: 3,
    dueno: { dni: "30111222", nombre: "Sofia Herrera", contacto: "" },
    visitas: [{ fecha: "2026-11-20T12:00:00", servicio: "Castracion de perro", estado: "aprobada", asistencia: null }] },
  { id: 2, nombre: "Michi", especie: "gato", raza: "Siames", sexo: "hembra", castrado: true, edad_anios: 1,
    dueno: { dni: "28555666", nombre: "Lucia Perez", contacto: "" }, visitas: [] },
];

const QUESTIONS = [
  { texto: "El animal ayuno 8 horas?", opciones: ["Si", "No"], especies: ["perro", "gato"], sexos: [], requerida: true },
];

function accountScreen(animals) {
  window.fetch = (input) => {
    const path = new URL(input instanceof Request ? input.url : input, window.location.href).pathname;
    if (path === "/api/account/animals") return reply({ animales: animals });
    return reply({}, 404);
  };
  const host = document.createElement("section");
  host.className = "dcard";
  host.style.maxWidth = "640px";
  requestAnimationFrame(() => window.__ZooStory?.disposers.push(AccountAnimals.mount(host, { navigate: () => {} })));
  return host;
}

function panelScreen(animals, editable) {
  window.fetch = (input) => {
    const path = new URL(input instanceof Request ? input.url : input, window.location.href).pathname;
    if (path === "/api/admin/animals") return reply({ animales: animals });
    if (path === "/api/admin/animal-questions") return reply({ preguntas: QUESTIONS, editable });
    return reply({}, 404);
  };
  const host = document.createElement("section");
  host.id = "sec-animales";
  requestAnimationFrame(() => window.__ZooStory?.disposers.push(AdminAnimals.mount(host, {})));
  return host;
}

export const MyAnimals = () => accountScreen(MY_ANIMALS);
export const MyAnimalsEmpty = () => accountScreen([]);
export const PanelTable = () => panelScreen(PANEL_ANIMALS, false);
export const PanelTableWithQuestions = () => panelScreen(PANEL_ANIMALS, true);
export const PanelEmpty = () => panelScreen([], false);
