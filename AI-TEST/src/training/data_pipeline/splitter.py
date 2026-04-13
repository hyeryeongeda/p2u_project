"""Train / val / test splitter.

Two strategies:
  - random:     pure random shuffle (seed-fixed). Fast, simple.
  - stratified: maintains class distribution across splits. Critical when
                some classes are rare.

Both work on YOLO directory layouts (images/ + labels/) and produce a
manifest JSON describing the split. We do NOT physically copy files —
trainers consume the manifest. This keeps split iterations cheap and
disk usage low.
"""
from __future__ import annotations

import json
import random
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path


@dataclass
class SplitManifest:
    """A train/val/test split, manifested as filename lists.

    Trainers reference this via ``configs/data/*.yaml::split.manifest_path``.
    """
    train: list[str] = field(default_factory=list)
    val: list[str] = field(default_factory=list)
    test: list[str] = field(default_factory=list)
    strategy: str = "random"
    seed: int = 42

    def to_dict(self) -> dict:
        return {
            "train": self.train,
            "val": self.val,
            "test": self.test,
            "strategy": self.strategy,
            "seed": self.seed,
            "counts": {
                "train": len(self.train),
                "val": len(self.val),
                "test": len(self.test),
            },
        }

    def save(self, path: str | Path) -> None:
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            json.dump(self.to_dict(), f, ensure_ascii=False, indent=2)

    @classmethod
    def load(cls, path: str | Path) -> "SplitManifest":
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        return cls(
            train=data["train"], val=data["val"], test=data.get("test", []),
            strategy=data.get("strategy", "random"), seed=data.get("seed", 42),
        )


class DatasetSplitter:
    """Split a dataset directory into train/val/test sets."""

    def __init__(
        self,
        images_dir: str | Path,
        labels_dir: str | Path,
        ratios: tuple[float, float, float] = (0.8, 0.15, 0.05),
        strategy: str = "stratified",
        seed: int = 42,
        image_glob: tuple[str, ...] = ("*.jpg", "*.jpeg", "*.png"),
    ) -> None:
        if abs(sum(ratios) - 1.0) > 1e-6:
            raise ValueError(f"ratios must sum to 1.0, got {sum(ratios)}")
        if strategy not in ("random", "stratified"):
            raise ValueError(f"strategy must be random|stratified, got {strategy}")

        self.images_dir = Path(images_dir)
        self.labels_dir = Path(labels_dir)
        self.ratios = ratios
        self.strategy = strategy
        self.seed = seed
        self.image_glob = image_glob

    def split(self) -> SplitManifest:
        """Compute the split. Idempotent given the same seed."""
        # Collect images
        images: list[Path] = []
        for ext in self.image_glob:
            images.extend(self.images_dir.rglob(ext))
        images.sort()  # Determinism: sort before shuffle so seed alone controls order

        if self.strategy == "random":
            return self._random_split(images)
        return self._stratified_split(images)

    def _random_split(self, images: list[Path]) -> SplitManifest:
        rng = random.Random(self.seed)
        indices = list(range(len(images)))
        rng.shuffle(indices)

        n = len(images)
        n_train = int(n * self.ratios[0])
        n_val = int(n * self.ratios[1])
        train_idx = indices[:n_train]
        val_idx = indices[n_train:n_train + n_val]
        test_idx = indices[n_train + n_val:]

        return SplitManifest(
            train=[images[i].name for i in train_idx],
            val=[images[i].name for i in val_idx],
            test=[images[i].name for i in test_idx],
            strategy="random",
            seed=self.seed,
        )

    def _stratified_split(self, images: list[Path]) -> SplitManifest:
        """Group by dominant class then split each group proportionally."""
        # Build (image_name, dominant_class_id) by reading first label
        groups: dict[int, list[str]] = defaultdict(list)
        unlabeled: list[str] = []

        for img in images:
            lbl = self.labels_dir / f"{img.stem}.txt"
            if not lbl.exists():
                unlabeled.append(img.name)
                continue
            try:
                with open(lbl, encoding="utf-8") as f:
                    lines = [line.strip() for line in f if line.strip()]
            except Exception:
                unlabeled.append(img.name)
                continue
            if not lines:
                unlabeled.append(img.name)
                continue
            class_counts: dict[int, int] = {}
            for raw in lines:
                parts = raw.split()
                if not parts:
                    continue
                try:
                    cid = int(parts[0])
                except ValueError:
                    continue
                class_counts[cid] = class_counts.get(cid, 0) + 1
            if not class_counts:
                unlabeled.append(img.name)
                continue
            dominant = max(class_counts.items(), key=lambda kv: kv[1])[0]
            groups[dominant].append(img.name)

        # Split each group proportionally
        rng = random.Random(self.seed)
        manifest = SplitManifest(strategy="stratified", seed=self.seed)
        for cid in sorted(groups.keys()):
            files = sorted(groups[cid])
            rng.shuffle(files)
            n = len(files)
            n_train = int(n * self.ratios[0])
            n_val = int(n * self.ratios[1])
            manifest.train.extend(files[:n_train])
            manifest.val.extend(files[n_train:n_train + n_val])
            manifest.test.extend(files[n_train + n_val:])

        # Distribute unlabeled images proportionally too — they end up in train mostly
        if unlabeled:
            rng.shuffle(unlabeled)
            n = len(unlabeled)
            n_train = int(n * self.ratios[0])
            n_val = int(n * self.ratios[1])
            manifest.train.extend(unlabeled[:n_train])
            manifest.val.extend(unlabeled[n_train:n_train + n_val])
            manifest.test.extend(unlabeled[n_train + n_val:])

        return manifest
