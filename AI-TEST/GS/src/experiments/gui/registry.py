"""File catalog for the GUI — declares which files are editable and how.

This is the single place to add new config files or new editor types. Adding
an entry here automatically makes the file visible and editable in the GUI.
The frontend never hardcodes paths; it fetches this catalog via ``/api/files``.

Security: every file access goes through ``resolve_path`` which confines
reads/writes to the experiments/ sandbox. Paths in entries are relative to
``EXPERIMENTS_ROOT``.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

# gui/__init__.py handles the bootstrap before this module is imported

EXPERIMENTS_ROOT = Path(__file__).resolve().parent.parent


@dataclass
class EditableFile:
    """Declares one editable file and its editor behavior.

    path: path relative to experiments/
    editor: editor type key, resolved in gui/editors.py
    label: human-readable label shown in the file tree
    category: grouping in the file tree (e.g. "grid configs", "datasets")
    create_if_missing: if True, GET on a non-existent file returns an empty template
    """

    path: str
    editor: str
    label: str
    category: str
    create_if_missing: bool = False
    description: str = ""


@dataclass
class FileGroup:
    """A category in the file tree with a glob pattern that auto-discovers files."""

    category: str
    glob: str
    editor: str
    label_fn: Callable[[Path], str] = field(default=lambda p: p.stem)
    description: str = ""


# ---------------------------------------------------------------------------
# Explicit entries (always present)
# ---------------------------------------------------------------------------

STATIC_ENTRIES: list[EditableFile] = [
    EditableFile(
        path="configs/base.yaml",
        editor="base_yaml",
        label="base.yaml (defaults)",
        category="global",
        description="Global defaults: device, output_root, paths.mockup_root etc.",
    ),
    EditableFile(
        path="data/eval_set/metadata.json",
        editor="metadata_json",
        label="eval_set metadata",
        category="datasets",
        description="Pointer to full validation set (digitize_pid val, 100 images).",
    ),
    EditableFile(
        path="data/samples/metadata.json",
        editor="metadata_json",
        label="samples metadata",
        category="datasets",
        description="Smoke test subset (5 images).",
    ),
]


# ---------------------------------------------------------------------------
# Glob-based groups (auto-discover files matching a pattern)
# ---------------------------------------------------------------------------

FILE_GROUPS: list[FileGroup] = [
    FileGroup(
        category="grid configs",
        glob="configs/grid/*.yaml",
        editor="grid_yaml",
        label_fn=lambda p: p.name,
        description="Grid search definitions per module type.",
    ),
]


# ---------------------------------------------------------------------------
# Catalog assembly
# ---------------------------------------------------------------------------


def list_editable_files() -> list[EditableFile]:
    """Return the full catalog: static entries + glob-discovered files."""
    out: list[EditableFile] = list(STATIC_ENTRIES)
    seen_paths = {e.path for e in out}

    for group in FILE_GROUPS:
        for file in sorted(EXPERIMENTS_ROOT.glob(group.glob)):
            rel = file.relative_to(EXPERIMENTS_ROOT).as_posix()
            if rel in seen_paths:
                continue
            out.append(
                EditableFile(
                    path=rel,
                    editor=group.editor,
                    label=group.label_fn(file),
                    category=group.category,
                    description=group.description,
                )
            )
            seen_paths.add(rel)

    return out


def find_entry(rel_path: str) -> EditableFile | None:
    """Look up catalog entry by relative path."""
    for e in list_editable_files():
        if e.path == rel_path:
            return e
    return None


# ---------------------------------------------------------------------------
# Path security
# ---------------------------------------------------------------------------


class PathSandboxError(ValueError):
    """Raised when a requested path escapes the experiments/ sandbox."""


def resolve_path(rel_path: str) -> Path:
    """Resolve a relative path against EXPERIMENTS_ROOT with sandbox enforcement.

    Rejects absolute paths, ``..`` escapes, and anything that resolves outside
    ``EXPERIMENTS_ROOT``. The entry does not have to exist (for create_if_missing
    flows), but the parent directory must be inside the sandbox.
    """
    if not rel_path:
        raise PathSandboxError("empty path")
    rel_path = rel_path.replace("\\", "/").lstrip("/")
    if ".." in Path(rel_path).parts:
        raise PathSandboxError(f"path traversal rejected: {rel_path}")
    candidate = (EXPERIMENTS_ROOT / rel_path).resolve()
    try:
        candidate.relative_to(EXPERIMENTS_ROOT)
    except ValueError as e:
        raise PathSandboxError(f"path outside sandbox: {rel_path}") from e
    return candidate


def safe_rel(path: Path) -> str:
    return path.resolve().relative_to(EXPERIMENTS_ROOT).as_posix()
