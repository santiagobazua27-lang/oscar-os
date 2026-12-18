// Selector de ventanas (Alt+Tab): las ventanas abiertas, de la más reciente a la más antigua.
// Mientras se mantiene Alt, cada Tab avanza (Mayús+Tab retrocede); al soltar Alt se cambia a la elegida.
// En Hyprland, Alt+Tab lo captura el compositor y llega como evento «shell.switcher»; el anfitrión GTK
// avisa con «oscar:alt-up» cuando se suelta Alt.
import { cx, html, useEffect } from '../lib.js';
import { findApp } from '../core/apps.js';
import { Icon } from '../core/icons.js';
import { createStore, useStore } from '../core/store.js';
import { closePanels, openPanel, uiStore } from '../core/ui.js';
import { AppIcon } from '../wm/Windows.js';
import { focusWindow, restoreWindow, wmStore } from '../wm/wm.js';

export const switcherStore = createStore({ ids: [], index: 0 });

function candidates() {
  const { windows, history } = wmStore.get();
  const alive = windows.filter((w) => !w.closing);
  const byId = new Map(alive.map((w) => [w.id, w]));
  const ordered = history.filter((id) => byId.has(id));
  for (const w of alive) if (!ordered.includes(w.id)) ordered.push(w.id);
  return ordered;
}

export const switcherOpen = () => uiStore.get().panel === 'switcher';

/** Abre el selector o avanza/retrocede una posición. */
export function switcherStep(dir = 1) {
  if (!switcherOpen()) {
    const ids = candidates();
    if (!ids.length) return false;
    const index = dir > 0 ? Math.min(1, ids.length - 1) : ids.length - 1;
    switcherStore.set({ ids, index });
    openPanel('switcher');
    return true;
  }
  const { ids, index } = switcherStore.get();
  if (ids.length) switcherStore.set({ ids, index: (index + dir + ids.length) % ids.length });
  return true;
}

export function switcherCommit(pick) {
  if (!switcherOpen()) return;
  const { ids, index } = switcherStore.get();
  const id = pick || ids[index];
  closePanels();
  switcherStore.set({ ids: [], index: 0 });
  const w = wmStore.get().windows.find((x) => x.id === id);
  if (!w) return;
  if (w.minimized) restoreWindow(id);
  else focusWindow(id);
}

export function Switcher() {
  const open = useStore(uiStore, (s) => s.panel === 'switcher');
  const st = useStore(switcherStore);
  const windows = useStore(wmStore, (s) => s.windows);
  const active = useStore(wmStore, (s) => s.active);
  useEffect(() => {
    if (!open) return undefined;
    const up = () => switcherCommit();
    window.addEventListener('oscar:alt-up', up);
    return () => window.removeEventListener('oscar:alt-up', up);
  }, [open]);
  if (!open) return null;
  const list = st.ids.map((id) => windows.find((w) => w.id === id)).filter(Boolean);
  return html`<div class="switcher-scrim" onClick=${(e) => e.target === e.currentTarget && closePanels()}>
    <div class="switcher glass" role="listbox" aria-label="Cambiar de ventana">
      <div class="switcher-row">
        ${list.map((w, i) => {
          const app = findApp(w.appId) || { name: w.title, icon: null };
          return html`<button key=${w.id} role="option" aria-selected=${i === st.index}
              class=${cx('sw-item', i === st.index && 'on', w.minimized && 'min')}
              onMouseEnter=${() => switcherStore.set((s) => ({ ...s, index: i }))} onClick=${() => switcherCommit(w.id)}>
            <${AppIcon} app=${app} class="sw-icon" />
            ${w.ws !== active ? html`<span class="sw-ws" title=${`Espacio ${w.ws}`}>${w.ws}</span>` : null}
            ${w.minimized ? html`<span class="sw-min" title="Minimizada"><${Icon} name="minus" /></span>` : null}
          </button>`;
        })}
      </div>
      <div class="sw-title">${list[st.index] ? list[st.index].title : ''}</div>
      <div class="sw-hint"><span class="kbd"><kbd>Alt</kbd><kbd>Tab</kbd></span> siguiente · suelta <kbd>Alt</kbd> para cambiar · <kbd>Esc</kbd> cancela</div>
    </div>
  </div>`;
}
