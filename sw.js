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
const VERSION = '85de53e6b36a';
const STORE = 'siren-filer';
// sti -> hash av innholdet
const FILES = {"./": "0fdbf30c1ed7", "CHANGELOG.md": "9a0cab2b0e43", "bilder/bibliotek.jpg": "a37cf57a32d8", "bilder/port.jpg": "57be23a74bf7", "bilder/speilsal.jpg": "f97888ca69cd", "bilder/taverna.jpg": "c69f92c8e381", "bilder/tempel.jpg": "d5e2e4acee9d", "bilder/yacht.jpg": "f8ea9cdc233a", "ikoner/apple-touch-icon.png": "627b82b5f782", "ikoner/ikon-192.png": "a7582ab3a4e6", "ikoner/ikon-512.png": "4c31f09d3bf3", "ikoner/ikon-maskable-512.png": "d0053e8505b6", "index.html": "0fdbf30c1ed7", "manifest.webmanifest": "b5fc0ff93acb", "spill/": "ea5dc02dc791", "spill/film/forside-bred.mp4": "5828038a06cd", "spill/film/forside-smal.mp4": "9101f1c275fc", "spill/film/intro-bred.mp4": "411172d939e8", "spill/film/intro-smal.mp4": "b17e0f5b0b41", "spill/index.en.html": "3e0226329bcd", "spill/index.html": "ea5dc02dc791", "spill/js-en.js": "125e6eb5d1c0", "spill/lyd/intro.js": "f03b9ae727d7", "spill/lyd/musikk.js": "ac36dd04c3be", "spill/lyd/stemmer-japan.js": "ae8e5f4a0bc3", "spill/lyd/stemmer-karibia.js": "4022a8ef8886", "spill/lyd/stemmer-kina.js": "ec7c306cd0b7", "spill/lyd/stemmer-norge.js": "d4e3cf34f79c", "spill/lyd/stemmer-norge2.js": "ce5b0ce95abc", "spill/lyd/stemmer-resten.js": "241b169b5f43", "spill/lyd/stemmer-sahara.js": "bdb7d8e406bd", "spill/lyd/stemmer-skott.js": "c32f0200e21c", "spill/lyd/stemmer.en.js": "5101bb96390a"};
// Hentes under installering (lite). Resten av FILES hentes i bakgrunnen etter at den nye versjonen er i bruk.
const CORE = ["./", "CHANGELOG.md", "bilder/bibliotek.jpg", "bilder/port.jpg", "bilder/speilsal.jpg", "bilder/taverna.jpg", "bilder/tempel.jpg", "bilder/yacht.jpg", "ikoner/apple-touch-icon.png", "ikoner/ikon-192.png", "ikoner/ikon-512.png", "ikoner/ikon-maskable-512.png", "index.html", "manifest.webmanifest", "spill/index.en.html", "spill/index.html", "spill/js-en.js", "spill/lyd/intro.js", "spill/"];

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
