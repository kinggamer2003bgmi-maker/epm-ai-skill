import fs from 'node:fs';
import path from 'node:path';
import { createHash } from 'node:crypto';
import { deflateRawSync } from 'node:zlib';

const crcTable = Array.from({ length: 256 }, (_, value) => {
  for (let bit = 0; bit < 8; bit++) value = value & 1 ? 0xedb88320 ^ (value >>> 1) : value >>> 1;
  return value >>> 0;
});
const crc = bytes => {
  let value = 0xffffffff;
  for (const byte of bytes) value = crcTable[(value ^ byte) & 255] ^ (value >>> 8);
  return (value ^ 0xffffffff) >>> 0;
};
export const developmentArtifact = relative => relative.split(/[\\/]/).some(part =>
  ['__MACOSX', '__pycache__', '.DS_Store'].includes(part) || part.startsWith('._')) || /\.pyc$/.test(relative);
export function packageFiles(root, entries, { exclude = () => false } = {}) {
  const files = [];
  function visit(relative) {
    if (developmentArtifact(relative) || exclude(relative)) return;
    const full = path.join(root, relative);
    const stat = fs.lstatSync(full);
    if (stat.isSymbolicLink()) throw new Error('Release inputs must not contain symlinks.');
    if (stat.isDirectory()) for (const name of fs.readdirSync(full).sort()) visit(path.join(relative, name));
    else if (stat.isFile()) files.push({ path: relative.split(path.sep).join('/'), bytes: fs.readFileSync(full) });
    else throw new Error('Release inputs must be regular files.');
  }
  entries.forEach(visit);
  return files.sort((a, b) => a.path < b.path ? -1 : a.path > b.path ? 1 : 0);
}
export const fileManifest = files => files.map(file => ({ path: file.path, bytes: file.bytes.length,
  sha256: createHash('sha256').update(file.bytes).digest('hex') }));

// Fixed timestamps and permissions make archives reproducible across supported build hosts.
export function releaseZip(folder, files) {
  if (!/^[a-z0-9][a-z0-9-]*$/.test(folder) || files.length > 65535) throw new Error('Invalid release root or entry count.');
  const locals = [], directory = [], names = new Set();
  let offset = 0;
  for (const file of [...files].sort((a, b) => a.path < b.path ? -1 : a.path > b.path ? 1 : 0)) {
    if (!file.path || /^(?:\/|[A-Za-z]:)/.test(file.path) || file.path.split('/').some(part => !part || part === '..' || part === '.')
      || /[\\\x00-\x1f]/.test(file.path) || names.has(file.path)) throw new Error('Unsafe or duplicate archive path.');
    names.add(file.path);
    const name = Buffer.from(folder + '/' + file.path);
    const packed = deflateRawSync(file.bytes, { level: 9 });
    if (name.length > 65535 || file.bytes.length > 0xffffffff || offset + packed.length > 0xffffffff) throw new Error('Classic ZIP limits exceeded.');
    const checksum = crc(file.bytes);
    const local = Buffer.alloc(30);
    local.writeUInt32LE(0x04034b50); local.writeUInt16LE(20, 4); local.writeUInt16LE(0x800, 6);
    local.writeUInt16LE(8, 8); local.writeUInt16LE(33, 12); local.writeUInt32LE(checksum, 14);
    local.writeUInt32LE(packed.length, 18); local.writeUInt32LE(file.bytes.length, 22); local.writeUInt16LE(name.length, 26);
    const central = Buffer.alloc(46);
    central.writeUInt32LE(0x02014b50); central.writeUInt16LE(0x314, 4); central.writeUInt16LE(20, 6);
    central.writeUInt16LE(0x800, 8); central.writeUInt16LE(8, 10); central.writeUInt16LE(33, 14);
    central.writeUInt32LE(checksum, 16); central.writeUInt32LE(packed.length, 20); central.writeUInt32LE(file.bytes.length, 24);
    central.writeUInt16LE(name.length, 28); central.writeUInt32LE(((file.path.startsWith('bin/') ? 0o100755 : 0o100644) << 16) >>> 0, 38);
    central.writeUInt32LE(offset, 42);
    locals.push(local, name, packed); directory.push(central, name);
    offset += local.length + name.length + packed.length;
  }
  const end = Buffer.alloc(22), directoryBytes = Buffer.concat(directory);
  end.writeUInt32LE(0x06054b50); end.writeUInt16LE(files.length, 8); end.writeUInt16LE(files.length, 10);
  end.writeUInt32LE(directoryBytes.length, 12); end.writeUInt32LE(offset, 16);
  return Buffer.concat([...locals, directoryBytes, end]);
}
