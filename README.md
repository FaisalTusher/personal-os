# Personal OS

A small, hardened PC operating system based on Debian 13 ("trixie"). It runs
Linux apps directly and Windows apps through Wine, and is designed to open
Android apps (Waydroid) and Mac command-line tools (Darling) from the same
desktop. Each kind of app is a switch in Settings: off until you turn it on,
with a warning first when a kind needs more memory than the PC comfortably
has. It targets 4 GB of RAM, installs on any 64-bit PC (with the Mac limits
below), and every optional part can be left out or changed. iPhone and iPad
apps cannot run on any PC; the Android or web version of the same app is the
alternative. No system runs every program of another one: see "Kinds of apps".

The design is written down in the project's blueprint, a separate private
document that is not part of this repository.

**Read [SECURITY.md](SECURITY.md) before trusting any of it.** It says what is
hardened, how to check it, and what is not covered.

## Status (9 December 2026)

The image is built in the cloud, and every build is then started in a virtual
PC and installed there by a test that reads the screen and clicks like a
person (`image/boot-test.py`; see "What the cloud build tests" below). **It has
not been started on a real computer yet.**

| Part | State |
|---|---|
| **The ISO** | Built on GitHub's computers from this repository, about 940 MB. `image/verify-iso.sh` passes on it (checksum, boot files, the audit of the file system inside). |
| Starting from the ISO (live session) | Seen in the virtual PC, 4 GB of memory: starts with UEFI and Secure Boot switched on (kernel lockdown active) and with an old-style BIOS; the boot menu says Personal OS and a start-up picture shows instead of text; the desktop is there 22 to 25 seconds after switching on; about 465 MB of memory in use with a terminal open; `personal-os-audit` reports no failure; the update servers answer; Chromium shows a page; a program in the sandbox cannot see the home folder. |
| Installer (Calamares) | Seen in the virtual PC with the default answers and "Erase disk" on an empty 24 GB disk: the installation takes about two minutes and the PC restarts from the disk with Secure Boot on. On that installed system the live user, the automatic login, the passwordless `sudo` and the installer are gone, the root password is locked, the audit reports no failure (one warning: the disk is not encrypted), 2.1 GB of the disk is used and about 500 MB of memory. A program that asks for administrator rights gets the password window, and the screen lock locks with its shortcut, stays shut for a wrong password and opens for the right one. **Not tried:** installing next to Windows, manual partitioning, disk encryption. |
| Start-up picture and login screen | Seen in the virtual PC: an installed system shows the Personal OS picture from the first moment and then its own login screen. The test types a wrong password (refused, and the screen says so), then the right one, and the desktop is there five seconds later. If the login screen cannot start, a text login takes its place. The firmware's own list of boot entries still says "debian": Debian's signed boot loader looks for its files under that name. The boot menu of an installed system is hidden (hold Shift to see it); its entry reads "Personal OS GNU/Linux". |
| Desktop ("Dawn": the rail at the left, launcher, wallpaper, window theme, lock screen, icons) | Seen on the image in the virtual PC; the test prints pictures of it into the build log. |
| Settings (Apps, Virtual PCs, Network, Sound and screen, Look, About) | Seen on the installed system in the virtual PC (pictures in the build log; the Virtual PCs page too: it was opened while a virtual PC ran and listed that one as running, with its Shut down and Switch off buttons, and another as stopped, with Start and Delete; on the busy test computer its window needed more than 3 seconds to appear, and the same page has 34 more checks on a made-up screen). The test joined a Wi-Fi network with a password through the Network page and the password window; that network was made with the kernel's test radios, not a real Wi-Fi card. The password ended up in a file only the administrator can read, and none was left behind elsewhere. The switches for Windows apps and for Android apps were clicked by the test, each to the end: the question (for Android with the warning about memory), the password window, the set-up. The pages Sound and screen, Look and About were only looked at. |
| Windows apps (Wine) | Tried for real on the installed system in the virtual PC: turning them on took 33 to 50 seconds (275 packages, 405 MB to download, 2.1 GB on the disk, plus 1.4 GB for each person's Windows drive; the .NET runtime from Wine's makers adds 85 MB to the download and, in the Windows drive of each person who opens a .NET program, 0.3 GB), a 64-bit and a 32-bit Windows program ran, Notepad opened, 7-Zip 24.09 was fetched from its makers' site, installed by its own installer and opened, and a Windows program could not read a file in the home folder nor ask anything of the desktop (it is shown through the X11 helper only). Switched off, they cannot be started; switched on again, they can. About 220 to 260 MB of memory for the Windows side with Notepad open. The 3D drivers and the OpenGL library for 32-bit programs and the Vulkan drivers are installed (the test counts them). **Not tried:** large programs (office suites, games), any program that draws in 3D, sound, printing, anything on real hardware. |
| Android apps (Waydroid) | Tried for real on the installed system in the virtual PC, through the switch in Settings: the warning about memory that a 4 GB computer gets, the password window, then Waydroid from its makers' package source and an Android 13 system (1 GB to download, 2.3 GB on the disk) in 58 to 76 seconds. F-Droid's app file from its makers' site, opened like a double-click, started Android, was installed and showed F-Droid itself after 35 to 43 seconds, in a window of its own among the other windows. About 1.2 GB more memory in use with that app open, and 240 MB of data for each person. Apps and memory showed Android's line and stopped Android from there. The audit reports no failure with Android on (three warnings, see SECURITY.md); switched off, Android stops and its memory is free again. **Not tried:** more than that one app, sound, the camera, real graphics hardware. Apps made only for phone processors (ARM) do not run, and there is no Google Play. |
| Windows itself, in a virtual PC (QEMU) | Tried for real on the installed system in the virtual PC, with a small test disc of ours (no Windows was installed or started). The layer was refused with 4 GB of memory and turned on when the computer was said to have 8 GB (40 packages, 38 MB to download, 186 MB on the disk: QEMU 10.0.13, the TPM emulator 0.7.1 and the firmware files from Debian's archive). Two virtual PCs were made and started: with Secure Boot the firmware refused the disc, which is not signed ("Access Denied"); without it the same disc started and said so in its window. The processor's hardware help was in use, the TPM 2.0 card was there with one TPM program, no port was open on this computer, the window was in the desktop's list of windows and the PC in Apps and memory with a memory ceiling of its own. Seen from outside, QEMU's safety cage had no special powers and no way to get them, its own space for files, programs and the rest, and showed it no file of the real home folder (files made for the test were not seen), no settings of the PC, no TPM files and no graphics card. Stopping by force, also by killing the cage's first program, left nothing running and no file; deleting left no file; taking the layer away removed QEMU. A disc image opened like a double-click on the 4 GB test computer was refused with the reason (too little memory for a virtual PC of 4 GB) and made nothing. **Not tried:** a real Windows (installation, drivers, shutting it down from inside), sound and 3D in the guest, a second monitor, real hardware. |
| Mac programs (Darling) | Not ready. It is listed in Settings as "Not ready yet" (iPhone apps as "Not possible"). What the cloud test found out: the release of June 2026 has 21 package files built for Ubuntu 24.04, published on Darling's own page, not in Debian. On Debian 13 the one that draws windows cannot be installed (it wants libraries Debian 13 does not have), so Mac programs with windows are out of reach. The 17 packages for command-line programs install (650 MB on the disk, no part for the kernel, and one program, `/usr/bin/darling`, that runs with administrator rights) and work: within a second the Mac side answers as a Mac (Darwin 20.6.0, macOS 11.7.4 by its own words), and it takes about 550 MB of memory while it runs. It is not a sandbox: a Mac program sees the real files of this computer. A program from outside Debian that runs as administrator, no sandbox and 650 MB are why it is not a switch yet. |
| Google Chrome add-on (`personal-os-add-chrome`) | 203 checks pass with stand-ins. On the image, in the live session, it installed Chrome from Google's server, Chrome showed a page, and its own check passed. |
| Windows-program sandbox | 168 checks pass with the real sandbox program (bubblewrap). On the image a shell started in it and saw neither the home folder nor `/etc/shadow`, and on the installed system a Windows program run by Wine could not read a file in the home folder. |
| One app cannot take the whole computer (`personal-os-run`) | Seen on the installed system in the virtual PC (4 GB, two processors): a program started with the desktop's shortcut sits in a compartment of its own. A program made to take all the memory, with data that cannot be squeezed, was slowed to a crawl at its mark: in the 150 seconds the test let it run, a clock in another app never paused for more than 24 ms (56 and 9 ms in the two runs before), a small window opened in 36 to 218 ms (41 ms on an idle PC; now and then an opening took 120 to 220 ms), at least 583 MB of the 3884 stayed free, and the desktop was untouched. Without the compartment's limits the same program was ended by the system's last resort after 14 seconds (9 to 14 seconds in the three runs), the clock paused for up to 2.3 seconds (0.9 to 2.3 in the three runs) and one small window needed 2.5 seconds. (An earlier run with higher marks, 60 and 80 per cent, let the program through: 40 MB were free when it was ended. Hence the marks of today.) Eight busy loops on the two processors, as one app: the clock paused for 17 ms at most (9 ms in the run before), a small window opened in 81 to 235 ms. |
| Apps and memory (`personal-os-tasks`) | Seen on the installed system in the virtual PC, with a real browser and file manager: the test clicked the dial on a window's title, the window opened and knew which app was in front, and the test pressed Sleep in a row. A browser with four pages open went from 366 MB to 19 MB in memory (259 MB in the compressed store) in 1.8 seconds, and the PC had 197 MB more free (180 to 200 MB in the three runs); asleep it took no processor time, and it went on 0.4 seconds after its window was called back (0.06 to 0.4 seconds in the three runs). The file manager, which takes only 11 MB, freed about nothing by sleeping: the gain is in big apps. Make fast, Give it everything, Wake all and Close did what they say. **Not tried:** big apps, many apps at once, hours of sleep, real hardware. |
| A patient desktop (`patient-desktop.so`) | Seen in the virtual PC: the library is in the desktop program and in nothing the desktop starts, and a terminal that was stopped on purpose kept its connection through 12000 pointer moves over its window. Without the library, in a test set-up with an older version of the desktop program, a stopped program lost its connection after 1500. |
| Launcher (`open-app`, `cmd`, `mac`, `android`) | 238 checks pass, using stand-ins for Wine, Darling and Waydroid. The Windows and Android routes are also tried for real (see above); the Mac route is not. |
| App-layer switch, Settings, login screen, look tools, limits for apps, Apps and memory | 615 checks pass with stand-ins (`desktop/tests/`; a part of them opens the real Settings window on a virtual screen and clicks through its pages), among them a made-up desktop that speaks the protocol for the list of windows. 21 deliberate breaks of Apps and memory were each noticed by the checks. |
| Security settings, audit tool, image scripts and the two cloud recipes | 872 checks pass on made-up file trees and with stand-ins; on the image the audit runs for real (see above). |
| Windows/macOS helper that writes the USB stick | Not written yet. Use Rufus (see "Try it"). |

What "seen in the virtual PC" does not cover: real Wi-Fi, sound and graphics
hardware, a real PC's Secure Boot, laptops' sleep and battery, and anything
that needs a second system on the same disk.

## Kinds of apps

Each kind of app is a layer with a switch: Settings, then Apps (or
`sudo personal-os-module on NAME`). A layer that was never turned on takes no
disk space. Turning one on downloads it, after a list of what will change and
your password. Switched off again, it takes no memory and its files cannot be
opened; its programs stay on the disk for next time unless you tick "Also take
their programs off the disk".

| Kind | State | What runs it | Weight |
|---|---|---|---|
| Linux apps | always on | the system itself | |
| Windows apps (`.exe`, `.msi`) | ready | Wine, inside the Personal OS sandbox | light: about 300 MB of memory for a small program |
| Android apps (`.apk`) | ready, new | Waydroid: a whole Android system (Android 13) in a container, from the Waydroid project's servers | heavy: about 2 GB |
| Mac programs | not ready | Darling; today that means command-line programs | light |
| Windows itself, in a virtual PC | ready, new | QEMU in a safety cage, with Secure Boot and a TPM: a real Windows (your own disc image and licence) for what Wine cannot run, or any system that comes on a disc image | heavy: about 4.5 GB |
| iPhone and iPad apps | not possible | nothing can: they need Apple's processors and system | |

Before a **heavy** kind is turned on, and again before one of its apps starts,
the memory of this PC is looked at:

- with less memory than the layer's floor (3 GB for Android apps), it stays
  off and says why;
- with not much more memory than it needs, or with too little free right now,
  a warning says how much it takes, how much the PC has, and that the PC may
  become slow or stop answering; you can go on anyway;
- a **light** kind is turned on without questions about memory.

The numbers stand in small text files, one per kind, in
`/usr/share/personal-os/modules`; a file of the same name in
`/etc/personal-os/modules` replaces one of them.

What no layer can do: a program that needs a Windows kernel driver (some
anti-cheat and copy-protection systems, some banking tools) does not run under
Wine; Android apps that insist on a certified phone, or that exist only for
phone processors, do not run in Waydroid; macOS itself may only be run on
Apple's computers.


## Apps and memory

**One app cannot take the whole computer.** Every program started from the
launcher, the rail, the desktop's menu, a shortcut or by opening a file runs
in a compartment of its own (`personal-os-run`):

- an app that grows past 55 % of the PC's memory is slowed down and its memory
  squeezed, and at 65 % the app is stopped; with the 15 % it may park in the
  compressed store, one app takes 80 % at the very most, whatever it does
  (a program written to take everything was slowed so much at its mark that
  it had not reached the 65 % after two and a half minutes);
- when the kernel has to end a process of an app for its memory, the rest of
  the app goes on: a web browser loses one page, not all of them;
- apps share the processor evenly, and the desktop itself (windows, the rail,
  the launcher) has a share of its own that the apps cannot take;
- if memory runs out all the same, the biggest program is ended before the PC
  stops answering, and never the desktop.

The numbers are yours: `/etc/personal-os/apps.conf` for everybody on the PC,
`~/.config/personal-os/apps.conf` for yourself (they count for apps started
afterwards). Programs started from a terminal belong to that terminal's
compartment.

**The dial.** On the rail, and at the left of every window's title, a small
dial opens *Apps and memory*: every app with the memory and the share of the
processor it takes, the biggest first. The dial on the rail turns yellow when
memory gets short and red when it is nearly gone. (From a terminal:
`personal-os-tasks --list`, and `--help` for the rest.)

| Button | What it does |
|---|---|
| **Sleep** | The app's windows are put away, the app stops where it is, and its memory is squeezed into the compressed store, which gives most of it to the apps you are using. Click the app in the rail, or Wake, and it goes on where it was. |
| **Make fast** | Eight times the usual weight when programs compete for the processor, and no slowing down before the app's memory ceiling. |
| **Give it everything** | Opened from a window's dial, the list knows which app is in front: that one is made fast and every other app is put to sleep. *Wake all* brings them back. |
| **Close** | Asks the app to end. If it does not answer, the button becomes *Close now*, which ends it without asking. |
| **Stop** (Android only) | While the Android system runs it has one line for all Android apps together. It cannot sleep; Stop closes it, and the next Android app starts it again. |

What to know before relying on it:

- **A sleeping app is still in the computer's memory**, squeezed. It is gone
  if the PC is switched off or restarted: this is not the kind of hibernation
  that writes to the disk. Save your work first.
- How much comes back depends on the app. Measured in the virtual PC, a
  browser with four pages open: 366 MB counted for it before (349 to 366 MB
  in the three runs), 19 MB asleep, and 180 to 200 MB more free for the rest,
  about half of it (what goes into the compressed store is squeezed, but the
  squeezed copy still takes some room). An app that takes little, such as the
  file manager with 11 MB, frees about nothing: sleep is for the big ones.
- The list shows what an app really takes: what the kernel counts for it,
  less such copies of files.
- While it sleeps, an app does nothing at all: downloads and sound stop, a web
  page may have to reconnect afterwards, and what was copied in it cannot be
  pasted elsewhere until it wakes.
- If memory runs out completely, a sleeping app can be the one that is ended.
- **An app is only stopped when its windows could be put away first.** A
  stopped program does not answer the desktop, and the desktop would end its
  connection after enough pointer movement over its window. Which windows
  are an app's is told by names; when that fails the app *rests* instead: it
  keeps running with a tenth of its usual weight at the processor, and its
  memory is squeezed once.
- Two copies of the same program are told apart by name only, so putting one
  to sleep puts the windows of both away (the other keeps running; click it
  in the rail).
- An app that is stopped for taking too much memory just disappears, as an
  app that crashes does. Nothing tells you why yet.
- Android cannot sleep: it is the Waydroid project's container, which only
  the administrator could stop in its tracks. Stop it when you need its
  memory (about 1.2 GB with one app open).
- The desktop itself and the system's own services are not in the list.

## What is in this folder

```
launcher/       open-app, the Windows-program sandbox, command wrappers, and their tests
desktop/        the session starter, login screen, Settings, the app-layer switch
                (personal-os-module) and its layer files, the look helper, and their tests
image/          live-build configuration, build.sh, run-vm.sh, verify-iso.sh, check-packages.sh,
                boot-test.py (starts and installs the image in a virtual PC), art/ (draws the pictures),
                bootloaders/ (the boot menus of the stick)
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
been tried. This route has not been used yet; the cloud route below runs the
same `image/build.sh`.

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
builds the ISO on GitHub's computers, inside a Debian 13 container, and then
tests it in a virtual PC. A run takes about an hour and ten minutes: ten
minutes for the build, the rest for the tests below.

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
   You can type extra packages first (see below). Public repositories build
   for free.
4. When the run turns green, open it and download **personal-os-iso** at the
   bottom: a zip holding the ISO and `SHA256SUMS`. Compare the ISO with the line
   shown on the run page (see SECURITY.md for the PowerShell command), then
   write it to a USB stick. **boot-test** on the same page holds the pictures
   the test took.
   The file of a run needs a GitHub login to download and is deleted after 14
   days. To keep an image longer, or to give someone a link that needs no
   login, choose **Publish the image as a Release** in the Actions tab, then
   Run workflow, and type the number of a green build (the last part of its
   address) and a name such as `v0.1.0`. It checks that the build went green
   and that the image matches its checksum, and then publishes that image,
   byte for byte, as a pre-release. Nothing publishes anything by itself.
5. If the run turns red, open the step that failed. When the build itself
   failed, **build-log** on the run page shows what went wrong; when the test
   failed, its report and pictures are in the step "Start the image in a
   virtual PC". The ISO is kept in both cases, but a red run's ISO is not one
   to install.

### What the cloud build tests

After the build, `image/boot-test.py` starts the new ISO three times in a
virtual PC (QEMU, 4 GB of memory, two processor cores):

1. **UEFI with Secure Boot on.** It watches for the start-up picture, waits
   for the desktop, opens the launcher and the file manager (pictures go into
   the log), opens a terminal with the desktop's own shortcut and runs checks
   inside the system: who is logged in, which desktop programs run, memory,
   the security audit, the update servers, the browser, the sandbox, whether
   the installer opens, what the start-up files hold.
2. **Old-style BIOS.** The same checks, and the Google Chrome add-on is
   installed and started.
3. **Installation.** On a PC with an empty disk it starts the installer,
   reads its window, clicks through the pages with the default answers and
   "Erase disk", makes an account, waits for the end and lets the PC restart
   from the disk. At the login screen it types a wrong password, which must
   be refused, then the right one, and checks the installed system from
   inside. Then it asks for administrator rights the way a desktop program
   does and expects the password window, and it works the screen lock with
   the keyboard: lock, a wrong password, the right one.
4. **Kinds of apps, on that installed system.** It turns Windows apps on with
   the program the switch in Settings uses (a real download from Debian),
   sets up the Windows drive, runs a 64-bit and a 32-bit Windows program,
   checks that a Windows program cannot read a file in the home folder, opens
   Notepad, fetches 7-Zip from its makers' site, runs its installer and the
   installed program, and switches the layer off and on again. Pictures of
   the Settings pages and of the Windows programs go into the log.
   It also uses Settings the way a person does, with the pointer and the
   keyboard: a click on the Windows switch, its question, the password
   window; and on the Network page a Wi-Fi network (made with the kernel's
   test radios) is joined with its password.
5. **Android apps, on the same system.** The Android switch in Settings is
   clicked, the warning about memory that a 4 GB computer gets is read and
   accepted, the password given. That sets up Waydroid from its makers'
   package source and fetches the Android system. Then F-Droid's app file,
   fetched from its makers' site, is opened like a double-click: Android has
   to start, install it and show it. The audit is run with Android on, and
   the layer is switched off again. If the Waydroid project's servers do not
   answer, this part says so and does not count against the image.
6. **Greedy apps and sleeping apps, on the same system.** The desktop's
   library for slow programs has to be in the desktop program and nowhere
   else, and a terminal that is stopped on purpose has to keep its connection
   while the pointer is moved 12000 times over its window. A browser and the
   file manager are started the way the rail starts them; the browser is put
   to sleep, its window is called back the way a click in the rail does it,
   and it has to go on. The test clicks the dial on a window's title, which
   has to open Apps and memory, and presses Sleep in a row there. Then a
   program takes all the memory it can get, once as an app and once with the
   limits taken away, and another keeps every processor busy; a clock in
   another app and the opening of a small window show how long everything
   else had to wait. The desktop has to come through; the times are printed.
7. **Windows itself in a virtual PC, on the same system.** The layer has to
   be refused on a computer with 4 GB and turned on when the computer is said
   to have 8 GB (a real download from Debian); QEMU, the TPM emulator and the
   firmware files have to be there. Then two virtual PCs are made and started
   for real on a small test disc, one with Secure Boot and a TPM and one
   without. Each has to get an app compartment of its own and a name in Apps
   and memory, a TPM program that runs, and no port open on this computer; its
   QEMU is looked at from outside: no special powers, a namespace of its own
   for files, programs and the rest, and no sight of your files (files made
   in the home folder for the test must not be seen), the settings of the PC,
   the TPM's files or the desktop's own connection. Pictures of the windows
   are taken, also of the Settings page for virtual PCs (the test waits for
   its window, which needs several seconds on the busy test computer). A disc
   image opened like a double-click on the 4 GB test computer must be refused
   with the reason and make no virtual PC. Stopping one by force must leave
   nothing running, deleting one must leave no file, and taking the layer away
   must take QEMU away. (No Windows is started: the test disc is a small one
   of ours.)
8. **Mac programs: an experiment, not judged.** Darling's own package files
   are tried (the ones for command-line programs are installed), a few Mac
   commands are run with a time limit each, and what they say is printed, to
   learn what a layer for Mac programs would take.

It needs `qemu-system-x86`, `ovmf`, `tesseract-ocr` and `xorriso`. It is
written for any Linux PC (`sudo python3 image/boot-test.py dist/NAME.iso
pictures/`) but has only been run on GitHub's computers.

### Options

Pass them through `sudo` with `env`, because `sudo` drops your environment:

```sh
sudo env WITH_BROWSER=0 EXTRA_PACKAGES="bluez libspa-0.2-bluetooth" sh image/build.sh
```

| Variable | Meaning |
|---|---|
| `EXTRA_PACKAGES="a b"` | more Debian packages in the image (plain names only; see "Adding things" below) |
| `WITH_BROWSER=0` | leave out the web browser (default: Chromium is included) |
| `WITH_SPLASH=0` | no start-up picture: the kernel's text messages show while the system starts |
| `WITH_LOGIN_SCREEN=0` | no graphical login screen: an installed system asks for name and password at a text prompt, then starts the desktop |
| `WITH_BOOT_MENU=0` | keep Debian's own boot menus (names and picture) on the stick |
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
   - The installer has only been tried on an empty virtual disk with "Erase
     disk". That choice deletes everything on the disk it is pointed at,
     Windows included. Installing next to Windows means "Manual partitioning",
     which has not been tried: practise it in a virtual machine first.
   - Start it from the desktop: right-click the background and choose
     **Install Personal OS**. It works without a network connection. With one,
     a PC that starts in old BIOS mode also gets the package that keeps its
     boot loader updated.
   - Choose your keyboard layout in the installer before you type a password.
     The same layout is then used at the login prompt and, with disk
     encryption, at the password prompt when the PC starts.

**Live session login:** the account is `user` and the password is `live`. You
are logged in automatically and `sudo` asks for nothing. The live session does
not lock its screen by itself; if you lock it (Windows key + L, or the power
button of the rail), it asks for `live`. An installed system starts at its
login screen, locks after 5 minutes without input, and asks for your own
password both times.

**Keys:** Windows key + D opens the launcher, + E the file manager, + Enter a
terminal, + L locks the screen. Ctrl + Alt + Delete offers lock, log out,
restart and shut down (so does the power button at the foot of the rail). A
laptop's sound and brightness keys are set up; they have not been tried on a
real laptop yet.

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
sh launcher/tests/android-tests.sh    # the Android set-up program, with real gpg
sh launcher/tests/vm-tests.sh         # virtual PCs and their safety cage, with real bubblewrap around a stand-in for QEMU
sh desktop/tests/run-tests.sh         # session starter, login screen, Settings logic, look helper, limits for apps, Apps and memory, build switches
sh desktop/tests/module-tests.sh      # the app-layer switch, with made-up apt-get and dpkg
```

Each ends with a line like `872 passed, 0 failed`. A check whose tool is not
installed is skipped, so counts differ a little between computers (the
firewall-syntax check needs administrator rights, and the build-refusal test is
skipped on a Debian computer running as root, so the real build never starts by
accident). Tools the tests use when present: `bubblewrap`, `python3` (with
PyYAML for the cloud recipe rules), `xmllint` (`libxml2-utils`),
`desktop-file-validate` (`desktop-file-utils`), `visudo` (`sudo`), `nft`
(`nftables`), `xorriso`, `squashfs-tools`, `gpg`, `systemd-analyze`,
`qemu-system-x86_64`, `tesseract`, `gcc` (it builds the desktop's small
library and tries it against stand-ins). All shell scripts are POSIX shell and
pass `shellcheck`.

## The launcher

```sh
open-app [--detect] [--dry-run] [--force] [--share DIR] [--no-sandbox] FILE
cmd        # Windows Command Prompt (Wine), in the sandbox
mac        # Mac-style shell (Darling)
android    # shell in the Android system (Waydroid); also: android --show, --apps, --stop, --status
```

`open-app` picks the layer from the file type: Linux programs run directly,
Windows programs (`.exe`, `.msi`, `.bat`) go to Wine inside the sandbox, Mac
and Android files go to their layers. A file whose layer is off is not opened:
from the file manager, Settings opens at the Apps page with a note about the
file; in a terminal, a line says which switch to turn on. `--share DIR` lets a
Windows program use one more folder (for example an installer that needs the
files next to it); `--no-sandbox` switches the protection off. `--share`
refuses wide folders such as your whole home folder. `open-app` and `cmd`
refuse to run as root.

Windows programs live in your Windows drive, a folder of your own
(`~/.local/share/personal-os/wine/default`, about 1.4 GB when new). It is made
the first time, or with `open-app --prepare-windows`. A Windows program sees
that drive and the file it was started with, not the rest of your home folder.

An Android app file (`.apk`) starts the Android system if it is not running
(about half a minute, with a small window that says so), installs the app and
opens it. Android keeps running, and keeps its memory, until `android --stop`
or until Android apps are switched off. `android --show` shows Android itself
with all its apps. Android apps live in a folder of your own
(`~/.local/share/waydroid`) and do not see the rest of your home folder.

Exit codes: 0 done, 2 bad usage or missing file, 3 layer not installed or
switched off, 4 file type not supported yet, 5 not enough free memory (or the
Android container did not start, or the Windows drive could not be made),
6 refused to run as root.

## Customizing

Three levels, from the quickest to the deepest.

**In the running system, for one person.** Settings, then Look: the wallpaper,
the one bright colour of the desktop, and the side the rail sits at (the same
from a terminal: `personal-os-look wallpaper FILE`, `personal-os-look accent
'#5aa9ff'`, `personal-os-look rail right`). Everything else about the desktop
is in plain files in `~/.config` that are yours to edit: `labwc/rc.xml` (keys,
window rules), `labwc/menu.xml` (the right-click menu), `waybar/config` and
`waybar/style.css` (the rail), `fuzzel/fuzzel.ini` (the launcher),
`gtk-3.0/gtk.css` (how programs look). Android apps each get a window of their
own; for the one big Android screen instead:
`waydroid prop set persist.waydroid.multi_windows false`.

**In the running system, for everyone on the PC** (as administrator):

| What | File |
|---|---|
| The login screen: its picture, the clock, what a session starts | `/etc/personal-os/greeter.conf` |
| The login screen's colours and sizes | `/etc/personal-os/greeter.css` (replaces the built-in style sheet) |
| A kind of app: its packages, memory numbers, wording | `/etc/personal-os/modules/NAME.module` (replaces the file of that name in `/usr/share/personal-os/modules`) |
| How much of the PC one app may take | `/etc/personal-os/apps.conf` (each person's own numbers: `~/.config/personal-os/apps.conf`) |
| The start-up picture | the folder `/usr/share/plymouth/themes/personal-os`, then `sudo update-initramfs -u` |
| What new accounts start with | `/etc/skel/.config` |

**In the image.** Build options (above) leave parts out. Beyond that, edit
files in `image/config/` and rebuild: package lists
(`package-lists/*.list.chroot`), settings files (`includes.chroot/`), build
hooks (`hooks/live/`), and `image/settings.sh` (names, mirrors, kernel
options, the words that switch the start-up picture on). The stick's boot
menus are in `image/bootloaders/`, and `image/art/make-art.py` draws every
picture (mark, wallpaper, start-up picture, icons) again from its own numbers,
so a different colour or mark is one edit and one run.

**Google Chrome** is an add-on for the running system, not part of the image:
`sudo personal-os-add-chrome` shows what it will change, checks Google's
signing key against a fingerprint written into the program, adds Google's
package source and installs Chrome (about 150 MB to download, 470 MB on disk).
`personal-os-add-chrome --check` looks it over, `--remove` undoes it. Run it on
the installed system, not in the live session (the cloud test runs it in the
live session only to see that it works on the image). SECURITY.md lists the
security choices and where to change each one.

## Licence

No licence has been chosen for this project's own files yet; that is your
decision as the owner. Debian's packages keep their own licences.
