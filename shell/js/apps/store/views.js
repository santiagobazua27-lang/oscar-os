// Vistas de la Tienda: Descubrir, Categoría, Búsqueda, Instaladas y Actividad.
import { cx, html, useEffect, useState } from '../../lib.js';
import { api, qs } from '../../core/api.js';
import { bytes, relative } from '../../core/format.js';
import { Icon } from '../../core/icons.js';
import { notifyError } from '../../core/notify.js';
import { useStore } from '../../core/store.js';
import { clearFinished, isActive, opsStore, startOp } from '../../core/storeOps.js';
import { AppCard, CATEGORY_ICONS, ConfirmUninstall, ErrorBox, OpProgress, StoreIcon, useApi, useOp, useRevision } from './common.js';

function Loading() {
  return html`<div class="empty-state"><div class="spinner" style="margin:0 auto"></div></div>`;
}

export function LoadError({ error, onRetry }) {
  return html`<div class="banner error" style="margin:0 0 14px"><${Icon} name="alert" />
    <span class="grow">${error.message}${error.detail ? html` <small>(${error.detail})</small>` : null}</span>
    ${onRetry ? html`<button class="btn small" onClick=${onRetry}>Reintentar</button>` : null}</div>`;
}

function Cards({ apps, ctx }) {
  return html`<div class="cards">${apps.map((a) => html`<${AppCard} key=${a.id} app=${a} source=${ctx.source} onOpen=${ctx.open} />`)}</div>`;
}

export function HomeView({ ctx }) {
  const rev = useRevision();
  const [retry, setRetry] = useState(0);
  const { data, error } = useApi(`/api/store/home${qs({ source: ctx.source })}`, [rev, retry]);
  const demo = ctx.source === 'demo';
  return html`
    <div class=${cx('hero', demo && 'demo')}>
      <img class="art" src="assets/icons/store.svg" alt="" />
      <div>
        <h2>${demo ? 'Catálogo de demostración' : 'Descubre apps para Oscar OS'}</h2>
        <p>${demo ? 'Apps ficticias para probar la tienda: búsqueda, fichas, progreso, errores y cancelación. Ninguna operación cambia tu sistema.'
          : 'Aplicaciones de Flathub que se instalan con Flatpak, aisladas del resto del sistema y con permisos visibles antes de instalar.'}</p>
      </div>
    </div>
    <div class="cat-chips">${(ctx.status.categories || []).map((c) => html`<button class="cat-chip" key=${c.id} onClick=${() => ctx.go({ view: 'category', category: c.id })}>
      <${Icon} name=${CATEGORY_ICONS[c.id]} />${c.label}</button>`)}</div>
    ${error ? html`<${LoadError} error=${error} onRetry=${() => setRetry(retry + 1)} />` : null}
    ${!data && !error ? html`<${Loading} />` : null}
    ${data ? data.sections.map((s) => html`<div key=${s.id}>
      <div class="section-title"><h3>${s.title}</h3></div>
      <${Cards} apps=${s.apps} ctx=${ctx} />
    </div>`) : null}`;
}

function Paged({ basePath, ctx, title, subtitle, emptyText, deps }) {
  const rev = useRevision();
  const [pages, setPages] = useState([]);
  const [page, setPage] = useState(1);
  const [meta, setMeta] = useState(null);
  const [error, setError] = useState(null);
  const [loading, setLoading] = useState(false);

  const url = (p) => `${basePath}${basePath.includes('?') ? '&' : '?'}page=${p}`;
  const load = async (p, replace) => {
    setLoading(true);
    try {
      const res = await api.get(url(p));
      setPages((prev) => (replace ? [res.apps] : [...prev.slice(0, p - 1), res.apps]));
      setMeta(res);
      setError(null);
    } catch (err) {
      setError(err);
    } finally {
      setLoading(false);
    }
  };
  // Tras instalar o desinstalar se recargan, en orden, las páginas ya vistas (estado «instalada»).
  const reloadAll = async (upTo) => {
    try {
      const all = [];
      for (let p = 1; p <= upTo; p++) all.push((await api.get(url(p))).apps);
      setPages(all);
    } catch (err) { setError(err); }
  };
  useEffect(() => { setPage(1); setPages([]); setMeta(null); load(1, true); }, [basePath, ...deps]);
  useEffect(() => { if (pages.length) reloadAll(page); }, [rev]);

  const apps = pages.flat();
  return html`
    <h2>${title}</h2>${subtitle ? html`<p class="sub">${subtitle}</p>` : null}
    ${error ? html`<${LoadError} error=${error} onRetry=${() => load(page, page === 1)} />` : null}
    ${!meta && !error ? html`<${Loading} />` : null}
    ${meta && !apps.length ? html`<div class="empty-state"><${Icon} name="search" /><h3>Sin resultados</h3><p>${emptyText}</p></div>` : null}
    <${Cards} apps=${apps} ctx=${ctx} />
    ${meta && page < meta.pages ? html`<div class="more"><button class="btn" disabled=${loading} onClick=${() => { const n = page + 1; setPage(n); load(n, false); }}>
      ${loading ? 'Cargando…' : 'Cargar más'}</button></div>` : null}`;
}

export function CategoryView({ ctx, category }) {
  const label = (ctx.status.categories.find((c) => c.id === category) || {}).label || category;
  return html`<${Paged} basePath=${`/api/store/category/${category}${qs({ source: ctx.source })}`} ctx=${ctx} title=${label}
    subtitle=${ctx.source === 'demo' ? 'Catálogo de demostración' : 'Las más instaladas de Flathub en esta categoría'}
    emptyText="No hay apps en esta categoría." deps=${[ctx.source]} />`;
}

export function SearchView({ ctx, query, category }) {
  if (!query) return html`<div class="empty-state"><${Icon} name="search" /><h3>Busca una app</h3><p>Escribe en el campo de búsqueda.</p></div>`;
  return html`<${Paged} basePath=${`/api/store/search${qs({ source: ctx.source, q: query, category })}`} ctx=${ctx}
    title=${`Resultados para «${query}»`} subtitle=${ctx.source === 'demo' ? 'En el catálogo de demostración' : 'En Flathub'}
    emptyText="Prueba con otras palabras o en otra categoría." deps=${[ctx.source]} />`;
}

function InstalledRow({ app, ctx, demo }) {
  const op = useOp(ctx.source, app.id);
  const [confirm, setConfirm] = useState(false);
  const [dismissed, setDismissed] = useState(null);
  const active = op && isActive(op);
  const failed = op && op.state === 'failed' && dismissed !== op.id ? op : null;
  const target = { id: app.id, name: app.name || app.id };
  const where = { user: 'usuario', system: 'sistema', demo: 'simulación' }[app.installation] || app.installation;
  return html`<div class="app-row">
    <${StoreIcon} app=${app} />
    <div class="body">
      <div class="name" onClick=${() => ctx.open({ id: app.id, name: app.name, icon: app.icon })}>${app.name || app.id}</div>
      <div class="meta">${[app.version && `Versión ${app.version}`, app.update && app.latest && `→ ${app.latest}`, `instalación: ${where}`, app.size && bytes(app.size)].filter(Boolean).join(' · ')}</div>
      ${failed ? html`<div style="margin-top:8px"><${ErrorBox} op=${failed} onRetry=${() => startOp(failed.action, target, ctx.source)} onDismiss=${() => setDismissed(failed.id)} /></div>` : null}
    </div>
    <div class="acts">
      ${active ? html`<${OpProgress} op=${op} compact=${true} />` : html`
        ${app.update ? html`<span class="chip warn">Actualización</span><button class="btn small primary" onClick=${() => startOp('update', target, ctx.source)}>Actualizar</button>` : html`<span class="chip ok">${demo ? 'Al día (simulación)' : 'Al día'}</span>`}
        <button class="btn small danger" onClick=${() => setConfirm(true)}>Desinstalar</button>`}
    </div>
    ${confirm ? html`<${ConfirmUninstall} app=${target} demo=${demo} onCancel=${() => setConfirm(false)} onConfirm=${() => { setConfirm(false); startOp('uninstall', target, ctx.source); }} />` : null}
  </div>`;
}

export function InstalledView({ ctx }) {
  const rev = useRevision();
  const [retry, setRetry] = useState(0);
  const { data, error, loading } = useApi(`/api/store/installed${qs({ source: ctx.source })}`, [rev, retry]);
  const [checking, setChecking] = useState(false);
  const [checked, setChecked] = useState(null);
  const demo = ctx.source === 'demo';
  const apps = (checked && checked.source === ctx.source ? checked.data : data) || { apps: [], available: true };
  const updates = apps.apps.filter((a) => a.update);

  const check = async () => {
    setChecking(true);
    try {
      const res = await api.post('/api/store/updates/check', { source: ctx.source });
      setChecked({ source: ctx.source, data: res });
    } catch (err) { notifyError(err, 'No se pudieron buscar actualizaciones'); } finally { setChecking(false); }
  };
  useEffect(() => { setChecked(null); }, [rev]);

  if (data && !data.available) {
    return html`<h2>Instaladas</h2><div class="empty-state"><${Icon} name="installed" /><h3>Flatpak no está disponible</h3>
      <p>En este sistema no hay apps de Flatpak que gestionar. Prueba el catálogo de demostración desde la barra lateral.</p></div>`;
  }
  return html`
    <div class="list-head">
      <h2>Instaladas${demo ? ' (simulación)' : ''}</h2>
      <button class="btn" disabled=${checking} onClick=${check}><${Icon} name="refresh" />${checking ? 'Buscando…' : 'Buscar actualizaciones'}</button>
      ${updates.length ? html`<button class="btn primary" onClick=${() => updates.forEach((a) => startOp('update', { id: a.id, name: a.name }, ctx.source))}>
        Actualizar todo (${updates.length})</button>` : null}
    </div>
    ${error ? html`<${LoadError} error=${error} onRetry=${() => setRetry(retry + 1)} />` : null}
    ${!data && loading ? html`<${Loading} />` : null}
    ${data && !apps.apps.length ? html`<div class="empty-state"><${Icon} name="installed" /><h3>No hay apps instaladas</h3><p>Las apps que instales desde la Tienda aparecerán aquí.</p></div>` : null}
    ${apps.apps.length ? html`<div class="rows">${apps.apps.map((a) => html`<${InstalledRow} key=${a.id} app=${a} ctx=${ctx} demo=${demo} />`)}</div>` : null}`;
}

const STATE = {
  queued: ['En cola', ''], running: ['En curso', 'accent'], cancelling: ['Cancelando', 'warn'],
  succeeded: ['Completada y verificada', 'ok'], failed: ['Error', 'danger'], cancelled: ['Cancelada', 'warn'],
};
const ACTION = { install: ['Instalar', 'download'], uninstall: ['Desinstalar', 'trash'], update: ['Actualizar', 'refresh'] };

export function ActivityView({ ctx }) {
  const ops = useStore(opsStore, (s) => Object.values(s.ops));
  const list = [...ops].sort((a, b) => b.created - a.created);
  const finished = list.some((o) => !isActive(o));
  return html`
    <div class="list-head"><h2>Actividad</h2>
      ${finished ? html`<button class="btn" onClick=${() => clearFinished().catch((e) => notifyError(e))}>Limpiar finalizadas</button>` : null}</div>
    ${!list.length ? html`<div class="empty-state"><${Icon} name="activity" /><h3>Sin operaciones</h3><p>Aquí verás el progreso de cada instalación, desinstalación o actualización.</p></div>`
      : html`<div class="rows">${list.map((op) => {
        const [label, kind] = STATE[op.state];
        return html`<div class="activity-row" key=${op.id}>
          <div class="top">
            <span class="ico"><${Icon} name=${ACTION[op.action][1]} /></span>
            <span class="title">${ACTION[op.action][0]} · <a style="cursor:pointer" onClick=${() => ctx.open({ id: op.app_id, name: op.name }, op.source)}>${op.name}</a></span>
            ${op.simulated ? html`<span class="chip demo">Simulación</span>` : null}
            <span class=${cx('chip', kind)}>${label}</span>
            <span class="when">${relative(op.finished || op.started || op.created)}</span>
          </div>
          ${isActive(op) ? html`<div style="margin:8px 0 0 42px"><${OpProgress} op=${op} /></div>`
            : html`<div class="phase">${op.phase}${op.warnings && op.warnings.length ? ` · ${op.warnings.join(' · ')}` : ''}</div>`}
          ${op.state === 'failed' ? html`<${ErrorBox} op=${op} onRetry=${() => startOp(op.action, { id: op.app_id, name: op.name }, op.source)} />` : null}
        </div>`;
      })}</div>`}`;
}
