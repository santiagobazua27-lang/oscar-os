// Distribuciones en mosaico (funciones puras, probadas con node --test).

export const LAYOUTS = ['tile', 'columns', 'grid', 'monocle'];
export const LAYOUT_LABELS = { tile: 'Mosaico', columns: 'Columnas', grid: 'Cuadrícula', monocle: 'Monóculo' };
export const LAYOUT_ICONS = { tile: 'tile', columns: 'columns', grid: 'gridLayout', monocle: 'monocle' };

const r = (x, y, w, h) => ({ x: Math.round(x), y: Math.round(y), w: Math.round(Math.max(0, w)), h: Math.round(Math.max(0, h)) });

// Reparte `total` en `n` tramos con huecos `gap` entre ellos.
function split(start, total, n, gap) {
  const size = (total - gap * (n - 1)) / n;
  return Array.from({ length: n }, (_, i) => [start + i * (size + gap), size]);
}

/**
 * Calcula los rectángulos de `count` ventanas en `area` ({x, y, w, h}).
 * - tile: ventana principal a la izquierda (proporción `ratio`) y el resto apiladas a la derecha.
 * - columns: columnas del mismo ancho.
 * - grid: cuadrícula casi cuadrada; la última fila se estira.
 * - monocle: todas ocupan el área completa (se ve la enfocada).
 */
export function computeTiles(layout, count, area, { gap = 10, ratio = 0.55 } = {}) {
  const { x, y, w, h } = area;
  if (count <= 0) return [];
  if (layout === 'monocle' || count === 1) return Array.from({ length: count }, () => r(x, y, w, h));
  if (layout === 'columns') return split(x, w, count, gap).map(([cx, cw]) => r(cx, y, cw, h));
  if (layout === 'grid') {
    const cols = Math.ceil(Math.sqrt(count));
    const rows = Math.ceil(count / cols);
    const out = [];
    split(y, h, rows, gap).forEach(([ry, rh], row) => {
      const inRow = row < rows - 1 ? cols : count - cols * (rows - 1);
      split(x, w, inRow, gap).forEach(([cx, cw]) => out.push(r(cx, ry, cw, rh)));
    });
    return out;
  }
  const clamped = Math.min(0.8, Math.max(0.2, ratio));
  const mw = (w - gap) * clamped;
  const sx = x + mw + gap;
  const sw = w - gap - mw;
  return [r(x, y, mw, h), ...split(y, h, count - 1, gap).map(([sy, sh]) => r(sx, sy, sw, sh))];
}

/** Área útil para ventanas: pantalla menos barra superior y, si se reserva, el dock. */
export function workArea(viewport, { gap = 10, topbar = 34, dockSize = 52, reserveDock = true } = {}) {
  const top = 6 + topbar + gap;
  const bottom = reserveDock ? 10 + dockSize + 14 + gap : gap;
  return r(gap, top, viewport.w - gap * 2, viewport.h - top - bottom);
}

/** Rectángulo inicial de una ventana flotante, centrado y en cascada. */
export function floatingRect(area, size, index = 0) {
  const w = Math.min(size[0], area.w - 40);
  const h = Math.min(size[1], area.h - 30);
  const off = ((index % 6) - 2) * 26;
  const x = Math.min(Math.max(area.x, area.x + (area.w - w) / 2 + off), area.x + area.w - w);
  const y = Math.min(Math.max(area.y, area.y + (area.h - h) / 2 + off), area.y + area.h - h);
  return r(x, y, w, h);
}

export function clampRect(rect, viewport, minW = 320, minH = 200) {
  const w = Math.max(minW, Math.min(rect.w, viewport.w));
  const h = Math.max(minH, Math.min(rect.h, viewport.h));
  const x = Math.min(Math.max(rect.x, -w + 80), viewport.w - 80);
  const y = Math.min(Math.max(rect.y, 40), viewport.h - 40);
  return r(x, y, w, h);
}
