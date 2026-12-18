// Registro de aplicaciones: las propias de Oscar (se abren dentro del shell)
// y las del sistema (.desktop), que oscard lanza como ventanas nativas.
import { api } from './api.js';
import { createStore } from './store.js';

export const INTERNAL_APPS = [
  {
    id: 'files', name: 'Archivos', icon: 'assets/icons/files.svg', size: [900, 580],
    summary: 'Explora tu carpeta personal', keywords: ['explorador', 'carpetas', 'documentos', 'ficheros', 'files'],
    load: () => import('../apps/files.js'),
  },
  {
    id: 'terminal', name: 'Terminal', icon: 'assets/icons/terminal.svg', size: [780, 470],
    summary: 'Intérprete de órdenes del sistema', keywords: ['consola', 'shell', 'bash', 'línea de órdenes', 'terminal'],
    load: () => import('../apps/terminal.js'),
  },
  {
    id: 'store', name: 'Tienda', icon: 'assets/icons/store.svg', size: [1080, 700], single: true,
    summary: 'Descubre e instala apps de Flathub', keywords: ['flathub', 'flatpak', 'instalar', 'aplicaciones', 'software', 'tienda'],
    load: () => import('../apps/store.js'),
  },
  {
    id: 'settings', name: 'Ajustes', icon: 'assets/icons/settings.svg', size: [900, 620], single: true,
    summary: 'Apariencia, escritorio, teclado y sistema', keywords: ['configuración', 'preferencias', 'apariencia', 'tema', 'fondo', 'dock'],
    load: () => import('../apps/settings.js'),
  },
  {
    id: 'welcome', name: 'Bienvenida', icon: 'assets/brand/oscar-mark-128.png', size: [760, 560], single: true, floating: true,
    summary: 'Configura Oscar OS en unos pasos', keywords: ['bienvenida', 'primeros pasos', 'asistente', 'configurar', 'inicio'],
    load: () => import('../apps/welcome.js'),
  },
  {
    id: 'about', name: 'Acerca de Oscar OS', icon: 'assets/brand/oscar-mark-128.png', size: [560, 520], single: true, hidden: true,
    summary: 'Versión e información del sistema', keywords: ['sistema', 'versión', 'información', 'oscar'],
    load: () => import('../apps/about.js'),
  },
];

export const appsStore = createStore({ system: [], backend: 'none', dynamic: {} });

export async function loadSystemApps(refresh = false) {
  try {
    const res = await api.get(`/api/apps${refresh ? '?refresh=1' : ''}`);
    appsStore.set((st) => ({ ...st, system: res.apps.map((a) => ({ ...a, kind: 'system' })), backend: res.backend }));
  } catch (err) {
    console.warn('No se pudieron cargar las apps del sistema', err);
  }
}

export function findApp(id) {
  const internal = INTERNAL_APPS.find((a) => a.id === id);
  if (internal) return { ...internal, kind: 'internal' };
  const st = appsStore.get();
  return st.system.find((a) => a.id === id) || st.dynamic[id] || null;
}

/**
 * Fase 2: ventanas nativas del compositor sin entrada .desktop conocida (o aún no cargada).
 * oscard ya resolvió nombre e icono; se registran para que el dock y la barra las muestren.
 */
export function registerDynamicApps(list) {
  const st = appsStore.get();
  const add = {};
  for (const app of list) {
    if (!app || !app.id || INTERNAL_APPS.some((a) => a.id === app.id) || st.system.some((a) => a.id === app.id)) continue;
    const known = st.dynamic[app.id];
    if (!known || known.name !== app.name || known.icon !== app.icon) {
      add[app.id] = { id: app.id, name: app.name, icon: app.icon, kind: app.kind === 'system' ? 'system' : 'native' };
    }
  }
  if (Object.keys(add).length) appsStore.set((s) => ({ ...s, dynamic: { ...s.dynamic, ...add } }));
}

export function allApps({ includeHidden = false } = {}) {
  const internal = INTERNAL_APPS.filter((a) => includeHidden || !a.hidden).map((a) => ({ ...a, kind: 'internal' }));
  return [...internal, ...appsStore.get().system];
}
