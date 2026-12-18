from pathlib import Path
from uuid import uuid4

from PIL import Image, ImageChops, ImageFilter, ImageOps


def read_image(source):
    with Image.open(source, formats=("PNG", "JPEG", "WEBP", "TIFF", "BMP")) as image:
        if image.width * image.height > 24_000_000:
            raise ValueError("Image exceeds the 24 megapixel import limit.")
        rgba = ImageOps.exif_transpose(image).convert("RGBA")
        background = Image.new("RGBA", rgba.size, "white")
        return Image.alpha_composite(background, rgba).convert("RGB")


def difference_hash(image):
    pixels = list(image.convert("L").resize((9, 8), Image.Resampling.LANCZOS).get_flattened_data())
    value = 0
    for y in range(8):
        for x in range(8):
            index = y * 9 + x
            value = (value << 1) | (pixels[index] > pixels[index + 1])
    return value


def process(image, folder, prior=(), threshold=155, thickness=0, original=None):
    grey = image.convert("L")
    histogram = grey.histogram()
    total = image.width * image.height
    cleaned = grey.filter(ImageFilter.MedianFilter(3))
    binary = cleaned.point(lambda value: 0 if value < threshold else 255)
    if thickness:
        binary = binary.filter(ImageFilter.MinFilter(3) if thickness > 0 else ImageFilter.MaxFilter(3))
    box = ImageChops.invert(binary).getbbox()
    ink = binary.histogram()[0] / total
    warnings = []
    if ink < 0.002:
        warnings.append("Blank or nearly blank")
    if ink > 0.27:
        warnings.append("Heavy ink coverage")
    if sum(histogram[32:224]) / total > 0.15:
        warnings.append("Substantial grey in original")
    if box:
        left, top, right, bottom = box
        if min(left, top, image.width - right, image.height - bottom) < 3:
            warnings.append("Artwork touches an edge")
        binary = binary.crop(box)
    native = binary.size
    binary.thumbnail((3000, 3000), Image.Resampling.LANCZOS)
    if max(binary.size) < 1800:
        factor = 1800 / max(binary.size)
        binary = binary.resize(tuple(max(1, round(side * factor)) for side in binary.size),
                               Image.Resampling.LANCZOS)
    binary = binary.point(lambda value: 255 if value >= 128 else 0, mode="1")
    signature = difference_hash(binary)
    if any((signature ^ int(other)).bit_count() <= 5 for other in prior):
        warnings.append("Possible duplicate")
    key = uuid4().hex
    original = original or f"{key}-original.png"
    if not (folder / original).exists():
        image.save(folder / original)
    processed = f"{key}-processed.png"
    binary.save(folder / processed, dpi=(300, 300))
    return {"original": original, "processed": processed, "warnings": warnings,
            "hash": signature, "native": native, "approved": False,
            "quality_score": max(0, 100 - sum({
                "Blank or nearly blank": 65, "Heavy ink coverage": 25,
                "Substantial grey in original": 15, "Artwork touches an edge": 30,
                "Possible duplicate": 35,
            }[warning] for warning in warnings)),
            "threshold": threshold, "thickness": thickness}
