"""Usage: python scripts/make_logo.py /path/to/logo-file
Builds static/img/logo.png and favicon.png (circular) from a logo that sits on a white background."""
import shutil
import sys
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw

if len(sys.argv) != 2:
    sys.exit("Usage: python scripts/make_logo.py /path/to/logo-file")

source = Path(sys.argv[1]).expanduser()
out_dir = Path("static/img")
out_dir.mkdir(parents=True, exist_ok=True)

original = out_dir / f"logo-original{source.suffix.lower()}"
if source.resolve() != original.resolve():
    shutil.copy(source, original)

src = Image.open(original).convert("RGB")
white = Image.new("RGB", src.size, (255, 255, 255))
mask = ImageChops.difference(src, white).convert("L").point(lambda p: 255 if p > 40 else 0)
box = mask.getbbox()
print("Source size:", src.size, "| logo area:", box)

# Crop exactly to the logo, then stretch to a square. A logo that is a few pixels
# wider than it is tall becomes a true circle without cutting the edge or adding borders.
logo = src.crop(box)


def circular(size, out):
    im = logo.resize((size, size), Image.LANCZOS).convert("RGBA")
    m = Image.new("L", (size * 4, size * 4), 0)
    ImageDraw.Draw(m).ellipse((0, 0, size * 4 - 1, size * 4 - 1), fill=255)
    im.putalpha(m.resize((size, size), Image.LANCZOS))
    im.save(out, optimize=True)


circular(256, out_dir / "logo.png")
circular(64, out_dir / "favicon.png")
print("Built", out_dir / "logo.png", "and", out_dir / "favicon.png")
