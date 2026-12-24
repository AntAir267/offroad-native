#!/usr/bin/env python3
"""Reader for Off-Road's binary models, ObjectBin/*.bin_n (and _b/_c/_m), magic 'BS09'.

Layout (from OffRoad.exe 0x409700 -> 0x516490 / 0x528c70 / 0x5161d0 / 0x515fa0 / 0x55e840 / 0x55d1f0):
  'BS09', u32 0
  u32 len, source path (len+1 bytes)
  u32 npos,  npos  x {f32 x, y, z, w}            positions, game space (x right, y up, z forward), group-local
  u32 nvtx, u32, u32, nvtx x {f32 nx, ny, nz, w; u32 pos index}   render vertices (normal + position)
  u32 ngroups, u32 nmorph, 256 bytes, 256 bytes, u32, 7 x vec4 (bounds etc.), u32
  3 x u32 flags (+ a face container for each set flag; flag 1 = textured faces)   [object-level faces]
  ngroups x group: u32 len, name, u32 index, 17 f32 (3x4 matrix rows + extra), 5 x u32,
                   u32 len, texture name, u32 flag (+ nmorph x 0x44), u32 n, n x 0x48
  u32 nlod, nlod x lod: u32, ngroups x 16 bytes, 3 x u32 flags (+ containers)
  ... (sprite/light/collision blocks, not needed here)
Face container: u32 nmat, u32, u32 nquad, u32, u32 ntri, nmat x 16 (quadStart, quadCount, triStart, triCount),
  ntri x 0x2c  {u16 a, b, c, pad; 3 x (u, v); f32, f32, u32}
  nquad x 0x34 {u16 a, b, c, d; 4 x (u, v); f32, f32, u32}     (quad in strip order a, b, d, c)
  nmat x {u32 len, texture name, u32 n, n x 0x1c draw batches: u8 kind, pad, u32 blend mode (FUN_004f26d0:
          1 normal, drawn SRCALPHA/INVSRCALPHA by FUN_0055ea60; 2 alpha blend; 3 ONE/ONE add), u8 z-write (D3DRS 0xe,
          FUN_004f3040), pad, u32 first quad, u32 quads, u32 first tri, u32 tris}
Indices point into the render-vertex table.
"""
import struct
import numpy as np


class Reader:
    def __init__(self, data):
        self.d = data; self.p = 0

    def u32(self):
        v = struct.unpack_from('<I', self.d, self.p)[0]; self.p += 4; return v

    def raw(self, n):
        v = self.d[self.p:self.p + n]; self.p += n; return v

    def s(self):
        n = self.u32()
        return self.raw(n + 1).split(b'\0')[0].decode('latin1') if n else ''


def read_container(r):
    nmat = r.u32(); _ = r.u32(); nquad = r.u32(); _ = r.u32(); ntri = r.u32()
    ranges = [struct.unpack('<4I', r.raw(16)) for _ in range(nmat)]
    tris = np.frombuffer(r.raw(ntri * 0x2c), np.uint8).reshape(ntri, 0x2c) if ntri else np.zeros((0, 0x2c), np.uint8)
    quads = np.frombuffer(r.raw(nquad * 0x34), np.uint8).reshape(nquad, 0x34) if nquad else np.zeros((0, 0x34), np.uint8)
    mats = []; batches = []
    for mi in range(nmat):
        tex = r.s(); n = r.u32()
        for _ in range(n):
            b = r.raw(0x1c)
            kind, mode, zw = b[0], struct.unpack_from('<I', b, 4)[0], b[8]
            qs, qn, ts, tn = struct.unpack_from('<4I', b, 12)
            batches.append(dict(mat=mi, kind=kind, mode=mode, zwrite=bool(zw), quads=(qs, qn), tris=(ts, tn)))
        mats.append(tex)
    ti = tris[:, :6].copy().view(np.uint16).reshape(-1, 3).astype(int)
    tuv = tris[:, 8:32].copy().view(np.float32).reshape(-1, 3, 2)
    qi = quads[:, :8].copy().view(np.uint16).reshape(-1, 4).astype(int)
    quv = quads[:, 8:40].copy().view(np.float32).reshape(-1, 4, 2)
    return dict(ranges=ranges, mats=mats, batches=batches, tri_idx=ti, tri_uv=tuv, quad_idx=qi, quad_uv=quv)


def read_flags_containers(r):
    flags = [r.u32() for _ in range(3)]
    out = {}
    for k, f in enumerate(flags):
        if f:
            if k != 1:
                raise ValueError(f'container type {k} not supported')
            out[k] = read_container(r)
    return out


def load(path):
    d = open(path, 'rb').read()
    r = Reader(d)
    assert r.raw(4) == b'BS09', path
    r.u32()
    src = r.s()
    npos = r.u32()
    pos = np.frombuffer(r.raw(npos * 16), np.float32).reshape(npos, 4)[:, :3].astype(float)
    nvtx = r.u32(); r.u32(); r.u32()
    vt = np.frombuffer(r.raw(nvtx * 20), np.uint8).reshape(nvtx, 20)
    nrm = vt[:, :16].copy().view(np.float32).reshape(nvtx, 4)[:, :3].astype(float)
    pidx = vt[:, 16:20].copy().view(np.uint32).ravel().astype(int)
    ng = r.u32(); nmorph = r.u32()
    r.raw(512); r.u32()
    bounds = [struct.unpack('<4f', r.raw(16)) for _ in range(7)]
    r.u32()
    obj_faces = read_flags_containers(r)
    groups = []
    for _ in range(ng):
        name = r.s(); idx = r.u32()
        m = struct.unpack('<17f', r.raw(0x44))
        five = struct.unpack('<5I', r.raw(20))
        tex = r.s()
        groups.append(dict(name=name, index=idx, matrix=m, ranges=five, tex=tex))
        if r.u32():
            if r.p + nmorph * 0x44 > len(d):        # animated (morph) models: rest of the layout differs
                return dict(src=src, pos=pos, nrm=nrm, pidx=pidx, groups=groups, obj_faces=obj_faces, lods=[],
                            bounds=bounds, end=r.p, size=len(d), morph=True)
            r.raw(nmorph * 0x44)
        n = r.u32(); r.raw(n * 0x48)
    nlod = r.u32()
    lods = []
    for _ in range(nlod):
        r.u32()
        per = [struct.unpack('<4I', r.raw(16)) for _ in range(ng)]
        lods.append(dict(per=per, faces=read_flags_containers(r)))
    return dict(src=src, pos=pos, nrm=nrm, pidx=pidx, groups=groups, obj_faces=obj_faces, lods=lods,
                bounds=bounds, end=r.p, size=len(d))


if __name__ == '__main__':
    import sys
    for p in sys.argv[1:]:
        m = load(p)
        print(p, m['src'], 'pos', len(m['pos']), 'vtx', len(m['nrm']), 'groups', [(g['name'], g['tex']) for g in m['groups']],
              'objfaces', {k: (len(v['quad_idx']), len(v['tri_idx']), v['mats']) for k, v in m['obj_faces'].items()},
              'lods', [{k: (len(v['quad_idx']), len(v['tri_idx']), v['mats']) for k, v in l['faces'].items()} for l in m['lods']],
              'end', m['end'], m['size'])
