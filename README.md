# GP2040-CE Toolkit

A Windows app that puts the GP2040-CE web configurator, a backup-first firmware updater, and a screen-layout editor in one window.

This is an unofficial companion app. It is not made or endorsed by the GP2040-CE project.

<p align="center">
  <img src="screenshots/screen-layout.png" width="420" alt="Screen Layout editor, dragging OLED buttons into place">
  <img src="screenshots/backups-and-layouts.png" width="420" alt="Backups and Layouts tab, listing saved backups with one-click restore">
</p>

## Made with AI

The code, tests and this guide were written by Claude, Anthropic's AI model. Musa ([@Moosetache1](https://github.com/Moosetache1)) came up with the app, directed the work, and tried it on his own controller. Read the code before you rely on it, and keep a backup of your settings.

## Download

Grab [`GP2040-CE Toolkit.exe`](dist/GP2040-CE%20Toolkit.exe) from the `dist` folder above, or from the [releases page](https://github.com/Moosetache1/GP2040-CE-Toolkit/releases) — that's the only file you need. No Python, no build step.

## Use it

1. Open `GP2040-CE Toolkit.exe`. Windows may warn about an unknown publisher because the app is not signed.
2. Unplug the controller, hold **Start**, and plug it back in.
3. The configurator opens by itself. Choose **Firmware Updates** in its menu to back up or update.

## Picking the right firmware

The app reads which board model your controller reports and matches it to the right release file by itself. If a release renames or splits a model (as v0.8.0 did for Haute42COSMOX) and the exact name is missing, it asks once which model you have, then remembers that choice for next time, so you're never asked again for the same controller.

## Backups & Layouts

- **Button layouts:** save the current button mapping and profiles under a name, then switch between them. The buttons you had before are kept as "Before last switch".
- **Restore:** puts a backup back on the controller. It saves the current settings first, loads the backup through the configurator's own Backup page, then reads everything back and says what matched.
- LED settings from v0.7 backups are not restored on v0.8, because the new firmware stores them differently.

## How it works

- The configurator pages come from the controller itself (`http://192.168.7.1`), so they always match its firmware.
- Before every update the app saves your settings to `Documents\GP2040-CE Backups`, and a copy of your current firmware when GitHub still has it.
- Firmware is downloaded from the official GP2040-CE releases and checked against GitHub's checksum, when one is listed, and the controller's chip type before anything is written.
- It never runs `flash_nuke.uf2`.
- No USB drivers, libusb or Python are needed.

## Build

Clone this repo (or download it as a zip and unzip it). Install [Go](https://go.dev/dl/), then from inside that folder run:

```powershell
go build -trimpath -ldflags "-H windowsgui -s -w" -o "GP2040-CE Toolkit.exe" .
```

The icon is an original design. To redraw it, run `python3 icon/make_icon.py`.

After building, copy the result over `dist/GP2040-CE Toolkit.exe` so the download link above stays current.

## Test

`test/simulated_controller.py` runs the app against a simulated controller on Linux. It needs Python with Playwright, and a test build of the app:

```sh
go build -race -o /tmp/upd .
python3 test/simulated_controller.py
```

`test/real_configurator.py` checks restore and layouts against real configurator pages. You supply the pages and a backup file.

## License

MIT, the same license GP2040-CE itself uses. See [LICENSE](LICENSE).
