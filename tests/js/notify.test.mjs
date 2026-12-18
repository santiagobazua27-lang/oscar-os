// Avisos de las apps en el shell: «No molestar», avisos «transient», acciones y cierres que vuelven a oscard.
import assert from 'node:assert/strict';
import test, { beforeEach } from 'node:test';
import {
  clearHistory, closeNotification, handleServerClosed, handleServerNotification, invokeNotification,
  loadServerNotifications, notify, notifyStore,
} from '../../shell/js/core/notify.js';
import { settingsStore } from '../../shell/js/core/settings.js';

let calls = [];
let listing = { items: [], server: { status: 'active' } };
globalThis.fetch = async (path, opts) => {
  calls.push([opts.method, path, opts.body ? JSON.parse(opts.body) : undefined]);
  const body = path === '/api/notifications' ? listing : { ok: true };
  return new Response(JSON.stringify(body), { headers: { 'Content-Type': 'application/json' } });
};
const flush = () => new Promise((resolve) => setImmediate(resolve));
const mail = (over = {}) => ({ id: 1, app: 'Correo', summary: 'Hola', body: 'Texto', urgency: 1, timeout: 6000,
  actions: [{ key: 'ok', label: 'Aceptar' }], icon: true, time: 1, ...over });

beforeEach(() => {
  calls = [];
  notifyStore.set({ toasts: [], history: [] });
  settingsStore.set((s) => ({ ...s, doNotDisturb: false }));
});

test('un aviso de una app sale como emergente y queda en el historial', (t) => {
  t.mock.timers.enable({ apis: ['setTimeout'] });
  handleServerNotification(mail());
  const { toasts, history } = notifyStore.get();
  assert.equal(toasts.length, 1);
  assert.equal(history[0].id, 'n1');
  assert.equal(history[0].icon, '/api/notifications/1/icon');
  assert.equal(history[0].remote, true);
  t.mock.timers.tick(6000);                                  // caduca y empieza a salir…
  t.mock.timers.tick(300);                                   // …y termina la animación
  assert.equal(notifyStore.get().toasts.length, 0);          // el emergente caduca…
  assert.equal(notifyStore.get().history.length, 1);         // …pero sigue en el centro de control
});

test('«No molestar» oculta los normales pero no los críticos', () => {
  settingsStore.set((s) => ({ ...s, doNotDisturb: true }));
  handleServerNotification(mail({ id: 2 }));
  assert.equal(notifyStore.get().toasts.length, 0);
  handleServerNotification(mail({ id: 3, urgency: 2, timeout: 0 }));
  assert.deepEqual(notifyStore.get().toasts.map((x) => x.id), ['n3']);
  assert.equal(notifyStore.get().history.length, 2);
});

test('los avisos «transient» no se guardan y caducan en oscard', async (t) => {
  t.mock.timers.enable({ apis: ['setTimeout'] });
  handleServerNotification(mail({ id: 4, transient: true, timeout: 0 }));
  assert.equal(notifyStore.get().history.length, 0);
  assert.equal(notifyStore.get().toasts.length, 1);
  t.mock.timers.tick(5000);
  await flush();
  assert.deepEqual(calls, [['POST', '/api/notifications/4/close', { reason: 'expired' }]]);
});

test('acciones, cierre y «Borrar todo» llegan a la app a través de oscard', async () => {
  handleServerNotification(mail({ id: 5 }));
  handleServerNotification(mail({ id: 6 }));
  notify({ title: 'Aviso del propio shell', timeout: 0 });
  const [six, five] = notifyStore.get().history.filter((h) => h.remote);
  invokeNotification(six, 'ok');
  closeNotification(five);
  await flush();
  assert.deepEqual(calls, [['POST', '/api/notifications/6/action', { key: 'ok' }], ['POST', '/api/notifications/5/close', {}]]);
  assert.deepEqual(notifyStore.get().history.map((h) => h.title), ['Aviso del propio shell']);
  calls = [];
  clearHistory();                                            // solo avisos locales: no hace falta llamar a oscard
  await flush();
  assert.deepEqual(calls, []);
  handleServerNotification(mail({ id: 7 }));
  clearHistory();
  await flush();
  assert.deepEqual(calls, [['POST', '/api/notifications/clear', {}]]);
});

test('si la app cierra el aviso, desaparece; al reconectar se recupera la lista', async () => {
  handleServerNotification(mail({ id: 8 }));
  handleServerClosed({ id: 8, reason: 3 });
  assert.equal(notifyStore.get().history.length, 0);
  notify({ title: 'local', timeout: 0 });
  listing = { items: [mail({ id: 9, summary: 'Pendiente' })], server: { status: 'active' } };
  const server = await loadServerNotifications();
  assert.equal(server.status, 'active');
  assert.deepEqual(notifyStore.get().history.map((h) => h.title), ['Pendiente', 'local']);
});
