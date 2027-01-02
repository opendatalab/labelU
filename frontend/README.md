# LabelU Frontend

Standalone React + TypeScript + Vite web application for [LabelU](../README.md). Reusable annotation editors (`@labelu/*`) are installed from npm and maintained in [opendatalab/labelU-Kit](https://github.com/opendatalab/labelU-Kit).

> For full-stack workflows (backend setup, Render PR previews, unified releases, and SDK sync), see [`../CONTRIBUTING.md`](../CONTRIBUTING.md) ([中文指南](../CONTRIBUTING_zh-CN.md)).

## Prerequisites

- **Node.js 22**
- **pnpm 9** (`npm i -g pnpm@9` or `corepack enable`)

## Quick Start

Install dependencies with the locked standalone `pnpm-lock.yaml`:

```bash
cd frontend
pnpm install --frozen-lockfile
```

### Hot-Reload Development (`pnpm start`)

`vite.config.ts` proxies `/api` and `/ws` to `http://127.0.0.1:8002`. Start the FastAPI backend on port `8002` from the repository root, then run Vite:

```bash
# Terminal 1 (repo root): start backend on port 8002
uv run uvicorn labelu.main:app --reload --port 8002

# Terminal 2 (frontend/): start Vite dev server on http://localhost:3004
cd frontend
pnpm start
```

### Production Build & Backend Static Bundling

```bash
cd frontend
pnpm build

# Optional: inject window.__frontend version metadata into dist/frontend_version.js
node ./scripts/inject_frontend_info.js

# Copy built static assets into the FastAPI backend
cp -R dist/* ../labelu/internal/statics/
```

Files copied into `labelu/internal/statics/` (except `__init__.py`) are gitignored locally and automatically built & bundled into Python wheels/sdists and Docker images in CI.

## Available Scripts

| Command | Description |
| --- | --- |
| `pnpm start` | Start Vite dev server on `http://localhost:3004` (proxies `/api` and `/ws` to `127.0.0.1:8002`) |
| `pnpm build` | Build production assets into `frontend/dist/` |
| `pnpm preview` | Preview the built `frontend/dist/` bundle on `http://localhost:3007` |
| `pnpm type-check` | Run `tsc --noEmit` |
| `pnpm openapi` | Regenerate TypeScript API types via `openapi.config.ts` |

## App-Level i18n (`src/locales/`)

LabelU app translations are decoupled from `@labelu/i18n`:

- **`@labelu/i18n`** (in `opendatalab/labelU-Kit`) provides base and annotation-SDK translations.
- **`frontend/src/locales/en-US.json`** and **`frontend/src/locales/zh-CN.json`** hold LabelU web-app translations.
- **`frontend/src/locales/index.ts`** merges both JSON files onto `@labelu/i18n`'s shared `i18n` instance at startup (imported before `App` in `src/index.tsx`) via:
  ```ts
  i18n.addResourceBundle('en-US', 'translation', enUS, true, true);
  i18n.addResourceBundle('zh-CN', 'translation', zhCN, true, true);
  ```
- **Rule of thumb:** Add or update UI copy for LabelU pages directly in `frontend/src/locales/{en-US,zh-CN}.json` — you never need a `labelU-Kit` PR for app-level strings. Only touch `labelU-Kit/packages/i18n` when adding strings used inside the reusable SDK packages themselves.

## Working with `@labelu/*` SDK Packages

All `@labelu/*` dependencies in `frontend/package.json` are pinned to exact published npm versions:

- When `opendatalab/labelU-Kit` publishes new SDK versions, `.github/workflows/sync-kit-deps.yml` automatically opens/updates a PR in `opendatalab/labelU` bumping `frontend/package.json` + `frontend/pnpm-lock.yaml` and verifying `pnpm build`.
- `.github/dependabot.yml` also runs a weekly grouped check scoped exclusively to `@labelu/*` packages.
- To update manually:
  ```bash
  cd frontend
  pnpm add -E @labelu/image-annotator-react@latest
  pnpm build
  ```
