"""Lightweight dataset version manager.

NO DVC. NO git-lfs. We use a JSON manifest with sha256 of (filename, size)
tuples — enough to detect "did anything change since the last training run"
without scanning every byte. Re-hashing 500 images this way is < 100 ms.

The manifest is saved alongside each training run as
``runs/<exp>/dataset_snapshot.json`` and can be compared across runs.
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path


@dataclass
class DatasetSnapshot:
    """Hash manifest of one dataset state."""
    name: str
    version: str
    created_at: str
    images_dir: str
    labels_dir: str
    num_images: int
    num_labels: int
    content_hash: str           # sha256 over sorted (name, size) tuples
    file_index: dict[str, int]  # filename -> size in bytes
    parent: str | None = None   # previous version (for changelog chaining)
    extras: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        return {
            "name": self.name,
            "version": self.version,
            "created_at": self.created_at,
            "images_dir": self.images_dir,
            "labels_dir": self.labels_dir,
            "num_images": self.num_images,
            "num_labels": self.num_labels,
            "content_hash": self.content_hash,
            "file_index": self.file_index,
            "parent": self.parent,
            "extras": self.extras,
        }

    def save(self, path: str | Path) -> None:
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            json.dump(self.to_dict(), f, ensure_ascii=False, indent=2)

    @classmethod
    def load(cls, path: str | Path) -> "DatasetSnapshot":
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        return cls(
            name=data["name"], version=data["version"],
            created_at=data["created_at"],
            images_dir=data["images_dir"], labels_dir=data["labels_dir"],
            num_images=data["num_images"], num_labels=data["num_labels"],
            content_hash=data["content_hash"], file_index=data["file_index"],
            parent=data.get("parent"), extras=data.get("extras", {}),
        )


@dataclass
class SnapshotDiff:
    """Result of comparing two snapshots."""
    same_hash: bool
    added: list[str]
    removed: list[str]
    modified: list[str]   # same name, different size

    @property
    def has_changes(self) -> bool:
        return bool(self.added or self.removed or self.modified)

    def summary(self) -> str:
        if self.same_hash:
            return "datasets are identical"
        return (
            f"+{len(self.added)} added, "
            f"-{len(self.removed)} removed, "
            f"~{len(self.modified)} modified"
        )


class DatasetVersionManager:
    """Snapshot a dataset state and compare snapshots over time."""

    @staticmethod
    def snapshot(
        name: str,
        version: str,
        images_dir: str | Path,
        labels_dir: str | Path,
        parent: str | None = None,
        image_glob: tuple[str, ...] = ("*.jpg", "*.jpeg", "*.png"),
        extras: dict | None = None,
    ) -> DatasetSnapshot:
        images_dir = Path(images_dir)
        labels_dir = Path(labels_dir)

        # Index images
        image_files: list[Path] = []
        for ext in image_glob:
            image_files.extend(images_dir.rglob(ext))
        image_files.sort()

        label_files = sorted(labels_dir.rglob("*.txt"))

        file_index: dict[str, int] = {}
        for p in image_files + label_files:
            rel = str(p.relative_to(p.parent.parent)) if p.parent != images_dir.parent else p.name
            try:
                file_index[rel] = p.stat().st_size
            except OSError:
                file_index[rel] = 0

        # Hash sorted (name, size) tuples
        h = hashlib.sha256()
        for name_, size in sorted(file_index.items()):
            h.update(f"{name_}:{size}\n".encode("utf-8"))
        content_hash = h.hexdigest()[:16]  # 16 chars = 64 bits, plenty

        return DatasetSnapshot(
            name=name,
            version=version,
            created_at=datetime.now().isoformat(timespec="seconds"),
            images_dir=str(images_dir.resolve().as_posix()),
            labels_dir=str(labels_dir.resolve().as_posix()),
            num_images=len(image_files),
            num_labels=len(label_files),
            content_hash=content_hash,
            file_index=file_index,
            parent=parent,
            extras=extras or {},
        )

    @staticmethod
    def diff(old: DatasetSnapshot, new: DatasetSnapshot) -> SnapshotDiff:
        """Compute file-level differences between two snapshots."""
        if old.content_hash == new.content_hash:
            return SnapshotDiff(same_hash=True, added=[], removed=[], modified=[])

        old_keys = set(old.file_index.keys())
        new_keys = set(new.file_index.keys())

        added = sorted(new_keys - old_keys)
        removed = sorted(old_keys - new_keys)
        modified = sorted(
            k for k in (old_keys & new_keys)
            if old.file_index[k] != new.file_index[k]
        )

        return SnapshotDiff(
            same_hash=False, added=added, removed=removed, modified=modified,
        )
