// Acerca de Oscar OS.
import { html, useEffect, useState } from '../lib.js';
import { api } from '../core/api.js';
import { bytes, duration } from '../core/format.js';

export default function About({ setTitle }) {
  const [info, setInfo] = useState(null);
  useEffect(() => { setTitle('Acerca de Oscar OS'); api.get('/api/system/info').then(setInfo).catch(() => {}); }, []);
  const rows = info ? [
    ['Sistema base', info.os],
    ['Núcleo', `${info.kernel} (${info.arch})`],
    ['Procesador', info.cpu || '—'],
    ['Memoria', info.memory_total ? bytes(info.memory_total) : '—'],
    ['Encendido', info.uptime ? duration(info.uptime) : '—'],
    ['Tienda', { flatpak: 'Flatpak + Flathub', browse: 'Explorar Flathub (sin Flatpak)', demo: 'Catálogo de demostración' }[info.store_mode]],
    ['Flatpak', info.flatpak || 'no disponible'],
  ] : [];
  return html`<div class="about">
    <img class="banner" src="assets/brand/oscar-os-logo.jpg" alt="Logotipo de Oscar OS" />
    <div class="ver">${info ? `Versión ${info.oscar.version} «${info.oscar.codename}»` : 'Cargando…'}</div>
    <div class="group"><div class="info-grid">${rows.map(([k, v]) => html`<div>${k}</div><div>${v}</div>`)}</div></div>
    <p class="credits">Shell web con Preact + htm (MIT / Apache-2.0) y xterm.js (MIT). Demonio oscard en Python.<br />
      Apps de terceros: Flatpak y Flathub. Logotipo de Oscar OS; iconos y fondos propios del proyecto.</p>
  </div>`;
}
