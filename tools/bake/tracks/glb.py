#!/usr/bin/env python3
"""Minimal binary glTF 2.0 writer for the Off-Road exports.

A model is a list of nodes: dict(name, prims=[dict(pos, nrm, uv|None, tri, tex|None, rgba, ...)],
translation?, matrix? (16 floats, column-major), children?, mesh_key? (nodes with the same key share one mesh)).
Primitive extras: mode (4 triangles, 2 line loop, 3 line strip), color (COLOR_0), unlit, double, alpha.
Positions/normals/uvs/triangles are already in glTF space (Y up, metres, CCW front faces, V down).
Textures are PNG files (paths); each distinct path is embedded once.
"""
import io, json, struct
import numpy as np
from PIL import Image

_png_cache = {}

def _png(path):
    if path not in _png_cache:
        im = Image.open(path)
        im = im.convert('RGBA') if im.mode in ('RGBA', 'LA', 'PA') or 'transparency' in im.info else im.convert('RGB')
        b = io.BytesIO(); im.save(b, 'PNG', optimize=True); _png_cache[path] = b.getvalue()
    return _png_cache[path]

def write(nodes, path, name='model', generator='Off-Road: Redneck Racing track converter', animations=None):
    blob = bytearray(); views = []; accessors = []; images = []; textures = []; materials = []
    meshes = []; tex_index = {}; mat_index = {}

    def add_view(data, target=None):
        while len(blob) % 4: blob.append(0)
        v = dict(buffer=0, byteOffset=len(blob), byteLength=len(data))
        if target: v['target'] = target
        views.append(v); blob.extend(data); return len(views) - 1

    def add_acc(arr, ctype, typ, target, minmax=False):
        a = dict(bufferView=add_view(arr.tobytes(), target), componentType=ctype, count=len(arr), type=typ)
        if minmax: a.update(min=arr.min(0).tolist(), max=arr.max(0).tolist())
        accessors.append(a); return len(accessors) - 1

    used_ext = set(); mat_names = set()

    def material(tex, rgba, alpha, matname, unlit=False, double=False, extras=None):
        key = (tex, tuple(round(c, 4) for c in rgba), alpha, unlit, double, json.dumps(extras, sort_keys=True), matname)
        if key in mat_index: return mat_index[key]
        if matname in mat_names:             # material names are unique per file (RIP_SPEC): add the blend, then a number
            base = matname + ('_' + extras['blend'] if extras and extras.get('blend') else '')
            matname = base; k = 2
            while matname in mat_names: matname = f'{base}_{k}'; k += 1
        mat_names.add(matname)
        m = dict(name=matname, pbrMetallicRoughness=dict(baseColorFactor=list(rgba), metallicFactor=0.0, roughnessFactor=0.6))
        if alpha == 'MASK': m.update(alphaMode='MASK', alphaCutoff=0.5, doubleSided=True)
        elif alpha == 'BLEND': m.update(alphaMode='BLEND', doubleSided=True)
        if double: m['doubleSided'] = True
        if extras: m['extras'] = extras
        if unlit:
            m['extensions'] = {'KHR_materials_unlit': {}}; used_ext.add('KHR_materials_unlit')
        if tex:
            if tex not in tex_index:
                images.append(dict(bufferView=add_view(_png(tex)), mimeType='image/png',
                                   name=tex.rsplit('/', 1)[-1].rsplit('.', 1)[0]))
                textures.append(dict(source=len(images) - 1, sampler=0))
                tex_index[tex] = len(textures) - 1
            m['pbrMetallicRoughness']['baseColorTexture'] = dict(index=tex_index[tex])
        materials.append(m); mat_index[key] = len(materials) - 1
        return mat_index[key]

    mesh_cache = {}

    def make_mesh(name, plist):
        prims = []
        for p in plist:
            P = np.asarray(p['pos'], np.float32)
            attrs = dict(POSITION=add_acc(P, 5126, 'VEC3', 34962, True))
            if p.get('nrm') is not None:
                N = np.asarray(p['nrm'], np.float32)
                N = (N / np.maximum(np.linalg.norm(N, axis=1, keepdims=True), 1e-9)).astype(np.float32)
                attrs['NORMAL'] = add_acc(N, 5126, 'VEC3', 34962)
            if p.get('uv') is not None:
                attrs['TEXCOORD_0'] = add_acc(np.asarray(p['uv'], np.float32), 5126, 'VEC2', 34962)
            cols = p.get('colors') or ([p['color']] if p.get('color') is not None else [])
            for ci, C in enumerate(cols):
                C = np.asarray(C)
                if C.dtype == np.uint8:          # normalized unsigned bytes (game 0..1 values x 255)
                    a = add_acc(C, 5121, 'VEC4' if C.shape[1] == 4 else 'VEC3', 34962)
                    accessors[a]['normalized'] = True
                else:
                    a = add_acc(C.astype(np.float32), 5126, 'VEC4' if C.shape[1] == 4 else 'VEC3', 34962)
                attrs[f'COLOR_{ci}'] = a
            for an, arr in (p.get('attrs') or {}).items():          # custom attributes (e.g. _SKYMIX)
                A = np.asarray(arr, np.float32)
                attrs[an] = add_acc(A, 5126, {1: 'SCALAR', 2: 'VEC2', 3: 'VEC3', 4: 'VEC4'}[A.shape[1] if A.ndim > 1 else 1], 34962)
            mi = material(p.get('tex'), p.get('rgba', (1, 1, 1, 1)), p.get('alpha', 'OPAQUE'), p.get('matname', 'material'),
                          p.get('unlit', False), p.get('double', False), p.get('extras'))
            pr = dict(attributes=attrs, material=mi)
            if p.get('targets'):
                pr['targets'] = [{'POSITION': add_acc(np.asarray(tg, np.float32), 5126, 'VEC3', 34962, True)} for tg in p['targets']]
            mode = p.get('mode', 4)
            if mode != 4: pr['mode'] = mode
            if p.get('tri') is not None:
                T = np.asarray(p['tri'])
                idx = T.astype(np.uint16 if len(P) < 65536 else np.uint32).ravel()
                pr['indices'] = add_acc(idx, 5123 if idx.dtype == np.uint16 else 5125, 'SCALAR', 34963)
            prims.append(pr)
        mesh = dict(name=name, primitives=prims)
        nt = max((len(p.get('targets') or []) for p in plist), default=0)
        if nt: mesh['weights'] = [0.0] * nt
        meshes.append(mesh)
        return len(meshes) - 1

    allnodes = [None]

    def add_node(nd):
        g = dict(name=nd['name'])
        k = len(allnodes); allnodes.append(g)
        key = nd.get('mesh_key')
        if key is not None and key in mesh_cache:
            g['mesh'] = mesh_cache[key]
        elif nd.get('prims'):
            g['mesh'] = make_mesh(nd.get('mesh_name', nd['name']), nd['prims'])
            if key is not None: mesh_cache[key] = g['mesh']
        if nd.get('matrix') is not None: g['matrix'] = [float(x) for x in nd['matrix']]
        if nd.get('translation') is not None: g['translation'] = [float(x) for x in nd['translation']]
        if nd.get('extras'): g['extras'] = nd['extras']
        if nd.get('children'):
            g['children'] = [add_node(c) for c in nd['children']]
        return k

    top = [add_node(nd) for nd in nodes]
    allnodes[0] = dict(name=name, children=top)
    gltf = dict(asset=dict(version='2.0', generator=generator), scene=0, scenes=[dict(name=name, nodes=[0])],
                nodes=allnodes, meshes=meshes, accessors=accessors, bufferViews=views,
                buffers=[dict(byteLength=0)], materials=materials)
    if used_ext: gltf['extensionsUsed'] = sorted(used_ext)
    if animations:      # [{name, node (node name), times [s], weights (len(times) x n)}]
        byname = {n['name']: i for i, n in enumerate(allnodes) if n}
        anims = []
        for an in animations:
            t = np.asarray(an['times'], np.float32); w = np.asarray(an['weights'], np.float32).ravel()
            ia = add_acc(t.reshape(-1, 1), 5126, 'SCALAR', None); accessors[ia]['min'] = [float(t.min())]; accessors[ia]['max'] = [float(t.max())]
            accessors[ia]['type'] = 'SCALAR'
            ib = add_acc(w.reshape(-1, 1), 5126, 'SCALAR', None)
            anims.append(dict(name=an['name'], samplers=[dict(input=ia, output=ib, interpolation='LINEAR')],
                              channels=[dict(sampler=0, target=dict(node=byname[an['node']], path='weights'))]))
        gltf['animations'] = anims
    while len(blob) % 4: blob.append(0)
    gltf['buffers'][0]['byteLength'] = len(blob)
    if images:
        gltf.update(images=images, textures=textures,
                    samplers=[dict(magFilter=9729, minFilter=9987, wrapS=10497, wrapT=10497)])
    js = json.dumps(gltf, separators=(',', ':')).encode()
    js += b' ' * (-len(js) % 4)
    out = struct.pack('<III', 0x46546C67, 2, 12 + 8 + len(js) + 8 + len(blob))
    out += struct.pack('<II', len(js), 0x4E4F534A) + js + struct.pack('<II', len(blob), 0x004E4942) + bytes(blob)
    with open(path, 'wb') as f: f.write(out)
    return len(out)
