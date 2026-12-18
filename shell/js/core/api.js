// Cliente de la API local de oscard (misma origen; la cookie de sesión viaja sola).

export class ApiError extends Error {
  constructor(status, code, message, detail) {
    super(message);
    this.status = status;
    this.code = code;
    this.detail = detail;
  }
}

async function request(method, path, body) {
  const opts = { method, credentials: 'same-origin', headers: {} };
  if (body !== undefined) {
    opts.headers['Content-Type'] = 'application/json';
    opts.body = JSON.stringify(body);
  }
  let res;
  try {
    res = await fetch(path, opts);
  } catch (err) {
    throw new ApiError(0, 'offline', 'No se pudo contactar con oscard', String(err));
  }
  const ctype = res.headers.get('Content-Type') || '';
  const data = ctype.includes('application/json') ? await res.json().catch(() => null) : null;
  if (!res.ok) {
    const e = (data && data.error) || {};
    throw new ApiError(res.status, e.code || `http_${res.status}`, e.message || `Error ${res.status}`, e.detail);
  }
  return data;
}

export const api = {
  get: (path) => request('GET', path),
  post: (path, body = {}) => request('POST', path, body),
  put: (path, body) => request('PUT', path, body),
};

export function qs(params) {
  const p = new URLSearchParams();
  for (const [k, v] of Object.entries(params)) {
    if (v !== undefined && v !== null && v !== '') p.set(k, String(v));
  }
  const s = p.toString();
  return s ? `?${s}` : '';
}

export function wsUrl(path) {
  return `${location.protocol === 'https:' ? 'wss' : 'ws'}://${location.host}${path}`;
}

// Canal de eventos con reconexión exponencial.
export function connectEvents(onEvent, onStatus) {
  let ws;
  let timer;
  let delay = 500;
  let closed = false;
  const open = () => {
    ws = new WebSocket(wsUrl('/ws/events'));
    ws.onopen = () => { delay = 500; onStatus && onStatus('online'); };
    ws.onmessage = (ev) => {
      try {
        const msg = JSON.parse(ev.data);
        onEvent(msg.type, msg.data);
      } catch (err) { console.warn('evento no válido', err); }
    };
    ws.onclose = () => {
      onStatus && onStatus('offline');
      if (!closed) timer = setTimeout(open, (delay = Math.min(delay * 2, 8000)));
    };
  };
  open();
  return () => { closed = true; clearTimeout(timer); ws && ws.close(); };
}
