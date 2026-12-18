// Ajustes → Privacidad: historial del portapapeles, llavero de contraseñas y bloqueo.
import { html, useEffect, useState } from '../../lib.js';
import { api } from '../../core/api.js';
import { Icon } from '../../core/icons.js';
import { notify, notifyError } from '../../core/notify.js';
import { updateSettings } from '../../core/settings.js';
import { Row, Switch } from './ui.js';

export function PrivacyPage({ s, go }) {
  const [keyring, setKeyring] = useState(null);
  useEffect(() => { api.get('/api/system/keyring').then(setKeyring).catch(() => setKeyring(null)); }, []);
  const wipe = async () => {
    try { await api.post('/api/clipboard/wipe'); notify({ title: 'Historial borrado', kind: 'ok', timeout: 2000 }); } catch (err) { notifyError(err, 'No se pudo borrar'); }
  };
  const kr = keyring || {};
  return html`<h1>Privacidad</h1><p class="lead">Qué guarda el equipo sobre lo que haces y cómo protege tus contraseñas.</p>
    <div class="group-title">Portapapeles</div>
    <div class="group">
      <${Row} title="Guardar historial del portapapeles" desc="Lo copiado se puede volver a pegar con Super+V. Al desactivarlo, se borra todo">
        <${Switch} label="Guardar historial del portapapeles" on=${s.clipboardHistory} onChange=${(v) => updateSettings({ clipboardHistory: v })} /><//>
      <${Row} title="Borrar el historial ahora"><button class="btn small" onClick=${wipe}><${Icon} name="trash" />Borrar</button><//>
    </div>
    <div class="group-title">Contraseñas guardadas</div>
    <div class="group">
      <${Row} title="Llavero" desc=${!keyring ? 'Comprobando…' : kr.available
          ? `${kr.installed.join(', ')}: los navegadores y otras apps guardan aquí tus contraseñas, cifradas. Se desbloquea al iniciar sesión desde la pantalla de Oscar.`
          : kr.reason}>
        ${keyring ? html`<span class=${kr.active ? 'chip ok' : kr.available ? 'chip' : 'chip warn'}>${kr.active ? 'Activo' : kr.available ? 'Instalado' : 'No instalado'}</span>` : null}<//>
    </div>
    <div class="group-title">Pantalla</div>
    <div class="group">
      <${Row} title="Bloqueo de pantalla" desc="Pide tu contraseña al volver (Super+L para bloquear ahora)">
        <button class="btn small" onClick=${() => go('lock')}>Ajustar</button><//>
    </div>`;
}
