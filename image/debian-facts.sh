#!/bin/sh
# Personal OS: print facts about Debian 13's own files that the image builds
# on (boot menu templates of live-build, what a few packages contain). Run
# inside the build container; it changes nothing. A temporary helper for
# writing the start-up picture, the login screen and the boot menus.
set -u
say() { printf '\n===== %s\n' "$*"; }
T=$(mktemp -d)
cd "$T" || exit 0

say "live-build bootloader templates"
find /usr/share/live/build/bootloaders -printf '%y %8s %p -> %l\n' 2>&1 | sort -k 3 | head -n 300
find /usr/share/live/build/bootloaders -type f \( -name '*.cfg' -o -name '*.in' -o -name '*.txt' -o -name '*.conf' -o -name '*.theme' \) 2>/dev/null | sort |
while read -r f; do
  say "file $f"
  head -c 6000 "$f"
done
find /usr/share/live/build/bootloaders -type f \( -name '*.png' -o -name '*.svg' \) 2>/dev/null | sort |
while read -r f; do
  say "picture $f ($(wc -c < "$f") bytes)"
  [ "$(wc -c < "$f")" -lt 200000 ] && base64 -w 0 "$f" && echo
done
say "live-build scripts that use the templates"
grep -n 'bootloaders\|splash\|@[A-Z_]*@' /usr/lib/live/build/binary_grub_cfg /usr/lib/live/build/binary_syslinux /usr/lib/live/build/binary_grub-efi /usr/lib/live/build/binary_grub-pc 2>&1 | cut -c 1-220 | head -n 200

say "candidates"
apt-cache policy plymouth plymouth-themes plymouth-label greetd gtkgreet cage mako-notifier libnotify-bin wlr-randr iw linux-config-6.12 2>&1 | grep -B1 'Candidate' | grep -v '^--'

for p in plymouth plymouth-themes plymouth-label greetd gtkgreet cage mako-notifier grub2-common grub-common grub-efi-amd64 linux-config-6.12; do
  apt-get -q download "$p" >/dev/null 2>&1 || { say "package $p: could not be downloaded"; continue; }
  deb=$(find . -maxdepth 1 -name "${p}_*.deb" | head -n 1)
  [ -n "$deb" ] || continue
  say "package $p: $(dpkg-deb -f "$deb" Version Installed-Size | tr '\n' ' ')"
  dpkg-deb -f "$deb" Depends Recommends | cut -c 1-900
  mkdir -p "x-$p" && dpkg-deb -x "$deb" "x-$p" && dpkg-deb -e "$deb" "x-$p/DEBIAN"
  (cd "x-$p" && find . -type f -o -type l | grep -v '/locale/\|/doc/\|/man/' | sort | head -n 150)
done

show() { for f in "$@"; do [ -f "$f" ] && { say "file $f"; head -c 7000 "$f"; }; done; }
show x-plymouth/usr/share/initramfs-tools/hooks/plymouth x-plymouth/usr/share/initramfs-tools/conf-hooks.d/plymouth \
     x-plymouth/usr/share/plymouth/plymouthd.defaults x-plymouth/etc/plymouth/plymouthd.conf \
     x-plymouth/usr/sbin/plymouth-set-default-theme x-plymouth/usr/lib/systemd/system/plymouth-start.service \
     x-plymouth/usr/lib/systemd/system/plymouth-quit.service x-plymouth/usr/lib/systemd/system/plymouth-quit-wait.service \
     x-plymouth/DEBIAN/postinst x-plymouth-themes/DEBIAN/postinst \
     x-plymouth-themes/usr/share/plymouth/themes/spinner/spinner.plymouth \
     x-greetd/usr/lib/systemd/system/greetd.service x-greetd/etc/greetd/config.toml x-greetd/etc/pam.d/greetd \
     x-greetd/usr/share/greetd/config.toml x-greetd/DEBIAN/postinst x-greetd/DEBIAN/conffiles \
     x-greetd/usr/lib/sysusers.d/greetd.conf x-greetd/usr/lib/tmpfiles.d/greetd.conf \
     x-mako-notifier/usr/share/dbus-1/services/fr.emersion.mako.service x-mako-notifier/usr/lib/systemd/user/mako.service \
     x-grub2-common/usr/share/grub/default/grub
say "grub: where the menu name and the boot folder name come from"
grep -n 'GRUB_DISTRIBUTOR\|default/grub' x-grub-common/usr/sbin/grub-mkconfig x-grub-common/etc/grub.d/10_linux x-grub2-common/usr/sbin/grub-mkconfig x-grub2-common/etc/grub.d/10_linux 2>/dev/null | cut -c 1-200 | head -n 40
grep -n 'bootloader_id\|GRUB_DISTRIBUTOR\|config_item\|EFI/' x-grub-efi-amd64/DEBIAN/postinst 2>/dev/null | cut -c 1-200 | head -n 60
say "kernel settings that decide what can draw a picture early"
find x-linux-config-6.12 -name 'config.amd64_none_amd64*' 2>/dev/null |
while read -r c; do
  say "kernel settings file $c"
  case $c in *.xz) xz -dc "$c" ;; *.gz) gzip -dc "$c" ;; *) cat "$c" ;; esac |
    grep -E '^(# )?CONFIG_(DRM_SIMPLEDRM|SYSFB_SIMPLEFB|FB_EFI|FB_VESA|FB_SIMPLE|DRM_BOCHS|DRM_VIRTIO_GPU|FRAMEBUFFER_CONSOLE_DEFERRED_TAKEOVER|MAC80211_HWSIM|LOGO|DRM_FBDEV_EMULATION|FB)[ =]'
done
find x-linux-config-6.12 -type f 2>/dev/null | head
say "end of facts"
cd / && rm -rf "$T"
exit 0
