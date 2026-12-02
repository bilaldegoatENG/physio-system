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

## Pairing multiple patient accounts

The board synchronizes only patient accounts explicitly paired to it; it does not copy every account from the cloud. Start with the existing `--init` setup, then add one account for each patient authorized to use this board:

```sh
python3 /home/arduino/sync_agent.py --add-patient
sudo systemctl restart physio-sync.service
python3 /home/arduino/sync_agent.py --status
```

Enter the patient's website email and password when prompted. On the next sync, the agent creates that patient as a local board account if needed, links the account to the local therapist, and copies approved prescriptions. The patient then signs in to the kiosk with that email and password. The agent saves paired credentials in `/home/arduino/sync-config.json` with mode 600. If a patient changes their website password later, the local board account must also be updated; password changes are not synchronized automatically.

Email matching ignores capitalization. If a patient's website password changes, the paired cloud password and local kiosk password must be updated together; this release does not synchronize password changes automatically.

See `REMOTE_UPDATE_GUIDE.md` for transferring updated files from a laptop over SSH/SCP.
