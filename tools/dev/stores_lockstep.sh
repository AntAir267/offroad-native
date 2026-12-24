#!/bin/bash
# (development script; run from the repository root) translator_check.sh with lockstep on both stores' copies.
export GAMES="$HOME/.local/share/offroad-native/game
${STEAM:-$HOME/.local/share/Steam/steamapps/common/Off-Road Redneck Racing}"
exec tools/dev/translator_check.sh
