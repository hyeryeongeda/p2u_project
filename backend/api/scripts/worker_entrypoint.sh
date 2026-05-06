#!/usr/bin/env bash
# Worker 컨테이너 ENTRYPOINT.
#
# 1. (옵션) exec_v1 venv 셋업 — EXEC_V1_DIR 가 비었으면 skip.
#    실패해도 worker 는 기동 (v21 만 쓸 수 있는 모드로 동작 — v7 engine 호출 시 RuntimeError).
# 2. CMD (기본 celery worker) 를 exec.
set -e

if [[ -n "${EXEC_V1_DIR:-}" ]]; then
  if /usr/local/bin/setup_exec_v1_venv.sh; then
    echo "[worker_entrypoint] exec_v1 venv ready — v7 engine 사용 가능"
  else
    echo "[worker_entrypoint] WARN: exec_v1 venv 셋업 실패 — v7 engine 호출 시 에러 (v21 은 정상)"
  fi
else
  echo "[worker_entrypoint] EXEC_V1_DIR 미설정 — v7 engine 비활성"
fi

exec "$@"
