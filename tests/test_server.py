"""Attacks the real server program on this machine only: python tests/test_server.py. Needs nothing but Python (and ffmpeg for the pictures)."""
import base64, faulthandler, http.client, io, json, os, pathlib, shutil, socket, subprocess, sys, tempfile, threading, time, unittest, zipfile
from urllib.parse import quote

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'server'))
from store import clean_name  # noqa: E402

DATA = pathlib.Path(tempfile.mkdtemp(prefix='pelican-test-'))
with socket.socket() as s:
    s.bind(('127.0.0.1', 0)); PORT = s.getsockname()[1]
LOG = open(DATA / 'log.txt', 'w+b')
OK = {'X-Pelican': '1'}
JPEG = base64.b64decode('/9j/4AAQSkZJRgABAQEASABIAAD/2wBDAAMCAgMCAgMDAwMEAwMEBQgFBQQEBQoHBwYIDAoMDAsKCwsNDhIQDQ4RDgsLEBYQERMUFRUVDA8XGBYUGBIUFRT/wAALCAAIAAgBAREA/8QAFAABAAAAAAAAAAAAAAAAAAAACf/EABQQAQAAAAAAAAAAAAAAAAAAAAD/2gAIAQEAAD8AVN//2Q==')


def start():
    p = subprocess.Popen([sys.executable, '-B', str(ROOT / 'server/app.py'), '--test', '--port', str(PORT), '--data', str(DATA / 'store')], stdout=LOG, stderr=LOG)
    for _ in range(100):
        try:
            socket.create_connection(('127.0.0.1', PORT), 1).close(); return p
        except OSError:
            time.sleep(0.05)
    raise SystemExit('the server did not start')


def ask(method, path, body=None, headers=OK, chunked=False):
    c = http.client.HTTPConnection('127.0.0.1', PORT, timeout=20)
    c.request(method, path, body, headers, encode_chunked=chunked)
    r = c.getresponse(); data = r.read(); c.close()
    return r.status, dict(r.getheaders()), data


def items():
    return json.loads(ask('GET', '/api/items')[2])['items']


def put(name, data):
    return json.loads(ask('POST', '/api/file', data, {**OK, 'X-Pelican-Name': quote(name)})[2])['id']


def form(*fields, mark='XyZ'):
    out = b''
    for name, value, *file in fields:
        extra = f'; filename="{file[0]}"\r\nContent-Type: application/octet-stream' if file else ''
        out += f'--{mark}\r\nContent-Disposition: form-data; name="{name}"{extra}\r\n\r\n'.encode() + (value if isinstance(value, bytes) else value.encode()) + b'\r\n'
    return out + f'--{mark}--\r\n'.encode(), {**OK, 'Content-Type': f'multipart/form-data; boundary={mark}'}


class Tests(unittest.TestCase):
    def setUp(self):
        ask('POST', '/api/delete', json.dumps([i['id'] for i in items()]))

    def test_text(self):
        for t in ('Bonjour été 🦩\n\n  indented', '<script>alert(1)</script>', 'x' * 300_000):
            self.assertEqual(ask('POST', '/api/text', t.encode())[0], 200)
            self.assertEqual(items()[0]['text'], t)
        self.assertEqual([len(items()), items()[0]['kind']], [3, 'text'])
        self.assertEqual(ask('POST', '/api/text', b' \n ')[0], 400)
        self.assertEqual(ask('POST', '/api/text', b'\xff\xfe')[0], 400)
        self.assertEqual(ask('POST', '/api/text', b'x' * 1_000_001)[0], 413)
        self.assertEqual(len(items()), 3)

    def test_file_comes_back_identical(self):
        data = os.urandom(3_000_001)
        id_ = put('Été "à la mer".bin', data)
        i = items()[0]
        self.assertEqual((i['id'], i['name'], i['size'], i['show']), (id_, 'Été _à la mer_.bin', len(data), ''))
        status, head, back = ask('GET', f'/files/{id_}/x', headers={})
        self.assertEqual((status, back == data), (200, True))
        self.assertTrue(head['Content-Disposition'].startswith('attachment'))

    def test_pieces_of_a_video(self):
        id_ = put('a.mp4', bytes(range(100)))
        for ask_for, want in (('bytes=0-1', bytes([0, 1])), ('bytes=90-', bytes(range(90, 100))), ('bytes=-3', bytes([97, 98, 99])), ('bytes=50-500', bytes(range(50, 100)))):
            status, head, back = ask('GET', f'/files/{id_}/a.mp4', headers={'Range': ask_for})
            self.assertEqual((status, back), (206, want))
        self.assertEqual(ask('GET', f'/files/{id_}/a.mp4', headers={'Range': 'bytes=100-'})[0], 416)
        self.assertEqual(ask('GET', f'/files/{id_}/a.mp4', headers={'Range': 'nonsense'})[0], 200)

    def test_active_files_never_open_in_the_page(self):
        for name in ('a.html', 'a.svg', 'a.xhtml', 'a.js', 'a', 'a.jpg.htm'):
            head = ask('GET', f'/files/{put(name, b"<script>")}/a.jpg', headers={})[1]
            self.assertTrue(head['Content-Disposition'].startswith('attachment'), name)
            self.assertEqual((head['Content-Type'], head['X-Content-Type-Options']), ('application/octet-stream', 'nosniff'))
        head = ask('GET', f'/files/{put("a.jpg", JPEG)}/a.jpg', headers={})[1]
        self.assertTrue(head['Content-Disposition'].startswith('inline'))
        self.assertIn("default-src 'none'", head['Content-Security-Policy'])

    def test_names(self):
        for bad, good in (('../../etc/passwd', 'passwd'), ('..\\..\\a.exe', 'a.exe'), ('CON.txt', '_CON.txt'), ('  .  ', 'File'), ('a\u202egpj.exe', 'agpj.exe'), ('a\r\nX: 1.txt', 'a__X_ 1.txt'),
                          ('.bashrc', '.bashrc'), ('x' * 400 + '.jpeg', 'x' * 120 + '.jpeg'), ('e\u0301.txt', '\u00e9.txt'), ('a:b?.txt', 'a_b_.txt'), ('nul', '_nul')):
            self.assertEqual(clean_name(bad), good)

    def test_other_websites_are_refused(self):
        id_ = put('a.jpg', JPEG)
        for head in ({}, {'X-Pelican': '2'}, {**OK, 'Origin': 'https://evil.example'}, {**OK, 'Origin': 'null'}, {**OK, 'Host': 'evil.example'}):
            self.assertEqual(ask('GET', '/api/items', headers=head)[0], 403, head)
            for path in ('/api/text', '/api/file', '/api/delete', '/send'):
                self.assertEqual(ask('POST', path, b'["%s"]' % id_.encode(), head)[0], 403, (path, head))
        for head in ({'Host': 'evil.example'}, {'Sec-Fetch-Site': 'cross-site'}, {'Sec-Fetch-Site': 'same-site'}):
            for path in (f'/files/{id_}/a.jpg', f'/thumbs/{id_}.jpg', f'/zip?ids={id_}'):
                self.assertIn(ask('GET', path, headers=head)[0], (403, 421), (path, head))
        self.assertEqual(ask('GET', '/app/', headers={'Host': 'evil.example'})[0], 421)
        self.assertEqual(len(items()), 1)

    def test_nothing_else_can_be_read(self):
        for path in ('/app/../server/app.py', '/app/%2e%2e/server/app.py', '/files/../pelican.db', '/files/0123456789abcdef/x', '/files/' + '0' * 15 + '/x', '/thumbs/../../pelican.db', '/app/js', '/zip?ids=../pelican.db', '/zip', '/pelican.db'):
            c = http.client.HTTPConnection('127.0.0.1', PORT, timeout=5)
            c.putrequest('GET', path, skip_host=True); c.putheader('Host', f'127.0.0.1:{PORT}'); c.endheaders()
            self.assertEqual(c.getresponse().status, 404, path); c.close()
        self.assertEqual(ask('PUT', '/api/text', b'x')[0], 501)

    def test_shortcut(self):
        say = lambda *f, **h: ask('POST', '/send', form(*f)[0], {**form(*f)[1], **h})
        self.assertEqual(say(('n', '1'), ('type', 'Texte'), ('text', 'Salut à tous\r\nsuite'), ('link', ''), **{'X-Pelican-Lang': 'fr'})[2].decode(), 'Le texte est dans Pelican.')
        self.assertEqual(items()[0]['text'], 'Salut à tous\nsuite')
        say(('n', '1'), ('type', 'URL'), ('text', 'https://a.example/1'), ('link', 'https://a.example/1'))
        say(('n', '1'), ('type', 'Page web Safari'), ('text', 'All the words of the page'), ('link', 'https://a.example/2'))
        say(('n', '1'), ('type', 'Text'), ('text', 'See https://a.example/3 please'), ('link', 'https://a.example/3'))
        self.assertEqual([i['text'] for i in items()[:3]], ['See https://a.example/3 please', 'https://a.example/2', 'https://a.example/1'])
        # iPhones write accents as they are; the file holds what looks like a boundary
        data = b'\r\n--Xy\r\n--XyZ' [:-1] + os.urandom(700_000) + b'\r\n'
        self.assertEqual(say(('n', '1'), ('type', 'Image'), ('file', data, 'Été.HEIC'))[2].decode(), 'Été.HEIC is in Pelican.')
        self.assertEqual(ask('GET', f'/files/{items()[0]["id"]}/x', headers={})[2], data)
        self.assertEqual(say(('n', '2'), ('type', 'Image'), ('file', b'', 'b.jpg'))[2], b'2 items are in Pelican.')
        self.assertEqual(say(('n', '4'), ('type', 'Image'), ('file', b'z', 'c.jpg'))[2], b'3 of 4 items are in Pelican.')
        # a text whose type has an unexpected name, and a real text file
        say(('n', '1'), ('type', 'Mots'), ('file', 'été', 'Mots.txt'))
        self.assertEqual(items()[0].get('text'), 'été')
        say(('n', '1'), ('type', 'Fichier'), ('file', 'x', 'notes.txt'))
        self.assertEqual(items()[0].get('name'), 'notes.txt')
        n = len(items())
        self.assertEqual(say(('n', '1'), ('type', 'Texte'), ('text', ' '))[2], b'Nothing to share was received.')
        self.assertEqual(ask('POST', '/send', b'n=1&type=Texte&text=%C3%A9t%C3%A9+%26+co', {**OK, 'Content-Type': 'application/x-www-form-urlencoded'})[2], b'The text is in Pelican.')
        self.assertEqual((items()[0]['text'], len(items())), ('été & co', n + 1))

    def test_sent_in_chunks(self):
        body, head = form(('n', '1'), ('type', 'Image'), ('file', b'0123456789' * 50_000, 'a.bin'))
        for size in (1, 7, 65_537):
            few = body if size > 1 else form(('n', '1'), ('type', 'x'), ('file', b'0123456789', 'a.bin'))[0]
            self.assertEqual(ask('POST', '/send', (few[i:i + size] for i in range(0, len(few), size)), {**head, 'Transfer-Encoding': 'chunked'}, True)[0], 200)
            self.assertEqual(items()[0]['size'], 500_000 if size > 1 else 10)

    def raw(self, data, wait=True):
        with socket.create_connection(('127.0.0.1', PORT), 5) as s:
            s.sendall(data)
            if not wait:
                return b''
            s.shutdown(socket.SHUT_WR)
            out = b''
            try:
                while more := s.recv(65536):
                    out += more
            except OSError:
                pass
            return out

    def test_broken_requests_leave_nothing(self):
        top = f'POST /api/file HTTP/1.1\r\nHost: 127.0.0.1:{PORT}\r\nX-Pelican: 1\r\nX-Pelican-Name: a.bin\r\n'.encode()
        self.raw(top + b'Content-Length: 1000\r\n\r\nshort')
        self.raw(top + b'Transfer-Encoding: chunked\r\n\r\n5\r\nhello\r\n')
        for bad in (b'Content-Length: 5\r\nTransfer-Encoding: chunked\r\n\r\n0\r\n\r\n', b'Content-Length: 5\r\nContent-Length: 6\r\n\r\nhello', b'Content-Length: -5\r\n\r\n', b'Transfer-Encoding: gzip\r\n\r\n', b'Transfer-Encoding: chunked\r\n\r\nzz\r\n'):
            self.assertIn(b' 400 ', self.raw(top + bad).split(b'\r\n')[0], bad)
        body, head = form(('n', '1'), ('type', 'Image'), ('file', b'x' * 9000, 'a.bin'))
        self.assertIn('Try again', ask('POST', '/send', body[:-30], head)[2].decode())
        self.assertEqual(ask('POST', '/send', b'x', {**OK, 'Content-Type': 'multipart/form-data'})[0], 400)
        self.assertEqual(ask('POST', '/api/delete', b'{"a":1}')[0], 400)
        self.assertEqual(ask('POST', '/api/delete', b'[1]')[0], 400)
        time.sleep(0.3)
        self.assertEqual((items(), list((DATA / 'store/files').iterdir())), ([], []))

    def test_too_large_for_the_disk(self):
        head = {**OK, 'X-Pelican-Name': 'a', 'Content-Length': str(10 ** 14)}
        c = http.client.HTTPConnection('127.0.0.1', PORT, timeout=5); c.putrequest('POST', '/api/file')
        for k, v in head.items(): c.putheader(k, v)
        c.endheaders(); self.assertEqual(c.getresponse().status, 507); c.close()

    def test_delete(self):
        ids = [put('a.txt', b'1'), put('b.txt', b'2')]; ask('POST', '/api/text', b'secret-word-42')
        self.assertEqual(json.loads(ask('POST', '/api/delete', json.dumps(ids + ['nope']))[2]), {'deleted': 2})
        self.assertEqual((len(items()), list((DATA / 'store/files').iterdir())), (1, []))
        self.assertEqual(ask('GET', f'/files/{ids[0]}/a', headers={})[0], 404)
        self.assertIn(b'secret-word-42', (DATA / 'store/pelican.db').read_bytes())
        ask('POST', '/api/delete', json.dumps([items()[0]['id']]))
        self.assertNotIn(b'secret-word-42', (DATA / 'store/pelican.db').read_bytes())

    def test_zip(self):
        ids = [put('a.txt', b'1' * 5000), put('A.txt', b'2'), put('été.txt', b'3')]
        z = zipfile.ZipFile(io.BytesIO(ask('GET', f'/zip?ids={",".join(ids)},nope', headers={})[2]))
        self.assertIsNone(z.testzip())
        self.assertEqual({n: z.read(n) for n in z.namelist()}, {'a.txt': b'1' * 5000, 'A (2).txt': b'2', 'été.txt': b'3'})

    def test_news_arrive_at_once(self):
        v = json.loads(ask('GET', '/api/items')[2])['version']
        got = []
        t = threading.Thread(target=lambda: got.append((time.time(), json.loads(ask('GET', f'/api/items?since={v}')[2])))); t.start()
        time.sleep(0.5); self.assertEqual(got, [])
        at = time.time(); ask('POST', '/api/text', b'news'); t.join(5)
        self.assertLess(got[0][0] - at, 1); self.assertEqual(got[0][1]['items'][0]['text'], 'news')
        self.assertLess(json.loads(ask('GET', '/api/items?since=old-1')[2])['version'].count('?'), 1)

    def test_many_at_once(self):
        done = []
        def one(n): done.append(put(f'{n}.bin', bytes([n]) * 400_000))
        ts = [threading.Thread(target=one, args=(n,)) for n in range(20)]
        [t.start() for t in ts]; [t.join() for t in ts]
        self.assertEqual((len(set(done)), {i['size'] for i in items()}), (20, {400_000}))

    @unittest.skipUnless(shutil.which('ffmpeg'), 'no ffmpeg here')
    def test_small_pictures(self):
        good, bad = put('a.jpg', JPEG), put('b.jpg', b'#EXTM3U\n#EXT-X-TARGETDURATION:1\n#EXTINF:1,\nfile:///etc/passwd\n#EXT-X-ENDLIST\n')
        for _ in range(100):
            if any(i.get('thumb') for i in items()): break
            time.sleep(0.1)
        time.sleep(1.5)
        self.assertEqual({i['id']: i['thumb'] for i in items()}, {good: True, bad: False})
        status, head, data = ask('GET', f'/thumbs/{good}.jpg', headers={})
        self.assertEqual((status, head['Content-Type'], data[:2]), (200, 'image/jpeg', b'\xff\xd8'))

    def test_z_restart_and_power_cut(self):
        global server
        kept = put('keep.bin', b'k' * 1000); lost = put('lost.bin', b'l'); ask('POST', '/api/text', b'kept too')
        server.kill(); server.wait()
        store = DATA / 'store/files'
        (store / 'aaaaaaaaaaaaaaaa.part').write_bytes(b'half'); (store / 'bbbbbbbbbbbbbbbb').write_bytes(b'orphan'); (store / lost).unlink()
        server = start()
        self.assertEqual([i.get('name', i.get('text')) for i in items()], ['kept too', 'keep.bin'])
        self.assertEqual([p.name for p in store.iterdir()], [kept])

    def test_zz_the_log_says_nothing(self):
        LOG.flush(); LOG.seek(0)
        self.assertEqual(LOG.read(), b'')


if __name__ == '__main__':
    faulthandler.dump_traceback_later(60, exit=True)   # a test that hangs stops here and shows where
    server = start()
    try:
        ok = unittest.main(exit=False, verbosity=1).result.wasSuccessful()
    finally:
        server.kill(); server.wait(); LOG.close(); shutil.rmtree(DATA, ignore_errors=True)
    sys.exit(not ok)
