[中文](README.md) | **English**

# ArchiveSystem

[![Tests](https://github.com/ifmanzhang/archivesystem-public/actions/workflows/tests.yml/badge.svg?branch=main)](https://github.com/ifmanzhang/archivesystem-public/actions/workflows/tests.yml)

**A local photo and video library. It indexes photos, RAW files and videos scattered across your drives, so you can find them by text, by image or by camera settings.**

By Yifan Zhang · [Project page](https://yifanzhang.dev/en/archive)

![Demo: view photo details, search for similar images, and organise them in a 3D space](docs/images/demo.webp)

> All demo images are computer-generated, and processing is sped up. The demo uses a placeholder model, not OpenCLIP, so it shows the interface, not the search quality. The interface is in Chinese.

It solves three problems:

- **Hard to find.** File names rarely describe what is in a picture. ArchiveSystem uses OpenCLIP to search by text or by image, and can also filter by EXIF.
- **Risky to touch.** The app never moves, renames or deletes your originals. Thumbnails and other derived files are kept separately, in `.archivesystem/` under each media root and in the app data folder.
- **Too private for the cloud.** The database, vector store and models all run on your machine, and the service listens only on `127.0.0.1`.

<details>
<summary>More screens: library, 3D clusters, single-image view</summary>

![Library: folder tree, thumbnail grid, EXIF and similarity search](docs/images/library.webp)

![3D clusters: images grouped by visual similarity](docs/images/clusters.webp)

![Single-image view: histogram, white balance and basic adjustments](docs/images/loupe.webp)

</details>

## Features

| Feature | Description |
| --- | --- |
| Browse and filter | Filter by folder, camera, lens, format or date; use tags, collections and saved views |
| Semantic search | Search by text or by image, within chosen folders and media types |
| Similarity clusters | Group similar images and organise them in a rotatable 3D space |
| RAW and video | Preview RAW files and adjust them non-destructively; create video proxies with LUTs, detect shots and extract keyframes |
| Verified copy | Copy from multiple sources to multiple destinations with per-file hash checks, pause and resume |
| Storage maintenance | Relink missing media; derived-file cleanup is planned first and runs only after you confirm |

## Architecture

| Layer | Technology | Role |
| --- | --- | --- |
| Desktop | Tauri 2, Rust | Window, video playback, starting and stopping the backend |
| Frontend | React 19, TypeScript | Four workspaces: copy, import, library and management |
| Backend | FastAPI, Python 3.12 | 123 endpoints, organised by domain: assets, jobs, video, storage and others |
| Data | SQLite, Qdrant | SQLite holds all metadata; Qdrant only handles vector search |
| Models and tools | OpenCLIP, DINOv2, TransNetV2, FFmpeg, LibRaw | Embeddings, shot detection, transcoding, RAW decoding |

See the [architecture reference](ARCHITECTURE_REFERENCE.md) (in Chinese) for modules and call paths.

## Key design decisions

- **SQLite is the single source of truth.** The vector store can be rebuilt if it breaks. The cost is that the two can fall out of step, so the diagnostics page includes a consistency check.
- **All long-running jobs share one runtime.** Scanning, embedding, video and copy jobs follow the same rules for pause, cancel and retry. [Details](docs/job-runtime-boundaries.md) (in Chinese)
- **API types are generated from the backend.** If the backend changes and the frontend does not, an automated check fails. [Details](docs/api-contract-boundaries.md) (in Chinese)
- **Large sets are clustered approximately.** Above 3,000 images, the layout uses at most 512 representative points, trading precision for bounded memory use.

## Tests

Results on Windows 11, 23 December 2026:

| Check | Result |
| --- | --- |
| Python | 568 passed, 1 skipped (needs a camera manufacturer's LUT that is not included) |
| Frontend components / browser interaction | 206 / 15 passed |
| Rust | 18 passed |

GitHub Actions runs all of these except Rust on every push to the main branch. **Not yet measured:** search accuracy, and speed and GPU memory use on large libraries.

## Getting started

You need Windows 11, Conda, WebView2 and the Rust MSVC toolchain. GPU video processing needs an NVIDIA card.

```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
.\scripts\windows\setup.ps1      # Set up the environment, download tools and models (large), build the frontend
.\scripts\windows\start.ps1      # Start
.\scripts\windows\stop.ps1       # Stop
```

On first use, import a folder, then start the metadata, thumbnail and embedding jobs in that order. Text and image search work once the embedding job has finished.

<details>
<summary>Development, offline use and troubleshooting</summary>

```powershell
.\scripts\windows\setup.ps1 -Dev           # Add quality tools and the test browser
.\scripts\windows\verify.ps1 -Full         # Run all checks
conda run -n archivesystem npm --prefix frontend run tauri:dev
conda run -n archivesystem python -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000
```

To work offline, prepare `models\openclip` first, then set the environment variable `ARCHIVE_DINOV2_ENABLED=0`. When running the backend on its own, also set `ARCHIVE_OPENCLIP_AUTO_DOWNLOAD=0`; the desktop app always sets it to 1. For other environment variables, see [.env.example](.env.example).

| Purpose | Location |
| --- | --- |
| Desktop app API | `http://127.0.0.1:8001/api/status` |
| Backend running on its own | `http://127.0.0.1:8000/api/status` |
| Backend log | `archive_data\run\backend.log` |
| Launcher log | `archive_data\logs\launcher.log` |

</details>

## Known limitations

- Windows only. There is no installer, so it must be set up from source.
- Built for one user on one machine. There are no accounts, and the database and thumbnails are not encrypted.
- Camera manufacturers' LUTs are not included; the setup script downloads them from the manufacturers. Footage shot in a log profile that still has no matching LUT cannot be turned into proxies; see [LUT sources](backend/app/domains/video/luts/builtin/SOURCES.md) (in Chinese).
- Without ExifTool, only basic metadata such as camera model and dimensions is available.
- The CUDA video worker must be compiled separately (`native/video_worker`). Without it, the app falls back to FFmpeg / PyTorch.

## Copyright

The code in this repository is published as a portfolio piece. All rights reserved. Third-party components are not included in this repository; they are downloaded during setup and used under their own licences.

<details>
<summary>Licences of the main third-party components</summary>

| Component | Licence |
| --- | --- |
| FastAPI, Pydantic, React, OpenCLIP (code), TransNetV2 (PyTorch version), rawpy | MIT |
| PyTorch, SciPy, scikit-learn, PySceneDetect, umap-learn | BSD |
| Transformers, Qdrant, DINOv2 weights | Apache-2.0 |
| Tauri | Apache-2.0 / MIT |
| OpenCLIP ViT-bigG-14 (LAION-2B) weights | MIT |
| LibRaw, 7-Zip | LGPL (7-Zip also has the unRAR restriction) |
| pillow-heif (prebuilt package) | GPL-2.0 |
| FFmpeg (Conda build), mpv | GPL |
| ExifTool | GPL / Artistic |

</details>
