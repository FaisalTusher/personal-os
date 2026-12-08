#!/usr/bin/env python3
"""Start a Personal OS image in a virtual PC (QEMU) and report what happens.

Usage: sudo python3 image/boot-test.py IMAGE.iso OUTPUT-FOLDER

Two starts, each with 4 GB of memory and two processor cores:
  uefi   UEFI with Secure Boot switched on and Microsoft's keys, the image
         started from its own boot loader, exactly as a real PC would
  bios   an old-style BIOS start

For each one it waits for the desktop (it recognises the panel's "Apps" button
by its colour), opens a terminal with the desktop's own keyboard shortcut, types
one command, and that command runs the checks in GUEST_SCRIPT inside the
running system: who is logged in, which desktop programs run, memory use, the
security audit, the update servers, the browser, the app sandbox, and whether
the installer opens. The second start also adds Google Chrome with
personal-os-add-chrome. The answers come back over the virtual serial port and
are printed. Pictures of the screen are saved in OUTPUT-FOLDER, and a rough
text version of each is printed.

If a start never reaches the desktop, the image is started once more with its
messages sent to the serial port, and the last of them are printed.

Exit status: 0 everything expected was seen, 1 something was not, 2 usage.

Needs qemu-system-x86 and ovmf (and xorriso for the extra start after a
failure). Written for the cloud build, where it runs after the image is made;
it works on any Linux PC that has those.
"""

import os
import re
import shutil
import socket
import struct
import subprocess
import sys
import time
import zlib

OVMF = "/usr/share/OVMF"
BUTTON = (59, 110, 165)      # the "Apps" button of the panel (#3b6ea5)
BACKGROUND = (30, 36, 48)    # desktop background and panel (#1e2430)

GUEST_SCRIPT = r"""# Nothing here may touch the terminal it was started from: a program that
# does so from under "timeout" is stopped by the kernel and never finishes.
exec </dev/null >/dev/ttyS0 2>&1
echo PERSONAL-OS-TEST-BEGIN
WITH_CHROME=@CHROME@
PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin
RT=/run/user/$(id -u user 2>/dev/null)
wb=$(pgrep -x waybar | head -n 1)
env_of() {
  [ -n "$wb" ] || return 0
  tr '\0' '\n' <"/proc/$wb/environ" | sed -n "s/^$1=//p" | head -n 1
}
X=$(env_of DISPLAY)
W=$(env_of WAYLAND_DISPLAY)
asuser() {
  runuser -u user -- env HOME=/home/user USER=user LOGNAME=user \
    PATH=/usr/local/bin:/usr/bin:/bin DISPLAY="${X:-:0}" \
    WAYLAND_DISPLAY="${W:-wayland-0}" XDG_RUNTIME_DIR="$RT" \
    DBUS_SESSION_BUS_ADDRESS="unix:path=$RT/bus" "$@"
}
echo "kernel: $(uname -r)  firmware: $([ -d /sys/firmware/efi ] && echo uefi || echo bios)"
echo "command line: $(cat /proc/cmdline)"
echo "user: $(id user 2>&1)"
sb=$(od -An -tu1 -j4 -N1 /sys/firmware/efi/efivars/SecureBoot-8be4df61-93ca-11d2-aa0d-00e098032b8c 2>/dev/null | tr -d ' ')
case $sb in 1) sbt=on ;; 0) sbt=off ;; *) sbt="not known" ;; esac
echo "secure boot: $sbt  lockdown: $(cat /sys/kernel/security/lockdown 2>&1)"
for p in labwc waybar swaybg swayidle lxpolkit Xwayland foot pipewire wireplumber; do
  echo "running $p: $(pgrep -c -x "$p")"
done
echo "desktop belongs to: $(ps -o user= -o tty= -C labwc | tr -s ' ' | head -n 1)  display: ${X:-none}"
echo "system state: $(systemctl is-system-running 2>&1)"
systemctl --failed --no-legend --plain 2>&1 | head -n 8 | sed 's/^/failed unit: /'
echo "start-up: $(systemd-analyze 2>&1 | head -n 1)"
free -m | sed -n 2,3p | sed 's/^/memory (MB) /'
ps -eo rss,comm --sort=-rss | head -n 7 | tail -n 6 | sed 's/^/biggest: /'
swapon --show --noheadings 2>&1 | head -n 2 | sed 's/^/swap: /'
echo "network: $(nmcli -t -f STATE general 2>&1)  $(ip -br addr 2>/dev/null | grep -v '^lo' | head -n 1 | tr -s ' ')"
echo "keyboard: $(grep XKBLAYOUT /etc/default/keyboard 2>&1)  locale: $(head -n 1 /etc/default/locale 2>&1)"
echo "packages: $(dpkg-query -W 2>/dev/null | wc -l)  root file system: $(df -h / | tail -n 1 | tr -s ' ')"
echo "--- errors in the system journal (at most 12)"
journalctl -b -p 3 --no-pager -o cat 2>&1 | head -n 12
echo "--- messages from the desktop (at most 8)"
journalctl -b -t labwc --no-pager -o cat 2>&1 | tail -n 8
echo "--- audit (everything that is not a PASS)"
personal-os-audit 2>&1 | grep -v '^PASS'
echo "--- update servers"
n=0
while :; do
  n=$((n + 1))
  timeout 180 apt-get update >/tmp/apt.log 2>&1
  rc=$?
  if [ "$rc" -eq 0 ] || [ "$n" -ge 3 ]; then break; fi
  sleep 10
done
echo "apt-get update: exit status $rc after $n tries"
grep -E '^(Err|W:|E:)' /tmp/apt.log | head -n 6
echo "--- browser"
echo "chromium: $(asuser chromium --version 2>&1 | head -n 1)"
echo "chromium page: $(asuser timeout 120 chromium --headless --disable-gpu --dump-dom 'data:text/html,<p>page-ok</p>' 2>/dev/null | head -c 200)"
echo "--- app sandbox"
echo "sandbox: $(asuser personal-os-sandbox --no-network -- sh -c 'echo inside-ok; [ -e /home/user/.config ] && echo sees-home; [ -r /etc/shadow ] && echo sees-shadow; exit 0' 2>&1 | tr '\n' ' ')"
echo "--- may the administrator open a window? (what the installer needs)"
echo "before: $(DISPLAY="${X:-:0}" xhost 2>&1 | head -n 1)"
asuser xhost +si:localuser:root >/dev/null 2>&1
echo "after: $(DISPLAY="${X:-:0}" xhost 2>&1 | head -n 1)"
asuser xhost -si:localuser:root >/dev/null 2>&1
echo "--- installer"
setsid runuser -u user -- env HOME=/home/user USER=user LOGNAME=user \
  PATH=/usr/local/bin:/usr/bin:/bin DISPLAY="${X:-:0}" \
  WAYLAND_DISPLAY="${W:-wayland-0}" XDG_RUNTIME_DIR="$RT" \
  personal-os-install </dev/null >/tmp/install.log 2>&1 &
i=0
while [ "$i" -lt 60 ] && ! pgrep -x calamares >/dev/null; do sleep 1; i=$((i + 1)); done
sleep 15
echo "running calamares: $(pgrep -c -x calamares)"
head -n 5 /tmp/install.log | sed 's/^/installer says: /'
grep -E 'ERROR|FATAL|WARNING' /root/.cache/calamares/session.log 2>/dev/null | head -n 12 | cut -c 1-220 | sed 's/^/installer log: /'
if [ "$WITH_CHROME" = yes ]; then
  echo "--- Google Chrome add-on"
  timeout 900 personal-os-add-chrome --yes >/tmp/chrome.log 2>&1
  echo "add-chrome: exit status $?"
  tail -n 6 /tmp/chrome.log | cut -c 1-220 | sed 's/^/add-chrome says: /'
  echo "chrome: $(asuser google-chrome --version 2>&1 | head -n 1)"
  echo "chrome page: $(asuser timeout 120 google-chrome --headless --disable-gpu --dump-dom 'data:text/html,<p>page-ok</p>' 2>/dev/null | head -c 200)"
  personal-os-add-chrome --check 2>&1 | tail -n 4 | cut -c 1-220 | sed 's/^/add-chrome check: /'
  free -m | sed -n 2p | sed 's/^/memory (MB) afterwards /'
fi
echo "screen locked: $(pgrep -c -x swaylock)"
echo PERSONAL-OS-TEST-END
exit 0
"""

KEYS = {" ": "spc", "-": "minus", "/": "slash", ".": "dot", "\n": "ret"}


def guest_script(with_chrome):
    return GUEST_SCRIPT.replace("@CHROME@", "yes" if with_chrome else "no")


def keyname(ch):
    if ch in KEYS:
        return KEYS[ch]
    if ch.isdigit() or ("a" <= ch <= "z"):
        return ch
    if "A" <= ch <= "Z":
        return "shift-" + ch.lower()
    raise ValueError("no key for %r" % ch)


def esc(path):
    """a file name as QEMU wants it inside an option (commas doubled)"""
    return path.replace(",", ",,")


class Machine:
    """One running virtual PC. mode: "uefi", "bios", or a (kernel, initrd, words) tuple."""

    def __init__(self, name, iso, out, mode, script=""):
        self.name, self.out = name, out
        self.mon_path = os.path.join(out, name + ".monitor")
        self.serial = os.path.join(out, name + "-serial.txt")
        disk = os.path.join(out, name + "-checks.img")
        with open(disk, "wb") as fh:
            data = script.encode()
            fh.write(data + b"\n" * (65536 - len(data)))
        accel = "kvm:tcg" if os.access("/dev/kvm", os.R_OK | os.W_OK) else "tcg"
        cmd = ["qemu-system-x86_64", "-name", name, "-m", "4096", "-smp", "2", "-cpu", "max",
               "-display", "none", "-vga", "std", "-nic", "user,model=virtio-net-pci",
               "-drive", "if=none,id=cd,media=cdrom,readonly=on,format=raw,file=" + esc(iso),
               # With -kernel, QEMU itself takes the first place in the boot order.
               "-device", "ide-cd,drive=cd" + (",bootindex=0" if mode in ("uefi", "bios") else ""),
               "-drive", "if=virtio,format=raw,readonly=on,file=" + esc(disk),
               "-serial", "file:" + esc(self.serial),
               "-monitor", "unix:%s,server=on,wait=off" % esc(self.mon_path)]
        if mode == "uefi":
            vars_copy = os.path.join(out, name + "-vars.fd")
            shutil.copy(os.path.join(OVMF, "OVMF_VARS_4M.ms.fd"), vars_copy)
            cmd += ["-machine", "q35,smm=on,accel=" + accel,
                    "-global", "driver=cfi.pflash01,property=secure,value=on",
                    "-drive", "if=pflash,format=raw,unit=0,readonly=on,file=%s/OVMF_CODE_4M.secboot.fd" % OVMF,
                    "-drive", "if=pflash,format=raw,unit=1,file=" + esc(vars_copy)]
        else:
            cmd += ["-machine", "q35,accel=" + accel]
            if mode != "bios":
                kernel, initrd, words = mode
                cmd += ["-kernel", kernel, "-initrd", initrd, "-append", words]
        self.proc = subprocess.Popen(cmd, stdin=subprocess.DEVNULL)
        self.sock = None
        for _ in range(100):
            time.sleep(0.2)
            try:
                self.sock = socket.socket(socket.AF_UNIX)
                self.sock.connect(self.mon_path)
                break
            except OSError:
                self.sock = None
        if self.sock is None:
            raise RuntimeError("QEMU did not start")
        self._read()
        self.kvm = "enabled" in self.command("info kvm")

    def _read(self):
        self.sock.settimeout(15)
        data = b""
        try:
            while not data.endswith(b"(qemu) "):
                chunk = self.sock.recv(4096)
                if not chunk:
                    break
                data += chunk
        except socket.timeout:
            pass
        return data.decode(errors="replace")

    def command(self, text):
        self.sock.sendall(text.encode() + b"\n")
        return self._read()

    def key(self, name):
        self.command("sendkey " + name)
        time.sleep(0.12)

    def type(self, text):
        for ch in text:
            self.key(keyname(ch))

    def screen(self, label):
        """-> (width, height, pixels) of the screen now; also saved as a picture"""
        ppm = os.path.join(self.out, "%s-%s.ppm" % (self.name, label))
        if os.path.exists(ppm):
            os.remove(ppm)
        self.command("screendump " + ppm)
        for _ in range(50):
            if os.path.exists(ppm) and os.path.getsize(ppm) > 20:
                break
            time.sleep(0.1)
        try:
            with open(ppm, "rb") as fh:
                raw = fh.read()
            os.remove(ppm)
        except OSError:
            return 0, 0, b""
        width, height, pixels = read_ppm(raw)
        if not width:
            return 0, 0, b""
        save_png(os.path.join(self.out, "%s-%s.png" % (self.name, label)), width, height, pixels)
        return width, height, pixels

    def serial_text(self):
        try:
            with open(self.serial, errors="replace") as fh:
                return fh.read().replace("\r", "")
        except OSError:
            return ""

    def stop(self):
        try:
            self.sock.sendall(b"quit\n")
        except OSError:
            pass
        try:
            self.proc.wait(timeout=20)
        except subprocess.TimeoutExpired:
            self.proc.kill()


def read_ppm(raw):
    """-> (width, height, pixels) of a binary PPM picture, or (0, 0, b"")"""
    # Exactly one white-space byte follows the header; the picture's own first
    # bytes may look like white space too and must not be swallowed.
    head = re.match(rb"P6\s+(\d+)\s+(\d+)\s+(\d+)\s", raw)
    if not head:
        return 0, 0, b""
    width, height = int(head.group(1)), int(head.group(2))
    pixels = raw[head.end():]
    if len(pixels) < width * height * 3:
        return 0, 0, b""
    return width, height, pixels


def save_png(path, width, height, pixels):
    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)
    rows = b"".join(b"\0" + pixels[y * width * 3:(y + 1) * width * 3] for y in range(height))
    with open(path, "wb") as fh:
        fh.write(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
                 + chunk(b"IDAT", zlib.compress(rows, 9)) + chunk(b"IEND", b""))


def near(pixel, colour, slack=14):
    return all(abs(a - b) <= slack for a, b in zip(pixel, colour))


def pixel(width, pixels, x, y):
    i = (y * width + x) * 3
    return tuple(pixels[i:i + 3])


def desktop_is_up(width, height, pixels):
    """Is the panel's "Apps" button in the bottom left corner?"""
    if width < 200 or height < 200:
        return False
    hits = 0
    for y in range(height - 40, height - 2, 2):
        for x in range(0, 100, 2):
            if near(pixel(width, pixels, x, y), BUTTON):
                hits += 1
    return hits > 60


def plain_background(width, height, pixels):
    """-> how many of nine spots spread over the desktop have exactly its colour"""
    if not width:
        return 0
    spots = [(int(width * fx), int((height - 40) * fy)) for fx in (0.1, 0.5, 0.9) for fy in (0.1, 0.5, 0.9)]
    return sum(near(pixel(width, pixels, x, y), BACKGROUND, 3) for x, y in spots)


def changed(before, after):
    """-> the share (0..1) of the screen that differs between two pictures"""
    if not before[0] or before[:2] != after[:2]:
        return 1.0
    width, height = before[:2]
    total = differ = 0
    for y in range(0, height, 8):
        for x in range(0, width, 8):
            total += 1
            i = (y * width + x) * 3
            differ += before[2][i:i + 3] != after[2][i:i + 3]
    return differ / total


def sketch(width, height, pixels, columns=100, rows=32):
    """A rough text picture of the screen: enough to tell a desktop from a boot menu."""
    if not width:
        return "(no picture)"
    lines = []
    for row in range(rows):
        y = min(height - 1, int((row + 0.5) * height / rows))
        line = ""
        for col in range(columns):
            p = pixel(width, pixels, min(width - 1, int((col + 0.5) * width / columns)), y)
            light = sum(p) / 3
            if near(p, BUTTON):
                line += "A"
            elif near(p, BACKGROUND, 3):
                line += "."
            elif light < 12:
                line += " "
            elif light > 200:
                line += "#"
            elif light < 70:
                line += "-"
            elif light < 140:
                line += "+"
            else:
                line += "="
        lines.append(line.rstrip())
    return "\n".join(lines)


def show(title, shot):
    print("%s, %dx%d (. desktop colour, A panel button, blank black, - + = # darker to lighter):"
          % (title, shot[0], shot[1]))
    print(sketch(*shot), flush=True)


def judge(report, uefi, with_chrome, finished):
    """-> the list of things in a report from inside the system that are not as expected"""
    problems = []
    if not finished:
        problems.append("the checks inside the system did not finish")
    for wanted in ("running labwc: 1", "running waybar: 1", "uid=1000(user)",
                   "desktop belongs to: user tty1", "apt-get update: exit status 0",
                   "sandbox: inside-ok"):
        if wanted not in report:
            problems.append("not seen: " + wanted)
    lines = report.splitlines()

    def page_shown(browser):
        return any(line.startswith(browser + " page: ") and "<p>page-ok</p>" in line for line in lines)

    if not page_shown("chromium"):
        problems.append("Chromium did not show a test page")
    if "sees-" in report:
        problems.append("the app sandbox showed files it should hide")
    if uefi and "secure boot: on" not in report:
        problems.append("Secure Boot is not on inside the system")
    for line in lines:
        if line.startswith("FAIL"):
            problems.append("audit: " + " ".join(line.split()))
        if line.startswith("failed unit:"):
            problems.append(" ".join(line.split()[:3]))
    if "running calamares: 1" not in report:
        problems.append("the installer did not open")
    if "screen locked: 0" not in report:
        problems.append("the live session locked its screen, and its password is public")
    if with_chrome:
        if "add-chrome: exit status 0" not in report:
            problems.append("not seen: add-chrome: exit status 0")
        if not page_shown("chrome"):
            problems.append("Google Chrome did not show a test page")
    return problems


def run(name, iso, out, with_chrome):
    """-> (problems, reached_desktop)"""
    uefi = name == "uefi"
    print("\n=== BOOT TEST %s ===" % name, flush=True)
    # Without KVM everything takes several times longer, so the Chrome part is
    # left out there to stay inside the time the cloud build allows.
    with_chrome = with_chrome and os.access("/dev/kvm", os.R_OK | os.W_OK)
    machine = Machine(name, iso, out, name, guest_script(with_chrome))
    try:
        slow = 1 if machine.kvm else 4
        print("hardware help for the virtual PC (KVM): %s" % ("yes" if machine.kvm else "NO, so this is slow"))
        print("Google Chrome add-on tried in this start: %s" % ("yes" if with_chrome else "no"))
        start = time.time()
        up = False
        shot = (0, 0, b"")
        while time.time() - start < 300 * slow:
            time.sleep(5)
            if time.time() - start < 90 * slow:
                machine.key("ret")          # choose the first entry of the boot menu
            shot = machine.screen("starting")
            if desktop_is_up(*shot):
                up = True
                break
        print("desktop seen: %s after %d seconds" % ("yes" if up else "NO", time.time() - start), flush=True)
        if not up:
            show("the screen at the end", shot)
            return ["the desktop did not appear"], False
        time.sleep(6 * slow)
        desktop = machine.screen("desktop")
        show("the desktop", desktop)
        plain = plain_background(*desktop)      # the mouse pointer may cover one spot
        print("desktop background: %d of 9 spots have the plain colour" % plain, flush=True)
        opened = False
        for _ in range(2):
            machine.key("meta_l-ret")       # the desktop's shortcut for a terminal
            waited = 0
            while waited < 40 * slow and not opened:
                time.sleep(2)
                waited += 2
                opened = changed(desktop, machine.screen("terminal")) > 0.05
            if opened:
                break
        if not opened:
            show("the screen at the end", machine.screen("terminal"))
            return ["no terminal opened with the Windows key + Enter shortcut"], True
        time.sleep(3 * slow)
        machine.type("sudo sh /dev/vda\n")
        text = ""
        waited = 0
        while waited < (420 + (900 if with_chrome else 0)) * slow:
            time.sleep(5)
            waited += 5
            text = machine.serial_text()
            if "PERSONAL-OS-TEST-END" in text:
                break
        time.sleep(3)
        shot = machine.screen("end")
        show("the screen at the end", shot)
        if "PERSONAL-OS-TEST-BEGIN" not in text:
            return ["the checks inside the system did not start (terminal or keyboard?)"], True
        report = text.split("PERSONAL-OS-TEST-BEGIN", 1)[1].split("PERSONAL-OS-TEST-END", 1)[0].strip()
        print("--- report from inside the running system")
        print(report, flush=True)
        problems = judge(report, uefi, with_chrome, "PERSONAL-OS-TEST-END" in text)
        if plain < 8:
            problems.append("the desktop background is not one plain colour")
        return problems, True
    finally:
        machine.stop()


def look_closer(iso, out):
    """After a failed start: start the image's kernel directly, with its messages on
    the serial port, and print the last of them."""
    print("\n=== A CLOSER LOOK: the same image, with the system's messages shown ===", flush=True)
    if not shutil.which("xorriso"):
        print("xorriso is not installed, so this was skipped")
        return
    files = os.path.join(out, "from-image")
    os.makedirs(files, exist_ok=True)

    def take(inside):
        to = os.path.join(files, os.path.basename(inside))
        done = subprocess.run(["xorriso", "-osirrox", "on", "-indev", iso, "-extract", inside, to],
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)
        return to if done.returncode == 0 and os.path.exists(to) else None

    try:
        menu = take("/boot/grub/grub.cfg")
        text = ""
        if menu:
            with open(menu, errors="replace") as fh:
                text = fh.read()
        entry = re.search(r"^\s*linux\s+(\S+)\s+(.*)$", text, re.M)
        ramdisk = re.search(r"^\s*initrd\s+(\S+)", text, re.M)
        if not entry or not ramdisk:
            print("could not read the image's boot menu")
            return
        kernel, initrd = take(entry.group(1)), take(ramdisk.group(1))
        if not kernel or not initrd:
            print("could not take the kernel out of the image")
            return
        words = entry.group(2).strip() + " console=tty0 console=ttyS0"
        print("kernel words: " + words, flush=True)
        machine = Machine("closer", iso, out, (kernel, initrd, words))
        try:
            slow = 1 if machine.kvm else 4
            start = time.time()
            up = False
            shot = (0, 0, b"")
            while time.time() - start < 240 * slow and not up:
                time.sleep(5)
                shot = machine.screen("starting")
                up = desktop_is_up(*shot)
            print("desktop seen: %s after %d seconds" % ("yes" if up else "NO", time.time() - start))
            show("the screen at the end", shot)
            lines = re.sub(r"\x1b\[[0-9;?]*[A-Za-z]", "", machine.serial_text()).splitlines()
            print("--- the last messages of the system")
            print("\n".join(line[:200] for line in lines[-70:]), flush=True)
        finally:
            machine.stop()
    finally:
        shutil.rmtree(files, ignore_errors=True)


def main():
    if len(sys.argv) != 3 or not os.path.isfile(sys.argv[1]):
        print(__doc__.split("\n\n")[1], file=sys.stderr)
        return 2
    iso, out = os.path.abspath(sys.argv[1]), os.path.abspath(sys.argv[2])
    os.makedirs(out, exist_ok=True)
    failed = 0
    never_up = False
    for name, with_chrome in (("uefi", False), ("bios", True)):
        try:
            problems, up = run(name, iso, out, with_chrome)
        except Exception as error:            # report and go on with the other start
            problems, up = ["the test itself broke: %r" % (error,)], True
        never_up = never_up or not up
        for problem in problems:
            print("PROBLEM (%s): %s" % (name, problem), flush=True)
        print("RESULT %s: %s" % (name, "ok" if not problems else "%d problem(s)" % len(problems)), flush=True)
        failed += bool(problems)
    if never_up:
        try:
            look_closer(iso, out)
        except Exception as error:
            print("the closer look itself broke: %r" % (error,))
    for leftover in os.listdir(out):
        if leftover.endswith((".monitor", ".fd", ".img")):
            os.remove(os.path.join(out, leftover))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
