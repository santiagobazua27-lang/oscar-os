// Fase 2: la misma interfaz se reparte en varias superficies del compositor.
//   /?surface=topbar | dock | overlay | wallpaper   superficies wlr-layer-shell (anfitrión GTK)
//   /?surface=preview                               todas juntas en un navegador (con --compositor simulated)
//   /?app=files&view=…                              una app de Oscar como ventana propia del compositor
// Sin parámetros, el shell es una sola página que gestiona sus ventanas (fase 1, sesión cage).

// (En las pruebas con Node no hay «location» ni «window»: todo queda en el modo escritorio.)
const params = new URLSearchParams(typeof location !== 'undefined' ? location.search : '');

export const SURFACE = params.get('surface');
export const APP = params.get('app');
export const APP_PARAMS = Object.fromEntries(['view', 'query', 'section', 'path', 'select']
  .filter((k) => params.get(k)).map((k) => [k, params.get(k)]));
/** El compositor gestiona las ventanas: las órdenes van a oscard en lugar del gestor JS. */
export const REMOTE = Boolean(SURFACE || APP);

const handler = () => typeof window !== 'undefined' && window.webkit && window.webkit.messageHandlers && window.webkit.messageHandlers.oscar;
export const IN_HOST = Boolean(handler());

/** Mensaje al anfitrión GTK (sin efecto en un navegador normal). */
export function hostPost(msg) {
  const h = handler();
  if (h) h.postMessage(JSON.stringify(msg));
}

export function rectOf(el) {
  const r = el.getBoundingClientRect();
  return [Math.floor(r.left), Math.floor(r.top), Math.ceil(r.width), Math.ceil(r.height)];
}

let lastInput = '';
/** Zonas que reciben el puntero; el resto de la superficie deja pasar los clics a las ventanas. */
export function reportInput(rects) {
  const key = JSON.stringify(rects);
  if (key === lastInput) return;
  lastInput = key;
  hostPost({ type: 'input', rects });
}
