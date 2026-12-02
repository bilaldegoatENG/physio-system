# Remote update guide for the UNO Q

This guide updates the UNO Q from a Windows laptop over the local network. The board and laptop must be on the same Wi-Fi network for its `192.168.x.x` address to work. Do not expose SSH port 22 directly to the public internet.

## 1. Find the board's current address

On the UNO Q, open a terminal and run:

```sh
hostname -I
```

Use the router address such as `192.168.0.106`. Ignore `172.17.x.x` and `172.18.x.x`; those are internal bridge addresses. The board address can change, so check it before each transfer.

## 2. Get the updated file on the laptop

Open Windows Command Prompt in the local `physio-system` repository and pull Bilal's latest `main` branch:

```bat
git pull https://github.com/bilaldegoatENG/physio-system.git main
```

## 3. Copy the sync agent

From the repository root on the laptop, replace `192.168.0.106` with the board's current address:

```bat
scp edge-device\uno-q\sync_agent.py arduino@192.168.0.106:/home/arduino/sync_agent.py
```

Enter the board's Linux password when asked. The first connection may ask to trust the board's SSH host key; accept only when the address is the UNO Q on the expected Wi-Fi.

## 4. Restart and check sync

From the laptop, connect to the board:

```bat
ssh arduino@192.168.0.106
```

Then, in the board terminal:

```sh
sudo systemctl restart physio-sync.service
systemctl is-active physio-sync.service
python3 /home/arduino/sync_agent.py --status
```

The service should report `active`. To pair another therapist-created patient account, run `python3 /home/arduino/sync_agent.py --add-patient`, enter that patient's website email and password, then restart the sync service so it loads the new pairing. The next sync creates the corresponding local kiosk account and copies approved prescriptions. Password changes must be updated on both cloud and local accounts; they are not synchronized automatically.

## If the board is on another network

The private `192.168.x.x` address will not be reachable from a different location. Put both devices on the same trusted Wi-Fi, or use a private VPN such as Tailscale. Do not solve this by opening SSH to the internet.
