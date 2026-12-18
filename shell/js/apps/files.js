// Archivos: carpeta personal y unidades extraíbles (vía oscard, sin salir de ellas).
// Selección múltiple, copiar/cortar/pegar (portapapeles compartido entre ventanas), arrastrar,
// papelera con «Restaurar», memorias USB y «Abrir con…».
import { cx, html, useEffect, useRef, useState } from '../lib.js';
import { api, qs } from '../core/api.js';
import { onServerEvent } from '../core/bus.js';
import { fileJobsStore, jobPercent, jobTitle } from '../core/filejobs.js';
import { bytes, dateTime } from '../core/format.js';
import { Icon } from '../core/icons.js';
import { notify, notifyError } from '../core/notify.js';
import { useStore } from '../core/store.js';
import { showContextMenu, uiStore } from '../core/ui.js';

const KIND_ICON = { folder: 'folder', image: 'image', audio: 'music', video: 'video', archive: 'archive', pdf: 'pdf', document: 'text', code: 'code', text: 'text', file: 'file' };
const PREVIEWABLE = new Set(['text', 'code', 'image']);
const PLACE_ICON = { home: 'home', desktop: 'desktop', documents: 'documents', downloads: 'downloads', pictures: 'pictures', music: 'music', videos: 'videos', trash: 'trash' };
const DRAG_TYPE = 'application/x-oscar-files';

const join = (dir, name) => (dir === '/' ? `/${name}` : `${dir}/${name}`);
const contentUrl = (path) => `/api/files/content${qs({ path })}`;
const rootOf = (p) => (p.startsWith('drive:') ? p.split('/')[0] : 'home');
const parentOf = (p) => (p.startsWith('drive:') ? (p.includes('/') ? p.slice(0, p.lastIndexOf('/')) : p) : (p.slice(0, p.lastIndexOf('/')) || '/'));
const isRoot = (p) => p === '/' || (p.startsWith('drive:') && !p.includes('/'));
const plural = (n, one, many) => `${n} ${n === 1 ? one : many}`;

function FileIcon({ entry, dir, grid }) {
  const isImg = grid && entry.kind === 'image' && entry.size !== null && entry.size < 6 * 1024 * 1024;
  if (isImg) return html`<img class="thumb" src=${contentUrl(join(dir, entry.name))} alt="" loading="lazy" draggable="false" />`;
  return html`<span class=${cx('fi', `k-${entry.kind}`)}><${Icon} name=${KIND_ICON[entry.kind] || 'file'} /></span>`;
}

/** Diálogo «Abrir con…»: apps que declaran el tipo del archivo, y recordar la elección. */
function OpenWithDialog({ path, name, onClose }) {
  const [info, setInfo] = useState(null);
  const [error, setError] = useState(null);
  const [choice, setChoice] = useState(null);
  const [remember, setRemember] = useState(false);
  useEffect(() => {
    api.get(`/api/files/openwith${qs({ path })}`).then((r) => {
      setInfo(r);
      setChoice(r.default || (r.apps[0] && r.apps[0].id) || null);
    }).catch((err) => setError(err.message));
  }, [path]);
  const open = async () => {
    try {
      const res = await api.post('/api/files/openwith', { path, app: choice, remember });
      notify({ title: res.simulated ? `Simulado: se abriría con ${res.app}` : `Abriendo con ${res.app}`, body: name, timeout: 3000 });
      onClose();
    } catch (err) { notifyError(err, 'No se pudo abrir'); }
  };
  return html`<div class="dialog openwith" role="dialog" aria-label="Abrir con">
    <h3>Abrir «${name}» con…</h3>
    ${error ? html`<div class="banner error"><${Icon} name="alert" /><span class="grow">${error}</span></div>`
      : !info ? html`<div class="files-empty" style="min-height:120px"><div class="spinner"></div></div>`
      : !info.apps.length ? html`<p>No hay ninguna app instalada que diga abrir archivos de tipo <code>${info.content_type}</code>. Puedes buscar una en la Tienda.</p>`
      : html`<div class="ow-list" role="radiogroup" aria-label="Aplicaciones">
          ${info.apps.map((a) => html`<label key=${a.id} class=${cx('ow-item', choice === a.id && 'on')}>
            <input type="radio" name="ow" checked=${choice === a.id} onChange=${() => setChoice(a.id)} />
            ${a.icon ? html`<img src=${a.icon} alt="" />` : html`<span class="ow-ico"><${Icon} name="apps" /></span>`}
            <span class="grow">${a.name}</span>${a.default ? html`<span class="chip">Predeterminada</span>` : null}
          </label>`)}
        </div>
        <label class="ow-remember"><input type="checkbox" checked=${remember} onChange=${(e) => setRemember(e.currentTarget.checked)} />
          Usar siempre para ${info.description || info.content_type}</label>
        ${info.simulated ? html`<p class="hint"><span class="sim-chip">Simulado</span> En este equipo no hay apps del sistema: la lista es de prueba.</p>` : null}`}
    <div class="row"><button class="btn" onClick=${onClose}>Cancelar</button>
      <button class="btn primary" disabled=${!choice} onClick=${open}>Abrir</button></div>
  </div>`;
}

export default function Files({ win, setTitle }) {
  const session = useStore(uiStore, (s) => s.session);
  const jobs = useStore(fileJobsStore, (s) => Object.values(s.jobs).filter((j) => j.state === 'running'));
  const [places, setPlaces] = useState([]);
  const [drives, setDrives] = useState({ drives: [] });
  const [path, setPath] = useState((win.props && win.props.path) || '/');
  const [back, setBack] = useState([]);
  const [fwd, setFwd] = useState([]);
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);
  const [loading, setLoading] = useState(false);
  const [sel, setSel] = useState([]);
  const [anchor, setAnchor] = useState(null);
  const [view, setView] = useState('grid');
  const [hidden, setHidden] = useState(false);
  const [filter, setFilter] = useState('');
  const [renaming, setRenaming] = useState(null);
  const [preview, setPreview] = useState(null);
  const [dialog, setDialog] = useState(null);
  const [clip, setClip] = useState({ op: null, paths: [], count: 0 });
  const [dropOn, setDropOn] = useState(null);
  const rootRef = useRef();
  const pathRef = useRef(path);
  pathRef.current = path;
  const linux = session && session.platform === 'linux';

  const load = async (p = path, keepSel = false) => {
    setLoading(true);
    try {
      const res = await api.get(`/api/files/list${qs({ path: p, hidden: hidden ? 1 : undefined })}`);
      if (p !== pathRef.current) return;
      setData(res);
      setError(null);
      if (keepSel) setSel((s) => s.filter((n) => res.entries.some((e) => e.name === n)));
    } catch (err) {
      setError(err.message);
      if (err.code === 'drive_gone' && p.startsWith('drive:')) setPath('/');
    } finally {
      setLoading(false);
    }
  };
  const loadPlaces = () => api.get('/api/files/places').then((r) => setPlaces(r.places)).catch(() => {});
  const loadDrives = () => api.get('/api/drives').then(setDrives).catch(() => setDrives({ drives: [] }));

  useEffect(() => {
    loadPlaces();
    loadDrives();
    api.get('/api/files/clipboard').then(setClip).catch(() => {});
    const offs = [
      onServerEvent('files.changed', (d) => {
        const current = pathRef.current;
        if ((d.dirs || []).includes(current) || (d.trash && current.includes('Trash'))) load(current, true);
        if (d.trash) loadPlaces();
      }),
      onServerEvent('files.clipboard', setClip),
      onServerEvent('drives.changed', () => {
        loadDrives();
        if (pathRef.current.startsWith('drive:')) load(pathRef.current, true);
      }),
    ];
    return () => offs.forEach((off) => off());
  }, []);
  useEffect(() => {
    const select = win.props && win.props.select;
    load(path).then(() => { if (select && path === (win.props && win.props.path)) setSel([select]); });
    setSel([]);
    setPreview(null);
  }, [path, hidden]);
  useEffect(() => {  // otra parte de Oscar pide abrir una carpeta en esta ventana
    if (win.props && win.props.path && win.props.path !== pathRef.current) go(win.props.path);
  }, [win.props && win.props.path, win.props && win.props._rev]);
  useEffect(() => {
    const crumbs = data ? data.breadcrumbs : [];
    const label = crumbs.length ? crumbs[crumbs.length - 1].label : 'Carpeta personal';
    setTitle(`${crumbs.length === 1 && crumbs[0].path === '/' ? 'Carpeta personal' : label} — Archivos`);
  }, [data]);

  const go = (p) => {
    if (p === pathRef.current) return;
    setBack((b) => [...b, pathRef.current]);
    setFwd([]);
    setPath(p);
    setFilter('');
  };
  const goBack = () => { if (!back.length) return; setFwd((f) => [path, ...f]); setPath(back[back.length - 1]); setBack((b) => b.slice(0, -1)); };
  const goFwd = () => { if (!fwd.length) return; setBack((b) => [...b, path]); setPath(fwd[0]); setFwd((f) => f.slice(1)); };
  const goUp = () => { if (!isRoot(path)) go(parentOf(path)); };

  const inTrash = Boolean(data && data.trash);
  const entries = (data ? data.entries : []).filter((en) => !filter || en.name.toLowerCase().includes(filter.toLowerCase()));
  const selected = entries.filter((en) => sel.includes(en.name));
  const single = selected.length === 1 ? selected[0] : null;
  const pathsOf = (list) => list.map((en) => join(path, en.name));

  // --- acciones ------------------------------------------------------------------
  const openEntry = async (entry) => {
    const p = join(path, entry.name);
    if (entry.dir) return go(p);
    if (PREVIEWABLE.has(entry.kind)) return showPreview(entry);
    if (linux) return openExternal(entry);
    if (session && session.dev) return setDialog({ type: 'openwith', entry });
    notify({ title: 'Sin vista previa', body: `No hay vista previa para «${entry.name}» y abrir apps externas solo está disponible en Linux.`, kind: 'warn' });
  };

  const showPreview = async (entry) => {
    const p = join(path, entry.name);
    if (entry.kind === 'image') return setPreview({ entry, url: contentUrl(p) });
    try {
      const res = await api.get(contentUrl(p));
      setPreview({ entry, text: res.text, truncated: res.truncated });
    } catch (err) { notifyError(err, 'No se pudo abrir la vista previa'); }
  };

  const openExternal = async (entry) => {
    try {
      await api.post('/api/files/open', { path: join(path, entry.name) });
      notify({ title: `Abriendo ${entry.name}`, body: 'Con la aplicación predeterminada del sistema', timeout: 2500 });
    } catch (err) { notifyError(err, 'No se pudo abrir'); }
  };

  const doRename = async (entry, name) => {
    setRenaming(null);
    if (!name || name === entry.name) return;
    try {
      await api.post('/api/files/rename', { path: join(path, entry.name), name });
      setSel([name]);
      load();
    } catch (err) { notifyError(err, 'No se pudo renombrar'); }
  };

  const doTrash = async (list) => {
    setDialog(null);
    let done = 0;
    for (const entry of list) {
      try {
        await api.post('/api/files/trash', { path: join(path, entry.name) });
        done += 1;
      } catch (err) { notifyError(err, `No se pudo mover «${entry.name}» a la papelera`); }
    }
    if (done) notify({ title: 'Movido a la papelera', body: done === 1 ? list[0].name : plural(done, 'elemento', 'elementos'), timeout: 2500 });
    setSel([]);
    setPreview(null);
    load();
    loadPlaces();
  };

  const doRestore = async (list) => {
    let last = null;
    for (const entry of list) {
      try { last = await api.post('/api/files/trash/restore', { path: join(path, entry.name) }); } catch (err) { notifyError(err, `No se pudo restaurar «${entry.name}»`); }
    }
    if (last) {
      notify({ title: 'Restaurado', body: list.length === 1 ? `«${list[0].name}» volvió a su carpeta` : `${plural(list.length, 'elemento', 'elementos')} volvieron a su sitio`,
        kind: 'ok', actions: [{ label: 'Ver', intent: { type: 'open-path', path: parentOf(last.path) } }] });
    }
    setSel([]);
    load();
  };

  const doDeleteForever = async (list) => {
    setDialog(null);
    for (const entry of list) {
      try { await api.post('/api/files/trash/delete', { path: join(path, entry.name) }); } catch (err) { notifyError(err, `No se pudo eliminar «${entry.name}»`); }
    }
    setSel([]);
    load();
  };

  const doEmptyTrash = async () => {
    setDialog(null);
    try {
      const res = await api.post('/api/files/trash/empty');
      notify({ title: 'Papelera vaciada', body: plural(res.deleted, 'elemento eliminado', 'elementos eliminados'), kind: 'ok', timeout: 3000 });
      load();
    } catch (err) { notifyError(err, 'No se pudo vaciar la papelera'); }
  };

  const doMkdir = async (name) => {
    setDialog(null);
    if (!name) return;
    try {
      await api.post('/api/files/mkdir', { path, name });
      await load();
      setSel([name]);
    } catch (err) { notifyError(err, 'No se pudo crear la carpeta'); }
  };

  const setClipboard = async (op, list) => {
    if (!list.length) return;
    try {
      setClip(await api.post('/api/files/clipboard', { op, paths: pathsOf(list) }));
      notify({ title: op === 'cut' ? 'Listo para mover' : 'Copiado', body: `${list.length === 1 ? `«${list[0].name}»` : plural(list.length, 'elemento', 'elementos')}: pégalo con Ctrl+V en otra carpeta`, timeout: 2500 });
    } catch (err) { notifyError(err, 'No se pudo copiar'); }
  };

  const transfer = async (op, paths, dest) => {
    try {
      await api.post('/api/files/jobs', { op, paths, dest });
      return true;
    } catch (err) {
      notifyError(err, op === 'copy' ? 'No se pudo copiar' : 'No se pudo mover');
      return false;
    }
  };

  const paste = async (dest = path) => {
    if (!clip.count) return;
    const ok = await transfer(clip.op === 'cut' ? 'move' : 'copy', clip.paths, dest);
    if (ok && clip.op === 'cut') api.post('/api/files/clipboard', { op: null }).then(setClip).catch(() => {});
  };

  const openDrive = async (d) => {
    if (d.kind === 'encrypted') return notify({ title: 'Unidad cifrada', body: 'Las unidades cifradas aún no se pueden abrir desde Oscar.', kind: 'warn' });
    try {
      const res = d.mounted ? d : await api.post(`/api/drives/${encodeURIComponent(d.id)}/mount`);
      loadDrives();
      if (res.path) go(res.path);
    } catch (err) { notifyError(err, `No se pudo abrir «${d.label}»`); }
  };

  const ejectDrive = async (d) => {
    try {
      if (pathRef.current.startsWith(`drive:${d.id}`)) go('/');
      await api.post(`/api/drives/${encodeURIComponent(d.id)}/unmount`, { eject: true });
      loadDrives();
    } catch (err) { notifyError(err, `No se pudo expulsar «${d.label}»`); }
  };

  // --- selección -------------------------------------------------------------------
  const clickEntry = (e, entry, index) => {
    if (e.ctrlKey || e.metaKey) {
      setSel((s) => (s.includes(entry.name) ? s.filter((n) => n !== entry.name) : [...s, entry.name]));
      setAnchor(index);
    } else if (e.shiftKey && anchor !== null) {
      const [a, b] = [Math.min(anchor, index), Math.max(anchor, index)];
      setSel(entries.slice(a, b + 1).map((en) => en.name));
    } else {
      setSel([entry.name]);
      setAnchor(index);
    }
  };

  // --- arrastrar y soltar ----------------------------------------------------------
  const dragStart = (e, entry) => {
    const list = sel.includes(entry.name) ? selected : [entry];
    if (!sel.includes(entry.name)) setSel([entry.name]);
    e.dataTransfer.setData(DRAG_TYPE, JSON.stringify(pathsOf(list)));
    e.dataTransfer.setData('text/plain', list.map((en) => en.name).join('\n'));
    e.dataTransfer.effectAllowed = 'copyMove';
  };
  const dropProps = (dest, key) => ({
    onDragOver: (e) => {
      if (!e.dataTransfer.types.includes(DRAG_TYPE)) return;
      e.preventDefault();
      e.dataTransfer.dropEffect = e.ctrlKey || rootOf(dest) !== rootOf(path) ? 'copy' : 'move';
      if (dropOn !== key) setDropOn(key);
    },
    onDragLeave: () => setDropOn((k) => (k === key ? null : k)),
    onDrop: (e) => {
      setDropOn(null);
      const raw = e.dataTransfer.getData(DRAG_TYPE);
      if (!raw) return;
      e.preventDefault();
      const paths = JSON.parse(raw).filter((p) => p !== dest);
      if (!paths.length) return;
      // Como en otros gestores: dentro de la misma unidad se mueve; a otra unidad (o con Ctrl), se copia.
      const op = e.ctrlKey || rootOf(paths[0]) !== rootOf(dest) ? 'copy' : 'move';
      transfer(op, paths, dest);
    },
  });

  // --- menús ------------------------------------------------------------------------
  const entryMenu = (e, entry) => {
    e.preventDefault();
    e.stopPropagation();
    const list = sel.includes(entry.name) ? selected : [entry];
    if (!sel.includes(entry.name)) setSel([entry.name]);
    const many = list.length > 1;
    const items = [];
    if (inTrash) {
      items.push({ label: many ? `Restaurar ${list.length} elementos` : 'Restaurar', icon: 'undo', action: () => doRestore(list) });
      items.push({ label: 'Eliminar definitivamente', icon: 'trash', danger: true, action: () => setDialog({ type: 'forever', list }) });
      return showContextMenu(e.clientX, e.clientY, items);
    }
    if (!many) {
      items.push({ label: entry.dir ? 'Abrir' : 'Abrir / vista previa', icon: entry.dir ? 'folder' : 'eye', action: () => openEntry(entry) });
      if (!entry.dir && linux) items.push({ label: 'Abrir con la app predeterminada', icon: 'external', action: () => openExternal(entry) });
      if (!entry.dir && (linux || (session && session.dev))) items.push({ label: 'Abrir con…', icon: 'apps', action: () => setDialog({ type: 'openwith', entry }) });
    }
    items.push({ label: 'Cortar', icon: 'cut', action: () => setClipboard('cut', list) });
    items.push({ label: 'Copiar', icon: 'copy', action: () => setClipboard('copy', list) });
    if (!many && entry.dir && clip.count) items.push({ label: `Pegar dentro (${clip.count})`, icon: 'paste', action: () => paste(join(path, entry.name)) });
    if (!many) items.push({ label: 'Renombrar', icon: 'edit', action: () => setRenaming(entry.name) });
    if (!many) items.push({ label: 'Copiar ruta', icon: 'link', action: () => navigator.clipboard && navigator.clipboard.writeText(path.startsWith('drive:') ? join(path, entry.name) : `~${join(path, entry.name)}`) });
    items.push({ label: many ? `Mover ${list.length} a la papelera` : 'Mover a la papelera', icon: 'trash', danger: true, action: () => setDialog({ type: 'trash', list }) });
    showContextMenu(e.clientX, e.clientY, items);
  };

  const backgroundMenu = (e) => {
    if (e.target.closest('.file-tile, tr')) return;
    e.preventDefault();
    setSel([]);
    const items = [];
    if (inTrash) {
      items.push({ label: 'Vaciar papelera', icon: 'trash', danger: true, disabled: !entries.length, action: () => setDialog({ type: 'empty' }) });
    } else {
      items.push({ label: 'Nueva carpeta', icon: 'plus', action: () => setDialog({ type: 'mkdir' }) });
      items.push({ label: clip.count ? `Pegar (${clip.count})` : 'Pegar', icon: 'paste', disabled: !clip.count, action: () => paste() });
    }
    items.push({ label: 'Seleccionar todo', icon: 'check', disabled: !entries.length, action: () => setSel(entries.map((en) => en.name)) });
    items.push({ label: hidden ? 'Ocultar archivos ocultos' : 'Mostrar archivos ocultos', icon: 'eye', action: () => setHidden(!hidden) });
    showContextMenu(e.clientX, e.clientY, items);
  };

  const onKey = (e) => {
    if (renaming || dialog || e.target.tagName === 'INPUT') return;
    const ctrl = e.ctrlKey || e.metaKey;
    const k = e.key.toLowerCase();
    if (ctrl && k === 'a') { e.preventDefault(); setSel(entries.map((en) => en.name)); }
    else if (ctrl && k === 'c' && !inTrash) { e.preventDefault(); setClipboard('copy', selected); }
    else if (ctrl && k === 'x' && !inTrash) { e.preventDefault(); setClipboard('cut', selected); }
    else if (ctrl && k === 'v' && !inTrash) { e.preventDefault(); paste(); }
    else if (e.key === 'Escape' && sel.length) { e.preventDefault(); setSel([]); }
    else if (e.key === 'Backspace' || (e.altKey && e.key === 'ArrowUp')) { e.preventDefault(); goUp(); }
    else if (e.key === 'Enter' && single) { e.preventDefault(); openEntry(single); }
    else if (e.key === 'F2' && single && !inTrash) { e.preventDefault(); setRenaming(single.name); }
    else if (e.key === 'Delete' && selected.length) { e.preventDefault(); setDialog({ type: inTrash ? 'forever' : 'trash', list: selected }); }
    else if (e.key === ' ' && single && PREVIEWABLE.has(single.kind)) { e.preventDefault(); showPreview(single); }
    else if (['ArrowRight', 'ArrowDown', 'ArrowLeft', 'ArrowUp'].includes(e.key) && entries.length) {
      e.preventDefault();
      const i = entries.findIndex((en) => en.name === sel[sel.length - 1]);
      const step = e.key === 'ArrowRight' || e.key === 'ArrowDown' ? 1 : -1;
      const next = Math.min(entries.length - 1, Math.max(0, i + step));
      setSel([entries[next].name]);
      setAnchor(next);
    }
  };

  const nameCell = (entry) => (renaming === entry.name
    ? html`<input class="rename-input" value=${entry.name} ref=${(el) => el && !el.dataset.f && (el.dataset.f = '1', el.focus(), el.select())}
        onKeyDown=${(e) => { e.stopPropagation(); if (e.key === 'Enter') doRename(entry, e.currentTarget.value.trim()); if (e.key === 'Escape') setRenaming(null); }}
        onBlur=${(e) => doRename(entry, e.currentTarget.value.trim())} onClick=${(e) => e.stopPropagation()} />`
    : html`<span class="name" title=${entry.name}>${entry.name}</span>`);

  const origin = (entry) => (data && data.trash && data.trash[entry.name]) || {};
  const cutSet = new Set(clip.op === 'cut' ? clip.paths : []);
  const tileProps = (en, i) => ({
    key: en.name, draggable: renaming !== en.name, role: 'option', 'aria-selected': sel.includes(en.name),
    onClick: (e) => clickEntry(e, en, i), onDblClick: () => openEntry(en), onContextMenu: (e) => entryMenu(e, en),
    onDragStart: (e) => dragStart(e, en), title: inTrash && origin(en).where ? `Estaba en ${origin(en).where}` : undefined,
    ...(en.dir && !inTrash ? dropProps(join(path, en.name), `e:${en.name}`) : {}),
  });

  const sideDrop = (p, key) => (p && !p.includes('Trash') ? dropProps(p, key) : {});
  const crumbs = data ? data.breadcrumbs : [{ label: 'Inicio', path: '/' }];

  return html`<div class="app-split" ref=${rootRef} tabindex="0" onKeyDown=${onKey} style="outline:none">
    <aside class="app-side" aria-label="Lugares">
      <div class="side-title">Lugares</div>
      ${places.map((p) => html`<button class=${cx('side-item', path === p.path && 'active', dropOn === `p:${p.id}` && 'drop')}
          onClick=${() => go(p.path)} ...${sideDrop(p.path, `p:${p.id}`)}>
        <${Icon} name=${PLACE_ICON[p.icon] || 'folder'} />${p.label}</button>`)}
      ${drives.drives.length ? html`<div class="side-title">Unidades${drives.simulated ? html` <span class="sim-chip" title="No hay UDisks2 en este equipo: es una memoria de prueba">simulada</span>` : null}</div>` : null}
      ${drives.drives.map((d) => html`<div key=${d.id} class=${cx('side-drive', d.path && path.startsWith(d.path) && 'active')}>
        <button class=${cx('side-item', d.path && rootOf(path) === d.path && 'active', dropOn === `d:${d.id}` && 'drop')}
            title=${`${d.label}${d.size_label ? ` · ${d.size_label}` : ''}${d.fs ? ` · ${d.fs}` : ''}${d.mounted ? '' : ' · sin montar'}`}
            onClick=${() => openDrive(d)} ...${d.path ? sideDrop(d.path, `d:${d.id}`) : {}}>
          <${Icon} name=${d.kind === 'encrypted' ? 'lock' : (d.removable ? 'usb' : 'drive')} /><span class="grow ell">${d.label}</span>
        </button>
        ${d.mounted && d.can_eject ? html`<button class="btn small icon ghost eject" title="Expulsar con seguridad" aria-label=${`Expulsar ${d.label}`}
          onClick=${() => ejectDrive(d)}><${Icon} name="eject" /></button>` : null}
      </div>`)}
    </aside>
    <section class="app-main">
      <div class="toolbar">
        <button class="btn small icon ghost" title="Atrás" aria-label="Atrás" disabled=${!back.length} onClick=${goBack}><${Icon} name="arrowLeft" /></button>
        <button class="btn small icon ghost" title="Adelante" aria-label="Adelante" disabled=${!fwd.length} onClick=${goFwd}><${Icon} name="arrowRight" /></button>
        <button class="btn small icon ghost" title="Subir (Retroceso)" aria-label="Carpeta superior" disabled=${isRoot(path)} onClick=${goUp}><${Icon} name="arrowUp" /></button>
        <nav class="crumbs grow" aria-label="Ruta">
          ${crumbs.map((c, i) => html`
            ${i ? html`<${Icon} name="chevronRight" class="crumb-sep" />` : null}
            <button class=${cx('crumb', dropOn === `c:${c.path}` && 'drop')} onClick=${() => go(c.path)} ...${i < crumbs.length - 1 && !inTrash ? dropProps(c.path, `c:${c.path}`) : {}}>${c.label}</button>`)}
        </nav>
        <label class="search-field" style="width:150px"><${Icon} name="search" />
          <input class="input" placeholder="Filtrar" value=${filter} onInput=${(e) => setFilter(e.currentTarget.value)} aria-label="Filtrar archivos" /></label>
        <div class="seg" role="group" aria-label="Vista">
          <button class=${cx(view === 'grid' && 'on')} title="Cuadrícula" aria-label="Vista en cuadrícula" onClick=${() => setView('grid')}><${Icon} name="gridView" class="" /></button>
          <button class=${cx(view === 'list' && 'on')} title="Lista" aria-label="Vista en lista" onClick=${() => setView('list')}><${Icon} name="list" /></button>
        </div>
        <button class=${cx('btn small icon', hidden ? '' : 'ghost')} title=${hidden ? 'Ocultar archivos ocultos' : 'Mostrar archivos ocultos'}
          aria-pressed=${hidden} onClick=${() => setHidden(!hidden)}><${Icon} name="eye" /></button>
        ${clip.count && !inTrash ? html`<button class="btn small" title=${`Pegar aquí (${clip.op === 'cut' ? 'mover' : 'copiar'})`} onClick=${() => paste()}>
          <${Icon} name="paste" /><span class="lbl">Pegar ${clip.count}</span></button>` : null}
        ${inTrash ? html`<button class="btn small" disabled=${!entries.length} onClick=${() => setDialog({ type: 'empty' })}><${Icon} name="trash" /><span class="lbl">Vaciar</span></button>`
          : html`<button class="btn small" title="Nueva carpeta" onClick=${() => setDialog({ type: 'mkdir' })}><${Icon} name="plus" /><span class="lbl">Carpeta</span></button>`}
      </div>
      ${session && session.dev && !path.startsWith('drive:') ? html`<div class="banner info"><${Icon} name="info" /><span class="grow">Modo desarrollo: estás viendo la carpeta de pruebas <code>.dev-home</code>, no tu carpeta personal.</span></div>` : null}
      ${inTrash ? html`<div class="banner info"><${Icon} name="trash" /><span class="grow">Papelera: elige algo y pulsa «Restaurar» (clic derecho) para devolverlo a su carpeta.</span></div>` : null}
      ${inTrash && data.other_trashes ? data.other_trashes.map((t) => html`<div class="banner info" key=${t.path}><${Icon} name="usb" />
        <span class="grow">La papelera de «${t.label}» tiene ${plural(t.count, 'elemento', 'elementos')} (cada unidad guarda los suyos).</span>
        <button class="btn small" onClick=${() => go(t.path)}>Ver</button></div>`) : null}
      <div class="files-view" onClick=${(e) => { if (e.target === e.currentTarget || e.target.classList.contains('files-grid')) setSel([]); }}
          onContextMenu=${backgroundMenu}>
        ${error ? html`<div class="banner error"><${Icon} name="alert" /><span class="grow">${error}</span><button class="btn small" onClick=${() => load()}>Reintentar</button></div>`
          : !data ? html`<div class="files-empty"><div class="spinner"></div></div>`
          : !entries.length ? html`<div class="files-empty"><div><${Icon} name=${inTrash ? 'trash' : 'folder'} /><p>${filter ? 'Nada coincide con el filtro' : inTrash ? 'La papelera está vacía' : 'Carpeta vacía'}</p></div></div>`
          : view === 'grid' ? html`<div class="files-grid" role="listbox" aria-label="Archivos" aria-multiselectable="true">
              ${entries.map((en, i) => html`<button ...${tileProps(en, i)}
                  class=${cx('file-tile', sel.includes(en.name) && 'selected', cutSet.has(join(path, en.name)) && 'cut', dropOn === `e:${en.name}` && 'drop')}>
                <${FileIcon} entry=${en} dir=${path} grid=${true} />${nameCell(en)}</button>`)}
            </div>`
          : html`<table class="files-list"><thead><tr><th>Nombre</th>${inTrash ? html`<th>Estaba en</th>` : null}<th>Tamaño</th><th>${inTrash ? 'Borrado' : 'Modificado'}</th></tr></thead><tbody>
              ${entries.map((en, i) => html`<tr ...${tileProps(en, i)}
                  class=${cx(sel.includes(en.name) && 'selected', cutSet.has(join(path, en.name)) && 'cut', dropOn === `e:${en.name}` && 'drop')}>
                <td><span class="nm"><span class=${`k-${en.kind}`}><${Icon} name=${KIND_ICON[en.kind] || 'file'} /></span>${nameCell(en)}</span></td>
                ${inTrash ? html`<td class="muted ell">${origin(en).where || '—'}</td>` : null}
                <td>${en.dir ? '—' : bytes(en.size)}</td><td>${inTrash && origin(en).deleted ? origin(en).deleted.replace('T', ' ').slice(0, 16) : dateTime(en.mtime)}</td></tr>`)}
            </tbody></table>`}
        ${preview ? html`<div class="preview-pane" role="region" aria-label="Vista previa">
            <header><${Icon} name=${KIND_ICON[preview.entry.kind]} /><span>${preview.entry.name}</span>
              <button class="btn small icon ghost" aria-label="Cerrar vista previa" onClick=${() => setPreview(null)}><${Icon} name="close" /></button></header>
            ${preview.url ? html`<div class="img"><img src=${preview.url} alt=${preview.entry.name} /></div>` : html`<pre>${preview.text}</pre>`}
            <div class="meta">${bytes(preview.entry.size)} · ${dateTime(preview.entry.mtime)}${preview.truncated ? ' · vista previa truncada' : ''}</div>
          </div>` : null}
      </div>
      ${jobs.length ? html`<div class="file-jobs" role="status">
          ${jobs.map((j) => html`<div class="file-job" key=${j.id}>
            <${Icon} name=${j.op === 'copy' ? 'copy' : 'cut'} />
            <div class="grow"><div class="t">${jobTitle(j)}</div>
              <div class="bar"><span style=${`width:${jobPercent(j)}%`}></span></div>
              <div class="d">${j.total_bytes ? `${bytes(j.done_bytes)} de ${bytes(j.total_bytes)}` : 'Preparando…'}${j.current ? ` · ${j.current}` : ''}</div></div>
            <button class="btn small icon ghost" title="Cancelar" aria-label="Cancelar operación"
              onClick=${() => api.post(`/api/files/jobs/${j.id}/cancel`).catch((err) => notifyError(err))}><${Icon} name="close" /></button>
          </div>`)}
        </div>` : null}
      <div class="statusbar">
        <span>${loading ? 'Cargando…' : plural(entries.length, 'elemento', 'elementos')}</span>
        <span>${selected.length > 1 ? `${selected.length} seleccionados · ${bytes(selected.reduce((t, en) => t + (en.size || 0), 0))}`
          : single ? `${single.name}${single.dir ? '' : ` · ${bytes(single.size)}`}` : ''}</span>
      </div>
    </section>
    ${dialog ? html`<div class="dialog-scrim" onClick=${(e) => e.target === e.currentTarget && setDialog(null)}>
        ${dialog.type === 'mkdir' ? html`<form class="dialog" onSubmit=${(e) => { e.preventDefault(); doMkdir(e.currentTarget.elements.n.value.trim()); }}>
            <h3>Nueva carpeta</h3>
            <input class="input" name="n" style="width:100%" placeholder="Nombre de la carpeta" ref=${(el) => el && !el.dataset.f && (el.dataset.f = '1', el.focus())}
              onKeyDown=${(e) => e.stopPropagation()} />
            <div class="row"><button type="button" class="btn" onClick=${() => setDialog(null)}>Cancelar</button><button class="btn primary">Crear</button></div>
          </form>`
        : dialog.type === 'openwith' ? html`<${OpenWithDialog} path=${join(path, dialog.entry.name)} name=${dialog.entry.name} onClose=${() => setDialog(null)} />`
        : dialog.type === 'empty' ? html`<div class="dialog" role="alertdialog">
            <h3>¿Vaciar la papelera?</h3>
            <p>Se eliminarán para siempre todos los elementos de la papelera (también los de las unidades conectadas). No se puede deshacer.</p>
            <div class="row"><button class="btn" onClick=${() => setDialog(null)}>Cancelar</button>
              <button class="btn danger" onClick=${doEmptyTrash}>Vaciar papelera</button></div>
          </div>`
        : dialog.type === 'forever' ? html`<div class="dialog" role="alertdialog">
            <h3>¿Eliminar ${dialog.list.length === 1 ? `«${dialog.list[0].name}»` : plural(dialog.list.length, 'elemento', 'elementos')} para siempre?</h3>
            <p>Ya no se podrá recuperar.</p>
            <div class="row"><button class="btn" onClick=${() => setDialog(null)}>Cancelar</button>
              <button class="btn danger" onClick=${() => doDeleteForever(dialog.list)}>Eliminar</button></div>
          </div>`
        : html`<div class="dialog" role="alertdialog">
            <h3>¿Mover ${dialog.list.length === 1 ? `«${dialog.list[0].name}»` : plural(dialog.list.length, 'elemento', 'elementos')} a la papelera?</h3>
            <p>Podrás recuperarlo desde la Papelera con «Restaurar».</p>
            <div class="row"><button class="btn" onClick=${() => setDialog(null)}>Cancelar</button>
              <button class="btn primary" onClick=${() => doTrash(dialog.list)}>Mover a la papelera</button></div>
          </div>`}
      </div>` : null}
  </div>`;
}
