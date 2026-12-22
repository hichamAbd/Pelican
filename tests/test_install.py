"""Installs, updates and removes test builds of Pelican in a throwaway folder, never touching the real one.
Usage: PELICAN_OLD=…/Pelican.exe PELICAN_NEW=…/Pelican.exe python tests/test_install.py   (single-file Debug builds, numbers 7 and 8)"""
import hashlib, http.server, json, os, pathlib, shutil, socket, subprocess, tempfile, threading, time, winreg

OLD, NEW = (pathlib.Path(os.environ[k]).resolve() for k in ("PELICAN_OLD", "PELICAN_NEW"))
home = pathlib.Path(tempfile.mkdtemp(prefix="pelican-install-"))
downloads = home / "Downloads"; downloads.mkdir()
exe = home / "Programs/Pelican/Pelican.exe"; spare = exe.with_name("Pelican-new.exe"); data = home / "Pelican"; link = home / "Pelican.lnk"
results = []
def check(name, ok, note=""): results.append(bool(ok)); print(("ok    " if ok else "FAIL  ") + name + (f"  [{note}]" if note else ""), flush=True)
def wait(test, what, t=40):
    end = time.time() + t
    while time.time() < end:
        try:
            if v := test(): return v
        except (OSError, ValueError, KeyError): pass
        time.sleep(.1)
    raise SystemExit(f"timed out waiting for {what}; last said: {said() if (home / 'do.said').exists() else None}")
def sha(p): return hashlib.sha256(pathlib.Path(p).read_bytes()).hexdigest()
def run_key(name):
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Run") as k: return winreg.QueryValueEx(k, name)[0]
    except FileNotFoundError: return None
def running(pid): return str(pid) in subprocess.run(["tasklist", "/fi", f"pid eq {pid}", "/nh"], capture_output=True, text=True, errors="replace").stdout
def named(image):
    out = subprocess.run(["tasklist", "/fi", f"imagename eq {image}", "/fo", "csv", "/nh"], capture_output=True, text=True, errors="replace").stdout
    return [int(l.split('","')[1]) for l in out.splitlines() if l.startswith('"')]

# A stand-in for GitHub's "latest release" answer.
class Hub(http.server.BaseHTTPRequestHandler):
    number, digest, offline = 7, None, False
    def do_GET(self):
        if Hub.offline: self.close_connection = True; self.connection.close(); return
        if self.path == "/latest":
            body = json.dumps({"tag_name": f"v{Hub.number}", "body": "EN: New things.\r\nFR: Du nouveau.\r\n\r\nMore.",
                "assets": [{"name": "Pelican.exe", "browser_download_url": f"http://127.0.0.1:{hub.server_port}/Pelican.exe", "digest": "sha256:" + (Hub.digest or sha(NEW))}]}).encode()
        else: body = NEW.read_bytes()
        self.send_response(200); self.send_header("Content-Length", str(len(body))); self.end_headers(); self.wfile.write(body)
    def handle_error(self, *a): pass
    def log_message(self, *a): pass
hub = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Hub); hub.handle_error = lambda *a: None
threading.Thread(target=hub.serve_forever, daemon=True).start()

env = {"DOTNET_ROOT": str(pathlib.Path.home() / "dotnet-sdk-10"), **os.environ, "PELICAN_HOME": str(home), "PELICAN_PORT": "48623", "PELICAN_API": f"http://127.0.0.1:{hub.server_port}/latest"}
env.pop("PELICAN_DEV", None)
def said(name="do"): return json.loads((home / f"{name}.said").read_text(encoding="utf-8"))
def do(order, name="do"):
    (home / f"{name}.said").unlink(missing_ok=True)
    tmp = home / "order.tmp"; tmp.write_text(order, encoding="utf-8"); tmp.replace(home / name)
    return wait(lambda: said(name) if said(name)["what"] == order.split("|")[0] else None, order)
def open_download(source):
    """What the owner does: opens the downloaded file and taps the button."""
    for n in ("do.said", "do-setup.said"): (home / n).unlink(missing_ok=True)
    shutil.copyfile(source, downloads / "Pelican.exe")
    p = subprocess.Popen([str(downloads / "Pelican.exe")], env=env)
    wait(lambda: said("do-setup"), "the install window")
    (home / "do-setup").write_text("setup")
    now = wait(lambda: said() if said()["what"] == "ready" else None, "the installed Pelican")
    p.wait(20); return now
texts = {"latest": ("You have the latest", "Vous avez la dernière"), "offline": ("No connection", "Pas de connexion"), "failed": ("The update didn't", "La mise à jour n'a pas"), "newer": ("Version 8 is available. New things.", "La version 8 est disponible. Du nouveau.")}
def shows(answer, key): return answer["update"].startswith(texts[key])

def pelicans():
    """Every running Pelican: process number and file."""
    out = subprocess.run(["powershell", "-NoProfile", "-Command", "Get-Process Pelican, Pelican-new -ErrorAction SilentlyContinue | % { '{0}|{1}' -f $_.Id, $_.Path }"], capture_output=True, text=True).stdout
    return [(int(l.split("|")[0]), pathlib.Path(l.split("|")[1])) for l in out.splitlines() if "|" in l]
def installed():
    """The Pelican the owner really uses, if this PC has one."""
    place = pathlib.Path(os.environ["LOCALAPPDATA"]) / "Programs/Pelican/Pelican.exe"
    return run_key("Pelican"), [pid for pid, path in pelicans() if path == place]
real = installed()
data.mkdir(); (data / "network-allowed").write_text("")   # the administrator prompt can't be tested, so it counts as accepted
last = None
try:
    print("-- install")
    now = last = open_download(OLD)
    check("the download installs itself and starts receiving", now["receiving"] and pathlib.Path(now["exe"]) == exe and sha(exe) == sha(OLD))
    check("Start menu entry and start with Windows", link.exists() and now["startup"] and run_key("Pelican test") == f'"{exe}" --quiet')

    print("-- settings")
    files = home / "Files"; do(f"folder|{files.parent / 'nowhere' / 'at all'}")
    check("the test can see the copy it started", now["pid"] in [pid for pid, path in pelicans() if path == exe])
    check("a folder that can't be written to is refused", "nowhere" not in said()["folder"])
    files.mkdir(); check("the folder can be changed", pathlib.Path(do(f"folder|{files}")["folder"]) == files)
    (files / "photo.jpg").write_bytes(b"kept")
    shutil.copyfile(pathlib.Path(os.environ["SystemRoot"]) / "System32/cmd.exe", home / "Files.exe")   # the trap: a program named like the folder, beside it
    explorer = bool(named("explorer.exe"))
    do("openfolder"); time.sleep(2.5)
    trapped = named("Files.exe")
    for pid in trapped: subprocess.run(["taskkill", "/f", "/pid", str(pid)], capture_output=True)
    find = f"$w = @((New-Object -ComObject Shell.Application).Windows() | ? {{ $_.LocationURL -like '*{home.name}/Files' }}); $w.Count; $w | % {{ $_.Quit() }}"
    opened = subprocess.run(["powershell", "-NoProfile", "-Command", find], capture_output=True, text=True).stdout.strip() if explorer else "no desktop here"
    check("Open the folder opens the folder, not the program beside it", not trapped and opened != "0", f"windows opened: {opened}")
    check("start with Windows can be switched off", not do("startup-off")["startup"] and run_key("Pelican test") is None)

    print("-- update")
    check("same version: says it is the latest", shows(do("update"), "latest"))
    Hub.offline = True; check("no connection: says so", shows(do("update"), "offline")); Hub.offline = False
    Hub.number, Hub.digest = 8, "0" * 64
    check("newer version: shown with its news", shows(do("update"), "newer"))
    bad = do("update"); check("a tampered download is thrown away", shows(bad, "failed") and bad["pid"] == last["pid"] and not spare.exists() and sha(exe) == sha(OLD))
    def is_open():
        try: socket.create_connection(("127.0.0.1", 48623), 1).close(); return True
        except OSError: return False
    check("ready: the port is open", is_open()); now = do("offline"); check("offline: the port is closed", not now["receiving"] and not is_open())
    Hub.digest = None; identity = sha(data / "identity.json"); do("update")
    (home / "do.said").unlink(); (home / "do").write_text("update")
    now = wait(lambda: said() if said()["what"] == "ready" and said()["pid"] != last["pid"] else None, "the new version"); 
    check("a restart doesn't reopen the port", not now["receiving"] and not is_open())
    check("the new version takes over, and receives once switched on", do("ready")["receiving"] and is_open() and sha(exe) == sha(NEW) and pathlib.Path(now["exe"]) == exe)
    wait(lambda: not running(last["pid"]) and not spare.exists(), "the old version to be gone"); last = now
    check("the old one is gone, with no leftover", [f.name for f in exe.parent.iterdir()] == ["Pelican.exe"])
    check("iPhones, folder and startup choice are kept", sha(data / "identity.json") == identity and pathlib.Path(now["folder"]) == files and not now["startup"])
    now = open_download(NEW); check("opening a downloaded version over a running one works too", now["receiving"] and now["pid"] != last["pid"] and pathlib.Path(now["folder"]) == files and not now["startup"]); last = now

    print("-- uninstall")
    (home / "do").write_text("uninstall")
    wait(lambda: not running(last["pid"]) and not exe.parent.exists(), "Pelican to be gone")
    check("program, settings and Start menu entry are gone", not data.exists() and not link.exists() and run_key("Pelican test") is None)
    check("received files are still there", (files / "photo.jpg").read_bytes() == b"kept")
    check("the real Pelican on this PC was left alone", real == installed(), f"running: {len(real[1])}")
finally:
    # Only copies started from the throwaway folder are ever stopped.
    for pid, path in pelicans():
        if home in path.parents: subprocess.run(["taskkill", "/f", "/pid", str(pid)], capture_output=True)
    if run_key("Pelican test"):
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Run", 0, winreg.KEY_SET_VALUE) as k: winreg.DeleteValue(k, "Pelican test")
    time.sleep(.5); shutil.rmtree(home, ignore_errors=True)
print(f"\n{sum(results)} of {len(results)} passed"); raise SystemExit(0 if results and all(results) else 1)
