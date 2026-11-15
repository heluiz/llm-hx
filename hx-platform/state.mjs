import { readdir, readFile, lstat } from 'node:fs/promises';
import { join } from 'node:path';
import { execFile } from 'node:child_process';
import { promisify } from 'node:util';
import { loadConfig } from './evaluation/config.mjs';

const execute = promisify(execFile);
const metricScript = new URL('./collect-metrics.ps1', import.meta.url);
const numberOrNull = value => typeof value === 'number' && Number.isFinite(value) ? value : null;

export async function inventory(root) {
  const models = [];
  const warnings = [];
  let folders;
  try { folders = await readdir(join(root, 'models'), { withFileTypes: true }); }
  catch { return { models, warnings: ['Pasta de modelos indisponível'] }; }
  for (const folder of folders.filter(f => f.isDirectory()).sort((a,b) => a.name.localeCompare(b.name))) {
    try {
      const entries = await readdir(join(root, 'models', folder.name), { withFileTypes: true });
      const files = [];
      for (const file of entries.filter(f => f.isFile() && /\.gguf$/i.test(f.name))) {
        const stat = await lstat(join(root, 'models', folder.name, file.name));
        if (!stat.isSymbolicLink()) files.push({ name: file.name, bytes: stat.size });
      }
      const main = files.filter(f => !/mmproj|^mtp/i.test(f.name)).sort((a,b) => b.bytes-a.bytes)[0];
      if (!main) continue;
      let tuning = null;
      try {
        const path = join(root, 'tuned', `${folder.name}.json`);
        const stat = await lstat(path);
        if (stat.size > 65536 || !stat.isFile() || stat.isSymbolicLink()) throw Error('invalid tuning');
        const raw = JSON.parse((await readFile(path, 'utf8')).replace(/^\uFEFF/, ''));
        tuning = { generation: numberOrNull(raw.gen_tok_s), prompt: numberOrNull(raw.pp_tok_s), date: typeof raw.data === 'string' ? raw.data.slice(0,80) : null };
      } catch { /* No tuning is different from a zero throughput measurement. */ }
      models.push({ id: folder.name, file: main.name, bytes: main.bytes,
        totalBytes: files.reduce((sum,f) => sum+f.bytes,0), vision: files.some(f => /mmproj/i.test(f.name)), tuning });
    } catch { warnings.push(`Modelo indisponível: ${folder.name}`); }
  }
  return { models, warnings };
}

export async function collectMetrics() {
  if (process.platform !== 'win32') return { warnings: ['Telemetria Windows indisponível neste sistema'] };
  // The script and argument list are fixed; request data never reaches a shell.
  const { fileURLToPath } = await import('node:url');
  const { stdout } = await execute('powershell.exe', ['-NoProfile', '-NonInteractive', '-File', fileURLToPath(metricScript)],
    { timeout: 15000, windowsHide: true, maxBuffer: 1024*1024, encoding: 'utf8' });
  return JSON.parse(stdout.replace(/^\uFEFF/, '').trim());
}

export function createState({ root = process.env.LLMHX_ROOT || 'C:\\LLM', metrics = collectMetrics, ttl = 15000 } = {}) {
  let cached;
  let expires = 0;
  let pending;
  return async () => {
    if (cached && Date.now() < expires) return cached;
    if (pending) return pending;
    pending = (async () => {
      const [files, measurement, config] = await Promise.all([
        inventory(root), metrics().catch(() => ({ warnings: ['Falha na coleta de telemetria; tente novamente'] })), loadConfig().catch(()=>null)
      ]);
      cached = { version: '0.12.0', mode: 'local-chat', sampledAt: new Date().toISOString(), ...files,
        preferredModel: typeof config?.modeloPadrao==='string' ? config.modeloPadrao : null,
        metrics: measurement, warnings: [...files.warnings, ...(measurement.warnings || [])] };
      expires = Date.now()+ttl;
      return cached;
    })();
    try { return await pending; } finally { pending = null; }
  };
}
