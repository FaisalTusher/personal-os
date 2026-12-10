#!/bin/sh
# wine-hook-check.sh - what does Debian 13's Wine do about the kernel's hook for .exe files?
#
# Personal OS registers one hook of its own (/etc/binfmt.d/personal-os-exe.conf): a file that begins with "MZ" is handed
# to open-app, which starts it in the sandbox. If the packages of the .exe layer put a hook of their own for the same
# two letters (Debian has had "wine-binfmt" and the file /usr/share/binfmts/wine, registered by binfmt-support), the
# two would compete, and whichever was registered last would win. This script installs the packages of the .exe layer
# the way the switch program does (no recommended packages, the 32-bit side added) and prints what it finds. It changes
# nothing in the project; it is meant for a throw-away Debian 13 container, as administrator.
#
# Usage (inside the container):  sh desktop/tests/wine-hook-check.sh [PATH-TO-exe.module]
set -u

MODULE=${1:-desktop/modules/exe.module}
[ -r "$MODULE" ] || { echo "wine-hook-check: no such file: $MODULE" >&2; exit 2; }
[ "$(id -u)" = 0 ] || { echo "wine-hook-check: run it as administrator, in a container made to be thrown away" >&2; exit 2; }

# the layer's own list of packages, read as text (the file is never run)
PACKAGES=$(sed -n 's/^PACKAGES="\(.*\)"$/\1/p' "$MODULE" | head -n 1)
[ -n "$PACKAGES" ] || { echo "wine-hook-check: no PACKAGES line in $MODULE" >&2; exit 2; }
echo "packages of the .exe layer: $PACKAGES"

export DEBIAN_FRONTEND=noninteractive
dpkg --add-architecture i386
apt-get -o Acquire::Retries=5 update >/dev/null 2>&1 || { echo "apt-get update failed"; exit 1; }

echo "--- what the packages say about the hook, before anything is installed"
for p in wine wine64 wine32 libwine binfmt-support wine-binfmt; do
  apt-cache show "$p" 2>/dev/null | grep -E '^(Package|Version|Depends|Recommends|Suggests|Provides|Breaks|Conflicts):' | cut -c 1-420 | sed "s/^/  [$p] /"
done

echo "--- installing them (no recommended packages, as the switch program does)"
# shellcheck disable=SC2086  # the list is words on purpose
if apt-get -o Acquire::Retries=5 install -y --no-install-recommends $PACKAGES >/tmp/install.log 2>&1; then
  echo "install: ok ($(grep -c '^Setting up ' /tmp/install.log) packages set up)"
else
  echo "install: FAILED"; tail -n 12 /tmp/install.log | cut -c 1-200
  exit 1
fi

echo "--- is the program that registers hooks from files (binfmt-support) installed?"
dpkg -s binfmt-support 2>&1 | sed -n '1,3p' | cut -c 1-160
echo "update-binfmts: $(command -v update-binfmts || echo 'not there')"
echo "--- files with binfmt in their name that the installed packages brought"
# shellcheck disable=SC2016  # ${binary:Package} is for dpkg-query, not for the shell
for p in $(dpkg-query -W -f='${binary:Package}\n' 2>/dev/null); do
  dpkg -L "$p" 2>/dev/null | grep -i 'binfmt' | sed "s/^/  [$p] /"
done | sort -u | head -n 20
echo "--- the folder of the hooks that update-binfmts would register"
find /usr/share/binfmts -maxdepth 1 -printf '%M %u %s %f\n' 2>&1 | head -n 12
[ -r /usr/share/binfmts/wine ] && { echo "--- /usr/share/binfmts/wine"; cat /usr/share/binfmts/wine; }
echo "--- maintainer scripts that mention binfmt"
grep -l -i 'binfmt' /var/lib/dpkg/info/*.postinst /var/lib/dpkg/info/*.prerm /var/lib/dpkg/info/*.preinst 2>/dev/null | head -n 10
echo "--- the kernel's list of hooks in this container (it has none of its own unless the host brought them)"
find /proc/sys/fs/binfmt_misc -maxdepth 1 -printf '%f\n' 2>&1 | head -n 12
echo "done"
