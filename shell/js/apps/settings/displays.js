// Ajustes → Pantallas: resolución, frecuencia, escala, giro y colocación de varias pantallas,
// con confirmación (se deshace solo a los 15 s) y la luz nocturna con horario.
import { cx, html, useEffect, useRef, useState } from '../../lib.js';
import { api } from '../../core/api.js';
import { onServerEvent } from '../../core/bus.js';
import { Icon } from '../../core/icons.js';
import { notify, notifyError } from '../../core/notify.js';
import { updateSettings } from '../../core/settings.js';
import { useStore } from '../../core/store.js';
import { uiStore } from '../../core/ui.js';
import { Loading, Range, Row, Select, ServiceBanner, Switch } from './ui.js';

const ROTATIONS = [{ value: 0, label: 'Normal' }, { value: 1, label: '90° (vertical)' }, { value: 2, label: '180° (al revés)' }, { value: 3, label: '270° (vertical)' }];
const RELATIONS = [{ value: 'right', label: 'A la derecha' }, { value: 'left', label: 'A la izquierda' }, { value: 'above', label: 'Encima' }, { value: 'below', label: 'Debajo' }];

const parseMode = (s) => { const m = /^(\d+)x(\d+)@([\d.]+)/.exec(s || ''); return m ? { w: +m[1], h: +m[2], r: +m[3] } : null; };
const modeKey = (w, h) => `${w}x${h}`;
const fmtRate = (r) => `${Math.round(r * 100) / 100} Hz`.replace('.', ',');
const fits = (n) => Math.abs(n - Math.round(n)) < 1e-6;
/** Escalas que encajan con una resolución (las mismas reglas que oscard). */
const validScales = (all, w, h) => all.filter((s) => fits(w / s) && fits(h / s));

function logical(d) {
  const m = parseMode(d.mode);
  let [w, h] = [m.w, m.h];
  if (d.transform === 1 || d.transform === 3) [w, h] = [h, w];
  return [Math.round(w / d.scale), Math.round(h / d.scale)];
}

function relationOf(m, primary) {
  if (!primary || m.name === primary.name) return 'right';
  const [pw, ph] = primary.logical || [primary.width, primary.height];
  const [w, h] = m.logical || [m.width, m.height];
  if (m.x >= primary.x + pw) return 'right';
  if (m.x + w <= primary.x) return 'left';
  if (m.y + h <= primary.y) return 'above';
  if (m.y >= primary.y + ph) return 'below';
  return 'right';
}

/** Posiciones a partir de «a la derecha / izquierda / encima / debajo» de la principal (en píxeles lógicos). */
export function computePositions(order, draft) {
  const enabled = order.filter((n) => draft[n].enabled);
  if (!enabled.length) return {};
  const primary = enabled[0];
  const [pw, ph] = logical(draft[primary]);
  const pos = { [primary]: [0, 0] };
  const edge = { right: pw, left: 0, above: 0, below: ph };
  for (const n of enabled.slice(1)) {
    const [w, h] = logical(draft[n]);
    const rel = draft[n].relation;
    if (rel === 'right') { pos[n] = [edge.right, 0]; edge.right += w; }
    else if (rel === 'left') { edge.left -= w; pos[n] = [edge.left, 0]; }
    else if (rel === 'above') { edge.above -= h; pos[n] = [0, edge.above]; }
    else { pos[n] = [0, edge.below]; edge.below += h; }
  }
  const minX = Math.min(...Object.values(pos).map((p) => p[0]));
  const minY = Math.min(...Object.values(pos).map((p) => p[1]));
  return Object.fromEntries(Object.entries(pos).map(([n, [x, y]]) => [n, [x - minX, y - minY]]));
}

function Arrangement({ order, draft, selected, onSelect }) {
  const positions = computePositions(order, draft);
  const boxes = order.filter((n) => positions[n]).map((n) => {
    const [w, h] = logical(draft[n]);
    return { n, x: positions[n][0], y: positions[n][1], w, h };
  });
  if (!boxes.length) return null;
  const W = Math.max(...boxes.map((b) => b.x + b.w));
  const H = Math.max(...boxes.map((b) => b.y + b.h));
  const k = Math.min(520 / W, 170 / H);
  return html`<div class="disp-arrange" style=${`height:${Math.round(H * k) + 24}px`}>
    <div class="disp-canvas" style=${`width:${Math.round(W * k)}px;height:${Math.round(H * k)}px`}>
      ${boxes.map((b, i) => html`<button key=${b.n} class=${cx('disp-box', selected === b.n && 'on')}
          style=${`left:${b.x * k}px;top:${b.y * k}px;width:${b.w * k - 4}px;height:${b.h * k - 4}px`}
          onClick=${() => onSelect(b.n)} title=${b.n}>
        <span class="num">${i + 1}</span><span class="nm">${b.n}</span></button>`)}
    </div>
  </div>`;
}

function NightLightSection({ s }) {
  const session = useStore(uiStore, (x) => x.session) || {};
  const backend = (session.nightlight || {}).backend || 'overlay';
  return html`<div class="group-title">Luz nocturna</div>
    <div class="group">
      <${Row} title="Luz nocturna" desc=${backend === 'hyprsunset' ? 'Colores más cálidos en toda la pantalla (hyprsunset) para cansar menos la vista de noche'
        : 'Colores más cálidos para cansar menos la vista de noche (filtro de Oscar; con hyprsunset en la sesión Hyprland se aplica a todo)'}>
        <${Switch} label="Luz nocturna" on=${s.nightLight} onChange=${(v) => updateSettings({ nightLight: v })} /><//>
      <${Row} title="Calidez" desc="Más a la izquierda, más anaranjada">
        <${Range} label="Calidez" value=${s.nightLightTemp} min=${2500} max=${6000} step=${100}
          format=${(v) => `${v} K`} onChange=${(v) => updateSettings({ nightLightTemp: v })} /><//>
      <${Row} title="Encender y apagar a una hora" desc="Se enciende y se apaga sola cada día; entre medias puedes cambiarla a mano">
        <${Switch} label="Programar la luz nocturna" on=${s.nightLightAuto} onChange=${(v) => updateSettings({ nightLightAuto: v })} /><//>
      ${s.nightLightAuto ? html`<${Row} title="Horario" desc="Desde — hasta (puede cruzar la medianoche)">
        <div class="time-range">
          <input class="input" type="time" value=${s.nightLightFrom} aria-label="Desde" onChange=${(e) => e.currentTarget.value && updateSettings({ nightLightFrom: e.currentTarget.value })} />
          <span>—</span>
          <input class="input" type="time" value=${s.nightLightTo} aria-label="Hasta" onChange=${(e) => e.currentTarget.value && updateSettings({ nightLightTo: e.currentTarget.value })} />
        </div><//>` : null}
    </div>`;
}

export function DisplaysPage({ s }) {
  const [state, setState] = useState(null);
  const [draft, setDraft] = useState(null);
  const [selected, setSelected] = useState(null);
  const [pending, setPending] = useState(null);   // segundos que quedan para deshacer
  const [busy, setBusy] = useState(false);
  const timer = useRef(null);

  const load = async () => {
    try {
      const st = await api.get('/api/displays');
      setState(st);
      if (!st.available) return;
      const primary = st.monitors.find((m) => m.enabled) || st.monitors[0];
      const d = {};
      for (const m of st.monitors) {
        d[m.name] = { enabled: m.enabled, mode: `${m.width}x${m.height}@${m.refresh}`, scale: m.scale, transform: m.transform,
          relation: relationOf(m, primary) };
      }
      setDraft(d);
      setSelected((cur) => cur || (primary && primary.name));
      if (!st.pending) setPending(null);
    } catch (err) { setState({ available: false, reason: err.message, monitors: [] }); }
  };
  useEffect(() => {
    load();
    const off = onServerEvent('displays.changed', (d) => {
      if (!d.pending) { clearInterval(timer.current); setPending(null); }
      if (d.reverted) notify({ title: 'Se deshizo el cambio de pantalla', body: 'Vuelve la configuración anterior.', kind: 'warn' });
      load();
    });
    return () => { off(); clearInterval(timer.current); };
  }, []);

  if (!state) return html`<h1>Pantallas</h1><${Loading} />`;
  const order = state.monitors.map((m) => m.name);
  const mon = state.monitors.find((m) => m.name === selected);
  const d = draft && selected ? draft[selected] : null;
  const set = (patch) => setDraft((x) => ({ ...x, [selected]: { ...x[selected], ...patch } }));
  const changed = draft && state.monitors.some((m) => {
    const x = draft[m.name];
    return x.enabled !== m.enabled || x.mode !== `${m.width}x${m.height}@${m.refresh}` || x.scale !== m.scale
      || x.transform !== m.transform || x.relation !== relationOf(m, state.monitors.find((y) => y.enabled));
  });

  const apply = async () => {
    setBusy(true);
    try {
      const positions = computePositions(order, draft);
      const monitors = Object.fromEntries(order.map((n) => [n, {
        enabled: draft[n].enabled, mode: draft[n].mode, scale: draft[n].scale, transform: draft[n].transform,
        position: positions[n] || [0, 0],
      }]));
      const st = await api.post('/api/displays/apply', { monitors });
      setState(st);
      let left = st.revert_seconds || 15;
      setPending(left);
      clearInterval(timer.current);
      timer.current = setInterval(() => {
        left -= 1;
        if (left > 0) setPending(left);
        else { clearInterval(timer.current); setPending(null); setTimeout(load, 600); }   // oscard ya lo deshizo
      }, 1000);
    } catch (err) { notifyError(err, 'No se pudo cambiar la pantalla'); } finally { setBusy(false); }
  };
  const keep = async () => {
    clearInterval(timer.current);
    try { await api.post('/api/displays/confirm'); setPending(null); notify({ title: 'Pantallas guardadas', kind: 'ok', timeout: 2500 }); load(); } catch (err) { notifyError(err, 'No se pudo guardar'); }
  };
  const undo = async () => {
    clearInterval(timer.current);
    try { await api.post('/api/displays/revert'); setPending(null); load(); } catch (err) { notifyError(err, 'No se pudo deshacer'); }
  };

  const modes = mon ? (mon.modes || []).map(parseMode).filter(Boolean) : [];
  const sizes = [...new Set(modes.map((m) => modeKey(m.w, m.h)))];
  const cur = d ? parseMode(d.mode) : null;
  const rates = cur ? modes.filter((m) => m.w === cur.w && m.h === cur.h).map((m) => m.r) : [];
  const enabledCount = draft ? Object.values(draft).filter((x) => x.enabled).length : 0;
  const isPrimary = draft && order.find((n) => draft[n].enabled) === selected;

  return html`<h1>Pantallas</h1>
    <p class="lead">Resolución, tamaño de las cosas en pantalla y cómo se colocan si tienes más de una.</p>
    <${ServiceBanner} state=${state} what="La sesión Hyprland" />
    ${pending !== null ? html`<div class="banner warn disp-confirm" role="alertdialog" aria-live="assertive">
        <${Icon} name="monitor" /><span class="grow"><b>¿Se ve bien?</b> Si no confirmas, se deshace en ${Math.max(0, pending)} s.</span>
        <button class="btn small" onClick=${undo}>Deshacer</button><button class="btn small primary" onClick=${keep}>Mantener</button>
      </div>` : null}
    ${state.available && draft ? html`
      ${state.monitors.length > 1 ? html`<${Arrangement} order=${order} draft=${draft} selected=${selected} onSelect=${setSelected} />` : null}
      ${state.monitors.length > 1 ? html`<div class="seg disp-tabs">${state.monitors.map((m, i) => html`<button key=${m.name}
          class=${cx(selected === m.name && 'on')} onClick=${() => setSelected(m.name)}>${i + 1}. ${m.description || m.name}</button>`)}</div>` : null}
      ${mon && d ? html`<div class="group">
        <${Row} title=${mon.description || mon.name} desc=${`${mon.name}${mon.make ? ` · ${mon.make} ${mon.model}` : ''}`}>
          <${Switch} label="Usar esta pantalla" on=${d.enabled} disabled=${d.enabled && enabledCount <= 1}
            onChange=${(v) => set({ enabled: v })} /><//>
        ${d.enabled ? html`
          <${Row} title="Resolución"><${Select} label="Resolución" value=${cur ? modeKey(cur.w, cur.h) : ''}
            options=${sizes.map((k) => ({ value: k, label: k.replace('x', ' × ') }))}
            onChange=${(v) => {
              const [w, h] = v.split('x').map(Number);
              const r = Math.max(...modes.filter((m) => m.w === w && m.h === h).map((m) => m.r));
              const ok = validScales(state.scales, w, h);
              set({ mode: `${w}x${h}@${r}`, scale: ok.includes(d.scale) ? d.scale : (ok.includes(1) ? 1 : ok[0]) });
            }} /><//>
          <${Row} title="Frecuencia" desc="Más hercios = movimiento más fluido"><${Select} label="Frecuencia" value=${cur ? String(cur.r) : ''}
            options=${rates.map((r) => ({ value: String(r), label: fmtRate(r) }))}
            onChange=${(v) => set({ mode: `${cur.w}x${cur.h}@${v}` })} /><//>
          <${Row} title="Tamaño (escala)" desc=${`Agranda textos y ventanas en pantallas con mucha resolución. Recomendado: ${Math.round(mon.suggested_scale * 100)} %`}>
            <${Select} label="Escala" value=${String(d.scale)} options=${validScales(state.scales, cur.w, cur.h).map((x) => ({ value: String(x), label: `${Math.round(x * 100)} %${x === mon.suggested_scale ? ' (recomendada)' : ''}` }))}
              onChange=${(v) => set({ scale: Number(v) })} /><//>
          <${Row} title="Giro"><${Select} label="Giro" value=${String(d.transform)} options=${ROTATIONS.map((r) => ({ value: String(r.value), label: r.label }))}
            onChange=${(v) => set({ transform: Number(v) })} /><//>
          ${state.monitors.length > 1 && !isPrimary ? html`<${Row} title="Posición" desc="Respecto a la pantalla 1">
            <${Select} label="Posición" value=${d.relation} options=${RELATIONS} onChange=${(v) => set({ relation: v })} /><//>` : null}` : null}
      </div>
      <div class="row-end"><button class="btn" disabled=${!changed || busy} onClick=${load}>Descartar</button>
        <button class="btn primary" disabled=${!changed || busy || pending !== null} onClick=${apply}><${Icon} name="check" />Aplicar</button></div>` : null}` : null}
    <${NightLightSection} s=${s} />`;
}
