// Re-exporta Preact + htm (vendorizado en js/vendor/preact-htm.js, sin paso de compilación).
export {
  h, html, render, Component, createContext,
  useState, useReducer, useEffect, useLayoutEffect, useRef, useMemo, useCallback, useContext, useErrorBoundary,
} from './vendor/preact-htm.js';

export const cx = (...parts) => parts.filter(Boolean).join(' ');
