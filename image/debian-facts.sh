#!/bin/sh
# Personal OS: print facts about Debian 13's own files that the next steps
# build on (how live-build places the boot-menu picture, what the Windows and
# Android layers and the toolkit bindings are called and need). Run inside the
# build container; it changes nothing. A temporary helper.
set -u
say() { printf '\n===== %s\n' "$*"; }
T=$(mktemp -d)
cd "$T" || exit 0

say "live-build: how the boot menu files and the picture are put in place"
for f in /usr/lib/live/build/binary_grub_cfg /usr/lib/live/build/binary_syslinux; do
  say "script $f (lines 60-135)"
  sed -n 60,135p "$f" 2>&1 | cut -c 1-200
done
say "script binary_grub_cfg (lines 136-270)"
sed -n 136,270p /usr/lib/live/build/binary_grub_cfg 2>&1 | cut -c 1-200
say "script binary_syslinux (lines 136-236)"
sed -n 136,236p /usr/lib/live/build/binary_syslinux 2>&1 | cut -c 1-200
say "every mention of the picture in live-build"
grep -rn 'splash' /usr/lib/live/build /usr/share/live/build/functions 2>/dev/null | cut -c 1-220 | head -n 60

say "candidates"
for p in wine wine64 wine32 libwine fonts-wine winetricks wine-binfmt waydroid lxc python3 python3-gi python3-gi-cairo gir1.2-gtk-3.0 gir1.2-gtklayershell-0.1 gir1.2-nm-1.0 python3-toml dnsmasq-base qemu-system-x86 qemu-utils ovmf swtpm virt-viewer yad zenity box64 darling cabextract; do
  printf '%s: %s\n' "$p" "$(apt-cache policy "$p" 2>/dev/null | sed -n 's/^  Candidate: //p')"
done

say "what installing the layers would bring (in this build container, so only a rough guide)"
for set in "wine wine64" "wine wine64 fonts-wine" "waydroid" "qemu-system-x86 qemu-utils ovmf" "python3-gi gir1.2-gtk-3.0"; do
  echo "--- $set"
  # shellcheck disable=SC2086
  apt-get install --no-install-recommends --assume-no $set 2>&1 | grep -E 'newly installed|Need to get|After this operation|^E:' | cut -c 1-200
  # shellcheck disable=SC2086
  apt-get install --no-install-recommends -s $set 2>/dev/null | sed -n 's/^Inst \([^ ]*\) .*/\1/p' | tr '\n' ' ' | cut -c 1-1500
  echo
done

for p in wine wine64 libwine waydroid python3-gi; do
  apt-get -q download "$p" >/dev/null 2>&1 || { say "package $p: could not be downloaded"; continue; }
  deb=$(find . -maxdepth 1 -name "${p}_*.deb" | head -n 1)
  [ -n "$deb" ] || continue
  say "package $p: $(dpkg-deb -f "$deb" Version Installed-Size Architecture | tr '\n' ' ') file $(wc -c < "$deb") bytes"
  dpkg-deb -f "$deb" Depends Recommends Suggests | cut -c 1-1200
  dpkg-deb -c "$deb" | awk '{print $6}' | grep -v '/locale/\|/doc/\|/man/' > "list-$p"
  echo "files: $(wc -l < "list-$p")"
  case $p in
    libwine)
      echo "64-bit Windows parts: $(grep -c 'x86_64-windows/' "list-$p")  32-bit Windows parts: $(grep -c 'i386-windows/' "list-$p")  Wayland driver: $(grep -c 'winewayland' "list-$p")  X11 driver: $(grep -c 'winex11' "list-$p")"
      grep -E 'winewayland|winex11|/wineserver|/wine-preloader|/wine$|/wine64$|ntdll\.so' "list-$p" | head -n 20
      awk -F/ '{print $2"/"$3"/"$4"/"$5"/"$6}' "list-$p" | sort | uniq -c | sort -rn | head -n 12 ;;
    *)
      head -n 60 "list-$p" ;;
  esac
done
for p in wine wine64 waydroid; do
  deb=$(find . -maxdepth 1 -name "${p}_*.deb" | head -n 1)
  [ -n "$deb" ] || continue
  mkdir -p "x-$p" && dpkg-deb -x "$deb" "x-$p" && dpkg-deb -e "$deb" "x-$p/DEBIAN"
done
show() { for f in "$@"; do [ -f "$f" ] && { say "file $f"; head -c 5000 "$f"; }; done; }
show x-wine/usr/bin/wine x-wine/usr/bin/wine-stable x-wine64/usr/lib/wine/wine64 x-wine/usr/share/wine/wine/wine.inf \
     x-waydroid/usr/lib/systemd/system/waydroid-container.service x-waydroid/DEBIAN/postinst \
     x-waydroid/usr/share/applications/Waydroid.desktop
find x-wine x-wine64 -maxdepth 4 2>/dev/null | head -n 60
grep -rn 'binder\|ashmem\|modprobe' x-waydroid/usr/lib/waydroid/tools/helpers/drivers.py 2>/dev/null | cut -c 1-200 | head -n 30
grep -rn 'ota.waydro\|sourceforge\|https://' x-waydroid/usr/lib/waydroid/tools/config/__init__.py 2>/dev/null | cut -c 1-200 | head -n 20
say "end of facts"
cd / && rm -rf "$T"
exit 0
