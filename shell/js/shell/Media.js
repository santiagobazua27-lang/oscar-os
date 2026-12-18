// Música que suena ahora (MPRIS) en el centro de control, e indicador en pantalla (OSD)
// al pulsar las teclas de volumen, brillo, micrófono o música.
import { cx, html, useEffect } from '../lib.js';
import { api } from '../core/api.js';
import { Icon } from '../core/icons.js';
import { notifyError } from '../core/notify.js';
import { createStore, useStore } from '../core/store.js';

export const mediaStore = createStore({ available: false, players: [], active: null, simulated: false });
export const osdStore = createStore({ shown: null, seq: 0 });
let osdTimer;

export async function loadMedia() {
  try { mediaStore.set(await api.get('/api/media')); } catch { /* sin reproductores */ }
}

export function showOsd(data) {
  clearTimeout(osdTimer);
  osdStore.set((s) => ({ shown: data, seq: s.seq + 1 }));
  osdTimer = setTimeout(() => osdStore.set((s) => ({ ...s, shown: null })), 1600);
}

export function pressKey(action) {
  api.post(`/api/keys/${action}`).catch((err) => {
    if (err.code !== 'no_player') notifyError(err, 'No se pudo');
  });
}

async function control(player, action) {
  try { mediaStore.set(await api.post('/api/media/control', { player, action })); } catch (err) { notifyError(err, 'El reproductor no respondió'); }
}

export function MediaCard() {
  const st = useStore(mediaStore);
  useEffect(() => { loadMedia(); }, []);
  const p = st.players.find((x) => x.id === st.active) || st.players[0];
  if (!p) return null;
  const playing = p.status === 'Playing';
  return html`<div class="cc-section media-card" aria-label="Reproduciendo ahora">
    <div class="media-art">${p.art ? html`<img src=${p.art} alt="" />` : html`<${Icon} name="music" />`}</div>
    <div class="media-text">
      <div class="media-app">${p.name}${st.simulated ? html` <span class="sim-chip">simulado</span>` : null}</div>
      <div class="media-title" title=${p.title}>${p.title || 'Sin título'}</div>
      <div class="media-artist">${p.artist || p.album || ''}</div>
    </div>
    <div class="media-buttons">
      <button class="btn small icon ghost" aria-label="Anterior" disabled=${!p.can_prev} onClick=${() => control(p.id, 'prev')}><${Icon} name="prev" /></button>
      <button class="btn icon primary media-play" aria-label=${playing ? 'Pausar' : 'Reproducir'} onClick=${() => control(p.id, 'play-pause')}>
        <${Icon} name=${playing ? 'pause' : 'play'} /></button>
      <button class="btn small icon ghost" aria-label="Siguiente" disabled=${!p.can_next} onClick=${() => control(p.id, 'next')}><${Icon} name="next" /></button>
    </div>
  </div>`;
}

const OSD_ICONS = { volume: (d) => (d.muted || d.value === 0 ? 'volumeMute' : 'volume'), brightness: () => 'brightness',
  mic: () => 'mic', media: () => 'music' };

export function Osd() {
  const { shown, seq } = useStore(osdStore);
  if (!shown) return null;
  const icon = (OSD_ICONS[shown.kind] || (() => 'info'))(shown);
  const bar = shown.kind === 'volume' || shown.kind === 'brightness';
  return html`<div class="osd glass" key=${seq} role="status" aria-live="polite">
    <${Icon} name=${icon} />
    ${bar ? html`<div class=${cx('osd-bar', shown.muted && 'muted')}><span style=${`width:${shown.muted ? 0 : shown.value}%`}></span></div>
        <span class="osd-val">${shown.muted ? 'Silencio' : `${shown.value}`}</span>`
      : shown.kind === 'mic' ? html`<span class="osd-text">${shown.muted ? 'Micrófono silenciado' : 'Micrófono activado'}</span>`
      : html`<span class="osd-text">${shown.title || 'Música'}${shown.artist ? ` · ${shown.artist}` : ''}</span>`}
  </div>`;
}
