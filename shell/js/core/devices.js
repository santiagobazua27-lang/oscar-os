// Estado y órdenes de los dispositivos: Wi‑Fi, sonido y Bluetooth (vía oscard).
import { api } from './api.js';
import { notifyError } from './notify.js';
import { createStore } from './store.js';

export const devicesStore = createStore({
  network: null, audio: null, bluetooth: null,
  busy: {},      // clave de operación -> true mientras dura (conectar, emparejar…)
  errors: {},    // tipo -> último error
});

const PATHS = { network: '/api/network', audio: '/api/audio', bluetooth: '/api/bluetooth' };

export async function loadDevice(kind) {
  try {
    const data = await api.get(PATHS[kind]);
    devicesStore.set((s) => ({ ...s, [kind]: data, errors: { ...s.errors, [kind]: null } }));
    return data;
  } catch (err) {
    devicesStore.set((s) => ({ ...s, errors: { ...s.errors, [kind]: err } }));
    return null;
  }
}

/** Ejecuta una orden y guarda el nuevo estado; marca la operación como ocupada mientras dura. */
export async function deviceAction(kind, path, body = {}, busyKey = null, title = 'No se pudo completar la acción') {
  if (busyKey) devicesStore.set((s) => ({ ...s, busy: { ...s.busy, [busyKey]: true } }));
  try {
    const data = await api.post(`${PATHS[kind]}${path}`, body);
    devicesStore.set((s) => ({ ...s, [kind]: data }));
    return { ok: true, data };
  } catch (err) {
    if (title !== false) notifyError(err, title);   // false: quien llama muestra el error en su sitio
    return { ok: false, error: err };
  } finally {
    if (busyKey) {
      devicesStore.set((s) => {
        const busy = { ...s.busy };
        delete busy[busyKey];
        return { ...s, busy };
      });
    }
  }
}

/** Evento devices.changed (otra superficie o el centro de control cambió algo). */
export function onDevicesChanged(data) {
  if (data && PATHS[data.kind] && devicesStore.get()[data.kind]) loadDevice(data.kind);
}

export function signalLevel(signal) {
  if (signal >= 70) return 3;
  if (signal >= 45) return 2;
  if (signal >= 20) return 1;
  return 0;
}
