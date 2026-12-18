// Acciones que se pueden pedir desde un aviso aunque el aviso se dibuje en otra superficie
// (fase 2: una ventana de app manda el aviso a la superposición; el botón no puede ser una función).
import { api } from './api.js';
import { notifyError } from './notify.js';
import { openApp } from '../wm/wm.js';

export async function runIntent(intent) {
  if (!intent || typeof intent !== 'object') return;
  try {
    if (intent.type === 'open-path') openApp('files', { path: intent.path, ...(intent.select ? { select: intent.select } : {}) });
    else if (intent.type === 'open-drive') {
      const drive = await api.post(`/api/drives/${encodeURIComponent(intent.id)}/mount`);
      if (drive.path) openApp('files', { path: drive.path });
    } else if (intent.type === 'open-file') await api.post('/api/files/open', { path: intent.path });
    else if (intent.type === 'open-app') openApp(intent.app, intent.props || {});
    else if (intent.type === 'eject-drive') await api.post(`/api/drives/${encodeURIComponent(intent.id)}/unmount`, { eject: true });
    else if (intent.type === 'post') await api.post(intent.url, intent.body || {});
  } catch (err) {
    notifyError(err, 'No se pudo completar la acción');
  }
}
