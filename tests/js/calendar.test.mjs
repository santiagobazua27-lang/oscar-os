// Calendario: semanas que empiezan en lunes, días de relleno y número de semana ISO.
import assert from 'node:assert/strict';
import test from 'node:test';
import { monthGrid, weekNumber } from '../../shell/js/core/dates.js';

test('diciembre de 2026 empieza en martes y cabe en 5 semanas', () => {
  const cells = monthGrid(2026, 11);
  assert.equal(cells.length, 35);
  assert.deepEqual(cells.slice(0, 2).map((c) => [c.day, c.inMonth]), [[30, false], [1, true]]);
  assert.equal(cells.filter((c) => c.inMonth).length, 31);
});

test('un mes que empieza en domingo usa 6 semanas', () => {
  const cells = monthGrid(2026, 1 + 1);   // marzo de 2026 empieza en domingo
  assert.equal(cells.length, 42);
  assert.equal(cells[6].day, 1);
});

test('número de semana ISO', () => {
  assert.equal(weekNumber(new Date(2026, 11, 17)), 51);
  assert.equal(weekNumber(new Date(2027, 0, 1)), 53);
});
