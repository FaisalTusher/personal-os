#!/bin/sh
# chromium-addon-check.sh - does the add-on that tells web sites "this is a PC" work for an ordinary user?
#
#   sh desktop/tests/chromium-addon-check.sh [--out DIR]
#
# On the image the add-on's folder (/usr/share/chromium/extensions/personal-os-platform) belongs to the
# administrator, and the browser runs as the person who uses the computer, who cannot write there. Version 0.2.2 of
# the add-on kept its rule in a file, which the browser has to index and write into that same folder: for an ordinary
# user it did not load at all ("Error Loading Extension ... rules.json: Internal error while parsing rules").
# Nothing saw it, because the earlier check ran the browser as the administrator.
#
# This check starts the real start-up program of the browser (/usr/bin/chromium, with the files of Debian and ours)
# as an ordinary user with a new profile, in a headless window, and asks two things: the page (what does the browser
# say about itself?) and a small web server (what does a request that the browser makes three seconds later carry?).
# It runs three set-ups:
#
#   shipped    the add-on as it is in this tree, its folder belonging to the administrator   -> must work
#   old-ro     the add-on of version 0.2.2 (the rule in a file), the same ownership           -> must NOT work
#   old-rw     the add-on of version 0.2.2, its folder belonging to the user                   -> must work
#
# The last two are the control: if the old add-on does not fail where it failed on the image, or does not work
# where the folder can be written, this check cannot see the fault and says so instead of passing.
#
# Needs: chromium (the Debian package), python3, and the right to make a user: run it as the administrator in a
# throw-away system (the CI recipe desktop-check.yml does). It leaves the system's browser files as it found them.
# Exit status: 0 = the shipped add-on works for an ordinary user and the control sees the fault; 1 = it does not;
# 2 = this check could not run or could not judge.
set -u

HERE=$(cd "$(dirname "$0")" && pwd)
REPO=$(cd "$HERE/../.." && pwd)
INC=$REPO/image/config/includes.chroot
OUT=${OUT:-}
[ "${1:-}" = "--out" ] && OUT=$2
[ -n "$OUT" ] || OUT=$(mktemp -d)
mkdir -p "$OUT"
if [ "$(id -u)" != 0 ]; then echo "chromium-addon-check: run this as the administrator, in a throw-away system" >&2; exit 2; fi
command -v chromium >/dev/null 2>&1 || { echo "chromium-addon-check: chromium is not installed" >&2; exit 2; }
[ -d "$INC/usr/share/chromium/extensions/personal-os-platform" ] || { echo "chromium-addon-check: the add-on is not in this tree" >&2; exit 2; }

dpkg-query -W -f='browser: ${Package} ${Version}\n' chromium 2>&1
echo "--- the start-up program takes its words from:"
ls -la /etc/chromium.d 2>&1 | head -n 20

exec /usr/bin/python3 - "$INC" "$OUT" <<'PYEOF'
import http.server, json, os, pwd, re, shutil, signal, subprocess, sys, threading, time

inc, out = sys.argv[1], sys.argv[2]
SRC_ADDON = os.path.join(inc, "usr/share/chromium/extensions/personal-os-platform")
SRC_LINE = os.path.join(inc, "etc/chromium.d/personal-os-windows")
SYS_ADDON = "/usr/share/chromium/extensions/personal-os-platform"
SYS_LINE = "/etc/chromium.d/personal-os-windows"
USER = "tester"

# --- an ordinary user
if subprocess.run(["id", USER], capture_output=True).returncode != 0:
    subprocess.run(["useradd", "-m", "-s", "/bin/sh", USER], check=True)
pw = pwd.getpwnam(USER)
UID, GID, HOME = pw.pw_uid, pw.pw_gid, pw.pw_dir
print("the user: %s (uid %d), home %s" % (USER, UID, HOME))

# --- what the old add-on (0.2.2) looked like: the rule in a file of the add-on
OLD_MANIFEST = {
    "manifest_version": 3, "name": "PC platform (old)", "version": "1.0",
    "permissions": ["declarativeNetRequest"], "host_permissions": ["<all_urls>"],
    "declarative_net_request": {"rule_resources": [{"id": "platform", "enabled": True, "path": "rules.json"}]},
    "content_scripts": [{"matches": ["<all_urls>"], "js": ["platform.js"], "run_at": "document_start",
                         "all_frames": True, "match_about_blank": True, "world": "MAIN"}],
}
OLD_RULES = [{
    "id": 1, "priority": 1,
    "action": {"type": "modifyHeaders", "requestHeaders": [{"header": "sec-ch-ua-platform", "operation": "set", "value": "\"Windows\""}]},
    "condition": {"urlFilter": "*", "resourceTypes": ["main_frame", "sub_frame", "xmlhttprequest", "script", "image", "stylesheet", "font", "media", "ping", "other"]},
}]


def chown_tree(path, uid, gid, dir_mode, file_mode):
    for root, dirs, files in os.walk(path):
        for name in dirs:
            p = os.path.join(root, name)
            os.chown(p, uid, gid)
            os.chmod(p, dir_mode)
        for name in files:
            p = os.path.join(root, name)
            os.chown(p, uid, gid)
            os.chmod(p, file_mode)
    os.chown(path, uid, gid)
    os.chmod(path, dir_mode)


def put_addon(kind, owner):
    shutil.rmtree(SYS_ADDON, ignore_errors=True)
    os.makedirs(os.path.dirname(SYS_ADDON), exist_ok=True)
    if kind == "shipped":
        shutil.copytree(SRC_ADDON, SYS_ADDON)
    else:
        os.makedirs(SYS_ADDON)
        shutil.copy(os.path.join(SRC_ADDON, "platform.js"), SYS_ADDON)
        with open(os.path.join(SYS_ADDON, "manifest.json"), "w") as fh:
            json.dump(OLD_MANIFEST, fh)
        with open(os.path.join(SYS_ADDON, "rules.json"), "w") as fh:
            json.dump(OLD_RULES, fh)
    if owner == "administrator":
        chown_tree(SYS_ADDON, 0, 0, 0o755, 0o644)
    else:
        chown_tree(SYS_ADDON, UID, GID, 0o755, 0o644)


PAGE = b"""<!doctype html><meta charset=utf-8><title>probe</title><body><pre id=r>wait</pre><script>
(async () => {
  const r = {ua: navigator.userAgent, platform: navigator.platform};
  const d = navigator.userAgentData;
  r.uach_platform = d ? d.platform : "none";
  await fetch("/ping/first", {cache: "no-store"});
  await new Promise(done => setTimeout(done, 3000));
  await fetch("/ping/later", {cache: "no-store"});
  await fetch("/report", {method: "POST", body: JSON.stringify(r)});
  document.getElementById("r").textContent = "reported";
})();
</script>"""

seen = {}
reports = []


class H(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        path = self.path.split("?")[0]
        seen.setdefault(path, []).append({k.lower(): v for k, v in self.headers.items()
                                          if k.lower() in ("user-agent", "sec-ch-ua-platform")})
        if path.startswith("/ping"):
            self.send_response(204)
            self.end_headers()
            return
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.end_headers()
        self.wfile.write(PAGE)

    def do_POST(self):
        n = int(self.headers.get("Content-Length") or 0)
        try:
            reports.append(json.loads(self.rfile.read(n).decode("utf-8", "replace")))
        except ValueError:
            reports.append({"broken": True})
        self.send_response(204)
        self.end_headers()

    def log_message(self, *a):
        pass


srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
port = srv.server_address[1]
threading.Thread(target=srv.serve_forever, daemon=True).start()

counter = [0]


def stop(proc):
    for sig in (signal.SIGTERM, signal.SIGKILL):
        try:
            os.killpg(proc.pid, sig)
        except ProcessLookupError:
            break
        try:
            proc.wait(timeout=10)
            break
        except subprocess.TimeoutExpired:
            continue


def run(label, kind, owner):
    """Start the browser as the ordinary user; return True when the add-on worked."""
    put_addon(kind, owner)
    seen.clear()
    reports.clear()
    counter[0] += 1
    profile = os.path.join(HOME, "profile-%d" % counter[0])
    cmd = ["setpriv", "--reuid=%d" % UID, "--regid=%d" % GID, "--clear-groups",
           "env", "HOME=" + HOME, "USER=" + USER, "LOGNAME=" + USER,
           "/usr/bin/chromium", "--headless=new", "--no-sandbox", "--disable-gpu", "--no-first-run",
           "--enable-logging=stderr", "--user-data-dir=" + profile, "http://127.0.0.1:%d/" % port]
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, start_new_session=True)
    deadline = time.time() + 90
    while time.time() < deadline and not reports and proc.poll() is None:
        time.sleep(0.5)
    time.sleep(1)
    stop(proc)
    try:
        _, err = proc.communicate(timeout=20)
    except subprocess.TimeoutExpired:
        err = ""
    print("--- " + label)
    page = reports[0] if reports else None
    later = (seen.get("/ping/later") or [{}])[-1]
    first_nav = (seen.get("/") or [{}])[0]
    ping_first = (seen.get("/ping/first") or [{}])[0]
    if page is None:
        print("   the page did not report (browser exit status %s)" % proc.returncode)
    else:
        print("   page: platform = %s | userAgentData.platform = %s" % (page.get("platform"), page.get("uach_platform")))
    print("   the request for the page      carried:", first_nav.get("sec-ch-ua-platform"), "|", (first_nav.get("user-agent") or "")[:70])
    print("   a request at once after it    carried:", ping_first.get("sec-ch-ua-platform"))
    print("   a request three seconds later carried:", later.get("sec-ch-ua-platform"))
    lines = [l.strip() for l in (err or "").splitlines() if re.search(r"(?i)extension|ruleset|declarative|rules", l)]
    for l in lines[:6]:
        print("   browser says:", l[:230])
    worked = page is not None and page.get("uach_platform") == "Windows" and later.get("sec-ch-ua-platform") == '"Windows"'
    print("   => the add-on %s" % ("WORKED" if worked else "DID NOT WORK"))
    return worked


# --- our start-up file, and the add-on, in the browser's own places
os.makedirs("/etc/chromium.d", exist_ok=True)
had_line = os.path.exists(SYS_LINE)
shutil.copy(SRC_LINE, SYS_LINE)
os.chmod(SYS_LINE, 0o644)
had_addon = os.path.exists(SYS_ADDON)
try:
    print("=== the add-on, started by an ordinary user")
    shipped = run("shipped: the add-on of this tree, its folder belonging to the administrator", "shipped", "administrator")
    old_ro = run("old-ro: the add-on of 0.2.2 (the rule in a file), its folder belonging to the administrator", "old", "administrator")
    old_rw = run("old-rw: the add-on of 0.2.2, its folder belonging to the user", "old", "user")
finally:
    shutil.rmtree(SYS_ADDON, ignore_errors=True)
    if not had_line:
        os.remove(SYS_LINE)

print()
print("=== what this shows")
control_ok = old_rw and not old_ro
if old_rw and not old_ro:
    print("control: the old add-on works only where its folder can be written - the fault of 0.2.2 is seen")
elif not old_rw:
    print("control: the old add-on does not work even where its folder can be written")
else:
    print("control: the old add-on works for an ordinary user here, so the fault of 0.2.2 is not what this check sees")
if not shipped:
    print("FAIL: the add-on of this tree does not work for an ordinary user, its folder belonging to the administrator")
    sys.exit(1)
if not control_ok:
    print("CANNOT JUDGE: the add-on of this tree works, but this check cannot see the fault it is meant to catch")
    sys.exit(2)
print("PASS: the add-on of this tree works for an ordinary user, its folder belonging to the administrator, and the fault of 0.2.2 is seen in the control")
sys.exit(0)
PYEOF
