// Arranque de Oscar Shell.
//  · Sin parámetros: escritorio completo en una página (fase 1, sesión cage).
//  · ?surface=topbar|dock|overlay|wallpaper: una superficie del compositor (fase 2, Hyprland).
//  · ?surface=preview: todas las superficies juntas en un navegador, con el compositor de oscard.
//  · ?app=ID: una app de Oscar como ventana propia del compositor.
import { html, render, useEffect } from './lib.js';
import { api, connectEvents, qs } from './core/api.js';
import { emitServerEvent } from './core/bus.js';
import { handleFileJob, loadFileJobs } from './core/filejobs.js';
import { loadSystemApps } from './core/apps.js';
import { handleServerClosed, handleServerNotification, loadServerNotifications, notify, notifyError } from './core/notify.js';
import { onDevicesChanged } from './core/devices.js';
import { applySettings, loadSettings, setSettingsErrorHandler, settingsStore } from './core/settings.js';
import { installShortcuts } from './core/shortcuts.js';
import { useStore } from './core/store.js';
import { bumpRevision, handleOpEvent, loadOps } from './core/storeOps.js';
import { APP, REMOTE, SURFACE } from './core/surface.js';
import { applyRemotePanel, uiStore } from './core/ui.js';
import { WindowLayer } from './wm/Windows.js';
import { applyRemoteState, clampWorkspaces, openApp } from './wm/wm.js';
import { CommandBar } from './shell/CommandBar.js';
import { ControlCenter } from './shell/ControlCenter.js';
import { refreshControls } from './shell/controls.js';
import { Dock } from './shell/Dock.js';
import { OscarMenu, PowerDialog } from './shell/OscarMenu.js';
import { ContextMenu, EmptyHint, NightLight, ShortcutsHelp, Splash, Toasts, Wallpaper } from './shell/Overlays.js';
import {
  AppWindow, CompositorBadge, DockSurface, OverlaySurface, TopBarSurface, WallpaperSurface,
} from './shell/Surfaces.js';
import { TopBar } from './shell/TopBar.js';
import { Switcher, switcherStep } from './shell/Switcher.js';
import { Osd, loadMedia, showOsd } from './shell/Media.js';
import { ClipboardPanel } from './shell/ClipboardPanel.js';
import { CalendarPanel } from './shell/Calendar.js';
import { BluetoothAgentDialog, handleAgentEvent } from './shell/BluetoothAgent.js';

const KIND = APP ? 'app' : (SURFACE || 'desktop');
document.documentElement.dataset.surface = KIND;
// Superficies que dibujan los avisos (en la fase 2, solo la superposición).
const SHOWS_TOASTS = ['desktop', 'preview', 'overlay'].includes(KIND);

function onScreenshot(d) {
  const folder = d.path.slice(0, d.path.lastIndexOf('/')) || '/';
  notify({
    title: d.simulated ? 'Captura simulada guardada' : 'Captura guardada',
    body: `${d.name}${d.clipboard ? ' · también copiada para pegarla' : ''}${d.simulated ? ' · en este equipo no hay grim: es una imagen de prueba' : ''}`,
    kind: 'ok', image: `/api/files/content${qs({ path: d.path })}`, timeout: 7000,
    actions: [{ label: 'Abrir', intent: { type: 'open-file', path: d.path } },
      { label: 'Ver en la carpeta', intent: { type: 'open-path', path: folder, select: d.name } }],
  });
}

function onDrivesChanged(data) {
  if (!SHOWS_TOASTS || !data) return;
  for (const d of data.added || []) {
    notify({
      title: d.kind === 'encrypted' ? 'Unidad cifrada conectada' : 'Unidad conectada',
      body: `${d.label}${d.size_label ? ` · ${d.size_label}` : ''}`, icon: null, timeout: 8000,
      actions: d.kind === 'encrypted' ? [] : [{ label: 'Abrir', intent: { type: 'open-drive', id: d.id } }],
    });
  }
  if (data.removed_safely) notify({ title: 'Ya puedes retirarla', body: `«${data.removed_safely}» se expulsó de forma segura.`, kind: 'ok' });
}

function Desktop() {
  const settings = useStore(settingsStore);
  const ready = useStore(uiStore, (s) => s.ready);
  useEffect(() => applySettings(settings), [settings]);
  useEffect(() => clampWorkspaces(settings.workspaces), [settings.workspaces]);
  return html`
    <${Wallpaper} />
    <${EmptyHint} />
    ${ready ? html`
      <${WindowLayer} />
      <${TopBar} />
      <${Dock} />
      ${SURFACE === 'preview' ? html`<${CompositorBadge} />` : null}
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
      <${Osd} />` : null}
    <${NightLight} />
    <${Splash} />`;
}

const SURFACES = { topbar: TopBarSurface, dock: DockSurface, overlay: OverlaySurface, wallpaper: WallpaperSurface };

function Surface() {
  const settings = useStore(settingsStore);
  const ready = useStore(uiStore, (s) => s.ready);
  useEffect(() => applySettings(settings), [settings]);
  if (!ready) return null;
  const Root = APP ? AppWindow : SURFACES[SURFACE];
  return Root ? html`<${Root} />` : html`<div class="app-error">Superficie desconocida: ${SURFACE}</div>`;
}

function onEvent(type, data) {
  if (type === 'store.op') handleOpEvent(data);
  else if (type === 'store.changed') bumpRevision();
  else if (type === 'settings.changed') settingsStore.set((s) => ({ ...s, ...data }));
  else if (type === 'notification') handleServerNotification(data);
  else if (type === 'notification.closed') handleServerClosed(data);
  else if (type === 'devices.changed') onDevicesChanged(data);
  else if (type === 'wm.state' && REMOTE) applyRemoteState(data);
  else if (type === 'shell.panel' && REMOTE) applyRemotePanel(data);
  else if (type === 'app.props' && APP && data && data.app === APP) {
    window.dispatchEvent(new CustomEvent('oscar:app-props', { detail: data.props || {} }));
  } else if (type === 'files.job') handleFileJob(data, SHOWS_TOASTS);
  else if (type === 'drives.changed') onDrivesChanged(data);
  else if (type === 'shell.toast' && SHOWS_TOASTS) notify(data);
  else if (type === 'shell.switcher' && SHOWS_TOASTS) switcherStep(data && data.dir === -1 ? -1 : 1);
  else if (type === 'screenshot.taken' && SHOWS_TOASTS) onScreenshot(data);
  else if (type === 'osd' && SHOWS_TOASTS) showOsd(data);
  else if (type === 'bluetooth.agent' && SHOWS_TOASTS) handleAgentEvent(data);
  else if (type === 'sysupdates.available' && SHOWS_TOASTS) {
    notify({ title: 'Actualizaciones del sistema', body: `Hay ${data.count} paquetes por actualizar.`, timeout: 9000,
      actions: [{ label: 'Ver', intent: { type: 'open-app', app: 'store', props: { view: 'system' } } }] });
  }
  else if (type === 'media.changed' && SHOWS_TOASTS) loadMedia();
  else if (type === 'screenshot.failed' && SHOWS_TOASTS) notify({ title: 'No se pudo hacer la captura', body: data.message, kind: 'error', timeout: 8000 });
  emitServerEvent(type, data);
}

async function loadRemote() {
  try {
    applyRemoteState(await api.get('/api/wm/state'));
    applyRemotePanel(await api.get('/api/shell/panel'));
  } catch (err) {
    notifyError(err, 'No hay conexión con el compositor');
  }
}

async function boot() {
  const full = KIND === 'desktop' || KIND === 'preview';
  render(html`<${full ? Desktop : Surface} />`, document.getElementById('root'));
  const started = performance.now();
  try {
    const session = await api.get('/api/session');
    uiStore.set({ session });
    await loadSettings();
    applySettings(settingsStore.get());
  } catch (err) {
    const msg = err.status === 401
      ? 'Sesión no autorizada. Abre Oscar OS con el enlace que muestra oscard al arrancar (incluye el token de acceso).'
      : `No se pudo conectar con oscard (${err.message}). ¿Está en marcha?`;
    uiStore.set({ bootError: msg });
    return;
  }
  setSettingsErrorHandler((err) => notifyError(err, 'No se pudieron guardar los ajustes'));
  // En Hyprland los atajos globales los captura el compositor; aquí solo hacen falta
  // donde la página tiene el teclado (superposición, ventanas de app y vista previa).
  if (!['topbar', 'dock', 'wallpaper'].includes(KIND)) installShortcuts();
  connectEvents(onEvent, (status) => {
    const prev = uiStore.get().connection;
    uiStore.set({ connection: status });
    if (status === 'online' && prev === 'offline') {
      loadOps();
      loadFileJobs();
      loadServerNotifications();
      bumpRevision();
      if (REMOTE) loadRemote();
    }
  });
  await Promise.all([loadSystemApps(), loadOps(), refreshControls(), loadServerNotifications(), loadFileJobs(),
    REMOTE ? loadRemote() : null]);
  const wait = full ? Math.max(0, 650 - (performance.now() - started)) : 0;
  setTimeout(() => {
    uiStore.set({ ready: true });
    const session = uiStore.get().session;
    // Primer inicio en una sesión de Oscar OS: asistente de bienvenida (una sola superficie lo abre).
    if (session.session && !settingsStore.get().firstRunDone && (KIND === 'desktop' || KIND === 'overlay')) openApp('welcome');
    if (session.dev && full) {
      notify({
        title: 'Bienvenida a Oscar OS',
        body: SURFACE === 'preview'
          ? 'Vista previa de la fase 2: las ventanas las gestiona el compositor (aquí, el simulado de oscard).'
          : 'Modo desarrollo: Archivos usa una carpeta de pruebas. Pulsa Super+Espacio (o Ctrl+Alt+Espacio si lo activas en Ajustes).',
        timeout: 7000,
      });
    }
    // Modos de reserva: Hyprland no arrancó (sesión clásica) o no hay aceleración 3D (se dibuja por software).
    if (full && (session.hyprland_failed || session.software_render)) {
      notify({
        title: session.software_render ? 'Oscar OS va sin aceleración 3D' : 'Sesión clásica de Oscar OS',
        body: (session.hyprland_failed ? 'El escritorio completo (Hyprland) no pudo arrancar, así que estás en la sesión clásica. ' : '')
          + (session.software_render
            ? 'La pantalla se dibuja sin la tarjeta gráfica y irá más lenta. En una máquina virtual, apágala, activa la aceleración 3D en su configuración de pantalla y vuelve a arrancarla.'
            : ''),
        timeout: 20000,
      });
    }
  }, wait);
  setInterval(refreshControls, 60000);
}

boot();
