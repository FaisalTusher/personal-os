#!/bin/sh
# Build the Personal OS live image (64-bit PC).
#
# Run on Debian 13 (trixie), as root, with about 20 GB of free disk space and
# a network connection:
#
#     sudo sh image/build.sh
#
# Options
#   --stage-only  assemble the live-build configuration tree and stop. Needs no
#                 root, no network and installs nothing. The tests use it.
#   --clean       delete the work directory before starting
#   --no-verify   do not run verify-iso.sh on the finished image
#   -h, --help    show this text
#
# Environment (all optional)
#   WORK=DIR              work directory (default: build/ in this repository)
#   OUT=DIR               where the finished files go (default: dist/)
#   WITH_BROWSER=0|1      include the web browser (default 1)
#   WITH_SPLASH=0|1       show a picture while the system starts, instead of
#                         lines of text (default 1)
#   WITH_LOGIN_SCREEN=0|1 give installed systems the login screen; with 0 the
#                         text login on the first console starts the desktop
#                         (default 1)
#   WITH_BOOT_MENU=0|1    give the USB stick's boot menus the Personal OS
#                         names and picture; with 0 they keep live-build's
#                         (default 1)
#   KEEP_DOCS=0|1         keep man pages and package documentation (default 0)
#   DEBIAN_SNAPSHOT=STAMP build from snapshot.debian.org, for example
#                         20261201T000000Z, so the same inputs can be fetched
#                         again later
#   SIGNING_KEY=ID        sign SHA256SUMS with this GnuPG key
#   EXTRA_APPEND="..."    extra words for the live boot command line
#   EXTRA_PACKAGES="a b"  more Debian packages for this image, for example
#                         "fwupd" for firmware updates. Plain
#                         package names only. Personal OS does not review them,
#                         and verify-iso.sh reports a FAIL if one is a network
#                         service that Personal OS forbids.
#   ALLOW_OTHER_HOST=1    build on something other than Debian (unsupported)
#
# Remember that "sudo" drops your environment. Pass options like this:
#
#     sudo env WITH_BROWSER=0 EXTRA_PACKAGES="fwupd" sh image/build.sh
#
# Status: --stage-only is tested, and the build steps around live-build are
# tested with stand-ins for lb, debootstrap and the other tools. The real
# live-build commands have not been run yet, because the workspace this was
# written in cannot reach Debian's servers.

set -eu

HERE=$(cd "$(dirname "$0")" && pwd)
REPO=$(cd "$HERE/.." && pwd)
PROG=build.sh

say() { printf '%s: %s\n' "$PROG" "$*" >&2; }
die() { say "$*"; exit 1; }

STAGE_ONLY=0
CLEAN=0
VERIFY=1
while [ $# -gt 0 ]; do
  case $1 in
    --stage-only) STAGE_ONLY=1 ;;
    --clean)      CLEAN=1 ;;
    --no-verify)  VERIFY=0 ;;
    -h|--help)    sed -n '2,/^$/p' "$0" | sed 's/^# \{0,1\}//'; exit 0 ;;
    *)            die "unknown option: $1" ;;
  esac
  shift
done

# shellcheck source=settings.sh
. "$HERE/settings.sh"

# These values are pasted into files of the image, so keep them plain.
for v in "$IMAGE_MIRROR" "$IMAGE_MIRROR_SECURITY" "$DISTRIBUTION"; do
  case $v in
    ''|*[!A-Za-z0-9:/._-]*) die "settings.sh: '$v' may hold only letters, digits and : / . _ -" ;;
  esac
done
case ${SPLASH_PARAMS:-} in
  *[!A-Za-z0-9=._\ -]*) die "settings.sh: SPLASH_PARAMS may hold only letters, digits, spaces and = . _ -" ;;
esac
case ${UPDATE_URL:-} in
  ''|https://*[!A-Za-z0-9._~:/%+@=,-]*) die "settings.sh: UPDATE_URL must be an https address with plain characters" ;;
  https://*/) ;;
  *) die "settings.sh: UPDATE_URL must be an https address that ends in a slash" ;;
esac
case ${OS_VERSION:-} in
  [0-9]*) ;;
  *) die "settings.sh: OS_VERSION must start with a digit (for example 0.2.0)" ;;
esac
case $OS_VERSION in
  *[!0-9.]*) die "settings.sh: OS_VERSION may hold only digits and dots (for example 0.2.0)" ;;
esac

WORK=${WORK:-$REPO/build}
OUT=${OUT:-$REPO/dist}
WITH_BROWSER=${WITH_BROWSER:-1}
WITH_SPLASH=${WITH_SPLASH:-1}
WITH_LOGIN_SCREEN=${WITH_LOGIN_SCREEN:-1}
WITH_BOOT_MENU=${WITH_BOOT_MENU:-1}
for v in "$WITH_BROWSER" "$WITH_SPLASH" "$WITH_LOGIN_SCREEN" "$WITH_BOOT_MENU"; do
  case $v in
    0|1) ;;
    *) die "the WITH_... switches take 0 or 1, not '$v'" ;;
  esac
done
KEEP_DOCS=${KEEP_DOCS:-0}
EXTRA_APPEND=${EXTRA_APPEND:-}

# Test hooks: the tests point these at stand-ins. Leave them alone otherwise.
OS_RELEASE=${PERSONAL_OS_OS_RELEASE:-/etc/os-release}
RUN_UID=${PERSONAL_OS_TEST_UID:-$(id -u)}

# Only plain Debian package names may reach a package list. Globbing is off
# while the words are split, so a "*" stays a "*" and is then refused.
clean=
set -f
for p in ${EXTRA_PACKAGES:-}; do
  printf '%s\n' "$p" | LC_ALL=C grep -Eq '^[a-z0-9][a-z0-9+.-]+$' ||
    die "EXTRA_PACKAGES: '$p' is not a plain package name (lower-case letters, digits, + - . only)"
  clean="$clean $p"
done
set +f
EXTRA_PACKAGES=${clean# }

# PERSONAL_OS_BUILD_MIRROR / PERSONAL_OS_BUILD_MIRROR_SECURITY point the build
# at another mirror (for example a local caching mirror) without editing
# settings.sh. The finished image still gets the https mirrors from settings.sh.
BUILD_MIRROR_URL=${PERSONAL_OS_BUILD_MIRROR:-$BUILD_MIRROR}
BUILD_SEC_URL=${PERSONAL_OS_BUILD_MIRROR_SECURITY:-$BUILD_MIRROR_SECURITY}
# A build downloads well over a thousand files; one dropped connection should
# not throw away an hour of work.
APT_OPTIONS="--yes -o Acquire::Retries=5"
if [ -n "${DEBIAN_SNAPSHOT:-}" ]; then
  case $DEBIAN_SNAPSHOT in
    [0-9][0-9][0-9][0-9][0-9][0-9][0-9][0-9]T[0-9][0-9][0-9][0-9][0-9][0-9]Z) ;;
    *) die "DEBIAN_SNAPSHOT must look like 20261201T000000Z" ;;
  esac
  BUILD_MIRROR_URL=http://snapshot.debian.org/archive/debian/$DEBIAN_SNAPSHOT/
  BUILD_SEC_URL=http://snapshot.debian.org/archive/debian-security/$DEBIAN_SNAPSHOT/
  # Old snapshots have expired Release files; the signatures are still checked.
  APT_OPTIONS="$APT_OPTIONS -o Acquire::Check-Valid-Until=false"
fi

# The words for a quiet start behind the start-up picture (settings.sh).
SPLASH_WORDS=
if [ "$WITH_SPLASH" = 1 ] && [ -n "${SPLASH_PARAMS:-}" ]; then
  SPLASH_WORDS=" $SPLASH_PARAMS"
fi

# Same timestamps for the same inputs, as far as live-build supports it.
if [ -z "${SOURCE_DATE_EPOCH:-}" ]; then
  SOURCE_DATE_EPOCH=$(git -C "$REPO" log -1 --format=%ct 2>/dev/null || date +%s)
fi
export SOURCE_DATE_EPOCH

# stage: put our package lists, files and hooks into the live-build tree.
# Only files that belong to us are touched, because "lb config" puts its own
# package lists and hooks in the same folders.
stage() {
  cfg=$WORK/config
  # Personal OS's own files are laid out in this tree and go into the image
  # as one package (personal-os, built at the end of this function), so that
  # the system can be updated later like any other package. The only file
  # live-build itself copies in is that package; the tree is not given to it
  # as an include folder (neither includes.chroot nor
  # includes.chroot_after_packages), because it would then lay the files
  # over those of other packages without anyone noticing.
  inc=$WORK/pkgroot
  mkdir -p "$cfg/package-lists" "$cfg/hooks/live"
  rm -rf "$inc" "$inc.deb" "$cfg/includes.chroot" "$cfg/includes.chroot_after_packages"
  mkdir -p "$inc"

  cp "$HERE"/config/package-lists/*.list.chroot "$cfg/package-lists/"
  if [ "$WITH_BROWSER" != 1 ]; then
    rm -f "$cfg/package-lists/browser.list.chroot"
  fi
  if [ "$WITH_SPLASH" != 1 ]; then
    rm -f "$cfg/package-lists/splash.list.chroot"
  fi
  if [ "$WITH_LOGIN_SCREEN" != 1 ]; then
    rm -f "$cfg/package-lists/login.list.chroot"
  fi
  # A list left over from an earlier run must not leak into this one.
  rm -f "$cfg/package-lists/extra.list.chroot"
  if [ -n "$EXTRA_PACKAGES" ]; then
    {
      printf '%s\n' '# Generated by image/build.sh from EXTRA_PACKAGES.'
      for _p in $EXTRA_PACKAGES; do printf '%s\n' "$_p"; done
    } > "$cfg/package-lists/extra.list.chroot"
  fi

  cp "$HERE"/config/hooks/live/*.hook.chroot "$cfg/hooks/live/"
  cp -R "$HERE/config/includes.chroot/." "$inc/"
  if [ "$KEEP_DOCS" = 1 ]; then
    rm -f "$cfg/hooks/live/5400-personal-os-trim.hook.chroot"
    rm -f "$inc/etc/dpkg/dpkg.cfg.d/01-personal-os-nodoc"
  fi
  # Each of these parts lives in files of its own, so leaving one out is a
  # matter of not copying them.
  if [ "$WITH_SPLASH" != 1 ]; then
    rm -rf "$inc/etc/plymouth" "$inc/usr/share/plymouth" \
      "$inc/etc/systemd/system/plymouth-quit.service.d" \
      "$inc/usr/share/personal-os/initramfs"
    rm -f "$cfg/hooks/live/5500-personal-os-splash.hook.chroot"
  fi
  if [ "$WITH_LOGIN_SCREEN" != 1 ]; then
    # (the text login of the first console stays in its quiet form: zz-personal-os-quiet.conf)
    rm -rf "$inc/etc/greetd" "$inc/etc/systemd/system/greetd.service.d"
    rm -f "$inc/usr/lib/systemd/system/getty@tty1.service.d/personal-os-login.conf"
    rm -f "$cfg/hooks/live/5600-personal-os-login.hook.chroot" \
      "$inc/usr/share/polkit-1/rules.d/50-personal-os-login-power.rules"
  fi

  mkdir -p "$inc/etc/default/grub.d" "$inc/usr/share/personal-os" \
    "$inc/usr/local/bin" "$inc/usr/local/sbin" \
    "$inc/usr/share/applications" "$inc/etc/systemd/system"

  # Kernel command line for installed systems (the live menu gets the same
  # words through --bootappend-live below).
  {
    printf '%s\n' '# Generated by image/build.sh from image/settings.sh. Edit that file instead.'
    # shellcheck disable=SC2016
    printf 'GRUB_CMDLINE_LINUX_DEFAULT="$GRUB_CMDLINE_LINUX_DEFAULT %s"\n' "$KERNEL_PARAMS$SPLASH_WORDS"
  } > "$inc/etc/default/grub.d/50-personal-os.cfg"

  # The installer's last package-source step (see the comment in the file).
  mkdir -p "$inc/usr/share/calamares/helpers"
  sed -e "s|@MIRROR@|$IMAGE_MIRROR|g" -e "s|@SECURITY@|$IMAGE_MIRROR_SECURITY|g" \
      -e "s|@DIST@|$DISTRIBUTION|g" "$HERE/calamares-sources-final.in" \
      > "$inc/usr/share/calamares/helpers/calamares-sources-final"

  # The audit tool on the installed system reads its expectations from here.
  cp "$HERE/settings.sh" "$inc/usr/share/personal-os/settings.sh"

  cp "$REPO"/launcher/bin/* "$inc/usr/local/bin/"
  cp "$REPO"/launcher/data/*.desktop "$inc/usr/share/applications/"
  # Personal OS's own desktop programs (the login screen and what starts the
  # desktop), and the files that say how they look.
  for f in "$REPO"/desktop/bin/*; do
    if [ -f "$f" ]; then cp "$f" "$inc/usr/local/bin/"; fi
  done
  # The kinds of apps the system can be made to run, one small file each
  # (see personal-os-module). A file of the same name in
  # /etc/personal-os/modules replaces one of these.
  mkdir -p "$inc/usr/share/personal-os/modules" "$inc/etc/personal-os/modules"
  cp "$REPO"/desktop/modules/*.module "$inc/usr/share/personal-os/modules/"
  # How everything looks is made by personal-os-look from one list of settings,
  # a template for each file it makes, and the looks (themes) that can be chosen.
  # The original look's own files are already in the tree (settings.css,
  # tasks.css, greeter.css, the window theme, the terminal, the lock screen);
  # the tests check that they are exactly what the templates make.
  mkdir -p "$inc/usr/share/personal-os/look" "$inc/usr/share/personal-os/themes"
  cp "$REPO"/desktop/data/look/*.in "$inc/usr/share/personal-os/look/"
  cp "$REPO"/desktop/data/themes/*.theme "$inc/usr/share/personal-os/themes/"
  # The wallpapers that come with the system (drawn by desktop/tools/make-wallpapers.py) and the
  # list that names them, for the Wallpaper page of Settings.
  mkdir -p "$inc/usr/share/personal-os/wallpapers"
  cp "$REPO"/desktop/data/wallpapers/*.jpg "$REPO/desktop/data/wallpapers/index.txt" "$inc/usr/share/personal-os/wallpapers/"
  # The Settings window: its entry in the list of programs, and what the
  # password window says when it asks for the administrator.
  cp "$REPO/desktop/data/personal-os-settings.desktop" "$REPO/desktop/data/personal-os-tasks.desktop" \
    "$REPO/desktop/data/personal-os-wallpaper.desktop" "$REPO/desktop/data/personal-os-usb.desktop" \
    "$REPO/desktop/data/personal-os-power.desktop" "$REPO/desktop/data/personal-os-cmd.desktop" \
    "$REPO/desktop/data/personal-os-powershell.desktop" "$REPO/desktop/data/personal-os-notepad.desktop" \
    "$inc/usr/share/applications/"
  mkdir -p "$inc/usr/share/polkit-1/actions"
  cp "$REPO/desktop/data/org.personal-os.policy" "$inc/usr/share/polkit-1/actions/org.personal-os.policy"
  mkdir -p "$inc/etc/personal-os"
  # How much of the computer one app may take (see personal-os-run).
  cp "$REPO/desktop/data/apps.conf" "$inc/etc/personal-os/apps.conf"
  mkdir -p "$inc/usr/src/personal-os"
  cp "$REPO/desktop/src/patient-desktop.c" "$inc/usr/src/personal-os/patient-desktop.c"
  cp "$REPO/desktop/data/greeter.conf" "$inc/etc/personal-os/greeter.conf"
  if [ "$WITH_LOGIN_SCREEN" != 1 ]; then
    rm -f "$inc/usr/local/bin/personal-os-greeter" "$inc/usr/local/bin/personal-os-greeter-session" \
      "$inc/usr/share/personal-os/greeter.css" "$inc/etc/personal-os/greeter.conf" \
      "$inc/usr/share/personal-os/look/greeter.css.in"
  fi
  cp "$REPO/security/personal-os-audit" "$REPO/security/personal-os-firstboot-harden" \
    "$inc/usr/local/sbin/"
  cp "$REPO/security/personal-os-firstboot.service" "$inc/etc/systemd/system/"

  # The system's own name and version, for the programs that read them (the
  # package puts this file where the base system's own file is, see
  # image/update/package-overrides).
  mkdir -p "$inc/usr/lib"
  sed -e "s|@VERSION@|$OS_VERSION|g" -e "s|@CODENAME@|$DISTRIBUTION|g" "$HERE/os-release.in" > "$inc/usr/lib/os-release"

  # The installer says which version it puts on the disk (its first page reads "Welcome to the Personal OS 0.3.4
  # installer"), so that a person can tell which image they started from before anything is installed. The file in
  # the tree is valid as it is; the copy in the image gets the number.
  _brand=$inc/etc/calamares/branding/personal-os/branding.desc
  [ -f "$_brand" ] || die "the installer's look is missing: etc/calamares/branding/personal-os/branding.desc"
  sed -i \
    -e "s|^\([[:space:]]*version:[[:space:]]*\).*|\1\"$OS_VERSION\"|" \
    -e "s|^\([[:space:]]*shortVersion:[[:space:]]*\).*|\1\"$OS_VERSION\"|" \
    -e "s|^\([[:space:]]*versionedName:[[:space:]]*\).*|\1\"Personal OS $OS_VERSION\"|" \
    -e "s|^\([[:space:]]*shortVersionedName:[[:space:]]*\).*|\1\"Personal OS $OS_VERSION\"|" "$_brand"
  [ "$(grep -Ec "^[[:space:]]*(version|shortVersion|versionedName|shortVersionedName):[[:space:]]*\"(Personal OS )?$OS_VERSION\"\$" "$_brand")" = 4 ] ||
    die "the installer's look (branding.desc) must have the four lines version, shortVersion, versionedName and shortVersionedName"

  # The public key that updates must be signed with, and where they come from.
  # Without the key the image is built without that source: the settings file
  # says so (an empty address) and personal-os-update tells the person.
  _src=$UPDATE_URL
  if [ -f "$HERE/update/personal-os-archive.asc" ]; then
    mkdir -p "$inc/usr/share/keyrings"
    cp "$HERE/update/personal-os-archive.asc" "$inc/usr/share/keyrings/personal-os-archive.asc"
  else
    _src=
  fi
  mkdir -p "$inc/etc/personal-os"
  sed -e "s|@SOURCE_URL@|$_src|" "$HERE/update/update.conf.in" > "$inc/etc/personal-os/update.conf"

  find "$inc" -type d -exec chmod 0755 {} +
  find "$inc" -type f -exec chmod 0644 {} +
  chmod 0755 "$inc"/usr/local/bin/* "$inc"/usr/local/sbin/*
  chmod 0755 "$inc/etc/grub.d/10_linux"
  chmod 0755 "$inc/usr/share/calamares/helpers/calamares-sources-final"
  chmod 0755 "$inc/etc/skel/.config/labwc/autostart"
  if [ -f "$inc/usr/share/personal-os/initramfs/plymouth-hook" ]; then
    chmod 0755 "$inc/usr/share/personal-os/initramfs/plymouth-hook"
  fi
  chmod 0440 "$inc/etc/sudoers.d/10-personal-os"
  chmod 0755 "$cfg"/hooks/live/*personal-os*.hook.chroot

  # What only the live session needs (the installer, and its entry in the
  # desktop's menu) is not in the package: an installed system has had those
  # taken away, and an update must not bring them back. live-build copies
  # them in at their places (before the hooks run); the hook
  # 0500-personal-os-package puts the menu's live version over the package's
  # one. The package's menu has no entry for the installer; the same sed
  # expression is in security/personal-os-firstboot-harden, so that the
  # menu of an installed system is exactly the package's.
  live=$cfg/includes.chroot_after_packages
  _list=${PERSONAL_OS_LIVE_ONLY_LIST:-$HERE/live-only.list}
  [ -f "$_list" ] || die "the list of what only the live session needs is missing: $_list"
  while read -r _p; do
    case $_p in ''|'#'*) continue ;; esac
    [ -e "$inc/$_p" ] || die "image/live-only.list: $_p is not in the tree"
    mkdir -p "$live/$(dirname "$_p")"
    mv "$inc/$_p" "$live/$_p"
  done < "$_list"
  _menu=etc/skel/.config/labwc/menu.xml
  mkdir -p "$live/usr/share/personal-os-build"
  cp "$inc/$_menu" "$live/usr/share/personal-os-build/menu.xml.live"
  sed '/<item label="Install Personal OS">/,/<\/item>/d' "$live/usr/share/personal-os-build/menu.xml.live" > "$inc/$_menu"
  chmod 0644 "$inc/$_menu" "$live/usr/share/personal-os-build/menu.xml.live"

  # The package: everything in the tree above, as one .deb. It is put in the
  # image beside the files above, and the hook 0500-personal-os-package
  # installs it after all other packages (so that a file of another package
  # that one of ours replaces is there to be put aside first). Later versions
  # of it are what the updates are made of.
  rm -rf "$cfg/packages.chroot"
  _debdir=$inc.deb
  rm -rf "$_debdir"
  mkdir -p "$_debdir"
  _notes=
  if [ -f "$HERE/update/notes.txt" ]; then _notes="--notes $HERE/update/notes.txt"; fi
  # shellcheck disable=SC2086  # _notes is empty or "--notes FILE"
  sh "$HERE/update/build-package.sh" --root "$inc" --version "$OS_VERSION" --out "$_debdir" $_notes >/dev/null ||
    die "the Personal OS package could not be built"
  # (Not under /tmp or /var/tmp: live-build's own hook 8070 empties both before ours runs.)
  _incl=$cfg/includes.chroot_after_packages/usr/share/personal-os-build
  mkdir -p "$_incl"
  cp "$_debdir/personal-os_${OS_VERSION}_all.deb" "$_incl/personal-os.deb"
  chmod 0644 "$_incl/personal-os.deb"
}

# boot_menus: the menus of the USB stick (GRUB on UEFI computers, isolinux on
# older ones) with the Personal OS names and picture.
#
# live-build copies its own menu files first and then lays the files it finds
# in the build's config/bootloaders over them, so only the files that differ
# are put there: what live-build adds to its own later is then still used.
boot_menus() {
  [ "$WITH_BOOT_MENU" = 1 ] || return 0
  tpl=${PERSONAL_OS_BOOTLOADER_TEMPLATES:-/usr/share/live/build/bootloaders}
  ours=$HERE/bootloaders
  dst=$WORK/config/bootloaders
  rm -rf "$dst"
  mkdir -p "$dst/grub-pc/live-theme" "$dst/syslinux_common" "$dst/isolinux"
  # The picture behind both menus (live-build turns it into the two sizes).
  cp "$ours/splash.svg" "$dst/splash.svg"
  cp "$ours/grub.cfg" "$dst/grub-pc/grub.cfg"
  cp "$ours/theme.txt" "$dst/grub-pc/live-theme/theme.txt"
  # live-build's own GRUB settings, without the beep when the menu appears.
  if [ -f "$tpl/grub-pc/config.cfg" ]; then
    sed -e '/^insmod play$/d' -e '/^play [0-9 ]*$/d' "$tpl/grub-pc/config.cfg" > "$dst/grub-pc/config.cfg"
  fi
  cp "$ours/live.cfg.in" "$ours/menu.cfg" "$ours/stdmenu.cfg" "$dst/syslinux_common/"
  # Start by itself after five seconds (the number counts tenths of a second).
  printf 'include menu.cfg\ndefault vesamenu.c32\nprompt 0\ntimeout 50\n' > "$dst/isolinux/isolinux.cfg"
  say "boot menus: the Personal OS names and picture are in $dst"
}

if [ "$CLEAN" -eq 1 ]; then
  case $WORK in
    "$REPO"/build|"$REPO"/build/*) rm -rf "$WORK" ;;
    *) die "--clean only deletes a work folder inside $REPO/build, not $WORK" ;;
  esac
fi

mkdir -p "$WORK"
stage

if [ "$STAGE_ONLY" -eq 1 ]; then
  say "configuration tree written to $WORK/config"
  exit 0
fi

# ---- the real build ---------------------------------------------------------

[ "$RUN_UID" -eq 0 ] || die "run this as root (for example: sudo sh image/build.sh)"

# shellcheck source=/dev/null
host_id=$(. "$OS_RELEASE" 2>/dev/null; printf '%s' "${ID:-unknown}")
# shellcheck source=/dev/null
host_ver=$(. "$OS_RELEASE" 2>/dev/null; printf '%s' "${VERSION_ID:-?}")
# shellcheck source=/dev/null
host_codename=$(. "$OS_RELEASE" 2>/dev/null; printf '%s' "${VERSION_CODENAME:-}")
if [ "$host_id" != debian ] && [ "${ALLOW_OTHER_HOST:-0}" != 1 ]; then
  die "build on Debian 13 (this machine is $host_id $host_ver). Set ALLOW_OTHER_HOST=1 to try anyway."
fi

missing=
for c in lb debootstrap mksquashfs xorriso gpg; do
  command -v "$c" >/dev/null 2>&1 || missing="$missing $c"
done
if [ -n "$missing" ]; then
  say "missing tools:$missing"
  say "install them with: apt install live-build debootstrap squashfs-tools xorriso mtools dosfstools syslinux syslinux-utils isolinux grub-efi-amd64-bin grub-pc-bin gnupg ca-certificates"
  exit 1
fi

# A misspelled package name would otherwise stop the build an hour from now.
if [ "$host_codename" = trixie ] && command -v apt-cache >/dev/null 2>&1; then
  say "checking that every package name exists"
  EXTRA_PACKAGES=$EXTRA_PACKAGES sh "$HERE/check-packages.sh" >&2 ||
    die "the package check failed (see above). Run 'apt update', fix the names and try again."
else
  say "skipping the package-name check: this machine is '${host_codename:-unknown}', not trixie"
fi

cd "$WORK"

say "configuring live-build"
lb config \
  --distribution "$DISTRIBUTION" \
  --architecture "$ARCHITECTURE" \
  --archive-areas "main non-free-firmware" \
  --debootstrap-options "--variant=minbase" \
  --mirror-bootstrap "$BUILD_MIRROR_URL" \
  --mirror-chroot "$BUILD_MIRROR_URL" \
  --mirror-chroot-security "$BUILD_SEC_URL" \
  --mirror-binary "$IMAGE_MIRROR" \
  --mirror-binary-security "$IMAGE_MIRROR_SECURITY" \
  --security true --updates true --backports false \
  --apt-secure true --apt-recommends false \
  --apt-indices false --apt-source-archives false \
  --apt-options "$APT_OPTIONS" \
  --binary-image iso-hybrid \
  --bootloaders "syslinux,grub-efi" \
  --uefi-secure-boot enable \
  --initramfs live-boot --initsystem systemd \
  --firmware-chroot false --firmware-binary false \
  --chroot-squashfs-compression-type xz \
  --checksums sha256 \
  --debian-installer none --memtest none --win32-loader false \
  --zsync false --source false --cache false \
  --image-name "$IMAGE_NAME" \
  --iso-application "$ISO_APPLICATION" \
  --iso-publisher "Personal OS project" \
  --iso-volume "$ISO_VOLUME" \
  --bootappend-live "boot=live components hostname=$LIVE_HOSTNAME username=$LIVE_USER $KERNEL_PARAMS$SPLASH_WORDS $EXTRA_APPEND"

# lb config has just created its own files; add ours on top.
stage
boot_menus

say "building (this takes a while). Progress: tail -f $WORK/build.log"
if ! lb build > "$WORK/build.log" 2>&1; then
  tail -n 400 "$WORK/build.log" >&2
  die "lb build failed. The full log is $WORK/build.log"
fi

iso=
for f in "$WORK"/*.iso; do
  [ -f "$f" ] && iso=$f
done
[ -n "$iso" ] || die "the build finished but no .iso file was found in $WORK"

mkdir -p "$OUT"
final=$IMAGE_NAME-$(date -u +%Y%m%d)-$ARCHITECTURE.iso
mv "$iso" "$OUT/$final"
(cd "$OUT" && sha256sum "$final" > SHA256SUMS)
if [ -n "${SIGNING_KEY:-}" ]; then
  gpg --batch --yes --armor --detach-sign --local-user "$SIGNING_KEY" \
    --output "$OUT/SHA256SUMS.asc" "$OUT/SHA256SUMS"
  say "signed SHA256SUMS with key $SIGNING_KEY"
else
  say "SHA256SUMS is not signed (set SIGNING_KEY to sign it)"
fi
say "image: $OUT/$final"

if [ "$VERIFY" -eq 1 ]; then
  sh "$HERE/verify-iso.sh" "$OUT/$final"
fi
