# Security

Personal OS is **hardened and checkable. It is not "fully secure"**, and no
operating system can honestly be called that. This file says what is set, how
to check each setting, and what is *not* covered, so nobody has to guess.

## Status (11 December 2026)

| Part | State |
|---|---|
| **The image (ISO)** | Built in the cloud. `image/verify-iso.sh` passes on it. Every build is started in a virtual PC by `image/boot-test.py` (README, "What the cloud build tests"). **Never started on a real computer.** |
| Secure Boot | In the virtual PC, with Secure Boot switched on and the firmware's standard keys, the live session and the installed system both start, and the kernel reports its lockdown mode as active. A real PC's firmware has not been tried (item 15 below). |
| The audit on a running system | Run by the test inside the live session and inside the installed system: no `FAIL` in either. The warnings are the expected ones (item 7 below; "the disk is not encrypted" on the installed system). |
| Installer and the first-start step | Run by the test: default answers, "Erase disk" (the installer of the published ISO), empty virtual disk. Afterwards the live user, the automatic login, the passwordless `sudo` and polkit rule, and the installer are gone, the root password is locked, and the package sources are the https ones. **Not tried:** disk encryption, installing next to another system, manual partitioning. |
| Login screen | Run by the test on the installed system: a wrong password is refused and the screen says so, the right one starts the desktop, and afterwards the login program is gone and the text login on the first console is off. The audit's `LOGIN` checks pass there. **Not tried:** more than one account, a locked or expired password, another keyboard layout at the login screen. |
| Screen lock and password window | Run by the test on the installed system: the lock comes with its shortcut, stays shut for a wrong password and opens for the right one; a request for administrator rights made without a terminal waits for the password window. The lock after 5 minutes without input and the lock before sleep have not been waited for. |
| Desktop, web browser and `.exe` changes after 0.2.2 (**version 0.2.3, published as an update on 11 December 2026**) | Checked with stand-ins: the desktop's suite, the look helper, this suite and the package tests (the numbers above). Seen in the cloud (the desktop check, run 48647684202: Debian 13, labwc 0.8.3, waybar 0.12.0, Chromium 156, a headless screen): the screen-size program with the real `wlr-randr` (set, give up by itself, keep, put back at the start, forget); Chromium follows the setting of its title bar's buttons; the browser's User-Agent line, `navigator.platform` and `sec-ch-ua-platform` say what the files below make them say; windows start beside the rail in every case tried. **Seen on the image in the virtual PC** (the build and boot test of run 48740567113, which passed): the screen-size program, the program for a picture of the screen and the lock's wait for a song or a video ran for real, and a program with the execute mark was started through the kernel's hook for .exe files. **Not tried:** a real screen, and a double-click on a .exe in the image's file manager. **Checked by hand, with the real files of earlier versions:** the keys, menu and start-up list of the images v0.1.0 and v0.1.1 and of 0.2.2 (taken from the history of this repository) were replaced by this version's by the start of the desktop, with nothing said and no file left over. What changes in what is trusted: items 20, 21 and 22 below. |
| Web browser, pointers, power page, screen size, start-up menu and a few more after 0.2.3 (**version 0.2.4, published as an update on 11 December 2026**) | Checked with stand-ins: the two programs that make Google Chrome the web browser (176 checks: the answers of the offer window, the password window, nothing taken away when a step fails, an open old browser, the add-on for Chrome packed with the real python3 and openssl and then taken apart with its signature verified, a second run that changes nothing, a later add-on version that keeps its name, hostile environment variables ignored on a real computer), the update step that packs the add-on again (14 checks), the new polkit action, the file types, the hidden entries of the two browsers and the boot test's own judge (this suite), the screen-size program's new search over smaller sizes when one is refused (166 + 75 checks), the Settings words for a refused size, the question window with a third button, and the desktop's suite (1784). **Seen on the image in the virtual PC** (the build and boot test of run 48788745411, which passed on its third run: the first two failed for faults of the test, one of them a window of a small .NET program that was sometimes missing from the desktop's list for a cause that was not found; the check now tries up to three times): the Web entry, the file types, the rail button and the password action are wired, the offer stays quiet in the live session, the boot menu writes nothing before the picture, and the screen-size program knows that it runs in a virtual PC. **Not tried yet:** the offer window, the password window and the whole change of browsers on an image (the boot test never adds Chrome to the installed system), a real screen, and the three new things in the person's own VirtualBox. What changes in what is trusted: items 9, 20 and 24 below. |
| The stop message, the file manager's words for kinds of files and a screen that follows the window of a virtual PC, after 0.2.4 (**version 0.2.5, published as an update on 11 December 2026**) | Checked with stand-ins: the launcher's measure of the seconds that a PC program ran (the kernel's count, never less than 0; five checks that fail on the old program), the update step that makes the system's list of file kinds from our own list (14 checks, also with the real `update-mime-database`), the words of all 971 kinds that this base system has (none names another system), the screen program's new `follow` (48 checks with a made-up `wlr-randr` and a made-up list of the kernel: a bigger and a smaller window, the same size twice, a chosen size, a size that is being tried, a refusal, two screens, only one at a time, the end when the desktop is gone), the Settings words, the boot test's own judge, and the desktop's suite (1838). What changes in what is trusted: one more program runs in a virtual PC (not on a real computer), as the person: `personal-os-screen follow` reads the kernel's own message socket and the kernel's list of sizes (`/sys/class/drm`), which anybody may read, and runs `wlr-randr`; it opens no network connection, needs no rights, writes no file and takes nothing from a window or from the network. The update's `postinst` runs `update-mime-database` as the administrator on one file of the package. **Seen on the image in the virtual PC** (the build and boot test of run 48810162350, all three starts passed): the file manager's words for the kinds of files are ours (0 of 970 kinds name another system), nothing takes half a percent of a processor at rest; and in the cloud with the real labwc and wlr-randr (desktop check, run 48810120122) the screen took the sizes that `follow` asked for. **Not tried yet:** the stop message and `follow` on an image, and the whole of this in the person's own VirtualBox. |
| The Start menu at the bottom and half as big, after 0.2.5 (**published as version 0.2.6**, 12 December 2026: the image build and boot test of commit da59097 passed, run 48841881042) | Checked with stand-ins and with Debian 13's own programs: the made file of the launcher (place, distance from the edge, size; a place and a distance of your own; values that are refused; the entry height in pixels), the power list that stays in the middle (security suite, 1210), and in the cloud (desktop check, run 48838444514: fuzzel 1.12.0 takes the file, the list is 362 x 196 pixels against 728 x 410, 6 pixels from the bottom edge and from the rail, the power list is in the middle). What changes in what is trusted: nothing. It is the same launcher program, started by the same button and keys, with each program it starts still put into a compartment of its own (`launch-prefix=personal-os-run`); only the place and size of its window and one line of its file (`line-height` with its unit) changed, and one new number (`launcher.margin`, 0 to 300) that the look program checks like every other. **Seen on the image in the virtual PC** (boot test, run 48841881042): the open Start menu sits in the bottom left corner beside the rail at 386 x 196 pixels; the security audits of the image passed (97, 102, 100 and 98 passed, none failed); the update test went from 0.2.6 to a made-up 0.2.7 and back. **Not tried yet:** the person's own screen. |
| The Wallpaper page and "Change wallpaper", after 0.2.6 (**published as version 0.2.7**, 12 December 2026: the image build and boot test of commit da30aab passed, run 48856535191) | Checked with stand-ins and the real look program: the page in a window on a virtual screen (101 checks), the desktop's menu, the entry in the list of programs, the files that come with the system. What changes in what is trusted: nothing. The pictures are 11 JPEG files made by a program of this project from numbers (no picture of anyone else's is used) and installed as plain files of the package under `/usr/share/personal-os/wallpapers/`; choosing one is the old, checked `personal-os-look wallpaper FILE` (it accepts a JPEG or PNG file of up to 40 MB, nothing else, and refuses a name with a quote, a backslash or a line break). The page reads the list of pictures from `index.txt` in that folder and ignores a line that is not `NAME.jpg|Title|one line`, a name that is not plain letters, digits, `_` and `-`, a link and a file that is not there. **Seen on the image in the virtual PC** (boot test, run 48856535191): the page, the Look page's button and the Wallpaper entry of the Start menu, a change of the picture on the running desktop and back; the security audits of the image passed (97, 102, 100 and 98 passed, none failed); the update test went from 0.2.7 to a made-up 0.2.8 and back. **Checked from outside after publishing:** both signatures of the update source against the key the images trust; the package is byte for byte the one built here from the same tree. **Not tried yet:** the person's own screen. |
| The Clock page, four designs of the clock, and a rail that starts again, after 0.2.7 (**published as version 0.2.8**, 12 December 2026: the image build and boot test of commit b0cb102 passed, run 48946043393) | Checked with stand-ins and the real look program: the page in a window on a virtual screen (137 checks), the program that draws the watch (129 checks), the look helper (997 checks) and the real window manager and rail in a window-less desktop (all four designs, three places of the rail). What changes in what is trusted: one new program, `personal-os-clockface`, run by the rail as the person; it reads only its arguments (numbers, six-digit colours, and a date form that the look program has already checked: no quote, angle bracket, brace, backslash or line break, 40 letters at most), refuses anything else, passes the date form to `date` as one argument (no shell reads it; a form with `$(...)`, back quotes and quotes is printed, not run: tested), escapes `&`, `<` and `>` for the rail's markup, and writes one picture file, through a temporary file of an unpredictable name that is moved over the old one (a link left in its place is replaced, not followed), into the person's own runtime folder, or the cache folder when there is none; never into `/tmp`; the folder is made private (mode 700). The look program, when the rail's files changed, runs `pkill -u UID -x waybar` (only the person's own rail), waits until it is gone, and starts `waybar` without a shell and with the environment it had; with no desktop it sends the old signal and starts nothing. The Settings page draws small pictures of the designs from the person's colours (every value is escaped before it is put into the picture). The cloud recipe of the Desktop check got one more Debian package for the watch (`librsvg2-common`) and one more stage; its safety rules are unchanged (no extra rights, no secrets, only GitHub's own actions). The boot test now also changes the design four times in the virtual PC and fails when the rail is not one new rail after each change, when the toolkit cannot read the watch's picture, or when the clock does not go back; the image build stops when the toolkit cannot read a picture that the program makes. **Tried on the image** (cloud run 48946043393): the boot test changed the design four times in the virtual PC, and each time there was one new rail, the toolkit made the watch's picture, and in the end the clock went back to the digits. A first run (48941205799) failed on a count in the test's own script, not in the product; the count is fixed. After publishing, the signature, the sums and the content of the update source were checked from outside. **Not tried yet:** the person's own screen. |
| The screen follows the window of a VirtualBox virtual PC, and sizes within the video memory, after 0.2.8 (**published as version 0.2.9**, 12 December 2026: the image build and boot test of commit 94ab58d passed, run 48952722207) | Checked with stand-ins: the screen program's own test (82 new checks: the request against the driver's header, the device kept open and given up, a busy or not yet allowed device, the fitted sizes), 21 package checks for the update step and the rule, and the system's own checker for rule files (`udevadm verify`) on the rule; seven deliberate mistakes were each caught. What changes in what is trusted: **`/dev/vboxuser` is open to every account** (mode 0666, by a udev rule, on a virtual PC made by VirtualBox; there is no such device on other computers). It is the small device that the driver offers to programs of a person, as the makers' own guest tools expect, and the driver refuses through it the requests that only trusted programs may make (credentials, shared modules, core dumps, hot-plugging, statistics and the reports of some facilities; read in the driver's source) while it allows the one that is used here, the graphics ability. The system's own device (`/dev/vboxguest`) stays for the administrator alone; a check reads the rule file (one rule, none that runs a program or imports anything). The screen program opens the device read-write, makes that one request and keeps the device open while it runs; it does nothing else with it, and nothing with the network. The update step asks udev to read its rules again and to apply them to that one device (`udevadm trigger` with a match for it), nothing else. The sizes it gives a screen are only ever made smaller, to what the video memory holds. **Tried on the image** (cloud run 48952722207): the boot test of the build passed with this change in its virtual PC (UEFI, BIOS and the installation; that PC is not a VirtualBox one, so the new device is not there and nothing is asked of it). After publishing, the signature, the sums and the content of the update source were checked from outside. **Not tried yet:** the request itself has been checked against the driver's header and source but not yet run against a real VirtualBox host. |
| The taskbar at the bottom of the screen, after 0.2.9 (**published as version 0.3.0**, 12 December 2026: the image build and boot test of commit b07546e passed, run 48958012832) | Checked with stand-ins and the real look program: the look helper (1059 checks), the real window manager and rail in a window-less desktop (windows stay above the bar; all four clock designs at four places of the rail) and a test of the boot test's own judge of the desktop (26 checks, 10 deliberate mistakes caught). What changes in what is trusted: nothing. The change is in the files that the look program makes for the rail (its list of things, its place and its style): the same program, run by the person, writing into the person's own home folder; no new program, no new right, no change to the update step or to the recipes. |
| The installer's page for drives and its disk step, after 0.3.0 (**version 0.3.1, published as an update on 12 December 2026**: the image build and boot test of commit 9fdaa0f passed, run 49002238946); it reaches a PC only with a new ISO, and none is published yet) | Checked with stand-ins and in the cloud (README, the row about the page for drives): 146 checks of the step on a made-up computer, the audit's new checks with deliberate breaks, the launcher's tests, the boot test's own parts, and in Debian 13's real installer (a container, no disk touched) the real partition and file system tools on files, the installer's real mount and fstab steps, and the real installer with the page, which ran the step up to its refusal of a disk that is not there. **What changes in what is trusted:** the installer has a program of ours that erases a disk, as administrator, inside the installer (live session only: the update package never holds it, and the first start after an installation takes its folder away with the rest of the installer's files). It acts only on what the page's file names. That file is written by the installer itself (as administrator) into `/run/personal-os-install`, a folder that the launcher makes through `sudo` (the administrator's own, mode 755) and from which it first takes away an older file. The step reads the computer's disks again and refuses a disk that is not there, whose size is not the one the page showed (so a disk that got another name since is never taken for the chosen one), that the live system runs from, that is read-only or too small, or whose name is not an ordinary disk's (`sd`, `vd`, `xvd`, `hd`, `nvme` and `mmcblk` names; never a partition); a refusal changes nothing (the tests count the commands that write). Every program is run with its arguments as a list, never through a shell; the table is written with one `sfdisk` script that the step makes from numbers it works out itself; the names and models of disks are cleaned to letters, digits and a few signs before they reach the page's data file or the screen. No new network access, no new right for a normal user, no change to the update step or to the recipes. The simple page offers no encryption (item 6 below). |
| Login screen buttons, window buttons, Chrome's install window, key repeat and a USB stick maker, after 0.3.0 (**version 0.3.1, published as an update on 12 December 2026**: the image build and boot test of commit 9fdaa0f passed, run 49002238946)) | Checked with stand-ins and with the real window programs on a virtual screen: the greeter's two buttons and its key-repeat filter (30 checks with the real greeter), the rule for the login screen's account (the row "Administrator rights"), the setting that the toolkit reads first for the window buttons (the look helper's 1078 checks, and the package's step that makes the store's list again, with the real program: 15 of the package tests' 273), the order of the windows when Chrome is added (184 checks of the browser programs), and the USB stick writer: 142 checks of the root program on a made-up root with made-up disks (every refusal, the wipe, the read-back, the stop at each point, a deliberately damaged copy, a deliberately failing write) and 132 of its window with the real program behind it. **What the made-up disks cannot show** (the real kernel's exclusive open of a disk, the flushing of its cache): the boot test now plugs a real USB stick of 128 MB into the virtual PC and has the program write a test image to it, read it back and refuse a disk that is no stick; it did so in run 49002238946 (one usable stick listed, no disk that is no stick offered, the refusal of the system disk seen). |
| Screen scale, brightness, pointer speed, battery, Bluetooth and the memory view, after 0.3.1 (**version 0.3.2, published as an update on 13 December 2026**: the image build and boot test of commit 6a07301 passed, run 49032388078) | Checked with stand-ins and with the real programs on a virtual screen (counts in the README, same row). What matters for safety: Bluetooth is **off until it is switched on** (the radios are blocked by the update that brings the service, and at the first start of each new session); the computer is never made visible to other devices; the pairing helper answers only for the device that is being paired, and the names that devices call themselves are cleaned before they are shown (made-up service, 141 + 124 checks). The Bluetooth service is stock BlueZ from the system's own package source and runs only while it is wanted. The screen, brightness, pointer and battery programs run as the person's own account and change nothing outside the person's own settings, except the backlight files that the login service or `brightnessctl` is asked to change. The memory view (`personal-os-tasks --memory`) only reads kernel files and the person's own processes; other people's programs appear only as numbers (99 checks on made-up kernel files, 76 on the real window). **In the virtual PC (run 49032388078, a computer with 4 GB):** the installed system's own Apps and memory (`personal-os-tasks --memory`) told nine parts that add up to exactly 100 % and to 4096 MB, the memory that the computer has, of which the kernel counts 3884 MB for programs; the other 212 MB are the part "Set aside at start-up". Apps 532 MB (13 %, with a web browser, a terminal and the file manager open), desktop and helpers 101 MB (2 %), system background programs 19 MB (1 %), shared memory and temporary files 8 MB, copies of files 1306 MB (32 %), the compressed store 5 MB, system core and drivers 198 MB (5 %), free 1715 MB (42 %); the cloud boot test fails when the parts do not add up to 100 % or to the whole (the first cloud run of 0.3.2, 49026918985, failed only because that check had been put into the wrong report; the installed system had told the parts well). **Not tried:** a live session that was written to for hours, real hardware, a graphics chip that takes memory from the system. |
| PC programs in the Start menu, after 0.3.2 (**version 0.3.3, published as an update on 13 December 2026**: the image build and boot test of commit d5c180a passed, run 49044487950) | Checked with made-up drives and with the real programs (counts in the README, same row). What matters for safety: the program that reads shortcuts (`personal-os-pc-menu`) treats the .exe drive as untrusted, because a program in it can write any file there: folders are opened one step at a time and a link is never followed; only ordinary files of 76 to 65536 bytes that start like a shortcut are read, with every length checked (3000 damaged shortcuts from a fuzzer and 300 damaged files: no crash); names are cleaned of control signs, line breaks and look-alike spaces and are at most 60 signs; an entry holds only a 12-sign number and the fixed command `personal-os-pc-menu run NUMBER`, never a path from the drive; the number is looked up in a list that only the program writes (mode 0600, kept next to the drive, not in it, so the sandbox does not show it), the shortcut is checked again when the entry is used, and the program then starts only through `open-app`, inside the sandbox like every other PC program. It touches only entries that carry its own mark (ordinary files, never links), refuses to work as the administrator, asks for no password and adds no package. **In the virtual PC** (run 49044487950) the real 7-Zip installer's two shortcuts became one entry (the help shortcut was left out) and the entry opened 7-Zip in the sandbox. **Not tried:** real hardware; installers other than 7-Zip's. A program started from a shortcut gives no exit code (Wine's `start` does not wait for it), so the "stopped at once" message does not appear for it. |
| The desktop of laptops, after 0.3.3 (**version 0.3.4**, published on 13 December 2026) | Checked with stand-ins, with the real programs on a virtual screen and, for the cause, with a made-up laptop (README, the row of the same name: what happened, the cause, the changes and the check that starts the whole desktop). **What changes in what is trusted:** one new small program, `personal-os-rail-poke`. It takes one number (1 to 30; anything else is refused with exit status 2), looks through the running programs (`/proc/PID/status`: name, owner and the list of signals taken over) for those called waybar that belong to the same account (as the administrator, to every account: that is what the update program, which runs as the administrator, did with `pkill`), and sends the real-time signal of that number to those that listen for it. It reads no file of the person, writes nothing, starts nothing, opens no network connection, takes no text from anywhere, and ends with 0 whatever it finds; it has no new right and no entry in the update package other than its file (plain prefixes as before). The battery program no longer starts any program to signal the taskbar except it, and the update program calls it only where it exists; no program of the desktop or the launcher runs `pkill` or `kill` with a real-time signal any more (a test looks for it). The start-up list gains one line that starts the taskbar again when it is not running 6 seconds after the first start: it starts the same program as the line above it, as the same account. **Seen in the cloud, with Debian 13's own programs** (README, the same row): the check that starts the whole desktop was green, including the three runs that must fail, and the image of the published commit was built and booted before the update and the image were published (the update was read back from outside: signatures, key fingerprint, files). **Not seen:** a real laptop. |
| PC programs that would not start, after 0.3.4 (**version 0.3.6, published as an update on 13 December 2026**: the image build and boot test of commit 0865971 passed, run 49092718722) | Checked with stand-ins, with the real Wine and the real sandbox as an ordinary user, and with real processes (README, the row of the same name: what happened, the cause and the changes). **What changes in what is trusted:** one new small program, `personal-os-pc-drive` (`status` and `stop`). It reads the lock file of the person's own .exe drive and `/proc` (name, parent, owner, the open files and the first word of the command line of the person's own processes); it finds the sandbox only through the program that holds the lock, whose parent and grandparent are both called `bwrap`, and leaves alone anything else that has the lock file open. "stop" sends the polite end signal to the outer `bwrap` (the sandbox dies with its parent) and, only if the lock is still held after 4 seconds, the kill signal to it and to everything below it. It never ends a process of another account (checked by the owner in `/proc/PID/status`), never process 1, never its own parents (a test starts it from inside a sandbox: it refuses, exit status 1, and the sandbox stays), and it refuses to work as the administrator (exit status 6). It writes no file, opens no network connection, asks for no password, adds no polkit rule and no package. The names it reports (the first `.exe` in the first word of the command line) are cleaned to letters, digits, marks and ` ._()+,-` (no markup, quotes, control or direction-changing signs), 40 signs at most, 8 at most. `open-app` gets two options and one question. Programs in the drive are stopped only when the person says yes in the window (a warning whose first button, in the warning colour, says "Stop it and open this one", next to "Cancel") or has typed `--replace` or `--stop-exe`; a program that is opened when the drive is taken and has no window to ask in (a terminal or a service) is refused, never stopped. What a PC program says on its error channel is kept (first 30,000 signs) in `~/.local/state/personal-os/open-app.log` of the person (folder 0700, file 0600, replaced by the next run, files of an interrupted run older than two days are removed), and its last three lines are shown in the "This program stopped" window. The text comes from a program that is not trusted (it is a PC program's own output), so the window gets only letters, digits and ` ._:()/,=+-` (everything else becomes `?`), without Wine's notes, 140 signs a line, and the window shows it as plain text, not as markup. A program can still write misleading words into those lines; they stand after the fixed sentence and say "What the system said". The pipe that carries the text is opened for reading and writing, so the program being run can never wait for a reader that is not there, and a reader that throws away what comes after the file is full is tested with 3000 long lines (the program is not stopped, the file stops at 30,000). **Checked (the parts above, at version 0.3.5):** 645 checks in the launcher's suite (82 of them for the new program: made-up process lists and real processes), ten deliberate breaks each caught, and on the real Wine and sandbox a program that leaves Notepad running, the drive named "busy" with its name, the next program refused with the sentence, and `--replace` stopping it and opening the next in 1.7 seconds. **Not checked (the parts above):** the person's laptop, and a leftover program that ignores the end signal inside a real sandbox (the kill-signal path is checked with stand-ins). **Several PC programs at the same time (new in version 0.3.6; 0.3.5 had the parts above).** What changes in what is trusted: one new small program inside the sandbox, `personal-os-pc-serve` (Python, standard library only, 272 lines), and one new way in: a unix socket in the person's own session folder (`$XDG_RUNTIME_DIR/personal-os-pc/NAME/sock`; both folders 0700 and own, the socket 0600; `personal-os-sandbox --pc-serve` refuses a name that is not `personal-os-pc/` and one name of letters, digits, `.`, `_` and `-`, a folder that is not there, a link, and a call without a drive, and shows nothing else of the session folder inside). The helper gets no lock (the lock stays with the sandbox's own program and Wine's wait), no terminal and no input, and ends with the sandbox (checked with the real `bwrap`). It takes one line (`PCJOIN1 KIND HEXPATH`, at most 4,096 bytes, three seconds to arrive), never a command: it makes the command from a fixed table for four kinds, only for a regular file whose path, with every link resolved, lies inside the drive (a way out with two dots, a link out, `/etc/passwd`, and a folder that only starts like the drive are turned away), runs at most 8 at the same time, is given no shell, and puts `WINEDEBUG=fixme-all` in place of Wine's own notes unless the person set something else. A PC program inside the sandbox can use the socket, but it can already start programs there, so that gives it nothing; it can also put its own listener in the socket's place, and then it learns the path of the next file that the person opens (for a file from outside, the path of its copy inside the drive) and can say what it likes: what comes back is read strictly (lines of at most 20,000 bytes, 100,000 in all, words that are not understood end the wait) and the text it can add is printed as printable signs only, 20 lines of 300. It cannot make the outside program run anything: the outside only ever sends a file name and reads back a number and text. The outside part (`personal-os-pc-drive join`) uses the socket only when it is a socket of the person's own (the owner is checked before anything is copied and again before the connection) and waits without a limit for the program, as for any other program, but only five seconds for the first answer. A file from outside is copied into the drive (never more than 300 MB, never when less than 100 MB would be left) through descriptors that open every folder without following a link and check its owner: a program in the drive that has put a link, a file or somebody else's folder in the place of `drive_c` or `pc-inbox` cannot lead the copy outside the drive (tested with all four), the copy gets a folder of its own (random name, 0700), the name of the copy is the file's own name cleaned to letters, digits and a few signs, a pipe or a device is not copied (opened without waiting, then refused), and `tidy` takes copies away after a day by the same safe way, only when nothing runs, never through a link. **What a copy means:** a copy of a file that the person opened stays in the drive for up to a day and every PC program that runs in the drive can read it (the file itself was going to be run there anyway); and PC programs that run together in one drive can see each other, as on a real PC. **Checked:** 906 checks in the launcher's suite (90 of the helper, 124 of the outside part), 204 in the sandbox's suite with the real `bwrap`, 24 deliberate breaks of which 23 are caught, and the real Wine 9.0 with the real sandbox as an ordinary user (README, the row of the same name). **Not checked:** the person's laptop. The Wine of the image (10.0) was used only in the cloud's boot test (run 49092718722 passed on 13 December 2026; the README row has the lines). |
| Shortcuts that said "stopped" while the program ran, after 0.3.6 (**version 0.3.7, published as an update on 13 December 2026**: the image build and boot test of commit 293f4d3 passed, run 49116464313) | Checked with stand-ins, with the real Wine 9.0 and the real sandbox as an ordinary user, and with deliberate breaks (README, the row of the same name: what happened, the cause, the counts). **What is new for safety:** `personal-os-pc-menu launch FILE` reads a shortcut, a file that any PC program in the drive can write, so it is read as hostile: an ordinary file only (no link, no pipe, opened without waiting), 76 bytes to 64 KiB, every length inside it checked against what is there (a text of more than 2048 signs is refused), nothing in it is run or expanded, and what it prints is a path that the program had already found for the Start menu: a regular `.exe` file inside the drive, reached without following a link and in any letter case. `open-app` takes the answer only when it is an existing file, and only for a shortcut that has no extra words; the program then runs with the same command and in the same sandbox as a `.exe` that the person opened, so a shortcut cannot start anything that opening that file would not. A shortcut that adds words, or asks for another working folder, or that cannot be read, takes the old way (`start`). **Checked in the cloud too** (commit 293f4d3, run 49116464313 passed on 13 December 2026): the boot test's scene reads three shortcuts with the Wine of the image (10.0), and its judge fails the run if a shortcut with words added is taken as a plain start. **Published** as an update the same day (run 49121434401) and read again from outside: both signatures good with the update key (3B09 0835 6A6C F130 A1BE 91BD BF9B 27FF 07F1 CFDF), hashes matching. **Not checked:** the person's laptop. |
| PC programs that could not be opened together, and taking a PC program away, after 0.3.7 (**version 0.3.8, published as an update on 13 December 2026, late in the evening UTC, which was 3 o'clock at night on the 14th in Bangladesh**: the image build and boot test of commit 700f9fd passed, run 49157410273) | Checked with stand-ins, with the real Wine 9.0 and the real sandbox as an ordinary user, and with deliberate breaks (README, the row of the same name: what happened, the cause, the counts). **What is new for safety.** (1) **The start queue** is a lock on a file in the folder of the person's own .exe drive; it grants nothing: it only puts the starts of the same person's programs in a row, and it is released when the program is handed over or the starter ends. (2) **`personal-os-pc-menu installed`** reads two files that any PC program in the drive can write (the registry files), so it reads them as hostile: ordinary files only (no link, no pipe, opened without waiting), 64 MiB at most, 3,000,000 lines at most, a line of more than 8192 signs is not read, 3000 program keys at most, 300 programs at most; only the keys right below the Uninstall key (in the drive's own view and in the one for 32-bit programs) are looked at, only ten named values of them are kept, and what is printed is the key (a plain word of at most 120 signs: letters, digits, space and a few marks; a key with anything else is left out), and the name, version and maker, cleaned of control signs and look-alike spaces, with the bars turned into slashes and cut. (3) **`open-app --uninstall KEY`** hands a key to Wine's uninstaller only when the key is exactly one of the keys that the program above lists (the list is read by the program, not typed); what runs is the program's own uninstall command, registered by the program, inside the same sandbox as the programs (nothing of the home folder shared, no read-only extra, no helper started next to it), as the person, never as the administrator, and only while no other PC program runs (or after the person agreed in Settings to stop them, which names them). (4) **`personal-os-pc-check`** writes small batch files only into one folder of the person's own .exe drive, made and opened step by step without following a link, and takes them away again; it runs the same `open-app` that the person uses, with its own run log (the person's own last-run log is read once, without following a link, and only its last three lines are shown, cleaned); it ends only the programs that it started, as groups of its own; it never stops the person's other PC programs; it refuses to run as the administrator; and what it prints holds no name of another system. **The list leaves out a program whose uninstaller file is gone** (README, the same row): it only looks, below the drive's own C folder, for an ordinary file, one folder at a time, never through a link; a path that has a variable, a short name, another drive or a `..` in it, and the system folders, are never looked up, so nothing outside the drive is read; it hides an entry only when no guess is there, so an entry is never hidden by a mistake that makes a program unreachable for good (the program's key stays in the registry file and shows again when its uninstaller is). **The new job of the cloud recipe** ("Taking a PC program away") has the recipe's rules (no secrets, permissions `contents: read`, a clean container, an upload folder under `out/`; its checker passes with its deliberate breaks); the script fetches the 7-Zip installer from its makers' site inside the throw-away container (the boot test already does that), as an ordinary user, and nothing of it reaches a person's computer. **Checked in the cloud too** (commit 700f9fd, run 49157410273 passed on 13 December 2026): the boot test's scenes of this version use the Wine of the image (10.0) for six programs at the same moment, for the check of PC programs and for taking a program away, and the new job of the recipe (run 49156468655) took the real 7-Zip away with both forms of its command. **Published** as an update the same day (run 49163172127) and read again from outside: both signatures good with the update key (3B09 0835 6A6C F130 A1BE 91BD BF9B 27FF 07F1 CFDF), hashes matching, the release still a pre-release. **Not checked:** the person's laptop. |
| "Power off" in the Start menu, the text of the Start menu, the battery picture and Ctrl+W, after 0.3.8 (**version 0.3.9**) | Checked with the launcher's own file, with made-up pictures and in the cloud (README, the row of the same name: what happened, the cause, the counts). **What is new for safety.** The entry grants nothing: it starts `personal-os-power` as the person, which asks which of four actions (lock, log out, restart, shut down) and acts only after a second choice; a test fails if the entry's `Exec` names a shutdown, restart, log out or lock itself. The entry and its pictures are plain files of the image and of the update package (the package puts them in place with its own program, which keeps a file that a person changed). The new picture measurement and the new part of the cloud recipe read pictures only; the recipe's permissions, its container and its upload folder are unchanged, and its checker (`check-desktop-workflow.py`) still passes with its deliberate breaks. **Ctrl+W** is a key that closes the active window through the desktop's own `Close` action: it runs no program and grants nothing, and a program with unsaved work asks first; the cost is that no program gets that key (a terminal's word delete, a browser's close-tab), which the comment in the key file says, with how to take it away. The battery pictures are plain files made by the art script; the battery program only names one of 46 fixed names (a test fails if a name has no file). **The new program** `personal-os-start-order` reads and writes one file of the person's own cache folder (`fuzzel`), through a new file in the same folder that is then put in place, and nothing else: no network, no administrator, nothing started; it does not follow a link, it does not touch a file it cannot read, and a test fails if its text names a network tool, `sudo` or `eval`. **Not checked:** the person's laptop. |
| Cable connections and fixed addresses (Settings, Network; `personal-os-network`), after 0.3.9 (**version 0.4.0**) | Checked on made-up copies of NetworkManager's answers and tried with a real NetworkManager (README, the row of the same name: what happened, the counts). **What is new for safety.** The program runs as the person and asks NetworkManager for nothing that the person could not ask with `nmcli` themselves: no administrator, no `sudo`, no new rule for the rights system (polkit), no file of its own with elevated rights; NetworkManager keeps its saved connections and their secrets in its own files that only the administrator reads. It never asks for secrets (`--show-secrets` is not in it) and never takes a password; its arguments to `nmcli` are a list and not a text for a shell, and a test fails if its text has `shell=True`, `os.system`, `eval` or the name of a network tool. What is given is looked at first with Python's own `ipaddress` module (addresses, masks, networks), names are limited to letters, numbers, spaces and `. _ ( ) -` and may not start with a sign (so `nmcli` cannot read a name as an option), a device must be a cable device that the system lists, and a connection is found by name or by the id that `nmcli` itself lists, which is what is then passed on. A fixed address and the DNS servers that a person sets are theirs to choose; the program does not change anything that was not named (a family that is not named stays as it is). **Not checked:** the person's laptop; Wi-Fi in the real world. |
| Settings that stay after a restart (`personal-os-brightness`, `restore`), after 0.4.0 (**version 0.4.1**) | Checked on a made-up folder of backlights (README, the row of the same name: what happened, the counts). **What is new for safety.** The program runs as the person and keeps one small file in the person's own home folder: `~/.config/personal-os/brightness` (a number from 1 to 100; the folder mode 0700, the file 0600, made as a temporary file in the same folder and moved into place). It reads the file back as plain digits only: a file with anything else in it (a path, a word, a number out of range) is not used, so a file cannot make the program do anything but set a percent. The folder it writes backlights to is `/sys/class/backlight` (a different folder only when `PERSONAL_OS_BACKLIGHT_DIR` is set, which is for the tests); it starts no shell and only its own fixed helpers (`busctl`, `brightnessctl`, `notify-send`), each with a list of arguments that it makes itself. `restore` never sets a value under 5%, so a bad file cannot leave a screen black. No new rule for the rights system (polkit), no new program with elevated rights, no file outside the home folder. **Not checked:** a real backlight. |
| A quiet start (`grub.cfg`, `theme.txt`, `SPLASH_PARAMS`, the boot test's reading of the pictures), after 0.4.1 (**version 0.4.2**) | Checked with the real menu files in virtual computers and with made-up pictures (README, the row of the same name: what happened, the counts). **What is new for safety.** The menu gets no command that runs anything: `insmod png` and `background_image` are GRUB's own picture commands, used only when the file is there, and the file is the build's own picture (`/boot/grub/splash.png`). The two new words on the kernel's command line (`vt.global_cursor_default=0`, `systemd.show_status=0`) only hide a cursor and the lines about services; neither is on the audit's list of words that count as a failure (`FORBIDDEN_PARAMS`), none of the protections of the kernel on that line (`apparmor=1 security=apparmor init_on_alloc=1` and the rest) is changed, and the build still refuses a word in `SPLASH_PARAMS` that has anything but letters, digits, spaces and `= . _ -`. The boot test only reads pictures: `tesseract` is run on copies of the screen pictures and prints text, and nothing from a picture is ever run as a command. The cloud recipes' permissions, containers and upload folders are unchanged. **The text login of the live session (new in this version).** `personal-os-tty1-login` logs somebody in by itself only when the word `boot=live` is on the kernel's command line (the live session's own automatic login did the same before, and a person who can change the kernel's command line can do more than that), only for the one account of the session (plain letters, digits, `_` and `-`; its number from 1000 to 59999 as `/etc/passwd` says; never the administrator or a system account) and not when `noautologin` or `live-config.noautologin` is there; an installed system is never logged in by itself (its first console belongs to the login screen, the text login there is the usual one with a password, and the greetd file still has no `[initial_session]` part, which the build hook of the login screen checks). The program reads no name from its environment (a test sets `USER=root` and sees that it does not matter), starts nothing but `agetty`, refuses a name with a sign that a shell or a path could use (`;`, `$`, a quote, a space, `*`, `..`, a leading `-`) and a name that is not in the list of accounts, and exits with status 127 when `agetty` is missing. Hushing logins is a setting of the login program that, as its manual says, switches off the mail check, the line with the last login and the message of the day (which is where the line with the kernel's name came from). **Not checked:** a real computer's firmware and boot menu (the screens before the system's own menu are the firmware's). |
| The .exe drive that was not set up to the end, making it new (`open-app --reset-exe`, Settings, Installed apps), and taking a program away without its uninstaller (`open-app --remove-exe-program`), after 0.4.2 (**version 0.4.3**) | Checked with a made-up engine and a made-up sandbox in the launcher's suite and in a real window on a virtual screen (README, the row of the same name: what happened, the counts). **What is new for safety.** `--reset-exe` removes a folder tree, so it is held in: it refuses root, it works only on the person's own drive at `${XDG_DATA_HOME:-$HOME/.local/share}/personal-os/wine/default` (a path that does not end in `/personal-os/wine/default` is refused), it takes the gate of the opening of programs, it does not go on while a PC program runs in the drive unless `--replace` was given (it then stops them in the usual way, and stops itself with exit status 5 if they cannot be stopped), it takes a link away as a link and never goes through one (`rm -rf` and `chmod -R` do not follow links; a test puts a link to a folder with its own rights into the drive and sees that the folder and its rights are the same afterwards), and it spells the path with `${_rx:?}`. Nothing outside the drive and its two marks (`DRIVE.ready`, `DRIVE.fonts-1`, next to it) is touched. The marks are in the folder that no PC program reaches, so a program cannot set `DRIVE.ready`. The set-up of a drive is bound by time (`timeout --foreground -k`; the sandbox ends with its parent, `--die-with-parent`), and the engine's last lines that are shown in a window go through the same filter as before (plain signs, the names of the engine and of other makers' systems replaced). The font change is the engine's own `reg add` for five fixed names, run in the sandbox against the drive only; nothing that the person typed or a file contains is put into a command. "Find out why" starts `personal-os-settings installed --want check` (fixed words; the page asks nothing and changes nothing, the check only reads and starts its own small test programs). The Settings button asks first as a warning and names what will be stopped. The boot test takes 7-Zip's installer package (`7z2409-x64.msi`, about 1.9 MB, from the site of 7-Zip, as it already takes the installer program of the same version) in the virtual computer of the cloud test only, never on a person's computer, and runs it as a program of the person without administrator rights. The cloud recipes' permissions, containers and upload folders are unchanged. **Taking a program away ("Remove").** `personal-os-pc-menu remove` deletes a folder tree and rewrites the registry files of the drive, so it is held in. It refuses the administrator (exit status 6) and works only on the person's own drive (a link in the place of the drive, of `drive_c`, of the place of programs or of the list is refused). It takes the lock that a running program holds (`DRIVE.lock`, `flock` without waiting): a drive in use makes it stop with exit status 5, and `open-app --remove-exe-program NAME --replace` stops the programs first in the usual way. The name has to be in the list that `installed` shows (a hidden entry, an update or a layer's own entry is exit status 4; a name with a bar, a line end or a space at its ends is exit status 2). The folder is chosen only inside `Program Files`, `Program Files (x86)` and the person's own `AppData\Local` and `AppData\Local\Programs`: a path with `..`, another drive, the system folders, `Common Files`, the documents or the place itself are not taken, and neither is a folder that another entry of the registry names. It is removed with file numbers, never by name through a link (a link is taken away as a link and not followed), a folder that has no rights is given the person's rights first (through `/proc/self/fd`, not by a name that could be turned into a link meanwhile), and the depth is bounded (a deeper tree stops it with exit status 5 and leaves the entry). A shortcut is taken away only when its target lies inside the removed folder. The registry files are rewritten through a temporary file and `os.replace`, and only when every other entry is still there and the file is smaller; otherwise the entry stays and exit status 5 says so. For an installer package, the installer service's record is read from the files and dropped by the names of its sections (the product, its features, its data, the lists of files and of upgrade codes that are named for the product), never by a pattern that could match another product's record; the rest of the file keeps its bytes. The tests include seven deliberate breakages of these guards (no lock, no list of folders that stay, following links, no check of shared folders, no check of the registry, administrator allowed, a wrong shortcut prefix): six were found by the tests, and the seventh (the check of the registry) cannot be reached by any input and is covered by direct tests of the function instead. The Settings button asks first as a warning and names the programs that will be stopped; the name goes to the launcher as one word. Taking an installer package away through the launcher runs `wine msiexec /x KEY /qn` with the key as one word, after it was checked against the list, as before. The check on GitHub's computers also takes 7-Zip away the quick way when it came from its installer program (the folder with a file of the test, its two shortcuts and its entry go; the same words said by the program; a second try is refused with exit status 4). It downloads 7-Zip's installer package (about 1.9 MB, from the site of 7-Zip, as that check already does for the installer program of the same version) into its own throw-away container; the boot test does the same in the virtual computer of the test, as a program of the person. **Waiting for a drive that is on its way out.** When the drive is taken and `personal-os-pc-drive status` names no PC program in it, `open-app` waits up to ten seconds (`drive_settle`) for the end of its sandbox before it turns a program away, and the same in `--reset-exe` and `--remove-exe-program`. It only reads (the lock, and the list of programs that the status program prints: fixed words, no file or name of a program goes into a command), it is bound by time (`PERSONAL_OS_SETTLE`: only digits are taken, anything else is the usual fifty steps), it never waits for a PC program that runs (that one is turned away at once, with its name, or stopped with `--replace`, as before), and it holds the gate of the opening of programs while it waits (the other starts wait for it, as they do while a question is asked). Nothing is stopped by it. **Not checked:** a real computer where programs do not start (the reason there is not known). |
| The Command Prompt (`personal-os-cmd`) and Start menu entries for programs that made no shortcut (`personal-os-pc-menu`), after 0.4.3 (**version 0.4.4**, built, tried and published together with 0.4.5) | Checked with made-up programs and in a pseudo-terminal in the desktop's suite, and with a made-up .exe drive in the launcher's (README, the row of the same name: what happened, the counts). **What is new for safety.** *The Command Prompt* runs as the person, with the person's rights, and refuses nothing the person could not do in Terminal; it is a program of its own, not a shell: it starts no shell for what the person types (a test fails if its text has `shell=True`), the only `sh -c` in it has a fixed text (the wait of `shutdown /t N`, where the number is checked to be digits and the command is passed as separate arguments), every call of another program passes a fixed environment of its own (a test counts the calls and fails when one leaves it out), and a name that is not one of its commands opens a program only through `open-app` (PC programs, in the sandbox), `xdg-open` (other files) or by a name of a program of the system. Its drives are made up: `C:` has only `Users`, `D:` and the next ones are the folders of mounted media, and a path is turned into a real one only inside them (`..` cannot go out, and links that lead out of a drive are "not found"); the made-up folders, the root of a drive and the home folder itself cannot be changed or taken away by `del`, `rd`, `ren` or `move`. `taskkill` sends a signal (`kill` for `/f`) to a number or a name that `ps` lists, which the system lets the person do only for their own programs; `shutdown` asks the system's own `systemctl poweroff` or `reboot` (after 30 seconds unless `/t` says otherwise, stopped with `/a`) or ends the session with `loginctl`. No new rule for the rights system (polkit), no program with elevated rights, no network access of its own except `ping` (the system's own `ping`) and the reading of the network's addresses. The entry of the Start menu runs `personal-os-cmd --window`, which starts `foot` with a list of arguments. *The Start menu entries of programs that made no shortcut:* the registry files of the .exe drive are as hostile as the shortcuts are, so they are read the same way (ordinary files, never through a link, not more than a fixed size, one line at a time, only the keys right below the list of programs) and what is taken from a program's entry is looked at before anything is made of it: the path must name an ordinary .exe file of the drive that starts with "MZ" and is reached one folder at a time without any link; the name of the entry is cleaned of everything that is not a plain sign; an entry holds only a number, never a path, and the number is looked up in the list that only this program writes, outside the drive; the file is looked at again when the entry is used; and the program is started by `open-app`, in the sandbox, like every other PC program. At most 100 such entries are made, and at most 600 files of one folder are looked at. A new kind of entry cannot make a program start outside the sandbox, or another file than an ordinary program file of the drive. **Not checked:** a real window of the Command Prompt on a real screen; the person's laptop. |
| The Start menu closes on a click outside it (`personal-os-menu`, the mouse part of `rc.xml`, the launcher's keyboard setting), after 0.4.4 (**version 0.4.5**) | Checked with made-up programs in the desktop's suite, and in the cloud with the real window manager, taskbar and launcher on a virtual screen (README, the row of the same name: what happened, the counts). **What is new for safety.** `personal-os-menu` takes no word but `--close` (any other word, or two words, ends with status 2 and does nothing), starts no shell for any text, ends only processes of the same user (`pkill -U` with the user's own id and `-x fuzzel`, the exact name), and starts only the launcher itself (`exec fuzzel`, with no argument; the launcher reads its own settings file as before). The new binds of the key file run this one fixed command (`personal-os-menu --close`): a click on the desktop or on a window passes no text, no name and no place of the click to it. A click on a window is still passed on to the program in it (`Client` is the place where the window manager does that; the frame, where it would not, is not used), and the bind is a `Click`, not a `Press`, so the window manager's own press for a window (focus, raise) is not replaced; the cost is one short program that ends at once for every click on a window (with any button) and for every click with the left or the middle button on the empty desktop. The launcher takes the keyboard `on-demand` instead of exclusively, so a click on a window can take the keyboard from the Start menu again (the old setting kept it from every window for as long as the launcher ran). No new rule for the rights system (polkit), no program with raised rights, no network. The update replaces the key file only when it is the one that the image made (its hash is in `skel-stock.list`); one that the person changed stays, and the new one is put next to it. **Not checked:** a real computer; a click on the clock, on the small icons at the right end of the taskbar, or on the title bar or the frame of the window that has the keyboard. |
| The system's own description file (`/etc/os-release`) is the link to Personal OS's own file (`osrelease_now` in the update package's postinst, the check in hook 0500, the boot test's scene `OSREL_LINES`), after the first build of 0.4.5 (**version 0.4.5**) | Found by reading the log of a cloud build (README, the row of the same name). The names rule: that file is the first that programs read, and on a built image it was the base system's plain copy ("13"; by the code its name shows in the About page's System line). **What is new for safety.** One more step in the postinst, which runs with administrator rights at every update: it touches only `/etc/os-release` (one `rm -f` of that file, one `ln -s`, and the system's own tool for notes asked about that one path), only when `/usr/lib/os-release` says `ID=personal-os` and `/etc/os-release` is a plain file that says `ID=debian`; a link or a file that anyone else made is left alone; every failure is passed over (the call ends in `|| true`), so the step cannot stop an update. No program, rule, network access or password step is new. **Not checked:** a computer installed from an older image and then updated (made-up roots, and the real tool for notes in an admin folder of its own, only). |
| The PowerShell window (`personal-os-powershell`), the folder that a new prompt begins in (`PERSONAL_OS_START_FOLDER`) and the new window commands, after 0.4.5 (**version 0.4.6**) | Checked with made-up programs and drives and in a pseudo-terminal in the desktop's suite, and by opening the window by hand in the real window manager on a virtual screen (README, the row of the same name: what happened, the counts). **What is new for safety.** *The PowerShell window* runs as the person, with the person's rights, and refuses nothing that the person could not do in Terminal; like the Command Prompt it is a program of its own and not a shell: it parses what is typed itself (its own parser; no Python `eval`, `exec` or `compile` of the text, no `shell=True`, no `os.system`, no `subprocess` or `popen` in its text, no `ctypes`, `pickle` or `socket`; a test reads the program's text and fails on any of them, on a name of another system, and on a short name that does not lead to a command), and `Invoke-Expression` and `Invoke-History` run a text through the same parser. Everything that starts another program goes through the Command Prompt's code (`run_native`, `start_detached`: a list of arguments, the prompt's own variables), and a PC program through `open-app`, in the sandbox. The only place that the program puts another one in its own place is `--window`, which runs `foot` with a list of arguments (`os.execv`; a test counts that there is one). The drives are the Command Prompt's made-up ones: a path is turned into a real one only inside `C:\Users\NAME` and the mounted media (`..` cannot go out, and links that lead out are "not found"); `Set-Content`, `Add-Content`, `Out-File`, `Tee-Object`, `New-Item`, `Copy-Item`, `Move-Item`, `Rename-Item` and `Remove-Item` write only into those, and the made-up folders, the root of a drive and the home folder itself cannot be moved, renamed or taken away. `Stop-Process` ends only a number that `ps` lists and never a number up to 1 (a probe of mine once sent a signal to the first program of the cloud computer through a test's made-up `ps` list; the made-up list now has only numbers that no system has, and the command refuses them); it signals as the person, which the system lets them do only for their own programs. `-WhatIf` is honoured by the commands that change something. `Env:` only shows and changes the variables of the program itself. *`Test-Connection`* runs the system's own `ping` with a fixed list of arguments (`-n -O -c COUNT -W SECONDS name`) after the name has been checked (letters, digits and `. _ : -` only, not beginning with `-`, at most 253 characters); nothing of what the program prints is run. *`Start-Process cmd \| powershell \| pwsh`, `Invoke-Item`:* a window of this system's own two prompts is started with a list of arguments (the words of `-ArgumentList` as typed: they are read by the new prompt itself, never by a shell), a file or a folder through the same `open-app`, `xdg-open` and `pcmanfm` calls as before; `-WorkingDirectory` is turned into a folder through the drives (a folder that is not there, or a file, is refused). *The history* lives in the memory of the window only: nothing is written to a file, nothing is kept after the window is closed, and `Invoke-History` runs only what was typed at that prompt. *Script files (.ps1)* are not run: the prompt says so. No new rule for the rights system (polkit), no program with raised rights, no network access of its own (a `ping` is the system's own `ping`). *The folder of a new prompt:* a prompt that `cmd`, `powershell` or `start` starts is given one more variable, `PERSONAL_OS_START_FOLDER`, with the folder as the prompt shows it; the new prompt turns it into a folder through its own drives (so only a folder inside them can come out of it; a file, a made-up path or a path outside is ignored), takes the variable out of its variables at once (programs that it starts do not get it; a test checks that), and begins in the home folder if the folder is not there. The variable carries a path, never a command. The entry of the Start menu runs `personal-os-powershell --window`. **Not checked:** the window on the person's laptop. |
| Kinds of apps (the switch) and Settings | 5906 checks in the desktop's suite (of them, 1145 are the look helper's; others open the real Settings window on a virtual screen and click through its pages) and 292 in the switch program's own, with stand-ins for apt, dpkg, the network and sound tools, the session manager and the desktop's list of windows. On the installed system the switch program turned Windows apps on from Debian's archive, off and on again; the test clicked the switches for Windows apps and for Android apps in Settings, each to the end: the question, the password window, the set-up. A Wi-Fi network with a password was joined through Settings (the network was made with the kernel's test radios). |
| Android set-up (`personal-os-add-phone-apps`) | 167 checks with stand-ins for apt, the download, systemd and Waydroid and a real gpg; thirteen deliberate breaks of its safeguards are each caught by them (three only after the tests were made stricter). On the installed system in the virtual PC the program did the set-up for real, started from the switch in Settings (twice, in two cloud runs): its own check passed (9 of 9), apt offered nothing from Waydroid's source beyond the four named packages, Android started and an app from outside opened, and the audit reported no failure with Android on. |
| Settings, scripts, the audit tool, the build steps around live-build and the three cloud recipes | 1327 checks on made-up file trees and with stand-ins. |
| Limits for apps, Apps and memory, the desktop's library | Part of the 5906 checks above; 21 deliberate breaks of Apps and memory were each noticed by them. On the installed system in the virtual PC: a program started with the desktop's shortcut had a compartment of its own; a program that took all the memory it could get was held at its mark and the desktop came through; sleeping apps were stopped and went on when their window was called back; the library was in the desktop program and in nothing the desktop starts. |
| Google Chrome add-on (`personal-os-add-chrome`) and making Chrome the browser (`personal-os-browser`, `personal-os-browser-install`) | 203 checks of the first, 176 of the other two, with stand-ins for apt and the download and a real gpg, including eight where a safeguard is broken on purpose to prove the tests notice. On the image (Debian 13's apt), in the live session, it installed Chrome from Google's server and its own check passed. |
| Windows-program sandbox | 212 checks with the real sandbox program (bubblewrap), once as administrator and once as a normal user. On the image a shell in it saw neither the home folder nor `/etc/shadow`. On the installed system, with Wine itself, a Windows program could not read a file in the home folder that it had not been given, and a program in the sandbox that asked the desktop what it offers got no answer at all (the desktop's own connection is not handed in), while Notepad, an installer and the installed program ran and showed their windows. |
| Launcher (`open-app`, `cmd`) | 1786 checks, including hostile file names, the .NET set-up, the drive that is not set up to the end and its reset, the Start menu program, the program that stops what keeps the .exe drive busy, the program that starts programs next to each other and the check of PC programs. The Windows and Android routes are also run for real by the cloud test; the command that starts Darling was run only against a stand-in. |
| Virtual PCs (`personal-os-vm`) | 444 checks with stand-ins for QEMU and the TPM emulator and the real safety cage (bubblewrap); twenty deliberate breaks of the program were each caught (three only after the tests were made stricter). On the installed system in the virtual PC (cloud, 9 December 2026): the layer was refused with 4 GB and turned on with 8 GB (40 packages, 38 MB, 186 MB on the disk); two virtual PCs were made and started on a small test disc of ours. With Secure Boot the firmware refused the unsigned disc; without it the disc started. The hardware help was in use, the TPM card was there with one TPM program, and no port listened. From outside, QEMU's cage had no powers, no way to get any, its own namespaces for files, programs and the rest (it shares the network, because the PC has a network card), and it did not show QEMU the real home folder (files made for the test were not seen), the settings, the TPM's files or the graphics card. Stopping by force (also by killing the cage's first program) left nothing running and no file; deleting left no file; taking the layer away removed QEMU. **Not tried:** a Windows installed in it, sound and 3D of a guest, real hardware. |
| The look (`personal-os-look`) | 997 checks of the helper, among them hostile text in every kind of setting, a look file from someone else (refused whole), two changes at once, the refusal to run as administrator and the login screen's administrator job (the account comes from the password window, every value is checked again, only `/etc/personal-os` is written); more than 60 on the real Settings page. The files that come with the system are compared with the original look when the image is built. **Seen on the installed system in the virtual PC:** the look of the running desktop was changed (the clock's colours, then the light look) and the original put back, with pictures; the programs that draw the desktop kept running and nothing of the change was left afterwards. |
| Updates of Personal OS itself | 323 checks of the program with the real `apt` (a signed source accepted; an unsigned one, another key, an expired list, a wrong clock and a tampered file refused; one package only; an update that asks for programs of the base system brings them, or is refused whole and leaves the old version), 237 of the package and 121 of publishing; 37 deliberate breaks of the rules of the recipe that publishes an update are caught. The cloud run serves a made-up source signed with a key made for the test. **A real update key exists and the recipe for publishing was run for real on GitHub** (item 19 below): the source of version 0.2.2 (after 0.2.0 and 0.2.1) was published and checked from outside (both signatures good, every sum matches, valid until 2027-12-10); an installed image read it in two cloud builds, when it held the version the image has; and the real update program with the real `apt`, in a made-up computer that has 0.2.1, found 0.2.2 on it, installed it and put 0.2.1 back. Not yet tried: the same in the virtual PC, and a real computer. |
| Cloud-build recipe (GitHub Actions) | In use. The tests check its safety rules, and 11 deliberate breaks of those rules are caught. |
| Release recipe (GitHub Actions) | Tested with a stand-in for GitHub's `gh` program and **run for real twice** (the pre-releases v0.1.0 and v0.1.1): the first run stopped because `gh` was not told which repository (that step has no copy of the files), which is fixed and checked now; the second run published, and the image read back from GitHub gave the same sum. The run for v0.1.1 worked the first time; it also writes a paragraph about updates into the notes (for an image that carries the update key it calls the key a test key), and the image downloaded again from GitHub gave the same sum. Its rules are checked, 22 deliberate breaks of them are caught, and its script was run against a green build, a failed one, one of another recipe, bad names (also hostile ones), a name that is taken, a changed image, two images and none. **Since version 0.3.4** the recipe has a box for the pre-release (ticked by default; a value that is not exactly true or false is refused before anything is asked of GitHub), requires the name of the release to be `v` and the version of the system that `image/settings.sh` holds in the commit of the build (so that the number on the release page is the number the system shows), and names the image file after that version and says so in the notes; the stand-in tests run it as a pre-release and as a normal release, with a wrong name, an unreadable version and hostile box values. **Not yet run for real with these rules** (the first real run is the release of version 0.3.4). |

What a virtual PC cannot show: real Wi-Fi, sound and graphics hardware, a real
firmware's Secure Boot, sleep and wake-up. None of that has been seen.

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
| Updates | Every update installs by itself, every night at 3 (the default mode "Install by itself"; Settings, Updates, also offers "Tell me" and "Off"), and the base system's security fixes have a switch of their own that works whatever the mode is; the computer never restarts on its own (item 23 below). apt refuses unsigned packages and no package source may skip the signature check. The installed system uses `https` mirrors. | APT, UPDATES | `/etc/apt/apt.conf.d/` |
| Accounts | The root password is locked when the image is built and again on the first start of an installed system (once a normal user can use `sudo`). No empty passwords, one account with user id 0. `sudo` gives each program its own terminal, asks again after 5 minutes and allows 3 password tries. | ACCOUNTS, SUDO | build hook `5300`, `personal-os-firstboot-harden`, `/etc/sudoers.d/10-personal-os` |
| Core dumps | Limited to zero size, and the kernel does not write them. | COREDUMP, SYSCTL | `/etc/security/limits.d/`, sysctl file |
| Privileged programs | Any set-user-id or set-group-id program that is not on the usual list is flagged. | SUID | `personal-os-audit` |
| Running system | AppArmor is active, Secure Boot state, kernel lockdown state, listening ports, live kernel values, and whether the system disk is encrypted (a warning if not). | RUNTIME, LISTEN, SYSCTL, DISK | `personal-os-audit` on a running system |
| Administrator rights | No polkit rule gives out administrator rights without a password, with two exceptions that are made on purpose. **The first:** the action `org.personal-os.update-now` (the button "Update now", item 23 below), which holds only for a person at the computer (an active, local session), and whose program is exactly `/usr/local/bin/personal-os-update-now`; the audit fails when any other action of Personal OS can be used without a password, when this one holds for anyone but an active session, or when its program is another (the live session's own rule is expected there, and a failure anywhere else; the first start of an installed system deletes it). **The second** is the login screen's two buttons: the rule `/usr/share/polkit-1/rules.d/50-personal-os-login-power.rules` says yes only to the system account `_greetd` (the account that the login screen runs as), only for restarting and for powering off (`org.freedesktop.login1.reboot`, `reboot-multiple-sessions`, `power-off`, `power-off-multiple-sessions`), and not for the variants that override other programs' wishes, for suspending, for services or for anything else; the audit compares the file with its expected text, and the boot test asks `pkcheck`, from services of the system that are in no session (as the login screen is, and unlike a process of the person's own session, for which restarting never asks for a password), for the account that the login screen uses (restarting and powering off, with others logged in or not: yes; suspending, the override variant and services: no) and for another account (all four: no). The live session's passwordless sudo rule is a failure on an installed system. The action that writes a USB stick (`org.personal-os.usb-write`, item 25 below) and the action that adds Google Chrome (`org.personal-os.browser-install`, item 24 below) ask for the administrator's password for everybody, like all the others. | POLKIT, SUDO | audit, first-start step, tests |
| Installer | The account password must be at least 8 characters long and pass the usual weakness check against a word list (the word list has to be in the image, or the check would refuse every password). The tools an installation runs are in the image. The installer's names and pictures are complete (it does not start otherwise). Its first page has no link buttons: the installer runs as administrator, and so would a browser opened from it. | INSTALLER | `/etc/calamares/`, build hooks `5150` and `5160` |
| Who may change the settings | The sudo rules, the firewall file, the kernel settings, the update settings, the package sources with their keys and rules, the launcher and audit programs and the session start-up script can be changed only by the administrator; `/etc/shadow` is not readable by everyone; nothing under `/etc` or `/usr` is writable by everyone. | PERMS | audit, tests |
| What updates by itself | Only the base system's security archive (and Google's source, if you add Chrome). Any other origin that has been added is shown. The timers that start the updates must be switched on (that of Personal OS's own update program too). If the person has switched the security fixes off, the audit warns instead of passing. A package source may not be marked as allowed to be unsigned in any spelling, and apt must check which https server it talks to. | UPDATES, APT | audit, tests (the reading of apt's files is compared with apt's own) |
| Updates of Personal OS itself | One package, `personal-os`, from one source: an https address whose list of packages is signed with the key `/usr/share/keyrings/personal-os-archive.asc` (the private half of which is not in the image and is held by the owner as a secret of the repository). A rule in `/etc/apt/preferences.d/personal-os` puts every other package of that source out of reach and the audit fails when that rule is missing or widened (APT). `personal-os-update` installs exactly the file that apt fetched and checked against the signed list; a list that is unsigned, signed by another key, expired or tampered with is refused, and so is a clock that is wrong (the message says so). A file the person changed is never overwritten (the new one is put beside it), the version before is kept for going back, an update that would remove packages is never installed by itself, nothing is installed by itself on a battery below 40 per cent, and nothing restarts the computer. The program works as administrator in three ways: the nightly timer (a system service, no person involved), the button "Update now" (action `org.personal-os.update-now`: no password for a person at the computer; it can start only `personal-os-update-now`, which takes the word `apply` or `check` and nothing else and starts the update program in a clean environment, so that nothing of the caller's reaches it), and everything else (going back, changing the mode) through the password window (action `org.personal-os.update`, asked every time); looking, the notice and the mark on the rail need no rights. The settings, the saved status and the key can be changed only by the administrator. | APT, UPDATES, PERMS, tests | `personal-os-update`, `/etc/personal-os/update.conf`, `/usr/share/keyrings/personal-os-archive.asc`, `/etc/apt/preferences.d/personal-os`, `image/update/` |
| Publishing an update | A third recipe, started only by the button and only from the branch `main`, builds the package from that commit, signs the source's lists with the one secret `UPDATE_SIGNING_KEY` (used in a single step, never written into the repository, its key ring removed afterwards), checks the result the way a computer will (signature, fingerprint of the public key, version higher than the one published, read back after the upload) and puts it in the release `update-stable`. Its permissions are exactly "contents: write". It has been **run for real**: it published versions 0.2.0, 0.2.1 and 0.2.2 of the source, and three faults that only a real run could show were found and fixed on the way (item 19 below). | tests | `.github/workflows/publish-update.yml`, `image/update/publish.sh`, `security/tests/check-update-workflow.py` |
| Login | An installed system asks for a name and password on its own login screen; nobody is logged in automatically. The screen is a small program of ours that runs as the account `_greetd`, which owns nothing, alone on the display (inside `cage`); it hands what you type to the system's password check (PAM, through `greetd`) and never stores or prints it. If it cannot start, a text login takes its place. The live session has no login screen (item 7 below). | LOGIN, PERMS | `/etc/greetd/config.toml`, `personal-os-greeter`, `personal-os-greeter-session`, build hook `5600` |
| Desktop | An installed system locks the screen after 5 minutes without input (a setting of the look, `lock.timeout`; 0 is never) and before it goes to sleep; the live session does not lock by itself (item 7 below). **The lock waits while a song or a video plays:** `swayidle` calls `personal-os-idle`, which only reads: it asks the person's own session bus whether a player says it is "Playing" and the sound system whether a stream of sound runs that is not paused. While one does it checks again every 20 seconds, for 4 hours at most (then it locks), and it locks when the sound has stopped if nobody has come back. Its notes live in a folder of the person's own runtime folder that must belong to the person and must not be a link. Locking before sleep never waits. A program that keeps a stream of sound open while it plays nothing can therefore keep the screen unlocked for up to 4 hours. | not audited (the boot test of an installed image checks that the watcher is started with it) | `personal-os-idle`, `personal-os-look` (start), `personal-os-desktop`, `~/.config/labwc/autostart` |
| Screen size | `personal-os-screen` runs as the person and does one thing: it starts `wlr-randr` with words it has checked (a size is `WIDTHxHEIGHT` or `WIDTHxHEIGHT@Hz`, 320 to 8192 by 200 to 8192; the name of a screen must be one that `wlr-randr` listed). A size that is tried comes back by itself after 15 seconds unless the person presses Keep (a timer in a separate process, with a note of 0600 in the person's runtime folder that carries a token, so an older timer cannot undo a newer size); only a kept size is written down (`~/.config/personal-os/screen.conf`) and put back at the next start of the session. A size the screen refuses is reported and nothing is saved. | tests, the cloud check | `personal-os-screen`, `desktop/tests/screen-test.py`, `desktop/tests/screen-gui-test.py` |
| A picture of the screen | `personal-os-shot` runs as the person: the picture is made with `grim` (and an area marked with `slurp`) into a folder of the person's own that it makes private when it is new, as a file only the person can read, and is put on the clipboard. It gives no right that a program of the person's own did not have: the desktop program lets every program that is connected to it ask for a picture of the screen (the sandbox for .exe programs does not hand its connection in). | tests | `personal-os-shot`, `desktop/tests/` |
| One Settings window | A second start of Settings does not open a second window: it takes a lock file in the person's own runtime folder (it must be a plain file of the person's, never followed through a link) and, if another window holds it, writes the page it was asked for into a request file (0600, replaced in one step) and sends that window the signal USR1, but only after checking that the process number in the lock file is a Settings window of the same person. The window reads the request, throws it away and accepts only a page name, a short word, a file name without control characters and an activation token of plain characters. If the lock cannot be made safely, the second start simply goes on as a window of its own. | tests | `personal-os-settings`, `desktop/tests/single-gui-test.py` |
| Web browser: how it names itself and what it starts with | The browser tells web sites that it is a PC that runs .exe programs (item 20 below): the start-up file `/etc/chromium.d/personal-os-windows` puts a User-Agent line first among the browser's words (a `--user-agent` given on the command line still wins), and a small add-on in `/usr/share/chromium/extensions/personal-os-platform` (three files: the manifest, a background script that sets one rule and one page script) sets the request header `sec-ch-ua-platform` and changes `navigator.platform` and the browser's user-agent data inside each page. The add-on asks for one permission (`declarativeNetRequest`) and for every site, uses no storage and makes no network call of its own (tests look for the calls a script could use), and is loaded by Debian's start-up program of the browser, which reads that folder. Its rule is a *session rule*, kept in the browser's memory: a rule written in a file of the add-on has to be indexed by the browser, which writes the index into the add-on's own folder, and that folder belongs to the administrator, so for the person using the computer the add-on did not load at all (version 0.2.2; the browser showed "Error Loading Extension" at each start). The cloud check starts the browser as an ordinary user and makes sure. `/etc/chromium/master_preferences` is Debian's own file **without** its two lines about Debian's bookmarks and Debian's home page, so a new profile starts with none of them and with the new-tab page. Debian's other defaults in that file stay (among them: Safe Browsing off, no sign-in, no password manager, no autofill, no network prediction). | tests, the cloud check | `image/config/includes.chroot/etc/chromium.d/personal-os-windows`, `.../usr/share/chromium/extensions/personal-os-platform/`, `.../etc/chromium/master_preferences`, `desktop/tests/chromium-check.sh`, `desktop/tests/chromium-addon-check.sh`, `security/check-names.sh` |
| The Web entry, and adding Google Chrome | The Web entry of the menu, the rail's Web button and every web address that a program opens go to `personal-os-browser`, a small program that runs as the person: it starts Google Chrome when it is installed and the browser that comes with the system until then, and reads nothing from the environment on a real computer (the variables that exist for its tests only count when a made-up root is given). About 90 seconds after a login with a network (never in the live session, never when Chrome is there, never after "Never ask again", not for a week after "Not now") it asks once, in a window, whether to add Google Chrome. **Nothing is downloaded or installed without "Add Chrome".** That answer starts `pkexec /usr/local/bin/personal-os-browser-install`, which has an action of its own, `org.personal-os.browser-install`, that asks for the administrator's password every time (item 24 below). The root program refuses to run in the live session, does the steps in an order that leaves the old browser alone until the new one is in, and takes only the packages named `chromium` or `chromium-*` away. | tests (176 of the two programs, the polkit action in the desktop's and this suite), the cloud check of the add-on | `launcher/bin/personal-os-browser`, `launcher/bin/personal-os-browser-install`, `launcher/data/personal-os-browser.desktop`, `desktop/data/org.personal-os.policy`, `image/config/includes.chroot/etc/xdg/mimeapps.list` |
| .exe and .msi files from the file manager | A kernel hook (`binfmt_misc`: `/etc/binfmt.d/personal-os-exe.conf`, put into effect by the package's install step and at every start) hands any file that begins with the two letters `MZ` to `/usr/local/bin/open-app`, with no flags: `open-app` runs with the rights of whoever started the file, refuses to run as administrator, and starts a Windows program only in the sandbox (and only when the layer is on). The desktop's file types for .exe, .msi and .bat are pinned to `open-app`. A file the person did not make and starts is therefore handled as a double-click would: nothing is run outside the sandbox. | tests (the package's install step, the launcher), the boot test | `image/config/includes.chroot/etc/binfmt.d/personal-os-exe.conf`, `launcher/bin/open-app`, `image/update/postinst` |
| The desktop's own files, in homes that already exist | Every account gets its own copy of four files of the desktop when it is made (`rc.xml` with the keys and the mouse, `menu.xml`, `autostart`, `environment`), so an update of the system cannot change the copies that exist. `personal-os-look start`, which every copy of the start-up list already calls, therefore replaces a copy that is **exactly** one of the versions that Personal OS has shipped (`/usr/share/personal-os/skel-stock.list`: SHA-256 of the text, without the made part of `rc.xml` and without the menu's entry for the installer; 25 versions, taken from this repository's history by `image/update/skel-stock.py`) by the file of the new version, and tells the desktop to read its files again. A copy with a change of the person is never touched: the new one is put next to it, as `NAME.personal-os-new`, and the person is told once. It runs as the person, in the person's own folder, writes through a temporary file next to the target, keeps the file's mode, does not follow a link, makes no file that is missing, reads nothing larger than 1 MB, and does nothing at all when the list or the skeleton is missing. The list only grows; a test fails when a file of the tree is not in it, so a changed file cannot be forgotten. | tests | `desktop/bin/personal-os-look` (`refresh_desktop_files`), `image/update/skel-stock.py`, `image/config/includes.chroot/usr/share/personal-os/skel-stock.list`, `desktop/tests/look-test.py` |
| What the update package asks for | The package `personal-os` depends on `apt` and `dpkg` and on the programs that its own programs call (`grim`, `slurp`, `wl-clipboard`, `wlr-randr`, `pulseaudio-utils`: `image/update/needs.list`, put into the package's `Depends` line by `build-package.sh`, names checked as names). A computer whose image is older gets them from the base system's source with the update; if they cannot be had, `apt` refuses the whole installation, nothing is installed and the earlier version stays. A test fails when a name is not in the image's package list or no program calls it. | tests (with the real `apt`) | `image/update/needs.list`, `image/update/build-package.sh`, `launcher/tests/update-tests.sh`, `image/update/tests/package-tests.sh` |
| The look (colours, typefaces, sizes, places, texts) | `personal-os-look` runs as the person whose desktop it is, and refuses to run as administrator (except for the two jobs below). It reads one file of plain `name=value` lines, `~/.config/personal-os/look.conf`, checks every value by its kind before it is used (a colour is six hex digits; a number is inside its limits; a typeface or a text has no quote, angle bracket, line break or other control character; a date format has no quote or brace; a program name for a rail button is a single plain command line; a picture is a JPEG or PNG of at most 40 MB, judged by its first bytes), and writes the settings files of the desktop from templates, so a value can never end the line it is in. A line it does not understand is kept and reported; a value that cannot be used is dropped and reported (`personal-os-look check`). A look shared as a file holds only colours, typefaces and shapes: places, texts and commands cannot be in it, and a file with anything else is refused whole. Your own additions (`~/.config/personal-os/custom/`) are text you wrote and are added as they are. The tests try every one of the 238 settings with 38 hostile texts (quotes, braces, line breaks, markup, style-sheet and shell tricks) and check that each made file stays well formed and holds no line that was not made from a template. | tests | `desktop/bin/personal-os-look`, `desktop/tests/look-test.py` |
| The look of the login screen | The login screen runs as another account and is made by an administrator's job: `personal-os-look login apply` through the password window (the polkit action `org.personal-os.look`, asked every time, never remembered). That job does not trust the person's files: a child process with the person's own rights reads their settings and picture and hands back values; the administrator's part checks every value again by its kind, checks that a picture is a JPEG or PNG, and writes only to `/etc/personal-os` (a folder that must belong to the administrator and must not be a link). The person cannot pass it anything else: the account is taken from the password window, never from the person's arguments. `login reset` puts the original back. Your own lines in `/etc/personal-os/greeter.conf` stay, and `/etc/personal-os/greeter-custom.css` is never written by the job. | tests | `desktop/bin/personal-os-look`, `desktop/data/org.personal-os.policy` |
| Kinds of apps | Nothing for Windows, Android or Mac programs is installed until you turn that kind on. The switch program runs as administrator only through the password window (asked every time, never remembered), shows what it will change first, reads its layer files as text and never runs them, hands only plain package names to apt, and installs from Debian's signed archive. The layer files and the rule for the password window can be changed only by the administrator. | PERMS, tests | `personal-os-module`, `/usr/share/personal-os/modules`, `/usr/share/polkit-1/actions/org.personal-os.policy` |
| Wi-Fi passwords | Settings gives a Wi-Fi password to the network service in a file that only you can read and that is deleted at once, never on a command line (other programs can read command lines). The network service keeps it in a file only the administrator can read. | tests | `personal-os-settings` |
| Android apps | Nothing for them is on the disk until you turn them on. Then: the key of Waydroid's package source must match a fingerprint written into the set-up program; that source may deliver four named packages and nothing else; a failed step puts back what was changed; nothing from it updates by itself. The firewall lets the Android container ask this computer for an address and for names, and nothing else. | tests, `personal-os-add-phone-apps --check`, FIREWALL | `personal-os-add-phone-apps`, `/etc/apt/preferences.d/personal-os-waydroid`, `/etc/nftables.conf` |
| Windows apps: one extra from Wine's makers | Debian has no package for the .NET runtime (Wine Mono) that many Windows programs need, so the switch program fetches one file for it when Windows apps are turned on: over https only, only from `dl.winehq.org`, and it is kept only if its SHA-256 fingerprint is the one written in the layer file; a file that does not match is thrown away, the rest of the layer still works, and the program names the missing file and how to try again. The line in the layer file is read as text and accepted only if the address, the fingerprint and the place on the disk (a file in `/usr/share/wine/mono` or `/usr/share/wine/gecko`) have exactly the expected form. Turning the layer off keeps the file; `off --remove` deletes it. Debian's Wine does not set Wine Mono up by itself (a .NET program stopped at once, with no message), so the launcher reads the header of a Windows program (only reads, never runs it) and, for a .NET program, runs Wine Mono's installer file in the person's own Windows drive, inside the same sandbox as every Windows program, once. | tests (the module checks about the extra, the launcher checks about .NET), the cloud test | `personal-os-module`, `open-app`, `/usr/share/personal-os/modules/exe.module` |
| Windows programs | Start inside `personal-os-sandbox` (see below). The launcher refuses to run as root, and a file name can never be run as a command. | tests | `launcher/` |
| The Start menu of PC programs | `personal-os-pc-menu` reads the shortcut files that PC programs leave in the .exe drive and makes one entry of the menu for each program. It trusts nothing in the drive: no link is followed, only small ordinary files that start like a shortcut are read, names are cleaned, and an entry holds only a number that the program looks up in its own list outside the drive; the program then runs through `open-app`, in the sandbox. It changes only its own marked entries, refuses to run as the administrator and asks for no password. | tests, boot test | `launcher/bin/personal-os-pc-menu`, `launcher/tests/pc-menu-test.py` |
| Virtual PCs (Windows itself) | Nothing for them is installed until you turn "Windows itself, in a virtual PC" on: QEMU, its firmware and a TPM emulator, from Debian's archive. Windows is not part of it: you bring your own disc image and licence. A virtual PC has its own disk (a file in your own data folder), a firmware with Secure Boot, an emulated TPM 2.0, and no way into your files: no shared folder, no shared clipboard, no USB device handed over, no port opened on this computer. QEMU, the program that plays the computer, runs inside a safety cage (see "The cage around a virtual PC" below), in an app compartment with a memory ceiling of its own. If the cage cannot be built, nothing is started. The program refuses to run as administrator, warns (from a terminal: refuses) when less memory is free than the PC and QEMU want, and starts a PC only once; the layer itself stays off in a computer with less than 5.5 GB of memory. | tests, the cloud test | `launcher/bin/personal-os-vm`, `desktop/modules/vpc.module` |
| One app and the rest | Each app runs in a compartment of its own with a ceiling for its memory (65 % of the PC's, 80 % with what it may park in the compressed store), and when memory runs out an app is ended before any part of the desktop. This guards against greedy and faulty programs, not against hostile ones (item 2d below). The file with the numbers can be changed only by the administrator; each person's own numbers count for their own apps only. | PERMS, tests | `personal-os-run`, `/etc/personal-os/apps.conf`, `/etc/systemd/system/user@.service.d/`, `/etc/default/earlyoom` |
| Apps and memory | Works with your own rights, on your own apps, and asks for no password: it talks to your session's manager and to the desktop's list of windows. The name of an app it is given must look like a compartment's name and be in its own list, or nothing is done. | tests | `personal-os-tasks` |
| The desktop program's library | One small library of ours is loaded into the desktop program (and into nothing else): it makes one call that newer versions of the desktop program make themselves. It is built from 50 lines that stay in the image as text, and only the administrator can change the built file. The compiler is in the image only while it is built; the build stops if the set of installed packages is not the same before and after. | PERMS, build hook | `/usr/lib/personal-os/patient-desktop.so`, `/usr/src/personal-os/patient-desktop.c`, build hook `5650`, `personal-os-desktop` |
| Download and build | Packages come from Debian over signed apt. Each image gets SHA-256 checksums and, if the builder sets `SIGNING_KEY`, a GnuPG signature. The build runs only on Debian 13. `verify-iso.sh` checks the result. | `verify-iso.sh` | `image/build.sh`, `image/verify-iso.sh` |
| Extra packages | `EXTRA_PACKAGES` accepts plain package names only (lower-case letters, digits, `+`, `-`, `.`), and the build checks each one against Debian's package list before it starts. The packages themselves are **not reviewed**; `verify-iso.sh` still fails an image that contains one of the forbidden network services above. | PACKAGES, SERVICES | `image/build.sh`, `image/check-packages.sh` |
| Cloud build | The recipe can only be started by a person, can only read the repository, uses no secrets and only GitHub's own actions, and hands what you type to the build as environment variables, never inside a script. It runs inside a Debian 13 container, so the build still happens on Debian 13. | tests | `.github/workflows/build-iso.yml`, `security/tests/check-workflow.py` |
| Publishing a release | A second recipe, started only by the button, is the one place that may write to the repository (to make a release): its permissions are exactly "contents: write" and "actions: read", it uses no actions of others and no secret but the run's own token, and what you type (the build's number, the release's name and the box for the pre-release) reaches its script only as environment variables, checked before anything is done. It publishes only the image of a build of the build recipe that went green all the way, only after the image matches its `SHA256SUMS`, as a pre-release unless its box is unticked (it comes ticked), and only under the name `v` + the version of the system inside that image. It has been **run for real** twice (the pre-releases v0.1.0 and v0.1.1), before the box and the name rule were added. | tests | `.github/workflows/publish-release.yml`, `security/tests/check-publish-workflow.py` |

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

A program in the sandbox reaches the screen through the X11 helper only. The
desktop's own connection (Wayland) is not handed in: on this desktop that
connection lets a program ask for pictures of the screen, a keyboard and a
pointer of its own, the clipboard and the list of windows. (`--wayland` hands
it in all the same, for a program that cannot use X11.)

With a Windows drive, only one sandbox may use the drive at a time (a second
copy of Wine's background service would overwrite the first one's settings),
and the sandbox stays until every Windows program in it has ended, so that a
program started by an installer or launcher is not cut off and Wine can save
its settings.

What it does **not** stop: see "Not covered" below.

### The cage around a virtual PC

A virtual PC is run by QEMU, a large program that plays a whole computer, and the
guest system inside it (Windows, say) is software you do not control. So QEMU
runs inside `personal-os-sandbox` as well, with other doors opened and others
shut. It sees: the system programs and libraries (read-only); an empty home
folder and temporary folder; the PC's own disk and its firmware settings, the
two files it changes; the installation disc and the driver disc, if attached
(read-only); one folder with its control socket and its TPM's socket; the
sound sockets; the screen, through the X11 helper only; the processor's
hardware help (`/dev/kvm`) when there is one; and the network, unless the PC
was made without a network card. It does not see: your home folder, the other
virtual PCs, the settings of this PC and the TPM's files, the desktop's own
connection, other running programs, your environment variables, or the
graphics card. It has no special powers (capabilities).

The first program of the cage takes no signal it has not asked for, except the
one that cannot be refused, so a stubborn virtual PC is ended with that one and
everything in the cage ends with it. What `personal-os-vm` has to trust about a
running PC (the number of the cage's first program, the TPM's number) is
written in a folder the cage does not show, so what runs in the cage cannot
swap those numbers for others. If the cage cannot be built, nothing is
started. `--no-sandbox` starts QEMU without a cage, with a loud warning, for a
computer on which bubblewrap does not work (inside some containers, say).
Limits of the cage: item 2f below.

## How to check

```sh
# On the build computer (no ISO needed). Each ends with "N passed, 0 failed".
sh security/tests/run-tests.sh        # 1327 checks (a few less for a normal user: the firewall-syntax check needs administrator rights)
sh launcher/tests/run-tests.sh        # 1786 checks
sh launcher/tests/sandbox-tests.sh    # 212 checks, needs bubblewrap
sh launcher/tests/vm-tests.sh         # 444 checks (a few less without bubblewrap)
sh launcher/tests/chrome-tests.sh     # 203 checks, needs gpg
sh launcher/tests/phone-tests.sh    # 167 checks, needs gpg
sh launcher/tests/browser-tests.sh  # 184 checks, needs python3 and openssl (the packed add-on for Chrome is taken apart and its signature verified)
sh launcher/tests/usb-tests.sh      # 142 checks (the USB stick writer, on a made-up root with made-up disks)
sh desktop/tests/run-tests.sh         # 5906 checks (a few less without a C compiler or without GTK and Xvfb)
sh desktop/tests/module-tests.sh      # 292 checks
sh launcher/tests/update-tests.sh     # the update program, with the real apt, a signed source and a made-up PC; needs apt, dpkg, gpg, xz, flock and python3
sh image/update/tests/package-tests.sh   # the package personal-os: building, installing, updating, removing
sh image/update/tests/publish-tests.sh   # signing and publishing an update, with a stand-in for gh
python3 -I security/tests/check-workflow.py .github/workflows/build-iso.yml   # prints nothing when the cloud recipe's rules hold (needs PyYAML)
python3 -I security/tests/check-publish-workflow.py .github/workflows/publish-release.yml   # the same for the recipe that publishes a release
python3 -I security/tests/check-update-workflow.py .github/workflows/publish-update.yml   # and for the recipe that publishes an update

# The finished ISO (build.sh does this by itself unless you pass --no-verify):
sudo sh image/verify-iso.sh dist/personal-os-YYYYMMDD-amd64.iso

# Start it and install it in a virtual PC, and check both from inside
# (the cloud build does this after every build; needs qemu-system-x86, ovmf, tesseract-ocr, xorriso):
sudo python3 image/boot-test.py dist/personal-os-YYYYMMDD-amd64.iso pictures/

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

1. **The image has only run in a virtual PC.** There it starts with Secure
   Boot, installs and passes its checks (Status, above). It has never been
   started on a real computer, so nothing is known yet about real Wi-Fi, sound
   and graphics chips, a real firmware's Secure Boot, or laptops. The build
   checks every package name against Debian's index before it starts and
   stops if one is missing; that check has stopped a build for real. The
   add-on examples in the README (`EXTRA_PACKAGES`) were checked by hand
   against Debian's package web pages, which is weaker.
2. **The sandbox limits files, not the rest.** The kernel is shared (a kernel
   bug can let a program out, and there is no system-call filter yet). Windows
   programs are shown through X11 here (Wine's most complete way to draw
   windows), and one X11 program can watch the keys typed into another, see
   its window and send it clicks and keys. That reaches other Windows
   programs, the installer while it is open, and any other program that
   uses X11; programs that draw through Wayland themselves are out of its
   reach. In the cloud test the file manager, Settings, the password window
   and the browser were all Wayland programs: with them open, the list of
   X11 windows was empty. (The browser follows the kind of session,
   `/etc/chromium.d/personal-os-wayland`; started by hand from a place that
   does not say what the session is, it falls back to X11.) The desktop's own
   Wayland connection is no longer handed into the sandbox; with it, a
   program could have asked this desktop for pictures of the screen and for
   a keyboard and pointer of its own (the cloud test saw the desktop offer
   those to a program in the sandbox, and offer nothing since).
   The network is shared unless you ask otherwise. Hardware details can be
   read. A program can damage its own Windows drive and the folders you
   share. **Wine is not a security boundary.**
2a. **Turning Windows apps on adds a lot of software**: about 270 packages,
   among them a 32-bit copy of many system libraries (most Windows programs
   and installers are still 32-bit). All of it comes from Debian's archive and
   gets the same automatic security updates, but it is more code that can
   have faults. It is only there once you turn the switch on, and "Also take
   their programs off the disk" removes it again.
2b. **The login screen is new and little tried.** It is about 600 lines of
   our own, run without administrator rights; the password check itself is
   Debian's (PAM, greetd). It has been tried in the virtual PC with one
   account. There is no lock-out after many wrong passwords, only the short
   pause the system adds after each one.
2c. **Linux programs are not shut in at all.** A program you install from
   Debian or start from your home folder runs with your rights: it reads your
   files, and on this desktop it can also ask for pictures of the screen,
   type and click by itself, read the clipboard, and list, put away or close
   other windows. The desktop program (labwc) offers those services to every
   program that connects, and they are what the rail and Apps and memory are
   built on. So the sandbox above protects you from Windows programs, and the
   Android container from Android apps; from a Linux program only its source
   does. Flatpak is not installed.
2d. **The limits for apps guard against greedy and faulty programs, not
   against hostile ones.** A program can start another outside its own
   compartment, and a person's own settings file can lift the limits for
   that person's apps. One of your own programs can also put your other apps
   to sleep, as Apps and memory does. What the limits promise: an app that
   takes too much is slowed and then ended itself, and the desktop is the
   last thing to go. An app that is ended that way just disappears; nothing
   tells you why yet. A sleeping app is still in memory and is lost when the
   computer is switched off; if memory runs out completely, a sleeping app
   can be the one that is ended.
2e. **A piece of our own code runs inside the desktop program.**
   `patient-desktop.so` (50 lines, in the image as text) replaces one call:
   it lets the desktop keep up to one megabyte, not 4096 bytes, for a program
   that is slow to read, where the desktop would otherwise end that
   program's connection and with it, usually, the program. Newer versions of
   the desktop program do the same themselves. A program that never reads can
   therefore make the desktop hold one megabyte for it, where it held four
   kilobytes before. The library is loaded by a setting of the session's
   start-up script (`LD_PRELOAD`, for the desktop program alone; the cloud
   test checks that nothing the desktop starts has it), and the desktop
   starts without it if the file is missing.
2f. **A virtual PC is a whole other computer, kept in a cage that shares this
   one's kernel.** What the cage is for: a flaw in the hardware QEMU plays
   reaches only what the cage shows (the PC's own disk and firmware settings),
   not your home folder. What it does not stop:
   (a) The kernel is shared, and so is the kernel's interface for virtual
   machines (`/dev/kvm`), a large piece of code that the guest talks to; a
   flaw there is not stopped by the cage. There is no system-call filter
   around QEMU (QEMU's own, `-sandbox on`, breaks its window, so it is not
   used).
   (b) The window is shown through X11, and an X11 program can watch what is
   typed into another one (item 2): a password typed into the virtual PC's
   window can be seen by any other X11 program, and QEMU can see theirs.
   (c) With a network card, the system in the virtual PC reaches the network
   as a phone on the same Wi-Fi would (with this computer's address), and the
   built-in network of QEMU also lets it reach programs that listen on this
   computer's own `localhost`. Make a PC without the card (`--no-network`) if
   it needs none.
   (d) The TPM emulator (`swtpm`) runs outside the cage, with your rights; the
   guest talks to it through a socket. A flaw in it is not stopped by the cage.
   (e) The disk of a virtual PC is a file in your data folder and is not
   encrypted, whatever the guest does with its own disk.
   (f) Nothing is shared with the virtual PC: no folder, no clipboard, no USB
   device. That is safer; it also means files go in and out over the network
   or on a disc image.
   (g) The system inside is a second system to keep up to date, with your
   licence. Whatever it does on the network, including being infected, it does
   from this computer's address.
   (h) Without the processor's hardware help (switched off in the firmware, or
   a computer that is itself a virtual machine without it) QEMU plays the
   computer in software, which is far too slow for Windows.
   (i) The names of the files a cage was given can be read in the list of
   running programs by every user of this computer.
   (j) Not tried: a Windows installed in it, real hardware, the sound and 3D
   of a guest.
3. **Android apps: what shuts them in is Waydroid's work, not ours, and has
   not been reviewed here.** The Android system runs in a container (LXC)
   with the AppArmor profile, system-call filter and no-new-privileges
   setting that Waydroid ships. It shares the kernel, uses the kernel's
   binder driver (Debian's own signed module, loaded only once Android apps
   are turned on), draws through the desktop's Wayland connection (which
   offers it what item 2c lists; whether an Android app can get at that
   connection past Android's own rules has not been looked at), plays
   sound, and reaches the network through this computer (its traffic leaves
   with this computer's address, and it can reach other devices on your
   network as a phone on the same Wi-Fi could). It sees its own data folder
   (`~/.local/share/waydroid`), not the rest of your home folder. Inside,
   Android's own rules separate the apps from each other. Treat Android
   apps like apps you installed on a phone from outside the store. The Mac
   layer (Darling) does not exist yet and will need its own review.
4. **Waydroid and the Android system come from the Waydroid project, not
   from Debian**, because Debian 13 does not have them. That is a second
   party to trust, and a small one: the packages are signed with one
   developer's build key, and the Android system (LineageOS 20, Android 13)
   is fetched from the project's servers and checked only against a
   checksum that comes from the same servers. `personal-os-add-phone-apps`
   accepts the package key only if its fingerprint matches the one written
   into the program, limits the source to that key and to four named
   packages (everything else, including the container tools, comes from
   Debian), and installs no update from it by itself. The fingerprint was
   read from the project's server on 9 December 2026; the project does not
   publish it on a page of its own, another distribution's guide names a
   different (apparently older) one, and the only outside confirmation found
   is that people who add this source without its key are told by apt about
   a key id that matches the pinned one. So the pin guards against a later
   swap, not against a wrong first reading. Because nothing updates by
   itself, an Android system that you do not update keeps its known holes:
   run `sudo personal-os-add-phone-apps --update` now and then
   (`--check` says how old it is). The container tools bring a network
   service of their own (`lxc-net`), which is switched off because nothing
   here uses it.
5. **Secure Boot does not check the live USB stick's own files** (the start-up
   image and the file system). Check the ISO's checksum and signature.
6. **`/boot` of an installed system is not encrypted**, so someone holding the
   computer can change it. The installer of the published ISO offers disk
   encryption for the rest; **that choice has not been tried**, and neither
   has the password prompt it brings at start-up. The installer of the source
   since 0.3.1 has a simple page for the drives that offers **no encryption at
   all** (the partition page that had it is not in its sequence any more); an
   "advanced" way for it is an idea, not made. Without encryption, anyone who
   takes the disk can read it; the audit shows a `WARN` for that.
7. **The live session is for trying, not for private work.** It logs in by
   itself as `user` with the password `live`, and `sudo` needs no password,
   because that is how Debian's live system works. The password is public (it
   is the same on every Debian live system), so a locked live session keeps
   nobody out who knows that; it therefore does not lock by itself (a long
   installation would end behind a lock for no gain). The audit shows a
   `WARN` for the passwordless rights. An installed system removes the
   automatic login and the passwordless `sudo` on its first start; the test
   in the virtual PC confirms that.
8. **Not present:** filtering of outgoing traffic, a password-strength rule
   for passwords changed after the installation (the installer has one),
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
   cloud test runs the add-on on the image in the live session (install from
   Google's server, a page shown, its own check); on an installed system it
   has not been run. Since 0.2.4 Chrome is also the browser that the Web button
   starts, and the person is asked once, after a login, whether to add it
   (item 24 below); the trust described here is given only by that answer.
10. **Builds are not bit-for-bit reproducible.** `DEBIAN_SNAPSHOT` fixes which
    package versions go in, nothing more. Downloads during the build use plain
    `http` (apt still checks every signature, but others on the network can
    see what is fetched and could hold back updates).
11. **Closed-source firmware and CPU microcode** from Debian's non-free-firmware
    area are included, because many Wi-Fi, Bluetooth and sound chips need them
    (Intel, Realtek, Atheros, Broadcom and MediaTek Wi-Fi; Intel "Sound Open
    Firmware"; Intel and AMD graphics) and CPU security fixes arrive that way.
    You cannot inspect it.
12. **What the test in the virtual PC does not exercise.** It runs the audit
    on the running system, logs in at the login screen, works the installer
    and runs a few Windows programs, but several paths stay untried: the
    installer's other choices (item 6), sleep and wake-up, more than one
    user, large Windows programs, and everything that needs real hardware.
13. **Extra packages are not reviewed.** `EXTRA_PACKAGES` (and `apt install` on a
    running system) can add anything in Debian. The audit still fails an image
    that contains a forbidden network service, but it does not judge other
    software. Bluetooth (the BlueZ service and the sound system's Bluetooth
    plug-in) has been in the image since 0.3.2, because mice, keyboards and
    headphones are what people expect, but a radio that strangers nearby can
    talk to is more to defend, so it is **off until the person switches it on**
    in Settings, Bluetooth. Off is kept by the system's switch for radios (it
    remembers across restarts); the first start of a desktop after the update
    that brought Bluetooth switches it off, and so does that update itself. The
    computer is never made visible to other devices: it looks for devices only
    when asked, and pairs only with the one picked, showing the pairing code.
    What is not known: how this behaves on real radios (it was tried against a
    made-up service only), and a radio that is on is reachable by a nearby
    attacker through whatever BlueZ and the kernel's Bluetooth code get wrong.
14. **A cloud build adds parties you must trust**: GitHub's computers, the
    `debian:trixie` container image from Docker's registry, and two GitHub
    actions (`actions/checkout`, `actions/upload-artifact`) that are named by
    version tag, not pinned to an exact commit. The recipe starts only when
    someone with write access presses the button or pushes to the branch
    `build-iso`, can only read the repository and holds no secrets, so it
    cannot sign the image. The checksum on the run page comes from the same run
    as the ISO: it shows the download is undamaged, **not** that the build was
    honest. The container runs with extra privileges because live-build needs
    them. The test that follows the build runs on the same GitHub computer, as
    administrator, with hardware virtualisation; it installs packages
    from Ubuntu's archive there (QEMU, the firmware for it, tesseract,
    xorriso, and the Mono C# compiler with two of its libraries, which builds
    the small .NET test program; none of them goes into the image). The repository is public by default (a free private
    one has too little storage for the ISO), so anyone can read the files and
    download the ISO from the run page; nothing in them is secret.
15. **Secure Boot certificates changed in 2026.** Microsoft's 2011 certificates
    ran out in June 2026 and 2023 ones replaced them. It is not confirmed here
    which of them signs the boot loader in Debian 13, so a PC that trusts only
    one set may refuse the stick until its firmware is updated. Switching
    Secure Boot off to get around that removes this protection and can make
    Windows ask for the BitLocker recovery key. The virtual PC of the cloud
    test starts the image with Secure Boot on, using the key set that comes
    with Ubuntu's firmware package for QEMU (`OVMF_VARS_4M.ms.fd`); which of
    Microsoft's certificates that set holds was not looked at, so the test
    does not answer this question.
16. **The installer runs as administrator with a window on your desktop.**
    While it is open, the administrator account may connect to the desktop's
    X11 helper (`xhost +si:localuser:root`, the same thing Debian's own
    launcher does); the permission is taken back when the installer closes.
    The installer comes from Debian with these changes of ours: it keeps the
    https package sources of the image instead of writing plain-http ones with
    backports; it removes the live tools and itself one name at a time, so an
    installation without a network connection does not fail; its password
    rule is stricter; it shows Personal OS names and pictures; and its first
    page has no link buttons. The build stops if a Debian update moves the
    files these changes touch. On a PC that starts in old BIOS mode and is
    installed without a network connection, the boot loader works but the
    package that refreshes it on updates (`grub-pc`) is not installed. The
    installation in the virtual PC was a UEFI one with a network connection;
    a BIOS installation and one without a network have not been tried.
17. **Hardware limits.** Intel Macs with Apple's T2 chip (2017 to 2020 models)
    are not supported: Debian's kernel lacks the drivers for their keyboard,
    trackpad and audio, and the community patches for them (the t2linux
    project) have not been reviewed or tried here. Older Macs may need
    Broadcom Wi-Fi drivers from Debian's non-free area, which is not turned on.
    NVIDIA graphics use the open `nouveau` driver. The fonts in the image
    cover most scripts, but Chinese, Japanese and Korean show as empty boxes
    until you add their fonts.
18. **Wine's .NET runtime comes from Wine's makers, not from Debian, and
    Wine's web page engine is not included.** Debian 13 has no package for
    the .NET runtime. The switch program fetches Wine Mono 9.4.0 (85 MB) from
    `dl.winehq.org` over https and keeps the file only if its SHA-256
    fingerprint matches the one in the layer file. The fingerprint was
    taken from Wine's own source code (the file that tells Wine which add-ons
    to ask for, at the version tag of Wine 10.0) and matched the downloaded
    file on 9 December 2026; it comes from the same project as the file, so it
    guards against damage and against a later swap of the file, not against
    that project itself. Nothing updates this file by itself. Wine's web page
    engine (Wine Gecko) is **left out on purpose**: in the cloud test, with
    the engine installed by hand, Wine's own browser window stayed blank, and
    a script that makes the web page object crashed Wine 10.0 (both Wine's 64-bit and
    32-bit script programs). The engine that Wine 10.0 asks for is also old
    (Gecko 2.47 came out in June 2016), so shipping it would have added
    known security holes for no working feature. The result: a Windows
    program that shows a web page inside its own window (help viewers,
    start pages, some installers) shows an empty area or may stop. This was
    seen only in the cloud container, with a made-up screen; whether it
    renders on a real desktop is not known.
19. **The update key is one point of trust.**
    Whoever holds the secret key of the update source can send a program to
    every computer that trusts it, and every such computer runs it as
    administrator (the package installs files all over the system). The key is
    meant to live only as a secret of the repository and in the owner's own
    safe place; a person who gets into the repository's settings, or into the
    owner's GitHub account, gets the key. Two-factor login on that account and
    a short list of people who may change the repository are the protection,
    and they are not something this project can check. There is no second
    signer, no hardware key and no transparency log. If the key leaks, the way
    out is a new key delivered by a package signed with the old one (the key
    file is part of the package), which only helps while the old key is still
    only in the right hands: a stolen key can do the same. The signature of the
    source lasts a year and has to be renewed by running the recipe again; a
    source whose signature ran out is refused with a clear message, and the
    computers keep working. **The key exists now** (fingerprint
    `3B0908356A6CF130A1BE91BDBF9B27FF07F1CFDF`; no passphrase, no expiry), and
    **it was shown once, in the chat in which this project was set up, so that
    the owner could paste it into the repository's secrets. Treat it as known to
    everyone who can read that chat, and replace it before real users depend on
    it** (make a new one with `image/update/make-signing-key.sh`, commit its
    public half, store the secret again, build a new image, and change the
    paragraph about the key in the notes that
    `.github/workflows/publish-release.yml` writes, which now calls it a test
    key). The recipe has run
    for real on GitHub: it signed and published the source (0.2.0, 0.2.1, then 0.2.2)
    and the result was read back and checked from outside. Three faults that
    only a real run could show were found and fixed on the way: the package tests
    failed for an ordinary user on the cloud computer (dpkg syncs files by
    opening them for writing; the sudoers rules are read-only), `shellcheck` there
    found two lines the workspace did not, and the look at what is published did
    not follow GitHub's redirect and was fooled by its cache. An installed
    image has read the real source (two cloud builds, from inside the virtual
    PC, with the key that came with the image; it answered that 0.2.1, the
    version it had, is the newest), and later the real update program, in a
    made-up computer, took 0.2.2 from it and put 0.2.1 back. Not yet tried:
    the same in the virtual PC, and a real computer. The base system's own updates come from the
    Debian project's signed archives and are as trustworthy as those are.

20. **The browser tells web sites that it is a PC that runs .exe programs, and
    that is not what it is.** Download pages offered Linux packages to a
    browser that said so; here the .exe is the program that runs (Wine, in
    the sandbox), so the browser says "Windows": in the User-Agent line, in
    `navigator.platform`, in the user-agent data of the page and in the
    header `sec-ch-ua-platform`. It is a disguise, not a protection: a site
    that looks harder (fonts, graphics, timing) can still tell. A site that
    serves something different to Windows visitors serves it here too (a
    page that checks for a Windows-only plug-in will not find one). The
    add-on that does the last three runs a small script in every page's own
    world, with the permission for all sites; it is our file, under 40
    lines, the tests look for any network call in it, and the folder is
    readable by everyone and writable only by the administrator. Anyone who
    can write there can put anything into every page, so that folder is in
    the same class as the programs in `/usr/local/bin`. The header is set by
    a second small script (the add-on's background script) that puts one
    rule into the browser's memory each time the browser starts; it does not
    write into the folder (that is why the folder can stay the
    administrator's, see the row on the browser above). The header is
    therefore set a moment after the browser has started: a request made in
    the first second (a page given on the command line, say) can still carry
    the name of the real platform in that one header, while the User-Agent
    line and the page's own answers are right from the first request (seen
    in the cloud, run 48737200103). Debian's own default
    preferences for the browser are kept: Safe Browsing is **off** (the
    browser does not warn about known bad sites), and so are sign-in, the
    password manager, autofill and network prediction.

    **Google Chrome gets the same words and the same add-on in another way.**
    The User-Agent line comes from the same start-up file, read by
    `personal-os-browser` (which names Chrome's package so that the version in
    the line is Chrome's own). Chrome, from its version 137, no longer loads an
    add-on from the command line, and a folder of the administrator is not
    enough for it, so `personal-os-browser-install` packs the add-on as a signed
    `.crx` (version 3; the key is made on the computer and kept for the
    administrator only in `/var/lib/personal-os/chrome-addon-key.pem`, mode 0600,
    so that the add-on keeps its name when it changes) into
    `/usr/share/personal-os/chrome/` and names it in
    `/opt/google/chrome/extensions/NAME.json`, the place where Chrome looks for
    add-ons that a system adds. Both are the administrator's files. What the
    cloud check found out about this road is in README.md ("Google Chrome
    add-on"); the add-on's three files are the same as the other browser's.
21. **A .exe file that has the execute mark is run by `open-app`, whoever
    started it.** The kernel hook hands every file that begins with `MZ` to
    `open-app` when anything tries to execute it: the file manager, a
    script, a program. It runs with the rights of that process, as an
    ordinary Windows program would in the sandbox (no home folder, no
    other files), and refuses to run as administrator. Debian 13's Wine
    registers no hook of its own: in the cloud (run 48652223625), with the
    layer's packages installed the way the switch program installs them
    (no recommended packages), there was no `binfmt-support`, no folder
    `/usr/share/binfmts` and no file with binfmt in its name. The package
    `wine-binfmt` exists, is only suggested by Wine and is not installed;
    a person who installs it by hand gets a second entry for the same two
    letters that starts Wine **without** the sandbox, and the entry that was
    registered last wins. Nothing else runs a Windows program outside the
    sandbox, but a person who gives a downloaded file the execute mark by
    hand and starts it from a terminal now gets a sandboxed Windows program,
    not a refusal. The hook has not been tried on an image yet (the boot test
    of the next image build starts a file with the execute mark and prints the
    state of the hook).

22. **A desktop file that the person changed is not brought up to date.** The
    four files of the desktop that each account has a copy of (the keys and
    the mouse, the menu, the start-up list, the environment) are replaced at
    the start of the desktop by the file of the new version only when the
    copy is exactly one that Personal OS shipped. If the person changed it
    (a key of their own, a line in the start-up list), it stays as it is,
    and the new one is put next to it as `NAME.personal-os-new`; the new
    keys and menu then do not reach that person until they take the new
    file over themselves. That is deliberate: a person's own settings are
    never overwritten. A version that was shipped but is missing from the
    list is treated as changed, so the cost of a mistake in the list is a
    file next to the old one, never a lost change. The refresh has been run
    by hand on the real files of the earlier versions and with stand-ins in
    the tests; it has not run on an image or after a real update yet.

23. **Updates install by themselves, and "Update now" asks for no password.**
    By default every computer installs what the update source offers, every
    night at 3 by its own clock (up to ten minutes later, by chance), and a
    quarter of an hour after it starts when it was off at night; the base
    system's updates come with it. Nobody has to press anything, so **whoever
    holds the update key can put a program on every computer, at night,
    without a person doing anything** (item 19: the key is the one point of
    trust; with "Tell me" that was true as well, but a person pressed the
    button first). A computer that is off, on a battery below 40 per cent,
    or whose clock is wrong installs nothing; one update that would remove
    programs waits for the person. Nothing restarts the computer (the
    rail's **R** says when it should be). The button "Update now" asks for
    no password: any program that runs in the person's own session can start
    an update by running `pkexec personal-os-update-now apply`. That can do
    no more than the nightly job does (install what the signed source
    offers), and it cannot change the source, the settings or the mode, nor
    go back to an earlier version: those still ask for the password. Somebody
    who is logged in from far away (not at the computer) is asked for the
    password as well. The audit and the tests keep this the only action of
    Personal OS that needs no password. To have it ask, see "Decisions you
    may change".

24. **Google Chrome is added by an offer, and the browser that came with the
    system is taken away; what that asks you to trust.** The image cannot carry
    Chrome (Google's terms do not let a distribution do that), so the browser in
    the image is Chromium, and Chrome is added later, only when the person says
    yes. The program `personal-os-browser --offer` runs in the background after
    a login, waits for a network, and asks in a window. "Add Chrome" runs
    `personal-os-browser-install` with the administrator's rights through
    `pkexec`; the password goes to the system's own password window, never to a
    program of ours, and the polkit action
    (`org.personal-os.browser-install`) asks for it every time and for every
    kind of session. The root program then (1) runs `personal-os-add-chrome`
    (item 9: Google's key is accepted only when its fingerprint is the one
    written into that program), (2) packs the add-on (item 20), and (3) only
    when Chrome is installed, runs `apt-get purge` for the packages named
    `chromium` or `chromium-*`. A person's own files stay, bookmarks and
    passwords of the old browser included, but Chrome does not read them, and
    nothing is moved. When a step fails nothing is taken away and the window
    says what failed. **What this puts into your trust:** Google's package
    source and key (it updates Chrome by itself through the system's own
    updates, item 9); a download of about 150 MB over https at the time of the
    answer; the root program and its packer (about 275 lines of shell and
    Python, `launcher/bin/personal-os-browser-install`), which the tests take apart. **What stays
    open:** (a) the offer asks without being asked; anyone who dislikes that
    answers "Never ask again" (a one-word file in the person's own folder,
    `~/.config/personal-os/browser-offer`), and a program running as the person
    can write that file or draw a look-alike window, as it could for any other
    window of the desktop; it cannot make the password window do more than the
    one action, which names the program and its path. (b) Chrome and the old
    browser are never both on the computer after a successful change, but the
    helper's `--keep-old-browser` and a failing purge leave both; the audit
    does not mind. (c) The helper refuses to run in the live session, where
    what is added is gone when the computer is switched off. (d) Whether Chrome
    accepts the add-on without asking the person (an add-on that a system
    adds can be switched off by Chrome until somebody agrees) was looked at in
    the cloud, with the real Chrome (README.md, "Google Chrome add-on"); it has
    not been seen on an image in a virtual PC or on a real computer.

25. **A program of ours erases a USB stick as administrator; what that asks you to trust.**
    Programs that write disk images (Rufus, Etcher) cannot run in the Windows layer, so `personal-os-usb`
    (the window) and `personal-os-usb-write` (the program that runs as administrator) do it. The window runs as
    the person: it opens the image file itself and hands it to the root program on its standard input, so the
    root program never opens a path that a normal user chose. The window starts the root program through `pkexec`
    only, and the polkit action `org.personal-os.usb-write` asks for the administrator's password every time, for
    every kind of session (the audit fails any action of ours that says yes without a password, except the two
    exceptions of the row "Administrator rights"). The root program is told its device and the size that the window
    showed; it lists devices itself (only whole disks that sit on a USB port, or an SD card), refuses everything else,
    and checks again at the moment of writing that the name has the shape of a stick (`sd..` or `mmcblk..`), that its
    size is the one shown (a stick that was swapped for another meanwhile is refused), that it is not write-protected,
    not smaller than 64 MB nor bigger than 512 GiB, not the disk that the image lies on, not in use as swap, not held by
    another device, and that nothing on it is mounted except under `/run/media` or `/media` (those are let go first,
    with `umount`, never forced). It opens the stick exclusively. The first and the last megabyte are wiped first so
    that no old table is read half; the image is written in chunks of 4 MiB, flushed at every 16, and read back after
    the cache of the stick was thrown away, and compared with a SHA-256. A closed pipe or a signal is a stop, and what
    it leaves is told in words (nothing written; half an image; not yet read back). The tests run the root program on
    a made-up root with made-up disks and files (they never open a real disk); the boot test plugs in a stick of
    128 MB. **What stays open:** (a) a person who is allowed to become administrator and picks a stick can erase it,
    which is what the button is for; the window says so before, and again in the confirmation. (b) The program trusts
    the kernel's own report about what is a USB stick: an internal disk behind a USB bridge is listed (as it is by
    every such tool), and the person sees its name and size. (c) A stick whose firmware lies about its size or drops
    writes can pass a read-back that its own cache serves; the system's cache is thrown away first, but a stick is
    only as honest as its controller. (d) The image is not checked for being the one the person meant: comparing its
    signature or checksum before writing is the person's job; the window only refuses files that are no disk image.

How well the tests catch mistakes: during development, deliberate mistakes were
put into the scripts one at a time and the tests had to fail each time: 14 in
the audit and first-start tools, about ten in the sandbox, and 18 in the build
script, the package check and the firmware list. One test that could not fail
was found and fixed on the way, and all 18 were caught after that. The cloud
recipe's rules have 11 such breaks built into the test suite. Later came 13
in the Android set-up program (three were only caught after its tests were
made stricter) and 21 in Apps and memory (all caught). Apart from the cloud
recipe's, these were one-time checks done by hand and are not part of the
repository.

## Decisions you may change

| Choice | Now | To change it |
|---|---|---|
| Browser | Chromium from Debian in the image; Google Chrome after the person says yes to the offer (item 24 below) | Replace `chromium` in `image/config/package-lists/browser.list.chroot`, or build with `WITH_BROWSER=0`; to add Chrome at once, `personal-os-browser --install` (asks for the password) |
| The offer to add Google Chrome | Asked once, about 90 seconds after a login with a network; "Not now" asks again after a week | Answer "Never ask again", or `echo never > ~/.config/personal-os/browser-offer` (for one person); on the image, take the `personal-os-browser --offer` line out of `personal-os-look` (`start_browser_offer`) |
| What the browser says it is | A PC that runs .exe programs (item 20 below), in Chromium and in Chrome | Delete `/etc/chromium.d/personal-os-windows`, the folder `/usr/share/chromium/extensions/personal-os-platform` and, for Chrome, `/opt/google/chrome/extensions/*.json` |
| Wi-Fi hardware address | One stable made-up address per network | Set `random` instead of `stable` in the NetworkManager file |
| Ping | Answered, limited to 10 a second | Delete the two `echo-request` lines in `nftables.conf` |
| A blocked kernel module or file system | Blocked | Delete its line in `personal-os-hardening.conf` and restart |
| Screen lock | After 5 minutes without input, and not while a song or a video plays | Settings, Look (the minutes before the screen locks; 0 is never), or `personal-os-look set lock.timeout 10` |
| Login screen | Our graphical one | Build with `WITH_LOGIN_SCREEN=0` for a text login, or on a running system `sudo systemctl disable greetd` |
| Start-up picture | Shown | Build with `WITH_SPLASH=0`, or take `splash` out of `/etc/default/grub.d/50-personal-os.cfg` and run `sudo update-grub` |
| Kinds of apps | All off until turned on in Settings | The files in `/usr/share/personal-os/modules`; your own versions go in `/etc/personal-os/modules` |
| The .NET runtime of the Windows layer | Fetched from Wine's makers when Windows apps are turned on; put into a person's Windows drive when the first .NET program is opened | Copy `/usr/share/personal-os/modules/exe.module` to `/etc/personal-os/modules/` and delete the `ADDONS` and `ADDON_*` lines there; .NET programs then fail |
| Updates of Waydroid and the Android system | Only when you run `sudo personal-os-add-phone-apps --update` | Nothing built in; an automatic update would let the holder of that project's key put programs on the computer at any time |
| Automatic updates | Security archive only (a switch in Settings, Updates) | Edit `52personal-os-unattended`, or `sudo personal-os-update set security no` |
| What Personal OS does about its own updates | Looks every night at 3 and installs (mode "Install by itself") | Settings, Updates; or `sudo personal-os-update set mode off` or `notify`; the source's address is `SOURCE_URL` in `/etc/personal-os/update.conf` |
| Updating without a password | The button "Update now" asks for none, for a person at the computer | In `/usr/share/polkit-1/actions/org.personal-os.policy` put `auth_admin` in place of `yes` in the action `org.personal-os.update-now`; the button then asks for the password |
| The login screen's Restart and Shut down | Work without a password: the screen's own account may restart and power off, nothing else | Delete `/usr/share/polkit-1/rules.d/50-personal-os-login-power.rules` (or build with `WITH_LOGIN_SCREEN=0`, which leaves it out); the buttons then fail, and the computer is restarted from the rail's power button after logging in |
| Writing USB sticks | The password window asks every time (`org.personal-os.usb-write`) | Delete `personal-os-usb` and `personal-os-usb-write` for a computer with no such program |
| Documentation and manual pages | Left out to save space | Build with `KEEP_DOCS=1` |
| Bluetooth | Installed, off until switched on in Settings, Bluetooth | Take `bluez` and `libspa-0.2-bluetooth` out of the package list and of `image/update/needs.list` for an image without it; on a running system `sudo systemctl mask bluetooth` |
| Fonts | Most of the world's scripts (`fonts-noto-core`), not Chinese, Japanese, Korean | Build with `EXTRA_PACKAGES="fonts-noto-cjk"`, or delete `fonts-noto-core` from the package list for a smaller image |
| Account password in the installer | At least 8 characters | `image/config/includes.chroot/etc/calamares/modules/users.conf` |
| Installing a `.deb` file | Never by double-click; `open-app FILE.deb` in a terminal asks for the administrator password | `launcher/data/personal-os-open.desktop` |
| Any other package | Not installed | Build with `EXTRA_PACKAGES="name ..."`; the package is not reviewed (item 13 above) |

## Reporting a problem

There is no security contact or disclosure process yet. Before Personal OS is
shared with anyone else, this section needs a real address and a promise about
response times.
