#!/bin/sh
# installer-facts.sh - what Debian 13's installer (Calamares) looks like on a clean system: its version, its
# parts, its settings, and which global-storage keys each of its modules reads and writes. Run it inside
# Debian 13 with the packages installed; it only reads and prints.
set -u
echo "== version"
dpkg-query -W -f='${Package} ${Version}\n' calamares calamares-settings-debian 2>&1
calamares --version 2>&1 | head -n 3
echo "== Qt it uses"
ldd "$(command -v calamares)" 2>/dev/null | grep -i -E 'qt|yaml|kpmcore|python' | sed 's/(0x.*//'
echo "== its modules"
ls -1 /usr/lib/calamares/modules 2>&1 | tr '\n' ' '; echo
ls -1 /usr/lib/*/calamares/modules 2>&1 | tr '\n' ' '; echo
dpkg -L calamares | grep -E '\.so$|module.desc|\.qml$' | head -n 80
echo "== settings.conf"
cat /etc/calamares/settings.conf 2>&1 | grep -v '^[[:space:]]*#' | grep -v '^[[:space:]]*$'
echo "== module config files"
ls -1 /etc/calamares/modules 2>&1 | tr '\n' ' '; echo
echo "== the partition module's own config (if any)"
ls -l /etc/calamares/modules/partition.conf /usr/share/calamares/modules/partition.conf 2>&1 | head -n 3
echo "== global storage keys read or written by the python modules"
grep -n 'globalstorage' /usr/lib/calamares/modules/*/main.py 2>/dev/null | sed 's|/usr/lib/calamares/modules/||' | cut -c 1-170
echo "== the mount module"
sed -n 1,400p /usr/lib/calamares/modules/mount/main.py 2>&1 | grep -v '^[[:space:]]*#' | grep -v '^[[:space:]]*$' | head -n 170
echo "== the fstab module (swap and partitions)"
grep -n -E 'partitionChoices|swap|partitions|mountPoint|uuid|claimed|fsName|"fs"' /usr/lib/calamares/modules/fstab/main.py 2>&1 | cut -c 1-170 | head -n 70
echo "== the bootloader module (where it finds the disk)"
grep -n -E 'bootLoader|efiSystemPartition|firmwareType|partitions|installPath|mountPoint' /usr/lib/calamares/modules/bootloader/main.py 2>&1 | cut -c 1-170 | head -n 60
echo "== welcome.conf"
grep -v '^[[:space:]]*#' /etc/calamares/modules/welcome.conf 2>&1 | grep -v '^[[:space:]]*$' | head -n 60
echo "== packages.conf (first lines), unpackfs, sources-final"
ls /etc/calamares/modules/ /usr/lib/calamares/modules/ 2>&1 | head -n 0
grep -v '^[[:space:]]*#' /etc/calamares/modules/unpackfs.conf 2>&1 | grep -v '^[[:space:]]*$' | head -n 20
echo "== tools the job would use"
for t in sfdisk sgdisk parted wipefs partprobe udevadm lsblk blkid mkfs.ext4 mkfs.fat mkfs.vfat; do printf '%s: ' "$t"; command -v "$t" || echo missing; done
echo "== calamares --help"
calamares --help 2>&1 | head -n 40
echo "== python"
python3 --version
