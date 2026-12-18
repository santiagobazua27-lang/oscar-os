// Tienda → Sistema: actualizaciones del sistema operativo con PackageKit (no solo las apps Flatpak).
import { cx, html, useEffect, useState } from '../../lib.js';
import { api } from '../../core/api.js';
import { onServerEvent } from '../../core/bus.js';
import { relative } from '../../core/format.js';
import { Icon } from '../../core/icons.js';
import { notify, notifyError } from '../../core/notify.js';

const SEVERITY = { security: ['danger', 'Seguridad'], important: ['warn', 'Importante'], bugfix: ['', 'Correcciones'],
  enhancement: ['', 'Mejoras'], normal: ['', ''], low: ['', ''] };

export function SystemUpdatesView() {
  const [st, setSt] = useState(null);
  const [checking, setChecking] = useState(false);
  const load = () => api.get('/api/sysupdates').then(setSt).catch((err) => setSt({ available: false, reason: err.message, updates: [] }));
  useEffect(() => {
    load();
    const offs = [onServerEvent('sysupdates.op', (op) => {
      setSt((s) => (s ? { ...s, op } : s));
      if (op.state === 'done') { notify({ title: 'Sistema actualizado', body: op.message, kind: 'ok', timeout: 8000 }); load(); }
      else if (op.state === 'error') notify({ title: 'No se pudo actualizar el sistema', body: op.error, kind: 'error', timeout: 9000 });
    }), onServerEvent('sysupdates.changed', load)];
    return () => offs.forEach((off) => off());
  }, []);
  const check = async () => {
    setChecking(true);
    try { setSt(await api.post('/api/sysupdates/check')); } catch (err) { notifyError(err, 'No se pudieron buscar actualizaciones'); } finally { setChecking(false); }
  };
  const update = async () => { try { setSt(await api.post('/api/sysupdates/update')); } catch (err) { notifyError(err, 'No se pudo empezar'); } };
  const cancel = async () => { try { setSt(await api.post('/api/sysupdates/cancel')); } catch (err) { notifyError(err, 'No se pudo cancelar'); } };
  if (!st) return html`<div class="files-empty"><div class="spinner"></div></div>`;
  if (!st.available) {
    return html`<div class="store-section"><h2>Actualizaciones del sistema</h2>
      <div class="banner warn"><${Icon} name="info" /><span class="grow">${st.reason}</span></div></div>`;
  }
  const op = st.op;
  const running = op && op.state === 'running';
  return html`<div class="store-section sysup">
    <div class="sysup-head">
      <span class="sysup-ico"><${Icon} name="update" /></span>
      <div class="grow">
        <h2>Actualizaciones del sistema${st.simulated ? html` <span class="sim-chip">simulado</span>` : null}</h2>
        <div class="muted">${st.checked ? `Última búsqueda: ${relative(st.checked)}` : 'Aún no se ha buscado'} · las apps de Flathub se actualizan en «Instaladas»</div>
      </div>
      <button class="btn" disabled=${checking || running} onClick=${check}><${Icon} name="refresh" />${checking ? 'Buscando…' : 'Buscar'}</button>
      ${st.updates.length ? html`<button class="btn primary" disabled=${running} onClick=${update}><${Icon} name="download" />Actualizar todo (${st.updates.length})</button>` : null}
    </div>
    ${running ? html`<div class="sysup-op">
        <div class="grow"><strong>Actualizando ${op.count} paquetes…</strong>
          <div class="progress-bar"><span style=${`width:${op.percent ?? 5}%`}></span></div>
          <div class="muted">${op.percent == null ? 'Preparando' : `${op.percent} %`} · si el sistema lo pide, escribe tu contraseña de administrador</div></div>
        <button class="btn small" onClick=${cancel}>Cancelar</button></div>` : null}
    ${op && op.state !== 'running' && (op.message || op.error) ? html`<div class=${cx('banner', op.state === 'done' ? 'info' : op.state === 'error' ? 'error' : 'warn')}>
        <${Icon} name=${op.state === 'done' ? 'checkCircle' : 'alert'} /><span class="grow">${op.error || op.message}</span>
        ${op.restart ? html`<span class="chip warn">Reinicio pendiente</span>` : null}</div>` : null}
    ${st.updates.length ? html`<div class="sysup-list">${st.updates.map((u) => {
        const [tone, label] = SEVERITY[u.severity] || ['', ''];
        return html`<div class="sysup-row" key=${u.id}><span class="nm">${u.name}</span><span class="muted">${u.version}</span>
          <span class="grow muted ell">${u.summary}</span>${label ? html`<span class=${cx('chip', tone)}>${label}</span>` : null}</div>`;
      })}</div>`
      : st.checked && !running ? html`<div class="files-empty" style="min-height:120px"><div><${Icon} name="checkCircle" /><p>El sistema está al día</p></div></div>` : null}
  </div>`;
}
