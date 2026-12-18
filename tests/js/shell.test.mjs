// Pruebas de las funciones puras del shell: node --test tests/js
import assert from 'node:assert/strict';
import test from 'node:test';
import { evaluate, looksLikeMath } from '../../shell/js/core/calc.js';
import { fuzzy, rank } from '../../shell/js/core/fuzzy.js';
import { clampRect, computeTiles, floatingRect, workArea } from '../../shell/js/wm/layout.js';

const area = { x: 10, y: 50, w: 1346, h: 664 };
const overlaps = (a, b) => a.x < b.x + b.w && b.x < a.x + a.w && a.y < b.y + b.h && b.y < a.y + a.h;
const inside = (r) => r.x >= area.x && r.y >= area.y && r.x + r.w <= area.x + area.w + 1 && r.y + r.h <= area.y + area.h + 1;

for (const layout of ['tile', 'columns', 'grid']) {
  test(`${layout}: las ventanas no se solapan y caben en el área`, () => {
    for (let n = 1; n <= 9; n++) {
      const rects = computeTiles(layout, n, area, { gap: 10, ratio: 0.55 });
      assert.equal(rects.length, n);
      rects.forEach((r) => assert.ok(inside(r), `${layout} n=${n} ${JSON.stringify(r)}`));
      for (let i = 0; i < n; i++) for (let j = i + 1; j < n; j++) assert.ok(!overlaps(rects[i], rects[j]), `${layout} n=${n} ${i}/${j}`);
    }
  });
}

test('mosaico: proporción de la ventana principal y límites', () => {
  const [master] = computeTiles('tile', 3, area, { gap: 10, ratio: 0.6 });
  assert.equal(master.w, Math.round((area.w - 10) * 0.6));
  const [tiny] = computeTiles('tile', 2, area, { gap: 10, ratio: 0.01 });
  assert.equal(tiny.w, Math.round((area.w - 10) * 0.2));
  assert.deepEqual(computeTiles('monocle', 3, area), Array(3).fill(area));
  assert.deepEqual(computeTiles('tile', 0, area), []);
});

test('área de trabajo y ventanas flotantes dentro de la pantalla', () => {
  const a = workArea({ w: 1366, h: 800 }, { gap: 10, dockSize: 52, reserveDock: true });
  // arriba: 6 (margen) + 34 (barra) + 10 (hueco); abajo: 10 + 52 (dock) + 14 (relleno) + 10
  assert.deepEqual(a, { x: 10, y: 50, w: 1346, h: 664 });
  const f = floatingRect(a, [2000, 2000], 0);
  assert.ok(f.x >= a.x && f.y >= a.y && f.w <= a.w && f.h <= a.h);
  const c = clampRect({ x: -5000, y: -5000, w: 10, h: 10 }, { w: 1366, h: 800 });
  assert.ok(c.w >= 320 && c.h >= 200 && c.y >= 40);
});

test('búsqueda difusa sin acentos y con resaltado', () => {
  const m = fuzzy('musica', 'Música');
  assert.ok(m && m.direct);
  assert.deepEqual(m.ranges, [[0, 6]]);
  assert.equal(fuzzy('xyz', 'Terminal'), null);
  const ranked = rank('ter', [{ name: 'Tienda', kw: 'flathub' }, { name: 'Terminal', kw: 'consola' }], [(a) => a.name, (a) => a.kw]);
  assert.equal(ranked[0].item.name, 'Terminal');
  // los campos secundarios solo cuentan con coincidencia contigua
  assert.equal(rank('cns', [{ name: 'Otra', kw: 'consola' }], [(a) => a.name, (a) => a.kw]).length, 0);
  // subsecuencias razonables sí, letras muy dispersas no
  assert.ok(fuzzy('trml', 'Terminal'));
  assert.ok(fuzzy('minal', 'Terminal').direct);
  assert.ok(fuzzy('aj', 'Ajustes').direct);
  assert.equal(fuzzy('aj', 'Ir al espacio de trabajo 1'), null);
});

test('calculadora segura', () => {
  assert.equal(evaluate('2+2*3'), 8);
  assert.equal(evaluate('(1,5 + 2.5) ^ 2'), 16);
  assert.equal(evaluate('10 % 4'), 2);
  assert.ok(looksLikeMath('3*4') && !looksLikeMath('terminal') && !looksLikeMath('42'));
  assert.throws(() => evaluate('alert(1)'));
  assert.throws(() => evaluate('1/0'));
  assert.throws(() => evaluate('2+'));
});
