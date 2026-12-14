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

## Status (11 December 2026)

The image is built in the cloud, and every build is then started in a virtual
PC and installed there by a test that reads the screen and clicks like a
person (`image/boot-test.py`; see "What the cloud build tests" below). **It has
not been started on a real computer yet.**

| Part | State |
|---|---|
| **The ISO** | Built on GitHub's computers from this repository, about 940 MB. `image/verify-iso.sh` passes on it (checksum, boot files, the audit of the file system inside). **Published** as the pre-release **v0.1.0** of this repository (the image of build 48469294557, made from commit fb408da; the release carries the ISO and its `SHA256SUMS`, and its notes say what was and was not tried). The SHA-256 of that image is `9afe5c4c766a839ea5a6a93fad51b6942afcd793d18e622744c2f4d6cf93f733`; the copy on GitHub was read back and gives the same sum. This image was built before the update key existed, so it has no update source; images built after commit eb871b8 have one (see Updates). **A second pre-release, v0.1.1**, is the image of build 48527100268 (made from commit c9f2a84): it carries the update key and the address of the update source. Its SHA-256 is `8777ec58ae29436f01200a1232804ae33c1d641d0af008b04d12ee19abf29e53`; the copy on GitHub was downloaded again without a login and gives the same sum. Its notes say that the update key is a test key (SECURITY.md, item 19). **A flaw in both images:** in the old-style BIOS start-up menu the second entry is cut off after 20 characters ("Personal OS (safe gr"), and the hint line under the menu is off the screen; both entries work. It was seen in VirtualBox, it is in the build's own picture of the BIOS start (the test only looked for the name, not for the whole text), and it was reproduced here with a small test image. It is fixed in the repository (the menu is wider, the hint is on the screen, and Tab shows the command line once, not twice; tests keep it so); the next image has the fix. The UEFI (GRUB) menu shows its text in full (the build's picture of it). **Names of releases of the image, from version 0.3.4 on:** a release is named after the version of the system inside the image (the release `v0.3.4` holds version 0.3.4, in a file called `personal-os-0.3.4-amd64.iso`), because the two numbers were mixed up once: v0.1.0 and v0.1.1 count images, and the system inside v0.1.1 is 0.2.1. The recipe refuses a name that is not the version of the system in the image, and makes a normal release (not a pre-release) when its box is unticked. v0.1.0 and v0.1.1 stay pre-releases; only the owner of the repository can change that. The installer's first page also names the version ("Welcome to the Personal OS 0.3.4 installer"), so a person can see which image they started from. **The first image under this rule is v0.3.4**, a normal release (the image of build 49071475353, made from commit 3ff7938, tried in a virtual PC and not yet on every kind of real computer; its SHA-256 is `ce7aec662269f79ee2172307cb7d8164713f52793ee9e2699724ca1a08a7bb06`). |
| Starting from the ISO (live session) | Seen in the virtual PC, 4 GB of memory: starts with UEFI and Secure Boot switched on (kernel lockdown active) and with an old-style BIOS; the boot menu says Personal OS and a start-up picture shows instead of text; the desktop is there 22 to 25 seconds after switching on; about 465 MB of memory in use with a terminal open; `personal-os-audit` reports no failure; the update servers answer; Chromium shows a page; a program in the sandbox cannot see the home folder. |
| Installer (Calamares), of the published ISO (version 0.1.1; the source since 0.3.1 has a page of its own for the drives, see the row about it) | Seen in the virtual PC with the default answers and "Erase disk" on an empty 24 GB disk: the installation takes about two minutes and the PC restarts from the disk with Secure Boot on. On that installed system the live user, the automatic login, the passwordless `sudo` and the installer are gone, the root password is locked, the audit reports no failure (one warning: the disk is not encrypted), 2.1 GB of the disk is used and about 500 MB of memory. A program that asks for administrator rights gets the password window, and the screen lock locks with its shortcut, stays shut for a wrong password and opens for the right one. **Not tried:** installing next to Windows, manual partitioning, disk encryption. |
| Start-up picture and login screen | Seen in the virtual PC: an installed system shows the Personal OS picture from the first moment and then its own login screen. The test types a wrong password (refused, and the screen says so), then the right one, and the desktop is there five seconds later. If the login screen cannot start, a text login takes its place. The firmware's own list of boot entries still says "debian": Debian's signed boot loader looks for its files under that name. The boot menu of an installed system is hidden (hold Shift to see it); its entry reads "Personal OS GNU/Linux". |
| Desktop ("Dawn": the taskbar at the bottom, launcher, wallpaper, window theme, lock screen, icons) | Seen on the image in the virtual PC; the test prints pictures of it into the build log. |
| Settings (Apps, Virtual PCs, Network, Sound and screen, Look, Updates, About) | Seen on the installed system in the virtual PC (pictures in the build log; the Virtual PCs page too: it was opened while a virtual PC ran and listed that one as running, with its Shut down and Switch off buttons, and another as stopped, with Start and Delete; on the busy test computer its window needed more than 3 seconds to appear, and the same page has 34 more checks on a made-up screen). The test joined a Wi-Fi network with a password through the Network page and the password window; that network was made with the kernel's test radios, not a real Wi-Fi card. The password ended up in a file only the administrator can read, and none was left behind elsewhere. The switches for Windows apps and for Android apps were clicked by the test, each to the end: the question (for Android with the warning about memory), the password window, the set-up. The pages Sound and screen and About were only looked at. The pages Look and Updates were opened too (pictures `apps-7-look` and `update-1-page-ready` in the build log; see the rows on the look and on updates below). |
| Desktop, web browser and `.exe` changes after version 0.2.2, **published as version 0.2.3** (11 December 2026: the image build and boot test of that commit passed, run 48740567113, and the update source holds 0.2.3; not in the images v0.1.0 and v0.1.1) | Made on 10 and 11 December 2026 after a first look at 0.2.2 in VirtualBox. **Desktop:** the menu has no lock, log out, restart or shut down any more (they stay behind the rail's power button, Ctrl + Alt + Delete and Windows key + L), and no menu opens before a right click; the rail is narrower; the default colours are sky blue with a little light gold; Settings opens one window only (a second start brings the open one to the front and asks it for the page: seven open Settings windows had made the PC slow); Settings fades between its pages (160 ms, a setting of the look) and buttons, switches and menu rows change colour softly. **Not done, because the desktop program cannot:** windows do not fade or move when they open or close (labwc 0.8.3 has no such animation). **Screen size:** a card in Settings, Sound and screen (`personal-os-screen`, which only runs `wlr-randr`): the sizes that the screen offers, a size typed by hand, 15 seconds to press Keep or the old size comes back by itself, and the chosen size is put back at every start. The flat, stretched letters that were seen in full screen are most probably a small screen mode stretched over a big window; that has not been checked in the person's VirtualBox. **Screen lock:** it waits while a song or a video plays (`personal-os-idle`: a player that says it plays, or sound that comes out of a program; at most 4 hours; it locks when the sound has stopped if nobody has come back), and going to sleep still locks at once. **A picture of the screen** (`personal-os-shot`): the Print key takes the whole screen, Windows key + Shift + S an area you mark; the PNG goes into Pictures/Screenshots (only you can read it) and onto the clipboard. **Web browser:** minimise and maximise buttons next to the close button; no Debian bookmarks and no Debian home page on a first start (bookmarks that an earlier start made stay: delete them by hand); web sites are told that this is a PC that runs .exe programs (the User-Agent line, `navigator.platform` and the "client hints", with a small add-on of ours), so a download page offers the .exe first; a site that looks harder than that can still see what the browser is. **The add-on of 0.2.2 did not load for the person using the computer.** The browser showed an "Error Loading Extension ... rules.json: Internal error while parsing rules" window at each start, and no browser window opened behind it: the add-on kept its rule in a file, the browser has to index such a file into the add-on's own folder, and that folder belongs to the administrator. The first image build of 0.2.3 (run 48728719476, commit e1125ad) showed it in its boot test (the picture of the window is in the log; the test then also could not put the browser to sleep or find a window to click, which was the same fault); the earlier cloud check had run the browser as the administrator and could not see it. The rule is now a session rule, kept in the browser's memory (`background.js` of the add-on), and `desktop/tests/chromium-addon-check.sh` starts the real browser as an ordinary user: the cloud run 48737200103 reproduced the message for the old add-on (and showed that it worked where the folder could be written), and showed the new add-on working with a folder that belongs to the administrator. In the first second after the browser starts, the header `sec-ch-ua-platform` can still say what the browser really is (the rule is set when the add-on's background script has started); the User-Agent line and the page's own answers are right from the first request. **The same build** found that the boot test looked for the update notice after it had left the screen (20 seconds) and read the dark letters of one button badly; both are faults of the test, corrected. **`.exe` and `.msi` files** opened from the file manager (also when it asks whether to execute one, and also when the file has the execute mark) go to `open-app`: a hook of the kernel (`/etc/binfmt.d/personal-os-exe.conf`) and the file types pinned to it in `mimeapps.list`; a window says why when one cannot run, and what is going on while the Windows drive is made the first time. **Reaching computers that already exist.** An update cannot change the copy of `rc.xml` (keys and mouse), `menu.xml`, `autostart` and `environment` that an account got when it was made, so `personal-os-look start` (which the start-up list of every account already calls) replaces a copy that is exactly one of the 25 versions that Personal OS has shipped (`/usr/share/personal-os/skel-stock.list`, made from this repository's history by `image/update/skel-stock.py`; the made part of `rc.xml` and the menu's entry for the installer do not count) and tells the desktop to read its files again; a copy with a change of the person stays as it is, and the new one is put next to it as `NAME.personal-os-new`. Without that, the update would have brought the programs but not the new keys (Print, logo key + Shift + S), the menu without the power entries, or the right-click-only menus. The package also asks for the programs that its new programs call (`grim`, `slurp`, `wl-clipboard`, `wlr-randr`, `pulseaudio-utils`: `image/update/needs.list`, put into its `Depends` line), so an update brings them to a computer whose image is older, and is refused whole, leaving the old version, where they cannot be had. **Checked here:** the desktop's suite (1624 checks), the look helper (893), the security suite (1180), the package tests (178) and the update program's (323, with the real `apt`: the programs it asks for come along when the base source has them, nothing is installed when it has not or has only some, and nothing is fetched when they are there already) pass with stand-ins; the real keys, menu and start-up list of the images v0.1.0 and v0.1.1 and of 0.2.2, taken from the history, were replaced by this version's at the start of the desktop with nothing said. **Seen in the cloud** (run 48647684202 of the desktop check: Debian 13, labwc 0.8.3, waybar 0.12.0, Chromium 156, a headless screen of 800 x 600): every window that was tried started beside the rail (plain, large, maximised, after a size change, after the rail was reloaded, Chromium); the screen-size program with the real `wlr-randr` set a size, gave it up by itself when the time was over, kept it when asked, put it back at the start and forgot it; Chromium follows the setting of the title bar's buttons (two pictures that differ only in that corner); the User-Agent line, `navigator.platform` and `sec-ch-ua-platform` say Windows with our files, and the three bookmarks and the home page of Debian's package are gone from a new profile. **Seen on the image in the virtual PC** (run 48740567113): the screen-size program (one screen, 1280 x 800, 13 sizes offered), the program for a picture of the screen (a real PNG) and the lock's wait for a song or a video ran for real, and the kernel's hook for .exe files was registered and started a program that has the execute mark. **Seen in the person's own VirtualBox** (a screenshot): its screen took 848 x 480 and refused 1280 x 720, which 0.2.4 now deals with. **Not seen:** a real screen; a double-click on a .exe in the file manager of the image; the replacing of the desktop's files at a log-in after a real update, and the five programs coming from the real archive with an update. Debian 13's Wine registers no hook of its own (cloud run 48652223625: with the layer's packages installed the way the switch program does it there is no `binfmt-support` and no hook file), so ours is the only one. **A window under the rail could not be made to happen:** the picture of 0.2.2 in which the browser's window lay partly under the rail was not reproduced, so nothing was changed for it; the window had probably been moved by hand, as there was no maximise button then. If it happens on the next image, a picture of a freshly opened window will show it. |
| Web browser, pointers, power, screen size, start-up menu and `.exe` messages after 0.2.3, **published as version 0.2.4** (11 December 2026: the image build and boot test of commit 91c23a4 passed, run 48788745411, and the update source holds 0.2.4; not in the images v0.1.0 and v0.1.1) | Made on 11 December 2026 after the person's look at 0.2.3 in VirtualBox. **Google Chrome is the web browser** (asked for as: make Chrome the default and remove Chromium). The Web entry of the menu, the rail's Web button and the file types of web addresses and web pages (`mimeapps.list`) go to `personal-os-browser`: it starts Chrome, with the User-Agent line that says this is a PC, when Chrome is on the computer, and the browser that comes with the system until then. **Chrome is not in the image**: Google's terms do not let a distribution carry it, and nothing of Google's is put on a computer without its person saying yes. So, about 90 seconds after a login that has a network (never in the live session), a window asks once "Add Google Chrome?" with three answers: Add Chrome; Not now (asks again after a week); Never ask again. "Add Chrome" asks for the administrator's password once (the polkit action `org.personal-os.browser-install`) and runs `personal-os-browser-install` with those rights: `personal-os-add-chrome` first (it trusts Google's key only when its fingerprint is the one written into it), then the add-on of Personal OS packed for Chrome, and only when Chrome is in, the browser that came with the system is taken away (`apt-get purge` of `chromium` and `chromium-*`; the files in the person's home folder stay, bookmarks included, but Chrome does not read them). When a step fails nothing is taken away and a window says what failed. An update packs the add-on again when it has changed (`--addon-only`: it installs and removes nothing). The old browser stays in the image because a computer with no network needs one. **Pointers:** a 3D set, "PersonalOS" (`desktop/tools/make-cursors.py`, 124 names, four sizes, the waiting pointers move), made the system's own set by the update, so that the windows' borders, the desktop and the Windows programs use it too; its check (`desktop/tests/cursor-check.py`, 21 checks) reads every file with the system's own pointer library. **Less lag:** the system's own background jobs (the package system's daily jobs, the disk trim, the log and manual-page jobs) run at the lowest priority, so that what a person does comes first; this is the only change, the software drawing of the desktop in a virtual PC is as it was, and what it does for the person's VirtualBox has not been measured there (the boot test prints what takes the processor while nothing is asked). **Power:** the power button is off the rail from the start; Settings has a Power page (Lock screen, Log out, Restart, Shut down, each asks once more) and `personal-os-power WORD` does one of them. **Start-up menu:** the lines that the boot menu wrote on the black screen before the picture ("Loading ...") are gone (a wrapper of the base system's menu program takes them out; the update makes the menu again). **A program that stops at once** (the person's Rufus, which needs a disk service that Wine does not have): no more crash windows of Wine, one plain message and, for what cannot work in Wine, the advice to use a virtual PC. **Screen size in a virtual PC:** the person's VirtualBox starts in a small 4:3 mode that the host stretches over the window (the stretched letters), and took 848 x 480 but refused 1280 x 720 (a screenshot). `personal-os-screen start` now picks a roomy 16:9 size by itself when the screen is a virtual PC's small squarish one: it tries the wide sizes the screen lists, the biggest first, at most six and 40 seconds, and takes the first that the screen accepts (one with half the pixels or more); the login screen asks for it too; Settings says why a size was refused (a virtual PC may need more video memory, 128 MB, in the program that runs it). **Checked here:** 176 checks of the browser programs (the answers of the offer window, the password window, an open old browser, failures at every step, hostile variables ignored on a real computer, the add-on packed with the real python3 and openssl and taken apart with its signature verified), 14 of the update's new step, the desktop's suite (1784 checks, 901 of them the look helper's), the security suite (1208), the package tests (222), the screen program (166 + 75 with the Settings window), the launcher's (296, 203, 167, 168, 323 and 444). **Seen on the image in the virtual PC** (run 48788745411 of commit 91c23a4: the starts from the stick in both firmwares and the installed system passed): the boot menu wrote no line that says "Loading" on the black screen; the screen-size program knew that this is a virtual PC (one screen of 1280 x 800, 13 sizes offered); the rail's Web button and the entries for web addresses and web pages go to `personal-os-browser`, and the offer to add Chrome stays quiet in the live session; the pictures of the desktop and of the menu with Lock, Log out, Restart and Shut down show the 3D pointer; with nothing asked, nothing takes as much as half a percent of a processor. **Faults of the boot test on the way, not of the system:** the first run of the images of this version (48772357524) failed because the test's judges read two lines in their old form (the screen sizes and the rail's buttons); the second (48779760087) failed because the window of a small .NET program was not in the desktop's list of windows, although the program said it had shown one. The cause of that one was not found: the same check failed once on 10 December (commit fcf6133) and passed in every other run. The check now tries up to three times and, when a window is missing, prints what runs, what the X server holds and what the desktop's journal says; the third run had the window at its first try. **Not seen:** the offer window, the password window and the change of browsers on an image (the boot test never adds Chrome to the installed system), a real screen, and the person's VirtualBox: whether the roomy size and the two small changes for the lag help there. |
| The stop message, the file manager's words and a screen that follows the window of a virtual PC, after 0.2.4, **published as version 0.2.5** (11 December 2026: the image build and boot test of commit 0fece1c passed, run 48810162350, and the update source holds 0.2.5; not in the images v0.1.0 and v0.1.1) | Made on 11 December 2026 after the person's look at 0.2.4 in VirtualBox (seen through AnyDesk on a phone). **The stop message** said "ended after -21585 second(s)": the virtual PC's clock started six hours ahead (VirtualBox gives the host's local time) and the network put it right a few seconds later, in the middle of the measure. The program now measures with the kernel's count of the seconds since the start (`/proc/uptime`) and never says less than 0 (launcher checks: 301, five of them new; they fail on the old program). **The file manager's words:** its status line said "Windows or DOS program" for an .exe, because those words come from the base system's list of file kinds, which the names check (it reads only our files) does not see. A list of our own words (`/usr/local/share/mime/packages/personal-os.xml`, 34 kinds: "PC program", "PC installer package", "Phone app package", ...) is made into the system's list by the update (`update-mime-database`, a step of the package's `postinst`; 14 checks), and `desktop/tests/mime-names-check.py` reads the words of all 971 kinds that this computer's base system has and fails on any that names another system. A new job of the desktop check does the same inside Debian 13 itself, and the boot test prints the words of .exe, .msi, .apk, .deb and .lnk and how many kinds still name another system. **A screen that follows the window of a virtual PC:** the letters were blurred because a small picture (848 x 480, then 1366 x 768) was stretched over a bigger window. A virtual PC that knows the size of its window tells the kernel that size as the one the screen recommends, and again each time the window changes (VirtualBox does it through its video driver for the graphics controllers VBoxSVGA and VBoxVGA; for VMSVGA it needs its guest tools, which Debian 13 does not carry); the desktop's compositor reads that size once, when the screen is found. `personal-os-screen follow` (started in the background by `personal-os-look start`; it ends at once on a real computer and when the desktop is gone) reads the kernel's first size for each screen again at every message of the kernel about a screen (`/sys/class/drm`; the kernel's own message socket, so no polling; a look every 2 seconds only on a computer that has no such socket) and gives the screen that size. A size chosen in Settings stays, a size that is being tried is not touched, a size that the screen refuses is asked for once. **Checked here** with a made-up `wlr-randr` and a made-up list of the kernel: the screen program (214 checks, 48 of them new), the Settings window (77, with the two new sentences), the desktop's suite (1838), the security suite (1209), the package tests (237), the launcher's (301, 121, 323, 176, 203, 167, 168 and 444). **Seen on the image in the virtual PC** (run 48810162350: the starts from the stick in both firmwares and the installed system passed; the update test installed 0.2.5 from a made-up source): the file manager's words for .exe, .msi, .apk, .deb and .lnk are "PC program", "PC installer package", "Phone app package", "Software package" and "PC shortcut", and 0 of the 970 kinds that the system knows name another system; nothing takes as much as half a percent of a processor while nothing is asked. In the cloud with the real labwc and wlr-randr (desktop check, run 48810120122, commit 0fece1c): `follow` gave the screen a size that it does not list (1100 x 700) and one that it lists (1280 x 720) when the made-up list of the kernel changed, and Debian 13's own 911 kinds of files name no other system. **Not seen:** whether the person's VirtualBox sends the size of its window (the graphics controller and "Auto-resize Guest Display" decide), the stop message and `follow` on an image (the boot test has no resizable window and no PC program that stops at once), and the window of the virtual PC being resized for real. |
| The Start menu at the bottom and half as big, after 0.2.5 (**published as version 0.2.6**, 12 December 2026: the image build and boot test of commit da59097 passed, run 48841881042, and the update source holds 0.2.6; not in the images v0.1.0 and v0.1.1) | Made on 11 December 2026 after the person's look at 0.2.5 in VirtualBox (asked for as: the Start menu at the bottom as in Windows, but small, half of what it is now). The Start menu is the launcher that the round button at the top of the rail opens (also the logo key and D, and Alt and F3). It was a window of 728 x 410 pixels in the middle of the screen. It now opens in the bottom left corner, beside the rail, and is 362 x 196 pixels: 24 letters wide, six entries of 24 pixels, text of 11 points, corners of 12 pixels (`desktop/data/look/fuzzel.ini.in` and the defaults in `personal-os-look`). The launcher leaves out the room that the rail keeps, so the list never covers the rail: it sits 6 pixels from the rail and 6 pixels from the bottom edge (a new setting, `launcher.margin`; the place is the setting `launcher.anchor`, now "bottom-left"). The height of an entry was written without a unit, which the launcher reads as points (30 gave a row of 40 pixels, not the 30 that the setting says); it is now written in pixels. The short list of the power button (Ctrl + Alt + Delete) stays in the middle (`--anchor center`). **Checked here:** the look helper's 935 checks (31 new: the made file, a place and a distance of your own, the values that are refused, about half of what it was), the desktop's suite (1869), the security suite (1210, one new: the power list stays in the middle). **Seen in the cloud with Debian 13's own programs** (desktop check, run 48838444514, fuzzel 1.12.0, labwc, waybar, a headless screen of 800 x 600): the launcher accepts the made file (`--check-config`), the new list is 362 x 196 pixels against 728 x 410 for the old one (49% and 47%), 6 pixels from the bottom edge and 6 pixels from the rail, and the power list is in the middle. **Seen on the image in the virtual PC** (boot test, run 48841881042, a screen of 1280 x 800): the picture of the open Start menu shows it in the bottom left corner, beside the rail, 386 x 196 pixels (the old one was 728 x 410): the search line and five entries; the look helper reports 236 settings and none changed to begin with; the image started on UEFI and on BIOS and installed; the security audits passed (97, 102, 100 and 98 passed, none failed); the update test went from 0.2.6 to a made-up 0.2.7 and back. **Not seen yet:** the person's own screen, and the rail on another edge of the screen. |
| The Wallpaper page and "Change wallpaper", after 0.2.6 (**published as version 0.2.7**, 12 December 2026: the image build and boot test of commit da30aab passed, run 48856535191, and the update source holds 0.2.7; not in the images v0.1.0 and v0.1.1) | Made on 12 December 2026 (asked for as: an option to change the wallpaper). The wallpaper could be changed before, but only far down the Look page. It now has a page of its own in Settings (between Sound and screen and Look), reached from the list at the left, from **Change wallpaper** in the menu of a right click on the desktop, from a button on the Look page, and from the Start menu (an entry named Wallpaper). The page shows the picture in use (a preview, its name), a button for a picture of your own (a JPEG or PNG file from this computer or a stick), twelve pictures to press, and the colour behind the picture and the way it fills the screen. The twelve are the one that came with the system and eleven new ones, drawn for Personal OS by `desktop/tools/make-wallpapers.py` from numbers (a sky, a sun or a moon with thin rings, hills, waves or mountains, a little grain; 2560 x 1440, 72 to 113 KB each, 1.1 MB in all), so they are the project's own and carry no other work. Pressing one runs `personal-os-look wallpaper FILE`, the same step that the file chooser always used, so the desktop, the lock screen and the saved choice change together; the picture that came with the system is `wallpaper default`. A picture that is not there any more (a stick that was taken out) shows the one that came with the system and is used again when it is back. The look program, its 236 settings and what it checks are unchanged: only the page of Settings is new, the three picture rows moved off the Look page to it, and the Settings window's style has one rule more for the picture buttons. **Checked here:** a window test of the page (101 checks, on a virtual screen with the real look program in a home of its own: the list and its order, the small pictures, pressing a picture, going back, a picture of your own, a file that is not a picture, a picture that is not there, the colour and the way it fills, the Look page's button; three deliberate breakages were each caught), the desktop's suite, the security suite. **Seen on the image in the virtual PC** (boot test, run 48856535191, a screen of 1280 x 800): the picture of the open Wallpaper page shows the entry in the list at the left (between Sound and screen and Look) with its new icon, the preview, the name of the picture in use, and the first of the twelve pictures with the one in use marked; the Look page shows its button to the page; the Start menu lists Wallpaper and is the same size as before (384 x 194 inside its border: it always had room for six lines). The look program, run from the guest, put Ember on the running desktop (the one wallpaper program, swaybg, then runs with that file; the picture taken of the screen shows it) and `wallpaper default` brought the first one back; the folder holds 11 pictures and the list 11; the look helper reports 236 settings and none changed to begin with; the image started on UEFI and on BIOS and installed; the security audits passed (97, 102, 100 and 98 passed, none failed); the update test went from 0.2.7 to a made-up 0.2.8 and back. **Checked from outside after publishing:** the update source's signature (both forms) against the key the images trust, the version, size and SHA256 in its list, and the package itself is byte for byte the one built here from the same tree (SHA256 39559cd3...). **Not seen yet:** the person's own screen, and a press of a picture with the mouse on the image (the window test did that on a virtual screen; the boot test used the look program). |
| The clock in four designs, and a rail that starts again when its settings change, after 0.2.7 (**published as version 0.2.8**, 12 December 2026: the image build and boot test of commit b0cb102 passed, run 48946043393, and the update source holds 0.2.8; not in the images v0.1.0 and v0.1.1) | Made on 12 December 2026 (asked for as: an option to change the style and design of the watch). The clock on the rail had one look, the hour above the minutes, and its settings were far down the Look page. Settings now has a page of its own, **Clock** (between Wallpaper and Look; pressing the clock on the rail opens it), with a small picture of each design to press: the digits one above the other, the digits in one line, two cards like a flip clock, and a round watch with hands. The colour of the hour (the short hand of the watch), of the minutes (the long hand), of the seconds (the thin hand), of the date and of AM and PM, two new colours (the cards and the face of the watch; the rim and the marks of the watch), the typeface, the weight, the size (the watch is about twice as big as the digits), 12 or 24 hours, the seconds, the date and its form, and the words that the pointer resting on the clock shows are on the same page; the Look page keeps a button to it. The look program has 238 settings now (two more colours); the setting `clock.layout` has two new values, `card` and `round`, so a look.conf made before is still good. The round watch is a picture that a small program, `personal-os-clockface` (shell and awk, no other program), draws again every second (every five seconds without the seconds hand) and that the rail shows; the toolkit reads it with the package `librsvg2-common`, which the image has. **Two faults of the rail that were found on the way and are fixed:** the clock in one line, a setting since the look program was made, never showed on the real rail (its format used fields without numbers, which the rail's text library refuses, so the clock was empty); and a change that adds, removes or replaces things of the rail (switching the date off, a different clock) did not show in a rail that is only told to read its files again (the signal USR2 appends new things and keeps old ones, and keeps style lines that are gone) until the next login. The look program now stops the rail and starts it again when the rail's files changed, so a change shows at once; without a desktop (a program run from a console) it still only tells the rail to read its files again, and with no rail running it starts none. **Checked here:** the look helper's 997 checks (62 new: the designs, refused values, the colours, the card and watch styles on every side, the restart and its absence), 129 of the program that draws the watch (the hands at known times, the colours, sizes and times it refuses, where it keeps its picture, a hostile date format), 137 of the page in a window on a virtual screen with the real look program and the real watch program, the desktop's suite (2328), the security suite (1212), the package, publishing, update and launcher suites; and the real window manager and rail of this computer (an older labwc 0.7.1 and waybar 0.9.24, headless), where the look program changed the design itself and each part of the clock had a loud colour: the four designs at the left, the bottom and the right of the screen, 0 faults (right colours, in the rail, the watch round with its hands inside it, the watch's picture made again each second). **Seen on the image** (cloud run 48946043393, the boot test in the virtual PC, with Debian 13's own rail program): the design was changed four times, to the watch, the cards, the line and the stacked digits, and after each change there was one new rail, the watch was in the rail's list for the watch design only, the toolkit made the picture of the watch, and the clock went back to the digits at the end; the pictures are in the build log. A first run (commit b996ac5, run 48941205799) failed on one line of the boot test's own counting, not in the product: it counted the watch's name where the rail's file names it twice (in its list and in its definition). The test and the look helper's test count it where it is defined now (two of the 997 checks are for that). **Checked from outside after publishing:** the signature of the update source (InRelease and Release.gpg, key 3B09 0835 6A6C F130 A1BE 91BD BF9B 27FF 07F1 CFDF), the sums and the size of the package in the signed list, and the package's content (the watch program, the picture of the clock and the notes). **Not seen yet:** the person's own screen. |
| A screen that follows the window of a VirtualBox virtual PC for real, and sizes that fit the video memory, after 0.2.8 (**published as version 0.2.9**, 12 December 2026: the image build and boot test of commit 94ab58d passed, run 48952722207, and the update source holds 0.2.9; not in the images v0.1.0 and v0.1.1) | Made on 12 December 2026 after the person's look at 0.2.8 in VirtualBox (asked for as: why the desktop is still flat and squashed, and why the virtual PC hangs with 8 GB of memory and 8 processors). **What VirtualBox's own log of the person's virtual PC showed:** the system's report of what it can do said "graphics: no" in every run, and VirtualBox sends the size of its window to a system only after that report says yes, so the screen program of 0.2.5 waited for sizes that came only once, after a change of the window's scale. The same log showed the virtual PC running in the slow mode (Windows lets VirtualBox use its own hypervisor; the log calls it "Snail execution mode"), with 8 GB of memory, all of it in use within a minute, on a 16 GB computer that had 3.4 to 6.3 GB free, and 8 processors that were 83 % idle: the system was not busy, the computer was short of memory. A stretch of 12 minutes in the "Paused" state (no Pause was pressed and the title did not say so; the cause is not known) was not a hang of the system. **The screen program** now tells VirtualBox that this system can follow the window: it opens the small device of the virtual PC (`/dev/vboxuser`), makes one request to the driver (its own `VBG_IOCTL_ACQUIRE_GUEST_CAPABILITIES`, number 0xC024560D, with the one bit for graphics), keeps the device open while the desktop runs (the driver takes the ability back when the program ends), and asks again every 3 seconds when the device is not open to the account yet or another program holds the ability. A rule for udev (`61-personal-os-virtual-pc.rules`) opens that one device to every account, as the makers' own guest tools do; the driver refuses the requests that only trusted programs may make when they come through it, and the system's other device (`/dev/vboxguest`) stays for the administrator alone. **Video memory:** a virtual card with the `vboxvideo` driver has a small video memory of its own (the first address range of the card), and a screen with more points than (memory - 1 MB) / 16 bytes shows nothing at all, because the desktop keeps several pictures of the whole screen in it. Sizes are now kept to that, in the shape of the window (8 MB: 458 752 points, 16 MB: 983 040, 64 MB: 4 128 768); a screen that is already too big is made smaller; a size chosen in Settings is not touched. **Checked here:** 82 new checks in the screen program's own test (the request and its 36 bytes against the driver's own header, the device kept open and given up, a busy or not yet allowed device asked again, the fitted sizes fit and keep their shape for 5 sizes of memory, 55 widths and 5 shapes, start and follow) and 21 in the package tests (the update step; the rule: one rule, for the small device only, no program run, and the system's own checker accepts it); four deliberate mistakes in the program and three in the update step were each caught; the desktop's suite (2410). **Settings that suit a virtual PC in VirtualBox on a Windows PC** (what the log points to): 4096 MB of memory, 2 CPUs, Video Memory 128 MB (VBoxVGA, 3D off), Scale Factor 100 %. **Seen on the image** (cloud run 48952722207, the boot test in the virtual PC of the build: UEFI, BIOS and the installation passed with this change; that virtual PC is not a VirtualBox one, so the new device is not there and the screen program asks nothing of it, as designed). **Checked from outside after publishing:** the signature of the update source (InRelease and Release.gpg, key 3B09 0835 6A6C F130 A1BE 91BD BF9B 27FF 07F1 CFDF), the sums and the size of the package in the signed list, and the package's content (the rule for udev, the screen program with its new class, the update step, the notes). **Not seen yet:** the person's own VirtualBox virtual PC with this change, and VirtualBox's own log of it with "graphics: yes" in it. |
| The taskbar at the bottom of the screen, after 0.2.9 (**published as version 0.3.0**, 12 December 2026: the image build and boot test of commit b07546e passed, run 48958012832, and the update source holds it, signed with the update key) | Made on 12 December 2026 (asked for as: the taskbar is still not at the bottom, as in Windows). The rail came as a rounded strip at the left edge, with its things one under the other. It now comes as **a bar across the whole screen at the bottom**, as a taskbar is: the round Start button, Files, Web and Terminal at its left, then a button for each open window, and the network, the sound, the memory dial, Settings and the clock at its right (the clock's four designs work on it: the digits and the card clock stand side by side, the watch is round). It touches the edge (no gap, no rounded corners) and has one line of the look's border colour on the side of the desktop. Windows open above it and the Start menu opens above it, at the left. The setting `rail.position` keeps its four values: `left` and `right` are the strip as before (the files that the program makes for it are the same, byte for byte, as 0.2.9 made: a test keeps the rail's list of things, and every file of a new home folder was compared with the old program's), `top` is a bar like the bottom one; a person who had chosen a place before keeps it (a choice that equals the way it comes is not kept as a choice, so a person who chose `left` when it came at the left gets the bar and chooses `left` again in Settings, Look, "Edge of the screen"). The rail's style file has the capsule's lines and the bar's lines from the same template, filled with values that the look program works out for the place. **Checked here:** the look helper's 1059 checks (62 new: the bar's geometry at the bottom and at the top, the two lists at its ends and where the second begins, its lines, no gap, the strip unchanged on both sides, the clock designs, a rail file of the person's own), the desktop's suite (2472), the security suite (1215: a new test of the boot test's judge of the desktop, 26 pictures drawn in the test, which a bar and a strip pass and nothing else does; ten deliberate mistakes in the judge are each caught), the package (258), publishing (121) and launcher (301) suites, the four recipe checkers; and the real window manager and rail of this computer (an older labwc 0.7.1 and waybar 0.9.24, headless): the bar is across the screen at 800 by 600, 1024 by 768 and 1280 by 800, windows (plain, as big as the screen, made full size) stay above it, and the clock's four designs were drawn at the left, the bottom, the top and the right of the screen, 0 faults. The boot test's judge of "the desktop is up" was written for the bar (and still knows the strip) and was tried on the 67 pictures of the last cloud run (the same answer as before for each) and on real pictures of the bar put over the real wallpaper at 1280 by 800 and 1024 by 768. **Seen in the cloud:** the image in the virtual PC with this change (the boot test: the live image on UEFI and on an older PC, and an installation with its restart, all three "ok"; the desktop picture of the live session shows the bar across the bottom, with the Start button, Files, Web and Terminal at its left and the network, sound, memory dial, Settings and clock at its right), and the published update: its release is a pre-release, the signature of its list and of the package list checked with the update key's fingerprint, the sums and the size of the package as the list says, and the package's `rail.position` comes as `bottom` and holds no installer file. **Not seen yet:** the person's own screen. |
| A simple page for the drives in the installer, after 0.3.0 (**version 0.3.1, published as an update on 12 December 2026**: the image build and boot test of commit 9fdaa0f passed, run 49002238946); the installer reaches a PC only with a new ISO, and no new ISO is published yet) | Made on 12 December 2026 (asked for as: make the partitions as easy as in Windows, how much for drive C and how much for the rest, nothing hard at the install). The installer's own partition page and step are replaced by two things of ours, a page "Drives" and a step `personal-os-disk`. **The page:** the computer's disks as cards (the name, the size and what is on the disk now; the stick that the installer runs from, a read-only disk and a disk that is too small are grey and cannot be chosen), a bar with drive C: (the system and the programs) in blue and drive D: (the person's own files) in gold that is dragged or set with the minus and plus buttons (steps of 5 GB, at least 16 GB for C), a switch "Make a separate drive D: for my files", and a red line that always says which disk is erased. On a disk with room, D is on from the start and C is a little more than a third of the room, rounded to 5 GB; the first internal disk is chosen first. **The step:** erases the whole disk, writes the table (GPT with a 512 MB boot partition on a PC that starts in UEFI mode; a classic table on an older PC when the disk is small enough for it, GPT with a 1 MB gap when not), makes C (`/`, ext4, named "Personal OS") and, if chosen, D (ext4, named "Files", mounted at `/home`, so the documents, pictures and downloads are on it), formats them and hands what it made to the installer's own later steps (mount, fstab, boot loader). No swap partition (the memory is compressed), **no encryption, no manual partitioning and no installation next to another system** on this page; an "advanced" way for those is an idea, not made. The step refuses, before it changes anything, a disk that is not there any more, whose size is not the one the page showed, that the installer runs from, that is read-only or too small, or whose name is not an ordinary disk's. **Checked here:** 146 checks of the step on a made-up computer (the arithmetic of the layouts, UEFI and older PCs, 4096-byte sectors, what is refused and that a refusal never touches the disk, the page's file), the page drawn at its real size and clicked through, the launcher (the disk list, the old choice taken away, a refusal of sudo or of the disk program), the audit (the page's files, the instance, Qt's settings module, the disk tools) and the boot test's own parts (a UEFI installation with C and D, an older PC with C only, a judge of what the installation left on the disk, with deliberate mistakes that it must catch). **In the cloud, in Debian 13's real installer (a container, no disk touched):** the step's real `sfdisk`, `mkfs` and `blkid` on files, and the installer's real mount and fstab steps fed with what the step makes for four layouts (80 checks); the build's hook on Debian's real settings files; the real installer with the page: it opened without a complaint, the controls were clicked, the file the page leaves for the step followed each click (with the disk's size), and pressing Install ran the step, which refused a disk that is not there and began no work. **In the virtual PC (the cloud boot test, run 49002238946):** two whole installations with this page, one that starts in UEFI mode with C and D and one in BIOS mode with C only; both ended in an installed system that started and passed the judge of what the installation left on the disk. **Not seen yet:** a real PC, a disk with other systems on it, and the page on a real screen. |
| Login screen buttons, window buttons, Chrome's install window, key repeat and a USB stick maker, after 0.3.0 (**version 0.3.1, published as an update on 12 December 2026**: the image build and boot test of commit 9fdaa0f passed, run 49002238946)) | Checked with stand-ins and with the real window programs on a virtual screen: the login screen's Restart and Shut down buttons now ask the system for the right to do it (a rule for the login screen's own account, for those two things only; before, they asked for a password that nobody can type there), and a key that is held no longer types the same letter over and over (the greeter ignores repeats that the system's own repeat setting did not make); the minimize button is back (the toolkit read its own system-wide setting before our file, so ours is now also written there: in the image, by the update's own step (which makes the store's compiled list again), and at every change in Settings); adding Chrome shows its "please wait" window only after the password was given (before, it sat on top of the password window and looked like a hang) and runs with low priority; and the new program `personal-os-usb` (README, "Making a USB stick"; SECURITY.md, item 25). The boot test now also writes a test image to a USB stick that QEMU plugs in, reads it back, and checks that a disk that is no stick is refused. **In the virtual PC (run 49002238946):** the login screen's Restart button was pressed twice and the PC restarted by itself 3 seconds after the second press (seen from QEMU's own reset event), and the login screen was back 7 seconds later; asked from service processes that are in no session, polkit answers yes for the login screen's account to restart and shut down (with others logged in or not) and no to managing the system's services, suspending and restarting past what blocks it, and no to all four for another account. The minimize button was also checked with a real Chrome (Chrome for Testing, version 158) on a headless copy of the desktop: with the toolkit's own setting only the close button is drawn, with ours minimize, maximize and close. **Not seen yet:** the buttons on the person's own screen after the update. |
| Screen scale and text size, brightness, pointer speed, battery and charger, Bluetooth, the size of the memory view and the About line, after 0.3.1 (**version 0.3.2, published as an update on 13 December 2026**: the image build and boot test of commit 6a07301 passed, run 49032388078) | Asked for as: the screen still looks stretched, the brightness slider changes nothing, a way to set the pointer speed, a way to see whether the laptop is charging, a page for Bluetooth devices, a size typed by hand that switched the screen off, and a line saying who made it. Checked with stand-ins and with the real Settings window on a virtual screen. **Screen** (`personal-os-screen`, 387 checks with a made-up `wlr-randr` that keeps its state the way a screen does): a scale for text and buttons from 100 % to 300 % that the window manager draws sharply; "auto" works out the dots per inch from the size in millimetres that a real screen reports (a 14 inch 1080p laptop screen gets 125 %), a virtual PC stays at 100 %, a scale that would leave less than 960 x 540 is never taken; a real screen is asked only for the sizes it lists ("Another size, by hand" stays for virtual screens, because a laptop's own screen showed nothing at a size it does not list), and "Go back" now switches the screen on again. **Brightness** (`personal-os-brightness`, 64 checks with a made-up folder of backlights): every backlight of the computer is set to the same percentage, what the hardware reports is believed and not the slider, the login service and `brightnessctl` are tried one after the other, 0 is never set, and what happened is said in words. **Pointer speed** (Settings, Mouse and touchpad): one slider for a mouse and one for a touchpad, from -1 to 1, written by the look tool into the window manager's settings and read again at once. **Battery** (`personal-os-battery`, 128 checks; 51 more for the card on the Power page): says one of seven things (charging, full, held at a limit that the maker set, plugged in but not charging, a charger too weak, on battery, not known) on the taskbar, in notices and in Settings. **Bluetooth** (`personal-os-bluetooth`, 141 checks, and 124 for the page, with a made-up Bluetooth service on a private bus): a switch, the paired devices, a search for devices nearby, a pairing window with the code or the PIN; it is off until it is switched on (the update that first brings the service blocks the radios at once, and the first start of a session switches it off and writes that down), the computer is never made visible to other devices, names that devices call themselves are cleaned before they are shown. The line "Developed by ..." is in Settings, About. **Not tried:** a real laptop (whether the brightness of one particular firmware moves, what a particular charger reports, a real Bluetooth chip and a real device: the virtual PC has none, so the page was tried only against the made-up service), a real screen's own list of sizes; a Bluetooth keyboard does not work until Bluetooth has been switched on once. |
| PC programs in the Start menu, after 0.3.2 (**version 0.3.3, published as an update on 13 December 2026**: the image build and boot test of commit d5c180a passed, run 49044487950) | Asked for as: PC programs are slow and do not work properly (a white window of an office program that had been installed with its own installer), and "make a built-in program that runs .exe files fast". **What was found.** (1) Wine itself is not the slow part. On the cloud computer of the desktop check (4 processors, Debian 13, Wine 10.0, run 49046918371; the sandbox cannot be used in that container) a program that does nothing starts in 0.58 s when Wine's background service is not running and in 0.09 s when it is (32-bit: 0.52 s and 0.03 s), the window of a small program shows after about 1 s (the check looks once a second), making the .exe drive the first time takes 8 s, and a copy of a finished drive 0.6 s. What a person sees on a small virtual PC with software drawing (one or two processors) was not measured. (2) The installer of WPS Office fails inside Wine (a known and confirmed Wine bug, number 56802: an unhandled exception in the installer's own update program), so no menu entry can come out of it, and nothing here can repair that. (3) A program that **had** been installed could not be found again: its shortcuts stayed in the drive and nothing looked at them. **Start menu** (`personal-os-pc-menu`; 158 checks with made-up drives: shortcuts laid out the way Wine's shell writes them, hostile names, links in the place of files and folders, files too big, too small or not shortcuts, 3000 damaged shortcuts from a fuzzer and 300 damaged files, the limits of 300 entries and 5 folder levels, entries and lists that someone else made, a changed list, running as the administrator): it reads the shortcuts that programs leave in the drive's Start menu folders (and in the desktop folders when they are real folders), leaves out uninstallers, help, read-me and web site shortcuts, the Startup folder and the drive's own programs (Notepad and the like), and makes one entry of the menu for each program, with a picture of its own. `open-app` asks for the entries again when a PC program has ended and every 15 s while one runs (an installer's own "Run now" keeps the sandbox busy), `personal-os-look start` asks at each session start, and a notice says when a program was added. `open-app` opens a shortcut (`.lnk`) as a program (`wine start /wait /unix`, in the sandbox), and a .NET program behind a shortcut gets the runtime like one that is opened directly. Wine's own menu builder (`winemenubuilder.exe`) is switched off in the sandbox: it could leave nothing there and takes seconds for each shortcut. The launcher's suite is now 497 checks, the desktop's 3623 (1143 of them the look helper's), the security suite's 1275, the package tests 297, the update program's 325, the app-layer switch's 292 and the publishing tests 121. **Seen in the cloud** (desktop check, runs 49040474700, 49044522499 and 49046918371): Wine 10.0's own shell wrote the shortcuts (441 to 558 bytes), the program read them and made one entry for the program and none for the uninstaller, the read-me or the drive's Notepad, and Wine's `start` opened the program from the shortcut (its window was there). **But `start /wait` does not wait for the program of a shortcut** (it was gone after under 14 s while the window stayed), so a program that is started from a shortcut gives no exit code, and the message "this program stopped at once" does not appear for it (the sandbox still waits for the program itself). **Seen in the virtual PC** (boot test, run 49044487950): 7-Zip's own installer (the real one, from its makers' site, run quietly in the sandbox) left two shortcuts, "7-Zip File Manager" and "7-Zip Help"; the menu has one entry, for the file manager (it was already there from the refresh after the earlier run: asking again changed nothing), and the entry's command opened the real 7-Zip window (picture `apps-5-startmenu`). **The speed check** (`desktop/tests/exe-speed-check.sh`) did not come to an end in its first two runs (one of them cancelled at the 40 minute limit of the job); the cause was a mistake of the check itself (a function and the loops that call it counted with the same variable, so every loop began again at each turn), not Wine; it is corrected in the repository after this version (a test file, not part of the update). **Not tried:** real hardware; an installer other than 7-Zip's that makes shortcuts (WPS's does not come that far); a shortcut with command-line words or its own working folder (Wine's `start` gives both to the program, the entry shows neither); how the notice looks on the screen; a program that was only copied into the drive (it has no shortcut, so no entry: open it from the file manager). **Not done:** when PC programs are switched off the entries stay (opening one says that PC programs are off and how to turn them on), and they are made again at the next PC program run or session start after the switch is on. Wine cannot be made faster than the system whose programs it runs; for an office suite a native one (LibreOffice) would be the better answer than WPS in Wine, and it has not been added, because it was not asked for. |
| The desktop of laptops, after 0.3.3 (**version 0.3.4**, published on 13 December 2026) | **What happened.** On 13 December 2026 the person's laptop (an HP) did not come up after the update to 0.3.3: the desktop showed the "Midnight" picture and the pointer and nothing else, no taskbar (a photo of the screen), and the person asked why it was released without being tried. It had not been tried on anything that has a battery, and that was the mistake (below). **Cause, found and reproduced.** The battery program (`personal-os-battery watch`, new in 0.3.2; the look program starts it before the start-up list starts the taskbar) told the taskbar to look at the battery again at its very first step, with `pkill -RTMIN+9 -x waybar`. A real-time signal ends a program that has not taken it over yet, and a taskbar that is still loading has not: it was ended as it started, without a word (it writes nothing), and the desktop stayed with the picture and the pointer. Only a computer with a battery runs that watch (it ends at once on any other), so the virtual PC of the boot test, which has no battery, never showed it, and no test had started the desktop with the home folder of an older version under the new programs. Reproduced here with the kind of programs Debian 13 has (labwc 0.7.1, waybar 0.9.24), a made-up battery, a made-up 14 inch screen (scale 125 %) and the home folder of 0.3.1: the signal arrived 33 to 40 thousandths of a second after the taskbar started and the taskbar was gone in 3 of 3 runs; without a battery it stayed. The scale (125 %) was tried and is not the cause; the other new things that start with the desktop (Bluetooth, the Start menu of PC programs, the offer of a browser) run in the background and do not touch the taskbar (read through). The update program had the same weakness (it signals the taskbar's update mark with `pkill`, as the administrator, and the catch-up of its timer can run as somebody logs in). A second flaw seen on the way: the battery button was drawn twice, one picture under the other, because the style file's shared rule for the taskbar's buttons did not name it. **Changes.** (1) A new program, `personal-os-rail-poke N`: it tells the taskbar to look again only when the taskbar has taken that signal over (it reads the list of signals the process listens for, in `/proc/PID/status`), never while the taskbar is starting, and never fails; 48 checks with stand-ins for the taskbar that are real processes named waybar that take the signal over late, and a deliberate break of the rule is caught by 14 of them. (2) The battery program and the update program tell the taskbar only through it, and the first look of the battery watch no longer tells anybody. (3) The start-up list looks for the taskbar once more 6 seconds after it started and starts it again when it is not there, so that whatever ends a taskbar while it starts (a signal, a fault) does not leave a desktop without one (the update replaces the copy of a person who never changed it). (4) The battery button's rule in the style file. (5) **A check that starts the whole desktop the way a laptop does** (`desktop/tests/session-check.sh`; in the recipe "Desktop check", job "The desktop of a laptop that was updated", with Debian 13's own labwc and waybar): the window manager with the person's own start-up list, a made-up folder of power sources (a battery and a charger), the real `wlr-randr` made to report a 14 inch screen (so that the larger scale is used), the programs of this tree, and in turn the home folder of every version that could take an update (ten of the sixteen sets of the desktop's own files that were ever shipped, made from the history of the project and kept in `desktop/tests/data/old-homes`; the six oldest start-up lists never start the look program and belong to versions that had no updates) and of this tree; it fails when the taskbar is not running, is not drawn (a picture of the screen is looked at), when the larger scale is not in use, when the battery watch is not running, when the update did not replace a start-up list nobody changed, or when the battery button is missing; and it **must fail on purpose, to show that it can**: with a program that signals every new taskbar at once, with a taskbar that is ended (the start-up list of 0.3.3 leaves it gone), and with the real battery program of 0.3.3 (kept as it was shipped in `desktop/tests/data/old-programs`; whether its one signal comes too early depends on the speed of the computer, so that one is counted only when it happens: here it removed the taskbar in some runs and not in others). **Seen here** (labwc 0.7.1, waybar 0.9.24): 86 checks of that check pass; the whole of the desktop's suite 3703, the security suite 1310, the launcher's 497, the browser programs' 184, the switch's 292, the update program's 327, the package's 297 and publishing's 121. **Seen in the cloud** (Debian 13's own programs: labwc 0.8.3, Waybar v0.12.0, libgtk-layer-shell0 0.9.0-2, libwlroots-0.18 0.18.2-3; the recipe "Desktop check", run 49070702816): all nine jobs green, the new one with 86 checks passed and none failed. The ten old home folders, this tree's, this tree's again, the one without a battery, the one in which the taskbar was told to look again 145 times from before it exists and the one in which it was ended at first sight all showed the taskbar, drawn, at the larger scale. Of the three that must fail, two left no taskbar (the program that signals every new taskbar at once; the ended taskbar with the start-up list of 0.3.3), and **the real battery program of 0.3.3 removed the taskbar on the first try (none was seen in 30 seconds)**: the failure of the laptop, reproduced with Debian 13's own programs. **Built, booted, published:** the image of commit 3ff7938 (build 49071475353) was built in 9 minutes and started in the virtual PC (passed, 40 minutes); the update 0.3.4 was published on 13 December 2026 (run 49075677223) and read back from outside (both signatures good, key fingerprint 3B09 0835 6A6C F130 A1BE 91BD BF9B 27FF 07F1 CFDF, the package holds the new program and the new start-up list); the image is the normal release **v0.3.4** (not a pre-release; run 49075856637; SHA-256 `ce7aec662269f79ee2172307cb7d8164713f52793ee9e2699724ca1a08a7bb06`). The copy on GitHub was read back (943718400 bytes) and gives the same sum. **Not tried: a real laptop.** The laptop that failed is not within reach of this work, so what is shown is that the cause that was found is gone and that a desktop which loses its taskbar for any reason is caught by a test and rescued by the second look, not that every laptop is well. **A new rule for releases:** nothing is published as an update before the job above is green in the cloud and the image has been built and booted. |
| PC programs that would not start, after 0.3.4 (**version 0.3.6, published as an update on 13 December 2026**: the image build and boot test of commit 0865971 passed, run 49092718722; version 0.3.5 was built and not published) | **What happened.** On 13 December 2026, after the update to 0.3.4, the person opened three installers one after the other (a remote-help program's .msi, SumatraPDF's and Thunderbird's) and every one ended at once with "ended after 0 second(s), with the code 5", and wrote that no .exe file runs. **Cause, found and reproduced with the real programs** (Wine 9.0, the real sandbox and the real `bwrap`, as an ordinary user). Only one sandbox may use a person's .exe drive at a time: `personal-os-sandbox` takes a lock on the drive's `.lock` file and refuses a second sandbox with exit status 5 (two copies of Wine's background service would write over each other's settings). A sandbox lasts until the last Windows program in it has ended, **also those that a program left running in the background** (a tray icon, an updater, a service that an installer put there; Wine's own services start again with every sandbox). So one program that stays on kept every later program from starting, and the refusal was said only on a terminal, which a double-click does not have: the person read "it could not work here" for each program. In the bench `cmd /c start /b ping -n 25` kept the sandbox for 26 seconds and a second program was refused after 0.25 seconds with exit status 5 (a program that leaves nothing behind kept it for 2 seconds). The Start menu program (`personal-os-pc-menu`) was read through and cleared: it never touches the sandbox or its lock. Which program stayed on the person's own computer was not seen, because that computer cannot be reached from here. **What changes.** (1) `open-app` looks at the lock before it starts a PC program. When the drive is taken it says so in words, **with the names of the .exe programs that are running** (`personal-os-pc-drive status`), and from a window it asks "Stop it and open this one?" with the buttons "Stop it and open this one" and "Cancel" (nothing is stopped unless the person says yes); on a terminal it says how: `open-app --replace FILE` stops them first and opens FILE, `open-app --stop-exe` only stops them. A refusal that comes a moment later (another program took the drive after the look) is said the same way and is no longer put down to the program. (2) `personal-os-pc-drive status|stop [DRIVE]` (new, Python, about 300 lines) finds the sandbox through the lock: the program that holds it, whose parent and grandparent are both called `bwrap`. A program that has the lock file open but does not stand under a `bwrap` is not taken for a sandbox and is left alone. "stop" ends the outer `bwrap` (the sandbox dies with its parent: in the bench the lock was free after 0.08 seconds, with the program, Wine's services and the leftovers gone) and only when the lock is still held after 4 seconds ends everything below it by force. It touches only the person's own processes, never its own parents, refuses to work as the administrator and asks for no password. (3) What a PC program says on its error channel was lost when it was opened from a window. Now the first 30,000 signs go into a file of the person's own (`~/.local/state/personal-os/open-app.log`, folder 0700, file 0600, the last run), Wine is told `WINEDEBUG=fixme-all` so that only its errors come, and when a program stops at once the window adds the last three lines (without notes; "Wine" and "Windows" in the words of this system; only letters, digits and a few signs; 140 signs each) as "What the system said: ...". The pipe is opened for reading and writing at once, so a program can never wait for a reader that is not there, and the reader throws away what comes after the file is full, so a program that says a great deal is neither stopped nor fills the disk. (4) **Several PC programs at the same time** (this makes the refusal rare; version 0.3.5, which had parts (1) to (3) only, was built, and its image test stopped at one scene of the test itself, so it was not published: see "About version 0.3.5" below). The sandbox of a PC program now starts a small helper in the background, `personal-os-pc-serve` (new, Python, standard library only, 272 lines). It is started without the drive's lock, so the lock still goes with the last PC program, and it ends with the sandbox. It listens on a unix socket in the person's own session folder (`$XDG_RUNTIME_DIR/personal-os-pc/NAME/sock`, NAME being 16 hexadecimal digits made from the drive's path; both folders 0700, the socket 0600); `personal-os-sandbox --pc-serve personal-os-pc/NAME` shows that one folder, and nothing else of the session folder, inside the sandbox. When the drive is taken, `open-app` hands the program over with `personal-os-pc-drive join KIND FILE` instead of refusing it: the helper starts it in the same sandbox, in the same drive and next to the same copy of Wine's background service (as on a real PC), the person's `open-app` waits for it like for any other program, gets its number back and, when it stops at once, the same "What the system said" lines. Only four kinds are handed over (exe, msi, lnk, bat and cmd) and only without extra words. The helper never takes a command from the request: it takes a kind and a file name (written in hexadecimal, so that no sign in it can mean anything), makes the command itself from a fixed table (`wine FILE`, `wine msiexec /i FILE`, `wine start /wait /unix FILE`, `wine cmd /c FILE`, the same as `open-app` uses), accepts only a regular file whose path, with every link resolved, lies inside the drive, runs at most 8 at the same time, and answers with the number of the program and the last 3,000 signs of what it said on its error channel, which the outside prints cleaned (printable signs, at most 20 lines of 300). A file that lies in the drive is started where it is. A file from outside (a USB stick, the Downloads folder) is copied first, because the sandbox shows nothing of the person's folders: at most 300 MB and only when 100 MB are left over, into `drive_c/pc-inbox/RANDOM/NAME` (folder 0700), through descriptors that never follow a link and check the owner, so that a program in the drive that has put a link, a file or a folder of somebody else where the folder should be cannot lead the copy anywhere else; `personal-os-pc-drive tidy` takes the copies away a day later, when the drive is free. Where nothing can take the program (a sandbox that was started before this version, extra words, `--replace`, `--no-sandbox`, a .NET program that needs Wine Mono put into the drive first, `PERSONAL_OS_JOIN=0`) the way of parts (1) and (2) stays: the names, the question, `--replace`. **Checks.** The launcher's suite has 906 checks (was 645): 90 of the helper against a stand-in for Wine (every kind and its command, a way out with two dots, a link out of the drive, a folder that starts like the drive, a file that is not a file, the ending of a file, nine at the same time, a program that keeps the pipe open, a client that goes away, nonsense), 124 of the outside part (a made-up sandbox that says all kinds of things: lines that are too long, numbers that do not exist, control signs, nothing at all, one that goes away; a socket and a folder of somebody else, links in three places, a pipe where a file should be, too big, no room; then the real helper with the real client, one with the other) and the opener's own part against stand-ins. The sandbox's suite, with the real `bwrap`, has 204 checks (was 168): the helper is told its socket and the drive, gets no lock and no terminal, ends with the sandbox, the names that are not allowed are refused, and a helper that is missing or fails changes nothing for the program that was started. 24 deliberate breaks of the new code (the drive check of the helper, links not resolved, a file that is not a file, the ending of a file, the command of an .exe, the limit of 8, the notes of Wine, no check of the folder's owner or of the socket's, a copy without a sandbox that is there, a number above 255, control signs, tidying while something runs, tidying through a link, the size limit, joining with `--replace` or with extra words, the helper that keeps the lock, any name for the folder) were made, one at a time, in a copy: 23 are caught by a test; the one that is not takes away the second of two looks at the socket's owner (the first is made before the copy, the second before the connection, in case the socket was swapped between). On the real Wine 9.0 with the real sandbox, as an ordinary user, on a virtual screen, with Notepad left running in the drive by a program that had ended: a program of the drive was started next to it through `open-app` in 0.19 seconds (no question, nothing said), a program from outside the drive (`Outside Setup.exe`, copied under that name, the original untouched) together with one of the drive in 0.21 seconds, a batch file wrote its mark into the drive and came back with its own number (4) in 0.9 seconds, a program with a window (`winver.exe`) ran next to Notepad and the drive named both, a file that is not a program came back with the number 1, a request for `/etc/passwd` was turned away ("drive"), joining switched off and extra words gave the old refusal with both names (rc 5 after 0.06 and 0.12 seconds), `open-app --stop-exe` ended everything in 0.12 seconds and left nothing running, and after it a plain start of a program took 1.6 seconds and left the fresh copy where it was. The boot test's scene has three ways to leave a program running in the background (`start "" notepad.exe`, `start /b notepad.exe` and Notepad itself as the program; it takes the first one that leaves Notepad running and says which one it was), then starts next to it a program of the drive, a batch file (its number and its mark come back), and a program from outside together with one of the drive, and tries the old refusal with joining switched off. **About version 0.3.5.** Built from commit c195a9d (parts (1) to (3)), image build and boot test of run 49083616715: everything passed except one scene: a program that stays on after the one that started it could not be made there (the scene used `start /b notepad.exe` and found no Notepad running afterwards, the drive free; that run's log did not show what the program had said, so the reason was not seen then. The log of 0.3.6 shows a likely reason: the first start of the scene was refused, in words that say the drive is still taken, because the program of the scene before it had not quite ended (Wine's service stays for a few seconds after the last program), and `start /b` then worked as the second way in the same Wine. That is not proven for the run of 0.3.5, whose log has no such words). What that scene was to show in the cloud (the drive named "busy", the refusal in words, `--replace`) was therefore not tried there, only on the bench; it was not published. **In the cloud** (commit 0865971, 13 December 2026, the tree of which was also checked by the Desktop check, scratch commit 175d965, run 49092726593: all 9 jobs passed). The image build and boot test (run 49092718722) passed in all four parts, UEFI, old BIOS, install and install in old BIOS mode, with no problem line; the audit of the installed system says 97 passed, 0 failed, 2 warnings (the live session's rule that lets its user act as the administrator without a password, and a disk that is not encrypted: both known) and 2 skipped. In the scene "a program that stays on in the background" the first way was refused (the drive was still taken, most likely by the program of the scene before it, and a program with extra words is not handed over), so the scene went on to the second way, which left Notepad running; then: the drive said `busy|program notepad.exe|`; the next program of the drive started next to it, exit status 0 after 0 seconds and no question; a batch file of the drive ended with its own number 4 and left its mark `joined` (the words of the system about the number 4 came back too); a program from outside the drive together with one of the drive, exit status 0 and 0 after 0 seconds; the copy of the outside program was one folder with one file under its own name, and the original was still there; Notepad was still running after all of it; with joining switched off the old refusal came, exit status 5, naming `notepad.exe`; with `--replace` the next program ran (exit status 0, it said the host name), and afterwards nothing was running and the drive was free. **Published** with the workflow "Publish a Personal OS update" (run 49097275025, on `main` at 0865971, which also holds the commit of 0.3.5). Read again from outside: the release `update-stable` is still a pre-release, both signatures are good with the update key (3B09 0835 6A6C F130 A1BE 91BD BF9B 27FF 07F1 CFDF), the hashes of the list and of the package match, and the package holds the helper and the three programs that changed, all executable. PCs with 0.2.3 or later take it by themselves (15 minutes after the start and every night at 03:00) or with "Update now" in Settings, Updates. **Not done:** the person's laptop was not tried (this computer cannot reach it); only exe, msi, lnk, bat and cmd files are handed over (not reg, vbs, msp or others); right after the update, a program that was started before it (its sandbox has no helper) is still refused with the question until it has ended; a program handed over in the moment that the sandbox ends (Wine's service stays for a few seconds after the last program) can be lost, and the person opens it again; the copies in the drive can be read by the PC programs that run there for up to a day; programs that run together in one drive can see each other's windows and memory, as on a real PC (there is one drive; a second one for programs that should not meet is not made). |
| Shortcuts that said "stopped" while the program ran, after 0.3.6 (**version 0.3.7, published as an update on 13 December 2026**: the image build and boot test of commit 293f4d3 passed, run 49116464313) | **What happened.** On 13 December 2026 the person sent two pictures from the laptop (0.3.6): the Downloads folder with `rustdesk-1.5.5-x86_64.msi` selected and, beside it, a small white window with a blue turning ring and no title; and a window that said "RustDesk.lnk ended after 0 second(s), with the code 4 ... If you did not close it yourself, it could not work here". The person asked for all of it to be solved. **The message was false. Cause, found and reproduced** (Wine 9.0, the real sandbox, as an ordinary user, with shortcuts that Wine's own script host wrote and others written by hand). Wine's `start /wait /unix FILE.lnk` cannot wait for the program of a shortcut: it answers **4 at once, whatever the program does** (a shortcut to a program that ends with 0 gave 4, one to a program that ends with 7 gave 4, one to a program that ran for 8 seconds gave 4 after 0 seconds and the program went on; one whose program is missing makes `start` wait, with an error box of Wine's own). The person's Wine (10.0) gave the same number. The launcher took the 4 for a failure of the program and, when the run was shorter than 20 seconds, showed "This program stopped". Alone in the sandbox, the sandbox waits until the last Windows program has ended, so the message came only after the program had been closed (and only if that was within 20 seconds); **next to a program that runs** (the way of 0.3.6: the helper of the sandbox runs the shortcut) the 4 came back at once, which is the "0 second(s)" that the person saw: the RustDesk entry of the Start menu was opened while the installer's window was still there. On the bench, the code of 0.3.6 with a shortcut to `hostname.exe` that Wine had written, opened from the Start menu, said "ended after 3 second(s), with the code 4". (The row of 0.3.3 in SECURITY.md said that a program started from a shortcut gives no exit code, so the message would not appear for it: that was wrong.) **What was changed.** `personal-os-pc-menu launch FILE` reads the texts of a shortcut (Wine's shell writes the length of each text with its closing zero sign: the sign is cut) and prints the program of the drive that the shortcut starts when the shortcut adds nothing to it: no words added, and no other working folder than the program's own. `open-app` then opens that program itself instead of the shortcut: it lasts as long as the program runs, can be started next to another PC program (the helper takes it as a program) and says how it really ended. For every other shortcut `start` is used as before, and its 4 is no longer taken for a failure (the program's own number is not known then). **Checked.** The Start menu program's own test: 196 checks, 38 of them new (the texts of a shortcut in the layout that Wine writes and in the older one, one-byte and Unicode texts, the folder in any letter case, with `/` and with a sign at its end, words added, another folder, a folder that only starts the same, a link in the place of the program, a pipe, a file that is too big, and 2000 damaged shortcuts that must not crash it); the launcher's own test: 956 checks, of them new ones for a shortcut that is opened as its program, one with words added, a number that is passed on and said, and an answer that is no file. Fifteen deliberate breaks of the new code (nine in the reader, six in the launcher: arguments not looked at, the folder not looked at, the closing zero sign kept, the folder compared in a case-sensitive way or only by its beginning, `/` or the sign at the end of the folder not turned or cut, the size and length checks left out, the 4 kept, every number made 0, extra words not refused, an answer that is no file taken, the program not taken as a program, no conversion at all) are each caught by these tests. On the bench with the real Wine 9.0 and the real sandbox, as an ordinary user, with shortcuts that Wine's script host wrote: a shortcut to a program in `Program Files`, opened from the Start menu: exit status 0 after 1.6 seconds, with the program's own output; the same kind of shortcut opened next to a running program (Notepad, opened by its own shortcut): exit status 0 after 0.25 seconds, nothing left running and the drive free afterwards; a shortcut with words added (`cmd /c exit 7`): exit status 0 (Wine's `start`; the program's own number is lost, as before). The boot test now also asks `launch` about the shortcut that 7-Zip's installer made and about two shortcuts that Wine's script host writes in the image, one with nothing added and one with words added: the two that Wine wrote must give `7zFM.exe` for the one with nothing added and nothing for the one with words added, and the answer for the installer's own shortcut must be a program or the word nothing (an installer may set any working folder, and a shortcut with another folder correctly takes the old way, so it is not asked to name the program); the log also gets a line for each of the three with what the reader sees inside it (the program and the texts). The judge's test has five deliberate breaks of those lines that it must catch, and one case that it must only note (Wine's script host cannot be used). **In the cloud** (commit 293f4d3, 13 December 2026, the tree of which was also checked by the Desktop check, scratch commit 8a5e0b2, run 49116466788: all 9 jobs passed). The image build and boot test (run 49116464313) passed in all four parts, UEFI, old BIOS, install and install in old BIOS mode, with no problem line; the audit of the system installed in old BIOS mode says 97 passed, 0 failed, 2 warnings (kernel lockdown is off, which only turns on under Secure Boot and does not apply in that mode, and a disk that is not encrypted: both known) and 2 skipped. In the Wine of the image (10.0) the boot test's scene gave: for the shortcut that 7-Zip's installer made, `launch` printed `Program Files/7-Zip/7zFM.exe` (that shortcut has no words added and no other working folder, so it is opened as the program itself); for the two shortcuts that Wine's script host wrote in the image, the one with nothing added gave `Program Files/7-Zip/7zFM.exe` and the one with words added (`/x`) gave nothing, so that one takes the old way; and 7-Zip, started from its Start menu entry, was running afterwards. (The log's extra line that shows what the reader sees inside each shortcut has the backslashes of the path eaten by the shell's `echo`; that is only how the log line looks, the judged lines show the right path.) **Published** with the workflow "Publish a Personal OS update" (run 49121434401, on `main` at 293f4d3, the commit that was tested). Read again from outside: the release `update-stable` is still a pre-release, both signatures are good with the update key (3B09 0835 6A6C F130 A1BE 91BD BF9B 27FF 07F1 CFDF), the hashes of the list and of the package match (the package is 1,739,992 bytes, sha256 starting 90d4ff48), and the package holds the new reader and the programs that changed, all executable. PCs with 0.2.3 or later take it by themselves (15 minutes after the start and every night at 03:00) or with "Update now" in Settings, Updates. **The white window is not explained.** The small white window with the turning ring in the first picture was not reproduced: it needs the RustDesk file itself (about 26 MB, from its makers' site), which has not been fetched (the person was asked and has not answered), and this computer cannot reach the laptop. Two causes are possible and neither is shown: RustDesk's own window (a Flutter program) not drawing under Wine without a graphics card, or the installer's window waiting for a step of the package. **Not done:** the laptop was not tried; a shortcut that an installer "advertises" (it names no program of its own) is not read and takes the old way. |
| PC programs that could not be opened together, and taking a PC program away, after 0.3.7 (**version 0.3.8, published as an update on 13 December 2026, late in the evening UTC, which was 3 o'clock at night on the 14th in Bangladesh**: the image build and boot test of commit 700f9fd passed, run 49157410273) | **What happened.** On 13 December 2026 the person asked for a way to uninstall applications, wrote that RustDesk still did not work, and then asked for everything to be done so that .exe files run: "I could not run an .exe in any way. I want to run as many at the same time as I like. Where is the problem?" **Cause, found and reproduced** (the real Wine 9.0, the real sandbox, as an ordinary user, with 10 to 30 small real programs). Only one sandbox may use a person's .exe drive. Since 0.3.6 the programs that are opened later start *next to* the first one, through a helper inside its sandbox, but only once that helper listens (its socket exists), which takes a few seconds after the first program is opened. A program that was opened in those seconds found the drive taken and no helper, and was refused ("ended after 0 second(s), with the code 5"); two programs that were opened in the same moment on a free drive both tried to start a sandbox and one of them was refused. Selecting several files and pressing Enter, or double-clicking two installers quickly, does exactly that. Measured on the bench with real programs opened in the same moment: **16 at once: 1 ran and 15 were refused** (the code of 0.3.7); with the change: 10 of 10, 16 of 16 (six runs one after the other) and 30 of 30. Two smaller causes were found on the way: a look at the drive (by the launcher, by `personal-os-pc-drive status`, or by Settings) holds the drive's lock for a moment and turned away a sandbox that started in that moment (the first look of the new queue did exactly that, in the first test run), and the helper took only 8 programs at a time. **What was changed.** (1) `open-app` has a start queue in the drive's own folder (a lock on a file next to the drive): programs that are opened in the same moment take turns for the few seconds that starting takes; the first starts the sandbox and waits until its helper listens (12 seconds at most), the others start next to it. A program leaves the queue as soon as it is handed over, so a long program or a question window never keeps the rest waiting; after 2 seconds of waiting a small window says that PC programs are starting; the longest wait is 4 minutes; `PERSONAL_OS_GATE=0` switches the queue off. (2) `personal-os-sandbox` waits up to a second for the lock instead of refusing at once, and takes away the socket of a sandbox that was ended by force. (3) The helper takes 64 programs at a time (was 8). (4) **Taking a program away:** `personal-os-pc-menu installed` reads the two registry files of the drive and prints the programs that have a name and an uninstall command (not the parts of the layer itself, not updates of other programs, not what the program marks as a system part or as not removable); `open-app --uninstall KEY` hands the key to Wine's own uninstaller inside the same sandbox as the programs (it is refused while PC programs run, and `--replace` stops them first); Settings has a new page, **Installed apps**, with the list and an "Uninstall" button that asks first and names the running PC programs that would be lost. (5) **A check that says what is wrong** (`personal-os-pc-check`, buttons "Check PC programs" and "Stop all PC programs" on the same page): it tries one step after another (the version, the layer, the engine, the memory, the drive, the room on the disk, the sandbox, the screen, the helper, what runs now, what the last PC program said) and then starts one small test program and four at the same moment, in the same sandbox as the person's own programs, and says in plain words what is wrong and what to press. (6) **The list leaves out a program whose uninstaller is gone.** Found with the real 7-Zip in the cloud (see below): 7-Zip's own uninstaller removed its folder and left its note in the drive's list of programs, so the program was still listed after it was gone, and a click on "Uninstall" could only fail. The list (`personal-os-pc-menu installed`) now leaves out a program whose uninstall command starts a file on the C drive that is not there any more: the path is read from the command (quoted, or unquoted, where every start of the text that ends in `.exe` before a space is tried, as a PC does), looked up below the drive's own C folder without following a link and without regard to letter case, and the entry is left out only when no guess is there; anything that cannot be told for sure stays in the list (another drive, a variable or a short name in the path, the system folders, a command that names no path, a drive without its C folder), and the first of the two registry files decides for a key. **Checked.** 1286 checks in the launcher's suite (of them new: the queue, a long program that hands itself over, a question that does not hold the queue, six at once, an old socket, uninstalling with a made-up engine and sandbox); 301 in the Start menu program's own test (of them 105 new for the list of installed programs, 46 of them for programs whose uninstaller is gone: both registry files and the 32-bit view, what is left out, keys that are not plain words, only keys right below the Uninstall key, names cleaned and cut, a link, a pipe, a folder and a file that is too big instead of the registry file, a line that is too long, random bytes, 300 programs at most); 150 in the check's own test; 96 in the helper's; 212 in the sandbox's (of them 8 new); and, among the 3818 of the desktop's suite, those of a test that opens the real Installed apps page on a virtual screen and presses its buttons (the list, the question, a no that does nothing, a yes, the running programs named and stopped first, a failure, an unfinished uninstaller, a second click, a list that cannot be read, the check with its rows and chips, a check that fails, stopping all programs). **14 + 25 deliberate breaks** of the new code (the queue left out, not waiting for the helper, waiting without the socket, holding the queue until the program ends or through a question, an old socket kept, no waiting window, waiting for ever, the sandbox turning a look away, the helper back at 8 programs; the check following links or writing into the person's own log or working for root or keeping odd signs and the names of other systems or leaving its folder or not ending what hangs; the list reading through a link, taking a key with a semicolon, listing system parts, updates and parts of the layer, keeping bars and uncleaned names, no limit, keys deeper down; the uninstall option taking any name, the start of a name, another letter case, a file too, sharing the key read-only, serving others, not saying the number) are each noticed by these tests. **On the bench with the real Wine 9.0 and the real sandbox, as an ordinary user:** the whole check: every step good, a test program started within 2 seconds and ended well, four started together, nothing left in the drive, 5 seconds in all. Taking a program away: a program registered the way an installer does it (a batch file with `reg add`) was in the registry file in exactly the form that the reader expects (`[Software\\Microsoft\\Windows\\CurrentVersion\\Uninstall\\KEY] TIME`, then `#time=`, then the values; written when the sandbox ended), the list printed it with its name, version, maker and size (5120 for the number 0x1400), `open-app --uninstall KEY` ran the program's own command in the sandbox in 3 seconds (the mark file was deleted, the key went), and the list no longer had it. The boot test has three new scenes that do the same with the Wine of the image (10.0): six programs opened in the same moment on a free drive must all run; the check must find nothing wrong and run one program and then four; a registered program must be listed, taken away with its own command and be gone from the list, and a name that is not in the list must be turned away in words (the judge has 27 new deliberate breaks of those lines). **What the first boot test of this version showed.** It failed in the new scene of taking a program away (run 49143815530; everything else passed): the program that the test registers with `wine cmd /c` stayed in the list. A new job of the cloud recipe, **"Taking a PC program away"** (`desktop/tests/uninstall-check.sh`, Wine 10.0 from the image's own package list, in a clean container, as an ordinary user), found why: `wine cmd` is the 32-bit command interpreter, so the test's entry was written into the 32-bit view of the registry (`Wow6432Node`), and Wine's uninstaller runs the uninstall command with its 64-bit tools, where `reg delete` looked in the other view and found nothing. A real uninstaller removes its note in its own view, so this was a fault of the test, which now deletes the entry in both views; it does not change what the person gets. The same job then took away a real program, 7-Zip (the installer is fetched inside the container, from its makers' site, and run with `/S`, its uninstall command made quiet), through `open-app --uninstall`: the folder went, the uninstaller started a copy of itself in a temporary folder and ended at once (so the answer 0 comes after about a second, the sandbox waits for the rest), and the entry stayed in the registry file. That is what the filter above is for: with it the real 7-Zip is listed before and not listed after, with the quoted and the unquoted form of the command. **In the cloud** (commit 700f9fd, 13 December 2026). The Desktop check of its tree (scratch commit 7856a54, which differs from the published commit only in the README, SECURITY and the update notes; run 49156468655) passed in all 10 jobs; the 7 lines of its job "Rail and windows" that say a screen size was not taken are the same in every earlier run (the cloud's screen has no graphics device that can change its size) and are not a result of this version. The image build and boot test (run 49157410273) passed in all four parts, UEFI, old BIOS, install and install in old BIOS mode ("RESULT ... ok" for each), and its scenes of this version gave: six programs opened in the same moment were all running after 5 seconds; the check of PC programs ended with 12 good, 0 to look at, 0 problems and 1 not tried, in 3 seconds, and left nothing in the drive; the list of installed programs had the real 7-Zip and the test program, the test program was taken away with its own command in 3 seconds and was gone from the list afterwards, and asking for it a second time was turned away in words (exit status 2). (The first boot test of this version, commit 92d8340, run 49143815530, failed only in the new scene, for the fault of the test described above; the second one passed.) **Published** with the workflow "Publish a Personal OS update" (run 49163172127, on `main` at 700f9fd, the commit that was tested). Read again from outside: the release `update-stable` is still a pre-release, both signatures are good with the update key (3B09 0835 6A6C F130 A1BE 91BD BF9B 27FF 07F1 CFDF), the hashes of the list and of the package match (the package is 1,755,324 bytes, sha256 starting 93bfbc33), and the package holds the changed programs, all executable. PCs with 0.2.3 or later take it by themselves (15 minutes after the start and every night at 03:00) or with "Update now" in Settings, Updates. **RustDesk is not explained.** Its small white window and its "code 4" were from 0.3.6 and the shortcut message is gone since 0.3.7; the program itself (about 26 MB, from its makers' site) has still not been fetched (the person has not answered), so whether its own window draws under Wine without a graphics card is not known; the new check is the way to see, on the laptop, why any program does not start. **Not done:** the laptop was not tried; the Mac layer is not part of this. |
| Windows apps (Wine) | Tried for real on the installed system in the virtual PC: turning them on took 33 to 50 seconds (275 packages, 405 MB to download, 2.1 GB on the disk, plus 1.4 GB for each person's Windows drive; the .NET runtime from Wine's makers adds 85 MB to the download and, in the Windows drive of each person who opens a .NET program, 0.3 GB), a 64-bit and a 32-bit Windows program ran, Notepad opened, 7-Zip 24.09 was fetched from its makers' site, installed by its own installer and opened, and a Windows program could not read a file in the home folder nor ask anything of the desktop (it is shown through the X11 helper only). Switched off, they cannot be started; switched on again, they can. About 220 to 260 MB of memory for the Windows side with Notepad open. The 3D drivers and the OpenGL library for 32-bit programs and the Vulkan drivers are installed (the test counts them). **Not tried:** large programs (office suites, games), any program that draws in 3D, sound, printing, anything on real hardware. In one of two cloud builds of the same image the window of the .NET test program never reached the screen (the program said it had shown it, the picture showed none, the desktop's list had none); in the other it was in the list at all ten looks. The cause has not been found; the test now prints more about it when it happens. |
| Android apps (Waydroid) | Tried for real on the installed system in the virtual PC, through the switch in Settings: the warning about memory that a 4 GB computer gets, the password window, then Waydroid from its makers' package source and an Android 13 system (1 GB to download, 2.3 GB on the disk) in 58 to 76 seconds. F-Droid's app file from its makers' site, opened like a double-click, started Android, was installed and showed F-Droid itself after 35 to 43 seconds, in a window of its own among the other windows. About 1.2 GB more memory in use with that app open, and 240 MB of data for each person. Apps and memory showed Android's line and stopped Android from there. The audit reports no failure with Android on (three warnings, see SECURITY.md); switched off, Android stops and its memory is free again. **Not tried:** more than that one app, sound, the camera, real graphics hardware. Apps made only for phone processors (ARM) do not run, and there is no Google Play. |
| Windows itself, in a virtual PC (QEMU) | Tried for real on the installed system in the virtual PC, with a small test disc of ours (no Windows was installed or started). The layer was refused with 4 GB of memory and turned on when the computer was said to have 8 GB (40 packages, 38 MB to download, 186 MB on the disk: QEMU 10.0.13, the TPM emulator 0.7.1 and the firmware files from Debian's archive). Two virtual PCs were made and started: with Secure Boot the firmware refused the disc, which is not signed ("Access Denied"); without it the same disc started and said so in its window. The processor's hardware help was in use, the TPM 2.0 card was there with one TPM program, no port was open on this computer, the window was in the desktop's list of windows and the PC in Apps and memory with a memory ceiling of its own. Seen from outside, QEMU's safety cage had no special powers and no way to get them, its own space for files, programs and the rest, and showed it no file of the real home folder (files made for the test were not seen), no settings of the PC, no TPM files and no graphics card. Stopping by force, also by killing the cage's first program, left nothing running and no file; deleting left no file; taking the layer away removed QEMU. A disc image opened like a double-click on the 4 GB test computer was refused with the reason (too little memory for a virtual PC of 4 GB) and made nothing. **Not tried:** a real Windows (installation, drivers, shutting it down from inside), sound and 3D in the guest, a second monitor, real hardware. |
| Mac programs (Darling) | Not ready. It is listed in Settings as "Not ready yet" (iPhone apps as "Not possible"). What the cloud test found out: the release of June 2026 has 21 package files built for Ubuntu 24.04, published on Darling's own page, not in Debian. On Debian 13 the one that draws windows cannot be installed (it wants libraries Debian 13 does not have), so Mac programs with windows are out of reach. The 17 packages for command-line programs install (650 MB on the disk, no part for the kernel, and one program, `/usr/bin/darling`, that runs with administrator rights) and work: within a second the Mac side answers as a Mac (Darwin 20.6.0, macOS 11.7.4 by its own words), and it takes about 550 MB of memory while it runs. It is not a sandbox: a Mac program sees the real files of this computer. A program from outside Debian that runs as administrator, no sandbox and 650 MB are why it is not a switch yet. |
| Google Chrome add-on (`personal-os-add-chrome`) and Chrome as the web browser (`personal-os-browser`, `personal-os-browser-install`; **published with 0.2.4**) | 203 checks of the first and 176 of the other two pass with stand-ins. On the image, in the live session, `personal-os-add-chrome` installed Chrome from Google's server, Chrome showed a page, and its own check passed. **Seen in the cloud** (run 48769551019 of the desktop check, Debian 13 and Chrome from Google's own package source): `personal-os-browser-install --addon-only` packed the add-on (`/usr/share/personal-os/chrome/personal-os-platform.crx`, named in `/opt/google/chrome/extensions`), and Chrome, started by an ordinary user through `personal-os-browser`, loaded it with nothing asked: its own record of the add-on has no reason for it to be switched off, `navigator.platform` and the user-agent data said Windows from the first page of the second start, and from the second page of the first start (the add-on arrives while the first page loads). The request header `sec-ch-ua-platform` still says what the browser is for the very first request after a start (the same as in the other browser, SECURITY.md item 20). **Not seen:** whether a normal window (not the cloud's headless one) shows a note that an add-on was added, and the offer, the password window and the change of browsers on an image. |
| Windows-program sandbox | 212 checks pass with the real sandbox program (bubblewrap). On the image a shell started in it and saw neither the home folder nor `/etc/shadow`, and on the installed system a Windows program run by Wine could not read a file in the home folder. |
| One app cannot take the whole computer (`personal-os-run`) | Seen on the installed system in the virtual PC (4 GB, two processors): a program started with the desktop's shortcut sits in a compartment of its own. A program made to take all the memory, with data that cannot be squeezed, was slowed to a crawl at its mark: in the 150 seconds the test let it run, a clock in another app never paused for more than 24 ms (56 and 9 ms in the two runs before), a small window opened in 36 to 218 ms (41 ms on an idle PC; now and then an opening took 120 to 220 ms), at least 583 MB of the 3884 stayed free, and the desktop was untouched. Without the compartment's limits the same program was ended by the system's last resort after 14 seconds (9 to 14 seconds in the three runs), the clock paused for up to 2.3 seconds (0.9 to 2.3 in the three runs) and one small window needed 2.5 seconds. (An earlier run with higher marks, 60 and 80 per cent, let the program through: 40 MB were free when it was ended. Hence the marks of today.) Eight busy loops on the two processors, as one app: the clock paused for 17 ms at most (9 ms in the run before), a small window opened in 81 to 235 ms. |
| Apps and memory (`personal-os-tasks`) | Seen on the installed system in the virtual PC, with a real browser and file manager: the test clicked the dial on a window's title, the window opened and knew which app was in front, and the test pressed Sleep in a row. A browser with four pages open went from 366 MB to 19 MB in memory (259 MB in the compressed store) in 1.8 seconds, and the PC had 197 MB more free (180 to 200 MB in the three runs); asleep it took no processor time, and it went on 0.4 seconds after its window was called back (0.06 to 0.4 seconds in the three runs). The file manager, which takes only 11 MB, freed about nothing by sleeping: the gain is in big apps. Make fast, Give it everything, Wake all and Close did what they say. **Not tried:** big apps, many apps at once, hours of sleep, real hardware. |
| A patient desktop (`patient-desktop.so`) | Seen in the virtual PC: the library is in the desktop program and in nothing the desktop starts, and a terminal that was stopped on purpose kept its connection through 12000 pointer moves over its window. Without the library, in a test set-up with an older version of the desktop program, a stopped program lost its connection after 1500. |
| The look: every colour, typeface, size, corner, place and text (`personal-os-look`, Settings, Look) | 238 settings in 14 parts (clock, rail, windows and their frames, launcher, notices, terminal, lock screen, programs, login screen and more), four looks and your own, Undo, Original look, saving and using a look as a file, and a folder for your own style files for what has no setting. 997 checks of the helper (every setting, every file it makes, undo, files from others refused whole, hostile text, two changes at once, the root refusal, the login screen's administrator job) and more than 60 on the real Settings page in a window on a virtual screen pass; the files that come with the system are checked against the original look when the image is built. **Seen on the installed system in the virtual PC:** 236 settings (version 0.2.6's image), none changed to begin with; the clock's colours were changed and reached the rail's style (the picture `look-1-clock-colours` shows the hour, the minutes and the seconds each in a colour of their own); the programs that draw the desktop kept running; the light look turned the rail and the notices light and the notices program took it (`look-2-daylight`); going back to the original left no changed setting and no trace of the clock's colours. A window that was open before the change stays as it was until it is started again, as the page says (the terminal in the picture stayed dark). **Not tried on the image:** the other settings one by one (the checks above cover them on made-up trees), the Look page's own buttons by clicking (the test used the helper) and the login screen's look. |
| Updates (`personal-os-update`, Settings, Updates, the package `personal-os`) | **With 0.2.3 (published 11 December 2026; the source now holds 0.3.3):** installs by itself every night at 3 (the default), the button "Update now" needs no password (see "Updates" and SECURITY.md, item 23); a computer that still has 0.2.2 only tells you and asks for the password until 0.2.3 has been installed on it once by hand. Looks, tells you with a mark on the rail and a notice, installs, puts the earlier version back (see "Updates"). 323 checks of the program with the real `apt` on a source of its own (signed, unsigned, another key, expired, a wrong clock, tampered; the three modes; battery; half-done installations; going back; your changed files kept), 237 of building, installing, updating and removing the package and 121 of signing and publishing pass. **Seen on the installed system in the virtual PC, against a made-up source signed with a key made for the test** (the cloud run serves it; the test makes the newer version out of the one in the image, 0.2.1 into 0.2.2): a source signed with another key was refused; the right one offered 0.2.2; the mark and exactly one notice appeared (picture `update-1-page-ready`: the page says "Ready to install", with the notice at the top); installing gave 0.2.2 and kept the earlier version; the installer and its menu entry did not come back; going back gave 0.2.1 and did not offer 0.2.2 again; the test left nothing of itself behind. With nothing to tell, the rail shows no mark (`tour-1-desktop`). **The real source:** the update key was made and the recipe was run for real on GitHub (0.2.0, 0.2.1, then 0.2.2); the published source (version 0.2.2, signed, good until 2027-12-10) was checked from outside: both signatures good, every sum matches. **An installed image read it:** in two cloud builds (images made from the commits fcf6133 and c9f2a84, which carry the public key and the address) the check made from inside the virtual PC, with the key that came with the image, answered "Personal OS 0.2.1 is the newest version." At that time the real source held the version the image has. **A newer version from the real source was tried with the real update program and the real `apt` in a made-up computer that has 0.2.1** (not in the virtual PC): it said "Personal OS 0.2.2 is ready", downloaded 0.2.2 through GitHub's redirects, checked it with the project's public key and installed it (the new "what is new" text and the new files were there, the old ones gone), found nothing newer afterwards, and put 0.2.1 back without offering 0.2.2 again. **Not tried yet:** the same in the virtual PC; the mode "Install by itself", the switch for security fixes, the base system's own updates from the real archive and the **R** after a new kernel were not run there (the program's 323 checks cover them with a source of its own). |
| What it weighs | The installed system (latest cloud run): 597 packages, 1.8 GB of programs (1801 MB) and 2.1 GB of the disk, 455 to 510 MB of memory in use after the start with the desktop, 7.5 seconds in the cloud's slow virtual PC until the system reports itself started (an earlier run said 5.5; the virtual PC varies), the ISO 940 MB. The biggest parts are needed for the rest to work: the browser (380 MB), the graphics libraries (123 MB for LLVM alone), the firmware for Wi-Fi and graphics cards (about 300 MB; real computers need it), the kernel (106 MB). Savings made: a cap on the journal (100 MB on the disk, 32 MB in memory), and the installer now takes with it the X11 tool it needed for its window and the compiler's preprocessor parts that came with that tool (37 MB less on the installed system, 604 to 597 packages). What the listing of this run found and was **not** acted on: translations for 151 languages (128 MB; fewer would mean fewer languages to choose from), the package lists and the package system's cache files (about 183 MB; what removing them would change for the switches and the updates has not been looked at), and a 22 MB program of the automatic-updates package that keeps running (it holds off a shutdown while an update is being installed; without it that protection goes). |
| Launcher (`open-app`, `cmd`, `mac`, `android`) | 645 checks pass (158 of them for the Start menu program, 82 for the program that stops what keeps the .exe drive busy), using stand-ins for Wine, Darling and Waydroid. The Windows and Android routes are also tried for real (see above); the Mac route is not. |
| Apps and memory: all of the memory in parts (`personal-os-tasks --memory`) (**version 0.3.2, published as an update on 13 December 2026**: the image build and boot test of commit 6a07301 passed, run 49032388078) | Checked on made-up copies of the kernel's files (99 checks: the parts add up to the whole and to 100 % in every case tried, also when the kernel's numbers overlap or are missing, with and without the phone system) and in the real window on a virtual screen (76 checks: the parts, the shares, the buttons, a computer whose memory is mostly files kept in memory, a part that cannot be worked out never stops the list of apps); run on a real kernel in the cloud boot test (run 49032388078, a computer with 4 GB: nine parts that add up to 100 % and to 4096 MB). The cloud boot test asks the installed system for it as well and fails when the parts do not add up to 100 %. **Not tried:** a live session that was written to for hours, real hardware, a graphics chip that takes memory from the system. The single programs in a part are shown by the names that the system keeps for them; a program that is not known shows under its own name. |
| App-layer switch, Settings, login screen, look tools, limits for apps, Apps and memory | 3818 checks pass with stand-ins (`desktop/tests/`; 1145 of them are the look helper's and more than 60 open the real Settings window on a virtual screen and click through the Look page; others click through the other pages), among them a made-up desktop that speaks the protocol for the list of windows; another 292 check the app-layer switch with a made-up `apt-get` and `dpkg`. 21 deliberate breaks of Apps and memory were each noticed by the checks. |
| Security settings, audit tool, image scripts and the three cloud recipes | 1313 checks pass on made-up file trees and with stand-ins (among them a new account's home made with the look helper, the log's size limit, the installer's password rule and the rules the recipe for updates must keep); on the image the audit runs for real (see above). |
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

**All of the memory, in parts that add up to 100 %.** Above the apps the window
shows where all of the memory of the computer is, so that no part is hidden:
the apps (listed in the first part), the desktop and its helpers, the system's
own background programs, shared memory and temporary files (in a live session
everything that is written or installed is kept here until the restart: often
the biggest part on a computer with 4 GB), copies of files (given back at
once when a program needs the room), the compressed store, the system core and
its drivers, free memory, and what the computer sets aside before the system
starts (firmware and the memory's own bookkeeping). The whole is the memory
that is built in, so the parts add up to exactly 100 % (the sizes in MB add up
to the whole as well). Each part says what it is for and opens to show what it
is made of, down to the single programs and what each of them is for; a part
that holds a fifth of the memory or more is open when the window opens. What
the kernel does not tell apart ends up in "System core and drivers", never in
nothing. (From a terminal: `personal-os-tasks --memory`.)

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

## Updates

Personal OS looks for updates by itself, installs them by itself every night
at 3, and tells you about it the way a phone or a desktop does: a small mark
appears on the rail (the **U**, or an **R** when the computer should be
restarted), a notice says what happened (once for each new thing), and
Settings, then **Updates**, shows what it is, has a button **Update now** that
does it at once (it asks for no password), and puts the previous version back
if you want that. The computer can also only tell you ("Tell me"), or do
nothing ("Off").

**What is updated.** Two things, on one page. Personal OS itself: its desktop,
Settings, look and tools, as one signed package called `personal-os`. And the
programs the system is made of: the base system's own updates, with its
security fixes marked. Nothing is installed from anywhere else.

**What an update never brings back.** The installer, and its entry in the
desktop's menu, belong to the live session only. They are not in the package
(`image/live-only.list` names them; the build puts them in the image beside the
package), the first start after an installation takes them away, and so an
update, or going back to an earlier version, cannot put them back on an
installed computer. The menu that remains is exactly the package's own, so an
update finds nothing of yours in it and replaces it.

**Three modes** (Settings, Updates; or `sudo personal-os-update set mode
off|notify|auto`):

| Mode | What happens |
|---|---|
| Off | The computer never looks ("Update now" still works). |
| Tell me | It looks every night and tells you. You press Update now. |
| Install by itself (the default) | It looks every night, and soon after the computer starts, and installs every update it finds, with the limits below. It tells you afterwards. |

A second switch, "Security fixes by themselves" (on by default), installs the
base system's security fixes whatever the mode is. Neither switch ever
restarts the computer: after a new kernel the rail shows an **R** and a notice
says so, and you restart when it suits you.

**When it looks.** Every night at 3 o'clock by the computer's own clock (up to
ten minutes later, by chance, so that not every computer asks in the same
second), and a quarter of an hour after the computer starts; a look that was
missed because the computer was off at night happens when it is next on. The
program runs with low priority and never in the live session. "Check now" in
Settings only looks; "Update now" looks and installs at once.

**Update now, and the password.** The button looks for updates and installs
all of them, and asks for **no password**: it has an action of its own in the
system's password window (`org.personal-os.update-now`), which says yes to a
person who sits at the computer and can start only one program,
`personal-os-update-now`, with the word `apply` or `check`. Going back to an
earlier version and changing the mode still ask for the administrator's
password, and so does everything done from far away. What this means for
safety, and how to make the button ask again, is in SECURITY.md (item 23 and
"Decisions you may change"). Version 0.2.2 asked for the password at every
installation, and its Settings page had no such button: they come with 0.2.3,
which must be installed once by hand, with the password, on a computer that
has 0.2.2 (the older program is still the one asking).

**What "install by itself" will not do.** It installs nothing when the battery
is discharging below 40 per cent (it only looks), nothing that would have to
*remove* programs (those wait for you; the page says so), and it finishes a
half-done installation before it begins a new one. A computer whose clock is
wrong is told so instead of being refused with a confusing message.

**What makes it safe to trust.**

- The source is an https address, and the list of what it has is signed. The
  package system checks that signature with the key in
  `/usr/share/keyrings/personal-os-archive.asc`, which came with the system; a
  list signed by another key, an unsigned list, an expired list and a list
  that has been tampered with are all refused.
- That source may deliver **one** package, `personal-os`, and nothing else: a
  rule in `/etc/apt/preferences.d/personal-os` puts every other package of the
  source out of reach. The audit checks that rule (SECURITY.md).
- What is installed is exactly the file that was fetched and checked against
  the signed list, and an older version is never installed by an update (going
  back is its own button, below).
- A file of yours that an update would change is **never overwritten**: if you
  changed it since it was installed, the new version is put beside it with
  `.personal-os-new` at the end; Settings, Updates says how many files were
  kept and where the list is (`/var/lib/personal-os/update/kept-files`).

**Going back.** The version from before an installation is kept. Settings,
Updates, "Put the earlier version back" (or `sudo personal-os-update
rollback`) installs it again; the version you went back from is not offered
again until a newer one comes.

**From a terminal.** `personal-os-update status` says what is known;
`personal-os-update-now` (or `personal-os-update-now check`) updates without a
password; `sudo personal-os-update check`, `apply` and `rollback` do what they
say; `sudo personal-os-update set mode notify` and `set security no` change
the two switches (they are kept in `/etc/personal-os/update.conf`, which holds the
update source's address too). The program's own log is
`/var/log/personal-os-update.log`.

**The owner's part: publishing an update.** The computers look at the address
`UPDATE_URL` in `image/settings.sh` (a GitHub release called `update-stable`
of this repository). **The project has its update key now**: the public half is
`image/update/personal-os-archive.asc` (fingerprint
`3B0908356A6CF130A1BE91BDBF9B27FF07F1CFDF`), the secret half lives only as the
repository secret `UPDATE_SIGNING_KEY`, and the recipe below has published
version 0.2.4 of the source (0.2.0 to 0.2.3 before it; the source holds the newest only). An image built from `main` since commit eb871b8
carries the key and the address. The pre-release v0.1.0 was built before that and
has no update source: its Updates page says "updates are not set up in this
build". The pre-release v0.1.1 (build 48527100268) has them; it holds version 0.2.1, so the real source offers it 0.2.5. The one-time set-up, for the record (or to replace the key):

1. On a computer you trust, run `sh image/update/make-signing-key.sh DIR`. It
   writes the public key (`personal-os-archive.asc`) and keeps the secret key in
   `DIR`.
2. Store the secret key as the repository secret `UPDATE_SIGNING_KEY` (Settings
   of the repository, Secrets), and commit the public key as
   `image/update/personal-os-archive.asc`. Anyone who holds the secret key can
   send programs to every computer that trusts it: keep it nowhere else and
   give it to nobody.
3. Build and publish an image that has the key in it (the first computers need
   it to trust anything).

For each update after that: raise `OS_VERSION` in `image/settings.sh`, push to
`main`, and run the recipe "Publish a Personal OS update" (Actions tab,
`.github/workflows/publish-update.yml`) with the same version. It tests the
update programs, builds the package from that commit, signs the source, checks
the result the way a computer will, and puts it in the release. Computers find
it within a day. The signature of the source is good for a year, so run the
recipe at least once a year even with nothing new, or computers will say they
cannot check the source.

**Environment variables for tests.** Everything the program reads or writes
can be moved with `PERSONAL_OS_UPDATE_*` variables (listed at the top of
`launcher/bin/personal-os-update`); the tests use them to work in a folder of
their own. `PERSONAL_OS_UPDATE_ALLOW_ANY_URL=1` lets a test read an `http`
address; a real computer never sets it.

## What is in this folder

```
launcher/       open-app, the Windows-program sandbox, the Start menu of PC programs, command wrappers, and their tests
desktop/        the session starter, login screen, Settings, the app-layer switch
                (personal-os-module) and its layer files, the look helper, and their tests
image/          live-build configuration, build.sh, run-vm.sh, verify-iso.sh, check-packages.sh,
                boot-test.py (starts and installs the image in a virtual PC), art/ (draws the pictures),
                bootloaders/ (the boot menus of the stick)
image/update/   the package personal-os and its updates: building the package, making and signing
                the update source, making the key, publishing, and their tests
security/       audit tool, first-start hardening, and their tests
.github/        the recipes: build the image, publish a release, publish an update (workflows/)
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
   address) and the name of the release, which is `v` and the version of the
   system inside that image (for a build of version 0.3.4: `v0.3.4`; the
   recipe refuses any other name, so that the number on the release page is the
   number that the system shows). A box, ticked by default, makes it a
   pre-release; untick it for a normal release that everybody sees as the latest.
   It checks that the build went green and that the image matches its checksum,
   and then publishes that image as it is, with its file named after the version
   (`personal-os-0.3.4-amd64.iso`) and its notes saying so. Nothing publishes
   anything by itself.
5. If the run turns red, open the step that failed. When the build itself
   failed, **build-log** on the run page shows what went wrong; when the test
   failed, its report and pictures are in the step "Start the image in a
   virtual PC". The ISO is kept in both cases, but a red run's ISO is not one
   to install.

### What the cloud build tests

After the build, `image/boot-test.py` starts the new ISO four times in a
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
   the page for drives (it presses the switch for a separate drive D:), makes
   an account, waits for the end and lets the PC restart from the disk. It
   then checks what the installation left on the disk: the table, drive C and
   drive D with their sizes, the boot partition, the lines of the file that
   lists the drives, and that the account's home folder is on drive D and can
   be written to. At the login screen it types a wrong password, which must
   be refused, then the right one, and checks the installed system from
   inside, among them the whole way of an update: the test computer serves a
   made-up update source (a newer Personal OS, signed with a key made for
   the test) and the installed system has to refuse a source signed with
   another key, find the newer version, show the mark on the rail and the
   notice, install it, put the old version back, and leave everything as it
   was. Then it asks for administrator rights the way a desktop program
   does and expects the password window, and it works the screen lock with
   the keyboard: lock, a wrong password, the right one.
   The same installation is made once more on a PC in old BIOS mode, with
   the disk left whole as drive C:; there the test reads the table (a
   classic one), the drive and the report of the installed system, and stops
   before the longer tests.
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
   test radios) is joined with its password. The look is changed the way a
   person or a script changes it: the clock's hour and minute get colours of
   their own and its seconds are switched on, a picture of the rail follows,
   then the light look is taken (the notices program is given a notice) and
   the original look comes back. The rail, the notices program and the window
   manager must be running after each step, and the colours must be in the
   files they read.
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
sudo env WITH_BROWSER=0 EXTRA_PACKAGES="fwupd" sh image/build.sh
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
| Firmware updates from the PC's maker, including new Secure Boot certificates (`fwupdmgr update`) | `fwupd` |
| Chinese, Japanese and Korean fonts (large, about 90 MB installed) | `fonts-noto-cjk` |

Bluetooth (mice, keyboards, headphones, speakers, phones) is in the image
already: Settings, Bluetooth. It is off until you switch it on there, and other
devices cannot see the computer (see SECURITY.md, item 13). Packages you add
are not reviewed by Personal OS, and `verify-iso.sh` reports a `FAIL` if one is
a network service that Personal OS forbids (see SECURITY.md).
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
   In **VirtualBox on a Windows PC**, what the log of a person's virtual PC
   points to: 4096 MB of memory (all of what is given is in use within a
   minute, so 8 GB on a 16 GB computer leaves Windows short), 2 CPUs, Video
   Memory 128 MB with the VBoxVGA graphics controller and 3D off, and Scale
   Factor 100 % (125 % magnifies the picture and blurs it). If the log says
   "Snail execution mode", Windows is running VirtualBox through its own
   hypervisor (Memory integrity under Core isolation, or Virtual Machine
   Platform, being on); that is slower, and switching those off is a choice
   about Windows's own protection that only you can make. Since version 0.2.9
   the picture follows the size of the window by itself.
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
     which has not been tried: practise it in a virtual machine first. (The
     installer of the next ISO has a simpler page for the drives instead:
     it erases the whole disk you choose, with room for a drive C: and
     optionally a drive D:, and cannot install next to another system.)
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
login screen, locks after 5 minutes without input (not while a song or a video plays), and asks for your own
password both times.

**Keys:** Windows key + D opens the launcher, + E the file manager, + Enter a
terminal, + L locks the screen, Print takes a picture of the screen and + Shift + S of an area you mark. Ctrl + Alt + Delete offers lock, log out,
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
- **Bluetooth:** included, off until you switch it on (Settings, Bluetooth).
  It has been tried against a made-up Bluetooth service only, not yet on real
  radios. A Bluetooth keyboard or mouse cannot be used before it is switched
  on, so keep a wired or built-in one for the first time.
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
sh launcher/tests/phone-tests.sh    # the Android set-up program, with real gpg
sh launcher/tests/browser-tests.sh  # making Chrome the browser, the offer, and the order of the windows when it is added
sh launcher/tests/usb-tests.sh      # the USB stick writer, on a made-up root with made-up disks (never a real disk)
sh launcher/tests/vm-tests.sh         # virtual PCs and their safety cage, with real bubblewrap around a stand-in for QEMU
sh desktop/tests/run-tests.sh         # session starter, login screen, Settings logic, look helper, limits for apps, Apps and memory, build switches
sh desktop/tests/module-tests.sh      # the app-layer switch, with made-up apt-get and dpkg
sh launcher/tests/update-tests.sh     # the update program, with the real apt in a folder of its own, a signed source and a made-up PC
sh image/update/tests/package-tests.sh   # building the package personal-os, installing, updating and removing it
sh image/update/tests/publish-tests.sh   # signing and publishing an update, with a stand-in for GitHub's gh
python3 -I security/tests/check-update-workflow.py .github/workflows/publish-update.yml   # the safety rules of that recipe (prints nothing when they hold)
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

A `.exe` or `.msi` file that is opened from the file manager goes the same way, also when the file
manager asks whether to execute it and also when the file has the execute mark: a hook of the kernel
(`/etc/binfmt.d/personal-os-exe.conf`, registered by the package and at every start) hands any file that
begins with the two letters `MZ` to `open-app`, which refuses to run as administrator, and the file types
are pinned to `open-app` in the desktop's `mimeapps.list`. If the layer is off or something is missing,
a window says so and what to do; the first time, a window says that the Windows drive is being made.

Windows programs live in your Windows drive, a folder of your own
(`~/.local/share/personal-os/wine/default`, about 1.4 GB when new). It is made
the first time, or with `open-app --prepare-exe`. A Windows program sees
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

## Making a USB stick

Programs such as Rufus or balenaEtcher, which put a disk image on a USB stick, cannot run in Personal OS's
Windows layer: they ask Windows' own disk service for a raw disk, and Wine has none. So Personal OS has a
program of its own, **Make a USB stick** (in the menu; `personal-os-usb`), made for this computer. It asks for two
things, a disk image file (a `.iso` or `.img`; the file is looked at first, and a file that is no disk image is
refused) and a USB stick or SD card, and says plainly that everything on the stick will be erased. The password
window (`org.personal-os.usb-write`) asks for the administrator's password **every time**, for every kind of session.
The program then wipes the start and the end of the stick, writes the image, and reads it back to compare it with
the file. A stick that is the computer's own disk, one that holds a mounted folder other than the usual
removable-media one, the stick that the image itself is on, a write-protected stick and one that is too small are
refused, and the stick's size on screen is the one the writer checks again. "Stop" is possible all the time; the
window says plainly whether nothing, half an image or a not-yet-checked image is on the stick. When a program such as
Rufus is opened anyway and stops, the message that appears offers a button that opens this one.

## Customizing

Three levels, from the quickest to the deepest.

**In the running system, for one person: Settings, then Look.** Everything
that Personal OS itself draws is a setting, 238 of them in 14 parts: the
colour, typeface, size and thickness of each part of the clock (the hour, the
minutes, the seconds, the date), the rail's edge, width, gaps, order and what
is on it, the words under its buttons, the launcher, the notifications, the
window frames and their buttons, the terminal, the lock screen, the style of
the programs, this Settings window and the login screen. A change shows at
once; programs that are already open take it when they are started again.
The clock has a page of its own, **Settings, then Clock** (pressing the clock
on the rail opens it as well): a picture of each design to press (the digits
one above the other, the digits in one line, two cards like a flip clock, a
round watch with hands) and the colours, size and form of the time and date.
The wallpaper has one too, **Settings, then Wallpaper**.
Four looks come with it (Dawn, Daylight, Midnight, Forest). Choosing one
replaces the colours, typefaces and shapes you changed (not the places and
texts), and **Undo** takes it back. "Reset" next to a setting, "Reset this
part" and "Original look" go back to what came with the system. "Save as a
file..." keeps your look in one small file to share, and "Use a file..." takes
one somebody gave you (such a file can only hold settings, nothing that runs).
The login screen is made like the look only when you press its button, and
asks for the administrator's password.

The same from a terminal (`personal-os-look --help` has the whole list):

```sh
personal-os-look list [--changed] [PART]     # every setting and its value
personal-os-look set clock.hour.color '#22dd66' clock.seconds yes
personal-os-look reset clock.hour.color      # or a whole part (clock), or: all
personal-os-look preset midnight             # without a name: the looks there are
personal-os-look undo                        # the last 30 changes can be taken back
personal-os-look export my.theme             # and: import my.theme
personal-os-look wallpaper FILE              # a JPEG or PNG; "default" for ours
personal-os-look check                       # looks for problems in your files
```

Your choices are kept in `~/.config/personal-os/look.conf`, plain
`name=value` lines. The files in `~/.config` that say "personal-os-look" at the
top are made from it (the rail, the launcher, the notifications, the terminal,
the lock screen, the window theme, the programs' style) and are made again
whenever a setting changes, so they are not edited by hand. **For what no
control covers,** each program has a file of your own in
`~/.config/personal-os/custom/` (`personal-os-look custom` lists them: style
files for the rail, the windows, the programs and Settings; settings for the
launcher, the notifications, the terminal and the lock screen; extra rail
settings). It is added at the end of the made file and survives every change of
look. Android apps each get a window of their own; for the one big Android
screen instead: `waydroid prop set persist.waydroid.multi_windows false`.
What a program draws itself (a web page, an app's own colours) is that
program's to set.

**In the running system, for everyone on the PC** (as administrator):

| What | File |
|---|---|
| The login screen: its picture, the clock, what a session starts | `/etc/personal-os/greeter.conf` (the lines between the two "personal-os-look" marks are written by the button "Use this look on the login screen"; your own lines outside them stay) |
| The login screen's colours and sizes | made from a person's look by that button into `/etc/personal-os/greeter.css` (replaces the built-in style sheet); your own additions, added at its end and never overwritten: `/etc/personal-os/greeter-custom.css` |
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
