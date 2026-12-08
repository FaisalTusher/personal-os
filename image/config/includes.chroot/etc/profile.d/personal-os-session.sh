# shellcheck shell=sh
# Personal OS: start the desktop when someone logs in on the first text
# console (tty1). There is no graphical login screen, which keeps the system
# small: one less program running and one less thing to attack. Logging in on
# any other console, or over a network, gives a plain text shell.
#
# Read by login shells (plain sh syntax).

if [ -z "${WAYLAND_DISPLAY:-}" ] && [ -z "${DISPLAY:-}" ] &&
   [ "$(id -u)" != 0 ] && [ "$(tty 2>/dev/null)" = /dev/tty1 ] &&
   command -v labwc >/dev/null 2>&1; then
  # Keyboard layout chosen at install time (/etc/default/keyboard).
  if [ -r /etc/default/keyboard ]; then
    # shellcheck source=/dev/null
    . /etc/default/keyboard
    [ -z "${XKBLAYOUT:-}" ]  || export XKB_DEFAULT_LAYOUT="$XKBLAYOUT"
    [ -z "${XKBMODEL:-}" ]   || export XKB_DEFAULT_MODEL="$XKBMODEL"
    [ -z "${XKBVARIANT:-}" ] || export XKB_DEFAULT_VARIANT="$XKBVARIANT"
    [ -z "${XKBOPTIONS:-}" ] || export XKB_DEFAULT_OPTIONS="$XKBOPTIONS"
  fi
  export XDG_SESSION_TYPE=wayland
  # Where programs look for menu entries and icons. When this is not set, the
  # standard order is the same, but the rail then looks in /usr/share first
  # and shows Debian's entries and icons where this system has its own.
  export XDG_DATA_DIRS="${XDG_DATA_DIRS:-/usr/local/share:/usr/share}"
  export XDG_CURRENT_DESKTOP=labwc:wlroots
  # Messages from the desktop go to the system journal (journalctl -t labwc).
  exec systemd-cat -t labwc labwc
fi
