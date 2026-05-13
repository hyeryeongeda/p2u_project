"""DWG → DXF 변환 (LibreDWG / dwg2dxf wrapper).

Why LibreDWG?
- DWG 는 Autodesk closed binary 포맷이라 공식 Python 파서 없음.
- LibreDWG (GNU 프로젝트) 의 `dwg2dxf` CLI 가 가장 가벼운 자동화 옵션:
  - `apt install libredwg-tools` 한 줄로 끝
  - Qt/X11 의존성 없음 → 컨테이너 단순화
  - 라이선스 (GPL-3) 는 "실행만" 하므로 우리 코드에 전염 X
- ODA File Converter 와 SSAFY P&ID 4 도면 비교: entity loss 0%, 블록/레이어 100% 일치.
  품질 동등하면서 셋업 부담은 압도적으로 적음.

CLI 시그니처:
    dwg2dxf [OPTION]... DWGFILES...
        -y, --overwrite     기존 파일 덮어쓰기
        -o outfile          단일 입력 시 출력 파일 명시
        --as rNNNN          출력 버전 (r12/r14/r2000/r2004/r2007/r2010/r2013)
        -v[0-9]             verbosity (기본 0=quiet)

호출 예:
    dwg2dxf -y -o /tmp/out.dxf /tmp/in.dwg

특징/주의:
- 단일 파일 in/out (ODA 의 디렉터리 단위와 다름) → 임시 디렉터리 불필요.
- rc=0 이어도 stderr 에 "ERROR: bit_read_RC ..." 같은 메시지 다수 출력 가능.
  메타데이터 (AppInfo/SummaryInfo) 읽기 실패는 흔하지만 ENTITIES 는 보존됨.
  → 산출물 존재 여부 + ezdxf parse 검증으로 신뢰성 확보 (호출자 책임).
- r2018 출력 미지원 (LibreDWG 미구현). 기본은 input version 그대로.
"""
from __future__ import annotations

import logging
import shutil
import subprocess
from pathlib import Path

from config import settings
from utils.exceptions import DwgConversionFailed, DwgConverterUnavailable

logger = logging.getLogger(__name__)


def _strip_sortents_tables(path: Path) -> bool:
    """Remove LibreDWG SORTENTSTABLE records that ezdxf can reject.

    Some DWG files converted by LibreDWG contain ACAD_SORTENTS/SORTENTSTABLE
    objects with malformed handle group codes. These tables only preserve draw
    order, not the model geometry the PID pipeline needs.
    """
    raw = path.read_bytes()
    lines = raw.splitlines(keepends=True)
    if not lines:
        return False

    out: list[bytes] = []
    changed = False
    in_objects = False
    i = 0
    n = len(lines)
    while i < n:
        if i + 1 >= n:
            out.append(lines[i])
            i += 1
            continue

        code = lines[i].strip()
        value = lines[i + 1].strip().upper()

        if code == b"0" and value == b"SECTION":
            in_objects = (
                i + 3 < n
                and lines[i + 2].strip() == b"2"
                and lines[i + 3].strip().upper() == b"OBJECTS"
            )
        elif code == b"0" and value == b"ENDSEC":
            in_objects = False

        if in_objects and code == b"0" and value in {b"SORTENTSTABLE", b"ACAD_SORTENTS"}:
            changed = True
            i += 2
            while i < n:
                if lines[i].strip() == b"0":
                    break
                i += 2
            continue

        if in_objects and code == b"3" and value == b"ACAD_SORTENTS":
            changed = True
            i += 2
            if i + 1 < n and lines[i].strip() in {b"330", b"350", b"360"}:
                i += 2
            continue

        out.extend(lines[i:i + 2])
        i += 2

    if changed:
        path.write_bytes(b"".join(out))
    return changed


def validate_or_repair_dxf(path: Path) -> Path:
    """Ensure a DXF can be parsed by ezdxf, repairing known LibreDWG output."""
    try:
        import ezdxf
        from ezdxf import recover
        from ezdxf.lldxf.const import DXFError
    except Exception as e:  # pragma: no cover - worker image owns this dependency
        raise DwgConversionFailed(f"ezdxf unavailable for DXF validation: {e}") from e

    try:
        ezdxf.readfile(str(path))
        return path
    except DXFError as first_error:
        if _strip_sortents_tables(path):
            logger.info("DXF repair: stripped ACAD_SORTENTS/SORTENTSTABLE from %s", path)
            try:
                ezdxf.readfile(str(path))
                return path
            except DXFError:
                pass

        try:
            doc, _auditor = recover.readfile(str(path))
            doc.saveas(str(path))
            logger.info("DXF repair: ezdxf.recover rewrote %s", path)
            ezdxf.readfile(str(path))
            return path
        except Exception as recover_error:
            raise DwgConversionFailed(
                f"DXF validation failed: {first_error}; "
                f"recover failed: {recover_error}"
            ) from recover_error


def is_available() -> bool:
    """dwg2dxf 바이너리가 실행 가능한 위치에 있는지 확인.

    /health/ready 가 boot 시 한 번 호출해서 캐시하면 충분.
    """
    bin_path = settings.LIBREDWG_BIN
    if Path(bin_path).is_absolute():
        return Path(bin_path).is_file()
    return shutil.which(bin_path) is not None


def _build_command(src_dwg: Path, out_dxf: Path) -> list[str]:
    """dwg2dxf CLI 명령 구성."""
    cmd: list[str] = [settings.LIBREDWG_BIN]
    if settings.LIBREDWG_OVERWRITE:
        cmd.append("-y")
    if settings.LIBREDWG_OUTPUT_VERSION:
        cmd.extend(["--as", settings.LIBREDWG_OUTPUT_VERSION])
    cmd.extend(["-o", str(out_dxf), str(src_dwg)])
    return cmd


def convert(src_dwg: Path, work_dir: Path) -> Path:
    """단일 DWG 파일을 DXF 로 변환.

    Args:
        src_dwg: 원본 .dwg 파일 경로
        work_dir: 변환 작업용 디렉터리 (없으면 생성). 결과 DXF 가
                  여기에 `<stem>.dxf` 로 떨어짐. 호출자가 이후 정리 책임.

    Returns:
        생성된 .dxf 파일 경로

    Raises:
        DwgConverterUnavailable: dwg2dxf 바이너리 부재 / 실행 불가
        DwgConversionFailed: 변환 자체는 시도했으나 실패 (손상 파일, timeout)
        FileNotFoundError: 입력 파일 없음
    """
    if not src_dwg.exists():
        raise FileNotFoundError(f"DWG not found: {src_dwg}")
    if not is_available():
        raise DwgConverterUnavailable(
            f"dwg2dxf not found (LIBREDWG_BIN={settings.LIBREDWG_BIN!r})"
        )

    work_dir.mkdir(parents=True, exist_ok=True)
    out_dxf = work_dir / f"{src_dwg.stem}.dxf"

    cmd = _build_command(src_dwg, out_dxf)
    logger.info("dwg2dxf: %s", " ".join(cmd))
    try:
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=settings.LIBREDWG_TIMEOUT_SECONDS,
            check=False,
        )
    except FileNotFoundError as e:
        raise DwgConverterUnavailable(str(e)) from e
    except subprocess.TimeoutExpired as e:
        raise DwgConversionFailed(
            f"timeout after {settings.LIBREDWG_TIMEOUT_SECONDS}s"
        ) from e

    # rc=0 이어도 stderr 에 메타데이터 ERROR 다수 가능. 산출물 존재로 검증.
    # ENTITIES 정합성은 호출자가 ezdxf 로 다시 검증 권장.
    if not out_dxf.exists():
        stderr = (proc.stderr or "").strip()[-500:]
        raise DwgConversionFailed(
            f"no output produced (rc={proc.returncode}); stderr={stderr!r}"
        )

    validate_or_repair_dxf(out_dxf)
    logger.info("dwg2dxf OK: %s → %s (%d bytes)",
                src_dwg.name, out_dxf.name, out_dxf.stat().st_size)
    return out_dxf
