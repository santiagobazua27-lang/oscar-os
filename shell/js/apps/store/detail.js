// Ficha de una app: cabecera, acciones, capturas, descripción, datos, permisos y novedades.
import { cx, html, useEffect, useState } from '../../lib.js';
import { qs } from '../../core/api.js';
import { bytes, date, number } from '../../core/format.js';
import { Icon } from '../../core/icons.js';
import { notify } from '../../core/notify.js';
import { ActionArea, StateBadges, StoreIcon, useApi, useOp, useRevision } from './common.js';
import { LoadError } from './views.js';

const URL_LABELS = { homepage: 'Web', bugtracker: 'Informar de errores', help: 'Ayuda', donation: 'Donar', translate: 'Traducir', vcs_browser: 'Código fuente', contribute: 'Contribuir', faq: 'Preguntas frecuentes', contact: 'Contacto' };

function Blocks({ blocks }) {
  if (!blocks || !blocks.length) return html`<p style="color:var(--text-3)">Sin descripción.</p>`;
  return blocks.map((b, i) => (b.type === 'p' ? html`<p key=${i}>${b.text}</p>`
    : b.type === 'ol' ? html`<ol key=${i}>${b.items.map((it, j) => html`<li key=${j}>${it}</li>`)}</ol>`
      : html`<ul key=${i}>${b.items.map((it, j) => html`<li key=${j}>${it}</li>`)}</ul>`));
}

function Lightbox({ shots, index, onClose, onMove }) {
  useEffect(() => {
    const onKey = (e) => {
      if (e.key === 'Escape') { e.stopPropagation(); onClose(); }
      else if (e.key === 'ArrowRight') onMove(1);
      else if (e.key === 'ArrowLeft') onMove(-1);
    };
    window.addEventListener('keydown', onKey, true);
    return () => window.removeEventListener('keydown', onKey, true);
  }, [index]);
  const shot = shots[index];
  return html`<div class="lightbox" role="dialog" aria-label="Captura de pantalla" onClick=${(e) => e.target === e.currentTarget && onClose()}>
    <div class="stage" onClick=${(e) => e.target === e.currentTarget && onClose()}><img src=${shot.full} alt=${shot.caption || 'Captura de pantalla'} /></div>
    <div class="bar">${shot.caption ? html`<span>${shot.caption}</span> · ` : null}<span>${index + 1} de ${shots.length}</span></div>
    ${shots.length > 1 ? html`
      <button class="btn icon nav prev" aria-label="Anterior" onClick=${() => onMove(-1)}><${Icon} name="chevronLeft" /></button>
      <button class="btn icon nav next" aria-label="Siguiente" onClick=${() => onMove(1)}><${Icon} name="chevronRight" /></button>` : null}
    <button class="btn icon close" aria-label="Cerrar" onClick=${onClose}><${Icon} name="close" /></button>
  </div>`;
}

export function DetailView({ ctx, appId, hint }) {
  const rev = useRevision();
  const [retry, setRetry] = useState(0);
  const { data, error } = useApi(`/api/store/app/${encodeURIComponent(appId)}${qs({ source: ctx.source })}`, [rev, retry]);
  const op = useOp(ctx.source, appId);
  const [shot, setShot] = useState(null);

  useEffect(() => { ctx.setTitle(data ? data.name : (hint && hint.name) || 'Tienda'); }, [data]);

  if (error && !data) {
    return html`<${LoadError} error=${error} onRetry=${() => setRetry(retry + 1)} />`;
  }
  if (!data) {
    return html`<div class="detail-head"><${StoreIcon} app=${hint || { name: appId }} /><div class="info"><h2>${(hint && hint.name) || appId}</h2>
      <div class="spinner" style="margin-top:10px"></div></div></div>`;
  }
  const app = data;
  const brand = (app.branding && (app.branding.dark || app.branding.light)) || null;
  const shots = app.screenshots || [];
  const latest = (app.releases || [])[0];
  const facts = [
    ['Versión', app.version || (app.installed_info && app.installed_info.version) || '—'],
    ['Instalada', app.installed_info ? `${app.installed_info.version || 'sí'} (${{ user: 'usuario', system: 'sistema', demo: 'simulación' }[app.installed_info.installation] || app.installed_info.installation})` : 'no'],
    ['Licencia', app.license ? `${app.license}${app.free === false ? ' (propietaria)' : ''}` : '—'],
    ['Descarga', bytes(app.download_size)],
    ['Tamaño instalada', bytes(app.installed_size)],
    ['Arquitecturas', (app.arches || []).join(', ') || '—'],
    ['Runtime', app.runtime || '—'],
    ['Identificador', app.id],
  ];
  return html`
    <div class="detail-head" style=${brand ? `--brand:${brand}` : ''}>
      <${StoreIcon} app=${app} />
      <div class="info">
        <h2>${app.name}</h2>
        <div class="dev">${app.developer || 'Desarrollador desconocido'}${app.verified ? html`<${Icon} name="shieldCheck" title="Verificada" />` : null}</div>
        <p class="summary">${app.summary}</p>
        <div class="badges"><${StateBadges} app=${app} op=${op} />
          ${(app.categories || []).map((c) => html`<button class="chip" key=${c} onClick=${() => ctx.go({ view: 'category', category: c })}>
            ${(ctx.status.categories.find((x) => x.id === c) || {}).label || c}</button>`)}</div>
      </div>
      <div class="detail-actions">
        <${ActionArea} app=${app} source=${ctx.source} status=${ctx.status} installed=${app.installed} update=${app.update}
          archSupported=${app.arch_supported !== false} onChanged=${() => {}} />
      </div>
    </div>
    ${app.partial ? html`<div class="banner warn" style="margin:0 0 14px"><${Icon} name="info" /><span class="grow">Ficha incompleta: ${app.partial_reason}. Se muestra lo que sabe Flatpak de la app instalada.</span></div>` : null}
    ${app.eol ? html`<div class="banner warn" style="margin:0 0 14px"><${Icon} name="alert" /><span class="grow">Esta app ya no recibe mantenimiento.</span></div>` : null}
    ${app.arch_supported === false ? html`<div class="banner warn" style="margin:0 0 14px"><${Icon} name="alert" /><span class="grow">No hay versión para la arquitectura de este equipo.</span></div>` : null}
    ${shots.length ? html`<div class="shots" aria-label="Capturas de pantalla">
        ${shots.map((s, i) => html`<button class="shot" key=${i} onClick=${() => setShot(i)} aria-label=${`Ver captura ${i + 1}`}>
          <img src=${s.thumb} alt=${s.caption || `Captura ${i + 1}`} loading="lazy" /></button>`)}</div>`
      : html`<div class="no-shots"><${Icon} name="image" />Esta app no ofrece capturas de pantalla.</div>`}
    <div class="detail-cols">
      <div>
        <div class="desc"><${Blocks} blocks=${app.description} /></div>
        ${latest ? html`<div class="card-box release"><h4>Novedades</h4>
          <h5>Versión ${latest.version || '—'}</h5><div class="when">${latest.date ? date(latest.date) : ''}</div>
          <div class="desc"><${Blocks} blocks=${latest.notes} /></div></div>` : null}
      </div>
      <div>
        <div class="card-box"><h4>Información</h4>
          <dl class="facts">${facts.map(([k, v]) => html`<dt>${k}</dt><dd>${v}</dd>`)}</dl></div>
        ${app.permissions && app.permissions.length ? html`<div class="card-box"><h4>Permisos</h4>
          ${app.permissions.map((p, i) => html`<div class=${cx('perm', p.level)} key=${i}><i aria-hidden="true"></i><span>${p.text}</span></div>`)}
          <div style="font-size:11.5px;color:var(--text-3);margin-top:6px">Según los metadatos del paquete. Puedes ajustarlos después con herramientas como Flatseal.</div></div>` : null}
        ${Object.keys(app.urls || {}).length ? html`<div class="card-box"><h4>Enlaces</h4><div class="links">
          ${Object.entries(app.urls).map(([k, v]) => html`<div class="link-row" key=${k}><${Icon} name="link" class="" />
            <span title=${v}>${URL_LABELS[k] || k}: ${v}</span>
            <button class="btn small icon ghost" aria-label=${`Copiar ${URL_LABELS[k] || k}`} title="Copiar enlace"
              onClick=${() => navigator.clipboard && navigator.clipboard.writeText(v).then(() => notify({ title: 'Enlace copiado', body: v, timeout: 2000 }))}>
              <${Icon} name="copy" /></button></div>`)}</div></div>` : null}
        ${app.installs ? html`<div class="card-box"><h4>Popularidad</h4><div>${number(app.installs)} instalaciones el último mes</div></div>` : null}
      </div>
    </div>
    ${shot !== null ? html`<${Lightbox} shots=${shots} index=${shot} onClose=${() => setShot(null)}
      onMove=${(d) => setShot((shot + d + shots.length) % shots.length)} />` : null}`;
}
