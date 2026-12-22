"""Runs the test build of Pelican on this PC only and attacks its door. Usage: python tests/test_receiver.py"""
import concurrent.futures as cf, datetime, http.client, json, os, pathlib, shutil, socket, ssl, subprocess, sys, tempfile, threading, time

ROOT = pathlib.Path(__file__).resolve().parent.parent
EXE = pathlib.Path(os.environ.get("PELICAN_EXE", ROOT / "windows/bin/Debug/net10.0-windows/Pelican.exe"))
PORT = int(os.environ.get("PELICAN_PORT", 48621))
home = pathlib.Path(tempfile.mkdtemp(prefix="pelican-test-"))
folder = home / "in"
(home / "pelican.json").write_text(json.dumps({"Folder": str(folder), "Phones": [], "Received": []}))
proc = subprocess.Popen([str(EXE)], env={"DOTNET_ROOT": str(pathlib.Path.home() / "dotnet-sdk-10"), **os.environ, "PELICAN_DEV": str(home), "PELICAN_PORT": str(PORT)})
results = []
import warnings; warnings.simplefilter("ignore", DeprecationWarning)

def dev(): return json.loads((home / "dev.json").read_text())
def wait(test, what, t=20):
    end = time.time() + t
    while time.time() < end:
        try:
            if v := test(): return v
        except (OSError, ValueError, KeyError): pass
        time.sleep(.05)
    raise SystemExit("timed out waiting for " + what)
def check(name, ok, note=""): results.append(ok); print(("ok    " if ok else "FAIL  ") + name + (f"  [{note}]" if note else ""), flush=True)

def context(root=None):
    c = ssl.create_default_context(ssl.Purpose.SERVER_AUTH, cadata=root or info["root"])
    c.minimum_version = ssl.TLSVersion.TLSv1_2
    return c
def call(method, path, headers=None, body=None, ctx=None, host=None, port=PORT):
    ctx = ctx or trusted
    raw = socket.create_connection(("127.0.0.1", port), 20)
    c = http.client.HTTPSConnection(host or name, port, timeout=40)
    c.sock = ctx.wrap_socket(raw, server_hostname=host or name)
    c.request(method, path, body, headers or {})
    r = c.getresponse(); data = r.read().decode(); c.close()
    return r.status, data, r.headers
def form(filename, data, extra=""):
    b = "----pelican"
    head = f'--{b}\r\nContent-Disposition: form-data; name="file"; filename="{filename}"{extra}\r\nContent-Type: application/octet-stream\r\n\r\n'.encode()
    return {"Content-Type": f"multipart/form-data; boundary={b}"}, head + data + f"\r\n--{b}--\r\n".encode()
def send(filename, data, key=None, extra=""):
    h, b = form(filename, data, extra)
    return call("POST", "/send", {**h, "X-Pelican-Key": key or KEY}, b)
def refused(f):
    try: f(); return False, "accepted"
    except ssl.SSLError as e: return True, getattr(e, "verify_message", None) or e.reason
    except OSError as e: return True, type(e).__name__

try:
    info = wait(lambda: dev() if dev()["code"] else None, "Pelican to start")
    name = info["host"] + ".local"; trusted = context()

    print("-- identity")
    s, t, h = call("GET", "/hello")
    check("phone that trusts this PC connects", (s, t) == (200, "PELICAN"))
    check("only the setup page may read the greeting", h["Access-Control-Allow-Origin"] == "https://hichamabd.github.io")
    check("a phone without the certificate refuses", *refused(lambda: call("GET", "/hello", ctx=ssl.create_default_context())))
    check("the certificate is useless for another name", *refused(lambda: call("GET", "/hello", host="bank.example")))
    def old():
        c = context(); c.minimum_version = ssl.TLSVersion.MINIMUM_SUPPORTED; c.maximum_version = ssl.TLSVersion.TLSv1_1; c.set_ciphers("ALL:@SECLEVEL=0"); call("GET", "/hello", ctx=c)
    check("outdated encryption is refused", *refused(old))
    cert = ssl._ssl._test_decode_cert
    leaf = home / "leaf.pem"; leaf.write_text(info["leaf"]); d = cert(str(leaf))
    days = (ssl.cert_time_to_seconds(d["notAfter"]) - ssl.cert_time_to_seconds(d["notBefore"])) / 86400
    check("certificate lasts at most 825 days, as Apple requires", days <= 825, f"{days:.0f} days")
    check("certificate names this PC and nothing else", d["subjectAltName"] == (("DNS", name),))
    saved = (home / "identity.json").read_text()
    check("no readable private key on disk", "PRIVATE KEY" not in saved and "MII" not in "".join(json.loads(saved)["Leaves"])[:40])
    def plain():
        with socket.create_connection(("127.0.0.1", PORT), 5) as k:
            k.sendall(b"GET /hello HTTP/1.1\r\nHost: x\r\n\r\n"); k.settimeout(5); return k.recv(200)
    try: got = plain()
    except OSError: got = b""
    check("no unencrypted access", b"PELICAN" not in got)

    if os.environ.get("PELICAN_QUICK"): raise SystemExit(0 if all(results) else 1)
    print("-- pairing")
    code = info["code"]
    check("an unknown phone is told so", call("GET", "/check")[1] == "PELICAN-UNPAIRED")
    s, _, _ = send("x.txt", b"x", key="PK1-nope")
    check("an unknown phone can't send", s == 401 and not folder.exists())
    wrong = f"{(int(code) + 1) % 1000000:06d}"
    check("a wrong code is refused", call("POST", "/pair", {"X-Pelican-Code": wrong}, "{}")[0] == 403)
    s, KEY, _ = call("POST", "/pair", {"X-Pelican-Code": code[:3] + " " + code[3:]}, "{}")
    check("the right code pairs, space or not", s == 200 and KEY.startswith("PK1-") and len(KEY) > 40)
    check("the code works only once", call("POST", "/pair", {"X-Pelican-Code": code}, "{}")[0] == 403)
    check("the paired phone is recognised", call("GET", "/check", {"X-Pelican-Key": KEY})[1] == "PELICAN-OK")
    check("the PC keeps no copy of the key", KEY not in (home / "pelican.json").read_text())

    print("-- files")
    s, t, _ = send("IMG_0001.HEIC", b"\x00\x01photo" * 5000)
    check("a photo arrives intact", s == 200 and (folder / "IMG_0001.HEIC").read_bytes() == b"\x00\x01photo" * 5000, t)
    send("IMG_0001.HEIC", b"second")
    check("same name never overwrites", (folder / "IMG_0001 (2).HEIC").read_bytes() == b"second" and (folder / "IMG_0001.HEIC").stat().st_size == 35000)
    send("Été à Orléans 🏖.jpg", b"e")
    check("accents and emoji survive", (folder / "Été à Orléans 🏖.jpg").exists(), ", ".join(p.name for p in folder.iterdir() if "Orl" in p.name))
    send("empty.txt", b"")
    check("an empty file is fine", (folder / "empty.txt").exists())
    before = {p for p in home.rglob("*")}
    for bad in ("../../evil.txt", "..\\\\..\\\\evil2.txt", "C:\\\\Windows\\\\evil3.txt", "/etc/evil4.txt", "CON", "NUL.txt", "a:b.txt", "...", "photo\u202egpj.exe", "x" * 300 + ".jpg"): send(bad, b"bad")
    new = [p for p in home.rglob("*") if p not in before]
    check("hostile names stay inside the folder", len(new) == 10 and all(p.parent == folder for p in new), ", ".join(p.name[:22] for p in new))
    check("none escaped elsewhere", not any((q / f"evil{i}.txt").exists() for q in (home, home.parent, pathlib.Path("C:/Windows"), pathlib.Path("C:/etc")) for i in ("", 2, 3, 4)))
    s, _, _ = call("POST", "/send", {"X-Pelican-Key": KEY, "X-Pelican-Name": "Not%20a%20form.pdf"}, b"raw")
    check("a plain upload works too", s == 200 and (folder / "Not a form.pdf").read_bytes() == b"raw")
    with cf.ThreadPoolExecutor(8) as ex: done = list(ex.map(lambda i: send("burst.bin", bytes([i]) * 200000)[0], range(16)))
    b = sorted(folder.glob("burst*")); check("16 at once, none lost or mixed", done == [200] * 16 and len(b) == 16 and {p.read_bytes()[0] for p in b} == set(range(16)) and all(len(set(p.read_bytes())) == 1 for p in b))

    size = 600 * 1024 * 1024
    def big():
        h, b = form("Long video.mov", b"@@"); a, z = b.split(b"@@"); block = os.urandom(1 << 20)
        c = http.client.HTTPSConnection(name, PORT, timeout=60); c.sock = trusted.wrap_socket(socket.create_connection(("127.0.0.1", PORT)), server_hostname=name)
        c.putrequest("POST", "/send")
        for k, v in {**h, "X-Pelican-Key": KEY, "Content-Length": len(a) + size + len(z)}.items(): c.putheader(k, str(v))
        c.endheaders(); c.send(a)
        for _ in range(600): c.send(block)
        c.send(z); return c.getresponse().status
    t0 = time.time(); s = big(); f = folder / "Long video.mov"
    mem = int(subprocess.run(["powershell", "-NoProfile", "-Command", f"(Get-Process -Id {proc.pid}).PeakWorkingSet64"], capture_output=True, text=True).stdout or 0) // 2**20
    check("a 600 MB video is never held in memory", s == 200 and f.stat().st_size == size and mem < 350, f"{time.time() - t0:.0f} s, peak {mem} MB"); f.unlink()

    h, b = form("cut.mov", b"z" * 3_000_000); k = trusted.wrap_socket(socket.create_connection(("127.0.0.1", PORT)), server_hostname=name)
    k.sendall(("POST /send HTTP/1.1\r\nHost: x\r\nX-Pelican-Key: " + KEY + "\r\nContent-Type: " + h["Content-Type"] + f"\r\nContent-Length: {len(b)}\r\n\r\n").encode() + b[:1_500_000])
    time.sleep(.5); k.close()
    wait(lambda: not list(folder.glob("*.pelican-part")), "the cut transfer to be cleaned up")
    check("a cut transfer leaves nothing behind", not list(folder.glob("cut*")))

    print("-- another program holding the settings file")
    def held(seconds, filename):
        """Opens the file the way an antivirus does, and sends a photo meanwhile."""
        k = open(home / "pelican.json", "rb"); threading.Timer(seconds, k.close).start()
        return send(filename, b"held")[0] == 200 and (folder / filename).read_bytes() == b"held" and proc.poll() is None
    listed = lambda n: n in (home / "pelican.json").read_text(encoding="utf-8")
    check("held for a moment: received and listed", held(.8, "held-1.jpg") and listed("held-1.jpg"))
    check("held for longer: still received, nothing crashes", held(4, "held-2.jpg"))
    time.sleep(2.2); check("the list catches up with the next file", send("held-3.jpg", b"held")[0] == 200 and listed("held-2.jpg") and listed("held-3.jpg"))

    print("-- guessing the code")
    (home / "pair").touch(); info2 = wait(lambda: dev() if dev()["code"] else None, "a new code")
    seen, tries = {info2["code"]}, 0
    def guess(i): return call("POST", "/pair", {"X-Pelican-Code": "abc" if i % 2 else "12345"}, "{}")[0]
    with cf.ThreadPoolExecutor(5) as ex: st = list(ex.map(guess, range(5)))
    n = wait(lambda: dev()["code"] if dev()["code"] not in seen else None, "the code to change")
    check("five wrong tries change the code", set(st) == {403} and n != info2["code"])
    with cf.ThreadPoolExecutor(5) as ex: list(ex.map(guess, range(15)))
    check("twenty wrong tries end pairing", wait(lambda: dev()["code"] is None, "pairing to end"))
    check("the paired phone still works", call("GET", "/check", {"X-Pelican-Key": KEY})[1] == "PELICAN-OK")

    print("-- offline")
    def is_open():
        try: socket.create_connection(("127.0.0.1", PORT), 1).close(); return True
        except OSError: return False
    def switch(state):
        (home / state).touch(); wait(lambda: not (home / state).exists(), state); return dev()["receiving"]
    (home / "pair").touch(); wait(lambda: dev()["code"], "a code on screen")
    k = trusted.wrap_socket(socket.create_connection(("127.0.0.1", PORT)), server_hostname=name)
    h, b = form("halfway.mov", b"x" * 3_000_000)
    k.sendall(("POST /send HTTP/1.1\r\nHost: x\r\nX-Pelican-Key: " + KEY + "\r\nContent-Type: " + h["Content-Type"] + f"\r\nContent-Length: {len(b)}\r\n\r\n").encode() + b[:1_500_000])
    wait(lambda: list(folder.glob("*.pelican-part")), "the transfer to start")
    on = switch("offline")
    check("offline closes the port", not on and not is_open())
    check("a transfer under way is cut, with nothing left behind", not list(folder.glob("*.pelican-part")) and not list(folder.glob("halfway*")))
    check("offline ends the pairing on screen", dev()["code"] is None)
    check("the choice is saved", json.loads((home / "pelican.json").read_text(encoding="utf-8"))["Offline"] is True)
    lock = open(home / "pelican.json", "rb"); threading.Timer(1.2, lock.close).start(); on = switch("ready"); k.close()
    check("ready opens it again, same certificate, same phones", on and call("GET", "/check", {"X-Pelican-Key": KEY})[1] == "PELICAN-OK")
    states = [switch(s) for s in ("offline", "ready") * 5]
    check("switching ten times in a row works", states == [False, True] * 5 and send("after.jpg", b"ok")[0] == 200)
    lock = open(home / "pelican.json", "rb"); (home / "offline").touch(); t = time.time()
    while is_open() and time.time() - t < 6: pass
    quick = time.time() - t; lock.close(); wait(lambda: not (home / "offline").exists(), "offline")
    check("a blocked settings file doesn't delay closing", quick < 1.9, f"{quick:.1f} s")
except Exception:
    log = home / "errors.txt"
    print("\nPelican's own errors:\n" + (log.read_text(encoding="utf-8")[-4000:] if log.exists() else "none"), f"\nstill running: {proc.poll() is None}", flush=True)
    raise
finally:
    (home / "stop").touch()
    try: proc.wait(10)
    except subprocess.TimeoutExpired: proc.kill()
    shutil.rmtree(home, ignore_errors=True)
print(f"\n{sum(results)} of {len(results)} passed"); sys.exit(0 if results and all(results) else 1)
