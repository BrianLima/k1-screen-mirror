#!/bin/sh
# Run this on the printer. ROOT uninstalls from another folder for testing.

ROOT=${ROOT:-}
DIR=$ROOT/usr/data/screen-mirror
INIT=$ROOT/etc/init.d/S60screen_mirror
FLUIDD=$ROOT/usr/data/fluidd
PID_FILE=/var/run/screen_mirror.pid
SRC=$(cd "$(dirname "$0")" && pwd)

running() {
    PID=$(cat "$PID_FILE" 2>/dev/null)
    [ -n "$PID" ] && grep -q screen_mirror.py "/proc/$PID/cmdline" 2>/dev/null
}

# The service puts its script tag back, so it has to be gone before the edit.
if [ -z "$ROOT" ]; then
    if [ -x "$INIT" ]; then
        "$INIT" stop
    fi
    for _ in 1 2 3 4 5; do
        running || break
        sleep 1
    done
    if running; then
        echo "Stopped: the service is still running"
        exit 1
    fi
    rm -f "$PID_FILE"
fi

if grep -q "webcam2/panel.js" "$FLUIDD/index.html" 2>/dev/null; then
    sed -i '/webcam2\/panel\.js/d' "$FLUIDD/index.html"
    REVISION=$(md5sum "$FLUIDD/index.html" | cut -d ' ' -f 1)
    sed -i "s/{\"revision\":\"[^\"]*\",\"url\":\"index\.html\"}/{\"revision\":\"$REVISION\",\"url\":\"index.html\"}/" "$FLUIDD/sw.js"
fi
rm -f "$FLUIDD/index.html.tmp" "$FLUIDD/sw.js.tmp"

rm -f "$INIT"
rm -rf "$DIR"
if [ "$SRC" = "$ROOT/usr/data/k1-screen-mirror" ]; then
    rm -f "$SRC/screen_mirror.py" "$SRC/S60screen_mirror" "$SRC/install.sh" "$SRC/uninstall.sh"
    rmdir "$SRC" 2>/dev/null || echo "Kept $SRC: it has other files in it"
fi
echo "Uninstalled. Reload Fluidd."
