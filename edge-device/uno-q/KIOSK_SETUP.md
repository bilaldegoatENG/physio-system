# UNO Q kiosk startup

The startup installer configures the UNO Q's XFCE desktop to open Chromium in kiosk mode after the desktop session starts. It waits for the local web service at `http://localhost:4173`, opens the supplied Kinopsis startup image for five seconds, then the splash page forwards to the website. The kiosk URL enables a touch keyboard in the frontend; it appears when a text field receives focus and stays available on the kiosk pages after login.

## Before installing on the board

Deploy the updated frontend so these files are served by the board's existing web service:

- `/kiosk-splash.html`
- `/brand/kinopsis-startup.png`
- `/brand/kinopsis-logo-light.png`
- `/brand/kinopsis-logo-dark.png`
- `/brand/kinopsis-icon.png`
- `/favicon.svg`

The website continues to use the existing local URL, `http://localhost:4173`.

## Install on the UNO Q

From the repository root on the UNO Q, run:

```sh
bash edge-device/uno-q/install-kiosk.sh
```

The installer adds a launcher under `~/.config/autostart/` and a wait-and-open script under `~/.local/bin/`. Restart the board and sign in to its desktop to check the startup sequence. Chromium uses its existing profile so saved camera permission remains available.

To disable automatic kiosk startup, remove `~/.config/autostart/kinopsis-kiosk.desktop` and restart the desktop session.
