#!/usr/bin/python3
"""Investigation only (scratch branch): what do Debian 13's own packages say about the text login on the first console?"""
import os
import subprocess

os.environ["DEBIAN_FRONTEND"] = "noninteractive"


def sh(cmd, limit=5000):
    r = subprocess.run(cmd, shell=True, capture_output=True, text=True)
    print("$ " + cmd)
    print((r.stdout or "")[-limit:])
    if r.stderr:
        print("(stderr) " + r.stderr[-800:])
    print("", flush=True)


sh("apt-get -o Acquire::Retries=5 install -y --no-install-recommends login util-linux systemd libpam-modules libpam-runtime live-config live-config-systemd greetd 2>&1 | tail -4")
sh("dpkg -l login util-linux systemd libpam-modules live-config live-config-systemd greetd 2>&1 | grep '^ii' | cut -c1-110")
sh("echo ---- pam login; cat /etc/pam.d/login", 6000)
sh("echo ---- getty@.service; grep -v '^#' /usr/lib/systemd/system/getty@.service | grep -v '^$'", 4000)
sh("echo ---- live-config components; ls /lib/live/config/ 2>&1 | head -90", 4000)
sh("echo ---- tty autologin in live-config; grep -rln 'agetty\\|getty@' /lib/live/config/ 2>&1; grep -rn 'NOTTYAUTOLOGIN\\|nottyautologin' /lib/live /usr/lib/live /usr/share/doc/live-config 2>&1 | head -12", 3000)
sh("echo ---- the systemd component; for f in $(grep -rl 'agetty' /lib/live/config/); do echo \"== $f\"; sed -n '1,200p' $f; done", 7000)
sh("echo ---- who prints uname; grep -rn 'uname' /etc/pam.d /etc/profile /etc/profile.d /etc/bash.bashrc /etc/update-motd.d 2>&1 | head; ls -la /etc/motd /run/motd.dynamic /etc/hushlogins /etc/issue /etc/issue.net 2>&1; echo '-- motd:'; cat /etc/motd 2>&1 | head -12", 3000)
sh("echo ---- who makes motd.dynamic; grep -rn 'motd' /usr/lib/tmpfiles.d /usr/lib/systemd/system /etc/init.d /usr/lib/systemd/system-generators 2>&1 | head -12; dpkg -S /etc/motd 2>&1 | head -3", 3000)
sh("echo ---- agetty; agetty --version; agetty --help | grep -i 'skip-login\\|noissue\\|nonewline\\|nohints\\|noclear\\|autologin\\|login-program\\|nohostname'", 3000)
sh("echo ---- greetd unit; cat /usr/lib/systemd/system/greetd.service; echo '-- config:'; cat /etc/greetd/config.toml | grep -v '^#'", 3000)
sh("echo ---- pam_motd and silence; grep -n 'PAM_SILENT' -r /usr/share/doc/libpam-modules 2>&1 | head -3; ls /usr/share/doc/libpam-modules | head", 1500)
sh("echo ---- login.defs hush; grep -n -i 'hush' /etc/login.defs 2>&1 | head; ls -la /usr/bin/login /sbin/agetty /usr/sbin/agetty 2>&1", 1500)
