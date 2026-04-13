"""M7 topology wrappers — rule-based (mockup) and stubs."""
from __future__ import annotations

from typing import Any

import experiments._bootstrap  # noqa: F401

from registry.base import (
    BaseTopology,
    NotInstalledError,
    RunMeta,
    TopologyResult,
)


class RuleTopologyEngine(BaseTopology):
    """Wraps mockup.modules.m7_topology.build_topology."""

    name = "rule_based"

    def is_available(self) -> bool:
        try:
            import networkx  # noqa: F401
            return True
        except ImportError:
            return False

    def build(
        self,
        symbols: list[dict],
        pipes: list[dict],
        texts: list[dict],
        text_map_threshold: int = 80,
        pipe_buffer: int = 15,
        **kwargs: Any,
    ) -> TopologyResult:
        try:
            from modules.m7_topology import build_topology  # type: ignore
        except ImportError as e:
            raise NotInstalledError(f"Failed to import mockup m7_topology: {e}") from e

        # Convert pipes back to mockup format if they came from our LineResult schema
        mockup_pipes = []
        for i, p in enumerate(pipes, 1):
            if "start" in p and isinstance(p["start"], list):
                mockup_pipes.append({
                    "id": p.get("id", f"PIPE_{i:03d}"),
                    "start": {"x": int(p["start"][0]), "y": int(p["start"][1])},
                    "end": {"x": int(p["end"][0]), "y": int(p["end"][1])},
                    "length": float(p.get("length", 0)),
                    "angle": float(p.get("angle", 0)),
                    "type": p.get("type", "solid"),
                })
            else:
                mockup_pipes.append(p)

        # Convert texts back if from our OCRResult schema
        mockup_texts = []
        for i, t in enumerate(texts, 1):
            if "bbox_xyxy" in t:
                bx = t["bbox_xyxy"]
                mockup_texts.append({
                    "id": t.get("id", f"TXT_{i:03d}"),
                    "content": t.get("text", ""),
                    "confidence": t.get("confidence", 0),
                    "bbox": {
                        "x": int(bx[0]),
                        "y": int(bx[1]),
                        "width": int(bx[2] - bx[0]),
                        "height": int(bx[3] - bx[1]),
                    },
                    "center": {
                        "x": int((bx[0] + bx[2]) / 2),
                        "y": int((bx[1] + bx[3]) / 2),
                    },
                    "tag_type": t.get("tag_type"),
                })
            else:
                mockup_texts.append(t)

        graph, connections, stats = build_topology(
            symbols=symbols,
            pipes=mockup_pipes,
            texts=mockup_texts,
            text_map_threshold=text_map_threshold,
            pipe_buffer=pipe_buffer,
        )

        isolated_nodes = list(stats.get("isolated_symbols", [])) \
            if isinstance(stats.get("isolated_symbols"), (list, tuple, set)) else []

        return TopologyResult(
            num_nodes=int(stats.get("nodes", graph.number_of_nodes() if graph else 0)),
            num_edges=int(stats.get("edges", graph.number_of_edges() if graph else 0)),
            connections=list(connections),
            isolated_nodes=isolated_nodes,
            meta=RunMeta(
                model_name=self.name,
                params={
                    "text_map_threshold": text_map_threshold,
                    "pipe_buffer": pipe_buffer,
                    "stats": stats,
                },
            ),
        )


class RelationformerEngine(BaseTopology):
    name = "relationformer"
    install_hint = "Relationformer not implemented yet — pretrained weights not available."

    def is_available(self) -> bool:
        return False

    def build(self, symbols, pipes, texts, **kwargs: Any) -> TopologyResult:
        raise NotInstalledError(self.install_hint)


TOPOLOGY_REGISTRY: dict[str, type[BaseTopology]] = {
    "rule_based": RuleTopologyEngine,
    "relationformer": RelationformerEngine,
}


def get_topology_engine(name: str) -> BaseTopology:
    if name not in TOPOLOGY_REGISTRY:
        raise KeyError(
            f"Unknown topology engine: {name}. Available: {sorted(TOPOLOGY_REGISTRY.keys())}"
        )
    return TOPOLOGY_REGISTRY[name]()


def list_topology_engines() -> list[dict]:
    out = []
    for name, cls in TOPOLOGY_REGISTRY.items():
        try:
            inst = cls()
            available = inst.is_available()
        except Exception:
            available = False
        out.append({
            "name": name,
            "available": available,
            "hint": getattr(cls, "install_hint", None) if not available else None,
        })
    return out
