// Service worker: gjør at hele nettstedet virker uten nett etter første besøk.
// Lages av bygg.py, som fyller inn versjon og fillister (plassholderne under) ved bygging.
// Ingen data sendes noe sted. Den lagrer bare nettstedets egne filer i nettleserens cache.
//
// Slik oppdateres spillet (fra 0.18.11):
// - Hver fil har sin egen hash (FILES). Filene lagres i én fast cache under «adresse?h=<hash>», så en fil som ikke er endret,
//   lastes ALDRI ned på nytt når en ny versjon kommer. Før ble hele nettstedet (ca. 86 MB) lastet ned for hver versjon,
//   og på mobil ble installeringen avbrutt før den var ferdig. Da ble telefonen sittende med den gamle koden.
// - Installeringen henter bare kjernen (sidene, introen, ikoner, ca. 5 MB). Stemmer og musikk hentes i bakgrunnen etterpå.
// - Sidene (HTML) hentes fra nettet først når det er nett, så spilleren alltid får nyeste kode. Uten nett brukes kopien.
'use strict';
const VERSION = '__VERSION__';
const STORE = 'siren-filer';
// sti -> hash av innholdet
const FILES = __FILES__;
// Hentes under installering (lite). Resten av FILES hentes i bakgrunnen etter at den nye versjonen er i bruk.
const CORE = __CORE__;

const scope = () => self.registration.scope;
const url = p => new URL(p, scope()).href;
const key = p => url(p) + '?h=' + FILES[p];
// Finner stien i FILES for en adresse (uten ?søk). Mapper som «spill/» har sin egen oppføring.
function pathOf(u) {
  const s = new URL(scope()), x = new URL(u);
  if (x.origin !== s.origin || !x.pathname.startsWith(s.pathname)) return null;
  const p = x.pathname.slice(s.pathname.length) || './';
  return Object.prototype.hasOwnProperty.call(FILES, p) ? p : null;
}

async function fetchStore(c, p) {
  const r = await fetch(url(p), { cache: 'reload' }); // rett fra nettet, ikke fra nettleserens HTTP-cache
  if (!r.ok) throw new Error(p + ' ' + r.status);
  await c.put(key(p), r);
}
// Henter filene som mangler, én og én. Trygt å kalle mange ganger.
let topping = null;
function topUp() {
  return topping || (topping = (async () => {
    const c = await caches.open(STORE);
    for (const p of Object.keys(FILES)) {
      if (await c.match(key(p))) continue;
      try { await fetchStore(c, p); } catch (e) { break; } // uten nett: prøv igjen senere
    }
  })().finally(() => { topping = null; }));
}
async function status() {
  const c = await caches.open(STORE), all = Object.keys(FILES);
  let done = 0; for (const p of all) if (await c.match(key(p))) done++;
  return { version: VERSION, done, total: all.length };
}

self.addEventListener('install', e => {
  e.waitUntil((async () => {
    const c = await caches.open(STORE);
    for (const p of CORE) if (!(await c.match(key(p)))) await fetchStore(c, p);
    await self.skipWaiting();
  })());
});

self.addEventListener('activate', e => {
  e.waitUntil((async () => {
    // Gamle versjonsvise cacher (siren-<versjon>) fra før 0.18.11 slettes: de tok opptil 86 MB hver.
    for (const k of await caches.keys()) if (k.startsWith('siren-') && k !== STORE) await caches.delete(k);
    // Kopier av filer som ikke lenger hører til denne versjonen, slettes.
    const c = await caches.open(STORE), keep = new Set(Object.keys(FILES).map(key));
    for (const r of await c.keys()) if (!keep.has(r.url)) await c.delete(r);
    await self.clients.claim();
  })());
  topUp();
});

// Film spørres etter i biter (Range). Uten nett skjæres biten ut av den lagrede kopien; Safari krever svar 206.
async function utdrag(res, range) {
  const b = await res.blob(), m = /bytes=(\d*)-(\d*)/.exec(range) || [];
  const a = m[1] ? +m[1] : m[2] ? Math.max(0, b.size - m[2]) : 0, z = m[1] && m[2] ? Math.min(+m[2], b.size - 1) : b.size - 1;
  if (a >= b.size) return new Response(null, { status: 416, headers: { 'Content-Range': 'bytes */' + b.size } });
  return new Response(b.slice(a, z + 1), { status: 206, headers: { 'Content-Type': res.headers.get('Content-Type') || 'video/mp4', 'Content-Range': `bytes ${a}-${z}/${b.size}`, 'Accept-Ranges': 'bytes', 'Content-Length': String(z - a + 1) } });
}

const isPage = (req, p) => req.mode === 'navigate' || (p !== null && /(\.html|\/)$/.test(p));

self.addEventListener('fetch', e => {
  const req = e.request;
  const u = new URL(req.url);
  // bare egne filer; nedlastbare filer i last-ned/ går rett til nettet
  if (req.method !== 'GET' || u.origin !== self.location.origin || u.pathname.includes('/last-ned/')) return;
  const p = pathOf(req.url);
  e.respondWith((async () => {
    const c = await caches.open(STORE);
    const saved = p ? await c.match(key(p)) : null;
    if (isPage(req, p)) {
      // Sider: nett først (maks 6 s), så spilleren alltid får nyeste spillkode. Ellers den lagrede kopien.
      try {
        const ctl = new AbortController(), t = setTimeout(() => ctl.abort(), 6000);
        const res = await fetch(req.url, { cache: 'no-cache', signal: ctl.signal });
        clearTimeout(t);
        if (res.ok) return res;
      } catch (err) { /* uten nett eller for tregt */ }
      return saved || (await c.match(key('index.html'))) || Response.error();
    }
    if (saved) return req.headers.has('range') ? utdrag(saved, req.headers.get('range')) : saved;
    try {
      const res = await fetch(req);
      if (p && res.status === 200 && res.type === 'basic') c.put(key(p), res.clone());
      return res;
    } catch (err) { return Response.error(); }
  })());
});

// Sidene spør om status; svaret sier hvor mange filer som er klare uten nett (done/total).
self.addEventListener('message', e => {
  if (e.data !== 'status' || !e.source) return;
  e.waitUntil(status().then(st => { e.source.postMessage(st); if (st.done < st.total) return topUp().then(status).then(s2 => e.source.postMessage(s2)); }));
});
