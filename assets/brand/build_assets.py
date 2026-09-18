"""Export platform sizes and safe padding from the generated brand masters."""
from pathlib import Path
from PIL import Image

ROOT = Path(__file__).resolve().parents[1] / 'images'
master = Image.open(ROOT / 'brand-icon-master.png').convert('RGB')
master.resize((1024, 1024), Image.Resampling.LANCZOS).save(ROOT / 'brand-app-icon.png')
master.resize((64, 64), Image.Resampling.LANCZOS).save(ROOT / 'brand-favicon.png')
mark = Image.open(ROOT / 'brand-mark-transparent.png').convert('RGBA')
alpha = mark.getchannel('A')
if alpha.getextrema()[0] == 255:
    raise ValueError('Brand mark must have real transparency')
mark = mark.crop(alpha.getbbox())

def padded(name, size, artwork_size, monochrome=False):
    artwork = mark.copy()
    artwork.thumbnail((artwork_size, artwork_size), Image.Resampling.LANCZOS)
    if monochrome:
        white = Image.new('RGBA', artwork.size, 'white')
        white.putalpha(artwork.getchannel('A'))
        artwork = white
    canvas = Image.new('RGBA', (size, size), (0, 0, 0, 0))
    canvas.alpha_composite(artwork, ((size-artwork.width)//2, (size-artwork.height)//2))
    canvas.save(ROOT / name)

padded('brand-adaptive-foreground.png', 1080, 600)
padded('brand-adaptive-monochrome.png', 1080, 600, True)
padded('brand-splash.png', 1024, 720)
padded('brand-mark.png', 256, 224)
print('Exported app icon, favicon, adaptive layers, splash and reusable mark.')
