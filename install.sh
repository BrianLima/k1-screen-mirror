#!/bin/sh
# Run this on the printer. ROOT installs into another folder for testing.
# FORCE=1 skips the printer model check.

ROOT=${ROOT:-}
PYTHON=/usr/share/klippy-env/bin/python
DIR=$ROOT/usr/data/screen-mirror
INIT=$ROOT/etc/init.d/S60screen_mirror
NGINX_CONF=/usr/data/nginx/nginx/nginx.conf
SRC=$(cd "$(dirname "$0")" && pwd)

fail() {
    echo "Not installed: $1"
    exit 1
}

# The K1 family and K2 SE are MIPS; the K2, K2 Pro and K2 Plus are ARM.
case "$(uname -m)" in
    mips*) ;;
    *) [ "${FORCE:-}" = 1 ] || fail "this isn't a K1-family printer. The K2, K2 Pro and K2 Plus are not supported. Set FORCE=1 to try anyway" ;;
esac

"$PYTHON" -c "import PIL" 2>/dev/null || fail "Klipper's Python with Pillow is missing"
[ -c /dev/fb0 ] || fail "no framebuffer at /dev/fb0"
grep -q "goodix-ts" /proc/bus/input/devices || fail "unknown touch panel"
[ -f /sys/class/backlight/backlight_pwm0/bl_power ] || fail "unknown backlight"
[ -f /usr/data/fluidd/index.html ] || fail "Fluidd is missing"
grep -q "location /webcam2/" "$NGINX_CONF" || fail "nginx has no /webcam2/ proxy"
grep -q "127.0.0.1:8081" "$NGINX_CONF" || fail "nginx doesn't proxy port 8081"

if [ -z "$ROOT" ] && [ -x "$INIT" ]; then
    "$INIT" stop
    sleep 1
fi

mkdir -p "$DIR" "$(dirname "$INIT")" || fail "can't create folders"
cp "$SRC/screen_mirror.py" "$DIR/screen_mirror.py" || fail "copy failed"
cp "$SRC/S60screen_mirror" "$INIT" || fail "copy failed"
chmod 755 "$INIT"

if [ -z "$ROOT" ]; then
    "$INIT" start
    sleep 4
    kill -0 "$(cat /var/run/screen_mirror.pid)" 2>/dev/null || fail "the service didn't start"
fi
echo "Installed. Reload Fluidd in about 15 seconds."
