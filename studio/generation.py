import json
import random
import sqlite3
import threading
import time
from pathlib import Path

from .images import process


THEMES = {
    "Cute animals": "fox bear rabbit otter hedgehog mouse cat dog deer badger panda koala squirrel raccoon seal",
    "Dinosaurs": "triceratops stegosaurus diplodocus ankylosaurus iguanodon parasaurolophus",
    "Jungle animals": "toucan leopard monkey tapir sloth frog tiger elephant",
    "Ocean creatures": "octopus dolphin manta-ray seahorse crab lobster turtle whale",
    "Space": "rocket rover planet telescope comet satellite",
    "Vehicles": "tractor bicycle scooter train helicopter sailboat",
    "Fantasy": "wizard fairy unicorn castle griffin goblin",
    "Princesses": "princess crown palace carriage garden royal-cat",
    "Dragons": "garden-dragon mountain-dragon sea-dragon cloud-dragon",
    "Robots": "helper-robot explorer-robot gardener-robot repair-robot",
    "Flowers": "rose lotus tulip sunflower daisy hibiscus",
    "Educational activities": "alphabet counting shapes matching patterns paths",
    "Mandalas": "petal spiral star leaf diamond scallop",
    "Indian festivals": "diya rangoli dhol kite lantern garland",
    "Christmas": "snowman reindeer wreath sleigh stocking ornament",
    "Halloween": "pumpkin ghost bat broom witch-hat cauldron",
}
SCENES = ("beside a tiny pond", "under a leafy branch", "on a hilltop",
          "near a patch of flowers", "under a crescent moon", "beside a pebble path",
          "with drifting clouds", "among tall grasses", "under a rainbow",
          "with a cluster of stars", "beside an open gate", "in a quiet meadow",
          "near a smooth boulder", "beneath a willow", "by a little bridge",
          "next to a hollow log", "beside a framed window", "under a round sun",
          "among gentle waves", "beside a garden wall", "under hanging lanterns",
          "among autumn leaves", "with a distant mountain", "beside a winding trail",
          "next to round stepping stones", "near a winding stream", "by a wooden fence",
          "among sculpted bushes", "beside a small waterfall", "under drifting petals")
NEGATIVE = ("black background, solid black fill, dark shading, gradients, lettering, watermark, "
            "logo, frame, border, close-up, cropped, extra limbs, clutter, tiny details, "
            "realistic photograph, copyrighted characters")


def concepts(book, count):
    subjects = THEMES.get(book["theme"], book["theme"]).split()
    if not subjects or not 1 <= count <= 200:
        raise ValueError("Enter a theme and request between 1 and 200 illustrations.")
    if book["theme"] not in THEMES:
        subjects = [book["theme"]]
    result = []
    for index in range(count):
        subject = subjects[index % len(subjects)].replace("-", " ")
        scene = SCENES[index % len(SCENES)]
        mood = ("cheerful", "curious", "playful", "gentle", "sleepy", "bright", "calm")
        description = f"{mood[index // len(SCENES)]} {subject} {scene}"
        prompt = (f"Simple black outline drawing of a {subject}, full body centered on blank white paper. "
                  "Children's coloring page, large empty white shapes, clean continuous contour lines, "
                  f"{book.get('style', 'rounded cartoon')}. "
                  f"{book.get('difficulty', 'Simple')} detail, {scene}. {book.get('instructions', '')}")
        result.append({"concept": description, "prompt": prompt, "approved": False,
                       "seed": random.SystemRandom().randrange(2**32)})
    return result


class GenerationInterrupted(Exception):
    pass


class ModelSafetyFlag(ValueError):
    """The model withheld an image. Try a different seed within the retry limit."""


class Diffusion:
    def __init__(self, path, profile):
        path = Path(path)
        if not path.is_dir() or not (path / "model_index.json").is_file():
            raise ValueError("Select a local Diffusers SD 1.5 directory with Safetensors weights.")
        configuration = path / "model_index.json"
        if configuration.stat().st_size > 100_000:
            raise ValueError("Model index exceeds the supported size.")
        header = json.loads(configuration.read_text(encoding="utf-8-sig"))
        expected = {
            "feature_extractor": ["transformers", "CLIPImageProcessor"],
            "safety_checker": ["stable_diffusion", "StableDiffusionSafetyChecker"],
            "text_encoder": ["transformers", "CLIPTextModel"],
            "tokenizer": ["transformers", "CLIPTokenizer"],
            "unet": ["diffusers", "UNet2DConditionModel"],
            "vae": ["diffusers", "AutoencoderKL"],
        }
        schedulers = {"PNDMScheduler", "DDIMScheduler", "EulerDiscreteScheduler",
                      "EulerAncestralDiscreteScheduler", "DPMSolverMultistepScheduler",
                      "LMSDiscreteScheduler"}
        scheduler = header.get("scheduler")
        if (header.get("_class_name") != "StableDiffusionPipeline"
                or any(header.get(k) != v for k, v in expected.items())
                or any(key not in expected and key != "scheduler" and not key.startswith("_") for key in header)
                or not isinstance(scheduler, list) or len(scheduler) != 2
                or scheduler[0] != "diffusers" or scheduler[1] not in schedulers):
            raise ValueError("Model config contains unsupported pipeline components.")
        try:
            import torch
            from diffusers import DPMSolverMultistepScheduler, StableDiffusionPipeline
        except ImportError as error:
            raise RuntimeError("Install the optional inference dependencies first.") from error
        verified = False
        if profile != "CPU" and torch.cuda.is_available():
            try:
                major, minor = torch.cuda.get_device_capability()
                capability = major * 10 + minor
                verified = any(
                    arch.startswith("sm_") and arch[3:].isdigit()
                    and int(arch[3:]) // 10 == major and int(arch[3:]) <= capability
                    for arch in torch.cuda.get_arch_list()
                )
                if verified:
                    sample = torch.ones((1, 1, 8, 8), device="cuda", dtype=torch.float16)
                    torch.nn.functional.conv2d(sample, sample[:, :, :3, :3]).sum().item()
                    del sample
            except RuntimeError:
                verified = False
                torch.cuda.empty_cache()
        self.device = "cuda" if verified and profile != "CPU" else "cpu"
        low = self.device == "cuda" and (
            profile == "Low resource" or torch.cuda.get_device_properties(0).total_memory <= 5 * 1024**3
        )
        self.torch = torch
        self.check_running = None
        self.scheduler_class = DPMSolverMultistepScheduler
        self.pipe = StableDiffusionPipeline.from_pretrained(
            str(path), local_files_only=True, use_safetensors=True,
            torch_dtype=torch.float16 if self.device == "cuda" else torch.float32)
        if low:
            self.pipe.enable_attention_slicing()
        self.pipe.set_progress_bar_config(disable=True)
        self.pipe.vae.enable_slicing()
        self.base_scheduler = self.pipe.scheduler
        if low:
            if profile == "Low resource":
                self.pipe.enable_sequential_cpu_offload()
            else:
                self.pipe.enable_model_cpu_offload()
        else:
            self.pipe.to(self.device)

    def generate(self, page, book, seed):
        size = int(book.get("resolution", 512))
        if not 256 <= size <= 1024 or size % 8:
            raise ValueError("Resolution must be a multiple of 8 from 256 to 1024.")
        if self.device == "cpu":
            threads = int(book.get("cpu_threads", 4))
            self.torch.set_num_threads(max(1, min(threads, 32)))
        def check(_, step, timestep, values):
            if self.check_running and not self.check_running():
                raise GenerationInterrupted("Paused or cancelled")
            return values
        if book.get("sampler") == "DPM++":
            if not isinstance(self.pipe.scheduler, self.scheduler_class):
                self.pipe.scheduler = self.scheduler_class.from_config(self.base_scheduler.config)
        elif self.pipe.scheduler is not self.base_scheduler:
            self.pipe.scheduler = self.base_scheduler
        output = self.pipe(
            page["prompt"], negative_prompt=book.get("negative") or NEGATIVE,
            generator=self.torch.Generator("cpu").manual_seed(seed),
            width=size, height=size, num_inference_steps=int(book.get("steps", 24)),
            guidance_scale=float(book.get("guidance", 7)), callback_on_step_end=check)
        if output.nsfw_content_detected and any(output.nsfw_content_detected):
            raise ModelSafetyFlag("Model safety checker withheld the illustration.")
        return output.images[0]


class Worker:
    def __init__(self, library, backend=Diffusion):
        self.library = library
        self.backend = backend
        self.stop = threading.Event()
        self.wake = threading.Event()
        self.thread = threading.Thread(target=self.run, daemon=True)
        self.thread.start()

    def run(self):
        # A separate SQLite transaction is released by the OS after a process crash.
        lease = sqlite3.connect(self.library.root / "generation-lock.sqlite", timeout=.2)
        try:
            while not self.stop.is_set():
                try:
                    lease.execute("BEGIN EXCLUSIVE")
                    break
                except sqlite3.OperationalError as error:
                    if "locked" not in str(error):
                        raise
                    self.stop.wait(1)
            if self.stop.is_set():
                return
            for job, _, state, _, _ in self.library.jobs():
                if state == "running":
                    self.library.state(job, "queued", "running", "Recovered after interruption")
            self.consume()
        finally:
            lease.close()

    def consume(self):
        while not self.stop.is_set():
            current = next((row for row in self.library.jobs() if row[2] == "queued"), None)
            if current is None:
                self.wake.wait(2)
                self.wake.clear()
                continue
            job, book_id, _, _, _ = current
            if not self.library.state(job, "running", "queued", "Loading model"):
                continue
            try:
                self.generate(job, book_id)
            except GenerationInterrupted:
                continue
            except Exception as error:
                self.library.state(job, "failed", "running", str(error)[:500])

    def generate(self, job, book_id):
        book = self.library.get(book_id)
        folder = self.library.assets(book)
        missing = [page for page in book["pages"] if page.get("prompt") and not page.get("processed")]
        attempts = int(book.get("retries", 1))
        if not 0 <= attempts <= 3:
            raise ValueError("Regeneration attempts must be between 0 and 3.")
        if missing:
            engine = self.backend(book["model"], book["profile"])
            if isinstance(engine, Diffusion):
                engine.check_running = lambda: not self.stop.is_set() and self.library.running(job)
        completed = 0
        withheld = 0
        started = time.monotonic()
        for page in missing:
            prior = [item["hash"] for item in book["pages"] if "hash" in item]
            best = None
            best_seed = None
            last_safety_flag = None
            for attempt in range(attempts + 1):
                if self.stop.is_set() or not self.library.running(job):
                    if best is not None:
                        self.discard(folder, best)
                    return
                seed = (page["seed"] + attempt) % 2**32
                try:
                    image = engine.generate(page, book, seed)
                except GenerationInterrupted:
                    if best is not None:
                        self.discard(folder, best)
                    raise
                except ModelSafetyFlag as error:
                    last_safety_flag = error
                    continue
                result = process(image, folder, prior)
                if best is None or result["quality_score"] > best["quality_score"]:
                    if best is not None:
                        self.discard(folder, best)
                    best, best_seed = result, seed
                else:
                    self.discard(folder, result)
                if not any(flag in best["warnings"] for flag in (
                    "Blank or nearly blank", "Possible duplicate", "Artwork touches an edge", "Heavy ink coverage"
                )):
                    break
            if best is None:
                withheld += 1
                page["generation_error"] = str(last_safety_flag or "Generation yielded no usable illustration.")
                detail = f"{completed}/{len(missing)} completed · {withheld} withheld"
                if not self.library.checkpoint(job, book, detail):
                    return
                continue
            page.pop("generation_error", None)
            result, seed = best, best_seed
            page.update(result, generated_seed=seed, model_name=Path(book["model"]).name,
                        generation={"steps": book.get("steps", 24), "resolution": book.get("resolution", 512),
                                    "guidance": book.get("guidance", 7), "device": getattr(engine, "device", "unknown")},
                        licence=book.get("model_licence", "Unverified"))
            book["approved"] = False
            completed += 1
            elapsed = max(.1, time.monotonic() - started)
            eta = elapsed / completed * (len(missing) - completed)
            detail = f"{completed}/{len(missing)} · {completed*60/elapsed:.2f} images/min · ~{eta:.0f}s left"
            if not self.library.checkpoint(job, book, detail):
                self.discard(folder, result)
                return
        if withheld:
            self.library.state(job, "failed", "running",
                               f"{withheld} illustration(s) withheld. Review or revise their prompts, then retry.")
            return
        if book.get("automation") and self.library.state(job, "running", "running", "Assembling draft package"):
            from .export import export
            destination = book.get("output_folder") or self.library.root / "review-packages"
            result = export(book, folder, destination, draft=True)
            detail = f"Ready for human review · Draft in {result.name}"
        else:
            detail = "Ready for human review"
        self.library.state(job, "complete", "running", detail)









    @staticmethod
    def discard(folder, result):
        for key in ("original", "processed"):
            (folder / result[key]).unlink(missing_ok=True)
