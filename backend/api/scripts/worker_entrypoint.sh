#!/usr/bin/env bash
# Worker container entrypoint.
set -e

has_option() {
  local option="$1"
  shift

  local arg
  for arg in "$@"; do
    if [[ "${arg}" == "${option}" || "${arg}" == "${option}="* ]]; then
      return 0
    fi
  done

  return 1
}

is_celery_worker_command() {
  if [[ "${1:-}" != "celery" ]]; then
    return 1
  fi

  local arg
  for arg in "$@"; do
    if [[ "${arg}" == "worker" ]]; then
      return 0
    fi
  done

  return 1
}

detect_gpu_memory_mb() {
  local device="${AI_GPU_DEVICE:-0}"
  if [[ -z "${device}" || "${device}" == "cpu" ]]; then
    return 1
  fi

  local nvidia_id="${device#cuda:}"

  if command -v nvidia-smi >/dev/null 2>&1; then
    nvidia-smi \
      --id="${nvidia_id}" \
      --query-gpu=memory.total \
      --format=csv,noheader,nounits 2>/dev/null \
      | head -n 1 \
      | tr -dc '0-9'
    return 0
  fi

  python - "${device}" <<'PY' 2>/dev/null || true
import sys

try:
    import torch
except Exception:
    raise SystemExit(1)

device = sys.argv[1]
index = int(device.split(":", 1)[1] if device.startswith("cuda:") else device)
if torch.cuda.is_available() and index < torch.cuda.device_count():
    print(torch.cuda.get_device_properties(index).total_memory // (1024 * 1024))
PY
}

auto_concurrency() {
  local mem_mb
  mem_mb="$(detect_gpu_memory_mb || true)"

  if [[ -z "${mem_mb}" ]]; then
    echo 1
    return 0
  fi

  local mem_per_worker="${WORKER_GPU_MEM_PER_PROCESS_MB:-6000}"
  local max_workers="${WORKER_MAX_CONCURRENCY:-8}"
  local cpu_workers
  cpu_workers="$(getconf _NPROCESSORS_ONLN 2>/dev/null || echo 1)"

  local workers=$((mem_mb / mem_per_worker))
  if (( workers < 1 )); then
    workers=1
  fi
  if (( workers > max_workers )); then
    workers="${max_workers}"
  fi
  if (( workers > cpu_workers )); then
    workers="${cpu_workers}"
  fi

  echo "${workers}"
}

apply_worker_options() {
  if ! is_celery_worker_command "$@"; then
    return 0
  fi

  local concurrency="${WORKER_CONCURRENCY:-}"
  if [[ "${concurrency}" == "auto" ]]; then
    concurrency="$(auto_concurrency)"
  fi

  if [[ -n "${concurrency}" ]] && ! has_option "--concurrency" "$@"; then
    echo "[worker_entrypoint] celery concurrency=${concurrency}"
    set -- "$@" "--concurrency=${concurrency}"
  fi

  local prefetch="${WORKER_PREFETCH_MULTIPLIER:-}"
  if [[ -n "${prefetch}" ]] && ! has_option "--prefetch-multiplier" "$@"; then
    echo "[worker_entrypoint] celery prefetch multiplier=${prefetch}"
    set -- "$@" "--prefetch-multiplier=${prefetch}"
  fi

  WORKER_ENTRYPOINT_ARGS=("$@")
}

if [[ "${AI_VENV_SETUP:-1}" == "0" ]]; then
  echo "[worker_entrypoint] AI venv setup disabled (AI_VENV_SETUP=0)"
elif [[ -n "${AI_PIPELINE_DIR:-}" ]]; then
  if /usr/local/bin/setup_ai_venv.sh; then
    echo "[worker_entrypoint] AI venv ready - pid engine enabled"
  else
    echo "[worker_entrypoint] WARN: AI venv setup failed - pid engine may fail"
  fi
else
  echo "[worker_entrypoint] AI_PIPELINE_DIR unset - pid engine disabled"
fi

WORKER_ENTRYPOINT_ARGS=("$@")
apply_worker_options "$@"
exec "${WORKER_ENTRYPOINT_ARGS[@]}"
