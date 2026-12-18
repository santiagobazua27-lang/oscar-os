// Ajustes → VPN: importar una configuración de WireGuard (.conf) u OpenVPN (.ovpn) y conectarse.
import { cx, html, useEffect, useState } from '../../lib.js';
import { api } from '../../core/api.js';
import { Icon } from '../../core/icons.js';
import { notify, notifyError } from '../../core/notify.js';
import { Loading, Row, ServiceBanner, Switch } from './ui.js';

export function VpnPage() {
  const [st, setSt] = useState(null);
  const [files, setFiles] = useState(null);
  const [busy, setBusy] = useState(null);
  const load = () => api.get('/api/vpn').then(setSt).catch((err) => setSt({ available: false, reason: err.message, connections: [] }));
  useEffect(() => { load(); }, []);
  const act = async (c, action) => {
    setBusy(c.uuid);
    try {
      setSt(await api.post(`/api/vpn/${c.uuid}/${action}`));
      if (action === 'up') notify({ title: 'VPN conectada', body: c.name, kind: 'ok', timeout: 2500 });
    } catch (err) { notifyError(err, 'La VPN no respondió'); } finally { setBusy(null); }
  };
  const pick = async () => {
    try { setFiles((await api.get('/api/vpn/candidates')).files); } catch (err) { notifyError(err, 'No se pudieron buscar archivos'); }
  };
  const importFile = async (f) => {
    setFiles(null);
    try {
      setSt(await api.post('/api/vpn/import', { path: f.path }));
      notify({ title: 'VPN añadida', body: f.name, kind: 'ok' });
    } catch (err) { notifyError(err, 'No se pudo importar la VPN'); }
  };
  if (!st) return html`<h1>VPN</h1><${Loading} />`;
  return html`<h1>VPN</h1>
    <p class="lead">Conéctate a la red de tu trabajo, tu centro de estudios o tu casa con una VPN de WireGuard u OpenVPN.</p>
    <${ServiceBanner} state=${st} what="NetworkManager" />
    ${st.available ? html`<div class="group">
        ${st.connections.length ? st.connections.map((c) => html`<${Row} key=${c.uuid} title=${c.name} desc=${`${c.kind}${c.active ? ' · conectada' : ''}`}>
            <div class="row-inline">
              ${busy === c.uuid ? html`<span class="spinner small"></span>` : null}
              <${Switch} label=${`Conectar ${c.name}`} on=${c.active} disabled=${busy === c.uuid} onChange=${(v) => act(c, v ? 'up' : 'down')} />
              <button class="btn small icon ghost" title="Borrar" aria-label=${`Borrar ${c.name}`} disabled=${busy === c.uuid} onClick=${() => act(c, 'delete')}><${Icon} name="trash" /></button>
            </div><//>`)
          : html`<${Row} title="No tienes ninguna VPN" desc="Tu centro o tu proveedor de VPN te da un archivo .conf (WireGuard) o .ovpn (OpenVPN)"><span class="chip">Ninguna</span><//>`}
      </div>
      <button class="btn" onClick=${pick}><${Icon} name="plus" />Añadir desde un archivo…</button>
      ${files ? html`<div class="group" style="margin-top:12px">
          ${files.length ? files.map((f) => html`<${Row} key=${f.path} title=${f.name} desc=${`${f.kind} · ${f.path}`}>
              <button class="btn small primary" onClick=${() => importFile(f)}>Importar</button><//>`)
            : html`<${Row} title="No hay archivos de VPN" desc="Guarda el .conf o .ovpn en Descargas o Documentos y vuelve a intentarlo"><span class="chip">Nada</span><//>`}
        </div>` : null}` : null}`;
}
