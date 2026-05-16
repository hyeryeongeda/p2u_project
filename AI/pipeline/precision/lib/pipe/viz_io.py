"""viz 출력 파일명 helper — 덮어쓰기 금지 (이전 기록 보존).

정책 (사용자 명시): 매 호출마다 다른 이름으로 새 파일 생성 + viz source JSON 도 박제.
- PNG: `{prefix}_{kind}_{YYYYMMDD_HHMM}[_{label}].png`
- JSON snapshot: `data/snapshots/{YYYYMMDD_HHMM}[_{label}]/{원본 파일명}`

label 은 의미 있는 변경 시점 키워드 (예: `mask_aware`, `t_margin_fix`, `v9_detect`).

사용 패턴:
    ts, suffix, snap_dir = open_session(SNAP_DIR, label=args.label)
    for prefix in targets:
        out_png = overlay_path(OVR_DIR, prefix, "groups", ts=ts, suffix=suffix)
        ...  # PNG 저장
        snapshot_files(snap_dir, [chained_json, pipe_groups_json, graph_json])
"""
from __future__ import annotations

import shutil
from datetime import datetime
from pathlib import Path


def open_session(snapshots_root: Path, label: str | None = None
                 ) -> tuple[str, str, Path]:
    """현재 시점 timestamp + label suffix + snapshot 디렉토리 생성.

    Returns:
        (ts, suffix, snap_dir) — ts="20260504_1742", suffix="_v9_detect",
        snap_dir=snapshots_root/"20260504_1742_v9_detect/" (mkdir 됨).
    """
    ts = datetime.now().strftime("%Y%m%d_%H%M")
    suffix = f"_{label}" if label else ""
    snap_dir = snapshots_root / f"{ts}{suffix}"
    snap_dir.mkdir(parents=True, exist_ok=True)
    return ts, suffix, snap_dir


def overlay_path(out_dir: Path, prefix: str, kind: str,
                 label: str | None = None, ext: str = "png",
                 ts: str | None = None, suffix: str | None = None) -> Path:
    """timestamp + optional label suffix 가 붙은 출력 경로.

    ts/suffix 직접 전달 가능 (open_session 과 동기화). 없으면 자체 생성.
    """
    out_dir.mkdir(parents=True, exist_ok=True)
    if ts is None:
        ts = datetime.now().strftime("%Y%m%d_%H%M")
    if suffix is None:
        suffix = f"_{label}" if label else ""
    return out_dir / f"{prefix}_{kind}_{ts}{suffix}.{ext}"


def snapshot_files(snap_dir: Path, source_paths: list[Path]) -> int:
    """source_paths 의 파일들을 snap_dir 에 복사. 존재하는 것만.

    Returns: 복사된 파일 갯수.
    """
    n = 0
    for p in source_paths:
        if p.exists():
            shutil.copy2(p, snap_dir / p.name)
            n += 1
    return n
