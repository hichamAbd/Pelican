"""Reads what a phone or a browser sends, piece by piece, so a large file never sits in memory."""
import re
from urllib.parse import unquote

CHUNK = 256 * 1024


class Bad(Exception):
    """The request makes no sense."""


class Cut(OSError):
    """The connection ended before everything arrived."""


class Body:
    """A request's content, whether its size was announced or it comes in chunks."""

    def __init__(self, rfile, headers):
        self.rfile = rfile
        coding = headers.get('Transfer-Encoding', '').strip().lower()
        sizes = headers.get_all('Content-Length') or []
        if coding not in ('', 'chunked') or len(sizes) > 1 or (coding and sizes):
            raise Bad
        self.chunked = bool(coding)
        self.ended = not self.chunked
        self.size = None if self.chunked else 0
        if sizes:
            if not re.fullmatch(r'[0-9]{1,15}', sizes[0].strip()):
                raise Bad
            self.size = int(sizes[0])
        self.left = self.size or 0

    def read(self, most=CHUNK):
        """Up to `most` bytes; nothing at the end."""
        if not self.left and not self.ended:
            self._next_chunk()
        if not self.left:
            return b''
        data = self.rfile.read1(min(most, self.left))
        if not data:
            raise Cut
        self.left -= len(data)
        if self.chunked and not self.left and self.rfile.read(2) != b'\r\n':
            raise Bad
        return data

    def _next_chunk(self):
        size = self.rfile.readline(200).split(b';')[0].strip()
        if not size:
            raise Cut
        if not re.fullmatch(rb'[0-9A-Fa-f]{1,12}', size):
            raise Bad
        self.left = int(size, 16)
        if not self.left:
            self.ended = True
            for _ in range(20):
                if self.rfile.readline(2000) in (b'\r\n', b'\n', b''):
                    return
            raise Bad

    def whole(self, limit):
        """Everything at once, or None when it is larger than `limit`."""
        if self.size is not None and self.size > limit:
            return None
        out = bytearray()
        while data := self.read():
            out += data
            if len(out) > limit:
                return None
        return bytes(out)


class Part:
    def __init__(self, head, data):
        head = head.decode('utf-8', 'replace')
        self.data = data
        self.name = self._get(head, 'name') or ''
        self.filename = self._get(head, 'filename')

    @staticmethod
    def _get(head, key):
        line = re.search(r'^content-disposition:(.*)$', head, re.I | re.M)
        line = line[1] if line else ''
        if m := re.search(rf";\s*{key}\*\s*=\s*utf-8'[^']*'([^;\s]+)", line, re.I):
            return unquote(m[1])
        if m := re.search(rf';\s*{key}\s*=\s*"((?:\\.|[^"\\])*)"', line, re.I):
            return re.sub(r'\\(["\\])', r'\1', m[1]).replace('%22', '"')
        m = re.search(rf';\s*{key}\s*=\s*([^;\s"]+)', line, re.I)
        return m[1] if m else None


class Form:
    """A web form with files: gives its parts one after the other."""

    def __init__(self, body, kind):
        m = re.search(r'boundary=(?:"([^"]{1,200})"|([^;\s]{1,200}))', kind, re.I)
        if not m:
            raise Bad
        self.body, self.buf = body, b'\r\n'
        self.mark = b'\r\n--' + (m[1] or m[2]).encode('latin-1', 'replace')

    def _fill(self):
        more = self.body.read()
        if not more:
            raise Cut
        self.buf += more

    def _data(self):
        """The bytes up to the next boundary."""
        keep = len(self.mark) - 1
        while (at := self.buf.find(self.mark)) < 0:
            if len(self.buf) > keep:
                out, self.buf = self.buf[:-keep], self.buf[-keep:]
                yield out
            self._fill()
        out, self.buf = self.buf[:at], self.buf[at + len(self.mark):]
        if out:
            yield out

    def __iter__(self):
        for _ in self._data():
            pass
        while True:
            while len(self.buf) < 2:
                self._fill()
            if self.buf[:2] == b'--':
                while self.body.read():
                    pass
                return
            while b'\r\n\r\n' not in self.buf:
                if len(self.buf) > 2 * CHUNK:
                    raise Bad
                self._fill()
            head, self.buf = self.buf.split(b'\r\n\r\n', 1)
            data = self._data()
            yield Part(head, data)
            for _ in data:  # whatever the caller left unread
                pass
