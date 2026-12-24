#!/bin/bash
# (development script; run from the repository root) The European look (look=european) on the Steam copy, with its lighting if
# LIGHTMAPS (default work/lm) + "_european" has it: a race's first seconds at each location by day, sunset and night, and the
# options page with its row. (Tracks 3 and 4 are locked at some locations for a new player.) Pictures in work/look.
S=${STEAM:-$HOME/.local/share/Steam/steamapps/common/Off-Road Redneck Racing}
export ORR_LIGHTMAPS=${LIGHTMAPS:-$PWD/work/lm}
make JOBS="${JOBS:-8}" GAME="$S" build/offroad > work/smoke_build.log 2>&1 || { tail -5 work/smoke_build.log; exit 1; }
rm -rf work/look; mkdir -p work/look/menu work/look/next
n=0
[ -n "$MENU_ONLY" ] || for t in day sunset night; do for l in 0 1 2 3 4 5; do
    c=(0 2 3 1 8 10)
    HOLD=200 bash tools/dev/race.sh work/look/$t$l $l $((l%2+1)) ${c[$l]} 0 $t 240 200 --game "$S" --option look=european &
    n=$((n+1)); [ $((n%${AT_ONCE:-3})) = 0 ] && wait
done; done
wait
tools/dev/seed_user.sh work/look/menu.user
ORR_KEYS="100:ESC,300:ESC,500:ESC,700:ESC,1000:UP,1200:ENTER,1400:DOWN,1450:DOWN,1600:ENTER,1900:UP,2000:ENTER,$(for i in $(seq 0 11); do printf '%d:DOWN,' $((2200+i*50)); done)2850:RIGHT,3100:UP" \
  ORR_WIDESCREEN=1 ORR_GPU_OFFSCREEN=1 ORR_DUMP_FRAMES=work/look/menu ORR_DUMP_EVERY=100 ORR_DUMP_FROM=1500 \
  timeout 300 build/offroad --test --user work/look/menu.user --frames 3300 --game "$S" --logfile work/look/menu.log > work/look/menu.out 2>&1
echo "saved after switching the row: $(grep -rhs '^look' work/look/menu.user | tr '\n' ' ')"
# the next start, with nothing asked for on the command line
ORR_KEYS="100:ESC,300:ESC,500:ESC,700:ESC,1000:UP,1200:ENTER" ORR_WIDESCREEN=1 ORR_GPU_OFFSCREEN=1 ORR_DUMP_FRAMES=work/look/next ORR_DUMP_EVERY=200 ORR_DUMP_FROM=900 \
  timeout 300 build/offroad --test --user work/look/menu.user --frames 1500 --game "$S" --logfile work/look/next.log > work/look/next.out 2>&1
montage work/look/next/*.ppm -resize 640x -tile 3x -geometry +2+2 work/look/next.png
[ -n "$MENU_ONLY" ] || for t in day sunset night; do montage work/look/$t[0-5]/*.ppm -resize 640x -tile 3x -geometry +2+2 work/look/$t.png; done
montage work/look/menu/*.ppm -resize 640x -tile 4x -geometry +2+2 work/look/menu.png
grep -h "look:" work/look/*.log | sort | uniq -c
rm -f work/look/*/*.ppm; rm -rf work/look/*.user
