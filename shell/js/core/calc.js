// Calculadora segura para la barra de comandos (analizador descendente, sin eval).
// Admite + - * / % ^, paréntesis y decimales con punto o coma.

export function looksLikeMath(text) {
  const s = text.trim();
  return /^[\d\s+\-*/%^().,×÷]+$/.test(s) && /\d/.test(s) && /[+\-*/%^×÷]/.test(s.replace(/^[-\s]+/, ''));
}

export function evaluate(text) {
  const src = text.replace(/×/g, '*').replace(/÷/g, '/').replace(/,/g, '.');
  let pos = 0;
  const peek = () => { while (src[pos] === ' ') pos++; return src[pos]; };
  const eat = (ch) => { if (peek() === ch) { pos++; return true; } return false; };

  function number() {
    peek();
    const start = pos;
    while (pos < src.length && /[\d.]/.test(src[pos])) pos++;
    const s = src.slice(start, pos);
    if (!s || (s.match(/\./g) || []).length > 1) throw new Error('número');
    return parseFloat(s);
  }
  function primary() {
    if (eat('(')) { const v = expr(); if (!eat(')')) throw new Error(')'); return v; }
    if (eat('-')) return -primary();
    if (eat('+')) return primary();
    return number();
  }
  function power() {
    const b = primary();
    if (eat('^')) return b ** power();
    return b;
  }
  function term() {
    let v = power();
    for (;;) {
      if (eat('*')) v *= power();
      else if (eat('/')) v /= power();
      else if (eat('%')) v %= power();
      else return v;
    }
  }
  function expr() {
    let v = term();
    for (;;) {
      if (eat('+')) v += term();
      else if (eat('-')) v -= term();
      else return v;
    }
  }
  const value = expr();
  if (peek() !== undefined) throw new Error('sobrante');
  if (!Number.isFinite(value)) throw new Error('infinito');
  return value;
}

export function formatResult(v) {
  return new Intl.NumberFormat('es-ES', { maximumFractionDigits: 10 }).format(v);
}
