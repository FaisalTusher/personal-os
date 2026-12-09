# shellcheck shell=sh
# Personal OS: start the desktop when someone logs in with the text login on
# the first console (tty1).
#
# That is how the live session starts its desktop, and how a system without
# the login screen does (one built with WITH_LOGIN_SCREEN=0, or one from
# which greetd was removed). On an installed system with the login screen,
# the login screen starts the desktop itself and nobody logs in here.
# Logging in on any other console, or over a network, gives a plain text
# shell; type "personal-os-desktop" there to start the desktop by hand.
#
# Read by login shells (plain sh syntax).

# Only for people: not for the administrator, not for a system account, and
# not for the login screen itself (the login manager starts it through a
# login shell on this console too, and it must not turn into a desktop).
if [ -z "${WAYLAND_DISPLAY:-}" ] && [ -z "${DISPLAY:-}" ] && [ -z "${GREETD_SOCK:-}" ] &&
   [ "$(id -u)" -ge 1000 ] && [ "$(id -u)" -lt 60000 ] &&
   [ "$(tty 2>/dev/null)" = /dev/tty1 ] &&
   command -v personal-os-desktop >/dev/null 2>&1; then
  exec personal-os-desktop
fi
