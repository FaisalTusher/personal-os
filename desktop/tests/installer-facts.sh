#!/bin/sh
# installer-facts.sh - what Debian 13's installer (Calamares) looks like on a clean system: its parts, where
# its pages and branding live, and which values each of its modules reads from the shared store and writes
# to it. Run it inside Debian 13 with the packages installed; it only reads and prints.
set -u
M=/usr/lib/x86_64-linux-gnu/calamares/modules
D=/usr/lib/calamares/modules
echo "== where things are"
ls -d /usr/share/calamares /usr/share/calamares/* /etc/calamares /etc/calamares/* 2>&1 | tr '\n' ' '; echo
find /usr/share/calamares -maxdepth 3 -name '*.qml' 2>&1 | head -n 60
echo "== branding of the Debian package"
ls -1 /usr/share/calamares/branding/debian 2>&1 | tr '\n' ' '; echo
grep -v '^[[:space:]]*#' /usr/share/calamares/branding/debian/branding.desc 2>&1 | grep -v '^[[:space:]]*$' | head -n 70
echo "== the QML view module (notesqml)"
ls -l "$M/notesqml" 2>&1
cat "$M/notesqml/module.desc" 2>&1
find / -xdev -name 'notesqml*' -not -path '/proc/*' 2>/dev/null | head -n 12
echo "== Debian's own modules in $D"
for d in "$D"/*; do
  echo "--- $d"
  ls -1 "$d" | tr '\n' ' '; echo
  for f in "$d"/module.desc "$d"/*.conf "$d"/*.sh; do [ -f "$f" ] && { echo "[$f]"; grep -v '^[[:space:]]*#' "$f" | grep -v '^[[:space:]]*$' | head -n 40; }; done
done
echo "== modules that run as scripts: where each reads or writes the shared store"
for f in "$M"/*/main.py; do
  n=$(basename "$(dirname "$f")")
  echo "--- $n ($(wc -l < "$f") lines)"
  grep -n -E 'globalstorage\.(value|insert|contains|keys)|gs\.(value|insert|contains)|job\.configuration' "$f" | cut -c 1-190
done
echo "== the fstab module's read of the partitions"
grep -n -E 'partition\[|partition\.get|\.get\("' "$M/fstab/main.py" | cut -c 1-170 | head -n 70
echo "== the mount module's read of the partitions"
grep -n -E 'partition\[|partition\.get|\.get\("' "$M/mount/main.py" | cut -c 1-170 | head -n 50
echo "== the bootloader module: what it needs from the store, and the grub-install lines"
grep -n -E 'efiSystemPartition|bootLoader|installPath|firmwareType|boot_loader|efi_directory|efi_boot|grub-install|uefi|mountPoint|"fs"' "$M/bootloader/main.py" | cut -c 1-170 | head -n 90
echo "== grubcfg, initramfscfg, umount, fsresizer, luks parts"
for n in grubcfg initramfscfg umount; do echo "--- $n"; grep -n -E 'partition|globalstorage|rootMountPoint|luks|swap' "$M/$n/main.py" | cut -c 1-170 | head -n 40; done
echo "== the mount and fstab config files (Debian's)"
for f in /etc/calamares/modules/mount.conf /etc/calamares/modules/fstab.conf /etc/calamares/modules/bootloader.conf /etc/calamares/modules/unpackfs.conf /etc/calamares/modules/users.conf; do
  echo "[$f]"; grep -v '^[[:space:]]*#' "$f" | grep -v '^[[:space:]]*$' | head -n 40
done
echo "== the kinds of partition tables and sizes Calamares uses by default (from the module's own text)"
strings -n 6 "$M/partition/libcalamares_viewmodule_partition.so" 2>/dev/null | grep -E -i 'initialSwapChoice|defaultFileSystemType|efiSystemPartitionSize|partitionLayout|requiredStorage|defaultPartitionTableType|swapPartitionName|ensureSuspendToDisk' | sort -u | head -n 30
echo "== tools"
for t in sfdisk sgdisk parted wipefs partprobe udevadm lsblk blkid findmnt blockdev swapoff umount mkfs.ext4 mkfs.fat mkfs.vfat mkswap strings; do printf '%s: ' "$t"; command -v "$t" || echo missing; done
echo "== python"
python3 --version
python3 -c 'import yaml; print("yaml", yaml.__version__)' 2>&1 | tail -n 1
