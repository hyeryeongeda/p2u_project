#!/usr/bin/env bash
# exec_v1 (.venv) 셋업 — uv 기반.
#
# 동작:
#   1. EXEC_V1_DIR 가 비었거나 없으면 skip (v7 engine 미사용 환경).
#   2. requirements.txt 해시를 .venv/.installed_marker 와 비교 → 변경 없으면 skip.
#   3. 변경 있으면 .venv 재생성 + uv pip install.
#   4. (선택) EXEC_V1_TORCH_INDEX 가 설정돼 있으면 torch 만 해당 index 에서 reinstall
#      (CUDA 빌드용 — 기본 CPU wheel 위에 덮어씀).
#
# uv venv 가 hard-link 기반이라 같은 글로벌 cache 에서 받은 패키지는 디스크 공유 →
# engine 늘려도 디스크는 거의 안 늘어남.
#
# 호출:
#   /usr/local/bin/setup_exec_v1_venv.sh              # 기본
#   EXEC_V1_TORCH_INDEX=https://download.pytorch.org/whl/cu121 setup_exec_v1_venv.sh
set -euo pipefail

EXEC_V1_DIR="${EXEC_V1_DIR:-/opt/exec_v1}"
VENV_DIR="${EXEC_V1_DIR}/.venv"
REQ="${EXEC_V1_DIR}/requirements.txt"
MARKER="${VENV_DIR}/.installed_marker"

if [[ ! -d "${EXEC_V1_DIR}" ]]; then
  echo "[setup_exec_v1_venv] EXEC_V1_DIR not found: ${EXEC_V1_DIR} — skipping (v7 engine 미사용)"
  exit 0
fi

if [[ ! -f "${REQ}" ]]; then
  echo "[setup_exec_v1_venv] requirements.txt not found at ${REQ} — skipping"
  exit 0
fi

if ! command -v uv >/dev/null 2>&1; then
  echo "[setup_exec_v1_venv] ERROR: uv binary not found in PATH (Dockerfile 에 'pip install uv' 추가 필요)" >&2
  exit 1
fi

# requirements 변경 여부 검사 (해시 16자리)
CURRENT_HASH="$(sha256sum "${REQ}" | cut -c1-16)"
if [[ -f "${MARKER}" ]]; then
  STORED_HASH="$(cat "${MARKER}" 2>/dev/null || echo "")"
  if [[ "${CURRENT_HASH}" == "${STORED_HASH}" ]]; then
    echo "[setup_exec_v1_venv] venv 최신 (req hash ${CURRENT_HASH}) — skipping"
    exit 0
  fi
  echo "[setup_exec_v1_venv] requirements 변경 감지 (${STORED_HASH} → ${CURRENT_HASH}) — rebuild"
  rm -rf "${VENV_DIR}"
fi

echo "[setup_exec_v1_venv] creating venv at ${VENV_DIR}"
uv venv "${VENV_DIR}"

echo "[setup_exec_v1_venv] installing ${REQ}"
uv pip install --python "${VENV_DIR}/bin/python" -r "${REQ}"

# CUDA torch override (CPU wheel 위에 덮어씀)
if [[ -n "${EXEC_V1_TORCH_INDEX:-}" ]]; then
  echo "[setup_exec_v1_venv] reinstalling torch from ${EXEC_V1_TORCH_INDEX}"
  uv pip install --python "${VENV_DIR}/bin/python" \
    --reinstall --extra-index-url "${EXEC_V1_TORCH_INDEX}" \
    torch torchvision
fi

echo "${CURRENT_HASH}" > "${MARKER}"
echo "[setup_exec_v1_venv] done — ${VENV_DIR}"
