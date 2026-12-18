// Piezas comunes de la Tienda: datos, iconos, insignias, progreso, errores y acciones.
import { cx, html, useEffect, useState } from '../../lib.js';
import { api } from '../../core/api.js';
import { bytes } from '../../core/format.js';
import { Icon } from '../../core/icons.js';
import { notifyError } from '../../core/notify.js';
import { useStore } from '../../core/store.js';
import { cancelOp, isActive, opsStore, startOp } from '../../core/storeOps.js';

export const CATEGORY_ICONS = {
  audiovideo: 'audiovideo', development: 'development', education: 'education', game: 'game', graphics: 'graphics',
  healthfitness: 'healthfitness', network: 'network', office: 'office', science: 'science', system: 'system', utility: 'utility',
};
const ACTION_LABEL = { install: 'Instalando', uninstall: 'Desinstalando', update: 'Actualizando' };

/** Carga una ruta de la API; conserva los datos anteriores mientras recarga. */
export function useApi(path, deps = []) {
  const [state, setState] = useState({ data: null, error: null, loading: true });
  useEffect(() => {
    if (!path) return undefined;
    let alive = true;
    setState((s) => ({ ...s, loading: true }));
    api.get(path)
      .then((data) => alive && setState({ data, error: null, loading: false }))
      .catch((error) => alive && setState((s) => ({ data: s.data, error, loading: false })));
    return () => { alive = false; };
  }, [path, ...deps]);
  return state;
}

export function useRevision() {
  return useStore(opsStore, (s) => s.revision);
}

export function StoreIcon({ app, class: cls = '' }) {
  const [failed, setFailed] = useState(false);
  if (app.icon && !failed) {
    return html`<img class=${cx('store-icon', cls)} src=${app.icon} alt="" loading="lazy" draggable=${false} onError=${() => setFailed(true)} />`;
  }
  return html`<span class=${cx('store-icon', 'app-letter', cls)} aria-hidden="true">${(app.name || '?').trim().charAt(0).toUpperCase()}</span>`;
}

/** Última operación de una app en un origen (activa o terminada). */
export function useOp(source, appId) {
  return useStore(opsStore, (s) => {
    let best = null;
    for (const op of Object.values(s.ops)) {
      if (op.source === source && op.app_id === appId && (!best || op.created > best.created)) best = op;
    }
    return best;
  });
}

export function StateBadges({ app, op }) {
  const out = [];
  if (op && isActive(op)) out.push(html`<span class="chip accent">${op.state === 'queued' ? 'En cola' : `${ACTION_LABEL[op.action]} ${op.indeterminate ? '' : `${Math.round(op.progress)} %`}`}</span>`);
  else if (app.installed && app.update) out.push(html`<span class="chip warn"><${Icon} name="refresh" />Actualización</span>`);
  else if (app.installed) out.push(html`<span class="chip ok"><${Icon} name="check" />${app.demo ? 'Instalada (simulación)' : 'Instalada'}</span>`);
  if (app.demo) out.push(html`<span class="chip demo">DEMO</span>`);
  if (app.verified) out.push(html`<span class="chip" title="Desarrollador verificado en Flathub"><${Icon} name="shieldCheck" />Verificada</span>`);
  return out;
}

export function AppCard({ app, source, onOpen }) {
  const op = useOp(source, app.id);
  const active = op && isActive(op);
  return html`<button class="app-card" onClick=${() => onOpen(app)} aria-label=${`${app.name}: ${app.summary}`}>
    <${StoreIcon} app=${app} />
    <div class="body">
      <div class="name">${app.name}</div>
      <div class="summary">${app.summary}</div>
      <div class="badges"><${StateBadges} app=${app} op=${op} /></div>
      ${active ? html`<div class=${cx('progress', 'mini-progress', op.indeterminate && 'indeterminate')}><i style=${`width:${op.progress}%`}></i></div>` : null}
    </div>
  </button>`;
}

export function OpProgress({ op, compact = false }) {
  const detail = op.detail || {};
  const meta = detail.total ? `${bytes(detail.bytes)} de ${bytes(detail.total)}`
    : detail.bytes ? `${bytes(detail.bytes)} descargados` : detail.status || '';
  return html`<div class="op-box" role="status" aria-live="polite">
    <div class="top">
      <span class="phase" title=${op.phase}>${op.state === 'queued' ? 'En cola…' : op.phase}</span>
      <span class="pct">${op.indeterminate || op.state === 'queued' ? '' : `${Math.round(op.progress)} %`}</span>
      <button class="btn small" disabled=${!op.cancellable || op.state === 'cancelling'} onClick=${() => cancelOp(op)}
        title=${op.cancellable ? 'Cancelar la operación' : 'Esta fase ya no se puede cancelar'}>
        ${op.state === 'cancelling' ? 'Cancelando…' : 'Cancelar'}</button>
    </div>
    <div class=${cx('progress', (op.indeterminate || op.state === 'queued') && 'indeterminate')}><i style=${`width:${op.progress}%`}></i></div>
    ${!compact && meta ? html`<div class="meta">${meta}${op.simulated ? ' · simulación' : ''}</div>` : null}
  </div>`;
}

export function ErrorBox({ op, onRetry, onDismiss }) {
  const err = op.error || {};
  const verb = { install: 'instalar', uninstall: 'desinstalar', update: 'actualizar' }[op.action];
  return html`<div class="error-box" role="alert">
    <div class="t"><${Icon} name="xCircle" />No se pudo ${verb}${op.simulated ? ' (simulación)' : ''}</div>
    <p>${err.message || 'Error desconocido'}</p>
    ${err.detail ? html`<details><summary>Detalles técnicos</summary><code>${err.detail}</code></details>` : null}
    <div class="acts">
      ${onRetry ? html`<button class="btn small" onClick=${onRetry}><${Icon} name="refresh" />Reintentar</button>` : null}
      ${onDismiss ? html`<button class="btn small ghost" onClick=${onDismiss}>Descartar</button>` : null}
    </div>
  </div>`;
}

export function ConfirmUninstall({ app, demo, onConfirm, onCancel }) {
  return html`<div class="dialog-scrim" onClick=${(e) => e.target === e.currentTarget && onCancel()}>
    <div class="dialog" role="alertdialog" aria-label=${`Desinstalar ${app.name}`}>
      <h3>¿Desinstalar ${app.name}?</h3>
      <p>${demo ? 'Es una app del catálogo de demostración: solo se simulará la desinstalación.'
        : 'Se eliminará la app. Tus datos en ~/.var/app se conservan. Los runtimes que ya no use ninguna app no se borran automáticamente.'}</p>
      <div class="row"><button class="btn" onClick=${onCancel}>Cancelar</button><button class="btn primary" onClick=${onConfirm}>Desinstalar</button></div>
    </div>
  </div>`;
}

/**
 * Botones de acción de una app. Solo se muestra «Instalada» cuando el backend
 * informa de que lo está (tras la verificación); mientras tanto se ve el progreso.
 */
export function ActionArea({ app, source, status, installed, update, archSupported = true, onChanged }) {
  const op = useOp(source, app.id);
  const [confirm, setConfirm] = useState(false);
  const [dismissed, setDismissed] = useState(null);
  const canInstall = status && status.can_install && status.can_install[source];
  const demo = source === 'demo';

  if (op && isActive(op)) return html`<${OpProgress} op=${op} />`;

  const failed = op && op.state === 'failed' && dismissed !== op.id ? op : null;
  const run = (action) => startOp(action, app, source).then(() => onChanged && onChanged());
  const launch = async () => {
    try { await api.post('/api/store/launch', { app_id: app.id, source }); } catch (err) { notifyError(err, `No se pudo abrir ${app.name}`); }
  };

  let buttons;
  let why = null;
  if (installed) {
    buttons = html`
      ${!demo ? html`<button class="btn" onClick=${launch}><${Icon} name="external" />Abrir</button>` : null}
      ${update ? html`<button class="btn primary" onClick=${() => run('update')}><${Icon} name="refresh" />Actualizar</button>` : null}
      <button class="btn danger" onClick=${() => setConfirm(true)}><${Icon} name="trash" />Desinstalar</button>`;
    if (demo) why = 'Instalada en la simulación: no existe en el sistema.';
  } else {
    const disabled = !canInstall || !archSupported;
    if (!canInstall) why = 'Flatpak no está disponible en este sistema: solo puedes explorar el catálogo.';
    else if (!archSupported) why = 'No disponible para la arquitectura de este equipo.';
    else if (demo) why = 'Simulación: no se instalará nada en tu equipo.';
    buttons = html`<button class="btn primary" disabled=${disabled} onClick=${() => run('install')}><${Icon} name="download" />Instalar</button>`;
  }
  return html`<div class="row-btns">${buttons}</div>
    ${why ? html`<div class="why">${why}</div>` : null}
    ${failed ? html`<${ErrorBox} op=${failed} onRetry=${() => run(failed.action)} onDismiss=${() => setDismissed(failed.id)} />` : null}
    ${confirm ? html`<${ConfirmUninstall} app=${app} demo=${demo} onCancel=${() => setConfirm(false)}
        onConfirm=${() => { setConfirm(false); run('uninstall'); }} />` : null}`;
}
