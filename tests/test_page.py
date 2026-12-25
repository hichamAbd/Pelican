"""Uses the real page in Microsoft Edge, as an iPhone and as a computer, and runs the generated Shortcut against the real server.
python -m pip install playwright, then: python tests/test_page.py [folder for the pictures]"""
import base64, faulthandler, http.client, json, os, pathlib, plistlib, re, shutil, socket, subprocess, sys, tempfile, time, zipfile
from playwright.sync_api import sync_playwright

ROOT = pathlib.Path(__file__).resolve().parent.parent
DATA = pathlib.Path(tempfile.mkdtemp(prefix='pelican-test-'))
SHOTS = pathlib.Path(sys.argv[1]) if len(sys.argv) > 1 else DATA / 'shots'
SHOTS.mkdir(parents=True, exist_ok=True)
with socket.socket() as s:
    s.bind(('127.0.0.1', 0)); PORT = s.getsockname()[1]
BASE = f'http://127.0.0.1:{PORT}'
IPHONE = 'Mozilla/5.0 (iPhone; CPU iPhone OS 18_7 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/27.0 Mobile/15E148 Safari/604.1'
bad = 0


def check(name, ok, note=''):
    global bad
    bad += not ok
    print(('ok    ' if ok else 'FAIL  ') + name + (f'  [{note}]' if note and not ok else ''), flush=True)


def start():
    p = subprocess.Popen([sys.executable, '-B', str(ROOT / 'server/app.py'), '--test', '--port', str(PORT), '--data', str(DATA / 'store')])
    for _ in range(100):
        try:
            socket.create_connection(('127.0.0.1', PORT), 1).close(); return p
        except OSError:
            time.sleep(0.05)
    raise SystemExit('the server did not start')


def items():
    c = http.client.HTTPConnection('127.0.0.1', PORT, timeout=10); c.request('GET', '/api/items', headers={'X-Pelican': '1'})
    return json.loads(c.getresponse().read())['items']


def until(page, test, seconds=6):
    """Pelican's own rules forbid the usual wait_for_function, which writes code into the page."""
    end = time.time() + seconds
    while not page.evaluate(test):
        if time.time() > end: raise SystemExit(f'waited in vain for: {test}')
        page.wait_for_timeout(50)


# ---- the Shortcut, action by action ----
def run_shortcut(lines, shared):
    acts = [plistlib.loads(base64.b64decode(line)) for line in lines]
    res, var, said = {}, {}, []

    def value(r):
        return shared if r['Type'] == 'ExtensionInput' else res[r['OutputUUID']] if r['Type'] == 'ActionOutput' else var[r['VariableName']]

    def words(t):
        if isinstance(t, str):
            return t
        s = t['Value']['string']
        for k, r in sorted(t['Value']['attachmentsByRange'].items(), key=lambda i: -int(i[0][1:].split(',')[0])):
            i = int(k[1:].split(',')[0]); v = value(r)
            v = v[0] if isinstance(v, list) and v else v
            s = s[:i] + ('' if v in (None, []) else v['text'] if isinstance(v, dict) else str(v)) + s[i + 1:]
        return s

    def go(i, end):
        while i < end:
            n, p, r = acts[i]['WFWorkflowActionIdentifier'].removeprefix('is.workflow.actions.'), acts[i]['WFWorkflowActionParameters'], None
            if n in ('repeat.each', 'conditional'):
                same = [j for j, a in enumerate(acts) if a['WFWorkflowActionParameters'].get('GroupingIdentifier') == p['GroupingIdentifier']]
                if n == 'repeat.each':
                    out = []
                    for var['Repeat Index'], var['Repeat Item'] in enumerate(shared, 1):
                        out.append(go(i + 1, same[1]))
                    res[acts[same[1]]['WFWorkflowActionParameters']['UUID']] = out
                    r = out
                else:
                    r = go(i + 1, same[1]) if value(p['WFInput']['Variable']['Value']) else go(same[1] + 1, same[2])
                i = same[-1]
            elif n == 'getitemtype': r = value(p['WFInput']['Value'])['type']
            elif n == 'text.match': r = re.findall(p['WFMatchTextPattern'], words(p['text']))
            elif n == 'detect.link': r = re.findall(r'https?://\S+', value(p['WFInput']['Value']).get('link') or value(p['WFInput']['Value'])['text'])
            elif n == 'getitemfromlist': v = value(p['WFInput']['Value']); r = v[-1 if p['WFItemSpecifier'] == 'Last Item' else 0] if v else None
            elif n == 'notification': said.append(words(p['WFNotificationActionBody']))
            elif n == 'downloadurl':
                body = b''
                for f in p['WFFormValues']['Value']['WFDictionaryFieldValueItems']:
                    k = words(f['WFKey'])
                    if f['WFItemType'] == 5:
                        v = value(f['WFValue']['Value']['Value']); body += f'--B\r\nContent-Disposition: form-data; name="{k}"; filename="{v["name"]}"\r\nContent-Type: image/heic\r\n\r\n'.encode() + v['data'] + b'\r\n'
                    else:
                        body += f'--B\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{words(f["WFValue"])}\r\n'.encode()
                head = {words(h['WFKey']): words(h['WFValue']) for h in p['WFHTTPHeaders']['Value']['WFDictionaryFieldValueItems']}
                c = http.client.HTTPConnection('127.0.0.1', PORT, timeout=10)
                assert p['WFURL'] == f'{BASE}/send' and p['WFHTTPBodyType'] == 'Form'
                c.request(p['WFHTTPMethod'], '/send', body + b'--B--\r\n', {**head, 'Content-Type': 'multipart/form-data; boundary=B'})
                r = c.getresponse().read().decode()
            else: assert n == 'comment', n
            if p.get('UUID'): res[p['UUID']] = r
            last = r
            i += 1
        return last

    go(0, len(acts))
    return said


def main(p):
    global server
    b = p.chromium.launch(channel='msedge')
    errors = []

    def phone(width=390, height=780, dark=False, lang='fr-FR', ua=IPHONE, touch=True, before=''):
        c = b.new_context(viewport={'width': width, 'height': height}, device_scale_factor=2, color_scheme='dark' if dark else 'light', locale=lang, has_touch=touch, is_mobile=touch, accept_downloads=True, **({'user_agent': ua} if ua else {}))
        c.grant_permissions(['clipboard-read', 'clipboard-write'], origin=BASE)
        if before: c.add_init_script(before)
        g = c.new_page()
        g.on('console', lambda m: errors.append(m.text) if m.type == 'error' else None); g.on('pageerror', lambda e: errors.append(str(e)))
        g.goto(BASE + '/'); until(g, "document.querySelector('#tab-text small') && !document.querySelector('#text .bar').hidden || !document.querySelector('#text .empty').hidden")
        return g

    # -- texts --
    a = phone(before="""navigator.canShare = () => true; window.shares = []; window.refuse = 0;
        navigator.share = async (d) => { if (window.refuse) { window.refuse = 0; throw new DOMException('', 'NotAllowedError'); } window.shares.push(d.files.map((f) => [f.name, f.size, f.type])); };""")
    pc = phone(1200, 800, lang='en-GB', ua=None, touch=False)
    check('language follows the device', a.inner_text('#tab-files span') == 'Fichiers' and pc.inner_text('#tab-files span') == 'Files')
    check('empty at first', a.is_visible('#text .empty'))
    a.screenshot(path=str(SHOTS / 'empty.png'))
    check('Share waits for a text', a.is_disabled('#share'))
    a.fill('#draft', 'Rendez-vous samedi à 14 h 30\nhttps://example.org/plan?x=1. Ne pas oublier <img src=x onerror=alert(1)>')
    a.click('#share')
    pc.wait_for_selector('#text .list li', timeout=3000)
    check('a text shows up on the other device by itself, as plain words', '<img src=x' in pc.inner_text('.words') and pc.locator('.words img').count() == 0)
    check('its web address can be tapped, without the full stop', pc.get_attribute('.words a', 'href') == 'https://example.org/plan?x=1')
    check('the box is empty again', a.input_value('#draft') == '')
    pc.click('.foot .link >> nth=0')
    until(pc, "document.querySelector('.foot .link').textContent === 'Copied'")
    check('Copy gives back the exact text', pc.evaluate('navigator.clipboard.readText()').replace('\r', '') == items()[0]['text'])
    a.evaluate("navigator.clipboard.writeText('collé 🦩')"); a.click('#paste'); until(a, "document.querySelector('#draft').value === 'collé 🦩'")
    a.reload(); a.wait_for_selector('#text .list li')
    check('an unsent text survives a reload', a.input_value('#draft') == 'collé 🦩')
    a.click('#share'); until(a, "document.querySelectorAll('#text .list li').length === 2")
    pc.fill('#draft', '\n'.join(f'line {i}' for i in range(30))); pc.press('#draft', 'Control+Enter')
    until(a, "document.querySelectorAll('#text .list li').length === 3")
    check('only a long text has Show all', [m.is_visible() for m in a.locator('.more').all()] == [True, False, False])
    a.click('.more >> nth=0'); check('Show all unfolds it', a.locator('.words').first.bounding_box()['height'] > 600); a.click('.more >> nth=0')
    a.evaluate('scrollTo(0, 0)'); a.screenshot(path=str(SHOTS / 'text-fr.png')); pc.screenshot(path=str(SHOTS / 'text-pc.png'))

    # -- files --
    svg = (ROOT / 'web/icons/icon-512.png').read_bytes(); blob = os.urandom(2_500_000)
    pc.click('#tab-files')
    pc.set_input_files('#picker', [{'name': 'Photo du pélican.png', 'mimeType': 'image/png', 'buffer': svg}, {'name': 'archive.zip', 'mimeType': 'application/zip', 'buffer': blob}, {'name': 'page.html', 'mimeType': 'text/html', 'buffer': b'<script>alert(1)</script>'}])
    until(pc, "document.querySelectorAll('#received li').length === 3 && !document.querySelector('#sending').children.length")
    a.click('#tab-files'); check('files show up on the phone', a.locator('#received li').count() == 3 and a.inner_text('#tab-files small') == '3')
    with pc.expect_download() as d: pc.locator('#received li', has_text='archive.zip').locator('.link').click()
    check('Save on a computer gives back the exact file', pathlib.Path(d.value.path()).read_bytes() == blob and d.value.suggested_filename == 'archive.zip')
    pc.locator('#received li', has_text='Photo').locator('.open').click()
    until(pc, "document.querySelector('#look-at img')?.naturalWidth === 512")
    pc.wait_for_timeout(200); pc.screenshot(path=str(SHOTS / 'look-pc.png')); pc.click('#look [data-close]')
    pc.locator('#received li', has_text='page.html').locator('.open').click()
    check('a web page can only be saved, not opened', pc.is_hidden('#look-open')); pc.click('#look [data-close]')
    a.locator('#received li', has_text='Photo').locator('.link').click(); until(a, 'window.shares.length === 1')
    check('Save on the iPhone opens the Share sheet with the photo', a.evaluate('window.shares[0]') == [['Photo du pélican.png', len(svg), 'image/png']])
    a.evaluate('window.refuse = 1'); a.locator('#received li', has_text='archive').locator('.link').click()
    until(a, "[...document.querySelectorAll('#received .link')].some((x) => x.textContent.startsWith('Prêt'))")
    a.screenshot(path=str(SHOTS / 'ready.png'))
    a.locator('#received li', has_text='archive').locator('.link').click(); until(a, 'window.shares.length === 2'); check('one more tap when iPhone asks for it', True)
    pc.evaluate("""() => { const d = new DataTransfer(); d.items.add(new File(['abc'], 'image.png', { type: 'image/png' })); window.dispatchEvent(new ClipboardEvent('paste', { clipboardData: d, bubbles: true, cancelable: true })); }""")
    until(a, "document.querySelectorAll('#received li').length === 4"); check('a picture pasted on the computer becomes a file', items()[0]['name'] == 'Pasted picture.png')
    pc.evaluate("""() => { const d = new DataTransfer(); d.items.add(new File(['dropped'], 'dropped.txt')); for (const t of ['dragenter', 'drop']) document.body.dispatchEvent(new DragEvent(t, { dataTransfer: d, bubbles: true, cancelable: true })); }""")
    until(a, "document.querySelectorAll('#received li').length === 5"); check('a dropped file is sent', items()[0]['name'] == 'dropped.txt')
    a.screenshot(path=str(SHOTS / 'files-fr.png'))

    # -- several at once --
    pc.click('#files [data-do=select]'); check('nothing chosen, nothing to do', pc.is_disabled('#delete-chosen'))
    for n in (0, 1, 3): pc.locator('#received li').nth(n).click()
    pc.wait_for_timeout(100); pc.screenshot(path=str(SHOTS / 'choose-pc.png'))
    with pc.expect_download() as d: pc.click('#save-chosen')
    check('Save (3) makes one zip', len(zipfile.ZipFile(d.value.path()).namelist()) == 3 and pc.inner_text('#save-chosen') == 'Save (3)')
    pc.click('#delete-chosen'); check('deleting asks first', pc.is_visible('#sure') and len(items()) == 8, pc.inner_text('#sure')); pc.screenshot(path=str(SHOTS / 'sure-pc.png'))
    pc.click('#sure [data-close]'); check('Keep keeps', len(items()) == 8)
    pc.click('#delete-chosen'); pc.click('#sure-yes'); until(a, "document.querySelectorAll('#received li').length === 2")
    check('deleted everywhere, and choosing is over', len(items()) == 5 and pc.is_hidden('#chosen'))

    # -- settings and the Shortcut --
    a.click('#settings'); a.wait_for_timeout(100); a.screenshot(path=str(SHOTS / 'settings-fr.png'))
    a.click('#copy-code'); until(a, "document.querySelector('#copy-code').textContent === 'Copié'")
    lines = a.evaluate('navigator.clipboard.readText()').splitlines()
    check('the Shortcut is one action per line', len(lines) == 14 and all(plistlib.loads(base64.b64decode(x))['WFWorkflowActionIdentifier'] for x in lines), len(lines))
    n = len(items())
    said = run_shortcut(lines, [{'type': 'Texte', 'text': 'Bonjour à tous https://example.org/a'}])
    check('shared words land in Text', said == ['Le texte est dans Pelican.'] and items()[0]['text'] == 'Bonjour à tous https://example.org/a', said)
    run_shortcut(lines, [{'type': 'Page web Safari', 'text': 'the whole page', 'link': 'https://example.org/article'}])
    check('a page shared from Safari lands as its address', items()[0]['text'] == 'https://example.org/article')
    said = run_shortcut(lines, [{'type': 'Image', 'text': 'IMG_1', 'name': f'IMG_{i}.HEIC', 'data': bytes([i]) * 1000} for i in range(3)])
    check('three photos land in Files', said == ['3 éléments sont dans Pelican.'] and [i['name'] for i in items()[:3]] == ['IMG_2.HEIC', 'IMG_1.HEIC', 'IMG_0.HEIC'] and len(items()) == n + 5, said)

    # -- updates, home screen, offline --
    a.click('#update'); until(a, "document.querySelector('#update-say').textContent.includes('dernière version')"); check('up to date', True)
    a.route('**/version.json', lambda r: r.fulfill(json={'version': 99, 'notes': 'Du neuf.'})); a.click('#update'); until(a, "document.querySelector('#update').textContent === 'Mettre à jour'")
    check('a newer version is offered', '99' in a.inner_text('#update-say') and 'Du neuf.' in a.inner_text('#update-say'))
    with a.expect_navigation(): a.click('#update')
    a.unroute('**/version.json')
    check('the Home Screen button shows in a browser', a.is_visible('#install')); a.click('#install'); a.wait_for_timeout(100); a.screenshot(path=str(SHOTS / 'home-fr.png')); a.click('#home [data-close]')
    alone = phone(before="const real = window.matchMedia; window.matchMedia = (q) => q.includes('standalone') ? { matches: true, addEventListener() {} } : real.call(window, q);")
    check('and is gone from the Home Screen app', alone.is_hidden('#install')); alone.context.close()
    a.evaluate('navigator.serviceWorker.ready.then(() => 1)')
    check('no error on the pages', not errors, errors)
    server.kill(); server.wait(); errors.clear()
    a.wait_for_selector('#offline:visible', timeout=8000); check('says when the server is out of reach', True)
    a.click('#tab-text'); a.fill('#draft', 'écrit dehors'); a.click('#share'); until(a, "document.querySelector('#toast').classList.contains('on')")
    check('an unsent text is not lost', a.input_value('#draft') == 'écrit dehors'); a.screenshot(path=str(SHOTS / 'offline-fr.png'))
    a.reload(); a.wait_for_selector('#offline:visible'); check('opens without the server', a.input_value('#draft') == 'écrit dehors')
    server = start()
    a.wait_for_selector('#offline', state='hidden', timeout=8000); a.wait_for_selector('#text .list li'); check('comes back by itself', True)

    # -- other sizes and dark --
    for name, args in (('small', dict(width=320, height=568)), ('dark', dict(dark=True))):
        g = phone(**args)
        for tab in ('text', 'files'):
            g.click(f'#tab-{tab}'); g.wait_for_timeout(100); g.screenshot(path=str(SHOTS / f'{name}-{tab}.png'))
            check(f'{name}, {tab}: nothing sticks out', g.evaluate('document.documentElement.scrollWidth <= innerWidth'))
        g.click('#settings'); g.wait_for_timeout(100); g.screenshot(path=str(SHOTS / f'{name}-settings.png')); g.context.close()
    b.close()


faulthandler.dump_traceback_later(90, exit=True)
server = start()
try:
    with sync_playwright() as p: main(p)
finally:
    server.kill(); server.wait(); shutil.rmtree(DATA, ignore_errors=True)
print('all good' if not bad else f'{bad} failed'); sys.exit(bool(bad))
