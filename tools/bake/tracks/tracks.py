#!/usr/bin/env python3
"""Off-Road: Redneck Racing's tracks as GLBs with sidecars, for the lighting bake (lighting.py sets RAW, CACHE and OUT
and calls tracks() and build()).

A track = one of the six landscapes (Levels.mng/<Env>/) with one of its four routes (track_N):
  - terrain: <Env>.lev height grid, one vertex every 512 game units (5.12 m), one ground texture per
    cell from the [Land Textures] list in <Env>.cfg (cell byte 11). The textures are 3x3 / 4x4 pieces of
    bigger pictures; the game lays piece k+1 at x+1 and the next row at z-1, so u runs along +x and the
    picture's top is at +z.
  - scenery: track_N/<Env>.ob3 (OBJC records: model name, 3x3 matrix, position) with the models from
    Main.mng ObjectBin/<name>.bin_n (bs09.py). Textures from the level folder first, then Main/Textures.
  - water: cells flagged as lake (cell flags bit 1, only Campy Crystal Lake) at height 0.
  - sky: a dome coloured with the day SkyColour (top) and SkyHorizonColour (horizon) from <env>_day.key.
  - racing line and start: Main.mng AI/<Env>/track_N/0.ai (header point = start/finish, then one
    node every 120 bytes).
Space: same as the cars, glTF = (-x, y, z) of game space / 100, metres, Y up.
"""
import json, os, re, struct, sys
import numpy as np
from PIL import Image

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bs09, binmodel, glb, lev, times  # noqa: E402
from png import save_png  # noqa: E402

RAW = CACHE = OUT = None             # the unpacked archives, the textures' PNGs, where models/tracks goes (lighting.py)
CELL = 512.0
S = 0.01

# landscape folder -> (index in OffRoad.exe level table 0x5cbf28, name shown in the game: languages.txt via 0x4442c0)
ENVS = {
    'RiverTrack': (0, 'Everglade Encounter'),
    'Beach': (2, 'Campy Crystal Lake'),
    'MOD': (4, 'Backwater Chase'),
    'Bypassnew': (5, 'Slaughter Yard Run'),
    'Canyon': (6, 'Red Rock Canyon'),
    'Alpine': (7, "Dead Man's Drop"),
}
SKIP = {'heli_waypoint'}                      # AI helicopter path markers
# puddle marker objects (their model is the replay-camera marker rc_static.s01); FUN_00405000 class ids 0x189-0x191 build
# a puddle decal from each (FUN_004a1710) and drop all of them in snow, Puddle_RainOnly (0x191) unless it rains
PUDDLE_TEX = {'puddle_1': 'puddle_1', 'puddle_2': 'puddle_2', 'puddle_3': 'puddle_3', 'puddle_4': 'puddle_4',
              'puddle_summer_1': 'puddle_summer_1', 'puddle_summer_2': 'puddle_summer_2', 'puddle_summer_3': 'puddle_summer_3',
              'puddle_summer_4': 'puddle_summer_4', 'puddle_rainonly': 'puddle_1'}


def slug(s):
    return re.sub(r'[^a-z0-9]+', '_', s.lower().replace("'", '')).strip('_')


def ci_list(d):
    return {f.lower(): os.path.join(d, f) for f in os.listdir(d)} if os.path.isdir(d) else {}


class Tex:
    """Texture lookup: level folder first, then Main/Textures (Large preferred); PNG cache."""
    def __init__(self, env):
        self.env = env
        self.lv = ci_list(os.path.join(RAW, 'Levels', env))
        self.main = ci_list(os.path.join(RAW, 'Main', 'Textures'))
        self.large = ci_list(os.path.join(RAW, 'Main', 'Textures', 'Large'))
        self.used = {}

    def find(self, name):
        base = os.path.splitext(os.path.basename(name.replace('\\', '/')))[0].lower()
        for d in (self.lv, self.large, self.main):
            for ext in ('.pcx', '.tga', '.ppm', '.bmp'):
                if base + ext in d: return base, d[base + ext]
        return base, None

    def png(self, name, key='first565'):
        """key: 'first565' for object textures (the game's colour key), None for ground, sea and sky (FUN_0054e370
        clears the texture manager's key flag while it loads the ground and sea)."""
        base, src = self.find(name)
        if not src: return None
        k = f'{self.env.lower()}_{base}' if src.startswith(os.path.join(RAW, 'Levels')) else base
        d = CACHE if key else os.path.join(CACHE, 'nokey')
        out = os.path.join(d, k + '.png')
        if not os.path.exists(out):
            os.makedirs(d, exist_ok=True); save_png(src, out, key=key)
        self.used[k] = out
        return out

    def texmap(self, name, key='first565'):
        if name.startswith('flat'):
            nums = [float(x) for x in re.findall(r'[-0-9.]+', name)][:3]
            return (None, tuple(nums) + (1,), 'OPAQUE', 'flat_%02x%02x%02x' % tuple(int(round(c * 255)) for c in nums))
        png = self.png(name, key)
        alpha = 'OPAQUE'
        if png and Image.open(png).mode == 'RGBA': alpha = 'MASK'
        return (png, (1, 1, 1, 1) if png else (0.6, 0.6, 0.6, 1), alpha, os.path.splitext(os.path.basename(name))[0].lower())


def find_file(env, pattern):
    d = os.path.join(RAW, 'Levels', env)
    for root, dirs, fs in os.walk(d):
        for f in fs:
            rel = os.path.relpath(os.path.join(root, f), d).replace('\\', '/')
            if re.fullmatch(pattern, rel, re.I): return os.path.join(root, f)
    return None


def shade_table(levpath):
    """.lev header offset 4 (byte 0x24): 256 x 3 floats, the ground shade colours (LoadLevel FUN_004027b0 reads
    256 x 12 bytes; FUN_0053eb50 / FUN_0053fe80 multiply the lit ground colour by table[cell byte 8])."""
    d = open(levpath, 'rb').read()
    o = struct.unpack_from('<I', d, 0x24)[0]
    return np.frombuffer(d, np.float32, 768, o).reshape(256, 3).astype(float)


TERRAIN_EXTRAS = dict(lit='sun', blend='opaque', cull='none', game=dict(
    vertex_colors='COLOR_0 = .lev shade table[cell byte 8] (dry day/sunset); COLOR_1 = 0.6 x shade + 0.4 (rain, '
                  'FUN_004d9c30); night sets the table to 1.0',
    combine='colour = (ambient + max(0, n.sun_dir) x sun) x shade; if a channel exceeds 1 all three are divided '
            'by the largest (FUN_0053fe80)'))


def terrain(L, tex, texnames, shade=None):
    W, H = L['W'], L['H']; h = L['height']; t = L['cells'][..., 11]
    # vertex normals from the height field (game space)
    gx = np.gradient(h, axis=1) / CELL; gz = np.gradient(h, axis=0) / CELL
    n = np.dstack([-gx, np.ones_like(h), -gz]); n /= np.linalg.norm(n, axis=2, keepdims=True)
    sh = shade[L['cells'][..., 8]] if shade is not None else np.ones((H, W, 3))
    prims = []
    J, I = np.mgrid[0:H - 1, 0:W - 1]
    tc = t[:-1, :-1]
    for k in np.unique(tc):
        m = tc == k
        i = I[m]; j = J[m]; nc = len(i)
        ci = np.stack([i, i + 1, i + 1, i], 1); cj = np.stack([j, j, j + 1, j + 1], 1)
        P = np.stack([ci * CELL, h[cj, ci], cj * CELL], -1).reshape(-1, 3)
        N = n[cj, ci].reshape(-1, 3)
        C0 = sh[cj, ci].reshape(-1, 3)
        C1 = 0.6 * C0 + 0.4
        uv = np.tile(np.array([[0, 1], [1, 1], [1, 0], [0, 0]], float), (nc, 1))
        base = np.arange(nc) * 4
        T = np.concatenate([np.stack([base, base + 1, base + 2], 1), np.stack([base, base + 2, base + 3], 1)])
        name = texnames[k] if k < len(texnames) else texnames[0]
        png, rgba, alpha, mname = tex.texmap(name, key=None)
        P = P * S; P[:, 0] *= -1; N = N.copy(); N[:, 0] *= -1
        u8 = lambda c: np.clip(np.round(c * 255), 0, 255).astype(np.uint8)
        prims.append(dict(pos=P, nrm=N, uv=uv, tri=T, tex=png, rgba=rgba, alpha='OPAQUE', matname=mname,
                          colors=[u8(C0), u8(C1)], double=True, extras=TERRAIN_EXTRAS))
    return prims


WAVE = dict(a1=0.125, f1=0.007, k1x=0.52925, a2=0.1875, f2=0.005, k2x=0.2385, k2z=0.465)   # FUN_00551280 / 00550fe0
WAVE_LOOP_TICKS = 1000          # 0.007 and 0.005 cycles per tick repeat together every 1000 ticks (16.67 s at 60/s)


def water(L, tex, seatex, color=(1, 1, 1)):
    """Sea squares (cell flags bit 1) at height 0, with the game's two waves as 4 morph targets:
    y(cm) = 12.5 S(0.007 (0.52925 x + T)) + 18.75 S(0.005 (0.2385 x + 0.465 z + T)), S(u) = sin(2 pi u), T = ticks
    (FUN_00550fe0 / FUN_00551280, 4096-entry sine table). A sin(p + wT) = A sin p cos wT + A cos p sin wT, so the
    targets are A1 sin p1, A1 cos p1, A2 sin p2, A2 cos p2 with weights cos w1T, sin w1T, cos w2T, sin w2T."""
    c = L['cells']; W, H = L['W'], L['H']
    flag = ((c[..., 6].astype(int) >> 1) & 1).astype(bool)
    if flag.sum() < 50: return [], None
    m = flag[:-1, :-1].copy()
    d = m.copy(); d[1:] |= m[:-1]; d[:-1] |= m[1:]; d[:, 1:] |= m[:, :-1]; d[:, :-1] |= m[:, 1:]
    J, I = np.nonzero(d); nc = len(I)
    ci = np.stack([I, I + 1, I + 1, I], 1); cj = np.stack([J, J, J + 1, J + 1], 1)
    xg = (ci * CELL).reshape(-1).astype(float); zg = (cj * CELL).reshape(-1).astype(float)     # game cm
    P = np.stack([-xg * S, np.zeros_like(xg), zg * S], -1)
    uv = np.stack([ci * 0.5, cj * 0.5], -1).reshape(-1, 2).astype(float)
    base = np.arange(nc) * 4
    T = np.concatenate([np.stack([base, base + 1, base + 2], 1), np.stack([base, base + 2, base + 3], 1)])
    p1 = 2 * np.pi * WAVE['f1'] * WAVE['k1x'] * xg
    p2 = 2 * np.pi * WAVE['f2'] * (WAVE['k2x'] * xg + WAVE['k2z'] * zg)
    z = np.zeros_like(xg)
    targets = [np.stack([z, WAVE['a1'] * np.sin(p1), z], 1), np.stack([z, WAVE['a1'] * np.cos(p1), z], 1),
               np.stack([z, WAVE['a2'] * np.sin(p2), z], 1), np.stack([z, WAVE['a2'] * np.cos(p2), z], 1)]
    ticks = np.arange(0, WAVE_LOOP_TICKS + 1, 2, dtype=float)
    w1 = 2 * np.pi * WAVE['f1'] * ticks; w2 = 2 * np.pi * WAVE['f2'] * ticks
    weights = np.stack([np.cos(w1), np.sin(w1), np.cos(w2), np.sin(w2)], 1)
    anim = dict(name='water_waves', node='water', times=ticks / 60.0, weights=weights)
    png = tex.png(seatex, key=None) if seatex else None
    ex = dict(lit='vertex', blend='opaque', cull='none', game=dict(
        sea_texture=seatex, vertex_colors='COLOR_0 = the default time\'s water colour (day ambient x 2/3); per time in '
                                          'the sidecar times[].water.color', wave='y_cm = 12.5 sin(2pi 0.007 (0.52925 x + T)) + 18.75 sin(2pi 0.005 (0.2385 x + 0.465 z + T)), '
                                 'x, z game cm, T ticks (60/s); as morph targets + animation water_waves',
        colour='vertex colour = water colour x (S1 + S2 + 6) / 9 with S1, S2 the two unit sines (FUN_0053eb50)',
        untraced='opacity and the sea texture mapping (uv here: one repeat per 2 squares)'))
    C = np.tile(np.asarray(color, float), (len(P), 1))
    return [dict(pos=P, nrm=np.tile([0, 1, 0], (len(P), 1)), uv=uv, tri=T, tex=png, rgba=(1, 1, 1, 1), color=C,
                 alpha='OPAQUE', matname='water', targets=targets, double=True, extras=ex)], anim


def read_key(path, key):
    if not path: return None
    txt = open(path, encoding='latin1').read()
    m = re.search(r'Key:\s*' + key + r'\s*\{(.*?)\}', txt, re.S)
    if not m: return None
    nums = re.findall(r'(-?[0-9.]+)\s*,\s*-?[0-9.]+', m.group(1).split(']', 1)[1])
    return [float(x) / 255 for x in nums[:3]]


def sky_gradient(center, radius, top, horizon, far=260.0):
    """FUN_004e8750's screen-space gradient as a dome around the eye: SkyColour above atan(0.4 sqrt(1.16)) = 23.3 deg,
    a ramp down to atan(0.175) = 9.9 deg, SkyHorizonColour down to the horizon (where the plane y = -3 m is far
    away: -0.66 deg at 260 m), 0.375 x (sky + horizon) below (sky +0x50, FUN_004eb0e0). _SKYMIX = (a, b) per vertex:
    colour = a x top + b x horizon, so a time's sky.colors recolour it; COLOR_0 = the default (day) colours."""
    S_, H_ = np.asarray(top, float), np.asarray(horizon, float)
    e_top, e_ramp = np.degrees(np.arctan(0.4 * np.sqrt(1.16))), np.degrees(np.arctan(0.175))
    e_hor = -np.degrees(np.arctan(3 / far))
    els = [90, 60, 40, e_top, 18, 14, e_ramp, 5, 0.0, e_hor, e_hor - 0.01, -10]
    def mix(e):
        if e >= e_top: return (1.0, 0.0)
        if e >= e_ramp: f = (e - e_ramp) / (e_top - e_ramp); return (f, 1 - f)
        if e >= e_hor: return (0.0, 1.0)
        return (0.375, 0.375)
    nu = 48; P, C, M, T = [], [], [], []
    for e in els:
        a_, b_ = mix(e)
        for b in range(nu + 1):
            az = 2 * np.pi * b / nu; er = np.radians(e)
            P.append([center[0] + radius * np.cos(er) * np.cos(az), center[1] + radius * np.sin(er),
                      center[2] + radius * np.cos(er) * np.sin(az)])
            C.append(list(a_ * S_ + b_ * H_) + [1.0]); M.append([a_, b_])
    for a in range(len(els) - 1):
        for b in range(nu):
            p = a * (nu + 1) + b; q = p + nu + 1
            T += [(p, q, p + 1), (p + 1, q, q + 1)]
    ex = dict(lit='vertex', blend='opaque', cull='none', fog=False, zwrite=False, draw_order=-2,
              game=dict(source='FUN_004e8750 screen-space gradient; colours per time in the sidecar sky.colors',
                        skymix='_SKYMIX (a, b): colour = a x sky.colors.top + b x sky.colors.horizon'))
    return [dict(pos=np.array(P), nrm=None, uv=np.zeros((len(P), 2)), tri=np.array(T), tex=None, color=np.array(C),
                 attrs={'_SKYMIX': np.array(M)}, unlit=True, double=True, rgba=(1, 1, 1, 1), matname='sky_gradient', extras=ex)]


def sky_clouds(center, height, png, far=260.0):
    """FUN_004ea330 cloud plane: world y = height, texture added on (ONE/ONE, FUN_004f26d0 mode 3), uv = world xz (cm)
    x 2e-5 (+0.00025 per tick: 0.015/s in u and v), grey = clamp(1 - depth / (3 far)); drawn here as a disc of
    radius 3 far around the reference eye with the fade by distance."""
    R = 3 * far; nr, nu = 8, 48
    P, U, C, T = [[center[0], height, center[2]]], [], [[1, 1, 1, 1]], []
    for a in range(1, nr + 1):
        rr = R * a / nr
        for b in range(nu):
            az = 2 * np.pi * b / nu
            P.append([center[0] + rr * np.cos(az), height, center[2] + rr * np.sin(az)])
            g = max(0.0, 1 - rr / R); C.append([g, g, g, 1])
    P = np.array(P)
    U = np.stack([-P[:, 0] * 100 * 2e-5, P[:, 2] * 100 * 2e-5], 1)   # game x = -X
    for b in range(nu): T.append((0, 1 + (b + 1) % nu, 1 + b))
    for a in range(1, nr):
        for b in range(nu):
            p = 1 + (a - 1) * nu + b; p2 = 1 + (a - 1) * nu + (b + 1) % nu
            q = p + nu; q2 = p2 + nu
            T += [(p, p2, q), (p2, q2, q)]
    ex = dict(lit='vertex', blend='add', cull='none', fog=False, uv_scroll=[0.015, 0.015],
              game=dict(uv='world xz cm x 2e-5 (0.002 per metre, u from game x = -X)', fade='clamp(1 - depth / (3 far), 0, 1) in COLOR_0',
                        height_m=height, shown_when='video option clouds on (DAT_005d0e7c)', fallback_alpha='texture',
                        source_texture='../../textures/tracks/sky/' + os.path.basename(png)))
    return [dict(pos=P, nrm=None, uv=U, tri=np.array(T), tex=png, color=np.array(C), unlit=True, double=True,
                 rgba=(1, 1, 1, 1), alpha='BLEND', matname='sky_clouds', extras=ex)]


def sprite_quad(size, png, name, color=(1, 1, 1)):
    """Additive camera-facing quad (FUN_004e8750 moon draw: FUN_004f32c0 with colour 0xffffffff for the moon and
    0xff3f3f3f for the halo, half-sizes 1.6 and 9.6 x screen width / 64)."""
    h = size / 2
    P = np.array([[-h, -h, 0], [h, -h, 0], [h, h, 0], [-h, h, 0]], float)
    U = np.array([[0, 1], [1, 1], [1, 0], [0, 0]], float)
    ex = dict(lit='vertex', blend='add', cull='none', fog=False, zwrite=False, billboard='camera', billboard_size=[size, size],
              game=dict(fallback_alpha='texture', source_texture='../../textures/tracks/sky/' + os.path.basename(png)))
    C = np.tile(list(color) + [1.0], (4, 1))
    return [dict(pos=P, nrm=None, uv=U, tri=np.array([(0, 1, 2), (0, 2, 3)]), tex=png, unlit=True, double=True, color=C,
                 rgba=(1, 1, 1, 1), alpha='BLEND', matname=name, extras=ex)]


def read_ai(path, bounds=None):
    """AI route file: u32 version, u32, start/finish point (x, y, z), 2 x u32, u32 node count, then the nodes,
    120 bytes each, starting with the node position. A few records hold other data (positions far off the
    map); those are dropped when bounds (max x, max z) are given."""
    d = open(path, 'rb').read()
    start = struct.unpack_from('<3f', d, 8)
    count = struct.unpack_from('<I', d, 32)[0]
    pts = [struct.unpack_from('<3f', d, 36 + 120 * k) for k in range(count) if 36 + 120 * k + 12 <= len(d)]
    pts = np.array(pts)
    ok = np.isfinite(pts).all(1)
    if bounds is not None:
        ok &= (pts[:, 0] > 0) & (pts[:, 2] > 0) & (pts[:, 0] < bounds[0]) & (pts[:, 2] < bounds[1])
    return np.array(start), pts[ok]


def to_gltf(p):
    p = np.asarray(p, float) * S
    if p.ndim == 1: return np.array([-p[0], p[1], p[2]])
    q = p.copy(); q[:, 0] *= -1; return q


def object_matrix(o):
    M = np.array(o['m'], float).reshape(3, 3)          # rows = images of the model's x, y, z axes
    D = np.diag([-1.0, 1.0, 1.0])
    A = D @ M.T @ D
    t = to_gltf(o['pos'])
    mat = np.eye(4); mat[:3, :3] = A; mat[:3, 3] = t
    return mat.T.ravel()                                 # glTF wants column-major


def tracks():
    out = []
    for env, (idx, name) in ENVS.items():
        envdir = os.path.join(RAW, 'Levels', env)
        for tn in range(1, 5):
            ob3 = [f for f in (find_file(env, rf'track_{tn}/[^/]*\.ob3'),) if f]
            plain = [f for f in [os.path.join(os.path.dirname(ob3[0]), x) for x in os.listdir(os.path.dirname(ob3[0]))]
                     if f.lower().endswith('.ob3') and not os.path.basename(f).lower().startswith('redneck')] if ob3 else []
            red = [f for f in [os.path.join(os.path.dirname(ob3[0]), x) for x in os.listdir(os.path.dirname(ob3[0]))]
                   if os.path.basename(f).lower().startswith('redneck') and f.lower().endswith('.ob3')] if ob3 else []
            if plain:
                out.append(dict(env=env, track=tn, name=f'{name} - Track {tn}', slug=f'{slug(name)}_track{tn}', ob3=plain[0]))
            for r in red:
                out.append(dict(env=env, track=tn, name=f'{name} - Track {tn} (Redneck)',
                                slug=f'{slug(name)}_track{tn}_redneck', ob3=r))
    return out


def snow_swaps(env, tex, matnames, ground=()):
    """Snow: FUN_004d8fc0 appends '<dir>\\Snow' for every texture folder (not Canyon/Beach, FUN_004da920) and
    FUN_0055a6c0 searches the list backwards, so <Place>/Snow/<name> wins, then Textures/Snow/<name>.
    Returns {material name: uri} and copies the PNGs to textures/tracks/snow/."""
    if not times.SNOW_PATH.get(env.lower(), True): return {}
    lsnow = ci_list(os.path.join(RAW, 'Levels', env, next((d for d in os.listdir(os.path.join(RAW, 'Levels', env))
                                                           if d.lower() == 'snow'), 'Snow')))
    msnow = ci_list(os.path.join(RAW, 'Main', 'Textures', 'Snow'))
    out = {}
    sd = os.path.join(OUT, 'textures', 'tracks', 'snow'); os.makedirs(sd, exist_ok=True)
    for mn in sorted(set(matnames)):
        for d, pre in ((lsnow, env.lower() + '_'), (msnow, '')):
            src = next((d[mn + e] for e in ('.pcx', '.tga', '.ppm', '.bmp') if mn + e in d), None)
            if src:
                dst = os.path.join(sd, pre + mn + '.png')
                save_png(src, dst, key=None if mn in ground else 'first565')
                out[mn] = f'../../textures/tracks/snow/{pre}{mn}.png'
                break
    return out


def sky_textures(env):
    sd = os.path.join(OUT, 'textures', 'tracks', 'sky'); os.makedirs(sd, exist_ok=True)
    lv = ci_list(os.path.join(RAW, 'Levels', env)); mt = ci_list(os.path.join(RAW, 'Main', 'Textures'))
    for tod in ('day', 'sunset', 'night'):
        dst = os.path.join(sd, f'{env.lower()}_sky_{tod}.png')
        save_png(lv[f'sky_{tod}.pcx'], dst, key=None)
    for n in ('moonoffroad', 'moonhalo'):
        dst = os.path.join(sd, n + '.png')
        save_png(mt[n + '.pcx'], dst, key=None)
    return sd


def puddles(objs, L, tex, shade=None):
    """Puddle decals (FUN_004a1710 via FUN_00405000): the marker object's scale |row 0| = s gives the size in squares,
    a = int((s - 0.995) x 10) along z and b = int(((s - 0.995) x 10 - a) x 10) along x (float32, FUN_00405000
    0x40600c..0x406059); the rectangle starts at square (int(x / 512), int(z / 512)) and its corners sit on the ground
    (FUN_005502e0), plus the centre height. Texture puddle_N.tga (class 0x189-0x191 -> 0..7 by the case fall-through),
    reflection PuddleReflection[Sunset|Night].pcx by time and PuddleRipple.pcx (both loaded unkeyed)."""
    h = L['height']; W, H = L['W'], L['H']
    if shade is not None: shade = shade[L['cells'][..., 8]]
    always, rain = [], []; counts = {}
    sd = os.path.join(OUT, 'textures', 'tracks', 'puddles'); os.makedirs(sd, exist_ok=True)
    mt = ci_list(os.path.join(RAW, 'Main', 'Textures'))
    for n in ('puddlereflection', 'puddlereflectionsunset', 'puddlereflectionnight', 'puddleripple'):
        save_png(mt[n + '.pcx'], os.path.join(sd, n + '.png'), key=None)
    for o in objs:
        nl = o['name'].lower()
        s32 = np.float32(np.linalg.norm(np.array(o['m'][0:3], np.float32)))
        v = np.float32((s32 - np.float32(0.995)) * np.float32(10.0)); a = int(v); b = int(np.float32((v - np.float32(a)) * np.float32(10.0)))
        if a <= 0 or b <= 0: continue
        x0 = int(o['pos'][0] / CELL); z0 = int(o['pos'][2] / CELL)
        # FUN_004a0180 draws the puddle square by square on the ground's own vertices (FUN_0053f390 / FUN_0053f310):
        # columns x0..x0+b-1, rows z0..z0+a-1, u = column / b, v = row / a (steps 1/b, 1/a at +0x6c / +0x70), colour =
        # the ground vertex's lit colour; no lift (same depth, drawn after the ground).
        P, U, C0, T = [], [], [], []
        for row in range(a):
            for col in range(b):
                i, j = x0 + col, z0 + row
                if not (0 <= i < W - 1 and 0 <= j < H - 1): continue
                base = len(P)
                for (di, dj) in ((0, 0), (1, 0), (1, 1), (0, 1)):
                    P.append([(i + di) * CELL, float(h[j + dj, i + di]), (j + dj) * CELL])
                    U.append([(col + di) / b, (row + dj) / a])
                    C0.append(shade[j + dj, i + di] if shade is not None else (1, 1, 1))
                T += [(base, base + 1, base + 2), (base, base + 2, base + 3)]
        if not P: continue
        P = np.array(P) * S; P[:, 0] *= -1; U = np.array(U, float); T = np.array(T)
        C0 = np.array(C0, float); u8 = lambda c: np.clip(np.round(c * 255), 0, 255).astype(np.uint8)
        tn = PUDDLE_TEX[nl] + '.tga'
        png = tex.png(tn)
        mname = PUDDLE_TEX[nl]
        ex = dict(lit='sun', blend='alpha', cull='none', depth_bias=1, game=dict(
            layout='one quad per ground square on the ground vertices, uv spanning the patch, no lift (FUN_004a0180); '
                   'COLOR_0 / COLOR_1 = the ground shade sets as on the terrain',
            mask=f'{tn} (its alpha, plus the colour key)', reflection='times[].puddle_reflection (PuddleReflection[Sunset|Night].pcx)',
            ripple='../../textures/tracks/puddles/puddleripple.png',
            untraced='how the mask, reflection and ripple are combined, and the uv orientation'))
        pr = [dict(pos=P, nrm=np.tile([0, 1, 0], (len(P), 1)), uv=U, tri=T, tex=png, rgba=(1, 1, 1, 1), alpha='BLEND',
                   matname=mname, double=True, extras=ex, colors=[u8(C0), u8(0.6 * C0 + 0.4)])]
        counts[nl] = counts.get(nl, 0) + 1
        nd = dict(name=f"{o['name']}.{counts[nl]:03d}", prims=pr, extras=dict(size_squares=[b, a], square_m=5.12))
        (rain if nl == 'puddle_rainonly' else always).append(nd)
    return always, rain


def build(tr, manifest):
    env = tr['env']
    levf = find_file(env, r'[^/]*\.lev')
    L = lev.read_lev(levf); cfg = lev.read_cfg(L['cfg'])
    tex = Tex(env)
    texnames = [l.split()[0] for l in cfg['Land Textures']]
    sea = cfg.get('Sea Textures', [None])[0]
    tms = times.times_for(env)
    nodes = []; anims = []
    terr = terrain(L, tex, texnames, shade_table(levf))
    nodes.append(dict(name='terrain', prims=terr))
    day0 = next(t for t in tms if t['id'] == 'day')
    wp, wanim = water(L, tex, sea, day0['water']['color'])
    if wp:
        nodes.append(dict(name='water', prims=wp)); anims.append(wanim)
    # scenery
    objs = lev.read_ob3(tr['ob3'])
    binf = ci_list(os.path.join(RAW, 'Main', 'ObjectBin'))
    models = {}; children = []; puddle_objs = []; missing = {}; counts = {}
    for o in objs:
        n = o['name']; nl = n.lower()
        if nl in SKIP: continue
        if nl in PUDDLE_TEX:
            puddle_objs.append(o); continue
        if nl not in models:
            f = binf.get(nl + '.bin_n')
            models[nl] = None
            if f:
                try:
                    m = bs09.load(f)
                    pr = binmodel.prims(m, tex.texmap)
                    models[nl] = pr if pr else None
                except Exception as e:
                    print('   model failed', n, e)
        if not models[nl]:
            missing[n] = missing.get(n, 0) + 1; continue
        counts[n] = counts.get(n, 0) + 1
        nd = dict(name=f'{n}.{counts[n]:03d}', mesh_key=nl, mesh_name=n, prims=models[nl], matrix=object_matrix(o))
        children.append(nd)
    for pr in models.values():               # additive scenery (lamp glows, light shafts, drips): RIP_SPEC v5
        for p in pr or []:
            ex = p.get('extras') or {}
            if ex.get('blend') == 'add':
                ex.setdefault('game', {}).update(fallback_alpha='texture', source_texture=(
                    '../../textures/tracks/' + os.path.basename(p['tex'])) if p.get('tex') else None)
    nodes.append(dict(name='scenery', children=children))
    pud, rain_only = puddles(puddle_objs, L, tex, shade_table(levf))
    if pud: nodes.append(dict(name='puddles', children=pud, extras=dict(shown='dry and rain times, not snow (FUN_00405000)')))
    if rain_only: nodes.append(dict(name='rain_only', children=rain_only, extras=dict(shown='rain times only (Puddle_RainOnly)')))
    # racing line + start
    ai = None
    envai = ci_list(os.path.join(RAW, 'Main', 'AI')).get(env.lower())
    if envai:
        td = ci_list(envai).get(f'track_{tr["track"]}')
        if td: ai = ci_list(td).get('0.ai')
    extras = {}; route = {}
    if ai and os.path.exists(ai):
        start, pts = read_ai(ai, (L['W'] * CELL, L['H'] * CELL))
        g = to_gltf(pts)
        g[:, 1] += 0.3
        steps = np.linalg.norm(np.diff(g, axis=0), axis=1)
        closed = np.linalg.norm(g[-1] - g[0]) < 3 * np.median(steps)      # lap track, else point to point
        nodes.append(dict(name='racing_line', prims=[dict(pos=g, nrm=None, uv=np.zeros((len(g), 2)), tri=None,
                                                         mode=2 if closed else 3, tex=None, rgba=(1, 0.85, 0.1, 1),
                                                         unlit=True, matname='racing_line',
                                                         extras=dict(lit='none', fog=False, game=dict(helper='AI racing line, not drawn by the game')))]))
        st = to_gltf(start)
        nodes.append(dict(name='start_finish', translation=st))
        extras = dict(start=st.tolist(), racing_line=g.round(3).tolist(), lap=bool(closed))
        d0 = g[0] - st; d0[1] = 0
        yaw = float(np.arctan2(d0[0], d0[2])) if np.linalg.norm(d0) > 1e-6 else 0.0
        sarr = np.concatenate([[0.0], np.cumsum(np.linalg.norm(np.diff(g, axis=0), axis=1))])
        route = dict(racing_lines=[dict(name='ai', source=os.path.relpath(ai, RAW), closed=bool(closed),
                                        points=g.round(3).tolist(), s=sarr.round(2).tolist(),
                                        length_m=round(float(sarr[-1] + (np.linalg.norm(g[-1] - g[0]) if closed else 0)), 1),
                                        note='y raised 0.3 m above the AI nodes; s = metres along the line from the first node')],
                     checkpoints=[], start_grid=[dict(pos=st.round(3).tolist(), yaw=round(yaw, 4),
                                                      yaw_note='derived: heading from the start point to the first AI node')],
                     finish=dict(pos=st.round(3).tolist()) if closed else dict(pos=g[-1].round(3).tolist(), note='last AI node'))
    # sky (FUN_004e8750 gradient, FUN_004ea330 clouds, moon at night)
    ext = np.array([L['W'] * CELL, L['H'] * CELL]) * S
    center = [-ext[0] / 2, 0.0, ext[1] / 2]
    eye = [center[0], 1.5, center[2]]              # reference eye the camera-following sky parts are built around
    sky_textures(env)
    day = next(t for t in tms if t['id'] == 'day')
    cloud_y = times.CLOUD_Y[env.lower()]
    sd = os.path.join(OUT, 'textures', 'tracks', 'sky')
    nodes.append(dict(name='sky_gradient', prims=sky_gradient(eye, float(np.hypot(*ext)) * 0.75,
                                                              day['sky']['colors']['top'], day['sky']['colors']['horizon']),
                      extras=dict(follow_camera=True, camera_y='rule', ref_eye=eye, game_half_size_m=times.FAR['high'],
                                  game_radius_m=times.FAR['high'],
                                  game_size_note='screen-space in the game, reaching to the draw distance; the dome here is enlarged',
                                  sky_rule=dict(horizon_plane_y=-3.0, horizon_dist_m=times.FAR['high'], top_from_deg=23.3,
                                                ramp_to_deg=9.9, below='0.375 x (top + horizon)',
                                                note='screen-space in the game; the dome radius is arbitrary'))))
    nodes.append(dict(name='sky_clouds', prims=sky_clouds([eye[0], 0, eye[2]], cloud_y, os.path.join(sd, f'{env.lower()}_sky_day.png')),
                      extras=dict(follow_camera=True, camera_y='rule', ref_eye=eye, game_half_size_m=3 * times.FAR['high'],
                                  game_radius_m=3 * times.FAR['high'],
                                  sky_rule=dict(cloud_y_world_m=cloud_y, fade_dist_m=3 * times.FAR['high'], uv_per_m=0.002,
                                                note='plane at world height cloud_y around the camera; uv from world x, z; '
                                                     'grey = clamp(1 - depth / fade_dist)'))))
    for t in tms:
        if not t['id'].startswith('night'): continue
        sp = t['sun']['sprite']; mpos = np.array(eye) + np.array(sp['pos'])
        for nm, size, png, col in ((f"sky_moon@{t['id']}", sp['size'], 'moonoffroad.png', sp['color']),
                                   (f"sky_moon_halo@{t['id']}", sp['halo']['size'], 'moonhalo.png', sp['halo']['color'])):
            nodes.append(dict(name=nm, prims=sprite_quad(size, os.path.join(sd, png), nm.replace('@', '_at_') if False else nm, col),
                              translation=mpos, extras=dict(follow_camera=True, camera_y='follow', ref_eye=eye, offset=sp['pos'],
                                                            game_half_size_m=round(size / 2, 3))))
    path = os.path.join(OUT, 'models', 'tracks', 'glb', tr['slug'] + '.glb')
    os.makedirs(os.path.dirname(path), exist_ok=True)
    size = glb.write(nodes, path, tr['slug'], animations=anims)
    # sidecar (RIP_SPEC v2)
    matnames = [p['matname'] for p in terr] + [p['matname'] for pr in models.values() if pr for p in pr]
    swaps = snow_swaps(env, tex, matnames, ground={p['matname'] for p in terr})
    for t in tms:
        rainy = t['id'].endswith('_rain')
        snowy = t['id'].endswith('_snow')
        moons = [n for tt in tms if tt['id'].startswith('night') for n in (f"sky_moon@{tt['id']}", f"sky_moon_halo@{tt['id']}")]
        mine = [f"sky_moon@{t['id']}", f"sky_moon_halo@{t['id']}"] if t['id'].startswith('night') else []
        t['show'] = (['rain_only'] if rainy and rain_only else []) + (['puddles'] if pud and not snowy else []) + mine
        t['hide'] = (['rain_only'] if (not rainy and rain_only) else []) + (['puddles'] if pud and snowy else []) + \
                    [n for n in moons if n not in mine]
        if pud or rain_only:
            t['puddle_reflection'] = '../../textures/tracks/puddles/' + {'day': 'puddlereflection', 'sunset': 'puddlereflectionsunset',
                                                                         'night': 'puddlereflectionnight'}[t['id'].split('_')[0]] + '.png'
        if t['id'].endswith('_snow') and swaps: t['texture_swaps'] = swaps
        if wp: t['water'].update(scroll=[0, 0], animation='water_waves', note='opacity not traced (drawn opaque)')
        elif 'water' in t: del t['water']
    side = dict(track=tr['name'], glb=f"glb/{tr['slug']}.glb", units='m', place=env, route=route, default_time='day',
                times=tms, vertex_color_sets=dict(COLOR_0='terrain: .lev shade table (dry day and sunset)',
                                                   COLOR_1='terrain: rain shade 0.6 x shade + 0.4',
                                                   none='night: the game sets the shade table to 1.0'),
                cloud_height_m=cloud_y)
    json.dump(side, open(os.path.join(OUT, 'models', 'tracks', tr['slug'] + '.json'), 'w'), indent=1)
    info = dict(file=tr['slug'], name=tr['name'], env=env, track=tr['track'], ob3=os.path.relpath(tr['ob3'], RAW),
                lev=os.path.relpath(levf, RAW), objects=len(children), puddles=len(pud) + len(rain_only), models=sum(1 for v in models.values() if v),
                missing=missing, size=size, grid=[L['W'], L['H']], extent_m=ext.round(1).tolist(),
                textures=dict(sorted(tex.used.items())), **extras)
    manifest.append(info)
    print(f"  {tr['slug']}: {len(children)} objects, {len(pud)}+{len(rain_only)} puddles, {info['models']} models, {size / 1e6:.1f} MB, "
          f"snow swaps {len(swaps)}, missing {missing}")
    return info, nodes
