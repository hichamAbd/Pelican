import { words as w, lang } from './words.js';
import { pasteCode } from './shortcut.js';

const VERSION = 4;
const $ = (id) => document.getElementById(id);
const el = (tag, props = {}, ...kids) => { const e = Object.assign(document.createElement(tag), props); e.append(...kids); return e; };
const iphone = /iPhone|iPad|iPod/.test(navigator.userAgent) || (navigator.platform === 'MacIntel' && navigator.maxTouchPoints > 1);
const installed = matchMedia('(display-mode: standalone)').matches || navigator.standalone === true;
const memory = {   // private browsing may refuse to remember: Pelican works without it
  get: (k) => { try { return localStorage.getItem(`pelican:${k}`); } catch { return null; } },
  set: (k, v) => { try { localStorage.setItem(`pelican:${k}`, v); } catch { /* forgotten */ } },
};

document.documentElement.lang = lang;
for (const e of document.querySelectorAll('[data-w]')) e.textContent = w[e.dataset.w];
for (const e of document.querySelectorAll('[data-label]')) e.setAttribute('aria-label', w[e.dataset.label]);
for (const e of document.querySelectorAll('[data-hint]')) e.placeholder = w[e.dataset.hint];
for (const e of document.querySelectorAll('[data-list]')) for (const t of w[e.dataset.list]) e.append(el('li', { textContent: t }));

const number = new Intl.NumberFormat(lang, { maximumFractionDigits: 1 });
function weight(n) { let i = 0; while (n >= 1000 && i < 3) { n /= 1024; i++; } return `${number.format(i < 2 ? Math.ceil(n) : n)} ${w.units[i]}`; }
function moment(at) {
  const d = new Date(at * 1000), now = new Date(), day = (x) => new Date(x.getFullYear(), x.getMonth(), x.getDate()).getTime();
  const time = d.toLocaleTimeString(lang, { hour: '2-digit', minute: '2-digit' }), days = Math.round((day(now) - day(d)) / 864e5);
  if (days <= 0) return time;
  return days === 1 ? `${w.yesterday}, ${time}` : d.toLocaleDateString(lang, { day: 'numeric', month: 'short', ...(d.getFullYear() === now.getFullYear() ? {} : { year: 'numeric' }) });
}
let toastTimer;
function toast(t) { $('toast').textContent = t; $('toast').classList.add('on'); clearTimeout(toastTimer); toastTimer = setTimeout(() => $('toast').classList.remove('on'), 2600); }
for (const d of document.querySelectorAll('dialog')) d.addEventListener('click', (e) => { if (e.target === d || e.target.closest('[data-close]')) d.close(); });

// ---- the server ----
async function call(path, options = {}) {
  const r = await fetch(path, { cache: 'no-store', ...options, headers: { 'X-Pelican': '1', ...options.headers } });
  if (!r.ok) throw Object.assign(new Error('refused'), { status: r.status });
  return r.json();
}
let state = { version: null, items: [], used: 0, free: Infinity }, watching = null;
function reachable(yes) { $('offline').hidden = yes; }

/** Asks what is new and waits for the answer: the server replies as soon as something changes. */
async function watch() {
  watching?.abort();
  const me = watching = new AbortController();
  while (watching === me && !document.hidden) {
    try {
      const timer = setTimeout(() => me.abort(), 40000);
      const news = await call(`/api/items${state.version ? `?since=${encodeURIComponent(state.version)}` : ''}`, { signal: me.signal });
      clearTimeout(timer);
      if (watching !== me) return;
      reachable(true);
      const changed = news.version !== state.version;
      state = news;
      if (changed) draw();
    } catch {
      if (watching !== me) return;
      if (me.signal.aborted) return watch();
      reachable(false);
      await new Promise((r) => setTimeout(r, 3000));
    }
  }
}
document.addEventListener('visibilitychange', () => { if (document.hidden) { const old = watching; watching = null; old?.abort(); } else watch(); });

// ---- the two tabs ----
const panels = { text: $('text'), files: $('files') };
const lists = { text: panels.text.querySelector('.list'), files: $('received') };
let tab = 'text';
function show(name) {
  if (choosing) choose(false);
  tab = name;
  for (const k of ['text', 'files']) {
    panels[k].hidden = k !== name;
    $(`tab-${k}`).setAttribute('aria-selected', k === name);
    $(`tab-${k}`).tabIndex = k === name ? 0 : -1;
  }
  memory.set('tab', name);
  if (name === 'text') fold();
}
for (const k of ['text', 'files']) {
  $(`tab-${k}`).addEventListener('click', () => show(k));
  $(`tab-${k}`).addEventListener('keydown', (e) => { if (e.key === 'ArrowLeft' || e.key === 'ArrowRight') { const o = k === 'text' ? 'files' : 'text'; show(o); $(`tab-${o}`).focus(); } });
}

// ---- drawing the lists ----
const shown = new Map();   // id -> its line on the page
const mine = (name) => state.items.filter((i) => (i.kind === 'text') === (name === 'text'));
function draw() {
  const here = new Set(state.items.map((i) => i.id));
  for (const [id, li] of shown) if (!here.has(id)) { li.remove(); shown.delete(id); picked.delete(id); }
  for (const name of ['text', 'files']) {
    const items = mine(name);
    let before = null;
    for (const item of [...items].reverse()) {
      let li = shown.get(item.id);
      if (!li) { li = name === 'text' ? textLine(item) : fileLine(item); li.dataset.id = item.id; shown.set(item.id, li); }
      if (item.thumb && !li.pictured) { li.pictured = true; li.querySelector('.stamp').replaceChildren(el('img', { src: `/thumbs/${item.id}.jpg`, alt: '', loading: 'lazy' })); }
      li.querySelector('.when').textContent = item.kind === 'text' ? moment(item.at) : `${weight(item.size)} · ${moment(item.at)}`;
      if (li.nextSibling !== before || li.parentNode !== lists[name]) lists[name].insertBefore(li, before);
      before = li;
    }
    $(`tab-${name}`).querySelector('small').textContent = items.length || '';
    panels[name].querySelector('.bar').hidden = !items.length;
    panels[name].querySelector('.empty').hidden = !!items.length || (name === 'files' && !!$('sending').children.length);
  }
  if (choosing && !mine(tab).length) choose(false); else tally();
  if (tab === 'text') fold();
  $('space').textContent = w.used(weight(state.used), weight(state.free));
}

/** The words, with web addresses that can be tapped. Never read as HTML. */
function linked(text) {
  const out = []; let at = 0;
  for (const m of text.matchAll(/https?:\/\/[^\s<>"']+[^\s<>"'.,;:!?)\]}»”’]/gi)) {
    out.push(text.slice(at, m.index), el('a', { href: m[0], target: '_blank', rel: 'noopener noreferrer', textContent: m[0] }));
    at = m.index + m[0].length;
  }
  return [...out, text.slice(at)];
}
function textLine(item) {
  const words = el('div', { className: 'words short' }, ...linked(item.text)), more = el('button', { type: 'button', className: 'link more', textContent: w.more, hidden: true });
  more.addEventListener('click', () => { more.textContent = words.classList.toggle('short') ? w.more : w.less; });
  const copy = el('button', { type: 'button', className: 'link', textContent: w.copy }), del = el('button', { type: 'button', className: 'link alert', textContent: w.del });
  copy.addEventListener('click', async () => { copy.textContent = (await toClipboard(item.text)) ? w.copied : w.copy; setTimeout(() => { copy.textContent = w.copy; }, 2000); });
  del.addEventListener('click', () => remove([item.id], w.thisText));
  return el('li', {}, words, more, el('div', { className: 'foot' }, el('span', { className: 'small when' }), copy, del, el('span', { className: 'tick' })));
}
// "Show all" appears only under texts that are really cut, which can be measured only while they are on screen.
function fold() { for (const li of lists.text.children) { const t = li.querySelector('.short'); if (t) li.querySelector('.more').hidden = t.scrollHeight <= t.clientHeight + 2; } }
addEventListener('resize', () => { if (tab === 'text') fold(); });

const ending = (name) => (/\.([^.]{1,5})$/.exec(name)?.[1] || '').toUpperCase();
function fileLine(item) {
  const open = el('button', { type: 'button', className: 'open' }, el('span', { className: 'stamp', textContent: ending(item.name) }), el('span', { className: 'about' }, el('b', { textContent: item.name }), el('small', { className: 'when' })));
  const get = el('button', { type: 'button', className: 'link', textContent: w.save });
  open.addEventListener('click', () => { if (!choosing) look(item); });
  get.addEventListener('click', () => save([item], get, w.save));
  return el('li', { className: 'file' }, el('span', { className: 'tick' }), open, get);
}

// ---- texts ----
async function toClipboard(text) {
  try { await navigator.clipboard.writeText(text); return true; } catch { /* older way below */ }
  const t = el('textarea', { value: text }); document.body.append(t); t.select();
  const ok = document.execCommand('copy'); t.remove();
  if (!ok) toast(w.notDone);
  return ok;
}
const draft = $('draft');
function grow() { draft.style.height = 'auto'; draft.style.height = `${draft.scrollHeight}px`; $('share').disabled = !draft.value.trim(); memory.set('draft', draft.value.length < 1e5 ? draft.value : ''); }
draft.addEventListener('input', grow);
draft.addEventListener('keydown', (e) => { if (e.key === 'Enter' && (e.ctrlKey || e.metaKey)) { e.preventDefault(); $('write').requestSubmit(); } });
$('write').addEventListener('submit', async (e) => {
  e.preventDefault();
  const text = draft.value;
  if (!text.trim() || $('share').disabled) return;
  $('share').disabled = true;
  try {
    await call('/api/text', { method: 'POST', body: text, headers: { 'Content-Type': 'text/plain; charset=utf-8' }, signal: AbortSignal.timeout(20000) });
    if (draft.value === text) draft.value = '';
  } catch (err) { toast(err.status === 413 ? w.tooLong : w.notSent); }
  grow();
});
function insert(text) {
  draft.setRangeText(text, draft.selectionStart, draft.selectionEnd, 'end');
  grow();
}
$('paste').addEventListener('click', async () => {
  let items;
  try { items = await navigator.clipboard.read(); }
  catch { draft.focus(); return toast(w.noPaste); }
  for (const kind of ['text/plain', 'text/uri-list']) for (const i of items) if (i.types.includes(kind)) { const t = await (await i.getType(kind)).text(); if (t.trim()) return insert(t); }
  const pictures = [];
  for (const i of items) { const t = i.types.find((x) => x.startsWith('image/')); if (t) pictures.push(named(await i.getType(t))); }
  if (pictures.length) add(pictures); else toast(w.nothing);
});

// ---- sending files ----
const named = (blob) => new File([blob], `${w.pasted}.${(blob.type.split('/')[1] || 'png').replace('jpeg', 'jpg')}`, { type: blob.type });
const queue = []; let running = 0;
function add(files) {
  if (!files.length) return;
  show('files');
  for (const file of files) {
    const say = el('small', { textContent: w.waiting }), fill = el('i'), stop = el('button', { type: 'button', className: 'link', textContent: w.cancel }), again = el('button', { type: 'button', className: 'link', textContent: w.again, hidden: true });
    const li = el('li', { className: 'file' }, el('span', { className: 'open' }, el('span', { className: 'stamp', textContent: ending(file.name) }), el('span', { className: 'about' }, el('b', { textContent: file.name }), say, el('div', { className: 'track' }, fill))), again, stop);
    const job = { file, li, say, fill, again, stop, xhr: null, over: false };
    stop.addEventListener('click', () => { job.over = true; job.xhr?.abort(); const i = queue.indexOf(job); if (i >= 0) queue.splice(i, 1); li.remove(); draw(); });
    again.addEventListener('click', () => { again.hidden = true; li.classList.remove('failed'); say.textContent = w.waiting; queue.push(job); next(); });
    $('sending').append(li);
    queue.push(job);
  }
  draw(); next();
}
function next() {
  while (running < 2 && queue.length) { running++; transfer(queue.shift()).finally(() => { running--; next(); }); }
}
async function transfer(job) {
  const { file, li, say, fill, again } = job;
  const failed = (why) => { if (job.over) return; li.classList.add('failed'); say.textContent = why; fill.style.transform = 'scaleX(0)'; again.hidden = false; };
  if (file.size > state.free) return failed(w.full);
  const status = await new Promise((done) => {
    const x = job.xhr = new XMLHttpRequest();
    x.open('POST', '/api/file');
    x.setRequestHeader('X-Pelican', '1');
    x.setRequestHeader('X-Pelican-Name', encodeURIComponent(file.name));
    x.upload.onprogress = (e) => { fill.style.transform = `scaleX(${e.total ? e.loaded / e.total : 1})`; say.textContent = w.sent(weight(e.loaded), weight(e.total)); };
    x.onloadend = () => done(x.status);
    x.send(new Blob([file], { type: 'application/octet-stream' }));
  });
  if (status === 200) { job.over = true; li.remove(); draw(); } else failed(status === 507 ? w.full : w.failed);
}
$('pick').addEventListener('click', () => $('picker').click());
$('picker').addEventListener('change', () => { add([...$('picker').files]); $('picker').value = ''; });
addEventListener('beforeunload', (e) => { if (running) { e.preventDefault(); e.returnValue = w.leaving; } });
addEventListener('paste', (e) => {
  const files = [...(e.clipboardData?.files || [])];
  const text = e.clipboardData?.getData('text/plain');
  if (files.length && !text) { e.preventDefault(); add(files.map((f) => (/^image\.\w+$/.test(f.name) ? named(f) : f))); }
  else if (text && e.target !== draft && !document.querySelector('dialog[open]')) { e.preventDefault(); show('text'); insert(text); }
});
let over = 0;
const carries = (e) => [...(e.dataTransfer?.types || [])].includes('Files');
addEventListener('dragenter', (e) => { if (carries(e)) { over++; if (tab !== 'files') show('files'); document.body.classList.add('dropping'); } });
addEventListener('dragleave', (e) => { if (carries(e) && --over <= 0) { over = 0; document.body.classList.remove('dropping'); } });
addEventListener('dragover', (e) => { if (carries(e)) e.preventDefault(); });
addEventListener('drop', (e) => { if (!carries(e)) return; e.preventDefault(); over = 0; document.body.classList.remove('dropping'); add([...e.dataTransfer.files]); });

// ---- looking at a file, saving it ----
const address = (i, save) => `/files/${i.id}/${encodeURIComponent(i.name)}${save ? '?save' : ''}`;
let looking = null;
function look(item) {
  looking = item;
  const src = address(item);
  const media = item.show === 'image' ? el('img', { src, alt: '' }) : item.show === 'video' ? el('video', { src, controls: true, playsInline: true, preload: 'metadata' }) : item.show === 'audio' ? el('audio', { src, controls: true }) : null;
  // A photo this browser can't show (HEIC on Windows): its small picture instead.
  if (item.show === 'image') media.addEventListener('error', () => { if (item.thumb && !media.src.includes('/thumbs/')) media.src = `/thumbs/${item.id}.jpg`; else media.remove(); });
  $('look-at').replaceChildren(...(media ? [media] : []));
  $('look-name').textContent = item.name;
  $('look-facts').textContent = `${weight(item.size)} · ${moment(item.at)}`;
  $('look-save').textContent = w.save;
  $('look-open').hidden = !item.show; $('look-open').href = src;
  $('look').showModal();
}
$('look').addEventListener('close', () => $('look-at').replaceChildren());
$('look-save').addEventListener('click', () => save([looking], $('look-save'), w.save));
$('look-delete').addEventListener('click', () => { $('look').close(); remove([looking.id], looking.name); });

function download(href) { const a = el('a', { href, download: '' }); document.body.append(a); a.click(); a.remove(); }
const LARGE = 300 * 1024 ** 2;
/** iPhone: the Share sheet, where "Save Image" and "Save to Files" are. Elsewhere: an ordinary download. */
async function save(items, button, name) {
  if (!iphone || !navigator.canShare) return download(items.length === 1 ? address(items[0], true) : `/zip?ids=${items.map((i) => i.id).join()}`);
  if (items.reduce((n, i) => n + i.size, 0) > LARGE) {   // too large for the phone's memory: Safari downloads it
    const a = el('a', { href: items.length === 1 ? address(items[0], true) : `/zip?ids=${items.map((i) => i.id).join()}`, target: '_blank', rel: 'noopener' });
    document.body.append(a); a.click(); a.remove(); return;
  }
  const key = items.map((i) => i.id).join();
  if (button.busy) return;
  try {
    if (button.ready?.key !== key) {
      button.busy = true;
      button.ready = { key, files: await fetchAll(items, (p) => { button.textContent = w.getting(p); }) };
    }
    await navigator.share({ files: button.ready.files });
    button.ready = null; button.textContent = name;
  } catch (e) {
    // iPhone opens the sheet only right after a tap. If fetching took too long, one more tap does it.
    if (e.name === 'NotAllowedError' && button.ready) button.textContent = w.ready;
    else { button.ready = null; button.textContent = name; if (e.name !== 'AbortError') toast(e.status === 404 ? w.gone : w.notDone); }
  }
  button.busy = false;
}
async function fetchAll(items, tell) {
  const total = items.reduce((n, i) => n + i.size, 0) || 1, files = []; let got = 0;
  for (const i of items) {
    const r = await fetch(address(i, true));
    if (!r.ok) throw Object.assign(new Error('gone'), { status: r.status });
    const bits = [];
    for (const reader = r.body.getReader(); ;) { const { done, value } = await reader.read(); if (done) break; bits.push(value); got += value.length; tell(Math.min(100, Math.round(100 * got / total))); }
    files.push(new File(bits, i.name, { type: r.headers.get('Content-Type').split(';')[0] }));
  }
  return files;
}

// ---- deleting ----
let doomed = [];
function remove(ids, one) { doomed = ids; $('sure-title').textContent = w.sure(ids.length, one); $('sure').showModal(); }
$('sure-yes').addEventListener('click', async () => {
  $('sure').close();
  try { await call('/api/delete', { method: 'POST', body: JSON.stringify(doomed), signal: AbortSignal.timeout(20000) }); if (choosing) choose(false); }
  catch { toast(w.notDone); }
});

// ---- choosing several ----
let choosing = false; const picked = new Set();
function choose(on) {
  choosing = on; picked.clear();
  document.body.classList.toggle('choosing', on);
  $('chosen').hidden = !on;
  for (const b of document.querySelectorAll('[data-do="select"]')) b.textContent = on ? w.done : w.select;
  for (const b of document.querySelectorAll('[data-do="all"]')) b.hidden = !on;
  tally();
}
function tally() {
  for (const [id, li] of shown) { if (choosing) { li.setAttribute('role', 'checkbox'); li.setAttribute('aria-checked', picked.has(id)); li.tabIndex = 0; } else for (const a of ['role', 'aria-checked', 'tabindex']) li.removeAttribute(a); }
  const s = $('save-chosen');
  s.hidden = tab !== 'files';
  if (!s.busy) { s.ready = null; s.textContent = w.saveN(picked.size); }
  $('delete-chosen').textContent = w.delN(picked.size);
  s.disabled = $('delete-chosen').disabled = !picked.size;
}
for (const b of document.querySelectorAll('[data-do="select"]')) b.addEventListener('click', () => choose(!choosing));
for (const b of document.querySelectorAll('[data-do="all"]')) b.addEventListener('click', () => { const all = mine(tab); if (picked.size === all.length) picked.clear(); else for (const i of all) picked.add(i.id); tally(); });
for (const l of Object.values(lists)) {
  const flip = (e) => { const li = e.target.closest('li'); if (!choosing || !li) return; e.preventDefault(); if (!picked.delete(li.dataset.id)) picked.add(li.dataset.id); tally(); };
  l.addEventListener('click', flip);
  l.addEventListener('keydown', (e) => { if (e.key === ' ' || e.key === 'Enter') flip(e); });
}
$('delete-chosen').addEventListener('click', () => { const ids = [...picked], one = state.items.find((i) => i.id === ids[0]); remove(ids, one?.name || w.thisText); });
$('save-chosen').addEventListener('click', () => save(mine('files').filter((i) => picked.has(i.id)), $('save-chosen'), w.saveN(picked.size)));

// ---- settings ----
$('settings').addEventListener('click', () => { $('update-say').textContent = ''; $('update').textContent = w.check; $('update').onclick = check; $('about').showModal(); });
$('version').textContent = w.version(VERSION);
$('menu-steps').hidden = !iphone;
if (!iphone) document.querySelector('[data-w="menuNote"]').textContent += ` ${w.menuElse}`;
$('copy-code').addEventListener('click', async () => { if (await toClipboard(pasteCode(location.origin, w, lang))) { $('copy-code').textContent = w.copied; setTimeout(() => { $('copy-code').textContent = w.menuCopy; }, 2500); } });
async function check() {
  const say = $('update-say'), button = $('update');
  button.disabled = true;
  try {
    const last = await (await fetch('version.json', { cache: 'no-store', signal: AbortSignal.timeout(8000) })).json();
    if (last.version > VERSION) { say.textContent = w.newer(last.version, last.notes); button.textContent = w.update; button.onclick = update; } else say.textContent = w.latest;
  } catch { say.textContent = w.noCheck; }
  button.disabled = false;
}
async function update() {
  $('update').disabled = true;
  const r = await navigator.serviceWorker?.getRegistration().catch(() => null);
  if (!r) return location.reload();
  navigator.serviceWorker.addEventListener('controllerchange', () => location.reload());
  await r.update().catch(() => {});
  const fresh = r.installing || r.waiting;
  if (!fresh) return location.reload();
  const go = () => { if (fresh.state === 'installed') fresh.postMessage('skipWaiting'); };
  fresh.addEventListener('statechange', go); go();
}

// ---- home screen ----
let prompt = null;
$('install').hidden = installed;
if (!iphone && !matchMedia('(pointer: coarse)').matches) $('install').textContent = $('home-title').textContent = w.installPc;
addEventListener('beforeinstallprompt', (e) => { e.preventDefault(); prompt = e; });
addEventListener('appinstalled', () => { $('install').hidden = true; });
$('install').addEventListener('click', async () => {
  if (prompt) { prompt.prompt(); prompt = null; return; }
  $('home-steps').replaceChildren(...w[iphone ? 'homeIphone' : 'homeOther'].map((t) => el('li', { textContent: t })));
  $('home-note').textContent = w[iphone ? 'homeIphoneNote' : 'homeOtherNote'];
  $('home').showModal();
});

for (const type of ['gesturestart', 'gesturechange']) document.addEventListener(type, (e) => e.preventDefault());
document.addEventListener('touchmove', (e) => { if (e.touches.length > 1) e.preventDefault(); }, { passive: false });
if ('serviceWorker' in navigator) navigator.serviceWorker.register('sw.js').catch(() => {});
draft.value = memory.get('draft') || '';
show(memory.get('tab') === 'files' ? 'files' : 'text');
grow();
watch();
