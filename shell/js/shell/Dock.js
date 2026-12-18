// Dock centrado: apps fijadas + apps abiertas, con indicadores, ampliación sutil y menú contextual.
import { cx, html, useRef, useState } from '../lib.js';
import { appsStore, findApp } from '../core/apps.js';
import { Icon } from '../core/icons.js';
import { settingsStore, updateSettings } from '../core/settings.js';
import { useStore } from '../core/store.js';
import { openPanel, showContextMenu, uiStore } from '../core/ui.js';
import { AppIcon } from '../wm/Windows.js';
import { activateApp, closeApp, openApp, wmStore } from '../wm/wm.js';

function DockItem({ app, running, focused, launching, scale, onRef }) {
  const pinned = settingsStore.get().dockPinned.includes(app.id);
  const count = running;
  const menu = (e) => {
    e.preventDefault();
    const items = [
      { label: 'Nueva ventana', icon: 'plus', action: () => openApp(app.id), disabled: app.single && count > 0 },
      pinned
        ? { label: 'Quitar del dock', icon: 'pin', action: () => updateSettings({ dockPinned: settingsStore.get().dockPinned.filter((x) => x !== app.id) }) }
        : { label: 'Fijar en el dock', icon: 'pin', action: () => updateSettings({ dockPinned: [...settingsStore.get().dockPinned, app.id] }) },
    ];
    if (count) items.push({ label: count > 1 ? `Cerrar ${count} ventanas` : 'Cerrar ventana', icon: 'close', danger: true, action: () => closeApp(app.id) });
    showContextMenu(e.clientX, e.clientY - 8, items);
  };
  return html`<button ref=${onRef} class=${cx('dock-item', count && 'running', focused && 'focused', launching && 'launching')}
      style=${`--s:${scale}`} onClick=${() => activateApp(app.id)} onContextMenu=${menu}
      aria-label=${`${app.name}${count ? ' (abierta)' : ''}`}>
    <${AppIcon} app=${app} />
    <span class="dock-tip">${app.name}</span>
  </button>`;
}

export function Dock() {
  const s = useStore(settingsStore, (x) => ({ pinned: x.dockPinned, magnify: x.dockMagnify, autohide: x.dockAutohide, size: x.dockSize }));
  const wm = useStore(wmStore, (x) => ({ windows: x.windows, focused: x.focused, active: x.active, launching: x.launching }));
  useStore(appsStore, (x) => x.system);
  const panel = useStore(uiStore, (x) => x.panel);
  const [scales, setScales] = useState({});
  const [reveal, setReveal] = useState(false);
  const refs = useRef({});

  const open = wm.windows.filter((w) => !w.closing);
  const runningIds = [...new Set(open.map((w) => w.appId))];
  const pinned = s.pinned.map(findApp).filter(Boolean);
  const extra = runningIds.filter((id) => !s.pinned.includes(id)).map(findApp).filter(Boolean);
  const focusedApp = (open.find((w) => w.id === wm.focused) || {}).appId;
  const activeHasWindows = open.some((w) => w.ws === wm.active && !w.minimized);
  const hidden = s.autohide && activeHasWindows && !reveal && panel !== 'command';

  const onMove = (e) => {
    if (!s.magnify) return;
    const next = {};
    for (const [id, el] of Object.entries(refs.current)) {
      if (!el) continue;
      const rect = el.getBoundingClientRect();
      const d = Math.abs(e.clientX - (rect.left + rect.width / 2)) / s.size;
      next[id] = d < 2.2 ? 1 + 0.22 * Math.cos((Math.min(d, 2.2) / 2.2) * (Math.PI / 2)) ** 2 : 1;
    }
    setScales(next);
  };
  const reset = () => { setScales({}); setReveal(false); };

  const item = (app) => html`<${DockItem} key=${app.id} app=${app} scale=${scales[app.id] || 1}
    running=${open.filter((w) => w.appId === app.id).length} focused=${focusedApp === app.id}
    launching=${wm.launching === app.id} onRef=${(el) => { refs.current[app.id] = el; }} />`;

  return html`
    ${s.autohide ? html`<div class="dock-zone" onMouseEnter=${() => setReveal(true)}></div>` : null}
    <nav class=${cx('dock', 'glass', hidden && 'autohidden')} aria-label="Dock" onMouseMove=${onMove} onMouseLeave=${reset}
        onMouseEnter=${() => setReveal(true)}>
      ${pinned.map(item)}
      ${extra.length ? html`<span class="dock-sep" aria-hidden="true"></span>` : null}
      ${extra.map(item)}
      <span class="dock-sep" aria-hidden="true"></span>
      <button class="dock-item" ref=${(el) => { refs.current.__apps = el; }} style=${`--s:${scales.__apps || 1}`}
          onClick=${() => openPanel('command', { commandQuery: '' })} aria-label="Todas las aplicaciones (Super+Espacio)">
        <span class="app-letter" style="background: linear-gradient(135deg, rgb(255 255 255 / .16), rgb(255 255 255 / .06)); color: var(--text)">
          <${Icon} name="apps" class="dock-apps-icon" />
        </span>
        <span class="dock-tip">Aplicaciones · Super+Espacio</span>
      </button>
    </nav>`;
}
