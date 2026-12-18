// Fechas para el calendario (sin dependencias del navegador, para poder probarlas con Node).

/** Celdas del mes (con días del mes anterior y siguiente para completar las semanas). */
export function monthGrid(year, month) {
  const first = new Date(year, month, 1);
  const offset = (first.getDay() + 6) % 7;          // lunes = 0
  const start = new Date(year, month, 1 - offset);
  const cells = [];
  for (let i = 0; i < 42; i++) {
    const d = new Date(start.getFullYear(), start.getMonth(), start.getDate() + i);
    cells.push({ day: d.getDate(), inMonth: d.getMonth() === month, key: `${d.getFullYear()}-${d.getMonth()}-${d.getDate()}`, date: d });
  }
  return cells.slice(-7).every((c) => !c.inMonth) ? cells.slice(0, 35) : cells;
}

export function weekNumber(date) {
  const d = new Date(Date.UTC(date.getFullYear(), date.getMonth(), date.getDate()));
  const day = d.getUTCDay() || 7;
  d.setUTCDate(d.getUTCDate() + 4 - day);
  const yearStart = new Date(Date.UTC(d.getUTCFullYear(), 0, 1));
  return Math.ceil(((d - yearStart) / 86400000 + 1) / 7);
}
