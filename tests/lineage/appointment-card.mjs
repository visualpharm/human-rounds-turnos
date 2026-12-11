// The REAL appointment card (static/platform/appointment-card.mjs) for tests
// that run pieces of account-requests.mjs in a VM: the list only asks the card
// (`Card.cardHtml`, `Card.state`, …), so the tests hand it the production
// module, never a re-extracted copy.
import * as Cards from '../../static/platform/appointment-card.mjs';
import * as Dates from '../../static/platform/dates.mjs';
import * as Prep from '../../static/platform/prep.mjs';
import { runtime } from './runtime.mjs';

export { Cards, Dates, Prep };

// The catalog's fallback text with its {variables} filled in.
export const fill = (_key, vars, fallback) =>
  String(fallback || '').replace(/\{(\w+)\}/g, (m, k) => (vars && vars[k] != null ? String(vars[k]) : m));

// `create(env)` with the real dates and preparation modules unless the test
// names its own (`dates: null` is a host whose dates module has not loaded).
export function card(env = {}) {
  const pick = (key, real) => (key in env ? env[key] : real);
  const dates = pick('dates', Dates), prep = pick('prep', Prep), dependents = pick('dependents', null);
  const centers = env.centers || {};
  return Cards.create({
    T: env.T || fill,
    esc: env.esc,
    dates: () => dates,
    prep: () => prep,
    dependents: () => dependents,
    serviceName: env.serviceName || ((it, fallback) => it.servicio_nombre || it.servicio_id || fallback),
    center: env.center || (it => centers[it.centro_slug] || {}),
  });
}

// «Cómo prepararte» as the card of a pending request draws it ("" when the
// card has no box), over the preparation module the test names.
export function prepBox(prep, it, env = {}) {
  const html = card({ dates: null, esc: String, ...env, prep }).cardHtml({ id: 1, estado: 'pendiente', ...it }, { idx: 0 });
  const at = html.indexOf('<div class="mt-prepbox">');
  return at < 0 ? '' : html.slice(at, html.lastIndexOf('</div></section>'));
}

// The globals a VM slice of account-requests.mjs reads for its cards.
export function cardGlobals(env = {}) {
  return { Cards, Card: card(env) };
}

// The list's own thin wrappers around the card, declared in account-requests.mjs.
export const CARD_WRAPPERS = ['turnoDt', 'esAprob', 'esPasado', 'fechaConcreta', 'turnoTexto'];

// The wizard's receipt (service.mjs successSummaryHtml), run verbatim in a VM
// over the real card: `wiz` is what the wizard holds after sending (with its
// `successResp`), `env` overrides the page's globals.
export function receiptHtml(wiz, env = {}) {
  const c = runtime('app/modules/turnos/service.mjs', ['successSummaryHtml', 'pacienteDelTurno', 'profesionalDelTurno', 'turnoFila', 'Card'], {
    T: fill, Dates: null, Prep: null, Format: null, esc: String, Cards, cardApi: null, MEDICO_FOTO: {},
    servicioNombre: () => 'Cardiología', centroNombre: 'Hospital', centro: { address: 'Shaw 250' }, data: {},
    servicio: { id: 'cardio', modo: 'turnos', centro: 'hospital' }, centroAnimales: () => false,
    personName: p => [p && p.nombre, p && p.apellido].filter(Boolean).join(' '), vinculoDe: () => '',
    ...env, wiz: { successResp: {}, ...wiz },
  });
  return c.successSummaryHtml();
}
