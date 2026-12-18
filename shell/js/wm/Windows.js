// Capa de ventanas: calcula la geometría de cada espacio y dibuja las ventanas.
import { cx, html, useEffect, useErrorBoundary, useRef, useState } from '../lib.js';
import { findApp } from '../core/apps.js';
import { Icon } from '../core/icons.js';
import { settingsStore } from '../core/settings.js';
import { createStore, useStore } from '../core/store.js';
import { uiStore } from '../core/ui.js';
import { LAYOUT_LABELS, clampRect, computeTiles, workArea } from './layout.js';
import {
  closeWindow, focusWindow, layoutOf, minimizeWindow, ratioOf, setRect, setTitle, swapWindows,
  tiledIn, toggleFloating, toggleMaximize, wmStore,
} from './wm.js';

const dragStore = createStore({ from: null, over: null });
const componentCache = new Map();

export function AppIcon({ app, class: cls = '' }) {
  if (app && app.icon) return html`<img class=${cls} src=${app.icon} alt="" draggable=${false} />`;
  const letter = ((app && app.name) || '?').trim().charAt(0).toUpperCase();
  return html`<span class=${cx('app-letter', cls)} aria-hidden="true">${letter}</span>`;
}

export function AppHost({ win, focused, onTitle }) {
  const app = findApp(win.appId);
  const [Comp, setComp] = useState(() => componentCache.get(win.appId) || null);
  const [loadError, setLoadError] = useState(null);
  const [crash, reset] = useErrorBoundary((err) => console.error(`La app ${win.appId} falló`, err));

  useEffect(() => {
    if (Comp || !app || !app.load) return;
    app.load()
      .then((mod) => { componentCache.set(win.appId, mod.default); setComp(() => mod.default); })
      .catch((err) => setLoadError(err));
  }, []);

  if (crash) {
    return html`<div class="app-error"><div>
      <p><strong>${app ? app.name : 'La app'} ha dejado de responder.</strong></p>
      <p style="font-size:12px">${String(crash.message || crash)}</p>
      <button class="btn small" onClick=${reset}>Reiniciar la app</button>
    </div></div>`;
  }
  if (app && !app.load) {
    // Fase 2 (vista previa): ventana nativa del compositor; su contenido lo dibuja la propia app.
    return html`<div class="app-native">
      <${AppIcon} app=${app} class="app-native-icon" />
      <strong>${win.title || app.name}</strong>
      <span>Ventana nativa del compositor (vista previa): en la sesión real aquí se ve la propia app.</span>
    </div>`;
  }
  if (loadError) return html`<div class="app-error">No se pudo cargar la app: ${String(loadError.message || loadError)}</div>`;
  if (!Comp) return html`<div class="app-loading"><div class="spinner"></div></div>`;
  return html`<${Comp} win=${win} focused=${focused} setTitle=${onTitle || ((t) => setTitle(win.id, t))} />`;
}

function Window({ win, rect, focused, offset, zIndex, monocleHidden }) {
  const app = findApp(win.appId);
  const viewport = useStore(uiStore, (s) => s.viewport);
  const swapOver = useStore(dragStore, (s) => s.over === win.id);
  const [live, setLive] = useState(null);
  const ref = useRef();
  const r = live || rect;
  const tiled = !win.floating && !win.maximized;

  const beginDrag = (e, mode) => {
    if (e.button !== 0) return;
    if (e.target.closest('.win-actions')) return;
    e.preventDefault();
    focusWindow(win.id);
    const target = e.currentTarget;
    target.setPointerCapture && target.setPointerCapture(e.pointerId);
    const start = { x: e.clientX, y: e.clientY, rect: { ...rect } };
    let current = null;
    let moved = false;
    const onMove = (ev) => {
      const dx = ev.clientX - start.x;
      const dy = ev.clientY - start.y;
      if (!moved && Math.hypot(dx, dy) < 6) return;
      moved = true;
      if (mode === 'resize') {
        current = { ...start.rect, w: Math.max(320, start.rect.w + dx), h: Math.max(200, start.rect.h + dy) };
        setLive(current);
      } else if (win.floating && !win.maximized) {
        current = { ...start.rect, x: start.rect.x + dx, y: start.rect.y + dy };
        setLive(current);
      } else if (tiled) {
        // Arrastrar una ventana en mosaico sobre otra las intercambia.
        const el = document.elementsFromPoint(ev.clientX, ev.clientY)
          .find((n) => n.dataset && n.dataset.win && n.dataset.win !== win.id && n.classList.contains('tiled'));
        dragStore.set({ from: win.id, over: el ? el.dataset.win : null });
      }
    };
    const onUp = () => {
      target.removeEventListener('pointermove', onMove);
      target.removeEventListener('pointerup', onUp);
      target.removeEventListener('pointercancel', onUp);
      if (current) setRect(win.id, clampRect(current, viewport));
      setLive(null);
      const { from, over } = dragStore.get();
      if (from === win.id && over) swapWindows(win.id, over);
      dragStore.set({ from: null, over: null });
    };
    target.addEventListener('pointermove', onMove);
    target.addEventListener('pointerup', onUp);
    target.addEventListener('pointercancel', onUp);
  };

  const classes = cx(
    'win', focused && 'focused', win.floating && 'floating', tiled && 'tiled', live && 'dragging',
    win.entering && 'entering', win.closing && 'closing', win.minimized && 'minimized',
    (offset !== 0 || monocleHidden) && !win.minimized && 'hidden', swapOver && 'swap-target',
  );
  const style = `transform: translate(${r.x + offset * 70}px, ${r.y}px); width: ${r.w}px; height: ${r.h}px; z-index: ${zIndex};`;

  return html`<section ref=${ref} class=${classes} style=${style} data-win=${win.id} role="dialog"
      aria-label=${win.title} onPointerDownCapture=${() => !focused && focusWindow(win.id)}>
    <header class="win-titlebar" onPointerDown=${(e) => beginDrag(e, 'move')} onDblClick=${(e) => !e.target.closest('.win-actions') && toggleMaximize(win.id)}>
      <${AppIcon} app=${app} class="win-icon" />
      <span class="win-title">${win.title}</span>
      ${win.floating ? html`<span class="win-badge">Flotante</span>` : null}
      <div class="win-actions">
        <button class="win-btn" title="Minimizar (Super+M)" aria-label="Minimizar" onClick=${() => minimizeWindow(win.id)}><${Icon} name="minus" /></button>
        <button class="win-btn" title=${win.floating ? 'Volver al mosaico (Super+T)' : 'Hacer flotante (Super+T)'}
          aria-label=${win.floating ? 'Volver al mosaico' : 'Hacer flotante'} onClick=${() => toggleFloating(win.id)}>
          <${Icon} name=${win.floating ? 'tile' : 'float'} /></button>
        <button class="win-btn" title=${win.maximized ? 'Restaurar (Super+F)' : 'Maximizar (Super+F)'} aria-label="Maximizar"
          onClick=${() => toggleMaximize(win.id)}><${Icon} name=${win.maximized ? 'restore' : 'maximize'} /></button>
        <button class="win-btn close" title="Cerrar (Super+Q)" aria-label="Cerrar" onClick=${() => closeWindow(win.id)}><${Icon} name="close" /></button>
      </div>
    </header>
    <div class="win-body"><${AppHost} win=${win} focused=${focused} /></div>
    ${win.floating && !win.maximized ? html`<div class="win-resize" onPointerDown=${(e) => beginDrag(e, 'resize')} aria-hidden="true"></div>` : null}
  </section>`;
}

export function WindowLayer() {
  const state = useStore(wmStore);
  const s = useStore(settingsStore, (x) => ({ gaps: x.gaps, dockSize: x.dockSize, dockAutohide: x.dockAutohide, defaultLayout: x.defaultLayout }));
  const viewport = useStore(uiStore, (x) => x.viewport);
  const area = workArea(viewport, { gap: s.gaps, dockSize: s.dockSize, reserveDock: !s.dockAutohide });

  const rects = {};
  const monocleHidden = new Set();
  const workspaces = new Set(state.windows.map((w) => w.ws));
  for (const ws of workspaces) {
    const tiled = tiledIn(ws, state);
    const layout = layoutOf(ws);
    const tiles = computeTiles(layout, tiled.length, area, { gap: s.gaps, ratio: ratioOf(ws) });
    tiled.forEach((w, i) => { rects[w.id] = tiles[i]; });
    if (layout === 'monocle' && tiled.length > 1) {
      const visible = state.history.find((id) => tiled.some((w) => w.id === id)) || tiled[0].id;
      tiled.forEach((w) => { if (w.id !== visible) monocleHidden.add(w.id); });
    }
  }

  return html`<div class="workspace-layer">
    ${state.windows.map((w) => {
      const rect = w.maximized ? area : (w.floating ? w.rect : (rects[w.id] || w.rect));
      const offset = w.ws === state.active ? 0 : (w.ws < state.active ? -1 : 1);
      const z = w.maximized ? 3000 + (w.z % 1000) : w.floating ? 1000 + (w.z % 1000) : (w.id === state.focused ? 20 : 10);
      return html`<${Window} key=${w.id} win=${w} rect=${rect} focused=${w.id === state.focused} offset=${offset}
        zIndex=${z} monocleHidden=${monocleHidden.has(w.id)} />`;
    })}
  </div>`;
}

export function layoutLabel(ws) {
  return LAYOUT_LABELS[layoutOf(ws)];
}
