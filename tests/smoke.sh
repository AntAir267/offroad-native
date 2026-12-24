#!/bin/bash
# tests/smoke.sh: build, then the scripted race (Campy 2, Highrider: throttle, then full lock) off-screen.
# Exit 0 only when the run ends by itself in time (a frozen game is stopped: FAIL) and the car drove exactly
# the path it always has (tests/smoke.sha256: every frame's position; SMOKE_RECORD=1 writes it instead).
# GAME=<the game's folder>; JOBS=<compilers at once>; SMOKE_BUILD=0 runs the program that is there; SMOKE_OUT=<folder for the run>.
cd "$(dirname "$0")/.." || exit 1
G=${GAME:-$HOME/.local/share/offroad-native/game}; out=${SMOKE_OUT:-work/smoke}
fail() { echo "smoke: FAIL: $*"; exit 1; }
[ -e "$G/OffRoadBump.exe" ] || fail "no game at $G"
mkdir -p "$(dirname "$out")"
if [ "${SMOKE_BUILD:-1}" = 1 ]; then
    make JOBS="${JOBS:-8}" GAME="$G" build/offroad > work/smoke_build.log 2>&1 ||
        { tail -5 work/smoke_build.log; fail "the build (work/smoke_build.log)"; }
fi
ORR_CAR_LOG=1 HOLD=1 STEER="300:UP*1300,900:LEFT*700" bash tools/dev/race.sh "$out" 4 2 0 0 day 1600 300 --game "$G" > "$out.txt"
cat "$out.txt"
grep -q " exit 0 " "$out.txt" || fail "the run crashed or froze ($out.log, $out.out)"
grep -q " VUID 0" "$out.txt" || fail "Vulkan validation messages ($out.out)"
sed -n 's/.*\(car: frame [0-9]* pos .*\)/\1/p' "$out.log" > "$out.trace"
n=$(wc -l < "$out.trace"); [ "$n" -gt 1000 ] || fail "the car was logged on only $n frames"
sum=$(sha256sum < "$out.trace" | cut -d' ' -f1)
if [ -n "$SMOKE_RECORD" ]; then echo "$sum" > tests/smoke.sha256; echo "smoke: recorded ($n frames)"; exit 0; fi
[ "$sum" = "$(cat tests/smoke.sha256)" ] || fail "the car took another path ($out.trace)"
echo "smoke: PASS ($n frames of the car's path)"
