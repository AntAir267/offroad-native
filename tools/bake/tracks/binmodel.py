#!/usr/bin/env python3
"""BS09 binary model -> glTF primitives (same space as the cars: glTF = (-x, y, z) of game space, metres)."""
import numpy as np
import bs09

SCALE = 0.01


def group_matrix(g):
    m = g['matrix']
    R = np.array([m[0:3], m[4:7], m[8:11]], float)
    t = np.array(m[12:15], float)
    return R, t


def faces_by_group(model, lod=0):
    """[(group, container, quad_slice, tri_slice, texname, vertex offset, draw state)] for the object-level faces or
    the given LOD. One entry per draw batch (bs09 batches; a material normally has one); draw state is
    dict(mode, zwrite, kind) from the batch."""
    if model['obj_faces']:
        c = model['obj_faces'][1]; per = [g['ranges'][1:] for g in model['groups']]
    elif model['lods']:
        L = model['lods'][min(lod, len(model['lods']) - 1)]
        c = L['faces'].get(1); per = L['per']
    else:
        return []
    if c is None: return []
    out = []
    batches = c.get('batches') or [dict(mat=gi, kind=0, mode=1, zwrite=True, quads=(qs, qn), tris=(ts, tn))
                                   for gi, (qs, qn, ts, tn) in enumerate(c['ranges'])]
    for b in batches:
        gi = b['mat']
        g = model['groups'][min(gi, len(model['groups']) - 1)]
        (qs, qn), (ts, tn) = b['quads'], b['tris']
        out.append((g, c, slice(qs, qs + qn), slice(ts, ts + tn), c['mats'][gi], per[min(gi, len(per) - 1)][2],
                    dict(mode=b['mode'], zwrite=b['zwrite'], kind=b['kind'])))
    return out


def material_extras(state, has_alpha):
    """RIP_SPEC material extras for one draw batch. The game: no culling anywhere (D3DRS_CULLMODE = NONE at
    0x4ff330 / 0x4ff480 / 0x4f3130), objects lit per vertex by the sun light (FUN_0050c440 area), fogged.
    Blend mode 1 is drawn with SRCALPHA/INVSRCALPHA (FUN_0055ea60 -> FUN_004f26d0(2)); its textures carry no alpha
    except the colour key, which D3D applies as a binary cut-out -> opaque + alpha_cutoff (glTF MASK);
    2 = alpha blend; 3 = ONE/ONE add."""
    mode = state.get('mode', 1)
    blend = 'add' if mode == 3 else ('alpha' if mode == 2 else 'opaque')
    ex = dict(lit='sun', blend=blend, cull='none')
    if has_alpha and blend == 'opaque':      # colour key (first pixel, 5-6-5): a binary cut-out
        ex['alpha_cutoff'] = 0.5
    if not state.get('zwrite', True): ex['zwrite'] = False
    ex['game'] = dict(blend_mode=mode, batch_kind=state.get('kind', 0))
    return ex


def prims(model, texmap, M=None, lod=0, quad_order=(0, 1, 3, 2)):
    """texmap(name) -> (png, rgba, alpha, matname). M: optional 3x4 world matrix (rows R, then t) in game space.
    Returns primitives grouped by texture."""
    groups = {}
    P = model['pos']; N = model['nrm']; pidx = model['pidx']
    for g, c, qs, ts, tex, off, state in faces_by_group(model, lod):
        R, t = group_matrix(g)
        corners = []
        q = c['quad_idx'][qs]; quv = c['quad_uv'][qs]
        for k in range(len(q)):
            o = list(quad_order)
            corners.append((q[k][o] + off, quv[k][o]))
        tq = c['tri_idx'][ts]; tuv = c['tri_uv'][ts]
        for k in range(len(tq)):
            corners.append((tq[k] + off, tuv[k]))
        if not corners: continue
        key = (tex.lower(), state['mode'], state['zwrite'], state['kind'])
        dst = groups.setdefault(key, dict(P=[], N=[], U=[], T=[], state=state))
        for idx, uv in corners:
            base = len(dst['P'])
            pw = P[pidx[idx]] @ R + t
            nw = N[idx] @ R
            if M is not None:
                pw = pw @ M[0] + M[1]; nw = nw @ M[0]
            dst['P'].extend(pw); dst['N'].extend(nw); dst['U'].extend(uv)
            n = len(idx)
            for j in range(1, n - 1):
                dst['T'].append((base, base + j + 1, base + j))     # reversed winding (mirror below)
    out = []
    for key, g in groups.items():
        Pp = np.array(g['P']) * SCALE; Pp[:, 0] *= -1
        Nn = np.array(g['N']); Nn[:, 0] *= -1
        png, rgba, alpha, name = texmap(key[0])
        ex = material_extras(g['state'], alpha in ('MASK', 'BLEND'))
        galpha = 'MASK' if 'alpha_cutoff' in ex else {'opaque': 'OPAQUE'}.get(ex['blend'], 'BLEND')
        out.append(dict(pos=Pp, nrm=Nn, uv=np.array(g['U']) if png else np.zeros((len(Pp), 2)), tri=np.array(g['T']),
                        tex=png, rgba=rgba, alpha=galpha, matname=name, extras=ex, double=True))
    return out
