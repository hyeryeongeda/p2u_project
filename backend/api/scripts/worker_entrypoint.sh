#!/usr/bin/env bash
# Worker 컨테이너 ENTRYPOINT.
#
# 1. (옵션) AI venv 셋업 — AI_PIPELINE_DIR 가 비었으면 skip.
#    실패해도 worker 는 기동 (v21 만 쓸 수 있는 모드로 동작 — pid engine 호출 시 RuntimeError).
# 2. CMD (기본 celery worker) 를 exec.
set -e

if [[ -n "${AI_PIPELINE_DIR:-}" ]]; then
  if /usr/local/bin/setup_ai_venv.sh; then
    echo "[worker_entrypoint] AI venv ready — pid engine 사용 가능"
  else
    echo "[worker_entrypoint] WARN: AI venv 셋업 실패 — pid engine 호출 시 에러 (v21 은 정상)"
  fi
else
  echo "[worker_entrypoint] AI_PIPELINE_DIR 미설정 — pid engine 비활성"
fi

exec "$@"
