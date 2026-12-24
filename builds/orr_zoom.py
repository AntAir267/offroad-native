"""Per-build knowledge for Off-Road: Redneck Racing (Rage / Interplay, 2001), as the ZOOM Platform
and Steam releases have it: OffRoadBump.exe, 1,798,144 bytes, linked 2001-04-10, the same file in both
[verified 2026-12-24: sha256]. Setup.exe copies one of OffRoadNormal/Bump/Matrox.exe over OffRoad.exe:
ZOOM's OffRoad.exe is the Bump one, Steam's (build 19567505) the Normal one, so the port never reads
OffRoad.exe.

Addresses only: no code or data from the game lives in this repository.
"""
NAME = 'orr-zoom-bump'
MODULES = [dict(file='OffRoadBump.exe',
                sha256='15545ebd43a9b1cad09a7047a52c66005f4b5a52f7d8cdf3c2ce5166dc510a64')]

# The C runtime's own _except_handler3, linked into the program: 9 exception tables.
SEH_HANDLERS = [0x5711bc]

# Functions reached only in ways discovery cannot see (found at run time, added here).
EXTRA_ENTRIES = [
    # functions Ghidra found that discovery reaches only by jumps, or not at all (2026-10-30)
    0x4233e0, 0x423400, 0x45d2f0, 0x46c2d0, 0x483ad0, 0x48e710, 0x4bb490, 0x4f70f0, 0x525100,
    0x527380, 0x558260, 0x56f851, 0x5710c4, 0x571106, 0x57119a, 0x571279, 0x5740a0, 0x5740de,
    0x57411b, 0x57429b, 0x5742ce, 0x578830, 0x578870,
]

# Addresses that look like code pointers but are not function entries.
NOT_ENTRIES = []

# Jump tables discovery cannot bound: jmp address -> (table address, entries)
JUMP_TABLES = {
    # [verified: disassembly, 2026-10-30]
    0x4e16f2: (0x4e1877, 4),    # cmp [ebp-0x34], 3
    # CRT memcpy (0x5716d0) and its second copy (0x576e50): byte tails with negative indexes,
    # read from their true starts (sub ecx, 4 / jb: -4..-1; neg ecx: -7..0), as in our Test Drive 6 port
    0x571724: (0x571818, 4),
    0x571892: (0x571944, 8),
    0x576ea4: (0x576f98, 4),
    0x577012: (0x5770c4, 8),
}

# Jumps into the middle of another function (exception handling, longjmp).
NONLOCAL_JUMPS = []

# Imports that never return.
NORETURN_IMPORTS = ['ExitProcess', 'ExitThread', 'TerminateProcess']

TABLES = []
# Functions the runtime may hook (see our 1NSANE port / our Test Drive 6 port): hook_<name>, run at entry.
HOOKS = {
    # a camera's viewport set (ECX the camera, first argument 14 floats: focal x, y at +0, +4, width
    # at +0x24): widescreen.c widens the race's
    0x4f1350: 'viewport',
    # the renderer's clip rectangle set (ECX the renderer, two pointers to x, y: its +0x3ec..+0x3f8,
    # which every polygon is clipped to): widescreen.c lets the world past the 4:3 picture's sides
    0x4f6b20: 'clip_rect',
    # the camera's scale for flat drawings (ECX the camera: +0x1fc, +0x200 origin, +0x204, +0x208 scale
    # from 640 x 480): widescreen.c keeps them 4:3, so the HUD lays out as it always did
    0x4f17d0: 'camera_flat',
    # padgame.c: a control bound (ECX the input object; action name, input name, player); a line of
    # text drawn (ECX the font; x, y, text, ...): the controller's names and prompts
    0x4f9f20: 'bind',
    0x4b5540: 'text',
    # a race's controls set up (ECX the game: +0x10bc player 1, +0x4ec players)
    0x460970: 'race_controls',
    # the front end being loaded (at start and back from a race): every controller is player 1's again
    0x43a5a0: 'front_end',
    # padgame.c: a font's characters read (ECX the font, first argument the .dat's path); one character
    # drawn (ECX the glyph, arguments the batch and the colour): the button icons
    0x4b7a30: 'font_chars',
    0x4b68d0: 'glyph_draw',
    # menu.c: VIDEO's widgets being made (ECX the table), and its screen's handler (ECX the widget, EDX
    # the message)
    0x488330: 'video_rows',
    0x4874f0: 'video_screen',
    # game.c: cameras about to take the far plane from data (0x5d0e78): the draw distance option
    # game.c: a puff's draw, every sprite effect's (ECX the object, first argument the batch)
    0x53c260: 'puff_draw',
    # game.c: the main loop's frame timer (ECX the timer; the time out, whether to wait for a whole tick)
    0x56b180: 'frame_timer',
    # puddle.c: a puddle's draw, its second pass
    0x4a0180: 'puddle_draw',
    0x4a1710: 'puddle_init',
    0x4a1360: 'puddle_sky',
    # game.c: a splash's draw (ECX the object, first argument the view); the clouds (first argument the view)
    0x4a2630: 'splash_draw',
    # game.c: timed by ORR_TIME_LOG (development): pieces of a view's drawing
    0x54ea20: 'time_world',
    # (and the terrain's walk, land and fog passes: native_land.c)
    0x54f230: 'terrain_walk',
    0x540260: 'terrain_land',
    0x544da0: 'terrain_fog',
    0x4ea330: 'time_sky',
    0x4d7690: 'race_update',
    0x4d6be0: 'race_draw',
    # game.c: whether a car can be chosen (ECX the car, EDX its player's unlocks): ORR_UNLOCK_ALL for race.sh
    0x4784f0: 'car_available',
    # menu.c: AUDIO's screen handler (ECX the widget, EDX the message); the widget table's constructor (ECX its block)
    0x43da20: 'audio_screen',
    0x4701f0: 'table_new',
    # game.c: a texture asked for by name (ECX the manager, first argument the name): streamer mode
    0x513c80: 'texture_name',
    # game.c: a car hitting a puddle (the splash made)
    0x49fe30: 'puddle_hit',
    # game.c: the terrain starting a view (ECX the terrain): its polygon records, +0x54 for 0x40000 bytes
    0x54c0c0: 'terrain_begin',
    # game.c: a race's level being loaded (ECX the race, first argument its settings, 0x5cea00: +0 weather, +4 time of day)
    0x4da920: 'level_load',
    # game.c: a view of the race being drawn (first argument the view, +4 its camera)
    0x4daec0: 'view_draw',
    # light.c: a car's draw (ECX the car: the object, its matrix at +0x24)
    0x497d50: 'car_draw',
    # light.c: a view of the race starting to draw (0x4daec0 calls it first; ECX the camera)
    0x4f0770: 'terrain_light',
    0x4a54b0: 'cameras_file',
    0x4d94b0: 'race_cameras',
}
CONSTS = {}
INLINE = {}
# Game data the runtime reads: emitted as GAME_<NAME> in gen/image.h.
DATA = {}
