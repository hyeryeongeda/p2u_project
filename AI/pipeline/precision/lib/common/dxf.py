"""DXF loading helpers for converted CAD files."""
from __future__ import annotations

import logging
from pathlib import Path

import ezdxf
from ezdxf import recover
from ezdxf.lldxf.const import DXFError

logger = logging.getLogger(__name__)


def _strip_sortents_tables(path: Path) -> bool:
    """Remove malformed LibreDWG draw-order tables from a DXF file."""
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


def read_dxf(path: str | Path):
    """Read a DXF with fallback repair for known LibreDWG output issues."""
    dxf_path = Path(path)
    try:
        return ezdxf.readfile(str(dxf_path))
    except DXFError as first_error:
        if _strip_sortents_tables(dxf_path):
            logger.info("DXF repair: stripped ACAD_SORTENTS/SORTENTSTABLE from %s", dxf_path)
            try:
                return ezdxf.readfile(str(dxf_path))
            except DXFError:
                pass

        try:
            doc, _auditor = recover.readfile(str(dxf_path))
            doc.saveas(str(dxf_path))
            logger.info("DXF repair: ezdxf.recover rewrote %s", dxf_path)
            return ezdxf.readfile(str(dxf_path))
        except Exception as recover_error:
            raise first_error from recover_error
