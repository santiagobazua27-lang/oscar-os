// Piezas comunes de las páginas de Ajustes.
import { cx, html } from '../../lib.js';
import { Icon } from '../../core/icons.js';

export const Switch = ({ on, onChange, label, disabled }) => html`<button class=${cx('switch', on && 'on')} role="switch"
  aria-checked=${on ? 'true' : 'false'} aria-label=${label} disabled=${disabled} onClick=${() => onChange(!on)}></button>`;

export function Row({ title, desc, children }) {
  return html`<div class="set-row"><div class="lbl"><div class="t">${title}</div>${desc ? html`<div class="d">${desc}</div>` : null}</div>${children}</div>`;
}

export function Range({ value, min, max, step = 1, onChange, onCommit, format = (v) => v, label, disabled }) {
  return html`<input class="slider" type="range" min=${min} max=${max} step=${step} value=${value} aria-label=${label} disabled=${disabled}
      style=${`--fill:${((value - min) / (max - min)) * 100}%`} onInput=${(e) => onChange(Number(e.currentTarget.value))}
      onChange=${(e) => onCommit && onCommit(Number(e.currentTarget.value))} />
    <span class="val">${format(value)}</span>`;
}

export function Select({ value, options, onChange, label, disabled }) {
  return html`<select class="input select" value=${value} aria-label=${label} disabled=${disabled}
      onChange=${(e) => onChange(e.currentTarget.value)}>
    ${options.map((o) => html`<option value=${o.value} key=${o.value}>${o.label}</option>`)}
  </select>`;
}

/** Aviso de servicio simulado o no disponible al principio de una página. */
export function ServiceBanner({ state, what }) {
  if (!state) return null;
  if (state.simulated) {
    return html`<div class="banner warn" style="margin:0 0 14px"><${Icon} name="info" />
      <span class="grow"><span class="sim-chip">Simulado</span> ${what} no existe en este equipo: lo que ves es una simulación para probar la interfaz.</span></div>`;
  }
  if (state.available === false) {
    return html`<div class="banner warn" style="margin:0 0 14px"><${Icon} name="info" /><span class="grow">${state.reason || `${what} no está disponible.`}</span></div>`;
  }
  return null;
}

export function Loading() {
  return html`<div class="files-empty" style="min-height:160px"><div class="spinner"></div></div>`;
}
