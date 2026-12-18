// Ajustes → Teclado y ratón: distribuciones de teclado, cómo cambiar entre ellas, ratón y panel táctil.
import { html, useEffect, useState } from '../../lib.js';
import { api } from '../../core/api.js';
import { Icon } from '../../core/icons.js';
import { notifyError } from '../../core/notify.js';
import { updateSettings } from '../../core/settings.js';
import { Range, Row, Select, Switch } from './ui.js';

const SWITCHES = [{ value: 'alt_shift', label: 'Alt + Mayús' }, { value: 'ctrl_shift', label: 'Ctrl + Mayús' }, { value: 'caps', label: 'Bloq Mayús' }];

export function InputSection({ s }) {
  const [info, setInfo] = useState(null);
  const load = () => api.get('/api/input').then(setInfo).catch(() => setInfo(null));
  useEffect(() => { load(); }, [s.kbLayouts.join(',')]);
  if (!info) return null;
  const chosen = s.kbLayouts.length ? s.kbLayouts : [];
  const label = (code) => (info.catalog.find((c) => c.code === code) || { label: code }).label;
  const set = async (patch) => {
    try { await updateSettings(patch); } catch (err) { notifyError(err, 'No se pudo cambiar'); }
  };
  const add = (code) => {
    if (!code) return;
    const base = chosen.length ? chosen : [info.system_layout];
    if (!base.includes(code)) set({ kbLayouts: [...base, code].slice(0, 4) });
  };
  const remove = (code) => set({ kbLayouts: chosen.filter((c) => c !== code) });
  const first = (code) => set({ kbLayouts: [code, ...chosen.filter((c) => c !== code)] });
  const available = info.catalog.filter((c) => !(chosen.length ? chosen : [info.system_layout]).includes(c.code));
  return html`
    <div class="group-title">Distribución del teclado</div>
    <div class="group">
      ${chosen.length ? chosen.map((code, i) => html`<${Row} key=${code} title=${label(code)} desc=${i === 0 ? 'Principal (la que se usa al iniciar sesión)' : `Código ${code}`}>
          <div class="row-inline">
            ${i > 0 ? html`<button class="btn small" onClick=${() => first(code)}>Hacer principal</button>` : null}
            <button class="btn small icon ghost" aria-label=${`Quitar ${label(code)}`} title="Quitar" onClick=${() => remove(code)}><${Icon} name="close" /></button>
          </div><//>`)
        : html`<${Row} title=${label(info.system_layout)} desc="La del sistema (no has elegido ninguna)"><span class="chip">${info.system_layout}</span><//>`}
      ${chosen.length < 4 ? html`<${Row} title="Añadir otra distribución" desc="Por ejemplo, inglés para programar o el idioma de otra persona">
        <${Select} label="Añadir distribución" value="" options=${[{ value: '', label: 'Elegir…' }, ...available.map((c) => ({ value: c.code, label: c.label }))]}
          onChange=${add} /><//>` : null}
      ${chosen.length > 1 ? html`<${Row} title="Cambiar de distribución con" desc=${info.can_switch ? 'También pulsando el indicador de la barra superior' : 'El atajo funciona en las dos sesiones'}>
        <div class="seg">${SWITCHES.map((x) => html`<button key=${x.value} class=${s.kbSwitch === x.value ? 'on' : ''} onClick=${() => set({ kbSwitch: x.value })}>${x.label}</button>`)}</div><//>` : null}
      ${!info.live ? html`<p class="hint-row"><${Icon} name="info" />Fuera de la sesión Hyprland, los cambios de teclado se aplican al volver a iniciar sesión.</p>` : null}
    </div>
    <div class="group-title">Ratón y panel táctil</div>
    <div class="group">
      <${Row} title="Velocidad del puntero"><${Range} label="Velocidad del puntero" value=${s.pointerSpeed} min=${-1} max=${1} step=${0.1}
        format=${(v) => (v === 0 ? 'Normal' : v < 0 ? 'Más lenta' : 'Más rápida')} onChange=${(v) => set({ pointerSpeed: Math.round(v * 10) / 10 })} /><//>
      <${Row} title="Desplazamiento natural del ratón" desc="La rueda mueve el contenido, como en un móvil">
        <${Switch} label="Desplazamiento natural del ratón" on=${s.mouseNatural} onChange=${(v) => set({ mouseNatural: v })} /><//>
      <${Row} title="Tocar para hacer clic" desc="Panel táctil: un toque es un clic">
        <${Switch} label="Tocar para hacer clic" on=${s.touchpadTap} onChange=${(v) => set({ touchpadTap: v })} /><//>
      <${Row} title="Desplazamiento natural del panel táctil" desc="Dos dedos hacia arriba suben el contenido">
        <${Switch} label="Desplazamiento natural del panel táctil" on=${s.touchpadNatural} onChange=${(v) => set({ touchpadNatural: v })} /><//>
      <${Row} title="Desactivar el panel táctil al escribir" desc="Evita clics sin querer con la palma de la mano">
        <${Switch} label="Desactivar al escribir" on=${s.touchpadDwt} onChange=${(v) => set({ touchpadDwt: v })} /><//>
      ${!info.live ? html`<p class="hint-row"><${Icon} name="info" />El ratón y el panel táctil se ajustan en la sesión «Oscar OS (Hyprland)».</p>` : null}
    </div>`;
}
