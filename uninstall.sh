#!/bin/sh
# Run this on the printer. ROOT uninstalls from another folder for testing.

ROOT=${ROOT:-}
DIR=$ROOT/usr/data/screen-mirror
INIT=$ROOT/etc/init.d/S60screen_mirror
FLUIDD=$ROOT/usr/data/fluidd

if [ -z "$ROOT" ] && [ -x "$INIT" ]; then
    "$INIT" stop
    sleep 1
fi

if grep -q "webcam2/panel.js" "$FLUIDD/index.html"; then
    sed -i '/webcam2\/panel\.js/d' "$FLUIDD/index.html"
    REVISION=$(md5sum "$FLUIDD/index.html" | cut -d ' ' -f 1)
    sed -i "s/{\"revision\":\"[^\"]*\",\"url\":\"index\.html\"}/{\"revision\":\"$REVISION\",\"url\":\"index.html\"}/" "$FLUIDD/sw.js"
fi

rm -f "$INIT"
rm -rf "$DIR"
echo "Uninstalled. Reload Fluidd."
