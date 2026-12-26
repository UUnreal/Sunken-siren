#!/usr/bin/env python3
"""Bygger nettstedet for Relic of the Sunken Siren.

Inn:  spillfila (én stor HTML med innebygd lyd) + forside.html + bilder/
Ut:   <utmappe>/index.html               forsiden
      <utmappe>/spill/index.html         spillet på norsk, uten innebygd lyd
      <utmappe>/spill/index.en.html      engelsk (hvis sunken-siren.en.html finnes)
      <utmappe>/spill/lyd/musikk.js      musikk, felles for alle språk
      <utmappe>/spill/lyd/stemmer*.js    stemmer per språk, lastes i bakgrunnen
      <utmappe>/bilder/*.jpg        skjermbilder til forsiden

Bruk: python3 bygg.py <sunken-siren.html> <utmappe>
Se README.md for hele oppskriften."""
import re, sys, os, json, shutil
src, out = sys.argv[1], sys.argv[2]
here = os.path.dirname(os.path.abspath(__file__))

# Sikkerhetsregler for spillet (Content-Security-Policy). Lyd lastes fra egne filer og
# dekodes lokalt; spillet trenger aldri å hente noe fra nettet, så connect-src er 'none'.
GAME_CSP = ("default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; "
            "img-src 'self' data:; media-src 'self' data: blob:; connect-src 'none'; "
            "worker-src 'self'; manifest-src 'self'; object-src 'none'; base-uri 'none'; form-action 'none'")

g = os.path.join(out, 'spill')
os.makedirs(os.path.join(g, 'lyd'), exist_ok=True)
head = ('<meta http-equiv="Content-Security-Policy" content="%s">\n<meta name="referrer" content="no-referrer">\n'
        '<link rel="manifest" href="../manifest.webmanifest">\n<link rel="icon" href="../ikoner/ikon-192.png">\n'
        '<link rel="apple-touch-icon" href="../ikoner/apple-touch-icon.png">\n' % GAME_CSP)
# Registrerer service workeren (offline) også når spilleren går rett til spillet.
# Ikke last på nytt etter at spilleren har trykket i introen (window.__introTap), ellers må språket velges to ganger.
# Når en ny versjon er lastet ned, lastes siden på nytt, men bare mens startskjermen vises (ikke midt i spillet).
SW_REG = ("<script>if('serviceWorker'in navigator){const h=!!navigator.serviceWorker.controller;"
          "navigator.serviceWorker.addEventListener('controllerchange',()=>{const t=document.getElementById('title');"
          "if(h&&t&&getComputedStyle(t).display!=='none'&&!window.__introTap&&!document.getElementById('intro'))location.reload()});"
          "navigator.serviceWorker.register('../sw.js',{scope:'../'}).catch(()=>{})}</script>")


# Norske stemmer deles per land (stemme-deler.json: VO-nøkkel -> del), så en ny spiller på mobilnett
# får fortelleren for landet hen er i etter ca. 2 MB i stedet for hele fila. Lasterekkefølge: landet i
# lagringen (ny spiller: norge), så «resten» (professoren og figurene), så de andre landene i spillrekkefølge.
# Musikken hentes først når fortellerdelen er lastet, så de ikke deler båndbredden.
# Norge er delt i to: akt 1 (kapittel 26–30) i «norge», akt 2 og 3 (31–40) i «norge2».
# Landet og «resten» hentes med en gang. De andre landene hentes ett om gangen etter introen, så de ikke stjeler fart fra den.
# Spillet venter opptil 9 s på en fortellerreplikk mens window.VOP > 0 (filer igjen å laste).
DELER = ['norge', 'norge2', 'karibia', 'sahara', 'skott', 'japan', 'kina']
VO_LASTER = ("<script id=\"vo\">(function(){var D=%s,c=26;try{c=JSON.parse(localStorage.getItem('siren')).ch||26}catch(e){}"
             "var r=c<=25?'karibia':c<=30?'norge':c<=40?'norge2':c<=55?'sahara':c<=115?'skott':c<=130?'japan':c<=145?'kina':'norge',i=D.indexOf(r),"
             "o=[r,'resten'].concat(D.slice(i+1),D.slice(0,i));window.VO=window.VO||{};window.VOP=o.length;"
             "function v(){if(o.length>=D.length-1&&o.length)return n();setTimeout(function(){document.getElementById('intro')?v():n()},9000)}"
             "function n(){var f=o.shift();if(!f){window.VOP=0;return}var s=document.createElement('script');s.src='lyd/stemmer-'+f+'.js';"
             "s.onload=s.onerror=function(){window.VOP=o.length;if(!window.MU&&!document.getElementById('mu')){var m=document.createElement('script');m.id='mu';m.src='lyd/musikk.js';document.head.appendChild(m)}v()};document.head.appendChild(s)}n()})()</script>")


def del_stemmer(body):
    """Skriver lyd/stemmer-<del>.js og gir tilbake laste-skriptet som erstatter <script id="vo">."""
    vo = json.loads(body[body.index('=') + 1:].strip().rstrip(';'))
    kart = json.load(open(os.path.join(here, 'stemme-deler.json'), encoding='utf-8'))
    deler = {d: {} for d in DELER + ['resten']}
    for k, v in vo.items():  # en replikk kan ligge i flere land (liste), f.eks. felles råd- og sporreplikker
        d = kart.get(k, 'resten')
        for x in (d if isinstance(d, list) else [d]): deler[x][k] = v
    for d, inn in deler.items():
        open(os.path.join(g, 'lyd', 'stemmer-%s.js' % d), 'w', encoding='utf-8').write(
            'Object.assign(window.VO=window.VO||{},%s);' % json.dumps(inn, separators=(',', ':')))
    return VO_LASTER % json.dumps(DELER)


def bygg_spill(fil, lang):
    """Lager spill/index[.lang].html. Musikken er lik for alle språk (lyd/musikk.js),
    stemmene er egne per språk (lyd/stemmer[.lang].js)."""
    suf = '' if lang == 'no' else '.' + lang
    s = open(fil, encoding='utf-8').read()
    # 1) Flytt innebygd lyd ut i egne filer som lastes async (spillet tåler at de kommer sent).
    # Intromusikken (imu) lastes med en gang i egen fil, lyd/intro.js, så den er klar når spilleren trykker start.
    # De ferdige filmene av introen og forsiden (tegnet av 3D-motoren, se verktoy/g3/bakfilm.sh) ligger i egne filer, film/*.mp4.
    # Den nedlastbare fila har små utgaver inni seg (<script id="film">). Dem trenger ikke nettstedet.
    if '<script id="film">' in s:
        s = re.sub(r'<script id="film">.*?</script>', '<script>window.FILMF=1</script>', s, count=1, flags=re.S)
        shutil.copytree(os.path.join(here, 'film'), os.path.join(g, 'film'), dirs_exist_ok=True)
    for sid, name in (('imu', 'intro.js'), ('mu', 'musikk.js'), ('vo', 'stemmer%s.js' % suf)):
        m = re.search(r'<script id="%s">(.*?)</script>' % sid, s, re.S)
        if not m and sid == 'imu': continue
        if not m: sys.exit('FEIL: fant ikke <script id="%s"> i %s' % (sid, fil))
        if sid == 'vo' or lang == 'no':
            body = m.group(1)
            if sid == 'vo' and lang != 'no':  # egne stemmer per språk; spillet leser window.VO_EN før VO
                body = body.replace('window.VO=', 'window.VO_%s=' % lang.upper(), 1)
            if sid == 'mu' and lang == 'no':  # norsk side: laste-skriptet for stemmer henter musikken etter første stemmedel
                open(os.path.join(g, 'lyd', name), 'w', encoding='utf-8').write(body); s = s[:m.start()] + s[m.end():]
                continue
            if sid == 'vo' and lang == 'no':
                s = s[:m.start()] + del_stemmer(body) + s[m.end():]
                continue
            open(os.path.join(g, 'lyd', name), 'w', encoding='utf-8').write(body)
        s = s[:m.start()] + '<script id="%s" src="lyd/%s" async></script>' % (sid, name) + s[m.end():]
    # 2) Sikkerhet: CSP + ingen referrer, og søkelenker åpnes uten tilgang tilbake til spillet.
    if 'Content-Security-Policy' not in s:
        s = s.replace('<meta charset="utf-8">', '<meta charset="utf-8">' + head, 1)
    if 'sw.js' not in s:
        s = s.replace('</body>', SW_REG + '</body>', 1) if '</body>' in s else s + SW_REG
    # 3) De andre språkene ligger som tekst-blokker i den norske fila (js-en, ca. halve fila). På nettstedet hentes de fra egen fil bare når språket
    # er valgt, så siden åpner raskere. Den tomme blokka blir stående: spillet bruker den til å se at språket finnes. Den nedlastbare fila er uendret.
    def ut(m):
        open(os.path.join(g, 'js-%s.js' % m.group(1)), 'w', encoding='utf-8').write(m.group(2).replace('<\\/script', '</script'))
        return '<script type="text/plain" id="js-%s"></script>' % m.group(1)
    s = re.sub(r'<script type="text/plain" id="js-(\w+)">(.*?)</script>', ut, s, flags=re.S)
    gml = "var s=document.createElement('script');s.textContent=t.textContent;document.body.appendChild(s)"
    if 'id="js-' in s:
        if gml not in s: sys.exit('FEIL: fant ikke språklasteren')
        s = s.replace(gml, "document.write('<script src=\"js-'+l+'.js\"><\\/script>')", 1)
    s = s.replace("window.open(u+qq,'_blank')", "window.open(u+qq,'_blank','noopener,noreferrer')")
    open(os.path.join(g, 'index%s.html' % suf), 'w', encoding='utf-8').write(s)
    return s

# Norsk først (den eier musikk.js), så de andre språkene hvis filene finnes ved siden av.
# Originalfilene (med all lyd inni) legges også i last-ned/, så de kan spilles uten nett fra en fil.
dl = os.path.join(out, 'last-ned'); os.makedirs(dl, exist_ok=True)
s = bygg_spill(src, 'no')
shutil.copy(src, os.path.join(dl, 'sunken-siren.html'))
sprak = ['no']
for lang in ('en',):
    f = re.sub(r'\.html$', '.%s.html' % lang, src)
    if os.path.exists(f):
        bygg_spill(f, lang); sprak.append(lang)
        shutil.copy(f, os.path.join(dl, 'sunken-siren.%s.html' % lang))

# 3) Forsiden: tingene i sekken (emoji + navn) hentes fra spillet, så den alltid er i takt.
blk = s[s.find('ITEMS='):].split('};')[0]
items = {k: [e, n] for k, e, n in re.findall(r"(\w+):\['([^']*)','([^']*)'\]", blk)}
f = open(os.path.join(here, 'forside.html'), encoding='utf-8').read()
f = f.replace('/*ITEMS*/{}', json.dumps(items, ensure_ascii=False).replace('</', '<\\/'))
# Versjon og endringer: leses fra CHANGELOG.md og vises på forsiden (de tre nyeste versjonene).
import html
log = open(os.path.join(here, 'CHANGELOG.md'), encoding='utf-8').read()
ver = re.findall(r'^## (.+?) · (.+)$', log, re.M)  # f.eks. «0.16.0 beta · 13. nov 2026»
if not ver: sys.exit('FEIL: fant ingen versjoner i CHANGELOG.md')
spill_ver = re.search(r'Versjon (\d+\.\d+\.\d+)', s)
if spill_ver and spill_ver.group(1) != ver[0][0].split()[0]:
    sys.exit('FEIL: spillet er versjon %s, men CHANGELOG.md starter med %s' % (spill_ver.group(1), ver[0][0]))
blokker = re.split(r'^## ', log, flags=re.M)[1:4]
endr = ''
for b in blokker:
    hode, *linjer = b.strip().split('\n')
    endr += '<p class="ver">%s</p><ul>%s</ul>\n' % (html.escape(hode), ''.join('<li>%s</li>' % html.escape(l[2:]) for l in linjer if l.startswith('- ')))
# Lenke til Lesestart (barneversjonen) bare når den mappen finnes i nettstedet.
LESE = '<p style="margin:10px 0 0;font-size:15px">🐚 <b>For de minste (5–7 år):</b> <a href="lesestart/" style="color:#0a6fd6">Lesestart</a>, lær bokstavlydene sammen med professoren.</p>'
f = f.replace('<!--LESESTART-->', LESE if os.path.isdir(os.path.join(out, 'lesestart')) else '')
f = f.replace('<!--VERSJON-->', html.escape(ver[0][0])).replace('<!--ENDRINGER-->', endr)
open(os.path.join(out, 'index.html'), 'w', encoding='utf-8').write(f)
shutil.copy(os.path.join(here, 'CHANGELOG.md'), out)
print('versjon:', ver[0][0])
shutil.copytree(os.path.join(here, 'bilder'), os.path.join(out, 'bilder'), dirs_exist_ok=True)
shutil.copytree(os.path.join(here, 'ikoner'), os.path.join(out, 'ikoner'), dirs_exist_ok=True)
shutil.copy(os.path.join(here, 'manifest.webmanifest'), out)

# 4) Offline: service worker med liste over alle filer og en versjon (hash av innholdet),
#    så nye versjoner av spillet automatisk erstatter den gamle kopien på enhetene.
import hashlib
alle, h = [], hashlib.sha256()
for root, dirs, files in os.walk(out):
    dirs[:] = [d for d in dirs if not d.startswith('.') and d != 'verktoy']  # aldri .git o.l.
    for n in sorted(files):
        if n in ('sw.js', '.nojekyll') or root.startswith(dl): continue
        rel = os.path.relpath(os.path.join(root, n), out).replace(os.sep, '/')
        alle.append(rel)
for rel in sorted(alle):
    h.update(rel.encode()); h.update(open(os.path.join(out, rel), 'rb').read())
# Hver fil får sin egen hash, så service workeren bare laster ned filer som faktisk er endret (se sw.js).
# Kjernen (sider, intro, ikoner) hentes ved installering; stemmer og musikk (store) hentes i bakgrunnen etterpå.
fh = {r: hashlib.sha256(open(os.path.join(out, r), 'rb').read()).hexdigest()[:12] for r in alle}
fh['./'] = fh['index.html']; fh['spill/'] = fh['spill/index.html']
stor = lambda r: re.match(r'spill/(lyd/(stemmer[-.][\w-]+|musikk)\.js|film/.*)$', r)
core = ['./'] + sorted(r for r in alle if not stor(r)) + ['spill/']
sw = open(os.path.join(here, 'sw.js'), encoding='utf-8').read()
sw = sw.replace('__VERSION__', h.hexdigest()[:12]).replace('__FILES__', json.dumps(dict(sorted(fh.items())))).replace('__CORE__', json.dumps(core))
open(os.path.join(out, 'sw.js'), 'w', encoding='utf-8').write(sw)
mb = lambda L: round(sum(os.path.getsize(os.path.join(out, 'index.html' if r == './' else 'spill/index.html' if r == 'spill/' else r)) for r in L) / 1e6, 1)
print('offline-versjon:', h.hexdigest()[:12], '| ved installering:', len(core), 'filer', mb(core), 'MB | i bakgrunnen:', len(fh) - len(core), 'filer', mb([r for r in alle if stor(r)]), 'MB')
open(os.path.join(out, '.nojekyll'), 'w').close()

for root, _, files in os.walk(out):
    for n in sorted(files):
        p = os.path.join(root, n)
        if n.endswith(('.html', '.js', '.mp4')): print(os.path.relpath(p, out), round(os.path.getsize(p) / 1e6, 2), 'MB')
print('språk:', ', '.join(sprak))
print('ting i sekken-tabellen:', len(items))
