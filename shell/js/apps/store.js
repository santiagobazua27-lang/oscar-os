// Tienda de Oscar: explora Flathub e instala, desinstala y actualiza con Flatpak.
// Si Flatpak no está disponible, permite explorar Flathub y probar un catálogo de
// demostración claramente marcado, donde todas las operaciones son simuladas.
import { cx, html, useEffect, useRef, useState } from '../lib.js';
import { api } from '../core/api.js';
import { Icon } from '../core/icons.js';
import { notifyError } from '../core/notify.js';
import { useStore } from '../core/store.js';
import { isActive, loadStoreStatus, opsStore } from '../core/storeOps.js';
import { CATEGORY_ICONS, useApi, useRevision } from './store/common.js';
import { DetailView } from './store/detail.js';
import { ActivityView, CategoryView, HomeView, InstalledView, SearchView } from './store/views.js';
import { SystemUpdatesView } from './store/system.js';

const SOURCE_LABEL = { flathub: 'Flathub', demo: 'Demo' };

function ModeBanner({ status, source, setSource, onSetup, busy }) {
  if (source === 'demo') {
    return html`<div class="banner warn" role="note"><${Icon} name="info" />
      <span class="grow"><strong>Catálogo de demostración.</strong> Apps ficticias y operaciones simuladas: nada se instala ni se desinstala en tu equipo.</span></div>`;
  }
  if (status.mode === 'browse') {
    return html`<div class="banner warn" role="note"><${Icon} name="alert" />
      <span class="grow"><strong>Modo explorar.</strong> Flatpak no está disponible en este sistema: ves el catálogo real de Flathub, pero no se puede instalar.</span>
      ${status.sources.includes('demo') ? html`<button class="btn small" onClick=${() => setSource('demo')}>Probar la demo</button>` : null}</div>`;
  }
  const flatpak = status.flatpak || {};
  const scope = flatpak.scope || 'user';
  const target = (flatpak.installations || []).find((i) => i.kind === scope && i.flathub);
  if (status.mode === 'flatpak' && !target) {
    return html`<div class="banner warn" role="note"><${Icon} name="alert" />
      <span class="grow">Flathub no está configurado para ${scope === 'user' ? 'tu usuario' : 'el sistema'}. Hace falta para instalar.</span>
      ${scope === 'user' ? html`<button class="btn small primary" disabled=${busy} onClick=${onSetup}>Configurar Flathub</button>` : null}</div>`;
  }
  return null;
}

export default function Store({ win, setTitle }) {
  const status = useStore(opsStore, (s) => s.status);
  const activeOps = useStore(opsStore, (s) => Object.values(s.ops).filter(isActive).length);
  const rev = useRevision();
  const props = win.props || {};
  const [source, setSourceState] = useState(null);
  const [nav, setNav] = useState([{ view: props.view || (props.query ? 'search' : 'home'), query: props.query }]);
  const [search, setSearch] = useState(props.query || '');
  const [busy, setBusy] = useState(false);
  const bodyRef = useRef();
  const current = nav[nav.length - 1];

  useEffect(() => { loadStoreStatus().catch((err) => notifyError(err, 'La tienda no está disponible')); }, []);
  useEffect(() => { if (status && !source) setSourceState(status.default_source); }, [status]);
  useEffect(() => {
    if (!props._rev) return;
    if (props.query) setSearch(props.query);
    setNav([{ view: props.view || 'home', query: props.query }]);
  }, [props._rev]);
  useEffect(() => { if (bodyRef.current) bodyRef.current.scrollTop = 0; }, [nav]);
  useEffect(() => {
    const titles = { home: 'Descubrir', category: 'Categorías', search: 'Búsqueda', installed: 'Instaladas', activity: 'Actividad', system: 'Actualizar sistema' };
    if (current.view !== 'app') setTitle(`Tienda — ${titles[current.view]}`);
  }, [current]);

  const installed = useApi(source ? `/api/store/installed?source=${source}` : null, [rev, source]);
  const updatesCount = installed.data ? installed.data.apps.filter((a) => a.update).length : 0;

  if (!status || !source) {
    return html`<div class="app-loading"><div class="spinner"></div></div>`;
  }

  const setSource = (s) => { setSourceState(s); setNav([{ view: current.view === 'app' ? 'home' : current.view, ...(current.view === 'category' ? { category: current.category } : {}), query: current.query }]); };
  const go = (entry) => setNav([entry]);
  const push = (entry) => setNav((n) => [...n, entry]);
  const back = () => setNav((n) => (n.length > 1 ? n.slice(0, -1) : n));
  const ctx = {
    source, status, go, push, setTitle: (t) => setTitle(`${t} — Tienda`),
    open: (app, src) => {
      if (src && src !== source && status.sources.includes(src)) setSourceState(src);
      push({ view: 'app', appId: app.id, hint: app });
    },
  };
  const submitSearch = (e) => {
    e.preventDefault();
    const field = e.currentTarget.querySelector('input');
    const q = ((field && field.value) || search).trim();
    if (q) push({ view: 'search', query: q });
  };
  const setup = async () => {
    setBusy(true);
    try { await api.post('/api/store/setup-flathub'); await loadStoreStatus(); } catch (err) { notifyError(err, 'No se pudo configurar Flathub'); } finally { setBusy(false); }
  };

  const side = (view, icon, label, extra = {}, badge = null) => {
    const active = current.view === view && (view !== 'category' || current.category === extra.category);
    return html`<button class=${cx('side-item', active && 'active')} onClick=${() => go({ view, ...extra })}>
      <${Icon} name=${icon} />${label}${badge ? html`<span class="count">${badge}</span>` : null}</button>`;
  };

  let page;
  if (current.view === 'home') page = html`<${HomeView} ctx=${ctx} />`;
  else if (current.view === 'category') page = html`<${CategoryView} ctx=${ctx} category=${current.category} key=${current.category} />`;
  else if (current.view === 'search') page = html`<${SearchView} ctx=${ctx} query=${current.query} key=${current.query} />`;
  else if (current.view === 'installed') page = html`<${InstalledView} ctx=${ctx} />`;
  else if (current.view === 'activity') page = html`<${ActivityView} ctx=${ctx} />`;
  else if (current.view === 'system') page = html`<${SystemUpdatesView} />`;
  else page = html`<${DetailView} ctx=${ctx} appId=${current.appId} hint=${current.hint} key=${`${source}:${current.appId}`} />`;

  return html`<div class="store">
    <aside class="app-side" aria-label="Secciones de la tienda">
      ${side('home', 'compass', 'Descubrir')}
      <div class="side-title">Categorías</div>
      ${status.categories.map((c) => side('category', CATEGORY_ICONS[c.id], c.label, { category: c.id }))}
      <div class="side-title">Mis apps</div>
      ${side('installed', 'installed', 'Instaladas', {}, updatesCount || null)}
      ${side('activity', 'activity', 'Actividad', {}, activeOps || null)}
      ${side('system', 'update', 'Actualizar sistema')}
      <div class="spacer"></div>
      ${status.sources.length > 1 ? html`<div class="store-source">
        <div class="seg" role="group" aria-label="Catálogo">${status.sources.map((s) => html`<button class=${cx(source === s && 'on')}
          aria-pressed=${source === s} onClick=${() => setSource(s)}>${SOURCE_LABEL[s]}</button>`)}</div>
        <div class="hint">${source === 'demo' ? 'Catálogo ficticio con operaciones simuladas.' : 'Catálogo real de Flathub (solo explorar).'}</div>
      </div>` : null}
    </aside>
    <section class="app-main">
      <form class="store-head" onSubmit=${submitSearch} role="search">
        <button type="button" class="btn small icon ghost" aria-label="Atrás" disabled=${nav.length < 2} onClick=${back}><${Icon} name="arrowLeft" /></button>
        <label class="search-field"><${Icon} name="search" />
          <input class="input" value=${search} onInput=${(e) => setSearch(e.currentTarget.value)} aria-label="Buscar apps"
            placeholder=${source === 'demo' ? 'Buscar en el catálogo de demostración' : 'Buscar en Flathub'} /></label>
        <span class=${cx('chip', status.mode === 'flatpak' ? 'ok' : source === 'demo' ? 'demo' : 'warn')}>
          ${status.mode === 'flatpak' ? 'Flatpak' : source === 'demo' ? 'Demo · simulación' : 'Solo explorar'}</span>
      </form>
      <${ModeBanner} status=${status} source=${source} setSource=${setSource} onSetup=${setup} busy=${busy} />
      <div class="store-body" ref=${bodyRef}>${page}</div>
    </section>
  </div>`;
}
