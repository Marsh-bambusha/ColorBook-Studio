import json
import tempfile
import time
import unittest
from pathlib import Path

from PIL import Image, ImageDraw
from pypdf import PdfReader

from studio.export import artwork_box, export, layout
from studio.generation import ModelSafetyFlag, Worker, concepts
from studio.images import process
from studio.publishing import royalty
from studio.store import Library


class FakeBackend:
    """Deterministic queue test fixture. These images are never used as AI output."""
    def __init__(self, *_):
        pass

    def generate(self, page, book, seed):
        image = Image.new("RGB",(400,400),"white")
        ImageDraw.Draw(image).ellipse((40,60,350,320),outline="black",width=9)
        return image


class WorkflowTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.db = Library(self.root/"library")
        self.book = self.db.create({
            "title":"Private print fixture","author":"Test Author","age":"4–8","theme":"Cute animals",
            "trim":[8.5,11],"paper":"white","single_sided":True,"bleed":False,"numbers":True,
        })

    def wait_job(self, job, expected):
        deadline = time.monotonic()+8
        while time.monotonic()<deadline:
            row = next(row for row in self.db.jobs() if row[0]==job)
            if row[2] in (expected,"failed"):
                self.assertEqual(row[2],expected,row[3])
                return
            time.sleep(.02)
        self.fail("Queue test timed out.")

    def test_interrupted_job_resumes_and_keeps_existing_image(self):
        pages = concepts(self.book,3)
        pages[0].update(process(FakeBackend().generate({}, {}, 0),self.db.assets(self.book)))
        original_path = pages[0]["original"]
        self.book.update(pages=pages,model="Fixture",profile="CPU",retries=0)
        self.db.save(self.book)
        self.db.enqueue(self.book)
        job = self.db.jobs()[0][0]
        self.assertTrue(self.db.state(job,"running","queued"))
        worker = Worker(self.db,FakeBackend)
        self.addCleanup(worker.thread.join,3)
        self.addCleanup(worker.wake.set)
        self.addCleanup(worker.stop.set)
        self.wait_job(job,"complete")
        pages = Library(self.db.root).get(self.book["id"])["pages"]
        self.assertEqual(pages[0]["original"],original_path)
        self.assertTrue(all(page.get("processed") for page in pages))
        self.assertIn("Possible duplicate",pages[-1]["warnings"])

    def test_withheld_page_does_not_block_other_illustrations(self):
        class PartiallyWithholdingBackend(FakeBackend):
            def generate(self, page, book, seed):
                if page["concept"] == "Withheld fixture":
                    raise ModelSafetyFlag("Withheld test fixture")
                return super().generate(page, book, seed)

        pages = concepts(self.book, 2)
        pages[0]["concept"] = "Withheld fixture"
        self.book.update(pages=pages, model="Fixture", profile="CPU", retries=1)
        self.db.save(self.book)
        self.db.enqueue(self.book)
        job = self.db.jobs()[0][0]
        worker = Worker(self.db, PartiallyWithholdingBackend)
        self.addCleanup(worker.thread.join,3)
        self.addCleanup(worker.wake.set)
        self.addCleanup(worker.stop.set)
        self.wait_job(job,"failed")
        results = self.db.get(self.book["id"])["pages"]
        self.assertEqual(results[0]["generation_error"],"Withheld test fixture")
        self.assertNotIn("processed",results[0])
        self.assertIn("processed",results[1])

    def test_single_sided_export_geometry_fonts_and_zip(self):
        pages = concepts(self.book,30)
        folder = self.db.assets(self.book)
        for index,page in enumerate(pages):
            image = Image.new("RGB",(260,320),"white")
            draw = ImageDraw.Draw(image)
            if index % 2:
                draw.ellipse((25,25,230,290),outline="black",width=8)
            else:
                draw.polygon([(26,285),(130,25),(225,285)],outline="black",width=7)
            draw.line((35,160,215,160+index*3),fill="black",width=6)
            page.update(process(image,folder))
        self.book["pages"] = pages
        with self.assertRaisesRegex(ValueError,"Approve"):
            export(self.book,folder,self.root/"export")
        for page in pages:
            page["approved"] = True
        self.book["approved"] = True
        out = export(self.book,folder,self.root/"export",zipped=True)
        self.assertTrue(out.with_suffix(".zip").is_file())
        interior = PdfReader(out/"Interior/Interior_Print_Ready.pdf")
        self.assertEqual(len(interior.pages),64)
        self.assertEqual(tuple(interior.pages[0].mediabox),(0,0,612,792))
        for index in range(4,64,2):
            self.assertTrue(interior.pages[index].images)
            self.assertFalse(interior.pages[index+1].images)
            self.assertEqual(interior.pages[index+1].extract_text().strip(),"")
        fonts = interior.pages[0]["/Resources"]["/Font"]
        self.assertTrue(any("/FontFile2" in f.get_object().get("/FontDescriptor",{})
                            for f in fonts.values()))
        cover = PdfReader(out/"Cover/Full_Cover.pdf").pages[0]
        self.assertAlmostEqual(float(cover.mediabox.width), (17.25+64*.002252)*72,places=3)
        self.assertEqual(float(cover.mediabox.height),810)
        self.assertEqual(len(json.loads((out/"Marketing/Listing.json").read_text(encoding="utf-8"))["keywords"]),7)
        self.assertEqual(len(list((out/"Illustrations/Original").glob("*.png"))),30)
        preview = PdfReader(out/"Preview/Book_Preview.pdf")
        self.assertEqual(preview.pages[5].extract_text().strip(), "")

    def test_bleed_offsets_and_manual_blank(self):
        self.book["bleed"] = True
        art = {"processed":"example"}
        self.book["pages"] = [{},art]
        self.assertEqual([kind for kind,_ in layout(self.book)][4:],["blank","blank","art","blank"])
        odd = artwork_box(self.book,24,5,art,(10,10))
        even = artwork_box(self.book,24,6,art,(10,10))
        self.assertAlmostEqual(even[0]-odd[0],9)
        self.assertGreaterEqual(odd[0],27)

    def test_marketplace_threshold_and_concept_uniqueness(self):
        result = royalty("USD",9.99,64,[8.5,11],costs=30,sales=100)
        self.assertEqual(result["printing"],2.84)
        self.assertEqual(result["royalty_per_sale"],3.15)
        self.assertEqual(result["break_even_sales"],10)
        self.assertEqual(royalty("USD",9.98,64,[8.5,11])["rate"],.5)
        with self.assertRaisesRegex(ValueError,"unsupported"):
            royalty("INR",99,64,[8.5,11])
        for theme in ("Cute animals","Mandalas","Custom creatures"):
            self.book["theme"] = theme
            found = concepts(self.book,200)
            self.assertEqual(len(set(page["concept"] for page in found)),200)

if __name__=="__main__":
    unittest.main()
