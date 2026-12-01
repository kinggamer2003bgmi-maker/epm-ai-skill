// Private process-only auth cookies. No domain runtime or public jar access.
const MAX_COOKIES = 64;
const pathMatches = (pathname, path) => pathname === path || (pathname.startsWith(path) && (path.endsWith('/') || pathname[path.length] === '/'));
function secureUrl(value) {
  let url;
  try { url = new URL(value); } catch { return undefined; }
  return url.protocol === 'https:' && !url.username && !url.password && !url.hash ? url : undefined;
}

export function createCookieJar() {
  let scope, origin;
  const cookies = new Map();
  function clear() { cookies.clear(); scope = undefined; origin = undefined; }
  function bind(nextScope, url) {
    if (scope !== nextScope || origin !== url.origin) { clear(); scope = nextScope; origin = url.origin; }
  }
  return Object.freeze({
    clear,
    header(nextScope, value, now = Date.now()) {
      const url = secureUrl(value);
      if (!url || origin !== undefined && origin !== url.origin) return undefined;
      bind(nextScope, url);
      const matches = [];
      for (const [key, cookie] of cookies) {
        if (cookie.expiresAt !== undefined && cookie.expiresAt <= now) cookies.delete(key);
        else if (pathMatches(url.pathname, cookie.path)) matches.push(cookie);
      }
      return matches.sort((a, b) => b.path.length - a.path.length).map(c => `${c.name}=${c.value}`).join('; ') || undefined;
    },
    store(nextScope, value, headers, now = Date.now()) {
      const url = secureUrl(value);
      if (!url) return;
      bind(nextScope, url);
      const values = typeof headers?.getSetCookie === 'function' ? headers.getSetCookie()
        : (headers?.get?.('set-cookie') || '').split(/,(?=\s*[^;,\s]+=)/).filter(Boolean);
      for (const raw of values) {
        if (raw.length > 4096) continue;
        const [pair, ...attributes] = raw.split(';').map(part => part.trim());
        const separator = pair.indexOf('=');
        if (separator <= 0) continue;
        const name = pair.slice(0, separator), value = pair.slice(separator + 1);
        if (!/^[!#$%&'*+.^_`|~0-9A-Za-z-]+$/.test(name) || /[\x00-\x20\x7f;,]/.test(value)) continue;
        const attrs = Object.fromEntries(attributes.map(attr => {
          const i = attr.indexOf('=');
          return [attr.slice(0, i < 0 ? undefined : i).toLowerCase(), i < 0 ? true : attr.slice(i + 1)];
        }));
        // Exact origin binding is stricter than cross-subdomain cookie domains.
        if (attrs.domain !== undefined && String(attrs.domain).replace(/^\./, '').toLowerCase() !== url.hostname) continue;
        const secure = attrs.secure === true;
        const path = typeof attrs.path === 'string' && attrs.path.startsWith('/') ? attrs.path : url.pathname.slice(0, url.pathname.lastIndexOf('/')) || '/';
        if (name.startsWith('__Secure-') && !secure) continue;
        if (name.startsWith('__Host-') && (!secure || attrs.domain !== undefined || path !== '/')) continue;
        const maxAge = typeof attrs['max-age'] === 'string' && /^-?\d+$/.test(attrs['max-age']) ? Number(attrs['max-age']) : undefined;
        const expires = Date.parse(attrs.expires);
        const expiresAt = Number.isFinite(maxAge) ? now + maxAge * 1000 : Number.isFinite(expires) ? expires : undefined;
        const key = `${name}\u0000${path}`;
        if (expiresAt !== undefined && expiresAt <= now) cookies.delete(key);
        else {
          cookies.set(key, { name, value, path, expiresAt });
          if (cookies.size > MAX_COOKIES) cookies.delete(cookies.keys().next().value);
        }
      }
    },
  });
}
