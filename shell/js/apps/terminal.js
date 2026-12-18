// Terminal: xterm.js conectado a un PTY real de oscard por WebSocket.
import { html, useEffect, useRef, useState } from '../lib.js';
import { wsUrl } from '../core/api.js';
import { Icon } from '../core/icons.js';
import { settingsStore } from '../core/settings.js';
import { useStore } from '../core/store.js';
import { uiStore } from '../core/ui.js';
import { closeWindow } from '../wm/wm.js';

const THEME = {
  background: 'rgba(0,0,0,0)', foreground: '#e9ebf5', cursor: '#ff7a5c', cursorAccent: '#0b0f22',
  selectionBackground: 'rgba(124,108,255,0.38)',
  black: '#1b1f33', red: '#ff5d6c', green: '#3ad29f', yellow: '#f5c062', blue: '#6c8dff', magenta: '#c08cff', cyan: '#22c3b5', white: '#d8dbea',
  brightBlack: '#5b6283', brightRed: '#ff8794', brightGreen: '#6ee7bd', brightYellow: '#ffd88c', brightBlue: '#94adff', brightMagenta: '#d6b0ff', brightCyan: '#5fe0d3', brightWhite: '#ffffff',
};

export default function Terminal({ win, focused, setTitle }) {
  const session = useStore(uiStore, (s) => s.session);
  const reduceMotion = useStore(settingsStore, (s) => s.reduceMotion);
  const host = useRef();
  const termRef = useRef(null);
  const [state, setState] = useState(session && session.terminal && !session.terminal.available ? 'unavailable' : 'connecting');
  const [reason, setReason] = useState(session && session.terminal ? session.terminal.reason : '');
  const [exitCode, setExitCode] = useState(null);

  useEffect(() => { setTitle('Terminal'); }, []);

  useEffect(() => {
    if (state === 'unavailable') return undefined;
    let disposed = false;
    let ws;
    let term;
    let fit;
    let observer;
    (async () => {
      const [{ Terminal: XTerm }, { FitAddon }] = await Promise.all([import('../vendor/xterm.mjs'), import('../vendor/addon-fit.mjs')]);
      if (disposed) return;
      term = new XTerm({
        fontFamily: '"JetBrains Mono", "Cascadia Code", "Fira Code", "DejaVu Sans Mono", ui-monospace, monospace',
        fontSize: 13.5, lineHeight: 1.18, cursorBlink: !reduceMotion, cursorStyle: 'bar', allowTransparency: true,
        theme: THEME, scrollback: 5000,
      });
      fit = new FitAddon();
      term.loadAddon(fit);
      term.open(host.current);
      termRef.current = term;
      try { fit.fit(); } catch { /* aún sin tamaño */ }
      ws = new WebSocket(wsUrl(`/ws/terminal?cols=${term.cols}&rows=${term.rows}`));
      ws.binaryType = 'arraybuffer';
      ws.onmessage = (ev) => {
        if (typeof ev.data !== 'string') { term.write(new Uint8Array(ev.data)); return; }
        let msg;
        try { msg = JSON.parse(ev.data); } catch { return; }
        if (msg.t === 'ready') { setState('ready'); if (focused) term.focus(); }
        else if (msg.t === 'exit') { setExitCode(msg.code); setState('exited'); }
        else if (msg.t === 'unavailable') { setReason(msg.reason); setState('unavailable'); }
      };
      ws.onclose = () => { if (!disposed) setState((s) => (s === 'ready' || s === 'connecting' ? 'closed' : s)); };
      term.onData((d) => { if (ws.readyState === 1) ws.send(JSON.stringify({ t: 'i', d })); });
      term.onResize(({ cols, rows }) => { if (ws.readyState === 1) ws.send(JSON.stringify({ t: 'r', c: cols, r: rows })); });
      term.onTitleChange((t) => setTitle(t ? `${t} — Terminal` : 'Terminal'));
      observer = new ResizeObserver(() => { try { fit.fit(); } catch { /* ventana oculta */ } });
      observer.observe(host.current);
    })().catch((err) => { setReason(String(err)); setState('unavailable'); });
    return () => {
      disposed = true;
      if (observer) observer.disconnect();
      if (ws) ws.close();
      if (term) term.dispose();
    };
  }, []);

  useEffect(() => { if (focused && termRef.current) termRef.current.focus(); }, [focused]);

  if (state === 'unavailable') {
    return html`<div class="term-msg"><div class="box">
      <${Icon} name="code" />
      <h3>La terminal necesita Linux</h3>
      <p>${reason || 'Este sistema no ofrece pseudoterminales.'}</p>
      <p>En una sesión de Oscar OS sobre Linux, la terminal abre tu intérprete (<code>$SHELL</code>) en un PTY real.</p>
    </div></div>`;
  }
  return html`<div class="term-wrap" onClick=${() => termRef.current && termRef.current.focus()}>
    <div ref=${host} style="height:100%"></div>
    ${state === 'exited' || state === 'closed' ? html`<div class="banner warn" style="position:absolute;left:12px;right:12px;bottom:12px">
      <${Icon} name="info" /><span class="grow">${state === 'exited' ? `El proceso terminó (código ${exitCode ?? '—'}).` : 'Se perdió la conexión con oscard.'}</span>
      <button class="btn small" onClick=${() => closeWindow(win.id)}>Cerrar</button></div>` : null}
  </div>`;
}
