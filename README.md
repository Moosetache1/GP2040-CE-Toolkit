# GP2040-CE Desktop

A Windows app that puts the GP2040-CE web configurator and a backup-first firmware updater in one window.

This is an unofficial companion app. It is not made or endorsed by the GP2040-CE project.

## Made with AI

The code, tests and this guide were written by Claude, Anthropic's AI model. Musa ([@Moosetache1](https://github.com/Moosetache1)) came up with the app, directed the work, and tried it on his own controller. Read the code before you rely on it, and keep a backup of your settings.

## Use it

1. Open `GP2040-CE Desktop.exe`. Windows may warn about an unknown publisher because the app is not signed.
2. Unplug the controller, hold **Start**, and plug it back in.
3. The configurator opens by itself. Choose **Firmware Updates** in its menu to back up or update.

## How it works

- The configurator pages come from the controller itself (`http://192.168.7.1`), so they always match its firmware.
- Before every update the app saves your settings to `Documents\GP2040-CE Backups`, and a copy of your current firmware when GitHub still has it.
- Firmware is downloaded from the official GP2040-CE releases and checked against GitHub's checksum, when one is listed, and the controller's chip type before anything is written.
- It never runs `flash_nuke.uf2`.
- No USB drivers, libusb or Python are needed.

## Build

Install [Go](https://go.dev/dl/), then run:

```powershell
go build -trimpath -ldflags "-H windowsgui -s -w" -o "GP2040-CE Desktop.exe" .
```

The icon is an original design. To redraw it, run `python3 icon/make_icon.py`.

## Test

`test/simulated_controller.py` runs the app against a simulated controller on Linux. It needs Python with Playwright, and a test build of the app:

```sh
go build -race -o /tmp/upd .
python3 test/simulated_controller.py
```
