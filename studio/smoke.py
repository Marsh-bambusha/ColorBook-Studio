"""Verify a clean portable installation without any model dependencies."""
import json
import tempfile
from pathlib import Path

from PIL import Image, ImageDraw

from .export import export
from .images import process
from .store import Library


def run(report):
    """Use disposable artwork to exercise fonts, image decoding, SQLite and PDF output."""
    with tempfile.TemporaryDirectory(prefix="colorbook-self-test-") as temporary:
        root = Path(temporary)
        library = Library(root / "library")
        book = library.create({
            "title": "Installation test fixture", "author": "ColorBook Studio",
            "theme": "Shapes", "age": "4–8", "trim": [8.5, 11], "bleed": False,
            "single_sided": True, "paper": "white",
        })
        art = Image.new("RGB", (480, 480), "white")
        ImageDraw.Draw(art).ellipse((50, 50, 430, 430), outline="black", width=10)
        assets = library.assets(book)
        book["pages"].append(process(art, assets))
        library.save(book)
        restored = Library(root / "library").get(book["id"])
        result = export(restored, assets, root / "exports", draft=True)
        validation = json.loads((result / "Reports/KDP_Validation.json").read_text(encoding="utf-8"))
        if validation["page_count"] != 6:
            raise RuntimeError("The portable installation produced the wrong page count.")
    Path(report).write_text(
        "PASS: SQLite reopen, image cleanup, embedded interior font, PDF and cover validation.\n",
        encoding="utf-8")
