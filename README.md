# GP2040-CE Toolkit

A Windows app that puts the GP2040-CE web configurator, a backup-first firmware updater, and a screen-layout editor in one window.

This is an unofficial companion app. It is not made or endorsed by the GP2040-CE project. It's MIT licensed, the same as GP2040-CE itself — if anyone on the GP2040-CE team ever wants to use, adapt, or fold any part of it into the official project, it's yours for the taking.

The "Configurator" tab is the real GP2040-CE web configurator, embedded unmodified — it's there so you don't need to also keep a browser tab open, not the main point of this app. The actual point is the backup-first firmware updater and the screen-layout editor below. Questions or requests are welcome — [open an issue](https://github.com/Moosetache1/GP2040-CE-Toolkit/issues).

<p align="center">
  <img src="screenshots/screen-layout.png" width="420" alt="Screen Layout editor, with a preset picker, auto-fit, and a move/resize-together button">
  <img src="screenshots/backups-and-layouts.png" width="420" alt="Backups and Layouts tab, listing saved backups with Restore, Screen layout only, and Delete">
</p>

## Made with AI

The code, tests and this guide were written by Claude, Anthropic's AI model. Musa ([@Moosetache1](https://github.com/Moosetache1)) came up with the app, directed the work, and tried it on his own controller. Read the code before you rely on it, and keep a backup of your settings.

## Safety

What this app talks to, so you don't have to take it on faith:

- **Your controller**, at `http://192.168.7.1` — the same local address the official GP2040-CE web configurator itself uses once it's plugged in and in config mode. The "Configurator" tab is that exact configurator, unmodified.
- **GitHub's official GP2040-CE releases**, to check for and download firmware. Nothing is ever downloaded from anywhere else, and each file is checked against GitHub's own checksum and your controller's chip type before anything is written. It never runs `flash_nuke.uf2`.
- **Itself**, on your own PC, to show its interface. Nothing goes further than that.

No analytics, no accounts, and no other network calls of any kind. No USB drivers, libusb, or Python needed — it talks to the controller the same way a browser would.

Before every update, your current settings are backed up to `Documents\GP2040-CE Backups` first — plain files you can open or restore from even without this app.

## Download

Grab `GP2040-CE Toolkit.exe` from the [releases page](https://github.com/Moosetache1/GP2040-CE-Toolkit/releases). Download the exe and run it — that's the only file you need.

(The repo's language stats show some Python — that's just the test simulator and the icon-drawing script. The app itself is plain Go, and running it needs nothing installed.)

## Use it

1. Open `GP2040-CE Toolkit.exe`. Windows may warn about an unknown publisher because the app is not signed.
2. Unplug the controller, hold **Start**, and plug it back in.

   <img src="screenshots/connect-controller.png" width="420" alt="Connect screen, prompting to hold Start and plug the controller back in">

3. The configurator opens by itself. Choose **Firmware Updates** in its menu to back up or update.

   <img src="screenshots/configurator.png" width="420" alt="Configurator tab, showing the controller's own web configurator">

## Picking the right firmware

The app reads which board model your controller reports and matches it to the right release file by itself. If a release renames or splits a model (as v0.8.0 did for Haute42COSMOX) and the exact name is missing, it asks once which model you have, then remembers that choice for next time, so you're never asked again for the same controller.

<img src="screenshots/firmware-updates.png" width="420" alt="Firmware Updates tab, showing the controller is up to date">
<img src="screenshots/firmware-update-progress.png" width="420" alt="Firmware Updates tab, mid-update, showing the backup-your-settings progress bar">

Open "Other versions" on that same screen to back up and install any past release instead, such as rolling back after a new one breaks something. Going back a big jump can scramble some settings, so it warns you first and backs up either way.

<img src="screenshots/other-versions.png" width="420" alt="Firmware Updates tab, Other versions open, showing a dropdown of past releases">

## Backups & Layouts

- **Restore:** puts a backup back on the controller. It saves the current settings first, loads the backup through the configurator's own Backup page, then reads everything back and says what matched.
- **Screen layout only:** restores just that backup's OLED screen layout, leaving everything else (buttons, LEDs, profiles) on the controller untouched.
- **Delete:** removes a backup file you no longer want. It's a local file delete — nothing is sent to the controller.
- LED settings from v0.7 backups are not restored on v0.8, because the new firmware stores them differently.

## Screen Layout

Drag a button on the OLED preview to move it, drag its pink handle to resize it, or add a new one — nothing changes on your controller until you click Save.

- **Start from a preset:** load one of GP2040-CE's own named layouts (Stickless, Arcade, Noir 8, and the rest) for either side, as a starting point to edit from.
- **Auto-fit layout:** grows the whole loaded layout — both sides together — as large as it can without running off the screen.
- **Move/resize together:** grabs every button on both sides as one unit, so you can drag to move or drag a single handle to resize the whole picture at once.

## Build

Clone this repo (or download it as a zip and unzip it). Install [Go](https://go.dev/dl/), then from inside that folder run:

```powershell
go build -trimpath -ldflags "-H windowsgui -s -w" -o "GP2040-CE Toolkit.exe" .
```

The icon is an original design. To redraw it, run `python3 icon/make_icon.py`.

## Test

`test/simulated_controller.py` runs the app against a simulated controller on Linux. It needs Python with Playwright, and a test build of the app:

```sh
go build -race -o /tmp/upd .
python3 test/simulated_controller.py
```

`test/real_configurator.py` checks restore and layouts against real configurator pages. You supply the pages and a backup file.

## License

MIT, the same license GP2040-CE itself uses. See [LICENSE](LICENSE).
