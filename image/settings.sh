#!/bin/sh
# Personal OS image settings: the one place the build, the audit and the
# tests read their values from.
#
# Keep every setting on one line in the plain form NAME="value", with no
# variable expansion and no commands. The audit tool reads this file as text
# and never runs it, so it can safely inspect an image it did not build.

# shellcheck disable=SC2034  # these variables are used by the scripts that source this file
IMAGE_NAME="personal-os"
# The version of Personal OS itself. It is in /usr/lib/os-release, in the
# version of the update package, and so on; raise it for every update that is
# to reach computers that already have the system (see image/update/).
OS_VERSION="0.5.3"

# Where the computers look for updates of Personal OS itself: a folder on the web
# that image/update/make-repo.sh made (the workflow "Publish a Personal OS update"
# puts it there). It must be an https address. Updates only work in an image that
# also has the public key of the signature in image/update/personal-os-archive.asc;
# without that file, the image is built without this source (the updates of the
# base system's programs still work).
UPDATE_URL="https://github.com/FaisalTusher/personal-os/releases/download/update-stable/"
ISO_APPLICATION="Personal OS"
ISO_VOLUME="PERSONAL_OS"
LIVE_HOSTNAME="personal-os"
LIVE_USER="user"

# Apple silicon needs a different image (arm64) in a later milestone.
DISTRIBUTION="trixie"
ARCHITECTURE="amd64"

# Mirrors used while building: plain http, because the base system cannot check
# an https certificate before it has the certificate package. apt still checks
# every signature. The finished image gets the https mirrors below.
BUILD_MIRROR="http://deb.debian.org/debian/"
BUILD_MIRROR_SECURITY="http://deb.debian.org/debian-security/"
IMAGE_MIRROR="https://deb.debian.org/debian/"
IMAGE_MIRROR_SECURITY="https://deb.debian.org/debian-security/"

# Kernel command line words added on top of the defaults, for the live boot
# menu and (through /etc/default/grub.d) for installed systems.
KERNEL_PARAMS="apparmor=1 security=apparmor init_on_alloc=1 slab_nomerge page_alloc.shuffle=1 randomize_kstack_offset=on vsyscall=none"

# Words for a quiet start behind the start-up picture; left out when the image
# is built with WITH_SPLASH=0: no start-up messages unless something is
# badly wrong, and the picture. Press Esc during start-up to see the
# messages instead.
#   quiet splash loglevel=3        the kernel says nothing, the picture shows
#   vt.global_cursor_default=0     no blinking cursor on the black screen before
#                                  the picture (on computers whose graphics driver
#                                  takes a few seconds to come)
#   systemd.show_status=0          no lines about the services that start, not even
#                                  for a slow one (they stay in the system's log)
SPLASH_PARAMS="quiet splash loglevel=3 vt.global_cursor_default=0 systemd.show_status=0"

# Words the audit treats as a failure if it finds them on a kernel command line.
FORBIDDEN_PARAMS="mitigations=off nokaslr norandmaps nopti pti=off nosmep nosmap apparmor=0 init_on_alloc=0 spectre_v2=off spec_store_bypass_disable=off l1tf=off mds=off tsx_async_abort=off"
