# ColorBook Studio code guide

This guide maps the current Python desktop application. See [README.md](README.md) for setup and usage, [ROADMAP.md](ROADMAP.md) for planned work, and [RELEASING.md](RELEASING.md) for packaging.

## Startup and interface

| File | Responsibility |
| --- | --- |
| [Launch-ColorBook-Studio.cmd](Launch-ColorBook-Studio.cmd) | Opens the portable executable or starts the source app with the selected Python interpreter. |
| [run_studio.py](run_studio.py) | PyInstaller entry point. Dispatches normal startup and the portable self-test. |
| [studio/__init__.py](studio/__init__.py) | Application version. |
| [studio/__main__.py](studio/__main__.py) | Creates the Tk window and resolves the project library. The first-run chooser records the selected folder. COLORBOOK_LIBRARY overrides that location. |
| [studio/app.py](studio/app.py) | Studio owns navigation, theme settings, dashboard telemetry, library management, book creation, job controls, and the handoff from background work to the Tk thread. |
| [studio/views.py](studio/views.py) | ProjectViews implements concept editing, artwork import and review, page order and previews, cover controls, publishing fields, royalties and export dialogs. |

Keep Tk widget updates on the main thread. Start with the view handler when changing an interaction, then follow its call into the library, generation or export module.

## Projects, images and generation

- [studio/store.py](studio/store.py) manages the SQLite library. Project metadata and ordered page records are stored as JSON. Settings and queue jobs have separate tables. Image files live in the library's per-project asset directories. Project changes and generation checkpoints pass through Library.
- [studio/images.py](studio/images.py) opens and normalizes imported images, then uses Pillow for grayscale conversion, cleanup, thresholding, line-weight adjustments and sizing. It preserves originals beside their processed counterparts and records native dimensions, perceptual hashes, and warning flags. A perceptual hash is a heuristic for similarity.
- [studio/generation.py](studio/generation.py) plans themes and prompts, loads a local Safetensors Diffusers model, and runs the persistent sequential queue. Worker selects queued jobs by priority, recovers interrupted work, and checkpoints each completed illustration. Pause and cancel checks occur during inference. The worker can retry selected failures and leave withheld illustrations pending while processing others. The automatic book workflow creates a draft for human review.

The typical order is create project → plan concepts or import art → process images → review and arrange pages → export. The local inference dependencies are optional for import, editing and export.

## Layout, publishing and export

- [studio/export.py](studio/export.py) builds the ordered interior, calculates margins and gutters, places art, and inserts blank reverses when single-sided printing requires them. ReportLab writes interior and wrap PDFs. Pillow draws the front cover and wrap artwork, and pypdf verifies exported page counts and dimensions. The package includes the project manifest, available artwork, listing metadata and review reports. A print package requires illustration approval and final human confirmation.
- [studio/publishing.py](studio/publishing.py) prepares editable listing suggestions and paperback royalty estimates. [studio/kdp.json](studio/kdp.json) contains dated KDP rules, royalty inputs and official source links. Recheck those sources when changing print geometry or pricing. The generated artwork warnings and estimated royalties require human review. PDF placement at a target DPI does not add source detail.

## Dependencies, packaging and tests

| File | Responsibility |
| --- | --- |
| [requirements.txt](requirements.txt) | Pinned core dependencies for the desktop and export tools. |
| [requirements-ai.txt](requirements-ai.txt) | Optional inference dependencies. See [scripts/setup_inference.ps1](scripts/setup_inference.ps1) for Windows runtime and model setup. |
| [requirements-build.txt](requirements-build.txt) | Windows packaging dependencies. |
| [scripts/build_windows.ps1](scripts/build_windows.ps1) | Stages the app, builds the PyInstaller portable distribution, and writes the ZIP and SHA-256 checksum. |
| [studio/smoke.py](studio/smoke.py) | Exercises the portable build's SQLite, artwork and PDF dependencies with disposable fixtures. |
| [tests/test_workflow.py](tests/test_workflow.py) | Integration coverage for queue recovery, withheld illustrations, PDF and ZIP export, bleed geometry and royalties. |
| [.github/workflows/test.yml](.github/workflows/test.yml) | Runs automated checks in GitHub Actions. |

Run the integration suite with `python -m unittest discover -s tests -v`. The fixture backend exercises queue behavior. Real model quality needs separate local inference and visual review.

## Maintenance

Model weights, user libraries, generated books and local paths belong outside public source control. Keep code-facing examples relative to the repository. When changing a feature, update the matching entry in this guide and verify the Desktop copy against this file with SHA-256.
