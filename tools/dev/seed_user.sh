#!/bin/bash
# seed_user.sh DIR: a player folder for scripted runs, with the players named and the first tracks unlocked, in
# the game's configs\fecontext.cfg (float 3.0, two names of 20 bytes, the division reached: 0x460410). Without
# it a copy that never ran (Steam's) first asks for a name, and the scripted keys land on the wrong screens.
mkdir -p "$1/configs"
{ printf '\0\0\100\100'; printf 'Player 1'; head -c 12 /dev/zero; printf 'Player 2'; head -c 12 /dev/zero; printf '\3\0\0\0'; } > "$1/configs/fecontext.cfg"
