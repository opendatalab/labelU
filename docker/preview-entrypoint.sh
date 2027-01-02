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

# Support AI_MODEL_URL alias if set externally
if [ -z "${AI_MODEL_ENDPOINT:-}" ] && [ -n "${AI_MODEL_URL:-}" ]; then
  export AI_MODEL_ENDPOINT="$AI_MODEL_URL"
fi

# Opt-in lightweight mock AI model server for PR previews when no external model endpoint is configured
if [ -z "${AI_MODEL_ENDPOINT:-}" ] && [ "${PREVIEW_MOCK_AI:-true}" = "true" ] && [ -f /app/scripts/mock_model_server.py ]; then
  MOCK_AI_PORT="${PREVIEW_MOCK_AI_PORT:-8009}"
  /app/.venv/bin/python /app/scripts/mock_model_server.py --host 127.0.0.1 --port "$MOCK_AI_PORT" &
  export AI_AUTO_LABEL_ENABLED="${AI_AUTO_LABEL_ENABLED:-true}"
  export AI_MODEL_ENDPOINT="http://127.0.0.1:${MOCK_AI_PORT}/predict"
  export AI_PROVIDER="${AI_PROVIDER:-preview_mock}"
  export AI_MODEL_NAME="${AI_MODEL_NAME:-labelu-preview-mock-v1}"
fi

if [ "${PREVIEW_SKIP_SEED:-false}" != "true" ]; then
  /app/.venv/bin/python /app/scripts/seed_preview.py || echo "WARNING: seed_preview.py failed; continuing server startup."
fi

exec /app/.venv/bin/labelu --host=0.0.0.0 --port="$PORT" --media-host="$MEDIA_HOST"
