// Barra superior: logo/menú de Oscar, espacios de trabajo, app activa, reloj y estado.
import { cx, html, useEffect, useState } from '../lib.js';
import { api } from '../core/api.js';
import { onServerEvent } from '../core/bus.js';
import { BatteryIcon, Icon } from '../core/icons.js';
import { notify, notifyError } from '../core/notify.js';
import { settingsStore } from '../core/settings.js';
import { useStore } from '../core/store.js';
import { isActive, opsStore } from '../core/storeOps.js';
import { togglePanel, uiStore } from '../core/ui.js';
import { openApp, switchWorkspace, wmStore } from '../wm/wm.js';
import { controlsStore } from './controls.js';

export function useClock(seconds) {
  const [now, setNow] = useState(() => new Date());
  useEffect(() => {
    let timer;
    const tick = () => {
      setNow(new Date());
      const ms = seconds ? 1000 - (Date.now() % 1000) : 60000 - (Date.now() % 60000);
      timer = setTimeout(tick, ms + 15);
    };
    timer = setTimeout(tick, seconds ? 1000 - (Date.now() % 1000) : 60000 - (Date.now() % 60000));
    return () => clearTimeout(timer);
  }, [seconds]);
  return now;
}

function Clock() {
  const s = useStore(settingsStore, (x) => ({ clock24h: x.clock24h, showSeconds: x.showSeconds }));
  const now = useClock(s.showSeconds);
  const date = now.toLocaleDateString('es-ES', { weekday: 'short', day: 'numeric', month: 'short' }).replace(/\./g, '');
  const time = now.toLocaleTimeString('es-ES', { hour: '2-digit', minute: '2-digit', second: s.showSeconds ? '2-digit' : undefined, hour12: !s.clock24h });
  return html`<button class="tb-btn tb-clock" onClick=${() => togglePanel('calendar')} aria-label="Fecha y hora; abre el calendario">
    <span class="date">${date}</span> <span>${time}</span>
  </button>`;
}

function OpsIndicator() {
  const ops = useStore(opsStore, (s) => Object.values(s.ops).filter(isActive));
  if (!ops.length) return null;
  const running = ops.find((o) => o.state === 'running' || o.state === 'cancelling');
  const pct = running ? running.progress : 0;
  const circ = 2 * Math.PI * 6;
  const label = running ? `${running.name}: ${Math.round(pct)} %` : `${ops.length} en cola`;
  return html`<button class="tb-btn tb-ops" title=${`Tienda: ${label}`} aria-label=${`Operaciones de la tienda: ${label}`}
      onClick=${() => openApp('store', { view: 'activity' })}>
    <svg class=${cx('ring-progress', (!running || running.indeterminate) && 'spin')} viewBox="0 0 16 16" aria-hidden="true">
      <circle class="track" cx="8" cy="8" r="6" />
      <circle class="bar" cx="8" cy="8" r="6" stroke-dasharray=${circ}
        stroke-dashoffset=${running && !running.indeterminate ? circ * (1 - pct / 100) : circ * 0.7} />
    </svg>
    <span>${running && !running.indeterminate ? `${Math.round(pct)} %` : ops.length > 1 ? ops.length : ''}</span>
  </button>`;
}

function Workspaces() {
  const count = useStore(settingsStore, (s) => s.workspaces);
  const st = useStore(wmStore, (s) => ({ active: s.active, windows: s.windows }));
  const busy = new Set(st.windows.filter((w) => !w.closing).map((w) => w.ws));
  return html`<nav class="tb-workspaces" aria-label="Espacios de trabajo">
    ${Array.from({ length: Math.max(count, st.active) }, (_, i) => i + 1).map((n) => html`
      <button class=${cx('tb-ws', n === st.active && 'active', busy.has(n) && 'busy')} aria-current=${n === st.active ? 'true' : undefined}
        title=${`Espacio ${n} (Super+${n})`} onClick=${() => switchWorkspace(n)}>${n}</button>`)}
  </nav>`;
}

function FocusedTitle() {
  const title = useStore(wmStore, (s) => {
    const w = s.windows.find((x) => x.id === s.focused && x.ws === s.active && !x.closing && !x.minimized);
    return w ? w.title : '';
  });
  return html`<span class="tb-app">${title || 'Escritorio'}</span>`;
}

function Status() {
  const c = useStore(controlsStore);
  const panel = useStore(uiStore, (s) => s.panel);
  const wifiOn = c.wifi.on;
  const muted = c.volume.muted || c.volume.value === 0;
  return html`<button class=${cx('tb-btn', 'tb-status', panel === 'control' && 'open')} onClick=${() => togglePanel('control')}
      aria-label="Centro de control (Super+A)" title="Centro de control (Super+A)">
    <${Icon} name=${wifiOn ? 'wifi' : 'wifiOff'} />
    <${Icon} name=${muted ? 'volumeMute' : 'volume'} />
    ${c.battery.available ? html`<span class="tb-battery"><${BatteryIcon} percent=${c.battery.percent} charging=${c.battery.charging} />${c.battery.percent} %</span>` : null}
    <${Icon} name="controls" />
  </button>`;
}

/** Distribución de teclado activa («ES», «US»…), solo si hay más de una. Pulsar cambia a la siguiente. */
function KbLayout() {
  const layouts = useStore(settingsStore, (s) => s.kbLayouts.join(','));
  const switchKey = useStore(settingsStore, (s) => s.kbSwitch);
  const [info, setInfo] = useState(null);
  useEffect(() => {
    const load = () => api.get('/api/input').then(setInfo).catch(() => setInfo(null));
    const timer = setTimeout(load, 400);   // los ajustes llegan a oscard un momento después
    const off = onServerEvent('input.layout', load);
    return () => { clearTimeout(timer); off(); };
  }, [layouts]);
  if (!info || layouts.split(',').filter(Boolean).length < 2 || info.layouts.length < 2) return null;
  const next = async () => {
    if (!info.can_switch) {
      const keys = { alt_shift: 'Alt+Mayús', ctrl_shift: 'Ctrl+Mayús', caps: 'Bloq Mayús' }[switchKey];
      notify({ title: 'Cambiar de distribución', body: `Pulsa ${keys}.`, timeout: 3000 });
      return;
    }
    try { setInfo(await api.post('/api/input/switch-layout')); } catch (err) { notifyError(err, 'No se pudo cambiar la distribución'); }
  };
  return html`<button class="tb-btn tb-kb" onClick=${next} title=${`Teclado: ${(info.layouts.find((l) => l.code === info.current.code) || {}).label || info.current.code}. Pulsa para cambiar`}
      aria-label=${`Distribución del teclado ${info.current.short}; cambiar a la siguiente`}>${info.current.short}</button>`;
}

export function TopBar() {
  const ui = useStore(uiStore, (s) => ({ panel: s.panel, connection: s.connection, dev: s.session && s.session.dev }));
  return html`<header class="topbar glass" role="banner">
    <div class="tb-left">
      <button class=${cx('tb-btn', 'tb-logo', ui.panel === 'oscar' && 'open')} onClick=${() => togglePanel('oscar')}
          aria-label="Menú de Oscar OS" title="Oscar OS">
        <img src="assets/brand/oscar-mark-64.png" alt="" /><span class="tb-brand">Oscar OS</span>
      </button>
      <${Workspaces} />
      <${FocusedTitle} />
    </div>
    <${Clock} />
    <div class="tb-right">
      ${ui.connection === 'offline' ? html`<span class="offline-pill" role="status">Sin conexión con oscard</span>` : null}
      ${ui.dev ? html`<span class="dev-pill" title="oscard --dev: carpeta personal de pruebas">DEV</span>` : null}
      <${OpsIndicator} />
      <${KbLayout} />
      <${Status} />
    </div>
  </header>`;
}
