FROM node:22-slim AS frontend-builder

RUN npm install -g pnpm@9.15.3

WORKDIR /frontend

COPY frontend/package.json frontend/pnpm-lock.yaml ./
COPY frontend/scripts ./scripts
COPY frontend/src/styles ./src/styles
RUN pnpm install --frozen-lockfile

COPY frontend/ ./
RUN pnpm build && node ./scripts/inject_frontend_info.js

FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    UV_LINK_MODE=copy \
    UV_COMPILE_BYTECODE=1 \
    MEDIA_HOST=http://localhost:8000

COPY --from=ghcr.io/astral-sh/uv:0.6.14 /uv /usr/local/bin/uv

WORKDIR /labelu

COPY pyproject.toml uv.lock README.md ./
RUN uv sync --frozen --no-dev --no-install-project

COPY labelu ./labelu
COPY --from=frontend-builder /frontend/dist ./labelu/internal/statics
RUN uv sync --frozen --no-dev

EXPOSE 8000

CMD ["sh", "-c", "/labelu/.venv/bin/labelu --host=0.0.0.0 --media-host=$MEDIA_HOST"]
