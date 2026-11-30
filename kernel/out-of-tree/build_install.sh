#!/bin/bash
# Build + install the Amp100 capture driver and overlay on the Pi.  Run as the normal user; uses sudo.
#   ./build_install.sh build     fetch the stock driver source for this kernel series, patch, compile (no install)
#   ./build_install.sh install   copy module + overlay, switch config.txt (backup kept)    -> then reboot
#   ./build_install.sh rollback  restore the config.txt backup (stock hifiberry-amp100)    -> then reboot
set -euo pipefail
cd "$(dirname "$0")"
KVER=$(uname -r)                                   # e.g. 6.18.50+rpt-rpi-v8
SERIES=$(echo "$KVER" | sed -E 's/^([0-9]+\.[0-9]+).*/\1/')
SRC_URL="https://raw.githubusercontent.com/raspberrypi/linux/rpi-${SERIES}.y/sound/soc/bcm/hifiberry_dacplus.c"
CFG=/boot/firmware/config.txt
STOCK_LINE_RE='^dtoverlay=hifiberry-amp100(,.*)?$'

case "${1:-}" in
build)
    [ -d "/lib/modules/$KVER/build" ] || { echo "kernel headers for $KVER missing (apt install linux-headers-rpi-v8)"; exit 1; }
    curl -fsSL "$SRC_URL" -o hifiberry_dacplus.c
    curl -fsSL "${SRC_URL%/bcm/hifiberry_dacplus.c}/codecs/pcm512x.h" -o pcm512x.h
    sha256sum hifiberry_dacplus.c pcm512x.h
    python3 patch_dacplus.py hifiberry_dacplus.c hifiberry_amp100cap.c
    diff -u hifiberry_dacplus.c hifiberry_amp100cap.c > amp100cap.diff || true
    make
    /usr/sbin/modinfo ./snd-soc-hifiberry-amp100cap.ko | grep -E 'alias|vermagic|description'
    ;;
install)
    [ -f snd-soc-hifiberry-amp100cap.ko ] && [ -f hifiberry-amp100-capture.dtbo ] || { echo "run build first"; exit 1; }
    sudo install -D -m 644 snd-soc-hifiberry-amp100cap.ko "/lib/modules/$KVER/extra/snd-soc-hifiberry-amp100cap.ko"
    sudo depmod -a "$KVER"
    sudo install -m 755 hifiberry-amp100-capture.dtbo /boot/firmware/overlays/
    grep -Eq "$STOCK_LINE_RE" "$CFG" || { echo "no dtoverlay=hifiberry-amp100 line in $CFG - not touching it"; exit 1; }
    sudo cp -n "$CFG" "$CFG.before-amp100cap"
    # 'automute' in the current line is not a parameter of the overlay (it is 'auto_mute') and has no effect
    # today; the new line keeps that behaviour by passing no parameter.
    sudo sed -i -E "s/$STOCK_LINE_RE/dtoverlay=hifiberry-amp100-capture/" "$CFG"
    grep -n 'hifiberry' "$CFG"
    echo "installed - reboot, then: arecord -l"
    ;;
rollback)
    [ -f "$CFG.before-amp100cap" ] || { echo "no backup $CFG.before-amp100cap"; exit 1; }
    sudo cp "$CFG.before-amp100cap" "$CFG"
    grep -n 'hifiberry' "$CFG"
    echo "config restored - reboot (module/overlay files stay but are unused)"
    ;;
*)
    sed -n '2,6p' "$0"; exit 1 ;;
esac
