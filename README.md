# GP2040-CE Toolkit

A Windows app that puts the GP2040-CE web configurator, a backup-first firmware updater, and an OLED screen-layout editor in one window.

This is an unofficial companion app. It is not made or endorsed by the GP2040-CE project. It's MIT licensed, the same as GP2040-CE itself — if anyone on the GP2040-CE team ever wants to use, adapt, or fold any part of it into the official project, it's yours for the taking.

The **Configurator** tab shows your controller's own GP2040-CE web configurator, so you don't need to keep a browser tab open too. Nothing on the controller is changed to do this. While it is on screen, the app adds three shortcuts to its menu (Backups, Screen Layout and Firmware Updates), and its **Get Latest Version** button opens Firmware Updates instead of downloading a file, so your settings are backed up first.

The main point of this app is the backup-first firmware updater and the screen-layout editor. Questions or requests are welcome — [open an issue](https://github.com/Moosetache1/GP2040-CE-Toolkit/issues).

<p align="center">
  <img src="screenshots/screen-layout.png" width="420" alt="Screen Layout editor in Try it out, with one of every shape and the joystick pushed right">
  <img src="screenshots/backups.png" width="420" alt="Backups tab, listing saved backups for the connected controller">
</p>

## Made with AI

The code, tests and this guide were written by Claude, Anthropic's AI model. Musa ([@Moosetache1](https://github.com/Moosetache1)) came up with the app, directed the work, and tried it on his own controllers. Read the code before you rely on it, and keep a backup of your settings.

## Safety

What this app talks to, so you don't have to take it on faith:

- **Your controller**, at `http://192.168.7.1` — the same local address the official GP2040-CE web configurator itself uses once it's plugged in and in config mode. The Configurator tab shows that same configurator, with the shortcuts described above.
- **GitHub's official GP2040-CE releases**, to check for and download firmware. Each file is checked against GitHub's own checksum, your controller's chip type, and the board name built into the firmware before anything is written. The rescue file described below comes from the same releases, and is only downloaded if you click its button.
- **Raspberry Pi's GitHub**, only if you tick Clean install, to download their official flash eraser. It is checked against a checksum built into the app before it is used.
- **Itself**, on your own PC, to show its interface. Nothing goes further than that.

No analytics, no accounts, and no other network calls of any kind. No USB drivers, libusb, or Python needed — it talks to the controller the same way a browser would.

The app keeps a plain-text log of what it did (`Documents\GP2040-CE Backups\updater-log.txt`) so a problem can be tracked down. It stays on your PC and is never sent anywhere. Your Windows user name is left out, and old entries are trimmed. To find it, open **Activity log** in the app and click **Show the log file**. If you report a problem, attaching it helps a lot.

Before every update, your current settings are backed up to `Documents\GP2040-CE Backups` first — plain files you can open or restore from even without this app.

## Download

Grab `GP2040-CE Toolkit.exe` from the [releases page](https://github.com/Moosetache1/GP2040-CE-Toolkit/releases). Download the exe and run it — that's the only file you need.

(The repo's language stats show some Python — that's just the test simulator and the icon-drawing script. The app itself is plain Go, and running it needs nothing installed.)

## Use it

1. Open `GP2040-CE Toolkit.exe`. Windows may warn about an unknown publisher because the app is not signed.
2. Unplug the controller, hold **Start**, and plug it back in.

   <img src="screenshots/connect-controller.png" width="420" alt="Connect screen, prompting to hold Start and plug the controller back in">

3. The configurator opens by itself. Choose **Firmware Updates** in its menu to back up or update.

   <img src="screenshots/configurator.png" width="420" alt="Configurator tab, showing the controller's own web configurator with the app's shortcuts in its menu">

## Picking the right firmware

The app reads which board model your controller reports and matches it to the right release file by itself. If a release renames or splits a model (as v0.8.0 did for Haute42COSMOX) and the exact name is missing, it asks once which model you have, then remembers that choice for next time, so you're never asked again for the same controller.

<img src="screenshots/firmware-updates.png" width="420" alt="Firmware Updates tab, showing the controller is up to date">

Open "Other versions" on that same screen to back up and install any past release instead, such as rolling back after a new one breaks something. Going back a big jump can scramble some settings, so it warns you first and backs up either way.

<img src="screenshots/other-versions.png" width="420" alt="Firmware Updates tab, Other versions open, showing a dropdown of past releases">

## Backups

Every update backs up your settings first. To make a backup yourself, click **Back up now** here. The list shows backups for the controller you have plugged in, with a link to show the rest.

- **Restore:** puts a backup back on the controller. It saves the current settings first, loads the backup through the configurator's own Backup page, then reads everything back and says what matched.
- **Screen layout only:** restores just that backup's OLED screen layout, leaving everything else (buttons, LEDs, profiles) on the controller untouched. You see a picture of that layout, drawn as the OLED would show it, before you confirm. Backups made before this version that use a built-in layout only saved its name, so they have no picture, but they still restore.
- **Delete:** removes a backup file you no longer want. It's a local file delete — nothing is sent to the controller.
- LED settings from v0.7 backups are not restored on v0.8, because the new firmware stores them differently.

## If the wrong firmware is on your controller

The controller reports the name of whatever firmware is on it, so with another model's firmware it reports the wrong name. On **Firmware Updates**, click **Choose the right one** and pick the exact name printed on your controller or its box. The app backs up first, suggests a clean install, and checks the name again afterwards.

Before installing anything, the app also looks for the board name inside the firmware file and refuses a file made for a different board. Very old firmware, such as v0.7.0, has no name inside, so the app tells you it couldn't check.

## If you can't get into settings mode

If holding **Start** no longer works, for example because Start was changed to another button, open **Having trouble connecting?** on the connect screen and follow the steps there. It runs GP2040-CE's own `force_webconfig.uf2`, which opens settings mode once. The app only accepts it if every part of it loads into the controller's memory, so it can't write over your firmware or settings.

If the controller stops answering while it is still plugged in, the app says so. This is a [known GP2040-CE bug](https://github.com/OpenStickCommunity/GP2040-CE/issues/1809) on RP2040 boards. Unplug it and plug it back in holding Start.

## Clean install

Tick **Clean install** on the "ready to update" screen to erase the controller before the new firmware goes on. It's for when settings act strangely after a big update. It is off unless you tick it, and it only runs after your settings are backed up. The same screen shows where the eraser comes from, with a link and its checksum, before you click anything.

It uses Raspberry Pi's own flash eraser, the file their documentation's `flash_nuke` link leads to: [`nuke_universal.uf2` v2.3.1-0](https://github.com/raspberrypi/pico-sdk-prebuilts/releases/tag/v2.3.1-0). The app downloads it from Raspberry Pi's GitHub and checks it against a checksum built into the app. The eraser and the new firmware are both downloaded and checked before anything on the controller changes, and a copy of the firmware is saved next to your backup in case something interrupts it. Afterwards you choose whether to restore your backup or keep the defaults.

<img src="screenshots/clean-install.png" width="420" alt="Ready to update screen, with the Clean install checkbox and where the flash eraser comes from">

## Screen Layout

The editor shows your layout the way the controller's OLED will: the same 128x64 grid, every pixel on or off. The drawing code is ported from GP2040-CE's own, and `test/oled_match.py` checks that both light the same pixels. Nothing changes on your controller until you click **Save to controller**. Editing needs firmware v0.8.0 or newer.

**Edit**

- **Move and resize:** drag a button or joystick to move it, or drag its pink handle to resize it. Untick **Real screen pixels** for a smooth view while you work.
- **Add a shape:** circle, square, pill, polygon, arc, line, joystick, or a set of four WASD keys. Squares, pills, polygons and arcs can be turned. Any shape except a joystick can be a button that lights up or just part of the picture. Lines are always part of the picture.
- **Match each circle to the right button:** click a circle and pick the input it stands for, either a gamepad button (B1, L1, Up and so on) or a specific GPIO pin. Press that button on your controller and the matching circle lights up on the OLED. If your screen lights the wrong circle, or none at all, this is where you fix it. It only changes what the screen shows, not what the button does in games.
- **Joysticks:** choose whether a joystick follows Up, Down, Left and Right or an analog stick.
- **Input history:** turns the controller's own input history line on or off when you save. While it is on, the controller draws the layout smaller to make room for it, and the preview shows that.
- **Start from a preset:** load one of GP2040-CE's own named layouts (Stickless, Arcade, Noir 8, and the rest) for either side, then edit from there. **All shapes demo** shows one of everything the controller can draw, and you can bring your own layout back with one click.
- **Auto-fit layout:** makes the whole layout, both sides together, as large as it can be without running off the screen.
- **Move/resize together:** grabs everything on both sides as one unit. It stays off until you click it.

**Try it out**

Click **Try it out**, then hold the mouse on a button to light it up, drag a joystick to move it, or use the keyboard keys shown on screen. To see your real presses, unplug the controller and plug it back in normally. The layout stays open, and buttons light up as you press them. This needs an input mode with the standard button order, such as XInput. Trying things out never changes your layout.

To see the layout on the real screen while the controller is in web config mode, press and release B1 (Cross on PlayStation, A on Xbox). Press it again to go back.

**Share a layout**

- **Save as a file** saves what's in the editor as a small JSON file.
- **Open a file**, or drop one anywhere on the tab, to load someone else's. You see it first and choose whether to use it.

Buttons are saved by name where possible, so a layout works on a controller that is wired differently. If one is tied to a pin with no known button, the app tells you. Your input mode and other settings are not in the file. The `left` and `right` lists inside use the format of the configurator's own custom layout boxes.

**What can look different:** the line of text across the top is rebuilt from your settings. It leaves out turbo, macros and custom profile names, so that row may not match your screen exactly.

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

`test/oled_match.py` compiles GP2040-CE's own drawing code and compares it with the app's preview. It needs g++, Node, and a copy of the GP2040-CE source:

```sh
python3 test/oled_match.py path/to/GP2040-CE
```

`test/real_configurator.py` checks restore and layouts against real configurator pages. You supply the pages and a backup file.

## License

MIT, the same license GP2040-CE itself uses. See [LICENSE](LICENSE). The OLED drawing code and its font in `oled.js` come from GP2040-CE, Copyright (c) 2024 OpenStickCommunity (gp2040-ce.info) and Copyright (c) 2021 Jason Skuby (mytechtoybox.com).
