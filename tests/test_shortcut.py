"""Decodes the Shortcut made by the setup page (tests/out/code.txt) and runs it, action by action, against the real receiver.
It checks the logic and the file format, not how an iPhone draws the actions."""
import base64, json, os, pathlib, plistlib, re, shutil, socket, ssl, subprocess, sys, tempfile, time, http.client

ROOT = pathlib.Path(__file__).resolve().parent.parent
lines = (ROOT / "tests/out/code.txt").read_text().splitlines()
acts = [plistlib.loads(base64.b64decode(l)) for l in lines]
PORT = 48622   # the Shortcut itself says 48620; the simulator connects here instead
results = []
def check(name, ok, note=""): results.append(bool(ok)); print(("ok    " if ok else "FAIL  ") + name + (f"  [{note}]" if note else ""))

def plain(x):   # identifiers are drawn at random each time, so number them in order of appearance
    order = {}
    return re.sub(r"[0-9A-F]{8}(-[0-9A-F]{4}){3}-[0-9A-F]{12}", lambda m: order.setdefault(m[0], f"id{len(order)}"), json.dumps(x, ensure_ascii=False, sort_keys=True))
check("each line is one action, exactly as the page meant it", plain(acts) == plain(json.loads((ROOT / "tests/out/actions.json").read_text(encoding="utf-8"))), f"{len(acts)} actions")
seen, stack = set(), []
def outputs(x):
    if isinstance(x, dict):
        if x.get("Type") == "ActionOutput": yield x["OutputUUID"]
        for v in x.values(): yield from outputs(v)
    elif isinstance(x, list):
        for v in x: yield from outputs(v)
links = blocks = True
for a in acts:
    p = a["WFWorkflowActionParameters"]
    links &= all(u in seen for u in outputs(p)); seen.add(p.get("UUID"))
    if "GroupingIdentifier" in p:
        g, m = p["GroupingIdentifier"], p["WFControlFlowMode"]
        if m == 0: stack.append(g)
        elif not stack or stack[-1] != g: blocks = False
        elif m == 2: stack.pop()
check("every result used comes from an earlier action", links)
check("every If and Repeat is closed in order", blocks and not stack)

prof = plistlib.loads((ROOT / "tests/out/profile.mobileconfig").read_bytes())
root = ssl.PEM_cert_to_DER_cert((ROOT / "tests/out/root.pem").read_text())
check("the profile holds exactly the PC's certificate", prof["PayloadContent"][0]["PayloadContent"] == root and prof["PayloadContent"][0]["PayloadType"] == "com.apple.security.root" and len(prof["PayloadContent"]) == 1)

class Stop(Exception): pass
class Phone:
    def __init__(self, code): self.cloud, self.code, self.said, self.asked = {}, code, [], 0
    def run(self, shared):
        res, var, notes = {}, {}, []
        def value(r):
            if r["Type"] == "ExtensionInput": return shared
            return res.get(r["OutputUUID"]) if r["Type"] == "ActionOutput" else var.get(r["VariableName"])
        def txt(t):
            if isinstance(t, str): return t
            s = t["Value"]["string"]
            for k, r in sorted(t["Value"]["attachmentsByRange"].items(), key=lambda i: -int(i[0][1:].split(",")[0])):
                i = int(k[1:].split(",")[0]); v = value(r); s = s[:i] + ("" if v is None else str(v)) + s[i + 1:]
            return s
        def fields(d): return [(txt(i["WFKey"]), i) for i in d["Value"]["WFDictionaryFieldValueItems"]]
        def block(i):   # indexes of (otherwise, end) for the block opened at i
            g = acts[i]["WFWorkflowActionParameters"]["GroupingIdentifier"]
            same = [j for j, a in enumerate(acts) if a["WFWorkflowActionParameters"].get("GroupingIdentifier") == g]
            return (same[1] if len(same) == 3 else None), same[-1]
        def go(i, end):
            while i < end:
                n, p = acts[i]["WFWorkflowActionIdentifier"].removeprefix("is.workflow.actions."), acts[i]["WFWorkflowActionParameters"]
                r = None
                if n == "documentpicker.open": r = self.cloud.get(p["WFGetFilePath"]); assert r is not None or p["WFFileErrorIfNotFound"] is False
                elif n == "documentpicker.save": self.cloud[p["WFFileDestinationPath"]] = value(p["WFInput"]["Value"])
                elif n == "detect.text": r = value(p["WFInput"]["Value"])
                elif n == "text.match": r = re.findall(p["WFMatchTextPattern"], txt(p["text"]))
                elif n == "gettext": r = txt(p["WFTextActionText"])
                elif n == "setvariable": var[p["WFVariableName"]] = value(p["WFInput"]["Value"])
                elif n == "ask": self.asked += 1; r = self.code
                elif n == "alert": self.said.append(txt(p["WFAlertActionMessage"]))
                elif n == "notification": self.said.append(txt(p["WFNotificationActionBody"]))
                elif n == "exit": raise Stop
                elif n == "getitemfromlist": v = value(p["WFInput"]["Value"]); r = v[-1] if v else None
                elif n == "downloadurl":
                    host, port, path = re.fullmatch(r"https://([^:/]+):(\d+)(/.*)", txt(p["WFURL"])).groups()
                    h = {k: txt(f["WFValue"]) for k, f in fields(p["WFHTTPHeaders"])}; body = None
                    if p.get("WFHTTPBodyType") == "JSON": body = b"{}"; h["Content-Type"] = "application/json"
                    if p.get("WFHTTPBodyType") == "Form":
                        body = b""; h["Content-Type"] = "multipart/form-data; boundary=Boundary-9F"
                        for k, f in fields(p["WFFormValues"]):
                            assert f["WFItemType"] == 5; fn, data = value(f["WFValue"]["Value"]["Value"])
                            body += f'--Boundary-9F\r\nContent-Disposition: form-data; name="{k}"; filename="{fn}"\r\nContent-Type: image/heic\r\n\r\n'.encode() + data + b"\r\n"
                        body += b"--Boundary-9F--\r\n"
                    c = http.client.HTTPSConnection(host, int(port)); c.sock = ctx.wrap_socket(socket.create_connection(("127.0.0.1", PORT)), server_hostname=host)
                    c.request(p["WFHTTPMethod"], path, body, h); r = c.getresponse().read().decode(); c.close()
                elif n == "conditional" and p["WFControlFlowMode"] == 0:
                    assert p["WFCondition"] == 100 and "WFConditionalActionString" not in p
                    yes = bool(value(p["WFInput"]["Variable"]["Value"])); mid, last = block(i)
                    if yes: go(i + 1, mid or last)
                    elif mid: go(mid + 1, last)
                    i = last
                elif n == "repeat.each" and p["WFControlFlowMode"] == 0:
                    _, last = block(i); all_ = []
                    for item in value(p["WFInput"]["Value"]):
                        var["Repeat Item"] = item; go(i + 1, last); all_.append(res[acts[last - 1]["WFWorkflowActionParameters"]["UUID"]])
                    res[acts[last]["WFWorkflowActionParameters"]["UUID"]] = all_; i = last
                elif n != "comment": raise AssertionError("unknown action " + n)
                if r is not None: res[p["UUID"]] = r
                i += 1
        try: go(0, len(acts))
        except Stop: return "stopped"
        return "done"

home = pathlib.Path(tempfile.mkdtemp(prefix="pelican-test-")); folder = home / "in"
(home / "pelican.json").write_text(json.dumps({"Folder": str(folder), "Phones": [], "Received": []}))
proc = subprocess.Popen([str(ROOT / "windows/bin/Debug/net10.0-windows/Pelican.exe")], env={"DOTNET_ROOT": str(pathlib.Path.home() / "dotnet-sdk-10"), **os.environ, "PELICAN_DEV": str(home), "PELICAN_PORT": str(PORT)})
try:
    info = None
    for _ in range(400):
        try: info = json.loads((home / "dev.json").read_text())
        except (OSError, ValueError): pass
        if info and info["code"]: break
        time.sleep(.05)
    ctx = ssl.create_default_context(cadata=info["root"])
    bad = Phone("000000" if info["code"] != "000000" else "111111")
    check("a wrong code explains itself and stops", bad.run([("a.heic", b"a")]) == "stopped" and len(bad.said) == 1 and not bad.cloud and not folder.exists(), bad.said[0])
    me = Phone(info["code"])
    r = me.run([("IMG_1.HEIC", b"one" * 9999), ("IMG_2.MOV", b"two"), ("Reçu.pdf", b"three")])
    check("first use: asks the code once, then sends all three", r == "done" and me.asked == 1 and {p.name: p.read_bytes() for p in folder.iterdir()} == {"IMG_1.HEIC": b"one" * 9999, "IMG_2.MOV": b"two", "Reçu.pdf": b"three"}, me.said[-1])
    r = me.run([("again.jpg", b"x")])
    check("second use: no code needed", r == "done" and me.asked == 1 and (folder / "again.jpg").exists() and "again.jpg" in me.said[-1], me.said[-1])
finally:
    (home / "stop").touch()
    try: proc.wait(10)
    except subprocess.TimeoutExpired: proc.kill()
    shutil.rmtree(home, ignore_errors=True)
print(f"\n{sum(results)} of {len(results)} passed"); sys.exit(0 if all(results) else 1)
