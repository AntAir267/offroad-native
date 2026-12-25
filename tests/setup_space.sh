#!/bin/bash
# tests/setup_space.sh APPIMAGE: one setup from the Steam copy in an empty home folder: how long it takes, the most disk space it
# uses on the way, and what stays (for tools/release/NOTES.md). Then tests/smoke.sh with the game that setup built.
A=$1; S=${STEAM:-$HOME/.local/share/Steam/steamapps/common/Off-Road Redneck Racing}; H=$(mktemp -d "$PWD/work/setup-home.XXXXXX")
[ -f "$A" ] || { echo "no $A"; exit 1; }
export HOME=$H XDG_DATA_HOME=$H/.local/share XDG_CONFIG_HOME=$H/.config XDG_CACHE_HOME=$H/.cache TMPDIR=$H/tmp ORR_USER=$H/user; mkdir -p "$TMPDIR"
t=$SECONDS; "$A" --setup-from "$S" --no-launch > "$H.log" 2>&1 & p=$!
most=0
while kill -0 $p 2>/dev/null; do n=$(du -sm "$H" 2>/dev/null | cut -f1); [ "${n:-0}" -gt $most ] && most=$n; sleep 0.5; done
wait $p; r=$?
echo "setup exit $r in $((SECONDS-t)) s on $(nproc) threads; most space $most MB; after it $(du -sm "$H" | cut -f1) MB; the AppImage $(du -m "$A" | cut -f1) MB"
(cd "$H" && du -m --max-depth=3 . | sort -rn | head -14); find "$H" -name "*.desktop" -o -type l | head
tail -3 "$H.log"; [ $r = 0 ] || exit $r
SMOKE_BUILD=0 BIN=$H/user/bin/offroad GAME=$H/user/game tests/smoke.sh; r=$?
grep -h "Vulkan:" work/smoke.log | head -1; exit $r
