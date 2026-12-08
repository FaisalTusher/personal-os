# Personal OS

A small, hardened PC operating system based on Debian 13 ("trixie"). It runs
Linux apps directly, and is designed to open Windows apps (Wine), Mac
command-line tools (Darling) and Android apps (Waydroid) from one desktop. It
targets 4 GB of RAM, installs on any 64-bit PC (with the Mac limits below), and
every optional part is a module you can leave out or add. iPhone and iPad apps
cannot run; the Android or web version of the same app is the alternative.

The design is written down in the project's blueprint, a separate private
document that is not part of this repository.

**Read [SECURITY.md](SECURITY.md) before trusting any of it.** It says what is
hardened, how to check it, and what is not covered.

## Status (8 December 2026)

| Part | State |
|---|---|
| Launcher (`open-app`, `cmd`, `mac`, `android`) | Written. 109 checks pass, using stand-ins for Wine, Darling and Waydroid. The real programs have not been tried. |
| Windows-program sandbox | Written. 102 checks pass with the real sandbox program (bubblewrap). Not tried with Wine itself. |
| Security settings, audit tool and image scripts | Written. 617 checks pass, on made-up file trees and with stand-ins for live-build. |
| Desktop settings (labwc, panel, launcher, lock screen) | Run once with the real programs on Ubuntu 24.04, without a screen: they start, the panel draws, no settings errors. Not yet seen on Debian 13 or on real hardware. |
| Google Chrome add-on (`personal-os-add-chrome`) | Written. 203 checks pass with stand-ins. Also run for real once on Ubuntu 24.04: it installed Chrome from Google's server, its own check passed, the update rule matched, Chrome started, and it removed everything again. Not yet run on a Personal OS image. |
| Build script | The steps around live-build are tested with stand-ins. The real `live-build` run has **never been run**. |
| Cloud-build recipe (GitHub Actions) | Written and checked against safety rules. **Never run.** |
| **The ISO** | **Never built, never booted.** The computer this was written on cannot reach Debian's servers. |
| Installer (Calamares) | In the package list, with a launcher and two settings files of our own (tested with stand-ins; the reason for the launcher was checked with the real desktop programs). **The installer itself has never run.** Its windows still say "Debian". |
| Wine, Darling, Waydroid modules | Not in the base image yet (later milestones). |
| Windows/macOS helper that writes the USB stick | Not written yet. |
| Branding (splash, wallpaper, theme) | Not created yet. |

Nothing here has been seen on a running Personal OS. The first real build is
the first real test, and it may fail in ways the tests could not predict.

## What is in this folder

```
launcher/       open-app, the Windows-program sandbox, command wrappers, and their tests
image/          live-build configuration, build.sh, run-vm.sh, verify-iso.sh, check-packages.sh
security/       audit tool, first-start hardening, and their tests
.github/        the cloud-build recipe (workflows/build-iso.yml)
SECURITY.md     what is hardened, how to check it, what is not covered
```

## Build the image

Two routes. Both end with an ISO file and a `SHA256SUMS` file.

### Route A: a Debian 13 virtual machine

The build needs a real Debian 13 computer, as administrator, with about 20 GB
of free disk space and internet access. On a Windows PC, use a Debian 13
virtual machine (VirtualBox, VMware Workstation Player or Hyper-V). WSL has not
been tried. The build time has not been measured.

1. Install Debian 13 in the virtual machine and give it 4 GB of RAM or more.
2. Copy this folder into it. Do not edit the scripts in Notepad and save them:
   Windows line endings break shell scripts.
3. Install the tools:

   ```sh
   sudo apt update
   sudo apt install live-build debootstrap squashfs-tools xorriso mtools dosfstools \
     syslinux syslinux-utils isolinux grub-efi-amd64-bin grub-pc-bin gnupg \
     ca-certificates bubblewrap sbsigntool
   ```

4. Run the tests (see below), then build:

   ```sh
   sudo sh image/build.sh
   ```

   The build first checks that every package name exists and stops in seconds
   if one does not. If it says the package index is empty, run `sudo apt update`.
   The finished ISO, `SHA256SUMS` and (if you set `SIGNING_KEY`) a signature go
   into `dist/`. The build ends by running `image/verify-iso.sh`, which checks
   the checksum, the signature, the boot files and runs the security audit on
   the file system inside the ISO. If a step fails, the log is `build/build.log`.
5. Copy the ISO and `SHA256SUMS` out of the virtual machine (shared folder or `scp`).

### Route B: build in the cloud, no Debian computer needed

You need a free GitHub account. The recipe `.github/workflows/build-iso.yml`
builds the ISO on GitHub's computers, inside a Debian 13 container. It has never
run, so expect to fix something on the first try.

1. On github.com, create a new **public** repository (for example `personal-os`).
   Public, because a free private repository has only 500 MB of storage for
   build results and the ISO will probably be bigger, so the upload at the end
   would fail. Nothing in these files is secret, and only you (and people you
   give write access) can start the build. A private repository works if your
   GitHub plan has enough storage for results.
2. Unzip this project on your PC. In the new repository choose Add file, then
   Upload files, and drag in everything that is *inside* the unzipped
   `personal-os` folder (not the folder itself), so that `.github` and `image`
   end up at the top level. Choose Commit changes.
3. Open the Actions tab, choose **Build Personal OS ISO**, then Run workflow.
   (Pushing to a branch named `build-iso` starts the same build with the
   default choices; nothing else does.)
   You can type extra packages first (see below). GitHub gives each account a
   monthly allowance of free build minutes; the build time has not been measured.
4. When the run turns green, open it and download **personal-os-iso** at the
   bottom: a zip holding the ISO and `SHA256SUMS`. Compare the ISO with the line
   shown on the run page (see SECURITY.md for the PowerShell command), then
   write it to a USB stick.
5. If the run turns red, download **build-log** from the same page. It shows
   what went wrong.

### Options

Pass them through `sudo` with `env`, because `sudo` drops your environment:

```sh
sudo env WITH_BROWSER=0 EXTRA_PACKAGES="bluez libspa-0.2-bluetooth" sh image/build.sh
```

| Variable | Meaning |
|---|---|
| `EXTRA_PACKAGES="a b"` | more Debian packages in the image (plain names only; see "Adding things" below) |
| `WITH_BROWSER=0` | leave out the web browser (default: Chromium is included) |
| `KEEP_DOCS=1` | keep manual pages and package documentation (default: removed to save space) |
| `DEBIAN_SNAPSHOT=20261201T000000Z` | build from snapshot.debian.org, so the same package versions can be fetched again |
| `SIGNING_KEY=KEYID` | sign `SHA256SUMS` with this GnuPG key |
| `EXTRA_APPEND="..."` | extra words for the live boot command line |
| `WORK=DIR`, `OUT=DIR` | work folder (default `build/`) and output folder (default `dist/`) |

Also `--clean` (start from an empty work folder), `--no-verify`, `--stage-only`
(write the live-build configuration and stop; needs no root and no network).
In the cloud route, the Run workflow page has a box for `EXTRA_PACKAGES` and a
tick box for the browser (`WITH_BROWSER`).

### Adding things (`EXTRA_PACKAGES`)

Any Debian package can be added to an image without editing the package lists.
The build checks every name before it starts, so a wrong name stops it in
seconds. Some common additions:

| You want | Add |
|---|---|
| Bluetooth mice, keyboards and headphones | `bluez libspa-0.2-bluetooth` |
| Firmware updates from the PC's maker, including new Secure Boot certificates (`fwupdmgr update`) | `fwupd` |
| Chinese, Japanese and Korean fonts (large, about 90 MB installed) | `fonts-noto-cjk` |

Bluetooth is left out by default because it adds attack surface; with it, pair
a device in a terminal with `bluetoothctl` (`power on`, `scan on`, then `pair`,
`trust` and `connect` followed by the device's address). Packages you add are
not reviewed by Personal OS, and `verify-iso.sh` reports a `FAIL` if one is a
network service that Personal OS forbids (see SECURITY.md).
You can also install packages in a running system with `sudo apt install ...`.

## Try it, safest order

1. **In a virtual machine first**, with 4 GB of RAM and Secure Boot on:

   ```sh
   sh image/run-vm.sh dist/personal-os-YYYYMMDD-amd64.iso
   ```

   (needs `qemu-system-x86` and `ovmf`; `--dry-run` prints the command). On a
   Windows PC you can instead boot the ISO in the virtual machine program you
   already use, with UEFI turned on and 4 GB of RAM. Then, inside it, run
   `sudo personal-os-audit`. The one warning you should see is that the live
   session allows `sudo` without a password. Anything marked `FAIL` is a bug.
2. **On the Windows PC, from a USB stick, without installing.** Check the
   ISO's checksum (see SECURITY.md), then write it to a USB stick with Rufus. If
   Rufus asks, choose **DD Image mode**. Keep **Secure Boot on**. If the PC
   then refuses to start the stick: Microsoft's 2011 Secure Boot certificates
   ran out in June 2026 and were replaced by 2023 ones, and it is not confirmed
   which of them signs Debian 13's boot loader. First install all Windows and
   firmware (BIOS) updates and try again. Only as a last resort switch Secure
   Boot off for the test and back on afterwards; **have your BitLocker recovery
   key ready first**, because Windows may ask for it after that change. Start the
   PC from the stick (hold Shift while choosing Restart in Windows, then "Use a
   device"). Open Chromium, check the memory use with several tabs
   (`free -m`), and run `sudo personal-os-audit`.
3. **Installing next to Windows comes last.** Before you change any disk:
   - Back up what matters, and find your **BitLocker recovery key** (it is in
     your Microsoft account). Changing boot settings can make Windows ask for it.
   - If BitLocker is on, suspend or turn it off from inside Windows first.
   - Turn off Windows **Fast Startup**, and shrink the Windows partition from
     inside Windows (Disk Management) rather than from the installer.
   - The installer (Calamares) is untested. Test it in the virtual machine
     before you let it near a real disk.
   - Start it from the desktop: right-click the background and choose
     **Install Personal OS**. It works without a network connection. With one,
     a PC that starts in old BIOS mode also gets the package that keeps its
     boot loader updated.
   - Choose your keyboard layout in the installer before you type a password.
     The same layout is then used at the login prompt and, with disk
     encryption, at the password prompt when the PC starts.

**Live session login:** the account is `user` and the password is `live`. You
are logged in automatically and `sudo` asks for nothing, but the screen locks
after 5 minutes without input and then asks for `live`.

## What works on which hardware

- **Wi-Fi and sound firmware** for Intel, Realtek, Atheros, Broadcom and
  MediaTek Wi-Fi, and Intel sound ("Sound Open Firmware"), plus Intel and AMD
  graphics firmware and CPU updates, are included. Other devices may need more
  `firmware-*` packages (add them with `EXTRA_PACKAGES`).
- **Graphics:** Intel and AMD use the included open drivers. NVIDIA cards use the
  open `nouveau` driver, which may be slow for games and video; NVIDIA's own
  driver is not included.
- **Bluetooth:** not included (see "Adding things").
- **Languages:** the fonts in the image cover most of the world's scripts
  (Bengali, Hindi, Arabic and many more). Chinese, Japanese and Korean show
  empty boxes until you add their fonts (see "Adding things"). You choose a keyboard layout at install,
  but phonetic input tools (for Bengali or Chinese, say) are not included.
- **Intel Macs with Apple's T2 chip (2017 to 2020 models) are not supported
  yet.** Their keyboard, trackpad and audio need a patched kernel from the
  t2linux project, which Debian's kernel does not have; using it would be a
  security trade-off and needs a Mac to test on. Older Intel Macs are untested,
  and some Broadcom Wi-Fi chips in them need a driver that Debian only offers in
  its non-free area, which this image does not turn on (use a cable or a USB
  Wi-Fi adapter for now).

## Run the tests

```sh
sh security/tests/run-tests.sh        # audit, first-start step, build script, image checks, config syntax, cloud recipe rules
sh launcher/tests/run-tests.sh        # launcher, wrappers, hostile file names, root refusal
sh launcher/tests/sandbox-tests.sh    # the sandbox, with real bubblewrap
sh launcher/tests/chrome-tests.sh     # the Google Chrome add-on, with real gpg
```

Each ends with a line like `617 passed, 0 failed`. A check whose tool is not
installed is skipped, so counts differ a little between computers (the
firewall-syntax check needs administrator rights, and the build-refusal test is
skipped on a Debian computer running as root, so the real build never starts by
accident). Tools the tests use when present: `bubblewrap`, `python3` (with
PyYAML for the cloud recipe rules), `xmllint` (`libxml2-utils`),
`desktop-file-validate` (`desktop-file-utils`), `visudo` (`sudo`), `nft`
(`nftables`), `xorriso`, `squashfs-tools`, `gpg`, `systemd-analyze`,
`qemu-system-x86_64`. All shell scripts are POSIX shell and pass `shellcheck`.

## The launcher

```sh
open-app [--detect] [--dry-run] [--force] [--share DIR] [--no-sandbox] FILE
cmd        # Windows Command Prompt (Wine), in the sandbox
mac        # Mac-style shell (Darling)
android    # shell in the Android container (Waydroid)
```

`open-app` picks the layer from the file type: Linux programs run directly,
Windows programs (`.exe`, `.msi`, `.bat`) go to Wine inside the sandbox, Mac
and Android files go to their layers. `--share DIR` lets a Windows program use
one more folder (for example an installer that needs the files next to it);
`--no-sandbox` switches the protection off. `--share` refuses wide folders such
as your whole home folder. `open-app` and `cmd` refuse to run as root.

Exit codes: 0 done, 2 bad usage or missing file, 3 layer not installed, 4 file
type not supported yet, 5 not enough free memory (or the Android container did
not start), 6 refused to run as root.

## Customizing

Today, customizing means choosing build options (above) or editing files in
`image/config/` and rebuilding: package lists (`package-lists/*.list.chroot`),
settings files (`includes.chroot/`), build hooks (`hooks/live/`), and
`image/settings.sh` (names, mirrors, kernel options). The module system for
Wine, Darling and Waydroid comes in later milestones.

**Google Chrome** is an add-on for the running system, not part of the image:
`sudo personal-os-add-chrome` shows what it will change, checks Google's
signing key against a fingerprint written into the program, adds Google's
package source and installs Chrome (about 150 MB to download, 470 MB on disk).
`personal-os-add-chrome --check` looks it over, `--remove` undoes it. Run it on
the installed system, not in the live session. It has passed its tests and
one real run on Ubuntu 24.04, but has not yet run on a Personal OS image. SECURITY.md lists
the security choices and where to change each one.

## Licence

No licence has been chosen for this project's own files yet; that is your
decision as the owner. Debian's packages keep their own licences.
