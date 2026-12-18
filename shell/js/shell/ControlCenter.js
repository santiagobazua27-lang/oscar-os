// Centro de control: conmutadores rápidos, volumen y brillo, notificaciones y energía.
// Wi‑Fi, Bluetooth y Sonido se abren en subpaneles con la lista completa.
import { cx, html, useEffect, useState } from '../lib.js';
import { Icon } from '../core/icons.js';
import { clearHistory, closeNotification, invokeNotification, notifyStore } from '../core/notify.js';
import { relative } from '../core/format.js';
import { lockScreen } from '../core/session.js';
import { settingsStore, updateSettings } from '../core/settings.js';
import { useStore } from '../core/store.js';
import { closePanels, openPanel, uiStore } from '../core/ui.js';
import { openApp } from '../wm/wm.js';
import { controlsStore, previewControl, refreshControls, setControl } from './controls.js';
import { AudioPanel, BluetoothPanel, NetworkPanel } from './DevicePanels.js';
import { useClock } from './TopBar.js';
import { requestPower } from './OscarMenu.js';
import { MediaCard } from './Media.js';
import { PowerSection } from './Power.js';

function Tile({ on, icon, title, sub, onClick, onMore, label }) {
  return html`<div class=${cx('cc-tile', on && 'on', onMore && 'split')}>
    <button class="ico" onClick=${onClick} aria-pressed=${on ? 'true' : 'false'} aria-label=${label || title}
      title=${on ? `Desactivar ${title}` : `Activar ${title}`}><${Icon} name=${icon} /></button>
    <button class="cc-tile-text" onClick=${onMore || onClick} aria-label=${onMore ? `Opciones de ${title}` : title}>
      <span><div class="t">${title}</div><div class="s">${sub}</div></span>
      ${onMore ? html`<${Icon} name="chevronRight" class="cc-chevron" />` : null}
    </button>
  </div>`;
}

function Slider({ icon, label, value, onInput, onChange, onMore, min = 0, max = 100 }) {
  return html`<div class="cc-slider">
    <${Icon} name=${icon} />
    <input class="slider" type="range" min=${min} max=${max} value=${value} style=${`--fill:${((value - min) / (max - min)) * 100}%`}
      onInput=${(e) => onInput(Number(e.currentTarget.value))} onChange=${(e) => onChange(Number(e.currentTarget.value))} aria-label=${label} />
    <span class="val">${value}%</span>
    ${onMore ? html`<button class="btn small icon ghost" aria-label=${`Opciones de ${label}`} title="Dispositivos de sonido" onClick=${onMore}>
      <${Icon} name="chevronRight" /></button>` : null}
  </div>`;
}

function NotificationItem({ n }) {
  const buttons = (n.actions || []).filter((a) => a.key !== 'default');
  return html`<div class="cc-notif">
    <span class="ico">${n.icon ? html`<img src=${n.icon} alt="" />` : html`<${Icon} name=${n.kind === 'error' ? 'xCircle' : n.kind === 'warn' ? 'alert' : 'bell'} />`}</span>
    <div style="min-width:0;flex:1">
      ${n.remote ? html`<div class="app">${n.app}</div>` : null}
      <div class="t">${n.title}</div>${n.body ? html`<div class="b">${n.body}</div>` : null}
      ${buttons.length ? html`<div class="toast-actions">${buttons.map((a) => html`<button class="btn small" key=${a.key}
        onClick=${() => invokeNotification(n, a.key)}>${a.label}</button>`)}</div>` : null}
    </div>
    <div class="cc-notif-side"><span class="time">${relative(n.time)}</span>
      <button class="btn small icon ghost" aria-label="Descartar" onClick=${() => closeNotification(n)}><${Icon} name="close" /></button></div>
  </div>`;
}

function SubView({ title, onBack, children }) {
  return html`<div class="cc-sub">
    <div class="cc-sub-head">
      <button class="btn small ghost" onClick=${onBack}><${Icon} name="chevronLeft" />Centro de control</button>
    </div>
    <div class="sr-only">${title}</div>
    ${children}
  </div>`;
}

export function ControlCenter() {
  const panel = useStore(uiStore, (s) => s.panel);
  const c = useStore(controlsStore);
  const s = useStore(settingsStore, (x) => ({ theme: x.theme, nightLight: x.nightLight, doNotDisturb: x.doNotDisturb, powerSaver: x.powerSaver }));
  const history = useStore(notifyStore, (x) => x.history);
  const session = useStore(uiStore, (x) => x.session);
  const now = useClock(false);
  const [view, setView] = useState('main');

  useEffect(() => { if (panel === 'control') refreshControls(); else setView('main'); }, [panel]);
  if (panel !== 'control') return null;

  const back = () => { setView('main'); refreshControls(); };
  if (view !== 'main') {
    const Panel = { wifi: NetworkPanel, bluetooth: BluetoothPanel, audio: AudioPanel }[view];
    return html`<aside class="cc glass" role="dialog" aria-label="Centro de control" onPointerDown=${(e) => e.stopPropagation()}>
      <${SubView} title=${view} onBack=${back}><${Panel} compact=${true} /><//>
    </aside>`;
  }

  const simulated = [c.wifi, c.bluetooth, c.volume].some((x) => x.simulated) || !c.brightness.available;
  const date = now.toLocaleDateString('es-ES', { weekday: 'long', day: 'numeric', month: 'long' });
  const btSub = !c.bluetooth.available ? 'No disponible' : !c.bluetooth.on ? 'Desactivado'
    : (c.bluetooth.connected && c.bluetooth.connected.length ? c.bluetooth.connected.join(', ') : 'Activado');

  return html`<aside class="cc glass" role="dialog" aria-label="Centro de control" onPointerDown=${(e) => e.stopPropagation()}>
    <div class="cc-head">
      <div><h2>Centro de control</h2><div class="sub">${date}</div></div>
      ${simulated ? html`<span class="sim-chip" title="Algunos servicios (red, sonido, Bluetooth o brillo) no existen en este equipo: se muestran simulados para probar la interfaz.">Algunos simulados</span>` : null}
    </div>
    <div class="cc-grid">
      <${Tile} on=${c.wifi.on} icon=${c.wifi.on ? 'wifi' : 'wifiOff'} title="Wi‑Fi"
        sub=${!c.wifi.available ? 'No disponible' : c.wifi.on ? (c.wifi.ssid || 'Sin conectar') : 'Desactivado'}
        onClick=${() => setControl('wifi', !c.wifi.on)} onMore=${c.wifi.available ? () => setView('wifi') : null} />
      <${Tile} on=${c.bluetooth.on} icon="bluetooth" title="Bluetooth" sub=${btSub}
        onClick=${() => setControl('bluetooth', !c.bluetooth.on)} onMore=${c.bluetooth.available ? () => setView('bluetooth') : null} />
      <${Tile} on=${s.doNotDisturb} icon="moon" title="No molestar" sub=${s.doNotDisturb ? 'Solo avisos críticos' : 'Desactivado'}
        onClick=${() => updateSettings({ doNotDisturb: !s.doNotDisturb })} />
      <${Tile} on=${s.nightLight} icon="sunset" title="Luz nocturna" sub=${s.nightLight ? 'Tonos cálidos' : 'Desactivada'}
        onClick=${() => updateSettings({ nightLight: !s.nightLight })} />
      <${Tile} on=${s.theme === 'dark'} icon="contrast" title="Tema oscuro" sub=${s.theme === 'dark' ? 'Activado' : 'Tema claro'}
        onClick=${() => updateSettings({ theme: s.theme === 'dark' ? 'light' : 'dark' })} />
      <${Tile} on=${s.powerSaver} icon="sparkle" title="Efectos ligeros" sub=${s.powerSaver ? 'Sin desenfoque' : 'Desactivado'}
        onClick=${() => updateSettings({ powerSaver: !s.powerSaver })} />
    </div>
    <div class="cc-section">
      <${Slider} icon=${c.volume.muted || c.volume.value === 0 ? 'volumeMute' : 'volume'} label="Volumen"
        value=${c.volume.value} onInput=${(v) => previewControl('volume', v)} onChange=${(v) => setControl('volume', v)}
        onMore=${c.volume.available ? () => setView('audio') : null} />
      <${Slider} icon="brightness" label=${`Brillo${c.brightness.available ? '' : ' (simulado)'}`} min=${5}
        value=${c.brightness.value} onInput=${(v) => previewControl('brightness', v)} onChange=${(v) => setControl('brightness', v)} />
    </div>
    <${MediaCard} />
    <${PowerSection} />
    <div class="cc-section">
      <div style="display:flex;align-items:center;justify-content:space-between;margin-bottom:4px">
        <strong style="font-size:12.5px">Notificaciones</strong>
        ${history.length ? html`<button class="btn small ghost" onClick=${clearHistory}>Borrar todo</button>` : null}
      </div>
      ${history.length ? history.slice(0, 5).map((n) => html`<${NotificationItem} key=${n.id} n=${n} />`)
        : html`<div style="color:var(--text-3);font-size:12px;padding:6px 0">Sin notificaciones</div>`}
    </div>
    <div class="cc-foot">
      <button class="btn" onClick=${() => { closePanels(); openApp('settings'); }}><${Icon} name="sliders" />Ajustes</button>
      <button class="btn icon" title="Bloquear pantalla (Super+L)" aria-label="Bloquear pantalla" onClick=${lockScreen}><${Icon} name="lock" /></button>
      <button class="btn icon" title="Atajos de teclado" aria-label="Atajos de teclado" onClick=${() => openPanel('shortcuts')}><${Icon} name="keyboard" /></button>
      <button class="btn icon" title=${session && session.session ? 'Apagar…' : 'Energía (solo en una sesión de Oscar OS)'}
        aria-label="Apagar" onClick=${() => requestPower('poweroff')}><${Icon} name="power" /></button>
    </div>
  </aside>`;
}
