#!/bin/bash
# tools/release/build.sh TARGET STAGE: Off-Road's hook for the AntTools packager (AntTools release/hooks/antistatic.sh)
set -euo pipefail
TK=third_party/antistatic
PROGRAM=offroad
RT_OBJS=("build/obj/as_*.o" "build/obj/rt_*.o")
HEADERS=($TK/runtime/cpu/*.h $TK/runtime/win32/runtime.h runtime/port.h)
BUILDS=(builds/orr_zoom.py)
INCLUDES=(runtime $TK/runtime/win32 $TK/runtime/d3d7 $TK/runtime/cpu)
GEN_FLAGS="-frounding-math -O3 -w -DCPU_FAST_MEM"
MAKE_ARGS=(FSR2=none DLSS=none)
LINK_LIBS=(-lz -lvulkan)
. "$ANT_REL_HOOKS/antistatic.sh"
