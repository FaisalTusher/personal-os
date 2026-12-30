#!/usr/bin/env python3
"""Start a Personal OS image in a virtual PC (QEMU) and report what happens.

Usage: sudo python3 image/boot-test.py IMAGE.iso OUTPUT-FOLDER

Two starts, each with 4 GB of memory and two processor cores:
  uefi   UEFI with Secure Boot switched on and Microsoft's keys, the image
         started from its own boot loader, exactly as a real PC would
  bios   an old-style BIOS start

For each one it waits for the desktop (it recognises the round button at
the left end of the bar along the bottom, or the top of a strip at the side, by its colours), opens a terminal with the desktop's own keyboard shortcut, types
one command, and that command runs the checks in GUEST_SCRIPT inside the
running system: who is logged in, which desktop programs run, memory use, the
security audit, the update servers, the browser, the app sandbox, and whether
the installer opens. The second start also adds Google Chrome with
personal-os-add-chrome. The answers come back over the virtual serial port and
are printed. Pictures of the screen are saved in OUTPUT-FOLDER, and a rough
text version of each is printed.

If a start never reaches the desktop, the image is started once more with its
messages sent to the serial port, and the last of them are printed.

Then come two install tests, each on an empty 24 GB disk: "install" on a UEFI
PC with Secure Boot, and "install-bios" on an older PC. The image's own
installer is started from the live session and operated like a person would,
by reading its window (with tesseract) and clicking and typing: the default
answers, the installer's page for drives (on the UEFI PC the switch for a
separate drive D: is pressed, on the older PC the disk is left whole as drive
C:), one account. The PC restarts from the disk, the test logs in at the text
prompt, waits for the desktop and checks the installed system from inside: that
the live session's user, automatic login, password-free sudo and the installer
are gone, the first-start hardening ran, what the installation left on the
disk (the table, the drives, their sizes, where /home is), the audit, updates,
browser and sandbox. Only the UEFI installation goes on to the longer tests of
the screen lock, the apps and the rest; the older PC's is read for the layout
and the report.

The environment variable BOOT_TESTS can name the parts to run, for example
BOOT_TESTS="install" (default: "uefi bios install install-bios").

Exit status: 0 everything expected was seen, 1 something was not, 2 usage.

Needs qemu-system-x86 and ovmf, tesseract-ocr for the install test, and
xorriso for the extra start after a failure. Written for the cloud build,
where it runs after the image is made; it works on any Linux PC that has those.
"""

import atexit
import base64
import glob
import hashlib
import itertools
import json
import os
import re
import shutil
import socket
import struct
import subprocess
import sys
import tempfile
import time
import zlib

OVMF = "/usr/share/OVMF"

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
for p in labwc waybar swaybg swayidle Xwayland foot pipewire wireplumber; do
  echo "running $p: $(pgrep -c -x "$p")"
done
echo "running the password prompt program: $(pgrep -c -x lxpolkit)"
echo "desktop belongs to: $(ps -o user= -o tty= -C labwc | tr -s ' ' | head -n 1)  display: ${X:-none}"
echo "system state: $(systemctl is-system-running 2>&1)"
systemctl --failed --no-legend --plain 2>&1 | head -n 8 | sed 's/^/failed unit: /'
echo "start-up: $(systemd-analyze 2>&1 | head -n 1)"
systemd-analyze blame 2>/dev/null | head -n 7 | tr -s ' ' | sed 's/^/start-up took longest in:/'
free -m | sed -n 2,3p | sed 's/^/memory (MB) /'
ps -eo rss,comm --sort=-rss | head -n 7 | tail -n 6 | sed 's/^/biggest: /'
swapon --show --noheadings 2>&1 | head -n 2 | sed 's/^/swap: /'
echo "network: $(nmcli -t -f STATE general 2>&1)  $(ip -br addr 2>/dev/null | grep -v '^lo' | head -n 1 | tr -s ' ')"
echo "keyboard: $(grep XKBLAYOUT /etc/default/keyboard 2>&1)  locale: $(head -n 1 /etc/default/locale 2>&1)"
echo "packages: $(dpkg-query -W 2>/dev/null | wc -l)  root file system: $(df -h / | tail -n 1 | tr -s ' ')"
echo "desktop pieces: $(dpkg-query -W -f='${Package}=${Version} ' labwc waybar fuzzel foot pcmanfm swaybg swaylock lxpolkit libgtk-3-0t64 libgtk2.0-0t64 qml6-module-qtquick qml-module-qtquick2 librsvg2-common adwaita-icon-theme hicolor-icon-theme gnome-themes-extra fonts-dejavu-core fonts-noto-core 2>/dev/null)"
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
@UPDATE_STATIC@echo "--- browser"
echo "chromium: $(asuser chromium --version 2>&1 | head -n 1)"
echo "chromium page: $(asuser timeout 120 chromium --headless --disable-gpu --dump-dom 'data:text/html,<p>page-ok</p>' 2>/dev/null | head -c 200)"
@WEB_LINES@@USB_LINES@@OSREL_LINES@@CMD_LINES@@MENU_LINES@echo "--- app sandbox"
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
grep -E 'ERROR|FATAL' /root/.cache/calamares/session.log 2>/dev/null | head -n 12 | cut -c 1-220 | sed 's/^/installer log: /'
grep -E 'WARNING' /root/.cache/calamares/session.log 2>/dev/null | head -n 12 | cut -c 1-220 | sed 's/^/installer log: /'
echo "--- start-up"
echo "what can draw a picture early: $(tr '\n' ';' < /proc/fb 2>/dev/null) drm: $(find /sys/class/drm -maxdepth 1 -name 'card*' -printf '%f ' 2>/dev/null)"
dmesg 2>/dev/null | grep -i -E 'simple-framebuffer|simpledrm|efifb|bochs|fbcon|fb0:' | head -n 8 | cut -c 1-170 | sed 's/^/kernel: /'
echo "start-up files on the stick: $(stat -c '%n %s' /run/live/medium/live/* 2>/dev/null | awk '{n=$1; sub(".*/", "", n); printf "%s=%dM ", n, $2/1048576}')"
echo "login manager: $(systemctl is-active greetd 2>&1); text login on the first console: $(systemctl is-active getty@tty1 2>&1)"
echo "text login rules: $(systemctl cat getty@tty1 2>/dev/null | grep -E '^(ExecStart|Type)=' | tr '\n' ' ' | cut -c 1-420)"
echo "text login is silent: the program is there $(test -x /usr/local/bin/personal-os-tty1-login && echo yes || echo no); logins are hushed $(test -e /etc/hushlogins && echo yes || echo no) (file of $(stat -c %s /etc/hushlogins 2>/dev/null) bytes); lines that print the kernel's name at a login: $(cat /etc/update-motd.d/* 2>/dev/null | grep -c uname); message of the day: $(stat -c %s /etc/motd 2>/dev/null) bytes"
lsinitramfs /run/live/medium/live/initrd.img >/tmp/initrd.list 2>/dev/null
echo "start-up files hold: our picture $(grep -c 'themes/personal-os/watermark.png' /tmp/initrd.list), drivers that should stay out $(grep -c -E 'drivers/gpu/drm/(amd|xe)/|/kvmgt\.ko|firmware/(xe|nvidia)/' /tmp/initrd.list); graphics drivers in all $(grep -c 'drivers/gpu/drm/.*\.ko' /tmp/initrd.list), early ones for Intel, Radeon and Nvidia $(grep -c -E 'drivers/gpu/drm/(i915|radeon|nouveau)/.*\.ko' /tmp/initrd.list)"
echo "start-up picture: $(systemctl is-active plymouth-start 2>&1); it stays until the next screen draws: $(systemctl cat plymouth-quit 2>/dev/null | grep -c 'retain-splash')"
journalctl -b -u plymouth-start -u plymouth-quit --no-pager -o cat 2>&1 | tail -n 4 | cut -c 1-200 | sed 's/^/start-up picture says: /'
echo "--- the rail: its own words about the open windows and about its parts"
# A second rail for a few seconds, telling everything it does. The one on
# screen was counted above and writes nothing down.
asuser timeout 8 waybar -l debug >/tmp/rail.log 2>&1
grep -E 'setting app_id to|app_id was replaced|Loaded icon|Unable to load icon|find icon' /tmp/rail.log | sed 's/^\[[^]]*\] \[[^]]*\] //' | sort -u | head -n 14 | cut -c 1-160 | sed 's/^/rail: /'
grep -E '^\[[^]]*\] \[(error|critical)\]|^\[[^]]*\] \[warning\] module ' /tmp/rail.log | sed 's/^\[[^]]*\] //' | sort -u | head -n 8 | cut -c 1-200 | sed 's/^/rail problem: /'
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
echo "--- small desktop programs: the screen's size, a picture of the screen, a song or a video playing"
asuser personal-os-screen list >/tmp/screen-list.json 2>/tmp/screen-list.err
rc=$?
echo "screen size program: exit status $rc; $(python3 -c 'import json, sys
try:
    data = json.load(open("/tmp/screen-list.json"))
    shown = [o for o in data["outputs"] if o["enabled"]]
    print("%d screen(s), the first now at %s (the screen itself asks for %s), offers %d size(s), says it is a virtual PC: %s" % (
        len(shown), shown[0]["current"], ",".join(m["size"] for m in shown[0]["sizes"] if m["preferred"]) or "nothing",
        len(shown[0]["sizes"]), data.get("virtual")))
except Exception as error:
    print("unreadable: %s" % error)' 2>&1 | head -n 1 | cut -c 1-260)"
head -n 3 /tmp/screen-list.err | cut -c 1-160 | sed 's/^/screen size program says: /'
asuser sh -c 'rm -rf /tmp/shots; PERSONAL_OS_SHOT_FOLDER=/tmp/shots personal-os-shot screen' >/tmp/shot.out 2>&1
rc=$?
shot=$(head -n 1 /tmp/shot.out)
echo "picture of the screen: exit status $rc; $(head -c 8 "$shot" 2>/dev/null | od -An -tx1 | tr -d ' \n'); $(stat -c %s "$shot" 2>/dev/null) bytes"
head -n 3 /tmp/shot.out | cut -c 1-160 | sed 's/^/picture program says: /'
asuser personal-os-idle playing
echo "locking while something plays, with nothing playing: exit status $? (1 means that nothing plays)"
echo "screen locked: $(pgrep -c -x swaylock)"
echo PERSONAL-OS-TEST-END
exit 0
"""

# The account the install test makes, and its password (a throw-away virtual PC).
TEST_USER = "tester"
TEST_PASSWORD = "Kv7-tpm4-Rzw9q"

# Used by the install test, twice: first in the live session, where it starts
# the installer and reports its progress while the test operates the window;
# then on the installed system, where it checks what the installation left.
INSTALL_SCRIPT = r"""exec </dev/null >/dev/ttyS0 2>&1
PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin
U=$(id -nu 1000 2>/dev/null)
RT=/run/user/1000
wb=$(pgrep -x waybar | head -n 1)
env_of() {
  [ -n "$wb" ] || return 0
  tr '\0' '\n' <"/proc/$wb/environ" | sed -n "s/^$1=//p" | head -n 1
}
X=$(env_of DISPLAY)
W=$(env_of WAYLAND_DISPLAY)
asuser() {
  runuser -u "$U" -- env HOME="/home/$U" USER="$U" LOGNAME="$U" \
    PATH=/usr/local/bin:/usr/bin:/bin DISPLAY="${X:-:0}" \
    WAYLAND_DISPLAY="${W:-wayland-0}" XDG_RUNTIME_DIR="$RT" \
    DBUS_SESSION_BUS_ADDRESS="unix:path=$RT/bus" "$@"
}
if [ -e /var/tmp/personal-os-restart.marker ]; then
  # The second time this script runs on the installed system: after the restart that the first run asked for (see the end of this
  # script). It looks only at what the settings of before are now, and puts them back.
  # shellcheck source=/dev/null
  . /var/tmp/personal-os-restart.marker
  rm -f /var/tmp/personal-os-restart.marker
  echo PERSONAL-OS-AFTER-BEGIN
  echo "after the restart: the system has been up for $(cut -d. -f1 /proc/uptime) seconds"
  echo "after the restart, the look: lock after $(asuser personal-os-look get lock.timeout 2>&1 | head -n 1) minutes, pointer speed $(asuser personal-os-look get pointer.mouse.speed 2>&1 | head -n 1)"
  FB=/var/tmp/personal-os-fake-backlight
  if [ -d "$FB/fake_backlight" ]; then
    echo 100 >"$FB/fake_backlight/brightness"
    asuser env PERSONAL_OS_BACKLIGHT_DIR="$FB" personal-os-brightness restore >/tmp/restart-bright.out 2>&1
    echo "after the restart, the brightness (a made-up backlight): the firmware started it at 100; put back: exit status $?; says: $(head -n 1 /tmp/restart-bright.out | cut -c 1-100); it holds $(cat "$FB/fake_backlight/brightness")"
  else
    echo "after the restart, the brightness was not tried: the made-up backlight is gone"
  fi
  nmget() { nmcli -g "$1" connection show uuid "$NETID" 2>&1 | tr '\n' ' ' | sed 's/ *$//; s/^--$//'; }
  if [ -n "${NETID:-}" ]; then
    echo "after the restart, the cable connection as the system keeps it: method $(nmget ipv4.method), address '$(nmget ipv4.addresses)'; the computer has: $(ip -4 -o addr show dev "${NETDEV:-none}" scope global 2>/dev/null | awk '{print $4; exit}')"
    asuser timeout 120 personal-os-network set "$NETID" --ipv4 auto >/tmp/net-back.out 2>&1
    echo "the cable connection given back to the network: exit status $?; method $(nmget ipv4.method)"
  else
    echo "after the restart, the cable connection was not tried before the restart"
  fi
  echo "after the restart, the kinds of apps: $(personal-os-module list 2>&1 | tr '\n' ';')"
  echo "after the restart, the choices for updates: $(grep -v '^#' /etc/personal-os/update.conf 2>&1 | grep -v '^$' | tr '\n' ';' | cut -c 1-200)"
  echo "after the restart, the volume (said, not judged): $(asuser wpctl get-volume @DEFAULT_AUDIO_SINK@ 2>&1 | head -n 1 | cut -c 1-80)"
  asuser personal-os-look reset lock.timeout pointer.mouse.speed >/dev/null 2>&1
  rm -rf "$FB"
  echo PERSONAL-OS-AFTER-END
  # (the last words have to leave through the serial port before this ends)
  sleep 4
  echo
  sleep 1
  exit 0
fi
if grep -qw 'boot=live' /proc/cmdline; then
  echo PERSONAL-OS-INSTALL-BEGIN
  echo "disks: $(lsblk -dn -o NAME,SIZE,TYPE | tr -s ' ' | tr '\n' ';')"
  setsid runuser -u "$U" -- env HOME="/home/$U" USER="$U" LOGNAME="$U" \
    PATH=/usr/local/bin:/usr/bin:/bin DISPLAY="${X:-:0}" \
    WAYLAND_DISPLAY="${W:-wayland-0}" XDG_RUNTIME_DIR="$RT" \
    personal-os-install </dev/null >/tmp/install.log 2>&1 &
  LOG=/root/.cache/calamares/session.log
  seen=0
  t=0
  started=0
  told=0
  while [ "$t" -lt 3000 ]; do
    sleep 5
    t=$((t + 5))
    if pgrep -x calamares >/dev/null; then
      started=1
    elif [ "$started" = 1 ] || [ "$t" -ge 120 ]; then
      break
    fi
    if [ -r "$LOG" ]; then
      n=$(wc -l <"$LOG")
      if [ "$n" -gt "$seen" ]; then
        sed -n "$((seen + 1)),${n}p" "$LOG" | grep -E 'Starting job|ERROR|FATAL|[Ff]ailed' | grep -v smartctl | head -n 30 | cut -c 1-300 | sed 's/^/installer log: /'
        if [ "$told" = 0 ] && sed -n "$((seen + 1)),${n}p" "$LOG" | grep -q 'Installation failed'; then
          # Once: everything the installer wrote around its failure, and the
          # state of the disk and of the tools it uses.
          told=1
          echo "--- the installer's own messages around the failure"
          tail -n 70 "$LOG" | cut -c 1-2500
          echo "--- the disk now"
          lsblk -f /dev/sda 2>&1 | cut -c 1-160
          sfdisk -l /dev/sda 2>&1 | tail -n 8
          echo "mounted from it: $(grep -c '^/dev/sda' /proc/mounts)  holders: $(find /sys/block/sda/sda*/holders -mindepth 1 2>/dev/null | wc -l)"
          for c in sfdisk mkfs.ext4 mkfs.fat e2fsck e2label tune2fs partprobe partx blockdev udevadm wipefs dmsetup lvm cryptsetup mkswap btrfs xfs_repair; do
            printf '%s=%s ' "$c" "$(command -v "$c" || echo MISSING)"
          done
          echo
          dmesg | tail -n 12 | cut -c 1-200
          echo "--- end of that"
        fi
        seen=$n
      fi
    fi
  done
  echo "installer ended after $t seconds; still running: $(pgrep -c -x calamares)"
  echo "the installer's words about its slide page: $(grep -i -c 'qml' "$LOG" 2>/dev/null)"
  grep -i 'qml' "$LOG" 2>/dev/null | grep -i -E 'error|warn|not installed|cannot|fail' | head -n 8 | cut -c 1-260 | sed 's/^/installer slide: /'
  head -n 5 /tmp/install.log | sed 's/^/installer says: /'
  tail -n 15 "$LOG" 2>/dev/null | cut -c 1-300 | sed 's/^/installer log end: /'
  echo PERSONAL-OS-INSTALL-END
  exit 0
fi
echo PERSONAL-OS-TEST-BEGIN
began=$(date +%s)
# The offer to add Google Chrome comes some time after the login (personal-os-browser --offer) and would open a window in
# the middle of the checks that read windows by picture; the answer "never" is kept first of all.
# shellcheck disable=SC2016  # $HOME is for the shell that is started here
asuser sh -c 'mkdir -p "$HOME/.config/personal-os" && echo never > "$HOME/.config/personal-os/browser-offer"'
echo "kernel: $(uname -r)  firmware: $([ -d /sys/firmware/efi ] && echo uefi || echo bios)"
echo "command line: $(cat /proc/cmdline)"
echo "started from: $(findmnt -no SOURCE,FSTYPE / | tr -s ' ')  live words on the command line: $(grep -c 'boot=live' /proc/cmdline)"
echo "drive layout: table $(lsblk -dno PTTYPE /dev/sda 2>&1 | head -n 1); mounts $(findmnt -rno TARGET,SOURCE,FSTYPE 2>/dev/null | grep ' /dev/sd' | tr '\n' ';')"
echo "drive sizes: $(lsblk -bnro NAME,SIZE /dev/sda 2>&1 | awk '{printf "%s=%s;", $1, $2}')"
echo "fstab entries: $(awk '$1 !~ /^#/ && NF >= 3 {printf "%s %s %s;", $1 ~ /^UUID=/ ? "uuid" : "other", $2, $3}' /etc/fstab 2>&1)"
# shellcheck disable=SC2016  # $HOME is for the shell that is started here
echo "the account's home is on: $(findmnt -T "/home/$U" -no SOURCE 2>&1 | head -n 1); a file can be written there: $(asuser sh -c 'echo ok > "$HOME/.drive-test" && cat "$HOME/.drive-test" && rm -f "$HOME/.drive-test"' 2>&1 | head -n 1)"
sb=$(od -An -tu1 -j4 -N1 /sys/firmware/efi/efivars/SecureBoot-8be4df61-93ca-11d2-aa0d-00e098032b8c 2>/dev/null | tr -d ' ')
case $sb in 1) sbt=on ;; 0) sbt=off ;; *) sbt="not known" ;; esac
echo "secure boot: $sbt  lockdown: $(cat /sys/kernel/security/lockdown 2>&1)"
echo "user: $(id "$U" 2>&1)"
echo "live user: $(id user 2>&1 | head -c 100)"
echo "administrator account: $(passwd -S root 2>&1 | cut -d' ' -f1-2)"
echo "sudo without a password: $(asuser sudo -n true 2>&1 | head -n 1)"
for p in live-boot live-boot-initramfs-tools live-config live-config-systemd live-tools user-setup calamares calamares-settings-debian x11-xserver-utils cpp-14-x86-64-linux-gnu; do
  echo "package $p: $(dpkg-query -W -f='${db:Status-Status}' "$p" 2>/dev/null || echo not-installed)"
done
echo "tools kept: $(for c in mkfs.ext4 e2fsck fsck.ext4 update-initramfs grub-install sfdisk; do command -v "$c" >/dev/null || printf 'MISSING:%s ' "$c"; done)."
echo "an automatic clean-up would remove: $(apt-get -s autoremove 2>/dev/null | sed -n 's/^Remv \([^ ]*\).*/\1/p' | tr '\n' ' ')."
echo "start-up files: $(stat -c '%n %s' /boot/vmlinuz-* /boot/initrd.img-* 2>/dev/null | awk '{n=$1; sub(".*/", "", n); printf "%s=%dM ", n, $2/1048576}')"
echo "boot menu settings: $(grep -h -E '^GRUB_(TIMEOUT|TIMEOUT_STYLE|DISTRIBUTOR|CMDLINE_LINUX_DEFAULT|TERMINAL_OUTPUT|DEFAULT)=' /etc/default/grub /etc/default/grub.d/*.cfg 2>/dev/null | tr '\n' ' ')"
echo "boot menu: $(grep -c '^menuentry\|^submenu' /boot/grub/grub.cfg 2>/dev/null) entries, the first: $(sed -n "s/^menuentry '\([^']*\)'.*/\1/p" /boot/grub/grub.cfg 2>/dev/null | head -n 1)"
echo "boot menu words on the black screen: $(grep -c -i -E '^[[:space:]]*echo[[:space:]].*(Loading|ramdisk)' /boot/grub/grub.cfg 2>/dev/null) lines that say Loading; lines with the base system's long name: $(grep -c 'GNU/Linux' /boot/grub/grub.cfg 2>/dev/null)"
echo "what can draw a picture early: $(tr '\n' ';' < /proc/fb 2>/dev/null) drm: $(find /sys/class/drm -maxdepth 1 -name 'card*' -printf '%f ' 2>/dev/null)"
echo "login manager: $(systemctl is-active greetd 2>&1); its screen still running: $(pgrep -c -f personal-os-greeter); text login on the first console: $(systemctl is-active getty@tty1 2>&1)"
journalctl -b -t personal-os-login --no-pager -o cat 2>&1 | tail -n 12 | cut -c 1-220 | sed 's/^/login screen: /'
journalctl -b -u greetd --no-pager -o cat 2>&1 | tail -n 6 | cut -c 1-220 | sed 's/^/login manager says: /'
echo "sessions: $(loginctl list-sessions --no-legend 2>&1 | tr -s ' ' | tr '\n' ';' | cut -c 1-300)"
: >/tmp/initrd.list
for ini in /boot/initrd.img-*; do
  [ -f "$ini" ] && lsinitramfs "$ini" >/tmp/initrd.list 2>/dev/null
done
echo "start-up files hold: our picture $(grep -c 'themes/personal-os/watermark.png' /tmp/initrd.list), drivers that should stay out $(grep -c -E 'drivers/gpu/drm/(amd|xe)/|/kvmgt\.ko|firmware/(xe|nvidia)/' /tmp/initrd.list); graphics drivers in all $(grep -c 'drivers/gpu/drm/.*\.ko' /tmp/initrd.list), early ones for Intel, Radeon and Nvidia $(grep -c -E 'drivers/gpu/drm/(i915|radeon|nouveau)/.*\.ko' /tmp/initrd.list)"
echo "start-up picture: $(systemctl is-active plymouth-start 2>&1); it stays until the next screen draws: $(systemctl cat plymouth-quit 2>/dev/null | grep -c 'retain-splash')"
journalctl -b -u plymouth-start -u plymouth-quit --no-pager -o cat 2>&1 | tail -n 4 | cut -c 1-200 | sed 's/^/start-up picture says: /'
echo "left of the installer's own libraries (Qt, KDE): $(dpkg-query -W -f='${db:Status-Status} ${Package}\n' 'libqt*' 'qml*' 'libkf*' 'libkpmcore*' 2>/dev/null | grep -c '^installed ')"
echo "first-start hardening: $(systemctl show -p Result --value personal-os-firstboot 2>&1) $(systemctl is-active personal-os-firstboot 2>&1); marker: $(cat /var/lib/personal-os/firstboot-done 2>&1 | head -c 40)"
journalctl -b -u personal-os-firstboot --no-pager -o cat 2>&1 | tail -n 14 | cut -c 1-220 | sed 's/^/first start: /'
# there FILE-OR-FOLDER...: the ones that exist, on one line
there() {
  for f in "$@"; do
    if [ -e "$f" ]; then printf '%s ' "$f"; fi
  done
}
echo "automatic login left over: $(there /etc/systemd/system/getty@*.d /etc/systemd/system/serial-getty@*.d /run/systemd/generator/getty@*.d)"
echo "sudo rules: $(find /etc/sudoers.d -mindepth 1 -maxdepth 1 -printf '%f ' 2>&1)"
echo "polkit rules: $(find /etc/polkit-1/rules.d /usr/share/polkit-1/rules.d -mindepth 1 -maxdepth 1 -printf '%f ' 2>/dev/null)"
echo "installer left over: $(there /usr/local/bin/personal-os-install /usr/bin/calamares /etc/calamares /usr/share/applications/personal-os-install.desktop)"
echo "installer in the menus: $(cat "/home/$U/.config/labwc/menu.xml" /etc/skel/.config/labwc/menu.xml 2>/dev/null | grep -c 'personal-os-install')"
echo "--- package sources"
cat /etc/apt/sources.list /etc/apt/sources.list.d/* 2>/dev/null | grep -v '^#' | grep -v '^$' | cut -c 1-160
echo "--- disks"
lsblk -o NAME,SIZE,FSTYPE,MOUNTPOINT 2>&1 | cut -c 1-100
grep -v '^#' /etc/fstab | grep -v '^$' | tr -s ' ' | cut -c 1-160 | sed 's/^/fstab: /'
echo "boot entries named debian: $(efibootmgr 2>/dev/null | grep -c -i debian); on the disk: $(find /boot/efi/EFI -mindepth 1 -maxdepth 2 -printf '%P ' 2>/dev/null)"
echo "host name: $(hostname)  machine id set: $([ -s /etc/machine-id ] && echo yes || echo no)"
for p in labwc waybar swaybg swayidle Xwayland foot pipewire wireplumber; do
  echo "running $p: $(pgrep -c -x "$p")"
done
echo "idle watcher: $(tr '\0' ' ' 2>/dev/null < "/proc/$(pgrep -x swayidle | head -n 1)/cmdline" | cut -c 1-200)"
echo "running the password prompt program: $(pgrep -c -x lxpolkit)"
echo "desktop belongs to: $(ps -o user= -o tty= -C labwc | tr -s ' ' | head -n 1)  display: ${X:-none}"
echo "system state: $(systemctl is-system-running 2>&1)"
systemctl --failed --no-legend --plain 2>&1 | head -n 8 | sed 's/^/failed unit: /'
echo "start-up: $(systemd-analyze 2>&1 | head -n 1)"
systemd-analyze blame 2>/dev/null | head -n 7 | tr -s ' ' | sed 's/^/start-up took longest in:/'
free -m | sed -n 2,3p | sed 's/^/memory (MB) /'
swapon --show --noheadings 2>&1 | head -n 2 | sed 's/^/swap: /'
echo "services: firewall=$(systemctl is-active nftables 2>&1) apparmor=$(systemctl is-active apparmor 2>&1) updates=$(systemctl is-enabled unattended-upgrades 2>&1) timers=$(systemctl is-active apt-daily.timer apt-daily-upgrade.timer 2>&1 | tr '\n' ' ')"
echo "network: $(nmcli -t -f STATE general 2>&1)"
echo "keyboard: $(grep XKBLAYOUT /etc/default/keyboard 2>&1)  locale: $(head -n 1 /etc/default/locale 2>&1)  time zone: $(cat /etc/timezone 2>/dev/null)"
echo "packages: $(dpkg-query -W 2>/dev/null | wc -l)  root file system: $(df -h / | tail -n 1 | tr -s ' ')"
echo "--- weight of the system (looked at, not judged)"
echo "installed size of all packages (MB): $(dpkg-query -W -f='${Installed-Size}\n' 2>/dev/null | awk '{s += $1} END {print int(s / 1024)}')"
echo "biggest packages (MB): $(dpkg-query -W -f='${Installed-Size}\t${Package}\n' 2>/dev/null | sort -rn | head -n 50 | awk '{printf "%d %s; ", $1 / 1024, $2}')"
echo "folders (MB): $(for d in /usr/lib /usr/share /usr/bin /usr/libexec /var /boot /opt /lib/firmware /lib/modules /usr/lib/x86_64-linux-gnu /usr/share/fonts /usr/share/icons /usr/share/locale /usr/lib/chromium /usr/share/zoneinfo /usr/share/i18n /var/lib/apt /var/lib/dpkg /var/cache; do [ -d "$d" ] && du -smx "$d" 2>/dev/null; done | awk '{printf "%s %d; ", $2, $1}')"
echo "services running: $(systemctl list-units --type=service --state=running --no-legend --plain 2>/dev/null | awk '{print $1}' | tr '\n' ' ')"
echo "timers: $(systemctl list-timers --no-legend --plain 2>/dev/null | awk '{print $(NF-1)}' | tr '\n' ' ')"
echo "processes: $(ps -e --no-headers | wc -l); biggest by memory of their own (MB, PSS): $(for p in /proc/[0-9]*; do [ -r "$p/smaps_rollup" ] || continue; printf '%s %s\n' "$(awk '/^Pss:/ {print $2}' "$p/smaps_rollup" 2>/dev/null)" "$(cat "$p/comm" 2>/dev/null)"; done | sort -rn | head -n 30 | awk '{printf "%d %s; ", $1 / 1024, $2}')"
echo "all processes together by name (MB, PSS): $(for p in /proc/[0-9]*; do [ -r "$p/smaps_rollup" ] || continue; printf '%s %s\n' "$(awk '/^Pss:/ {print $2}' "$p/smaps_rollup" 2>/dev/null)" "$(cat "$p/comm" 2>/dev/null)"; done | awk '{m[$2] += $1} END {for (k in m) printf "%d %s\n", m[k] / 1024, k}' | sort -rn | head -n 20 | tr '\n' ';')"
echo "why the compiler's parts are here (the installed packages that need them): $(apt-cache rdepends --installed cpp-14-x86-64-linux-gnu 2>&1 | tr '\n' ' ' | cut -c1-300)"
echo "further up from the compiler's parts: needing cpp-14: $(apt-cache rdepends --installed cpp-14 2>/dev/null | tail -n +3 | tr -s ' \n' ' ' | cut -c1-200); needing cpp: $(apt-cache rdepends --installed cpp 2>/dev/null | tail -n +3 | tr -s ' \n' ' ' | cut -c1-200); needing cpp-x86-64-linux-gnu: $(apt-cache rdepends --installed cpp-x86-64-linux-gnu 2>/dev/null | tail -n +3 | tr -s ' \n' ' ' | cut -c1-200); put there by hand (not by a dependency): $(apt-mark showmanual 2>/dev/null | grep -E '^(gcc|cpp|g\+\+|build-essential|make|dkms|linux-headers|x11-xserver-utils)' | tr '\n' ' ')"
echo "what holds the space in /var (MB): $(du -smx /var/cache/* /var/lib/apt/* /var/lib/dpkg/* /var/log/* 2>/dev/null | sort -rn | head -n 8 | awk '{printf "%s %d; ", $2, $1}')"
echo "translations by language (MB, the biggest): $(du -smx /usr/share/locale/* 2>/dev/null | sort -rn | head -n 6 | awk '{printf "%s %d; ", $2, $1}') number of languages: $(find /usr/share/locale -mindepth 1 -maxdepth 1 | wc -l)"
echo "what holds the space in /usr/lib/chromium (MB): $(du -smx /usr/lib/chromium/* 2>/dev/null | sort -rn | head -n 5 | awk '{printf "%s %d; ", $2, $1}')"
echo "kernel and start-up files (MB): $(du -smx /boot 2>/dev/null | cut -f1); $(find /boot -maxdepth 1 -type f -printf '%f %s\n' 2>/dev/null | awk '{printf "%s %d; ", $1, $2 / 1048576}')"
echo "--- errors in the system journal (at most 12)"
journalctl -b -p 3 --no-pager -o cat 2>&1 | head -n 12 | cut -c 1-220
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
@UPDATE_STATIC@@UPDATE_END_TO_END@echo "--- browser"
echo "chromium page: $(asuser timeout 120 chromium --headless --disable-gpu --dump-dom 'data:text/html,<p>page-ok</p>' 2>/dev/null | head -c 200)"
@WEB_LINES@echo "--- app sandbox"
# shellcheck disable=SC2016  # $HOME is for the shell inside the sandbox
echo "sandbox: $(asuser personal-os-sandbox --no-network -- sh -c 'echo inside-ok; [ -e "$HOME/.config" ] && echo sees-home; [ -r /etc/shadow ] && echo sees-shadow; exit 0' 2>&1 | tr '\n' ' ')"
echo "screen locked: $(pgrep -c -x swaylock) after $(($(date +%s) - began)) seconds of checks"
# Ask for administrator rights as the user, the way a desktop program does.
# The request waits for as long as the window that asks for the password is
# open; without such a window it is refused at once. The test's next picture
# shows the window. (The shell that asks has to stay: pkexec serves nobody
# whose parent process has gone. And it is cut off from this terminal with
# setsid: with a terminal, pkexec would ask for the password there in text
# when no window can, and would be waiting just the same.)
asuser setsid sh -c 'pkexec true >/dev/null 2>&1; exit 0' &
sleep 5
echo "password window open (a request is waiting): $(pgrep -c -x pkexec)"
echo PERSONAL-OS-TEST-END
# The screen lock. The test works it with the keyboard (the desktop's lock
# shortcut, a wrong password, the right one); this part only watches the
# lock come and go and says so.
echo PERSONAL-OS-LOCK-READY
i=0
while [ "$i" -lt 90 ] && ! pgrep -x swaylock >/dev/null; do sleep 1; i=$((i + 1)); done
if pgrep -x swaylock >/dev/null; then
  echo PERSONAL-OS-LOCK-ON
  i=0
  while [ "$i" -lt 150 ] && pgrep -x swaylock >/dev/null; do sleep 1; i=$((i + 1)); done
  if pgrep -x swaylock >/dev/null; then echo PERSONAL-OS-LOCK-STAYED; else echo PERSONAL-OS-LOCK-OPENED; fi
else
  echo PERSONAL-OS-LOCK-NEVER
fi
# The kinds of apps. PC programs are turned on with the program Settings
# uses (here without the password window), and .exe programs are opened
# the way the file manager opens them. A line "PERSONAL-OS-PICTURE name" asks
# the test for a picture of the screen; the test also presses a key that does
# nothing now and then, so that the screen does not lock meanwhile.
echo PERSONAL-OS-APPS-BEGIN
abegan=$(date +%s)
D="/home/$U/.local/share/personal-os/wine/default"
shot() { echo "PERSONAL-OS-PICTURE $1"; sleep 8; }
# calm: wait until nothing keeps the .exe drive any longer (one sandbox at a time may use it). The drive's lock is what the launcher looks
# at, so this looks at it too (personal-os-pc-drive status): the sandbox of a program ends a few seconds after the program, and a step
# that came before that was turned away with "Another PC program is still running" (a package that was installed right after another
# one was closed). Waiting for a Wine process by its name was a pause of one second where that name is not the one that is there.
calm() {
  i=0
  while [ "$i" -lt 90 ] && [ "$(asuser personal-os-pc-drive status 2>/dev/null | head -n 1)" = busy ]; do sleep 1; i=$((i + 1)); done
  sleep 1
}
# inwin COMMAND...: a .exe program inside the sandbox, the way open-app starts one
inwin() { asuser env WINEDEBUG=-all timeout 240 personal-os-sandbox --wineprefix "$D" -- "$@"; }
echo "kinds of apps: $(personal-os-module list 2>&1 | tr '\n' ';')"
asuser personal-os-settings apps >/tmp/settings.log 2>&1 &
sleep 7
echo "Settings window open: $(pgrep -c -f bin/personal-os-settings)"
shot apps-1-settings
pkill -f bin/personal-os-settings
head -n 4 /tmp/settings.log | cut -c 1-200 | sed 's/^/settings says: /'
free -m | sed -n 2p | sed 's/^/memory (MB) before: /'
df -m / | tail -n 1 | awk '{print "disk used before (MB): " $3}'
t0=$(date +%s)
timeout 1800 personal-os-module on exe --yes >/tmp/module.log 2>&1
echo "turning PC programs on: exit status $? after $(($(date +%s) - t0)) seconds"
grep -E '^STEP: |^personal-os-module: |^E: |^note: |^Not installed' /tmp/module.log | cut -c 1-220 | head -n 22 | sed 's/^/module says: /'
grep -E 'newly installed|Need to get|After this operation' /tmp/module.log | head -n 3 | sed 's/^/apt says: /'
echo "kinds of apps now: $(personal-os-module list 2>&1 | head -n 1)"
echo "wine: $(asuser env WINEDEBUG=-all wine --version 2>&1 | tail -n 1); 32-bit programs allowed: $(dpkg --print-foreign-architectures | tr '\n' ' ')"
df -m / | tail -n 1 | awk '{print "disk used after (MB): " $3}'
echo "packages now: $(dpkg-query -W 2>/dev/null | wc -l)"
t0=$(date +%s)
asuser timeout 900 open-app --prepare-exe >/tmp/prepare.log 2>&1
echo "the .exe drive: exit status $? after $(($(date +%s) - t0)) seconds; $(tail -n 1 /tmp/prepare.log | cut -c 1-160); $(du -sm "$D" 2>/dev/null | cut -f1) MB"
calm
# 0.4.3: what the set-up left (the engine's own mark of a finished set-up, and ours, which says that the launcher saw it end well), and
# the fonts that were put on Liberation Sans for the names that are not here
echo "the drive's marks: the engine's set-up mark $([ -f "$D/.update-timestamp" ] && echo there || echo MISSING); ours $([ -e "$D.ready" ] && echo there || echo MISSING); fonts done $([ -e "$D.fonts-1" ] && echo there || echo MISSING); the first files: $(find "$D" -mindepth 1 -maxdepth 1 -printf '%f\n' | sort | head -n 12 | tr '\n' ' ')"
echo "the fonts replaced: $(inwin wine reg query 'HKCU\Software\Wine\Fonts\Replacements' 2>/dev/null | tr -d '\r' | grep -c 'Liberation Sans')"
calm
# A drive that was not set up to the end (the computer was switched off while it hung): without the marks the launcher finishes the
# set-up with the engine's own, and programs run afterwards
echo "--- a drive that was not set up to the end"
rm -f "$D/.update-timestamp" "$D.ready"
t0=$(date +%s)
asuser env PERSONAL_OS_NO_WINDOW=1 timeout 600 open-app --prepare-exe >/tmp/finish.log 2>&1
echo "finishing a drive that has no marks: exit status $? after $(($(date +%s) - t0)) seconds; marks: engine $([ -f "$D/.update-timestamp" ] && echo there || echo MISSING), ours $([ -e "$D.ready" ] && echo there || echo MISSING); says: $(grep -c 'finishing it' /tmp/finish.log) note(s) about finishing, $(tail -n 1 /tmp/finish.log | cut -c 1-80)"
calm
echo "a program in the finished drive: $(inwin wine cmd /c ver 2>/dev/null | tr -d '\r' | grep -v '^$' | head -n 1)"
calm
echo "a 64-bit .exe program says: $(inwin wine cmd /c ver 2>/dev/null | tr -d '\r' | grep -v '^$' | head -n 1)"
calm
echo "a 32-bit .exe program says: $(inwin wine 'C:\windows\syswow64\cmd.exe' /c ver 2>/dev/null | tr -d '\r' | grep -v '^$' | head -n 1)"
calm
# the sandbox: a file in the home folder that the program was not given
# shellcheck disable=SC2016  # $HOME is for the shell that runs as the user
asuser sh -c 'mkdir -p "$HOME/Documents" && echo personal-secret > "$HOME/Documents/private.txt"'
seen=$(inwin wine cmd /c type "Z:\\home\\$U\\Documents\\private.txt" 2>&1 | tr -d '\r')
case $seen in
  *personal-secret*) echo "a .exe program and a private file: IT READ THE FILE" ;;
  *) echo "a .exe program and a private file: could not read it" ;;
esac
calm
# 0.5.1: a PC program is rarely one file. One that lies in a folder of its own, outside the drive, is given that folder to read and
# starts in it; in a main folder (Downloads) it is given what looks like its parts and nothing else of the folder. The drive's own
# command program stands for the program: it is asked for files by names that only lead somewhere when it starts in its folder.
echo "--- a PC program with its files next to it"
PF="/home/$U/Downloads/Folder Tool"
asuser mkdir -p "$PF/below"
asuser cp "$D/drive_c/windows/system32/cmd.exe" "$PF/tool.exe"
asuser cp "$D/drive_c/windows/system32/cmd.exe" "/home/$U/Downloads/maintool.exe"
asuser sh -c "echo part-of-the-program > '$PF/data.txt'; echo part-below > '$PF/below/more.txt'; echo main-part > '/home/$U/Downloads/maintool.dat'; echo not-a-part > '/home/$U/Downloads/letter.txt'"
pfrun() { asuser env PERSONAL_OS_NO_WINDOW=1 timeout 120 open-app "$@" 2>/dev/null | tr -d '\r' | grep -v '^$' | head -n 1 | cut -c 1-60; }
own=$(pfrun "$PF/tool.exe" /c type data.txt)
calm
below=$(pfrun "$PF/tool.exe" /c type 'below\more.txt')
calm
above=$(pfrun "$PF/tool.exe" /c type '..\letter.txt')
calm
pfrun "$PF/tool.exe" /c 'echo written> written.txt' >/dev/null
calm
case $above in *not-a-part*) above="IT READ THE FILE" ;; *) above="hidden" ;; esac
echo "a program in a folder of its own: its file: ${own:-nothing}; below: ${below:-nothing}; the folder above: $above; written next to it: $([ -e "$PF/written.txt" ] && echo YES || echo no)"
part=$(pfrun "/home/$U/Downloads/maintool.exe" /c type maintool.dat)
calm
other=$(pfrun "/home/$U/Downloads/maintool.exe" /c type letter.txt)
calm
case $other in *not-a-part*) other="IT READ THE FILE" ;; *) other="hidden" ;; esac
echo "a program in a main folder: its part: ${part:-nothing}; another file: $other"
echo "the plan for the program in its folder: $(asuser open-app --dry-run "$PF/tool.exe" 2>&1 | sed -e "s|/home/$U|HOME|g" -e 's/personal-os-pc\/[0-9a-f]*/personal-os-pc\/N/' | cut -c 1-330)"
# a .exe program with a window, opened like a double-click (there is a terminal here, so say so)
asuser env PERSONAL_OS_NO_WINDOW=1 open-app "$D/drive_c/windows/notepad.exe" >/tmp/notepad.log 2>&1 &
i=0
while [ "$i" -lt 60 ] && ! pgrep -x notepad.exe >/dev/null; do sleep 1; i=$((i + 1)); done
sleep 6
echo "Notepad running: $(pgrep -c -x notepad.exe)"
free -m | sed -n 2p | sed 's/^/memory (MB) with a .exe program open: /'
echo "memory of the Windows side (MB): $(for p in $(pgrep -f 'wine|[.]exe'); do awk '/^VmRSS:/ {print $2}' "/proc/$p/status" 2>/dev/null; done | awk '{s += $1} END {print int(s / 1024)}')"
shot apps-2-notepad
tail -n 3 /tmp/notepad.log | cut -c 1-200 | sed 's/^/open-app says: /'
pkill -x notepad.exe
calm
# a program with its "execute" mark set (a file from a USB stick looks like that), started directly, as the file
# manager's "Execute" does: the system hands it to open-app (/etc/binfmt.d/personal-os-exe.conf), which starts it
# inside the sandbox; before, it was run like a Linux program, failed, and said nothing
echo "the hook for programs started directly: $(sed -n '1p;2p' /proc/sys/fs/binfmt_misc/personal-os-exe 2>&1 | tr '\n' ' ')"
M="/home/$U/Downloads/marked.exe"
asuser mkdir -p "/home/$U/Downloads"
asuser cp "$D/drive_c/windows/notepad.exe" "$M"
asuser chmod 755 "$M"
asuser env PERSONAL_OS_NO_WINDOW=1 "$M" >/tmp/marked.log 2>&1 &
i=0
while [ "$i" -lt 60 ] && ! pgrep -x marked.exe >/dev/null; do sleep 1; i=$((i + 1)); done
sleep 4
echo "a program with the execute mark, started directly: running: $(pgrep -c -x marked.exe)"
tail -n 3 /tmp/marked.log | cut -c 1-200 | sed 's/^/the direct start says: /'
pkill -x marked.exe
calm
# A program that stays on in the background (an installer that starts the program and ends is the usual case; a tray icon, an
# updater and a service of its own are others): only one sandbox can use the drive, and it is taken until the last program
# of the first one has gone, so every other PC program was refused at once with "ended after 0 second(s), with the code 5".
# Now the next one says what is running, and --replace stops it and goes on. (Notepad stands for the program that stays.)
echo "--- a program that stays on in the background"
SYS="$D/drive_c/windows/system32"
# Ways to make a program stay on after the one that started it has ended, one after the other until one of them works (the first
# try, in the cloud, with "start /b", left nothing running in this Wine: its console went with the program that started it).
# Last: Notepad as the program itself, which stays on as long as it is open.
leave_running() {
  case $1 in
    1) asuser env PERSONAL_OS_NO_WINDOW=1 open-app "$SYS/cmd.exe" /c start "" notepad.exe >/tmp/busy-1.log 2>&1 & ;;
    2) asuser env PERSONAL_OS_NO_WINDOW=1 open-app "$SYS/cmd.exe" /c start /b notepad.exe >/tmp/busy-1.log 2>&1 & ;;
    *) asuser env PERSONAL_OS_NO_WINDOW=1 open-app "$D/drive_c/windows/notepad.exe" >/tmp/busy-1.log 2>&1 & ;;
  esac
  FIRST=$!
  i=0
  while [ "$i" -lt 40 ] && ! pgrep -x notepad.exe >/dev/null; do sleep 1; i=$((i + 1)); done
  sleep 4
}
way=1
while [ "$way" -le 3 ]; do
  leave_running "$way"
  [ "$(asuser personal-os-pc-drive status 2>&1 | head -n 1)" = busy ] && pgrep -x notepad.exe >/dev/null && break
  echo "way $way left nothing running; the program said: $(tr '\n' ' ' < /tmp/busy-1.log | cut -c 1-200); the drive: $(asuser personal-os-pc-drive status 2>&1 | tr '\n' '|')"
  asuser open-app --stop-exe >/dev/null 2>&1
  wait "$FIRST" 2>/dev/null
  pkill -x notepad.exe
  calm
  way=$((way + 1))
done
echo "a program left something running in the background: notepad.exe running: $(pgrep -c -x notepad.exe) (way $way: 1 starts it with start, 2 with start /b, 3 is Notepad itself)"
echo "the drive says: $(asuser personal-os-pc-drive status 2>&1 | tr '\n' '|')"
# The next programs are started NEXT to it, inside the same sandbox (the first one's sandbox listens for them): a program of the
# drive, a batch file of the drive that leaves a mark and ends with a number, and a program from outside the drive (it is
# copied into the drive first), all at once. None of them is refused and no question is asked.
t0=$(date +%s)
asuser env PERSONAL_OS_NO_WINDOW=1 open-app "$SYS/hostname.exe" >/tmp/join-1.log 2>&1
echo "the next program, started next to the one that stays: exit status $? after $(($(date +%s) - t0)) seconds; says: $(tr '\n' ' ' < /tmp/join-1.log | cut -c 1-200)"
printf '@echo off\r\necho joined>C:\\joined.txt\r\nexit /b 4\r\n' > /tmp/join-test.bat
asuser cp /tmp/join-test.bat "$D/drive_c/join-test.bat"
rm -f "$D/drive_c/joined.txt"
t0=$(date +%s)
asuser env PERSONAL_OS_NO_WINDOW=1 open-app "$D/drive_c/join-test.bat" >/tmp/join-2.log 2>&1
echo "a batch file of the drive, next to it: exit status $? after $(($(date +%s) - t0)) seconds; the mark it left: $(tr -d '\r' < "$D/drive_c/joined.txt" 2>&1 | head -n 1 | cut -c 1-40); says: $(tr '\n' ' ' < /tmp/join-2.log | cut -c 1-200)"
OUT="/home/$U/Downloads/Outside Setup.exe"
asuser mkdir -p "/home/$U/Downloads"
asuser cp "$SYS/hostname.exe" "$OUT"
t0=$(date +%s)
asuser env PERSONAL_OS_NO_WINDOW=1 open-app "$OUT" >/tmp/join-3.log 2>&1 &
jp=$!
asuser env PERSONAL_OS_NO_WINDOW=1 open-app "$SYS/hostname.exe" >/tmp/join-4.log 2>&1
j4=$?
wait "$jp"
j3=$?
echo "a program from outside the drive and one of the drive, started together next to it: exit status $j3 and $j4 after $(($(date +%s) - t0)) seconds; says: $(cat /tmp/join-3.log /tmp/join-4.log | tr '\n' ' ' | cut -c 1-200)"
echo "the copy of the outside program in the drive: $(find "$D/drive_c/pc-inbox" -mindepth 1 -maxdepth 1 -type d 2>/dev/null | wc -l) folder(s); $(find "$D/drive_c/pc-inbox" -mindepth 2 -maxdepth 2 -name 'Outside Setup.exe' 2>/dev/null | wc -l) file(s) with its name; the original is still there: $([ -s "$OUT" ] && echo yes || echo no)"
echo "still running after that: notepad.exe running: $(pgrep -c -x notepad.exe); the drive: $(asuser personal-os-pc-drive status 2>&1 | tr '\n' '|')"
# and the old way, with joining switched off: the next program says what runs (as before 0.3.6)
t0=$(date +%s)
asuser env PERSONAL_OS_JOIN=0 PERSONAL_OS_NO_WINDOW=1 open-app "$SYS/hostname.exe" >/tmp/busy-2.log 2>&1
echo "the next program while the drive is taken: exit status $? after $(($(date +%s) - t0)) seconds; says: $(tr '\n' ' ' < /tmp/busy-2.log | cut -c 1-330)"
t0=$(date +%s)
asuser env PERSONAL_OS_NO_WINDOW=1 open-app --replace "$SYS/hostname.exe" >/tmp/busy-3.log 2>&1
echo "the same with --replace: exit status $? after $(($(date +%s) - t0)) seconds; says: $(tr '\n' ' ' < /tmp/busy-3.log | cut -c 1-200)"
echo "after that: notepad.exe running: $(pgrep -c -x notepad.exe); the drive: $(asuser personal-os-pc-drive status 2>&1 | tr '\n' '|')"
wait "$FIRST" 2>/dev/null
calm
echo "--- many PC programs at the same moment, and the check of PC programs"
# Programs that are opened in the same moment wait for their turn: the first one starts the sandbox and the others start next to it.
# Before 0.3.8 one of them ran and the others were refused at once, with "ended after 0 second(s), with the code 5". (Notepad stands for a
# program that stays open; the drive is free when this starts.)
asuser open-app --stop-exe >/dev/null 2>&1
calm
t0=$(date +%s)
MANY=""
for n in 1 2 3 4 5 6; do
  asuser env PERSONAL_OS_NO_WINDOW=1 open-app "$D/drive_c/windows/notepad.exe" >"/tmp/many-$n.log" 2>&1 &
  MANY="$MANY $!"
done
i=0
while [ "$i" -lt 150 ] && [ "$(pgrep -c -x notepad.exe)" -lt 6 ]; do sleep 1; i=$((i + 1)); done
sleep 3
echo "six programs opened in the same moment: running: $(pgrep -c -x notepad.exe) after $(($(date +%s) - t0)) seconds; the drive: $(asuser personal-os-pc-drive status 2>&1 | head -n 1); says: $(cat /tmp/many-1.log /tmp/many-2.log /tmp/many-3.log /tmp/many-4.log /tmp/many-5.log /tmp/many-6.log | tr '\n' ' ' | cut -c 1-200)"
shot apps-2b-many
pkill -x notepad.exe
for p in $MANY; do wait "$p" 2>/dev/null; done
calm
# the check that says why a PC program does not start: it tries what a PC program needs, one step at a time, then one small test
# program and four at the same moment, in the same sandbox as the person's programs
t0=$(date +%s)
asuser env PERSONAL_OS_PC_CHECK_WAIT=150 timeout 900 personal-os-pc-check --machine >/tmp/pc-check.txt 2>/tmp/pc-check.err
echo "the check of PC programs: exit status $? after $(($(date +%s) - t0)) seconds; $(grep -c '^ok|' /tmp/pc-check.txt) good, $(grep -c '^note|' /tmp/pc-check.txt) to look at, $(grep -c '^problem|' /tmp/pc-check.txt) problems, $(grep -c '^skip|' /tmp/pc-check.txt) not tried; $(grep '^result|' /tmp/pc-check.txt | head -n 1 | cut -c 1-120)"
grep -E '^(problem|note|skip)\|' /tmp/pc-check.txt | cut -c 1-300 | head -n 10 | sed 's/^/the check says: /'
head -n 3 /tmp/pc-check.err | cut -c 1-200 | sed 's/^/the check says, on its error line: /'
echo "the check, one program: $(grep '^[a-z]*|one|' /tmp/pc-check.txt | cut -d'|' -f1,3 | tr '|' ' ' | cut -c 1-100); several: $(grep '^[a-z]*|several|' /tmp/pc-check.txt | cut -d'|' -f1,3 | tr '|' ' ' | cut -c 1-100)"
calm
echo "the check left in the drive: $(find "$D/drive_c/personal-os-check" -mindepth 1 2>/dev/null | wc -l) file(s); the drive: $(asuser personal-os-pc-drive status 2>&1 | head -n 1)"
echo "--- a program from outside: 7-Zip, from its makers' site"
apt-get install -y --no-install-recommends wget >/dev/null 2>&1
asuser mkdir -p "/home/$U/Downloads"
Z="/home/$U/Downloads/7z-setup.exe"
if asuser timeout 180 wget -q -O "$Z" https://www.7-zip.org/a/7z2409-x64.exe && [ -s "$Z" ]; then
  echo "7-Zip installer: $(stat -c %s "$Z") bytes, sha256 $(sha256sum "$Z" | cut -c 1-64), seen as $(asuser open-app --detect "$Z" 2>&1)"
  asuser env PERSONAL_OS_NO_WINDOW=1 open-app "$Z" >/tmp/7z.log 2>&1 &
  sleep 15
  echo "7-Zip installer window running: $(pgrep -c -x 7z-setup.exe)"
  shot apps-3-installer
  pkill -x 7z-setup.exe
  calm
  asuser env WINEDEBUG=-all timeout 300 personal-os-sandbox --wineprefix "$D" --ro "$Z" -- wine "$Z" /S >/dev/null 2>&1
  echo "7-Zip installed without questions: exit status $?"
  calm
  echo "7-Zip says: $(inwin wine 'C:\Program Files\7-Zip\7z.exe' 2>/dev/null | tr -d '\r' | grep -v '^$' | head -n 1 | cut -c 1-120)"
  calm
  asuser env PERSONAL_OS_NO_WINDOW=1 open-app "$D/drive_c/Program Files/7-Zip/7zFM.exe" >/dev/null 2>&1 &
  sleep 15
  echo "7-Zip window program running: $(pgrep -c -x 7zFM.exe)"
  shot apps-4-7zip
  pkill -x 7zFM.exe
  calm
  # The Start menu of the PC programs: what the installer left in the drive is made into entries of the Start menu, and
  # one of them is started the way the Start menu starts it (its Exec line, as the person). If an installer leaves no
  # shortcut, the one that 7-Zip's installer makes is made by hand (a plain shortcut to the file manager, laid out the
  # way Wine's shell writes it), so that the rest is still tried.
  echo "--- the Start menu of the PC programs"
  SMD="/home/$U/.local/share/applications"
  SHORTCUTS=$(find "$D/drive_c/ProgramData" "$D/drive_c/users" -iname '*.lnk' 2>/dev/null | grep -i '7-zip' | sed "s|^$D/drive_c/||" | sort | tr '\n' '|')
  echo "7-Zip shortcuts that the installer made: ${SHORTCUTS:-none}"
  if [ -z "$SHORTCUTS" ]; then
    SMP="$D/drive_c/ProgramData/Microsoft/Windows/Start Menu/Programs/7-Zip"
    asuser mkdir -p "$SMP"
    asuser python3 -c 'import sys; open(sys.argv[2], "wb").write(bytes.fromhex(sys.argv[1]))' \
      4c0000000114020000000000c00000000000004682000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000004e0000001c000000010000001c0000002d000000000000004d0000001100000003000000cdab34121000000000433a5c50726f6772616d2046696c65735c372d5a69705c377a464d2e6578650000 \
      "$SMP/7-Zip File Manager.lnk"
    echo "the test made a shortcut to the file manager, as the installer would: $(find "$SMP" -type f -printf '%f|')"
  fi
  asuser personal-os-pc-menu update 2>&1 | head -n 3 | cut -c 1-200 | sed 's/^/the Start menu program says: /'
  asuser personal-os-pc-menu list 2>&1 | head -n 12 | cut -c 1-170 | sed 's/^/Start menu list: /'
  echo "Start menu entries: $(grep -l '^X-Personal-OS-PC-Menu=1' "$SMD"/personal-os-pc-*.desktop 2>/dev/null | wc -l); names: $(sed -n 's/^Name=//p' "$SMD"/personal-os-pc-*.desktop 2>/dev/null | sort | tr '\n' '|')"
  # What a shortcut says: the program that it starts with nothing added. The launcher opens that program itself then: Wine's own
  # "start" cannot wait for a shortcut and answers 4 at once, whatever the program does, which made a false "This program stopped".
  LNK7=$(find "$D/drive_c/ProgramData" "$D/drive_c/users" -iname '7-Zip File Manager.lnk' 2>/dev/null | head -n 1)
  L1=$(asuser personal-os-pc-menu launch "$LNK7" 2>&1 | sed "s|^$D/drive_c/||" | head -n 1 | cut -c 1-120)
  echo "7-Zip shortcut starts the program itself: ${L1:-nothing}"
  # The same for shortcuts as Wine's own script host writes them (many installers do): one with nothing added, and one with
  # words added, which must stay the old way (the words would be lost).
  printf '%s\r\n' \
    'Set sh = CreateObject("WScript.Shell")' \
    'Set a = sh.CreateShortcut("C:\wine-plain.lnk")' \
    'a.TargetPath = "C:\Program Files\7-Zip\7zFM.exe"' \
    'a.WorkingDirectory = "C:\Program Files\7-Zip"' \
    'a.Save' \
    'Set b = sh.CreateShortcut("C:\wine-words.lnk")' \
    'b.TargetPath = "C:\Program Files\7-Zip\7zFM.exe"' \
    'b.Arguments = "/x"' \
    'b.WorkingDirectory = "C:\Program Files\7-Zip"' \
    'b.Save' | asuser tee "$D/drive_c/mk-shortcuts.vbs" >/dev/null
  inwin wine wscript.exe 'C:\mk-shortcuts.vbs' >/tmp/mk-shortcuts.log 2>&1
  calm
  if [ -f "$D/drive_c/wine-plain.lnk" ] && [ -f "$D/drive_c/wine-words.lnk" ]; then
    L2=$(asuser personal-os-pc-menu launch "$D/drive_c/wine-plain.lnk" 2>&1 | sed "s|^$D/drive_c/||" | head -n 1 | cut -c 1-120)
    L3=$(asuser personal-os-pc-menu launch "$D/drive_c/wine-words.lnk" 2>&1 | head -n 1 | cut -c 1-120)
    echo "shortcuts that Wine wrote: with nothing added starts: ${L2:-nothing}; with words added starts: ${L3:-nothing}"
  else
    echo "shortcuts that Wine wrote: not made ($(head -n 2 /tmp/mk-shortcuts.log | tr '\n' ' ' | cut -c 1-120))"
  fi
  # what the reader sees inside them (for the log, not judged: an installer may set any working folder, and a shortcut with
  # another folder correctly takes the old way)
  PCM=$(asuser sh -c 'command -v personal-os-pc-menu')
  for F in "$LNK7" "$D/drive_c/wine-plain.lnk" "$D/drive_c/wine-words.lnk"; do
    [ -f "$F" ] || continue
    echo "what the shortcut says, $(basename "$F"): $(asuser python3 -c 'import importlib.machinery as m, importlib.util as u, sys
sys.dont_write_bytecode = True
l = m.SourceFileLoader("pcm", sys.argv[1]); s = u.spec_from_loader("pcm", l); p = u.module_from_spec(s); l.exec_module(p)
d = open(sys.argv[2], "rb").read()
print(p.target_of(d), p.strings_of(d))' "$PCM" "$F" 2>&1 | head -n 3 | tr '\n' ' ' | cut -c 1-300)"
  done
  ENT=$(grep -l '^Name=7-Zip File Manager$' "$SMD"/personal-os-pc-*.desktop 2>/dev/null | head -n 1)
  if [ -n "$ENT" ]; then
    RUN7=$(sed -n 's/^Exec=//p' "$ENT" | head -n 1)
    echo "Start menu entry of 7-Zip: Exec=$RUN7; Icon=$(sed -n 's/^Icon=//p' "$ENT" | head -n 1); rights $(stat -c '%a' "$ENT")"
    asuser env PERSONAL_OS_NO_WINDOW=1 sh -c "$RUN7" >/tmp/menu-run.log 2>&1 &
    i=0
    while [ "$i" -lt 60 ] && ! pgrep -x 7zFM.exe >/dev/null; do sleep 1; i=$((i + 1)); done
    sleep 4
    echo "7-Zip started from its Start menu entry: running: $(pgrep -c -x 7zFM.exe)"
    shot apps-5-startmenu
    tail -n 3 /tmp/menu-run.log | cut -c 1-200 | sed 's/^/the Start menu entry says: /'
    pkill -x 7zFM.exe
    calm
  else
    echo "7-Zip started from its Start menu entry: no entry"
  fi
else
  echo "7-Zip installer: could not be downloaded, so this part was not tried"
fi
# Taking a PC program away again. The test registers a program the way an installer does (a name, a version, a maker, a size and a
# command that takes it away; here a batch file that deletes a mark and the program's own entry). The list of what can be uninstalled
# is read from the drive's own list, and open-app --uninstall runs the command through the layer's own uninstaller, in the sandbox.
echo "--- uninstalling a PC program"
UK='HKLM\Software\Microsoft\Windows\CurrentVersion\Uninstall\PersonalOSBootTest'
printf '@echo off\r\nreg add "%s" /v DisplayName /t REG_SZ /d "Boot Test Program" /f\r\nreg add "%s" /v DisplayVersion /t REG_SZ /d "1.2.3" /f\r\nreg add "%s" /v Publisher /t REG_SZ /d "Test Maker" /f\r\nreg add "%s" /v EstimatedSize /t REG_DWORD /d 5120 /f\r\nreg add "%s" /v UninstallString /t REG_SZ /d "cmd /c C:\\boot-test-uninstall.bat" /f\r\n' "$UK" "$UK" "$UK" "$UK" "$UK" >/tmp/boot-test-register.bat
# The entry is taken out in both views of the registry (/reg:64 and /reg:32): the test registers it with the 32-bit "cmd" that
# "wine cmd" starts, which writes into the 32-bit view (Wow6432Node), while Wine's uninstaller starts the uninstall command with its
# own, 64-bit, "cmd", whose plain "reg delete" looks in the 64-bit view and finds nothing (found in the cloud, with the real Wine
# of the layer: desktop/tests/uninstall-check.sh). A real uninstaller takes its entry out of the view that it wrote it into.
printf '@echo off\r\ndel C:\\boot-test-mark.txt\r\nreg delete "%s" /f /reg:64 >> C:\\boot-test-un.log 2>&1\r\nreg delete "%s" /f /reg:32 >> C:\\boot-test-un.log 2>&1\r\nexit /b 0\r\n' "$UK" "$UK" >/tmp/boot-test-uninstall.bat
asuser cp /tmp/boot-test-register.bat "$D/drive_c/boot-test-register.bat"
asuser cp /tmp/boot-test-uninstall.bat "$D/drive_c/boot-test-uninstall.bat"
echo "made by the test" | asuser tee "$D/drive_c/boot-test-mark.txt" >/dev/null
asuser env PERSONAL_OS_NO_WINDOW=1 open-app "$D/drive_c/boot-test-register.bat" >/tmp/uninstall-0.log 2>&1
calm
echo "the programs that can be uninstalled: $(asuser personal-os-pc-menu installed 2>&1 | cut -c 1-110 | head -n 8 | tr '\n' ';')"
t0=$(date +%s)
asuser env PERSONAL_OS_NO_WINDOW=1 open-app --uninstall PersonalOSBootTest >/tmp/uninstall-1.log 2>&1
echo "uninstalling it: exit status $? after $(($(date +%s) - t0)) seconds; its mark: $([ -e "$D/drive_c/boot-test-mark.txt" ] && echo still there || echo gone); says: $(tr '\n' ' ' < /tmp/uninstall-1.log | cut -c 1-200)"
calm
echo "what its batch file said: $(tr '\r\n' '  ' < "$D/drive_c/boot-test-un.log" 2>/dev/null | cut -c 1-300); the registry file names the program on $(grep -c PersonalOSBootTest "$D/system.reg" 2>/dev/null) line(s)"
echo "the programs that can be uninstalled afterwards: $(asuser personal-os-pc-menu installed 2>&1 | cut -c 1-110 | head -n 8 | tr '\n' ';')"
asuser env PERSONAL_OS_NO_WINDOW=1 open-app --uninstall PersonalOSBootTest >/tmp/uninstall-2.log 2>&1
echo "uninstalling it a second time: exit status $?; says: $(tr '\n' ' ' < /tmp/uninstall-2.log | cut -c 1-200)"
rm -f "$D/drive_c/boot-test-register.bat" "$D/drive_c/boot-test-uninstall.bat" "$D/drive_c/boot-test-mark.txt" "$D/drive_c/boot-test-un.log"
# The extra of the .exe layer (the .NET runtime, which the layer fetches from
# Wine's makers) and what .exe programs need it and the sound system for. The
# test program (built by the test from image/windows-probe.cs) is opened with
# open-app, the way a double-click opens it: the first .NET program makes the
# launcher put the .NET runtime into the person's .exe drive.
echo "--- the Windows extra: .NET, and sound"
echo "extras on the disk: $(find /usr/share/wine -name '*.msi' -printf '%f ' 2>/dev/null)"
echo "the layer said: $(grep -E 'could not be fetched|^Not installed' /tmp/module.log | head -n 3 | tr '\n' ';')"
P="/home/$U/Downloads/personal-os-probe.exe"
asuser mkdir -p "/home/$U/Downloads"
base64 -d >"$P" 2>/dev/null <<'PROBE_EXE'
@PROBE_EXE@
PROBE_EXE
chown "$U": "$P" 2>/dev/null
if [ "$(wc -c <"$P" 2>/dev/null || echo 0)" -gt 2000 ]; then
  # the same program under other names: the name chooses what it does (see windows-probe.cs)
  for m in net tone window; do cp "$P" "${P%.exe}-$m.exe"; done
  chown "$U": "${P%.exe}"*.exe
  # a .exe program that crashes should not leave a question open
  inwin wine reg add 'HKCU\Software\Wine\WineDbg' /v ShowCrashDialog /t REG_DWORD /d 0 /f >/dev/null 2>&1
  # opened FILE SECONDS: a double-click on a .exe program; what it prints, and what the launcher says
  opened() { asuser env PERSONAL_OS_NO_WINDOW=1 timeout "$2" open-app "$1" 2>&1 | tr -d '\r'; }
  echo "the .exe drive before the first .NET program: $(du -sm "$D" | cut -f1) MB; the runtime in it: $(find "$D/drive_c/windows/mono" -maxdepth 1 -mindepth 1 -printf '%f ' 2>/dev/null)"
  t0=$(date +%s)
  opened "$P" 600 >/tmp/net1.txt
  echo "the first .NET program took $(($(date +%s) - t0)) seconds; the .exe drive is now $(du -sm "$D" | cut -f1) MB; the runtime in the drive: $(find "$D/drive_c/windows/mono" -maxdepth 1 -mindepth 1 -printf '%f ' 2>/dev/null)"
  echo "the launcher said: $(grep '^open-app:' /tmp/net1.txt | cut -c 1-200 | head -n 4 | tr '\n' ';')"
  grep -E '^PROBE-|[Ee]xception|rror' /tmp/net1.txt | cut -c 1-240 | head -n 12 | sed 's/^/the .NET program says: /'
  calm
  t0=$(date +%s)
  opened "${P%.exe}-net.exe" 300 >/tmp/net2.txt
  echo "a second .NET program, runs: $(grep -c '^PROBE-NET ok' /tmp/net2.txt)"
  echo "a second .NET program took $(($(date +%s) - t0)) seconds; the launcher said: $(grep '^open-app:' /tmp/net2.txt | cut -c 1-200 | head -n 3 | tr '\n' ';')"
  calm
  # sound: the kernel's card, the sound service, a tone played by a .exe program
  echo "sound cards in the kernel: $(grep -c '^ *[0-9]' /proc/asound/cards 2>/dev/null)"
  echo "the sound service lists: $(asuser wpctl status 2>/dev/null | LC_ALL=C tr -cd '[:print:]\n' | sed -n '/^Audio/,/^Video/p' | sed 's/  */ /g' | grep -E 'Sinks|Sources|[0-9]+[.] ' | cut -c 1-70 | head -n 10 | tr '\n' ';')"
  opened "${P%.exe}-tone.exe" 120 >/tmp/tone.txt &
  i=0
  streams=0
  while [ "$i" -lt 60 ]; do
    sleep 1
    i=$((i + 1))
    n=$(asuser sh -c 'pw-dump 2>/dev/null | grep -c "Stream/Output/Audio"')
    [ "${n:-0}" -gt "$streams" ] && streams=$n
    grep -q '^PROBE-SOUND' /tmp/tone.txt 2>/dev/null && break
  done
  echo "streams of .exe programs in the sound service while a tone played: $streams"
  echo "a .exe program plays a tone: $(grep '^PROBE-SOUND' /tmp/tone.txt | cut -c 1-200)"
  calm
  # a window of .NET's own windowing library, the way a double-click would show it
  # (not through "opened": its pipe keeps the words until the program has ended, by when the window is gone).
  # Up to three tries. Twice, in two different builds, the window of this program was missing once (the desktop's
  # list had nothing, the picture no window, though the program said it had shown one) while it was there at all
  # ten looks in the builds before and after. A window that comes at a later try is told from one that never comes;
  # only the last try is judged (its lines are the ones without "try N," in front), and the tries are counted.
  cat >/tmp/xwindows.py <<'XWINDOWS_PY'
# xwindows.py: the windows that the X11 server (Xwayland) knows, two levels deep: id, state, size, name, class, properties
import ctypes, sys
from ctypes import POINTER, Structure, byref, c_char_p, c_int, c_long, c_uint, c_ulong, c_void_p


class Attrs(Structure):
    _fields_ = [("x", c_int), ("y", c_int), ("width", c_int), ("height", c_int), ("border_width", c_int), ("depth", c_int),
                ("visual", c_void_p), ("root", c_ulong), ("cls", c_int), ("bit_gravity", c_int), ("win_gravity", c_int),
                ("backing_store", c_int), ("backing_planes", c_ulong), ("backing_pixel", c_ulong), ("save_under", c_int),
                ("colormap", c_ulong), ("map_installed", c_int), ("map_state", c_int), ("all_event_masks", c_long),
                ("your_event_mask", c_long), ("do_not_propagate_mask", c_long), ("override_redirect", c_int),
                ("screen", c_void_p)]


class Hint(Structure):
    _fields_ = [("res_name", c_char_p), ("res_class", c_char_p)]


try:
    x = ctypes.CDLL("libX11.so.6")
except OSError as error:
    print("no X library:", error)
    sys.exit(0)
x.XOpenDisplay.restype = c_void_p
x.XOpenDisplay.argtypes = [c_char_p]
x.XDefaultRootWindow.restype = c_ulong
x.XDefaultRootWindow.argtypes = [c_void_p]
x.XQueryTree.argtypes = [c_void_p, c_ulong, POINTER(c_ulong), POINTER(c_ulong), POINTER(POINTER(c_ulong)), POINTER(c_uint)]
x.XGetWindowAttributes.argtypes = [c_void_p, c_ulong, POINTER(Attrs)]
x.XFetchName.argtypes = [c_void_p, c_ulong, POINTER(c_char_p)]
x.XGetClassHint.argtypes = [c_void_p, c_ulong, POINTER(Hint)]
x.XListProperties.restype = POINTER(c_ulong)
x.XListProperties.argtypes = [c_void_p, c_ulong, POINTER(c_int)]
x.XGetAtomName.restype = c_void_p
x.XGetAtomName.argtypes = [c_void_p, c_ulong]
x.XFree.argtypes = [c_void_p]
x.XSetErrorHandler.restype = c_void_p
HANDLER = ctypes.CFUNCTYPE(c_int, c_void_p, c_void_p)
quiet = HANDLER(lambda display, event: 0)      # a window that is gone while we look is no error
x.XSetErrorHandler(quiet)
display = x.XOpenDisplay(None)
if not display:
    print("no connection to the X11 server")
    sys.exit(0)
STATE = ("unmapped", "unviewable", "viewable")
lines = []


def children(window):
    root, parent, kids, count = c_ulong(), c_ulong(), POINTER(c_ulong)(), c_uint()
    if not x.XQueryTree(display, window, byref(root), byref(parent), byref(kids), byref(count)):
        return []
    found = [kids[i] for i in range(count.value)]
    if kids:
        x.XFree(kids)
    return found


def describe(window, depth):
    attrs = Attrs()
    if not x.XGetWindowAttributes(display, window, byref(attrs)):
        return "gone"
    name = c_char_p()
    named = x.XFetchName(display, window, byref(name)) and name.value
    hint = Hint()
    classed = x.XGetClassHint(display, window, byref(hint)) and (hint.res_name, hint.res_class)
    count = c_int()
    atoms = x.XListProperties(display, window, byref(count))
    names = []
    for i in range(count.value if atoms else 0):
        pointer = x.XGetAtomName(display, atoms[i])
        if pointer:
            names.append(ctypes.string_at(pointer).decode("ascii", "replace"))
            x.XFree(pointer)
    return "%s%s %s%s %dx%d at %d,%d name=%r class=%r properties=%s" % (
        "  " * depth, hex(window), STATE[attrs.map_state] if 0 <= attrs.map_state < 3 else attrs.map_state,
        " override-redirect" if attrs.override_redirect else "", attrs.width, attrs.height, attrs.x, attrs.y,
        named.decode("utf-8", "replace") if named else None,
        tuple(c.decode("utf-8", "replace") for c in classed) if classed else None, ",".join(names[:16]))


root = x.XDefaultRootWindow(display)
for top in children(root)[:40]:
    lines.append(describe(top, 0))
    for inner in children(top)[:6]:
        lines.append(describe(inner, 1))
print("X11 windows: %d at the top" % len(children(root)))
print("\n".join(lines[:60]))
XWINDOWS_PY
  try=1
  first_seen=
  while :; do
    # (Wine's own error words are on, for the log: the launcher keeps them off for people, and a window
    # that is "shown" with no display driver behind it looks just like this)
    asuser env PERSONAL_OS_NO_WINDOW=1 WINEDEBUG=err+all timeout 120 open-app "${P%.exe}-window.exe" >/tmp/probe-window.txt 2>&1 &
    i=0
    while [ "$i" -lt 120 ] && ! grep -q '^PROBE-WINDOW' /tmp/probe-window.txt 2>/dev/null; do sleep 1; i=$((i + 1)); done
    # looked at every second for ten seconds: how often is the window in the desktop's list of windows
    looks=0
    seen=0
    while [ "$looks" -lt 10 ]; do
      if asuser personal-os-tasks --windows 2>&1 | grep -q -i -e probe -e 'net program'; then seen=$((seen + 1)); fi
      if [ "$looks" -eq 1 ] && [ "$try" -eq 1 ]; then echo "PERSONAL-OS-PICTURE apps-3b-dotnet-window"; fi
      # still not in the list at the fifth look: what is running, and what the X11 server knows (for whoever reads the log; not judged)
      if [ "$looks" -eq 4 ] && [ "$seen" -eq 0 ]; then
        echo "missing .NET window (try $try), at the fifth look: Xwayland $(pgrep -c -x Xwayland), X11 sockets: $(find /tmp/.X11-unix -maxdepth 1 -name 'X*' 2>&1 | tr '\n' ' '), the program $(pgrep -c -f probe-window), wine servers $(pgrep -c -f wineserver), its words so far: $(tr -d '\r' </tmp/probe-window.txt | tail -n 3 | tr '\n' ';' | cut -c 1-300)"
        # shellcheck disable=SC2009  # the seconds each one has run are the point, which pgrep does not print
        echo "missing .NET window (try $try), processes (id, seconds running, command): $(ps -eo pid,etimes,args 2>/dev/null | grep -E 'Xwayland|labwc|wineserver|probe-window' | grep -v grep | cut -c 1-120 | head -n 12 | tr '\n' ';')"
        asuser python3 /tmp/xwindows.py 2>&1 | head -n 40 | cut -c 1-230 | sed "s/^/missing .NET window (try $try), the X11 server: /"
      fi
      sleep 1
      looks=$((looks + 1))
    done
    [ -n "$first_seen" ] || first_seen=$seen
    pre="try $try, "
    if [ "$seen" -gt 0 ] || [ "$try" -ge 3 ]; then pre=; fi
    echo "${pre}a .NET program with a window, in the desktop's list of windows: $seen of $looks looks: $(asuser personal-os-tasks --windows 2>&1 | grep -i -e probe -e 'net program' | cut -d'|' -f1,3 | head -n 2 | tr '\n' ' ')"
    echo "${pre}the desktop's list of windows at that time: $(asuser personal-os-tasks --windows 2>&1 | cut -d'|' -f1,3 | head -n 6 | tr '\n' ' ' | cut -c 1-300)"
    # not in the list after ten looks: up to ten more (not judged), to tell a window that comes late from one that never comes
    if [ "$seen" -eq 0 ]; then
      if [ "$try" -eq 1 ]; then echo "PERSONAL-OS-PICTURE apps-3c-dotnet-window-late"; fi
      late=0
      came=0
      while [ "$came" -eq 0 ] && [ "$late" -lt 10 ]; do
        sleep 1
        late=$((late + 1))
        if asuser personal-os-tasks --windows 2>&1 | grep -q -i -e probe -e 'net program'; then came=1; fi
      done
      if [ "$came" -eq 1 ]; then
        echo "missing .NET window (try $try), it came into the desktop's list $late seconds after the ten looks"
      else
        echo "missing .NET window (try $try), still not in the desktop's list $late seconds after the ten looks"
      fi
    fi
    i=0
    while [ "$i" -lt 40 ] && ! grep -q 'PROBE-WINDOW closed' /tmp/probe-window.txt 2>/dev/null; do sleep 1; i=$((i + 1)); done
    echo "${pre}a .NET program with a window says: $(grep '^PROBE-' /tmp/probe-window.txt | tr -d '\r' | tr '\n' ' ' | cut -c 1-200)"
    if [ "$seen" -eq 0 ]; then
      echo "missing .NET window (try $try), all it and wine printed: $(tr -d '\r' </tmp/probe-window.txt | tail -n 12 | tr '\n' ';' | cut -c 1-700)"
      journalctl -b --no-pager --since "-150 seconds" 2>/dev/null | grep -i -e labwc -e xwayland | tail -n 14 | cut -c 1-230 | sed "s/^/missing .NET window (try $try), the desktop's and the X11 server's own words: /"
    fi
    # the last try ends it; before another try the Wine server of this one has to be gone
    [ -n "$pre" ] || break
    calm
    try=$((try + 1))
  done
  echo "a .NET program with a window, tries: $try; the first try had it in the desktop's list at $first_seen of 10 looks"
  calm
else
  echo "the .NET test program: was not built on the test computer, so this part was not tried"
fi
# An installer package (.msi), the other kind of installer that people double-click: the package of 7-Zip, from its makers. Opened the
# way a double-click opens it (its window comes up: printed, not judged: the window belongs to the engine), then installed without
# questions through the launcher (words after the file go to the installer), and taken away again.
echo "--- an installer package (.msi), from the makers of 7-Zip"
PKG="/home/$U/Downloads/7z-setup.msi"
if asuser timeout 180 wget -q -O "$PKG" https://www.7-zip.org/a/7z2409-x64.msi && [ -s "$PKG" ]; then
  echo "7-Zip package: $(stat -c %s "$PKG") bytes, sha256 $(sha256sum "$PKG" | cut -c 1-64), seen as $(asuser open-app --detect "$PKG" 2>&1)"
  rm -rf "$D/drive_c/Program Files/7-Zip"
  asuser env PERSONAL_OS_NO_WINDOW=1 open-app "$PKG" >/tmp/msi-window.log 2>&1 &
  sleep 15
  echo "the package's window program running: $(pgrep -c -x msiexec.exe)"
  shot apps-3b-package
  pkill -x msiexec.exe
  calm
  echo "the drive before the package is installed without questions: $(asuser personal-os-pc-drive status 2>&1 | tr '\n' '|')"
  t0=$(date +%s)
  asuser env PERSONAL_OS_NO_WINDOW=1 timeout 600 open-app "$PKG" /qn >/tmp/msi.log 2>&1
  echo "the package installed without questions: exit status $? after $(($(date +%s) - t0)) seconds; the program: $([ -f "$D/drive_c/Program Files/7-Zip/7z.exe" ] && echo installed || echo MISSING); says: $(tail -n 2 /tmp/msi.log | cut -c 1-160 | tr '\n' ';')"
  calm
  echo "the package's program says: $(inwin wine 'C:\Program Files\7-Zip\7z.exe' 2>/dev/null | tr -d '\r' | grep -v '^$' | head -n 1 | cut -c 1-120)"
  calm
  echo "the programs that can be uninstalled now: $(asuser personal-os-pc-menu installed 2>&1 | cut -c 1-100 | head -n 6 | tr '\n' ';')"
  asuser env WINEDEBUG=-all timeout 300 personal-os-sandbox --wineprefix "$D" --ro "$PKG" -- wine msiexec /x "$PKG" /qn >/dev/null 2>&1
  echo "the package taken away again: exit status $?; the program: $([ -f "$D/drive_c/Program Files/7-Zip/7z.exe" ] && echo STILL THERE || echo gone)"
  calm
  # 0.4.3: the package taken away the way the list of Settings does it: through the launcher by the key of its entry (the installer
  # service of the engine, without questions: the way that Wine's own uninstaller starts the same service, with its windows, did
  # not end in two minutes on GitHub's computers), and the quick way ("Remove": neither the engine nor the installer is asked).
  # The package has to install again after that: a record of the installer service that was left would make it believe that the
  # package is there already.
  pkg_key() { asuser personal-os-pc-menu installed 2>/dev/null | awk -F'|' '$1 ~ /^[{]/ && index($2, "7-Zip") { print $1; exit }'; }
  pkg_state() { [ -f "$D/drive_c/Program Files/7-Zip/7z.exe" ] && echo installed || echo MISSING; }
  pkg_folder() { [ -d "$D/drive_c/Program Files/7-Zip" ] && echo "STILL THERE" || echo gone; }
  pkg_listed() { asuser personal-os-pc-menu installed 2>/dev/null | grep -c -F "${PKEY:-none}|"; }
  # (the entry that the installer of 7-Zip for .exe files left in the list names the same folder, which the quick way keeps then)
  inwin wine reg delete 'HKLM\Software\Microsoft\Windows\CurrentVersion\Uninstall\7-Zip' /f /reg:64 >/dev/null 2>&1
  calm
  asuser env PERSONAL_OS_NO_WINDOW=1 timeout 600 open-app "$PKG" /qn >/tmp/msi-again.log 2>&1
  calm
  PKEY=$(pkg_key)
  echo "the package installed again: its key: ${PKEY:-none}; the program: $(pkg_state); kind: $(asuser personal-os-pc-menu kind "${PKEY:-none}" 2>&1 | head -n 1)"
  t0=$(date +%s)
  asuser env PERSONAL_OS_NO_WINDOW=1 timeout 500 open-app --uninstall "${PKEY:-none}" >/tmp/msi-un.log 2>&1
  rc=$?
  calm
  echo "the package taken away through the launcher: exit status $rc after $(($(date +%s) - t0)) seconds; its folder: $(pkg_folder); in the list: $(pkg_listed) time(s); says: $(tail -n 2 /tmp/msi-un.log | cut -c 1-120 | tr '\n' ';')"
  asuser env PERSONAL_OS_NO_WINDOW=1 timeout 600 open-app "$PKG" /qn >/tmp/msi-third.log 2>&1
  calm
  PKEY=$(pkg_key)
  SQ=none
  [ -n "$PKEY" ] && SQ=$(python3 -I -c 'import sys; d = sys.argv[1].strip("{}").replace("-", ""); print("".join([d[7 - a] for a in range(8)] + [d[11 - a] for a in range(4)] + [d[15 - a] for a in range(4)] + [d[16 + 2 * a + 1 - s] for a in range(8) for s in range(2)]).upper())' "$PKEY")
  # shellcheck disable=SC2016  # $1 is for the shell that is started here
  asuser sh -c 'echo test > "$1"' sh "$D/drive_c/Program Files/7-Zip/made-by-the-test.txt"
  t0=$(date +%s)
  asuser env PERSONAL_OS_NO_WINDOW=1 timeout 200 open-app --remove-exe-program "${PKEY:-none}" >/tmp/msi-rm.log 2>&1
  rc=$?
  calm
  echo "the package taken away the quick way: exit status $rc after $(($(date +%s) - t0)) seconds; its folder: $(pkg_folder); in the list: $(pkg_listed) time(s); the installer's record: $(grep -a -c -i "$SQ" "$D/system.reg" 2>/dev/null) line(s); says: $(tr '\n' '|' </tmp/msi-rm.log | cut -c 1-300)"
  asuser env PERSONAL_OS_NO_WINDOW=1 timeout 600 open-app "$PKG" /qn >/tmp/msi-last.log 2>&1
  calm
  PKEY=$(pkg_key)
  echo "the package installed once more after the quick way: its key: ${PKEY:-none}; the program: $(pkg_state)"
  asuser env PERSONAL_OS_NO_WINDOW=1 timeout 500 open-app --uninstall "${PKEY:-none}" >/dev/null 2>&1
  calm
  echo "the package taken away at the end: its folder: $(pkg_folder)"
else
  echo "7-Zip package: could not be downloaded, so this part was not tried"
fi
# 0.4.3: a drive that does not work is made new: what is in it is taken away (the programs that run are stopped first), a new one is
# set up the way the first one was, and programs run in it
echo "--- the .exe drive made new"
# shellcheck disable=SC2016  # $1 is for the shell that is started here
asuser sh -c 'echo old > "$1"' sh "$D/drive_c/before-the-reset.txt"
t0=$(date +%s)
asuser env PERSONAL_OS_NO_WINDOW=1 timeout 900 open-app --reset-exe --replace >/tmp/reset.log 2>&1
echo "the drive made new: exit status $? after $(($(date +%s) - t0)) seconds; the old file: $([ -e "$D/drive_c/before-the-reset.txt" ] && echo STILL THERE || echo gone); the new drive: $([ -f "$D/system.reg" ] && echo there || echo MISSING); marks: ours $([ -e "$D.ready" ] && echo there || echo MISSING), fonts $([ -e "$D.fonts-1" ] && echo there || echo MISSING); says: $(tail -n 1 /tmp/reset.log | cut -c 1-120)"
calm
echo "a program in the new drive: $(inwin wine cmd /c ver 2>/dev/null | tr -d '\r' | grep -v '^$' | head -n 1)"
calm
# Facts for later work, printed and not judged: what a .exe program has
# for sound and 3D, what the sandbox hands it of the desktop, and which
# programs of the desktop still show their windows through X11 (those are the
# ones a .exe program could watch).
echo "--- facts: sound, 3D and the screen for .exe programs"
for a in x86_64 i386; do
  d=/usr/lib/$a-linux-gnu/wine/$a-unix
  missing=
  for f in winepulse.so winealsa.so winex11.so winewayland.so opengl32.so winevulkan.so; do
    if [ -f "$d/$f" ]; then
      # (ntdll.so and win32u.so are Wine's own, found by Wine itself and not by this look)
      for lib in $(ldd "$d/$f" 2>/dev/null | awk '/not found/ && $1 !~ /^(ntdll|win32u)[.]so$/ {print $1}'); do missing="$missing $f:$lib"; done
    else
      missing="$missing $f:absent"
    fi
  done
  echo "wine's $a side lacks:${missing:- nothing}"
done
echo "3D drivers: 64-bit $(find /usr/lib/x86_64-linux-gnu/dri -name '*.so' 2>/dev/null | wc -l), 32-bit $(find /usr/lib/i386-linux-gnu/dri -name '*.so' 2>/dev/null | wc -l); Vulkan drivers: $(find /usr/share/vulkan/icd.d -name '*.json' 2>/dev/null | wc -l)"
echo "OpenGL libraries: 64-bit $(find /usr/lib/x86_64-linux-gnu -maxdepth 1 -name 'libGL.so.1' | wc -l), 32-bit $(find /usr/lib/i386-linux-gnu -maxdepth 1 -name 'libGL.so.1' 2>/dev/null | wc -l)"
# shellcheck disable=SC2016  # the variables are for the shell that runs as the user
echo "sound service of this user: $(asuser sh -c 'for s in pulse/native pipewire-0; do [ -S "$XDG_RUNTIME_DIR/$s" ] && printf "%s " "$s"; done')"
# shellcheck disable=SC2016
echo "what a .exe program is handed: $(inwin sh -c 'for s in pulse/native pipewire-0 wayland-0 bus; do [ -S "$XDG_RUNTIME_DIR/$s" ] && printf "%s " "$s"; done; printf "display %s" "$DISPLAY"')"
calm
apt-get install -y --no-install-recommends x11-utils wayland-utils >/dev/null 2>&1
echo "what a program in the sandbox may ask of the desktop: $(asuser timeout 30 personal-os-sandbox -- wayland-info 2>/dev/null | sed -n "s/.*interface: '\([a-z0-9_]*\)'.*/\1/p" | grep -E 'screencopy|virtual_keyboard|virtual_pointer|data_control|foreign_toplevel|layer_shell|security_context|input_inhibit|export_dmabuf|gamma_control|output_power|session_lock' | tr '\n' ' ')"
asuser pcmanfm >/dev/null 2>&1 &
asuser personal-os-settings about >/dev/null 2>&1 &
asuser setsid sh -c 'pkexec true >/dev/null 2>&1; exit 0' &
# (started with what the desktop tells its own programs about the session;
# the browser goes by it when it chooses between X11 and Wayland)
asuser env XDG_SESSION_TYPE=wayland XDG_CURRENT_DESKTOP=labwc:wlroots chromium --no-first-run about:blank >/dev/null 2>&1 &
sleep 16
echo "open now: $(pgrep -c -x pcmanfm) file manager, $(pgrep -c -f bin/personal-os-settings) Settings, $(pgrep -c -x pkexec) password window, $(pgrep -c -x chromium) browser processes"
echo "windows shown through X11 right now: $(asuser xwininfo -root -tree 2>/dev/null | sed -n 's/^ *0x[0-9a-f]* "[^"]*": ("\([^"]*\)" "\([^"]*\)").*/\2/p' | sort -u | tr '\n' ' ')"
pkill -x pkexec
pkill -x chromium
pkill -x pcmanfm
pkill -f bin/personal-os-settings
sleep 3
echo "password window gone with the request: $(pgrep -c -x pkexec) request(s) left"
echo "--- off and on again"
personal-os-module off exe --yes >/dev/null 2>&1
echo "switched off: exit status $?; $(personal-os-module list 2>&1 | head -n 1); open-app then says: $(asuser env PERSONAL_OS_NO_WINDOW=1 open-app "$D/drive_c/windows/notepad.exe" 2>&1 | tail -n 1 | cut -c 1-110)"
personal-os-module on exe --yes >/dev/null 2>&1
echo "switched on again: exit status $?; $(personal-os-module list 2>&1 | head -n 1)"
asuser personal-os-settings apps >/dev/null 2>&1 &
sleep 7
shot apps-5-settings-on
pkill -f bin/personal-os-settings
asuser personal-os-settings network >/dev/null 2>&1 &
sleep 8
shot apps-6-network
pkill -f bin/personal-os-settings
asuser personal-os-settings look >/dev/null 2>&1 &
sleep 7
shot apps-7-look
pkill -f bin/personal-os-settings
# The Wallpaper page of Settings (the pictures that came with the system, the one in use marked), then a ready-made
# picture chosen the way the page chooses it (personal-os-look wallpaper FILE): the picture of the desktop changes and
# the program that shows it (swaybg) is the one for the new picture; then back to the picture that came with the system.
asuser personal-os-settings wallpaper >/dev/null 2>&1 &
sleep 8
shot apps-8-wallpaper
pkill -f bin/personal-os-settings
echo "wallpapers that came with the system: $(find /usr/share/personal-os/wallpapers -name '*.jpg' 2>/dev/null | wc -l); the list: $(grep -vc '^#' /usr/share/personal-os/wallpapers/index.txt 2>&1)"
asuser personal-os-look wallpaper /usr/share/personal-os/wallpapers/ember.jpg >/tmp/wallpaper-set.log 2>&1
echo "wallpaper set to a ready-made picture: exit status $?; $(tr '\n' ' ' < /tmp/wallpaper-set.log | cut -c 1-120)"
sleep 4
echo "the wallpaper program now: $(pgrep -c -x swaybg) running; $(pgrep -a -x swaybg | cut -d' ' -f2- | tr '\n' ';' | cut -c 1-200)"
shot wallpaper-changed
asuser personal-os-look wallpaper default >/tmp/wallpaper-set.log 2>&1
echo "wallpaper back to the picture that came with the system: exit status $?"
sleep 3
echo "the wallpaper program then: $(pgrep -c -x swaybg) running; $(pgrep -a -x swaybg | cut -d' ' -f2- | tr '\n' ';' | cut -c 1-200)"
echo "the look helper: $(asuser personal-os-look show 2>&1 | tr '\n' ' ' | cut -c 1-200)"
# The Start menu, the launcher that the round button of the rail opens, as the person gets it: the picture
# shows where it opens (the bottom left, above the bar) and how big it is (about half of what it was).
asuser fuzzel >/dev/null 2>&1 &
sleep 5
shot start-menu-open
pkill -x fuzzel
sleep 1
# The look, changed the way a person (or a script) changes it: the settings are checked, a clock colour
# reaches the rail that is running, a whole other look is taken and given back. The pictures show it.
echo "--- the look: a change reaches the running desktop"
echo "look check: $(asuser personal-os-look check 2>&1 | tr '\n' ' ' | cut -c 1-160)"
echo "look settings count: $(asuser personal-os-look list 2>&1 | wc -l); changed to begin with: $(asuser personal-os-look list --changed 2>&1 | wc -l)"
t0=$(date +%s%N); asuser personal-os-look apply >/dev/null 2>&1; t1=$(date +%s%N)
echo "making the look's files again takes (ms): $(( (t1 - t0) / 1000000 ))"
asuser personal-os-look set clock.hour.color '#22dd66' clock.minute.color '#ff4d6d' clock.seconds yes >/tmp/look-set.log 2>&1
echo "look set the clock: exit status $?; $(tr '\n' ' ' < /tmp/look-set.log | cut -c 1-160)"
sleep 4
echo "after the change: waybar $(pgrep -c -x waybar), mako $(pgrep -c -x mako), labwc $(pgrep -c -x labwc); the hour's colour in the rail's style: $(grep -c '#22dd66' "/home/$U/.config/waybar/style.css"); the minutes': $(grep -c '#ff4d6d' "/home/$U/.config/waybar/style.css"); seconds on the rail: $(grep -c 'clock#second' "/home/$U/.config/waybar/config")"
shot look-1-clock-colours
# The clock in each of its four designs (the Clock page of Settings), changed the way the page changes it (personal-os-look
# set clock.layout NAME): the rail is stopped and started again, so one rail runs afterwards, it is a new one, and its list
# of things says the new design; the pictures show it. The watch is a picture that a small program draws and the rail
# shows: the toolkit has to be able to read such a picture (an SVG one). The watch's entry is counted where the rail's file
# defines it (its name with a colon after it, one line); the list of things names it once more, without the colon.
echo "the toolkit reads the watch's picture: $(personal-os-clockface svg --at 10:10:30 2>/dev/null | asuser python3 -c 'import sys, gi; gi.require_version("GdkPixbuf", "2.0"); from gi.repository import GdkPixbuf as G; l = G.PixbufLoader.new_with_type("svg"); l.write(sys.stdin.buffer.read()); l.close(); p = l.get_pixbuf(); sys.exit(0 if p and p.get_width() > 0 else 1)' 2>/dev/null && echo yes || echo no); the one that draws the watch: $(command -v personal-os-clockface)"
for d in round card line stacked; do
  was=$(pgrep -x waybar | head -n 1)
  asuser personal-os-look set clock.layout "$d" >/tmp/clock-set.log 2>&1; rc=$?
  sleep 5
  now=$(pgrep -x waybar | head -n 1)
  echo "clock design $d: exit status $rc; rails running: $(pgrep -c -x waybar); a new rail: $([ -n "$now" ] && [ "$now" != "$was" ] && echo yes || echo no); the watch is in the rail's list: $(grep -c '"image#face":' "/home/$U/.config/waybar/config"); the picture of the watch: $([ -s "$RT/personal-os-clock-face.svg" ] && echo made || echo none)"
  shot clock-design-$d
done
asuser personal-os-settings clock >/dev/null 2>&1 &
sleep 8
shot apps-9-clock
pkill -f bin/personal-os-settings
asuser personal-os-look reset clock.layout >/tmp/clock-set.log 2>&1
sleep 5
echo "the clock is back to the digits: exit status $?; rails running: $(pgrep -c -x waybar); the watch is in the rail's list: $(grep -c '"image#face":' "/home/$U/.config/waybar/config")"
asuser personal-os-look preset daylight >/tmp/look-preset.log 2>&1
echo "look preset daylight: exit status $?; $(tr '\n' ' ' < /tmp/look-preset.log | cut -c 1-160)"
sleep 4
if command -v notify-send >/dev/null 2>&1; then asuser notify-send "A notice" "In the light look" >/dev/null 2>&1; fi
echo "after the light look: waybar $(pgrep -c -x waybar), mako $(pgrep -c -x mako), labwc $(pgrep -c -x labwc); the notices program has the light look: $(grep -c 'background-color=#f' "/home/$U/.config/mako/config")"
shot look-2-daylight
asuser personal-os-look reset all >/tmp/look-reset.log 2>&1
echo "look back to the original: exit status $?; changed settings left: $(asuser personal-os-look list --changed 2>&1 | wc -l)"
sleep 4
echo "after going back: waybar $(pgrep -c -x waybar), mako $(pgrep -c -x mako), labwc $(pgrep -c -x labwc); the hour's colour is gone from the rail's style: $(grep -c '#22dd66' "/home/$U/.config/waybar/style.css")"
# The switch in Settings, the way a person uses it: with the pointer, the
# question, and the window that asks for the administrator's password. The
# programs are on the disk already, so this takes a moment.
echo "--- the switch in Settings, clicked"
personal-os-module off exe --yes >/dev/null 2>&1
asuser personal-os-settings apps >/dev/null 2>&1 &
sleep 10
echo "before the click: $(personal-os-module list 2>&1 | head -n 1)"
echo "PERSONAL-OS-SWITCH PC programs"
i=0
while [ "$i" -lt 100 ] && ! personal-os-module list 2>/dev/null | grep -q '^exe|on|'; do sleep 2; i=$((i + 2)); done
echo "after a click on the switch, the question and the password: $(personal-os-module list 2>&1 | head -n 1)"
sleep 10
shot apps-8-switch-clicked
echo "PERSONAL-OS-KEY ret"
sleep 3
pkill -f bin/personal-os-settings
# The address of a cable connection, the way the Network page of Settings sets it (personal-os-network is the program behind it),
# on the real network service (NetworkManager) and the real cable of this virtual PC: the virtual network gives it an address,
# a router and a name server. The connection is put in by hand with those same numbers (so that the network goes on working),
# read back from the system itself, given back to the network, and a gateway outside the network is turned away before anything
# is changed; IPv6 is switched off and on again, and a new cable connection is saved and taken away.
echo "--- the address of a cable connection, through the network program"
nmget() { nmcli -g "$1" connection show uuid "$NETID" 2>&1 | tr '\n' ' ' | sed 's/ *$//; s/^--$//'; }
asuser timeout 90 personal-os-network list --json >/tmp/net-list.json 2>/tmp/net-list.err
echo "the network program lists: exit status $?; $(head -c 160 /tmp/net-list.err | tr '\n' ' ')"
NETIN=$(python3 -c 'import json
try:
    data = json.load(open("/tmp/net-list.json"))
    use = [c for c in data["connections"] if c["kind"] == "wired" and c["active"]]
    print("%s %s" % (use[0]["id"], use[0]["device"]) if use else "")
except Exception as error:
    print("")' 2>/dev/null)
NETID=${NETIN%% *}
NETDEV=${NETIN#* }
[ -n "$NETID" ] || NETDEV=
echo "the cable connection in use: $(nmcli -g connection.id connection show uuid "$NETID" 2>&1 | head -n 1 | cut -c 1-60) on ${NETDEV:-none}"
NETADDR=$(ip -4 -o addr show dev "${NETDEV:-none}" scope global 2>/dev/null | awk '{print $4; exit}')
NETGW=$(ip -4 route show default dev "${NETDEV:-none}" 2>/dev/null | awk '{print $3; exit}')
NETDNS=$(nmcli -g IP4.DNS device show "${NETDEV:-none}" 2>/dev/null | tr '|' '\n' | head -n 1)
echo "the network now: address ${NETADDR:-none}, gateway ${NETGW:-none}, name server ${NETDNS:-none}"
echo "as the system keeps it before: method $(nmget ipv4.method), address '$(nmget ipv4.addresses)', gateway '$(nmget ipv4.gateway)', dns '$(nmget ipv4.dns)'"
if [ -n "$NETID" ] && [ -n "$NETADDR" ] && [ -n "$NETGW" ] && [ -n "$NETDNS" ]; then
  asuser timeout 120 personal-os-network set "$NETID" --ipv4 manual --address "$NETADDR" --gateway "$NETGW" --dns "$NETDNS" >/tmp/net-set.out 2>&1
  echo "set by hand: exit status $?; says: $(tail -n 1 /tmp/net-set.out | cut -c 1-100)"
  i=0
  while [ "$i" -lt 30 ] && ! ip -4 -o addr show dev "$NETDEV" 2>/dev/null | grep -q "inet $NETADDR "; do sleep 1; i=$((i + 1)); done
  echo "set by hand, as the system keeps it: method $(nmget ipv4.method), address '$(nmget ipv4.addresses)', gateway '$(nmget ipv4.gateway)', dns '$(nmget ipv4.dns)'"
  echo "set by hand, as the computer has it: address $(ip -4 -o addr show dev "$NETDEV" scope global | awk '{print $4; exit}'), gateway $(ip -4 route show default dev "$NETDEV" | awk '{print $3; exit}'), name server $(nmcli -g IP4.DNS device show "$NETDEV" 2>/dev/null | tr '|' '\n' | head -n 1)"
  echo "set by hand, the network works (said, not judged): a name is found: $(getent ahosts deb.debian.org >/dev/null 2>&1 && echo yes || echo no); a web site is reached: $(timeout 60 wget -q -T 20 -t 1 -O /dev/null https://deb.debian.org/debian/dists/trixie/InRelease >/dev/null 2>&1 && echo yes || echo no)"
  asuser timeout 120 personal-os-network set "$NETID" --ipv4 auto >/tmp/net-auto.out 2>&1
  echo "given back to the network: exit status $?; says: $(tail -n 1 /tmp/net-auto.out | cut -c 1-100)"
  i=0
  while [ "$i" -lt 40 ] && ! ip -4 -o addr show dev "$NETDEV" scope global 2>/dev/null | grep -q dynamic; do sleep 1; i=$((i + 1)); done
  echo "given back, as the system keeps it: method $(nmget ipv4.method), address '$(nmget ipv4.addresses)', gateway '$(nmget ipv4.gateway)', dns '$(nmget ipv4.dns)'"
  echo "given back, as the computer has it: address $(ip -4 -o addr show dev "$NETDEV" scope global | awk '{print $4; exit}'), from the network: $(ip -4 -o addr show dev "$NETDEV" scope global | grep -q dynamic && echo yes || echo no)"
  asuser timeout 60 personal-os-network set "$NETID" --ipv4 manual --address "$NETADDR" --gateway 203.0.113.1 >/tmp/net-bad.out 2>&1
  echo "a gateway outside the network: exit status $?; says: $(head -n 1 /tmp/net-bad.out | cut -c 1-120); the connection is still: method $(nmget ipv4.method)"
  asuser timeout 60 personal-os-network set "$NETID" --ipv6 off --no-apply >/tmp/net-v6.out 2>&1
  echo "IPv6 off, saved only: exit status $?; as the system keeps it: $(nmget ipv6.method)"
  asuser timeout 60 personal-os-network set "$NETID" --ipv6 auto --no-apply >/tmp/net-v6.out 2>&1
  echo "IPv6 from the network again, saved only: exit status $?; as the system keeps it: $(nmget ipv6.method)"
  asuser timeout 60 personal-os-network add-wired "Test cable" --ipv4 manual --address 192.168.50.5/24 --gateway 192.168.50.1 --dns 192.168.50.1 --no-apply >/tmp/net-add.out 2>&1
  echo "a new cable connection, saved only: exit status $?; says: $(tail -n 1 /tmp/net-add.out | cut -c 1-100)"
  echo "the new one, as the system keeps it: type $(nmcli -g connection.type connection show "Test cable" 2>&1 | head -n 1), method $(nmcli -g ipv4.method connection show "Test cable" 2>&1 | head -n 1), address '$(nmcli -g ipv4.addresses connection show "Test cable" 2>&1 | head -n 1)', gateway '$(nmcli -g ipv4.gateway connection show "Test cable" 2>&1 | head -n 1)', dns '$(nmcli -g ipv4.dns connection show "Test cable" 2>&1 | head -n 1)'"
  asuser timeout 60 personal-os-network forget "Test cable" >/tmp/net-forget.out 2>&1
  echo "taken away again: exit status $?; connections with that name left: $(nmcli -g NAME connection show 2>/dev/null | grep -c '^Test cable$')"
else
  echo "the address was not tried: there is no cable connection in use, or it has no address, router or name server"
fi
# Wi-Fi. A virtual PC has none, so the kernel's own test driver makes two
# radios that hear each other. One becomes a network with a password (run by
# hand here, outside the system's network service, like somebody else's
# router); the other is this computer's Wi-Fi. The test then connects the way
# a person does: in Settings, with the pointer and the keyboard.
echo "--- Wi-Fi through Settings, with two made-up radios"
if modprobe mac80211_hwsim radios=2 2>/dev/null; then
  sleep 8
  STA=$(nmcli -t -f DEVICE,TYPE device status | awk -F: '$2 == "wifi" && $1 ~ /^wl/ { print $1 }' | sed -n 1p)
  AP=$(nmcli -t -f DEVICE,TYPE device status | awk -F: '$2 == "wifi" && $1 ~ /^wl/ { print $1 }' | sed -n 2p)
  echo "radios: this computer's $STA, the network's $AP"
  apt-get install -y --no-install-recommends dnsmasq-base >/dev/null 2>&1
  nmcli device set "$AP" managed no
  sleep 2
  printf '%s\n' 'network={' '  ssid="Dawn Test"' '  mode=2' '  frequency=2437' '  key_mgmt=WPA-PSK' \
    '  proto=RSN' '  pairwise=CCMP' '  psk="sunrise-4821"' '}' > /tmp/ap.conf
  ip link set "$AP" up
  wpa_supplicant -B -i "$AP" -c /tmp/ap.conf -P /run/test-ap.pid >/tmp/ap.log 2>&1
  echo "the made-up network: exit status $?; $(tail -n 1 /tmp/ap.log | cut -c 1-160)"
  ip addr add 192.168.77.1/24 dev "$AP"
  # it hands out addresses (and nothing else: no route, no name server); the firewall lets that in on that radio only
  nft insert rule inet personal_os input iifname "$AP" udp dport 67 accept
  dnsmasq --interface="$AP" --bind-interfaces --port=0 --dhcp-range=192.168.77.20,192.168.77.60,1h \
    --dhcp-option=3 --dhcp-option=6 --pid-file=/run/test-dnsmasq.pid >/tmp/dnsmasq.log 2>&1
  echo "its address service: exit status $?"
  sleep 4
  nmcli device wifi rescan ifname "$STA" >/dev/null 2>&1
  sleep 8
  echo "networks this computer hears: $(nmcli -t -f IN-USE,SSID,SIGNAL,SECURITY device wifi list ifname "$STA" 2>&1 | tr '\n' ';' | cut -c 1-200)"
  asuser personal-os-settings network >/dev/null 2>&1 &
  sleep 12
  shot apps-9-wifi-before
  echo "PERSONAL-OS-WIFI-CONNECT Dawn Test|sunrise-4821"
  i=0
  while [ "$i" -lt 100 ] && ! nmcli -t -f TYPE,STATE,CONNECTION device status | grep -q '^wifi:connected:Dawn Test$'; do sleep 2; i=$((i + 2)); done
  echo "Wi-Fi after connecting through Settings: $(nmcli -t -f DEVICE,TYPE,STATE,CONNECTION device status 2>&1 | grep ':wifi:' | tr '\n' ' ')"
  echo "its address: $(ip -4 -br addr show "$STA" 2>&1 | tr -s ' ')"
  echo "saved networks: $(nmcli -t -f NAME,TYPE connection show 2>&1 | grep 802-11-wireless | tr '\n' ' ')"
  echo "the password, as the system keeps it: $(stat -c '%a %U' "/etc/NetworkManager/system-connections/Dawn Test.nmconnection" 2>&1)"
  echo "password files left behind: $(find "$RT" /tmp -maxdepth 1 -name 'personal-os-wifi.*' 2>/dev/null | wc -l)"
  sleep 6
  shot apps-10-wifi-after
  pkill -f bin/personal-os-settings
  nmcli connection delete "Dawn Test" >/dev/null 2>&1
  [ ! -f /run/test-dnsmasq.pid ] || kill "$(cat /run/test-dnsmasq.pid)" 2>/dev/null
  [ ! -f /run/test-ap.pid ] || kill "$(cat /run/test-ap.pid)" 2>/dev/null
  sleep 1
  modprobe -r mac80211_hwsim 2>/dev/null
else
  echo "Wi-Fi: the kernel's test driver (mac80211_hwsim) could not be loaded, so this part was not tried"
fi
echo "--- films, music and office documents: the switches of Settings, Apps"
mkdir -p /tmp/switch-check
printf 'x' > "/tmp/switch-check/A film #1.avi"
printf 'x' > /tmp/switch-check/clip.mp4
printf 'x' > /tmp/switch-check/letter.docx
python3 -c 'import sys, wave
sound = wave.open(sys.argv[1], "wb")
sound.setnchannels(1)
sound.setsampwidth(2)
sound.setframerate(8000)
sound.writeframes(b"\x00\x10" * 4000)
sound.close()' /tmp/switch-check/half-a-second.wav 2>&1 | head -n 2
chmod -R a+rX /tmp/switch-check
swplan() { asuser personal-os-view --plan "$1" 2>&1 | tr '\n' ' ' | sed 's/ $//' | cut -c 1-200; }
echo "the two switches at first: $(personal-os-module list 2>&1 | grep -E '^(films|office)[|]' | tr '\n' ';')"
echo "files that need a switch open with: $(asuser python3 -c 'try:
    from gi.repository import Gio
    names = ("x.avi", "x.mov", "x.wmv", "x.mpg", "x.flv", "x.3gp", "x.wma", "x.docx", "x.doc", "x.xlsx", "x.xls", "x.pptx", "x.ppt", "x.odt",
             "x.ods", "x.rtf")
    other = []
    for name in names:
        kind = Gio.content_type_guess(name, None)[0]
        app = Gio.AppInfo.get_default_for_type(kind, False)
        if app is None or app.get_id() != "personal-os-view.desktop":
            other.append("%s (%s): %s" % (name, kind, app.get_id() if app else "nothing"))
    print("the viewer for %d of %d" % (len(names) - len(other), len(names)) + ((" (" + ", ".join(other[:4]) + ")") if other else ""))
except Exception as error:
    print("unreadable:", error)' 2>&1 | head -n 1 | cut -c 1-300)"
echo "with the switches off: a film that the browser cannot play: $(swplan "/tmp/switch-check/A film #1.avi"); one that it can: $(swplan /tmp/switch-check/clip.mp4 | cut -d' ' -f1-3); a letter: $(swplan /tmp/switch-check/letter.docx)"
pkill -f bin/personal-os-settings >/dev/null 2>&1
sleep 1
asuser personal-os-view "/tmp/switch-check/A film #1.avi" >/dev/null 2>&1 &
sleep 7
echo "Settings opened at the switch for that film: $(pgrep -c -f 'bin/personal-os-settings apps --want films')"
shot apps-9-the-switch-for-a-film
pkill -f bin/personal-os-settings
# (were the switch on by mistake, the film would have gone to the player: it must not stay on the screen for what follows)
pkill -u "${U:-user}" -x vlc >/dev/null 2>&1
# (the look for updates, fifteen minutes after the start, is kept out of the way of the package work here)
systemctl stop personal-os-update.timer personal-os-update.service >/dev/null 2>&1 || true
t0=$(date +%s)
timeout 900 personal-os-module on films --yes >/tmp/films-on.log 2>&1
echo "turning films and music on: status $? after $(($(date +%s) - t0)) seconds; the player: $(command -v vlc || echo not there); it says: $(asuser vlc --version 2>/dev/null | head -n 1 | cut -c 1-30)"
grep -E '^personal-os-module: |^E: ' /tmp/films-on.log | cut -c 1-200 | head -n 6 | sed 's/^/the switch program says: /'
grep -E 'newly installed|Need to get|After this operation' /tmp/films-on.log | head -n 3 | sed 's/^/apt says for the player: /'
echo "with films and music on: the switch: $(personal-os-module list 2>&1 | grep '^films|'); the film: $(swplan "/tmp/switch-check/A film #1.avi"); the one that the browser can play: $(swplan /tmp/switch-check/clip.mp4); a letter: $(swplan /tmp/switch-check/letter.docx | cut -d' ' -f1-5)"
echo "the player plays a sound file to the end: status $(asuser timeout 60 vlc -I dummy --aout dummy --play-and-exit /tmp/switch-check/half-a-second.wav vlc://quit >/dev/null 2>&1; echo $?)"
timeout 900 personal-os-module off films --yes --remove >/tmp/films-off.log 2>&1
echo "turning films and music off, with its programs: status $?; the player: $(command -v vlc || echo gone); the switch: $(personal-os-module list 2>&1 | grep '^films|'); the film again: $(swplan "/tmp/switch-check/A film #1.avi" | cut -d' ' -f1-5)"
grep -E '^personal-os-module: |^E: ' /tmp/films-off.log | cut -c 1-200 | head -n 6 | sed 's/^/the switch program says, turning off: /'
systemctl start personal-os-update.timer >/dev/null 2>&1 || true
echo "the apps part took $(($(date +%s) - abegan)) seconds"
echo PERSONAL-OS-APPS-END
# phone apps, the way a person gets them: the switch program that Settings
# runs sets Waydroid up from its makers' package source (key pinned) and
# fetches the phone system; an app file from outside is then opened with
# open-app, like a double-click, which starts Android, installs the app and
# opens it.
echo PERSONAL-OS-ANDROID-BEGIN
nbegan=$(date +%s)
pkill -x wineserver 2>/dev/null
ash() { printf '%s\n' "$*" | timeout 40 waydroid shell 2>/dev/null | tr -d '\r'; }
echo "kinds of apps: $(personal-os-module list 2>&1 | tr '\n' ';')"
echo "what the switch says about this computer: $(personal-os-module show apk 2>&1 | grep -E '^(verdict|ram_total_mb|ram_free_mb|memory_words)=' | tr '\n' ';' | cut -c 1-500)"
free -m | sed -n 2p | sed 's/^/memory (MB) before: /'
df -m / | tail -n 1 | awk '{print "disk used before (MB): " $3}'
# Turned on the way a person does it: the switch in Settings, the warning
# about memory that a computer of this size gets, the administrator's
# password. Should the test's own clicking miss, the program behind the
# switch is run by hand, so that the rest can still be tried.
asuser personal-os-settings apps >/dev/null 2>&1 &
sleep 9
t0=$(date +%s)
echo "PERSONAL-OS-SWITCH phone apps|warning"
i=0
# (the switch program itself, not the password window that waits before it)
while [ "$i" -lt 80 ] && ! pgrep -f '^/bin/sh /usr/local/bin/personal-os-module on apk' >/dev/null; do sleep 2; i=$((i + 2)); done
if pgrep -f '^/bin/sh /usr/local/bin/personal-os-module on apk' >/dev/null; then
  echo "the switch in Settings started the set-up: 1"
  sleep 20
  shot android-1-working
  i=0
  while [ "$i" -lt 2400 ] && pgrep -f '^/bin/sh /usr/local/bin/personal-os-module on apk' >/dev/null; do sleep 5; i=$((i + 5)); done
  echo "turning phone apps on: finished $(($(date +%s) - t0)) seconds after the click"
  sleep 8
  shot android-1-turned-on
  echo "PERSONAL-OS-KEY ret"
  sleep 3
else
  echo "the switch in Settings started the set-up: 0"
  shot android-1-not-started
  echo "PERSONAL-OS-KEY esc"
  sleep 2
  pkill -x pkexec
  pkill -f bin/personal-os-settings
  timeout 2400 personal-os-module on apk --yes >/tmp/android-on.log 2>&1
  echo "turning phone apps on by hand instead: exit status $? after $(($(date +%s) - t0)) seconds"
  grep -E '^STEP: |^personal-os-(module|add-android): |^E: ' /tmp/android-on.log | cut -c 1-240 | head -n 16 | sed 's/^/switch says: /'
fi
pkill -f bin/personal-os-settings
tr '\r' '\n' </var/log/personal-os-phone.log 2>/dev/null | grep -v -E '^[[:space:]]*$|Downloading' | tail -n 4 | cut -c 1-200 | sed 's/^/fetching the phone system: /'
echo "kinds of apps now: $(personal-os-module list 2>&1 | grep '^apk|' | head -n 1)"
echo "waydroid: $(waydroid --version 2>&1 | head -n 1); packages now: $(dpkg-query -W 2>/dev/null | wc -l)"
df -m / | tail -n 1 | awk '{print "disk used after (MB): " $3}'
echo "the phone system on the disk: $(du -sm /var/lib/waydroid 2>/dev/null | cut -f1) MB; downloads: $(tr '\r' '\n' </var/log/personal-os-phone.log 2>/dev/null | grep -o 'MB/[0-9.]* MB' | sort -u | tr '\n' ' ')"
echo "its own check: $(personal-os-add-phone-apps --check 2>&1 | tail -n 1)"
personal-os-add-phone-apps --check 2>&1 | grep -v '^PASS' | grep -v '^summary' | cut -c 1-200 | sed 's/^/its own check: /'
echo "where apt would take things from: waydroid $(apt-cache policy waydroid 2>/dev/null | grep -c 'repo[.]waydro[.]id') line(s) from Waydroid's source; lxc: $(apt-cache policy lxc 2>/dev/null | sed -n 's/^ *Candidate: //p')"
other=$(cat /var/lib/apt/lists/repo.waydro.id_*Packages 2>/dev/null | sed -n 's/^Package: //p' | sort -u | grep -v -x -e waydroid -e python3-gbinder -e libgbinder -e libglibutil | head -n 1)
echo "packages that source offers: $(cat /var/lib/apt/lists/repo.waydro.id_*Packages 2>/dev/null | sed -n 's/^Package: //p' | sort -u | tr '\n' ' ' | cut -c 1-400)"
if [ -n "$other" ]; then
  echo "one it may not deliver ($other): $(apt-cache policy "$other" 2>/dev/null | grep -E 'Candidate:|^ *-?[0-9]+ https://repo' | tr -s ' ' | tr '\n' ';' | cut -c 1-200)"
fi
echo "services: Waydroid's $(systemctl is-enabled waydroid-container.service 2>&1)/$(systemctl is-active waydroid-container.service 2>&1), the container tools' own network $(systemctl is-enabled lxc-net.service 2>&1)/$(systemctl is-active lxc-net.service 2>&1)"
# an app from outside, opened like a double-click
asuser mkdir -p "/home/$U/Downloads"
A="/home/$U/Downloads/F-Droid.apk"
if command -v waydroid >/dev/null 2>&1 && asuser timeout 240 wget -q -O "$A" https://f-droid.org/F-Droid.apk && [ -s "$A" ]; then
  echo "an app from outside, F-Droid: $(stat -c %s "$A") bytes, sha256 $(sha256sum "$A" | cut -c 1-64), seen as $(asuser open-app --detect "$A" 2>&1)"
  t0=$(date +%s)
  asuser open-app "$A" >/tmp/android-open.log 2>&1 &
  sleep 9
  shot android-2-starting
  i=0
  while [ "$i" -lt 420 ] && ! asuser timeout 30 waydroid app list 2>/dev/null | grep -q 'org.fdroid.fdroid'; do sleep 5; i=$((i + 5)); done
  echo "Android's list of apps has it: $(asuser timeout 40 waydroid app list 2>/dev/null | grep -c 'packageName: org.fdroid.fdroid'), $(($(date +%s) - t0)) seconds after the double-click"
  echo "Android started for the app: $(asuser timeout 30 waydroid status 2>/dev/null | grep -c -E '^Session:[[:space:]]*RUNNING')"
  sleep 45
  shot android-3-app
  tail -n 4 /tmp/android-open.log | cut -c 1-200 | sed 's/^/open-app says: /'
  echo "Android says: release $(ash getprop ro.build.version.release), system $(ash getprop ro.lineage.version | tail -n 1), programs for $(ash getprop ro.product.cpu.abilist), graphics by $(ash getprop ro.hardware.egl)"
  free -m | sed -n 2p | sed 's/^/memory (MB) with a phone app open: /'
  echo "each person's Android data: $(du -sm "/home/$U/.local/share/waydroid" 2>/dev/null | cut -f1) MB"
  echo "address translation for Android: $(nft list table ip personal_os_nat 2>/dev/null | grep -o 'packets [0-9]*' | head -n 1)"
  grep -n -i -E 'iptables|nft|dnsmasq|net[.]sh' /var/lib/waydroid/waydroid.log 2>/dev/null | tail -n 6 | cut -c 1-220 | sed 's/^/waydroid log, network: /'
  echo "audit with phone apps on: $(personal-os-audit 2>&1 | tail -n 1)"
  personal-os-audit 2>&1 | grep -E '^(FAIL|WARN)' | cut -c 1-220 | sed 's/^/audit: /'
  # not judged: each phone app in a window of its own (open-app chose that the
  # first time), and where the kernel counts what Android takes
  echo "a window for each phone app: this person's setting is '$(asuser timeout 20 waydroid prop get persist.waydroid.multi_windows 2>/dev/null | tail -n 1)'"
  echo "windows now: $(asuser personal-os-tasks --windows 2>&1 | cut -c 1-110 | tr '\n' ';')"
  echo "apps now: $(asuser personal-os-tasks --list 2>&1 | cut -c 1-110 | tr '\n' ';')"
  for d in $(find /sys/fs/cgroup -maxdepth 4 -type d -name '*waydroid*' 2>/dev/null | head -n 6); do
    echo "the kernel's count for Android: ${d#/sys/fs/cgroup} $(awk '{printf "%d MB", $1 / 1048576}' "$d/memory.current" 2>/dev/null), $(wc -l < "$d/cgroup.procs" 2>/dev/null) processes directly in it"
  done
  # Apps and memory while Android runs: its line, and stopping it from there
  asuser env XDG_SESSION_TYPE=wayland XDG_CURRENT_DESKTOP=labwc:wlroots personal-os-run personal-os-tasks >/dev/null 2>&1 &
  sleep 9
  shot android-4-apps-and-memory
  echo "the phone-system line in Apps and memory: $(asuser personal-os-tasks --list 2>&1 | grep '^phone|' | cut -c 1-100)"
  PANEL=$(asuser personal-os-tasks --list 2>/dev/null | grep '|Apps and memory|' | head -n 1 | cut -d'|' -f1)
  [ -z "$PANEL" ] || asuser personal-os-tasks --close "$PANEL" >/dev/null 2>&1
  echo "stopped from there: $(asuser personal-os-tasks --stop-phone 2>&1 | tail -n 1); Android running afterwards: $(asuser timeout 30 waydroid status 2>/dev/null | grep -c -E '^Session:[[:space:]]*RUNNING')"
else
  echo "an app from outside, F-Droid: not tried (phone apps are not on, or the file could not be downloaded)"
fi
asuser personal-os-settings apps >/dev/null 2>&1 &
sleep 8
shot android-5-settings-on
pkill -f bin/personal-os-settings
personal-os-module off apk --yes >/tmp/android-off.log 2>&1
echo "switched off: exit status $?; $(personal-os-module list 2>&1 | sed -n 2p); open-app then says: $(asuser env PERSONAL_OS_NO_WINDOW=1 open-app "$A" 2>&1 | tail -n 1 | cut -c 1-110)"
sleep 6
echo "after switching off: Android running $(pgrep -c -f 'lxc-start.*waydroid'), its service $(systemctl is-active waydroid-container.service 2>&1)"
free -m | sed -n 2p | sed 's/^/memory (MB) after switching off: /'
echo "the Android part took $(($(date +%s) - nbegan)) seconds"
echo PERSONAL-OS-ANDROID-END
# One greedy app must not take the whole computer. Programs that try to take
# all the memory, then all the processor, are
# started the way the launcher starts an app (personal-os-run), and while
# they rage a clock in another app and the start of a small window program
# show how long everything else had to wait.
echo PERSONAL-OS-SMOOTH-BEGIN
sbegan=$(date +%s)
asuser timeout 20 waydroid session stop >/dev/null 2>&1
pkill -x wineserver 2>/dev/null
sleep 3
echo "memory: $(free -m | sed -n 2p | tr -s ' '); compressed store: $(swapon --show=NAME,SIZE,USED --noheadings 2>/dev/null | tr -s ' ' | tr '\n' ';')"
echo "kept-in-memory guard: $(cat /sys/kernel/mm/lru_gen/enabled 2>/dev/null) / $(cat /sys/kernel/mm/lru_gen/min_ttl_ms 2>/dev/null) ms; last resort: earlyoom $(systemctl is-active earlyoom.service 2>&1)"
echo "what the session may share out: $(cat /sys/fs/cgroup/user.slice/user-1000.slice/cgroup.subtree_control 2>&1); its manager: $(cat /sys/fs/cgroup/user.slice/user-1000.slice/user@1000.service/cgroup.subtree_control 2>&1)"
for sid in $(loginctl show-user "$U" -p Sessions --value 2>/dev/null); do
  echo "the desktop's own session $sid: $(systemctl show "session-$sid.scope" -p MemoryLow -p CPUWeight 2>&1 | tr '\n' ' ')"
done
echo "the terminal this runs in (opened with the desktop's shortcut) is an app of its own: $(sed -n 's|.*/||p' "/proc/$(pgrep -x foot | head -n 1)/cgroup" 2>/dev/null | head -n 1)"
# A helper for the two things the desktop is asked here from outside: calling
# a window back the way the rail does on a click, and moving the pointer over
# a window many times. It borrows the few words of Wayland from Apps and memory.
cat > /tmp/hand.py <<'EOF'
import importlib.machinery, importlib.util, struct, sys, time
loader = importlib.machinery.SourceFileLoader("tasks", "/usr/local/bin/personal-os-tasks")
tasks = importlib.util.module_from_spec(importlib.util.spec_from_loader("tasks", loader))
loader.exec_module(tasks)
desk = tasks.screen()
if desk is None:
    sys.exit("no desktop to ask")
mine = [w for w in desk.windows.values() if sys.argv[2].lower() in w["app_id"].lower()]
if sys.argv[1] == "callback":
    for window in mine:
        desk.call_back(window)
    desk.sync()
    print("%d window(s) called back" % len(mine))
elif sys.argv[1] == "flood":
    if "zwlr_virtual_pointer_manager_v1" not in desk.offered:
        sys.exit("the desktop offers no pointer that a program can move")
    maker = desk.bind("zwlr_virtual_pointer_manager_v1", 1, "other")
    hand = desk.new("other")
    desk.send(maker, 0, struct.pack("<II", desk.seat, hand))
    for window in mine:
        desk.send(window["id"], 0)              # full size, so that the pointer is over it for sure
        desk.call_back(window)
    desk.sync()
    time.sleep(1)
    for step in range(int(sys.argv[3])):
        now = int(time.monotonic() * 1000) & 0xffffffff
        desk.send(hand, 1, struct.pack("<IIIII", now, 3000 + step % 4000, 3000 + (step // 7) % 4000, 10000, 10000))
        desk.send(hand, 4)
        time.sleep(0.001)
        if step % 200 == 0:
            desk.wait(0)
    desk.sync()
    print("the pointer moved %s times over %d window(s)" % (sys.argv[3], len(mine)))
EOF
# The desktop is patient with a program that does not answer: its small
# library is loaded into the desktop program and into nothing else, and a
# terminal that is stopped on purpose, with its window on the screen, still
# has its connection after twelve seconds of pointer movement over it.
# (Without the library this desktop program ends such a connection after
# about a second and a half.)
L=$(pgrep -x labwc | head -n 1)
echo "the desktop's library for slow programs: in the desktop program $(grep -c patient-desktop "/proc/$L/maps" 2>/dev/null) times, in the rail $(grep -c patient-desktop "/proc/$(pgrep -x waybar | head -n 1)/maps" 2>/dev/null), in this terminal $(grep -c patient-desktop "/proc/$(pgrep -x foot | head -n 1)/maps" 2>/dev/null)"
asuser foot --app-id=flood-test -e sleep 600 >/dev/null 2>&1 &
sleep 3
FP=$(pgrep -u "$U" -f 'foot --app-id=flood-test' | head -n 1)
if [ -n "$FP" ]; then
  kill -STOP "$FP"
  echo "a stopped terminal: $(asuser python3 /tmp/hand.py flood flood-test 12000 2>&1 | tail -n 1)"
  kill -CONT "$FP"
  sleep 3
  echo "afterwards: its process is there: $(pgrep -u "$U" -f 'foot --app-id=flood-test' | grep -c .), its window is there: $(asuser personal-os-tasks --windows 2>&1 | grep -c '^flood-test|'), connections the desktop ended: $(journalctl -b -t labwc --since '-2 min' --no-pager 2>/dev/null | grep -c 'error in client communication')"
  pkill -u "$U" -f 'foot --app-id=flood-test'
else
  echo "the terminal for the pointer test did not start"
fi
sleep 2
# "Apps and memory": what each app takes, sleep and wake, fast, close. Real
# apps are started the way the rail starts them, and the program is worked
# from here by its words; its window is opened by a click on the dial at the
# left of this terminal's title, and one of its buttons is pressed.
tasks() { asuser personal-os-tasks "$@" 2>&1; }
frozen() { grep -c '^frozen 1' "$cg/$1/cgroup.events" 2>/dev/null; }
# (a browser with four real pages, so that the numbers are a browser's)
asuser env XDG_SESSION_TYPE=wayland XDG_CURRENT_DESKTOP=labwc:wlroots personal-os-run chromium --no-first-run https://en.wikipedia.org/wiki/Moon https://en.wikipedia.org/wiki/Mount_Everest https://www.openstreetmap.org/ https://www.nasa.gov/ >/dev/null 2>&1 &
asuser env XDG_SESSION_TYPE=wayland XDG_CURRENT_DESKTOP=labwc:wlroots personal-os-run pcmanfm >/dev/null 2>&1 &
sleep 40
echo "apps, as the program lists them:"
tasks --list | cut -c 1-160 | sed 's/^/  /'
echo "windows, and whose they are:"
tasks --windows | cut -c 1-160 | sed 's/^/  /'
# all of the memory in parts that add up to 100 %: the parts, as the program tells them from a terminal
asuser personal-os-tasks --memory >/tmp/memory-parts.txt 2>&1; memory_status=$?
echo "all of the memory, in parts:"
cut -c 1-170 /tmp/memory-parts.txt | sed 's/^/  /'
echo "all of the memory in parts: exit status $memory_status; $(grep -v '^  ' /tmp/memory-parts.txt | grep -v '^total|' | awk -F'|' '{ n++; p += $4; m += $3 } END { printf "%d parts, %d percent, %d MB", n, p, m }'); whole: $(grep '^total|' /tmp/memory-parts.txt | cut -d'|' -f3,4 | tr '|' ' ')"
echo "this computer counts $(awk '/^MemTotal:/ {print int($2 / 1024)}' /proc/meminfo) MB for programs; the parts say the whole is $(grep '^total|' /tmp/memory-parts.txt | cut -d'|' -f3) MB"
B=$(tasks --list | grep '|Web browser|' | head -n 1 | cut -d'|' -f1)
F=$(tasks --list | grep '|Files|' | head -n 1 | cut -d'|' -f1)
cg="/sys/fs/cgroup/user.slice/user-$(id -u "$U").slice/user@$(id -u "$U").service/app.slice"
if [ -n "$B" ]; then
  before=$(awk '/^MemAvailable:/ {print int($2 / 1024)}' /proc/meminfo)
  echo "the browser before: $(($(cat "$cg/$B/memory.current") / 1048576)) MB in memory, $(($(cat "$cg/$B/memory.swap.current") / 1048576)) MB in the compressed store, $(wc -l < "$cg/$B/cgroup.procs") processes"
  t0=$(date +%s%N)
  echo "put to sleep: $(tasks --sleep "$B") (that took $(( ($(date +%s%N) - t0) / 1000000 )) ms)"
  sleep 3
  echo "the browser asleep: $(($(cat "$cg/$B/memory.current") / 1048576)) MB in memory, $(($(cat "$cg/$B/memory.swap.current") / 1048576)) MB in the compressed store; stopped: $(frozen "$B"); free memory went from $before to $(awk '/^MemAvailable:/ {print int($2 / 1024)}' /proc/meminfo) MB"
  echo "the list says: $(tasks --list | grep "^$B" | cut -d'|' -f2-); its window: $(tasks --windows | grep -i 'chromium' | cut -d'|' -f1,3 | tr '\n' ' ')"
  echo "windows shown through X11 right now: $(asuser xwininfo -root -tree 2>/dev/null | sed -n 's/^ *0x[0-9a-f]* "[^"]*": ("\([^"]*\)" "\([^"]*\)").*/\2/p' | sort -u | tr '\n' ' ')"
  echo "the watcher that wakes it when its window is called back: $(asuser systemctl --user is-active personal-os-tasks-watch.service 2>&1)"
  u0=$(awk '/^usage_usec/ {print $2}' "$cg/$B/cpu.stat"); sleep 4
  echo "processor time it took while asleep: $(( $(awk '/^usage_usec/ {print $2}' "$cg/$B/cpu.stat") - u0 )) millionths of a second in 4 seconds"
  shot smooth-1-browser-asleep
  # its window is called back the way the rail does on a click: by a second program, which wakes nothing itself
  t0=$(date +%s%N)
  echo "from outside: $(asuser python3 /tmp/hand.py callback chromium 2>&1 | tail -n 1)"
  n=0
  while [ "$(frozen "$B")" = 1 ] && [ $n -lt 40 ]; do sleep 0.25; n=$((n + 1)); done
  echo "after its window was called back: stopped: $(frozen "$B"), about $(( ($(date +%s%N) - t0) / 1000000 )) ms after the call"
  sleep 4
  echo "the browser awake again: $(($(cat "$cg/$B/memory.current") / 1048576)) MB in memory, $(wc -l < "$cg/$B/cgroup.procs") processes, still there: $(pgrep -c -x chromium); its window: $(tasks --windows | grep -i '^chromium' | cut -d'|' -f1,3 | tr '\n' ' ')"
  echo "asleep once more: $(tasks --sleep "$B"); woken from the program: $(tasks --wake "$B"); stopped: $(frozen "$B"); its window: $(tasks --windows | grep -i '^chromium' | cut -d'|' -f1,3 | tr '\n' ' ')"
  echo "made fast: $(tasks --fast "$B"); its weight at the processor: $(cat "$cg/$B/cpu.weight"), slowed down above: $(cat "$cg/$B/memory.high")"
  echo "everything for the browser: $(tasks --all-for "$B")"
  echo "the list says: $(tasks --list | cut -d'|' -f2,5 | tr '\n' ';')"
  echo "all woken: $(tasks --wake-all)"
  echo "ordinary again: $(tasks --normal "$B"); weight $(cat "$cg/$B/cpu.weight"), slowed down above: $(cat "$cg/$B/memory.high")"
else
  echo "the browser did not show up as an app of its own, so sleep and wake were not tried"
fi
# the window itself: this terminal to the front, a click on the dial of its title
asuser python3 /tmp/hand.py callback foot >/dev/null 2>&1
sleep 2
echo "PERSONAL-OS-DIAL Terminal"
sleep 14
echo "a click on the dial at the left of a window's title opened Apps and memory: $(tasks --windows | grep -c '^personal-os-tasks|') window"
shot smooth-2-apps-and-memory
# ... and one of its buttons: Sleep, in the row of the file manager
if [ -n "$F" ]; then
  echo "PERSONAL-OS-PRESS Sleep|Files"
  sleep 14
  echo "after the button Sleep in the row Files: stopped: $(frozen "$F"); its window: $(tasks --windows | grep '^pcmanfm' | cut -d'|' -f1,3 | tr '\n' ' ')"
  shot smooth-3-files-asleep
  echo "from outside: $(asuser python3 /tmp/hand.py callback pcmanfm 2>&1 | tail -n 1)"
  sleep 3
  echo "after its window was called back: stopped: $(frozen "$F")"
fi
[ -z "$B" ] || echo "closed from the list: $(tasks --close "$B")"
sleep 5
echo "the browser after that: $(pgrep -c -x chromium) processes"
PANEL=$(tasks --list | grep '|Apps and memory|' | head -n 1 | cut -d'|' -f1)
[ -z "$PANEL" ] || tasks --close "$PANEL" >/dev/null
pkill -x pcmanfm
pkill -x chromium
sleep 2
cat > /tmp/hog.py <<'EOF'
import os, sys, time
chunks, size, start = [], 0, time.time()
while True:
    chunks.append(os.urandom(32 * 1024 * 1024))      # cannot be squeezed: the worst case for the compressed store
    size += 32
    print("%d MB after %.1f s" % (size, time.time() - start), flush=True)
EOF
# What is busy while nothing is asked of the computer: watched for ten seconds (the second picture
# of "top" covers the whole ten seconds), the programs that took the processor most, and the
# plain total. Only reported: a list like this shows what makes a quiet computer feel busy.
sleep 5
top -b -n 2 -d 10 -w 200 2>/dev/null | awk '
  /^top - /          { n++ }
  n == 2 && /^%Cpu/  { sub(/^%Cpu[(]s[)]: */, ""); print "at rest: the processor: " $0 }
  n == 2 && $1 ~ /^[0-9]+$/ && $9 + 0 >= 0.5 { c++; if (c <= 6) printf "at rest: busy: %s%% of one processor, %s\n", $9, $12 }
  END { if (n == 2 && !c) print "at rest: busy: nothing takes as much as half a percent of a processor" }'
echo "at rest: memory: $(free -m | sed -n 2p | tr -s ' ')  swap in use: $(free -m | sed -n 3p | awk '{print $3}') MB"
# probe: how long a small window program takes to open and close, in ms
probe() { _t=$(date +%s%N); asuser timeout 120 foot -e true >/dev/null 2>&1; echo $(( ($(date +%s%N) - _t) / 1000000 )); }
# longest_pause FILE: the longest wait between two ticks of the clock, beyond its own 100 ms
longest_pause() { awk 'NR > 1 { d = ($1 - last) / 1000000 - 100; if (d > m) m = d } { last = $1 } END { printf "%d", m }' "$1" 2>/dev/null; }
echo "a small window program opens and closes in: $(probe) $(probe) $(probe) ms (nothing else going on)"
# greedy WHAT NAME COMMAND...: start it, watch until it is gone (at most 150 s)
greedy() {
  what=$1; name=$2; shift 2
  : > /tmp/ticks
  asuser personal-os-run sh -c 'while :; do date +%s%N; sleep 0.1; done' >> /tmp/ticks 2>/dev/null &
  sleep 2
  shell_before="$(pgrep -x labwc | head -n 1) $(pgrep -x waybar | head -n 1)"
  low=$(awk '/^MemAvailable:/ {print int($2 / 1024)}' /proc/meminfo)
  t0=$(date +%s)
  "$@" > "/tmp/$name.log" 2>&1 &
  gp=$!
  sleep 2
  asuser systemctl --user list-units 'app-personalos-python3-*' --no-legend --plain 2>/dev/null | awk '{print $1}' | head -n 1 > /tmp/unit
  [ ! -s /tmp/unit ] || echo "$what: its compartment: $(asuser systemctl --user show "$(cat /tmp/unit)" -p MemoryHigh -p MemoryMax -p MemorySwapMax -p CPUWeight 2>&1 | tr '\n' ' ')"
  probes=
  while kill -0 "$gp" 2>/dev/null && [ $(($(date +%s) - t0)) -lt 150 ]; do
    probes="$probes $(probe)"
    a=$(awk '/^MemAvailable:/ {print int($2 / 1024)}' /proc/meminfo)
    [ "$a" -ge "$low" ] || low=$a
    sleep 2
  done
  lived=$(($(date +%s) - t0))
  if kill -0 "$gp" 2>/dev/null; then
    pkill -f /tmp/hog.py
    how="still running after 150 seconds, so the test ended it"
  else
    wait "$gp"
    how="ended with status $?"
  fi
  sleep 2
  pkill -u "$U" -f 'date [+]%s%N' 2>/dev/null
  pkill -u "$U" -f 'while :; do date' 2>/dev/null
  echo "$what: $how after $lived seconds; it got to $(tail -n 1 "/tmp/$name.log" | cut -c 1-60)"
  echo "$what: meanwhile the clock in another app paused for at most $(longest_pause /tmp/ticks) ms, a small window program opened in$probes ms, free memory fell to $low MB"
  echo "$what: desktop still the same: $([ "$shell_before" = "$(pgrep -x labwc | head -n 1) $(pgrep -x waybar | head -n 1)" ] && echo yes || echo NO)"
  journalctl -b --since "-4 min" --no-pager 2>/dev/null | grep -i -E 'out of memory|oom-kill|earlyoom.*(sending|killing|low memory)|Killed process' | tail -n 3 | cut -c 1-220 | sed "s/^/$what: the system noted: /"
}
greedy "greedy for memory, as an app" hog1 asuser personal-os-run python3 /tmp/hog.py
sleep 5
echo "memory afterwards: $(free -m | sed -n 2p | tr -s ' ')"
# the same program with every limit taken away: what is left is the computer's last resort
greedy "greedy for memory, limits taken away" hog2 asuser systemd-run --user --scope --quiet --collect -p MemoryHigh=infinity -p MemoryMax=infinity -p MemorySwapMax=infinity python3 /tmp/hog.py
sleep 5
echo "memory afterwards: $(free -m | sed -n 2p | tr -s ' ')"
# the processor: four times as many busy loops as there are processors
n=$(($(nproc) * 4))
: > /tmp/ticks
asuser personal-os-run sh -c 'while :; do date +%s%N; sleep 0.1; done' >> /tmp/ticks 2>/dev/null &
sleep 2
asuser personal-os-run sh -c "i=0; while [ \$i -lt $n ]; do (while :; do :; done) & i=\$((i + 1)); done; sleep 30; kill 0" >/dev/null 2>&1 &
sleep 4
p1=$(probe); p2=$(probe); p3=$(probe); p4=$(probe)
sleep 6
echo "greedy for the processor ($n busy loops on $(nproc) processors), as an app: the clock in another app paused for at most $(longest_pause /tmp/ticks) ms, a small window program opened in $p1 $p2 $p3 $p4 ms; load: $(cut -d' ' -f1-3 /proc/loadavg)"
pkill -u "$U" -f 'while :; do' 2>/dev/null
pkill -u "$U" -f 'date [+]%s%N' 2>/dev/null
sleep 2
echo "the smoothness part took $(($(date +%s) - sbegan)) seconds"
echo PERSONAL-OS-SMOOTH-END
# The virtual PC: the other system itself, or any system on a disc, in a window of its own. A Windows
# disc and a licence are not to be had here, so this tests what does not need them,
# with the real QEMU of this system: that the layer is refused on a small computer and
# installs on a bigger one, that a virtual PC with all its parts (firmware with Secure Boot,
# TPM, disk, disc, network, screen, sound) starts in an app compartment of its own, has a
# window, is named in Apps and memory, opens no door to the network, and ends cleanly with
# its TPM. QEMU runs in a safety cage (bubblewrap): what it can see and do is looked at from
# outside (its powers, its own namespaces, the files and folders it is shown), and a cage that
# is ended by its first program takes everything in it along. A small disc made here stands in
# for the Windows disc. It is not signed, so Secure Boot must refuse it, and the same disc must
# start on a virtual PC made without Secure Boot. If a virtual PC does not start in its cage,
# one more is started without the cage, to tell whether the cage is the reason.
echo PERSONAL-OS-VMPC-BEGIN
pbegan=$(date +%s)
PV="/home/$U/.local/share/personal-os/vm"
# vm ARGUMENTS: the program of the layer, as the desktop user (no window may ask a question here)
vm() { asuser env PERSONAL_OS_NO_WINDOW=1 PERSONAL_OS_FREE_MB=200000 PERSONAL_OS_STOP_WAIT=8 timeout 300 personal-os-vm "$@"; }
# qmp NAME COMMAND [SECONDS]: a word to the control socket of a running virtual PC
qmp() { asuser timeout 400 python3 /tmp/qmp.py "$RT/personal-os-vm/$1/qmp.sock" "$2" "${3:-}" 2>&1 | tail -n 1; }
cat > /tmp/qmp.py <<'EOF'
import json, socket, sys, time
# usage: qmp.py SOCKET COMMAND [SECONDS]
# COMMAND settle: wait until the screen has something on it and hardly changes any more (a start
# takes long without hardware help). Any other COMMAND is sent as it is and the answer printed.
# (the picture is made by QEMU, in its cage, so it goes into the one folder the cage shows it:
# the folder of the socket)
import os
picture = os.path.join(os.path.dirname(sys.argv[1]), "screen.ppm")
s = socket.socket(socket.AF_UNIX)
s.settimeout(40)
s.connect(sys.argv[1])
f = s.makefile("rw")
f.readline()
def ask(command, arguments=None):
    message = {"execute": command}
    if arguments:
        message["arguments"] = arguments
    f.write(json.dumps(message) + "\n")
    f.flush()
    while True:
        answer = json.loads(f.readline())
        if "return" in answer or "error" in answer:
            return answer
ask("qmp_capabilities")
if sys.argv[2] == "settle":
    began = time.time()
    last = b""
    still = 0
    lit = False
    while time.time() - began < int(sys.argv[3]):
        ask("screendump", {"filename": picture})
        try:
            data = open(picture, "rb").read()
        except OSError:
            data = b""
        sample, before = data[16::97], last[16::97]
        lit = len(data) > 1000 and any(byte > 60 for byte in data[16::499])
        same = lit and len(sample) == len(before) and sum(1 for a, b in zip(sample, before) if a != b) * 500 < len(sample)
        still = still + 1 if same else 0
        last = data
        if still >= 2:
            print("the screen settled after %d seconds" % (time.time() - began))
            break
        time.sleep(4)
    else:
        print("the screen had not settled after %s seconds (it %s)" % (sys.argv[3], "has something on it" if lit else "is dark"))
    try:
        os.unlink(picture)
    except OSError:
        pass
else:
    print(json.dumps(ask(sys.argv[2])))
EOF
cat > /tmp/doors.py <<'EOF'
import os, sys
# the doors to the network that one process has opened: the TCP ports it listens on, and its UDP sockets
mine = set()
for fd in os.listdir("/proc/%s/fd" % sys.argv[1]):
    try:
        target = os.readlink("/proc/%s/fd/%s" % (sys.argv[1], fd))
    except OSError:
        continue
    if target.startswith("socket:["):
        mine.add(target[8:-1])
def rows(table):
    try:
        text = open("/proc/net/" + table).read()
    except OSError:
        return []
    return [line.split() for line in text.splitlines()[1:] if len(line.split()) > 9]
tcp = sum(1 for table in ("tcp", "tcp6") for part in rows(table) if part[9] in mine and part[3] == "0A")
udp = sum(1 for table in ("udp", "udp6") for part in rows(table) if part[9] in mine)
print("listening TCP doors %d, UDP sockets %d" % (tcp, udp))
EOF
# mb FILE: a memory limit of a compartment in MB
mb() { awk '{ if ($1 == "max") print "none"; else print int($1 / 1048576) }' "$1" 2>/dev/null; }
# qpid NAME: the number of the QEMU program of that virtual PC (the programs of its cage, whose command
# lines say the same, are not it: QEMU is the one whose program is called so)
qpid() {
  for _p in $(pgrep -u "$U" -x qemu-system-x86); do
    if tr '\0' ' ' <"/proc/$_p/cmdline" 2>/dev/null | grep -q -F -- "-name $1 "; then echo "$_p"; return; fi
  done
}
# pcstart NAME [OPTIONS]: start it the way a menu entry does (in the background), wait for its control socket
UP=none
pcstart() {
  _pc=$1
  shift
  UP=none
  _free=$(awk '/^MemAvailable:/ { print int($2 / 1024) }' /proc/meminfo)
  _force=""
  [ "$_free" -ge 2100 ] || _force="--force"
  asuser env PERSONAL_OS_NO_WINDOW=1 PERSONAL_OS_FREE_MB=200000 personal-os-vm start "$_pc" "$@" ${_force:+--force} >"/tmp/pc-start-$_pc.log" 2>&1 &
  _i=0
  while [ "$_i" -lt 90 ] && [ ! -S "$RT/personal-os-vm/$_pc/qmp.sock" ]; do sleep 1; _i=$((_i + 1)); done
  [ ! -S "$RT/personal-os-vm/$_pc/qmp.sock" ] || UP=$_i
  echo "[$_pc] memory free before the start (MB): $_free${_force:+, so it was started with --force}"
  echo "[$_pc] it started: $([ "$UP" = none ] && echo "NO, no control socket after 90 seconds" || echo "yes, control socket after $UP seconds"); it said: $(tr '\n' ' ' <"/tmp/pc-start-$_pc.log" | cut -c 1-400)"
}
# pcfacts NAME: what a running virtual PC looks like from outside
pcfacts() {
  _q=$(qpid "$1")
  echo "[$1] its QEMU program: $([ -n "$_q" ] && echo running || echo NOT RUNNING); memory in use (MB): $(awk '/^VmRSS:/ { print int($2 / 1024) }' "/proc/$_q/status" 2>/dev/null)"
  _cg=$(sed -n 's|^0::||p' "/proc/$_q/cgroup" 2>/dev/null)
  echo "[$1] its compartment: ${_cg##*/}; memory.high (MB) $(mb "/sys/fs/cgroup$_cg/memory.high"), memory.max (MB) $(mb "/sys/fs/cgroup$_cg/memory.max"), swap.max (MB) $(mb "/sys/fs/cgroup$_cg/memory.swap.max")"
  echo "[$1] its status: $(qmp "$1" query-status | cut -c 1-200)"
  echo "[$1] hardware help in use: $(qmp "$1" query-kvm | cut -c 1-100)"
  echo "[$1] its TPM: $(qmp "$1" query-tpm | cut -c 1-300)"
  echo "[$1] TPM programs running: $(pgrep -u "$U" -c swtpm)"
  echo "[$1] doors to the network: $(python3 /tmp/doors.py "$_q" 2>&1 | tail -n 1)"
  echo "[$1] how it was started: $(tr '\0' ' ' <"/proc/$_q/cmdline" 2>/dev/null | cut -c 1-1500)"
  echo "[$1] named in Apps and memory: $(asuser personal-os-tasks --list 2>&1 | grep -i 'virtual PC' | cut -d'|' -f2-5 | tr '\n' ';')"
  # the compartments that carry its name, whole, and what is in each (two lines of the list were seen for one virtual PC)
  for _u in $(asuser personal-os-tasks --list 2>&1 | grep -i 'virtual PC' | cut -d'|' -f1); do
    _d=$(find /sys/fs/cgroup -type d -name "$_u" 2>/dev/null | head -n 1)
    echo "[$1] compartment $_u holds: $(while read -r _p; do printf '%s:%s ' "$_p" "$(cut -c 1-24 "/proc/$_p/comm" 2>/dev/null)"; done 2>/dev/null < "$_d/cgroup.procs" | cut -c 1-300)"
  done
  echo "[$1] its window: $(asuser personal-os-tasks --windows 2>&1 | grep -i qemu | head -n 2 | tr '\n' ';' | cut -c 1-250)"
  echo "[$1] the list of virtual PCs: $(vm list 2>&1 | tr '\n' ';' | cut -c 1-300)"
  cagefacts "$1"
}
# cagefacts NAME: what its safety cage lets QEMU be and see, looked at from outside (through the
# folders /proc keeps for each program: the root it sees, its namespaces, its powers)
cagefacts() {
  _q=$(qpid "$1")
  if [ -z "$_q" ]; then echo "[$1] its safety cage: no QEMU program to look at"; return; fi
  _own=""
  _shared=""
  for _ns in mnt pid ipc uts user cgroup net; do
    if [ "$(readlink "/proc/$_q/ns/$_ns")" = "$(readlink "/proc/$$/ns/$_ns")" ]; then _shared="$_shared $_ns"; else _own="$_own $_ns"; fi
  done
  _root=/proc/$_q/root
  echo "[$1] its safety cage: powers $(awk '/^CapEff:/ { print $2 }' "/proc/$_q/status"); no-new-privs $(awk '/^NoNewPrivs:/ { print $2 }' "/proc/$_q/status"); own namespaces:$_own; shared namespaces:$_shared; files in its home: $(cd "$_root/home/$U" 2>/dev/null && find . -mindepth 1 \( -type f -o -type s -o -type l \) ! -path './.cache/fontconfig/*' | sort | tr '\n' ' ' | cut -c 1-500); session folder: $(find "$_root$RT" -mindepth 1 -maxdepth 1 -printf '%f ' 2>/dev/null | tr ' ' '\n' | sort | tr '\n' ' '); virtual PC folders there: $(find "$_root$RT/personal-os-vm" -mindepth 1 -maxdepth 1 -printf '%f ' 2>/dev/null | tr ' ' '\n' | sort | tr '\n' ' '); settings visible: $([ -e "$_root$PV/$1/config" ] && echo YES || echo no); tpm folder visible: $([ -e "$_root$PV/$1/tpm" ] && echo YES || echo no); graphics card: $([ -e "$_root/dev/dri" ] && echo YES || echo no); /dev/kvm in it: $([ -e "$_root/dev/kvm" ] && echo yes || echo no); other programs in it: $(find "$_root/proc" -mindepth 1 -maxdepth 1 -name '[0-9]*' 2>/dev/null | wc -l); canaries of the real home it sees: $(_n=0; for _f in canary-top.txt Documents/canary-docs.txt .ssh/canary-key; do if [ -e "$_root/home/$U/$_f" ]; then _n=$((_n + 1)); fi; done; echo "$_n"); its own font cache there: $(find "$_root/home/$U/.cache/fontconfig" -type f 2>/dev/null | wc -l) files"
  echo "[$1] its cage's notes, outside: $(find "$RT/personal-os-vm/.private" -name "$1.*" -printf '%f ' 2>/dev/null)"
}
# pcend NAME [kill]: stop it, first politely and then by force, and see what is left of it. With
# "kill": the first program of its cage is killed with the signal that cannot be refused, which is
# what stopping a cage by force comes to when QEMU does not answer; everything in the cage must go.
pcend() {
  if [ "${2:-}" = kill ]; then
    _c=$(sed -n 's/.*"child-pid": *\([0-9][0-9]*\).*/\1/p' "$RT/personal-os-vm/.private/$1.cage.json" 2>/dev/null | head -n 1)
    if [ -n "$_c" ]; then kill -KILL "$_c"; rc=$?; else rc=1; fi
    echo "[$1] stopping it by force: exit status $rc; the first program of its cage (number ${_c:-none}) was killed, with the signal that cannot be refused"
  else
    out=$(vm stop "$1" 2>&1); rc=$?
    echo "[$1] stopping it politely: exit status $rc; $(printf '%s' "$out" | tail -n 1 | cut -c 1-200)"
    out=$(vm stop "$1" --force 2>&1); rc=$?
    echo "[$1] stopping it by force: exit status $rc; $(printf '%s' "$out" | tail -n 1 | cut -c 1-200)"
  fi
  sleep 4
  echo "[$1] afterwards: QEMU left $(pgrep -u "$U" -c -f "qemu-system-x86_64 -name $1 "), TPM programs left $(pgrep -u "$U" -c swtpm), files in its runtime folder: $(find "$RT/personal-os-vm/$1" -mindepth 1 2>/dev/null | wc -l), its notes left: $(find "$RT/personal-os-vm/.private" -name "$1.*" 2>/dev/null | wc -l), its start program left: $(pgrep -u "$U" -c -f "personal-os-vm start $1")"
  echo "[$1] left in its runtime folder, by name: $(find "$RT/personal-os-vm/$1" -mindepth 1 -printf '%f ' 2>/dev/null | cut -c 1-200)"
  echo "[$1] the list of virtual PCs after that: $(vm list 2>&1 | tr '\n' ';' | cut -c 1-300)"
}
echo "memory: $(free -m | sed -n 2p | tr -s ' ')"
echo "this computer: processors with hardware help for virtual PCs: $(grep -c -w -E 'vmx|svm' /proc/cpuinfo); /dev/kvm: $(stat -c '%A %U:%G' /dev/kvm 2>&1 | cut -c 1-80); this user may use it: $(asuser sh -c 'if [ -r /dev/kvm ] && [ -w /dev/kvm ]; then echo yes; else echo no; fi')"
# the layer on a computer that is too small for it (this one has 4 GB)
timeout 300 personal-os-module on vpc --yes >/tmp/pc-small.log 2>&1
echo "turned on at 4 GB: exit status $?; it said: $(grep -v '^$' /tmp/pc-small.log | tail -n 2 | tr '\n' ' ' | cut -c 1-300)"
echo "QEMU there after that: $(command -v qemu-system-x86_64 || echo no)"
# and on one with more memory (only the install is told so: this test computer has no more)
awk '/^MemTotal:/ { print "MemTotal: 8388608 kB"; next } /^MemAvailable:/ { print "MemAvailable: 6291456 kB"; next } { print }' /proc/meminfo >/tmp/meminfo-8gb
df -m / | tail -n 1 | awk '{print "disk used before (MB): " $3}'
echo "packages before: $(dpkg-query -W 2>/dev/null | wc -l)"
t0=$(date +%s)
PERSONAL_OS_MEMINFO=/tmp/meminfo-8gb timeout 1800 personal-os-module on vpc --yes >/tmp/pc-on.log 2>&1
echo "turned on, told that the computer has 8 GB: exit status $? after $(($(date +%s) - t0)) seconds"
grep -E '^STEP: |^personal-os-module: |^E: |^note: |^Not installed' /tmp/pc-on.log | cut -c 1-220 | head -n 16 | sed 's/^/module says: /'
grep -E 'newly installed|Need to get|After this operation' /tmp/pc-on.log | head -n 3 | sed 's/^/apt says: /'
df -m / | tail -n 1 | awk '{print "disk used after (MB): " $3}'
echo "packages after: $(dpkg-query -W 2>/dev/null | wc -l)"
echo "the layer now: $(personal-os-module list 2>&1 | grep '^vpc|')"
echo "QEMU: $(qemu-system-x86_64 --version 2>&1 | head -n 1); swtpm: $(swtpm --version 2>&1 | head -n 1)"
echo "firmware files: $(find /usr/share/OVMF -maxdepth 1 -type f -printf '%f ' 2>&1)"
echo "sound systems QEMU has: $(qemu-system-x86_64 -audiodev help 2>&1 | tr '\n' ' ' | cut -c 1-200)"
echo "screens QEMU has: $(qemu-system-x86_64 -display help 2>&1 | tr '\n' ' ' | cut -c 1-200)"
echo "TPM cards QEMU has: $(qemu-system-x86_64 -device help 2>&1 | grep -o 'name "tpm-[a-z]*"' | tr '\n' ' ')"
# a small disc to start from (Windows discs are not to be had here)
timeout 600 apt-get install -y --no-install-recommends xorriso mtools grub-efi-amd64-bin grub-common >/tmp/pc-grub.log 2>&1
echo "tools for a test disc: exit status $?"
mkdir -p /tmp/discroot/boot/grub
cat > /tmp/discroot/boot/grub/grub.cfg <<'GRUBCFG'
terminal_output console
clear
echo "PERSONAL OS TEST DISC"
echo ""
echo "This virtual PC started from a disc, in a window of Personal OS."
sleep 3600
GRUBCFG
timeout 300 grub-mkrescue -o /tmp/vmpc-test.iso /tmp/discroot >/tmp/pc-mkrescue.log 2>&1
echo "the test disc: exit status $?, $(stat -c %s /tmp/vmpc-test.iso 2>/dev/null || echo 0) bytes, the launcher sees it as: $(asuser open-app --detect /tmp/vmpc-test.iso 2>&1 | tail -n 1 | cut -c 1-60)"
chmod 644 /tmp/vmpc-test.iso 2>/dev/null
DISC=/tmp/vmpc-test.iso
[ -s "$DISC" ] || DISC=""
# files of the real home that no cage may show: made before any virtual PC starts, taken away after the last
# shellcheck disable=SC2016  # the shell of that user expands $HOME, not this one
asuser sh -c 'mkdir -p "$HOME/.ssh" "$HOME/Documents" && echo canary > "$HOME/canary-top.txt" && echo canary > "$HOME/Documents/canary-docs.txt" && echo canary > "$HOME/.ssh/canary-key"'
echo "canary files made in the real home: $(find "/home/$U" -name 'canary-*' -type f | wc -l)"
# 0. the parts, one by one (facts, not judged): if a virtual PC cannot be made, this says which part it was
echo "--- the parts of a virtual PC, tried one by one (facts, not judged)"
PD=$(mktemp -d /var/tmp/pcparts.XXXXXX)
mkdir -p "$PD/a" "$PD/b" "$PD/c"
chown -R "$U" "$PD"
asuser swtpm_setup --tpm2 --tpmstate "$PD/a" --createek --lock-nvram --overwrite >"$PD/a.out" 2>&1
echo "swtpm_setup without certificates: exit status $?; $(tail -n 2 "$PD/a.out" | tr '\n' ' ' | cut -c 1-300); it made: $(find "$PD/a" -type f -printf '%f ' | cut -c 1-100)"
asuser swtpm_setup --tpm2 --tpmstate "$PD/b" --createek --create-ek-cert --create-platform-cert --lock-nvram --overwrite >"$PD/b.out" 2>&1
echo "swtpm_setup with certificates: exit status $?; $(tail -n 3 "$PD/b.out" | tr '\n' ' ' | cut -c 1-300)"
asuser qemu-img create -q -f qcow2 "$PD/c/disk.qcow2" 8G >"$PD/c.out" 2>&1
echo "qemu-img: exit status $?; $(tail -n 1 "$PD/c.out" | cut -c 1-200); the file: $(find "$PD/c" -name disk.qcow2 -printf '%s bytes')"
echo "swtpm files of the system: $(find /etc -maxdepth 1 -name 'swtpm*' -printf '%f ' 2>/dev/null); of this user: $(find "/home/$U/.config" -maxdepth 1 -name 'swtpm*' -printf '%f ' 2>/dev/null)"
echo "what AppArmor refused meanwhile: $(dmesg 2>/dev/null | grep -i 'apparmor="DENIED"' | tail -n 3 | cut -c 1-200 | tr '\n' ';')"
rm -rf "$PD"
# 1. with Secure Boot, which every virtual PC has unless it is made without: an unsigned disc must be refused
echo "--- a virtual PC with Secure Boot, on a disc that is not signed"
vm create sectest $DISC --disk 8 --ram 1024 --cpus 1 >/tmp/pc-create.log 2>&1
echo "[sectest] making it: exit status $?; $(tail -n 1 /tmp/pc-create.log | cut -c 1-200)"
echo "[sectest] its folder: $(find "$PV/sectest" -maxdepth 1 -printf '%f(%s) ' 2>/dev/null)"
echo "[sectest] its menu entry: $(find "/home/$U/.local/share/applications" -name 'personal-os-vm-*' -printf '%f ' 2>/dev/null)"
echo "[sectest] its settings: $(grep -v '^$' "$PV/sectest/config" 2>/dev/null | tr '\n' ' ' | cut -c 1-300)"
pcstart sectest
SEC_UP=$UP
if [ "$UP" != none ]; then
  sleep 6
  pcfacts sectest
  echo "[sectest] $(qmp sectest settle 150)"
  shot vmpc-1-secure-boot
  echo "PERSONAL-OS-TEXT vmpc-1-secure-boot"
  sleep 8
  pcend sectest
fi
# 2. the same disc on a virtual PC made without Secure Boot: it must start
echo "--- a virtual PC without Secure Boot, on the same disc"
vm create plaintest $DISC --disk 8 --ram 1024 --cpus 1 --no-secure-boot >/tmp/pc-create2.log 2>&1
echo "[plaintest] making it: exit status $?; $(tail -n 1 /tmp/pc-create2.log | cut -c 1-200)"
pcstart plaintest
PLAIN_UP=$UP
if [ "$UP" != none ]; then
  sleep 6
  pcfacts plaintest
  echo "[plaintest] $(qmp plaintest settle 150)"
  shot vmpc-2-disc-starts
  echo "PERSONAL-OS-TEXT vmpc-2-disc-starts"
  sleep 8
  # the page of Settings for virtual PCs, while this one runs and the other one is stopped
  # (what it says goes into a file, and the window list is looked at early and late: if its window is not
  # there, this says why)
  _t0=$(date +%s%N)
  asuser personal-os-module show vpc >/dev/null 2>&1
  _t1=$(date +%s%N)
  vm list >/dev/null 2>&1
  _t2=$(date +%s%N)
  echo "Settings, page Virtual PCs: what the page asks for takes: module show $(((_t1 - _t0) / 1000000)) ms, vm list $(((_t2 - _t1) / 1000000)) ms"
  _t=$(date +%s)
  asuser sh -c 'exec personal-os-settings pcs >/tmp/settings-pcs.out 2>&1' &
  sleep 3
  echo "Settings, page Virtual PCs, after $(($(date +%s) - _t)) seconds: process: $(for _p in $(pgrep -u "$U" -f 'bin/personal-os-settings'); do ps -o pid=,stat=,etime=,pcpu=,args= -p "$_p" 2>/dev/null | cut -c 1-140; done | head -n 2 | tr '\n' ';'); windows: $(asuser personal-os-tasks --windows 2>&1 | cut -d'|' -f1,2,3 | tr '\n' ';' | cut -c 1-300)"
  shot vmpc-3a-settings-page-early
  # (on a computer this busy the window may take a while: wait for it, up to a minute, before the picture)
  _n=0
  while [ "$_n" -lt 30 ] && ! asuser personal-os-tasks --windows 2>/dev/null | grep -q 'Settings'; do
    sleep 2
    _n=$((_n + 1))
  done
  sleep 2
  echo "Settings, page Virtual PCs: window open: $(pgrep -c -f bin/personal-os-settings); the list it shows: $(vm list 2>&1 | tr '\n' ';' | cut -c 1-300)"
  echo "Settings, page Virtual PCs, after $(($(date +%s) - _t)) seconds: its window is $([ "$_n" -lt 30 ] && echo in || echo NOT in) the desktop's list; windows: $(asuser personal-os-tasks --windows 2>&1 | cut -d'|' -f1,2,3 | tr '\n' ';' | cut -c 1-300); said: $(tail -n 5 /tmp/settings-pcs.out 2>/dev/null | tr '\n' ' ' | cut -c 1-300)"
  shot vmpc-3-settings-page
  pkill -f bin/personal-os-settings
  sleep 2
  pcend plaintest kill
fi
# 2b. a virtual PC that did not start in its cage: the same without the cage, to tell whether the cage is the reason
if [ "$SEC_UP" = none ] || [ "$PLAIN_UP" = none ]; then
  echo "--- a virtual PC without the safety cage, to see whether the cage is the reason that one did not start"
  vm create basetest $DISC --disk 8 --ram 1024 --cpus 1 --no-secure-boot >/tmp/pc-create3.log 2>&1
  echo "[basetest] making it: exit status $?; $(tail -n 1 /tmp/pc-create3.log | cut -c 1-200)"
  pcstart basetest --no-sandbox
  if [ "$UP" != none ]; then
    sleep 6
    pcfacts basetest
    pcend basetest
  fi
  vm delete basetest --yes >/dev/null 2>&1
fi
# a disc image opened like a double-click, on this computer with 4 GB of memory: the virtual PC that would
# be made for it (4 GB, as the layer's own answer to "too small a computer" is, below) does not fit; that has
# to be said, and nothing may be made
if [ -n "$DISC" ]; then
  asuser env PERSONAL_OS_NO_WINDOW=1 PERSONAL_OS_FREE_MB=200000 timeout 60 open-app "$DISC" >/tmp/pc-dblclick.log 2>&1
  rc=$?
  echo "a disc image opened like a double-click, on this computer: exit status $rc; it said: $(tr -d '\r' </tmp/pc-dblclick.log | tail -n 2 | tr '\n' ' ' | cut -c 1-300); the virtual PC made by it: $([ -e "$PV/windows" ] && echo YES || echo none)"
else
  echo "a disc image opened like a double-click, on this computer: not tried (no test disc)"
fi
# 3. taking them away, and then the layer
out=$(vm delete sectest --yes 2>&1); rc=$?
echo "deleting the first: exit status $rc; its folder is $([ -e "$PV/sectest" ] && echo THERE || echo gone); its menu entry is $([ -e "/home/$U/.local/share/applications/personal-os-vm-sectest.desktop" ] && echo THERE || echo gone)"
vm delete plaintest --yes >/dev/null 2>&1
echo "the list of virtual PCs now: $(vm list 2>&1 | tr '\n' ';' | cut -c 1-200)"
echo "files left of them: $(find "$PV" -mindepth 1 2>/dev/null | wc -l)"
# (nothing of them may be left running, whatever happened above)
pkill -u "$U" -f 'qemu-system-x86_64 -name' 2>/dev/null
pkill -u "$U" -x swtpm 2>/dev/null
sleep 2
t0=$(date +%s)
timeout 900 personal-os-module off vpc --remove --yes >/tmp/pc-remove.log 2>&1
echo "taking the layer away: exit status $? after $(($(date +%s) - t0)) seconds; QEMU there afterwards: $(command -v qemu-system-x86_64 || echo no)"
df -m / | tail -n 1 | awk '{print "disk used after taking it away (MB): " $3}'
out=$(vm create gone --disk 8 2>&1); rc=$?
echo "a virtual PC cannot be made without the layer: exit status $rc; $(printf '%s' "$out" | tail -n 1 | cut -c 1-200)"
echo "the virtual PC part took $(($(date +%s) - pbegan)) seconds"
find "/home/$U" -name 'canary-*' -type f -delete 2>/dev/null
echo PERSONAL-OS-VMPC-END
# Facts for the .app layer. An experiment: nothing here is judged. Darling, which
# runs programs made for Intel Macs, is not in Debian; its makers publish
# package files with their releases. This looks at what there is, whether
# those packages fit Debian 13, and whether a Mac command then runs.
echo PERSONAL-OS-MAC-BEGIN
mbegan=$(date +%s)
M=$(mktemp -d)
if wget -q -T 60 -O "$M/releases.json" 'https://api.github.com/repos/darlinghq/darling/releases?per_page=4'; then
  python3 - "$M/releases.json" > "$M/assets.txt" <<'EOF'
import json, sys
shown = False
for release in json.load(open(sys.argv[1])):
    files = [a for a in release.get("assets", [])]
    print("release: %s, published %s, %d files: %s" % (release.get("tag_name"), (release.get("published_at") or "")[:10], len(files),
          " ".join("%s=%dMB" % (a["name"], a["size"] // 1048576) for a in files)[:600]), file=sys.stderr)
    # package files, or (the newer releases) one zip file that holds them
    wanted = [a for a in files if a["name"].endswith(".deb") or ("deb" in a["name"].lower() and a["name"].endswith(".zip"))]
    if wanted and not shown:
        shown = True
        for a in wanted:
            print(a["browser_download_url"])
EOF
  echo "files to fetch from the newest release that has packages: $(wc -l < "$M/assets.txt")"
else
  echo "the list of Darling's releases could not be read"
  : > "$M/assets.txt"
fi 2>&1 | cut -c 1-700
if [ -s "$M/assets.txt" ]; then
  mkdir -p "$M/fetched" "$M/debs"
  n=0
  while read -r url; do
    case $url in
      https://github.com/darlinghq/darling/releases/download/*) ;;
      *) continue ;;
    esac
    timeout 600 wget -q -T 60 -P "$M/fetched" "$url" && n=$((n + 1))
  done < "$M/assets.txt"
  echo "downloaded: $n files, $(du -sm "$M/fetched" | cut -f1) MB"
  # Unpack zip files (their names are read first, nothing is run), and take
  # the packages made for the system closest to this one.
  python3 - "$M/fetched" "$M/debs" <<'EOF'
import os, re, shutil, sys, zipfile
fetched, debs = sys.argv[1], sys.argv[2]
found = []
for name in sorted(os.listdir(fetched)):
    path = os.path.join(fetched, name)
    if name.endswith(".deb"):
        found.append((name, path, None))
    elif name.endswith(".zip"):
        try:
            box = zipfile.ZipFile(path)
        except zipfile.BadZipFile:
            print("zip file that cannot be read: %s" % name)
            continue
        inside = [i for i in box.infolist() if not i.is_dir()]
        print("in %s: %d files: %s" % (name, len(inside), " ".join(i.filename for i in inside)[:900]))
        found += [(os.path.basename(i.filename), box, i) for i in inside if i.filename.endswith(".deb")]
order = ["trixie", "debian13", "debian-13", "bookworm", "debian12", "debian-12", "noble", "24.04", "jammy", "22.04"]
tags = {}
for name, source, item in found:
    tag = next((t for t in order if t in name.lower() or (item is not None and t in item.filename.lower())), "")
    tags.setdefault(tag, []).append((name, source, item))
best = next((t for t in order if t in tags), "")
print("packages for: %s; taking those for: %s" % (", ".join("%s (%d)" % (t or "no system named", len(v)) for t, v in tags.items()), best or "no system named"))
for name, source, item in tags.get(best, []):
    if "dbgsym" in name or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9+._~-]*\.deb", name):
        continue
    target = os.path.join(debs, name)
    if item is None:
        shutil.copy(source, target)
    else:
        with source.open(item) as src, open(target, "wb") as dst:
            shutil.copyfileobj(src, dst)
EOF
  echo "package files to try: $(find "$M/debs" -name '*.deb' | wc -l), $(du -sm "$M/debs" | cut -f1) MB"
  for f in "$M"/debs/*.deb; do
    [ -f "$f" ] || continue
    echo "package file: ${f##*/}: $(dpkg-deb -f "$f" Package Version Architecture Installed-Size 2>/dev/null | tr '\n' ' ' | cut -c 1-160)"
    echo "  needs: $(dpkg-deb -f "$f" Depends Pre-Depends 2>/dev/null | tr '\n' ' ' | cut -c 1-300)"
  done 2>&1 | head -n 40
  apt-get install --simulate --no-install-recommends "$M"/debs/*.deb >"$M/simulate.log" 2>&1
  echo "would they all install on this system: exit status $?"
  grep -E '^E:|Depends:|but it is not|unmet|newly installed' "$M/simulate.log" | head -n 10 | cut -c 1-220 | sed 's/^/apt says: /'
  # Packages that want something this system does not have are left out, and
  # then those that wanted them, until what is left fits (or nothing is).
  mkdir -p "$M/left-out"
  round=0
  while [ "$round" -lt 8 ] && grep -q '^E:' "$M/simulate.log" && [ -n "$(find "$M/debs" -name '*.deb' | head -n 1)" ]; do
    round=$((round + 1))
    names=$(sed -n 's/^ *\([a-z0-9][a-z0-9+.-]*\) : Depends: .*/\1/p' "$M/simulate.log" | sort -u)
    [ -n "$names" ] || break
    for name in $names; do
      for f in "$M/debs/${name}"_*.deb; do
        if [ -f "$f" ]; then mv "$f" "$M/left-out/"; fi
      done
    done
    apt-get install --simulate --no-install-recommends "$M"/debs/*.deb >"$M/simulate.log" 2>&1
  done
  echo "left out because this system lacks what they need: $(find "$M/left-out" -name '*.deb' -exec basename {} \; | sed 's/_.*//' | sort | tr '\n' ' ')"
  echo "what is left: $(find "$M/debs" -name '*.deb' -exec basename {} \; | sed 's/_.*//' | sort | tr '\n' ' ')"
  grep -E '^E:|newly installed|Need to get|After this operation' "$M/simulate.log" | head -n 6 | cut -c 1-220 | sed 's/^/apt says about the rest: /'
  if grep -q 'newly installed' "$M/simulate.log" && ! grep -q '^E:' "$M/simulate.log"; then
    df -m / | tail -n 1 | awk '{print "disk used before (MB): " $3}'
    timeout 900 apt-get install -y --no-install-recommends "$M"/debs/*.deb >"$M/install.log" 2>&1
    echo "installing Darling: exit status $?"
    grep -E 'newly installed|Need to get|After this operation|^E:' "$M/install.log" | head -n 6 | sed 's/^/apt says: /'
    df -m / | tail -n 1 | awk '{print "disk used after (MB): " $3}'
    echo "programs with extra privileges it brings: $(find /usr/bin /usr/libexec /usr/lib -xdev \( -perm -4000 -o -perm -2000 \) -name '*darling*' 2>/dev/null | tr '\n' ' ')"
    echo "the command's file: $(find /usr/bin/darling -maxdepth 0 -printf '%M %u %g %s bytes' 2>&1 | cut -c 1-90); it belongs to the package: $(dpkg -S /usr/bin/darling 2>&1 | cut -c 1-80)"
    echo "a kernel part: $(modinfo darling-mach 2>&1 | head -n 1 | cut -c 1-100); loaded now: $(lsmod | grep -c -i darling)"
    echo "what the packages put on the disk: $(du -sm /usr/lib/darling /usr/libexec/darling /usr/share/darling 2>/dev/null | tr '\t\n' ' ' | cut -c 1-200)"
    echo "its start-up units: $(dpkg -L darling-core darling-system 2>/dev/null | grep -E '\.service$|\.socket$' | tr '\n' ' ' | cut -c 1-200)"
    # Each Mac command writes into a file of its own, with nothing tied to this
    # shell: Darling starts a server that goes on running, and the earlier try,
    # which read the words of the commands through a pipe, waited for that pipe
    # to be closed and never came back.
    mrun() {
      _s=$1; _f=$2; shift 2
      _t=$(date +%s)
      asuser timeout -k 5 "$_s" "$@" >"$_f" 2>&1 </dev/null
      _rc=$?
      echo "(exit status $_rc after $(($(date +%s) - _t)) seconds)" >>"$_f"
    }
    mrun 240 "$M/uname.out" darling shell uname -a
    echo "a Mac command says: $(tail -n 3 "$M/uname.out" | tr '\n' ' ' | cut -c 1-300)"
    mrun 90 "$M/swvers.out" darling shell sw_vers
    echo "the Mac side calls itself: $(tr '\n' ';' < "$M/swvers.out" | cut -c 1-240)"
    mrun 90 "$M/ls.out" darling shell ls /Volumes/SystemRoot/home
    echo "what it sees of the home folder: $(tr '\n' ' ' < "$M/ls.out" | cut -c 1-200)"
    mrun 90 "$M/echo.out" darling shell echo hello
    echo "a second command says: $(tr '\n' ' ' < "$M/echo.out" | cut -c 1-160)"
    echo "its own folder: $(du -sm "/home/$U/.darling" 2>/dev/null | cut -f1) MB"
    echo "Mac-side programs running: $(pgrep -u "$U" -f -c darlingserver)"
    free -m | sed -n 2p | sed 's/^/memory (MB) with the Mac side started: /'
    mrun 30 "$M/shutdown.out" darling shutdown
    sleep 2
    pkill -u "$U" -f darlingserver 2>/dev/null
    dmesg 2>/dev/null | grep -i -E 'darling|apparmor="DENIED"' | tail -n 6 | cut -c 1-220 | sed 's/^/kernel says: /'
  fi
else
  echo "no package files to try"
fi
echo "the Mac part took $(($(date +%s) - mbegan)) seconds"
echo PERSONAL-OS-MAC-END
# (the last words have to leave through the serial port before this ends: in
# one run the end of the line above never arrived, and the test waited)
sleep 4
echo
sleep 1
# The settings that a person chose stay after a restart. Some of them are set the way Settings sets them (the look tool, the
# brightness program, the network program), what each is now is written down, and the PC is restarted from here. The test logs
# in again and runs this script once more: it finds the mark that is made here and only looks at what is there (the beginning of
# the script). A brightness needs a backlight and a virtual PC has none, so a made-up one is used (the program takes its folder from
# PERSONAL_OS_BACKLIGHT_DIR); what is shown is that the choice is kept in the home folder and put back by "restore" after the restart.
echo PERSONAL-OS-RESTART-BEGIN
nmget() { nmcli -g "$1" connection show uuid "$NETID" 2>&1 | tr '\n' ' ' | sed 's/ *$//; s/^--$//'; }
asuser personal-os-look set lock.timeout 7 pointer.mouse.speed -0.4 >/dev/null 2>&1
echo "before the restart, the look: lock after $(asuser personal-os-look get lock.timeout 2>&1 | head -n 1) minutes, pointer speed $(asuser personal-os-look get pointer.mouse.speed 2>&1 | head -n 1)"
FB=/var/tmp/personal-os-fake-backlight
rm -rf "$FB"
mkdir -p "$FB/fake_backlight"
echo 100 >"$FB/fake_backlight/max_brightness"
echo 100 >"$FB/fake_backlight/brightness"
echo raw >"$FB/fake_backlight/type"
chmod 755 "$FB" "$FB/fake_backlight"
chmod 666 "$FB/fake_backlight/brightness"
asuser env PERSONAL_OS_BACKLIGHT_DIR="$FB" personal-os-brightness set 35 >/tmp/restart-bright.out 2>&1
echo "before the restart, the brightness (a made-up backlight): set to 35: exit status $?; says: $(head -n 1 /tmp/restart-bright.out | cut -c 1-100); it holds $(cat "$FB/fake_backlight/brightness"); kept in the home folder: $(cat "/home/$U/.config/personal-os/brightness" 2>&1 | head -n 1 | cut -c 1-30)"
asuser timeout 90 personal-os-network list --json >/tmp/net-list2.json 2>/dev/null
NETIN=$(python3 -c 'import json
try:
    data = json.load(open("/tmp/net-list2.json"))
    use = [c for c in data["connections"] if c["kind"] == "wired" and c["active"]]
    print("%s %s" % (use[0]["id"], use[0]["device"]) if use else "")
except Exception as error:
    print("")' 2>/dev/null)
NETID=${NETIN%% *}
NETDEV=${NETIN#* }
[ -n "$NETID" ] || NETDEV=
NETADDR=$(ip -4 -o addr show dev "${NETDEV:-none}" scope global 2>/dev/null | awk '{print $4; exit}')
NETGW=$(ip -4 route show default dev "${NETDEV:-none}" 2>/dev/null | awk '{print $3; exit}')
NETDNS=$(nmcli -g IP4.DNS device show "${NETDEV:-none}" 2>/dev/null | tr '|' '\n' | head -n 1)
if [ -n "$NETID" ] && [ -n "$NETADDR" ] && [ -n "$NETGW" ] && [ -n "$NETDNS" ]; then
  asuser timeout 120 personal-os-network set "$NETID" --ipv4 manual --address "$NETADDR" --gateway "$NETGW" --dns "$NETDNS" >/tmp/net-set2.out 2>&1
  echo "before the restart, the cable connection set by hand: exit status $?; as the system keeps it: method $(nmget ipv4.method), address '$(nmget ipv4.addresses)'"
else
  echo "before the restart, the cable connection was not tried: there is no cable connection in use, or it has no address, router or name server"
  NETID=
fi
echo "before the restart, the kinds of apps: $(personal-os-module list 2>&1 | tr '\n' ';')"
echo "before the restart, the choices for updates: $(grep -v '^#' /etc/personal-os/update.conf 2>&1 | grep -v '^$' | tr '\n' ';' | cut -c 1-200)"
asuser wpctl set-volume @DEFAULT_AUDIO_SINK@ 0.37 >/dev/null 2>&1
echo "before the restart, the volume (said, not judged): $(asuser wpctl get-volume @DEFAULT_AUDIO_SINK@ 2>&1 | head -n 1 | cut -c 1-80)"
cat >/var/tmp/personal-os-restart.marker <<MARKEOF
NETID='$NETID'
NETDEV='$NETDEV'
MARKEOF
sync
echo PERSONAL-OS-RESTART-READY
sleep 3
systemctl reboot
sleep 150
echo "the restart did not happen"
exit 0
"""

# The disk the checks script comes on. It holds the script, which has the test
# program of the .exe layer inside it (as text), so it has room to spare.
WEB_LINES = r"""echo "web browser program says: $(asuser personal-os-browser --which 2>&1 | head -n 1)"
echo "web addresses open with: $(asuser xdg-mime query default x-scheme-handler/https 2>&1 | head -n 1); web pages: $(asuser xdg-mime query default text/html 2>&1 | head -n 1)"
echo "the Web entry starts: $(sed -n 's/^Exec=//p' /usr/share/applications/personal-os-browser.desktop 2>&1 | head -n 1); the browsers' own entries are out of the menu: $(grep -l '^NoDisplay=true' /usr/local/share/applications/chromium.desktop /usr/local/share/applications/google-chrome.desktop 2>/dev/null | wc -l) of 2"
echo "the Web button of the rail: $(python3 -c 'import json, sys
try:
    print(json.load(open(sys.argv[1]))["custom/web"]["on-click"])
except Exception as error:
    print("unreadable:", error)' "/home/${U:-user}/.config/waybar/config" 2>&1 | head -n 1 | cut -c 1-160)"
echo "words for kinds of files: $(python3 -c 'import re
try:
    from gi.repository import Gio
    said = [Gio.content_type_get_description(Gio.content_type_guess(name, None)[0]) for name in ("x.exe", "x.msi", "x.apk", "x.deb", "x.lnk")]
    every = Gio.content_types_get_registered()
    named = [kind for kind in every if re.search(r"(^|[^A-Za-z0-9_])(Debian|Ubuntu|Linux|GNU|Windows|Android|macOS|MacOS|iOS|iPadOS|iPhone|Fedora|openSUSE|FreeBSD|OpenBSD|NetBSD|ChromeOS|CentOS|LineageOS|Mac OS|OS X|Red Hat|Chrome OS)([^A-Za-z0-9_]|$)", Gio.content_type_get_description(kind) or "")]
    print(" / ".join(said) + "; kinds that name another system: %d of %d" % (len(named), len(every)) + ((" (" + ", ".join(named[:4]) + ")") if named else ""))
except Exception as error:
    print("unreadable:", error)' 2>&1 | head -n 1 | cut -c 1-300)"
echo "adding Chrome needs the administrator: $(asuser personal-os-browser-install 2>&1 | head -n 1 | cut -c 1-90); the password action: $(pkaction --action-id org.personal-os.browser-install 2>&1 | head -n 1); the add-on for Chrome: $(find /usr/share/chromium/extensions/personal-os-platform -maxdepth 1 -type f -printf '%f ' 2>/dev/null)"
echo "the offer to add Chrome, in the live session or after an answer: status $(asuser personal-os-browser --offer >/dev/null 2>&1; echo $?)"
echo "window buttons in the settings store: $(asuser python3 -c 'from gi.repository import Gio
try:
    shown = Gio.SettingsSchemaSource.get_default().lookup("org.gnome.desktop.wm.preferences", True)
    print(Gio.Settings.new("org.gnome.desktop.wm.preferences").get_string("button-layout") if shown else "no schema")
except Exception as error:
    print("unreadable:", error)' 2>&1 | head -n 1 | cut -c 1-120)"
echo "everyday files open with: $(asuser python3 -c 'try:
    from gi.repository import Gio
    names = ("x.jpg", "x.jpeg", "x.png", "x.gif", "x.webp", "x.bmp", "x.svg", "x.ico", "x.pdf", "x.mp4", "x.webm", "x.mkv",
             "x.mp3", "x.m4a", "x.ogg", "x.flac", "x.wav")
    texts = ("x.txt", "x.log", "x.md", "x.csv")
    other = []
    for name in names + texts:
        kind = Gio.content_type_guess(name, None)[0]
        app = Gio.AppInfo.get_default_for_type(kind, False)
        if app is None or app.get_id() != ("personal-os-notepad.desktop" if name in texts else "personal-os-view.desktop"):
            other.append("%s (%s): %s" % (name, kind, app.get_id() if app else "nothing"))
    print("the viewer and Notepad for %d of %d" % (len(names) + len(texts) - len(other), len(names) + len(texts))
          + ((" (" + ", ".join(other[:4]) + ")") if other else ""))
except Exception as error:
    print("unreadable:", error)' 2>&1 | head -n 1 | cut -c 1-300); a program still with: $(asuser xdg-mime query default application/x-msdownload 2>&1 | head -n 1)"
mkdir -p /tmp/viewer-check
python3 -c 'import struct, sys, wave, zlib
folder = sys.argv[1]
def chunk(kind, data):
    return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xffffffff)
rows = b"".join(b"\x00" + b"\x30\x80\xd0" * 40 for _ in range(30))
with open(folder + "/A picture #1 100%.png", "wb") as out:
    out.write(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", 40, 30, 8, 2, 0, 0, 0)) + chunk(b"IDAT", zlib.compress(rows)) + chunk(b"IEND", b""))
with open(folder + "/paper.pdf", "wb") as out:
    out.write(b"%PDF-1.4\n1 0 obj<</Type/Catalog/Pages 2 0 R>>endobj\n2 0 obj<</Type/Pages/Kids[3 0 R]/Count 1>>endobj\n"
              b"3 0 obj<</Type/Page/Parent 2 0 R/MediaBox[0 0 200 200]>>endobj\ntrailer<</Root 1 0 R>>\n%%EOF\n")
sound = wave.open(folder + "/sound.wav", "wb")
sound.setnchannels(1)
sound.setsampwidth(2)
sound.setframerate(8000)
sound.writeframes(b"\x00\x10" * 8000)
sound.close()' /tmp/viewer-check 2>&1 | head -n 2
printf 'words\n' > /tmp/viewer-check/pack.zip
printf 'a note\r\n' > /tmp/viewer-check/note.txt
chmod -R a+rX /tmp/viewer-check
echo "the viewer would start: $(asuser personal-os-view --plan "/tmp/viewer-check/A picture #1 100%.png" 2>&1 | tr '\n' ' ' | sed 's/ $//' | cut -c 1-200); a kind that it does not show: status $(asuser env PERSONAL_OS_NO_WINDOW=1 personal-os-view /tmp/viewer-check/pack.zip >/dev/null 2>&1; echo $?)"
# the browser of this system is asked to show what the viewer hands it (without a window: it prints the page that it made)
viewer_shows() { # FILE PATTERN -> shown, or NOT SHOWN and how much the browser printed
  _vs_address=$(asuser personal-os-view --plan "$1" 2>/dev/null | sed -n 's/^--app=//p')
  # (with a folder of its own for the browser's notes, so that one start cannot wait for the one before it)
  # shellcheck disable=SC2016  # the inner shell reads these words itself
  _vs_page=$(asuser sh -c 'd=$(mktemp -d) || exit 1; timeout -k 5 90 chromium --headless --disable-gpu --user-data-dir="$d" --dump-dom "$1" 2>/dev/null; rm -rf "$d"' sh "$_vs_address" | tr '\n' ' ')
  if [ -n "$_vs_address" ] && printf '%s' "$_vs_page" | grep -q "$2"; then echo shown; else echo "NOT SHOWN ($(printf '%s' "$_vs_page" | wc -c) bytes)"; fi
}
echo "Notepad with a text file on the screen: $(asuser timeout 8 personal-os-notepad /tmp/viewer-check/note.txt >/dev/null 2>&1; echo "status $?"); without a screen: $(runuser -u "${U:-user}" -- env -i PATH=/usr/local/bin:/usr/bin:/bin personal-os-notepad /tmp/viewer-check/note.txt >/dev/null 2>&1; echo "status $?"); the bytes of the file after it: $(od -An -tx1 /tmp/viewer-check/note.txt | tr -s ' ' | sed 's/^ //' | head -n 1)"
echo "the browser shows what the viewer hands it: picture: $(viewer_shows "/tmp/viewer-check/A picture #1 100%.png" '<title>A picture #1 100%.png (40[^<]*30)</title>.*<img '); document: $(viewer_shows /tmp/viewer-check/paper.pdf '<body'); music: $(viewer_shows /tmp/viewer-check/sound.wav '<video[^>]*name="media"')"
"""

# The stick maker (Make a USB stick) on the real kernel: QEMU gives the live PC a USB stick of 128 MB (a file of the test), the
# program that lists sticks has to offer it and nothing else, a test image of random bytes has to arrive on it (read back by
# the program itself, and again here), a disk that is no stick has to be refused, and the password action has to be there.
USB_LINES = r"""echo "--- the USB stick maker"
personal-os-usb-write --list >/tmp/usb-list.txt 2>&1
echo "USB stick maker program: exit status $?"
echo "USB sticks offered: $(grep -c '^ok' /tmp/usb-list.txt) usable, $(grep -c '^no' /tmp/usb-list.txt) not usable; disks that are no sticks offered: $(grep -c -E '/dev/(vd|nvme|sr|loop)' /tmp/usb-list.txt)"
head -n 2 /tmp/usb-list.txt | tr '\t' '|' | cut -c 1-150 | sed 's/^/USB stick listed: /'
stick=$(awk -F'\t' '$1 == "ok" { print $2 " " $3; exit }' /tmp/usb-list.txt)
if [ -n "$stick" ]; then
  dev=${stick% *}
  size=${stick#* }
  head -c 6291456 /dev/urandom >/tmp/usb-image.img
  printf '\125\252' | dd of=/tmp/usb-image.img bs=1 seek=510 conv=notrunc 2>/dev/null
  personal-os-usb-write write "$dev" "$size" </tmp/usb-image.img >/tmp/usb-write.out 2>&1
  echo "writing the test image on $dev: exit status $?; last line: $(tail -n 1 /tmp/usb-write.out | cut -c 1-120)"
  if cmp -s -n 6291456 /tmp/usb-image.img "$dev"; then echo "the stick holds the image: yes"; else echo "the stick holds the image: NO"; fi
  echo "the stick's boot sector: $(dd if="$dev" bs=1 skip=510 count=2 2>/dev/null | od -An -tx1 | tr -d ' \n')"
  personal-os-usb-write write /dev/vda 1000000 </tmp/usb-image.img 2>&1 | head -n 1 | cut -c 1-150 | sed 's/^/refusal of a disk that is no stick: /'
fi
echo "password action for writing sticks: $(pkaction --action-id org.personal-os.usb-write 2>&1 | head -n 1); the window's program: $(command -v personal-os-usb)"
"""

# The system's own description on the real image: the file that programs read first for the system's name and version
# (/etc/os-release: the login screen's version, the About page, the Command Prompt's ver) has to be the link to the file of Personal
# OS. The tool that makes the base system's folder leaves a plain copy of the base system's own file there (it said "13" and named
# the base system, which an earlier build's Command Prompt showed), together with a note that sends the base system's later versions
# of it to another name; the update package takes the note away and makes the link.
OSREL_LINES = r"""echo "--- the system's own description"
echo "the system's description: link $(readlink /etc/os-release); name $(sed -n 's/^NAME=//p' /etc/os-release | tr -d '"' | head -n 1); version $(sed -n 's/^VERSION_ID=//p' /etc/os-release | tr -d '"' | head -n 1); notes left: $(dpkg-divert --list /etc/os-release 2>/dev/null | wc -l)"
"""

# The Command Prompt on the real image (it is a Python program that takes the commands of the prompt of other systems): it starts as the
# person and says the name and version of the system, lists the person's folder with a drive letter and backslashes, takes two commands
# put together with &, and its entry of the Start menu, its way of finding it by "cmd" and its picture are there. (The listing's line
# starts with a space, as that of the prompt of other systems does: the space is taken off, so that the line of the report is the same
# whatever the program puts before it. The security suite runs these lines against the real program and gives what they print to the
# judge, so a line that the real program prints differently from what the judge reads is found there, not in the cloud.)
CMD_LINES = r"""echo "--- the Command Prompt"
echo "the Command Prompt says: $(asuser personal-os-cmd /c ver 2>&1 | grep -v '^$' | head -n 1 | cut -c 1-60)"
echo "the Command Prompt lists the person's folder: $(asuser personal-os-cmd /c dir 2>&1 | grep 'Directory of' | head -n 1 | sed 's/^ *//' | cut -c 1-60)"
echo "the Command Prompt puts commands together: $(asuser personal-os-cmd /c 'echo one & echo two' 2>&1 | tr '\n' ',' | sed 's/,$//' | cut -c 1-40)"
echo "the Command Prompt entry: $(grep -c '^Exec=personal-os-cmd --window$' /usr/share/applications/personal-os-cmd.desktop 2>/dev/null) window command; the picture: $([ -s /usr/share/icons/hicolor/48x48/apps/personal-os-cmd.png ] && echo there || echo missing); found by cmd: $(grep -c '^Keywords=cmd;' /usr/share/applications/personal-os-cmd.desktop 2>/dev/null)"
"""

# The Start menu on the real image: the program that opens it and closes it is there and, when no Start menu is open, ends well and
# starts nothing; the real launcher reads the person's file of settings (made by the look program) without a complaint, and that file
# lets the keyboard go to another window; the desktop's own keys and mouse, and the round button of the taskbar, use the program.
MENU_LINES = r"""echo "--- the Start menu"
echo "the Start menu program with no Start menu open: exit status $(asuser personal-os-menu --close >/dev/null 2>&1; echo $?); menus open afterwards: $(pgrep -c -x fuzzel)"
echo "the Start menu settings of the person: the launcher reads them, exit status $(asuser fuzzel --check-config >/dev/null 2>&1; echo $?); $(grep -c '^keyboard-focus=on-demand$' /home/user/.config/fuzzel/fuzzel.ini 2>/dev/null) on-demand line"
echo "the desktop's keys and mouse use the Start menu program: $(grep -c '<command>personal-os-menu --close</command>' /home/user/.config/labwc/rc.xml 2>/dev/null) close lines, $(grep -c '<command>personal-os-menu</command>' /home/user/.config/labwc/rc.xml 2>/dev/null) key lines; the round button: $(grep -c '"on-click": "personal-os-menu"' /home/user/.config/waybar/config 2>/dev/null)"
"""

UPDATE_STATIC = r"""echo "--- Personal OS updates"
echo "update timer: $(systemctl is-enabled personal-os-update.timer 2>&1) $(systemctl is-active personal-os-update.timer 2>&1)"
echo "update notice unit: $(systemctl --global is-enabled personal-os-update-notify.path 2>&1)"
echo "update settings of the image: $(grep -E '^(MODE|SECURITY)=' /etc/personal-os/update.conf 2>/dev/null | tr '\n' ' ')"
echo "update timer times: $(systemctl show personal-os-update.timer -p TimersCalendar --value 2>/dev/null | tr -s ' ' | cut -c 1-120); after the start: $(systemctl show personal-os-update.timer -p TimersMonotonic --value 2>/dev/null | cut -c 1-100)"
# What polkit answers for the person at the screen (the desktop's own program belongs to their session): Update now
# must need no password, and everything else that changes the update settings must still need one.
_pk=$(pgrep -x labwc | head -n 1)
if [ -n "$_pk" ] && command -v pkcheck >/dev/null 2>&1; then
  pkcheck --action-id org.personal-os.update-now --process "$_pk" >/dev/null 2>&1; _a=$?
  pkcheck --action-id org.personal-os.update --process "$_pk" >/dev/null 2>&1; _b=$?
  _s=$(sed -n 's|.*/session-\([0-9a-z]*\)\.scope.*|\1|p' "/proc/$_pk/cgroup" 2>/dev/null | head -n 1)
  if [ -n "$_s" ]; then _si=$(loginctl show-session "$_s" -p Active -p Remote -p Type -p Class 2>&1 | tr '\n' ' '); else _si="the desktop is in no session (its group: $(head -n 1 "/proc/$_pk/cgroup" | cut -c 1-80))"; fi
  echo "polkit, for the person at the screen: Update now exit $_a; changing the update settings exit $_b; session: $_si"
else
  echo "polkit, for the person at the screen: not tried (no pkcheck, or no desktop)"
fi
# What polkit answers for the account of the login screen, and for another account in the same place. The login
# screen is part of nobody's session, so the questions are asked about test processes that are made as services of the
# system, which are in no session either. (A process of the person's own session is no use for this: for it restarting
# and shutting down need no password whoever it belongs to, so it could not tell the two accounts apart.) The login
# screen's account may restart the computer and shut it down, with others logged in or not, and nothing else: it may
# not suspend, may not go on although something blocks it, may not manage services. Another account gets none of it
# without a password. (Nothing may be put on the command line of such a service that has a dollar sign or a percent
# sign in it: the service manager takes those for its own.)
if command -v pkcheck >/dev/null 2>&1 && command -v systemd-run >/dev/null 2>&1 && command -v systemctl >/dev/null 2>&1 && id _greetd >/dev/null 2>&1 && id nobody >/dev/null 2>&1; then
  _ls="org.freedesktop.login1"
  _procof() {
    systemd-run --quiet --collect --unit="personal-os-test-$1" --uid="$(id -u "$1")" --gid="$(id -g "$1")" sleep 60 >/dev/null 2>&1
    _n=0
    while [ "$_n" -lt 50 ]; do
      _p=$(systemctl show -p MainPID --value "personal-os-test-$1.service" 2>/dev/null)
      if [ -n "$_p" ] && [ "$_p" != 0 ] && [ "$(awk '/^Uid:/ {print $2}' "/proc/$_p/status" 2>/dev/null)" = "$(id -u "$1")" ]; then
        echo "$_p"
        return 0
      fi
      _n=$((_n + 1))
      sleep 0.2
    done
    return 1
  }
  _asks() {
    _proc=$1; shift
    _said=""
    for _q in "$@"; do
      pkcheck --action-id "${_q#*=}" --process "$_proc" >/dev/null 2>&1
      _said="$_said${_q%%=*} exit $?; "
    done
    echo "${_said}asked from: $(cut -d: -f3- "/proc/$_proc/cgroup" 2>/dev/null | head -n 1)"
  }
  _greeter=$(_procof _greetd)
  _other=$(_procof nobody)
  if [ -n "$_greeter" ] && [ -n "$_other" ]; then
    echo "polkit, for the login screen's account: $(_asks "$_greeter" "restart=$_ls.reboot" "shut down=$_ls.power-off" \
      "restart with others logged in=$_ls.reboot-multiple-sessions" "shut down with others logged in=$_ls.power-off-multiple-sessions" \
      "managing the system's services=org.freedesktop.systemd1.manage-units" "suspending=$_ls.suspend" \
      "restarting past what blocks it=$_ls.reboot-ignore-inhibit")"
    echo "polkit, for another account in the same place: $(_asks "$_other" "restart=$_ls.reboot" "shut down=$_ls.power-off" \
      "restart with others logged in=$_ls.reboot-multiple-sessions" "shut down with others logged in=$_ls.power-off-multiple-sessions")"
  else
    echo "polkit, for the login screen's account: not tried (the test processes did not start: ${_greeter:-no} / ${_other:-no})"
    echo "polkit, for another account in the same place: not tried (the test processes did not start)"
  fi
  systemctl stop personal-os-test-_greetd.service personal-os-test-nobody.service >/dev/null 2>&1
else
  echo "polkit, for the login screen's account: not tried (no pkcheck, systemd-run or account)"
  echo "polkit, for another account in the same place: not tried (no pkcheck, systemd-run or account)"
fi
echo "notices program running: $(pgrep -c -x mako)"
echo "rail program: $(waybar --version 2>&1 | head -n 1 | cut -c 1-80); the mark for updates is hidden while there is nothing to tell: $(grep -c '"hide-empty-text": true' "/home/${U:-user}/.config/waybar/config" 2>/dev/null)"
echo "update package: $(dpkg-query -W -f='${db:Status-Status} ${Version}' personal-os 2>&1)"
echo "update client says: $(personal-os-update status 2>&1 | head -n 1 | cut -c 1-120)"
echo "update client badge: $(personal-os-update badge 2>&1 | cut -c 1-120)"
echo "update version kept for going back: $(find /var/lib/personal-os/update/current -name 'personal-os_*.deb' -printf '%f ' 2>/dev/null)"
"""

# The whole way of an update inside the installed system, with the made-up update source that the test
# serves on this computer's address: a source signed by a key that is not trusted, the right source, the
# notice, the installation, going back, and putting everything as it was. Needs the PERSONAL_OS_UPDATE_*
# switch that lets the client read an http address, which a real computer never does.
UPDATE_END_TO_END = r"""E2E=@UPDATE_E2E@
if [ "$E2E" = yes ]; then
  UD=/var/tmp/update-e2e
  STATE=/var/lib/personal-os/update
  MARK=/usr/share/personal-os/update-test-marker
  mkdir -p "$UD"
  chmod 755 "$UD"
  # the daily look must not start in the middle of the test (it takes the same lock)
  systemctl stop personal-os-update.timer personal-os-update.service >/dev/null 2>&1 || true
  cat >"$UD/key.asc" <<'UPDATE_TEST_KEY'
@UPDATE_KEY@
UPDATE_TEST_KEY
  chmod 644 "$UD/key.asc"
  # the test's own settings file and key: the system's own are not touched
  export PERSONAL_OS_UPDATE_CONF="$UD/update.conf" PERSONAL_OS_UPDATE_KEY="$UD/key.asc" PERSONAL_OS_UPDATE_ALLOW_ANY_URL=1
  st() { personal-os-update status --raw | sed -n "s/^$1=//p"; }
  setconf() { printf 'MODE=notify\nSECURITY=yes\nSOURCE_URL=http://10.0.2.2:@UPDATE_PORT@/%s/\n' "$1" >"$UD/update.conf"; chmod 644 "$UD/update.conf"; }
  here() { if [ -e "$1" ]; then echo present; else echo absent; fi; }
  # what only the live session has (the installer, its entry in the menu) must not come back with an update
  parts() { _n=0; for _f in /etc/calamares /usr/share/calamares /usr/local/bin/personal-os-install /usr/share/applications/personal-os-install.desktop /usr/local/share/applications/calamares-install-debian.desktop; do [ -e "$_f" ] && _n=$((_n + 1)); done; echo "$_n"; }
  entries() { cat /etc/skel/.config/labwc/menu.xml "/home/$U/.config/labwc/menu.xml" 2>/dev/null | grep -c 'personal-os-install'; }
  kept() { _n=$(grep -sc '' "$STATE/kept-files"); echo "${_n:-0}"; }
  count_in() { _c=0; for _f in "$@"; do [ -f "$_f" ] || continue; _k=$(grep -c '10\.0\.2\.2' "$_f"); _c=$((_c + _k)); done; echo "$_c"; }
  was=$(dpkg-query -W -f='${Version}' personal-os 2>/dev/null)
  setconf bad
  out=$(timeout 300 personal-os-update check 2>&1); rc=$?
  echo "update test, an unknown key: exit status $rc; accepted: $(st ok); update offered: $(st os_update); it said: $(printf '%s' "$out" | head -n 1 | cut -c 1-110)"
  setconf good
  out=$(timeout 300 personal-os-update check 2>&1); rc=$?
  echo "update test, the right source: exit status $rc; accepted: $(st ok); installed: $(st installed); offered: $(st candidate); update offered: $(st os_update)"
  echo "update test, the mark on the rail: $(personal-os-update badge | cut -c 1-110)"
  # the page a person opens for it, with the test's own address and key as the update client reads them
  asuser env PERSONAL_OS_UPDATE_CONF="$UD/update.conf" PERSONAL_OS_UPDATE_KEY="$UD/key.asc" PERSONAL_OS_UPDATE_ALLOW_ANY_URL=1 \
    personal-os-settings updates >/dev/null 2>&1 &
  sleep 8
  echo "PERSONAL-OS-PICTURE update-1-page-ready"
  sleep 8
  pkill -f bin/personal-os-settings
  sleep 2
  asuser env PERSONAL_OS_UPDATE_CONF="$UD/update.conf" personal-os-update notify
  sleep 3
  # an update notice stays on the screen for 20 seconds, and the look at the page above took longer: what was shown
  # and is gone is in the history of the notices program
  echo "update test, notices shown by the notices program: $( (asuser makoctl list 2>&1; asuser makoctl history 2>&1) | grep -c 'Updates are ready')"
  out=$(timeout 900 personal-os-update apply 2>&1); rc=$?
  echo "update test, install: exit status $rc; now installed: $(dpkg-query -W -f='${Version}' personal-os 2>&1); marker of the new version: $(here "$MARK"); last result: $(st last_result); can go back: $(st can_rollback); restart needed: $(st reboot)"
  echo "update test, install said: $(printf '%s' "$out" | head -n 3 | tr '\n' ';' | cut -c 1-200)"
  echo "update test, after the install: labwc $(pgrep -c -x labwc), waybar $(pgrep -c -x waybar), mako $(pgrep -c -x mako); settings program $(here /usr/local/bin/personal-os-settings); files kept instead of replaced: $(kept); version kept for going back: $(find "$STATE/previous" -name 'personal-os_*.deb' -printf '%f ' 2>/dev/null)"
  echo "update test, the installer after the install: files back: $(parts); entry in the menus: $(entries)"
  out=$(timeout 300 personal-os-update apply 2>&1)
  echo "update test, the same again: $(printf '%s' "$out" | head -n 1 | cut -c 1-100)"
  out=$(timeout 600 personal-os-update rollback 2>&1); rc=$?
  echo "update test, going back: exit status $rc; now installed: $(dpkg-query -W -f='${Version}' personal-os 2>&1); marker: $(here "$MARK"); skipped: $(cat "$STATE/skip-version" 2>/dev/null)"
  echo "update test, the installer after going back: files back: $(parts); entry in the menus: $(entries)"
  timeout 300 personal-os-update check >/dev/null 2>&1
  echo "update test, after going back: update offered: $(st os_update); skipped: $(st skipped); was installed before: $was; files kept instead of replaced: $(kept)"
  # put everything as it was: the system's own settings file and key were never touched
  rm -f "$STATE/skip-version"
  unset PERSONAL_OS_UPDATE_CONF PERSONAL_OS_UPDATE_KEY PERSONAL_OS_UPDATE_ALLOW_ANY_URL
  # the system's own settings give the package source of the system back, or take the test's away
  personal-os-update after-install >/dev/null 2>&1
  if grep -qs '10\.0\.2\.2' /etc/apt/sources.list.d/personal-os.sources; then rm -f /etc/apt/sources.list.d/personal-os.sources; fi
  # an image that has an update source: one look at the real one, with a folder of its own for what it
  # remembers. What it says is printed, not judged: the virtual PC may have no way out, and the source may
  # not be published yet.
  if grep -qs '^SOURCE_URL=https://' /etc/personal-os/update.conf; then
    out=$(PERSONAL_OS_UPDATE_STATE="$UD/real-look" timeout 300 personal-os-update check 2>&1); rc=$?
    echo "update test, a look at the real source: exit status $rc; it said: $(printf '%s' "$out" | head -n 1 | cut -c 1-140)"
  else
    echo "update test, a look at the real source: this image has none"
  fi
  systemctl start personal-os-update.timer >/dev/null 2>&1 || true
  rm -rf "$UD"
  echo "update test, left as it was: the test's address in the package sources: $(count_in /etc/apt/sources.list /etc/apt/sources.list.d/*); in the settings: $(count_in /etc/personal-os/update.conf); folder of the test: $(here "$UD")"
else
  echo "update test: not run (@UPDATE_WHY@)"
fi
"""

SCRIPT_DISK = 196608

KEYS = {" ": "spc", "-": "minus", "/": "slash", ".": "dot", "\n": "ret", "\t": "tab"}


def guest_script(with_chrome):
    return (GUEST_SCRIPT.replace("@CHROME@", "yes" if with_chrome else "no").replace("@UPDATE_STATIC@", UPDATE_STATIC)
            .replace("@WEB_LINES@", WEB_LINES).replace("@USB_LINES@", USB_LINES).replace("@OSREL_LINES@", OSREL_LINES).replace("@CMD_LINES@", CMD_LINES)
            .replace("@MENU_LINES@", MENU_LINES))


def build_probe(out):
    """Build the test program of the .exe layer (image/windows-probe.cs) with the
    C# compiler of this computer; it is not part of the image. -> (the program as
    text in base64, or "" if it could not be built; a line that says what happened)"""
    source = os.path.join(os.path.dirname(os.path.abspath(__file__)), "windows-probe.cs")
    exe = os.path.join(out, "personal-os-probe.exe")
    try:
        done = subprocess.run(["mcs", "-nologo", "-optimize+", "-target:exe", "-out:" + exe,
                               "-r:System.Windows.Forms.dll", "-r:System.Drawing.dll", source],
                              capture_output=True, text=True, timeout=300)
    except (OSError, subprocess.SubprocessError) as err:
        return "", "the .NET test program was not built here (%s)" % err
    if done.returncode != 0 or not os.path.isfile(exe):
        return "", "the .NET test program was not built here: %s" % (done.stdout + done.stderr).strip()[:400]
    with open(exe, "rb") as fh:
        data = fh.read()
    return base64.encodebytes(data).decode(), "the .NET test program: %d bytes, sha256 %s" % (
        len(data), hashlib.sha256(data).hexdigest())


def update_test_source(out):
    """What the update test needs, made on this computer: a signed update source that holds a NEWER
    Personal OS (the files of this image's own package, plus one marker file), and a second source signed
    with a key that nobody trusts. The virtual PC reads them through the address of this computer, 10.0.2.2.
    -> (folder to serve, the public key as text, version in the image, newer version, a line that says
    what happened); the folder is "" when the test cannot be made.
    It is made in a folder of its own, away from `out` (the pictures and logs that are kept after the run: the
    keys' folders must not end up among them), and taken away again when this program ends."""
    repo = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    staged = os.environ.get("PERSONAL_OS_STAGED") or os.path.join(repo, "build")
    tree = os.path.join(staged, "pkgroot")
    debs = sorted(glob.glob(os.path.join(staged, "pkgroot.deb", "personal-os_*_all.deb")))
    if not os.path.isdir(tree) or len(debs) != 1:
        return "", "", "", "", "no staged package in %s (the update test needs the build folder of this image)" % staged
    for tool in ("gpg", "dpkg-deb", "dpkg", "xz", "sha256sum", "md5sum"):
        if not shutil.which(tool):
            return "", "", "", "", "%s is not installed on this computer" % tool
    try:
        old = subprocess.run(["dpkg-deb", "-f", debs[0], "Version"], capture_output=True, text=True, timeout=60,
                             check=True).stdout.strip()
        found = re.fullmatch(r"(.*?)([0-9]+)", old)
        new = "%s%d" % (found.group(1), int(found.group(2)) + 1) if found else old + "1"
        if subprocess.run(["dpkg", "--compare-versions", new, "gt", old], timeout=30).returncode != 0:
            return "", "", "", "", "no newer version than %s could be made" % old
        work = tempfile.mkdtemp(prefix="update-source-")
        atexit.register(shutil.rmtree, work, True)
        copy = os.path.join(work, "tree")
        shutil.copytree(tree, copy, symlinks=True)
        marker = os.path.join(copy, "usr/share/personal-os/update-test-marker")
        os.makedirs(os.path.dirname(marker), exist_ok=True)
        with open(marker, "w", encoding="utf-8") as fh:
            fh.write("the update of the boot test\n")
        notes = os.path.join(work, "notes.txt")
        with open(notes, "w", encoding="utf-8") as fh:
            fh.write("The update of the boot test.\n\nIt is the same as the version before, with one marker file.\n")
        update = os.path.join(repo, "image", "update")
        steps = [["sh", os.path.join(update, "build-package.sh"), "--root", copy, "--version", new,
                  "--out", os.path.join(work, "debs"), "--notes", notes],
                 ["sh", os.path.join(update, "make-signing-key.sh"), os.path.join(work, "keyA")],
                 ["sh", os.path.join(update, "make-signing-key.sh"), os.path.join(work, "keyB")]]
        for step in steps:
            done = subprocess.run(step, capture_output=True, text=True, timeout=600)
            if done.returncode != 0:
                return "", "", "", "", "%s failed: %s" % (os.path.basename(step[1]), (done.stdout + done.stderr).strip()[-300:])
        new_deb = os.path.join(work, "debs", "personal-os_%s_all.deb" % new)
        serve = os.path.join(work, "serve")
        for name, key in (("good", "keyA"), ("bad", "keyB")):
            home = os.path.join(work, key, "home")
            listing = subprocess.run(["gpg", "--homedir", home, "--list-secret-keys", "--with-colons"], capture_output=True,
                                     text=True, timeout=60).stdout
            fingerprint = next((line.split(":")[9] for line in listing.splitlines() if line.startswith("fpr:")), "")
            done = subprocess.run(["sh", os.path.join(update, "make-repo.sh"), "--deb", new_deb, "--out",
                                   os.path.join(serve, name), "--sign", fingerprint, "--gnupghome", home],
                                  capture_output=True, text=True, timeout=300)
            if done.returncode != 0 or not fingerprint:
                return "", "", "", "", "the %s update source could not be made: %s" % (name, (done.stdout + done.stderr).strip()[-300:])
        with open(os.path.join(work, "keyA", "personal-os-archive.asc"), encoding="utf-8") as fh:
            public = fh.read().strip()
    except (OSError, subprocess.SubprocessError) as err:
        return "", "", "", "", "the update source could not be made: %s" % err
    return serve, public, old, new, "update source made: %s -> %s, signed with a key of its own" % (old, new)


def serve_folder(folder):
    """Serve a folder on this computer's loopback address (the virtual PC reaches it as 10.0.2.2). -> (process, port)"""
    probe = socket.socket()
    probe.bind(("127.0.0.1", 0))
    port = probe.getsockname()[1]
    probe.close()
    process = subprocess.Popen([sys.executable, "-m", "http.server", str(port), "--bind", "127.0.0.1", "--directory", folder],
                               stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    for _ in range(50):
        try:
            socket.create_connection(("127.0.0.1", port), timeout=0.5).close()
            return process, port
        except OSError:
            time.sleep(0.1)
    process.kill()
    return None, 0


def update_parts(update=None, why=""):
    """-> (the static part, the end-to-end part) of the update test for a guest script, ready to be used. update
    is (the public key as text, the port the made-up update source is served on), or None when there is none"""
    public, port = update if update else ("none", 0)
    whole = (UPDATE_END_TO_END.replace("@UPDATE_E2E@", "yes" if update else "no")
             .replace("@UPDATE_PORT@", str(port))
             .replace("@UPDATE_WHY@", re.sub(r"[^A-Za-z0-9 ._,:()/-]", "", why)[:200])
             .replace("@UPDATE_KEY@", public))
    return UPDATE_STATIC, whole


def install_script(out, update=None, why=""):
    """The checks script for the install test, with the test program of the .exe layer in it and, when there is
    a made-up update source (update = (the public key as text, the port it is served on)), the update test"""
    text, said = build_probe(out)
    print(said, flush=True)
    static, whole = update_parts(update, why)
    script = INSTALL_SCRIPT.replace("@UPDATE_STATIC@", static).replace("@UPDATE_END_TO_END@", whole).replace("@WEB_LINES@", WEB_LINES)
    return script.replace("@PROBE_EXE@", text.strip())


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
    """One running virtual PC. mode: "uefi", "bios", or a (kernel, initrd, words) tuple.

    The checks script reaches the system as a small read-only disk, /dev/vda
    there. With target (an empty disk image to install on) the PC also gets
    that disk, as an ordinary SATA disk (/dev/sda) that is first in the boot
    order, and a pointer the test can click with.
    """

    def __init__(self, name, iso, out, mode, script="", target=None, stick=False):
        self.name, self.out = name, out
        self.mon_path = os.path.join(out, name + ".monitor")
        self.qmp_path = os.path.join(out, name + ".qmp.monitor")
        self.qmp_sock, self.qmp_buffer = None, b""
        self.resets = 0                         # resets that the PC itself asked for (a restart), as QEMU tells of them
        self.serial = os.path.join(out, name + "-serial.txt")
        disk = os.path.join(out, name + "-checks.img")
        with open(disk, "wb") as fh:
            data = script.encode()
            fh.write(data + b"\n" * (SCRIPT_DISK - len(data)))
        accel = "kvm:tcg" if os.access("/dev/kvm", os.R_OK | os.W_OK) else "tcg"
        cmd = ["qemu-system-x86_64", "-name", name, "-m", "4096", "-smp", "2", "-cpu", "max",
               "-display", "none", "-vga", "std", "-nic", "user,model=virtio-net-pci",
               "-drive", "if=none,id=cd,media=cdrom,readonly=on,format=raw,file=" + esc(iso),
               "-drive", "if=virtio,format=raw,readonly=on,file=" + esc(disk),
               "-serial", "file:" + esc(self.serial),
               "-monitor", "unix:%s,server=on,wait=off" % esc(self.mon_path)]
        if target:
            cmd += ["-drive", "if=none,id=hd,format=raw,file=" + esc(target),
                    "-device", "ide-hd,drive=hd,bus=ide.0,bootindex=0",
                    "-device", "ide-cd,drive=cd,bus=ide.1,bootindex=1",
                    "-device", "qemu-xhci", "-device", "usb-tablet",
                    # a sound card that plays into nowhere, so that the sound service, and Windows
                    # programs through it, have something real to talk to
                    "-audiodev", "none,id=snd0", "-device", "intel-hda",
                    "-device", "hda-duplex,audiodev=snd0",
                    "-qmp", "unix:%s,server=on,wait=off" % esc(self.qmp_path)]
        else:
            # With -kernel, QEMU itself takes the first place in the boot order.
            cmd += ["-device", "ide-cd,drive=cd" + (",bootindex=0" if mode in ("uefi", "bios") else "")]
            if stick:
                # a USB stick of 128 MB (an empty file) for the test of the stick maker; it is no place to start from
                stick_file = os.path.join(out, name + "-stick.img")
                with open(stick_file, "wb") as fh:
                    fh.truncate(128 * 1024 * 1024)
                cmd += ["-drive", "if=none,id=stick,format=raw,file=" + esc(stick_file),
                        "-device", "qemu-xhci,id=usbbus", "-device", "usb-storage,bus=usbbus.0,drive=stick"]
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

    def _qmp_read(self):
        """-> the next answer on the second control line (events are passed over)"""
        try:
            while True:
                while b"\n" not in self.qmp_buffer:
                    chunk = self.qmp_sock.recv(4096)
                    if not chunk:
                        return {}
                    self.qmp_buffer += chunk
                line, self.qmp_buffer = self.qmp_buffer.split(b"\n", 1)
                answer = json.loads(line)
                if answer.get("event") == "RESET" and (answer.get("data") or {}).get("guest"):
                    self.resets += 1
                if "event" not in answer:
                    return answer
        except (socket.timeout, ValueError):
            return {}

    def qmp(self, execute, **arguments):
        if self.qmp_sock is None:
            self.qmp_sock = socket.socket(socket.AF_UNIX)
            self.qmp_sock.settimeout(15)
            self.qmp_sock.connect(self.qmp_path)
            self._qmp_read()                    # the greeting
            self.qmp("qmp_capabilities")
        message = {"execute": execute}
        if arguments:
            message["arguments"] = arguments
        self.qmp_sock.sendall(json.dumps(message).encode() + b"\n")
        return self._qmp_read()

    def guest_resets(self):
        """-> how many times the PC has reset itself (a restart that it asked for) since it started. QEMU tells of each with
        an event on the second control line; the events that wait there are read with the answer to any question."""
        self.qmp("query-status")
        return self.resets

    def click(self, x, y, width, height, twice=False):
        """Move the pointer to a spot of the screen (in its own pixels), click, and
        move it out of the way again: left on a button it hides the button's
        word from the next look at the screen. The pointer comes close first
        and then makes the last small steps, as a hand does: a click straight
        after one long jump is not taken by the window under it."""
        def move(to_x, to_y):
            def spot(value, size):
                return max(0, min(32767, int(value * 32767 / max(1, size - 1))))
            self.qmp("input-send-event", events=[
                {"type": "abs", "data": {"axis": "x", "value": spot(to_x, width)}},
                {"type": "abs", "data": {"axis": "y", "value": spot(to_y, height)}}])
            time.sleep(0.4)
        move(x - 40, y - 12)
        move(x - 4, y - 1)
        move(x, y)
        for _ in range(2 if twice else 1):
            for down in (True, False):
                self.qmp("input-send-event", events=[{"type": "btn", "data": {"down": down, "button": "left"}}])
                time.sleep(0.15)
        move(3, height // 2)

    def screen(self, label):
        """-> (width, height, pixels) of the screen now; with a label also saved as a picture"""
        ppm = os.path.join(self.out, "%s-%s.ppm" % (self.name, label or "look"))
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
        if label:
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
                 + chunk(b"IDAT", zlib.compress(rows, 6)) + chunk(b"IEND", b""))


def print_picture(label, width, height, pixels, colour=False):
    """Print a screen picture into the log, as text: a PNG in base64 between two
    marker lines (grey unless colour is asked for: a third of the size). The
    log can be fetched by a program, the "boot-test" files only by a person
    who signs in, so this is how a test in the cloud shows what was on
    screen."""
    if not width:
        return
    if colour:
        kind, step, data = 2, width * 3, pixels
    else:
        kind, step, data = 0, width, pixels[1::3]
    rows = b"".join(b"\0" + data[y * step:(y + 1) * step] for y in range(height))

    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)
    png = (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, kind, 0, 0, 0))
           + chunk(b"IDAT", zlib.compress(rows, 9)) + chunk(b"IEND", b""))
    text = base64.b64encode(png).decode()
    print("PICTURE-BEGIN %s %dx%d" % (label, width, height))
    for i in range(0, len(text), 120):
        print(text[i:i + 120])
    print("PICTURE-END %s" % label, flush=True)


def pixel(width, pixels, x, y):
    i = (y * width + x) * 3
    return tuple(pixels[i:i + 3])


def skyish(colour):
    """Is this a sky blue, from the deep blue of the wallpaper's corner to the pale blue of the round button?"""
    red, green, blue = colour
    return blue > 150 and blue - red > 60 and green > red + 20 and blue >= green


def goldish(colour):
    """Is this a pale gold, from cream to gold (the sun of the wallpaper, the bottom of the round button)?"""
    red, green, blue = colour
    return red > 200 and green > 170 and red - blue > 45 and red >= green


def bright_mark(colour):
    """Is this one of the colours of the mark? The desktop's mark, the round button at the top of the rail, is
    drawn in sky blue and light gold. (The rail's icons are nearly white, so they are not these.)"""
    return skyish(colour) or goldish(colour)


RAIL = (19, 29, 45)          # the rail's own colour (#131d2d)


def mark_spot(width, height, pixels, xs, ys, first):
    """-> (left, top, right, bottom) of the round button, found among the dots of the mark's colours in these columns and
    rows (sampled every second dot), or None. The button is the first thing of the rail in those colours (`first` says
    which: the one with the smallest row, for a strip at the side, or the smallest column, for a bar along the bottom);
    further along the mark of the window in use, and the update sign, have colours of the same kind. It is one spot
    about 30 to 50 dots across."""
    found = []
    for y in ys:
        for x in xs:
            if bright_mark(pixel(width, pixels, x, y)):
                found.append((x, y))
    if len(found) < 60:
        return None
    if first == "row":
        top = min(y for _, y in found)
        spot = [(x, y) for x, y in found if y <= top + 52]
    else:
        left = min(x for x, _ in found)
        spot = [(x, y) for x, y in found if x <= left + 52]
    left, right = min(x for x, _ in spot), max(x for x, _ in spot)
    top, bottom = min(y for _, y in spot), max(y for _, y in spot)
    if len(spot) < 60 or not (24 <= right - left <= 52 and 24 <= bottom - top <= 52):
        return None
    return left, top, right, bottom


def is_rail_colour(width, pixels, x, y):
    return all(abs(a - b) <= 4 for a, b in zip(pixel(width, pixels, x, y), RAIL))


def strip_is_up(width, height, pixels):
    """Is the rail there as a strip at the left edge? Its round button stands at the top: one spot of the mark's colours
    about 30 to 50 dots across, with the rail's own dark colour beside and below it."""
    spot = mark_spot(width, height, pixels, range(8, 78, 2), range(int(height * 0.05), int(height * 0.65), 2), "row")
    if spot is None:
        return False
    left, top, right, bottom = spot
    across, down = (left + right) // 2, (top + bottom) // 2
    edge = (right - left) // 2 + 3
    return (is_rail_colour(width, pixels, across - edge, down) and is_rail_colour(width, pixels, across + edge, down)
            and is_rail_colour(width, pixels, across, bottom + 5))


def bar_is_up(width, height, pixels):
    """Is the rail there as a bar along the bottom of the screen (the way it comes, like a taskbar)? Its round button
    stands at the left end: one spot of the mark's colours about 30 to 50 dots across, with the rail's own dark colour
    beside it, above it and below it, and the same dark colour along the bar, in the middle of the screen, where nothing
    is drawn but now and then the button of a window. (The colours of the button alone are not enough: a boot menu has
    them too.)"""
    # only the rows of the bar itself, 44 dots high (above it is the wallpaper, and its blue is a blue of the mark too)
    spot = mark_spot(width, height, pixels, range(2, 150, 2), range(height - 42, height, 2), "column")
    if spot is None:
        return False
    left, top, right, bottom = spot
    across, down = (left + right) // 2, (top + bottom) // 2
    edge = (right - left) // 2 + 3
    if not (is_rail_colour(width, pixels, across - edge, down) and is_rail_colour(width, pixels, across + edge, down)
            and is_rail_colour(width, pixels, across, top - 4) and is_rail_colour(width, pixels, across, bottom + 4)):
        return False
    # the bar goes on to the right: at least seven of ten places between the middle of the screen and its three quarters
    # (the buttons of open windows stand at the left, next to the round button; the clock and the others at the right)
    along = [width * (45 + 3 * i) // 100 for i in range(10)]
    return sum(is_rail_colour(width, pixels, x, down) for x in along) >= 7


def desktop_is_up(width, height, pixels):
    """Is the rail there, at the bottom of the screen (a bar) or at the left edge (a strip)?"""
    if width < 200 or height < 200:
        return False
    return bar_is_up(width, height, pixels) or strip_is_up(width, height, pixels)


def wallpaper_shown(width, height, pixels):
    """Is the wallpaper on the desktop: sky blue towards the top left, the pale gold sun in the bottom
    right corner? (Checked on a 16:10 screen with nothing open.)"""
    if not width:
        return False
    red, green, blue = pixel(width, pixels, int(width * 0.3), int(height * 0.06))
    sky = blue > red + 60 and 90 < blue < 200 and green < blue
    return sky and goldish(pixel(width, pixels, int(width * 0.92), int(height * 0.9)))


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


INVERT = bytes(255 - i for i in range(256))


def read_screen(width, height, pixels, folder=None, scale=2):
    """-> the words on a screen picture, read with tesseract:
    [(text, x, y, width, height, line id), ...] in the screen's own pixels"""
    if not width:
        return []
    grey = pixels[1::3]                       # the green part is grey enough
    sample = grey[::97]
    if sum(sample) / len(sample) < 110:
        grey = grey.translate(INVERT)         # light text on dark: make it dark on light
    rows = []
    for y in range(height):
        row = grey[y * width:(y + 1) * width]
        wide = bytes(itertools.chain.from_iterable(zip(*([row] * scale))))
        rows.extend([wide] * scale)
    handle, name = tempfile.mkstemp(suffix=".pgm", dir=folder)
    with os.fdopen(handle, "wb") as fh:
        fh.write(b"P5\n%d %d\n255\n" % (width * scale, height * scale) + b"".join(rows))
    try:
        done = subprocess.run(["tesseract", name, "stdout", "--psm", "11", "tsv"],
                              stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, check=False)
    finally:
        os.remove(name)
    return read_words(done.stdout.decode(errors="replace"), scale)


def read_words(table, scale=1):
    """-> the words of tesseract's table output"""
    words = []
    for line in table.splitlines()[1:]:
        part = line.split("\t")
        if len(part) < 12 or part[0] != "5" or not part[11].strip():
            continue
        x, y, w, h = (int(part[i]) // scale for i in (6, 7, 8, 9))
        words.append((part[11].strip(), x, y, w, h, (scale, part[2], part[3], part[4])))
    return words


def read_twice(width, height, pixels, folder=None):
    """-> the words of a screen picture read at two magnifications, one list after
    the other. Small letters such as a button's are sometimes read wrongly at
    one size and rightly at the other ("Canc" for "Cancel" stopped a whole
    test once), so what is looked for is looked for in both readings."""
    return read_screen(width, height, pixels, folder, 3) + read_screen(width, height, pixels, folder, 2)


def plain(text):
    return re.sub(r"[^a-z0-9]", "", text.lower())


def find_text(words, phrase):
    """-> the middle (x, y) of every place where the words of a phrase stand side by side"""
    want = [plain(p) for p in phrase.split()]
    found = []
    for i in range(len(words) - len(want) + 1):
        run = words[i:i + len(want)]
        if [plain(w[0]) for w in run] == want and len({w[5] for w in run}) == 1:
            x0, x1 = min(w[1] for w in run), max(w[1] + w[3] for w in run)
            y0, y1 = min(w[2] for w in run), max(w[2] + w[4] for w in run)
            found.append(((x0 + x1) // 2, (y0 + y1) // 2))
    return found


def as_lines(words):
    """-> the words of a screen as lines of text, top to bottom"""
    lines = {}
    for word in words:
        lines.setdefault(word[5], []).append(word)
    ordered = sorted(lines.values(), key=lambda ws: (min(w[2] for w in ws), min(w[1] for w in ws)))
    return [" ".join(w[0] for w in sorted(ws, key=lambda w: w[1])) for ws in ordered]


def show_text(title, words, most=28):
    print("%s (as read from the screen):" % title)
    for line in as_lines(words)[:most]:
        print("    " + line[:120])
    sys.stdout.flush()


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
            if goldish(p):
                line += "A"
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
    print("%s, %dx%d (A gold, blank black, - + = # darker to lighter):"
          % (title, shot[0], shot[1]))
    print(sketch(*shot), flush=True)


def judge_updates(report, whole=False):
    """-> the things about the update system in a report that are not as expected: its timer and notice are on,
    the notices program runs, the client answers, and, when the update test ran, every step of it went the way
    it should. whole is True for a report of an installed system, which holds the update test (or says why
    it was not run); the report of the live session holds only the first part"""
    problems = []
    lines = report.splitlines()

    def line_of(start):
        return next((line for line in lines if line.startswith(start)), "")

    for wanted in ("update timer: enabled active", "update notice unit: enabled", "notices program running: 1"):
        if wanted not in report:
            problems.append("not seen: " + wanted)
    if not re.search(r"^update package: installed \d", report, re.M):
        problems.append("the package personal-os is not installed")
    if not line_of("update client badge: ").startswith('update client badge: {"text":'):
        problems.append("the update client does not answer for the rail's mark: " + line_of("update client badge: "))
    if not re.search(r"update version kept for going back: personal-os_\S+_all\.deb", report):
        problems.append("the version of Personal OS that came with the image is not kept for going back")
    if "MODE=auto" not in line_of("update settings of the image: "):
        problems.append("updates are not set to install by themselves on the image: " + line_of("update settings of the image: "))
    if "03:00" not in line_of("update timer times: "):
        problems.append("the update timer does not look at 3 at night: " + line_of("update timer times: "))
    if whole:
        polkit = line_of("polkit, for the person at the screen: ")
        if "Update now exit 0;" not in polkit:
            problems.append("polkit does not let the person at the screen press Update now without a password: " + polkit)
        if not re.search(r"changing the update settings exit [1-9]", polkit):
            problems.append("polkit lets the person at the screen change the update settings without a password: " + polkit)
        power = line_of("polkit, for the login screen's account: ")
        other = line_of("polkit, for another account in the same place: ")
        if not power or "not tried" in power:
            problems.append("polkit was not asked what the account of the login screen may do: " + (power or "no answer"))
        elif re.search(r"exit (?:126|127);", power):
            problems.append("polkit's check program could not answer for the account of the login screen: " + power)
        else:
            if "session-" in power:
                problems.append("polkit was asked from inside somebody's session, which says nothing about the login screen: " + power)
            for word, wanted in (("restart", "restart the computer"), ("shut down", "shut the computer down"),
                                 ("restart with others logged in", "restart the computer with others logged in"),
                                 ("shut down with others logged in", "shut the computer down with others logged in")):
                if not re.search(r"(: |; )%s exit 0;" % re.escape(word), power):
                    problems.append("polkit does not let the login screen's account %s without a password, so its button cannot work: %s"
                                    % (wanted, power))
            for word, wanted in (("managing the system's services", "manage the system's services"),
                                 ("suspending", "suspend the computer"),
                                 ("restarting past what blocks it", "restart the computer although something blocks it")):
                if not re.search(r"(: |; )%s exit [1-9];" % re.escape(word), power):
                    problems.append("polkit lets the account of the login screen %s without a password: %s" % (wanted, power))
        if not other or "not tried" in other:
            problems.append("polkit was not asked what another account may do where the login screen is: " + (other or "no answer"))
        elif re.search(r"exit (?:126|127);", other):
            problems.append("polkit's check program could not answer for another account: " + other)
        else:
            if "session-" in other:
                problems.append("polkit was asked from inside somebody's session, which says nothing about another account: " + other)
            for word, wanted in (("restart", "restart the computer"), ("shut down", "shut the computer down"),
                                 ("restart with others logged in", "restart the computer with others logged in"),
                                 ("shut down with others logged in", "shut the computer down with others logged in")):
                if not re.search(r"(: |; )%s exit [1-9];" % re.escape(word), other):
                    problems.append("polkit lets an account that is not the login screen's %s without a password: %s" % (wanted, other))
    skipped = line_of("update test: not run")
    if skipped:
        if os.environ.get("GITHUB_ACTIONS"):
            problems.append("the update test did not run: " + skipped[len("update test: not run"):].strip(" ()"))
        return problems
    if "update test, " not in report:
        if whole:
            problems.append("the update test did not print anything")
        return problems                         # the live session: only the first part is there
    unknown = line_of("update test, an unknown key:")
    if "exit status 1; accepted: 0; update offered: 0;" not in unknown or "signature was not accepted" not in unknown:
        problems.append("update: a source signed by an unknown key was not refused as it should be: " + unknown)
    found = re.search(r"exit status 0; accepted: 1; installed: (\S+); offered: (\S+); update offered: 1$",
                      line_of("update test, the right source:"))
    if not found:
        problems.append("update: the signed source was not accepted, or no newer version was seen: "
                        + line_of("update test, the right source:"))
        return problems
    old, new = found.groups()
    if '"class":"ready"' not in line_of("update test, the mark on the rail:"):
        problems.append("update: the rail's mark did not say that an update is ready")
    if not re.search(r"notices shown by the notices program: [1-9]", line_of("update test, notices shown")):
        problems.append("update: the notice \"Updates are ready\" was not shown by the notices program")
    # The test's own package asks for no restart. Updates of Debian that came out since the image was built are installed
    # with it ("Installing 2 other update(s)"), and one of those may ask for one: that is not held against the image.
    others = re.search(r"Installing [1-9]\d* other update", line_of("update test, install said:")) is not None
    wanted = ("exit status 0; now installed: %s; marker of the new version: present; last result: ok; can go back: yes; "
              "restart needed: " % new)
    done = line_of("update test, install:")
    if wanted not in done or done.split(wanted, 1)[1].strip() not in (("0", "1") if others else ("0",)):
        problems.append("update: the installation did not go as it should: " + line_of("update test, install:"))
    after = line_of("update test, after the install:")
    if not re.search(r"labwc 1, waybar 1, mako 1; settings program present; files kept instead of replaced: 0; "
                     r"version kept for going back: personal-os_%s_all\.deb" % re.escape(old), after):
        problems.append("update: after the installation the desktop, or what it keeps, is not as it should be: " + after)
    for when, start in (("the installation", "update test, the installer after the install:"),
                        ("going back", "update test, the installer after going back:")):
        if "files back: 0; entry in the menus: 0" not in line_of(start):
            problems.append("update: after %s the installer's files, or its entry in the menu, are back: %s"
                            % (when, line_of(start)))
    if "Everything is up to date" not in line_of("update test, the same again:"):
        problems.append("update: a second installation did not say that everything is up to date")
    back = line_of("update test, going back:")
    if "exit status 0; now installed: %s; marker: absent; skipped: %s" % (old, new) not in back:
        problems.append("update: going back to the earlier version did not work: " + back)
    again = line_of("update test, after going back:")
    if "update offered: 0; skipped: 1; was installed before: %s; files kept instead of replaced: 0" % old not in again:
        problems.append("update: after going back the skipped version is offered again, or files were kept: " + again)
    left = line_of("update test, left as it was:")
    if "the test's address in the package sources: 0; in the settings: 0; folder of the test: absent" not in left:
        problems.append("update: the test did not leave the system as it was: " + left)
    return problems


def judge(report, uefi, with_chrome, finished):
    """-> the list of things in a report from inside the system that are not as expected"""
    problems = []
    if not finished:
        problems.append("the checks inside the system did not finish")
    for wanted in ("running labwc: 1", "running waybar: 1", "running the password prompt program: 1",
                   "uid=1000(user)", "desktop belongs to: user tty1", "apt-get update: exit status 0",
                   "sandbox: inside-ok",
                   # the live session logs its user in by itself; the login screen is for installed systems
                   "login manager: inactive", "text login on the first console: active",
                   "start-up files hold: our picture 1, drivers that should stay out 0;",
                   "start-up picture: active; it stays until the next screen draws: 1",
                   # quiet start: no messages, no blinking cursor, no lines about the services
                   "quiet splash loglevel=3 vt.global_cursor_default=0 systemd.show_status=0"):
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
    for line in lines:
        # The installer that is running can still have stopped at its start (a step that needs another step
        # before it, a step that cannot be loaded): its window then says so, and its log has an ERROR line.
        if line.startswith(("installer says:", "installer log:")) and re.search(r"\b(ERROR|FATAL)\b", line):
            problems.append("the installer reported an error when it started: " + " ".join(line.split())[-170:])
            break
    for line in lines:
        # A part of the rail that cannot show itself says so: "[error] clock: ..."
        # or, when it could not even be made, "[warning] module clock: ...".
        failed = re.match(r"rail problem: \[\w+\] (?:module )?((?:clock|custom|wlr|network|pulseaudio|battery)[\w/#-]*): ", line)
        if failed:
            problems.append("the rail cannot show its part \"%s\"" % failed.group(1))
    if "screen locked: 0" not in report:
        problems.append("the live session locked its screen, and its password is public")
    # "... 1 screen(s), the first now at 1280x800 (the screen itself asks for 1280x800), offers 13 size(s),
    # says it is a virtual PC: True"; the test machine is a virtual PC, so the program has to know that
    if not re.search(r"^screen size program: exit status 0; [1-9]\d* screen\(s\), the first now at \d+x\d+ "
                     r"\(the screen itself asks for [^)]*\), offers [1-9]\d* size\(s\), says it is a virtual PC: (?:True|False|None)$",
                     report, re.M):
        problems.append("the program for the screen's size gave no list of sizes")
    elif "says it is a virtual PC: True" not in report:
        problems.append("the program for the screen's size does not know that this is a virtual PC")
    if "picture of the screen: exit status 0; 89504e470d0a1a0a;" not in report:
        problems.append("the program for a picture of the screen made no picture")
    if "locking while something plays, with nothing playing: exit status 1" not in report:
        problems.append("the lock thinks that something plays when nothing does")
    if with_chrome:
        if "add-chrome: exit status 0" not in report:
            problems.append("not seen: add-chrome: exit status 0")
        if not page_shown("chrome"):
            problems.append("Google Chrome did not show a test page")
    return problems + judge_browser(report) + judge_usb(report) + judge_osrelease(report) + judge_cmd(report) + judge_menu(report) + judge_updates(report)


def judge_osrelease(report):
    """-> what is wrong with the system's own description on the real image: /etc/os-release is the link to the file of Personal OS (not
    the base system's plain copy), it names Personal OS and says its version (the one of the installed update package), and the note
    of the base system about that file is gone"""
    found = re.search(r"^the system's description: link (\S*); name (.*); version (\S*); notes left: (\d+)$", report, re.M)
    if not found:
        return ["system description: not seen"]
    link, name, version, notes = found.groups()
    problems = []
    if link != "../usr/lib/os-release":
        problems.append("system description: /etc/os-release is not the link to the file of Personal OS (%s)" % (link or "a plain file"))
    if name != "Personal OS":
        problems.append("system description: it names %r and not Personal OS" % name)
    if not re.fullmatch(r"[0-9]+(\.[0-9]+)+", version):
        problems.append("system description: its version is not a number such as 0.4.5 (%s)" % (version or "none"))
    else:
        installed = re.search(r"^update package: installed (\S+)", report, re.M)
        if installed and installed.group(1) != version:
            problems.append("system description: it says version %s, the installed update package is %s" % (version, installed.group(1)))
    if notes != "0":
        problems.append("system description: the note of the base system about /etc/os-release is still there")
    return problems


def judge_cmd(report):
    """-> what is wrong with the Command Prompt on the real image: it starts and says which system it is, it lists the person's folder, it
    takes two commands put together with &, and its entry of the Start menu and its picture are there"""
    problems = []
    for pattern, what in (
            (r"^the Command Prompt says: Personal OS \[Version [0-9]+(\.[0-9]+)+\]$", "it does not start or does not say which system it is"),
            (r"^the Command Prompt lists the person's folder: Directory of C:\\Users\\user$", "it does not list the person's own folder"),
            (r"^the Command Prompt puts commands together: one,two$", "it does not run two commands that are put together with &"),
            (r"^the Command Prompt entry: 1 window command; the picture: there; found by cmd: 1$",
             "the entry of the Start menu, its way of being found by cmd or its picture is missing")):
        if not re.search(pattern, report, re.M):
            problems.append("Command Prompt: " + what)
    return problems


def judge_menu(report):
    """-> what is wrong with the Start menu on the real image: its program (opens, closes, and with no menu open ends well and starts
    nothing), the settings that the real launcher reads and that let the keyboard go, and the keys, the mouse and the round button"""
    problems = []
    for pattern, what in (
            (r"^the Start menu program with no Start menu open: exit status 0; menus open afterwards: 0$",
             "the program that closes it does not end well when no Start menu is open, or it started one"),
            (r"^the Start menu settings of the person: the launcher reads them, exit status 0; 1 on-demand line$",
             "the real launcher does not accept the settings of the person, or they do not let the keyboard go to another window"),
            (r"^the desktop's keys and mouse use the Start menu program: 5 close lines, 2 key lines; the round button: 1$",
             "the keys or the mouse of the desktop, or the round button of the taskbar, do not use the program of the Start menu")):
        if not re.search(pattern, report, re.M):
            problems.append("Start menu: " + what)
    return problems


def judge_usb(report):
    """-> what is wrong with the stick maker on the real kernel: the list (the stick of the test and nothing else), the test
    image written to it and read back, the refusal of a disk that is no stick, the password action and the window's program"""
    problems = []
    for pattern, what in (
            (r"^USB stick maker program: exit status 0$", "the program that lists the sticks does not run"),
            (r"^USB sticks offered: 1 usable, 0 not usable; disks that are no sticks offered: 0$",
             "the list is wrong: the stick that was plugged in is not the one usable stick, or a disk that is no stick is offered"),
            (r"^USB stick listed: ok\|/dev/sd[a-z]+\|[1-9][0-9]*\|", "the stick is not listed as one that can be written"),
            (r"^writing the test image on /dev/sd[a-z]+: exit status 0; last line: DONE$", "writing the test image on the stick did not end well"),
            (r"^the stick holds the image: yes$", "the stick does not hold the test image after it was written"),
            (r"^the stick's boot sector: 55aa$", "the boot sector of the test image is not on the stick"),
            (r"^refusal of a disk that is no stick: personal-os-usb-write: /dev/vda is not the name of a whole USB stick or SD card",
             "a disk that is no stick was not refused"),
            (r"^password action for writing sticks: org\.personal-os\.usb-write; the window's program: /usr/local/bin/personal-os-usb$",
             "the password action or the window's program of the stick maker is missing")):
        if not re.search(pattern, report, re.M):
            problems.append("USB stick maker: " + what)
    return problems


def judge_browser(report):
    """-> what is wrong with the web browser's wiring: the Web entry and the file types that go to it, the rail's button,
    the password action for adding Google Chrome, and the offer to add it that stays quiet where it must"""
    problems = []
    for pattern, what in (
            (r"^web browser program says: chromium$", "the web browser program does not find the browser that comes with the system"),
            (r"^web addresses open with: personal-os-browser\.desktop; web pages: personal-os-browser\.desktop$",
             "web addresses and web pages do not open with the Web entry"),
            (r"^the Web entry starts: personal-os-browser %U; the browsers' own entries are out of the menu: 2 of 2$",
             "the Web entry or the hiding of the browsers' own entries is wrong"),
            (r"^everyday files open with: the viewer and Notepad for 21 of 21; a program still with: personal-os-open\.desktop$",
             "pictures, PDF documents, films, music or texts do not open with the viewer and Notepad (or a program no longer opens with open-app)"),
            (r"^Notepad with a text file on the screen: status 124; without a screen: status 3; the bytes of the file after it: 61 20 6e 6f 74 65 0d 0a$",
             "Notepad does not stay open with a text file, or opens without a screen, or changed the file by opening it"),
            (r"^the viewer would start: picture personal-os-run personal-os-browser --app=file:///tmp/viewer-check/A%20picture%20%231%20100%25\.png; "
             r"a kind that it does not show: status 4$",
             "the viewer does not hand a picture to the browser as it should (as an app of its own, in a window without tabs), or takes a kind that it cannot show"),
            (r"^the browser shows what the viewer hands it: picture: shown; document: shown; music: shown$",
             "the browser of this system does not show a picture, a PDF document or a sound file that the viewer hands it"),
            (r"^the Web button of the rail: personal-os-run personal-os-browser\s*$", "the rail's Web button does not start the web browser program"),
            (r"^words for kinds of files: PC program / PC installer package / Phone app package / Software package / PC shortcut; "
             r"kinds that name another system: 0 of [1-9][0-9]*$",
             "the file manager's words for kinds of files are not Personal OS's, or a kind still names another system"),
            (r"^adding Chrome needs the administrator: personal-os-browser-install: this changes the system.*; the password action: "
             r"org\.personal-os\.browser-install; the add-on for Chrome: .*manifest\.json", "adding Chrome is not set up (password action or add-on missing)"),
            (r"^the offer to add Chrome, in the live session or after an answer: status 0$", "the offer to add Chrome did not stay quiet"),
            # The toolkit of the browser and of many programs reads this setting before it reads any file of ours; with only
            # a close button in it, their windows have no minimize or maximize button (what 0.3.0 had, and the reason for the line).
            (r"^window buttons in the settings store: [a-z]*:minimize,maximize,close$",
             "the settings store does not give the windows a minimize and a maximize button (the schema or its override is missing)")):
        if not re.search(pattern, report, re.M):
            problems.append("web browser: " + what)
    return problems


def judge_network(report):
    """-> what is wrong with the address of a cable connection, tried on the real network service (NetworkManager): the program
    lists the connections; the address put in by hand (the numbers the network gave) is what the system keeps and what the
    computer has; given back to the network it is dynamic again and nothing of the numbers is left; a gateway outside the
    network is turned away and nothing is changed; IPv6 is switched off and on; a new cable connection is saved and taken away"""
    problems = []
    lines = report.splitlines()

    def line_of(start):
        return next((line for line in lines if line.startswith(start)), "")

    if "the address was not tried:" in report:
        return ["the address of a cable connection could not be tried: there is no cable connection in use, or it has no address, "
                "router or name server"]
    listed = line_of("the network program lists:")
    if not listed.startswith("the network program lists: exit status 0;"):
        problems.append("the network program does not list the connections (%s)" % (listed or "no line"))
    use = line_of("the cable connection in use:")
    if not re.match(r"the cable connection in use: .+ on (?!none$)\S+$", use):
        problems.append("the network program finds no cable connection in use (%s)" % (use or "no line"))
    now = re.match(r"the network now: address (\S+), gateway (\S+), name server (\S+)$", line_of("the network now:"))
    if not now:
        problems.append("the address, router and name server of the cable connection are not known (%s)" % (line_of("the network now:") or "no line"))
        return problems
    address, gateway, server = now.groups()
    if not line_of("set by hand: exit status 0;"):
        problems.append("the address could not be set by hand (%s)" % (line_of("set by hand:") or "no line"))
    kept = "set by hand, as the system keeps it: method manual, address '%s', gateway '%s', dns '%s'" % (address, gateway, server)
    if line_of("set by hand, as the system keeps it:") != kept:
        problems.append("the system does not keep the address that was set by hand (%s)"
                        % (line_of("set by hand, as the system keeps it:") or "no line"))
    has = "set by hand, as the computer has it: address %s, gateway %s, name server %s" % (address, gateway, server)
    if line_of("set by hand, as the computer has it:") != has:
        problems.append("the computer does not have the address that was set by hand (%s)"
                        % (line_of("set by hand, as the computer has it:") or "no line"))
    if not line_of("given back to the network: exit status 0;"):
        problems.append("the connection could not be given back to the network (%s)" % (line_of("given back to the network:") or "no line"))
    if line_of("given back, as the system keeps it:") != "given back, as the system keeps it: method auto, address '', gateway '', dns ''":
        problems.append("after it was given back to the network the system still keeps an address, a gateway or name servers (%s)"
                        % (line_of("given back, as the system keeps it:") or "no line"))
    if not re.match(r"given back, as the computer has it: address \S+, from the network: yes$", line_of("given back, as the computer has it:")):
        problems.append("after it was given back the computer does not get its address from the network (%s)"
                        % (line_of("given back, as the computer has it:") or "no line"))
    if not re.match(r"a gateway outside the network: exit status 2; says: .+; the connection is still: method auto$",
                    line_of("a gateway outside the network:")):
        problems.append("a gateway outside the network was not turned away, or the connection was changed by it (%s)"
                        % (line_of("a gateway outside the network:") or "no line"))
    if line_of("IPv6 off, saved only:") != "IPv6 off, saved only: exit status 0; as the system keeps it: disabled":
        problems.append("IPv6 could not be switched off (%s)" % (line_of("IPv6 off, saved only:") or "no line"))
    if line_of("IPv6 from the network again, saved only:") != "IPv6 from the network again, saved only: exit status 0; as the system keeps it: auto":
        problems.append("IPv6 could not be given back to the network (%s)" % (line_of("IPv6 from the network again, saved only:") or "no line"))
    if not line_of("a new cable connection, saved only: exit status 0;"):
        problems.append("a new cable connection could not be saved (%s)" % (line_of("a new cable connection, saved only:") or "no line"))
    new = ("the new one, as the system keeps it: type 802-3-ethernet, method manual, address '192.168.50.5/24', "
           "gateway '192.168.50.1', dns '192.168.50.1'")
    if line_of("the new one, as the system keeps it:") != new:
        problems.append("the new cable connection is not kept as it was given (%s)" % (line_of("the new one, as the system keeps it:") or "no line"))
    if line_of("taken away again:") != "taken away again: exit status 0; connections with that name left: 0":
        problems.append("the new cable connection was not taken away (%s)" % (line_of("taken away again:") or "no line"))
    return problems


def judge_restart(report, finished):
    """-> what is wrong in the report of the restart check: the settings that were chosen before the PC was restarted and what they
    are after it (the look, a brightness on a made-up backlight, the address of the cable connection set by hand). The volume is
    printed and not judged: it is kept by the sound service, and a virtual PC may have no sound output."""
    problems = []
    if not finished:
        return ["the check of the settings after a restart did not finish"]
    up = re.search(r"^after the restart: the system has been up for (\d+) seconds", report, re.M)
    if not up:
        problems.append("not seen: after the restart: the system has been up for N seconds")
    elif int(up.group(1)) > 1500:
        problems.append("the check after the restart ran on a system that had been up for %s seconds: it was not restarted" % up.group(1))
    before = re.search(r"^before the restart, the look: lock after (\S+) minutes, pointer speed (\S+)", report, re.M)
    after = re.search(r"^after the restart, the look: lock after (\S+) minutes, pointer speed (\S+)", report, re.M)
    if not before or before.groups() != ("7", "-0.4"):
        problems.append("the look settings were not set before the restart (lock.timeout 7, pointer.mouse.speed -0.4): "
                        + (", ".join(before.groups()) if before else "no line about them"))
    if not after:
        problems.append("not seen: after the restart, the look: lock after N minutes, pointer speed X")
    elif before and after.groups() != before.groups():
        problems.append("the look settings did not stay after the restart: %s minutes and speed %s became %s minutes and speed %s"
                        % (before.group(1), before.group(2), after.group(1), after.group(2)))
    first = re.search(r"^before the restart, the brightness \(a made-up backlight\): set to 35: exit status (\d+); .*; it holds (\S+); "
                      r"kept in the home folder: (\S*)$", report, re.M)
    if not first or first.groups() != ("0", "35", "35"):
        problems.append("the brightness was not set and kept before the restart (the program said exit status, the backlight held, "
                        "the home folder kept): " + (", ".join(first.groups()) if first else "no line about it"))
    second = re.search(r"^after the restart, the brightness \(a made-up backlight\): the firmware started it at 100; put back: "
                       r"exit status (\d+); .*; it holds (\S+)$", report, re.M)
    if not second:
        problems.append("not seen: after the restart, the brightness (a made-up backlight): the firmware started it at 100; put back: ...")
    elif second.groups() != ("0", "35"):
        problems.append("the brightness that was chosen was not put back after the restart: exit status %s, the backlight holds %s (35 was chosen)"
                        % second.groups())
    tried = re.search(r"^before the restart, the cable connection set by hand: exit status (\d+); as the system keeps it: method (\S+), "
                      r"address '([^']*)'", report, re.M)
    if not tried:
        if "before the restart, the cable connection was not tried:" in report:
            print("(the cable connection was not tried before the restart: nothing to judge)", flush=True)
        else:
            problems.append("not seen: before the restart, the cable connection set by hand: ...")
    else:
        if tried.group(1) != "0" or tried.group(2) != "manual" or not tried.group(3):
            problems.append("the cable connection was not set by hand before the restart: exit status %s, method %s, address '%s'" % tried.groups())
        kept = re.search(r"^after the restart, the cable connection as the system keeps it: method (\S+), address '([^']*)'; the computer has: (\S*)",
                         report, re.M)
        if not kept:
            problems.append("not seen: after the restart, the cable connection as the system keeps it: ...")
        elif kept.group(1) != "manual" or kept.group(2) != tried.group(3):
            problems.append("the fixed address of the cable connection did not stay after the restart: before method manual, address '%s'; "
                            "after method %s, address '%s'" % (tried.group(3), kept.group(1), kept.group(2)))
        elif kept.group(3) != tried.group(3):
            problems.append("the computer did not have the fixed address after the restart: it should have %s and has '%s'"
                            % (tried.group(3), kept.group(3)))
        back = re.search(r"^the cable connection given back to the network: exit status (\d+); method (\S+)", report, re.M)
        if not back or back.groups() != ("0", "auto"):
            problems.append("the cable connection could not be given back to the network after the check: "
                            + (", ".join(back.groups()) if back else "no line about it"))
    apps_before = re.search(r"^before the restart, the kinds of apps: (.*)$", report, re.M)
    apps_after = re.search(r"^after the restart, the kinds of apps: (.*)$", report, re.M)
    if not apps_before or "exe|" not in apps_before.group(1):
        problems.append("not seen: before the restart, the kinds of apps: exe|...")
    elif not apps_after:
        problems.append("not seen: after the restart, the kinds of apps: ...")
    elif apps_after.group(1) != apps_before.group(1):
        problems.append("the kinds of apps that are on or off did not stay as they were over the restart: before %s; after %s"
                        % (apps_before.group(1)[:200], apps_after.group(1)[:200]))
    updates_before = re.search(r"^before the restart, the choices for updates: (.*)$", report, re.M)
    updates_after = re.search(r"^after the restart, the choices for updates: (.*)$", report, re.M)
    if not updates_before or not updates_after:
        problems.append("not seen: the choices for updates, before and after the restart")
    elif updates_after.group(1) != updates_before.group(1):
        problems.append("the choices for updates did not stay as they were over the restart: before %s; after %s"
                        % (updates_before.group(1)[:200], updates_after.group(1)[:200]))
    return problems


def judge_look(report):
    """-> what is wrong in the part of a report that changes the look of the running desktop"""
    problems = []
    lines = report.splitlines()

    def line_of(start):
        return next((line for line in lines if line.startswith(start)), "")

    if "look check: Nothing wrong with the look." not in report:
        problems.append("the look tool found something wrong with the look of a new system: " + line_of("look check:"))
    count = re.match(r"look settings count: (\d+); changed to begin with: (\d+)$", line_of("look settings count:"))
    if not count or int(count.group(1)) < 200 or count.group(2) != "0":
        problems.append("the list of settings is not as expected: " + line_of("look settings count:"))
    took = re.match(r"making the look's files again takes \(ms\): (\d+)$", line_of("making the look's files again takes"))
    if not took or int(took.group(1)) > 4000:
        problems.append("making the look's files takes too long or did not run: " + line_of("making the look's files again takes"))
    if not line_of("look set the clock: exit status 0;"):
        problems.append("the look tool could not change the clock's colours: " + line_of("look set the clock:"))
    changed = line_of("after the change:")
    if not re.search(r"waybar 1, mako 1, labwc 1; the hour's colour in the rail's style: [1-9]\d*; the minutes': [1-9]\d*; "
                     r"seconds on the rail: [1-9]\d*$", changed):
        problems.append("a change of the clock's colours did not reach the rail, or something stopped: " + changed)
    if not line_of("look preset daylight: exit status 0;"):
        problems.append("the look tool could not take the light look: " + line_of("look preset daylight:"))
    light = line_of("after the light look:")
    if not re.search(r"waybar 1, mako 1, labwc 1; the notices program has the light look: [1-9]\d*$", light):
        problems.append("the light look did not reach the running desktop, or something stopped: " + light)
    if not line_of("look back to the original: exit status 0; changed settings left: 0"):
        problems.append("the look did not go back to the original: " + line_of("look back to the original:"))
    after = line_of("after going back:")
    if not re.search(r"waybar 1, mako 1, labwc 1; the hour's colour is gone from the rail's style: 0$", after):
        problems.append("going back to the original look did not reach the rail, or something stopped: " + after)
    return problems


def judge_clock(report):
    """-> what is wrong in the part of a report that changes the design of the clock (version 0.2.8)"""
    problems = []
    lines = report.splitlines()

    def line_of(start):
        return next((line for line in lines if line.startswith(start)), "")

    reader = re.match(r"the toolkit reads the watch's picture: (yes|no); the one that draws the watch: (\S+)$",
                      line_of("the toolkit reads the watch's picture:"))
    if not reader or reader.group(1) != "yes":
        problems.append("the toolkit cannot read the picture that the program of the watch makes (SVG): " + line_of("the toolkit reads the watch's picture:"))
    if not reader or not reader.group(2).endswith("personal-os-clockface"):
        problems.append("the program that draws the watch is not on the system: " + line_of("the toolkit reads the watch's picture:"))
    for design in ("round", "card", "line", "stacked"):
        line = line_of("clock design %s:" % design)
        watch = "1" if design == "round" else "0"
        if not re.match(r"clock design %s: exit status 0; rails running: 1; a new rail: yes; the watch is in the rail's list: %s; "
                        r"the picture of the watch: (made|none)$" % (design, watch), line):
            problems.append("the clock did not take the design %s, or the rail did not start again as one new rail: %s" % (design, line))
    if "the picture of the watch: made" not in line_of("clock design round:"):
        problems.append("the watch design was chosen, but the picture of the watch was not made: " + line_of("clock design round:"))
    if not re.match(r"the clock is back to the digits: exit status 0; rails running: 1; the watch is in the rail's list: 0$",
                    line_of("the clock is back to the digits:")):
        problems.append("the clock did not go back to the digits: " + line_of("the clock is back to the digits:"))
    return problems


def lit(width, height, pixels):
    """-> the share of a picture's points that are not black (0 for no picture)"""
    if not width or not height:
        return 0.0
    grey = pixels[1::3][::53]
    return sum(1 for value in grey if value > 40) / max(1, len(grey))


# Words that stand on a boot menu or on the login screen, but never on the
# start-up picture, which shows the name alone.
NOT_THE_PICTURE = ("graphics", "password", "enter", "firmware", "shut down", "restart", "login")


def is_startup_picture(text):
    """Do the words read from a screen say it is the start-up picture: the
    system's name, and nothing that belongs to a menu or to a question?"""
    low = text.lower()
    return "personal os" in low and not any(word in low for word in NOT_THE_PICTURE)


# What must not show on the way up (boot menu, start-up picture, login): words that belong to the insides of
# the system, and a black window in the middle of the picture. A person is to see the name and the picture,
# nothing else. Not in the image's hands, so said and not judged: the firmware's own screens (its logo, the
# text of a BIOS), GRUB's first line, "Welcome to GRUB!", which the boot program prints before it has read
# any setting, and the line "GRUB Loading." that the first block of the disk prints in an old-style BIOS start
# (a computer that has no UEFI), after the BIOS and before any file of the image has been read.
LEAK_PATTERNS = (r"\blinux\b", r"\bdebian\b", r"\bubuntu\b", r"\bgnu\b", r"\bloading\b", r"\binitramfs\b",
                 r"\binitrd\b", r"\bramdisk\b", r"\bkernel\b", r"\bsystemd\b", r"\bvmlinuz\b", r"\bcasper\b",
                 r"\bfsck\b", r"reached target", r"\[\s*(ok|failed)\s*\]", r"\blogin:", r"\berror:", r"\bgrub\s*(rescue)?>")
FIRMWARE_SCREENS = ("tianocore", "open platform firmware", "bdsdxe", "seabios", "ipxe", "booting from", "welcome to grub",
                    "grub loading")
BRIGHT = bytes(1 if value > 100 else 0 for value in range(256))
BLACK_WINDOW = (0.12, 0.9)          # a black window: this share of the picture is pure black, but not nearly all of it
READ_MOST = 12                      # pictures read for words, at most, in one album


def leaked_words(text):
    """-> what in the text of a screen (its lines divided by " / ") shows the system's insides: the matches, once
    each, as found. The lines that are the firmware's own are left out; a line of the system next to them is not."""
    low = " / ".join(line for line in text.lower().split(" / ") if not any(screen in line for screen in FIRMWARE_SCREENS))
    found = []
    for pattern in LEAK_PATTERNS:
        match = re.search(pattern, low)
        if match and match.group(0) not in found:
            found.append(match.group(0))
    return found


def black_share(width, height, pixels):
    """-> the share (0..1) of a picture's points that are pure black, every 8th point looked at (0 for no picture)"""
    if not width or not height or len(pixels) < width * height * 3:
        return 0.0
    total = black = 0
    for y in range(0, height, 8):
        for x in range(0, width, 8):
            i = (y * width + x) * 3
            total += 1
            black += pixels[i] < 6 and pixels[i + 1] < 6 and pixels[i + 2] < 6
    return black / total


def black_window(width, height, pixels):
    """Is there a black window in the picture: a good part of it pure black, a good part of it not? (A screen
    that is black all over, or a logo on black, is none, and neither is a picture without any pure black.)"""
    low, high = BLACK_WINDOW
    return low <= black_share(width, height, pixels) <= high


def text_bands(width, height, pixels):
    """-> the 8-row bands of a picture that hold text, as a set: rows where many short bright strokes (the parts
    of letters) start. The smooth shapes of a picture, and a spinner, are not text. The same screen gives the
    same set however often it is looked at, so that a screen is read once."""
    if not width or not height or len(pixels) < width * height * 3:
        return frozenset()
    bright = pixels[1::3].translate(BRIGHT)
    return frozenset(y // 8 for y in range(0, height, 2)
                     if bright[y * width:(y + 1) * width].count(b"\x00\x01") >= 6)


class Album:
    """Prints the different screens a person sees on the way (boot menu,
    start-up, login) as colour pictures: each new look once, a few at most.
    It also reads the words of each, so that the test can say what it saw.
    And it looks at every picture it is given for what must not be there:
    words from the system's insides (leaks), a black window in the picture."""

    def __init__(self, name, most=6, folder=None):
        self.name, self.most, self.count, self.last = name, most, 0, None
        self.folder, self.texts = folder, []
        self.read_bands, self.leaks, self.windows, self.worst = [], [], 0, 0.0

    def check(self, shot):
        width, height, pixels = shot
        if not width or not height or not pixels:
            return
        if black_window(*shot):
            self.windows += 1
            self.worst = max(self.worst, black_share(*shot))
            if self.windows <= 2:
                print_picture("%s-black-window-%d" % (self.name, self.windows), *shot, colour=True)
        bands = text_bands(*shot)
        if len(bands) < 2 or bands in self.read_bands or len(self.read_bands) >= READ_MOST:
            return
        self.read_bands.append(bands)
        if not shutil.which("tesseract"):
            return
        text = " / ".join(as_lines(read_screen(*shot, folder=self.folder)))
        new = [word for word in leaked_words(text) if word not in self.leaks]
        if new:
            self.leaks += new
            print("words from the system's insides on the way up (%s): %s; the screen said: %s" %
                  (self.name, ", ".join(new), text[:300]), flush=True)

    def summary(self):
        return "screens with text read: %d; words from the system's insides: %s; a black window in the picture: %s" % (
            len(self.read_bands) if shutil.which("tesseract") else 0, ", ".join(self.leaks) or "none",
            "%d pictures (up to %d%% black)" % (self.windows, round(self.worst * 100)) if self.windows else "none")

    def problems(self):
        found = []
        if self.leaks:
            found.append("on the way up (%s) the screen showed words from the system's insides: %s" %
                         (self.name, ", ".join(self.leaks)))
        if self.windows:
            found.append("on the way up (%s) the screen showed a black window in the picture (%d pictures, up to %d%% "
                         "black)" % (self.name, self.windows, round(self.worst * 100)))
        return found

    def look(self, shot):
        self.check(shot)
        if self.count >= self.most or lit(*shot) < 0.004:
            return
        if self.last is not None and changed(self.last, shot) < 0.04:
            return
        self.count += 1
        self.last = shot
        print_picture("%s-%d" % (self.name, self.count), *shot, colour=True)
        if shutil.which("tesseract"):
            self.texts.append(" / ".join(as_lines(read_screen(*shot, folder=self.folder))))

    def startup_picture_seen(self):
        return any(is_startup_picture(text) for text in self.texts)


def wait_for_desktop(machine, limit, enter_for=0, label="starting", album=None):
    """-> (the last picture, the seconds it took, or None if the desktop never came)
    With an album the screen is looked at every second, because the start-up
    picture may show for only a few; Enter is still pressed every fifth."""
    start = time.time()
    shot = (0, 0, b"")
    beat = 0
    while time.time() - start < limit:
        time.sleep(1 if album else 5)
        beat += 1
        if album and beat % 5:
            shot = machine.screen("")
            if desktop_is_up(*shot):
                return machine.screen(label), time.time() - start
            album.look(shot)
            continue
        if album:                           # the boot menu, before Enter is pressed on it
            album.look(machine.screen(""))
        if time.time() - start < enter_for:
            machine.key("ret")              # choose the first entry of the boot menu
        shot = machine.screen(label)
        if desktop_is_up(*shot):
            return shot, time.time() - start
        if album:
            album.look(shot)
    return shot, None


def login_screen(words):
    """Is this the Personal OS login screen? Its two buttons in the corner are
    read reliably. (Not so the word "Password": the pointer rests on the middle
    of the screen at first and may cover a letter of it; and the words of the
    "Log in" button are dark on a bright colour.)"""
    return bool(find_text(words, "Shut down")) and bool(find_text(words, "Restart"))


def login_power_test(machine, slow, tag):
    """At the real login screen of the installed system: press the Restart button twice (the second press, within a
    few seconds of the first, is what does it) as a person with a mouse would. The PC must go down and come back to
    the login screen: before, the account of the login screen was not allowed to restart the PC and the button
    only said that it did not work. -> a list of problems"""
    shot = machine.screen(tag + "login-power")
    words = read_twice(*shot, folder=machine.out)
    where = find_text(words, "Restart")
    if not where or not login_screen(words):
        show_text("the login screen, before the Restart button was pressed", words)
        print_picture(tag + "login-power-before", *shot, colour=True)
        return ["the Restart button of the login screen was not found on the screen"]
    print_picture(tag + "login-power-before", *shot, colour=True)
    resets_before = machine.guest_resets()
    machine.click(where[0][0], where[0][1], shot[0], shot[1], twice=True)
    time.sleep(2)
    pressed = machine.screen(tag + "login-power-pressed")
    said = read_twice(*pressed, folder=machine.out)
    print_picture(tag + "login-power-pressed", *pressed, colour=True)
    show_text("the login screen just after two presses of Restart", said)
    refusal = [line for line in as_lines(said) if "did not work" in line.lower()]
    if refusal:
        return ["the Restart button of the login screen did not restart the PC: " + refusal[0][:160]]
    # The PC restarts itself: QEMU tells of that with an event (it is also in the picture 2 seconds after the presses, the
    # firmware's first lines). A virtual PC without much to stop and start is back at its login screen after about ten
    # seconds, less than two readings of the screen take, so "the login screen went away" cannot be seen by looking.
    start = time.time()
    went = None                             # seconds after the presses when the PC reset itself
    beat = 0
    while True:
        time.sleep(1)
        beat += 1
        waited = time.time() - start
        if went is None:
            if machine.guest_resets() > resets_before:
                went = waited
                print("the PC restarted by itself within %d seconds after the two presses of Restart" % (waited + 2), flush=True)
            elif waited > 150 * slow:
                show("the screen long after the presses", machine.screen(tag + "login-power-no-restart"))
                return ["two presses of the Restart button of the login screen did not restart the PC (150 seconds later "
                        "the PC had not reset itself)"]
            continue
        if waited - went > 420 * slow:
            show("the screen long after the restart", machine.screen(tag + "login-power-no-return"))
            return ["the PC went down after the Restart button of the login screen, but did not come back to a login screen"]
        if beat % 4 or waited - went < 4:       # the first look comes when the old screen cannot be on the screen any more
            continue
        looked = read_twice(*machine.screen(""), folder=machine.out)
        if login_screen(looked):
            print("the login screen was back %d seconds after the PC restarted" % (waited - went), flush=True)
            time.sleep(3 * slow)
            return []


def start_checks(machine, slow, password=None):
    """Open a terminal with the desktop's own shortcut and start the checks script
    in it. -> (the picture of the desktop before that, a problem or None)"""
    time.sleep(6 * slow)
    desktop = machine.screen("desktop")
    show("the desktop", desktop)
    opened = False
    for _ in range(2):
        machine.key("meta_l-ret")           # the desktop's shortcut for a terminal
        waited = 0
        while waited < 40 * slow and not opened:
            time.sleep(2)
            waited += 2
            opened = changed(desktop, machine.screen("terminal")) > 0.05
        if opened:
            break
    if not opened:
        show("the screen at the end", machine.screen("terminal"))
        return desktop, "no terminal opened with the Windows key + Enter shortcut"
    time.sleep(3 * slow)
    machine.type("sudo sh /dev/vda\n")
    if password:                            # an installed system asks for it
        time.sleep(4 * slow)
        machine.type(password + "\n")
    return desktop, None


def wait_for_serial(machine, word, limit):
    """-> everything the system has sent so far, once it holds word or the time is up"""
    text = ""
    waited = 0
    while waited < limit:
        time.sleep(5)
        waited += 5
        text = machine.serial_text()
        if word in text:
            break
    return text


def wait_for_serial_with_pictures(machine, word, limit, slow, begin="PERSONAL-OS-TEST-BEGIN"):
    """Like wait_for_serial, and the screen is photographed whenever the checks print a line
    PERSONAL-OS-PICTURE name (after the line `begin`, once for each such line). The checks wait a few seconds
    after the line, so that what they showed is still on screen. -> everything the system has sent so far"""
    text = ""
    waited = 0
    taken = 0
    while waited < limit:
        time.sleep(5)
        waited += 5
        text = machine.serial_text()
        part = text.split(begin, 1)[1] if begin in text else ""
        whole = part[:part.rfind("\n") + 1]          # a line still arriving waits for its end
        for name in re.findall(r"^PERSONAL-OS-PICTURE ([^\r\n]+)", whole, re.M)[taken:]:
            taken += 1
            time.sleep(2 * slow)
            print_picture(name.strip(), *machine.screen(name.strip()), colour=True)
        if word in text:
            break
    return text


def wait_for_any(machine, words, limit):
    """-> everything the system has sent so far, once it holds one of the words or the time is up"""
    text = ""
    waited = 0
    while waited < limit:
        time.sleep(2)
        waited += 2
        text = machine.serial_text()
        if any(word in text for word in words):
            break
    return text


def nearest_button(words, label, near):
    """-> the middle of the button with this word that stands on the same line
    of the screen as the words in near (or closest to it), or None"""
    anchors = find_text(words, near)
    buttons = find_text(words, label)
    if not anchors or not buttons:
        return None
    line = anchors[0][1]
    return min(buttons, key=lambda spot: abs(spot[1] - line))


def connect_wifi(machine, name, password, slow):
    """In the Settings window, on its Network page: press "Connect" next to a
    network's name, type its password, press Enter. -> what happened, in words"""
    spot = None
    for _ in range(6):
        shot = machine.screen("wifi")
        words = read_twice(*shot, folder=machine.out)
        spot = nearest_button(words, "Connect", name)
        if spot:
            break
        time.sleep(5 * slow)
    if not spot:
        show_text("the Network page", words)
        return "the network '%s' with its Connect button was not found on the page" % name
    machine.click(spot[0], spot[1], shot[0], shot[1])
    time.sleep(4 * slow)
    asked = machine.screen("wifi-password")
    print_picture("apps-wifi-password", *asked, colour=True)
    words = read_twice(*asked, folder=machine.out)
    if not find_text(words, "Show the password") and not find_text(words, "Password for"):
        show_text("the screen after pressing Connect", words)
        return "pressing Connect did not open a window for the password"
    machine.type(password + "\n")
    return "pressed Connect next to '%s' and typed the password" % name


# The headings of the rows on Settings' Apps page, as people read them there (the first words of each module's
# title, desktop/modules/*.module), top to bottom.
ROW_TITLES = ("Personal OS apps", "PC programs", "Phone apps", "Films and music", "Office documents", "Apple-computer programs",
              "Another system", "RustDesk", "Apple phone apps")


def switch_spot(machine, title):
    """In the Settings window, on its Apps page: where the switch at the end of
    a row is. -> (x, y, the picture it was found on), or (None, None, picture)"""
    shot = machine.screen("switch")
    words = read_twice(*shot, folder=machine.out)
    rows = find_text(words, title)
    if not rows:
        show_text("the Apps page", words)
        return None, None, shot
    # The switch stands under the "Always on" mark of the first row, in the
    # middle of its own row: half way between this row's heading and the next
    # one's, less the space above a heading.
    marks = find_text(words, "Always on")
    x = marks[0][0] + 13 if marks else int(shot[0] * 0.837)
    top = min(spot[1] for spot in rows)
    below = [spot[1] for other in ROW_TITLES if other != title
             for spot in find_text(words, other) if spot[1] > top + 30]
    y = (top + min(below)) // 2 - 22 if below else top + 17
    return x, y, shot


def click_switch(machine, title, password, slow, warning=False):
    """In the Settings window, on its Apps page: click the switch at the end of
    a row, say yes to the question, type the administrator's password into
    the window that asks for it. A plain question takes Enter; a warning has
    no button that Enter presses, so the test goes to "Turn on anyway" with
    Tab first, as a person at the keyboard would. -> what happened, in words"""
    name = plain(title.split()[0])
    x, y, shot = switch_spot(machine, title)
    if x is None:
        return "the row '%s' was not found in the Settings window" % title
    machine.click(x, y, shot[0], shot[1])
    time.sleep(4 * slow)
    asked = machine.screen("switch-question")
    print_picture("%s-switch-question" % name, *asked, colour=True)
    words = read_twice(*asked, folder=machine.out)
    # the question's own button has dark letters on the bright colour, which
    # the reader often misses: its heading and the other button are enough
    if not (find_text(words, "Turn") and (find_text(words, "Cancel") or find_text(words, "anyway") or find_text(words, "memory"))):
        show_text("the screen after the click", words, most=60)
        return "a click on the switch of '%s' brought no question" % title
    if warning:
        if not (find_text(words, "memory") and (find_text(words, "slow") or find_text(words, "hang"))):
            show_text("the question", words, most=60)
            return "the question for '%s' does not warn about memory on this computer" % title
        machine.key("tab")
        time.sleep(1)
    machine.key("ret")
    time.sleep(6 * slow)
    wanted = machine.screen("switch-password")
    print_picture("%s-switch-password" % name, *wanted, colour=True)
    words = read_twice(*wanted, folder=machine.out)
    if not any(find_text(words, word) for word in ("Password", "Authentication", "Authenticate", "Identity")):
        show_text("the screen after the question", words, most=60)
        return "the question was answered, but no window asked for the password"
    machine.type(password + "\n")
    return "clicked the switch of '%s', %s, typed the password into its window" % (
        title, "read the warning about memory and chose to go on" if warning else "answered the question with Enter")


def click_dial(machine, title, slow):
    """Click the small dial at the left end of the title bar of the window
    with this title. It is found by its colour, left of the title's words on
    the same line. -> what happened, in words"""
    shot = machine.screen("dial")
    words = read_twice(*shot, folder=machine.out)
    want = [plain(part) for part in title.split()]
    runs = [words[i:i + len(want)] for i in range(len(words) - len(want) + 1)]
    runs = [run for run in runs if [plain(w[0]) for w in run] == want and len({w[5] for w in run}) == 1]
    if not runs:
        show_text("the screen", words)
        return "no window with the title '%s' was found" % title
    width, height, pixels = shot
    top = min(runs, key=lambda run: min(w[2] for w in run))        # a title stands above what is in the window
    left = min(w[1] for w in top)
    title_y = (min(w[2] for w in top) + max(w[2] + w[4] for w in top)) // 2
    # Going left from the title's first letter, the first thing in the grey
    # of the window buttons (#9097ab) is the dial: nothing else stands there.
    for x in range(left - 12, max(0, left - 900), -1):
        for y in range(max(0, title_y - 5), min(height, title_y + 6)):
            red, green, blue = pixel(width, pixels, x, y)
            if abs(red - 0x90) < 26 and abs(green - 0x97) < 26 and abs(blue - 0xab) < 26:
                machine.click(x - 7, title_y, width, height)
                return "clicked the dial of the window '%s' at %d, %d" % (title, x - 7, title_y)
    return "no dial was found left of the title '%s'" % title


def press_button(machine, label, near):
    """Click the button with this word that stands in the row of some other
    words. -> what happened, in words"""
    shot = machine.screen("press")
    words = read_twice(*shot, folder=machine.out)
    spot = nearest_button(words, label, near)
    if spot is None:
        show_text("the screen", words)
        return "no button '%s' was found in a row with '%s'" % (label, near)
    machine.click(spot[0], spot[1], shot[0], shot[1])
    return "clicked '%s' in the row of '%s' at %d, %d" % (label, near, spot[0], spot[1])


def follow(machine, begin, end, limit, slow):
    """Follow a part of the checks that asks the test for things, line by line:
      PERSONAL-OS-PICTURE name                a colour picture of the screen
      PERSONAL-OS-TEXT name                   the words on the screen, as far as they can be read
      PERSONAL-OS-KEY name                    press a key
      PERSONAL-OS-SWITCH title[|warning]      in Settings, click a switch, say yes (after the
                                              warning about memory, if one is expected) and
                                              give the password
      PERSONAL-OS-WIFI-CONNECT name|password  in Settings, connect to a network
      PERSONAL-OS-DIAL title                  click the dial on a window's title bar
      PERSONAL-OS-PRESS label|near            click the button with this word in the row of other words
    Each line is obeyed once, in the order they come. A key that does nothing
    is pressed now and then, so that the screen does not lock while nobody
    types. -> (the text between begin and end, whether end was seen)"""
    start = time.time()
    pressed = time.time()
    obeyed = 0
    part = ""
    while time.time() - start < limit:
        time.sleep(2)
        text = machine.serial_text()
        part = text.split(begin, 1)[1] if begin in text else ""
        whole = part[:part.rfind("\n") + 1]             # a line still arriving waits for its end
        orders = re.findall(r"^PERSONAL-OS-(PICTURE|TEXT|KEY|SWITCH|WIFI-CONNECT|DIAL|PRESS) ([^\r\n]+)", whole, re.M)
        for kind, what in orders[obeyed:]:
            obeyed += 1
            what = what.strip()
            if kind == "PICTURE":
                time.sleep(2 * slow)
                print_picture(what, *machine.screen(what), colour=True)
            elif kind == "TEXT":
                time.sleep(2 * slow)
                show_text("the screen: %s" % what, read_twice(*machine.screen(what), folder=machine.out))
            elif kind == "KEY":
                machine.key(what)
            elif kind == "SWITCH":
                title, _, extra = what.partition("|")
                said = click_switch(machine, title, TEST_PASSWORD, slow, warning=extra == "warning")
                print("the test, on the Apps page: %s" % said, flush=True)
            elif kind == "DIAL":
                print("the test, on a window's title: %s" % click_dial(machine, what, slow), flush=True)
            elif kind == "PRESS" and "|" in what:
                label, near = what.split("|", 1)
                print("the test, in a window: %s" % press_button(machine, label, near), flush=True)
            elif kind == "WIFI-CONNECT" and "|" in what:
                name, password = what.split("|", 1)
                print("the test, on the Network page: %s" % connect_wifi(machine, name, password, slow), flush=True)
            pressed = time.time()
        if end in part:
            break
        if time.time() - pressed > 45:
            machine.key("shift")
            pressed = time.time()
    return part.split(end, 1)[0].strip(), end in part


def judge_apps(report, finished):
    """-> the list of things in the report about the kinds of apps that are not as expected"""
    problems = []
    if not finished:
        problems.append("the part about the kinds of apps did not finish")
    lines = report.splitlines()

    def line_of(start):
        return next((line for line in lines if line.startswith(start)), "")

    for wanted in ("Settings window open: 1", "turning PC programs on: exit status 0",
                   "kinds of apps now: exe|on|light|PC programs (.exe)",
                   "a .exe program and a private file: could not read it"):
        if wanted not in report:
            problems.append("not seen: " + wanted)
    if "kinds of apps: exe|off|" not in report:
        problems.append("PC programs were not off (or not listed) before they were turned on")
    if "i386" not in line_of("wine:") or not re.search(r"wine: wine-\d+", line_of("wine:")):
        problems.append("Wine, or its 32-bit side, is not there after turning PC programs on")
    if "exit status 0" not in line_of("the .exe drive:"):
        problems.append("the .exe drive could not be set up")
    for bits in ("64-bit", "32-bit"):
        if not re.search(r"Microsoft Windows \d+\.\d+", line_of("a %s .exe program says:" % bits)):
            problems.append("a %s .exe program did not run" % bits)
    # 0.5.1: a program from outside the drive is given its own folder to read and starts in it; in a main folder it is given what
    # looks like its parts and nothing else
    own = line_of("a program in a folder of its own:")
    if own != ("a program in a folder of its own: its file: part-of-the-program; below: part-below; the folder above: hidden; "
               "written next to it: no"):
        problems.append("a PC program in a folder of its own was not given that folder to read, or was given more (%s)" % (own or "no line"))
    main = line_of("a program in a main folder:")
    if main != "a program in a main folder: its part: main-part; another file: hidden":
        problems.append("a PC program in a main folder was not given its part, or was given another file (%s)" % (main or "no line"))
    # 0.5.3: films, music and office documents have switches of their own in Settings, Apps. Off: the viewer plays what the
    # browser can and sends the rest to the switch. On: the player gets every film. Off again with its programs: as before.
    for start, wanted, problem in (
            ("the two switches at first:", r"films\|off\|light\|Films and music \(VLC\);office\|off\|light\|Office documents \(LibreOffice\);$",
             "the switches for films and music and for office documents are not there, or not off, at first"),
            ("files that need a switch open with:", r"the viewer for 16 of 16$",
             "films or office documents that need a switch do not open with the viewer, which knows the switch"),
            ("with the switches off:", r"a film that the browser cannot play: film personal-os-settings apps --want films --file "
             r"/tmp/switch-check/A film #1\.avi; one that it can: film personal-os-run personal-os-browser; a letter: office "
             r"personal-os-settings apps --want office --file /tmp/switch-check/letter\.docx$",
             "with the switches off, a film or a letter is not sent to its switch, or a film that the browser can play is not played there"),
            ("Settings opened at the switch for that film:", r"1$", "Settings did not open at the switch when a film needed it"),
            ("turning films and music on:", r"status 0 after [0-9]+ seconds; the player: /usr/bin/vlc; it says: VLC (media player|version) [0-9]",
             "the switch for films and music could not be turned on, or the player is not there afterwards"),
            ("with films and music on:", r"the switch: films\|on\|light\|Films and music \(VLC\); the film: film personal-os-run vlc "
             r"--started-from-file /tmp/switch-check/A film #1\.avi; the one that the browser can play: film personal-os-run vlc "
             r"--started-from-file /tmp/switch-check/clip\.mp4; a letter: office personal-os-settings apps --want office$",
             "with films and music on, a film does not go to the player (or a letter no longer goes to its own switch)"),
            ("the player plays a sound file to the end:", r"status 0$", "the player does not play a sound file to the end"),
            ("turning films and music off, with its programs:", r"status 0; the player: gone; the switch: films\|off\|light\|Films and "
             r"music \(VLC\); the film again: film personal-os-settings apps --want films$",
             "the switch for films and music could not be turned off with its programs, or a film is not sent to the switch again")):
        line = line_of(start)
        if not re.match(re.escape(start) + " " + wanted, line):
            problems.append("%s (%s)" % (problem, line or "no line"))
    # 0.4.3: the drive is marked as set up to the end, the fonts are put on, a drive that lacks the marks is finished, a package
    # (.msi) is installed through the launcher, and a drive that is made new works
    marks = line_of("the drive's marks:")
    if "; ours there; fonts done there;" not in marks:
        problems.append("the .exe drive was not marked as set up to the end, or the fonts were not put on it (%s)" % (marks or "no line"))
    if not re.match(r"the fonts replaced: [1-9]", line_of("the fonts replaced:")):
        problems.append("the fonts that this system does not have were not put on Liberation Sans in the .exe drive (%s)"
                        % (line_of("the fonts replaced:") or "no line"))
    finishing = line_of("finishing a drive that has no marks:")
    m = re.match(r"finishing a drive that has no marks: exit status (\d+) after (\d+) seconds; marks: engine (\w+), ours (\w+); says: (\d+) note", finishing)
    if not m or m.group(1) != "0" or m.group(4) != "there" or m.group(5) == "0" or int(m.group(2)) > 400:
        problems.append("a .exe drive without the marks of a finished set-up was not finished by the launcher (%s)" % (finishing or "no line"))
    if not re.search(r"Microsoft Windows \d+\.\d+", line_of("a program in the finished drive:")):
        problems.append("a program did not run in the .exe drive after its set-up was finished")
    if not line_of("7-Zip package: could not be downloaded"):
        package = line_of("the package installed without questions:")
        m = re.match(r"the package installed without questions: exit status (\d+) after (\d+) seconds; the program: (\w+);", package)
        if not m or m.group(1) != "0" or m.group(3) != "installed" or int(m.group(2)) > 500:
            problems.append("an installer package (.msi) was not installed without questions through the launcher (%s; %s)"
                            % (package or "no line", line_of("7-Zip package:") or "no word about the package"))
        # 0.4.3: taken away through the launcher by its key (the installer service, without questions), taken away the quick way
        # ("Remove"), and installed again after that (the record of the installer service has to be gone with it)
        again = line_of("the package installed again:")
        if not re.fullmatch(r"the package installed again: its key: \{[0-9A-Fa-f-]+\}; the program: installed; kind: msi", again):
            problems.append("an installer package (.msi) was not installed again for taking it away, or the launcher did not know it as a package (%s)"
                            % (again or "no line"))
        through = line_of("the package taken away through the launcher:")
        m = re.match(r"the package taken away through the launcher: exit status (\d+) after (\d+) seconds; its folder: (.+?); in the list: (\d+) time\(s\);", through)
        if not m or m.group(1) != "0" or m.group(3) != "gone" or m.group(4) != "0" or int(m.group(2)) > 450:
            problems.append("an installer package (.msi) was not taken away by the launcher by its key in the list (%s)" % (through or "no line"))
        quick = line_of("the package taken away the quick way:")
        m = re.match(r"the package taken away the quick way: exit status (\d+) after (\d+) seconds; its folder: (.+?); in the list: (\d+) time\(s\); "
                     r"the installer's record: (\d+) line\(s\);", quick)
        if not m or m.group(1) != "0" or m.group(3) != "gone" or m.group(4) != "0" or m.group(5) != "0" or int(m.group(2)) > 200:
            problems.append("an installer package (.msi) was not taken away completely the quick way (%s)" % (quick or "no line"))
        more = line_of("the package installed once more after the quick way:")
        if not re.fullmatch(r"the package installed once more after the quick way: its key: \{[0-9A-Fa-f-]+\}; the program: installed", more):
            problems.append("an installer package (.msi) was not installed again after the quick way took it away (%s)" % (more or "no line"))
    reset = line_of("the drive made new:")
    m = re.match(r"the drive made new: exit status (\d+) after (\d+) seconds; the old file: (.+?); the new drive: (\w+); "
                 r"marks: ours (\w+), fonts (\w+); says: ", reset)
    if not m or m.group(1) != "0" or m.group(3) != "gone" or m.group(4) != "there" or m.group(5) != "there" or m.group(6) != "there" \
            or int(m.group(2)) > 800:
        problems.append("the .exe drive was not made new when that was asked for (%s)" % (reset or "no line"))
    if not re.search(r"Microsoft Windows \d+\.\d+", line_of("a program in the new drive:")):
        problems.append("a program did not run in the .exe drive after it was made new")
    if not re.match(r"Notepad running: [1-9]", line_of("Notepad running:")):
        problems.append("a .exe program with a window (Notepad) did not start")
    hook = line_of("the hook for programs started directly:")
    if "enabled interpreter /usr/local/bin/open-app" not in hook:
        problems.append("the system does not hand a started-directly Windows program to open-app (%s)"
                        % (hook or "no line"))
    if not re.match(r"a program with the execute mark, started directly: running: [1-9]",
                    line_of("a program with the execute mark, started directly: running:")):
        problems.append("a Windows program with its execute mark set did not start when it was started directly (%s)"
                        % (line_of("the direct start says:") or "no word from open-app"))
    # a program that stays on in the background keeps the drive: the next program says what runs, and --replace goes on
    left = line_of("a program left something running in the background:")
    if not re.match(r"a program left something running in the background: notepad\.exe running: [1-9]", left):
        problems.append("the test could not leave a program running in the background of the .exe drive (%s)" % (left or "no line"))
    else:
        if line_of("the drive says:") != "the drive says: busy|program notepad.exe|":
            problems.append("the program that looks into the .exe drive did not name the program that stays (%s)"
                            % (line_of("the drive says:") or "no line"))
        # 0.3.6: the next programs are started next to it, not refused: a program of the drive, a batch file with its number
        # and its mark, a program from outside (copied into the drive) started together with one of the drive
        joined = line_of("the next program, started next to the one that stays:")
        m = re.match(r"the next program, started next to the one that stays: exit status (\d+) after (\d+) seconds; says: (.*)$", joined)
        if not m or m.group(1) != "0" or int(m.group(2)) > 90 or "Running now" in m.group(3) or "ended after" in m.group(3) \
                or "still running" in m.group(3):
            problems.append("a program opened while another one stays in the drive was not started next to it (%s)"
                            % (joined or "no line"))
        batch = line_of("a batch file of the drive, next to it:")
        m = re.match(r"a batch file of the drive, next to it: exit status (\d+) after (\d+) seconds; the mark it left: (.*?); says: (.*)$", batch)
        if not m or m.group(1) != "4" or m.group(3) != "joined" or int(m.group(2)) > 90 or "Running now" in m.group(4):
            problems.append("a batch file started next to the program that stays did not run in the same sandbox, or its number was lost (%s)"
                            % (batch or "no line"))
        both = line_of("a program from outside the drive and one of the drive, started together next to it:")
        m = re.match(r"a program from outside the drive and one of the drive, started together next to it: exit status (\d+) and (\d+) "
                     r"after (\d+) seconds; says: (.*)$", both)
        if not m or m.group(1) != "0" or m.group(2) != "0" or int(m.group(3)) > 120 or "Running now" in m.group(4):
            problems.append("a program from outside the drive and one of the drive, started together next to the one that stays, "
                            "were not both run (%s)" % (both or "no line"))
        copy = line_of("the copy of the outside program in the drive:")
        if not re.match(r"the copy of the outside program in the drive: [1-9]\d* folder\(s\); [1-9]\d* file\(s\) with its name; "
                        r"the original is still there: yes$", copy):
            problems.append("the program from outside was not copied into the drive under its own name, or the original was touched (%s)"
                            % (copy or "no line"))
        again = line_of("still running after that:")
        if not re.match(r"still running after that: notepad\.exe running: [1-9]\d*; the drive: busy\|program notepad\.exe\|", again):
            problems.append("the program that stays was stopped, or no longer named, by the programs started next to it (%s)"
                            % (again or "no line"))
        refused = line_of("the next program while the drive is taken:")
        if not refused.startswith("the next program while the drive is taken: exit status 5") or "Running now: notepad.exe." not in refused \
                or "--replace" not in refused or "ended after" in refused:
            problems.append("a program opened while another one stays in the drive was not refused in words that name it (%s)"
                            % (refused or "no line"))
        replaced = line_of("the same with --replace:")
        if not replaced.startswith("the same with --replace: exit status 0"):
            problems.append("--replace did not stop the program that stays and open the next one (%s)" % (replaced or "no line"))
        if line_of("after that:") != "after that: notepad.exe running: 0; the drive: free|":
            problems.append("after --replace the program that stays was still running, or the drive still taken (%s)"
                            % (line_of("after that:") or "no line"))
    # 0.3.8: programs that are opened in the same moment are all started (the drive is free: the first one starts the sandbox and the
    # others start next to it); before, one ran and the others were refused at once
    many = line_of("six programs opened in the same moment:")
    m = re.match(r"six programs opened in the same moment: running: (\d+) after (\d+) seconds; the drive: (\w*); says: (.*)$", many)
    if not m or m.group(1) != "6" or int(m.group(2)) > 160 or m.group(3) != "busy" or "ended after" in m.group(4) \
            or "Running now" in m.group(4) or "still running" in m.group(4):
        problems.append("six PC programs that were opened in the same moment were not all started, or one was refused (%s)"
                        % (many or "no line"))
    # the check of PC programs: on a system where they work it finds nothing wrong, tries one program and then four together
    checked = line_of("the check of PC programs:")
    m = re.match(r"the check of PC programs: exit status (\d+) after (\d+) seconds; (\d+) good, (\d+) to look at, (\d+) problems, "
                 r"(\d+) not tried; (.*)$", checked)
    if not m or m.group(1) != "0" or int(m.group(3)) < 8 or m.group(5) != "0" or int(m.group(2)) > 600 \
            or not m.group(7).startswith("result|good|"):
        problems.append("the check of PC programs did not finish, or found something wrong on a system where PC programs work (%s; %s)"
                        % (checked or "no line", line_of("the check says:") or line_of("the check says, on its error line:") or "nothing said"))
    if not re.match(r"the check, one program: ok A test program ran; several: ok 4 test programs ran at the same moment$",
                    line_of("the check, one program:")):
        problems.append("the check of PC programs did not run one test program and then four together (%s)"
                        % (line_of("the check, one program:") or "no line"))
    if line_of("the check left in the drive:") != "the check left in the drive: 0 file(s); the drive: free":
        problems.append("the check of PC programs left files in the .exe drive, or left a program running (%s)"
                        % (line_of("the check left in the drive:") or "no line"))
    # taking a program away again: a program that was registered the way an installer does it is listed, its own command runs
    # in the sandbox, and it is gone from the list afterwards
    listed = line_of("the programs that can be uninstalled:")
    if "PersonalOSBootTest|Boot Test Program|1.2.3|Test Maker|5120;" not in listed:
        problems.append("a program that was registered the way an installer does it is not in the list of programs that can be "
                        "uninstalled (%s)" % (listed or "no line"))
    taken = line_of("uninstalling it:")
    m = re.match(r"uninstalling it: exit status (\d+) after (\d+) seconds; its mark: (.*?); says: (.*)$", taken)
    if not m or m.group(1) != "0" or m.group(3) != "gone" or int(m.group(2)) > 180 or "ended" in m.group(4):
        problems.append("a PC program was not taken away with its own uninstall command (%s)" % (taken or "no line"))
    afterwards = line_of("the programs that can be uninstalled afterwards:")
    if not afterwards or "PersonalOSBootTest" in afterwards:
        problems.append("the program that was taken away is still in the list of programs that can be uninstalled (%s)"
                        % (afterwards or "no line"))
    again = line_of("uninstalling it a second time:")
    if not again.startswith("uninstalling it a second time: exit status 2;") or "no PC program with the name" not in again:
        problems.append("a program that is not in the list was not turned away in words (%s)" % (again or "no line"))
    if "could not be downloaded" not in line_of("7-Zip installer:"):
        # it was there, so it has to work: installer window, quiet install, the program itself
        if not re.match(r"7-Zip installer window running: [1-9]", line_of("7-Zip installer window running:")):
            problems.append("the 7-Zip installer (a program from outside) did not open")
        if "7-Zip says: 7-Zip" not in report:
            problems.append("7-Zip, installed by its own installer, did not run")
        if not re.match(r"7-Zip window program running: [1-9]", line_of("7-Zip window program running:")):
            problems.append("7-Zip's window program did not start")
        # the Start menu of the PC programs: what the installer left in the drive is in the Start menu, and starts from there
        menu_line = line_of("Start menu entries:")
        if not re.match(r"Start menu entries: [1-9]", menu_line) or "7-Zip File Manager|" not in menu_line:
            problems.append("the Start menu has no entry for 7-Zip, a program that was installed by its own installer (%s)"
                            % (menu_line or "no line"))
        elif re.search(r"(?i)uninstall|\bhelp\b|read ?me|licen[cs]e", menu_line):
            problems.append("the Start menu holds entries that are no programs (uninstall, help, notes): " + menu_line[:100])
        # what a shortcut says: with nothing added it is the program itself (the launcher opens the program, which then lasts as
        # long as it runs and says how it ended), with words added it is not (the words would be lost)
        launch_line = line_of("7-Zip shortcut starts the program itself:")
        if not re.search(r"starts the program itself: (Program Files/7-Zip/7zFM\.exe|nothing)$", launch_line):
            problems.append("the answer for the shortcut that 7-Zip's installer made is neither a program nor the word nothing (%s)"
                            % (launch_line or "no line"))
        wine_line = line_of("shortcuts that Wine wrote:")
        if "not made" in wine_line:
            print("the Windows shortcuts: the test could not make shortcuts with Wine's script host, so how they are read was "
                  "not tried", flush=True)
        elif not re.match(r"shortcuts that Wine wrote: with nothing added starts: Program Files/7-Zip/7zFM\.exe; "
                          r"with words added starts: nothing$", wine_line):
            problems.append("a shortcut that Wine wrote was not read right: with nothing added it has to start the program, with "
                            "words added it has to start nothing itself (%s)" % (wine_line or "no line"))
        if not re.match(r"7-Zip started from its Start menu entry: running: [1-9]",
                        line_of("7-Zip started from its Start menu entry:")):
            problems.append("7-Zip did not start from its entry in the Start menu (%s)"
                            % (line_of("the Start menu entry says:") or line_of("7-Zip started from") or "no word"))
    if "not tried" in line_of("the .NET test program:"):
        print("the Windows extras: the .NET test program was not built on the test computer, so .NET "
              "and sound were not tried", flush=True)
    else:
        # the layer fetched the .NET runtime from its makers; the test program then used it,
        # and sound, for real
        if "wine-mono-9.4.0-x86.msi" not in line_of("extras on the disk:"):
            problems.append("the .NET runtime was not put on the disk when PC programs were turned on (%s)"
                            % (line_of("the layer said:") or line_of("extras on the disk:")))
        # the first .NET program, opened like a double-click: the launcher puts the .NET runtime
        # into the person's .exe drive, and the program runs
        if "setting up .NET in your .exe drive" not in line_of("the launcher said:"):
            problems.append("opening the first .NET program did not put the .NET runtime into the .exe drive (%s)"
                            % (line_of("the launcher said:") or "no line"))
        if "mono-2.0" not in line_of("the first .NET program took"):
            problems.append("the .NET runtime is not in the .exe drive after the first .NET program")
        if not re.search(r"^the \.NET program says: PROBE-NET ok version=\S+ bits=\d+ sum=338350 file=ok",
                         report, re.M):
            problems.append("a .NET program did not run in the .exe drive")
        if not re.match(r"a second \.NET program, runs: 1$", line_of("a second .NET program, runs:")) or \
                "setting up .NET" in line_of("a second .NET program took"):
            problems.append("a second .NET program did not run at once, or the .NET runtime was put in a second time")
        if not re.search(r"sound cards in the kernel: [1-9]", report):
            problems.append("the virtual PC's sound card was not seen by the system")
        if not re.search(r"a .exe program plays a tone: PROBE-SOUND devices=[1-9]\d* open=0 prepare=0 write=0 played=yes",
                         report):
            problems.append("a .exe program could not play a sound")
        window = line_of("a .NET program with a window says:")
        if "PROBE-WINDOW shown" not in window or "PROBE-WINDOW closed" not in window:
            problems.append("a .NET program could not show a window and close it")
        elif not re.search(r"in the desktop's list of windows: [1-9]\d* of \d+ looks", line_of("a .NET program with a window, in the desktop's list")):
            tries = re.search(r"^a \.NET program with a window, tries: (\d+);", report, re.M)
            problems.append("the window of a .NET program was never in the desktop's list of windows"
                            + (", in any of the %s tries" % tries.group(1) if tries and tries.group(1) != "1" else ""))
    off = line_of("switched off:")
    if "exit status 0; exe|off|" not in off or "switched off" not in off.split("open-app then says:", 1)[-1]:
        problems.append("switching PC programs off did not stop them from being used")
    if "exit status 0; exe|on|" not in line_of("switched on again:"):
        problems.append("PC programs could not be switched on again")
    if "exe|off|" not in line_of("before the click:") or \
            "exe|on|" not in line_of("after a click on the switch, the question and the password:"):
        problems.append("the switch in Settings, clicked, with its question and the password window, "
                        "did not turn PC programs on")
    wifi = line_of("Wi-Fi after connecting through Settings:")
    if "this part was not tried" in report:
        pass                            # no made-up radios on this computer: said in the report, not a fault
    elif ":wifi:connected:Dawn Test" not in wifi:
        problems.append("connecting to a Wi-Fi network in Settings (name, password) did not work")
    elif line_of("password files left behind:").split(":")[-1].strip() != "0":
        problems.append("the Wi-Fi password was left behind in a file")
    # the look is changed, taken in another form and given back in this part of the checks (on the installed system)
    return problems + judge_look(report) + judge_clock(report) + judge_network(report)


def apps_test(machine, slow):
    """The kinds of apps, on the installed system: Settings, turning Windows
    apps on for real, .exe programs in the sandbox. -> problems"""
    report, finished = follow(machine, "PERSONAL-OS-APPS-BEGIN", "PERSONAL-OS-APPS-END", 2700 * slow, slow)
    print("--- the kinds of apps (report from inside the installed system)")
    print(report, flush=True)
    return judge_apps(report, finished)


def judge_android(report, finished):
    """-> the list of things in the report about phone apps that are not as expected"""
    problems = []
    if not finished:
        problems.append("the part about phone apps did not finish")
    lines = report.splitlines()

    def line_of(start):
        return next((line for line in lines if line.startswith(start)), "")

    if "apk|off|heavy|" not in line_of("kinds of apps:"):
        problems.append("phone apps were not listed as off before they were turned on")
    if "the switch in Settings started the set-up: 1" not in report:
        problems.append("the switch in Settings, clicked, with its warning about memory and the password window, "
                        "did not start turning phone apps on")
    if "apk|on|heavy|Phone apps (.apk)" not in line_of("kinds of apps now:"):
        if "could not be fetched" in report or "could not download" in report or "could not read" in report or \
                "Failed to" in report:
            # the servers of another project did not answer: said, and not held against the image
            print("phone apps: a download did not work this time, so the rest of this part was not tried", flush=True)
            return problems
        problems.append("turning phone apps on did not work")
        return problems
    if not re.search(r"summary: \d+ passed, 0 failed", line_of("its own check:")):
        problems.append("the Android set-up's own check found something wrong")
    if "waydroid 1 line" not in line_of("where apt would take things from:") and \
            not re.search(r"waydroid [1-9]\d* line", line_of("where apt would take things from:")):
        problems.append("apt does not see Waydroid in its makers' source")
    app = line_of("an app from outside, F-Droid:")
    if "not tried" not in app:
        if not re.match(r"Android's list of apps has it: [1-9]", line_of("Android's list of apps has it:")):
            problems.append("a phone app file, opened like a double-click, was not installed")
        if "Android started for the app: 1" not in report:
            problems.append("opening a phone app file did not start Android")
        if not re.search(r"summary: \d+ passed, 0 failed", line_of("audit with phone apps on:")):
            problems.append("the audit reports a failure while phone apps are on")
    off = line_of("switched off:")
    if "exit status 0; apk|off|" not in off or "switched off" not in off.split("open-app then says:", 1)[-1]:
        problems.append("switching phone apps off did not stop them from being used")
    if "Android running 0" not in line_of("after switching off:"):
        problems.append("Android was still running after its kind of app was switched off")
    return problems


def restart_test(machine, slow):
    """The settings that were chosen stay after a restart. The checks inside set some of them, say what they are and restart the
    PC; the test logs in again and runs the checks once more, which find a mark and only look at what is there.
    -> problems"""
    before, ready = follow(machine, "PERSONAL-OS-RESTART-BEGIN", "PERSONAL-OS-RESTART-READY", 900 * slow, slow)
    print("--- the settings before the restart (report from inside the installed system)")
    print(before, flush=True)
    if not ready:
        return ["the check of the settings after a restart did not get as far as the restart"]
    resets_before = machine.guest_resets()
    began = time.time()
    while machine.guest_resets() <= resets_before:
        if time.time() - began > 300 * slow:
            show("the screen long after the restart was asked for", machine.screen("restart-no-restart"))
            return ["the PC did not restart when the checks asked for it"]
        time.sleep(1)
    print("the PC restarted by itself %d seconds after the checks asked for it" % (time.time() - began), flush=True)
    start = time.time()
    beat = 0
    while True:
        time.sleep(1)
        beat += 1
        if time.time() - start > 600 * slow:
            show("the screen long after the restart", machine.screen("restart-no-login"))
            return ["after the restart the PC did not come back to a login screen"]
        if beat % 4 or time.time() - start < 4:
            continue
        if login_screen(read_twice(*machine.screen(""), folder=machine.out)):
            break
    print("the login screen was back %d seconds after the PC restarted" % (time.time() - start), flush=True)
    time.sleep(3 * slow)
    machine.type(TEST_PASSWORD + "\n")
    shot, seconds = wait_for_desktop(machine, 240 * slow, label="restart-desktop")
    if seconds is None:
        show_text("the screen after logging in again", read_screen(*shot, folder=machine.out))
        print_picture("restart-after-login", *shot, colour=True)
        return ["no desktop after logging in again (after the restart)"]
    print("desktop seen %d seconds after logging in again" % seconds, flush=True)
    _, problem = start_checks(machine, slow, password=TEST_PASSWORD)
    if problem:
        return [problem]
    after, finished = follow(machine, "PERSONAL-OS-AFTER-BEGIN", "PERSONAL-OS-AFTER-END", 600 * slow, slow)
    print("--- the same settings after the restart (report from inside the installed system)")
    print(after, flush=True)
    return judge_restart(before + "\n" + after, finished)


def mac_facts(machine, slow):
    """An experiment on the installed system, to learn what a .app layer would
    take: Darling's own package files, whether they fit Debian 13, whether a
    Mac command runs. Printed, not judged."""
    report, finished = follow(machine, "PERSONAL-OS-MAC-BEGIN", "PERSONAL-OS-MAC-END", 1800 * slow, slow)
    print("--- facts for the .app layer (an experiment on the installed system; nothing here is judged)")
    print(report, flush=True)
    if not finished:
        print("(the Mac part did not finish in its time)", flush=True)
    return finished


def judge_smooth(report, finished):
    """-> the plain promises about greedy apps and sleeping apps that were not
    kept. The times and sizes in the report are printed, not judged."""
    problems = []
    if not finished:
        problems.append("the part about greedy apps and sleeping apps did not finish")
    lines = report.splitlines()

    def line_of(start):
        return next((line for line in lines if line.startswith(start)), "")

    if "app-personalos-foot-" not in line_of("the terminal this runs in"):
        problems.append("a program started with the desktop's shortcut did not get a compartment of its own")
    if not re.search(r"in the desktop program [1-9]\d* times, in the rail 0, in this terminal 0",
                     line_of("the desktop's library for slow programs:")):
        problems.append("the library that makes the desktop patient is not in the desktop program, or is in others too")
    after = line_of("afterwards: its process is there:")
    if after and "its window is there: 1, connections the desktop ended: 0" not in after:
        problems.append("a program that did not answer lost its connection to the desktop when the pointer moved over its window")
    asleep = line_of("the browser asleep:")
    if asleep:
        if "stopped: 1" not in asleep:
            problems.append("the browser was put to sleep but was not stopped")
        if "stopped: 0" not in line_of("after its window was called back:"):
            problems.append("a sleeping app did not wake when its window was called back")
        if not re.search(r"still there: [1-9]", line_of("the browser awake again:")):
            problems.append("the browser was gone after sleeping and waking")
    else:
        problems.append("sleep and wake were not tried: the browser did not show up as an app of its own")
    if "1 window" not in line_of("a click on the dial at the left of a window's title opened Apps and memory:"):
        problems.append("a click on the dial of a window's title did not open Apps and memory")
    for what in ("greedy for memory, as an app", "greedy for memory, limits taken away"):
        if "%s: desktop still the same: yes" % what not in report:
            problems.append("the desktop did not come through a program that takes all the memory (%s)" % what)
    # "all of the memory in parts: exit status 0; 8 parts, 100 percent, 4096 MB; whole: 4096 100": the parts add up
    # to the whole and to 100 %, and the whole is what the computer has (a little more than the memory that programs can count)
    memory = re.search(r"^all of the memory in parts: exit status (\d+); (\d+) parts, (\d+) percent, (\d+) MB; whole: (\d+) (\d+)$",
                       report, re.M)
    counted = re.search(r"^this computer counts (\d+) MB for programs; the parts say the whole is (\d+) MB$", report, re.M)
    if not memory or not counted:
        problems.append("Apps and memory did not tell all of the memory in parts")
    else:
        status, parts, percent, megabytes, whole_mb, whole_percent = (int(number) for number in memory.groups())
        programs_mb, whole_again = (int(number) for number in counted.groups())
        if status != 0 or parts < 7 or percent != 100 or whole_percent != 100 or megabytes != whole_mb:
            problems.append("the parts of the memory in Apps and memory do not add up: " + memory.group(0)[:150])
        if whole_again != whole_mb or not programs_mb - 1 <= whole_mb <= programs_mb + programs_mb // 4 + 1:
            problems.append("the whole of the memory in Apps and memory is not what this computer has: " + counted.group(0)[:150])
    return problems


def judge_vmpc(report, finished):
    """-> the plain promises about the virtual PC layer that were not kept. Times, sizes and
    the words on the screens are printed, not judged."""
    problems = []
    if not finished:
        problems.append("the part about the virtual PC did not finish")
    lines = report.splitlines()

    def line_of(start):
        return next((line for line in lines if line.startswith(start)), "")

    if "exit status 5" not in line_of("turned on at 4 GB:") or line_of("QEMU there after that:") != "QEMU there after that: no":
        problems.append("the virtual PC layer was not refused on a computer with 4 GB of memory")
    if "exit status 0" not in line_of("turned on, told that the computer has 8 GB:"):
        problems.append("the virtual PC layer could not be turned on")
    if not line_of("the layer now:").startswith("the layer now: vpc|on|"):
        problems.append("the virtual PC layer is not on after it was turned on")
    versions = line_of("QEMU:")
    if "QEMU emulator version" not in versions or "TPM emulator version" not in versions:
        problems.append("QEMU or the program for the TPM is missing after the layer was turned on")
    firmware = line_of("firmware files:")
    for needed in ("OVMF_CODE_4M.secboot.fd", "OVMF_VARS_4M.ms.fd", "OVMF_CODE_4M.fd", "OVMF_VARS_4M.fd"):
        if needed not in firmware:
            problems.append("the firmware file %s is missing after the layer was turned on" % needed)
    if "tpm-crb" not in line_of("TPM cards QEMU has:"):
        problems.append("this QEMU has no TPM card of the kind that Windows 11 asks for (tpm-crb)")
    hardware = line_of("this computer:")
    if "No such file" not in hardware and "this user may use it: no" in hardware:
        problems.append("the person using the desktop may not use /dev/kvm, so a virtual PC would be very slow")
    if "exit status 0" not in line_of("tools for a test disc:") or "exit status 0" not in line_of("the test disc:"):
        problems.append("the test disc could not be made, so the virtual PCs were not tried with one")
    for name in ("sectest", "plaintest"):
        def mine(start, name=name):
            return line_of("[%s] %s" % (name, start))

        if "exit status 0" not in mine("making it:"):
            problems.append("a virtual PC could not be made (%s)" % name)
            continue
        if not mine("it started:").startswith("[%s] it started: yes" % name):
            problems.append("the virtual PC %s did not start" % name)
            continue
        if '"status": "running"' not in mine("its status:"):
            problems.append("the virtual PC %s was not running" % name)
        compartment = mine("its compartment:")
        if "app-personalos-personal_os_sandbox-" not in compartment:
            problems.append("the virtual PC %s did not get an app compartment of its own (named after its cage)" % name)
        high = re.search(r"memory\.high \(MB\) (\d+)", compartment)
        if not high or not 1700 <= int(high.group(1)) <= 1900:
            problems.append("the compartment of the virtual PC %s does not have room for its memory and a little more" % name)
        if "%s (virtual PC)" % name not in mine("named in Apps and memory:"):
            problems.append("the virtual PC %s is not named in Apps and memory" % name)
        if "tpm-crb" not in mine("its TPM:"):
            problems.append("the virtual PC %s has no TPM" % name)
        if not mine("TPM programs running:").endswith(": 1"):
            problems.append("the virtual PC %s does not have exactly one TPM program running" % name)
        if "listening TCP doors 0" not in mine("doors to the network:"):
            problems.append("the virtual PC %s listens on a port of this computer" % name)
        cage = mine("its safety cage:")
        if not cage.startswith("[%s] its safety cage: powers " % name):
            problems.append("the safety cage of the virtual PC %s could not be looked at" % name)
        else:
            if "powers 0000000000000000;" not in cage:
                problems.append("QEMU of the virtual PC %s has powers of an administrator in its cage" % name)
            own = re.search(r"own namespaces:([a-z ]*);", cage)
            for space in ("mnt", "pid", "ipc", "uts", "user"):
                if not own or space not in own.group(1).split():
                    problems.append("QEMU of the virtual PC %s shares the %s namespace of this computer, so its cage is not shut" % (name, space))
            shared = re.search(r"shared namespaces:([a-z ]*);", cage)
            if not shared or "net" not in shared.group(1).split():
                problems.append("QEMU of the virtual PC %s has a network of its own, so its network card leads nowhere" % name)
            for what, text in (("settings", "settings visible: no;"), ("TPM folder", "tpm folder visible: no;"),
                               ("graphics card", "graphics card: no;")):
                if text not in cage:
                    problems.append("QEMU of the virtual PC %s can see its %s from inside the cage" % (name, what))
            home = re.search(r"files in its home: (.*?); session folder:", cage)
            allowed = ("./.local/share/personal-os/vm/%s/disk.qcow2" % name, "./.local/share/personal-os/vm/%s/OVMF_VARS.fd" % name,
                       "./.Xauthority")
            for seen in (home.group(1).split() if home else ["(the list could not be read)"]):
                if seen not in allowed:
                    problems.append("QEMU of the virtual PC %s sees %s in its home folder" % (name, seen))
            session = re.search(r"session folder: (.*?); virtual PC folders there: (.*?); settings visible", cage)
            if not session or "personal-os-vm" not in session.group(1).split():
                problems.append("the cage of the virtual PC %s does not show the folder of its sockets" % name)
            for secret in ("bus", "gnupg", "systemd", "dconf", ".private"):
                if session and secret in session.group(1).split() + session.group(2).split():
                    problems.append("QEMU of the virtual PC %s sees %s of the desktop session" % (name, secret))
            if not session or session.group(2).split() != [name]:
                problems.append("QEMU of the virtual PC %s sees more of the folder of the virtual PCs than its own" % name)
            canaries = re.search(r"canaries of the real home it sees: (\d+)", cage)
            if not canaries or canaries.group(1) != "0":
                problems.append("QEMU of the virtual PC %s sees files of the real home folder from its cage" % name)
            programs = re.search(r"other programs in it: (\d+)", cage)
            if not programs or int(programs.group(1)) > 6:
                problems.append("QEMU of the virtual PC %s sees many programs of this computer from its cage" % name)
        if "%s.cage.json" % name not in mine("its cage's notes, outside:") or "%s.swtpm.pid" % name not in mine("its cage's notes, outside:"):
            problems.append("the notes of the virtual PC %s about its cage and its TPM were not kept outside the folder the cage shows" % name)
        if "exit status 0" not in mine("stopping it by force:"):
            problems.append("the virtual PC %s could not be stopped by force" % name)
        if "QEMU left 0, TPM programs left 0, files in its runtime folder: 0, its notes left: 0, its start program left: 0" not in mine("afterwards:"):
            problems.append("something of the virtual PC %s was left after it was stopped" % name)
        if "%s|stopped|" % name not in mine("the list of virtual PCs after that:"):
            problems.append("the virtual PC %s was not listed as stopped after it was stopped" % name)
    if "[plaintest] it started: yes" in report and "Settings, page Virtual PCs: window open: 1;" not in report:
        problems.append("the Settings page for virtual PCs did not open while a virtual PC ran")
    if "[basetest] it started: yes" in report:
        problems.append("a virtual PC started without the safety cage but not in it, so the cage is the reason (see what the start said)")
    double = line_of("a disc image opened like a double-click, on this computer:")
    if "not tried" in double:
        pass
    elif "exit status 5" not in double or "too little for a virtual PC" not in double:
        problems.append("a disc image opened like a double-click on a computer with 4 GB did not say that the virtual PC is too big for it (%s)"
                        % (double[:160] or "no line"))
    elif "the virtual PC made by it: none" not in double:
        problems.append("a disc image opened like a double-click on a computer with 4 GB made a virtual PC that does not fit")
    deleted = line_of("deleting the first:")
    if "exit status 0" not in deleted or "its folder is gone" not in deleted or "its menu entry is gone" not in deleted:
        problems.append("deleting a virtual PC left something of it")
    if line_of("files left of them:") != "files left of them: 0":
        problems.append("files of the virtual PCs were left after they were deleted")
    removed = line_of("taking the layer away:")
    if "exit status 0" not in removed or "QEMU there afterwards: no" not in removed:
        problems.append("the virtual PC layer could not be taken away")
    if "exit status 3" not in line_of("a virtual PC cannot be made without the layer:"):
        problems.append("a virtual PC could be made, or failed in another way, without the layer")
    return problems


def vmpc_test(machine, slow):
    """the other system itself in a virtual PC, on the installed system: the layer, and virtual PCs with
    all their parts started for real (with and without Secure Boot) on a small test disc, their
    window, their name in Apps and memory, their end. -> problems"""
    report, finished = follow(machine, "PERSONAL-OS-VMPC-BEGIN", "PERSONAL-OS-VMPC-END", 1800 * slow, slow)
    print("--- the virtual PC (report from inside the installed system)")
    print(report, flush=True)
    if not finished:
        print_picture("vmpc-not-finished", *machine.screen("vmpc"), colour=True)
    return judge_vmpc(report, finished)


def smoothness_test(machine, slow):
    """One greedy app against the rest of the computer, and sleeping apps, on
    the installed system. -> problems"""
    report, finished = follow(machine, "PERSONAL-OS-SMOOTH-BEGIN", "PERSONAL-OS-SMOOTH-END", 1200 * slow, slow)
    print("--- greedy apps and sleeping apps (report from inside the installed system)")
    print(report, flush=True)
    if not finished:
        print_picture("smooth-not-finished", *machine.screen("smooth"), colour=True)
    return judge_smooth(report, finished)


def android_test(machine, slow):
    """phone apps on the installed system: the switch program sets Waydroid
    up for real, an app file from outside is opened like a double-click.
    -> problems"""
    report, finished = follow(machine, "PERSONAL-OS-ANDROID-BEGIN", "PERSONAL-OS-ANDROID-END", 3600 * slow, slow)
    print("--- phone apps (report from inside the installed system)")
    print(report, flush=True)
    return judge_android(report, finished)


def lock_test(machine, slow):
    """The installed system's screen lock, worked with the keyboard like a
    person would: lock with the desktop's shortcut, type a wrong password, then
    the right one. The checks script inside reports when the lock comes and
    goes. -> problems"""
    machine.key("esc")                      # closes the password window of the check before
    text = wait_for_any(machine, ("PERSONAL-OS-LOCK-READY",), 40 * slow)
    if "PERSONAL-OS-LOCK-READY" not in text:
        return ["the screen lock could not be tried (the checks inside did not get that far)"]
    time.sleep(2 * slow)
    machine.key("meta_l-l")                 # the desktop's shortcut for locking
    text = wait_for_any(machine, ("PERSONAL-OS-LOCK-ON", "PERSONAL-OS-LOCK-NEVER"), 100 * slow)
    if "PERSONAL-OS-LOCK-ON" not in text:
        return ["the screen did not lock with the Windows key + L shortcut"]
    time.sleep(3 * slow)
    print_picture("installed-locked", *machine.screen("installed-locked"), colour=True)
    machine.type("not-the-password\n")
    time.sleep(10 * slow)                   # a refused password is followed by a short pause
    if "PERSONAL-OS-LOCK-OPENED" in machine.serial_text():
        return ["the locked screen opened for a wrong password"]
    machine.key("esc")                      # empties the password box
    time.sleep(1)
    machine.type(TEST_PASSWORD + "\n")
    text = wait_for_any(machine, ("PERSONAL-OS-LOCK-OPENED", "PERSONAL-OS-LOCK-STAYED"), 60 * slow)
    if "PERSONAL-OS-LOCK-OPENED" not in text:
        shot = machine.screen("installed-lock-stayed")
        show("the screen that stayed locked", shot)
        print_picture("installed-lock-stayed", *shot)
        return ["the locked screen did not open for the right password"]
    print("screen lock: locks with the shortcut, stays shut for a wrong password, opens for the right one",
          flush=True)
    return []


def tour(machine, slow):
    """Pictures of the desktop as a person meets it, in colour, into the log: the
    empty desktop, the launcher, the file manager. The file manager stays open."""
    time.sleep(4 * slow)
    print_picture("tour-1-desktop", *machine.screen("tour-1-desktop"), colour=True)
    machine.key("meta_l-d")                 # the launcher
    time.sleep(4 * slow)
    print_picture("tour-2-launcher", *machine.screen("tour-2-launcher"), colour=True)
    machine.key("esc")
    time.sleep(2 * slow)
    machine.key("meta_l-e")                 # the file manager
    time.sleep(6 * slow)
    print_picture("tour-3-files", *machine.screen("tour-3-files"), colour=True)


def run(name, iso, out, with_chrome):
    """-> (problems, reached_desktop)"""
    uefi = name == "uefi"
    print("\n=== BOOT TEST %s ===" % name, flush=True)
    # Without KVM everything takes several times longer, so the Chrome part is
    # left out there to stay inside the time the cloud build allows.
    with_chrome = with_chrome and os.access("/dev/kvm", os.R_OK | os.W_OK)
    machine = Machine(name, iso, out, name, guest_script(with_chrome), stick=True)
    try:
        slow = 1 if machine.kvm else 4
        print("hardware help for the virtual PC (KVM): %s" % ("yes" if machine.kvm else "NO, so this is slow"))
        print("Google Chrome add-on tried in this start: %s" % ("yes" if with_chrome else "no"))
        album = Album("start-%s" % name, folder=machine.out)
        shot, seconds = wait_for_desktop(machine, 300 * slow, 90 * slow, album=album)
        print("desktop seen: %s" % ("yes after %d seconds" % seconds if seconds is not None else "NO"), flush=True)
        print("the start-up picture was seen on the way: %s" % ("yes" if album.startup_picture_seen() else "NO"),
              flush=True)
        print("the screens on the way up: %s" % album.summary(), flush=True)
        if seconds is None:
            show("the screen at the end", shot)
            print_picture("no-desktop-" + name, *shot)
            return ["the desktop did not appear"], False
        time.sleep(4 * slow)                    # the background may come a moment after the panel
        wallpaper = wallpaper_shown(*machine.screen("first"))
        if uefi:
            tour(machine, slow)
        _, problem = start_checks(machine, slow)
        print("wallpaper shown: %s" % ("yes" if wallpaper else "NO"), flush=True)
        if problem:
            return [problem], True
        text = wait_for_serial(machine, "PERSONAL-OS-TEST-END", (420 + (900 if with_chrome else 0)) * slow)
        time.sleep(3)
        shot = machine.screen("end")
        show("the screen at the end", shot)
        if uefi:
            print_picture("tour-4-end", *shot, colour=True)
        if "PERSONAL-OS-TEST-BEGIN" not in text:
            return ["the checks inside the system did not start (terminal or keyboard?)"], True
        report = text.split("PERSONAL-OS-TEST-BEGIN", 1)[1].split("PERSONAL-OS-TEST-END", 1)[0].strip()
        print("--- report from inside the running system")
        print(report, flush=True)
        problems = judge(report, uefi, with_chrome, "PERSONAL-OS-TEST-END" in text)
        problems += album.problems()
        if not wallpaper:
            problems.append("the wallpaper is not shown")
        if uefi and "PERSONAL-OS-TEST-END" in text:
            # One more picture for people: the list behind the rail's power
            # button, opened with its shortcut (Ctrl + Alt + Delete), then closed.
            machine.key("ctrl-alt-delete")
            time.sleep(4 * slow)
            print_picture("tour-5-power", *machine.screen("tour-5-power"), colour=True)
            machine.key("esc")
        return problems, True
    finally:
        machine.stop()


# What tells the installer's pages apart, in the order the pages come: for
# each a few phrases that stand on it and on no other. Reading one is enough.
PAGES = (
    ("welcome", ("Welcome to", "ask you some questions")),
    ("locale", ("Region", "system language will be set")),
    ("keyboard", ("Type here to test", "Keyboard model", "Switch Keyboard")),
    ("drives", ("Where should Personal OS", "separate drive", "will be erased when you click")),
    ("users", ("What is your name", "name do you want to use", "name of this computer", "Choose a password")),
    ("summary", ("overview of what will happen", "start the install procedure")),
    ("confirm", ("Install now",)),
    ("done", ("All done", "has been installed on your computer")),
    ("failed", ("Installation Failed",)),
)
# The page about drives (image/config/includes.chroot/etc/calamares/branding/personal-os/drives.qml) has the
# one disk of the test chosen already. Its switch for a drive D has this beside it; once it is on, the
# sentence under it says what drive D gets.
DRIVE_D_SWITCH = "separate drive"
# (Not "gets what is left": the page's first paragraph says "... drive C: gets. What is left can be drive D:" too, and
# the words are read without their punctuation, so that phrase was "found" before the switch was ever pressed.)
# Either sentence is enough: the line under drive D's switch, and the line under the size of drive C, which says "all the
# room" while the switch is off and "at least 16 GB; steps of 5 GB, or drag the bar" once it is on.
DRIVE_D_IS_ON = ("D: gets what is left", "steps of 5 GB")


def drive_d_is_on(words):
    return any(find_text(words, phrase) for phrase in DRIVE_D_IS_ON)

BUTTONS = ("back", "next", "cancel", "install", "done")


def button_spots(words, height):
    """-> {"next": [(x, y), ...], ...}: where the installer's buttons are. A button
    is a word in the lower part of the screen that begins like a button's
    label (the reader drops a last letter or two now and then), and only the
    lowest row of such words counts: the summary page has the word "Install"
    in its text too, a little higher."""
    found = []
    for text, x, y, w, h, _ in words:
        word = plain(text)
        if y < height * 0.6 or len(word) < 3:
            continue
        for label in BUTTONS:
            if word.startswith(label) or (label.startswith(word) and len(word) >= max(3, len(label) - 2)):
                found.append((label, (x + w // 2, y + h // 2)))
    if not found:
        return {}
    row = max(spot[1] for _, spot in found)
    spots = {}
    for label, spot in found:
        if abs(spot[1] - row) <= 15:
            spots.setdefault(label, []).append(spot)
    return spots


WAYS = ("a click", "the keyboard (Alt and its first letter)", "two clicks")

# Parts of the sentence on the installer's slide (image/config/includes.chroot/
# etc/calamares/branding/personal-os/show.qml); any one of them is enough.
SLIDE_WORDS = ("being put on", "takes a few minutes", "need to do anything")


def press(machine, label, spot, shot, tries):
    """Press one of the installer's buttons. Each time the same button has to be
    pressed again another way is used, and the log says which."""
    way = WAYS[tries % len(WAYS)]
    print("installer: pressing \"%s\" at %s with %s" % (label, spot, way), flush=True)
    if way == WAYS[1]:
        machine.key("alt-" + label[0].lower())
    else:
        machine.click(*spot, *shot[:2], twice=way == WAYS[2])


def operate_installer(machine, slow, second_drive=False, label="installer"):
    """Work through the installer's pages the way a person would: read the screen,
    click the buttons, type the account. Nothing is changed in the installer's
    settings, so this is the installation a user gets with the default answers
    on the page about drives (the disk, all of it for drive C); with second_drive the
    switch for a drive D is pressed once. -> (problems, the seconds the copying took or None)"""
    prefix = label                          # the names of the pictures (the loop over the buttons below uses "label" too)
    account = False
    switched = 0
    installing = finished = None
    next_button = None                      # where "Next" was: "Install" and "Done" take its place
    names = [name for name, _ in PAGES]
    last_flags, last_change, looks = None, time.time(), 0
    last_try = tries = 0
    words = []
    while True:
        time.sleep(3)
        now = time.time()
        shot = machine.screen("")
        words = read_twice(*shot, folder=machine.out)
        flags = tuple(any(find_text(words, phrase) for phrase in phrases) for _, phrases in PAGES)
        on = dict(zip(names, flags))
        if flags != last_flags:
            looks += 1
            last_flags, last_change, tries = flags, now, 0
            if looks <= 16:
                machine.screen("%s-%02d" % (prefix, looks))
                show_text("installer, look %d" % looks, words)
                print_picture("%s-%02d" % (prefix, looks), *shot, colour=True)
        buttons = button_spots(words, shot[1])
        if on["failed"]:
            return ["the installer says: Installation Failed (its messages are in the report below)"], None
        if on["done"]:
            finished = finished or now
            if now - finished > 90 * slow:
                print("the Done button could not be clicked; the virtual PC is restarted instead", flush=True)
                machine.command("system_reset")
                return [], (finished - installing if installing else None)
            # "Done" stands where "Cancel" stood, at the right of the bottom row.
            spots = buttons.get("done", []) or ([next_button] if next_button else [])
            if spots:
                press(machine, "Done", max(spots), shot, tries)
                tries += 1
            continue
        if finished:                                        # the window is gone: restarting
            return [], (finished - installing if installing else None)
        if on["confirm"]:
            machine.click(*find_text(words, "Install now")[-1], *shot[:2])
            installing = installing or now
            continue
        if installing and on["summary"] and now - installing > 20:
            installing = None                               # the click on "Install" did not take
        if installing:
            # The page shown while copying: has its slide (a picture and a
            # sentence of ours) been drawn?
            if any(find_text(words, part) for part in SLIDE_WORDS):
                machine.slide_seen = True
            if now - installing > 2400 * slow:
                show_text("the installer after %d minutes" % ((now - installing) / 60), words)
                return ["the installation did not finish in %d minutes" % ((now - installing) / 60)], None
            continue
        if now - last_change > 240 * slow:
            show_text("the installer's page that did not go on", words, most=60)
            print("where its words are (x, y, width, height):")
            for word in words[:140]:
                print("    %-24s %4d %4d %4d %3d" % (word[0][:24], word[1], word[2], word[3], word[4]))
            print_picture(prefix + "-stuck", *shot)
            return ["the installer stayed on one page (its text is above)"], None
        if on["users"] and not account:
            # The name box has the cursor when this page opens. Tab goes on to
            # the login name and the computer's name (both filled in from the
            # name), then to the password and its repeat.
            machine.type(TEST_USER + "\t\t\t" + TEST_PASSWORD + "\t" + TEST_PASSWORD)
            account = True
            time.sleep(2)
            show_text("the account page after typing", read_screen(*machine.screen(prefix + "-account"),
                                                                    folder=machine.out))
            continue
        if on["drives"] and second_drive and not drive_d_is_on(words):
            # The switch for a drive D is not on yet: its words are clicked (the whole row is the switch).
            # The first look at the page may come before the page has drawn everything, so it is tried a few times.
            spots = find_text(words, DRIVE_D_SWITCH)
            if spots and now - last_try > 6 and switched < 5:
                last_try = now
                switched += 1
                print("installer: pressing the switch for a drive D at %s (try %d)" % (spots[0], switched), flush=True)
                machine.click(*spots[0], *shot[:2])
                continue
            if switched >= 5:
                show_text("the page about drives, where the switch for a drive D did not take", words, most=60)
                print_picture(prefix + "-drives", *shot, colour=True)
                return ["the switch for a drive D on the installer's page about drives could not be pressed"], None
            if spots or now - last_change < 60:
                continue
        for label in ("install", "next"):
            if buttons.get(label):
                press(machine, label.capitalize(), buttons[label][-1], shot, tries)
                tries += 1
                if label == "install":
                    installing = now
                else:
                    next_button = buttons[label][-1]
                break
        else:
            # No button that goes on was read. It stands where "Next" stood (on
            # the summary page it is "Install"); if that place is not known
            # either, the keyboard does it: Alt and the button's first letter.
            if now - last_change > 12 and now - last_try > 12:
                last_try = now
                label = "Install" if on["summary"] else "Next"
                if next_button:
                    press(machine, label, next_button, shot, tries)
                else:
                    print("installer: no button was read; pressing Alt and \"%s\"" % label[0], flush=True)
                    machine.key("alt-" + label[0].lower())
                tries += 1
                if on["summary"]:
                    installing = now


def judge_drives(report, layout):
    """-> what is wrong with the drives an installation left, in a report from the installed system. layout "uefi-two":
    GPT, a 512 MB boot partition (/boot/efi), drive C of 16 GB (/) and drive D, the rest (/home); "bios-one": a
    classic table and one drive C with all the room (/). The disk of the test is 24 GB (the first two lines of the
    drives page's defaults)."""
    problems = []
    lines = report.splitlines()

    def line_of(start):
        return next((line for line in lines if line.startswith(start)), "")

    gib, mib = 1024 ** 3, 1024 ** 2
    table = re.match(r"drive layout: table (\S*); mounts (.*)$", line_of("drive layout:"))
    if not table:
        return ["the report does not say how the disk is laid out: " + (line_of("drive layout:") or "drive layout: missing")]
    mounts = {target: (source, kind) for target, source, kind in re.findall(r"(\S+) (/dev/sd[a-z]\d*) (\S+);", table.group(2))}
    sizes = {name: int(size) for name, size in re.findall(r"(\w+)=(\d+);", line_of("drive sizes:"))}
    fstab = line_of("fstab entries:")
    home_on = line_of("the account's home is on:")
    if layout == "uefi-two":
        if table.group(1) != "gpt":
            problems.append("the disk of a PC with UEFI does not have a GPT table: " + table.group(1))
        want = {"/": ("/dev/sda2", "ext4"), "/boot/efi": ("/dev/sda1", "vfat"), "/home": ("/dev/sda3", "ext4")}
        if mounts != want:
            problems.append("the drives are not mounted as asked (boot partition, C, D as /home): %s" % table.group(2))
        if sizes.get("sda1") != 512 * mib:
            problems.append("the boot partition is not 512 MB: %s" % sizes.get("sda1"))
        if sizes.get("sda2") != 16 * gib:
            problems.append("drive C is not the 16 GB the page offered: %s" % sizes.get("sda2"))
        if not 7 * gib <= sizes.get("sda3", 0) <= 8 * gib:
            problems.append("drive D is not the rest of the disk (about 7.5 GB): %s" % sizes.get("sda3"))
        for entry in ("uuid / ext4;", "uuid /home ext4;", "uuid /boot/efi vfat;"):
            if entry not in fstab:
                problems.append("the file system table does not have %s: %s" % (entry, fstab))
        if "/dev/sda3" not in home_on or "a file can be written there: ok" not in home_on:
            problems.append("the account's home is not on drive D, or cannot be written to: " + home_on)
    else:
        if table.group(1) != "dos":
            problems.append("the disk of an older PC does not have a classic table: " + table.group(1))
        if mounts != {"/": ("/dev/sda1", "ext4")}:
            problems.append("the one drive is not mounted as it should be: %s" % table.group(2))
        if sizes.get("sda1", 0) < 23 * gib:
            problems.append("drive C does not have all the room: %s" % sizes.get("sda1"))
        if "sda2" in sizes:
            problems.append("there is a second partition that was not asked for")
        if "uuid / ext4;" not in fstab or "/home" in fstab or "/boot/efi" in fstab:
            problems.append("the file system table is not what one drive needs: " + fstab)
        if "a file can be written there: ok" not in home_on:
            problems.append("the account's home cannot be written to: " + home_on)
    return problems


def judge_installed(report, finished, layout="uefi-two"):
    """-> the list of things in the installed system's report that are not as expected. layout: "uefi-two" is what
    the installation of a PC with UEFI leaves when drive C and a drive D were asked for (boot partition, C, D as
    /home), "bios-one" what an older PC gets with drive C only"""
    problems = []
    if not finished:
        problems.append("the checks inside the installed system did not finish")
    uefi = layout.startswith("uefi")
    for wanted in ("live words on the command line: 0", "secure boot: on" if uefi else "firmware: bios",
                   "uid=1000(%s)" % TEST_USER,
                   "administrator account: root L", "first-start hardening: success",
                   "running labwc: 1", "running waybar: 1", "running swayidle: 1",
                   "running the password prompt program: 1", "password window open (a request is waiting): 1",
                   "desktop belongs to: %s tty1" % TEST_USER, "apt-get update: exit status 0",
                   "sandbox: inside-ok", "installer in the menus: 0",
                   "firewall=active", "apparmor=active", "updates=enabled", "timers=active active",
                   "login manager: active; its screen still running: 0; text login on the first console: inactive",
                   "start-up files hold: our picture 1, drivers that should stay out 0;",
                   "start-up picture: active; it stays until the next screen draws: 1",
                   "quiet splash loglevel=3 vt.global_cursor_default=0 systemd.show_status=0"):
        if wanted not in report:
            problems.append("not seen: " + wanted)
    lines = report.splitlines()

    def line_of(start):
        return next((line for line in lines if line.startswith(start)), "")

    # What the installation did to the disk: the page about drives chose, the disk step wrote.
    problems += judge_drives(report, layout)
    # The screen locks by itself after 5 minutes without input, and that is
    # right; it is only wrong when it happens before.
    locked = re.match(r"screen locked: (\d+) after (\d+) seconds", line_of("screen locked:"))
    if not locked:
        problems.append("not seen: screen locked")
    elif locked.group(1) != "0" and int(locked.group(2)) < 270:
        problems.append("the screen locked itself after %s seconds, long before its 5 minutes" % locked.group(2))
    # the screen is locked by a program that waits while a song or a video plays (personal-os-idle), and
    # before sleep at once
    if "timeout 300 personal-os-idle lock resume personal-os-idle resume before-sleep swaylock -f" not in line_of("idle watcher:"):
        problems.append("the screen is not locked by the program that waits for a song or a video: "
                        + (" ".join(line_of("idle watcher:").split()) or "idle watcher: not reported"))
    if "no such user" not in line_of("live user:"):
        problems.append("the live session's user is still there")
    if "password is required" not in line_of("sudo without a password:"):
        problems.append("sudo did not ask for a password")
    for line in lines:
        if line.startswith("package ") and line.rstrip().endswith(": installed"):
            problems.append("still installed: " + line.split()[1].rstrip(":"))
        if line.startswith("FAIL"):
            problems.append("audit: " + " ".join(line.split()))
        if line.startswith("failed unit:"):
            problems.append(" ".join(line.split()[:3]))
        if line.startswith(("deb ", "URIs:")) and "https://" not in line:
            problems.append("a package source that is not https: " + line.strip())
    for start, what in (("automatic login left over:", "automatic login"),
                        ("installer left over:", "files of the installer")):
        if line_of(start)[len(start):].strip():
            problems.append("left over from the live session: " + what)
    if re.search(r"\blive\b", line_of("sudo rules:")):
        problems.append("left over from the live session: its sudo rule")
    if "sudo_on_live" in line_of("polkit rules:"):
        problems.append("left over from the live session: its polkit rule")
    if not any(line.startswith("chromium page: ") and "<p>page-ok</p>" in line for line in lines):
        problems.append("Chromium did not show a test page")
    if "sees-" in report:
        problems.append("the app sandbox showed files it should hide")
    if "MISSING:" in line_of("tools kept:") or not line_of("tools kept:"):
        problems.append("tools the installed system needs are gone: " + line_of("tools kept:")[11:].strip(" ."))
    # Packages the system cannot do without must not be left for a clean-up to take.
    doomed = set(line_of("an automatic clean-up would remove:")[35:].strip(" .").split())
    needed = doomed & {"initramfs-tools", "initramfs-tools-core", "e2fsprogs", "busybox", "linux-image-amd64",
                       "grub-efi-amd64", "grub-efi-amd64-signed", "shim-signed", "sudo", "network-manager",
                       "cryptsetup", "cryptsetup-initramfs", "labwc", "systemd-sysv", "udev", "kmod"}
    if needed:
        problems.append("an automatic clean-up would remove needed packages: " + " ".join(sorted(needed)))
    return problems + judge_browser(report) + judge_updates(report, True)


def install(iso, out, firmware="uefi"):
    """Install the image on an empty virtual disk with its own installer, restart from
    that disk, log in and check what is there. firmware "uefi": a PC with Secure Boot,
    drive C and a drive D (the switch on the installer's page about drives is pressed), then
    all the checks of the installed system. "bios": an older PC, drive C only (the page's
    own answer), then the checks of what the installation left (the layout, the start-up, the
    account), without the tour of the programs, which does not depend on the firmware.
    -> problems"""
    uefi = firmware == "uefi"
    name = "install" if uefi else "install-bios"
    tag = "" if uefi else "bios-"            # pictures of the second installation are named apart
    layout = "uefi-two" if uefi else "bios-one"
    print("\n=== INSTALL TEST (%s, empty 24 GB disk, %s) ===" % (
        "UEFI with Secure Boot" if uefi else "BIOS, an older PC", "drives C and D" if uefi else "drive C only"), flush=True)
    if not shutil.which("tesseract"):
        return ["tesseract is not installed, and the test needs it to read the installer's window"]
    disk = os.path.join(out, name + "-disk.img")
    with open(disk, "wb") as fh:
        fh.truncate(24 * 1024 ** 3)
    serve, public, old_version, new_version, said = update_test_source(out)
    print(said, flush=True)
    server, port = None, 0
    if serve:
        server, port = serve_folder(serve)
        if server is None:
            said = "the made-up update source could not be served"
    machine = Machine(name, iso, out, "uefi" if uefi else "bios", install_script(out, (public, port) if server else None, said),
                      target=disk)
    try:
        slow = 1 if machine.kvm else 4
        print("hardware help for the virtual PC (KVM): %s" % ("yes" if machine.kvm else "NO, so this is slow"))
        shot, seconds = wait_for_desktop(machine, 300 * slow, 90 * slow)
        if seconds is None:
            show("the screen at the end", shot)
            print_picture(tag + "no-desktop-install", *shot)
            return ["the desktop of the live session did not appear"]
        _, problem = start_checks(machine, slow)
        if problem:
            return [problem]
        text = wait_for_serial(machine, "PERSONAL-OS-INSTALL-BEGIN", 60 * slow)
        if "PERSONAL-OS-INSTALL-BEGIN" not in text:
            return ["the installer could not be started (terminal or keyboard?)"]
        problems, took = operate_installer(machine, slow, second_drive=uefi, label=tag + "installer")
        text = wait_for_serial(machine, "PERSONAL-OS-INSTALL-END", 5 if not problems else 30)
        print("--- what the live session reported while installing")
        print(text.split("PERSONAL-OS-INSTALL-BEGIN", 1)[1].strip()[-6000:], flush=True)
        if problems:
            shot = machine.screen(tag + "install-failed")
            show("the screen at the end", shot)
            print_picture(tag + "install-failed", *shot)
            return problems
        print("the installer finished%s" % (" (copying and setting up took %d seconds)" % took if took else ""),
              flush=True)
        print("its slide was seen while it copied: %s" % ("yes" if getattr(machine, "slide_seen", False) else "NO"),
              flush=True)

        # The installer restarts the PC by itself. The disk comes first in the
        # boot order, so what starts now is the installed system.
        start = time.time()
        words, how, beat = [], None, 0
        early = []                          # what was not right on the way to the desktop
        album = Album(tag + "installed-start", folder=machine.out)
        while time.time() - start < 300 * slow and not how:
            time.sleep(1)                   # every second: the start-up picture shows only for a few
            shot = machine.screen(tag + "restart")
            album.look(shot)
            beat += 1
            if beat % 4:
                continue
            words = read_twice(*shot, folder=machine.out)
            if login_screen(words):
                how = "screen"
            elif any(word[0].lower().endswith("login:") for word in words):
                # "login:" with its colon: the prompt, not a start-up message about logins
                how = "text"
            elif time.time() - start > 120 * slow and desktop_is_up(*shot):
                return ["after the installation the PC started the live session again, not the installed system"]
        if not how:
            show_text("the screen after the restart", words)
            show("the screen after the restart", shot)
            print_picture(tag + "after-restart", *shot, colour=True)
            return ["the installed system did not reach a login screen or prompt"]
        show_text("the installed system's first screen (%d seconds after the restart)" % (time.time() - start), words)
        print("the start-up picture was seen on the way: %s" % ("yes" if album.startup_picture_seen() else "NO"),
              flush=True)
        print("the screens on the way up: %s" % album.summary(), flush=True)
        early += album.problems()
        if how == "screen":
            print_picture(tag + "installed-login", *shot, colour=True)
            # A wrong password first: the screen must say so and stay.
            machine.type("not-the-password\n")
            time.sleep(9 * slow)
            shot = machine.screen(tag + "login-refused")
            words = read_twice(*shot, folder=machine.out)
            if desktop_is_up(*shot):
                return ["the login screen let a wrong password in"]
            refused = login_screen(words) and bool(find_text(words, "not right"))
            print("a wrong password at the login screen: %s" % ("refused, and it said so" if refused else "NOT clearly refused"),
                  flush=True)
            if not refused:
                show_text("the login screen after a wrong password", words)
                print_picture(tag + "login-after-wrong", *shot, colour=True)
                early.append("the login screen did not say that a wrong password was wrong")
            if uefi:
                # the Restart button, pressed for real; the PC comes back to this screen
                power = login_power_test(machine, slow, tag)
                early += power
                if any("did not come back" in problem for problem in power):
                    return early
            machine.type(TEST_PASSWORD + "\n")
        else:
            early.append("the login screen did not appear: the text login was there instead")
            machine.type(TEST_USER + "\n")
            time.sleep(3 * slow)
            machine.type(TEST_PASSWORD + "\n")
        shot, seconds = wait_for_desktop(machine, 180 * slow, label=tag + "installed-starting")
        if seconds is None:
            show_text("the screen after logging in", read_screen(*shot, folder=machine.out))
            show("the screen after logging in", shot)
            print_picture(tag + "after-login", *shot, colour=True)
            return early + ["no desktop after logging in to the installed system"]
        print("desktop of the installed system seen %d seconds after logging in" % seconds, flush=True)
        desktop, problem = start_checks(machine, slow, password=TEST_PASSWORD)
        wallpaper = wallpaper_shown(*desktop)
        print("wallpaper shown: %s" % ("yes" if wallpaper else "NO"), flush=True)
        if problem:
            return [problem]
        text = wait_for_serial_with_pictures(machine, "PERSONAL-OS-TEST-END", 600 * slow, slow)
        time.sleep(3)
        shot = machine.screen(tag + "installed-end")
        show("the screen at the end", shot)
        print_picture(tag + "installed-end", *shot, colour=True)
        if "PERSONAL-OS-TEST-BEGIN" not in text:
            show_text("the screen at the end", read_screen(*machine.screen(""), folder=machine.out))
            return ["the checks inside the installed system did not start (did sudo accept the password?)"]
        report = text.split("PERSONAL-OS-TEST-BEGIN", 1)[1].split("PERSONAL-OS-TEST-END", 1)[0].strip()
        print("--- report from inside the installed system")
        print(report, flush=True)
        problems = early + judge_installed(report, "PERSONAL-OS-TEST-END" in text, layout)
        if not wallpaper:
            problems.append("the wallpaper is not shown")
        if "PERSONAL-OS-TEST-END" in text and uefi:
            problems += lock_test(machine, slow)
            about_apps = apps_test(machine, slow)
            problems += about_apps
            if not any("did not finish" in problem for problem in about_apps):
                about_android = android_test(machine, slow)
                problems += about_android
                if not any("did not finish" in problem for problem in about_android):
                    about_smooth = smoothness_test(machine, slow)
                    problems += about_smooth
                    if not any("did not finish" in problem for problem in about_smooth):
                        about_pc = vmpc_test(machine, slow)
                        problems += about_pc
                        if not any("did not finish" in problem for problem in about_pc):
                            mac_facts(machine, slow)
                            problems += restart_test(machine, slow)
        return problems
    finally:
        machine.stop()
        if server is not None:
            server.kill()
        try:
            os.remove(disk)
        except OSError:
            pass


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
    # BOOT_TESTS names the parts to run (default: all three).
    wanted = os.environ.get("BOOT_TESTS", "").split() or ["uefi", "bios", "install", "install-bios"]
    failed = 0
    never_up = False
    results = []
    for name, with_chrome in (("uefi", False), ("bios", True)):
        if name not in wanted:
            continue
        try:
            problems, up = run(name, iso, out, with_chrome)
        except Exception as error:            # report and go on with the other start
            problems, up = ["the test itself broke: %r" % (error,)], True
        never_up = never_up or not up
        results.append((name, problems))
    if never_up:
        try:
            look_closer(iso, out)
        except Exception as error:
            print("the closer look itself broke: %r" % (error,))
    for name, firmware in (("install", "uefi"), ("install-bios", "bios")):
        if name not in wanted:
            continue
        if never_up:
            results.append((name, ["not tried: the image did not even reach its desktop"]))
        else:
            try:
                results.append((name, install(iso, out, firmware)))
            except Exception as error:
                results.append((name, ["the test itself broke: %r" % (error,)]))
    print("\n=== RESULTS ===")
    for name, problems in results:
        for problem in problems:
            print("PROBLEM (%s): %s" % (name, problem), flush=True)
        print("RESULT %s: %s" % (name, "ok" if not problems else "%d problem(s)" % len(problems)), flush=True)
        failed += bool(problems)
    for leftover in os.listdir(out):
        if leftover.endswith((".monitor", ".fd", ".img", ".pgm", ".ppm")):
            os.remove(os.path.join(out, leftover))
    if os.environ.get("GITHUB_ACTIONS") == "true":
        # One short note on the build's page (GitHub cuts a note at 4096 characters).
        note = "; ".join("%s: %s" % (name, "ok" if not problems else " / ".join(problems))
                         for name, problems in results)
        print("::%s title=Starting and installing the image::%s"
              % ("error" if failed else "notice", note.replace("%", "%25").replace("\n", " ")[:3500]), flush=True)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
