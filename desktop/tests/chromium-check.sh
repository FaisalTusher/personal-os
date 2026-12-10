#!/bin/sh
# chromium-check.sh - what Debian 13's own web browser does with a plain profile, and with our changes to it.
#
#   sh desktop/tests/chromium-check.sh [--out DIR]
#
# Needs: chromium (the Debian package), python3. Run it in a throw-away system (the CI recipe desktop-check.yml
# does): it replaces the browser's own start-up files to try the new ones, and does not put them back.
# It only prints what it finds; the judgement is in the tests of the files themselves.
set -u

HERE=$(cd "$(dirname "$0")" && pwd)
REPO=$(cd "$HERE/../.." && pwd)
INC=$REPO/image/config/includes.chroot
OUT=${OUT:-}
[ "${1:-}" = "--out" ] && OUT=$2
[ -n "$OUT" ] || OUT=$(mktemp -d)
mkdir -p "$OUT"

echo "=== the package"
dpkg-query -W -f='${Package} ${Version}\n' chromium 2>&1
CH=$(command -v chromium)
echo "program: $CH"
echo "--- files that decide the first start and the flags:"
dpkg -L chromium 2>/dev/null | grep -Ei 'master_pref|initial_pref|initial_book|chromium\.d|/policies|first.run|default-flags|/etc/chromium' | head -n 40
echo "--- /etc/chromium and /etc/chromium.d"
ls -la /etc/chromium /etc/chromium.d 2>&1 | head -n 30
for f in /etc/chromium/master_preferences /etc/chromium/initial_preferences; do
  if [ -f "$f" ]; then echo "--- $f"; cat "$f"; fi
done
for f in /etc/chromium.d/*; do
  [ -f "$f" ] || continue
  echo "--- $f"; head -n 40 "$f"
done
echo "--- /usr/share/chromium/initial_bookmarks.html (links only)"
grep -o '<A [^>]*>[^<]*' /usr/share/chromium/initial_bookmarks.html 2>&1 | head -n 20
echo "--- the start-up program (flags and where they come from)"
grep -n 'chromium.d\|chromium-flags\|CHROMIUM_FLAGS\|ozone\|user-agent' "$CH" | head -n 20
echo "--- the start-up program, all of it ($CH)"
cat -n "$CH" | head -n 200

echo
echo "=== the user agent: what the browser says about itself, and what a web site sees"
/usr/bin/python3 - "$OUT" "$INC" <<'PYEOF'
import http.server, json, os, re, subprocess, sys, tempfile, threading

out, inc = sys.argv[1], sys.argv[2]
seen = []

PAGE = b"""<!doctype html><meta charset=utf-8><title>probe</title><body><pre id=r>wait</pre><script>
(async () => {
  const r = {ua: navigator.userAgent, platform: navigator.platform, vendor: navigator.vendor, appVersion: navigator.appVersion};
  const d = navigator.userAgentData;
  if (d) {
    r.uach = {brands: d.brands.map(b => b.brand + " " + b.version).join(", "), mobile: d.mobile, platform: d.platform};
    try { const h = await d.getHighEntropyValues(["platform", "platformVersion", "architecture"]); r.uach_high = {platform: h.platform, platformVersion: h.platformVersion, architecture: h.architecture}; } catch (e) { r.uach_high = String(e); }
  } else { r.uach = "navigator.userAgentData is not there"; }
  document.getElementById("r").textContent = "PROBE" + JSON.stringify(r) + "PROBE";
})();
</script>"""


class H(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path.startswith("/"):
            seen.append({k.lower(): v for k, v in self.headers.items() if k.lower() in
                         ("user-agent", "sec-ch-ua", "sec-ch-ua-mobile", "sec-ch-ua-platform", "sec-ch-ua-platform-version")})
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        # ask for the platform version too, the way sites that need it do
        self.send_header("Accept-CH", "Sec-CH-UA-Platform-Version")
        self.end_headers()
        self.wfile.write(PAGE)

    def log_message(self, *a):
        pass


srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
port = srv.server_address[1]
threading.Thread(target=srv.serve_forever, daemon=True).start()

version = subprocess.run(["chromium", "--version"], capture_output=True, text=True).stdout
major = re.search(r"(\d+)\.", version).group(1)
print("browser:", version.strip(), "(major %s)" % major)
WIN = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
       "Chrome/%s.0.0.0 Safari/537.36" % major)


def run(label, flags, policy=None):
    seen.clear()
    prof = tempfile.mkdtemp(dir=out)
    pol = "/etc/chromium/policies/managed"
    os.makedirs(pol, exist_ok=True)
    pf = os.path.join(pol, "probe.json")
    if policy is not None:
        with open(pf, "w") as fh:
            json.dump(policy, fh)
    elif os.path.exists(pf):
        os.remove(pf)
    cmd = ["chromium", "--headless=new", "--no-sandbox", "--disable-gpu", "--user-data-dir=" + prof,
           "--no-first-run", "--virtual-time-budget=4000", "--dump-dom"] + flags + ["http://127.0.0.1:%d/" % port]
    done = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
    m = re.search(r"PROBE(\{.*?\})PROBE", done.stdout, re.S)
    print("--- " + label)
    if not m:
        print("   no answer from the page; exit %s; %s" % (done.returncode, (done.stderr or done.stdout)[-300:].replace("\n", " ")))
        return
    r = json.loads(m.group(1))
    print("   page: userAgent =", r["ua"])
    print("   page: platform =", r["platform"], "| vendor =", r["vendor"])
    print("   page: userAgentData =", r["uach"], "| high entropy =", r.get("uach_high"))
    for h in seen[:2]:
        print("   server saw:", h)


run("plain (nothing changed)", [])
run("--user-agent with a Windows string", ["--user-agent=" + WIN])
run("--user-agent, and the client hints feature turned off", ["--user-agent=" + WIN, "--disable-features=UserAgentClientHint"])
run("--user-agent, and policy UserAgentClientHintsEnabled=false", ["--user-agent=" + WIN], {"UserAgentClientHintsEnabled": False})
run("--user-agent, and policy UserAgentReduction=2 (off)", ["--user-agent=" + WIN], {"UserAgentReduction": 2})
if os.path.exists("/etc/chromium/policies/managed/probe.json"):
    os.remove("/etc/chromium/policies/managed/probe.json")

# our own files, through the start-up program as it is: the User-Agent line, and the add-on for the rest
import shutil
line_src = os.path.join(inc, "etc/chromium.d/personal-os-windows")
addon_src = os.path.join(inc, "usr/share/chromium/extensions/personal-os-platform")
line_dst = "/etc/chromium.d/personal-os-windows"
addon_dst = "/usr/share/chromium/extensions/personal-os-platform"
if os.path.exists(line_src) and os.path.isdir(addon_src):
    os.makedirs("/usr/share/chromium/extensions", exist_ok=True)
    shutil.copy(line_src, line_dst)
    shutil.copytree(addon_src, addon_dst, dirs_exist_ok=True)
    run("OURS: the line and the add-on, nothing else given", [])
    # taken away = put outside of the two folders that the start-up program reads everything in
    parked = "/tmp/personal-os-platform.parked"
    shutil.move(addon_dst, parked)
    run("OURS: only the line (the add-on taken away)", [])
    shutil.move(parked, addon_dst)
    shutil.move(line_dst, "/tmp/personal-os-windows.parked")
    run("OURS: only the add-on (the line taken away)", [])
    shutil.move("/tmp/personal-os-windows.parked", line_dst)
    run("OURS: both, and a --user-agent given on the command line", ["--user-agent=Mozilla/5.0 (Made Up) Chrome/1.0"])
    shutil.rmtree(addon_dst)
    os.remove(line_dst)
else:
    print("--- OURS: the files are not in this tree")
PYEOF

echo
echo "=== the first start of a new profile: which bookmarks does it get?"
/usr/bin/python3 - "$OUT" "$INC" <<'PYEOF'
import json, os, shutil, subprocess, sys, tempfile

out, inc = sys.argv[1], sys.argv[2]


def bookmarks(label, extra=()):
    prof = tempfile.mkdtemp(dir=out)
    cmd = ["chromium", "--headless=new", "--no-sandbox", "--disable-gpu", "--user-data-dir=" + prof,
           "--virtual-time-budget=6000", "--dump-dom"] + list(extra) + ["about:blank"]
    subprocess.run(cmd, capture_output=True, text=True, timeout=120)
    path = os.path.join(prof, "Default", "Bookmarks")
    print("--- " + label)
    if not os.path.exists(path):
        print("   there is no Bookmarks file after the first start; files:", sorted(os.listdir(os.path.join(prof, "Default")))[:12] if os.path.isdir(os.path.join(prof, "Default")) else "no Default folder")
    else:
        data = json.load(open(path))
        names = []

        def walk(node):
            if node.get("type") == "url":
                names.append("%s <%s>" % (node.get("name"), node.get("url")))
            for child in node.get("children", []):
                walk(child)
        for root in data.get("roots", {}).values():
            if isinstance(root, dict):
                walk(root)
        print("   bookmarks:", names or "none")
    prefs = os.path.join(prof, "Default", "Preferences")
    if os.path.exists(prefs):
        p = json.load(open(prefs))
        print("   preferences: bookmark_bar =", p.get("bookmark_bar"), "| homepage =", p.get("homepage"), "| session.startup_urls =", (p.get("session") or {}).get("startup_urls"))


bookmarks("with the package's own files")
for src, dst in (("usr/share/chromium/initial_bookmarks.html", "/usr/share/chromium/initial_bookmarks.html"),
                 ("etc/chromium/master_preferences", "/etc/chromium/master_preferences"),
                 ("etc/chromium/initial_preferences", "/etc/chromium/initial_preferences")):
    s = os.path.join(inc, src)
    if os.path.exists(s):
        shutil.copy(s, dst)
        print("(put in place:", dst + ")")
bookmarks("with our files put over them")
PYEOF
