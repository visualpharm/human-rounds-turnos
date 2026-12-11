// «Tu opinión»: one field for the hospital's staff. What they write goes to the Human Rounds
// team by mail; the staff never sees a list of opinions.
function dependency(name) {
  const url = window.SANA_STATIC?.[name];
  if (!url) throw new Error('[static] ' + name + ' is not in window.SANA_STATIC');
  return import(url);
}
const [I18n, Session] = await Promise.all([
  dependency('platform/i18n.mjs'), dependency('platform/admin-session.mjs'),
]);
// The screen the person came from (the form lives on its own screen, so its own path says nothing).
const referrerPath = () => {
  try {
    const from = new URL(document.referrer);
    return from.origin === location.origin && from.pathname !== location.pathname ? from.pathname : '';
  } catch { return ''; }
};
const T = (key, fallback) => I18n.t('admin.opinion.' + key, null, fallback);
const esc = value => String(value ?? '').replace(/[&<>"']/g, c => ({
  '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;',
})[c]);

// One form, two places: its own screen (`/admin/opinion`) and the window the floating
// «Tu opinión» button opens on every other screen (admin-help.mjs). The window passes
// `page` (the screen it is open on) and `screenshot` (draws what the person sees); with
// `screenshot` the form shows the tick that attaches it, on by default every time.
export function mount(host, { status = document.getElementById('opinion-status'), page = referrerPath, screenshot = null } = {}) {
  let active = true;
  const controller = new AbortController();
  const notify = text => { status.textContent = text; status.hidden = !text; };

  function form() {
    host.innerHTML = '<form class="op-form" novalidate>'
      + '<label class="op-label" for="op-text">' + esc(T('label', '¿Qué te falta? ¿Qué te gustaría que haga el sistema?')) + '</label>'
      + '<textarea id="op-text" class="cnt-in op-text" rows="6" maxlength="2000" placeholder="'
      + esc(T('placeholder', 'Sin datos de pacientes, por favor.')) + '"></textarea>'
      + (screenshot ? '<label class="op-shot"><input type="checkbox" checked> <span>'
        + esc(T('screenshot', 'Adjuntar una captura de esta pantalla')) + '</span></label>' : '')
      + '<div class="op-ctl"><button type="submit" class="btn btn-accent op-send">' + esc(T('send', 'Enviar')) + '</button></div></form>';
    const el = host.querySelector('form');
    const text = host.querySelector('#op-text');
    const send = host.querySelector('.op-send');
    const attach = host.querySelector('.op-shot input');
    el.addEventListener('submit', async event => {
      event.preventDefault();
      notify('');
      const message = text.value.trim();
      if (message.length < 3) { notify(T('err_message', 'Escribí unas palabras para poder enviarlo.')); text.focus(); return; }
      send.disabled = true;
      send.textContent = T('sending', 'Enviando…');
      let failure = '';
      try {
        const body = { message, page: page() };
        // The picture is best effort: a browser that cannot draw it sends the words alone.
        const shot = attach && attach.checked ? await screenshot().catch(() => null) : null;
        if (shot) body.screenshot = shot;
        const response = await fetch('/api/admin/opinion', {
          method: 'POST', credentials: 'same-origin', signal: controller.signal,
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify(body),
        });
        if ([401, 403].includes(response.status) && await Session.confirmar(response, undefined, () => active)) return;
        if (response.status === 429) failure = T('err_limit', 'Ya escribiste varias veces. Probá de nuevo más tarde.');
        else if (!response.ok) failure = T('err_generic', 'No se pudo enviar. Probá de nuevo.');
        if (!failure && active) { thanks(); return; }
      } catch (error) {
        if (error.name === 'AbortError') return;
      }
      if (failure || active) {
        notify(failure || T('err_generic', 'No se pudo enviar. Probá de nuevo.'));
        send.disabled = false;
        send.textContent = T('send', 'Enviar');
      }
    });
  }

  function thanks() {
    notify('');
    host.innerHTML = '<p class="op-thanks" role="status">' + esc(T('thanks', 'Gracias, lo leemos.')) + '</p>'
      + '<button type="button" class="btn op-again">' + esc(T('another', 'Escribir otra')) + '</button>';
    host.querySelector('.op-again').addEventListener('click', form);
  }

  form();
  const ready = Promise.resolve();
  // The window calls it on every opening: the tick is on by default every time, not only the first.
  const reopen = () => { const box = host.querySelector('.op-shot input'); if (box) box.checked = true; };
  return { ready, reopen, focus() { host.querySelector('#op-text, .op-again')?.focus(); }, destroy() { active = false; controller.abort(); } };
}
