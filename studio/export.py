import html
import json
import re
import shutil
import tempfile
from datetime import date
from pathlib import Path
from uuid import uuid4

import reportlab
from PIL import Image, ImageDraw, ImageFont, ImageOps
from pypdf import PdfReader
from reportlab.lib.utils import ImageReader
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen.canvas import Canvas

from .publishing import RULES, listing, royalty, verified_age_days

FONT_PATH = str(Path(reportlab.__file__).parent / "fonts" / "Vera.ttf")
FONT = "StudioVera"
COVERS = {
    "Meadow": ("#185c48", "#f5e9a9", "#ffffff"),
    "Midnight": ("#251f49", "#c6a9ff", "#ffffff"),
    "Coral": ("#9c364c", "#ffd395", "#ffffff"),
    "Ocean": ("#155680", "#aae8df", "#ffffff"),
    "Marigold": ("#fac65a", "#432c23", "#432c23"),
}


def trim(book):
    width, height = map(float, book["trim"])
    if not 4 <= width <= 8.5 or not 6 <= height <= 11.69:
        raise ValueError("Custom trim must be 4–8.5 inches wide and 6–11.69 inches high.")
    return width, height


def layout(book):
    pages = [("title", None), ("copyright", None), ("owner", None), ("test", None)]
    if book.get("introduction"):
        pages.extend([("introduction", None), ("blank", None)] if book["single_sided"]
                     else [("introduction", None)])
    for page in book["pages"]:
        pages.append(("art", page) if page.get("processed") else ("blank", None))
        if book["single_sided"] and page.get("processed"):
            # Keep the next illustration on an odd-numbered page after a manual blank.
            if len(pages) % 2 == 0:
                pages.insert(-1, ("blank", None))
            pages.append(("blank", None))
    if book.get("closing"):
        pages.append(("closing", None))
    if len(pages) % 2:
        pages.append(("blank", None))
    return pages


def artwork_box(book, count, number, page, image_size):
    width, height = (dimension * 72 for dimension in trim(book))
    gutter = next((value for limit, value in RULES["gutters"] if count <= limit), 0.875) * 72
    outside = (0.375 if book["bleed"] else 0.25) * 72
    left, right = (gutter, outside) if number % 2 else (outside, gutter)
    available_width, available_height = width - left - right, height - 2 * outside - 14
    scale = min(available_width / image_size[0], available_height / image_size[1])
    scale *= min(1, max(0.1, float(page.get("scale", 100)) / 100))
    w, h = image_size[0] * scale, image_size[1] * scale
    alignment = {"Left": 0, "Centre": 0.5, "Right": 1}.get(page.get("alignment"), 0.5)
    offset = RULES["bleed"] * 72 if book["bleed"] else 0
    x = left + (available_width - w) * alignment + (offset if number % 2 == 0 else 0)
    return x, outside + 14 + (available_height - h) / 2 + offset, w, h


def wrap_pdf(canvas, text, x, y, width, size, max_height=None):
    canvas.setFont(FONT, size)
    for paragraph in text.splitlines():
        line = ""
        for word in paragraph.split():
            candidate = f"{line} {word}".strip()
            if pdfmetrics.stringWidth(word, FONT, size) > width:
                raise ValueError("A text field contains a word too long for the print area.")
            if pdfmetrics.stringWidth(candidate, FONT, size) > width:
                if max_height is not None and y < max_height:
                    raise ValueError("Text exceeds its print area.")
                canvas.drawString(x, y, line)
                y -= size * 1.45
                line = word
            else:
                line = candidate
        if max_height is not None and y < max_height:
            raise ValueError("Text exceeds its print area.")
        canvas.drawString(x, y, line)
        y -= size * 1.45
    return y


def interior(book, folder, path, draft=False):
    pdfmetrics.registerFont(TTFont(FONT, FONT_PATH))
    width, height = trim(book)
    bleed = RULES["bleed"] if book["bleed"] else 0
    size = ((width + bleed) * 72, (height + 2 * bleed) * 72)
    canvas = Canvas(str(path), pagesize=size)
    canvas.setTitle(book["title"])
    pages = layout(book)
    dpi = []
    for number, (kind, page) in enumerate(pages, 1):
        if kind == "art":
            with Image.open(folder / page["processed"]) as image:
                x, y, w, h = artwork_box(book, len(pages), number, page, image.size)
                image = image.resize((max(1, round(w / 72 * 300)), max(1, round(h / 72 * 300))),
                                     Image.Resampling.NEAREST)
                canvas.drawImage(ImageReader(image), x, y, w, h)
                dpi.append({"page": number, "embedded_dpi": round(min(image.width * 72 / w, image.height * 72 / h)),
                            "source_dpi": round(min(page["native"][0] * 72 / w,
                                                    page["native"][1] * 72 / h))})
        elif kind != "blank":
            x = 60
            y = size[1] - 105
            headers = {"title": book["title"], "copyright": "Copyright",
                       "owner": "This Book Belongs To", "test": "Colour testing page",
                       "introduction": "Introduction", "closing": "Thank you"}
            copy = {"title": "\n".join([book.get("subtitle", ""), book["author"]]),
                    "copyright": book.get("copyright") or f"© {date.today().year} {book['author']}",
                    "owner": "________________________________",
                    "test": "Try your colours in the shapes below.",
                    "introduction": book.get("introduction", ""), "closing": book.get("closing", "")}
            y = wrap_pdf(canvas, headers[kind], x, y, size[0] - 120, 25, 80)
            y = wrap_pdf(canvas, copy[kind], x, y - 22, size[0] - 120, 12, 60)
            if kind == "test":
                for index in range(4):
                    canvas.circle(x + 23 + index * (size[0] - 120) / 4, y - 35, 17)
        if book.get("numbers") and kind != "blank":
            canvas.setFont(FONT, 9)
            canvas.drawCentredString(size[0] / 2, (bleed + 0.25) * 72, str(number))
        if draft and kind != "blank":
            canvas.setFont(FONT, 10)
            canvas.drawCentredString(size[0] / 2, size[1] - 28, "REVIEW COPY")
        canvas.showPage()
    canvas.save()
    return size, dpi


def cover(book, folder, pdf, png):
    width, height = trim(book)
    pages = len(layout(book))
    bleed = RULES["bleed"]
    spine = pages * RULES["spine"][book.get("paper", "white")]
    size = (2 * width + spine + 2 * bleed, height + 2 * bleed)
    w, h = round(width * 300), round(height * 300)
    sw, edge = round(spine * 300), round(bleed * 300)
    background, accent, text = COVERS[book.get("cover", "Meadow")]
    background = book.get("background") or background
    front = Image.new("RGB", (w, h), background)
    back = Image.new("RGB", (w, h), background)
    f = ImageDraw.Draw(front)
    b = ImageDraw.Draw(back)
    padding = max(86, round(w * 0.085))
    title_size = min(round(w * 0.085), int(book.get("cover_title_size", 150)))
    title = ImageFont.truetype(FONT_PATH, title_size)
    body = ImageFont.truetype(FONT_PATH, max(32, round(w * 0.028)))

    def label(draw, value, y, font, colour, bottom, align="left"):
        px = padding
        for paragraph in value.splitlines():
            line = ""
            for word in paragraph.split():
                candidate = f"{line} {word}".strip()
                if draw.textlength(word, font=font) > w - 2 * padding:
                    raise ValueError("A cover word is too long for the safe area.")
                if draw.textlength(candidate, font=font) > w - 2 * padding:
                    if y + font.size > bottom:
                        raise ValueError("Cover text exceeds the safe area.")
                    x = w / 2 if align == "centre" else px
                    draw.text((x, y), line, font=font, fill=colour, anchor="mt" if align == "centre" else "lt")
                    y += round(font.size * 1.3)
                    line = word
                else:
                    line = candidate
            if y + font.size > bottom:
                raise ValueError("Cover text exceeds the safe area.")
            x = w / 2 if align == "centre" else px
            draw.text((x, y), line, font=font, fill=colour, anchor="mt" if align == "centre" else "lt")
            y += round(font.size * 1.3)
        return y

    panel_box = (padding, int(h * .39), w-padding, int(h * .80))
    template = book.get("cover", "Meadow")
    if template == "Midnight":
        f.ellipse(panel_box, fill=accent)
        for dx, dy in ((.16, .36), (.84, .35), (.15, .78), (.86, .82)):
            x, y = int(w*dx), int(h*dy)
            f.polygon(((x-24,y),(x,y-36),(x+24,y),(x,y+36)), fill=accent)
    elif template == "Coral":
        f.rectangle(panel_box, fill=accent, outline=text, width=12)
        f.line((padding, int(h*.83), w-padding, int(h*.83)), fill=accent, width=6)
    elif template == "Ocean":
        f.rounded_rectangle(panel_box, radius=padding, fill=accent)
        for index in range(6):
            x = padding + index*(w-2*padding)/5
            f.arc((x-32,int(h*.80)-25,x+32,int(h*.80)+25), 0, 180, fill=text, width=5)
    elif template == "Marigold":
        f.rectangle(panel_box, fill=text)
        f.rounded_rectangle((padding+16,int(h*.39)+16,w-padding-16,int(h*.80)-16),
                            radius=18, fill=background)
    else:
        f.rounded_rectangle(panel_box, radius=padding//2, fill=accent)
    assets = [page for page in book["pages"] if page.get("processed")]
    ranked = sorted(assets, key=lambda page: (bool(page.get("approved")), page.get("quality_score", 80)),
                    reverse=True)
    front_index = int(book.get("front_art", 0))
    back_index = int(book.get("back_art", 0))
    front_asset = assets[front_index-1] if 0 < front_index <= len(assets) else (ranked[0] if ranked else None)
    back_asset = assets[back_index-1] if 0 < back_index <= len(assets) else next(
        (asset for asset in ranked if asset is not front_asset), None)
    if front_asset:
        with Image.open(folder / front_asset["processed"]) as artwork:
            panel = ImageOps.contain(artwork.convert("L"),
                                     (w-3*padding, int(h*.34)), Image.Resampling.LANCZOS)
            ink = ImageOps.invert(panel)
            front.paste("#19232b", ((w-panel.width)//2, int(h*.59)-panel.height//2), ink)
    alignment = book.get("cover_alignment", "left")
    end = label(f, book["title"], padding, title, text, int(h * .35), alignment)
    label(f, book.get("subtitle", ""), end + 20, body, text, int(h * .37), alignment)
    label(f, book["author"], int(h * .87), body, text, h-padding, alignment)
    description = book.get("back_cover") or listing(book)["description"]
    label(b, description, padding, body, text, int(h*.64))
    if back_asset:
        with Image.open(folder / back_asset["processed"]) as artwork:
            back_art = ImageOps.contain(artwork.convert("L"), (round(w*.36), round(h*.19)))
            ink = ImageOps.invert(back_art)
            b.rounded_rectangle((padding,int(h*.64),padding+back_art.width+48,int(h*.64)+back_art.height+48),
                                radius=28,fill=accent)
            back.paste("#19232b",(padding+24,int(h*.64)+24),ink)
    barcode_left = w - padding - 600
    b.rectangle((barcode_left, h-padding-360, w-padding, h-padding), fill="white")
    sheet = Image.new("RGB", (2*w+sw+2*edge, h+2*edge), background)
    sheet.paste(back, (edge, edge))
    sheet.paste(front, (edge+w+sw, edge))
    if book.get("spine_text") and pages >= RULES["spine_text_minimum"] and sw > 45:
        spine_font = ImageFont.truetype(FONT_PATH, min(82, sw-40))
        strip = Image.new("RGB", (h-2*padding, sw), background)
        pen = ImageDraw.Draw(strip)
        if pen.textlength(book["title"], font=spine_font) <= strip.width:
            pen.text((strip.width//2, sw//2), book["title"], font=spine_font, fill=text, anchor="mm")
            sheet.paste(strip.rotate(90, expand=True), (edge+w, edge+padding))
    front.save(png, dpi=(300, 300))
    points = tuple(dimension * 72 for dimension in size)
    canvas = Canvas(str(pdf), pagesize=points)
    canvas.setTitle(book["title"] + " — Cover")
    canvas.drawImage(ImageReader(sheet), 0, 0, *points)
    canvas.showPage()
    canvas.save()
    return points


def verify_pdf(path, count, points):
    pdf = PdfReader(path)
    if len(pdf.pages) != count or any(
        abs(float(page.mediabox.width)-points[0]) > .02 or
        abs(float(page.mediabox.height)-points[1]) > .02 for page in pdf.pages
    ):
        raise ValueError(f"Validation failed for {path.name}.")


def safe_name(title):
    label = re.sub(r"[^a-zA-Z0-9_-]+", "_", title).strip("_")[:80]
    return f"Book_{label or 'Project'}"


def export(book, assets, destination, draft=False, zipped=False):
    target = Path(destination)
    target.mkdir(parents=True, exist_ok=True)
    art = [page for page in book["pages"] if page.get("processed")]
    if not art or any(page.get("prompt") and not page.get("processed") for page in book["pages"]):
        raise ValueError("Resolve all pending concepts and add at least one illustration.")
    if not draft and (not book.get("approved") or any(not page.get("approved") for page in art)):
        raise ValueError("Approve all illustrations and confirm final human review before publishing export.")
    count = len(layout(book))
    dimensions = trim(book)
    profile = RULES["page_limits"].get(f"{dimensions[0]:g}x{dimensions[1]:g}")
    maximum = profile[book["paper"]] if profile else RULES["custom_safe_maximum"][book["paper"]]
    if not draft and not 24 <= count <= maximum:
        raise ValueError(f"Page count must be 24–{maximum} for this profile.")
    label = safe_name(book["title"]) + ("_Review" if draft else "")
    final = target / label
    if final.exists() or (zipped and final.with_suffix(".zip").exists()):
        final = target / (label + "_" + uuid4().hex[:8])
    with tempfile.TemporaryDirectory(prefix=".colorbook-", dir=target) as temporary:
        root = Path(temporary) / label
        for relative in ("Interior", "Cover", "Illustrations/Original", "Illustrations/Processed",
                         "Marketing", "Reports", "Preview"):
            (root / relative).mkdir(parents=True)
        interior_path = root / ("Preview/Book_Preview.pdf" if draft else "Interior/Interior_Print_Ready.pdf")
        size, dpi = interior(book, assets, interior_path, draft=draft)
        verify_pdf(interior_path, count, size)
        if not draft:
            preview = root / "Preview/Book_Preview.pdf"
            interior(book, assets, preview, draft=True)
            verify_pdf(preview, count, size)
        cover_pdf = root / "Cover/Full_Cover.pdf"
        front_png = root / "Cover/Front_Cover.png"
        verify_pdf(cover_pdf, 1, cover(book, assets, cover_pdf, front_png))
        with Image.open(front_png) as image:
            image.verify()
        for page in art:
            for key, directory in (("original", "Original"), ("processed", "Processed")):
                name = page[key]
                shutil.copyfile(assets / name, root / "Illustrations" / directory / name)
        metadata = listing(book)
        (root / "Marketing/Description.txt").write_text(metadata["description"], encoding="utf-8")
        (root / "Marketing/Keywords.txt").write_text("\n".join(metadata["keywords"]), encoding="utf-8")

        def write_json(relative, value):
            (root / relative).write_text(json.dumps(value, indent=2, ensure_ascii=False), encoding="utf-8")

        write_json("Marketing/Listing.json", metadata)
        write_json("Project.json", {key: value for key, value in book.items() if key not in {"model", "output_folder"}})
        warnings = [f"Page {item['page']} source resolution below 300 DPI"
                    for item in dpi if item["source_dpi"] < 300]
        if book.get("spine_text") and count < RULES["spine_text_minimum"]:
            warnings.append("Spine title omitted because the page count is below the supported minimum.")
        if profile is None:
            warnings.append("Custom trim. Confirm availability and page limits in the intended KDP marketplace.")
        if verified_age_days() > 180:
            warnings.append("Publishing rules are over 180 days old. Recheck official KDP sources.")
        write_json("Reports/KDP_Validation.json", {"rules": RULES["version"], "verified_on": RULES["verified"],
                   "page_count": count, "page_size_points": size, "dpi": dpi, "warnings": warnings,
                   "draft": draft, "sources": RULES["sources"]})
        estimate = royalty("USD", 9.99, count, trim(book)) if 24 <= count <= 828 else {
            "reason": "Page count is outside estimate range"}
        write_json("Reports/Royalty_Estimate.json", estimate)
        rows = [f"<li>{html.escape(page.get('concept', 'Imported'))} – "
                f"{html.escape(', '.join(page['warnings']) or 'No automated warnings')}</li>" for page in art]
        (root / "Reports/Quality_Report.html").write_text(
            '<!doctype html><meta charset="utf-8"><title>Quality review</title>'
            "<h1>Quality review</h1><p>Inspect artwork before submission.</p><ul>"
            + "".join(rows) + "</ul>", encoding="utf-8")
        (root / "Reports/License_Report.txt").write_text(
            "Typography: Bitstream Vera. Review commercial terms for each illustration.\n"
            + "\n".join(f"{page.get('model_name', 'Imported asset')}: {page.get('licence', 'Unverified')}"
                        for page in art), encoding="utf-8")
        if zipped:
            archive = Path(shutil.make_archive(str(Path(temporary) / label), "zip", root.parent, root.name))
            archive.rename(final.with_suffix(".zip"))
        root.rename(final)
    return final
