// Estado de la interfaz del shell (paneles abiertos, sesión, conexión, tamaño de pantalla).
import { api } from './api.js';
import { createStore } from './store.js';
import { REMOTE } from './surface.js';

export const uiStore = createStore({
  panel: null,            // 'command' | 'control' | 'oscar' | 'shortcuts' | null
  commandQuery: '',
  contextMenu: null,      // { x, y, items: [{label, icon, action, disabled, danger}] }
  connection: 'connecting',
  session: null,          // respuesta de /api/session
  viewport: { w: window.innerWidth, h: window.innerHeight },
  ready: false,
  bootError: null,
});

// Con compositor (fase 2) la barra, el dock y la superposición son páginas distintas:
// el panel abierto se comparte a través de oscard (POST /api/shell/panel + evento shell.panel).
function setPanel(panel, extra = {}) {
  uiStore.set({ panel, contextMenu: null, ...extra });
  if (REMOTE) {
    api.post('/api/shell/panel', { panel, query: extra.commandQuery || '' }).catch(() => {});
  }
}

export function openPanel(name, extra = {}) {
  setPanel(name, extra);
}

export function togglePanel(name, extra = {}) {
  setPanel(uiStore.get().panel === name ? null : name, extra);
}

export function closePanels() {
  const s = uiStore.get();
  if (!s.panel && !s.contextMenu) return false;
  if (s.panel) setPanel(null);
  else uiStore.set({ contextMenu: null });
  return true;
}

/** Evento shell.panel: otra superficie abrió o cerró un panel. */
export function applyRemotePanel(data) {
  if (!data) return;
  uiStore.set({ panel: data.panel || null, commandQuery: data.query || '', contextMenu: null });
}

export function showContextMenu(x, y, items) {
  uiStore.set({ contextMenu: { x, y, items }, panel: null });
}

window.addEventListener('resize', () => {
  uiStore.set({ viewport: { w: window.innerWidth, h: window.innerHeight } });
});
