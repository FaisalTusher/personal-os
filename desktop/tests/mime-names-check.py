#!/usr/bin/python3
"""Investigation only (scratch branch): the live session's getty generator, printed in full."""
import os
import subprocess

os.environ["DEBIAN_FRONTEND"] = "noninteractive"


def sh(cmd, limit=9000):
    r = subprocess.run(cmd, shell=True, capture_output=True, text=True)
    print("$ " + cmd)
    print((r.stdout or "")[-limit:])
    if r.stderr:
        print("(stderr) " + r.stderr[-600:])
    print("", flush=True)


sh("apt-get -o Acquire::Retries=5 install -y --no-install-recommends live-config live-config-systemd 2>&1 | tail -2")
sh("echo ---- the generator; cat /usr/lib/systemd/system-generators/live-config-getty-generator", 12000)
sh("echo ---- the man page words about tty autologin; zcat /usr/share/man/man7/live-config.7.gz 2>/dev/null | grep -i -B1 -A3 'autologin' | head -40")
