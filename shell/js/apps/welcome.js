// Bienvenida: asistente del primer inicio (teclado, Wi‑Fi, apariencia, apps y privacidad).
// Se abre solo la primera vez que se entra en una sesión de Oscar OS; luego, desde la barra de comandos.
import { cx, html, useEffect, useState } from '../lib.js';
import { api } from '../core/api.js';
import { Icon } from '../core/icons.js';
import { notifyError } from '../core/notify.js';
import { ACCENTS, WALLPAPERS, settingsStore, updateSettings } from '../core/settings.js';
import { useStore } from '../core/store.js';
import { loadStoreStatus, opsStore } from '../core/storeOps.js';
import { NetworkPanel } from '../shell/DevicePanels.js';
import { InputSection } from './settings/input.js';
import { Switch } from './settings/ui.js';
import { closeWindow, openApp } from '../wm/wm.js';
import { APP, IN_HOST, hostPost } from '../core/surface.js';

const STEPS = ['hola', 'teclado', 'red', 'aspecto', 'apps', 'privacidad', 'listo'];

function Step({ title, lead, children }) {
  return html`<div class="wl-step"><h2>${title}</h2>${lead ? html`<p class="lead">${lead}</p>` : null}${children}</div>`;
}

function Apps() {
  const status = useStore(opsStore, (x) => x.status);
  const [busy, setBusy] = useState(false);
  useEffect(() => { loadStoreStatus().catch(() => {}); }, []);
  const flatpak = status && status.flatpak;
  const hasFlathub = flatpak && flatpak.available && flatpak.installations.some((i) => i.flathub);
  const setup = async () => {
    setBusy(true);
    try { await api.post('/api/store/setup-flathub'); await loadStoreStatus(); } catch (err) { notifyError(err, 'No se pudo configurar Flathub'); } finally { setBusy(false); }
  };
  return html`<${Step} title="Tus apps" lead="Las apps se instalan desde Flathub, con permisos visibles y sin tocar el sistema.">
    <div class="wl-card">
      <${Icon} name="store" />
      <div class="grow">${!flatpak ? 'Comprobando Flatpak…' : !flatpak.available ? html`<strong>Flatpak no está instalado.</strong> Instálalo con el instalador de Oscar (o el gestor de tu distribución) para poder añadir apps.`
        : hasFlathub ? html`<strong>Flathub está listo.</strong> Abre la Tienda cuando quieras para buscar apps.` : html`<strong>Falta activar Flathub</strong> para tu usuario.`}</div>
      ${flatpak && flatpak.available && !hasFlathub ? html`<button class="btn primary" disabled=${busy} onClick=${setup}>Activar Flathub</button>` : null}
    </div>
    <button class="btn" onClick=${() => openApp('store')}><${Icon} name="sparkle" />Abrir la Tienda</button>
  <//>`;
}

export default function Welcome({ win, setTitle }) {
  const s = useStore(settingsStore);
  const [i, setI] = useState(0);
  const step = STEPS[i];
  useEffect(() => { setTitle('Bienvenida a Oscar OS'); }, []);
  const finish = () => {
    updateSettings({ firstRunDone: true });
    // Fase 2: la app es una ventana propia del compositor; fase 1: una ventana del gestor de Oscar.
    setTimeout(() => (APP ? (IN_HOST ? hostPost({ type: 'close' }) : window.close()) : closeWindow(win.id)), 300);
  };
  let body;
  if (step === 'hola') {
    body = html`<div class="wl-hello">
      <img src="assets/brand/oscar-mark-128.png" alt="" />
      <h1>Hola, te damos la bienvenida a Oscar OS</h1>
      <p class="lead">En unos pasos dejamos el equipo a tu gusto: teclado, Wi‑Fi, aspecto y privacidad. Puedes cambiarlo todo después en Ajustes.</p>
    </div>`;
  } else if (step === 'teclado') {
    body = html`<${Step} title="Teclado y ratón" lead="Elige el idioma de tu teclado. Si añades más de uno, podrás cambiar entre ellos."><${InputSection} s=${s} /><//>`;
  } else if (step === 'red') {
    body = html`<${Step} title="Conéctate a internet" lead="Elige tu red Wi‑Fi (si usas cable, puedes saltarte este paso)."><${NetworkPanel} compact=${true} /><//>`;
  } else if (step === 'aspecto') {
    body = html`<${Step} title="Elige el aspecto">
      <div class="seg wl-theme"><button class=${cx(s.theme === 'light' && 'on')} onClick=${() => updateSettings({ theme: 'light' })}><${Icon} name="sun" />Claro</button>
        <button class=${cx(s.theme === 'dark' && 'on')} onClick=${() => updateSettings({ theme: 'dark' })}><${Icon} name="moon" />Oscuro</button></div>
      <div class="wallpapers wl-walls">${WALLPAPERS.map((w) => html`<button key=${w.id} class=${cx('wp-option', s.wallpaper === w.id && 'on')}
          onClick=${() => updateSettings({ wallpaper: w.id, theme: w.theme })} aria-pressed=${s.wallpaper === w.id}>
        <div class="wp-thumb"><div class=${`wallpaper wp-${w.id}`}><div class="blob b1"></div><div class="blob b2"></div><div class="blob b3"></div><div class="blob b4"></div></div></div>
        <span class="cap">${w.label}</span></button>`)}</div>
      <div class="swatches wl-accents">${ACCENTS.map((a) => html`<button key=${a.id} class=${cx('swatch', s.accent === a.id && 'on')} style=${`--c:${a.color}`}
        title=${a.label} aria-label=${a.label} aria-pressed=${s.accent === a.id} onClick=${() => updateSettings({ accent: a.id })}></button>`)}</div>
    <//>`;
  } else if (step === 'apps') {
    body = html`<${Apps} />`;
  } else if (step === 'privacidad') {
    body = html`<${Step} title="Privacidad y avisos" lead="Tú decides qué guarda el equipo.">
      <div class="wl-rows">
        <label class="wl-row"><div class="grow"><strong>Historial del portapapeles</strong><div class="muted">Guarda lo que copias para volver a pegarlo con Super+V. Se borra al desactivarlo.</div></div>
          <${Switch} label="Historial del portapapeles" on=${s.clipboardHistory} onChange=${(v) => updateSettings({ clipboardHistory: v })} /></label>
        <label class="wl-row"><div class="grow"><strong>Avisar con batería baja</strong><div class="muted">Al 20 % y al 10 %.</div></div>
          <${Switch} label="Avisar con batería baja" on=${s.lowBatteryWarn} onChange=${(v) => updateSettings({ lowBatteryWarn: v })} /></label>
        <div class="wl-row"><div class="grow"><strong>Buscar actualizaciones del sistema</strong><div class="muted">Solo avisa; nunca instala nada sin preguntarte.</div></div>
          <select class="input select" value=${s.updatesCheck} aria-label="Frecuencia" onChange=${(e) => updateSettings({ updatesCheck: e.currentTarget.value })}>
            <option value="daily">A diario</option><option value="weekly">Cada semana</option><option value="never">Nunca</option></select></div>
      </div>
    <//>`;
  } else {
    body = html`<div class="wl-hello"><img src="assets/brand/oscar-mark-128.png" alt="" /><h1>¡Todo listo!</h1>
      <p class="lead">Unos atajos para empezar:</p>
      <div class="wl-keys">
        ${[['Super', 'Espacio', 'Buscar y abrir apps'], ['Alt', 'Tab', 'Cambiar de ventana'], ['Super', 'V', 'Portapapeles'],
           ['Imprimir', null, 'Captura de pantalla'], ['Super', 'A', 'Centro de control'], ['Super', 'L', 'Bloquear']].map(([a, b, t]) => html`
          <div class="wl-key"><span class="kbd"><kbd>${a}</kbd>${b ? html`<kbd>${b}</kbd>` : null}</span><span>${t}</span></div>`)}
      </div></div>`;
  }
  return html`<div class="welcome">
    <div class="wl-dots" aria-hidden="true">${STEPS.map((x, n) => html`<span key=${x} class=${cx(n === i && 'on', n < i && 'done')}></span>`)}</div>
    <div class="wl-body">${body}</div>
    <footer class="wl-foot">
      ${i > 0 ? html`<button class="btn" onClick=${() => setI(i - 1)}>Atrás</button>` : html`<button class="btn ghost" onClick=${finish}>Ahora no</button>`}
      <span class="grow"></span>
      ${i < STEPS.length - 1 ? html`<button class="btn primary" onClick=${() => setI(i + 1)}>${i === 0 ? 'Empezar' : 'Siguiente'}</button>`
        : html`<button class="btn primary" onClick=${finish}>Empezar a usar Oscar OS</button>`}
    </footer>
  </div>`;
}
