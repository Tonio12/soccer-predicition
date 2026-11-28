"""Export every icon from the one logo master (`logo-source.png`, dark blue + amber on white).

Run: python3 assets/brand/build_logo_assets.py
The background is removed by unmixing each pixel against the logo's three flat colours, so
edges stay clean and no white halo is left on dark surfaces.
"""
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

BRAND = Path(__file__).resolve().parent
ROOT = BRAND.parent / 'images'
PUBLIC = BRAND.parents[1] / 'public'
PUBLIC.mkdir(exist_ok=True)

BLUE, AMBER, GRAY = (8, 80, 138), (250, 172, 34), (64, 64, 66)
WHITE = (255, 255, 255)


def transparent_logo() -> Image.Image:
    rgb = np.asarray(Image.open(BRAND / 'logo-source.png').convert('RGB')).astype(float)
    away = 255.0 - rgb  # distance from white, per channel
    best_alpha = np.zeros(rgb.shape[:2])
    best_residual = np.full(rgb.shape[:2], np.inf)
    out = np.zeros(rgb.shape, dtype=float)
    for colour in (BLUE, AMBER, GRAY):
        direction = 255.0 - np.array(colour, dtype=float)
        t = np.clip((away @ direction) / (direction @ direction), 0, 1)
        residual = np.linalg.norm(away - t[..., None] * direction, axis=-1)
        better = residual < best_residual
        best_residual = np.where(better, residual, best_residual)
        best_alpha = np.where(better, t, best_alpha)
        out[better] = colour
    best_alpha[best_alpha < 0.04] = 0  # kill near-white speckle
    rgba = np.dstack([out, best_alpha * 255]).astype(np.uint8)
    image = Image.fromarray(rgba, 'RGBA')
    return image.crop(image.getchannel('A').getbbox())


MARK = transparent_logo()


def placed(size, fraction, background=None, mark=MARK):
    """The mark centred on a size x size canvas, covering `fraction` of its longer side."""
    art = mark.copy()
    art.thumbnail((round(size * fraction),) * 2, Image.Resampling.LANCZOS)
    canvas = Image.new('RGBA', (size, size), background or (0, 0, 0, 0))
    canvas.alpha_composite(art, ((size - art.width) // 2, (size - art.height) // 2))
    return canvas


def tile(size, fraction, radius):
    """Opaque white rounded tile, so the dark-blue mark stays readable on dark browser tabs."""
    base = placed(size, fraction, WHITE + (255,))
    mask = Image.new('L', (size, size), 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, size - 1, size - 1), round(size * radius), fill=255)
    base.putalpha(mask)
    return base


def silhouette(mark):
    flat = Image.new('RGBA', mark.size, WHITE + (255,))
    flat.putalpha(mark.getchannel('A'))
    return flat


# Native app icons (the OS applies its own corner mask; iOS needs an opaque square).
placed(1024, 0.74, WHITE + (255,)).convert('RGB').save(ROOT / 'brand-app-icon.png')
placed(1024, 0.74, WHITE + (255,)).convert('RGB').save(ROOT / 'icon.png')
placed(512, 0.74, WHITE + (255,)).convert('RGB').save(ROOT / 'brand-logo.png')
MARK.save(ROOT / 'brand-mark.png')

# Android adaptive icon: foreground inside the 66% safe zone, flat white back, white silhouette.
placed(1080, 0.56).save(ROOT / 'android-icon-foreground.png')
Image.new('RGBA', (1080, 1080), WHITE + (255,)).save(ROOT / 'android-icon-background.png')
placed(1080, 0.56, mark=silhouette(MARK)).save(ROOT / 'android-icon-monochrome.png')

# Splash: the mark alone on the splash background colour set in app.json.
placed(1024, 0.55).save(ROOT / 'splash-icon.png')

# Web.
favicon = tile(256, 0.80, 0.22)
favicon.resize((64, 64), Image.Resampling.LANCZOS).save(ROOT / 'brand-favicon.png')
favicon.resize((48, 48), Image.Resampling.LANCZOS).save(ROOT / 'favicon.png')
favicon.save(PUBLIC / 'favicon.ico', sizes=[(16, 16), (32, 32), (48, 48)])
favicon.resize((32, 32), Image.Resampling.LANCZOS).save(PUBLIC / 'favicon-32x32.png')
favicon.resize((16, 16), Image.Resampling.LANCZOS).save(PUBLIC / 'favicon-16x16.png')
placed(180, 0.74, WHITE + (255,)).convert('RGB').save(PUBLIC / 'apple-touch-icon.png')
placed(192, 0.74, WHITE + (255,)).convert('RGB').save(PUBLIC / 'icon-192.png')
placed(512, 0.74, WHITE + (255,)).convert('RGB').save(PUBLIC / 'icon-512.png')
placed(512, 0.56, WHITE + (255,)).convert('RGB').save(PUBLIC / 'icon-maskable-512.png')
print('Exported app icon, adaptive layers, splash, favicons, apple-touch-icon and PWA icons.')
