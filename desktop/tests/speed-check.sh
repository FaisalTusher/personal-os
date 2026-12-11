#!/bin/sh
# speed-check.sh - what does the desktop cost on a computer without a graphics card (a virtual PC), and what helps?
#
#   sh desktop/tests/speed-check.sh [--out DIR]
#
# A person who works for a while in a virtual PC sees the computer get slow. A virtual PC has no graphics card:
# everything is drawn by the processor, by the desktop program (labwc) and by the web browser. This check measures
# what that costs, with the real programs of Debian 13 and the real Google Chrome (put on this system by
# personal-os-add-chrome), on a computer that has no graphics card either:
#
#   for each way of drawing of the desktop program (WLR_RENDERER: pixman = the processor draws directly;
#   gles2 = the processor imitates a graphics card) and for each way of starting Chrome (as it is, without the
#   graphics card it cannot use, with the "low end device" mode), it opens a page that keeps moving and says, for
#   15 seconds, how much of a processor the browser and the desktop program used and how much memory the
#   browser holds (PSS: shared memory counted once).
#
# Needs: labwc, dbus-run-session, python3, python3-pil, grim, Chrome, and the right to make a user: run it as the
# administrator in a throw-away system (the CI recipe desktop-check.yml does). It judges nothing: it prints what
# it finds, so that the defaults of Personal OS can be chosen from numbers.
# Exit status: 0 = the measurements were made; 2 = this check could not run.
set -u

HERE=$(cd "$(dirname "$0")" && pwd)
REPO=$(cd "$HERE/../.." && pwd)
OUT=${OUT:-}
[ "${1:-}" = "--out" ] && OUT=$2
[ -n "$OUT" ] || OUT=$(mktemp -d)
mkdir -p "$OUT"
if [ "$(id -u)" != 0 ]; then echo "speed-check: run this as the administrator, in a throw-away system" >&2; exit 2; fi
for tool in labwc dbus-run-session python3 setpriv grim; do
  command -v "$tool" >/dev/null 2>&1 || { echo "speed-check: $tool is needed" >&2; exit 2; }
done

if ! command -v google-chrome-stable >/dev/null 2>&1; then
  echo "=== Google Chrome, put on this system by personal-os-add-chrome"
  sh "$REPO/launcher/bin/personal-os-add-chrome" --yes 2>&1 | tail -n 5
fi
command -v google-chrome-stable >/dev/null 2>&1 || { echo "speed-check: Chrome did not get installed" >&2; exit 2; }
dpkg-query -W -f='browser: ${Package} ${Version}\n' google-chrome-stable
echo "processors: $(nproc); labwc: $(labwc --version 2>&1 | head -n 1)"
echo "processor: $(sed -n 's/^model name[[:space:]]*: //p' /proc/cpuinfo | head -n 1)"

exec /usr/bin/python3 - "$OUT" <<'PYEOF'
import glob, http.server, os, pwd, shutil, signal, subprocess, sys, threading, time

out = sys.argv[1]
USER = "tester"
if subprocess.run(["id", USER], capture_output=True).returncode != 0:
    subprocess.run(["useradd", "-m", "-s", "/bin/sh", USER], check=True)
pw = pwd.getpwnam(USER)
UID, GID, HOME = pw.pw_uid, pw.pw_gid, pw.pw_dir
RUN = "/run/user/%d" % UID
os.makedirs(RUN, exist_ok=True)
os.chown(RUN, UID, GID)
os.chmod(RUN, 0o700)
TICK = os.sysconf("SC_CLK_TCK")
NCPU = os.cpu_count() or 1

PAGE = b"""<!doctype html><meta charset=utf-8><title>moving</title>
<style>
 html,body{margin:0;background:#101a2a;overflow:hidden;color:#eee;font:16px sans-serif}
 @keyframes spin{to{transform:rotate(360deg)}}
 .b{position:absolute;width:220px;height:220px;border-radius:30px;background:linear-gradient(135deg,#6cc6ff,#f1d28a);
    animation:spin 5s linear infinite;box-shadow:0 10px 40px rgba(0,0,0,.5)}
 #list{position:absolute;right:20px;top:0;width:300px}
 #list div{padding:10px;margin:6px;background:#1c2a42;border-radius:8px;box-shadow:0 2px 8px rgba(0,0,0,.4)}
</style>
<div class=b style="left:60px;top:60px"></div><div class=b style="left:360px;top:120px;animation-duration:7s"></div>
<canvas id=c width=900 height=420 style="position:absolute;left:30px;top:300px"></canvas>
<div id=list></div>
<script>
 var l=document.getElementById('list');for(var i=0;i<60;i++){var d=document.createElement('div');d.textContent='Row '+i+' - the quick brown fox';l.appendChild(d);}
 var y=0;function scroll(){y=(y+1.5)%1200;l.style.transform='translateY('+(-y)+'px)';requestAnimationFrame(scroll);}scroll();
 var c=document.getElementById('c').getContext('2d'),P=[];for(var i=0;i<160;i++)P.push({x:Math.random()*900,y:Math.random()*420,vx:Math.random()*4-2,vy:Math.random()*4-2});
 function draw(){c.fillStyle='rgba(16,26,42,.25)';c.fillRect(0,0,900,420);c.fillStyle='#8fd0ff';
  for(var p of P){p.x=(p.x+p.vx+900)%900;p.y=(p.y+p.vy+420)%420;c.beginPath();c.arc(p.x,p.y,5,0,6.3);c.fill();}
  requestAnimationFrame(draw);}draw();
 fetch('/ready');
</script>"""

state = {"ready": False}


class H(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path.startswith("/ready"):
            state["ready"] = True
            self.send_response(204)
            self.end_headers()
            return
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.end_headers()
        self.wfile.write(PAGE)

    def log_message(self, *a):
        pass


srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
port = srv.server_address[1]
threading.Thread(target=srv.serve_forever, daemon=True).start()


def session_pids(sid):
    pids = []
    for path in glob.glob("/proc/[0-9]*/stat"):
        try:
            with open(path) as fh:
                raw = fh.read()
        except OSError:
            continue
        rest = raw[raw.rindex(")") + 2:].split()
        # rest[0] = state, [1] = ppid, [2] = pgrp, [3] = session
        if int(rest[3]) == sid:
            pids.append(int(path.split("/")[2]))
    return pids


def ticks(pids):
    total = 0
    for pid in pids:
        try:
            with open("/proc/%d/stat" % pid) as fh:
                raw = fh.read()
        except OSError:
            continue
        rest = raw[raw.rindex(")") + 2:].split()
        total += int(rest[11]) + int(rest[12])
    return total


def pss_mb(pids):
    kb = 0
    for pid in pids:
        try:
            with open("/proc/%d/smaps_rollup" % pid) as fh:
                for line in fh:
                    if line.startswith("Pss:"):
                        kb += int(line.split()[1])
        except OSError:
            continue
    return kb / 1024.0


def kill_session(sid):
    for sig in (signal.SIGTERM, signal.SIGKILL):
        for pid in session_pids(sid):
            try:
                os.kill(pid, sig)
            except OSError:
                pass
        time.sleep(1.5)


def as_user(cmd, env_extra, log):
    env = {"HOME": HOME, "USER": USER, "LOGNAME": USER, "PATH": "/usr/sbin:/usr/bin:/sbin:/bin", "XDG_RUNTIME_DIR": RUN,
           "LANG": "C.UTF-8"}
    env.update(env_extra)
    full = ["setpriv", "--reuid=%d" % UID, "--regid=%d" % GID, "--clear-groups", "env", "-i"] + \
           ["%s=%s" % kv for kv in env.items()] + cmd
    return subprocess.Popen(full, stdout=open(log, "wb"), stderr=subprocess.STDOUT, start_new_session=True)


def window(seconds, labwc_pids, browser_pids):
    t0 = time.time()
    a_l, a_b = ticks(labwc_pids), ticks(browser_pids)
    time.sleep(seconds)
    dt = time.time() - t0
    b_l, b_b = ticks(labwc_pids), ticks(browser_pids)
    return (100.0 * (b_l - a_l) / TICK / dt, 100.0 * (b_b - a_b) / TICK / dt)


rows = []
print("the page keeps moving: two turning boxes, a list that scrolls, 160 points on a canvas")
VARIANTS = [
    ("as it is", []),
    ("no graphics card (--disable-gpu)", ["--disable-gpu"]),
    ("no graphics card, low end mode", ["--disable-gpu", "--enable-low-end-device-mode"]),
]
for renderer in ("pixman", "gles2"):
    shutil.rmtree(os.path.join(HOME, ".config/labwc"), ignore_errors=True)
    for name in os.listdir(RUN):
        try:
            os.remove(os.path.join(RUN, name))
        except OSError:
            pass
    log = os.path.join(out, "labwc-%s.log" % renderer)
    comp = as_user(["dbus-run-session", "--", "labwc"],
                   {"WLR_BACKENDS": "headless", "WLR_RENDERER": renderer, "WLR_LIBINPUT_NO_DEVICES": "1",
                    "WLR_HEADLESS_OUTPUTS": "1", "XDG_SESSION_TYPE": "wayland"}, log)
    deadline = time.time() + 30
    while time.time() < deadline and not os.path.exists(os.path.join(RUN, "wayland-0")) and comp.poll() is None:
        time.sleep(0.5)
    if not os.path.exists(os.path.join(RUN, "wayland-0")):
        print("--- the desktop program with %s: it did not start (status %s)" % (renderer, comp.poll()))
        try:
            print("    " + open(log, errors="replace").read()[-400:].replace("\n", "\n    "))
        except OSError:
            pass
        kill_session(comp.pid)
        continue
    time.sleep(2)
    labwc_pids = [p for p in session_pids(comp.pid)]
    idle_l, _ = window(10, labwc_pids, [])
    print("--- the desktop program with %s: %d processes, alone for 10 seconds: %.1f %% of a processor" % (renderer, len(labwc_pids), idle_l))
    for label, flags in VARIANTS:
        state["ready"] = False
        profile = os.path.join(HOME, "profile-%s-%d" % (renderer, len(rows)))
        blog = os.path.join(out, "chrome-%s-%d.log" % (renderer, len(rows)))
        br = as_user(["google-chrome-stable", "--no-sandbox", "--disable-dev-shm-usage", "--no-first-run",
                      "--no-default-browser-check", "--ozone-platform=wayland", "--user-data-dir=" + profile] + flags +
                     ["http://127.0.0.1:%d/" % port],
                     {"WAYLAND_DISPLAY": "wayland-0", "XDG_SESSION_TYPE": "wayland"}, blog)
        deadline = time.time() + 40
        while time.time() < deadline and not state["ready"] and br.poll() is None:
            time.sleep(0.5)
        if not state["ready"]:
            print("    %-36s the page did not load (status %s)" % (label, br.poll()))
            kill_session(br.pid)
            continue
        time.sleep(6)
        b_pids = session_pids(br.pid)
        cpu_l, cpu_b = window(15, session_pids(comp.pid), b_pids)
        mem = pss_mb(session_pids(br.pid))
        shot = os.path.join(out, "page-%s-%d.png" % (renderer, len(rows)))
        subprocess.run(["setpriv", "--reuid=%d" % UID, "--regid=%d" % GID, "--clear-groups", "env", "XDG_RUNTIME_DIR=" + RUN,
                        "WAYLAND_DISPLAY=wayland-0", "grim", shot], capture_output=True)
        print("    %-36s browser %5.1f %%, desktop program %5.1f %%, together %5.1f %% of a processor (of %d); browser memory %4.0f MB in %d processes"
              % (label, cpu_b, cpu_l, cpu_b + cpu_l, NCPU * 100, mem, len(session_pids(br.pid))))
        rows.append((renderer, label, cpu_b, cpu_l, mem))
        kill_session(br.pid)
        shutil.rmtree(profile, ignore_errors=True)
    kill_session(comp.pid)

print()
print("=== what this shows (one processor is 100 %%; this computer has %d)" % NCPU)
for renderer, label, cpu_b, cpu_l, mem in rows:
    print("  desktop drawing %-7s | browser: %-34s | %5.1f %% + %5.1f %% | %4.0f MB" % (renderer, label, cpu_b, cpu_l, mem))
sys.exit(0)
PYEOF
