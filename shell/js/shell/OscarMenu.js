// Menú del logo de Oscar y diálogo de energía.
import { html, useState } from '../lib.js';
import { api } from '../core/api.js';
import { Icon } from '../core/icons.js';
import { notify, notifyError } from '../core/notify.js';
import { lockScreen } from '../core/session.js';
import { createStore, useStore } from '../core/store.js';
import { closePanels, openPanel, uiStore } from '../core/ui.js';
import { openApp } from '../wm/wm.js';

const powerStore = createStore({ action: null });
const LABELS = {
  logout: { title: '¿Cerrar la sesión?', body: 'Se cerrarán todas las ventanas de Oscar OS.', button: 'Cerrar sesión' },
  suspend: { title: '¿Suspender el equipo?', body: 'El equipo pasará a reposo.', button: 'Suspender' },
  reboot: { title: '¿Reiniciar el equipo?', body: 'Guarda tu trabajo antes de continuar.', button: 'Reiniciar' },
  poweroff: { title: '¿Apagar el equipo?', body: 'Guarda tu trabajo antes de continuar.', button: 'Apagar' },
};

export function requestPower(action) {
  const session = uiStore.get().session;
  closePanels();
  if (!session || !session.session) {
    notify({
      title: 'Energía no disponible aquí',
      body: 'Cerrar sesión, reiniciar y apagar solo funcionan dentro de una sesión de Oscar OS en Linux.',
      kind: 'warn',
    });
    return;
  }
  powerStore.set({ action });
}

export function PowerDialog() {
  const { action } = useStore(powerStore);
  const [busy, setBusy] = useState(false);
  if (!action) return null;
  const l = LABELS[action];
  const confirm = async () => {
    setBusy(true);
    try {
      await api.post('/api/system/power', { action });
    } catch (err) {
      notifyError(err, 'No se pudo completar la acción');
    } finally {
      setBusy(false);
      powerStore.set({ action: null });
    }
  };
  return html`<div class="dialog-scrim" style="position:fixed;z-index:4000" onClick=${(e) => e.target === e.currentTarget && powerStore.set({ action: null })}>
    <div class="dialog" role="alertdialog" aria-label=${l.title}>
      <h3>${l.title}</h3><p>${l.body}</p>
      <div class="row">
        <button class="btn" onClick=${() => powerStore.set({ action: null })}>Cancelar</button>
        <button class="btn primary" disabled=${busy} onClick=${confirm}>${l.button}</button>
      </div>
    </div>
  </div>`;
}

export function OscarMenu() {
  const panel = useStore(uiStore, (s) => s.panel);
  const session = useStore(uiStore, (s) => s.session);
  if (panel !== 'oscar') return null;
  const go = (fn) => () => { closePanels(); fn(); };
  const inSession = session && session.session;
  return html`<div class="popover glass" style="top:46px;left:8px" role="menu" aria-label="Menú de Oscar OS" onPointerDown=${(e) => e.stopPropagation()}>
    <button class="menu-item" role="menuitem" onClick=${go(() => openApp('about'))}><${Icon} name="info" />Acerca de Oscar OS</button>
    <div class="menu-sep"></div>
    <button class="menu-item" role="menuitem" onClick=${go(() => openApp('settings'))}><${Icon} name="sliders" />Ajustes del sistema…
      <span class="kbd"><kbd>Super</kbd><kbd>I</kbd></span></button>
    <button class="menu-item" role="menuitem" onClick=${go(() => openApp('store'))}><${Icon} name="sparkle" />Tienda de aplicaciones…
      <span class="kbd"><kbd>Super</kbd><kbd>S</kbd></span></button>
    <button class="menu-item" role="menuitem" onClick=${() => openPanel('shortcuts')}><${Icon} name="keyboard" />Atajos de teclado
      <span class="kbd"><kbd>Super</kbd><kbd>F1</kbd></span></button>
    <div class="menu-sep"></div>
    <button class="menu-item" role="menuitem" onClick=${() => lockScreen()}><${Icon} name="lock" />Bloquear pantalla
      <span class="kbd"><kbd>Super</kbd><kbd>L</kbd></span></button>
    <button class="menu-item" role="menuitem" onClick=${() => requestPower('logout')}><${Icon} name="logout" />Cerrar sesión…</button>
    <button class="menu-item" role="menuitem" onClick=${() => requestPower('reboot')}><${Icon} name="restart" />Reiniciar…</button>
    <button class="menu-item" role="menuitem" onClick=${() => requestPower('poweroff')}><${Icon} name="power" />Apagar…</button>
    ${inSession ? null : html`<div class="menu-hint">Energía disponible solo en una sesión de Oscar OS.</div>`}
  </div>`;
}
