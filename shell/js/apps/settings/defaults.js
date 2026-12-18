// Ajustes → Apps predeterminadas: con qué app se abre cada tipo de archivo o enlace (mimeapps.list).
import { html, useEffect, useState } from '../../lib.js';
import { api } from '../../core/api.js';
import { notify, notifyError } from '../../core/notify.js';
import { Icon } from '../../core/icons.js';
import { Loading, Row, Select, ServiceBanner } from './ui.js';

export function DefaultsPage() {
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);
  useEffect(() => { api.get('/api/defaults').then(setData).catch((err) => setError(err.message)); }, []);
  const choose = async (group, app) => {
    if (!app) return;
    try {
      setData(await api.post('/api/defaults', { group, app }));
      notify({ title: 'Guardado', body: 'Se usará esa app a partir de ahora', kind: 'ok', timeout: 2000 });
    } catch (err) { notifyError(err, 'No se pudo cambiar la app predeterminada'); }
  };
  return html`<h1>Apps predeterminadas</h1>
    <p class="lead">Con qué app se abre cada tipo de archivo o enlace. Lo guarda el sistema (estándar XDG), así que lo respetan todas las apps.</p>
    ${error ? html`<div class="banner warn"><${Icon} name="info" /><span class="grow">${error}</span></div>`
      : !data ? html`<${Loading} />`
      : html`<${ServiceBanner} state=${data} what="El registro de apps del sistema" />
        <div class="group">${data.groups.map((g) => html`<${Row} key=${g.id} title=${g.label}
            desc=${g.apps.length ? null : 'No hay ninguna app instalada para esto: búscala en la Tienda'}>
          ${g.apps.length ? html`<${Select} label=${g.label} value=${g.default || ''} onChange=${(v) => choose(g.id, v)}
              options=${[...(g.default ? [] : [{ value: '', label: 'Sin elegir' }]), ...g.apps.map((a) => ({ value: a.id, label: a.name }))]} />`
            : html`<span class="chip">Ninguna</span>`}<//>`)}
        </div>`}`;
}
