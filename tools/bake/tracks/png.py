"""A game texture as a PNG (from the car rip's exporter)."""
import numpy as np
from PIL import Image


def save_png(src, out, key='first565'):
    """Write a game texture as PNG. key: 'first565' = the game's colour key (pixels whose 5-6-5 value equals the
    first pixel's become transparent: FUN_00558880 SetColorKey(DDCKEY_SRCBLT) on textures loaded while the texture
    manager's key flag (+4) is set, i.e. object textures; FUN_0054e370 clears it for the ground and sea),
    'magenta' = the old rule (pink only), None = no key. A TGA's own alpha is kept."""
    src_im = Image.open(src)
    has_alpha = src_im.mode in ('RGBA', 'LA') or 'transparency' in src_im.info     # TGA with its own alpha
    im = src_im.convert('RGBA' if has_alpha else 'RGB')
    a = np.asarray(im)
    if key == 'first565':
        q = a[..., :3].astype(int) >> np.array([3, 2, 3]); p = q[0, 0]
        k = (q == p).all(-1)
    elif key == 'magenta':
        k = (a[..., 0] > 240) & (a[..., 1] < 16) & (a[..., 2] > 240)
    else:
        k = np.zeros(a.shape[:2], bool)
    if k.any() or has_alpha:
        alpha = a[..., 3] if has_alpha else np.full(a.shape[:2], 255, np.uint8)
        rgba = np.dstack([a[..., :3], np.where(k, 0, alpha).astype(np.uint8)])
        rgba[k, :3] = 0
        im = Image.fromarray(rgba, 'RGBA')
    im.save(out, optimize=True)
