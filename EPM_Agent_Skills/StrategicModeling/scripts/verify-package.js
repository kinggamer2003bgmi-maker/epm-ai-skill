import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { files, root, sha256 } from './package-files.js';
const manifest = JSON.parse(readFileSync(join(root, 'references/integrity-manifest.json'), 'utf8'));
const observed = files().filter(path => path !== 'references/integrity-manifest.json');
const expected = manifest.files.map(row => row.path);
if (JSON.stringify(observed.sort()) !== JSON.stringify(expected.sort())) throw new Error('Package file inventory differs.');
for (const file of manifest.files) {
  if (sha256(join(root, file.path)) !== file.sha256) throw new Error('Package hash mismatch: ' + file.path);
  if (/\.py[co]?$|(^|\/)node_modules\//.test(file.path)) throw new Error('Unexpected Python or node_modules content.');
}
console.log(JSON.stringify({ ok: true, verifiedFiles: expected.length, publisherSignature: 'NOT_VERIFIED',
  note: 'File integrity is not publisher authenticity or live EPM certification.' }, null, 2));
