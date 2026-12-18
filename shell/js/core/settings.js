// Ajustes del escritorio: copia local, guardado diferido en oscard y aplicación al DOM.
import { api } from './api.js';
import { createStore } from './store.js';

export const DEFAULTS = {
  theme: 'dark', accent: 'azul', wallpaper: 'oceano', transparency: 0.62, blur: 24,
  reduceMotion: false, animatedWallpaper: true, powerSaver: false, nightLight: false, doNotDisturb: false,
  dockSize: 52, dockMagnify: true, dockAutohide: false, dockPinned: ['files', 'terminal', 'store', 'settings'],
  workspaces: 4, gaps: 10, defaultLayout: 'tile', modKey: 'super', clock24h: true, showSeconds: false,
  storeScope: 'user', volume: 60, brightness: 80,
};

export const settingsStore = createStore({ ...DEFAULTS });

let pending = {};
let timer = null;
let onError = null;

export function setSettingsErrorHandler(fn) { onError = fn; }

export async function loadSettings() {
  const values = await api.get('/api/settings');
  settingsStore.set({ ...DEFAULTS, ...values });
}

export function updateSettings(patch) {
  settingsStore.set((s) => ({ ...s, ...patch }));
  Object.assign(pending, patch);
  clearTimeout(timer);
  timer = setTimeout(flush, 250);
}

async function flush() {
  const patch = pending;
  pending = {};
  if (!Object.keys(patch).length) return;
  try {
    await api.put('/api/settings', patch);
  } catch (err) {
    onError && onError(err);
  }
}

export function applySettings(s) {
  const root = document.documentElement;
  root.dataset.theme = s.theme;
  root.dataset.accent = s.accent;
  root.dataset.motion = s.reduceMotion ? 'reduce' : 'full';
  root.dataset.power = s.powerSaver ? 'saver' : 'normal';
  root.style.setProperty('--glass-alpha', String(s.transparency));
  root.style.setProperty('--blur', s.powerSaver ? '0px' : `${s.blur}px`);
  root.style.setProperty('--dock-size', `${s.dockSize}px`);
  root.style.setProperty('--gap', `${s.gaps}px`);
}

export const ACCENTS = [
  { id: 'azul', label: 'Azul Oscar', color: '#2f8cff' },
  { id: 'coral', label: 'Coral', color: '#ff7a5c' },
  { id: 'iris', label: 'Iris', color: '#7c6cff' },
  { id: 'laguna', label: 'Laguna', color: '#22c3b5' },
  { id: 'lima', label: 'Lima', color: '#8bd346' },
  { id: 'rosa', label: 'Rosa', color: '#f2609e' },
  { id: 'ambar', label: 'Ámbar', color: '#f5a524' },
];

export const WALLPAPERS = [
  { id: 'oceano', label: 'Océano', theme: 'dark' },
  { id: 'aurora', label: 'Aurora', theme: 'dark' },
  { id: 'marea', label: 'Marea', theme: 'dark' },
  { id: 'grafito', label: 'Grafito', theme: 'dark' },
  { id: 'duna', label: 'Duna', theme: 'light' },
];
