import { words as w, lang } from './words.js?v=2';
import { readLink, profile } from './profile.js?v=2';
import { pasteCode } from './shortcut.js?v=2';

const PORT = 48620, $ = (id) => document.getElementById(id);
document.documentElement.lang = lang;
document.title = w.title;
for (const el of document.querySelectorAll('[data-w]')) el.textContent = w[el.dataset.w];
for (const el of document.querySelectorAll('[data-list]')) for (const t of w[el.dataset.list]) el.append(Object.assign(document.createElement('li'), { textContent: t }));

const pc = readLink(location.hash);
$('lost').hidden = !!pc;
$('steps').hidden = !pc;

if (pc) {
  const base = `https://${pc.host}.local:${PORT}`;
  $('pc').textContent = pc.host.toUpperCase();
  const type = 'application/x-apple-aspen-config';
  const ready = profile(pc, w).then(async (xml) => {
    $('save').href = URL.createObjectURL(new Blob([xml], { type }));
    if (!('serviceWorker' in navigator)) return false;
    await navigator.serviceWorker.register('sw.js');
    await navigator.serviceWorker.ready;
    await (await caches.open('pelican-profile')).put('pelican.mobileconfig', new Response(xml, { headers: { 'Content-Type': type } }));
    return true;
  }).catch(() => false);
  $('get').addEventListener('click', async () => { if (await ready) location.href = 'pelican.mobileconfig'; else $('save').click(); });

  $('check').addEventListener('click', async () => {
    const say = $('answer');
    $('check').disabled = true; say.className = ''; say.textContent = w.s2wait;
    let ok = false;
    try { ok = (await (await fetch(`${base}/hello`, { cache: 'no-store', signal: AbortSignal.timeout(8000) })).text()) === 'PELICAN'; } catch { /* not found, or not trusted */ }
    say.className = ok ? 'ok' : 'no'; say.textContent = ok ? w.s2ok : w.s2no;
    $('check').disabled = false;
  });

  $('copy').addEventListener('click', async () => {
    const code = pasteCode(base, w);
    try { await navigator.clipboard.writeText(code); }
    catch { const t = document.createElement('textarea'); t.value = code; document.body.append(t); t.select(); document.execCommand('copy'); t.remove(); }
    $('copy').textContent = w.s3done;
    setTimeout(() => { $('copy').textContent = w.s3b; }, 2500);
  });
}
for (const type of ['gesturestart', 'gesturechange']) document.addEventListener(type, (e) => e.preventDefault());
document.addEventListener('touchmove', (e) => { if (e.touches.length > 1) e.preventDefault(); }, { passive: false });
