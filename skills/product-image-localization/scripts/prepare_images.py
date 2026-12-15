"""Archive source images as JPEG or audit the selected listing gallery."""

import argparse
import hashlib
from io import BytesIO
from pathlib import Path

from PIL import Image, ImageOps


def open_pixels(path):
    with Image.open(path) as image:
        if getattr(image, "n_frames", 1) != 1:
            raise ValueError(f"请人工确认多帧图片的归档方式：{path}")
        return ImageOps.exif_transpose(image).convert("RGBA")


def archive(sources, destination):
    # Ordinals keep input order and distinguish files with identical stems.
    targets = [destination / f"{index:02d}-{path.stem}.jpg"
               for index, path in enumerate(sources, 1)]
    for source, target in zip(sources, targets):
        pixels = open_pixels(source)
        with Image.open(source) as original:
            is_jpeg = original.format == "JPEG"
        if is_jpeg:
            content = source.read_bytes()
        else:
            background = Image.new("RGB", pixels.size, "white")
            background.paste(pixels, mask=pixels.getchannel("A"))
            converted = BytesIO()
            background.save(converted, "JPEG", quality=95, subsampling=0, optimize=True)
            content = converted.getvalue()
        if target.exists():
            if target.read_bytes() != content:
                raise ValueError(f"归档路径已有不同内容：{target}")
        else:
            target.parent.mkdir(parents=True, exist_ok=True)
            pending = target.with_suffix(".jpg.tmp")
            try:
                pending.write_bytes(content)
                pending.replace(target)
            finally:
                pending.unlink(missing_ok=True)
        print(f"{source} -> {target}")


def audit(sources):
    files, pixels = {}, {}
    duplicates = False
    for source in sources:
        with source.open("rb") as handle:
            file_hash = hashlib.file_digest(handle, "sha256").digest()
        image = open_pixels(source)
        pixel_key = (image.size, hashlib.sha256(image.tobytes()).digest())
        match = files.get(file_hash) or pixels.get(pixel_key)
        if match:
            print(f"重复：{source} = {match}")
            duplicates = True
        files.setdefault(file_hash, source)
        pixels.setdefault(pixel_key, source)
    return duplicates


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--jpg-dir", type=Path, help="原图归档位置，留空时查重")
    parser.add_argument("images", nargs="+", type=Path)
    args = parser.parse_args()
    if args.jpg_dir is not None:
        archive(args.images, args.jpg_dir)
    elif audit(args.images):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
