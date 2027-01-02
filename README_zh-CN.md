<div align="center">
<article style="display: flex; flex-direction: column; align-items: center; justify-content: center;">
    <p align="center"><img width="300" src="https://user-images.githubusercontent.com/25022954/209616423-9ab056be-5d62-4eeb-b91d-3b20f64cfcf8.svg" /></p>
    <h1 style="width: 100%; text-align: center;"></h1>
    <p align="center">
        简体中文 | <a href="./README.md" >English</a>
    </p>
</article>
</div>

## 产品介绍

LabelU 是一款综合性的数据标注平台，专为处理多模态数据而设计。该平台旨在通过提供丰富的标注工具和高效的工作流程，帮助用户更轻松地处理图像、视频和音频数据的标注任务，满足各种复杂的数据分析和模型训练需求。

## 特色功能

### 多功能图像标注工具
LabelU 为图像标注提供了全面的工具集，包括 2D 框、语义分割、多段线、关键点等多种标注方式。这些工具能够灵活应对诸如目标检测、场景分析、图像识别、机器翻译等各种图像处理任务，帮助用户高效完成图像的标识、注释和分析。

### 强大的视频标注功能
视频标注方面，LabelU 展现了强大的处理能力，支持视频分割、视频分类以及视频信息提取等功能。非常适合应用于视频检索、视频摘要、行为识别等任务，使用户能够轻松处理长时段视频，精准提取关键信息，支持复杂场景分析，为后续的模型训练提供高质量的标注数据。

### 高效的音频标注工具
音频标注工具是 LabelU 的另一大特色。该工具具备高效、精准的音频分析能力，支持音频分割、音频分类和音频信息提取。通过将复杂的声音信息直观化展示，LabelU 简化了音频数据的处理流程，助力更准确的模型开发。

### 人工智能辅助标注
LabelU 支持预标注数据的一键载入，用户可以根据实际需要对其进行细化和调整。这一特性提高了标注的效率和准确性。

### AI 自动标注
LabelU 集成了 AI 模型服务，支持图像数据的自动标注。在标注页面点击「AI 标注」按钮即可让模型自动检测和分割目标，也支持对整个任务的所有未标注样本进行批量标注，并可实时查看进度。项目内置提供了三个参考模型服务：

- **Florence-2** — 轻量级，CPU 友好（约 4GB 显存）
- **GroundingDINO + SAM ViT-B** — 高质量检测 + 分割（约 4GB 显存）
- **SAM 3** — 最新一代统一模型（约 8GB 显存，需要高端 GPU）

详见 [`model_server/README.md`](./model_server/README.md) 了解部署方式。

### S3 数据源导入
LabelU 支持从 S3 兼容对象存储（AWS S3、MinIO 等）直接导入标注数据。在任务设置中配置数据源连接，浏览和预览文件，然后一键导入选定文件或路径下的所有文件。


https://github.com/user-attachments/assets/f90e5a66-ab4d-456e-af4d-e6408a623812


https://github.com/user-attachments/assets/0fa5bc39-20ba-46b6-9839-379a49f692cf


## 特性

- 简易：提供多种图像标注工具，通过简单可视化配置即可标注。
- 灵活：多种工具可自由组合使用，满足大部分图像、视频、音频的标注需求。
- 通用：支持导出多种数据格式，包括 JSON、COCO、MASK。

## 仓库架构

LabelU 采用前后端一体化的单仓库结构，统一维护 Python 后端与 React 前端 Web 应用：

```text
labelU/
├── labelu/                  # FastAPI 后端服务、SQLite/MySQL 存储及静态资源托管
├── frontend/                # LabelU Web 前端应用（React + Vite + pnpm，消费 @labelu/* SDK）
│   └── src/locales/         # 应用级中英文文案（启动时自动合并到 @labelu/i18n）
├── model_server/            # AI 自动标注参考模型服务（Florence-2、GroundingDINO+SAM、SAM 3）
├── docker/                  # PR 预览环境多阶段 Dockerfile 与启动脚本
├── Dockerfile               # 独立多阶段 Docker 构建文件（同时构建前端与后端）
└── .github/workflows/       # 统一发布、Render PR 预览与 @labelu/* SDK 同步工作流
```

可复用的 React 标注组件 SDK（`@labelu/*` npm 包）与在线组件 Playground 维护在 **[opendatalab/labelU-Kit](https://github.com/opendatalab/labelU-Kit)**（[在线体验 Playground](https://opendatalab.github.io/labelU-Kit/)）。

## 快速开始

- <a href="https://opendatalab.github.io/labelU-Kit/">
    <button>体验标注工具</button>
</a>

- <a href="https://labelu.shlab.tech/">
    <button>体验在线版</button>
</a>

### 本地部署

1. 安装 [Miniconda](https://docs.conda.io/en/latest/miniconda.html)，选择对应的操作系统类型并下载安装。

> **注：** 如果你的系统是 macOS Intel 芯片，请安装 [Intel x86_64 版本的 Miniconda](https://repo.anaconda.com/miniconda/)。

2. 安装完毕后，在终端运行以下命令（过程中的提示选择默认 `y` 即可）：

```bash
conda create -n labelu python=3.11
```

> **注：** Windows 平台可在 Anaconda Prompt 程序中运行以上命令。

3. 激活环境：

```bash
conda activate labelu
```

4. 安装 LabelU：

安装基础版本（使用 SQLite）：

```bash
pip install labelu
```

> 安装指定版本：`pip install labelu==<版本号>`

或安装带 `mysqlclient` 的版本：

```bash
pip install labelu[mysql]

# 或手动安装 mysqlclient
# pip install labelu mysqlclient
```

5. 运行：

```bash
labelu
```

> 如果从 1.x 版本升级，同时需要使用 MySQL 数据库，请运行以下命令从内置的 SQLite 数据库迁移数据到 MySQL 数据库：

```bash
DATABASE_URL=mysql://<username>:<password>@<host>/<your dbname> labelu migrate_to_mysql
```

6. 打开浏览器，访问 [http://localhost:8000/](http://localhost:8000/) 。

### Docker 部署

使用根目录的多阶段 `Dockerfile` 一键构建前后端镜像并启动：

```bash
docker build -t labelu .
docker run -p 8000:8000 -e MEDIA_HOST=http://localhost:8000 labelu
```

### 本地开发

前置环境：**Python >= 3.11** 与 [uv](https://docs.astral.sh/uv/getting-started/installation/)，以及 **Node.js 22** 与 **pnpm 9**。

```bash
# 克隆项目
git clone https://github.com/opendatalab/labelU.git
cd labelU

# 创建虚拟环境并安装后端及测试依赖
uv sync --frozen --group test

# 复制环境变量示例文件并根据实际情况修改
cp .env.example .env
# 编辑 .env 并设置以下变量：
#   PASSWORD_SECRET_KEY  - JWT 密钥，可通过以下命令生成：openssl rand -hex 32
#   MEDIA_HOST           - 媒体服务器地址（默认：http://localhost:8000）
#   DATABASE_URL         - 数据库连接地址（默认：sqlite:///data/labelu.sqlite）
```

**方式一：前后端热更新联调（推荐用于前端开发）**

```bash
# 终端 1：在 8002 端口启动后端（与 frontend/vite.config.ts 代理配置一致）
uv run uvicorn labelu.main:app --reload --port 8002

# 终端 2：启动 Vite 前端开发服务器，访问 http://localhost:3004
cd frontend
pnpm install --frozen-lockfile
pnpm start
```

**方式二：单服务完整构建（将前端产物嵌入 `labelu/internal/statics/`）**

```bash
# 构建前端并复制静态资源到后端目录
cd frontend
pnpm install --frozen-lockfile
pnpm build
cp -R dist/* ../labelu/internal/statics/
cd ..

# 启动 LabelU，默认访问地址: http://localhost:8000
uv run uvicorn labelu.main:app --reload
```

**运行后端测试：**

```bash
uv run --frozen --group test pytest
```

关于前端目录说明（含 `frontend/src/locales/` 应用级国际化、`@labelu/*` SDK 升级）、Render PR 预览环境以及发布与依赖同步流程，请查看 **[`CONTRIBUTING_zh-CN.md`](./CONTRIBUTING_zh-CN.md)** 和 **[`frontend/README.md`](./frontend/README.md)**。

## 快速上手

- [使用说明](https://opendatalab.github.io/labelU)

## 接口文档

- [文本标注模块接口文档](docs/text-annotation-api.md)

## 标注格式

- [格式说明](https://opendatalab.github.io/labelU/#/schema)

## 参与贡献

欢迎提交 Issue 和 Pull Request！请查阅 [`CONTRIBUTING_zh-CN.md`](./CONTRIBUTING_zh-CN.md)（[English Guide](./CONTRIBUTING.md)）了解：

- 前后端本地开发、测试与应用级 i18n 规范
- Render PR 预览环境（自动部署 `https://labelu-pr-<number>.onrender.com`，Fork PR 支持 `/preview` 指令）
- 单仓库发布（`release.yml`）、`@labelu/*` SDK 自动同步（`sync-kit-deps.yml` 与 Dependabot）以及 `online` 分支说明

## 技术交流

欢迎加入 OpenDataLab 官方微信群！

<p align="center">
  <img width="400" height="400" alt="20260228-175257" src="https://github.com/user-attachments/assets/8c2a5c23-1a09-4548-b2be-23e75cbc9530" />
</p>

## 友情链接

- [LabelU-Kit](https://github.com/opendatalab/labelU-Kit) — 可复用的 React 标注套件 SDK（`@labelu/*`）与 [在线 Playground](https://opendatalab.github.io/labelU-Kit/)
- [LabelLLM](https://github.com/opendatalab/LabelLLM) — 开源 LLM 对话标注平台
- [MinerU](https://github.com/opendatalab/MinerU) — 一站式高质量数据提取工具

## 开源许可证

该项目使用 [Apache 2.0 license](./LICENSE).
