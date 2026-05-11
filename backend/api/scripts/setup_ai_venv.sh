#!/usr/bin/env bash
# AI pipeline (.venv) 셋업 — uv 기반.
#
# 동작:
#   1. AI_PIPELINE_DIR 가 비었거나 없으면 skip (pid engine 미사용 환경).
#   2. requirements.txt (AI_ROOT/requirements.txt) 해시를 .venv/.installed_marker 와
#      비교 → 변경 없으면 skip.
#   3. 변경 있으면 .venv 재생성 + uv pip install.
#   4. (선택) AI_TORCH_INDEX 가 설정돼 있으면 torch 만 해당 index 에서 reinstall
#      (CUDA 빌드용 — 기본 CPU wheel 위에 덮어씀).
#
# venv 위치: ${AI_ROOT}/.venv 즉 AI_PIPELINE_DIR 의 부모 (= AI/) 기준. pipeline/lib/
# 모두에서 공유 가능한 위치.
#
# uv venv 가 hard-link 기반이라 같은 글로벌 cache 에서 받은 패키지는 디스크 공유 →
# engine 늘려도 디스크는 거의 안 늘어남.
#
# 호출:
#   /usr/local/bin/setup_ai_venv.sh                     # 기본
#   AI_TORCH_INDEX=https://download.pytorch.org/whl/cu121 setup_ai_venv.sh
set -euo pipefail

AI_PIPELINE_DIR="${AI_PIPELINE_DIR:-/opt/ai/pipeline}"
AI_ROOT="$(dirname "${AI_PIPELINE_DIR}")"
VENV_DIR="${AI_ROOT}/.venv"
REQ="${AI_ROOT}/requirements.txt"
MARKER="${VENV_DIR}/.installed_marker"

if [[ ! -d "${AI_PIPELINE_DIR}" ]]; then
  echo "[setup_ai_venv] AI_PIPELINE_DIR not found: ${AI_PIPELINE_DIR} — skipping (pid engine 미사용)"
  exit 0
fi

if [[ ! -f "${REQ}" ]]; then
  echo "[setup_ai_venv] requirements.txt not found at ${REQ} — skipping"
  exit 0
fi

if ! command -v uv >/dev/null 2>&1; then
  echo "[setup_ai_venv] ERROR: uv binary not found in PATH (Dockerfile 에 'pip install uv' 추가 필요)" >&2
  exit 1
fi

# requirements 변경 여부 검사 (해시 16자리)
CURRENT_HASH="$(sha256sum "${REQ}" | cut -c1-16)"
if [[ -f "${MARKER}" ]]; then
  STORED_HASH="$(cat "${MARKER}" 2>/dev/null || echo "")"
  if [[ "${CURRENT_HASH}" == "${STORED_HASH}" ]]; then
    echo "[setup_ai_venv] venv 최신 (req hash ${CURRENT_HASH}) — skipping"
    exit 0
  fi
  echo "[setup_ai_venv] requirements 변경 감지 (${STORED_HASH} → ${CURRENT_HASH}) — rebuild"
  find "${VENV_DIR}" -mindepth 1 -delete
fi

# 이전 boot 에서 venv 만들고 install 도중 끊긴 경우 — venv 디렉터리는 있는데 marker 없음.
# uv venv 가 "already exists" 로 거부하므로 먼저 깨끗이 청소.
# named volume mount 인 경우 디렉터리 자체는 못 지움 (EBUSY) → 내용물만 비움.
if [[ -d "${VENV_DIR}" ]] && [[ -n "$(ls -A "${VENV_DIR}" 2>/dev/null)" ]]; then
  echo "[setup_ai_venv] stale venv detected (no marker) — clearing contents of ${VENV_DIR}"
  find "${VENV_DIR}" -mindepth 1 -delete
fi

echo "[setup_ai_venv] creating venv at ${VENV_DIR}"
uv venv "${VENV_DIR}"

echo "[setup_ai_venv] installing ${REQ}"
uv pip install --python "${VENV_DIR}/bin/python" -r "${REQ}"

# CUDA torch override (CPU wheel 위에 덮어씀)
if [[ -n "${AI_TORCH_INDEX:-}" ]]; then
  echo "[setup_ai_venv] reinstalling torch from ${AI_TORCH_INDEX}"
  uv pip install --python "${VENV_DIR}/bin/python" \
    --reinstall --extra-index-url "${AI_TORCH_INDEX}" \
    torch torchvision
fi

echo "${CURRENT_HASH}" > "${MARKER}"
echo "[setup_ai_venv] done — ${VENV_DIR}"
