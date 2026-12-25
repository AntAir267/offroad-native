# Off-Road: Redneck Racing: Recompiled 0.1.0-alpha

The first release: Off-Road: Redneck Racing (Rage / Interplay, 2001) as a native Linux game, with Vulkan graphics,
controller support and widescreen. You need your own copy of the game, from Steam or ZOOM Platform; nothing of the
game is in this download.

## Setting it up
Make the AppImage executable and run it. The first time, it finds your copy or asks where it is, checks the files, and
builds the game on your computer, once. Your copy is only read, never changed. It needs a 64-bit PC, a graphics driver
with Vulkan 1.3, and Linux from 2020 or later. There is no Windows download yet.

Building takes a minute or two on a recent PC, longer on an older one. It needs about 1.5 GB of free space while it
works, and the finished game keeps about 400 MB, with its own copy of the game's files.

## What works
- Menus, movies, music and sound, and races at all six locations by day, at sunset and at night.
- Keyboard and controllers, plugged in at any time, with Xbox button prompts in the menus.
- Widescreen, any resolution, and frame rates above 60 (the game's own speed doesn't change).
- It starts in a window; Alt+Enter switches to full screen and back.
- The port's settings are in the game: Video > More Options and Audio > More Options. They include anti-aliasing,
  ambient occlusion, volumetric dust, simulated water, and a longer draw distance.
- With Steam's free European DLC, Video > More Options > Look switches to the European game's signs, paint jobs and
  scenery from the next start.

## Known gaps
- No network play.
- FSR 2 and DLSS aren't in this download. A build from source can have them.
- The ray-traced track lighting isn't included, because it is made from the game's own files. The source repository
  has the tool that makes it on your computer (see its README). Without it the game uses its own lighting.
- Progress and settings from another installation aren't brought over: the game starts fresh.

## Not tried yet
- Playing it from start to finish. Championship hasn't been played past the start of its first race.
- Controllers have mostly been tested with scripted input, and rumble hasn't been confirmed on a real one.
- Two players in split screen has only been run with scripted controllers.
- The European look's sounds haven't been listened to.
- In the setup window: choosing the game's folder yourself, and using a controller. Setup with a Steam copy it found by
  itself, with a mouse, works.
- Playing this download by hand on the Steam Deck. It sets itself up there and drives a scripted race correctly.

Expect bugs, and please report them. Settings and saves are in ~/.local/share/offroad-native.
