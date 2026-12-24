# Off-Road native: build the runtime and the C generated from the user's own OffRoad.exe.
#   make GAME=<the game's folder>      translate + build build/offroad (from its OffRoadBump.exe,
#   the same file in the ZOOM and Steam releases)
# Python with Capstone (and Unicorn, for the function check): the repository's .venv if there is one
PY ?= $(firstword $(wildcard .venv/bin/python) python3)
GAME ?= $(HOME)/.local/share/offroad-native/game
BUILD_CFG ?= builds/orr_zoom.py
# Parallel compiles: each takes ~300 MB; keep it modest so the machine stays usable.
JOBS ?= 8
MAKEFLAGS += -j$(JOBS)
CC = gcc
# SDL3 and the .venv are set up inside the repository by tools/deps.sh.
SDL3 ?= third_party/sdl3
ifeq ($(wildcard $(SDL3)/lib/libSDL3.a),)
  ifeq ($(filter clean,$(MAKECMDGOALS)),)
    $(error No SDL3 in $(SDL3): run tools/deps.sh (or make SDL3=/path/to/sdl3))
  endif
endif
FFMPEG_CFLAGS := $(shell pkg-config --cflags libavformat libavcodec libswscale libswresample libavutil 2>/dev/null)
FFMPEG_LIBS := $(shell pkg-config --libs libavformat libavcodec libswscale libswresample libavutil 2>/dev/null)
# AntiStatic, the shared recompilation toolkit (third_party/antistatic, pinned at a release tag):
# its translator, its runtime core (win32, cpu) and its Miles stand-in. runtime/ holds what is this
# game's: port.h, the renderer, menus, effects and the game's hooks.
ANTISTATIC ?= third_party/antistatic
AS_RT = $(ANTISTATIC)/runtime
CFLAGS_COMMON = -std=gnu11 -g -fno-strict-aliasing -frounding-math -fno-omit-frame-pointer -Iruntime -I$(AS_RT)/win32 -I$(AS_RT)/d3d7 -I$(AS_RT)/cpu -Igen -I$(SDL3)/include
CFLAGS_GEN = $(CFLAGS_COMMON) -O3 -fno-semantic-interposition -w -DCPU_FAST_MEM
CFLAGS_RT = $(CFLAGS_COMMON) -O2 -Wall -Wextra -Wno-unused-parameter -Wno-format-truncation $(FFMPEG_CFLAGS)
LDFLAGS = -rdynamic $(SDL3)/lib/libSDL3.a $(FFMPEG_LIBS) -pthread -lm -ldl -lz -lvulkan

RT_SRC = $(wildcard runtime/*.c)
RT_OBJ = $(patsubst runtime/%.c,build/obj/rt_%.o,$(RT_SRC))
AS_SRC = $(wildcard $(AS_RT)/win32/*.c) $(wildcard $(AS_RT)/d3d7/*.c) $(AS_RT)/cpu/fpu.c $(AS_RT)/music/mss32.c
AS_OBJ = $(patsubst %.c,build/obj/as_%.o,$(notdir $(AS_SRC)))
AS_H = $(wildcard $(AS_RT)/win32/*.h $(AS_RT)/cpu/*.h $(AS_RT)/d3d7/*.h)
vpath %.c $(AS_RT)/win32 $(AS_RT)/d3d7 $(AS_RT)/cpu $(AS_RT)/music
# The code files recomp.py wrote, listed in gen/files.mk once it has run (a fresh tree has none
# yet: make writes the list after translating, then reads it again).
-include gen/files.mk
GEN_SRC = $(GEN_CODE) gen/table.c gen/stubs.c
GEN_OBJ = $(patsubst gen/%.c,build/obj/gen_%.o,$(GEN_SRC))

all: build/offroad

gen/funcs.h: $(wildcard $(ANTISTATIC)/translator/*.py) $(BUILD_CFG)
	$(PY) $(ANTISTATIC)/translator/recomp.py "$(GAME)" $(BUILD_CFG) gen
gen/table.c gen/stubs.c: gen/funcs.h ;
gen/files.mk: gen/funcs.h
	@echo 'GEN_CODE = $(sort $(wildcard gen/code_*.c))' > $@

build/obj/gen_%.o: gen/%.c gen/funcs.h $(AS_RT)/cpu/cpu.h | build/obj
	$(CC) $(CFLAGS_GEN) -c $< -o $@

build/obj/rt_%.o: runtime/%.c runtime/*.h $(AS_H) gen/funcs.h | build/obj
	$(CC) $(CFLAGS_RT) -c $< -o $@

build/obj/as_%.o: %.c runtime/port.h $(AS_H) gen/funcs.h | build/obj
	$(CC) $(CFLAGS_RT) -c $< -o $@

# Shaders: the toolkit's runtime/d3d7/shaders, their SPIR-V headers kept in its repository

# FSR 2 (third_party/FidelityFX-FSR2, fetched locally, MIT licence; vk.c's temporal anti-aliasing):
# its API and Vulkan backend (C++, as AMD ships them, with runtime/fsr2_compat.h for Linux), its
# shaders compiled into the headers the backend includes (tools/fsr2_shaders.py; AMD's Windows
# compiler is never run), and runtime/fsr2.cpp around them. Without the source, Anti-Aliasing
# has no FSR 2.
FSR2 ?= third_party/FidelityFX-FSR2/src/ffx-fsr2-api
ifneq ($(wildcard $(FSR2)/ffx_fsr2.h),)
FSR2_PERM = build/fsr2/ffx_fsr2_accumulate_pass_permutations.h
FSR2_OBJ = build/obj/fsr2_api.o build/obj/fsr2_assert.o build/obj/fsr2_vk.o build/obj/fsr2_shaders_vk.o build/obj/rt_fsr2.o
CXXFLAGS_FSR2 = -std=c++17 -O2 -g -DFFX_GCC -include runtime/fsr2_compat.h -I$(FSR2) -Ibuild/fsr2 -Iruntime -I$(AS_RT)/d3d7 -w
CFLAGS_RT += -DHAVE_FSR2
LDFLAGS += -lstdc++
EXTRA_OBJ += $(FSR2_OBJ)
$(FSR2_PERM): tools/fsr2_shaders.py | build/obj
	$(PY) tools/fsr2_shaders.py $(FSR2) build/fsr2 $(GLSLANG)
build/obj/fsr2_api.o: $(FSR2)/ffx_fsr2.cpp runtime/fsr2_compat.h | build/obj
	$(CXX) $(CXXFLAGS_FSR2) -c $< -o $@
build/obj/fsr2_assert.o: $(FSR2)/ffx_assert.cpp runtime/fsr2_compat.h | build/obj
	$(CXX) $(CXXFLAGS_FSR2) -c $< -o $@
# (its memory types through fsr2.cpp: it would take AMD's device-coherent ones, which need a feature)
build/obj/fsr2_vk.o: $(FSR2)/vk/ffx_fsr2_vk.cpp runtime/fsr2_compat.h | build/obj
	$(CXX) $(CXXFLAGS_FSR2) -DvkGetPhysicalDeviceMemoryProperties=fsr2_memory_properties -c $< -o $@
build/obj/fsr2_shaders_vk.o: $(FSR2)/vk/shaders/ffx_fsr2_shaders_vk.cpp $(FSR2_PERM) runtime/fsr2_compat.h | build/obj
	$(CXX) $(CXXFLAGS_FSR2) -c $< -o $@
build/obj/rt_fsr2.o: runtime/fsr2.cpp $(AS_RT)/d3d7/fsr2.h runtime/fsr2_compat.h | build/obj
	$(CXX) $(CXXFLAGS_FSR2) -c $< -o $@
endif

# DLSS (third_party/DLSS: NVIDIA's DLSS SDK, cloned locally at v310.9.1, NVIDIA RTX SDKs licence; not committed): runtime/dlss.c, vk.c's
# other upscaler on FSR 2's inputs. Linux: its static NGX library, and the DLSS feature library copied next to the program, where
# dlss.c tells NGX to look. Without the SDK the game builds without DLSS (the Anti-Aliasing row leaves it out); it runs only on
# NVIDIA RTX cards.
DLSS ?= third_party/DLSS
ifneq ($(wildcard $(DLSS)/include/nvsdk_ngx_vk.h $(DLSS)/lib/Linux_x86_64/libnvsdk_ngx.a),)
CFLAGS_RT += -DHAVE_DLSS -I$(DLSS)/include
LDFLAGS += $(DLSS)/lib/Linux_x86_64/libnvsdk_ngx.a -lstdc++ -ldl
DLSS_SO := $(firstword $(wildcard $(DLSS)/lib/Linux_x86_64/rel/libnvidia-ngx-dlss.so.*))
ifneq ($(DLSS_SO),)
all: build/$(notdir $(DLSS_SO))
build/$(notdir $(DLSS_SO)): $(DLSS_SO) | build/obj
	cp $< $@
endif
endif

build/offroad: $(GEN_OBJ) $(RT_OBJ) $(AS_OBJ) $(EXTRA_OBJ)
	$(CC) -o $@ $^ $(LDFLAGS)

build/obj:
	mkdir -p $@

# make install: the game in ~/.local/opt/offroad-native with an applications-menu entry and the
# game's own icon (taken from the user's copy). The installed game reads the game's folder through
# ~/.local/share/offroad-native/game, made here as a link to GAME when there is none yet.
PREFIX ?= $(HOME)/.local/opt/offroad-native
APPS ?= $(HOME)/.local/share/applications
install: all
	mkdir -p $(PREFIX) $(APPS) $(HOME)/.local/share/offroad-native
	@l="$(HOME)/.local/share/offroad-native/game"; [ -e "$$l" ] || [ -L "$$l" ] || \
		{ ln -s "$$(realpath "$(GAME)")" "$$l" && echo "the game's folder: $$l -> $$(readlink "$$l")"; }
	cp build/offroad $(PREFIX)/offroad.new && mv -f $(PREFIX)/offroad.new $(PREFIX)/offroad
	-$(PY) tools/icon.py "$(GAME)/OffRoadBump.exe" $(PREFIX)/offroad.png
	printf '%s\n' '[Desktop Entry]' 'Type=Application' 'Name=Off-Road: Redneck Racing' \
		'Comment=Off-Road recompiled for Linux, on Vulkan, with controller support' \
		'Exec=$(PREFIX)/offroad' 'Icon=$(PREFIX)/offroad.png' 'Categories=Game;' \
		'StartupWMClass=offroad-native' 'Terminal=false' > $(APPS)/offroad-native.desktop
	@echo "installed in $(PREFIX); the applications menu has Off-Road"
	@echo "optional, not installed: 'make lighting' (ray-traced track lighting) and 'make lighting-european' (for the European look), about half an hour and 420 MB each"

# The optional ray-traced lighting, made from the player's own game (tools/bake/lighting.py); nothing else runs these.
# LIGHTING_GAME=<folder> when the game isn't found by itself.
lighting:
	$(LIGHTING_PY) tools/bake/lighting.py --look redneck $(if $(LIGHTING_GAME),--game "$(LIGHTING_GAME)")
lighting-european:
	$(LIGHTING_PY) tools/bake/lighting.py --look european $(if $(LIGHTING_GAME),--game "$(LIGHTING_GAME)")
LIGHTING_PY ?= python3
.PHONY: lighting lighting-european

# Function-level check against the original code in Unicorn (tests/fncheck.c)
UNICORN ?= $(firstword $(wildcard .venv/lib/python3*/site-packages/unicorn))
build/obj/as_main_nomain.o: $(AS_RT)/win32/main.c runtime/port.h $(AS_H) gen/funcs.h | build/obj
	$(CC) $(CFLAGS_RT) -DRUNTIME_NO_MAIN -c $< -o $@

build/fncheck: tests/fncheck.c $(RT_OBJ) $(filter-out build/obj/as_main.o,$(AS_OBJ)) build/obj/as_main_nomain.o $(GEN_OBJ) build/obj/gen_x87_special.o $(EXTRA_OBJ)
	$(CC) $(CFLAGS_RT) -I$(UNICORN)/include -o $@ $^ $(UNICORN)/lib/libunicorn.a $(LDFLAGS) -lrt

# Reference build: the original code in Unicorn on the same runtime (ref/ref_cpu.c)
build/obj/ref_cpu.o: ref/ref_cpu.c runtime/*.h $(AS_H) gen/funcs.h | build/obj
	$(CC) $(CFLAGS_RT) -I$(UNICORN)/include -c $< -o $@

build/offroad_ref: $(RT_OBJ) $(AS_OBJ) $(GEN_OBJ) build/obj/gen_x87_special.o build/obj/ref_cpu.o $(EXTRA_OBJ)
	$(CC) -o $@ $^ $(UNICORN)/lib/libunicorn.a $(LDFLAGS) -lrt

check: build/fncheck
	build/fncheck --game "$(GAME)"

clean:
	rm -rf build gen

.PHONY: all clean check install
