// Calendario al pulsar la hora de la barra superior: mes con la semana empezando en lunes.
import { cx, html, useEffect, useState } from '../lib.js';
import { Icon } from '../core/icons.js';
import { useStore } from '../core/store.js';
import { closePanels, uiStore } from '../core/ui.js';
import { useClock } from './TopBar.js';
import { monthGrid, weekNumber } from '../core/dates.js';

const DAYS = ['L', 'M', 'X', 'J', 'V', 'S', 'D'];

export function CalendarPanel() {
  const open = useStore(uiStore, (s) => s.panel === 'calendar');
  const now = useClock(false);
  const [view, setView] = useState({ y: now.getFullYear(), m: now.getMonth() });
  useEffect(() => { if (open) setView({ y: new Date().getFullYear(), m: new Date().getMonth() }); }, [open]);
  if (!open) return null;
  const cells = monthGrid(view.y, view.m);
  const raw = new Date(view.y, view.m, 1).toLocaleDateString('es-ES', { month: 'long', year: 'numeric' });
  const title = raw.charAt(0).toUpperCase() + raw.slice(1);   // «Diciembre de 2026»
  const move = (delta) => setView((v) => { const d = new Date(v.y, v.m + delta, 1); return { y: d.getFullYear(), m: d.getMonth() }; });
  const isToday = (c) => c.date.toDateString() === now.toDateString();
  const isCurrent = view.y === now.getFullYear() && view.m === now.getMonth();
  return html`<div class="scrim cal-scrim" onClick=${(e) => e.target === e.currentTarget && closePanels()}>
    <section class="cal-panel glass" role="dialog" aria-label="Calendario">
      <div class="cal-today">
        <div class="cal-weekday">${now.toLocaleDateString('es-ES', { weekday: 'long' })}</div>
        <div class="cal-date">${now.toLocaleDateString('es-ES', { day: 'numeric', month: 'long', year: 'numeric' })}</div>
        <div class="muted">Semana ${weekNumber(now)}</div>
      </div>
      <header class="cal-head">
        <button class="btn small icon ghost" aria-label="Mes anterior" onClick=${() => move(-1)}><${Icon} name="chevronLeft" /></button>
        <strong class="cal-title">${title}</strong>
        ${!isCurrent ? html`<button class="btn small" onClick=${() => setView({ y: now.getFullYear(), m: now.getMonth() })}>Hoy</button>` : null}
        <button class="btn small icon ghost" aria-label="Mes siguiente" onClick=${() => move(1)}><${Icon} name="chevronRight" /></button>
      </header>
      <div class="cal-grid" role="grid">
        ${DAYS.map((d, i) => html`<span key=${`h${i}`} class=${cx('cal-dow', i > 4 && 'we')} role="columnheader">${d}</span>`)}
        ${cells.map((c, i) => html`<span key=${c.key} role="gridcell" aria-current=${isToday(c) ? 'date' : undefined}
          class=${cx('cal-day', !c.inMonth && 'out', isToday(c) && 'today', i % 7 > 4 && 'we')}>${c.day}</span>`)}
      </div>
    </section>
  </div>`;
}
