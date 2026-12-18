// Historial del portapapeles (Super+V): lo último que copiaste, para volver a pegarlo.
import { cx, html, useEffect, useRef, useState } from '../lib.js';
import { api, qs } from '../core/api.js';
import { Icon } from '../core/icons.js';
import { notify, notifyError } from '../core/notify.js';
import { updateSettings } from '../core/settings.js';
import { useStore } from '../core/store.js';
import { closePanels, uiStore } from '../core/ui.js';

export function ClipboardPanel() {
  const open = useStore(uiStore, (s) => s.panel === 'clipboard');
  const [st, setSt] = useState(null);
  const [q, setQ] = useState('');
  const [sel, setSel] = useState(0);
  const input = useRef();
  const load = () => api.get('/api/clipboard').then(setSt).catch((err) => setSt({ available: false, reason: err.message, items: [] }));
  useEffect(() => {
    if (!open) return;
    setQ('');
    setSel(0);
    load();
    setTimeout(() => input.current && input.current.focus(), 30);
  }, [open]);
  if (!open) return null;

  const items = (st ? st.items : []).filter((i) => !q || i.text.toLowerCase().includes(q.toLowerCase()));
  const copy = async (item) => {
    try {
      const res = await api.post('/api/clipboard/copy', { id: item.id });
      if (res.simulated && res.text && navigator.clipboard) navigator.clipboard.writeText(res.text).catch(() => {});
      closePanels();
      notify({ title: 'Listo para pegar', body: `${item.kind === 'image' ? 'La imagen' : 'El texto'} está en el portapapeles: pulsa Ctrl+V.`, kind: 'ok', timeout: 2500 });
    } catch (err) { notifyError(err, 'No se pudo copiar'); }
  };
  const remove = async (item) => {
    try { setSt(await api.post('/api/clipboard/delete', { id: item.id })); } catch (err) { notifyError(err, 'No se pudo borrar'); }
  };
  const wipe = async () => {
    try { setSt(await api.post('/api/clipboard/wipe')); } catch (err) { notifyError(err, 'No se pudo borrar el historial'); }
  };
  const onKey = (e) => {
    if (e.key === 'ArrowDown') { e.preventDefault(); setSel((i) => Math.min(items.length - 1, i + 1)); }
    else if (e.key === 'ArrowUp') { e.preventDefault(); setSel((i) => Math.max(0, i - 1)); }
    else if (e.key === 'Enter' && items[sel]) { e.preventDefault(); copy(items[sel]); }
    else if (e.key === 'Delete' && items[sel] && !q) { e.preventDefault(); remove(items[sel]); }
  };

  return html`<div class="scrim clip-scrim" onClick=${(e) => e.target === e.currentTarget && closePanels()}>
    <section class="clip-panel glass" role="dialog" aria-label="Historial del portapapeles" onKeyDown=${onKey}>
      <header class="clip-head">
        <${Icon} name="paste" /><h2>Portapapeles</h2>
        ${st && st.simulated ? html`<span class="sim-chip" title="Sin cliphist en este equipo: historial de prueba">simulado</span>` : null}
        <span class="grow"></span>
        ${st && st.items.length ? html`<button class="btn small ghost" onClick=${wipe}>Borrar todo</button>` : null}
      </header>
      <label class="search-field clip-search"><${Icon} name="search" />
        <input ref=${input} class="input" placeholder="Buscar en lo copiado" value=${q} aria-label="Buscar en el historial"
          onInput=${(e) => { setQ(e.currentTarget.value); setSel(0); }} /></label>
      <div class="clip-list" role="listbox" aria-label="Elementos copiados">
        ${!st ? html`<div class="clip-empty"><div class="spinner"></div></div>`
          : !st.available ? html`<div class="clip-empty"><${Icon} name="info" /><p>${st.reason}</p></div>`
          : !st.enabled ? html`<div class="clip-empty"><${Icon} name="paste" /><p>El historial está desactivado.</p>
              <button class="btn small primary" onClick=${() => { updateSettings({ clipboardHistory: true }); setTimeout(load, 500); }}>Activarlo</button></div>`
          : !items.length ? html`<div class="clip-empty"><${Icon} name="paste" /><p>${q ? 'Nada coincide' : 'Aún no has copiado nada en esta sesión.'}</p></div>`
          : items.map((item, i) => html`<div key=${item.id} role="option" aria-selected=${i === sel}
              class=${cx('clip-item', i === sel && 'on')} onMouseEnter=${() => setSel(i)}>
            <button class="clip-main" onClick=${() => copy(item)} title="Copiar otra vez">
              ${item.kind === 'image' && !st.simulated ? html`<img class="clip-img" src=${`/api/clipboard/image${qs({ id: item.id })}`} alt="" />`
                : item.kind === 'image' ? html`<span class="clip-img ph"><${Icon} name="image" /></span>` : null}
              <span class="clip-text">${item.text}</span>
            </button>
            <button class="btn small icon ghost" aria-label="Borrar del historial" title="Borrar" onClick=${() => remove(item)}><${Icon} name="close" /></button>
          </div>`)}
      </div>
      <footer class="clip-foot">
        <span><kbd>Intro</kbd> copiar · <kbd>Supr</kbd> borrar · <kbd>Esc</kbd> cerrar</span>
        <label class="clip-toggle"><input type="checkbox" checked=${st ? st.enabled : true}
          onChange=${(e) => { updateSettings({ clipboardHistory: e.currentTarget.checked }); setTimeout(load, 500); }} /> Guardar historial</label>
      </footer>
    </section>
  </div>`;
}
