// Ajustes del sistema: apariencia, escritorio y dock, ventanas, teclado, tienda y sistema.
import { cx, html, useEffect, useState } from '../lib.js';
import { api } from '../core/api.js';
import { Icon } from '../core/icons.js';
import { notifyError } from '../core/notify.js';
import { ACCENTS, WALLPAPERS, settingsStore, updateSettings } from '../core/settings.js';
import { SHORTCUTS } from '../core/shortcuts.js';
import { useStore } from '../core/store.js';
import { loadStoreStatus, opsStore } from '../core/storeOps.js';
import { openPanel, uiStore } from '../core/ui.js';
import { lockScreen } from '../core/session.js';
import { AudioPanel, BluetoothPanel, NetworkPanel } from '../shell/DevicePanels.js';
import { LAYOUTS, LAYOUT_LABELS } from '../wm/layout.js';
import { openApp } from '../wm/wm.js';
import { DefaultsPage } from './settings/defaults.js';
import { DisplaysPage } from './settings/displays.js';
import { InputSection } from './settings/input.js';
import { PowerPage } from './settings/power.js';
import { VpnPage } from './settings/vpn.js';
import { PrivacyPage } from './settings/privacy.js';
import { Range, Row, Switch } from './settings/ui.js';

const SECTIONS = [
  { id: 'network', label: 'Wi‑Fi', icon: 'wifi' },
  { id: 'vpn', label: 'VPN', icon: 'vpn' },
  { id: 'bluetooth', label: 'Bluetooth', icon: 'bluetooth' },
  { id: 'sound', label: 'Sonido', icon: 'volume' },
  { id: 'displays', label: 'Pantallas', icon: 'monitor' },
  { id: 'notifications', label: 'Notificaciones', icon: 'bell' },
  { id: 'appearance', label: 'Apariencia', icon: 'contrast' },
  { id: 'desktop', label: 'Escritorio y dock', icon: 'desktop' },
  { id: 'windows', label: 'Ventanas y espacios', icon: 'tile' },
  { id: 'keyboard', label: 'Teclado y ratón', icon: 'keyboard' },
  { id: 'power', label: 'Batería y energía', icon: 'battery' },
  { id: 'lock', label: 'Bloqueo y reposo', icon: 'lock' },
  { id: 'privacy', label: 'Privacidad', icon: 'shield' },
  { id: 'defaults', label: 'Apps predeterminadas', icon: 'apps' },
  { id: 'store', label: 'Tienda', icon: 'sparkle' },
  { id: 'system', label: 'Sistema', icon: 'info' },
];


function Appearance({ s }) {
  return html`
    <h1>Apariencia</h1><p class="lead">La identidad de Oscar: vidrio translúcido, bordes suaves y color de acento.</p>
    <div class="group-title">Fondo de escritorio</div>
    <div class="group"><div class="wallpapers">
      ${WALLPAPERS.map((w) => html`<button class=${cx('wp-option', s.wallpaper === w.id && 'on')} onClick=${() => updateSettings({ wallpaper: w.id, theme: w.theme })}
          aria-pressed=${s.wallpaper === w.id}>
        <div class="wp-thumb"><div class=${`wallpaper wp-${w.id}`}><div class="blob b1"></div><div class="blob b2"></div><div class="blob b3"></div><div class="blob b4"></div></div></div>
        <span class="cap">${w.label}</span></button>`)}
    </div></div>
    <div class="group-title">Estilo</div>
    <div class="group">
      <${Row} title="Tema" desc="Claro u oscuro para paneles y ventanas">
        <div class="seg"><button class=${cx(s.theme === 'light' && 'on')} onClick=${() => updateSettings({ theme: 'light' })}>Claro</button>
          <button class=${cx(s.theme === 'dark' && 'on')} onClick=${() => updateSettings({ theme: 'dark' })}>Oscuro</button></div>
      <//>
      <${Row} title="Color de acento">
        <div class="swatches">${ACCENTS.map((a) => html`<button class=${cx('swatch', s.accent === a.id && 'on')} style=${`--c:${a.color}`}
          title=${a.label} aria-label=${a.label} aria-pressed=${s.accent === a.id} onClick=${() => updateSettings({ accent: a.id })}></button>`)}</div>
      <//>
      <${Row} title="Opacidad de los paneles" desc="Más baja = más translúcido">
        <${Range} label="Opacidad" value=${s.transparency} min=${0.35} max=${0.95} step=${0.01} format=${(v) => `${Math.round(v * 100)} %`}
          onChange=${(v) => updateSettings({ transparency: v })} />
      <//>
      <${Row} title="Desenfoque del vidrio">
        <${Range} label="Desenfoque" value=${s.blur} min=${0} max=${48} format=${(v) => `${v} px`} onChange=${(v) => updateSettings({ blur: v })} />
      <//>
      <${Row} title="Fondo animado" desc="Movimiento muy lento de las luces del fondo"><${Switch} label="Fondo animado" on=${s.animatedWallpaper} onChange=${(v) => updateSettings({ animatedWallpaper: v })} /><//>
      <${Row} title="Reducir movimiento" desc="Desactiva animaciones y transiciones"><${Switch} label="Reducir movimiento" on=${s.reduceMotion} onChange=${(v) => updateSettings({ reduceMotion: v })} /><//>
      <${Row} title="Modo ahorro" desc="Quita el desenfoque y la animación para ahorrar GPU y batería"><${Switch} label="Modo ahorro" on=${s.powerSaver} onChange=${(v) => updateSettings({ powerSaver: v })} /><//>
    </div>`;
}

function Desktop({ s }) {
  return html`
    <h1>Escritorio y dock</h1><p class="lead">Barra superior, dock centrado y reloj.</p>
    <div class="group">
      <${Row} title="Tamaño de los iconos del dock"><${Range} label="Tamaño del dock" value=${s.dockSize} min=${40} max=${72} format=${(v) => `${v} px`} onChange=${(v) => updateSettings({ dockSize: v })} /><//>
      <${Row} title="Ampliación al pasar el ratón"><${Switch} label="Ampliación" on=${s.dockMagnify} onChange=${(v) => updateSettings({ dockMagnify: v })} /><//>
      <${Row} title="Ocultar el dock automáticamente" desc="Se muestra al acercar el puntero al borde inferior; las ventanas ganan espacio"><${Switch} label="Ocultar dock" on=${s.dockAutohide} onChange=${(v) => updateSettings({ dockAutohide: v })} /><//>
      <${Row} title="Apps fijadas" desc="Usa el menú contextual del dock para fijar o quitar apps"><span class="chip">${s.dockPinned.length} fijadas</span><//>
    </div>
    <div class="group">
      <${Row} title="Reloj de 24 horas"><${Switch} label="Reloj de 24 horas" on=${s.clock24h} onChange=${(v) => updateSettings({ clock24h: v })} /><//>
      <${Row} title="Mostrar segundos"><${Switch} label="Mostrar segundos" on=${s.showSeconds} onChange=${(v) => updateSettings({ showSeconds: v })} /><//>
    </div>`;
}

function Windows({ s }) {
  return html`
    <h1>Ventanas y espacios</h1><p class="lead">Las ventanas se colocan en mosaico automáticamente en cada espacio de trabajo.</p>
    <div class="group">
      <${Row} title="Espacios de trabajo" desc="Si reduces el número, las ventanas sobrantes pasan al último espacio">
        <div class="stepper"><button class="btn small icon" aria-label="Menos espacios" disabled=${s.workspaces <= 1} onClick=${() => updateSettings({ workspaces: s.workspaces - 1 })}><${Icon} name="minus" /></button>
          <span>${s.workspaces}</span>
          <button class="btn small icon" aria-label="Más espacios" disabled=${s.workspaces >= 9} onClick=${() => updateSettings({ workspaces: s.workspaces + 1 })}><${Icon} name="plus" /></button></div>
      <//>
      <${Row} title="Distribución predeterminada" desc="Super+D cambia la distribución del espacio actual">
        <div class="seg">${LAYOUTS.map((l) => html`<button class=${cx(s.defaultLayout === l && 'on')} onClick=${() => updateSettings({ defaultLayout: l })}>${LAYOUT_LABELS[l]}</button>`)}</div>
      <//>
      <${Row} title="Separación entre ventanas"><${Range} label="Separación" value=${s.gaps} min=${0} max=${24} format=${(v) => `${v} px`} onChange=${(v) => updateSettings({ gaps: v })} /><//>
    </div>`;
}

function Keyboard({ s }) {
  const mod = s.modKey === 'ctrlalt' ? 'Ctrl+Alt' : 'Super';
  return html`
    <h1>Teclado y ratón</h1><p class="lead">Idiomas del teclado, ratón, panel táctil y atajos.</p>
    <${InputSection} s=${s} />
    <div class="group-title">Atajos</div>
    <div class="group">
      <${Row} title="Tecla Oscar" desc="Ctrl+Alt es útil si pruebas Oscar en un navegador y tu sistema anfitrión captura la tecla Super">
        <div class="seg"><button class=${cx(s.modKey === 'super' && 'on')} onClick=${() => updateSettings({ modKey: 'super' })}>Super</button>
          <button class=${cx(s.modKey === 'ctrlalt' && 'on')} onClick=${() => updateSettings({ modKey: 'ctrlalt' })}>Ctrl+Alt</button></div>
      <//>
    </div>
    <div class="group"><table class="kbd-table"><tbody>
      ${SHORTCUTS.map((sc) => html`<tr key=${sc.label}><td>${sc.label}</td><td><span class="kbd">
        ${[...(sc.noMod ? [] : mod.split('+')), ...sc.keys].map((k) => (k === '/' ? html` / ` : html`<kbd>${k}</kbd>`))}</span></td></tr>`)}
    </tbody></table></div>
    <button class="btn" onClick=${() => openPanel('shortcuts')}><${Icon} name="keyboard" />Ver la chuleta de atajos</button>`;
}

function Store({ s }) {
  const status = useStore(opsStore, (x) => x.status);
  const [busy, setBusy] = useState(false);
  useEffect(() => { loadStoreStatus().catch(() => {}); }, []);
  const flatpak = status && status.flatpak;
  const setup = async () => {
    setBusy(true);
    try { await api.post('/api/store/setup-flathub'); await loadStoreStatus(); } catch (err) { notifyError(err, 'No se pudo configurar Flathub'); } finally { setBusy(false); }
  };
  const modeText = { flatpak: 'Flatpak real (libflatpak) con el catálogo de Flathub', browse: 'Solo explorar Flathub: Flatpak no está disponible', demo: 'Catálogo de demostración (simulado)' };
  return html`
    <h1>Tienda</h1><p class="lead">Las apps se instalan con Flatpak desde Flathub usando la API documentada de libflatpak.</p>
    <div class="group">
      <${Row} title="Modo de la tienda" desc=${status ? modeText[status.mode] : 'Cargando…'}>
        ${status ? html`<span class=${cx('chip', status.mode === 'flatpak' ? 'ok' : 'warn')}>${status.mode === 'flatpak' ? 'Real' : status.mode === 'demo' ? 'Demo' : 'Solo explorar'}</span>` : null}
      <//>
      ${flatpak && flatpak.available ? html`
        <${Row} title="Flatpak" desc=${`Versión ${flatpak.version || 'desconocida'} · arquitectura ${flatpak.arch}`}><span class="chip ok">Disponible</span><//>
        ${flatpak.installations.map((i) => html`<${Row} title=${`Instalación: ${i.name}`} desc=${i.path || ''}>
          <span class=${cx('chip', i.flathub ? 'ok' : 'warn')}>${i.flathub ? 'Flathub configurado' : 'Sin Flathub'}</span><//>`)}
        <${Row} title="Instalar apps para" desc="«Este usuario» no necesita contraseña de administrador">
          <div class="seg"><button class=${cx(s.storeScope === 'user' && 'on')} onClick=${() => updateSettings({ storeScope: 'user' })}>Este usuario</button>
            <button class=${cx(s.storeScope === 'system' && 'on')} onClick=${() => updateSettings({ storeScope: 'system' })}>Todo el sistema</button></div>
        <//>
        ${!flatpak.installations.some((i) => i.kind === 'user' && i.flathub) ? html`<${Row} title="Configurar Flathub para tu usuario"
            desc="Añade el remoto oficial https://dl.flathub.org/repo/flathub.flatpakrepo a la instalación de usuario">
          <button class="btn primary" disabled=${busy} onClick=${setup}>Configurar Flathub</button><//>` : null}`
      : flatpak ? html`<${Row} title="Flatpak" desc=${flatpak.reason}><span class="chip warn">No disponible</span><//>` : null}
    </div>
    <button class="btn" onClick=${() => openApp('store')}><${Icon} name="sparkle" />Abrir la Tienda</button>`;
}

function System() {
  const [info, setInfo] = useState(null);
  useEffect(() => { api.get('/api/system/info').then(setInfo).catch(() => {}); }, []);
  return html`
    <h1>Sistema</h1><p class="lead">Información del equipo y de Oscar OS.</p>
    <div class="group"><div class="info-grid">
      ${info ? [
        ['Oscar OS', `${info.oscar.version} «${info.oscar.codename}»`], ['Sistema base', info.os], ['Núcleo', info.kernel], ['Arquitectura', info.arch],
        ['Equipo', info.hostname], ['Procesador', info.cpu || '—'], ['Sesión', info.desktop_session ? 'Oscar OS (Wayland)' : (info.session || 'navegador / desarrollo')],
        ['Flatpak', info.flatpak || 'no disponible'], ['Python', info.python],
      ].map(([k, v]) => html`<div>${k}</div><div>${v}</div>`) : html`<div>Cargando…</div><div></div>`}
    </div></div>
    <div class="group-title">Actualizaciones</div>
    <div class="group">
      <${Row} title="Buscar actualizaciones del sistema" desc="Solo avisa; instalar siempre lo decides tú (Tienda → Sistema)">
        <select class="input select" value=${settingsStore.get().updatesCheck} aria-label="Frecuencia"
          onChange=${(e) => updateSettings({ updatesCheck: e.currentTarget.value })}>
          <option value="daily">A diario</option><option value="weekly">Cada semana</option><option value="never">Nunca</option></select><//>
    </div>
    <div class="row-inline">
      <button class="btn" onClick=${() => openApp('store', { view: 'system' })}><${Icon} name="update" />Actualizar el sistema</button>
      <button class="btn" onClick=${() => openApp('welcome')}><${Icon} name="hand" />Asistente de bienvenida</button>
      <button class="btn" onClick=${() => openApp('about')}><${Icon} name="info" />Acerca de Oscar OS</button>
    </div>`;
}


function NetworkPage() {
  return html`<h1>Wi‑Fi</h1><p class="lead">Elige una red y escribe su contraseña. NetworkManager la guarda para la próxima vez.</p>
    <${NetworkPanel} />`;
}

function BluetoothPage() {
  return html`<h1>Bluetooth</h1><p class="lead">Empareja auriculares, altavoces, ratones y otros dispositivos.</p>
    <${BluetoothPanel} />`;
}

function SoundPage() {
  return html`<h1>Sonido</h1><p class="lead">Elige por dónde suena y qué micrófono se usa, y ajusta el volumen de cada app.</p>
    <${AudioPanel} />`;
}

function NotificationsPage({ s }) {
  const session = useStore(uiStore, (x) => x.session) || {};
  const server = session.notifications || { status: 'inactive' };
  const [sent, setSent] = useState(null);
  const status = {
    active: ['ok', 'Activo', 'Las apps envían sus avisos a Oscar (servicio org.freedesktop.Notifications).'],
    starting: ['warn', 'Arrancando', 'El servicio de avisos se está iniciando.'],
    conflict: ['danger', 'En conflicto', server.error],
    error: ['danger', 'Error', server.error],
    inactive: ['warn', 'Inactivo', 'Fuera de una sesión de Oscar OS las apps envían sus avisos al escritorio en el que estés.'],
  }[server.status] || ['warn', server.status, ''];
  const test = async (kind) => {
    try { await api.post('/api/notifications/test', { kind }); setSent(kind); } catch (err) { notifyError(err, 'No se pudo enviar el aviso de prueba'); }
  };
  return html`
    <h1>Notificaciones</h1><p class="lead">Avisos de Oscar y de tus apps: emergentes y en el centro de control.</p>
    <div class="group">
      <${Row} title="Avisos de las apps" desc=${status[2]}><span class=${cx('chip', status[0])}>${status[1]}</span><//>
      <${Row} title="No molestar" desc="Silencia los avisos emergentes, salvo los críticos (por ejemplo, batería baja)">
        <${Switch} label="No molestar" on=${s.doNotDisturb} onChange=${(v) => updateSettings({ doNotDisturb: v })} /><//>
    </div>
    ${session.dev ? html`<div class="group-title">Probar (modo desarrollo)</div>
      <div class="group"><${Row} title="Simular el aviso de una app" desc="Como si una app lo enviara por D-Bus (equivale a notify-send en Linux)">
        <div class="seg"><button onClick=${() => test('mail')}>Correo</button><button onClick=${() => test('download')}>Descarga</button>
          <button onClick=${() => test('battery')}>Batería (crítico)</button></div><//></div>
      ${sent ? html`<p class="lead">Aviso «${sent}» enviado.</p>` : null}` : null}`;
}

function LockPage({ s }) {
  const session = useStore(uiStore, (x) => x.session) || {};
  const lock = session.lock || { available: false };
  const idle = session.idle || { available: false };
  const minutes = (value, options) => html`<select class="input select" value=${value} onChange=${(e) => options.set(Number(e.currentTarget.value))}
      aria-label=${options.label}>${options.values.map((v) => html`<option value=${v}>${v === 0 ? 'Nunca' : `${v} min`}</option>`)}</select>`;
  return html`
    <h1>Bloqueo y reposo</h1><p class="lead">La pantalla de bloqueo pide tu contraseña de usuario; la comprueba el sistema, no Oscar.</p>
    ${!lock.available || !idle.available ? html`<div class="banner warn" style="margin:0 0 14px"><${Icon} name="info" />
      <span class="grow">${lock.reason || idle.reason}</span></div>` : null}
    <div class="group">
      <${Row} title="Bloquear ahora" desc="También con Super+L"><button class="btn" onClick=${lockScreen}><${Icon} name="lock" />Bloquear</button><//>
      <${Row} title="Bloquear la pantalla tras" desc="Minutos sin usar el equipo (la pantalla se atenúa 30 s antes)">
        ${minutes(s.lockAfter, { label: 'Bloquear tras', values: [0, 1, 2, 5, 10, 15, 30, 60], set: (v) => updateSettings({ lockAfter: v }) })}<//>
      <${Row} title="Suspender tras" desc="Minutos sin usar el equipo hasta suspenderlo">
        ${minutes(s.suspendAfter, { label: 'Suspender tras', values: [0, 10, 15, 20, 30, 60, 120], set: (v) => updateSettings({ suspendAfter: v }) })}<//>
      <${Row} title="Bloquear antes de suspender" desc="Al cerrar la tapa o suspender, al volver pedirá la contraseña">
        <${Switch} label="Bloquear antes de suspender" on=${s.lockOnSuspend} onChange=${(v) => updateSettings({ lockOnSuspend: v })} /><//>
    </div>`;
}

export default function Settings({ win, setTitle }) {
  const s = useStore(settingsStore);
  const [section, setSection] = useState((win.props && win.props.section) || 'appearance');
  useEffect(() => { if (win.props && win.props.section) setSection(win.props.section); }, [win.props && win.props._rev]);
  useEffect(() => { setTitle(`Ajustes — ${SECTIONS.find((x) => x.id === section).label}`); }, [section]);
  const Page = { network: NetworkPage, bluetooth: BluetoothPage, sound: SoundPage, notifications: NotificationsPage,
    appearance: Appearance, desktop: Desktop, windows: Windows, keyboard: Keyboard, lock: LockPage, defaults: DefaultsPage,
    displays: DisplaysPage, power: PowerPage, vpn: VpnPage, privacy: PrivacyPage,
    store: Store, system: System }[section];
  return html`<div class="app-split">
    <aside class="app-side" aria-label="Secciones">
      <div class="side-title">Ajustes</div>
      ${SECTIONS.map((x) => html`<button class=${cx('side-item', section === x.id && 'active')} onClick=${() => setSection(x.id)}>
        <${Icon} name=${x.icon} />${x.label}</button>`)}
    </aside>
    <section class="app-main"><div class="settings-page"><${Page} s=${s} go=${setSection} /></div></section>
  </div>`;
}
