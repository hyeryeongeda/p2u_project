#!/usr/bin/env bash
# Idempotently prepare the AI pipeline virtualenv.
#
# The marker tracks both AI/requirements.txt and AI_TORCH_INDEX. This matters
# because switching CPU <-> CUDA torch wheels must rebuild the venv even when
# requirements.txt itself did not change.
set -euo pipefail

export UV_LINK_MODE="${UV_LINK_MODE:-copy}"

AI_PIPELINE_DIR="${AI_PIPELINE_DIR:-/opt/ai/pipeline}"
AI_ROOT="$(dirname "${AI_PIPELINE_DIR}")"
VENV_DIR="${AI_ROOT}/.venv"
REQ="${AI_ROOT}/requirements.txt"
MARKER="${VENV_DIR}/.installed_marker"

if [[ ! -d "${AI_PIPELINE_DIR}" ]]; then
  echo "[setup_ai_venv] AI_PIPELINE_DIR not found: ${AI_PIPELINE_DIR} - skipping"
  exit 0
fi

if [[ ! -f "${REQ}" ]]; then
  echo "[setup_ai_venv] requirements.txt not found at ${REQ} - skipping"
  exit 0
fi

if ! command -v uv >/dev/null 2>&1; then
  echo "[setup_ai_venv] ERROR: uv binary not found in PATH" >&2
  exit 1
fi

CURRENT_HASH="$(
  {
    sha256sum "${REQ}"
    printf 'AI_TORCH_INDEX=%s\n' "${AI_TORCH_INDEX:-}"
  } | sha256sum | cut -c1-16
)"

if [[ -f "${MARKER}" ]]; then
  STORED_HASH="$(cat "${MARKER}" 2>/dev/null || echo "")"
  if [[ "${CURRENT_HASH}" == "${STORED_HASH}" ]]; then
    echo "[setup_ai_venv] venv current (install hash ${CURRENT_HASH}) - skipping"
    exit 0
  fi
  echo "[setup_ai_venv] install inputs changed (${STORED_HASH} -> ${CURRENT_HASH}) - rebuild"
  find "${VENV_DIR}" -mindepth 1 -delete
fi

if [[ -d "${VENV_DIR}" ]] && [[ -n "$(ls -A "${VENV_DIR}" 2>/dev/null)" ]]; then
  echo "[setup_ai_venv] stale venv detected (no marker) - clearing ${VENV_DIR}"
  find "${VENV_DIR}" -mindepth 1 -delete
fi

echo "[setup_ai_venv] creating venv at ${VENV_DIR}"
uv venv "${VENV_DIR}"

if [[ -n "${AI_TORCH_INDEX:-}" ]]; then
  echo "[setup_ai_venv] installing torch from ${AI_TORCH_INDEX}"
  uv pip install --python "${VENV_DIR}/bin/python" \
    --index-url "${AI_TORCH_INDEX}" \
    torch torchvision
fi

echo "[setup_ai_venv] installing ${REQ}"
uv pip install --python "${VENV_DIR}/bin/python" -r "${REQ}"

echo "${CURRENT_HASH}" > "${MARKER}"
echo "[setup_ai_venv] done - ${VENV_DIR}"
