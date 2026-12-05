# Raspberry Pi setup

Connect the MIDI Captain and Kemper to a Raspberry Pi to use Bosun over the local network and show Bosun Stage on an HDMI display. Kemper Player and Kemper PROFILER (Head, Rack, Stage) are supported; PROFILER support is experimental and its hardware validation is pending. The installer sets up the hub, automatic MIDI connection, Stage startup, firmware update support and the read-only display viewer.

## Requirements

- Raspberry Pi with Raspberry Pi OS based on Debian Trixie, a configured network connection and internet access for installation.
- MIDI Captain running Bosun, plus the USB devices you want to connect.
- A full copy of this repository. Keep the Pi software and desktop app on matching releases.
- For remote administration, enable SSH using your own account and connection settings.

Firmware updates through the Pi require a supported RP2040 Captain with 8 MiB flash that already runs Bosun (10-switch, or the experimental [Mini 6](../../docs/mini6.md)); updates keep the pedal model and Stage on HDMI follows its switch layout. The automatic USB-MIDI connection matches Captain and Kemper/PROFILER device names. Use the USB connection supported by your model and installed Kemper OS.

For Head/Rack/Stage connected by MIDI DIN, connect Captain OUT to Kemper IN
and Kemper OUT to Captain IN. Connect only the Captain to the Pi by USB and
leave Kemper USB disconnected to avoid duplicate MIDI routes. The Pi still
provides editing and the Bosun Stage display; the DIN connection needs no USB
MIDI bridge. See [PROFILER setup](../../docs/kemper-head.md).

## Install on the Pi

For a guided first setup, open **Setup guide** in Bosun Desktop, choose a Pi configuration and follow **Prepare the host**. Desktop exports a package with Stage already built and generates a Windows PowerShell command to copy and install it. Use Raspberry Pi Imager to prepare Raspberry Pi OS Lite 64-bit (Trixie), networking, your account and SSH first. See the [illustrated setup guide](../../docs/first-setup.md).

The source-based installation below remains available for development and manual setup.

Run these commands in a terminal on the Pi. They build the Stage page and install the services; they do not flash Captain firmware.

```bash
sudo apt-get update
sudo apt-get install -y git nodejs npm
git clone https://github.com/danmigdev/bosun-midi-captain.git bosun
cd bosun
npm --prefix editor install --no-audit --no-fund
npm --prefix editor run build:stage
sudo bash tools/rpi-hub/install.sh
```

The installer handles the remaining system packages, application account, USB access and service startup. Keep the Stage build step: the installer copies a built page and does not build it itself.

Connect the Captain and Kemper by USB. The installed services start automatically at boot and reconnect the devices when they become available.

Check the installation with:

```bash
systemctl is-active bosun-hub.service bosun-midi.timer bosun-kiosk.service
```

Each service should report `active`. Keep the Pi powered during a firmware update.

## Connect the app and browser

To connect a phone directly to the Pi without a separate router, make the Pi a
Wi-Fi hotspot in the app ([Wi-Fi from the app](#wi-fi-from-the-app)) or follow the
[manual hotspot setup](hotspot/README.md). It starts automatically after reboot
and supports Android editing of the USB-connected Captain.

In Bosun Desktop or Android, select **Raspberry Pi (network) → Find Raspberry Pi** and choose your Pi. If discovery does not find it, enter its hostname and port `9876` manually. Android can also connect without a network, over [Bluetooth](#connect-android-over-bluetooth).

Open `http://YOUR_PI_HOSTNAME:8080/` to use Stage from a browser on the same network. Replace `YOUR_PI_HOSTNAME` with your Pi's address. This page uses the connected pedal's live state and accepts Stage inputs.

If a firewall is enabled, allow these ports from your local network:

| Port | Purpose |
| --- | --- |
| TCP 9876 | App connection |
| UDP 9877 | Automatic Pi discovery |
| TCP 8080 | Stage browser page |
| TCP 8081 | Live browser connection |

Keep these services on your local network; they are not a public internet service.

## Connect Android over Bluetooth

Android can also edit the USB-connected Captain through the Pi over Bluetooth,
without a shared network or hotspot. It uses the Pi's built-in Bluetooth
(Pi 3, Pi 4, Pi 5, Zero 2 W) or a USB adapter supported by Linux. The app
works as over the network; Stage in a browser and firmware updates still use
the network.

1. Start or restart the Pi. For five minutes after the hub has Bluetooth
   ready, the Pi is visible to other devices and accepts new pairings.
2. On Android, open **Bluetooth settings** and pair the Pi. It appears under
   its hostname, for example **bosun**. Confirm the pairing prompt.
3. In Bosun, choose **Raspberry Pi (Bluetooth)**, select the Pi (marked
   **Bosun hub**) and choose **Connect**. Android 12 and later first ask to
   allow **Nearby devices**. The app remembers the Pi and reconnects to it.

   <img src="../../docs/ui-test-screenshots/app-bluetooth-connection.png" width="300"
     alt="Android connection screen with Raspberry Pi (Bluetooth) selected and the paired Raspberry Pi marked Bosun hub">

A paired phone connects at any time; after the five minutes, the Pi is no
longer visible and accepts no new pairings. To pair another phone later, use the
Bluetooth pairing [footswitch shortcut](#footswitch-shortcuts) or restart the Pi. Only paired devices can connect,
over an encrypted link. Keep the phone within Bluetooth range of the Pi,
typically about 10 m, less through walls or a crowd.

Check that the hub serves Bluetooth:

```bash
journalctl -u bosun-hub.service -b --no-pager | grep -i bluetooth
```

It reports `Bluetooth editing on ...` and whether pairing is open, or why
Bluetooth is unavailable; it retries by itself, for example while the adapter
starts. The installer adds the `bluez` and `python3-dbus-fast` packages when
the Pi is online and adds the `bosun` account to the `bluetooth` group, which
lets the hub register its service with BlueZ. An offline Pi still installs and
updates without them; rerun the installer when it is online.

The hub accepts `--bluetooth-pairing-window SECONDS` (0 to 3600, default 300;
0 never opens pairing) and `--no-bluetooth`. To use them on the Pi, run
`sudo systemctl edit bosun-hub.service`, copy the `ExecStart=` line shown by
`systemctl cat bosun-hub.service` under `[Service]` after an empty
`ExecStart=` line, and append the option. Check the override after updates,
as it replaces the installed command.

Troubleshooting:

- **The Pi is not listed on the phone:** the five minutes have passed. Use the
  Bluetooth pairing shortcut, or restart the Pi, and pair again.
- **Pairing fails after the phone forgot the Pi:** BlueZ refuses to pair again
  with a phone it still knows. Remove the phone on the Pi, restart it and pair
  within five minutes:
  ```bash
  sudo bluetoothctl devices Paired
  sudo bluetoothctl remove AA:BB:CC:DD:EE:FF
  sudo reboot
  ```
- **"Cannot reach ... over Bluetooth":** check that the Pi is on and in range
  and runs this release, and that Bluetooth is not blocked:
  `rfkill list bluetooth`, then `sudo rfkill unblock bluetooth` if needed.

## Footswitch shortcuts

Two Captain shortcuts act on the Pi. Both are off until you choose their
switches in Bosun **Settings → Footswitch shortcuts**: then hold the two
switches of a pair together, and no other switch, for the hold time (2 seconds
by default). The switches' own actions still run when they are pressed, so pick
switches whose press is harmless. The Captain's screen shows the result for a
few seconds; without a connection to the Pi it shows `Not connected` and nothing
changes.

| Shortcut | The Pi | The Captain shows |
| --- | --- | --- |
| Bluetooth pairing | Opens the pairing window again: visible to phones and accepting new pairings for five minutes, as after a start. | `Pairing open 5 min`; `No Bluetooth` while the Pi's Bluetooth is not ready. |
| Wi-Fi on/off | Turns its Wi-Fi off, or back on in the mode it had (hotspot or home Wi-Fi). | `Wi-Fi switching...` at once, then `Wi-Fi off` or `Wi-Fi on`; `Wi-Fi error` when that failed and the previous state was kept (or Wi-Fi cannot be changed on this Pi); `Wi-Fi busy` while another change runs. |

![Settings section Footswitch shortcuts with Bluetooth pairing on A and B and Wi-Fi on/off on C and D](../../docs/ui-test-screenshots/settings-footswitch-shortcuts.png)

Turning the Wi-Fi off disconnects everything that reaches the Pi over Wi-Fi,
including phones on its hotspot. Ethernet and Bluetooth stay connected. With
`--bluetooth-pairing-window 0` the pairing shortcut shows `Pairing disabled`.

## Wi-Fi from the app

Connected to the Pi over the network or Bluetooth, Bosun **Settings → Raspberry
Pi Wi-Fi** shows how the Pi uses its Wi-Fi and changes it:

- **Hotspot:** the Pi's own Wi-Fi network (name, password, country), for a phone
  without a router; the Pi is then at `10.42.0.1`. This is the
  [manual hotspot setup](hotspot/README.md), done for you.
- **Home Wi-Fi:** the Pi joins an existing network (name, password).
- **Off.**

![Settings section Raspberry Pi Wi-Fi with the hotspot selected](../../docs/ui-test-screenshots/settings-pi-wifi.png)

Names are 1 to 32 bytes, passwords 8 to 63 ASCII characters, the country is the
two-letter code of where the Pi is used. Leave the password empty to keep the
one stored for that hotspot or network. The hotspot needs `hostapd` and
`dnsmasq-base`, which the installer adds when the Pi is online; home Wi-Fi and
off need only NetworkManager, which Raspberry Pi OS includes.

A change takes from a few seconds to about a minute. When the new setting does
not work (wrong password, network not in range, hotspot not starting), the Pi
goes back to the previous one and the app shows why. The device you edit from
loses its connection when it reaches the Pi over the Wi-Fi being changed;
reconnect afterwards, or use Ethernet or Bluetooth to follow the change.

The first change detects how the Pi is set up: a hotspot made with the manual
guide is recognized and kept as it is, and so is a network chosen in Raspberry
Pi Imager. Ethernet is never changed.

How it works: the hub writes the request to `/var/lib/bosun-hub/wifi`. The root
service `bosun-wifi.path` runs `/usr/local/libexec/bosun-wifi`, which removes
the request as soon as it has read it, checks it again and switches `wlan0`:
NetworkManager's connection `bosun-wifi` for home Wi-Fi; `bosun-hotspot.service`
(hostapd with `/etc/hostapd/bosun.conf`) and the NetworkManager bridge
`bosun-ap` for the hotspot. The result, without passwords, is in
`/var/lib/bosun-wifi/status.json` and `journalctl -u bosun-wifi.service`. The
mode is kept in `/etc/bosun/wifi.json`; passwords only in
`/etc/hostapd/bosun.conf` and NetworkManager, both readable by root only.

### Recovery

When the Pi cannot be reached after a Wi-Fi change:

- connect over Ethernet or, from Android, over Bluetooth, and choose another
  mode in the app;
- or turn the Wi-Fi off and on with the Wi-Fi shortcut, which returns to the
  mode the Pi had before it was turned off;
- or, in a terminal on the Pi (keyboard and HDMI, or SSH over Ethernet), check
  the last change:
  ```bash
  journalctl -u bosun-wifi.service -n 50 --no-pager
  cat /var/lib/bosun-wifi/status.json
  ```
  To return to the hotspot by hand:
  ```bash
  sudo nmcli radio wifi on
  sudo install -m 644 /usr/local/share/bosun-wifi/80-bosun-hotspot.conf /etc/NetworkManager/conf.d/
  sudo nmcli general reload conf
  sudo systemctl enable bosun-hotspot.service
  sudo systemctl restart bosun-hotspot.service
  ```
  To return to home Wi-Fi by hand:
  ```bash
  sudo systemctl disable --now bosun-hotspot.service
  sudo rm -f /etc/NetworkManager/conf.d/80-bosun-hotspot.conf
  sudo nmcli general reload conf
  sudo nmcli device set wlan0 managed yes
  sudo nmcli radio wifi on
  sudo nmcli connection up bosun-wifi
  ```
  After a change by hand, run `sudo rm /etc/bosun/wifi.json`: the next change
  from the app or the shortcut detects the setup again.

## HDMI display

### Optional quiet boot and Bosun loading screen

After installing the appliance, run this from the complete Bosun checkout:

```bash
sudo bash tools/rpi-hub/install-boot-splash.sh
```

This routes console diagnostics (including filesystem checks and cloud-init) to
tty3, hides normal kernel/systemd output and the tty1 login prompt, and disables
the Pi 3's rainbow splash. The display stays black until the existing Cage and
Chromium kiosk starts. Chromium then shows the Bosun logo and the release from
`editor/package.json` until Stage mounts. The version refers to the checkout used
for this installation, not the connected Captain firmware. After 15 seconds
without a pedal, the loading screen also shows `Waiting for the pedal…`.

Without the optional early framebuffer screen below, there is no logo during the
earlier OS startup. Plymouth is explicitly disabled:
attempts to add a separate graphical boot screen failed to boot on the tested
Pi 3 with kernel `6.18.34+rpt-rpi-v8`. The exact cause was not established.
No additional display process, package installation, or initramfs
rebuild is involved. Brief black intervals during HDMI mode changes remain possible.

The installer preserves the currently deployed Stage JavaScript/CSS: it only
adds the initial branding to `index.html`. It does not restart services or reboot;
the boot configuration applies on the next restart. It does not change MIDI
routing, power management, filesystem write protection or HDMI recovery timing.
Original `config.txt` and `cmdline.txt` are kept alongside them with the suffix
`.bosun-before-splash`; rerunning the installer preserves these first backups.

Once enabled, the full appliance installer refreshes the splash version on
updates. After a Stage-only deployment, rerun `install-boot-splash.sh` from the
matching checkout to refresh the loading screen too.

For troubleshooting, SSH and journal output remain available. To recover the
normal HDMI console, remove `quiet`, `bosun.quiet=1` and `logo.nologo` from
`/boot/firmware/cmdline.txt`, replace `console=tty3` with `console=tty1`,
and remove the parameters beginning with `loglevel=`, `vt.global_cursor_default=`,
`systemd.show_status=` and `rd.systemd.show_status=`. Keep the file on one line
and preserve all other parameters, especially `root=`. The tty1 login prompt
returns automatically when `bosun.quiet=1` is absent. Keep `plymouth.enable=0`
and `nosplash` while the Plymouth package is installed, including after restoring
the saved original boot files, to prevent the early splash from being enabled.

### Early framebuffer logo with a reversible boot trial

On the tested 64-bit Pi 3 boot layout (`auto_initramfs=1`, `initramfs8`), an optional
early systemd service draws the same logo and version after the KMS framebuffer
and console setup are ready. A bar below the version advances at startup
milestones: 20% after console setup, 45% after system initialization, 65% before
the hub starts, and 80% before the kiosk starts. Chromium continues at 90% and
reaches 100% only when Stage mounts; waiting for a pedal does not advance it.
These percentages describe phases, not measured remaining time.

Each framebuffer update writes once to the existing `/dev/fb0`, then exits.
All four updates finish before Cage starts, so they do not compete with the
kiosk. They do not change video
modes, switch virtual terminals, or claim DRM ownership. A missing framebuffer or
drawing error is ignored so normal startup continues. Each service has a three-second
timeout; only the first waits up to two seconds for KMS. Images are rendered
at installation time, with no animation loop; progress state is kept in `/run`.
This uses neither Plymouth
nor the kernel's `fullscreen_logo` image parser. HDMI startup and mode changes can
still produce short blank/no-signal intervals.

Prepare it from a complete checkout with `build-essential`, `python3-pil`
and `fonts-dejavu-core` installed:

```bash
sudo bash tools/rpi-hub/prepare-framebuffer-splash.sh
sudo reboot '0 tryboot'
```

Preparation installs services guarded by a trial-specific kernel parameter and
creates `tryboot.txt` with a separate cmdline. The existing initramfs is reused.
It checks that the
normal config, cmdline, initramfs, kernel and firmware files remain byte-for-byte
unchanged, and saves copies under the printed `/var/tmp/bosun-splash-trial.*/known-good`
directory. Previously installed splash assets and units are backed up under its
`installed` subdirectory. Raspberry Pi's `tryboot` flag applies to one boot only: the next normal
restart uses the previous configuration, including after a failed trial.

Verify the visible logo-to-Stage sequence, SSH, and hub/MIDI services after the
trial. `/run/bosun-splash.result` reports whether the helper drew the image, and
`/run/bosun-splash.progress` records the last completed milestone. Only
after a successful trial, make that exact image permanent using the manifest path
printed during preparation:

```bash
sudo python3 tools/rpi-hub/boot-splash/trial.py commit /var/tmp/bosun-splash-trial.XXXXXX/trial.json
```

Commit refuses a different running trial, incomplete milestones, or changed
boot files, images and services. It keeps the
original kernel, firmware, config and initramfs, enables the tested services and
adds its activation parameter. Removing `bosun.framebuffer_splash=1` from `cmdline.txt`
disables the drawing on the next boot without removing the helper. Keep the
known-good directory to restore previous boot files and splash assets. Subsequent runs of
`install-boot-splash.sh` refresh the version in both the early picture and the
browser screen; renderer changes require a new trial.

### Custom startup logo

Choose a startup logo in Bosun Settings while connected to the Pi over the
network; **Use Bosun logo** restores the original. The logo replaces the Bosun
icon and the "Bosun" name on the loading screens; the version line and the
progress bar stay. Bosun Desktop or Android scales the image and sends ready-made
pictures, so the Pi decodes no image itself: the hub only checks their structure,
and Chromium displays the PNG.

The hub keeps the logo in `/var/lib/bosun-hub/boot-logo` and inserts it into the
Chromium loading screen as it serves Stage. No Stage file changes, so the logo
survives Stage deployments and updates.

The early framebuffer pictures change only where the framebuffer splash above
is installed. `install-boot-splash.sh` installs `bosun-boot-logo.path`, which
runs a small root helper whenever the logo changes. It copies the logo's pixel
rows into the four pictures and keeps the original Bosun pictures in
`/opt/bosun-hub/boot-splash/default`, so **Use Bosun logo** can restore them.
Its result is in `/run/bosun-boot-logo/status.json` and
`journalctl -u bosun-boot-logo.service`. Settings reports the early screen as
unavailable without the framebuffer splash, and as pending until the helper has
run. Rerunning `install-boot-splash.sh` after an update renders new pictures and
pastes the logo into them again. After a trial commit the hub reapplies the
logo when it starts at the next boot. Changing the logo between preparing and
committing a trial changes the installed pictures, so the commit refuses; prepare
the trial again.

`/opt/bosun-hub`, the hub code and the boot splash files are owned by root;
only the Stage bundle belongs to the `bosun` account that runs the network
services. Earlier installers handed the whole directory to `bosun`, which let it
change files that root runs at boot. Rerunning `install.sh` corrects an existing
installation; `install-boot-splash.sh` also takes back the boot splash files.

### Stage output

Connect and power an HDMI screen. Stage is configured to open automatically at startup and select the screen when it is connected later. The screen's advertised preferred resolution is used; a 1920 × 440 panel should advertise that mode. Check the actual image and supported resolution on your screen after connecting it.

For the separately powered bar display, connect HDMI to the Pi and USB power to
its own supply. A panel can report itself connected before it is ready to show
the signal. The output service therefore waits three seconds after boot-time
detection or an HDMI hotplug event, then turns HDMI off for two seconds and
reenables the panel's preferred mode. Stage stays on the virtual output during
that interval; the browser, hub and MIDI connection keep running.

Recovery runs once per connection event, with up to three attempts if a display
command fails. It does not repeatedly blank a healthy display. It also checks
connector status in case a hotplug notification is missed. After powering or
reconnecting the display, allow about ten seconds for the picture to settle.
The VNC viewer disconnects during recovery and can be reopened a few seconds later.

Stage restarts by itself when its page stops running: the page reports to the hub
every five seconds, and `bosun-stage-watchdog.service` restarts the kiosk after 20
seconds without a report, or two minutes after a start that never showed Stage (then
ever less often, up to every 15 minutes). The hub, MIDI and the Captain are not
affected. Until Stage is back, the display is dark.

Without an HDMI screen, the Pi keeps a virtual 1920 × 440 display available for the viewer below. The kiosk uses reduced motion to keep its light bars steady.

While the Captain's screensaver runs, Stage is black and shows the startup logo
with the same effect as the Captain's screen; only position and transparency
change, so it moves despite reduced motion. A switch press on the Captain or a
tap on Stage wakes both, and does nothing else. The hub asks the Captain for its
screensaver whenever it connects, so a Stage opened meanwhile shows it at once.
The "Updating" screen takes priority.

Beside its **X** button, Stage shows the Pi's own radios as small status icons:
Bluetooth while the hub serves it (green while an app is connected over
Bluetooth, with the minutes left while pairing is open, for example **4m**), and
the hotspot or the home Wi-Fi while it is up. The hub sends Stage every change
at once and checks the Wi-Fi every 30 seconds; Desktop and Android show the same
icons on a Pi connection. See
[Bluetooth and Wi-Fi icons](../../docs/stage-instrument-display.md#bluetooth-and-wi-fi-icons).

The Pi hides its cursor when no mouse is connected and restores it when a mouse
is plugged in. Touchscreen input remains available without a mouse cursor.

## View the actual Pi display on Windows

![Actual Stage picture rendered by the Pi](../../docs/ui-test-screenshots/stage_vnc.png)

Configure an SSH host alias for your Pi and confirm that key-based login works without an interactive prompt. Supply your own hostname, account and key in your SSH configuration.

From a copy of this repository on Windows, run:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\tools\rpi-hub\open-stage-vnc.ps1 -HostName "YOUR_SSH_ALIAS"
```

Replace `YOUR_SSH_ALIAS` with your configured alias. The helper opens the SSH connection in the background and launches the viewer. Run the same command to reopen it later. If local port 6080 is occupied, add `-LocalPort 6082`.

The viewer shows the actual picture rendered on the Pi. It is read-only: clicking it cannot change rigs or effects, and resizing the browser does not change the Pi's display resolution. The stream is limited to 10 frames per second; that does not set the HDMI screen's refresh rate.

The separate `http://YOUR_PI_HOSTNAME:8080/display-preview.html` page simulates an 11.3-inch, 1920 × 440 layout inside your browser. Its **Adatta**, **1:1** and **Schermo intero** buttons change the preview size. That page renders on the viewing computer, has its own appearance preferences and can control the pedal. Use the VNC viewer to inspect the Pi's actual display.

## Updates

For Captain firmware, follow [Update firmware](../../README.md#update-firmware) in the main guide.

### Update the Pi from Bosun Desktop

From release 0.8.6 on, **Maintenance → Update Bosun** in Bosun Desktop, connected
to the Pi over the network, first updates the Pi software to the release bundled
with Desktop, then the Captain firmware. No SSH or password is needed. A Pi with
0.8.5 or older is updated once with the Setup guide command; Desktop shows that
command when the Pi cannot update itself. Android does not update the Pi.

Desktop uploads the release's Pi package and its signature to the hub. The hub
only stores them and asks the root service `bosun-pi-update.path` to install
them. That service:

1. refuses the package unless its signature verifies against the trust anchor
   below, before reading anything inside it, and while a Captain firmware update
   is running;
2. unpacks a private copy, accepting only plain files and directories within
   size limits;
3. saves the installed release (`/opt/bosun-hub`, the Bosun units and udev rules,
   `/usr/local/libexec/bosun-*`, `/usr/local/share/bosun-*` and the trust anchor), runs `quick-install.sh`
   and checks that the hub, kiosk and MIDI timer are active and that the hub
   reports the new version;
4. restores the saved release and restarts the services when any step fails.

The hub, Stage and MIDI wiring restart once during the update; Desktop
reconnects by itself. System packages are downloaded only when one is missing,
so a Pi without Internet access can be updated too. If the Pi loses power during
an update, the saved release is restored at the next startup. A job's result is
in `/var/lib/bosun-pi-update/<job>.json`; the details are in
`journalctl -u bosun-pi-update.service`.

### Trust anchor

The hub's network port has no password, so the Pi only installs packages signed
with the Bosun release key. `install.sh` copies the release's public key from
`tools/rpi-hub/allowed_signers` to `/etc/bosun/allowed_signers` (owned by root,
mode 0644); the first installation over SSH is the trusted channel that sets it.
It is an OpenSSH allowed-signers file, and packages are checked with:

```bash
ssh-keygen -Y verify -f /etc/bosun/allowed_signers -I bosun-release \
    -n bosun-pi-package -s bosun-pi-setup.tar.gz.sig < bosun-pi-setup.tar.gz
```

A signed package can replace the key, which allows a later key change: the new
key is accepted only because the package carrying it was signed with the
current one. To turn off updates from Desktop, remove `/etc/bosun/allowed_signers`;
the next installation over SSH sets it again.

### Update with a checkout

To update the complete Pi installation, first finish any running firmware update. In its existing repository copy, run:

```bash
git pull --ff-only
npm --prefix editor install --no-audit --no-fund
npm --prefix editor run build:stage
sudo bash tools/rpi-hub/install.sh
```

For an already installed Pi, the Windows helpers can update only the hub or Stage. They require an existing SSH alias with key-based login and permission to run their administrative commands without an interactive prompt; they do not replace the first installation above.

```powershell
python -m pip install -r .\tools\rpi-hub\requirements.txt pytest
npm --prefix editor install --no-audit --no-fund
powershell -NoProfile -ExecutionPolicy Bypass -File .\tools\rpi-hub\deploy-hub.ps1 -HostName "YOUR_SSH_ALIAS"
powershell -NoProfile -ExecutionPolicy Bypass -File .\tools\rpi-hub\deploy-stage.ps1 -HostName "YOUR_SSH_ALIAS"
```

The commands require Python and Node.js/npm on Windows. The Stage helper builds the page before sending it.

## Troubleshooting

- **App cannot find the Pi:** check that both are on the same network, then try its hostname and port `9876` directly. Guest Wi-Fi isolation can block discovery and connections.
- **Pi connects but the pedal is missing:** check the Captain's power and USB data cable, then reconnect it.
- **Stage page is missing:** repeat the Stage build and installation steps.
- **Display stays black:** check its separate USB power and HDMI connection, then inspect `journalctl -u bosun-outputs.service -n 30 --no-pager`. To retry the HDMI handshake, run `sudo systemctl restart bosun-outputs.service`; this leaves the kiosk, hub and MIDI routing running. A working VNC picture verifies Stage rendering but cannot confirm that the physical panel is showing it.
- **Stage shows a browser error or stays empty:** it should come back by itself in about two minutes at most. `journalctl -u bosun-stage-watchdog.service -u bosun-kiosk.service -n 60 --no-pager` shows whether the page stopped running or did not start. To restart only Stage, run `sudo systemctl restart bosun-kiosk.service`.
- **"Aw, Snap!" on a Raspberry Pi 3:** check `dpkg-query -W chromium`. Chromium 156.0.8078.73 from Raspberry Pi can crash at random on the Pi 3's processor (Cortex-A53 erratum 843419), typically when the Captain connects; Raspberry Pi's 156.0.8078.108 is linked with the workaround. Installing or updating Bosun on such a Pi updates an older Chromium when the Pi is online, which takes several minutes more; offline it keeps it and says so. By hand: `sudo apt update && sudo apt install --only-upgrade chromium chromium-common chromium-l10n chromium-sandbox`, then restart the Pi.
- **Viewer will not open:** verify the SSH alias and rerun the Windows helper. The viewer's localhost URL works only while that helper's tunnel is running.
- **A service is inactive:** inspect its recent log, for example `journalctl -u bosun-hub.service -n 30 --no-pager`.
