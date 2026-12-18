// Capas del escritorio: fondo, pista de espacio vacío, avisos, menú contextual,
// ayuda de atajos, luz nocturna y pantalla de arranque.
import { cx, html } from '../lib.js';
import { Icon } from '../core/icons.js';
import { runIntent } from '../core/intents.js';
import { closeNotification, dismissToast, invokeNotification, notifyStore } from '../core/notify.js';
import { settingsStore } from '../core/settings.js';
import { SHORTCUTS, modLabel } from '../core/shortcuts.js';
import { useStore } from '../core/store.js';
import { closePanels, uiStore } from '../core/ui.js';
import { LAYOUT_LABELS } from '../wm/layout.js';
import { layoutOf, wmStore } from '../wm/wm.js';

export function Wallpaper() {
  const s = useStore(settingsStore, (x) => ({ wallpaper: x.wallpaper, animated: x.animatedWallpaper && !x.reduceMotion && !x.powerSaver }));
  return html`<div class=${cx('wallpaper', `wp-${s.wallpaper}`, s.animated && 'animated')} aria-hidden="true">
    <div class="blob b1"></div><div class="blob b2"></div><div class="blob b3"></div><div class="blob b4"></div>
  </div>`;
}

export function EmptyHint() {
  const st = useStore(wmStore, (s) => ({ active: s.active, empty: !s.windows.some((w) => w.ws === s.active && !w.closing && !w.minimized) }));
  const ready = useStore(uiStore, (s) => s.ready);
  useStore(settingsStore, (s) => s.modKey);
  if (!st.empty || !ready) return null;
  const mod = modLabel();
  return html`<div class="empty-hint" key=${st.active}>
    <img src="assets/brand/oscar-mark-128.png" alt="" />
    <h2>Espacio ${st.active}</h2>
    <p>Pulsa <span class="kbd"><kbd>${mod}</kbd><kbd>Espacio</kbd></span> para buscar y abrir apps</p>
    <p style="opacity:.75">Distribución: ${LAYOUT_LABELS[layoutOf(st.active)]} · <span class="kbd"><kbd>${mod}</kbd><kbd>F1</kbd></span> atajos</p>
  </div>`;
}

export function Toasts() {
  const toasts = useStore(notifyStore, (s) => s.toasts);
  const icons = { ok: 'checkCircle', error: 'xCircle', warn: 'alert', info: 'bell' };
  return html`<div class="toasts" aria-live="polite">
    ${toasts.map((t) => {
      const main = (t.actions || []).find((a) => a.key === 'default');
      const buttons = (t.actions || []).filter((a) => a.key !== 'default');
      return html`<div key=${t.id} class=${cx('toast', 'glass', t.kind, t.leaving && 'leaving', main && 'clickable')}
          role=${t.kind === 'error' || t.urgency === 2 ? 'alert' : 'status'}
          onClick=${(e) => { if (main && !e.target.closest('button')) invokeNotification(t, 'default'); }}>
        <span class="ico">${t.icon ? html`<img src=${t.icon} alt="" />` : html`<${Icon} name=${icons[t.kind] || 'bell'} />`}</span>
        <div style="min-width:0;flex:1">
          ${t.remote ? html`<div class="app">${t.app}</div>` : null}
          <div class="t">${t.title}</div>${t.body ? html`<div class="b">${t.body}</div>` : null}
          ${t.image ? html`<img class="toast-image" src=${t.image} alt="" />` : null}
          ${buttons.length ? html`<div class="toast-actions">${buttons.map((a) => html`<button class="btn small" key=${a.key}
            onClick=${() => invokeNotification(t, a.key)}>${a.label}</button>`)}</div>` : null}
          ${t.local && t.local.length ? html`<div class="toast-actions">${t.local.map((a, i) => html`<button class="btn small" key=${i}
            onClick=${() => { dismissToast(t.id); if (a.run) a.run(); else runIntent(a.intent); }}>${a.label}</button>`)}</div>` : null}
        </div>
        <button class="btn small ghost icon x" aria-label="Cerrar aviso"
          onClick=${() => (t.remote ? closeNotification(t) : dismissToast(t.id))}><${Icon} name="close" /></button>
      </div>`;
    })}
  </div>`;
}

export function ContextMenu() {
  const menu = useStore(uiStore, (s) => s.contextMenu);
  if (!menu) return null;
  const vw = window.innerWidth;
  const vh = window.innerHeight;
  const height = menu.items.length * 34 + 12;
  const left = Math.max(8, Math.min(menu.x, vw - 220));
  const top = menu.y + height > vh - 10 ? Math.max(44, menu.y - height) : menu.y;
  return html`<div class="ctx-menu glass" role="menu" style=${`left:${left}px;top:${top}px`}
      onPointerDown=${(e) => e.stopPropagation()}>
    ${menu.items.map((it) => html`<button class=${cx('menu-item', it.danger && 'danger')} role="menuitem" disabled=${it.disabled}
        onClick=${() => { closePanels(); it.action(); }}>
      ${it.icon ? html`<${Icon} name=${it.icon} />` : null}${it.label}</button>`)}
  </div>`;
}

export function ShortcutsHelp() {
  const panel = useStore(uiStore, (s) => s.panel);
  const modKey = useStore(settingsStore, (s) => s.modKey);
  if (panel !== 'shortcuts') return null;
  const mod = modKey === 'ctrlalt' ? ['Ctrl', 'Alt'] : ['Super'];
  const groups = [...new Set(SHORTCUTS.map((s) => s.group))];
  return html`
    <div class="scrim" onPointerDown=${closePanels}></div>
    <div class="shortcuts glass" role="dialog" aria-label="Atajos de teclado">
      <h2>Atajos de teclado</h2>
      <p class="lead">La tecla Oscar es <strong>${mod.join('+')}</strong>. Puedes cambiarla en Ajustes → Teclado (por ejemplo, si el sistema anfitrión captura Super).</p>
      <div class="cols">
        ${groups.map((g) => html`
          <h3 key=${`h-${g}`}>${g}</h3>
          ${SHORTCUTS.filter((s) => s.group === g).map((s) => html`<div class="shortcut-row" key=${s.label}>
            <span>${s.label}</span>
            <span class="kbd">${[...(s.noMod ? [] : mod), ...s.keys].map((k) => (k === '/' ? html`<span style="color:var(--text-3)">/</span>` : html`<kbd>${k}</kbd>`))}</span>
          </div>`)}`)}
      </div>
    </div>`;
}

export function NightLight() {
  const on = useStore(settingsStore, (s) => s.nightLight);
  // Con hyprsunset (sesión Hyprland) el filtro lo pone el compositor en toda la pantalla.
  const backend = useStore(uiStore, (x) => (x.session && x.session.nightlight ? x.session.nightlight.backend : 'overlay'));
  return on && backend !== 'hyprsunset' ? html`<div class="night-light" aria-hidden="true"></div>` : null;
}

export function Splash() {
  const s = useStore(uiStore, (x) => ({ ready: x.ready, error: x.bootError }));
  return html`<div class=${cx('splash', s.ready && !s.error && 'done')} aria-hidden=${s.ready ? 'true' : 'false'}>
    <div class="mark">
      <img class="banner" src="assets/brand/oscar-os-logo.jpg" alt="Oscar OS" />
      <div class="msg">${s.error || ''}</div>
    </div>
  </div>`;
}
