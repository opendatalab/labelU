# Contributing to LabelU

English | [简体中文](./CONTRIBUTING_zh-CN.md)

Thank you for contributing to LabelU! This guide covers repository architecture, local development, PR preview environments, releases, and SDK dependency synchronization.

---

## 1. Repository Architecture

LabelU is a unified full-stack repository; reusable annotation editor SDKs live in `labelU-Kit`:

| Repository / Path | Responsibility |
| --- | --- |
| `opendatalab/labelU` (`labelu/`) | FastAPI backend, SQLite/MySQL persistence, export formats, S3 data source import, AI auto-annotation client, static frontend serving |
| `opendatalab/labelU` (`frontend/`) | Standalone LabelU Web App (React 18, Ant Design 5, Vite 4, pnpm 9) consuming published `@labelu/*` npm packages |
| `opendatalab/labelU` (`model_server/`) | Reference AI auto-annotation model servers (Florence-2, GroundingDINO + SAM ViT-B, SAM 3) |
| [`opendatalab/labelU-Kit`](https://github.com/opendatalab/labelU-Kit) | Reusable React annotation SDK monorepo (`packages/*`) published as `@labelu/*` on npm + [Playground](https://opendatalab.github.io/labelU-Kit/) (`apps/website`) |

**Where should your PR go?**
- **Backend APIs, LabelU Web App pages/UX, app-level i18n, Docker/CI**: open a PR directly in **`opendatalab/labelU`** (backend + frontend changes can land atomically in a single PR!).
- **Canvas/media annotation engines or shared React SDK components (`@labelu/*`)**: open a PR in **`opendatalab/labelU-Kit`**. Once released on npm, `labelU` automatically syncs the updated `@labelu/*` versions.

---

## 2. Local Development

### Prerequisites

- **Python >= 3.11** and **[uv](https://docs.astral.sh/uv/getting-started/installation/)**
- **Node.js 22** and **pnpm 9**

### Backend Setup

```bash
git clone https://github.com/opendatalab/labelU.git
cd labelU

# Install runtime, dev, and test dependencies from uv.lock
uv sync --frozen --group test

# Configure local environment
cp .env.example .env
# Set PASSWORD_SECRET_KEY (e.g. openssl rand -hex 32), MEDIA_HOST, DATABASE_URL

# Run the backend test suite (keeps uv.lock untouched)
uv run --frozen --group test pytest
```

### Frontend Setup (`frontend/`)

```bash
cd frontend
pnpm install --frozen-lockfile
```

- **Hot-reload development (recommended):**
  `frontend/vite.config.ts` proxies `/api` and `/ws` to `http://127.0.0.1:8002`.
  ```bash
  # Terminal 1 (repo root)
  uv run uvicorn labelu.main:app --reload --port 8002

  # Terminal 2 (frontend/)
  cd frontend && pnpm start
  # Opens Vite dev server on http://localhost:3004
  ```
- **Production bundle served by FastAPI:**
  ```bash
  cd frontend
  pnpm build
  node ./scripts/inject_frontend_info.js
  cp -R dist/* ../labelu/internal/statics/
  cd ..
  uv run uvicorn labelu.main:app --reload
  # Serves both frontend and API on http://localhost:8000
  ```
  > Note: Generated files in `labelu/internal/statics/` (everything except `__init__.py`) are gitignored locally and built automatically in CI and Docker.

### App-Level i18n (`frontend/src/locales/`)

- App-specific translations live in `frontend/src/locales/en-US.json` and `frontend/src/locales/zh-CN.json`.
- `frontend/src/locales/index.ts` merges them into `@labelu/i18n` at startup (loaded before `App` in `frontend/src/index.tsx`) via `i18n.addResourceBundle(..., true, true)`.
- All existing SDK and base keys from `@labelu/i18n` remain intact, while LabelU Web App PRs can add or override UI strings locally without touching `labelU-Kit`.

### Working with `@labelu/*` SDK Updates

- `frontend/package.json` pins exact published npm versions of all `@labelu/*` packages (no `workspace:*` references).
- When `labelU-Kit` publishes a release, `.github/workflows/sync-kit-deps.yml` automatically opens/updates a PR in `labelU` updating `frontend/package.json` and `frontend/pnpm-lock.yaml` after verifying `pnpm build`.
- To bump a package manually during development:
  ```bash
  cd frontend
  pnpm add -E @labelu/image-annotator-react@<version>
  pnpm build
  ```

### Multi-Stage Docker Build

```bash
docker build -t labelu .
docker run -p 8000:8000 -e MEDIA_HOST=http://localhost:8000 labelu
```

---

## 3. PR Preview Environments (Render)

`.github/workflows/pr-preview.yml` builds a multi-stage image (`docker/Dockerfile.preview` — compiles `frontend/` and bundles it with the PR's backend), pushes it to `docker.shlab.tech/public/labelu`, and deploys an ephemeral free-tier preview on Render:

- **URL**: `https://labelu-pr-<number>.onrender.com` (Swagger API docs at `/docs`)
- **Demo credentials**: `demo@example.com` / `Demo123456` (pre-seeded with `[Preview] Image Annotation Demo` and `[Preview] Audio Annotation Demo` tasks)
- **Same-repo PRs**: automatically deploy on open/push (skipped for docs-only `*.md` / `docs/**` / `.github/**` changes and draft PRs) and automatically destroy when the PR is closed/merged.
- **External fork PRs**: fork PRs cannot access deployment secrets on `pull_request` (and `pull_request_target` is never used). After reviewing the diff, a maintainer (`OWNER`/`MEMBER`/`COLLABORATOR`) can comment:
  - `/preview` — build and deploy the PR preview
  - `/preview destroy` (or `/preview clean`) — tear down the Render service
- **Cleanup**: closed PR services are destroyed on PR close and also swept daily by the scheduled `reap` job (`0 4 * * *` UTC), or manually via `workflow_dispatch` (`deploy` / `destroy` / `reap`).

---

## 4. Release & Dependency Sync Workflows

### Single-Repo Release (`.github/workflows/release.yml`)

Triggered on pushes to `main` (stable releases) and `alpha` (prereleases), or manually via `workflow_dispatch`:

1. **`prepare`**: runs `semantic-release --dry-run` using [Conventional Commits](https://www.conventionalcommits.org/) (`feat:` -> minor, `fix:`/`perf:` -> patch, `BREAKING CHANGE:` -> major) to compute `NEXT_VERSION`.
2. **`build`**:
   - Installs and builds `frontend/` (`pnpm install --frozen-lockfile && pnpm build`), injects `frontend_version.js`, and copies `frontend/dist/*` into `labelu/internal/statics/`.
   - Injects `backend_version.js`, runs `uv sync --frozen --group test` and `uv run --frozen --group test pytest`.
   - Bumps `pyproject.toml` and `labelu/version.py`, builds the Python sdist and wheel via `uv build` (bundling `labelu/internal/statics/**` via `[tool.hatch.build] artifacts`), and asserts that `index.html`, `frontend_version.js`, and `backend_version.js` are present inside the built distributions.
3. **`publish-pypi`**:
   - Attempts **PyPI OIDC Trusted Publishing** first via `pypa/gh-action-pypi-publish@release/v1` (`permissions: id-token: write`, with PEP 740 attestations).
   - Automatically falls back to `secrets.PYPI_TOKEN` (`attestations: false`, `skip-existing: true`) if Trusted Publishing is not yet registered on `pypi.org`. Once registered, OIDC takes over automatically with zero workflow changes.
4. **`release`**: runs `semantic-release --yes` to tag the commit, publish the GitHub Release with `.whl` and `.tar.gz` assets, commit version bumps `[skip ci]`, and send the optional release webhook notification (`continue-on-error: true`).

### Automated `@labelu/*` SDK Sync & Dependabot

- **Push-based sync (`.github/workflows/sync-kit-deps.yml`)**: listens for `repository_dispatch` (`types: [kit-packages-released]`) sent by `opendatalab/labelU-Kit` after npm publish (also runnable via `workflow_dispatch`). Updates matching `@labelu/*` versions in `frontend/package.json` + `frontend/pnpm-lock.yaml`, verifies `pnpm install --frozen-lockfile && pnpm build`, and opens/updates a PR (`chore/sync-labelu-kit-deps`) — which automatically receives a Render PR preview.
- **Scheduled fallback (`.github/dependabot.yml`)**: runs weekly for `/frontend` (`npm`) with `allow: [{ dependency-name: "@labelu/*" }]` grouped under `labelu-kit`, so Dependabot version updates only track `@labelu/*` packages (GitHub Dependabot security updates remain enabled separately).

### Hosted Online Demo Branch (`online`)

- The `online` branch hosts the frontend configuration for [https://labelu.shlab.tech/](https://labelu.shlab.tech/) (SSO login and demo mode).
- `.github/workflows/release-online.yml` triggers on pushes to `online` (touching `frontend/**` or the workflow itself) or `workflow_dispatch`:
  1. Validates the 4 required repository secrets (`VITE_SSO_CLIENT_ID`, `VITE_SSO_ORIGIN`, `GL_TRIGGER_TOKEN`, `GI_LABELU_PROJECT_ID`).
  2. Builds `frontend/` with `VITE_IS_ONLINE=true`, injects `frontend_version.js`, and packages `frontend.zip` (`./dist`).
  3. Publishes a prerelease (`frontend-online-YYYYMMDD-<run_number>`) on `opendatalab/labelU` with `frontend.zip`.
  4. Triggers the `gitlab.shlab.tech` `self-host` deployment pipeline with `variables[frontend_url]=https://github.com/opendatalab/labelU/releases/download/<tag>/frontend.zip`.

---

## 5. Commit & Pull Request Conventions

- Use **Conventional Commits** (`feat:`, `fix:`, `perf:`, `refactor:`, `docs:`, `ci:`, `chore:`) so `semantic-release` generates accurate versions and release notes.
- Before opening a PR:
  - Backend changes: run `uv run --frozen --group test pytest`.
  - Frontend changes: run `cd frontend && pnpm install --frozen-lockfile && pnpm build`.
  - UI copy changes: add matching keys to both `frontend/src/locales/en-US.json` and `frontend/src/locales/zh-CN.json`.
