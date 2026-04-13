"""Editor type definitions — schema hints + load/save/validate logic.

Each editor type knows how to:
  1. Load a file into a normalized dict that the frontend can render
  2. Validate a dict submitted from the frontend before saving
  3. Serialize the dict back to the correct on-disk format (YAML or JSON)

Adding a new editor type:
  1. Subclass ``Editor`` and implement ``load``, ``validate``, ``dump``
  2. Register it in ``EDITORS`` below
  3. Reference the key from ``gui/registry.py`` entries

The frontend renders forms based on the ``schema()`` hint which describes
the expected top-level keys and their intent — it's not a full JSON Schema,
just enough for a form renderer to make sensible choices.
"""
from __future__ import annotations

import json
from abc import ABC, abstractmethod
from pathlib import Path
from typing import Any

import yaml


class EditorError(ValueError):
    """Raised when validation of a submitted payload fails."""


class Editor(ABC):
    """Base class for all file editors."""

    key: str = "base"
    format: str = "yaml"  # "yaml" or "json"

    def load(self, file_path: Path) -> dict:
        """Load file → dict. Override for custom parsing."""
        if not file_path.exists():
            return self.empty_template()
        text = file_path.read_text(encoding="utf-8")
        if self.format == "yaml":
            return yaml.safe_load(text) or {}
        return json.loads(text) if text.strip() else {}

    def dump(self, file_path: Path, data: dict) -> None:
        """Serialize dict → file. Override for custom formatting."""
        file_path.parent.mkdir(parents=True, exist_ok=True)
        if self.format == "yaml":
            text = yaml.safe_dump(
                data, sort_keys=False, allow_unicode=True, default_flow_style=False
            )
        else:
            text = json.dumps(data, indent=2, ensure_ascii=False) + "\n"
        file_path.write_text(text, encoding="utf-8")

    def empty_template(self) -> dict:
        """Return an empty dict template for create_if_missing flows."""
        return {}

    @abstractmethod
    def validate(self, data: dict) -> dict:
        """Validate and normalize user-submitted data. Raise EditorError on problems."""
        ...

    @abstractmethod
    def schema(self) -> dict:
        """Return a form hint describing the expected structure."""
        ...


# ---------------------------------------------------------------------------
# Grid YAML
# ---------------------------------------------------------------------------


class GridYamlEditor(Editor):
    key = "grid_yaml"
    format = "yaml"

    MODULE_TYPES = ["m4_detection", "m5_line", "m6_ocr", "m7_topology", "m10_vlm"]

    def empty_template(self) -> dict:
        return {
            "experiment": {
                "name": "new_experiment",
                "description": "",
                "module_type": "m4_detection",
                "eval_dataset": "data/eval_set",
                "repeat": 1,
            },
            "grid": {
                "model": [],
            },
        }

    def validate(self, data: dict) -> dict:
        if not isinstance(data, dict):
            raise EditorError("root must be a mapping")
        exp = data.get("experiment")
        if not isinstance(exp, dict):
            raise EditorError("experiment section is required and must be a mapping")
        if not exp.get("name"):
            raise EditorError("experiment.name is required")
        mt = exp.get("module_type")
        if mt not in self.MODULE_TYPES:
            raise EditorError(
                f"experiment.module_type must be one of {self.MODULE_TYPES}, got {mt!r}"
            )
        if not exp.get("eval_dataset"):
            raise EditorError("experiment.eval_dataset is required")
        try:
            exp["repeat"] = int(exp.get("repeat", 1))
        except (TypeError, ValueError) as e:
            raise EditorError(f"experiment.repeat must be an integer: {e}")
        if exp["repeat"] < 1:
            raise EditorError("experiment.repeat must be >= 1")

        grid = data.get("grid")
        if not isinstance(grid, dict):
            raise EditorError("grid section is required and must be a mapping")
        models = grid.get("model")
        if not isinstance(models, list):
            raise EditorError("grid.model must be a list")
        for i, m in enumerate(models):
            if not isinstance(m, dict):
                raise EditorError(f"grid.model[{i}] must be a mapping")
            if not m.get("name"):
                raise EditorError(f"grid.model[{i}].name is required")

        # Normalize param axes: if a value is scalar, keep it; if list, keep list
        # Empty lists are rejected (no combinations would be generated)
        for k, v in grid.items():
            if k == "model":
                continue
            if isinstance(v, list) and not v:
                raise EditorError(f"grid.{k} is an empty list — remove it or add values")

        return data

    def schema(self) -> dict:
        return {
            "editor": self.key,
            "description": "Grid search configuration",
            "sections": [
                {
                    "key": "experiment",
                    "label": "Experiment",
                    "fields": [
                        {"key": "name", "label": "Name", "type": "string", "required": True},
                        {"key": "description", "label": "Description", "type": "string"},
                        {
                            "key": "module_type",
                            "label": "Module type",
                            "type": "enum",
                            "options": self.MODULE_TYPES,
                            "required": True,
                        },
                        {
                            "key": "eval_dataset",
                            "label": "Eval dataset path",
                            "type": "string",
                            "required": True,
                            "hint": "relative to experiments/ (e.g. data/eval_set)",
                        },
                        {"key": "repeat", "label": "Repeat", "type": "int", "default": 1},
                    ],
                },
                {
                    "key": "grid.model",
                    "label": "Model candidates",
                    "type": "model_list",
                    "hint": "Each entry becomes a 'track' in the cartesian product. "
                            "Model-specific kwargs (weights, text_prompt) live inside the model entry.",
                },
                {
                    "key": "grid",
                    "label": "Parameter axes",
                    "type": "param_grid",
                    "hint": "Shared across all models. Each axis is a list of values; "
                            "the cartesian product is computed per model track.",
                },
            ],
        }


# ---------------------------------------------------------------------------
# Base YAML (global defaults)
# ---------------------------------------------------------------------------


class BaseYamlEditor(Editor):
    key = "base_yaml"
    format = "yaml"

    def empty_template(self) -> dict:
        return {"defaults": {}, "paths": {}, "logging": {}}

    def validate(self, data: dict) -> dict:
        if not isinstance(data, dict):
            raise EditorError("root must be a mapping")
        for k in ("defaults", "paths", "logging"):
            if k in data and data[k] is not None and not isinstance(data[k], dict):
                raise EditorError(f"{k} must be a mapping if present")
        return data

    def schema(self) -> dict:
        return {
            "editor": self.key,
            "description": "Global defaults for all experiments",
            "sections": [
                {
                    "key": "defaults",
                    "label": "Defaults",
                    "type": "kv",
                    "hint": "device, output_root, repeat, eval_dataset, …",
                },
                {
                    "key": "paths",
                    "label": "Paths",
                    "type": "kv",
                    "hint": "mockup_root, weights_dir, named weight aliases",
                },
                {
                    "key": "logging",
                    "label": "Logging",
                    "type": "kv",
                    "hint": "level, save_predictions",
                },
            ],
        }


# ---------------------------------------------------------------------------
# Dataset metadata JSON
# ---------------------------------------------------------------------------


class MetadataJsonEditor(Editor):
    key = "metadata_json"
    format = "json"

    def empty_template(self) -> dict:
        return {
            "name": "new_dataset",
            "description": "",
            "images_dir": "",
            "labels_dir": "",
            "format": "yolo",
            "num_classes": 0,
            "class_names": [],
            "image_glob": "*.jpg",
            "use_full_val": True,
        }

    def validate(self, data: dict) -> dict:
        if not isinstance(data, dict):
            raise EditorError("root must be a mapping")
        required = ["images_dir", "labels_dir"]
        for k in required:
            if not data.get(k):
                raise EditorError(f"{k} is required")
        if "num_classes" in data:
            try:
                data["num_classes"] = int(data["num_classes"])
            except (TypeError, ValueError):
                raise EditorError("num_classes must be an integer")
        if "class_names" in data and not isinstance(data["class_names"], list):
            raise EditorError("class_names must be a list")
        if "image_files" in data:
            if data["image_files"] is None:
                data.pop("image_files")
            elif not isinstance(data["image_files"], list):
                raise EditorError("image_files must be a list or null")
        return data

    def schema(self) -> dict:
        return {
            "editor": self.key,
            "description": "Dataset pointer + class names",
            "sections": [
                {
                    "key": "_top",
                    "label": "Metadata",
                    "fields": [
                        {"key": "name", "label": "Name", "type": "string"},
                        {"key": "description", "label": "Description", "type": "string"},
                        {"key": "images_dir", "label": "Images dir", "type": "string", "required": True},
                        {"key": "labels_dir", "label": "Labels dir", "type": "string", "required": True},
                        {"key": "data_yaml", "label": "data.yaml (ultralytics)", "type": "string"},
                        {"key": "format", "label": "Format", "type": "enum", "options": ["yolo", "coco", "voc"]},
                        {"key": "num_classes", "label": "# classes", "type": "int"},
                        {"key": "image_glob", "label": "Image glob", "type": "string", "default": "*.jpg"},
                        {"key": "use_full_val", "label": "Use full val (ultralytics fast path)", "type": "bool"},
                    ],
                },
                {
                    "key": "class_names",
                    "label": "Class names",
                    "type": "string_list",
                    "hint": "Ordered list, index = class_id",
                },
                {
                    "key": "image_files",
                    "label": "Explicit file list (optional)",
                    "type": "string_list",
                    "hint": "If set, overrides image_glob. Used by samples metadata.",
                },
            ],
        }


# ---------------------------------------------------------------------------
# Raw fallback editor (YAML or JSON as text)
# ---------------------------------------------------------------------------


class RawYamlEditor(Editor):
    key = "raw_yaml"
    format = "yaml"

    def load(self, file_path: Path) -> dict:
        text = file_path.read_text(encoding="utf-8") if file_path.exists() else ""
        return {"_raw_text": text}

    def dump(self, file_path: Path, data: dict) -> None:
        text = data.get("_raw_text", "")
        # Parse to verify it's valid YAML before writing
        try:
            yaml.safe_load(text)
        except yaml.YAMLError as e:
            raise EditorError(f"invalid YAML: {e}")
        file_path.parent.mkdir(parents=True, exist_ok=True)
        file_path.write_text(text, encoding="utf-8")

    def validate(self, data: dict) -> dict:
        if not isinstance(data, dict) or "_raw_text" not in data:
            raise EditorError("raw editor requires {_raw_text: ...}")
        return data

    def schema(self) -> dict:
        return {
            "editor": self.key,
            "description": "Raw YAML text editor (fallback)",
            "sections": [{"key": "_raw_text", "label": "Content", "type": "text"}],
        }


class RawJsonEditor(Editor):
    key = "raw_json"
    format = "json"

    def load(self, file_path: Path) -> dict:
        text = file_path.read_text(encoding="utf-8") if file_path.exists() else ""
        return {"_raw_text": text}

    def dump(self, file_path: Path, data: dict) -> None:
        text = data.get("_raw_text", "")
        try:
            json.loads(text) if text.strip() else None
        except json.JSONDecodeError as e:
            raise EditorError(f"invalid JSON: {e}")
        file_path.parent.mkdir(parents=True, exist_ok=True)
        file_path.write_text(text, encoding="utf-8")

    def validate(self, data: dict) -> dict:
        if not isinstance(data, dict) or "_raw_text" not in data:
            raise EditorError("raw editor requires {_raw_text: ...}")
        return data

    def schema(self) -> dict:
        return {
            "editor": self.key,
            "description": "Raw JSON text editor (fallback)",
            "sections": [{"key": "_raw_text", "label": "Content", "type": "text"}],
        }


# ---------------------------------------------------------------------------
# Registry
# ---------------------------------------------------------------------------


EDITORS: dict[str, Editor] = {
    GridYamlEditor.key: GridYamlEditor(),
    BaseYamlEditor.key: BaseYamlEditor(),
    MetadataJsonEditor.key: MetadataJsonEditor(),
    RawYamlEditor.key: RawYamlEditor(),
    RawJsonEditor.key: RawJsonEditor(),
}


def get_editor(key: str) -> Editor:
    if key not in EDITORS:
        raise EditorError(f"unknown editor: {key}. available: {sorted(EDITORS)}")
    return EDITORS[key]
