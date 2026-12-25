"""Keeps the shared texts and files: one list for every device, until someone deletes them."""
import json
import os
import re
import secrets
import shutil
import sqlite3
import subprocess
import sys
import threading
import time
import unicodedata
from pathlib import Path
from queue import Queue

RESERVE = 5 * 1024 ** 3        # space always left on the server's disk
MAX_TEXT = 1_000_000           # characters

# What a browser may show in the page. Anything else can only be saved: a web page or a drawing with a script
# inside would otherwise run as if it were Pelican.
SHOWN = {
    'jpg': 'image/jpeg', 'jpeg': 'image/jpeg', 'png': 'image/png', 'gif': 'image/gif', 'webp': 'image/webp', 'avif': 'image/avif',
    'heic': 'image/heic', 'heif': 'image/heif', 'mp4': 'video/mp4', 'm4v': 'video/mp4', 'mov': 'video/quicktime', 'webm': 'video/webm',
    'mp3': 'audio/mpeg', 'm4a': 'audio/mp4', 'aac': 'audio/aac', 'wav': 'audio/wav', 'ogg': 'audio/ogg', 'flac': 'audio/flac',
    'pdf': 'application/pdf', 'txt': 'text/plain; charset=utf-8',
}
RESERVED = {'con', 'prn', 'aux', 'nul'} | {f'{a}{n}' for a in ('com', 'lpt') for n in range(10)}


class Full(Exception):
    """Not enough room left on the server."""


def clean_name(name, untitled='File'):
    """A name from the network becomes a plain file name, safe on Windows too."""
    name = unicodedata.normalize('NFC', name.replace('\\', '/').rsplit('/', 1)[-1])
    # Direction-changing characters can make "gpj.exe" read as "exe.jpg".
    name = re.sub('[\u200e\u200f\u202a-\u202e\u2066-\u2069]', '', name)
    name = ''.join('_' if c in '<>:"|?*' or unicodedata.category(c) in ('Cc', 'Cs') else c for c in name).strip().rstrip('. ')
    stem, dot, ext = name.rpartition('.')
    if not dot or not stem or len(ext) > 20:
        stem, ext = name, ''
    stem = stem.rstrip('. ')[:120] or untitled
    if stem.split('.')[0].rstrip().lower() in RESERVED:
        stem = '_' + stem
    return f'{stem}.{ext}' if ext else stem


def extension(name):
    return name.rpartition('.')[2].lower() if '.' in name else ''


class Store:
    def __init__(self, folder, reserve=RESERVE):
        self.folder, self.reserve = Path(folder), reserve
        self.files, self.thumbs = self.folder / 'files', self.folder / 'thumbs'
        for d in (self.files, self.thumbs):
            d.mkdir(parents=True, exist_ok=True)
        self.lock, self.news = threading.Lock(), threading.Condition()
        self.boot, self.count = secrets.token_hex(4), 0
        self.db = sqlite3.connect(self.folder / 'pelican.db', check_same_thread=False, isolation_level=None)
        self.db.execute('PRAGMA synchronous=FULL')     # the server has no battery
        self.db.execute('PRAGMA secure_delete=ON')     # a deleted text is really erased
        self.db.execute('''CREATE TABLE IF NOT EXISTS items (
            seq INTEGER PRIMARY KEY AUTOINCREMENT, id TEXT UNIQUE NOT NULL, kind TEXT NOT NULL, at REAL NOT NULL,
            text TEXT, name TEXT, size INTEGER, thumb INTEGER NOT NULL DEFAULT 0)''')
        self._tidy()
        self.todo = Queue()
        for row in self._ask("SELECT id, name FROM items WHERE kind = 'file' AND thumb = 0"):
            self.todo.put(row)
        threading.Thread(target=self._draw, daemon=True).start()

    def _ask(self, sql, args=()):
        with self.lock:
            return self.db.execute(sql, args).fetchall()

    def _tidy(self):
        """After a power cut: drop files that never finished, and lines whose file is gone."""
        known = {r[0] for r in self._ask("SELECT id FROM items WHERE kind = 'file'")}
        found = {p.name for p in self.files.iterdir()}
        for p in self.files.iterdir():
            if p.name not in known:
                p.unlink(missing_ok=True)
        for p in self.thumbs.iterdir():
            if p.stem not in known:
                p.unlink(missing_ok=True)
        for lost in known - found:
            self._ask('DELETE FROM items WHERE id = ?', (lost,))

    # -- what changed --
    def _changed(self):
        with self.news:
            self.count += 1
            self.news.notify_all()

    @property
    def version(self):
        return f'{self.boot}-{self.count}'

    def wait(self, version, seconds):
        """Returns as soon as something is added or deleted."""
        with self.news:
            self.news.wait_for(lambda: self.version != version, seconds)

    def everything(self):
        version = self.version   # read first: a change made meanwhile is simply sent again
        items = []
        for id_, kind, at, text, name, size, thumb in self._ask('SELECT id, kind, at, text, name, size, thumb FROM items ORDER BY seq DESC'):
            one = {'id': id_, 'kind': kind, 'at': at}
            if kind == 'text':
                one['text'] = text
            else:
                shown = SHOWN.get(extension(name), '')
                one.update(name=name, size=size, thumb=thumb == 1, show=shown.split('/')[0] if shown else '')
            items.append(one)
        return {'version': version, 'items': items, 'used': sum(i.get('size', 0) for i in items), 'free': max(0, self.room())}

    def room(self):
        return shutil.disk_usage(self.folder).free - self.reserve

    # -- adding --
    def _add(self, **v):
        cols = ', '.join(v)
        self._ask(f'INSERT INTO items ({cols}) VALUES ({", ".join("?" * len(v))})', tuple(v.values()))
        self._changed()

    def add_text(self, text):
        id_ = secrets.token_hex(8)
        self._add(id=id_, kind='text', at=time.time(), text=text)
        return id_

    def add_file(self, name, pieces, expected=None):
        """Writes the pieces to the disk as they arrive. Nothing stays behind if they stop."""
        if (expected or 0) > self.room():
            raise Full
        name, id_, size, seen = clean_name(name), secrets.token_hex(8), 0, 0
        part, path = self.files / f'{id_}.part', self.files / id_
        try:
            with open(part, 'xb') as f:
                for data in pieces:
                    f.write(data)
                    size += len(data)
                    if size - seen > 32 * 1024 ** 2:
                        seen = size
                        if self.room() < 0:
                            raise Full
                f.flush()
                os.fsync(f.fileno())
            os.replace(part, path)
            self._add(id=id_, kind='file', at=time.time(), name=name, size=size)
        except BaseException:
            part.unlink(missing_ok=True)
            path.unlink(missing_ok=True)
            raise
        self.todo.put((id_, name))
        return id_

    # -- reading and deleting --
    def file(self, id_):
        rows = self._ask("SELECT name, size FROM items WHERE id = ? AND kind = 'file'", (id_,))
        return (self.files / id_, *rows[0]) if rows else None

    def delete(self, ids):
        gone = 0
        for id_ in ids:
            row = self._ask('DELETE FROM items WHERE id = ? RETURNING kind', (id_,))
            gone += len(row)
            if row and row[0][0] == 'file':
                for p in (self.files / id_, self.thumbs / f'{id_}.jpg'):
                    try:
                        p.unlink(missing_ok=True)
                    except OSError:   # still being read; removed at the next start
                        pass
        if gone:
            self._changed()
        return gone

    # -- small pictures --
    def _draw(self):
        while True:
            id_, name = self.todo.get()
            try:
                self._ask('UPDATE items SET thumb = 2 WHERE id = ?', (id_,))   # first, so a photo that breaks this is tried only once
                ok = SHOWN.get(extension(name), '').startswith(('image/', 'video/')) and self._picture(id_, SHOWN[extension(name)].startswith('video/'))
                if ok:
                    self._ask('UPDATE items SET thumb = 1 WHERE id = ?', (id_,))
                    self._changed()
            except Exception as e:
                print('picture:', type(e).__name__, file=sys.stderr, flush=True)

    def _picture(self, id_, video):
        source, out = self.files / id_, self.thumbs / f'{id_}.jpg'
        fit = "scale=w='min(360,iw)':h='min(360,ih)':force_original_aspect_ratio=decrease,format=yuvj420p"
        tries = [['-i', f'file:{source}', '-vf', fit]]
        if video:
            tries.insert(0, ['-ss', '1', *tries[0]])
        elif (tiles := heic_layout(source)) is None:
            tries = []
        elif tiles:
            tries = [['-threads', '1', '-filter_complex_threads', '1', '-noautorotate', '-i', f'file:{source}', '-filter_complex', f'{tiles}{fit}[out]', '-map', '[out]']]
        for one in tries:
            run('ffmpeg', '-v', 'error', '-nostdin', '-threads', '2', *SAFE, *one,
                '-frames:v', '1', '-map_metadata', '-1', '-q:v', '4', '-f', 'mjpeg', '-y', f'file:{out}')
            if out.exists() and out.stat().st_size and self.file(id_):
                return True
            out.unlink(missing_ok=True)
        return False


# Only real picture and video formats: a playlist could point to other files.
SAFE = ['-protocol_whitelist', 'file', '-format_whitelist', 'mov,matroska,webm,jpeg_pipe,png_pipe,webp_pipe,gif']


def run(*cmd):
    """The command's answer, or nothing when it fails. It gives way to everything else on the server,
    and it is the one stopped when memory runs out, never Pelican."""
    try:
        return subprocess.run(['choom', '-n', '1000', '--', 'nice', '-n', '10', *cmd] if os.name == 'posix' else cmd, timeout=60, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL).stdout
    except (OSError, subprocess.TimeoutExpired):
        return b''


def heic_layout(path):
    """iPhone photos (HEIC) are a grid of tiles, and ffmpeg 7 alone shows just one of them.
    Gives the filters that shrink the tiles, put them side by side and turn the photo upright; empty for other formats, None when there are too many tiles."""
    try:
        with open(path, 'rb') as f:
            top = f.read(256 * 1024)
    except FileNotFoundError:   # deleted meanwhile
        return ''
    if top[4:8] != b'ftyp' or not re.search(rb'heic|heix|mif1|msf1', top[8:64]):
        return ''
    turn = re.search(rb'\x00\x00\x00\x09irot([\x00-\x03])', top)
    turn = ('', 'transpose=2,', 'hflip,vflip,', 'transpose=1,')[turn[1][0] if turn else 0]
    try:
        groups = json.loads(run('ffprobe', '-v', 'error', *SAFE, '-show_stream_groups', '-of', 'json', f'file:{path}') or b'{}').get('stream_groups', [])
        grid = next((g for g in groups if g.get('type') == 'Tile Grid' and g['disposition']['default']), None)
        if not grid:
            return f'[0:v:0]{turn}'
        c = grid['components'][0]
        tiles = [(int(grid['streams'][t['stream_index']]['index']), int(t['tile_horizontal_offset']), int(t['tile_vertical_offset'])) for t in c['subcomponents']]
        width, height = int(c['width']), int(c['height'])
        k = next((k for k in (8, 4, 2) if min(width, height) >= 360 * k and all(x % (2 * k) == y % (2 * k) == 0 for _, x, y in tiles)), 1)
    except (KeyError, IndexError, TypeError, ValueError):
        return ''
    if not 1 <= len(tiles) <= 600:
        return None
    small = ''.join(f'[0:{s}]scale=iw/{k}:ih/{k}[t{n}];' for n, (s, _, _) in enumerate(tiles))
    joined = '[t0]' if len(tiles) == 1 else ''.join(f'[t{n}]' for n in range(len(tiles))) + f'xstack=inputs={len(tiles)}:layout=' + '|'.join(f'{x // k}_{y // k}' for _, x, y in tiles) + ','
    return f"{small}{joined}crop={width // k}:{height // k}:{int(c['horizontal_offset']) // k}:{int(c['vertical_offset']) // k},{turn}"
