<div align="center">
<article style="display: flex; flex-direction: column; align-items: center; justify-content: center;">
    <p align="center"><img width="300" src="https://user-images.githubusercontent.com/25022954/209616423-9ab056be-5d62-4eeb-b91d-3b20f64cfcf8.svg" /></p>
    <h1 style="width: 100%; text-align: center;"></h1>
    <p align="center">
        English | <a href="./README_zh-CN.md" >简体中文</a>
    </p>
</article>
</div>

## Product Introduction

LabelU is a comprehensive data annotation platform designed for handling multimodal data. It offers a range of advanced annotation tools and efficient workflows, making it easier for users to tackle annotation tasks involving images, videos, and audio. LabelU is tailored to meet the demands of complex data analysis and model training.

## Key Features

### Versatile Image Annotation Tools
LabelU provides a comprehensive set of tools for image annotation, including 2D bounding boxes, semantic segmentation, polylines, and keypoints. These tools can flexibly address a variety of image processing tasks, such as object detection, scene analysis, image recognition, and machine translation, helping users efficiently identify, annotate, and analyze images.

### Powerful Video Annotation Capabilities
In the realm of video annotation, LabelU showcases impressive processing capabilities, supporting video segmentation, video classification, and video information extraction. It is highly suitable for applications such as video retrieval, video summarization, and action recognition, enabling users to easily handle long-duration videos, accurately extract key information, and support complex scene analysis, providing high-quality annotated data for subsequent model training.

### Efficient Audio Annotation Tools
Audio annotation tools are another key feature of LabelU. These tools possess efficient and precise audio analysis capabilities, supporting audio segmentation, audio classification, and audio information extraction. By visualizing complex sound information, LabelU simplifies the audio data processing workflow, aiding in the development of more accurate models.

### Artificial Intelligence Assisted Labelling
LabelU supports one-click loading of pre-annotated data, which can be refined and adjusted according to actual needs. This feature improves the efficiency and accuracy of annotation.

### AI Auto-Annotation
LabelU integrates AI model services for automatic annotation of image data. Click the "AI Annotate" button on the annotation page to have the model automatically detect and segment objects. Supports batch annotation for entire tasks with real-time progress tracking. Three reference model servers are provided out of the box:

- **Florence-2** — lightweight, CPU-friendly (~4GB VRAM)
- **GroundingDINO + SAM ViT-B** — high-quality detection + segmentation (~4GB VRAM)
- **SAM 3** — state-of-the-art unified model (~8GB VRAM, requires high-end GPU)

See [`model_server/README.md`](./model_server/README.md) for setup instructions.

### S3 Data Source Import
LabelU supports importing annotation data directly from S3-compatible object storage (AWS S3, MinIO, etc.). Configure data source connections in the task settings, browse and preview files, then import selected files or all files under a path with one click.


https://github.com/user-attachments/assets/0fa5bc39-20ba-46b6-9839-379a49f692cf


## Features

- Simplicity: Provides a variety of image annotation tools that can be annotated through simple visual configuration.
- Flexibility: A variety of tools can be freely combined to meet most image, video, and audio annotation needs.
- Universality: Supports exporting to various data formats, including JSON, COCO, MASK.

## Repository Architecture

LabelU is a unified full-stack repository containing both the Python backend and the React web application:

```text
labelU/
├── labelu/                  # FastAPI backend, SQLite/MySQL persistence, static asset serving
├── frontend/                # LabelU Web App (React + Vite + pnpm, consumes @labelu/* SDKs)
│   └── src/locales/         # App-level en-US / zh-CN translations merged into @labelu/i18n
├── model_server/            # Reference AI auto-annotation model servers (Florence-2, GroundingDINO+SAM, SAM 3)
├── docker/                  # PR preview multi-stage Dockerfile and entrypoint
├── Dockerfile               # Standalone multi-stage Docker build (frontend + backend)
└── .github/workflows/       # Unified release, Render PR preview, and @labelu/* SDK sync workflows
```

Reusable React annotation SDKs (`@labelu/*`, published on npm) and the interactive SDK Playground live in the companion repository **[opendatalab/labelU-Kit](https://github.com/opendatalab/labelU-Kit)** ([live Playground](https://opendatalab.github.io/labelU-Kit/)).

## Getting started

- <a href="https://opendatalab.github.io/labelU-Kit/">
    <button>Try LabelU annotation toolkit</button>
</a>

- <a href="https://labelu.shlab.tech/">
    <button>Try LabelU online</button>
</a>

### Local deployment

1. Install [Miniconda](https://docs.conda.io/en/latest/miniconda.html). Choose the corresponding operating system type and download it for installation.

> **Note:** If your system is macOS with an Intel chip, please install [Miniconda for Intel x86_64](https://repo.anaconda.com/miniconda/).

2. Create a Python 3.11 environment (choose the default `y` for prompts):

```bash
conda create -n labelu python=3.11
```

> **Note:** On Windows, run this command in Anaconda Prompt.

3. Activate the environment:

```bash
conda activate labelu
```

4. Install LabelU:

```bash
pip install labelu
```

> To install a specific version: `pip install labelu==<version>`

Install LabelU with MySQL support:

```bash
pip install labelu[mysql]

# Or install labelu and mysqlclient separately
# pip install labelu mysqlclient
```

5. Run LabelU:

```bash
labelu
```

> If you need to use a MySQL database after upgrading from version 1.x, run the following command to migrate data from the built-in SQLite database to MySQL:

```bash
DATABASE_URL=mysql://<username>:<password>@<host>/<your dbname> labelu migrate_to_mysql
```

6. Visit [http://localhost:8000/](http://localhost:8000/) and you are ready to go.

### Docker deployment

Build and run the unified multi-stage image (compiles `frontend/` and bundles it into the FastAPI server):

```bash
docker build -t labelu .
docker run -p 8000:8000 -e MEDIA_HOST=http://localhost:8000 labelu
```

### Local development

Prerequisites: **Python >= 3.11** with [uv](https://docs.astral.sh/uv/getting-started/installation/), and **Node.js 22** with **pnpm 9**.

```bash
# Clone the repository
git clone https://github.com/opendatalab/labelU.git
cd labelU

# Install backend dependencies (including test tools)
uv sync --frozen --group test

# Copy the example environment file and configure it
cp .env.example .env
# Edit .env and set your values:
#   PASSWORD_SECRET_KEY  - JWT secret key, generate with: openssl rand -hex 32
#   MEDIA_HOST           - Media server URL (default: http://localhost:8000)
#   DATABASE_URL         - Database connection URL (default: sqlite:///data/labelu.sqlite)
```

**Option A — Full-stack hot reload (recommended for UI development):**

```bash
# Terminal 1: start the FastAPI backend on port 8002 (matching frontend/vite.config.ts proxy)
uv run uvicorn labelu.main:app --reload --port 8002

# Terminal 2: start the Vite frontend dev server on http://localhost:3004
cd frontend
pnpm install --frozen-lockfile
pnpm start
```

**Option B — Single-server build (serves built frontend from `labelu/internal/statics/`):**

```bash
# Build frontend and copy static assets into the backend
cd frontend
pnpm install --frozen-lockfile
pnpm build
cp -R dist/* ../labelu/internal/statics/
cd ..

# Start LabelU on http://localhost:8000
uv run uvicorn labelu.main:app --reload
```

**Run backend tests:**

```bash
uv run --frozen --group test pytest
```

For frontend conventions (app-level i18n in `frontend/src/locales/`, `@labelu/*` SDK updates), PR Preview environments on Render, and release/CI workflows, see **[`CONTRIBUTING.md`](./CONTRIBUTING.md)** and **[`frontend/README.md`](./frontend/README.md)**.

## Quick start

- [Guidance](https://opendatalab.github.io/labelU)

## API documentation

- [Text annotation module API (Chinese)](docs/text-annotation-api.md)

## Annotation format

- [Documentation](https://opendatalab.github.io/labelU/#/schema)

## Contributing

Contributions are welcome! Please read [`CONTRIBUTING.md`](./CONTRIBUTING.md) ([中文贡献指南](./CONTRIBUTING_zh-CN.md)) for:

- Local backend + frontend development setup and app-level i18n conventions
- Automatic Render PR preview environments (`https://labelu-pr-<number>.onrender.com`, `/preview` command for fork PRs)
- Single-repo release (`release.yml`), automated `@labelu/*` SDK sync (`sync-kit-deps.yml` & Dependabot), and the `online` branch workflow

## Citation

```bibtex
@article{he2024opendatalab,
  title={Opendatalab: Empowering general artificial intelligence with open datasets},
  author={He, Conghui and Li, Wei and Jin, Zhenjiang and Xu, Chao and Wang, Bin and Lin, Dahua},
  journal={arXiv preprint arXiv:2407.13773},
  year={2024}
}
```

## Communication

Welcome to the OpenDataLab official WeChat group!

<p align="center">
    <img width="400" height="400" alt="20260228-175257" src="https://github.com/user-attachments/assets/8c2a5c23-1a09-4548-b2be-23e75cbc9530" />
</p>

## Links

- [LabelU-Kit](https://github.com/opendatalab/labelU-Kit) — Reusable React annotation SDKs (`@labelu/*`) and [interactive Playground](https://opendatalab.github.io/labelU-Kit/)
- [LabelLLM](https://github.com/opendatalab/LabelLLM) — An open-source LLM dialogue annotation platform
- [MinerU](https://github.com/opendatalab/MinerU) — A one-stop open-source high-quality data extraction tool

## License

This project is released under the [Apache 2.0 license](./LICENSE).
