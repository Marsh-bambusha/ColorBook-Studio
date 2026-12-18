# ColorBook Studio

A local desktop workspace for creating, reviewing and exporting colouring book paperbacks.
The app stores projects in SQLite and keeps original and cleaned artwork in separate files.
Core editing and export work offline.

**Development version 0.1.0.** Verify your book in KDP Previewer and inspect a proof before
publishing. The automated quality report flags issues such as low native resolution and possible
duplicates. It cannot judge anatomy, rights, or commercial suitability.

![ColorBook Studio dashboard](docs/dashboard.png)

## Windows

Unzip the portable Windows archive to a folder you can write to and double-click
**Launch-ColorBook-Studio.cmd**. You can move or remove the extracted application folder.
The project library is independent. Back it up before deleting it. The source launcher also
supports a repository-local `.venv` or a custom interpreter via `COLORBOOK_PYTHON`.

From source with Python 3.12 and Tk available:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m studio
```

Set the `COLORBOOK_LIBRARY` environment variable before starting to select a library folder.
The first launch lets you choose a library folder. The Windows default is under Local AppData.

## Workflow

1. Create a project, plan illustration concepts or start with an empty import project.
2. Import artwork or approve concepts and queue inference. Review warnings and inspect every illustration.
3. Arrange pages, choose a cover palette and edit the listing. Export a draft for review.
4. Approve every illustration, confirm final human review and export the print package.
5. Inspect the interior and cover in KDP Previewer. Follow KDP’s AI-generated content disclosure rules.

The calculator applies the versioned KDP paperback schedule for black ink and white or cream paper.
It supports manual printing costs and currency conversion. INR conversion uses a supported originating
marketplace and a manually entered exchange rate. Pricing lacks marketplace-specific taxes.

## Optional local inference

Run from source in an inference-enabled Python environment. Install a
[PyTorch build](https://pytorch.org/get-started/locally/) compatible with your machine,
then install `requirements-ai.txt`. Obtain the SD 1.5 Diffusers component directory from the
[model publisher](https://huggingface.co/stable-diffusion-v1-5/stable-diffusion-v1-5/tree/main).
Use Safetensors files plus their configuration files, tokenizer, feature extractor, scheduler,
text encoder, VAE and safety checker. Select the local directory and enter the model licence in Settings.
The optional Windows helper in scripts/setup_inference.ps1 installs on a directory you choose.
Use its DownloadModel switch only after reviewing the model licence and allocating disk space.
With a compatible external runtime, COLORBOOK_PYTHON also enables inference from the portable launcher.

The import and export workspace is designed for 64-bit Windows 11. Model inference on CPU needs
substantially more memory and time than editing. Allow about 8 GB of disk for the SD 1.5 components
and temporary files and additional room for the runtime. A system with 16 GB RAM and a supported
CUDA GPU is recommended. Low resource mode supports sequential CPU offload when the installed
PyTorch build supports the GPU architecture. A CUDA-capable driver alone does not imply a
compatible PyTorch build. CPU fallback is available. Other GPU backends are currently unverified.

## Development hardware and current limits

Development and testing used a GeForce GTX 1050 Ti with 4 GB of VRAM. This
limits the local inference models and resolutions the project can test. Offline
editing, layout and export have been verified. The local Stable Diffusion
pipeline can generate illustrations, but test images included cluttered lines
and low native resolution at print size. Review artwork individually before
using it in a book. This version is a development build.

## Troubleshooting

- **Missing model components.** Check that Settings points to the folder containing
  `model_index.json` and all configuration and Safetensors components.
- **Out of memory.** Close other memory-heavy apps, lower generation resolution, or select CPU.
- **Interrupted inference.** Reopen the same project library. Completed illustrations are stored
  as individual checkpoints.
- **Unclear image rights.** Enter the original source and terms before approving the book.
- **Print warnings.** Inspect the source art at print size. Upscaling changes the embedded
  resolution and does not recover lost detail.

Official sources for rules and licensing are in the exported reports and
[the versioned KDP configuration](studio/kdp.json).

## Development

Tests use labeled synthetic fixtures for recovery, exports, accounting and page geometry.

```powershell
python -m unittest discover -s tests -v
```

See [contributing](CONTRIBUTING.md), [third-party terms](THIRD_PARTY.md) and [MIT licence](LICENSE).
