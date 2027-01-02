#!/usr/bin/env sh
set -eu

export PORT="${PORT:-8000}"
export MEDIA_HOST="${RENDER_EXTERNAL_URL:-${MEDIA_HOST:-http://localhost:${PORT}}}"
export BASE_DATA_DIR="${BASE_DATA_DIR:-/tmp/labelu-preview-data}"
export MEDIA_ROOT="${MEDIA_ROOT:-${BASE_DATA_DIR}/media}"
export DATABASE_URL="${DATABASE_URL:-sqlite:///${BASE_DATA_DIR}/labelu.sqlite}"
export ALLOW_PRIVATE_S3_ENDPOINT="${ALLOW_PRIVATE_S3_ENDPOINT:-false}"

if [ -z "${PASSWORD_SECRET_KEY:-}" ]; then
  export PASSWORD_SECRET_KEY="$(/app/.venv/bin/python -c 'import secrets; print(secrets.token_hex(32))')"
fi

mkdir -p "$MEDIA_ROOT"

if [ "${PREVIEW_SKIP_SEED:-false}" != "true" ]; then
  /app/.venv/bin/python /app/scripts/seed_preview.py || echo "WARNING: seed_preview.py failed; continuing server startup."
fi

exec /app/.venv/bin/labelu --host=0.0.0.0 --port="$PORT" --media-host="$MEDIA_HOST"
