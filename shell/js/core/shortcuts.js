// Atajos de teclado globales. La «tecla Oscar» es Super (por defecto) o Ctrl+Alt
// (útil al probar en un navegador cuyo sistema anfitrión captura la tecla Super).
import { api } from './api.js';
import { notifyError } from './notify.js';
import { lockScreen } from './session.js';
import { switcherCommit, switcherOpen, switcherStep } from '../shell/Switcher.js';
import { settingsStore } from './settings.js';
import { closePanels, openPanel, togglePanel, uiStore } from './ui.js';
import {
  adjustRatio, closeFocused, cycleLayout, focusNext, minimizeWindow, moveFocusedTo, openApp, promoteFocused,
  swapFocused, switchRelative, switchWorkspace, toggleFloating, toggleMaximize,
} from '../wm/wm.js';

export const SHORTCUTS = [
  { group: 'General', keys: ['Espacio'], label: 'Barra de comandos: buscar y abrir apps' },
  { group: 'General', keys: ['A'], label: 'Centro de control' },
  { group: 'General', keys: ['V'], label: 'Historial del portapapeles' },
  { group: 'General', keys: ['F1'], label: 'Mostrar esta ayuda' },
  { group: 'General', keys: ['L'], label: 'Bloquear la pantalla' },
  { group: 'General', keys: ['Esc'], label: 'Cerrar paneles', noMod: true },
  { group: 'Aplicaciones', keys: ['Intro'], label: 'Nueva terminal' },
  { group: 'Aplicaciones', keys: ['E'], label: 'Archivos' },
  { group: 'Aplicaciones', keys: ['S'], label: 'Tienda' },
  { group: 'Aplicaciones', keys: ['I'], label: 'Ajustes' },
  { group: 'Ventanas', keys: ['Alt', 'Tab'], label: 'Cambiar de ventana (suelta Alt para elegir)', noMod: true },
  { group: 'Ventanas', keys: ['Q'], label: 'Cerrar ventana' },
  { group: 'Ventanas', keys: ['F'], label: 'Maximizar / restaurar' },
  { group: 'Ventanas', keys: ['T'], label: 'Alternar flotante / mosaico' },
  { group: 'Ventanas', keys: ['M'], label: 'Minimizar' },
  { group: 'Ventanas', keys: ['J', '/', '→'], label: 'Enfocar la siguiente ventana' },
  { group: 'Ventanas', keys: ['K', '/', '←'], label: 'Enfocar la ventana anterior' },
  { group: 'Mosaico', keys: ['Mayús', 'J'], label: 'Mover la ventana hacia delante' },
  { group: 'Mosaico', keys: ['Mayús', 'K'], label: 'Mover la ventana hacia atrás' },
  { group: 'Mosaico', keys: ['Mayús', 'Intro'], label: 'Convertir en ventana principal' },
  { group: 'Mosaico', keys: ['Mayús', 'H', '/', 'L'], label: 'Reducir / ampliar la zona principal' },
  { group: 'Mosaico', keys: ['D'], label: 'Cambiar distribución (mosaico, columnas, cuadrícula, monóculo)' },
  { group: 'Espacios de trabajo', keys: ['1…9'], label: 'Ir al espacio de trabajo' },
  { group: 'Espacios de trabajo', keys: ['Mayús', '1…9'], label: 'Mover la ventana a ese espacio' },
  { group: 'Espacios de trabajo', keys: ['Tab'], label: 'Espacio siguiente (Mayús: anterior)' },
  { group: 'Capturas', keys: ['Imprimir'], label: 'Captura de toda la pantalla', noMod: true },
  { group: 'Capturas', keys: ['Mayús', 'S'], label: 'Captura de una zona' },
  { group: 'Capturas', keys: ['Alt', 'Imprimir'], label: 'Captura de la ventana activa', noMod: true },
];

export function takeScreenshot(mode = 'full') {
  api.post('/api/screenshot', { mode }).catch((err) => notifyError(err, 'No se pudo hacer la captura'));
}

export function modLabel() {
  return settingsStore.get().modKey === 'ctrlalt' ? 'Ctrl+Alt' : 'Super';
}

export function isOscarMod(e, modKey = settingsStore.get().modKey) {
  if (modKey === 'ctrlalt') {
    const altGr = e.getModifierState && e.getModifierState('AltGraph');
    return e.ctrlKey && e.altKey && !e.metaKey && !altGr;
  }
  return e.metaKey && !e.ctrlKey && !e.altKey;
}

const DIGIT = /^(Digit|Numpad)([1-9])$/;

export function handleKey(e) {
  // Selector de ventanas: Alt+Tab (en Hyprland lo captura el compositor y llega por oscard).
  if (e.key === 'Tab' && e.altKey && !e.ctrlKey && !e.metaKey) {
    e.preventDefault();
    e.stopPropagation();
    switcherStep(e.shiftKey ? -1 : 1);
    return true;
  }
  if (switcherOpen()) {
    if (e.key === 'ArrowRight' || e.key === 'ArrowLeft') { e.preventDefault(); switcherStep(e.key === 'ArrowRight' ? 1 : -1); return true; }
    if (e.key === 'Enter') { e.preventDefault(); switcherCommit(); return true; }
  }
  // Teclas multimedia (en la sesión clásica llegan a la página; en Hyprland las captura el compositor).
  const media = { AudioVolumeUp: 'volume-up', AudioVolumeDown: 'volume-down', AudioVolumeMute: 'volume-mute',
    MediaPlayPause: 'play-pause', MediaTrackNext: 'next', MediaTrackPrevious: 'prev', BrightnessUp: 'brightness-up', BrightnessDown: 'brightness-down' }[e.key];
  if (media) {
    e.preventDefault();
    api.post(`/api/keys/${media}`).catch(() => {});
    return true;
  }
  if (e.key === 'PrintScreen') {
    e.preventDefault();
    takeScreenshot(e.altKey ? 'window' : 'full');
    return true;
  }
  if (e.key === 'Escape') {
    if (closePanels()) e.preventDefault();
    return false;
  }
  if (!isOscarMod(e)) return false;
  const key = e.key.length === 1 ? e.key.toLowerCase() : e.key;
  const digit = DIGIT.exec(e.code || '');
  const shift = e.shiftKey;
  let handled = true;

  if (e.code === 'Space' || key === ' ') togglePanel('command', { commandQuery: '' });
  else if (digit) (shift ? moveFocusedTo : switchWorkspace)(Number(digit[2]));
  else if (key === 'Enter') (shift ? promoteFocused() : openApp('terminal'));
  else if (key === 'Tab') switchRelative(shift ? -1 : 1);
  else if (key === 'F1' || e.code === 'Slash') togglePanel('shortcuts');
  else if (key === 'ArrowRight' || key === 'ArrowDown') (shift ? swapFocused(1) : focusNext(1));
  else if (key === 'ArrowLeft' || key === 'ArrowUp') (shift ? swapFocused(-1) : focusNext(-1));
  else {
    switch (key) {
      case 'a': togglePanel('control'); break;
      case 'v': togglePanel('clipboard'); break;
      case 'e': closePanels(); openApp('files'); break;
      case 's': if (shift) takeScreenshot('region'); else { closePanels(); openApp('store'); } break;
      case 'i': closePanels(); openApp('settings'); break;
      case 'q': closeFocused(); break;
      case 'f': toggleMaximize(); break;
      case 't': toggleFloating(); break;
      case 'm': minimizeWindow(); break;
      case 'd': cycleLayout(); break;
      case 'j': (shift ? swapFocused(1) : focusNext(1)); break;
      case 'k': (shift ? swapFocused(-1) : focusNext(-1)); break;
      case 'h': if (shift) adjustRatio(-0.05); else handled = false; break;
      case 'l': (shift ? adjustRatio(0.05) : lockScreen()); break;
      default: handled = false;
    }
  }
  if (handled) {
    e.preventDefault();
    e.stopPropagation();
  }
  return handled;
}

export function installShortcuts() {
  // Fase de captura: los atajos llegan antes que a la terminal o a los campos de texto.
  window.addEventListener('keydown', handleKey, true);
  window.addEventListener('keyup', (e) => { if (e.key === 'Alt' && switcherOpen()) switcherCommit(); }, true);
  // Pulsar fuera de los paneles los cierra.
  window.addEventListener('pointerdown', (e) => {
    const s = uiStore.get();
    if (!s.panel && !s.contextMenu) return;
    if (e.target.closest && e.target.closest('.cc, .popover, .cmdbar, .shortcuts, .ctx-menu, .topbar, .switcher, .clip-panel, .cal-panel')) return;
    closePanels();
  });
}

export { openPanel };
