#!/bin/sh
# chrome-addon-check.sh - how can a web site be told "this is a PC" in Google Chrome, the way it is in Chromium?
#
#   sh desktop/tests/chrome-addon-check.sh [--out DIR]
#
# In Chromium the User-Agent line comes from a start-up file and the rest (what the page asks the browser, and the
# "client hint" that names the platform in each request) from a small add-on that the start-up program loads with
# --load-extension. Google's own builds of Chrome stopped listening to --load-extension in version 137, so that road
# is closed there. This check finds out, with the real Chrome from Google's own package source, installed with the
# real personal-os-add-chrome, which roads are open to an ordinary user. It starts Chrome in a headless window,
# as an ordinary user with a new profile, once for each way, and asks the page (what does the browser say about
# itself?) and a small web server (what does a request carry?):
#
#   ua-only        only the User-Agent line (--user-agent), nothing else
#   flag           the add-on by --load-extension
#   flag+feature   the same, with --disable-features=DisableLoadExtensionCommandLineSwitch
#   policy-file    the add-on packed as a .crx and named in the policy ExtensionInstallForcelist, its update
#                  file and the .crx being files of the administrator
#   settings-file  the same through the policy ExtensionSettings (installation_mode force_installed)
#   policy-http    the same, the update file served by a web server on this computer (shows whether the
#                  policy itself works when the file: address does not)
#   external       the add-on as an "external extension" file in /opt/google/chrome/extensions
#
# The last two runs are the way Personal OS does it: personal-os-browser-install --addon-only packs the add-on and names
# it in /opt/google/chrome/extensions, and personal-os-browser starts Chrome (twice, with the same profile). For each run
# the check also prints what Chrome wrote down about the add-on in the profile's Preferences (its state, and whether it
# was switched off until somebody agrees).
#
# It also reports what Chrome's own package leaves behind (its files, the settings it reads, and what its daily
# job does to the package source that personal-os-add-chrome wrote).
#
# Needs: python3, openssl, ca-certificates, and the right to make a user: run it as the administrator in a
# throw-away system (the CI recipe desktop-check.yml does). Nothing is judged yet: it prints what it finds.
# Exit status: 0 = Chrome was installed and every start was tried; 2 = this check could not run.
set -u

HERE=$(cd "$(dirname "$0")" && pwd)
REPO=$(cd "$HERE/../.." && pwd)
INC=$REPO/image/config/includes.chroot
OUT=${OUT:-}
[ "${1:-}" = "--out" ] && OUT=$2
[ -n "$OUT" ] || OUT=$(mktemp -d)
mkdir -p "$OUT"
if [ "$(id -u)" != 0 ]; then echo "chrome-addon-check: run this as the administrator, in a throw-away system" >&2; exit 2; fi
command -v openssl >/dev/null 2>&1 || { echo "chrome-addon-check: openssl is not installed" >&2; exit 2; }
command -v python3 >/dev/null 2>&1 || { echo "chrome-addon-check: python3 is not installed" >&2; exit 2; }
ADDON=$INC/usr/share/chromium/extensions/personal-os-platform
[ -d "$ADDON" ] || { echo "chrome-addon-check: the add-on is not in this tree" >&2; exit 2; }

echo "=== Google Chrome, put on this system by personal-os-add-chrome"
if ! command -v google-chrome-stable >/dev/null 2>&1; then
  sh "$REPO/launcher/bin/personal-os-add-chrome" --yes 2>&1 | tail -n 40
fi
command -v google-chrome-stable >/dev/null 2>&1 || { echo "chrome-addon-check: Chrome did not get installed"; exit 2; }
dpkg-query -W -f='browser: ${Package} ${Version}\n' google-chrome-stable 2>&1
google-chrome-stable --version 2>&1 | head -n 2

echo "=== what Chrome's package leaves in the system"
echo "--- the start program"
ls -la /usr/bin/google-chrome-stable /opt/google/chrome/google-chrome 2>&1
echo "--- /opt/google/chrome (names only)"
ls /opt/google/chrome 2>&1 | head -n 60
echo "--- files with a name that says preferences, policy or default"
dpkg -L google-chrome-stable 2>/dev/null | grep -Ei 'prefer|polic|default|cron|desktop|extensions' | head -n 40
echo "--- /etc/default/google-chrome"
cat /etc/default/google-chrome 2>&1 | head -n 20
echo "--- the package sources now"
ls -la /etc/apt/sources.list.d 2>&1
echo "--- personal-os-add-chrome --check"
sh "$REPO/launcher/bin/personal-os-add-chrome" --check 2>&1 | head -n 20
echo "--- Chrome's daily job, run by hand"
if [ -x /etc/cron.daily/google-chrome ]; then
  /etc/cron.daily/google-chrome 2>&1 | head -n 20
  echo "(status $?)"
else
  echo "there is no /etc/cron.daily/google-chrome"
fi
ls -la /etc/apt/sources.list.d 2>&1
sh "$REPO/launcher/bin/personal-os-add-chrome" --check 2>&1 | head -n 20
echo "--- would apt complain about the sources?"
apt-get update 2>&1 | grep -Ei 'google|configured multiple|^W:|^E:' | head -n 10

exec /usr/bin/python3 - "$ADDON" "$OUT" "$REPO" <<'PYEOF'
import hashlib, http.server, json, os, pwd, re, shutil, signal, struct, subprocess, sys, threading, time, zipfile

addon_src, out, repo = sys.argv[1], sys.argv[2], sys.argv[3]
USER = "tester"
BROWSER = "/usr/bin/google-chrome-stable"
POLICY_DIR = "/etc/opt/chrome/policies/managed"
POLICY_FILE = os.path.join(POLICY_DIR, "personal-os-check.json")
SHARE = "/usr/share/personal-os/chrome"
EXTERNAL_DIR = "/opt/google/chrome/extensions"
SYS_ADDON = "/usr/share/personal-os/chrome-addon"

if subprocess.run(["id", USER], capture_output=True).returncode != 0:
    subprocess.run(["useradd", "-m", "-s", "/bin/sh", USER], check=True)
pw = pwd.getpwnam(USER)
UID, GID, HOME = pw.pw_uid, pw.pw_gid, pw.pw_dir

version = subprocess.run(["dpkg-query", "-W", "-f=${Version}", "google-chrome-stable"], capture_output=True, text=True).stdout
major = version.split(".")[0]
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/%s.0.0.0 Safari/537.36" % major
print("the user: %s (uid %d); Chrome %s; the line: %s" % (USER, UID, version, UA))


# ---- a .crx (version 3) from a folder, with a key made for this check only
def varint(n):
    b = bytearray()
    while True:
        low = n & 0x7F
        n >>= 7
        if n:
            b.append(low | 0x80)
        else:
            b.append(low)
            return bytes(b)


def field(number, data):
    return varint((number << 3) | 2) + varint(len(data)) + data


def pack_crx(folder, crx_path):
    work = os.path.join("/tmp", "crx-work")
    shutil.rmtree(work, ignore_errors=True)
    os.makedirs(work)
    key = os.path.join(work, "key.pem")
    subprocess.run(["openssl", "genrsa", "-out", key, "2048"], check=True, capture_output=True)
    der = subprocess.run(["openssl", "rsa", "-in", key, "-pubout", "-outform", "DER"], check=True, capture_output=True).stdout
    zpath = os.path.join(work, "a.zip")
    with zipfile.ZipFile(zpath, "w", zipfile.ZIP_DEFLATED) as z:
        for name in sorted(os.listdir(folder)):
            info = zipfile.ZipInfo(name, (2026, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o644 << 16
            with open(os.path.join(folder, name), "rb") as fh:
                z.writestr(info, fh.read())
    with open(zpath, "rb") as fh:
        archive = fh.read()
    crx_id = hashlib.sha256(der).digest()[:16]
    signed = field(1, crx_id)
    material = b"CRX3 SignedData\x00" + struct.pack("<I", len(signed)) + signed + archive
    sigfile = os.path.join(work, "material")
    with open(sigfile, "wb") as fh:
        fh.write(material)
    sig = subprocess.run(["openssl", "dgst", "-sha256", "-sign", key, sigfile], check=True, capture_output=True).stdout
    proof = field(1, der) + field(2, sig)
    header = field(2, proof) + field(10000, signed)
    with open(crx_path, "wb") as fh:
        fh.write(b"Cr24" + struct.pack("<II", 3, len(header)) + header + archive)
    shutil.rmtree(work, ignore_errors=True)
    return "".join(chr(ord("a") + (b >> 4)) + chr(ord("a") + (b & 15)) for b in crx_id)


# ---- the probe page and the server that sees the requests
PAGE = b"""<!doctype html><meta charset=utf-8><title>probe</title><body><pre id=r>wait</pre><script>
(async () => {
  const n = new URLSearchParams(location.search).get("n") || "1";
  const r = {n: n, ua: navigator.userAgent, platform: navigator.platform};
  const d = navigator.userAgentData;
  r.uach_platform = d ? d.platform : "none";
  await fetch("/ping/" + n + "-now", {cache: "no-store"});
  if (n === "1") {
    await new Promise(done => setTimeout(done, 9000));
    await fetch("/report", {method: "POST", body: JSON.stringify(r)});
    location.href = "/?n=2";
    return;
  }
  await new Promise(done => setTimeout(done, 3000));
  await fetch("/ping/" + n + "-later", {cache: "no-store"});
  await fetch("/report", {method: "POST", body: JSON.stringify(r)});
  document.getElementById("r").textContent = "reported";
})();
</script>"""

seen = {}
reports = []
served = {}


class H(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        path = self.path.split("?")[0]
        key = path + ("?" + self.path.split("?")[1] if "?" in self.path else "")
        seen.setdefault(key if path == "/" else path, []).append(
            {k.lower(): v for k, v in self.headers.items() if k.lower() in ("user-agent", "sec-ch-ua-platform")})
        if path.startswith("/ping"):
            self.send_response(204)
            self.end_headers()
            return
        if path in served:
            body, ctype = served[path]
            self.send_response(200)
            self.send_header("Content-Type", ctype)
            self.end_headers()
            self.wfile.write(body)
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


def run(label, args, note="", program=BROWSER, profile=None):
    """Start Chrome (or the program that starts it) as the ordinary user with these words; print what the page and
    the server saw, and what Chrome wrote down about the add-on."""
    seen.clear()
    reports.clear()
    counter[0] += 1
    profile = profile or os.path.join(HOME, "profile-%d" % counter[0])
    cmd = ["setpriv", "--reuid=%d" % UID, "--regid=%d" % GID, "--clear-groups",
           "env", "HOME=" + HOME, "USER=" + USER, "LOGNAME=" + USER,
           program, "--headless=new", "--no-sandbox", "--disable-gpu", "--disable-dev-shm-usage", "--no-first-run",
           "--no-default-browser-check", "--enable-logging=stderr", "--user-data-dir=" + profile] + args + \
          ["http://127.0.0.1:%d/?n=1" % port]
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, start_new_session=True)
    deadline = time.time() + 75
    while time.time() < deadline and len(reports) < 2 and proc.poll() is None:
        time.sleep(0.5)
    time.sleep(1)
    stop(proc)
    try:
        _, err = proc.communicate(timeout=20)
    except subprocess.TimeoutExpired:
        err = ""
    print("--- " + label + (" (" + note + ")" if note else ""))
    first = next((r for r in reports if r.get("n") == "1"), None)
    second = next((r for r in reports if r.get("n") == "2"), None)
    nav1 = (seen.get("/?n=1") or [{}])[0]
    later = (seen.get("/ping/2-later") or [{}])[-1]
    now2 = (seen.get("/ping/2-now") or [{}])[-1]
    for name, rep in (("first page", first), ("second page", second)):
        if rep is None:
            print("   %s: no report (browser exit status %s)" % (name, proc.returncode))
        else:
            print("   %s: platform = %s | userAgentData.platform = %s | the line says %s"
                  % (name, rep.get("platform"), rep.get("uach_platform"), "Windows" if "Windows" in rep.get("ua", "") else rep.get("ua", "")[:40]))
    print("   the request for the first page: %s | %s" % (nav1.get("sec-ch-ua-platform"), (nav1.get("user-agent") or "")[:60]))
    print("   second page, a request at once: %s; three seconds later: %s" % (now2.get("sec-ch-ua-platform"), later.get("sec-ch-ua-platform")))
    lines = [l.strip() for l in (err or "").splitlines() if re.search(r"(?i)extension|crx|policy|force|install", l)]
    for l in lines[:8]:
        print("   browser says:", l[:240])
    try:
        with open(os.path.join(profile, "Default", "Preferences"), encoding="utf-8") as fh:
            saved = json.load(fh)
        for found_id, record in sorted(saved.get("extensions", {}).get("settings", {}).items()):
            if (record.get("manifest") or {}).get("name") == "PC platform":
                print("   Chrome wrote down: %s %s" % (found_id, json.dumps({k: v for k, v in record.items() if k != "manifest"})[:700]))
    except (OSError, ValueError):
        print("   (no Preferences file to read)")
    full = second is not None and second.get("uach_platform") == "Windows" and later.get("sec-ch-ua-platform") == '"Windows"'
    line_only = second is not None and "Windows" in second.get("ua", "")
    print("   => %s" % ("THE ADD-ON WORKED" if full else ("only the User-Agent line says Windows" if line_only else "the line does not say Windows either")))
    return full


def clean():
    shutil.rmtree(POLICY_DIR, ignore_errors=True)
    shutil.rmtree(SHARE, ignore_errors=True)
    shutil.rmtree(SYS_ADDON, ignore_errors=True)
    if os.path.isdir(EXTERNAL_DIR):
        for name in os.listdir(EXTERNAL_DIR):
            if name.endswith(".json") and name != "":
                try:
                    with open(os.path.join(EXTERNAL_DIR, name)) as fh:
                        if "personal-os" in fh.read():
                            os.remove(os.path.join(EXTERNAL_DIR, name))
                except OSError:
                    pass


def put_policy(data):
    os.makedirs(POLICY_DIR, exist_ok=True)
    os.chmod(POLICY_DIR, 0o755)
    with open(POLICY_FILE, "w") as fh:
        json.dump(data, fh)
    os.chmod(POLICY_FILE, 0o644)


def put_addon_folder():
    os.makedirs(os.path.dirname(SYS_ADDON), exist_ok=True)
    shutil.copytree(addon_src, SYS_ADDON)
    os.system("chmod -R go+rX,go-w %s" % SYS_ADDON)


results = {}
try:
    clean()
    print("=== Chrome, started by an ordinary user, one way after the other")
    ua = ["--user-agent=" + UA]
    results["ua-only"] = run("ua-only: only the User-Agent line", ua)

    put_addon_folder()
    results["flag"] = run("flag: the add-on by --load-extension", ua + ["--load-extension=" + SYS_ADDON])
    results["flag+feature"] = run("flag+feature: --load-extension and --disable-features=DisableLoadExtensionCommandLineSwitch",
                                  ua + ["--load-extension=" + SYS_ADDON, "--disable-features=DisableLoadExtensionCommandLineSwitch"])

    os.makedirs(SHARE, exist_ok=True)
    crx = os.path.join(SHARE, "personal-os-platform.crx")
    ext_id = pack_crx(addon_src, crx)
    os.chmod(SHARE, 0o755)
    os.chmod(crx, 0o644)
    print("the packed add-on has the name (id) %s, %d bytes" % (ext_id, os.path.getsize(crx)))
    xml = ("<?xml version='1.0' encoding='UTF-8'?>\n<gupdate xmlns='http://www.google.com/update2/response' protocol='2.0'>\n"
           "  <app appid='%s'>\n    <updatecheck codebase='file://%s' version='1.1' />\n  </app>\n</gupdate>\n" % (ext_id, crx))
    upd = os.path.join(SHARE, "update.xml")
    with open(upd, "w") as fh:
        fh.write(xml)
    os.chmod(upd, 0o644)

    put_policy({"ExtensionInstallForcelist": ["%s;file://%s" % (ext_id, upd)]})
    results["policy-file"] = run("policy-file: ExtensionInstallForcelist, a file: address", ua)

    put_policy({"ExtensionSettings": {ext_id: {"installation_mode": "force_installed", "update_url": "file://" + upd}}})
    results["settings-file"] = run("settings-file: ExtensionSettings, force_installed, a file: address", ua)

    with open(crx, "rb") as fh:
        crx_bytes = fh.read()
    served["/personal-os-platform.crx"] = (crx_bytes, "application/x-chrome-extension")
    served["/update.xml"] = (("<?xml version='1.0' encoding='UTF-8'?>\n<gupdate xmlns='http://www.google.com/update2/response' protocol='2.0'>\n"
                              "  <app appid='%s'>\n    <updatecheck codebase='http://127.0.0.1:%d/personal-os-platform.crx' version='1.1' />\n  </app>\n</gupdate>\n"
                              % (ext_id, port)).encode(), "text/xml")
    put_policy({"ExtensionInstallForcelist": ["%s;http://127.0.0.1:%d/update.xml" % (ext_id, port)]})
    results["policy-http"] = run("policy-http: ExtensionInstallForcelist, an http: address on this computer", ua)
    shutil.rmtree(POLICY_DIR, ignore_errors=True)

    os.makedirs(EXTERNAL_DIR, exist_ok=True)
    with open(os.path.join(EXTERNAL_DIR, ext_id + ".json"), "w") as fh:
        json.dump({"external_crx": crx, "external_version": "1.1", "personal-os": True}, fh)
    results["external"] = run("external: a file in /opt/google/chrome/extensions", ua)

    # ---- the way Personal OS does it: the files that ship. The administrator's program packs the add-on and names it in
    # /opt/google/chrome/extensions; the start program starts Chrome with the line that names the kind of computer.
    clean()
    shutil.rmtree("/var/lib/personal-os", ignore_errors=True)
    shutil.rmtree("/usr/share/personal-os/chrome", ignore_errors=True)
    os.makedirs("/usr/share/chromium/extensions", exist_ok=True)
    shutil.rmtree("/usr/share/chromium/extensions/personal-os-platform", ignore_errors=True)
    shutil.copytree(addon_src, "/usr/share/chromium/extensions/personal-os-platform")
    os.makedirs("/etc/chromium.d", exist_ok=True)
    shutil.copy(os.path.join(repo, "image/config/includes.chroot/etc/chromium.d/personal-os-windows"), "/etc/chromium.d/personal-os-windows")
    for tool in ("personal-os-browser", "personal-os-browser-install"):
        shutil.copy(os.path.join(repo, "launcher/bin", tool), "/usr/local/bin/" + tool)
        os.chmod("/usr/local/bin/" + tool, 0o755)
    print("--- personal-os-browser-install --addon-only")
    done = subprocess.run(["/usr/local/bin/personal-os-browser-install", "--addon-only"], capture_output=True, text=True)
    print("   status %d; %s %s" % (done.returncode, done.stdout.strip(), done.stderr.strip()))
    for folder in ("/opt/google/chrome/extensions", "/usr/share/personal-os/chrome", "/var/lib/personal-os"):
        print("   %s: %s" % (folder, " ".join(sorted(os.listdir(folder))) if os.path.isdir(folder) else "(not there)"))
    for name in sorted(os.listdir(EXTERNAL_DIR)) if os.path.isdir(EXTERNAL_DIR) else []:
        if name.endswith(".json"):
            with open(os.path.join(EXTERNAL_DIR, name)) as fh:
                print("   %s: %s" % (name, fh.read().replace("\n", " ")))
    same_profile = os.path.join(HOME, "profile-personal-os")
    results["personal-os"] = run("personal-os: the shipped files, started by personal-os-browser", [], program="/usr/local/bin/personal-os-browser",
                                 profile=same_profile)
    results["personal-os-again"] = run("personal-os: the same profile started a second time", [], program="/usr/local/bin/personal-os-browser",
                                       profile=same_profile)
    print("--- what personal-os-browser --which says now: %s" % subprocess.run(["/usr/local/bin/personal-os-browser", "--which"], capture_output=True, text=True).stdout.strip())
finally:
    clean()
    shutil.rmtree(os.path.join(HOME), ignore_errors=True) if False else None

print()
print("=== what this shows")
for name, ok in results.items():
    print("  %-14s %s" % (name, "the add-on worked" if ok else "the add-on did not work"))
sys.exit(0)
PYEOF
