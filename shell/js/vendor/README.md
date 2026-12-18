# Bibliotecas de terceros (vendorizadas)

Se copian tal cual desde npm para que el shell funcione sin paso de compilación ni red.

| Archivo | Paquete | Versión | Licencia |
|---|---|---|---|
| `preact-htm.js` | `htm/preact/standalone.module.js` (htm + Preact 10 + hooks) | htm 3.1.1 | Apache-2.0 (htm), MIT (Preact) |
| `xterm.mjs` | `@xterm/xterm` (`lib/xterm.mjs`) | 6.0.0 | MIT |
| `addon-fit.mjs` | `@xterm/addon-fit` (`lib/addon-fit.mjs`) | 0.11.0 | MIT |
| `../../css/vendor/xterm.css` | `@xterm/xterm` (`css/xterm.css`) | 6.0.0 | MIT |

Los textos de licencia están en `licenses/`. A los `.mjs` se les quitó solo el comentario
`sourceMappingURL`.

Para actualizarlas:

```bash
npm pack htm@3 @xterm/xterm @xterm/addon-fit   # o npm install en una carpeta temporal
```

y copia de nuevo los archivos indicados.
