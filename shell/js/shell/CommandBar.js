// Barra de comandos (Super+Espacio): apps, ventanas, acciones, calculadora y búsqueda en la Tienda.
import { cx, html, useEffect, useMemo, useRef, useState } from '../lib.js';
import { allApps, appsStore, findApp } from '../core/apps.js';
import { evaluate, formatResult, looksLikeMath } from '../core/calc.js';
import { chars, rank } from '../core/fuzzy.js';
import { Icon } from '../core/icons.js';
import { notify } from '../core/notify.js';
import { settingsStore, updateSettings } from '../core/settings.js';
import { useStore } from '../core/store.js';
import { closePanels, openPanel, uiStore } from '../core/ui.js';
import { AppIcon } from '../wm/Windows.js';
import { LAYOUTS, LAYOUT_ICONS, LAYOUT_LABELS } from '../wm/layout.js';
import { closeFocused, focusWindow, openApp, restoreWindow, setLayout, switchWorkspace, wmStore } from '../wm/wm.js';
import { requestPower } from './OscarMenu.js';
import { takeScreenshot } from '../core/shortcuts.js';

function actions() {
  const s = settingsStore.get();
  const session = uiStore.get().session;
  const list = [
    { id: 'theme', title: s.theme === 'dark' ? 'Cambiar a tema claro' : 'Cambiar a tema oscuro', icon: 'contrast',
      keywords: 'tema modo claro oscuro apariencia', run: () => updateSettings({ theme: s.theme === 'dark' ? 'light' : 'dark' }) },
    { id: 'dnd', title: s.doNotDisturb ? 'Desactivar «No molestar»' : 'Activar «No molestar»', icon: 'moon',
      keywords: 'notificaciones silencio no molestar', run: () => updateSettings({ doNotDisturb: !s.doNotDisturb }) },
    { id: 'night', title: s.nightLight ? 'Desactivar luz nocturna' : 'Activar luz nocturna', icon: 'sunset',
      keywords: 'luz nocturna cálida noche', run: () => updateSettings({ nightLight: !s.nightLight }) },
    { id: 'cc', title: 'Abrir el centro de control', icon: 'controls', keywords: 'wifi volumen brillo bluetooth', hint: 'Super+A', run: () => openPanel('control') },
    { id: 'shortcuts', title: 'Ver atajos de teclado', icon: 'keyboard', keywords: 'teclado ayuda combinaciones', hint: 'Super+F1', run: () => openPanel('shortcuts') },
    { id: 'appearance', title: 'Ajustes de apariencia', icon: 'sliders', keywords: 'fondo color acento transparencia desenfoque', run: () => openApp('settings', { section: 'appearance' }) },
    { id: 'updates', title: 'Buscar actualizaciones de apps', icon: 'refresh', keywords: 'actualizar tienda flatpak', run: () => openApp('store', { view: 'installed' }) },
    { id: 'sysupdates', title: 'Actualizar el sistema', icon: 'update', keywords: 'actualizar sistema paquetes packagekit apt dnf pacman', run: () => openApp('store', { view: 'system' }) },
    { id: 'welcome', title: 'Asistente de bienvenida', icon: 'hand', keywords: 'bienvenida primeros pasos configurar asistente', run: () => openApp('welcome') },
    { id: 'about', title: 'Acerca de Oscar OS', icon: 'info', keywords: 'versión sistema información', run: () => openApp('about') },
    { id: 'close', title: 'Cerrar la ventana activa', icon: 'close', keywords: 'cerrar ventana salir', hint: 'Super+Q', run: () => closeFocused() },
    { id: 'calendar', title: 'Ver el calendario', icon: 'calendar', keywords: 'calendario fecha mes día semana hoy', run: () => openPanel('calendar') },
    { id: 'clipboard', title: 'Historial del portapapeles', icon: 'paste', keywords: 'portapapeles copiar pegar historial clipboard', hint: 'Super+V', run: () => openPanel('clipboard') },
    { id: 'shot-full', title: 'Hacer una captura de pantalla', icon: 'screenshot', keywords: 'captura pantalla imprimir foto screenshot pantallazo', hint: 'Imprimir', run: () => takeScreenshot('full') },
    { id: 'shot-region', title: 'Capturar una zona de la pantalla', icon: 'screenshot', keywords: 'captura zona recorte seleccionar screenshot recortes', hint: 'Super+Mayús+S', run: () => takeScreenshot('region') },
    { id: 'shot-window', title: 'Capturar la ventana activa', icon: 'screenshot', keywords: 'captura ventana screenshot', hint: 'Alt+Imprimir', run: () => takeScreenshot('window') },
  ];
  for (let n = 1; n <= s.workspaces; n++) {
    list.push({ id: `ws${n}`, title: `Ir al espacio de trabajo ${n}`, icon: 'window', keywords: `espacio escritorio ${n}`, hint: `Super+${n}`, run: () => switchWorkspace(n) });
  }
  for (const l of LAYOUTS) {
    list.push({ id: `layout-${l}`, title: `Distribución: ${LAYOUT_LABELS[l]}`, icon: LAYOUT_ICONS[l], keywords: 'mosaico ventanas distribución layout', run: () => setLayout(l) });
  }
  if (session && session.session) {
    list.push({ id: 'logout', title: 'Cerrar sesión…', icon: 'logout', keywords: 'salir sesión', run: () => requestPower('logout') });
  }
  return list;
}

function Highlight({ text, ranges }) {
  if (!ranges || !ranges.length) return text;
  const cs = chars(text);
  const out = [];
  let pos = 0;
  ranges.forEach(([a, b], i) => {
    if (a > pos) out.push(cs.slice(pos, a).join(''));
    out.push(html`<mark key=${i}>${cs.slice(a, b).join('')}</mark>`);
    pos = b;
  });
  if (pos < cs.length) out.push(cs.slice(pos).join(''));
  return out;
}

export function CommandBar() {
  const panel = useStore(uiStore, (s) => s.panel);
  const initial = useStore(uiStore, (s) => s.commandQuery);
  if (panel !== 'command') return null;
  return html`<${CommandBarInner} initial=${initial} />`;
}

function CommandBarInner({ initial }) {
  const [query, setQuery] = useState(initial || '');
  const [sel, setSel] = useState(0);
  const inputRef = useRef();
  const listRef = useRef();
  const wm = useStore(wmStore, (s) => s.windows);
  useStore(appsStore, (s) => s.system);

  useEffect(() => { inputRef.current && inputRef.current.focus(); }, []);

  const groups = useMemo(() => {
    const q = query.trim();
    const out = [];
    const apps = allApps();
    const windows = wm.filter((w) => !w.closing);
    if (q && looksLikeMath(q)) {
      try {
        const value = evaluate(q);
        out.push({ title: 'Calculadora', items: [{ key: 'calc', kind: 'calc', title: `= ${formatResult(value)}`, sub: 'Intro para copiar el resultado', value }] });
      } catch { /* expresión incompleta */ }
    }
    if (!q) {
      out.push({ title: 'Aplicaciones', items: apps.map((a) => ({ key: `app:${a.id}`, kind: 'app', app: a, title: a.name, sub: a.summary || (a.kind === 'system' ? 'App del sistema' : '') })) });
      if (windows.length) {
        out.push({ title: 'Ventanas abiertas', items: windows.map((w) => ({ key: `win:${w.id}`, kind: 'window', win: w, title: w.title, sub: `Espacio ${w.ws}${w.minimized ? ' · minimizada' : ''}` })) });
      }
      return out;
    }
    const appHits = rank(q, apps, [(a) => a.name, (a) => (a.keywords || []).join(' '), (a) => a.summary, (a) => a.id]).slice(0, 8);
    if (appHits.length) {
      out.push({ title: 'Aplicaciones', items: appHits.map((h) => ({ key: `app:${h.item.id}`, kind: 'app', app: h.item, title: h.item.name, ranges: h.ranges, sub: h.item.summary || '' })) });
    }
    const winHits = rank(q, windows, [(w) => w.title, (w) => w.appId]).slice(0, 5);
    if (winHits.length) {
      out.push({ title: 'Ventanas abiertas', items: winHits.map((h) => ({ key: `win:${h.item.id}`, kind: 'window', win: h.item, title: h.item.title, ranges: h.ranges, sub: `Espacio ${h.item.ws}` })) });
    }
    const actHits = rank(q, actions(), [(a) => a.title, (a) => a.keywords]).slice(0, 6);
    if (actHits.length) {
      out.push({ title: 'Acciones', items: actHits.map((h) => ({ key: `act:${h.item.id}`, kind: 'action', action: h.item, title: h.item.title, ranges: h.ranges, hint: h.item.hint })) });
    }
    out.push({ title: 'Tienda', items: [{ key: 'store', kind: 'store', title: `Buscar «${q}» en la Tienda`, sub: 'Flathub y catálogo disponible' }] });
    return out;
  }, [query, wm]);

  const flat = groups.flatMap((g) => g.items);
  const current = Math.min(sel, Math.max(0, flat.length - 1));

  useEffect(() => { setSel(0); }, [query]);
  useEffect(() => {
    const el = listRef.current && listRef.current.querySelector('.cmd-item.selected');
    if (el) el.scrollIntoView({ block: 'nearest' });
  }, [current, groups]);

  const run = (item) => {
    if (!item) return;
    closePanels();
    if (item.kind === 'app') openApp(item.app.id);
    else if (item.kind === 'window') { if (item.win.minimized) restoreWindow(item.win.id); else focusWindow(item.win.id); }
    else if (item.kind === 'action') item.action.run();
    else if (item.kind === 'store') openApp('store', { view: 'search', query: query.trim() });
    else if (item.kind === 'calc') {
      const text = String(item.value);
      (navigator.clipboard ? navigator.clipboard.writeText(text) : Promise.reject())
        .then(() => notify({ title: 'Resultado copiado', body: formatResult(item.value), timeout: 2000 }))
        .catch(() => notify({ title: 'Resultado', body: formatResult(item.value), timeout: 4000 }));
    }
  };

  const onKey = (e) => {
    if (e.key === 'ArrowDown' || (e.key === 'Tab' && !e.shiftKey)) { e.preventDefault(); setSel((current + 1) % Math.max(1, flat.length)); }
    else if (e.key === 'ArrowUp' || (e.key === 'Tab' && e.shiftKey)) { e.preventDefault(); setSel((current - 1 + flat.length) % Math.max(1, flat.length)); }
    else if (e.key === 'Enter') { e.preventDefault(); run(flat[current]); }
  };

  let index = -1;
  return html`
    <div class="scrim" onPointerDown=${closePanels}></div>
    <div class="cmdbar glass" role="dialog" aria-label="Barra de comandos">
      <div class="cmd-input-row">
        <${Icon} name="search" />
        <input ref=${inputRef} class="cmd-input" value=${query} placeholder="Busca apps, ventanas y acciones…  (prueba «2+2»)"
          onInput=${(e) => setQuery(e.currentTarget.value)} onKeyDown=${onKey} aria-label="Buscar" spellcheck="false" autocomplete="off"
          role="combobox" aria-expanded="true" aria-controls="cmd-results" aria-activedescendant=${flat[current] ? `cmd-${current}` : undefined} />
      </div>
      <div class="cmd-results" id="cmd-results" ref=${listRef} role="listbox">
        ${flat.length === 0 ? html`<div class="cmd-empty">Sin resultados</div>` : groups.map((g) => html`
          <div key=${g.title}>
            <div class="cmd-group">${g.title}</div>
            ${g.items.map((item) => {
              index += 1;
              const i = index;
              return html`<div key=${item.key} id=${`cmd-${i}`} role="option" aria-selected=${i === current}
                  class=${cx('cmd-item', i === current && 'selected')} onMouseMove=${() => i !== current && setSel(i)} onClick=${() => run(item)}>
                <span class="ico">${item.kind === 'app' ? html`<${AppIcon} app=${item.app} />`
                  : item.kind === 'window' ? html`<${AppIcon} app=${findApp(item.win.appId)} />`
                  : item.kind === 'action' ? html`<${Icon} name=${item.action.icon} />`
                  : item.kind === 'calc' ? html`<${Icon} name="calculator" />` : html`<${Icon} name="sparkle" />`}</span>
                <span class="txt">
                  <div class=${cx('title', item.kind === 'calc' && 'cmd-calc')}><${Highlight} text=${item.title} ranges=${item.ranges} /></div>
                  ${item.sub ? html`<div class="sub">${item.sub}</div>` : null}
                </span>
                ${item.hint ? html`<span class="tag">${item.hint}</span>` : item.kind === 'app' && item.app.kind === 'system' ? html`<span class="tag">Sistema</span>` : null}
              </div>`;
            })}
          </div>`)}
      </div>
      <div class="cmd-footer"><span>↑↓ navegar</span><span>↵ abrir</span><span>Esc cerrar</span></div>
    </div>`;
}
