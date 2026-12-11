/* Arranque del wizard sin pantallas de paso (responsable del producto, 2026-07-27: "i get to this
   screen with 2 screens refreshing automatically, visible for a fraction of a
   second"). Llegar con ?slot= y sesión abierta resuelve "Cuándo" y "Tu cuenta"
   sin preguntar nada: mientras eso pasa se muestra UNA pantalla de espera, no
   el cromo de cada paso. Y en el último paso el contador no se dibuja. */
import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';

const src = fs.readFileSync(new URL('../app/modules/turnos/service.mjs', import.meta.url), 'utf8');

test('el wizard no arranca antes de que sus módulos canónicos terminen de cargar', () => {
  assert.match(src, /Promise\.all\(\[i18nReady, edadLista, calLista, datesLista, formatLista, prepLista, tsLista, cardLista\]\)\.then\(function \(\) \{\s*renderForm\(formHost,/);
  // the appointment card (Confirmá, the receipt) fails open: the turno in one line
  assert.match(src, /var cardLista = importStatic\("platform\/appointment-card\.mjs"\)[\s\S]{0,120}\.catch\(function \(\) \{/);
  assert.match(src, /var edadLista = importStatic\("platform\/age\.mjs"\)[\s\S]{0,180}\.catch\(function \(\) \{/);
  assert.match(src, /var calLista = importStatic\("platform\/calendar-grid\.mjs"\)[\s\S]{0,180}\.catch\(function \(\) \{/);
  assert.match(src, /var formatLista = importStatic\("platform\/format\.mjs"\)\.then\(function \(m\) \{\s*Format = m;\s*\}\);/);
  assert.match(src, /var prepLista = importStatic\("platform\/prep\.mjs"\)\.then\(function \(m\) \{\s*Prep = m;\s*\}\);/);
});

test('mientras el wizard avanza solo muestra una única pantalla de espera', () => {
  // a change that already carries its new time advances alone too (round 12, J34)
  assert.match(src, /var avanzandoSolo = !!slotParam\(\) && \(MODE === "turno" \|\| ELEGIR_PRIMERO \|\| !!ordenPrecargada \|\| !!CAMBIO\)/);
  assert.match(src, /function pantallaEspera\(\)[\s\S]{0,320}wz-boot/);
  // los dos pasos que se resuelven solos no pintan su propio cromo
  assert.match(src, /function stepHorario\(\)[\s\S]{0,200}if \(!pantallaEspera\(\)\) \{/);
  assert.match(src, /function stepCuenta\(\)[\s\S]{0,200}if \(!pantallaEspera\(\)\) \{/);
  // cualquier pantalla que sí mira una persona apaga el modo espera
  assert.match(src, /function stepHeader\(key\)[\s\S]{0,260}avanzandoSolo = false;/);
});

test('la sesión y las personas a cargo se piden en paralelo con los turnos', () => {
  assert.match(src, /if \(avanzandoSolo\) \{ sesionPrefetch = fetchSesion\(\); depsPrefetch = fetchDependientes\(\); \}/);
  assert.match(src, /var pedido = sesionPrefetch \|\| fetchSesion\(\);\s*\n\s*sesionPrefetch = null;/);
  // quien se acaba de loguear no puede leer un prefetch pedido sin su sesión
  assert.match(src, /var pedido = \(!viaAuth && depsPrefetch\) \|\| fetchDependientes\(\);/);
});

test('el contador usa sólo los pasos estimados que la persona necesita', () => {
  assert.match(src, /Array\.isArray\(data\.pasos_estimados\)/);
  assert.match(src, /function ensureStep\(key\)/);
  assert.doesNotMatch(src, /function stepHeader\(key\) \{\s*ensureStep\(key\)/);
  assert.match(src, /function renderSlots\(d\) \{\s*ensureStep\("horario"\)/);
  assert.match(src, /function mountAuth\(formulario\) \{\s*ensureStep\("cuenta"\)/);
  assert.match(src, /if \(STEP_KEYS\.length < 2\) \{ setSteps\(""\); return ""; \}/);
  // "Paso {n} de {total}" pasó por T() (i18n 2026-08-04); n y STEP_KEYS.length
  // viajan como variables del catálogo, no ya concatenados en el string crudo.
  assert.match(src, /T\("service\.step\.aria", \{ n: n, total: STEP_KEYS\.length \}, "Paso \{n\} de \{total\}"\)/);
  assert.doesNotMatch(src, /pintados\[key\]/);
});

/* El ingreso federado (/auth/sso?next=…) es una navegación de página COMPLETA:
   al volver, el wizard arranca de cero. Todo lo que la persona ya hizo tiene
   que estar en la URL + sessionStorage o se pierde — te volvía a pedir la orden
   después de loguearte (responsable del producto, 2026-07-27). */
test('la orden aceptada queda en el handoff y en la URL', () => {
  assert.match(src, /function guardarOrdenHandoff\(\)[\s\S]{0,400}sessionStorage\.setItem\("st_order_pending"/);
  assert.match(src, /ponerOrdenEnUrl\(wiz\.token\)/);
  // se guarda al ACEPTARLA, no apenas se analiza
  // (one door, ordenAceptada: on the phone of «sacale una foto» it hands the
  // token back to the computer instead, order_pairing.py)
  assert.match(src, /function ordenAceptada\(confirmed\) \{\s*\n\s*if \(PAIR\) \{ pairAttach\(!!confirmed\); return; \}\s*\n\s*wiz\.pair = null;[^\n]*\n\s*guardarOrdenHandoff\(\);\s*\n\s*afterOrden\(\);/);
  assert.match(src, /else ordenAceptada\(false\);/);
  assert.match(src, /\$\("#wz-seguro", host\)\.addEventListener\("click", function \(\) \{\s*\n\s*ordenAceptada\(true\);/);
  // the computer adopts the phone's order through the same handoff
  assert.match(src, /function pairAdopt\(j\)[\s\S]{0,500}else \{ guardarOrdenHandoff\(\); afterOrden\(\); \}/);
});

test('un documento que frenó en la pantalla de duda no se persiste', () => {
  // la rama del veredicto dudoso llama a stepDocDudoso y NADA más
  assert.match(src, /if \(ai\.documento && ai\.documento\.es_orden === false\) stepDocDudoso\(\);/);
  assert.doesNotMatch(src, /guardarOrdenHandoff\(\);\s*\n?\s*stepDocDudoso\(\)/);
});

test('cambiar o enviar la orden limpia el handoff', () => {
  const olvidos = src.match(/olvidarOrdenHandoff\(\)/g) || [];
  assert.ok(olvidos.length >= 4, `esperaba al menos 4 limpiezas, hay ${olvidos.length}`);
  assert.match(src, /olvidarOrdenHandoff\(\);\s*\/\/ la orden ya es de la solicitud/);
});

test('el horario elegido a mano viaja en la URL, y se borra al soltarlo', () => {
  assert.match(src, /recordarSlotEnUrl\(dia, hora\);/);
  const limpiezas = src.match(/recordarSlotEnUrl\(null, null\)/g) || [];
  // Both auth-summary and confirmation can now return to the grid. Each exit
  // must clear the selected slot rather than reusing it behind the user's
  // back; the service-choice route is the fourth existing release path.
  // Fix 4 adds a fifth one: when navigating back via popstate, replayStep
  // clears the slot parameter to prevent stale URLs (issue 4).
  // «Cambiar día» adds the sixth: the new time was taken, back to the grid.
  assert.equal(limpiezas.length, 6, 'seis salidas que sueltan el turno (cuatro + popstate back + Cambiar día)');
  assert.match(src, /wz-auth-change-time[\s\S]{0,700}recordarSlotEnUrl\(null, null\)/,
    'Cambiar horario también libera el turno antes de volver a la grilla');
});

/* Un ?slot= que ya no está en la agenda mandaba a la grilla sin decir nada: el
   aviso «lo acaba de tomar otra persona» sólo salía cuando fallaba el hold, no
   cuando el turno directamente desapareció. */
test('un turno que ya no está en la agenda se explica', () => {
  // el aviso pasó por T() (i18n 2026-08-04); el castellano vive en el
  // fallback de service.slots.notice_gone, ya no pegado a un "=" literal.
  // Since 15.11 (hr-patient review #7) the notice names the lost time and the
  // grid opens on that day: perdido() keeps the day and builds the sentence.
  assert.match(src, /if \(!pre && !slotSaltado && slotParam\(\)\) \{[\s\S]{0,200}perdido\(String\(slotParam\(\)\)\.split\("T"\)\[0\][^\n]*"gone"\)/);
  assert.match(src, /function perdido\(dia, hora, motivo, texto\) \{[\s\S]{0,1100}T\("service\.slots\.notice_gone_when", \{ when: when \}, "\{when\}: ese turno ya no está libre/);
  assert.match(src, /var ancla = diaPerdido \|\| wiz\.slotDia/);
  // el aviso se consume una sola vez y no vuelve al cambiar de horario
  assert.match(src, /if \(!pre && !slotSaltado && slotParam\(\)\) \{\s*\n\s*slotSaltado = true;/);
});

/* Primero el horario, después la orden (responsable del producto, 2026-11-16):
   el botón de una tarjeta «con orden» es la hora. Llegar con ?slot= reserva
   esa hora mientras la persona busca la orden, el paso «Subí tu orden» la
   nombra, y al subirla se pasa derecho a la cuenta / Confirmá. El recorrido
   real lo prueba tests/e2e/booking-time-then-order.spec.mjs. */
test('con ?slot= en una prestación con orden: la hora se reserva y la orden es el paso siguiente', () => {
  assert.match(src, /function tomarSlotElegido\(\) \{\s*if \(holdPrevio \|\| MODE !== "orden" \|\| ELEGIR_PRIMERO \|\| ordenPrecargada \|\| !slotParam\(\)\) return;/);
  assert.match(src, /function tomarSlotElegido\(\)[\s\S]{0,700}return holdTomar\(pre\.dia, pre\.hora, pre\.medico_id\)/);
  // una hora que ya no está se explica en la grilla, con el mismo aviso
  assert.match(src, /function tomarSlotElegido\(\)[\s\S]{0,600}perdido\(String\(want\)\.split\("T"\)\[0\][^\n]*"gone"\)/);
  // el arranque la reserva antes de pedir la orden
  assert.match(src, /tomarSlotElegido\(\); startOrdenConEdad\(\);/);
  // el paso de la orden nombra la hora elegida
  assert.match(src, /function subOrden\(\)[\s\S]{0,500}T\("service\.order\.upload_sub_when", \{ when: '<span class="wz-sub-when">' \+ esc\(cuando\) \+ "<\/span>" \}, "Turno elegido: \{when\}\./);
  // la fecha y la hora son el dato clave: se leen oscuras, como en «Tu turno»
  // (2026-11-16), nunca en el gris de la línea, ni --hint-ink ni transparente
  const when = /\.wz-sub-when\{([^}]*)\}/.exec(src);
  assert.ok(when, "the chosen time has its own style");
  assert.match(when[1], /(^|;)color:var\(--text\)(;|$)/);
  assert.doesNotMatch(when[1], /hint-ink|text-[2-4]|transparent|opacity/);
  // subida la orden no se confirma nada antes de saber si la hora quedó reservada
  // (espera acotada: un pedido de agenda colgado no retiene una orden ya leída)
  assert.match(src, /function afterOrden\(\) \{[\s\S]{0,500}if \(holdPrevio && !holdPrevioListo\) \{[\s\S]{0,400}holdPrevio\.then\(function \(\) \{ if \(seguir\) seguir\(\); \}\);\s+var espera = setTimeout\(/);
  // buscar el papel puede durar más que la reserva: se vuelve a tomar antes
  // de saltar la grilla, y si la hora ya es de otra persona se dice ahí
  assert.match(src, /if \(wiz\.preferencia && slotPrevio && wiz\.slotDia && wiz\.slotHora\) \{[\s\S]{0,200}holdTomar\(dia, hora, wiz\.slotMedicoId\)\.then\(function \(ok\) \{\s+if \(ok\) \{ stepCuenta\(\); return; \}\s+olvidarSlot\(\);\s+perdido\(dia, hora, holdMotivo, holdAviso\);\s+stepHorario\(\);/);
  assert.match(src, /if \(wiz\.preferencia\) stepCuenta\(\);\s+else stepHorario\(\);/);
  // «No tengo la orden» devuelve la hora a la agenda
  assert.match(src, /function stepNoOrden\(\) \{[\s\S]{0,200}if \(slotPrevio\) \{ slotPrevio = false; olvidarSlot\(\); holdLiberar\(\); \}/);
  // el paso sólo nombra una hora mientras puede estar reservada
  assert.match(src, /if \(!cuando && holdPrevio && !holdPrevioListo && !slotSaltado && slotParam\(\)\)/);
});

/* La columna de 300px del grid es PARA la foto: un PDF no tiene preview, y
   reservarla igual dejaba el contenido en 284px pegado al borde izquierdo. */
test('la pantalla de duda sólo pide dos columnas cuando hay foto', () => {
  assert.match(src, /"@media\(min-width:640px\)\{\.wz-err--foto\{grid-template-columns/);
  assert.match(src, /'<div class="sec"><div class="wz-err' \+ \(wiz\.ordenPreview \? " wz-err--foto" : ""\)/);
  // la regla vieja, sin variante, no vuelve
  assert.doesNotMatch(src, /\{\.wz-err\{grid-template-columns/);
});

test('el celular de «sacale una foto» sólo sube la orden: sin hold, sin login, sin contador', () => {
  // the phone's branch runs before the one that takes the slot and asks the session
  assert.match(src, /else if \(PAIR\) stepOrden\(\);\s*\n\s*else if \(ELEGIR_PRIMERO \|\| ordenPrecargada\) stepHorario\(\);\s*\n\s*else \{ tomarSlotElegido\(\); startOrdenConEdad\(\); \}/);
  assert.match(src, /if \(PAIR\) STEP_KEYS = \["orden"\];/);
  // the code is only on a computer (fine pointer), never on the phone itself
  assert.match(src, /var PAIR_DESK = !PAIR && MODE === "orden" && !!\(window\.matchMedia &&\s*\n\s*window\.matchMedia\("\(hover:hover\) and \(pointer:fine\)"\)\.matches\);/);
  // the computer's poll stops as soon as its step is gone
  assert.match(src, /if \(!p \|\| !\$\("#wz-pair", host\)\) return;  \/\/ the step was left: stop/);
});

test('the order from the phone is not lost when it arrives late or the step is entered again', () => {
  // an answer that finds the step gone keeps the order for the next entry
  assert.match(src, /if \(j && j\.state === "ready"\) \{\s*\n\s*p\.ready = j;\s*\n\s*if \(\$\("#wz-pair", host\)\) \{ wiz\.pair = null; pairAdopt\(j\); \}\s*\n\s*return;/);
  assert.match(src, /if \(p && p\.ready\) \{ wiz\.pair = null; pairAdopt\(p\.ready\); return; \}/);
  // a code about to expire is asked once more before it is replaced
  assert.match(src, /function pairStart\(\)[\s\S]{0,700}pairAsk\(p\)\.then\(function \(j\) \{[\s\S]{0,300}pairStart\(\);/);
  // every pairing call names the browser, like the order upload
  const calls = src.match(/fetch\("\/api\/order-pairing[^\n]*\n[^\n]*/g) || [];
  assert.equal(calls.length, 3);
  for (const c of calls) assert.match(c, /headers: analyzeHeaders\(\)/);
});

test('the time grid offers dates and hours only: no weekday or morning/afternoon chips (Ivan 2026-11-28)', () => {
  assert.doesNotMatch(src, /wz-filtro|data-filtro|"weekday="|"band="|sin_coincidencias|service\.slots\.(filter_|band_|when_)/);
  assert.match(src, /function slotsUrl\(\) \{/);
});

test('the phone that could not save its photo is told what to do next', () => {
  assert.match(src, /function pairSinGuardar\(status\) \{/);
  assert.match(src, /if \(status === 413\) return T\("service\.pair\.too_large"/);
  assert.match(src, /if \(status === 400\) return T\("service\.analyze\.cant_read"/);
  assert.match(src, /if \(PAIR && !wiz\.token\) \{ showUploadError\(pairSinGuardar\(res\.status\)\); return; \}/);
  // no network: its own sentence, on the upload and on the hand-back
  const sinRed = src.match(/T\("service\.pair\.no_connection", null, "[^"]+"\)/g) || [];
  assert.equal(sinRed.length, 1);
  assert.match(src, /if \(PAIR\) showUploadError\(pairSinConexion\(\)\);/);
  assert.match(src, /\}\)\.catch\(function \(\) \{ showUploadError\(pairSinConexion\(\)\); \}\);/);
});
