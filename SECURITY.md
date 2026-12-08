# Security

Personal OS is **hardened and checkable. It is not "fully secure"**, and no
operating system can honestly be called that. This file says what is set, how
to check each setting, and what is *not* covered, so nobody has to guess.

## Status (8 December 2026)

| Part | State |
|---|---|
| Settings, scripts, the audit tool and the build steps around live-build | Written and tested on made-up file trees and with stand-ins for live-build: 617 checks (615 as a normal user). |
| Google Chrome add-on | 203 checks with stand-ins for apt and the download and a real gpg, including eight where a safeguard is broken on purpose to prove the tests notice. Also run once for real on Ubuntu 24.04 (apt 2.7): install from Google's server, its own check, the real update tool matching the rule to Chrome and to nothing else, a start of Chrome, and removal. **Not yet run on Debian 13, whose apt checks signatures with a different program.** |
| Windows-program sandbox | Tested with the real sandbox program (bubblewrap) on an ordinary Linux computer, once as administrator and once as a normal user: 102 checks. **Not yet tried with Wine itself.** |
| Launcher (`open-app`, `cmd`) | 109 checks, including hostile file names. The commands that start Wine, Darling and Waydroid were run only against stand-ins. |
| Cloud-build recipe (GitHub Actions) | Written. The tests check its safety rules, and 11 deliberate breaks of those rules are caught. **Never run.** |
| **The image (ISO)** | **Never built and never booted.** The computer this was written on could not reach Debian's servers. Everything below is configuration plus tests; none of it has been seen on a running Personal OS. |
| Secure Boot, installer, disk encryption, the first-start step on an installed system | Not run yet. |

Rule for the first real build: `image/verify-iso.sh` must pass on the ISO, and
`personal-os-audit` must pass on the booted system, before any claim in this
file is trusted.

## What it is designed against

Personal OS is meant for one person using their own PC at home, at work or on
public Wi-Fi, who browses the web and runs some downloaded programs.

It tries to stop:

1. **Attacks over the network.** Nothing listens for connections, the firewall
   drops anything that was not asked for, and no network services are installed.
2. **Downloaded Windows programs reading your files.** They start in a sandbox
   that shows them only their own Windows drive and folders you share.
3. **Common memory-bug attacks and information leaks** (kernel and boot options).
4. **Old, unpatched software.** Security updates install by themselves.
5. **A tampered download.** Checksum, optional signature, signed packages.
6. **Someone using a computer you left unlocked.** The screen locks after
   5 minutes, and `sudo` asks for the password again after 5 minutes.

It does **not** try to stop: a well-funded attacker aimed at you in particular;
someone who holds your computer long enough to change its unencrypted boot
files or plug in hardware; malicious firmware; a compromised build computer or
a compromised Debian archive; a program that attacks the kernel from inside the
sandbox; or you typing your password into a convincing fake page.

## What is set, and how each part is checked

`personal-os-audit` prints one line per check, labelled with the id in the
second column below.

| Area | What is set | Audit id | Where |
|---|---|---|---|
| Boot | Debian's signed boot loader (`shim-signed`, `grub-efi-amd64-signed`) so Secure Boot can stay on. Kernel options: `apparmor=1 security=apparmor init_on_alloc=1 slab_nomerge page_alloc.shuffle=1 randomize_kstack_offset=on vsyscall=none`. Options that switch protections off (for example `mitigations=off`, `nokaslr`, `apparmor=0`) fail the audit. | BOOT, PACKAGES, RUNTIME | `image/settings.sh`, written into `/etc/default/grub.d/50-personal-os.cfg` |
| Kernel | Hidden kernel addresses, restricted `dmesg`, `perf`, `ptrace` and `kexec`, no magic SysRq key, no unprivileged BPF, `io_uring` off, safer links and temporary files, no core dumps, stricter network settings (no redirects, no source routing, reverse-path check, SYN cookies). | SYSCTL | `/etc/sysctl.d/90-personal-os-hardening.conf` |
| Rare kernel modules | `dccp sctp rds tipc ax25 netrom rose cramfs freevxfs jffs2 hfs` and FireWire (`firewire-core firewire-ohci firewire-sbp2`) cannot be loaded. | MODULES | `/etc/modprobe.d/personal-os-hardening.conf` |
| Firewall | nftables table `personal_os`. Incoming traffic is dropped unless it is a reply to something this computer started, a DHCP answer, the few IPv6 messages that need to get through, or a ping (limited to 10 a second). The Android container may ask the host for DNS and an address, nothing else. **Outgoing traffic is not filtered.** | FIREWALL | `/etc/nftables.conf` |
| No network services | Not installed: SSH, telnet, rsh, Avahi, printing (CUPS), rpcbind, NFS, Samba, FTP, web servers, mail servers. Not enabled either. | PACKAGES, SERVICES, LISTEN | `image/config/package-lists/`, build hook `5200` |
| Network privacy | Wi-Fi scans and connections use made-up hardware addresses (a stable one per network); IPv6 uses temporary addresses. | NETWORK | `/etc/NetworkManager/conf.d/90-personal-os.conf` |
| Updates | Security updates install by themselves, nothing else does, and the computer never restarts on its own. apt refuses unsigned packages and no package source may skip the signature check. The installed system uses `https` mirrors. | APT, UPDATES | `/etc/apt/apt.conf.d/` |
| Accounts | The root password is locked when the image is built and again on the first start of an installed system (once a normal user can use `sudo`). No empty passwords, one account with user id 0. `sudo` gives each program its own terminal, asks again after 5 minutes and allows 3 password tries. | ACCOUNTS, SUDO | build hook `5300`, `personal-os-firstboot-harden`, `/etc/sudoers.d/10-personal-os` |
| Core dumps | Limited to zero size, and the kernel does not write them. | COREDUMP, SYSCTL | `/etc/security/limits.d/`, sysctl file |
| Privileged programs | Any set-user-id or set-group-id program that is not on the usual list is flagged. | SUID | `personal-os-audit` |
| Running system | AppArmor is active, Secure Boot state, kernel lockdown state, listening ports, live kernel values, and whether the system disk is encrypted (a warning if not). | RUNTIME, LISTEN, SYSCTL, DISK | `personal-os-audit` on a running system |
| Administrator rights | No polkit rule gives out administrator rights without a password (the live session's own rule is expected there, and a failure anywhere else; the first start of an installed system deletes it). The live session's passwordless sudo rule is a failure on an installed system. The installer asks for an account password of at least 8 characters. | POLKIT, SUDO | audit, first-start step, tests |
| Who may change the settings | The sudo rules, the firewall file, the kernel settings, the update settings, the launcher and audit programs and the session start-up script can be changed only by the administrator; `/etc/shadow` is not readable by everyone; nothing under `/etc` or `/usr` is writable by everyone. | PERMS | audit, tests |
| What updates by itself | Only Debian's security archive (and Google's source, if you add Chrome). Any other origin that has been added is shown. The timers that start the updates must be switched on. A package source may not be marked as allowed to be unsigned in any spelling, and apt must check which https server it talks to. | UPDATES, APT | audit, tests (the reading of apt's files is compared with apt's own) |
| Desktop | No graphical login screen (one less program to attack): the desktop starts when you log in on the first text console. The screen locks after 5 minutes without input. | not audited | `/etc/profile.d/personal-os-session.sh`, `~/.config/labwc/autostart` |
| Windows programs | Start inside `personal-os-sandbox` (see below). The launcher refuses to run as root, and a file name can never be run as a command. | tests | `launcher/` |
| Download and build | Packages come from Debian over signed apt. Each image gets SHA-256 checksums and, if the builder sets `SIGNING_KEY`, a GnuPG signature. The build runs only on Debian 13. `verify-iso.sh` checks the result. | `verify-iso.sh` | `image/build.sh`, `image/verify-iso.sh` |
| Extra packages | `EXTRA_PACKAGES` accepts plain package names only (lower-case letters, digits, `+`, `-`, `.`), and the build checks each one against Debian's package list before it starts. The packages themselves are **not reviewed**; `verify-iso.sh` still fails an image that contains one of the forbidden network services above. | PACKAGES, SERVICES | `image/build.sh`, `image/check-packages.sh` |
| Cloud build | The recipe can only be started by a person, can only read the repository, uses no secrets and only GitHub's own actions, and hands what you type to the build as environment variables, never inside a script. It runs inside a Debian 13 container, so the build still happens on Debian 13. | tests | `.github/workflows/build-iso.yml`, `security/tests/check-workflow.py` |

### The sandbox

`personal-os-sandbox` uses bubblewrap. A program started in it sees the system
programs and libraries (read-only), a private empty temporary folder, its own
Windows drive, and the folders you share with `--share`. It does not see the
rest of your home folder, other users' files, the system's settings and logs,
other running programs, the desktop message bus or your environment variables.
It refuses to share `/`, `/etc`, `/usr`, `/home`, your whole home folder and
other wide folders. It also refuses the hidden folders of your home folder
(`.config`, `.ssh`, `.local` and the like) and the desktop session's folder: a
program that may change those can plant a start-up file or talk to the desktop,
and so get out for good. `--no-network` cuts off the network.

With a Windows drive, only one sandbox may use the drive at a time (a second
copy of Wine's background service would overwrite the first one's settings),
and the sandbox stays until every Windows program in it has ended, so that a
program started by an installer or launcher is not cut off and Wine can save
its settings.

What it does **not** stop: see "Not covered" below.

## How to check

```sh
# On the build computer (no ISO needed). Each ends with "N passed, 0 failed".
sh security/tests/run-tests.sh        # 617 checks (615 for a normal user: the firewall-syntax check needs administrator rights)
sh launcher/tests/run-tests.sh        # 109 checks
sh launcher/tests/sandbox-tests.sh    # 102 checks, needs bubblewrap
sh launcher/tests/chrome-tests.sh     # 203 checks, needs gpg
python3 -I security/tests/check-workflow.py .github/workflows/build-iso.yml   # prints nothing when the cloud recipe's rules hold (needs PyYAML)

# The finished ISO (build.sh does this by itself unless you pass --no-verify):
sudo sh image/verify-iso.sh dist/personal-os-YYYYMMDD-amd64.iso

# A running system, live or installed:
sudo personal-os-audit                       # every check
sudo personal-os-audit -q                    # only FAIL and WARN lines, then a summary
sudo personal-os-audit | grep ' FIREWALL '   # one area (ids in the table above)
```

Levels: `PASS` as promised; `FAIL` a promised setting is missing or wrong;
`WARN` worth a look but not a broken promise; `SKIP` cannot be checked here.
Exit status: 0 if there is no `FAIL`, 1 if there is at least one, 2 for wrong usage.
An installed system writes its first report to `/var/log/personal-os-audit.log`.

**Before writing a USB stick**, check the download. Secure Boot does not check
the files on the stick itself.

On Linux (or in a Linux virtual machine):

```sh
sha256sum -c SHA256SUMS
gpg --verify SHA256SUMS.asc SHA256SUMS    # only if the builder signed it, with a key you got from a trusted place
```

On Windows, in PowerShell (compare the printed value with the line for the ISO in `SHA256SUMS`):

```powershell
Get-FileHash .\personal-os-YYYYMMDD-amd64.iso -Algorithm SHA256
```

## Not covered, and what is unverified

1. **The whole image is untested.** Never built, never booted, no Secure Boot
   test. No Debian package index was reachable where this was written, so apt
   has never confirmed the names in the package lists. The build now checks
   every name before it starts and stops if one is missing, but that check has
   only run against stand-ins. The names added later (the two firmware
   packages, and the add-on examples in the README) were checked by hand
   against Debian's package web pages, which is weaker.
2. **The sandbox limits files, not the rest.** The kernel is shared (a kernel
   bug can let a program out, and there is no system-call filter yet). On X11,
   Windows programs can watch the keys typed into other X11 programs and see
   their windows. The network is shared unless you ask otherwise. Hardware
   details can be read. A program can damage its own Windows drive and the
   folders you share. **Wine is not a security boundary.**
3. **Mac and Android layers are not sandboxed by this work.** Darling and
   Waydroid each need their own review. Treat Android apps like apps you
   installed on a phone from outside the store.
4. **Waydroid comes from a third-party package source**, because Debian 13
   does not package it. That is a trust decision (see the blueprint's open
   decisions). Whether Debian's kernel has the `binder` module is not confirmed;
   under Secure Boot a self-built module needs signing, because the kernel's
   lockdown mode refuses unsigned ones.
5. **Secure Boot does not check the live USB stick's own files** (the start-up
   image and the file system). Check the ISO's checksum and signature.
6. **`/boot` of an installed system is not encrypted**, so someone holding the
   computer can change it. The installer offers disk encryption for the rest;
   that has not been tried. Calamares has not been run, and it is unverified
   that it works in this desktop (there is no display manager).
7. **The live session is for trying, not for private work.** It logs in by
   itself as `user` with the password `live`, and `sudo` needs no password,
   because that is how Debian's live system works. The password is public (it
   is the same on every Debian live system), so the 5-minute screen lock keeps
   out a passer-by, not someone who knows Debian. The audit shows a `WARN` for
   this. An installed system removes the automatic login and the passwordless
   `sudo` on its first start.
8. **Not present:** filtering of outgoing traffic, a password-strength rule,
   intrusion detection, file-change monitoring. Ping is answered (limited).
   Unprivileged user namespaces stay on, because the sandbox and Chromium need
   them, which gives the kernel more to defend. AppArmor is on with the
   profiles Debian ships; Personal OS adds none of its own yet.
9. **Google Chrome is a second party to trust.** `personal-os-add-chrome`
   accepts Google's key only if its fingerprint matches the one written into
   the program, limits Google's source to that key, and lets Chrome update by
   itself. After that, whoever holds Google's key can put programs on the
   computer at every update, and later key changes arrive through Chrome's own
   package. The audit shows a WARN line for the extra signer on purpose.
   Chrome brings a small set-user-id helper (`chrome-sandbox`), which the audit
   lists as known. If a Chrome update ever needs a newer Debian library that is
   not a security update, the automatic update skips it;
   `personal-os-add-chrome --check` then shows a newer version waiting. The
   add-on ran once for real on Ubuntu 24.04; it has not run on Debian 13, and
   Chrome has not been started on Personal OS.
10. **Builds are not bit-for-bit reproducible.** `DEBIAN_SNAPSHOT` fixes which
    package versions go in, nothing more. Downloads during the build use plain
    `http` (apt still checks every signature, but others on the network can
    see what is fetched and could hold back updates).
11. **Closed-source firmware and CPU microcode** from Debian's non-free-firmware
    area are included, because many Wi-Fi, Bluetooth and sound chips need them
    (Intel, Realtek, Atheros, Broadcom and MediaTek Wi-Fi; Intel "Sound Open
    Firmware"; Intel and AMD graphics) and CPU security fixes arrive that way.
    You cannot inspect it.
12. **Parts of the audit that read a running kernel** (`RUNTIME`, `LISTEN`, live
    `SYSCTL`) were tested with stand-ins only. So were the desktop pieces: the
    screen lock (`swaylock` and its login service), the start of the desktop
    without a login screen, and the installer in that setting.
13. **Extra packages are not reviewed.** `EXTRA_PACKAGES` (and `apt install` on a
    running system) can add anything in Debian. The audit still fails an image
    that contains a forbidden network service, but it does not judge other
    software. Bluetooth is left out by default because a radio that strangers
    nearby can talk to is more to defend; the README shows how to add it.
14. **A cloud build adds parties you must trust**: GitHub's computers, the
    `debian:trixie` container image from Docker's registry, and two GitHub
    actions (`actions/checkout`, `actions/upload-artifact`) that are named by
    version tag, not pinned to an exact commit. The recipe starts only when
    someone with write access presses the button or pushes to the branch
    `build-iso`, can only read the repository and holds no secrets, so it
    cannot sign the image. The checksum on the run page comes from the same run
    as the ISO: it shows the download is undamaged, **not** that the build was
    honest. The container runs with extra privileges because live-build needs
    them. It has never run. The repository is public by default (a free private
    one has too little storage for the ISO), so anyone can read the files and
    download the ISO from the run page; nothing in them is secret.
15. **Secure Boot certificates changed in 2026.** Microsoft's 2011 certificates
    ran out in June 2026 and 2023 ones replaced them. It is not confirmed here
    which of them signs the boot loader in Debian 13, so a PC that trusts only
    one set may refuse the stick until its firmware is updated. Switching
    Secure Boot off to get around that removes this protection and can make
    Windows ask for the BitLocker recovery key.
16. **The installer runs as administrator with a window on your desktop.**
    While it is open, the administrator account may connect to the desktop's
    X11 helper (`xhost +si:localuser:root`, the same thing Debian's own
    launcher does); the permission is taken back when the installer closes.
    The installer comes from Debian with two changes of ours: it keeps the
    https package sources of the image instead of writing plain-http ones with
    backports, and it removes the live tools and itself one name at a time, so
    an installation without a network connection does not fail. The build stops
    if a Debian update moves those two files. On a PC that starts in old BIOS
    mode and is installed without a network connection, the boot loader works
    but the package that refreshes it on updates (`grub-pc`) is not installed.
    All of this is read from Debian's packages, not seen running.
17. **Hardware limits.** Intel Macs with Apple's T2 chip (2017 to 2020 models)
    are not supported: Debian's kernel lacks the drivers for their keyboard,
    trackpad and audio, and the community patches for them (the t2linux
    project) have not been reviewed or tried here. Older Macs may need
    Broadcom Wi-Fi drivers from Debian's non-free area, which is not turned on.
    NVIDIA graphics use the open `nouveau` driver. The fonts in the image
    cover most scripts, but Chinese, Japanese and Korean show as empty boxes
    until you add their fonts.

How well the tests catch mistakes: during development, deliberate mistakes were
put into the scripts one at a time and the tests had to fail each time: 14 in
the audit and first-start tools, about ten in the sandbox, and 18 in the build
script, the package check and the firmware list. One test that could not fail
was found and fixed on the way, and all 18 were caught after that. The cloud
recipe's rules have 11 such breaks built into the test suite. The first three
sets were one-time checks done by hand and are not part of the repository.

## Decisions you may change

| Choice | Now | To change it |
|---|---|---|
| Browser | Chromium from Debian | Replace `chromium` in `image/config/package-lists/browser.list.chroot`, or build with `WITH_BROWSER=0` |
| Wi-Fi hardware address | One stable made-up address per network | Set `random` instead of `stable` in the NetworkManager file |
| Ping | Answered, limited to 10 a second | Delete the two `echo-request` lines in `nftables.conf` |
| A blocked kernel module or file system | Blocked | Delete its line in `personal-os-hardening.conf` and restart |
| Screen lock | After 5 minutes | Edit `~/.config/labwc/autostart` |
| Automatic updates | Security archive only | Edit `52personal-os-unattended` |
| Documentation and manual pages | Left out to save space | Build with `KEEP_DOCS=1` |
| Bluetooth | Not installed | Build with `EXTRA_PACKAGES="bluez libspa-0.2-bluetooth"` (README, "Adding things") |
| Fonts | Most of the world's scripts (`fonts-noto-core`), not Chinese, Japanese, Korean | Build with `EXTRA_PACKAGES="fonts-noto-cjk"`, or delete `fonts-noto-core` from the package list for a smaller image |
| Account password in the installer | At least 8 characters | `image/config/includes.chroot/etc/calamares/modules/users.conf` |
| Installing a `.deb` file | Never by double-click; `open-app FILE.deb` in a terminal asks for the administrator password | `launcher/data/personal-os-open.desktop` |
| Any other package | Not installed | Build with `EXTRA_PACKAGES="name ..."`; the package is not reviewed (item 13 above) |

## Reporting a problem

There is no security contact or disclosure process yet. Before Personal OS is
shared with anyone else, this section needs a real address and a promise about
response times.
