// Almacén de estado mínimo con suscripción y un hook para Preact.
import { useLayoutEffect, useRef, useState } from '../lib.js';

export function createStore(initial) {
  let state = initial;
  const subs = new Set();
  return {
    get: () => state,
    set(update) {
      const next = typeof update === 'function' ? update(state) : { ...state, ...update };
      if (next === state) return;
      state = next;
      subs.forEach((fn) => fn(state));
    },
    subscribe(fn) {
      subs.add(fn);
      return () => subs.delete(fn);
    },
  };
}

const shallowEqual = (a, b) => {
  if (Object.is(a, b)) return true;
  if (!a || !b || typeof a !== 'object' || typeof b !== 'object') return false;
  if (Array.isArray(a) !== Array.isArray(b)) return false;
  const ka = Object.keys(a);
  if (ka.length !== Object.keys(b).length) return false;
  return ka.every((k) => Object.is(a[k], b[k]));
};

// useStore(store, selector): vuelve a renderizar solo si cambia el valor seleccionado.
// Se suscribe en useLayoutEffect (justo tras dibujar, sin esperar a requestAnimationFrame,
// que se frena en pestañas o superficies en segundo plano) y vuelve a leer el estado al
// suscribirse: un cambio ocurrido entre el dibujado y la suscripción no se pierde.
export function useStore(store, selector = (s) => s) {
  const [, force] = useState(0);
  const selRef = useRef(selector);
  selRef.current = selector;
  const value = selector(store.get());
  const valRef = useRef(value);
  valRef.current = value;
  useLayoutEffect(() => {
    const check = (s) => {
      const next = selRef.current(s);
      if (!shallowEqual(next, valRef.current)) {
        valRef.current = next;
        force((n) => n + 1);
      }
    };
    const unsubscribe = store.subscribe(check);
    check(store.get());
    return unsubscribe;
  }, [store]);
  return value;
}
