import fs from 'node:fs';
import path from 'node:path';
import { createHash, randomUUID } from 'node:crypto';

const unsafe = () => Object.assign(new Error('Output must remain in an owned, nonsymlinked .epm-output directory.'), { code: 'EPM_OUTPUT_UNSAFE' });
const root = () => path.join(fs.realpathSync(process.cwd()), '.epm-output');
function parents(target, create = false) {
  const base = root(), relative = path.relative(base, target);
  if (!relative || relative.startsWith('..' + path.sep) || relative === '..' || path.isAbsolute(relative)) throw unsafe();
  const entries = [];
  let directory = path.dirname(base);
  for (const name of ['.epm-output', ...path.dirname(relative).split(path.sep).filter(part => part !== '.')]) {
    directory = path.join(directory, name);
    let stat;
    try { stat = fs.lstatSync(directory); }
    catch (error) {
      if (error.code !== 'ENOENT') throw unsafe();
      if (!create) break;
      try { fs.mkdirSync(directory, { mode: 0o700 }); stat = fs.lstatSync(directory); }
      catch { throw unsafe(); }
    }
    if (!stat.isDirectory() || stat.isSymbolicLink() || path.relative(directory, fs.realpathSync(directory)) !== '') throw unsafe();
    if (process.getuid && (stat.uid !== process.getuid() || (stat.mode & 0o022))) throw unsafe();
    entries.push({ directory, dev: stat.dev, ino: stat.ino });
  }
  try { const leaf = fs.lstatSync(target); if (!leaf.isFile() || leaf.isSymbolicLink()) throw unsafe(); }
  catch (error) { if (error.code !== 'ENOENT') throw error; }
  return entries;
}
const unchanged = entries => entries.every(({ directory, dev, ino }) => {
  try { const stat = fs.lstatSync(directory); return stat.isDirectory() && !stat.isSymbolicLink() && stat.dev === dev && stat.ino === ino; }
  catch { return false; }
});

export function outputPath(value) {
  if (typeof value !== 'string' || !value.trim() || /[\x00-\x1f]/.test(value)
    || path.isAbsolute(value) || path.win32.isAbsolute(value)) throw unsafe();
  const parts = value.split(/[\\/]/);
  if (parts.some(part => /[<>:"|?*]|[. ]$/.test(part) && part !== '.' && part !== '..'
    || /^(CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9])(?:\.|$)/i.test(part))) throw unsafe();
  const target = path.resolve(root(), parts.join(path.sep));
  parents(target); return target;
}

export async function copyResponseToFile(response, target, { overwrite = false, maxBytes = 100 * 1024 * 1024 } = {}) {
  if (!Number.isInteger(maxBytes) || maxBytes < 1 || maxBytes > 100 * 1024 * 1024) throw new Error('maxBytes must be 1-104857600.');
  if (!response.body?.getReader) throw new Error('A streaming response body is required.');
  const entries = parents(target, true);
  if (!overwrite && fs.existsSync(target)) throw Object.assign(new Error('Output file already exists; review overwrite:true explicitly.'), { code: 'EPM_OUTPUT_EXISTS' });
  const temporary = path.join(path.dirname(target), '.' + randomUUID() + '.part');
  let descriptor = fs.openSync(temporary, fs.constants.O_WRONLY | fs.constants.O_CREAT | fs.constants.O_EXCL | (fs.constants.O_NOFOLLOW || 0), 0o600);
  const hash = createHash('sha256');
  let reader;
  let bytes = 0, published = false;
  try {
    reader = response.body.getReader();
    while (true) {
      const { done, value } = await reader.read();
      if (!unchanged(entries)) throw unsafe();
      if (done) break;
      const chunk = Buffer.from(value); bytes += chunk.length;
      if (bytes > maxBytes) throw Object.assign(new Error(`File export exceeds its ${maxBytes}-byte limit.`), { code: 'EPM_OUTPUT_LIMIT' });
      hash.update(chunk);
      for (let offset = 0; offset < chunk.length;) offset += fs.writeSync(descriptor, chunk, offset, chunk.length - offset);
    }
    fs.fsyncSync(descriptor);
    fs.closeSync(descriptor); descriptor = undefined;
    parents(target);
    if (!unchanged(entries)) throw unsafe();
    if (overwrite) fs.renameSync(temporary, target);
    else { fs.linkSync(temporary, target); fs.unlinkSync(temporary); }
    published = true;
    return { bytes, sha256: hash.digest('hex') };
  } finally {
    if (descriptor !== undefined) fs.closeSync(descriptor);
    if (!published) { reader?.cancel().catch(() => {}); if (unchanged(entries)) fs.rmSync(temporary, { force: true }); }
    reader?.releaseLock();
  }
}
