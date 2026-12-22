"""Draw the MeshCore Messenger brand icon: a chat bubble with mesh radio waves.

Run: uv run --with pillow python tools/make_icon.py
Writes custom_components/meshcore_messenger/brand/icon.png (256) and icon@2x.png (512).
"""
from pathlib import Path

from PIL import Image, ImageDraw

S = 2048
OUT = Path(__file__).resolve().parent.parent / "custom_components" / "meshcore_messenger" / "brand"


def lerp(a, b, t):
    return tuple(int(a[i] + (b[i] - a[i]) * t) for i in range(len(a)))


def vgrad(top, bottom):
    g = Image.new("RGBA", (S, S))
    d = ImageDraw.Draw(g)
    for y in range(S):
        d.line([(0, y), (S, y)], fill=lerp(top, bottom, y / (S - 1)))
    return g


img = Image.new("RGBA", (S, S), (0, 0, 0, 0))

# bubble (rounded rectangle + tail), indigo gradient
mask = Image.new("L", (S, S), 0)
m = ImageDraw.Draw(mask)
box = [int(S * 0.10), int(S * 0.30), int(S * 0.78), int(S * 0.80)]
m.rounded_rectangle(box, radius=int(S * 0.13), fill=255)
m.polygon([(S * 0.20, S * 0.74), (S * 0.36, S * 0.78), (S * 0.15, S * 0.93)], fill=255)
img.paste(vgrad((132, 142, 236, 255), (80, 88, 196, 255)), (0, 0), mask)

d = ImageDraw.Draw(img)
# three dots = message
for x in (0.28, 0.44, 0.60):
    r = S * 0.045
    cx, cy = S * x, S * 0.55
    d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=(255, 255, 255, 255))

# radio waves from the top-right corner (mesh radio)
cx, cy = S * 0.80, S * 0.27
d.ellipse([cx - S * 0.05, cy - S * 0.05, cx + S * 0.05, cy + S * 0.05], fill=(77, 182, 172, 255))
for i, rad in enumerate((0.13, 0.21)):
    w = int(S * 0.035)
    col = (77, 182, 172, 255 - i * 60)
    r = S * rad
    d.arc([cx - r, cy - r, cx + r, cy + r], start=-80, end=10, fill=col, width=w)

OUT.mkdir(parents=True, exist_ok=True)
img.resize((256, 256), Image.LANCZOS).save(OUT / "icon.png")
img.resize((512, 512), Image.LANCZOS).save(OUT / "icon@2x.png")
print("wrote", OUT)
