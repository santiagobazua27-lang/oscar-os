// Operaciones de archivos en curso (copiar y mover), compartidas por todas las ventanas de Archivos.
import { api } from './api.js';
import { notify } from './notify.js';
import { createStore } from './store.js';

export const fileJobsStore = createStore({ jobs: {} });

export async function loadFileJobs() {
  try {
    const res = await api.get('/api/files/jobs');
    fileJobsStore.set({ jobs: Object.fromEntries(res.jobs.map((j) => [j.id, j])) });
  } catch { /* oscard no disponible: no hay operaciones que mostrar */ }
}

/** Evento files.job. ``toast``: esta superficie es la que muestra los avisos al terminar. */
export function handleFileJob(job, toast) {
  const prev = fileJobsStore.get().jobs[job.id];
  fileJobsStore.set((s) => ({ jobs: { ...s.jobs, [job.id]: job } }));
  if (!toast || job.state === 'running' || (prev && prev.state === job.state)) return;
  const verb = job.op === 'copy' ? 'copiar' : 'mover';
  if (job.state === 'done') {
    notify({ title: job.op === 'copy' ? 'Copia terminada' : 'Movido', body: job.message, kind: 'ok', timeout: 4500,
      actions: [{ label: 'Abrir carpeta', intent: { type: 'open-path', path: job.dest } }] });
  } else if (job.state === 'cancelled') {
    notify({ title: 'Operación cancelada', body: job.message, kind: 'warn' });
  } else if (job.state === 'error') {
    notify({ title: `No se pudo ${verb}`, body: job.error, kind: 'error', timeout: 9000 });
  }
}

export const jobTitle = (j) => `${j.op === 'copy' ? 'Copiando' : 'Moviendo'} ${j.count === 1 ? '1 elemento' : `${j.count} elementos`} a «${j.dest_name}»`;
export const jobPercent = (j) => (j.total_bytes ? Math.round((100 * j.done_bytes) / j.total_bytes)
  : j.total_items ? Math.round((100 * j.done_items) / j.total_items) : 0);
