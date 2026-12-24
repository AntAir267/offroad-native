#!/usr/bin/env python3
"""The optional ray-traced lighting, made on the player's computer from their own copy of the game: unpack its archives,
turn the tracks into models (tracks/), and trace where the sun, the sky and the lamps reach (bake_all.py, bake.c).

    lighting.py [--look redneck|european] [--game DIR] [--threads N] [--keep] [TRACK ...]

About half an hour on 16 threads and 420 MB a look. Needs NumPy, Pillow, gcc and zlib. The European look's needs the
European game (Steam's free DLC). It carries on where it stopped. The files go to ~/.local/share/offroad-native/lightmaps
or lightmaps_european (ORR_LIGHTMAPS changes the folder); deleting the folder takes the lighting away again.
For several computers: --shard K/N does every Nth track from the Kth and writes index_K.txt; --join then puts those
together into index.txt."""
import argparse, glob, os, re, shutil, struct, subprocess, sys, zlib

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.expanduser('~/.local/share/offroad-native')


def ci(folder, name):
    """name in folder, in any case, or None"""
    if folder and os.path.isdir(folder):
        for f in os.listdir(folder):
            if f.lower() == name.lower():
                return os.path.join(folder, f)
    return None


def game_folder(given, look):
    """the folder with the look's Main.mng (the European game is the OffRoad folder in the Steam game's)"""
    tries = [os.path.expanduser(given)] if given else [f'{DATA}/game']
    if look == 'european':
        tries = [ci(t, 'OffRoad') or t for t in tries]
        if not given:
            for steam in ('~/.local/share/Steam', '~/.steam/steam', '~/.var/app/com.valvesoftware.Steam/.local/share/Steam'):
                vdf = os.path.expanduser(f'{steam}/steamapps/libraryfolders.vdf')
                if os.path.exists(vdf):
                    tries += [f'{lib}/steamapps/common/Off-Road Redneck Racing/OffRoad'
                              for lib in re.findall(r'"path"\s+"([^"]+)"', open(vdf, errors='replace').read())]
    for t in tries:
        european = ci(t, 'OffroadBump.exe') and os.path.getsize(ci(t, 'OffroadBump.exe')) == 1794048
        if ci(t, 'Main.mng') and ci(t, 'Levels.mng') and bool(european) == (look == 'european'):
            return t
    sys.exit(f'no {look} game found (looked in {", ".join(tries)}): pass --game with its folder')


def unpack(game, raw, envs):
    """Main.mng and Levels.mng into raw/Main and raw/Levels, the places' folders spelled as tracks.py asks for them"""
    done = os.path.join(raw, 'done')
    if os.path.exists(done):
        return
    spelled = {e.lower(): e for e in envs}
    for arc in ('Main', 'Levels'):
        d = open(ci(game, arc + '.mng'), 'rb').read()
        assert d[:4] == b'ZGWH'
        p = 8
        dirs = {}                                   # one spelling a folder: the archive's names mix cases
        for _ in range(struct.unpack_from('<I', d, 4)[0]):
            e = d.index(b'\0', p)
            parts = d[p:e].decode('latin1').split('\\')
            packed, size, at = struct.unpack_from('<III', d, e + 1)
            p = e + 13
            if '..' in parts or not parts[-1]:
                continue
            if arc == 'Levels':
                parts[0] = spelled.get(parts[0].lower(), parts[0])
            folder = os.path.join(raw, arc)
            for x in parts[:-1]:
                folder = dirs.setdefault((folder, x.lower()), os.path.join(folder, x))
            path = os.path.join(folder, parts[-1])
            if os.path.isdir(path):
                continue
            os.makedirs(folder, exist_ok=True)
            b = zlib.decompress(d[at:at + packed])
            assert len(b) == size, parts
            with open(path, 'wb') as f:
                f.write(b)
    open(done, 'w').close()


def main():
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument('--look', choices=('redneck', 'european'), default='redneck')
    a.add_argument('--game')
    a.add_argument('--threads', default=str(os.cpu_count() or 4))
    a.add_argument('--keep', action='store_true', help='keep the unpacked files and models in work/lighting')
    a.add_argument('--convert-only', action='store_true')
    a.add_argument('--shard', metavar='K/N')
    a.add_argument('--join', action='store_true')
    a.add_argument('tracks', nargs='*')
    o = a.parse_args()
    maps = os.path.expanduser(os.environ.get('ORR_LIGHTMAPS') or DATA + '/lightmaps' + ('_european' if o.look == 'european' else ''))
    if o.join:
        lines = sorted({l for f in glob.glob(f'{maps}/index_*.txt') for l in open(f)})
        with open(f'{maps}/index.txt', 'w') as f:
            f.writelines(lines)
        print(len(lines), 'looks in index.txt')
        return
    try:
        import numpy, PIL                           # noqa: F401
    except ImportError as e:
        sys.exit(f'the lighting needs NumPy and Pillow ({e}): install python3-numpy and python3-pil')
    game = game_folder(o.game, o.look)
    work = os.path.abspath(f'work/lighting/{o.look}')
    sys.path.insert(0, f'{HERE}/tracks')
    import times, tracks
    tracks.RAW, tracks.CACHE, tracks.OUT = f'{work}/raw', f'{work}/png', f'{work}/rip'
    times.RAW = f'{work}/raw/Levels'
    print('the game:', game, flush=True)
    unpack(game, f'{work}/raw', tracks.ENVS)
    todo = [t for t in tracks.tracks() if not o.tracks or t['slug'] in o.tracks]
    k = 0
    if o.shard:
        k, n = map(int, o.shard.split('/'))
        todo = todo[k::n]
    if not todo:
        sys.exit('no such track')
    models = f'{work}/rip/models/tracks'
    os.makedirs(f'{models}/glb', exist_ok=True)
    for t in todo:
        if not os.path.exists(f"{models}/{t['slug']}.json"):
            tracks.build(t, [])
    if o.convert_only:
        return
    env = dict(os.environ, ORR_TRACKS=models, ORR_LIGHTMAPS=maps, ORR_BAKE_WORK=f'{work}/bake{k}')
    if o.shard:
        env['ORR_BAKE_INDEX'] = f'index_{k}.txt'
    subprocess.check_call([sys.executable, f'{HERE}/bake_all.py', '--threads', o.threads, *[t['slug'] for t in todo]], env=env)
    if not o.keep:
        shutil.rmtree(work)
    print('done:', maps)


if __name__ == '__main__':
    main()
