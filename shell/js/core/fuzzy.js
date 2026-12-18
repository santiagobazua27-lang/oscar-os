// Búsqueda difusa sin acentos, con rangos para resaltar coincidencias.
// Trabaja sobre arrays de caracteres para que los índices coincidan con el texto original.

const base = (ch) => ch.normalize('NFD')[0].toLowerCase();

export function chars(text) {
  return Array.from(String(text || ''));
}

export function fuzzy(query, text) {
  const q = chars(query.trim()).map(base).filter((c) => c !== ' ');
  if (!q.length) return { score: 0, ranges: [] };
  const original = chars(text);
  const t = original.map(base);
  const joined = t.join('');
  const qs = q.join('');
  // 1) subcadena contigua (comparando sin espacios en la consulta solo si no hay coincidencia directa).
  //    Con 1–2 letras solo vale al principio de una palabra («aj» → «Ajustes», no «trabajo»).
  const atBoundary = (i) => i === 0 || /[\s\-_.(]/.test(t[i - 1]);
  const find = (needle) => {
    for (let p = joined.indexOf(needle); p >= 0; p = joined.indexOf(needle, p + 1)) {
      if (atBoundary(p)) return p;
    }
    return needle.length >= 3 ? joined.indexOf(needle) : -1;
  };
  const direct = chars(query.trim()).map(base).join('');
  let idx = find(direct);
  let len = direct.length;
  if (idx < 0) { idx = find(qs); len = qs.length; }
  if (idx >= 0) {
    // joined usa un carácter por elemento de t, así que idx es un índice válido de chars
    const boundary = idx === 0 || /[\s\-_.(]/.test(t[idx - 1]);
    return { score: 1000 - idx * 4 + (boundary ? 200 : 0) - (t.length - len), ranges: [[idx, idx + len]], direct: true };
  }
  // 2) subsecuencia
  let score = 0;
  let from = 0;
  let last = -2;
  const ranges = [];
  for (const c of q) {
    const found = t.indexOf(c, from);
    if (found < 0) return null;
    const boundary = found === 0 || /[\s\-_.(]/.test(t[found - 1]);
    if (found === last + 1 && ranges.length) {
      ranges[ranges.length - 1][1] = found + 1;
      score += 12;
    } else {
      ranges.push([found, found + 1]);
      score += boundary ? 10 : 1;
    }
    last = found;
    from = found + 1;
  }
  // Letras demasiado dispersas («aj» en «Ir al espacio de trabajo») no cuentan como coincidencia.
  if (last - ranges[0][0] > q.length * 4 + 2) return null;
  return { score: score - t.length * 0.5, ranges };
}

// Devuelve los elementos ordenados por relevancia: [{item, score, ranges, field}]
// El primer campo admite coincidencias difusas; los demás (palabras clave, resumen…)
// solo coincidencias contiguas, para no llenar la lista de resultados casuales.
export function rank(query, items, fields) {
  const out = [];
  for (const item of items) {
    let best = null;
    for (const [i, getter] of fields.entries()) {
      const value = getter(item);
      if (!value) continue;
      const m = fuzzy(query, value);
      if (m && i > 0 && !m.direct) continue;
      if (m && (!best || m.score - i * 150 > best.score)) {
        best = { item, score: m.score - i * 150, ranges: i === 0 ? m.ranges : [], field: i };
      }
    }
    if (best) out.push(best);
  }
  return out.sort((a, b) => b.score - a.score);
}
