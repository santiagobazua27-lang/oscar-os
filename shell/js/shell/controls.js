// Controles rápidos del sistema. Si el sistema no ofrece un control (p. ej. en
// Windows durante el desarrollo), se muestra como «simulado» y solo cambia aquí.
import { api } from '../core/api.js';
import { notifyError } from '../core/notify.js';
import { settingsStore, updateSettings } from '../core/settings.js';
import { createStore } from '../core/store.js';

export const controlsStore = createStore({
  loaded: false,
  volume: { available: false, value: 60, muted: false },
  brightness: { available: false, value: 80 },
  wifi: { available: false, on: true, ssid: null },
  bluetooth: { available: false, on: false },
  battery: { available: false },
});

export async function refreshControls() {
  try {
    const st = await api.get('/api/system/controls');
    const prefs = settingsStore.get();
    controlsStore.set((s) => ({
      loaded: true,
      volume: st.volume.available ? st.volume : { ...s.volume, available: false, value: prefs.volume },
      brightness: st.brightness.available ? st.brightness : { ...s.brightness, available: false, value: prefs.brightness },
      wifi: st.wifi.available ? st.wifi : { ...s.wifi, available: false },
      bluetooth: st.bluetooth.available ? st.bluetooth : { ...s.bluetooth, available: false },
      battery: st.battery,
    }));
  } catch (err) {
    console.warn('controles no disponibles', err);
  }
}

const keyOf = (name) => (name === 'mute' ? 'volume' : name);

function localUpdate(name, value) {
  controlsStore.set((s) => {
    const key = keyOf(name);
    const entry = { ...s[key] };
    if (name === 'mute') entry.muted = value;
    else if (name === 'wifi' || name === 'bluetooth') entry.on = value;
    else entry.value = value;
    return { ...s, [key]: entry };
  });
}

/** Cambia el valor en pantalla mientras se arrastra un deslizador. */
export function previewControl(name, value) {
  localUpdate(name, value);
}

/** Aplica el cambio en el sistema (o lo guarda como simulado). */
export async function setControl(name, value) {
  const entry = controlsStore.get()[keyOf(name)];
  localUpdate(name, value);
  if (!entry.available) {
    if (name === 'volume' || name === 'brightness') updateSettings({ [name]: value });
    return;
  }
  try {
    const st = await api.post('/api/system/controls', { name, value });
    controlsStore.set((s) => ({ ...s, ...st, loaded: true }));
  } catch (err) {
    notifyError(err, 'No se pudo cambiar el ajuste');
    refreshControls();
  }
}
