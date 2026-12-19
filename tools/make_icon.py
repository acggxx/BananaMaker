# -*- coding: utf-8 -*-
"""Generate BananaMaker assets (icon.ico + icon.png). Requires Pillow."""
import os
from PIL import Image, ImageDraw

OUT_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "assets")
S = 1024

img = Image.new("RGBA", (S, S), (0, 0, 0, 0))
d = ImageDraw.Draw(img)
# yellow gradient background
for y in range(S):
    t = y / (S - 1)
    r = int(0xFF + (0xEF - 0xFF) * t)
    g = int(0xE0 + (0xA3 - 0xE0) * t)
    b = int(0x6B + (0x14 - 0x6B) * t)
    d.line([(0, y), (S, y)], fill=(r, g, b, 255))
mask = Image.new("L", (S, S), 0)
ImageDraw.Draw(mask).rounded_rectangle([20, 20, S - 20, S - 20], radius=225, fill=255)
img.putalpha(mask)
d = ImageDraw.Draw(img)

DARK = (42, 32, 4, 255)
LIGHT = (255, 249, 226, 255)

# TF card silhouette (tilted feel: notched top-left corner)
card = [(250, 250), (690, 250), (790, 350), (790, 800), (250, 800)]
d.polygon(card, fill=LIGHT)
# contacts strip
d.rounded_rectangle([330, 320, 710, 400], radius=26, fill=(240, 165, 20, 255))
for x in (370, 470, 570, 660):
    d.rounded_rectangle([x - 22, 345, x + 22, 455], radius=14, fill=(240, 165, 20, 255))
# lightning bolt on the card
bolt = [(560, 380), (390, 610), (500, 610), (445, 800), (650, 545), (535, 545), (625, 380)]
d.polygon(bolt, fill=DARK)

sizes = [(256, 256), (128, 128), (64, 64), (48, 48), (32, 32), (16, 16)]
small = img.resize((256, 256), Image.Resampling.LANCZOS)
small.save(os.path.join(OUT_DIR, "icon.ico"), format="ICO", sizes=[(s, s) for s, _ in sizes])
img.resize((256, 256), Image.Resampling.LANCZOS).save(os.path.join(OUT_DIR, "icon.png"))
print("written:", OUT_DIR)
