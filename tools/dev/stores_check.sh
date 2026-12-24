#!/bin/bash
# (development script; run from the repository root) tests/smoke.sh on the ZOOM and Steam copies side by side,
# each with a fresh player folder: both must give the same race. The frames of each run are in work/smoke_*.
zoom=${ZOOM:-$HOME/.local/share/offroad-native/game}
steam=${STEAM:-$HOME/.local/share/Steam/steamapps/common/Off-Road Redneck Racing}
mkdir -p work
make JOBS="${JOBS:-8}" GAME="$steam" build/offroad > work/smoke_build.log 2>&1 || { tail -5 work/smoke_build.log; exit 1; }
SMOKE_BUILD=0 GAME="$zoom" SMOKE_OUT=work/smoke_zoom tests/smoke.sh > work/smoke_zoom.result 2>&1 & a=$!
SMOKE_BUILD=0 GAME="$steam" SMOKE_OUT=work/smoke_steam tests/smoke.sh > work/smoke_steam.result 2>&1 & b=$!
wait $a; ra=$?; wait $b; rb=$?
sed 's/^/zoom: /' work/smoke_zoom.result; sed 's/^/steam: /' work/smoke_steam.result
grep -h "Vulkan:" work/smoke_steam.log | head -1
for f in work/smoke_zoom/*; do cmp -s "$f" "work/smoke_steam/$(basename "$f")" && echo "same picture: $(basename "$f")" || echo "other picture: $(basename "$f")"; done
[ $ra = 0 ] && [ $rb = 0 ]
