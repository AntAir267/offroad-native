#!/bin/bash
# (development script; run from the repository root) The project's checks, side by side: full fncheck against
# tests/fncheck_baseline.txt, and the lockstep run of a Time Trial's menus, loading and driving, on each game
# folder in GAMES (one a line; default GAME, the installed copy). Writes work/translator_check.txt.
G=${GAME:-$HOME/.local/share/offroad-native/game}; OUT=work/translator_check.txt; mkdir -p work; : > $OUT
make JOBS=${JOBS:-16} GAME="$G" build/offroad build/offroad_ref build/fncheck > work/tc_build.log 2>&1 || { tail -20 work/tc_build.log | tee -a $OUT; exit 1; }
build/fncheck --game "$G" > work/tc_fncheck.log 2>&1 &
K="100:ESC,300:ESC,500:ESC,700:ESC,1000:UP,1040:UP,1080:UP,1200:ENTER,1500:ENTER,1800:ENTER,2100:ENTER,2400:ENTER,2700:ENTER,3100:UP*400"
rm -rf work/tc_seed; tools/dev/seed_user.sh work/tc_seed
n=0
while IFS= read -r g; do
    n=$((n+1))
    timeout 3000 .venv/bin/python tools/lockstep.py --game "$g" --frames ${FRAMES:-3600} --no-bisect --keys "$K" --seed work/tc_seed --work work/lockstep$n > work/tc_lockstep$n.txt 2>&1 < /dev/null &
done <<< "${GAMES:-$G}"
wait
grep "^runs:" work/tc_fncheck.log >> $OUT
grep "^FAIL" work/tc_fncheck.log | cut -c1-14 | sort > work/tc_fails.txt
grep "^FAIL" tests/fncheck_baseline.txt | cut -c1-14 | sort > work/tc_base.txt
echo "fncheck FAIL functions not in the baseline: $(comm -23 work/tc_fails.txt work/tc_base.txt | tr '\n' ' ')" >> $OUT
i=0
while IFS= read -r g; do i=$((i+1)); { echo "lockstep on $g"; tail -15 work/tc_lockstep$i.txt; } >> $OUT; done <<< "${GAMES:-$G}"
cat $OUT
grep -q "^runs:" $OUT && ! grep -q "not in the baseline: [0-9a-fF]" $OUT && [ "$(grep -c '^IDENTICAL' $OUT)" = $n ]
