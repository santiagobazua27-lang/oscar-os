// Fase 2: raíces de cada superficie del compositor y de las ventanas de app.
import { cx, html, useEffect, useState } from '../lib.js';
import { findApp } from '../core/apps.js';
import { Icon } from '../core/icons.js';
import { settingsStore } from '../core/settings.js';
import { useStore } from '../core/store.js';
import { APP, APP_PARAMS, IN_HOST, hostPost, rectOf, reportInput } from '../core/surface.js';
import { uiStore } from '../core/ui.js';
import { AppHost, AppIcon } from '../wm/Windows.js';
import { wmStore } from '../wm/wm.js';
import { CommandBar } from './CommandBar.js';
import { ControlCenter } from './ControlCenter.js';
import { Dock } from './Dock.js';
import { OscarMenu, PowerDialog } from './OscarMenu.js';
import { ContextMenu, EmptyHint, NightLight, ShortcutsHelp, Toasts, Wallpaper } from './Overlays.js';
import { TopBar } from './TopBar.js';
import { Switcher } from './Switcher.js';
import { Osd } from './Media.js';
import { ClipboardPanel } from './ClipboardPanel.js';
import { CalendarPanel } from './Calendar.js';
import { BluetoothAgentDialog } from './BluetoothAgent.js';

/** Mide la página cada poco mientras está en el anfitrión (las regiones cambian con menús y avisos). */
function useMeasure(measure, deps = []) {
  useEffect(() => {
    if (!IN_HOST) return undefined;
    measure();
    const timer = setInterval(measure, 250);
    window.addEventListener('resize', measure);
    return () => { clearInterval(timer); window.removeEventListener('resize', measure); };
  }, deps);
}

export function TopBarSurface() {
  return html`<${TopBar} />`;
}

export function DockSurface() {
  const s = useStore(settingsStore, (x) => ({ size: x.dockSize, autohide: x.dockAutohide }));
  useEffect(() => {
    // Zona reservada en la parte inferior para que el mosaico no quede debajo del dock.
    hostPost({ type: 'exclusive', value: s.autohide ? 0 : s.size + 14 + 10 });
  }, [s.size, s.autohide]);
  useMeasure(() => {
    const rects = [];
    const dock = document.querySelector('.dock');
    if (dock && !dock.classList.contains('autohidden')) {
      const [x, y, w, h] = rectOf(dock);
      rects.push([x - 12, y - 28, w + 24, h + 28]);  // margen para la ampliación de los iconos
    }
    const zone = document.querySelector('.dock-zone');
    if (zone) rects.push(rectOf(zone));
    const menu = document.querySelector('.ctx-menu');
    if (menu) rects.push(rectOf(menu));
    reportInput(rects);
  });
  return html`<${Dock} /><${ContextMenu} />`;
}

export function OverlaySurface() {
  const panel = useStore(uiStore, (x) => x.panel);
  useEffect(() => {
    // Con el selector Alt+Tab, el anfitrión avisa cuando se suelta Alt (evento oscar:alt-up).
    hostPost({ type: 'keyboard', mode: panel ? 'exclusive' : 'none', ...(panel === 'switcher' ? { watch: 'alt' } : {}) });
  }, [panel]);
  useMeasure(() => {
    const modal = document.querySelector('.scrim, .dialog-scrim, .cc, .popover, .ctx-menu, .switcher-scrim');
    if (modal) {
      reportInput([[0, 0, window.innerWidth, window.innerHeight]]);
      return;
    }
    reportInput([...document.querySelectorAll('.toast')].map(rectOf));
  });
  return html`
    <${ControlCenter} />
    <${OscarMenu} />
    <${CommandBar} />
    <${Switcher} />
    <${ClipboardPanel} />
    <${CalendarPanel} />
    <${ShortcutsHelp} />
    <${ContextMenu} />
    <${PowerDialog} />
    <${BluetoothAgentDialog} />
    <${Toasts} />
    <${Osd} />
    <${NightLight} />`;
}

export function WallpaperSurface() {
  return html`<${Wallpaper} /><${EmptyHint} />`;
}

export function CompositorBadge() {
  const backend = useStore(wmStore, (s) => (s.remote ? s.remote.backend : null));
  const layout = useStore(wmStore, (s) => (s.remote ? s.remote.layout : null));
  if (!backend) return null;
  return html`<div class="compositor-badge glass" role="status">
    <${Icon} name="tile" />
    ${backend === 'simulated' ? 'Compositor simulado' : 'Hyprland'} · distribución «${layout}»
  </div>`;
}

/** Una app de Oscar en su propia ventana del compositor (/?app=files). */
export function AppWindow() {
  const app = findApp(APP);
  const [title, setTitle] = useState(app ? app.name : 'Oscar OS');
  const [props, setProps] = useState({ ...APP_PARAMS, _rev: 0 });
  useEffect(() => { document.title = title; }, [title]);
  useEffect(() => {
    const onProps = (e) => setProps((p) => ({ ...p, ...e.detail, _rev: (p._rev || 0) + 1 }));
    window.addEventListener('oscar:app-props', onProps);
    return () => window.removeEventListener('oscar:app-props', onProps);
  }, []);
  if (!app || app.kind !== 'internal') {
    return html`<div class="app-error">App desconocida: ${APP}</div>`;
  }
  const win = { id: `app-${APP}`, appId: APP, title, ws: 1, props, floating: false, minimized: false };
  const close = () => (IN_HOST ? hostPost({ type: 'close' }) : window.close());
  return html`<div class=${cx('app-window')}>
    <header class="app-window-head">
      <${AppIcon} app=${app} class="win-icon" />
      <span class="win-title">${title}</span>
      <button class="win-btn close" title="Cerrar (Super+Q)" aria-label="Cerrar" onClick=${close}><${Icon} name="close" /></button>
    </header>
    <div class="win-body"><${AppHost} win=${win} focused=${true} onTitle=${setTitle} /></div>
  </div>`;
}
