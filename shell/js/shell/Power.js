// Batería (con tiempo restante) y modo de energía: Ahorro, Equilibrado o Rendimiento.
import { cx, html, useEffect, useState } from '../lib.js';
import { api } from '../core/api.js';
import { BatteryIcon, Icon } from '../core/icons.js';
import { notifyError } from '../core/notify.js';

export const PROFILE_INFO = {
  'power-saver': { label: 'Ahorro', icon: 'leaf', desc: 'Más batería, algo menos de velocidad' },
  balanced: { label: 'Equilibrado', icon: 'gauge', desc: 'Lo normal para el día a día' },
  performance: { label: 'Rendimiento', icon: 'zap', desc: 'Máxima velocidad; gasta más y calienta más' },
};

export function duration(seconds) {
  if (!seconds) return '';
  const m = Math.round(seconds / 60);
  if (m < 60) return `${m} min`;
  const h = Math.floor(m / 60);
  return `${h} h${m % 60 ? ` ${m % 60} min` : ''}`;
}

export function batteryText(b) {
  if (!b || !b.available) return '';
  if (b.state === 'full') return 'Cargada';
  if (b.charging) return b.time_to_full ? `Cargando · llena en ${duration(b.time_to_full)}` : 'Cargando';
  return b.time_to_empty ? `Quedan ${duration(b.time_to_empty)}` : 'Con batería';
}

export function usePower(active = true) {
  const [st, setSt] = useState(null);
  useEffect(() => {
    if (!active) return undefined;
    const load = () => api.get('/api/power').then(setSt).catch(() => setSt(null));
    load();
    const t = setInterval(load, 30000);
    return () => clearInterval(t);
  }, [active]);
  const setProfile = async (profile) => {
    try { setSt(await api.post('/api/power/profile', { profile })); } catch (err) { notifyError(err, 'No se pudo cambiar el modo de energía'); }
  };
  return [st, setProfile];
}

/** Bloque del centro de control: batería y modo de energía en una línea. */
export function PowerSection() {
  const [st, setProfile] = usePower();
  if (!st || (!st.battery.available && !st.profiles.available)) return null;
  const b = st.battery;
  const p = st.profiles;
  return html`<div class="cc-section power-cc">
    ${b.available ? html`<div class="power-bat">
        <span class="power-bat-ico"><${BatteryIcon} percent=${b.percent} charging=${b.charging} /></span>
        <strong>${b.percent} %</strong><span class="muted">${batteryText(b)}</span>
        ${b.simulated ? html`<span class="sim-chip">simulada</span>` : null}
      </div>` : null}
    ${p.available ? html`<div class="seg power-seg" role="group" aria-label="Modo de energía">
        ${p.choices.map((c) => html`<button key=${c} class=${cx(p.active === c && 'on')} aria-pressed=${p.active === c}
          title=${PROFILE_INFO[c].desc} onClick=${() => setProfile(c)}><${Icon} name=${PROFILE_INFO[c].icon} />${PROFILE_INFO[c].label}</button>`)}
      </div>` : null}
  </div>`;
}
