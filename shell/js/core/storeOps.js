// Estado compartido de las operaciones de la tienda (lo usan la Tienda y la barra superior).
import { api } from './api.js';
import { notify, notifyError } from './notify.js';
import { createStore } from './store.js';

export const opsStore = createStore({ ops: {}, revision: 0, status: null });

export const ACTIVE = ['queued', 'running', 'cancelling'];
const VERB = { install: 'instalar', uninstall: 'desinstalar', update: 'actualizar' };
const DONE = { install: 'Instalada', uninstall: 'Desinstalada', update: 'Actualizada' };
const CANCELLED = { install: 'Instalación cancelada', uninstall: 'Desinstalación cancelada', update: 'Actualización cancelada' };

export function isActive(op) {
  return op && ACTIVE.includes(op.state);
}

export function handleOpEvent(op) {
  const prev = opsStore.get().ops[op.id];
  // Las respuestas HTTP y los eventos pueden llegar desordenados: gana la revisión más alta.
  if (prev && (prev.rev || 0) > (op.rev || 0)) return;
  opsStore.set((s) => ({ ...s, ops: { ...s.ops, [op.id]: op } }));
  const wasActive = !prev || isActive(prev);
  if (!wasActive || isActive(op)) return;
  // Transición a un estado final: se avisa una sola vez.
  const demo = op.simulated ? ' (simulación)' : '';
  if (op.state === 'succeeded' && op.verified) {
    notify({ title: `${DONE[op.action]}: ${op.name}${demo}`, body: op.simulated ? 'Catálogo de demostración: no se ha instalado nada en el sistema.' : 'Operación completada y verificada.', kind: 'ok' });
  } else if (op.state === 'failed') {
    notify({ title: `No se pudo ${VERB[op.action]} ${op.name}`, body: (op.error && op.error.message) || 'Error desconocido', kind: 'error', timeout: 9000 });
  } else if (op.state === 'cancelled') {
    notify({ title: CANCELLED[op.action], body: op.name, kind: 'warn' });
  }
}

export function bumpRevision() {
  opsStore.set((s) => ({ ...s, revision: s.revision + 1 }));
}

export async function loadOps() {
  try {
    const res = await api.get('/api/store/ops');
    const ops = {};
    for (const op of res.ops) ops[op.id] = op;
    opsStore.set((s) => ({ ...s, ops }));
  } catch (err) {
    console.warn('No se pudieron cargar las operaciones', err);
  }
}

export async function loadStoreStatus() {
  const status = await api.get('/api/store/status');
  opsStore.set((s) => ({ ...s, status }));
  return status;
}

export function opFor(source, appId) {
  const ops = Object.values(opsStore.get().ops).filter((o) => o.source === source && o.app_id === appId);
  ops.sort((a, b) => b.created - a.created);
  return ops[0] || null;
}

export async function startOp(action, app, source) {
  try {
    const op = await api.post('/api/store/ops', { action, app_id: app.id, source, name: app.name });
    handleOpEvent(op);
    return op;
  } catch (err) {
    notifyError(err, `No se pudo ${VERB[action]} ${app.name}`);
    return null;
  }
}

export async function cancelOp(op) {
  try {
    handleOpEvent(await api.post(`/api/store/ops/${op.id}/cancel`));
  } catch (err) {
    notifyError(err, 'No se pudo cancelar');
  }
}

export async function clearFinished() {
  await api.post('/api/store/ops/clear');
  opsStore.set((s) => ({ ...s, ops: Object.fromEntries(Object.entries(s.ops).filter(([, o]) => isActive(o))) }));
}
