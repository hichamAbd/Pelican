"""Pelican's server: one secure port, one shared list of texts and files for the devices of the home."""
import argparse
import hashlib
import json
import os
import re
import socket
import ssl
import sys
import zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, quote, unquote, urlsplit

from form import CHUNK, Bad, Body, Cut, Form
from store import MAX_TEXT, SHOWN, Full, Store, clean_name, extension

TYPES = {'.html': 'text/html; charset=utf-8', '.js': 'text/javascript; charset=utf-8', '.css': 'text/css; charset=utf-8',
         '.json': 'application/json', '.webmanifest': 'application/manifest+json', '.svg': 'image/svg+xml',
         '.png': 'image/png', '.woff': 'font/woff', '.txt': 'text/plain; charset=utf-8'}
PAGE_RULES = ("default-src 'none'; script-src 'self'; style-src 'self'; font-src 'self'; img-src 'self' blob: data:; media-src 'self'; "
              "connect-src 'self'; manifest-src 'self'; worker-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'")
FILE_RULES = "default-src 'none'; img-src 'self'; media-src 'self'; style-src 'unsafe-inline'; frame-ancestors 'none'"

# What the Shortcut shows on the iPhone.
SAY = {
    'en': {'text': 'The text is in Pelican.', 'file': '{} is in Pelican.', 'some': '{} of {} items are in Pelican.', 'all': '{} items are in Pelican.',
           'nothing': 'Nothing to share was received.', 'full': 'The server is full. Delete some files in Pelican, then try again.',
           'long': 'This text is too long. Share it as a file.', 'failed': 'It did not arrive in full. Try again.'},
    'fr': {'text': 'Le texte est dans Pelican.', 'file': '{} est dans Pelican.', 'some': '{} éléments sur {} sont dans Pelican.', 'all': '{} éléments sont dans Pelican.',
           'nothing': 'Rien à partager n’a été reçu.', 'full': 'Le serveur est plein. Supprimez des fichiers dans Pelican, puis réessayez.',
           'long': 'Ce texte est trop long. Partagez-le comme fichier.', 'failed': 'L’envoi est incomplet. Réessayez.'},
}
TEXTUAL = re.compile(r'(rich |plain )?text|texte', re.I)
FILELIKE = re.compile(r'file|fichier|document', re.I)


def load_page(root):
    """Everything is read once at start-up, so a request can never reach another file."""
    files = {}
    for p in sorted(Path(root).rglob('*')):
        if p.is_file() and p.suffix in TYPES:
            body = p.read_bytes()
            files['/app/' + p.relative_to(root).as_posix()] = (TYPES[p.suffix], body, '"%s"' % hashlib.sha256(body).hexdigest()[:20])
    files['/app/'] = files['/app/index.html']
    return files


class Server(ThreadingHTTPServer):
    daemon_threads = True
    request_queue_size = 64

    def __init__(self, address, tls, hosts, page, store):
        self.tls, self.hosts, self.page, self.store, self.batches = tls, hosts, page, store, {}
        super().__init__(address, Handler)

    behind = False  # True when Tailscale brings the visitors in, and handles https itself

    def finish_request(self, request, client_address):
        # Runs in the visitor's own thread, so a silent visitor blocks nobody.
        request.settimeout(10)
        if not self.tls:
            return super().finish_request(request, client_address)
        first = request.recv(1, socket.MSG_PEEK)
        if first != b'\x16':  # not a secure connection: send the browser to the right address
            if first:
                request.recv(65536)  # left unread, the answer would be lost
                request.sendall(b'HTTP/1.1 301 Moved Permanently\r\nLocation: https://%s/\r\nContent-Length: 0\r\nConnection: close\r\n\r\n' % self.hosts[0].encode())
            return
        with self.tls.wrap_socket(request, server_side=True) as secure:
            super().finish_request(secure, client_address)
            try:
                secure.shutdown(socket.SHUT_WR)
            except OSError:
                pass

    def handle_error(self, request, client_address):
        kind = sys.exc_info()[0]
        if not issubclass(kind, OSError):  # dropped connections and refused certificates are ordinary
            print('error:', kind.__name__, file=sys.stderr, flush=True)


class Handler(BaseHTTPRequestHandler):
    protocol_version = 'HTTP/1.1'
    server_version, sys_version = 'Pelican', ''
    timeout = 40

    def log_message(self, *a):  # names and texts stay out of the server's log
        pass

    # -- answers --
    def head(self, status, kind, size, extra=(), rules=FILE_RULES):
        self.send_response(status)
        self.send_header('Content-Type', kind)
        if size is None:
            self.close_connection = True
            self.send_header('Connection', 'close')
        else:
            self.send_header('Content-Length', str(size))
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.send_header('Referrer-Policy', 'no-referrer')
        self.send_header('Cross-Origin-Resource-Policy', 'same-origin')
        self.send_header('Content-Security-Policy', rules)
        for k, v in extra:
            self.send_header(k, v)
        self.end_headers()

    def send(self, status, body=b'', kind='text/plain; charset=utf-8', extra=(('Cache-Control', 'no-store'),), rules=FILE_RULES):
        self.head(status, kind, len(body), extra, rules)
        if self.command != 'HEAD':
            self.wfile.write(body)

    def answer(self, status, obj):
        self.send(status, json.dumps(obj).encode(), 'application/json')

    def refuse(self, status, why):
        self.close_connection = True  # the rest of the request may not have been read
        self.answer(status, {'error': why})

    # -- who may ask --
    def allowed(self, api):
        """Only Pelican's own page and Shortcut. Another website can neither use this name nor add this header."""
        host = self.headers.get('Host', '')
        if host not in self.server.hosts:
            return False
        if not api:
            return self.headers.get('Sec-Fetch-Site', 'none') in ('none', 'same-origin')
        scheme = 'https' if self.server.tls or self.server.behind else 'http'
        return self.headers.get('X-Pelican') == '1' and self.headers.get('Origin') in (None, f'{scheme}://{host}')

    def do_GET(self):
        url = urlsplit(self.path)
        query = {k: v[0] for k, v in parse_qs(url.query).items()}
        if url.path.startswith('/api/'):
            if not self.allowed(True):
                return self.refuse(403, 'forbidden')
            if url.path != '/api/items':
                return self.refuse(404, 'unknown')
            if 'since' in query:
                self.server.store.wait(query['since'], 25)
            return self.answer(200, self.server.store.everything())
        if self.headers.get('Host', '') not in self.server.hosts:
            return self.refuse(421, 'host')
        if url.path in ('/', '/app'):
            return self.send(302, extra=[('Location', '/app/')])
        if f := self.server.page.get(url.path):
            kind, body, tag = f
            extra = [('ETag', tag), ('Cache-Control', 'no-cache')]
            if self.headers.get('If-None-Match') == tag:
                return self.send(304, b'', kind, extra, PAGE_RULES)
            return self.send(200, body, kind, extra, PAGE_RULES)
        if not self.allowed(False):
            return self.refuse(403, 'forbidden')
        if m := re.fullmatch(r'/files/([0-9a-f]{16})/[^/]*', url.path):
            return self.give(m[1], 'save' in query)
        if m := re.fullmatch(r'/thumbs/([0-9a-f]{16})\.jpg', url.path):
            path = self.server.store.thumbs / f'{m[1]}.jpg'
            if self.server.store.file(m[1]) and path.exists():
                return self.send(200, path.read_bytes(), 'image/jpeg', [('Cache-Control', 'private, max-age=31536000, immutable')])
        if url.path == '/zip':
            return self.give_all(query.get('ids', '').split(',')[:2000])
        self.send(404, b'Not found')

    do_HEAD = do_GET

    def give(self, id_, save):
        found = self.server.store.file(id_)
        if not found:
            return self.send(404, b'Not found')
        path, name, size = found
        kind = SHOWN.get(extension(name))
        how = 'inline' if kind and not save else 'attachment'
        start, end, status = 0, size - 1, 200
        extra = [('Cache-Control', 'private, no-cache'), ('Accept-Ranges', 'bytes'), ('Content-Disposition', f"{how}; filename*=UTF-8''{quote(name, safe='')}")]
        if m := re.fullmatch(r'bytes=(\d{0,15})-(\d{0,15})', self.headers.get('Range', '')):  # videos are asked for in pieces
            if m[1]:
                start, end = int(m[1]), min(int(m[2]) if m[2] else end, end)
            elif m[2]:
                start = max(0, size - int(m[2]))
            if start > end:
                return self.send(416, extra=[('Content-Range', f'bytes */{size}')])
            status = 206
            extra.append(('Content-Range', f'bytes {start}-{end}/{size}'))
        with open(path, 'rb') as f:
            left = end - start + 1
            self.head(status, kind or 'application/octet-stream', left, extra)
            if self.command == 'HEAD':
                return
            f.seek(start)
            while left and (data := f.read(min(CHUNK, left))):
                self.wfile.write(data)
                left -= len(data)
            if left:
                self.close_connection = True

    def give_all(self, ids):
        """Several files as one zip, written as it is sent."""
        files = [f for f in map(self.server.store.file, dict.fromkeys(ids)) if f]
        if not files:
            return self.send(404, b'Not found')
        self.head(200, 'application/zip', None, [('Cache-Control', 'no-store'), ('Content-Disposition', 'attachment; filename="Pelican.zip"')])
        if self.command == 'HEAD':
            return
        used = set()
        with zipfile.ZipFile(self.wfile, 'w', zipfile.ZIP_STORED) as z:
            for path, name, _ in files:
                stem, dot, ext = name.rpartition('.') if '.' in name else (name, '', '')
                free, n = name, 2
                while free.lower() in used:
                    free, n = f'{stem} ({n}){dot}{ext}', n + 1
                used.add(free.lower())
                try:
                    z.write(path, free)
                except FileNotFoundError:   # deleted meanwhile
                    pass

    # -- receiving --
    def do_POST(self):
        path = urlsplit(self.path).path
        if not self.allowed(True):
            return self.refuse(403, 'forbidden')
        todo = {'/api/text': self.take_text, '/api/file': self.take_file, '/api/delete': self.delete, '/send': self.shortcut}.get(path)
        if not todo:
            return self.refuse(404, 'unknown')
        try:
            todo(Body(self.rfile, self.headers))
        except Full:
            self.refuse(507, 'full')
        except (Bad, ValueError, RecursionError):
            self.refuse(400, 'format')

    def take_text(self, body):
        raw = body.whole(4 * MAX_TEXT)
        text = None if raw is None else raw.decode('utf-8').replace('\r\n', '\n').strip('\n')
        if text is None or len(text) > MAX_TEXT:
            return self.refuse(413, 'long')
        if not text.strip():
            return self.refuse(400, 'empty')
        self.answer(200, {'id': self.server.store.add_text(text)})

    def take_file(self, body):
        name = unquote(self.headers.get('X-Pelican-Name', ''))
        self.answer(200, {'id': self.server.store.add_file(name, iter(body.read, b''), body.size)})

    def delete(self, body):
        ids = json.loads(body.whole(1_000_000) or b'null')
        if not isinstance(ids, list) or not all(isinstance(i, str) for i in ids):
            raise Bad
        self.answer(200, {'deleted': self.server.store.delete(ids)})

    def shortcut(self, body):
        """From the iPhone's Share menu: one item at a time, answered with the words to show."""
        say = SAY['fr' if self.headers.get('X-Pelican-Lang') == 'fr' else 'en']
        try:
            status, words = 200, self.take_shared(body, say)
        except Full:
            status, words = 507, say['full']
        except Cut:
            status, words = 400, say['failed']
        if status != 200 or words in (say['nothing'], say['long']):
            self.close_connection = True
        self.send(status, words.encode())

    def take_shared(self, body, say):
        kind, fields, name = self.headers.get('Content-Type', ''), {}, None
        if kind.lower().startswith('multipart/form-data'):
            for part in Form(body, kind):
                if part.filename is None:
                    value = b''.join(part.data)
                    fields[part.name] = value.decode('utf-8', 'replace') if len(value) <= 4 * MAX_TEXT else 'x' * (MAX_TEXT + 1)
                elif part.filename and name is None:
                    # A text whose type this server didn't recognise still belongs with the texts.
                    if extension(part.filename) == 'txt' and fields.get('type') and not FILELIKE.match(fields['type']):
                        value = b''.join(part.data)
                        if len(value) <= MAX_TEXT:
                            fields['text'] = value.decode('utf-8', 'replace')
                            continue
                        part.data = iter([value])
                    self.server.store.add_file(part.filename, part.data, body.size)
                    name = clean_name(part.filename)
        elif kind.lower().startswith('application/x-www-form-urlencoded'):
            raw = body.whole(12 * MAX_TEXT)
            if raw is None:
                return say['long']
            fields = {k: v[0] for k, v in parse_qs(raw.decode('ascii', 'replace'), max_num_fields=20).items()}
        if name is None:
            text = fields.get('text', '')
            if fields.get('link', '').strip() and not TEXTUAL.match(fields.get('type', '')):
                text = fields['link']   # a page shared from Safari: its address, not its content
            text = text.replace('\r\n', '\n').strip('\n')
            if not text.strip():
                return say['nothing']
            if len(text) > MAX_TEXT:
                return say['long']
            self.server.store.add_text(text)
        n = int(fields['n']) if fields.get('n', '').isdigit() else 1
        who, batches = self.client_address[0], self.server.batches
        batches[who] = done = 1 if n == 1 else batches.get(who, 0) + 1
        if n == 1:
            return say['file'].format(name) if name else say['text']
        return say['all'].format(done) if done >= n else say['some'].format(done, n)


def main():
    a = argparse.ArgumentParser()
    a.add_argument('--port', type=int, default=8500)
    a.add_argument('--data', required=True)
    a.add_argument('--page', default=str(Path(__file__).resolve().parent.parent / 'web'))
    a.add_argument('--hosts', default='', help='the names of this server, separated by commas; one given by Tailscale comes with its own port')
    a.add_argument('--behind', default='', help='the https name and port Tailscale gives this app: no certificate, reachable from this machine only')
    a.add_argument('--test', action='store_true', help='no certificate, reachable from this machine only')
    o = a.parse_args()
    tls, hosts = None, [f'localhost:{o.port}', f'127.0.0.1:{o.port}']
    if o.behind:
        hosts = [o.behind]
    elif not o.test:
        keys = Path(os.environ['CREDENTIALS_DIRECTORY'])
        tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        tls.minimum_version = ssl.TLSVersion.TLSv1_2
        tls.load_cert_chain(keys / 'server.crt', keys / 'server.key')
        hosts = [h if ':' in h else f'{h}:{o.port}' for h in o.hosts.split(',') if h]
    server = Server(('127.0.0.1' if o.test or o.behind else '0.0.0.0', o.port), tls, hosts, load_page(o.page), Store(o.data))
    server.behind = bool(o.behind)
    server.serve_forever()


if __name__ == '__main__':
    main()
