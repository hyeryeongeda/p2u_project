"""Relationformer (topology) trainer — interface only.

Real graph extraction model training is out of scope for this round because:
  1. We have no GT graph annotations (PID2Graph format) in the dataset.
  2. Relationformer's reference implementation requires custom CUDA ops and
     complex setup that's not pip-installable.

The trainer exists so that:
  - The CLI ``train.py list`` shows it
  - The GUI Train tab can render its config
  - Once GT data is provided, the user knows where to plug in the
    actual training loop

Calling ``train()`` raises ``DataNotFoundError`` with a clear message about
the expected data layout.
"""
from __future__ import annotations

import _bootstrap  # noqa: F401

from pathlib import Path

from trainers.base import BaseTrainer, DataNotFoundError, NotInstalledError

TRAINING_ROOT = Path(__file__).resolve().parents[1]


class RelationformerTrainer(BaseTrainer):
    """Stub trainer for Relationformer (P&ID topology graph extraction).

    Required data layout (when implemented):
        data/graph_annotations/
            <image_name>.json   # PID2Graph format:
                                # {
                                #   "image": "...",
                                #   "nodes": [{"id": int, "class": str, "bbox": [...]}],
                                #   "edges": [{"from": int, "to": int, "via": "pipe|signal"}]
                                # }

    Once GT graphs are available, replace ``train()`` with the actual
    relationformer training loop.
    """

    name = "relationformer"
    install_hint = (
        "Relationformer trainer is a stub. Requires PID2Graph-format graph "
        "annotations and the relationformer reference implementation. "
        "See training/README.md for the data layout."
    )

    def is_available(self) -> bool:
        # Always reports unavailable until graph data + impl exist
        graph_dir = TRAINING_ROOT / "data" / "graph_annotations"
        return graph_dir.exists() and any(graph_dir.glob("*.json"))

    def setup(self, config: dict) -> None:
        self.config = config
        graph_dir = TRAINING_ROOT / "data" / "graph_annotations"
        if not graph_dir.exists() or not any(graph_dir.glob("*.json")):
            raise DataNotFoundError(
                f"No graph annotations found at {graph_dir}. "
                f"Relationformer training requires PID2Graph-format JSON files "
                f"with 'nodes' and 'edges'. See training/README.md for the schema."
            )

    def train(self) -> dict:
        # Even if data exists, the model implementation is deferred
        raise NotInstalledError(
            "Relationformer training loop is not implemented yet. "
            "This is a structural placeholder. Add the training loop in "
            "training/trainers/topology_trainer.py once the model is wired up."
        )

    def evaluate(self, weights: str) -> dict:
        return {}

    def export(self, weights: str, format: str = "onnx") -> str | None:
        return None
