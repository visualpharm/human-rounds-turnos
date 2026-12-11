import test from "node:test";
import assert from "node:assert/strict";
import * as HoursEditor from "../static/platform/admin-hours-editor.mjs";

test("the canonical hours module renders selected weekdays without shadowing its label factory", () => {
  const html = HoursEditor.editorHtml([
    { centro: "synthetic-center", franjas: [{ dias: [1, 3], desde: "09:00", hasta: "12:00" }], excepciones: [] },
  ], {});
  assert.equal((html.match(/data-franja-dia/g) || []).length, 7);
  assert.match(html, /data-franja-dia value="1" checked/);
  assert.match(html, /data-franja-dia value="3" checked/);
  assert.doesNotMatch(html, /data-franja-dia value="2" checked/);
});

test("closures that already ended fold behind one count; the rows keep their own index", () => {
  const cierres = [
    { tipo: "cerrado", fecha: "2026-10-01" },
    { tipo: "cerrado", desde_fecha: "2026-11-20", hasta_fecha: "2026-11-30" },
    { tipo: "cerrado", fecha: "2026-09-01" },
  ];
  const row = (e, i) => `<li data-i="${i}"></li>`;
  const html = HoursEditor.closureRowsHtml(cierres, "2026-11-27", row);
  assert.match(html, /<details class="hor-pasados"><summary>2 cierres pasados<\/summary>/);
  // The one still running stays in sight, before the folded ones.
  assert.ok(html.indexOf('data-i="1"') < html.indexOf("<details"));
  assert.ok(html.indexOf('data-i="0"') > html.indexOf("<details"));
  assert.ok(html.indexOf('data-i="2"') > html.indexOf("<details"));
  assert.match(HoursEditor.closureRowsHtml(cierres.slice(0, 1), "2026-11-27", row), /<summary>1 cierre pasado</);
  // Without a today nothing is folded.
  assert.doesNotMatch(HoursEditor.closureRowsHtml(cierres, "", row), /<details/);
  assert.equal(HoursEditor.closureRowsHtml([], "2026-11-27", row), "");
});

test("a doctor at several centers reads every center's hours at the top of the record", () => {
  const html = HoursEditor.editorHtml([{ centro: "c", franjas: [], excepciones: [] }], { resumenHtml: '<ul class="hor-resumen"></ul>' });
  assert.ok(html.indexOf('<ul class="hor-resumen">') !== -1);
  assert.ok(html.indexOf('<ul class="hor-resumen">') < html.indexOf("data-franja-dia") || html.indexOf("data-franja-dia") === -1);
});

test("a scheduled change of hours is one line with its date, its hours and its own cancel", () => {
  const changes = [{ desde: "2026-12-01", franjas: [{ dias: [2], desde: "08:00", hasta: "12:00" }] }, { desde: "2026-12-15", franjas: [] }];
  const html = HoursEditor.scheduledChangesHtml(changes, 0, () => "martes 8–12", () => "1 dic");
  assert.match(html, /<span>Desde el 1 dic: martes 8–12<\/span>/);
  assert.match(html, /data-cancel-change="0:2026-12-01">Cancelar cambio</);
  assert.match(html, /Desde el 1 dic: sin horarios/);
  assert.match(html, /data-cancel-change="0:2026-12-15"/);
  // A doctor's own account reads the line and cannot cancel it.
  const readOnly = HoursEditor.scheduledChangesHtml(changes, 0, () => "martes 8–12", () => "1 dic", true);
  assert.match(readOnly, /hor-cambio/);
  assert.doesNotMatch(readOnly, /data-cancel-change/);
  assert.equal(HoursEditor.scheduledChangesHtml([], "svc"), "");
  assert.equal(HoursEditor.scheduledChangesHtml(undefined, "svc"), "");
});

test("the start date of the hours defaults to today, never earlier, and is absent without a today", () => {
  const html = HoursEditor.effectiveFromHtml("2026-11-27", "");
  assert.match(html, /data-horario-desde min="2026-11-27" value="2026-11-27"/);
  // No «Desde» in the label: that word is the hour column's.
  assert.match(html, /<label class="hor-section-label" for="hor-rigen-desde">Cambio válido a partir del<\/label>/);
  assert.match(HoursEditor.effectiveFromHtml("2026-11-27", "2026-12-01"), /value="2026-12-01"/);
  assert.match(HoursEditor.effectiveFromHtml("2026-11-27", "2026-11-01"), /value="2026-11-27"/);
  assert.equal(HoursEditor.effectiveFromHtml("", "2026-12-01"), "");
  const editor = HoursEditor.editorHtml([{ centro: "c", franjas: [{ dias: [1], desde: "09:00", hasta: "12:00" }], excepciones: [],
    _cambios_horario: [{ desde: "2026-12-01", franjas: [{ dias: [2], desde: "08:00", hasta: "12:00" }] }] }],
    { hoy: "2026-11-27", resumenCambio: () => "martes 8–12", diaCambio: () => "1 dic" });
  assert.equal((editor.match(/data-horario-desde/g) || []).length, 1);
  assert.match(editor, /Desde el 1 dic: martes 8–12/);
  // Right under the hours it dates: after «Agregar horario», before the scheduled change and the
  // booking window, never at the foot of the card.
  const at = (needle) => editor.indexOf(needle);
  assert.ok(at("data-add-franja") < at("data-horario-desde"));
  assert.ok(at("data-horario-desde") < at("hor-cambio"));
  assert.ok(at("hor-cambio") < at("med-dias-anticipacion") || at("med-dias-anticipacion") === -1);
  // Several centers: the field under each one's hours, each with its own label target.
  const two = HoursEditor.editorHtml([
    { centro: "a", franjas: [{ dias: [1], desde: "09:00", hasta: "12:00" }], excepciones: [] },
    { centro: "b", franjas: [{ dias: [2], desde: "09:00", hasta: "12:00" }], excepciones: [] }],
    { hoy: "2026-11-27", rigenDesde: "2026-12-01" });
  assert.equal((two.match(/data-horario-desde min="2026-11-27" value="2026-12-01"/g) || []).length, 2);
  assert.match(two, /for="hor-rigen-desde"/);
  assert.match(two, /for="hor-rigen-desde-1"/);
});

test("one start day whatever field it is put in: mirrored, half-typed included, unreadable or past back to today", () => {
  const a = { value: "2026-11-27" }, b = { value: "2026-11-27" };
  b.value = "2026-12-15";
  assert.equal(HoursEditor.mirrorStart([a, b], b, "2026-11-27"), true);
  assert.equal(a.value, "2026-12-15");
  // Half-typed in one: the other never keeps showing a day the save would not read.
  a.value = "";
  HoursEditor.mirrorStart([a, b], a, "2026-11-27");
  assert.equal(b.value, "");
  // Left unreadable («8/12/26»), or with a day already past: today, in every field, in sight.
  HoursEditor.mirrorStart([a, b], a, "2026-11-27", true);
  assert.deepEqual([a.value, b.value], ["2026-11-27", "2026-11-27"]);
  b.value = "2026-11-01";
  HoursEditor.mirrorStart([a, b], b, "2026-11-27", true);
  assert.deepEqual([a.value, b.value], ["2026-11-27", "2026-11-27"]);
  // Another control of the form is none of its business.
  assert.equal(HoursEditor.mirrorStart([a, b], { value: "x" }, "2026-11-27", true), false);
});

test('booking limits use canonical numeric fields with blank inheritance, including explicit one',()=>{
  const html=HoursEditor.limitsHtml([{franjas:[{cupos:{web:0,overbooking_percent:0}}]}],1,{diasAnticipacion:'',patientDefault:10,daysDefault:45});
  assert.doesNotMatch(html,/<details|<summary/);
  assert.match(html,/Límites de reserva/);
  assert.match(html,/id="med-turnos-max" min="1" max="60" step="1" data-limits-patient-max data-limits-patient-max-count/);
  assert.match(html,/value="1" placeholder="10"/);
  assert.match(html,/id="med-dias-anticipacion"[^>]+value="" placeholder="45"/);
  assert.match(html,/class="hor-limit-sub" hidden/);
  assert.equal((html.match(/class="hor-limit-row"/g)||[]).length,6);
  // «Turnos por día»: no inherited number to show, empty means no cap
  assert.match(html,/id="med-turnos-dia" min="1" max="500" step="1"[^>]+value=""(?! placeholder)/);
  assert.match(html,/Vacío: sin tope\./);
  assert.match(HoursEditor.limitsHtml([],null,{turnosPorDia:5}),/id="med-turnos-dia"[^>]+value="5"/);
  const inherited=HoursEditor.limitsHtml([],null,{});
  assert.match(inherited,/data-limits-patient-max-count[^>]+value=""/);
});
test('mixed legacy quota flags remain mixed until explicitly edited',()=>{
  const html=HoursEditor.limitsHtml([{franjas:[{cupos:{web:0,overbooking_percent:10}},{cupos:{web:1,overbooking_percent:30}}]}],null);
  assert.match(html,/data-limits-web data-mixed="1"/);
  assert.match(html,/data-limits-overbooking data-mixed="1"/);
  assert.match(html,/data-limits-overbooking-percent[^>]+value=""/);
});

// La sesión de médico no dibuja los tres límites de reserva: el servidor los
// descarta (own_fields en admin_content.py) y dibujarlos prometía un «Guardado.»
// que revertía los valores (hallazgo del audit de onboarding, 2026-10-15).
test('medico session hides admin-owned booking limits but keeps web and overbooking',()=>{
  const html=HoursEditor.limitsHtml([{franjas:[{cupos:{web:1}}]}],1,{bookingLimits:false,diasAnticipacion:'',patientDefault:10,daysDefault:45});
  assert.match(html,/Límites de reserva/);
  assert.match(html,/data-limits-web/);
  assert.match(html,/data-limits-overbooking/);
  assert.doesNotMatch(html,/med-turnos-max/);
  assert.doesNotMatch(html,/med-dias-anticipacion/);
  assert.doesNotMatch(html,/med-apertura-turnos/);
  assert.doesNotMatch(html,/med-turnos-dia/);
  assert.equal((html.match(/class="hor-limit-row"/g)||[]).length,2);
});

test('each center block carries its own booking window, blank inherits, and the medico session does not draw it',()=>{
  const centros=[{centro:'hospital',franjas:[],excepciones:[],dias_anticipacion:14},{centro:'caps-norte',franjas:[],excepciones:[]}];
  const html=HoursEditor.editorHtml(centros,{diasAnticipacion:7,daysDefault:31});
  assert.match(html,/id="med-ci0-dias-anticipacion"[^>]+value="14"/);
  assert.match(html,/id="med-ci1-dias-anticipacion"[^>]+value="" placeholder="7"/);
  assert.equal((html.match(/data-centro-dias/g)||[]).length,2);
  // Named for the center, and one line saying where the number comes from
  // (the doctor's own 7 here), which swaps as the field is typed into.
  assert.equal((html.match(/>Días de anticipación en este centro<\/label>/g)||[]).length,2);
  assert.match(html,/data-own-text="Propio de este centro\. Vacío: hereda 7\." data-inherited-text="Heredado del médico\.">Propio de este centro\. Vacío: hereda 7\.</);
  assert.match(html,/data-inherited-text="Heredado del médico\.">Heredado del médico\.</);
  assert.doesNotMatch(html,/Hasta cuántos días antes se puede reservar en este centro/);
  const medico=HoursEditor.editorHtml(centros,{bookingLimits:false,diasAnticipacion:7,daysDefault:31});
  assert.doesNotMatch(medico,/data-centro-dias/);
});

test('real delegated steppers respect inheritance, bounds and disabled controls; switches update hidden quota fields',async t=>{
  const original=globalThis.document, handlers=new Map();
  globalThis.document={addEventListener:(name,fn)=>handlers.set(name,fn),head:{appendChild(){}},createElement:()=>({})};
  t.after(()=>{if(original===undefined)delete globalThis.document;else globalThis.document=original;});
  await import('../static/platform/admin-hours-editor.mjs?delegated-slice6');
  const emitted=[], input={min:'1',max:'60',step:'1',value:'',disabled:false,dataset:{inherited:'10'},hasAttribute:name=>name==='data-inherited',dispatchEvent:e=>emitted.push(e.type)};
  const button={dataset:{step:'1'},closest:()=>({querySelector:()=>input})};
  handlers.get('click')({target:{closest:()=>button}});
  assert.equal(input.value,'10');assert.deepEqual(emitted,['input','change']);
  input.value='60';handlers.get('click')({target:{closest:()=>button}});assert.equal(input.value,'60');
  input.value='1';button.dataset.step='-1';handlers.get('click')({target:{closest:()=>button}});assert.equal(input.value,'');
  input.disabled=true;button.dataset.step='1';handlers.get('click')({target:{closest:()=>button}});assert.equal(input.value,'');
  const sub={hidden:true},percent={value:'20',disabled:true,closest:()=>sub},enabled=[{value:'0'},{value:'0'}],values=[{value:'0'},{value:'0'}];
  const editor={querySelector:()=>percent,querySelectorAll:selector=>selector==='[data-overbooking-enabled]'?enabled:values};
  const switchInput={checked:true,indeterminate:true,closest:()=>editor,matches:selector=>selector==='[data-limits-overbooking]',removeAttribute(){}};
  handlers.get('change')({target:switchInput});
  assert.deepEqual(enabled.map(x=>x.value),['1','1']);assert.deepEqual(values.map(x=>x.value),['20','20']);assert.equal(sub.hidden,false);assert.equal(percent.disabled,false);assert.equal(switchInput.indeterminate,false);
  switchInput.checked=false;handlers.get('change')({target:switchInput});
  assert.deepEqual(enabled.map(x=>x.value),['0','0']);assert.deepEqual(values.map(x=>x.value),['0','0']);assert.equal(sub.hidden,true);assert.equal(percent.disabled,true);
});
