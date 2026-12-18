// Paneles de Wi‑Fi, sonido y Bluetooth. Se usan compactos en el centro de control
// y a tamaño completo en Ajustes.
import { cx, html, useEffect, useRef, useState } from '../lib.js';
import { deviceAction, devicesStore, loadDevice, signalLevel } from '../core/devices.js';
import { Icon, WifiBars, bluetoothIcon } from '../core/icons.js';
import { useStore } from '../core/store.js';

function Loading({ error, kind }) {
  if (error) {
    return html`<div class="dev-empty"><${Icon} name="alert" /><span>${error.message}</span>
      <button class="btn small" onClick=${() => loadDevice(kind)}>Reintentar</button></div>`;
  }
  return html`<div class="dev-empty"><div class="spinner"></div></div>`;
}

function Unavailable({ reason }) {
  return html`<div class="dev-empty"><${Icon} name="info" /><span>${reason || 'No disponible en este sistema'}</span></div>`;
}

const SimChip = ({ st }) => (st && st.simulated ? html`<span class="sim-chip" title="Este equipo no ofrece el servicio real: es una simulación para probar la interfaz">Simulado</span>` : null);

function Switch({ on, onChange, label, disabled }) {
  return html`<button class=${cx('switch', on && 'on')} role="switch" aria-checked=${on ? 'true' : 'false'} aria-label=${label}
    disabled=${disabled} onClick=${() => onChange(!on)}></button>`;
}

function Slider({ value, onInput, onChange, label, max = 100 }) {
  const [live, setLive] = useState(null);
  const v = live ?? value;
  return html`<input class="slider" type="range" min="0" max=${max} value=${v} aria-label=${label}
    style=${`--fill:${(v / max) * 100}%`}
    onInput=${(e) => { const n = Number(e.currentTarget.value); setLive(n); onInput && onInput(n); }}
    onChange=${(e) => { const n = Number(e.currentTarget.value); setLive(null); onChange(n); }} />`;
}

// --- Wi‑Fi ---------------------------------------------------------------------------
function PasswordForm({ target, onCancel, onDone }) {
  const [ssid, setSsid] = useState(target.ssid || '');
  const [password, setPassword] = useState('');
  const [show, setShow] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  const ref = useRef();
  useEffect(() => { ref.current && ref.current.focus(); }, []);
  const submit = async (e) => {
    e.preventDefault();
    setBusy(true);
    setError(null);
    const r = await deviceAction('network', '/connect', { ssid, password: password || null, hidden: !!target.hidden },
      `wifi:${ssid}`, false);
    setBusy(false);
    if (r.ok) onDone();
    else setError(r.error.message);
  };
  return html`<form class="pw-form" onSubmit=${submit} onKeyDown=${(e) => e.stopPropagation()}>
    <div class="pw-title"><${Icon} name="lock" />${target.hidden ? 'Conectar a una red oculta' : `Contraseña de «${target.ssid}»`}</div>
    ${target.hidden ? html`<input class="input" placeholder="Nombre de la red (SSID)" value=${ssid} maxlength="32"
      onInput=${(e) => setSsid(e.currentTarget.value)} ref=${ref} aria-label="Nombre de la red" />` : null}
    <div class="pw-row">
      <input class="input" type=${show ? 'text' : 'password'} placeholder="Contraseña" value=${password} autocomplete="off"
        onInput=${(e) => setPassword(e.currentTarget.value)} ref=${target.hidden ? null : ref} aria-label="Contraseña de la red" />
      <button type="button" class="btn small icon ghost" title=${show ? 'Ocultar' : 'Mostrar'} aria-label="Mostrar u ocultar la contraseña"
        onClick=${() => setShow(!show)}><${Icon} name="eye" /></button>
    </div>
    ${error ? html`<div class="pw-error" role="alert">${error}</div>` : null}
    <div class="pw-actions">
      <button type="button" class="btn small" onClick=${onCancel}>Cancelar</button>
      <button class="btn small primary" disabled=${busy || !ssid || (password.length > 0 && password.length < 8)}>
        ${busy ? html`<span class="spinner small"></span>Conectando…` : 'Conectar'}</button>
    </div>
  </form>`;
}

/** Red de empresa o universidad (802.1X, como eduroam): usuario, contraseña y dominio del certificado. */
function EnterpriseForm({ ssid, onCancel, onDone }) {
  const [f, setF] = useState({ eap: 'peap', identity: '', password: '', anonymous: '', domain: '' });
  const [show, setShow] = useState(false);
  const [more, setMore] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  // Actualización funcional: si un gestor de contraseñas rellena dos campos a la vez, no se pisan.
  const set = (k) => (e) => { const v = e.currentTarget.value; setF((x) => ({ ...x, [k]: v })); };
  const submit = async (e) => {
    e.preventDefault();
    setBusy(true);
    setError(null);
    const r = await deviceAction('network', '/connect-enterprise', { ssid, ...f }, `wifi:${ssid}`, false);
    setBusy(false);
    if (r.ok) onDone(); else setError(r.error.message);
  };
  return html`<form class="pw-form" onSubmit=${submit} onKeyDown=${(e) => e.stopPropagation()}>
    <div class="pw-title"><${Icon} name="shield" />«${ssid}» pide usuario y contraseña</div>
    <input class="input" placeholder=${ssid === 'eduroam' ? 'Usuario (ej.: nombre@universidad.es)' : 'Usuario'} value=${f.identity}
      onInput=${set('identity')} aria-label="Usuario" autocomplete="username" ref=${(el) => el && !el.dataset.f && (el.dataset.f = '1', el.focus())} />
    <div class="pw-row">
      <input class="input" type=${show ? 'text' : 'password'} placeholder="Contraseña" value=${f.password} onInput=${set('password')}
        aria-label="Contraseña" autocomplete="current-password" />
      <button type="button" class="btn small icon ghost" aria-label="Mostrar u ocultar la contraseña" onClick=${() => setShow(!show)}><${Icon} name="eye" /></button>
    </div>
    <input class="input" placeholder="Dominio del certificado (ej.: universidad.es)" value=${f.domain} onInput=${set('domain')}
      aria-label="Dominio del certificado" />
    ${!f.domain ? html`<div class="pw-hint"><${Icon} name="alert" />Recomendado: sin el dominio, una red falsa con el mismo nombre podría quedarse con tu contraseña. Te lo da tu universidad o empresa.</div>` : null}
    ${more ? html`<div class="pw-row">
        <select class="input select" value=${f.eap} onChange=${set('eap')} aria-label="Método"><option value="peap">PEAP (MSCHAPv2)</option><option value="ttls">TTLS (PAP)</option></select>
        <input class="input" placeholder="Identidad anónima (opcional)" value=${f.anonymous} onInput=${set('anonymous')} aria-label="Identidad anónima" />
      </div>` : html`<button type="button" class="btn small ghost dev-more" onClick=${() => setMore(true)}>Más opciones (método, identidad anónima)</button>`}
    ${error ? html`<div class="pw-error" role="alert">${error}</div>` : null}
    <div class="pw-actions">
      <button type="button" class="btn small" onClick=${onCancel}>Cancelar</button>
      <button class="btn small primary" disabled=${busy || !f.identity || !f.password}>${busy ? html`<span class="spinner small"></span>Conectando…` : 'Conectar'}</button>
    </div>
  </form>`;
}

export function NetworkPanel({ compact = false }) {
  const st = useStore(devicesStore, (s) => s.network);
  const busy = useStore(devicesStore, (s) => s.busy);
  const error = useStore(devicesStore, (s) => s.errors.network);
  const [ask, setAsk] = useState(null);
  const [scanning, setScanning] = useState(false);
  useEffect(() => { loadDevice('network'); }, []);
  if (!st) return html`<${Loading} error=${error} kind="network" />`;
  if (!st.available) return html`<${Unavailable} reason=${st.reason} />`;

  const scan = async () => { setScanning(true); await deviceAction('network', '/scan', {}); setScanning(false); };
  const choose = (net) => {
    if (net.in_use) return;
    if (net.enterprise && !net.saved) { setAsk({ ssid: net.ssid, enterprise: true }); return; }
    if (net.secure && !net.saved) setAsk({ ssid: net.ssid });
    else deviceAction('network', '/connect', { ssid: net.ssid }, `wifi:${net.ssid}`, `No se pudo conectar a «${net.ssid}»`);
  };
  const nets = compact ? st.networks.slice(0, 8) : st.networks;
  return html`<div class=${cx('dev-panel', compact && 'compact')}>
    <div class="dev-head">
      <${WifiBars} level=${st.enabled ? 3 : 0} />
      <div class="grow"><div class="t">Wi‑Fi</div><div class="s">${st.enabled ? (st.current ? `Conectado a ${st.current}` : 'Sin conectar') : 'Apagado'}</div></div>
      <${SimChip} st=${st} />
      <${Switch} on=${st.enabled} label="Wi‑Fi" onChange=${(on) => deviceAction('network', '/wifi', { on })} />
    </div>
    ${ask && ask.enterprise ? html`<${EnterpriseForm} ssid=${ask.ssid} onCancel=${() => setAsk(null)} onDone=${() => setAsk(null)} />`
      : ask ? html`<${PasswordForm} target=${ask} onCancel=${() => setAsk(null)} onDone=${() => setAsk(null)} />` : null}
    ${st.enabled ? html`
      <div class="dev-subhead"><span>Redes disponibles</span>
        <button class="btn small ghost" disabled=${scanning} onClick=${scan}><${Icon} name="refresh" />${scanning ? 'Buscando…' : 'Buscar'}</button></div>
      <div class="dev-list" role="list">
        ${nets.map((n) => {
          const working = busy[`wifi:${n.ssid}`];
          return html`<div class=${cx('dev-row', n.in_use && 'active')} role="listitem" key=${n.ssid}>
            <button class="dev-main" onClick=${() => choose(n)} disabled=${working} title=${n.in_use ? 'Conectada' : 'Conectar'}>
              <span class="ico"><${WifiBars} level=${signalLevel(n.signal)} locked=${n.secure} /></span>
              <span class="txt"><span class="name">${n.ssid}</span>
                <span class="meta">${working ? 'Conectando…' : n.in_use ? 'Conectada' : n.saved ? 'Guardada' : n.enterprise ? 'Empresarial (802.1X)' : n.secure ? 'Protegida' : 'Abierta'}</span></span>
              ${working ? html`<span class="spinner small"></span>` : null}
            </button>
            ${n.in_use ? html`<button class="btn small ghost" onClick=${() => deviceAction('network', '/disconnect')}>Desconectar</button>` : null}
            ${n.saved && !compact ? html`<button class="btn small ghost danger" onClick=${() => deviceAction('network', '/forget', { ssid: n.ssid })}>Olvidar</button>` : null}
          </div>`;
        })}
        ${!nets.length ? html`<div class="dev-empty small">No hay redes a la vista</div>` : null}
      </div>
      <button class="btn small ghost dev-more" onClick=${() => setAsk({ hidden: true })}><${Icon} name="plus" />Red oculta…</button>
      ${st.simulated ? html`<div class="dev-note">Simulación: la contraseña de las redes protegidas es «oscar1234».</div>` : null}
    ` : null}
  </div>`;
}

// --- Sonido --------------------------------------------------------------------------
function DeviceGroup({ title, kind, items }) {
  return html`<div class="dev-subhead"><span>${title}</span></div>
    <div class="dev-list" role="radiogroup" aria-label=${title}>
      ${items.map((d) => html`<div class=${cx('dev-row', d.default && 'active')} key=${d.id}>
        <button class="dev-main" role="radio" aria-checked=${d.default ? 'true' : 'false'}
          onClick=${() => !d.default && deviceAction('audio', '/default', { kind, id: d.id }, null, 'No se pudo cambiar el dispositivo')}>
          <span class="ico"><${Icon} name=${d.icon || (kind === 'input' ? 'mic' : 'volume')} /></span>
          <span class="txt"><span class="name">${d.name}</span><span class="meta">${d.default ? 'En uso' : 'Usar este'}</span></span>
          ${d.default ? html`<${Icon} name="check" class="dev-check" />` : null}
        </button>
      </div>`)}
    </div>`;
}

function VolumeRow({ kind, item, label, icon }) {
  return html`<div class="vol-row">
    <button class="btn small icon ghost" aria-label=${item.muted ? `Activar ${label}` : `Silenciar ${label}`}
      title=${item.muted ? 'Activar' : 'Silenciar'}
      onClick=${() => deviceAction('audio', '/mute', { kind, id: item.id, value: !item.muted })}>
      <${Icon} name=${item.muted ? (kind === 'input' ? 'mic' : 'volumeMute') : icon} /></button>
    <span class="vol-label">${label}</span>
    <${Slider} value=${item.muted ? 0 : item.volume} label=${`Volumen de ${label}`}
      onChange=${(v) => deviceAction('audio', '/volume', { kind, id: item.id, value: v })} />
    <span class="val">${item.muted ? 'silencio' : `${item.volume}%`}</span>
  </div>`;
}

export function AudioPanel({ compact = false }) {
  const st = useStore(devicesStore, (s) => s.audio);
  const error = useStore(devicesStore, (s) => s.errors.audio);
  useEffect(() => { loadDevice('audio'); }, []);
  if (!st) return html`<${Loading} error=${error} kind="audio" />`;
  if (!st.available) return html`<${Unavailable} reason=${st.reason} />`;
  const out = st.outputs.find((d) => d.default);
  const mic = st.inputs.find((d) => d.default);
  return html`<div class=${cx('dev-panel', compact && 'compact')}>
    <div class="dev-head"><${Icon} name="volume" /><div class="grow"><div class="t">Sonido</div>
      <div class="s">${out ? out.name : 'Sin salida'}</div></div><${SimChip} st=${st} /></div>
    ${out ? html`<${VolumeRow} kind="output" item=${out} label="Salida" icon="volume" />` : null}
    ${mic ? html`<${VolumeRow} kind="input" item=${mic} label="Micrófono" icon="mic" />` : null}
    <${DeviceGroup} title="Salida" kind="output" items=${st.outputs} />
    <${DeviceGroup} title="Entrada" kind="input" items=${st.inputs} />
    ${st.apps.length ? html`<div class="dev-subhead"><span>Volumen por aplicación</span></div>
      ${st.apps.map((a) => html`<${VolumeRow} key=${a.id} kind="app" item=${a} label=${a.name} icon="music" />`)}` : null}
  </div>`;
}

// --- Bluetooth -------------------------------------------------------------------------
export function BluetoothPanel({ compact = false }) {
  const st = useStore(devicesStore, (s) => s.bluetooth);
  const busy = useStore(devicesStore, (s) => s.busy);
  const error = useStore(devicesStore, (s) => s.errors.bluetooth);
  useEffect(() => { loadDevice('bluetooth'); }, []);
  useEffect(() => {  // mientras busca, se refresca la lista
    if (!st || !st.discovering) return undefined;
    const timer = setInterval(() => loadDevice('bluetooth'), 1500);
    return () => clearInterval(timer);
  }, [st && st.discovering]);
  if (!st) return html`<${Loading} error=${error} kind="bluetooth" />`;
  if (!st.available) return html`<${Unavailable} reason=${st.reason} />`;
  if (!st.adapter) return html`<${Unavailable} reason="Este equipo no tiene Bluetooth" />`;

  const act = (action, d) => deviceAction('bluetooth', '/device', { action, address: d.address }, `bt:${d.address}`,
    { pair: `No se pudo emparejar ${d.name}`, connect: `No se pudo conectar ${d.name}` }[action] || 'Bluetooth');
  const paired = st.devices.filter((d) => d.paired);
  const others = st.devices.filter((d) => !d.paired);
  const row = (d) => {
    const working = busy[`bt:${d.address}`];
    const status = working ? 'Un momento…' : d.connected ? 'Conectado' : d.paired ? 'Emparejado' : 'Disponible';
    return html`<div class=${cx('dev-row', d.connected && 'active')} key=${d.address}>
      <button class="dev-main" disabled=${working}
        onClick=${() => act(d.connected ? 'disconnect' : d.paired ? 'connect' : 'pair', d)}
        title=${d.connected ? 'Desconectar' : d.paired ? 'Conectar' : 'Emparejar'}>
        <span class="ico"><${Icon} name=${bluetoothIcon(d.icon)} /></span>
        <span class="txt"><span class="name">${d.name}</span>
          <span class="meta">${status}${d.battery != null ? ` · batería ${d.battery} %` : ''}</span></span>
        ${working ? html`<span class="spinner small"></span>` : null}
      </button>
      ${d.paired && !compact ? html`<button class="btn small ghost danger" onClick=${() => act('forget', d)}>Olvidar</button>` : null}
    </div>`;
  };
  return html`<div class=${cx('dev-panel', compact && 'compact')}>
    <div class="dev-head"><${Icon} name="bluetooth" /><div class="grow"><div class="t">Bluetooth</div>
      <div class="s">${!st.powered ? 'Apagado' : st.devices.some((d) => d.connected) ? `Conectado: ${st.devices.filter((d) => d.connected).map((d) => d.name).join(', ')}` : 'Encendido'}</div></div>
      <${SimChip} st=${st} />
      <${Switch} on=${st.powered} label="Bluetooth" onChange=${(on) => deviceAction('bluetooth', '/power', { on })} /></div>
    ${st.powered ? html`
      ${paired.length ? html`<div class="dev-subhead"><span>Mis dispositivos</span></div><div class="dev-list">${paired.map(row)}</div>` : null}
      <div class="dev-subhead"><span>Otros dispositivos</span>
        <button class="btn small ghost" onClick=${() => deviceAction('bluetooth', '/scan', { on: !st.discovering })}>
          ${st.discovering ? html`<span class="spinner small"></span>Buscando…` : html`<${Icon} name="search" />Buscar`}</button></div>
      <div class="dev-list">${others.map(row)}
        ${!others.length ? html`<div class="dev-empty small">${st.discovering ? 'Buscando dispositivos cercanos…' : 'Pulsa «Buscar» y pon el dispositivo en modo de emparejamiento.'}</div>` : null}</div>
    ` : null}
  </div>`;
}
