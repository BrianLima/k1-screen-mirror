# K1 screen mirror

See and control a Creality K1's touchscreen from Fluidd.

![The Printer screen section on the Fluidd dashboard of a K1C, next to the camera and temperature sections](docs/fluidd-printer-screen.png)

- Adds a **Printer screen** section to the Fluidd dashboard
- Starts in view only mode; a button enables control after a confirmation
- Stays live while the printer's own screen is asleep
- Also works as a full page at `http://<printer-ip>:4408/webcam2/`
- Tapping the screen, here or on the printer, turns the chamber light back on if
  [k1-lights-off](https://github.com/BrianLima/k1-lights-off) is installed

## Security

**There is no password.** Anyone who can open Fluidd can also control the
screen, including Print, Stop and heater buttons. View only mode prevents
accidental clicks; it isn't a lock. Don't forward port 4408 to the internet. Use
a VPN for remote access.

## Requirements

- A rooted K1 or K1C with the stock Creality screen app
- Moonraker, nginx and Fluidd from the
  [Creality Helper Script](https://github.com/Guilouz/Creality-Helper-Script)
- Nothing else using port 8081 or Fluidd's `/webcam2/` address, such as a
  second camera

Tested on a K1 and a K1C with firmware 1.3.5.22 and Fluidd 1.38.2. The installer
checks for the hardware it needs and stops if something is missing.

## Other printers

**This has not been tested on the K1 Max, K1 SE or K2 SE.** It will probably
work, based on published hardware information:

| Printer | What to expect |
|---|---|
| K1 Max | Same processor family, 480x800 screen and screen orientation as the K1 and K1C |
| K1 SE | Documented with the same processor family and 480x800 screen |
| K2 SE | Reported to run the K1 firmware, unlike the other K2 models, but its screen details are unknown. The least certain of the three |

The installer doesn't check the screen's size or orientation. On these printers,
stay in view only mode until you've checked that the picture is upright and
complete. Then try a harmless button first: if the orientation is different,
taps will land in the wrong place.

The K2, K2 Pro and K2 Plus are not supported: they use a different processor,
operating system and folders. The installer stops on them unless you set
`FORCE=1`, and even then its other hardware checks still apply.

## Install

Run these from your computer, in this folder:

```sh
ssh root@<printer-ip> "mkdir -p /usr/data/k1-screen-mirror"
scp -O screen_mirror.py S60screen_mirror install.sh uninstall.sh root@<printer-ip>:/usr/data/k1-screen-mirror/
ssh root@<printer-ip> "sh /usr/data/k1-screen-mirror/install.sh"
```

Then reload Fluidd with Ctrl+F5. If the section doesn't appear, clear the site
data for the printer's address, because Fluidd caches its own page.

A Creality firmware update probably removes the startup script. Run `install.sh`
again if that happens.

## Settings

Open **Settings** in the bar above the picture. Both options are off by default
and are saved per browser and per printer.

| Option | Effect |
|---|---|
| Enable control without asking | Skips the confirmation box |
| Start with control enabled | Opens with control already on |

## How it works

`screen_mirror.py` is a single low-priority Python service that listens only on
`127.0.0.1:8081`. The Helper Script's nginx already forwards `/webcam2/` to it.

- **Picture:** reads `/dev/fb0`, rotates it and sends it as JPEG. It only encodes
  a frame when the screen has changed, and reads nothing when nobody is watching,
  apart from a short check after the screen has been kept dark.
- **Touch:** writes touch events to `/dev/input/event0`. If the browser
  disconnects during a press, the touch is released after about 2 seconds.
- **Sleep:** the stock app sleeps by showing a black page, so there is nothing to
  mirror. While someone is watching, the service turns the backlight off, wakes
  the app and blocks the physical panel. The first tap on the dark panel only
  lights it up. When nobody is watching, the app goes back to its normal sleep.
- **Fluidd:** Fluidd has no plugin system, so the service adds one script tag to
  `index.html` and updates its revision in `sw.js`. It does this again after a
  Fluidd update.

## Limitations

- The section can't be moved like Fluidd's own sections
- Only tested with one touch at a time

## Uninstall

```sh
ssh root@<printer-ip> "sh /usr/data/k1-screen-mirror/uninstall.sh"
```

This stops the service and removes it, its startup script, its script tag in
Fluidd, and the `/usr/data/k1-screen-mirror` folder. Nothing else on the printer
was changed.

Then reload Fluidd with Ctrl+F5. If you changed the settings, your browser keeps
them until you clear the site data for the printer's address.

If you deleted the folder, copy it to the printer again first.

## License

GPL-3.0, see [LICENSE](LICENSE).
