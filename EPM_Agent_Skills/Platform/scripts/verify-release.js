import fs from 'node:fs';
import path from 'node:path';
import { createHash } from 'node:crypto';
import { pathToFileURL, fileURLToPath } from 'node:url';
import { developmentArtifact } from './archive.js';

const fail = () => { throw new Error('Release files do not match the supplied manifest. Restore an approved package.'); };
const safePath = value => typeof value === 'string' && value.length > 0
  && !/[\\:\x00-\x1f]/.test(value)
  && value.split('/').every(part => part && part !== '.' && part !== '..');

// Integrity verification is local; publisher trust and host-provider dependencies are separate checks.
export function verifyRelease(root) {
  root = path.resolve(root);
  if (!fs.lstatSync(root).isDirectory() || fs.lstatSync(root).isSymbolicLink()) fail();
  const manifestRelative = fs.existsSync(path.join(root, 'references/release-manifest.json')) ? 'references/release-manifest.json' : 'release-manifest.json';
  const manifestPath = path.join(root, manifestRelative);
  const stat = fs.lstatSync(manifestPath);
  if (!stat.isFile() || stat.isSymbolicLink() || stat.size > 2 * 1024 * 1024) fail();
  const manifest = JSON.parse(fs.readFileSync(manifestPath, 'utf8'));
  if (typeof manifest.package !== 'string' || typeof manifest.version !== 'string'
    || !Array.isArray(manifest.files) || !manifest.files.length || manifest.files.length > 10000) fail();
  const expected = new Map();
  for (const file of manifest.files) {
    if (!safePath(file.path) || developmentArtifact(file.path) || file.path === manifestRelative || file.path.split('/')[0] === 'node_modules'
      || expected.has(file.path) || !Number.isSafeInteger(file.bytes) || file.bytes < 0 || file.bytes > 64 * 1024 * 1024
      || !/^[a-f0-9]{64}$/.test(file.sha256)) fail();
    expected.set(file.path, file);
  }
  let bytes = 0, files = 0;
  function walk(relative = '') {
    for (const entry of fs.readdirSync(path.join(root, relative))) {
      if ((!relative && entry === 'node_modules') || (relative ? relative + '/' + entry : entry) === manifestRelative) continue;
      const name = relative ? relative + '/' + entry : entry;
      if (developmentArtifact(name)) continue;
      if (!safePath(name)) fail();
      const filename = path.join(root, ...name.split('/'));
      const current = fs.lstatSync(filename);
      if (current.isSymbolicLink()) fail();
      if (current.isDirectory()) walk(name);
      else {
        const record = expected.get(name);
        if (!current.isFile() || !record || current.size !== record.bytes) fail();
        bytes += current.size;
        if (bytes > 256 * 1024 * 1024) fail();
        if (createHash('sha256').update(fs.readFileSync(filename)).digest('hex') !== record.sha256) fail();
        expected.delete(name); files++;
      }
    }
  }
  walk();
  if (expected.size) fail();
  return { status: 'PASS', package: manifest.package, version: manifest.version, files, bytes,
    publisherSignature: 'NOT_VERIFIED', dependencyIntegrity: 'CHECK_RELEASE_INVENTORY' };
}

if (process.argv[1] && import.meta.url === pathToFileURL(path.resolve(process.argv[1])).href) {
  try { console.log(JSON.stringify(verifyRelease(process.argv[2] || fileURLToPath(new URL('../', import.meta.url))), null, 2)); }
  catch { console.log(JSON.stringify({ status: 'FAIL', code: 'EPM_RELEASE_INTEGRITY_FAILED',
    message: 'Package integrity verification failed. Use the approved archive and checksum; no publisher signature was verified.' })); process.exitCode = 1; }
}
