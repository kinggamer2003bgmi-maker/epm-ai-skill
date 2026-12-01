import { readdirSync, lstatSync, readFileSync } from 'node:fs';
import { join, relative, sep } from 'node:path';
import { fileURLToPath } from 'node:url';
import { createHash } from 'node:crypto';
export const root = fileURLToPath(new URL('../', import.meta.url));
export const sha256 = path => createHash('sha256').update(readFileSync(path)).digest('hex');
export function files(directory = root) {
  return readdirSync(directory).sort().filter(name => !['.DS_Store', '__MACOSX', '__pycache__', 'node_modules'].includes(name) && !name.startsWith('._')).flatMap(name => {
    const path = join(directory, name), info = lstatSync(path);
    if (info.isSymbolicLink()) throw new Error('Package must not contain symlinks.');
    return info.isDirectory() ? files(path) : [relative(root, path).split(sep).join('/')];
  });
}
