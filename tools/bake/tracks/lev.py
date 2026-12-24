#!/usr/bin/env python3
"""Readers for Off-Road level files (Levels.mng/<Env>/...).

<Env>.lev ('LEV1', OffRoad.exe 0x4027b0 / 0x402b10):
  header 0x30: 'LEV1', '0', u32 width (x cells), u32 depth (z cells), f32 max height, f32 min height,
               u32 objects offset, u32 S0U offset, u32 0, u32 colour-table offset, u32 cfg offset, u32 end
  width*depth cells of 16 bytes, row by row (z major):
      f32 height, u16 packed normal, u16 flags, u8, u8, u8, u8 texture index, u8 rot, 3 x u8
  'OBJC' object block (same as track_N/<env>.ob3), the S0U text, 256 x 12-byte table, the .cfg text
track_N/<env>.ob3: 'OBJC', u32 count, count x {u32 0x94, char name[64], f32 m[9] (3x3 rows), f32 pos[3], ...}
"""
import os, re, struct
import numpy as np


def read_lev(path):
    d = open(path, 'rb').read()
    magic, ver, W, H, hmax, hmin, o_obj, o_s0u, _, o_tab, o_cfg, end = struct.unpack_from('<4s4sII2f6I', d, 0)
    assert magic == b'LEV1', path
    cells = np.frombuffer(d, np.uint8, W * H * 16, 0x30).reshape(H, W, 16)
    height = cells[..., :4].copy().view(np.float32)[..., 0]
    return dict(W=W, H=H, cells=cells, height=height, hmax=hmax, hmin=hmin, objects=read_objc(d[o_obj:o_s0u]),
                cfg=d[o_cfg:end].decode('latin1'))


def read_objc(d):
    if d[:4] != b'OBJC': return []
    n = struct.unpack_from('<I', d, 4)[0]; p = 8; out = []
    for _ in range(n):
        size = struct.unpack_from('<I', d, p)[0]
        rec = d[p:p + size]
        name = rec[4:68].split(b'\0')[0].decode('latin1')
        m = struct.unpack_from('<9f', rec, 68); pos = struct.unpack_from('<3f', rec, 104)
        tail = rec[116:]
        out.append(dict(name=name, m=m, pos=pos, tail=tail))
        p += size
    return out


def read_ob3(path):
    return read_objc(open(path, 'rb').read())


def read_cfg(text):
    """[Section] -> list of non-empty lines (comments after ';' removed)."""
    sec = {}; cur = None
    for line in text.splitlines():
        line = line.split(';')[0].strip() if not line.startswith(';') else ''
        if not line: continue
        m = re.match(r'\[(.*)\]', line)
        if m: cur = m.group(1); sec[cur] = []; continue
        if cur: sec[cur].append(line)
    return sec
