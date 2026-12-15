import { isIP } from 'node:net';
import { domainToASCII } from 'node:url';
import type { RequestHandler } from 'express';

const maxBytes = 16 * 1024;
const signature = Buffer.from([137, 80, 78, 71, 13, 10, 26, 10]);
const label = /^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$/;
const reserved = new Set([
  'local',
  'localhost',
  'internal',
  'lan',
  'corp',
  'home',
  'arpa',
  'test',
  'invalid',
  'example',
  'onion',
]);

function publicDomain(value: string): string | null {
  if (!value || value.length > 253 || /[\s/\\@:#?%[\]]/.test(value)) return null;
  const host = domainToASCII(value).toLowerCase();
  const labels = host.split('.');
  const tld = labels[labels.length - 1];
  return host.length <= 253 &&
    !isIP(host) &&
    labels.length >= 2 &&
    labels.every((part) => label.test(part)) &&
    !/^\d+$/.test(tld) &&
    !reserved.has(tld)
    ? host
    : null;
}

type FetchIcon = (url: URL, init: RequestInit) => Promise<Response>;

async function loadIcon(host: string, request: FetchIcon): Promise<Buffer | null> {
  const url = new URL('https://t3.gstatic.com/faviconV2');
  url.search = new URLSearchParams({
    client: 'SOCIAL',
    type: 'FAVICON',
    fallback_opts: 'TYPE,SIZE,URL',
    size: '32',
    url: `https://${host}`,
  }).toString();
  const response = await request(url, { redirect: 'error', signal: AbortSignal.timeout(4000) });
  if (
    response.status !== 200 ||
    response.headers.get('content-type')?.split(';')[0] !== 'image/png'
  ) {
    await response.body?.cancel();
    if (response.status === 404) return null;
    throw new Error('Icon lookup unavailable');
  }
  const reader = response.body?.getReader();
  if (!reader) return null;
  const chunks: Uint8Array[] = [];
  let length = 0;
  for (;;) {
    const { done, value } = await reader.read();
    if (done) break;
    length += value.byteLength;
    if (length > maxBytes) {
      await reader.cancel();
      return null;
    }
    chunks.push(value);
  }
  const bytes = Buffer.concat(chunks, length);
  return bytes.subarray(0, signature.length).equals(signature) ? bytes : null;
}

/** Public for shared chats. Never connect to the supplied domain or forward client headers. */
export function createSourceIconHandler(request: FetchIcon = fetch): RequestHandler {
  const cache = new Map<string, { bytes: Buffer | null; expires: number }>();
  const pending = new Map<string, Promise<Buffer | null>>();
  let windowStart = 0;
  let misses = 0;
  return async (req, res) => {
    const host = typeof req.params.domain === 'string' && publicDomain(req.params.domain);
    if (!host) {
      res.sendStatus(404);
      return;
    }
    const now = Date.now();
    const hit = cache.get(host);
    try {
      let bytes: Buffer | null;
      if (hit && hit.expires > now) {
        bytes = hit.bytes;
      } else {
        let task = pending.get(host);
        if (!task) {
          if (now - windowStart >= 60000) {
            windowStart = now;
            misses = 0;
          }
          if (pending.size >= 24 || misses >= 240) {
            res.set('Retry-After', '5').sendStatus(429);
            return;
          }
          misses++;
          task = loadIcon(host, request)
            .then((icon) => {
              cache.delete(host);
              const oldest = cache.keys().next().value;
              if (cache.size >= 512 && oldest !== undefined) cache.delete(oldest);
              cache.set(host, { bytes: icon, expires: Date.now() + (icon ? 86400000 : 300000) });
              return icon;
            })
            .finally(() => pending.delete(host));
          pending.set(host, task);
        }
        bytes = await task;
      }
      res.set('Cache-Control', `public, max-age=${bytes ? 86400 : 300}`);
      res.set('X-Content-Type-Options', 'nosniff');
      if (bytes) res.type('image/png').send(bytes);
      else res.status(404).end();
    } catch {
      res.set('Cache-Control', 'no-store').status(503).end();
    }
  };
}
