#!/bin/sh
set -eu

bin_dir="$HOME/.local/bin"
autostart_dir="$HOME/.config/autostart"
mkdir -p "$bin_dir" "$autostart_dir"

cat > "$bin_dir/start-kinopsis-kiosk.sh" <<'KIOSK_SCRIPT'
#!/bin/sh
set -eu

url="http://localhost:4173/kiosk-splash.html"
tries=0
while [ "$tries" -lt 120 ]; do
  if python3 -c 'import urllib.request; urllib.request.urlopen("http://localhost:4173/kiosk-splash.html", timeout=2)' >/dev/null 2>&1; then
    break
  fi
  tries=$((tries + 1))
  sleep 1
done

if [ "$tries" -ge 120 ]; then
  exit 1
fi

browser=""
for candidate in chromium chromium-browser; do
  if command -v "$candidate" >/dev/null 2>&1; then
    browser=$(command -v "$candidate")
    break
  fi
done

if [ -z "$browser" ]; then
  exit 1
fi

exec "$browser" --kiosk --no-first-run --noerrdialogs --disable-session-crashed-bubble "$url"
KIOSK_SCRIPT
chmod 755 "$bin_dir/start-kinopsis-kiosk.sh"

cat > "$autostart_dir/kinopsis-kiosk.desktop" <<AUTOSTART
[Desktop Entry]
Type=Application
Name=Kinopsis Kiosk
Comment=Open the Kinopsis kiosk when the desktop starts
Exec=$bin_dir/start-kinopsis-kiosk.sh
Terminal=false
X-GNOME-Autostart-enabled=true
AUTOSTART

chmod 644 "$autostart_dir/kinopsis-kiosk.desktop"
printf '%s\n' "Kinopsis kiosk is set to open after the UNO Q desktop starts." "Restart the UNO Q to see the startup logo and kiosk."
