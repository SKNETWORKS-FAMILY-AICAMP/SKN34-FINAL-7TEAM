"""Build kiosk card thumbnails from the indexed local menu photos."""

import argparse
import json
import re
from pathlib import Path

from PIL import Image, ImageOps

CARD_SIZE = (320, 320)


def build_thumbnails(images: Path, output: Path) -> int:
    index = json.loads((images / "index.json").read_text(encoding="utf-8"))
    if not isinstance(index, dict) or not index:
        raise ValueError("The menu image index must be a nonempty object.")

    output.mkdir(parents=True, exist_ok=True)
    for menu_id, filename in index.items():
        if not re.fullmatch(r"[0-9a-f]{20}", menu_id) or filename not in {
            f"{menu_id}.png", f"{menu_id}.jpg", f"{menu_id}.webp", f"{menu_id}.gif",
        }:
            raise ValueError(f"Invalid image index entry: {menu_id!r}")

        source = images / filename
        if source.is_symlink() or not source.is_file():
            raise ValueError(f"Missing indexed image: {filename}")
        with Image.open(source) as original:
            picture = ImageOps.exif_transpose(original)
            image_mode = "RGBA" if picture.has_transparency_data else "RGB"
            picture = picture.convert(image_mode)
            picture.thumbnail(CARD_SIZE, Image.Resampling.LANCZOS)
            picture.save(output / f"{menu_id}.webp", "WEBP", quality=83, method=6)
    return len(index)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--images", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    print(f"Created {build_thumbnails(args.images, args.output)} menu thumbnails.")
