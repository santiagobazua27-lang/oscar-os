// Eventos de oscard para quien los necesite (apps y paneles), además de los que main.js ya reparte.
const subs = new Map();

/** Se suscribe a un tipo de evento del servidor. Devuelve la función para darse de baja. */
export function onServerEvent(type, fn) {
  if (!subs.has(type)) subs.set(type, new Set());
  subs.get(type).add(fn);
  return () => subs.get(type).delete(fn);
}

export function emitServerEvent(type, data) {
  const set = subs.get(type);
  if (!set) return;
  for (const fn of [...set]) {
    try { fn(data); } catch (err) { console.warn(`evento ${type}`, err); }
  }
}
