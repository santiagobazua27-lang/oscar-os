// Acciones de la sesión: bloquear la pantalla (hyprlock en la sesión Hyprland).
import { api } from './api.js';
import { notify } from './notify.js';
import { closePanels } from './ui.js';

export async function lockScreen() {
  closePanels();
  try {
    await api.post('/api/system/lock');
  } catch (err) {
    notify({ title: 'No se puede bloquear aquí', body: err.message, kind: 'warn', timeout: 6000 });
  }
}
