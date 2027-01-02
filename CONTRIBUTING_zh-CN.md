# LabelU 贡献与开发指南

[English](./CONTRIBUTING.md) | 简体中文

感谢你为 LabelU 做出贡献！本文档介绍当前仓库架构、本地开发方式、Render PR 预览环境、统一发布流程以及 `@labelu/*` SDK 依赖同步机制。

---

## 1. 仓库架构

LabelU 为前后端一体化仓库，可复用的标注编辑器 SDK 维护在 `labelU-Kit`：

| 仓库 / 目录 | 职责说明 |
| --- | --- |
| `opendatalab/labelU`（`labelu/`） | FastAPI 后端服务、SQLite/MySQL 存储、多格式导出、S3 数据源导入、AI 自动标注接入及前端静态资源托管 |
| `opendatalab/labelU`（`frontend/`） | 独立的 LabelU Web 前端应用（React 18 + Ant Design 5 + Vite 4 + pnpm 9），消费 npm 上发布的 `@labelu/*` 包 |
| `opendatalab/labelU`（`model_server/`） | AI 自动标注参考模型服务（Florence-2、GroundingDINO + SAM ViT-B、SAM 3） |
| [`opendatalab/labelU-Kit`](https://github.com/opendatalab/labelU-Kit) | 可复用 React 标注组件 SDK Monorepo（`packages/*`，发布为 `@labelu/*` npm 包）与 [在线 Playground](https://opendatalab.github.io/labelU-Kit/)（`apps/website`） |

**如何判断 PR 应该提向哪个仓库？**
- **后端接口、LabelU Web 页面与交互、应用级文案（i18n）、Docker / CI**：直接向 **`opendatalab/labelU`** 提交 PR（前后端改动可在同一个 PR 中原子提交）。
- **画布/音视频标注引擎或通用 React 标注组件（`@labelu/*`）**：向 **`opendatalab/labelU-Kit`** 提交 PR。SDK 发布到 npm 后，`labelU` 会自动同步更新。

---

## 2. 本地开发

### 环境要求

- **Python >= 3.11** 与 **[uv](https://docs.astral.sh/uv/getting-started/installation/)**
- **Node.js 22** 与 **pnpm 9**

### 后端环境

```bash
git clone https://github.com/opendatalab/labelU.git
cd labelU

# 按 uv.lock 安装运行与测试依赖
uv sync --frozen --group test

# 配置环境变量
cp .env.example .env
# 按需设置 PASSWORD_SECRET_KEY（可用 openssl rand -hex 32 生成）、MEDIA_HOST、DATABASE_URL

# 运行后端测试（--frozen 避免改动 uv.lock）
uv run --frozen --group test pytest
```

### 前端环境（`frontend/`）

```bash
cd frontend
pnpm install --frozen-lockfile
```

- **热更新联调模式（推荐）：**
  `frontend/vite.config.ts` 默认将 `/api` 和 `/ws` 代理到 `http://127.0.0.1:8002`。
  ```bash
  # 终端 1（仓库根目录）
  uv run uvicorn labelu.main:app --reload --port 8002

  # 终端 2（frontend/ 目录）
  cd frontend && pnpm start
  # 启动 Vite 开发服务器，访问 http://localhost:3004
  ```
- **构建产物嵌入后端单服务运行：**
  ```bash
  cd frontend
  pnpm build
  node ./scripts/inject_frontend_info.js
  cp -R dist/* ../labelu/internal/statics/
  cd ..
  uv run uvicorn labelu.main:app --reload
  # 同时提供前端页面与后端 API，访问 http://localhost:8000
  ```
  > 说明：`labelu/internal/statics/` 下除 `__init__.py` 外的构建产物均在 `.gitignore` 中忽略，CI 与 Docker 构建时会自动编译并打包。

### 应用级国际化（`frontend/src/locales/`）

- LabelU 应用级翻译文案存放在 `frontend/src/locales/en-US.json` 和 `frontend/src/locales/zh-CN.json`。
- `frontend/src/locales/index.ts` 在应用启动时（`frontend/src/index.tsx` 加载 `App` 之前）通过 `i18n.addResourceBundle(..., true, true)` 将应用文案合并到 `@labelu/i18n` 实例中。
- 原有 `@labelu/i18n` 中的 SDK 与基础词条会完整保留，后续 LabelU 前端 PR 新增或修改页面文案只需修改本地 JSON 文件，**无需再向 `labelU-Kit` 提 PR**。

### 使用与升级 `@labelu/*` SDK

- `frontend/package.json` 固定锁定所有 `@labelu/*` npm 包的精确版本（不含 `workspace:*`）。
- 当 `opendatalab/labelU-Kit` 发布新版本时，`.github/workflows/sync-kit-deps.yml` 会自动创建/更新 PR 同步 `frontend/package.json` 与 `frontend/pnpm-lock.yaml` 并验证构建。
- 如需本地手动升级某个 SDK 包：
  ```bash
  cd frontend
  pnpm add -E @labelu/image-annotator-react@<version>
  pnpm build
  ```

### Docker 多阶段构建

```bash
docker build -t labelu .
docker run -p 8000:8000 -e MEDIA_HOST=http://localhost:8000 labelu
```

---

## 3. PR 预览环境（Render）

`.github/workflows/pr-preview.yml` 使用多阶段 `docker/Dockerfile.preview` 编译 PR 自身的 `frontend/` 与后端代码，推送镜像至 `docker.shlab.tech/public/labelu`，并在 Render 免费层自动部署临时预览服务：

- **访问地址**：`https://labelu-pr-<number>.onrender.com`（Swagger 接口文档位于 `/docs`）
- **演示账号**：`demo@example.com` / `Demo123456`（预置 `[Preview] Image Annotation Demo` 与 `[Preview] Audio Annotation Demo` 示例任务）
- **同仓库 PR**：打开或推送代码时自动部署（纯文档 `*.md` / `docs/**` / `.github/**` 变更及草稿 PR 跳过），PR 关闭或合并后自动销毁。
- **外部 Fork PR**：基于安全原则不使用 `pull_request_target`。维护者（`OWNER`/`MEMBER`/`COLLABORATOR`）审阅代码后，可在 PR 下评论：
  - `/preview` — 构建并部署预览环境
  - `/preview destroy`（或 `/preview clean`）— 销毁预览服务
- **自动兜底清理**：每日定时任务（UTC `04:00`）自动回收已关闭 PR 残留的预览服务，也支持通过 `workflow_dispatch` 手动执行 `deploy` / `destroy` / `reap`。

---

## 4. 发布与依赖同步工作流

### 单仓库统一发布（`.github/workflows/release.yml`）

推送至 `main`（正式版）或 `alpha`（预发布版）时自动触发，也支持 `workflow_dispatch` 手动触发：

1. **`prepare`**：基于 [Conventional Commits](https://www.conventionalcommits.org/) 运行 `semantic-release --dry-run` 计算 `NEXT_VERSION`（`feat:` 递增次版本，`fix:`/`perf:` 递增修订号，`BREAKING CHANGE:` 递增主版本）。
2. **`build`**：
   - 构建 `frontend/`（`pnpm install --frozen-lockfile && pnpm build`），注入 `frontend_version.js` 并将 `frontend/dist/*` 复制到 `labelu/internal/statics/`。
   - 注入 `backend_version.js`，运行 `uv sync --frozen --group test` 与 `uv run --frozen --group test pytest`。
   - 更新 `pyproject.toml` 与 `labelu/version.py` 版本号，通过 `uv build` 构建 `.whl` 与 `.tar.gz`（借助 `[tool.hatch.build] artifacts` 包含前端静态资源），并校验 `index.html`、`frontend_version.js`、`backend_version.js` 已完整打入包内。
3. **`publish-pypi`**：
   - 优先使用 **PyPI OIDC Trusted Publishing**（`pypa/gh-action-pypi-publish@release/v1`，`permissions: id-token: write`，附带 PEP 740 签名证明）。
   - 若 `pypi.org` 尚未配置 Trusted Publisher，自动回退使用 `secrets.PYPI_TOKEN`（`attestations: false`、`skip-existing: true`）；待配置完成后自动切换为 OIDC，无需修改工作流文件。
4. **`release`**：运行 `semantic-release --yes` 创建 Git 标签与 GitHub Release（附带 `.whl` 与 `.tar.gz`）、提交版本更新 `[skip ci]`，并发送可选的发布通知（`continue-on-error: true`）。

### `@labelu/*` SDK 自动同步与 Dependabot

- **事件驱动同步（`.github/workflows/sync-kit-deps.yml`）**：监听 `opendatalab/labelU-Kit` 发布后触发的 `repository_dispatch`（`kit-packages-released`），也支持 `workflow_dispatch` 手动触发。自动更新 `frontend/package.json` 与 `frontend/pnpm-lock.yaml`，验证 `pnpm install --frozen-lockfile && pnpm build`，并创建/更新 PR（`chore/sync-labelu-kit-deps`），同步触发 Render 预览验证。
- **每周兜底检查（`.github/dependabot.yml`）**：仅追踪 `/frontend` 下 `@labelu/*` 的版本更新（`allow: [{ dependency-name: "@labelu/*" }]`，合并到 `labelu-kit` 分组 PR）；GitHub 安全更新不受限制，保持开启。

### 在线演示版分支（`online`）

- `online` 分支维护 [https://labelu.shlab.tech/](https://labelu.shlab.tech/) 在线演示环境（含 SSO 登录与 Demo 体验逻辑）。
- `.github/workflows/release-online.yml` 在推送到 `online` 分支（变更涉及 `frontend/**` 或该工作流）或手动 `workflow_dispatch` 时运行：
  1. 校验 4 个必需密钥（`VITE_SSO_CLIENT_ID`、`VITE_SSO_ORIGIN`、`GL_TRIGGER_TOKEN`、`GI_LABELU_PROJECT_ID`）。
  2. 以 `VITE_IS_ONLINE=true` 构建 `frontend/`，生成 `frontend_version.js` 并打包 `frontend.zip`（内含 `./dist`）。
  3. 在 `opendatalab/labelU` 发布 prerelease（`frontend-online-YYYYMMDD-<run_number>`）并上传 `frontend.zip`。
  4. 调用 `gitlab.shlab.tech` 的 `self-host` 流水线触发器，传入 `variables[frontend_url]=https://github.com/opendatalab/labelU/releases/download/<tag>/frontend.zip`。

---

## 5. 提交与 PR 规范

- 请遵循 **Conventional Commits**（`feat:`、`fix:`、`perf:`、`refactor:`、`docs:`、`ci:`、`chore:`），以便 `semantic-release` 准确生成版本号与变更日志。
- 提交 PR 前请确认：
  - 后端变更：运行 `uv run --frozen --group test pytest` 通过。
  - 前端变更：运行 `cd frontend && pnpm install --frozen-lockfile && pnpm build` 通过。
  - 新增/修改界面文案：同步更新 `frontend/src/locales/en-US.json` 和 `frontend/src/locales/zh-CN.json`。
