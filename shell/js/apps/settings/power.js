// Ajustes → Batería y energía: estado de la batería, modo de energía y avisos de batería baja.
import { cx, html } from '../../lib.js';
import { BatteryIcon, Icon } from '../../core/icons.js';
import { updateSettings } from '../../core/settings.js';
import { PROFILE_INFO, batteryText, usePower } from '../../shell/Power.js';
import { Loading, Row, Switch } from './ui.js';

export function PowerPage({ s }) {
  const [st, setProfile] = usePower();
  if (!st) return html`<h1>Batería y energía</h1><${Loading} />`;
  const b = st.battery;
  const p = st.profiles;
  return html`<h1>Batería y energía</h1>
    <p class="lead">Cuánta batería queda y cómo reparte el equipo la energía entre velocidad y duración.</p>
    ${b.simulated || p.simulated ? html`<div class="banner warn" style="margin:0 0 14px"><${Icon} name="info" />
      <span class="grow"><span class="sim-chip">Simulado</span> En este equipo no hay UPower ni power-profiles-daemon: la batería y los modos son de prueba.</span></div>` : null}
    <div class="group">
      ${b.available ? html`<div class="power-big">
          <span class="power-big-ico"><${BatteryIcon} percent=${b.percent} charging=${b.charging} /></span>
          <div><div class="pct">${b.percent} %</div><div class="muted">${batteryText(b)}</div></div>
        </div>` : html`<${Row} title="Batería" desc="Este equipo no tiene batería (o el sistema no la detecta)"><span class="chip">Sin batería</span><//>`}
    </div>
    <div class="group-title">Modo de energía</div>
    <div class="group">
      ${p.available ? html`<div class="profile-cards">${p.choices.map((c) => html`<button key=${c} class=${cx('profile-card', p.active === c && 'on')}
          aria-pressed=${p.active === c} onClick=${() => setProfile(c)}>
          <${Icon} name=${PROFILE_INFO[c].icon} /><strong>${PROFILE_INFO[c].label}</strong><span>${PROFILE_INFO[c].desc}</span></button>`)}</div>
        ${p.degraded ? html`<p class="hint-row"><${Icon} name="alert" />El rendimiento está limitado ahora mismo (${p.degraded === 'high-operating-temperature' ? 'el equipo está muy caliente' : p.degraded}).</p>` : null}`
      : html`<${Row} title="Modos de energía" desc=${p.reason}><span class="chip warn">No disponible</span><//>`}
    </div>
    <div class="group">
      <${Row} title="Avisar con batería baja" desc="Al 20 % un aviso y al 10 % uno urgente (se ve aunque esté «No molestar»)">
        <${Switch} label="Avisar con batería baja" on=${s.lowBatteryWarn} onChange=${(v) => updateSettings({ lowBatteryWarn: v })} /><//>
      <${Row} title="Efectos ligeros" desc="Quita el desenfoque y las animaciones del fondo para gastar menos (independiente del modo de energía)">
        <${Switch} label="Efectos ligeros" on=${s.powerSaver} onChange=${(v) => updateSettings({ powerSaver: v })} /><//>
    </div>`;
}
