// Notificaciones: avisos emergentes (respetan «No molestar») e historial en el centro de control.
// Hay dos orígenes: el propio shell (notify) y las apps del sistema, que llegan por D-Bus a oscard
// (org.freedesktop.Notifications) y de ahí como eventos «notification».
import { api } from './api.js';
import { createStore } from './store.js';
import { settingsStore } from './settings.js';
import { REMOTE, SURFACE } from './surface.js';

export const notifyStore = createStore({ toasts: [], history: [] });
let seq = 1;
// Fase 2: las ventanas de app, la barra y el dock no dibujan avisos; los reenvían a la superposición.
const FORWARD = REMOTE && SURFACE !== 'overlay' && SURFACE !== 'preview';

/**
 * Aviso del propio shell. ``actions``: [{label, intent}] (ver intents.js) o, solo en la misma
 * página, [{label, run}]. Devuelve el id del aviso (o null si se reenvió a otra superficie).
 */
export function notify({ title, body = '', kind = 'info', icon = null, image = null, timeout = 5200, actions = [] }) {
  if (FORWARD) {
    api.post('/api/shell/toast', {
      title, body, kind, timeout, actions: actions.filter((a) => a.intent).map((a) => ({ label: a.label, intent: a.intent })),
    }).catch(() => {});
    return null;
  }
  const n = { id: `l${seq++}`, title, body, kind, icon, image, time: Date.now() / 1000, local: actions };
  notifyStore.set((s) => ({ ...s, history: [n, ...s.history].slice(0, 60) }));
  if (settingsStore.get().doNotDisturb) return n.id;
  notifyStore.set((s) => ({ ...s, toasts: [...s.toasts.slice(-3), n] }));
  if (timeout) setTimeout(() => dismissToast(n.id), timeout);
  return n.id;
}

export function dismissToast(id) {
  notifyStore.set((s) => ({ ...s, toasts: s.toasts.map((t) => (t.id === id ? { ...t, leaving: true } : t)) }));
  setTimeout(() => notifyStore.set((s) => ({ ...s, toasts: s.toasts.filter((t) => t.id !== id) })), 230);
}

function fromServer(n) {
  return {
    id: `n${n.id}`, rid: n.id, remote: true, app: n.app, title: n.summary || n.app, body: n.body,
    kind: n.urgency === 2 ? 'warn' : 'info', icon: n.icon ? `/api/notifications/${n.id}/icon` : null,
    time: n.time, actions: n.actions || [], urgency: n.urgency,
  };
}

/** Evento «notification»: aviso nuevo (o que reemplaza a otro) de una app. */
export function handleServerNotification(n) {
  const item = fromServer(n);
  const expire = () => api.post(`/api/notifications/${n.id}/close`, { reason: 'expired' }).catch(() => {});
  // Los avisos «transient» no se guardan en el historial: al ocultarse, caducan.
  if (!n.transient) notifyStore.set((s) => ({ ...s, history: [item, ...s.history.filter((h) => h.id !== item.id)].slice(0, 60) }));
  if (settingsStore.get().doNotDisturb && n.urgency !== 2) {  // los críticos se muestran siempre
    if (n.transient) expire();
    return;
  }
  notifyStore.set((s) => ({ ...s, toasts: [...s.toasts.filter((t) => t.id !== item.id).slice(-3), item] }));
  if (n.timeout > 0 || n.transient) {
    setTimeout(() => {
      dismissToast(item.id);
      if (n.transient) expire();
    }, Math.max(3000, n.timeout || 5000));
  }
}

/** Evento «notification.closed»: la app o el usuario cerraron el aviso. */
export function handleServerClosed(data) {
  const id = `n${data.id}`;
  notifyStore.set((s) => ({ ...s, toasts: s.toasts.filter((t) => t.id !== id), history: s.history.filter((h) => h.id !== id) }));
}

export async function loadServerNotifications() {
  try {
    const res = await api.get('/api/notifications');
    const items = res.items.map(fromServer);
    notifyStore.set((s) => ({ ...s, history: [...items, ...s.history.filter((h) => !h.remote)].slice(0, 60) }));
    return res.server;
  } catch {
    return null;
  }
}

/** Cerrar un aviso: si viene de una app, se le comunica (NotificationClosed). */
export function closeNotification(item) {
  handleServerClosed({ id: item.rid });
  if (item.remote) api.post(`/api/notifications/${item.rid}/close`).catch(() => {});
  else notifyStore.set((s) => ({ ...s, history: s.history.filter((h) => h.id !== item.id), toasts: s.toasts.filter((t) => t.id !== item.id) }));
}

/** Botón de acción de un aviso (ActionInvoked hacia la app). */
export function invokeNotification(item, key) {
  if (!item.remote) return;
  api.post(`/api/notifications/${item.rid}/action`, { key }).catch(() => {});
  handleServerClosed({ id: item.rid });
}

export function clearHistory() {
  const hasRemote = notifyStore.get().history.some((h) => h.remote);
  notifyStore.set((s) => ({ ...s, history: [] }));
  if (hasRemote) api.post('/api/notifications/clear').catch(() => {});
}

export function notifyError(err, title = 'Algo salió mal') {
  notify({ title, body: (err && err.message) || String(err), kind: 'error', timeout: 7000 });
}
