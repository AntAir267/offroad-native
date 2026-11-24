#!/usr/bin/env bash
# Sets up what the build needs that isn't in the repository, inside the repository, so a clone
# (or a worker's copy) depends on nothing outside it:
#   third_party/sdl3   SDL3 3.4.18 as a static library with its headers, built from the official
#                      source release (third_party/SDL3-3.4.18.tar.gz; fetched from GitHub when
#                      it isn't there, and checked against its sha256 either way)
#   .venv              Python with Capstone (the translator) and Unicorn (the function check)
# VENV_FROM=<another venv> copies Capstone and Unicorn from that venv (same Python) instead of
# installing them from PyPI, for a machine that shouldn't download. Run it from anywhere; it
# does nothing for a part that is already set up. A link where either should be (an old setup borrowing another project's copy) is replaced with a real one.
set -euo pipefail
cd "$(dirname "$0")/.."

SDL_VER=3.4.18
SDL_SHA=9c75cf16330322c217dedd2e0609f1124f1b54b8633e763467b4684d0f4334a3
SDL_URL=https://github.com/libsdl-org/SDL/releases/download/release-$SDL_VER/SDL3-$SDL_VER.tar.gz
CAPSTONE=5.0.9
UNICORN=2.1.4
JOBS=${JOBS:-8}

tp=third_party
if [[ -L $tp/sdl3 ]]; then echo "deps: replacing the link $tp/sdl3 -> $(readlink $tp/sdl3)"; rm $tp/sdl3; fi
if [[ -f $tp/sdl3/lib/libSDL3.a && -f $tp/sdl3/include/SDL3/SDL.h ]]; then
  echo "deps: SDL3 already in $tp/sdl3"
else
  tar=$tp/SDL3-$SDL_VER.tar.gz
  if [[ ! -f $tar ]]; then
    echo "deps: fetching SDL3 $SDL_VER from $SDL_URL"
    curl -fL --retry 3 -o "$tar.part" "$SDL_URL"
    mv "$tar.part" "$tar"
  fi
  echo "$SDL_SHA  $tar" | sha256sum -c --quiet || { echo "deps: $tar doesn't match its sha256" >&2; exit 1; }
  rm -rf "$tp/SDL3-$SDL_VER" "$tp/SDL3-build"
  tar -xzf "$tar" -C $tp
  cmake -S "$tp/SDL3-$SDL_VER" -B "$tp/SDL3-build" -DSDL_SHARED=OFF -DSDL_STATIC=ON \
        -DCMAKE_BUILD_TYPE=Release -DCMAKE_INSTALL_PREFIX="$PWD/$tp/sdl3" > "$tp/SDL3-cmake.log"
  cmake --build "$tp/SDL3-build" -j"$JOBS" > "$tp/SDL3-build.log"
  cmake --install "$tp/SDL3-build" > /dev/null
  echo "deps: SDL3 $SDL_VER built into $tp/sdl3"
fi

if [[ -L .venv ]]; then echo "deps: replacing the link .venv -> $(readlink .venv)"; rm .venv; fi
if .venv/bin/python -c "import capstone, unicorn" 2>/dev/null; then
  echo "deps: .venv already has Capstone and Unicorn"
else
  python3 -m venv .venv
  if [[ -n ${VENV_FROM:-} ]]; then
    src=$("$VENV_FROM/bin/python" -c 'import sysconfig; print(sysconfig.get_path("purelib"))')
    dst=$(.venv/bin/python -c 'import sysconfig; print(sysconfig.get_path("purelib"))')
    [[ $(basename "$(dirname "$src")") == $(basename "$(dirname "$dst")") ]] \
      || { echo "deps: $VENV_FROM is a different Python ($src)" >&2; exit 1; }
    cp -a "$src"/capstone "$src"/capstone-*.dist-info "$src"/unicorn "$src"/unicorn-*.dist-info "$dst"/
  else
    .venv/bin/pip install -q "capstone==$CAPSTONE" "unicorn==$UNICORN"
  fi
  .venv/bin/python -c "import capstone, unicorn"
  echo "deps: .venv set up (Capstone $CAPSTONE, Unicorn $UNICORN)"
fi
