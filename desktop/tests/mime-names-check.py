#!/usr/bin/python3
"""Investigation only (scratch branch): where does the live system's console autologin come from?"""
import os
import subprocess

os.environ["DEBIAN_FRONTEND"] = "noninteractive"


def sh(cmd, limit=6000):
    r = subprocess.run(cmd, shell=True, capture_output=True, text=True)
    print("$ " + cmd)
    print((r.stdout or "")[-limit:])
    if r.stderr:
        print("(stderr) " + r.stderr[-600:])
    print("", flush=True)


sh("apt-get -o Acquire::Retries=5 install -y --no-install-recommends login util-linux systemd libpam-modules live-boot live-boot-initramfs-tools live-config live-config-systemd initramfs-tools 2>&1 | tail -3")
sh("echo ---- files of live-config-systemd; dpkg -L live-config-systemd | head -40")
sh("echo ---- files of live-config; dpkg -L live-config | head -60")
sh("echo ---- files of live-boot; dpkg -L live-boot | head -60")
sh("echo ---- who owns the uname script; dpkg -S /etc/update-motd.d/10-uname; ls -la /etc/update-motd.d/; cat /etc/update-motd.d/10-uname")
sh("echo ---- autologin anywhere; grep -rIl -i 'autologin' /lib /usr/lib /etc /usr/share/live /usr/sbin /usr/bin 2>/dev/null | head -30", 4000)
sh("echo ---- where agetty is configured with --autologin; grep -rIn 'agetty' /lib/live /usr/lib/live /usr/lib/systemd/system /usr/lib/systemd/system-generators /usr/share/initramfs-tools /etc 2>/dev/null | head -30", 5000)
sh("echo ---- live-config.service; cat /usr/lib/systemd/system/live-config.service; ls /usr/lib/systemd/system/getty@.service.d /etc/systemd/system/getty@.service.d 2>&1 | head")
sh("echo ---- the user component; sed -n '1,140p' /lib/live/config/0030-user-setup", 7000)
sh("echo ---- the login component; sed -n '1,80p' /lib/live/config/1130-login", 4000)
sh("echo ---- boot parameters that live-config understands; grep -rhoE 'live-config\\.[a-z-]+|no[a-z]*autologin[a-z]*' /lib/live /usr/lib/live /usr/share/doc/live-config* /usr/share/man 2>/dev/null | sort -u | head -80", 4000)
