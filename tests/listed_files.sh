#!/bin/bash
# tests/listed_files.sh: the game with only the files the installer copies (tools/release/files.manifest): tests/smoke.sh on
# such a folder, then a race by night in the rain at each location with every file the game asks for logged. work/listed.missing: the
# files it asked for that are in the player's copy but not in the list (none expected).
S=${STEAM:-$HOME/.local/share/Steam/steamapps/common/Off-Road Redneck Racing}; L=$PWD/work/listed_game
while IFS= read -r l; do
    case $l in '#'*) continue;; '~ '*|'? '*) l=${l:2};; esac
    p=${l#* }; p=${p#* }; mkdir -p "$L/$(dirname "$p")"; cp --update=none "$S/$p" "$L/$p" || exit 1
done < tools/release/files.manifest
make JOBS="${JOBS:-8}" GAME="$L" build/offroad > work/smoke_build.log 2>&1 || { tail -5 work/smoke_build.log; exit 1; }
SMOKE_BUILD=0 GAME="$L" tests/smoke.sh > work/listed_smoke.txt 2>&1 & smoke=$!
races=()
for i in 0 1 2 3 4 5; do
    FRESH= HOLD=200 bash tools/dev/race.sh work/listed$i $i 1 0 0 night_rain 300 200 --game "$L" --log file > work/listed$i.txt & races+=($!)
    [ $i = 2 ] && { wait "${races[@]}"; races=(); }
done
wait "${races[@]}"; wait $smoke; ok=$?; cat work/listed_smoke.txt; [ $ok = 0 ] || exit 1
cat work/listed?.txt
grep -h "not found\|-> none\|failed\|-> ffffffff\|-> 0 matches" work/listed?.log | grep -o '"[^"]*"' | tr -d '"' | tr '\\' '/' | sed "s#^.*listed_game/##; s#^[Cc]:/##" | sort | uniq -c | sort -rn > work/listed.asked
(cd "$S" && find . -type f | sed 's#^\./##' | tr A-Z a-z | sort) > work/listed.copy
awk '{$1=""; print tolower(substr($0,2))}' work/listed.asked | sort -u | grep -Fx -f work/listed.copy > work/listed.missing
echo "asked for but not there: $(wc -l < work/listed.asked) names; of them in the player's copy: $(wc -l < work/listed.missing)"
cat work/listed.missing
[ ! -s work/listed.missing ] && [ "$(grep -c ' exit 0 ' work/listed?.txt | grep -c ':1')" = 6 ] && echo "listed files: PASS"
