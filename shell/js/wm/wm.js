// Gestor de ventanas de Oscar: mosaico por espacio de trabajo, ventanas flotantes,
// maximizado, minimizado, foco e historial. Todo el estado vive en wmStore.
import { api } from '../core/api.js';
import { findApp, registerDynamicApps } from '../core/apps.js';
import { notify, notifyError } from '../core/notify.js';
import { settingsStore } from '../core/settings.js';
import { createStore } from '../core/store.js';
import { REMOTE } from '../core/surface.js';
import { uiStore } from '../core/ui.js';
import { LAYOUTS, LAYOUT_LABELS, floatingRect, workArea } from './layout.js';

export const wmStore = createStore({
  windows: [],
  order: {},      // espacio -> [ids] en orden de mosaico
  focused: null,
  history: [],    // ids, el más reciente primero
  active: 1,
  previous: 1,
  layouts: {},    // espacio -> distribución
  ratios: {},     // espacio -> proporción de la ventana principal
  launching: null,
  remote: null,   // fase 2: {backend, layout, oscarLayout, workspaces} del compositor
});

let seq = 1;
let zTop = 10;
const ANIM = 200;

const get = () => wmStore.get();
const win = (id) => get().windows.find((w) => w.id === id);
const alive = (w) => w && !w.closing;

// --- fase 2: con compositor, las órdenes van a oscard y el estado llega por eventos ---
async function remote(action, params = {}) {
  try {
    applyRemoteState(await api.post('/api/wm/action', { action, ...params }));
  } catch (err) {
    notifyError(err, 'El compositor no aceptó la orden');
  }
}

async function remoteOpen(appId, props) {
  wmStore.set({ launching: appId });
  setTimeout(() => { if (get().launching === appId) wmStore.set({ launching: null }); }, 700);
  try {
    applyRemoteState(await api.post('/api/wm/open', { app: appId, props }));
  } catch (err) {
    notifyError(err, 'No se pudo abrir la aplicación');
  }
}

/** Convierte el estado del compositor (GET /api/wm/state o evento wm.state) al formato de wmStore. */
export function applyRemoteState(st) {
  if (!st || !Array.isArray(st.windows)) return;
  registerDynamicApps(st.windows.map((w) => w.app));
  const area = currentArea();
  const windows = st.windows.map((w, i) => {
    const app = findApp(w.app.id);
    return {
      id: w.id, appId: w.app.id, title: w.title || w.app.name, ws: w.ws, floating: w.floating,
      maximized: w.maximized || w.fullscreen, minimized: w.minimized, closing: false, entering: false,
      rect: floatingRect(area, (app && app.size) || [800, 520], i), props: {}, z: 100 - (w.focus_rank ?? 99),
      native: w.app.kind !== 'internal',
    };
  });
  const history = [...st.windows].sort((a, b) => (a.focus_rank ?? 99) - (b.focus_rank ?? 99)).map((w) => w.id);
  const order = {};
  windows.forEach((w) => { (order[w.ws] = order[w.ws] || []).push(w.id); });
  wmStore.set((s) => ({
    ...s, windows, order, history, focused: st.focused, active: st.active,
    previous: st.active !== s.active ? s.active : s.previous,
    ratios: typeof st.ratio === 'number' ? { ...s.ratios, [st.active]: st.ratio } : s.ratios,
    remote: { backend: st.backend, layout: st.layout, oscarLayout: st.oscar_layout || 'tile', workspaces: st.workspaces },
  }));
}

export function layoutOf(ws) {
  if (REMOTE && get().remote) return get().remote.oscarLayout;  // en el compositor es global
  return get().layouts[ws] || settingsStore.get().defaultLayout || 'tile';
}

export function ratioOf(ws) {
  return get().ratios[ws] ?? 0.55;
}

export function currentArea() {
  const s = settingsStore.get();
  return workArea(uiStore.get().viewport, { gap: s.gaps, dockSize: s.dockSize, reserveDock: !s.dockAutohide });
}

/** Ventanas en mosaico visibles de un espacio, en orden. */
export function tiledIn(ws, state = get()) {
  return (state.order[ws] || [])
    .map((id) => state.windows.find((w) => w.id === id))
    .filter((w) => w && !w.floating && !w.minimized && !w.closing);
}

/** Ventanas navegables del espacio activo: mosaico + flotantes. */
function navigable(state = get()) {
  const ws = state.active;
  const tiled = tiledIn(ws, state);
  const floating = state.windows.filter((w) => w.ws === ws && w.floating && !w.minimized && !w.closing)
    .sort((a, b) => a.z - b.z);
  return [...tiled, ...floating];
}

function pushHistory(history, id) {
  return [id, ...history.filter((x) => x !== id)].slice(0, 60);
}

function nextFocus(state, ws, excludeId) {
  for (const id of state.history) {
    const w = state.windows.find((x) => x.id === id);
    if (w && w.id !== excludeId && w.ws === ws && !w.minimized && !w.closing) return w.id;
  }
  const any = state.windows.find((w) => w.id !== excludeId && w.ws === ws && !w.minimized && !w.closing);
  return any ? any.id : null;
}

// --- abrir y cerrar -----------------------------------------------------------
export function openApp(appId, props = {}, opts = {}) {
  if (REMOTE) return remoteOpen(appId, props);
  const app = findApp(appId);
  if (!app) {
    notify({ title: 'Aplicación no encontrada', body: appId, kind: 'error' });
    return null;
  }
  if (app.kind === 'system') {
    launchSystemApp(app);
    return null;
  }
  if (app.single) {
    const existing = get().windows.find((w) => w.appId === appId && !w.closing);
    if (existing) {
      if (Object.keys(props).length) updateProps(existing.id, props);
      if (existing.minimized) restoreWindow(existing.id);
      else focusWindow(existing.id);
      return existing.id;
    }
  }
  const state = get();
  const ws = opts.ws || state.active;
  const id = `w${seq++}`;
  const area = currentArea();
  const sameWs = state.windows.filter((w) => w.ws === ws && !w.closing).length;
  const w = {
    id, appId, title: app.name, ws, props,
    floating: !!(opts.floating || app.floating), maximized: false, minimized: false, closing: false, entering: true,
    rect: floatingRect(area, app.size || [800, 520], sameWs), z: ++zTop,
  };
  wmStore.set((s) => ({
    ...s,
    windows: [...s.windows, w],
    order: { ...s.order, [ws]: [...(s.order[ws] || []), id] },
    focused: id,
    history: pushHistory(s.history, id),
    active: ws,
    previous: ws !== s.active ? s.active : s.previous,
    launching: appId,
  }));
  // Un par de fotogramas después se quita «entering» para que la ventana aparezca con transición.
  setTimeout(() => patch(id, { entering: false }), 34);
  setTimeout(() => { if (get().launching === appId) wmStore.set({ launching: null }); }, 700);
  return id;
}

export async function launchSystemApp(app) {
  if (REMOTE) return remoteOpen(app.id);
  wmStore.set({ launching: app.id });
  setTimeout(() => { if (get().launching === app.id) wmStore.set({ launching: null }); }, 700);
  try {
    await api.post('/api/apps/launch', { id: app.id });
    notify({ title: `Abriendo ${app.name}`, body: 'Se abre como ventana nativa del sistema.', icon: app.icon, timeout: 3000 });
  } catch (err) {
    notifyError(err, `No se pudo abrir ${app.name}`);
  }
}

export function closeWindow(id) {
  if (REMOTE) return remote('close', { id });
  const w = win(id);
  if (!alive(w)) return;
  wmStore.set((s) => {
    const focused = s.focused === id ? nextFocus(s, w.ws, id) : s.focused;
    return {
      ...s,
      windows: s.windows.map((x) => (x.id === id ? { ...x, closing: true } : x)),
      focused,
      history: s.history.filter((x) => x !== id),
    };
  });
  setTimeout(() => {
    wmStore.set((s) => ({
      ...s,
      windows: s.windows.filter((x) => x.id !== id),
      order: Object.fromEntries(Object.entries(s.order).map(([k, ids]) => [k, ids.filter((x) => x !== id)])),
    }));
  }, ANIM);
}

export function closeFocused() {
  const id = get().focused;
  if (id) closeWindow(id);
}

// --- foco ---------------------------------------------------------------------
export function focusWindow(id) {
  if (REMOTE) return remote('focus', { id });
  const w = win(id);
  if (!alive(w)) return;
  wmStore.set((s) => ({
    ...s,
    focused: id,
    history: pushHistory(s.history, id),
    active: w.ws,
    previous: w.ws !== s.active ? s.active : s.previous,
    windows: s.windows.map((x) => (x.id === id ? { ...x, z: ++zTop } : x)),
  }));
}

export function focusNext(dir) {
  if (REMOTE) return remote('cycle', { dir });
  const list = navigable();
  if (!list.length) return;
  const idx = list.findIndex((w) => w.id === get().focused);
  const next = list[(idx + dir + list.length) % list.length];
  focusWindow(next.id);
}

// --- estado de la ventana -------------------------------------------------------
function patch(id, values) {
  wmStore.set((s) => ({ ...s, windows: s.windows.map((w) => (w.id === id ? { ...w, ...values } : w)) }));
}

export function setTitle(id, title) {
  const w = win(id);
  if (w && w.title !== title) patch(id, { title });
}

export function updateProps(id, props) {
  const w = win(id);
  if (w) patch(id, { props: { ...w.props, ...props, _rev: (w.props._rev || 0) + 1 } });
}

export function setRect(id, rect) {
  patch(id, { rect });
}

export function minimizeWindow(id = get().focused) {
  if (REMOTE) return id ? remote('minimize', { id }) : undefined;
  const w = win(id);
  if (!alive(w)) return;
  wmStore.set((s) => ({
    ...s,
    windows: s.windows.map((x) => (x.id === id ? { ...x, minimized: true } : x)),
    focused: s.focused === id ? nextFocus(s, w.ws, id) : s.focused,
  }));
}

export function restoreWindow(id) {
  if (REMOTE) return remote('restore', { id });
  patch(id, { minimized: false });
  focusWindow(id);
}

export function toggleFloating(id = get().focused) {
  if (REMOTE) return id ? remote('float', { id }) : undefined;
  const w = win(id);
  if (!alive(w)) return;
  const area = currentArea();
  const app = findApp(w.appId);
  patch(id, { floating: !w.floating, maximized: false, rect: w.floating ? w.rect : floatingRect(area, app?.size || [800, 520], 0), z: ++zTop });
}

export function toggleMaximize(id = get().focused) {
  if (REMOTE) return id ? remote('maximize', { id }) : undefined;
  const w = win(id);
  if (!alive(w)) return;
  patch(id, { maximized: !w.maximized, z: ++zTop });
  focusWindow(id);
}

// --- espacios de trabajo ----------------------------------------------------------
export function workspaceCount() {
  return settingsStore.get().workspaces;
}

export function switchWorkspace(n) {
  if (n < 1 || n > workspaceCount()) return;
  if (REMOTE) return remote('workspace', { ws: n });
  wmStore.set((s) => {
    if (s.active === n) return s;
    return { ...s, active: n, previous: s.active, focused: nextFocus({ ...s }, n, null) };
  });
}

export function switchRelative(dir) {
  const n = workspaceCount();
  switchWorkspace(((get().active - 1 + dir + n) % n) + 1);
}

export function moveToWorkspace(id, n) {
  const w = win(id);
  if (!alive(w) || n < 1 || n > workspaceCount() || w.ws === n) return;
  if (REMOTE) {
    notify({ title: `Ventana movida al espacio ${n}`, body: w.title, timeout: 2200 });
    return remote('move', { id, ws: n });
  }
  wmStore.set((s) => {
    const order = { ...s.order };
    order[w.ws] = (order[w.ws] || []).filter((x) => x !== id);
    order[n] = [...(order[n] || []), id];
    const windows = s.windows.map((x) => (x.id === id ? { ...x, ws: n, maximized: false } : x));
    const next = { ...s, windows, order };
    return { ...next, focused: s.focused === id ? nextFocus(next, s.active, id) : s.focused };
  });
  notify({ title: `Ventana movida al espacio ${n}`, body: w.title, timeout: 2200 });
}

export function moveFocusedTo(n) {
  if (get().focused) moveToWorkspace(get().focused, n);
}

/** Si se reducen los espacios en Ajustes, las ventanas sobrantes pasan al último. */
export function clampWorkspaces(count) {
  if (REMOTE) return;
  const s = get();
  const extra = s.windows.filter((w) => w.ws > count);
  if (!extra.length && s.active <= count) return;
  const order = {};
  for (const [k, ids] of Object.entries(s.order)) {
    const target = Math.min(Number(k), count);
    order[target] = [...(order[target] || []), ...ids];
  }
  wmStore.set({
    ...s,
    windows: s.windows.map((w) => (w.ws > count ? { ...w, ws: count } : w)),
    order,
    active: Math.min(s.active, count),
  });
}

// --- mosaico --------------------------------------------------------------------------
export function swapFocused(dir) {
  if (REMOTE) return remote('swap', { dir });
  const s = get();
  const list = tiledIn(s.active, s);
  const idx = list.findIndex((w) => w.id === s.focused);
  if (idx < 0 || list.length < 2) return;
  const other = list[(idx + dir + list.length) % list.length];
  swapWindows(s.focused, other.id);
}

export function swapWindows(a, b) {
  if (REMOTE) return;  // el intercambio por arrastre solo existe en el gestor propio
  wmStore.set((s) => {
    const wa = s.windows.find((w) => w.id === a);
    if (!wa) return s;
    const ids = [...(s.order[wa.ws] || [])];
    const ia = ids.indexOf(a);
    const ib = ids.indexOf(b);
    if (ia < 0 || ib < 0) return s;
    [ids[ia], ids[ib]] = [ids[ib], ids[ia]];
    return { ...s, order: { ...s.order, [wa.ws]: ids } };
  });
}

export function promoteFocused() {
  if (REMOTE) return remote('promote');
  const s = get();
  const w = win(s.focused);
  if (!alive(w) || w.floating) return;
  wmStore.set((st) => ({ ...st, order: { ...st.order, [w.ws]: [w.id, ...(st.order[w.ws] || []).filter((x) => x !== w.id)] } }));
}

export function setLayout(name, ws = get().active) {
  if (!LAYOUTS.includes(name)) return;
  if (REMOTE) return remote('layout', { name });
  wmStore.set((s) => ({ ...s, layouts: { ...s.layouts, [ws]: name } }));
}

export function cycleLayout() {
  if (REMOTE) return remote('layout', { next: true });
  const ws = get().active;
  const next = LAYOUTS[(LAYOUTS.indexOf(layoutOf(ws)) + 1) % LAYOUTS.length];
  setLayout(next, ws);
  notify({ title: `Distribución: ${LAYOUT_LABELS[next]}`, body: `Espacio de trabajo ${ws}`, timeout: 1800 });
}

export function adjustRatio(delta) {
  if (REMOTE) return remote('ratio', { delta });
  const ws = get().active;
  const value = Math.min(0.8, Math.max(0.2, ratioOf(ws) + delta));
  wmStore.set((s) => ({ ...s, ratios: { ...s.ratios, [ws]: Math.round(value * 100) / 100 } }));
}

// --- dock --------------------------------------------------------------------------------
/** Comportamiento al pulsar un icono del dock. */
export function activateApp(appId) {
  const s = get();
  const wins = s.windows.filter((w) => w.appId === appId && !w.closing);
  if (!wins.length) return openApp(appId);
  const minimized = wins.find((w) => w.minimized);
  const onActive = wins.filter((w) => w.ws === s.active && !w.minimized);
  if (onActive.length) {
    const focusedIdx = onActive.findIndex((w) => w.id === s.focused);
    if (focusedIdx >= 0 && onActive.length === 1) return minimizeWindow(onActive[0].id);
    const target = focusedIdx >= 0 ? onActive[(focusedIdx + 1) % onActive.length] : onActive[0];
    return focusWindow(target.id);
  }
  if (minimized) return restoreWindow(minimized.id);
  const byRecency = s.history.map((id) => wins.find((w) => w.id === id)).find(Boolean) || wins[0];
  return focusWindow(byRecency.id);
}

export function closeApp(appId) {
  get().windows.filter((w) => w.appId === appId && !w.closing).forEach((w) => closeWindow(w.id));
}
