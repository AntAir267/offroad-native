#!/usr/bin/env python3
"""Time of day and weather for every Off-Road place, read the way OffRoad.exe reads them.

times_for(place_folder) -> list of 9 'times' entries (RIP_SPEC v2 sidecar shape): {day, sunset, night} x
{dry, rain, snow}. Values are the game's own: colours /255 (0..1, the exe multiplies by 0.003921569 in
FUN_0050c0e0), directions toward the light in the rip's glTF space (game (x, y, z) -> (-x, y, z)), distances in
metres (game units are cm).

Where each value comes from (exe addresses in OffRoad.exe):
  key file      FUN_004d9c30: <Place>/<Snow|Rain>/<place>_<day|sunset|night>.key if present, else
                <Place>/<place>_<tod>.key; menu values: time 1 day / 2 sunset / 3 night, weather 2 dry / 3 rain /
                1 snow. Night also clears the moon-hide flag (vtable +0x44 = 0x553200).
  .key format   FUN_0040f890 / FUN_0040f3d0: 'Key: Name { Wrap: n  [a-b] v0, v1 (one line per channel) }', each
                channel linear from v0 at tick a to v1 at tick b (60 ticks/s); values below are at tick 0 and
                moving tracks are kept under game.changing.
  cfg fallback  tracks a key file lacks keep the <place>.cfg start values (FUN_00403140 reads, FUN_00403c70 sets).
  SunDirection  FUN_0050c0e0: matrix = FUN_00515df0(identity, angles), the light travels along row 2; the rip
                stores the opposite (toward the light).
  SunColour     FUN_0050c0e0: 3 colours A, B, C; light diffuse (+0x54) = A/255, ambient (+0x44) = C/255
                (B is read but unused).
  SkyColour, SkyHorizonColour   sky +0x24 / +0x28 (FUN_004eb0e0); the horizon colour is also the fog colour
                (FUN_004eb240 -> FUN_00506fa0 -> D3DRS_FOGCOLOR). The gradient (FUN_004e8750): SkyColour above
                ~23 deg, ramp down to 9.9 deg, horizon colour down to the horizon, 0.375 x (sky + horizon) below;
                the clear colour is SkyColour.
  FogDensity    FUN_00507020: d (clamped to 0.88); fog = clamp((t - d) / (0.81 (1 - d)) + h, 0, 1) with
                t = (depth - near) / (far - near): linear from near + d (far - near) to
                near + (d + 0.81 (1 - d)) (far - near).
  LowFogDensity FUN_00507020 / FUN_0053eb50: L, cutoff, H; height mist h = clamp((cutoff H - y) L / H, 0, 1).
  far / near    draw distance 160 / 210 / 260 m by detail setting (FUN_004d8630), near 1 m (FUN_004d94b0).
  ground shade  FUN_0053fe80 / FUN_004d9c30: the .lev shade table; night sets it to 1.0, rain to 0.6 s + 0.4.
  snow textures FUN_004da920 -> FUN_004d8fc0: in snow, '<dir>\\Snow' is added for every texture folder
                (not on Canyon and Beach) and searched first (FUN_0055a6c0 walks the list backwards).
  moon          night only: Textures/moonoffroad.pcx + moonhalo.pcx, additive camera-facing quads at the light
                position (-dir x 10000 cm, FUN_0050c000), half-sizes 1.6 and 9.6 x screen width / 64 px at the
                65 deg field of view -> 1.8 and 10.9 deg (FUN_004ea330 area).
  clouds        FUN_004ea330: Levels/<Place>/Sky_<Day|Sunset|Night>.pcx, added (ONE/ONE), height by place
                (FUN_004da920), uv = world xz (cm) x 2e-5 + 0.00025 per tick.
"""
import math, os, re

RAW = None                           # the unpacked Levels.mng (lighting.py)
TODS = [('day', 'Day'), ('sunset', 'Sunset'), ('night', 'Night')]
WEATHERS = [('dry', 'clear'), ('rain', 'rain'), ('snow', 'snow')]
FAR = {'low': 160.0, 'medium': 210.0, 'high': 260.0}     # m, FUN_004d8630
NEAR = 1.0                                              # m, FUN_004d94b0
CLOUD_Y = {'beach': 100.0, 'bypassnew': 180.0, 'rivertrack': 200.0, 'mod': 160.0, 'alpine': 160.0, 'canyon': 160.0}
SNOW_PATH = {'canyon': False, 'beach': False}           # FUN_004da920: no Snow folders on Canyon and Beach
TICKS = 60.0


def find_ci(folder, name):
    if not folder or not os.path.isdir(folder): return None
    for f in os.listdir(folder):
        if f.lower() == name.lower(): return os.path.join(folder, f)
    return None


def parse_key(path):
    txt = open(path, 'rb').read().decode('latin1')
    keys, events = {}, []
    for kind, name, body in re.findall(r'(Key|Event):\s*(\w+)\s*\{(.*?)(?:\}|(?=(?:Key|Event):)|$)', txt, re.S):
        wrap = re.search(r'Wrap:\s*(\d+)', body); wrap = int(wrap.group(1)) if wrap else None
        if kind == 'Event':
            events.append(dict(name=name, wrap=wrap, at=[[int(t), a.strip()] for t, a in re.findall(r'\[(\d+)\]\s*([^\[\]]+)', body)]))
            continue
        ranges = []
        for a, b, rest in re.findall(r'\[(\d+)-(\d+)\]([^\[]*)', body):
            ch = [[float(x) for x in ln.split(',')] for ln in rest.strip().splitlines() if ln.strip()]
            ranges.append(dict(start=int(a), end=int(b), channels=ch))
        keys[name] = dict(wrap=wrap, ranges=ranges)
    return keys, events


def at0(track):
    return [c[0] for c in track['ranges'][0]['channels']] if track and track['ranges'] else None


def constant(track):
    return track and len(track['ranges']) == 1 and all(abs(c[0] - c[-1]) < 1e-6 for c in track['ranges'][0]['channels'])


def parse_cfg(path):
    txt = open(path, 'rb').read().decode('latin1'); sec = {}
    for name, body in re.findall(r'\[([^\]]+)\]([^\[]*)', txt):
        sec[name.strip()] = [ln.split(';')[0].strip() for ln in body.strip().splitlines() if ln.split(';')[0].strip()]
    return sec


def nums(lines, i):
    return [float(x) for x in re.findall(r'[-+]?\d*\.?\d+(?:e[-+]?\d+)?', lines[i])] if lines and len(lines) > i else None


def sun_row2(a):
    """FUN_00515df0 applied to the identity (rows at +0, +0x10, +0x20), angles in order [2], [1], [0]; row 2."""
    M = [[1.0, 0, 0], [0, 1.0, 0], [0, 0, 1.0]]
    if a[2]:
        c, s = math.cos(a[2]), math.sin(a[2]); r0, r1 = M[0][:], M[1][:]
        M[0] = [r0[j] * c - s * r1[j] for j in range(3)]; M[1] = [r0[j] * s + c * r1[j] for j in range(3)]
    if a[1]:
        c, s = math.cos(a[1]), math.sin(a[1]); r0, r2 = M[0][:], M[2][:]
        M[0] = [s * r2[j] + r0[j] * c for j in range(3)]; M[2] = [c * r2[j] - r0[j] * s for j in range(3)]
    if a[0]:
        c, s = math.cos(a[0]), math.sin(a[0]); r1, r2 = M[1][:], M[2][:]
        M[1] = [r1[j] * c - s * r2[j] for j in range(3)]; M[2] = [r1[j] * s + c * r2[j] for j in range(3)]
    return M[2]


def r(v, n=4):
    return [round(x, n) for x in v] if isinstance(v, (list, tuple)) else round(v, n)


def place_files(folder):
    base = os.path.join(RAW, folder)
    cfg = next(f for f in os.listdir(base) if f.lower() == folder.lower() + '.cfg')
    return base, os.path.join(base, cfg)


def times_for(folder):
    base, cfgp = place_files(folder)
    cfg = parse_cfg(cfgp); lname = folder.lower()
    out = []
    for tod, tlabel in TODS:
        for w, wlabel in WEATHERS:
            path = None
            if w != 'dry':
                path = find_ci(find_ci(base, w.capitalize()), f'{lname}_{tod}.key')
            path = path or find_ci(base, f'{lname}_{tod}.key')
            K, events = parse_key(path)
            fb = []
            sund = at0(K.get('SunDirection')); sunc = at0(K.get('SunColour'))
            sky = at0(K.get('SkyColour')); hor = at0(K.get('SkyHorizonColour'))
            fogd = at0(K.get('FogDensity')); low = at0(K.get('LowFogDensity'))
            if sund is None: sund = nums(cfg.get('Sun Direction'), 0) + [0.0]; fb.append('SunDirection <- cfg [Sun Direction]')
            if sunc is None: sunc = sum((nums(cfg.get('Sun Colours'), i) for i in range(3)), []); fb.append('SunColour <- cfg [Sun Colours]')
            if sky is None: sky = nums(cfg.get('Sky Colour'), 0); fb.append('SkyColour <- cfg [Sky Colour]')
            if hor is None: hor = nums(cfg.get('Fog Colour'), 0); fb.append('SkyHorizonColour <- cfg [Fog Colour]')
            if fogd is None: fogd = nums(cfg.get('Fog Colour'), 2); fb.append('FogDensity <- cfg [Fog Colour] line 3')
            if low is None: low = nums(cfg.get('Fog Colour'), 1); fb.append('LowFogDensity <- cfg [Fog Colour] line 2')
            travel = sun_row2(sund)
            to = [-travel[0], -travel[1], -travel[2]]
            to = [-to[0], to[1], to[2]]                         # game -> glTF (-x, y, z)
            n = math.sqrt(sum(x * x for x in to)); to = [x / n for x in to]
            S = [c / 255 for c in sky]; H = [c / 255 for c in hor]
            d = min(fogd[0], 0.88)
            fogs = {q: dict(start=round(NEAR + d * (f - NEAR), 2), end=round(NEAR + (d + 0.81 * (1 - d)) * (f - NEAR), 2))
                    for q, f in FAR.items()}
            fog = dict(mode='linear', depth='eye_z', start=fogs['high']['start'], end=fogs['high']['end'], color=r(H),
                       density_key=fogd[0], by_detail=fogs)
            L, cut, Hh = low
            if Hh:
                fog['height'] = dict(L=L, cutoff=cut, H=Hh, below_y=round(cut * Hh * 0.01, 3),
                                     note='mist amount clamp((cutoff*H - y_cm) * L / H, 0, 1), added to the distance fog '
                                          '(FUN_0053eb50; applied when the fog object flag bit 1 is set)')
            t = dict(id=tod if w == 'dry' else f'{tod}_{w}', label=f'{tlabel} ({wlabel})',
                     files=[os.path.relpath(path, os.path.dirname(RAW)).replace(os.sep, '/'),
                            os.path.relpath(cfgp, os.path.dirname(RAW)).replace(os.sep, '/')],
                     sun=dict(dir=r(to), color=r([c / 255 for c in sunc[0:3]]),
                              elevation_deg=round(math.degrees(math.asin(max(-1, min(1, to[1])))), 2)),
                     ambient=r([c / 255 for c in sunc[6:9]]),
                     light_combine='add',
                     vehicle_light=dict(lit='sun', dir=r(to), color=r([c / 255 for c in sunc[0:3]]), ambient=r([c / 255 for c in sunc[6:9]]),
                                        note='the cars are BS09 objects lit per vertex by the same light as the scenery: '
                                             'ambient + max(0, n.dir) x color'),
                     fog=fog, clear_color=r(S), far_clip=FAR['high'], near_clip=NEAR,
                     sky=dict(nodes=['sky_gradient', 'sky_clouds'] + ([f'sky_moon@{tod if w == "dry" else tod + "_" + w}',
                                                                       f'sky_moon_halo@{tod if w == "dry" else tod + "_" + w}'] if tod == 'night' else []),
                              texture_swaps={'sky_clouds': f'../../textures/tracks/sky/{lname}_sky_{tod}.png'},
                              colors=dict(top=r(S), horizon=r(H), below=r([0.375 * (a + b) for a, b in zip(S, H)]))),
                     vertex_colors='none' if tod == 'night' else ('COLOR_1' if w == 'rain' else 'COLOR_0'),
                     weather=dict(type='none' if w == 'dry' else w))
            if tod == 'night':
                t['sun']['sprite'] = dict(node=f"sky_moon@{t['id']}", texture='../../textures/tracks/sky/moonoffroad.png', size=round(2 * 100 * math.tan(math.radians(1.8)), 2),
                                          pos=r([x * 100 for x in to], 3), halo=dict(texture='../../textures/tracks/sky/moonhalo.png',
                                                                                     size=round(2 * 100 * math.tan(math.radians(10.9)), 2),
                                                                                     color=[0.2471, 0.2471, 0.2471], node=f"sky_moon_halo@{t['id']}"),
                                          color=[1.0, 1.0, 1.0],
                                          blend='add', note='moon: camera-facing, 100 m out along sun.dir, follows the camera')
            amb = [c / 255 for c in sunc[6:9]]
            t['water'] = dict(color=r([c * 2 / 3 for c in amb]),
                              formula='colour = ambient x (S1 + S2 + 6) / 9, S1, S2 the two wave sines (FUN_0054c0c0 copies the '
                                      'light ambient as the water colour, FUN_0053eb50 applies the waves); at rest 2/3 ambient')
            for nm in ('RainIntensity', 'SnowIntensity', 'LightningIntensity'):
                if nm in K:
                    t['weather'][nm[0].lower() + nm[1:].replace('Intensity', '_intensity')] = (
                        at0(K[nm])[0] if constant(K[nm]) else dict(at_t0=at0(K[nm])[0], track=K[nm]))
            if 'BackDropAlpha' in K or 'BackdropAlpha' in K:
                t['backdrop_alpha'] = at0(K.get('BackDropAlpha') or K.get('BackdropAlpha'))[0]
            moving = {nm: K[nm] for nm in ('SunColour', 'SunDirection', 'SkyColour', 'SkyHorizonColour', 'FogDensity',
                                            'LowFogDensity') if nm in K and not constant(K[nm])}
            game = dict(sun_angles=sund, sun_colour_raw=sunc, ticks_per_second=TICKS)
            if fb: game['from_cfg'] = fb
            if moving: game['changing'] = moving
            if events: game['events'] = events
            t['game'] = game
            out.append(t)
    return out
