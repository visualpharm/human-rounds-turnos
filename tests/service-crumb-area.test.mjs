// The wizard redraws its trail after a center change. An area named like its
// center is said once there by the SAME comparison the server makes
// (site_page_service._service_breadcrumb → site_base._norm_name): case and
// accents folded, edges trimmed (usability round 25, J8).
import './helpers/service-logic-global.mjs';
import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';

const src = fs.readFileSync(new URL('../app/modules/turnos/service.mjs', import.meta.url), 'utf8');

function fn(name) {
  const start = src.indexOf('function ' + name + '(');
  assert.ok(start > 0, name + ' exists');
  return src.slice(start, src.indexOf('\n  }\n', start) + 5);
}
// eslint-disable-next-line no-new-func
const mismoNombre = new Function(fn('normTxt') + fn('mismoNombre') + '; return mismoNombre;')();

test('un área que se llama como su centro se reconoce con acentos y mayúsculas distintas', () => {
  assert.equal(mismoNombre('Atención Primaria', 'atencion primaria '), true);
  assert.equal(mismoNombre('ZOONOSIS', ' Zoonosis'), true);
  assert.equal(mismoNombre('Salud de la Niñez', 'salud de la ninez'), true);
});

test('dos nombres distintos, o ninguno, no son el mismo', () => {
  assert.equal(mismoNombre('Pediatría', 'Zoonosis'), false);
  assert.equal(mismoNombre('', ''), false);
  assert.equal(mismoNombre(null, undefined), false);
  assert.equal(mismoNombre('  ', ''), false);
});

test('la miga del wizard compara con esa función, no con una propia', () => {
  assert.match(src, /var areaIsCenter = mismoNombre\(cluster\.nombre, centroNombre\);/);
  const redibujo = src.slice(src.indexOf('function setServicioCentro('), src.indexOf('function buildPrefill('));
  assert.doesNotMatch(redibujo, /toLowerCase\(\)/);
});
