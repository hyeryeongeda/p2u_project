"""Worker-side health probe for /health/ready.

api 컨테이너에는 LibreDWG/torch 등이 깔려 있지 않으므로 (Dockerfile.web 의도) DWG
변환기·weight 실제 가용성은 worker 에 위임. /health/ready 가 이 task 를 짧은
timeout 으로 호출해 회신을 그대로 노출.
"""
from __future__ import annotations

import socket
import subprocess

from celery_app import celery_app


@celery_app.task(name="tasks.health.probe")
def probe() -> dict:
    """worker 환경의 dwg2dxf 가용성 + version, hostname 반환."""
    from config import settings
    from ml.converters import dwg_to_dxf

    bin_name = settings.LIBREDWG_BIN
    available = False
    version: str | None = None
    error: str | None = None
    try:
        available = dwg_to_dxf.is_available()
        if available:
            r = subprocess.run(
                [bin_name, "--version"],
                capture_output=True, text=True, timeout=3, check=False,
            )
            head = (r.stdout or r.stderr).splitlines()
            if head:
                version = head[0].strip()
    except Exception as e:  # noqa: BLE001
        error = f"{type(e).__name__}: {e}"

    return {
        "dwg_converter": {
            "available": available,
            "binary": bin_name,
            "version": version,
            "error": error,
        },
        "worker": socket.gethostname(),
    }
