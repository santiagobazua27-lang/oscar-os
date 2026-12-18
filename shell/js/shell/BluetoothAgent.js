// Ventana de emparejamiento Bluetooth: confirmar el número, escribir un PIN o ver el código
// que hay que teclear en el dispositivo. Las preguntas llegan de oscard (agente org.bluez.Agent1).
import { html, useEffect, useState } from '../lib.js';
import { api } from '../core/api.js';
import { Icon } from '../core/icons.js';
import { notifyError } from '../core/notify.js';
import { createStore, useStore } from '../core/store.js';
import { IN_HOST, hostPost } from '../core/surface.js';
import { uiStore } from '../core/ui.js';

export const agentStore = createStore({ req: null });

/** Evento «bluetooth.agent». */
export function handleAgentEvent(data) {
  if (!data) return;
  if (data.kind === 'close') {
    if (agentStore.get().req && agentStore.get().req.id === data.id) agentStore.set({ req: null });
    return;
  }
  agentStore.set({ req: data });
}

const answer = async (req, accept, value) => {
  agentStore.set({ req: null });
  if (req.kind === 'display') return;
  try { await api.post('/api/bluetooth/agent', { id: req.id, accept, value }); } catch (err) { notifyError(err, 'No se pudo responder al dispositivo'); }
};

export function BluetoothAgentDialog() {
  const req = useStore(agentStore, (s) => s.req);
  const [value, setValue] = useState('');
  useEffect(() => {
    setValue('');
    if (!IN_HOST) return undefined;
    // En la superposición de Hyprland hace falta el teclado para escribir el PIN.
    if (req) hostPost({ type: 'keyboard', mode: 'exclusive' });
    return () => hostPost({ type: 'keyboard', mode: uiStore.get().panel ? 'exclusive' : 'none' });
  }, [req && req.id]);
  if (!req) return null;
  const sim = req.simulated ? html` <span class="sim-chip">simulado</span>` : null;
  let body;
  if (req.kind === 'confirm') {
    body = html`<h3>¿Coincide el número?${sim}</h3>
      <p>Comprueba que «${req.device}» muestra este mismo número:</p>
      <div class="bt-code">${req.code}</div>
      <div class="row"><button class="btn" onClick=${() => answer(req, false)}>No coincide</button>
        <button class="btn primary" onClick=${() => answer(req, true)}>Coincide, emparejar</button></div>`;
  } else if (req.kind === 'display') {
    body = html`<h3>Escribe este número en «${req.device}»${sim}</h3>
      <p>Tecléalo en el dispositivo y pulsa Intro en él.</p>
      <div class="bt-code">${req.code}</div>
      <div class="row"><button class="btn" onClick=${() => agentStore.set({ req: null })}>Ocultar</button></div>`;
  } else if (req.kind === 'pin' || req.kind === 'passkey') {
    body = html`<form onSubmit=${(e) => { e.preventDefault(); answer(req, true, value.trim()); }}>
      <h3>Código de «${req.device}»${sim}</h3>
      <p>${req.kind === 'pin' ? 'Escribe el PIN del dispositivo (muchos usan 0000 o 1234; mira su manual).' : 'Escribe la clave numérica (hasta 6 cifras).'}</p>
      <input class="input bt-pin" autofocus value=${value} inputmode=${req.kind === 'passkey' ? 'numeric' : 'text'} maxlength=${req.kind === 'pin' ? 16 : 6}
        aria-label="Código" onInput=${(e) => setValue(e.currentTarget.value)} onKeyDown=${(e) => e.stopPropagation()} />
      <div class="row"><button type="button" class="btn" onClick=${() => answer(req, false)}>Cancelar</button>
        <button class="btn primary" disabled=${!value.trim()}>Emparejar</button></div></form>`;
  } else {
    body = html`<h3>«${req.device}» quiere conectarse${sim}</h3>
      <p>${req.service ? `Pide usar ${req.service}.` : 'Pide permiso para conectarse a este equipo.'} ¿Lo permites?</p>
      <div class="row"><button class="btn" onClick=${() => answer(req, false)}>Rechazar</button>
        <button class="btn primary" onClick=${() => answer(req, true)}>Permitir</button></div>`;
  }
  return html`<div class="dialog-scrim agent-scrim"><div class="dialog bt-agent" role="alertdialog" aria-label="Emparejamiento Bluetooth">
    <div class="bt-agent-ico"><${Icon} name="bluetooth" /></div>${body}</div></div>`;
}
