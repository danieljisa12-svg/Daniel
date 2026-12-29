"""Genera el icono del programa (amarillo y negro, «HJ») en packaging/icono.ico."""
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

out = Path(__file__).with_name("icono.ico")
img = Image.new("RGBA", (256, 256), (0, 0, 0, 0))
d = ImageDraw.Draw(img)
d.rounded_rectangle((8, 8, 248, 248), radius=44, fill="#111111")
d.rounded_rectangle((24, 24, 232, 232), radius=32, fill="#FFD200")
font = None
for name in ("arialbd.ttf", "DejaVuSans-Bold.ttf", "Arial Bold.ttf"):
    try:
        font = ImageFont.truetype(name, 120)
        break
    except OSError:
        continue
font = font or ImageFont.load_default()
box = d.textbbox((0, 0), "HJ", font=font)
w, h = box[2] - box[0], box[3] - box[1]
d.text(((256 - w) / 2 - box[0], (256 - h) / 2 - box[1] - 6), "HJ", font=font, fill="#111111")
d.rectangle((60, 196, 196, 208), fill="#111111")
img.save(out, sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
print(out)
