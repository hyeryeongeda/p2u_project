"""M10 VLM wrappers — Qwen2.5-VL (lazy HF) and stubs."""
from __future__ import annotations

import time
from typing import Any

import experiments._bootstrap  # noqa: F401

from registry.base import (
    BaseVLM,
    NotInstalledError,
    RunMeta,
    VLMResult,
)


class Qwen25VLModel(BaseVLM):
    name = "qwen2.5_vl"

    def __init__(self) -> None:
        self.model: Any = None
        self.processor: Any = None
        self.device: str = "cpu"
        self.model_path: str = ""

    def is_available(self) -> bool:
        try:
            import transformers  # noqa: F401
            return True
        except ImportError:
            return False

    def load(
        self,
        model_path: str = "Qwen/Qwen2.5-VL-3B-Instruct",
        device: str = "cuda",
        **kwargs: Any,
    ) -> None:
        try:
            from transformers import AutoProcessor
        except ImportError as e:
            raise NotInstalledError(
                "transformers not installed. Install with: pip install transformers"
            ) from e

        # Try to load the Qwen2.5-VL conditional generation class.
        # Some transformers versions need different class names.
        try:
            from transformers import Qwen2_5_VLForConditionalGeneration  # type: ignore
            cls = Qwen2_5_VLForConditionalGeneration
        except ImportError:
            try:
                from transformers import Qwen2VLForConditionalGeneration  # type: ignore
                cls = Qwen2VLForConditionalGeneration
            except ImportError as e:
                raise NotInstalledError(
                    f"transformers does not expose a Qwen2.5-VL class: {e}. "
                    "Upgrade transformers (pip install -U transformers) and retry."
                ) from e

        try:
            self.processor = AutoProcessor.from_pretrained(model_path)
            self.model = cls.from_pretrained(model_path, torch_dtype="auto").to(device)
            self.model.eval()
        except (ConnectionError, OSError) as e:
            raise NotInstalledError(
                f"Failed to download Qwen2.5-VL weights from HuggingFace: {e}. "
                "Check internet connectivity or pre-cache the model."
            ) from e

        self.device = device
        self.model_path = model_path

    def classify(self, crop_image: Any, prompt: str, **kwargs: Any) -> VLMResult:
        if self.model is None:
            raise RuntimeError("Qwen25VLModel.classify called before load")
        try:
            from PIL import Image
            import torch
        except ImportError as e:
            raise NotInstalledError(f"Required dependency missing: {e}") from e

        if hasattr(crop_image, "shape"):
            # numpy array → PIL
            arr = crop_image
            if arr.ndim == 3 and arr.shape[2] == 3:
                from cv2 import cvtColor, COLOR_BGR2RGB  # type: ignore
                arr = cvtColor(arr, COLOR_BGR2RGB)
            pil = Image.fromarray(arr)
        else:
            pil = crop_image

        messages = [
            {
                "role": "user",
                "content": [
                    {"type": "image", "image": pil},
                    {"type": "text", "text": prompt},
                ],
            }
        ]
        try:
            text = self.processor.apply_chat_template(
                messages, tokenize=False, add_generation_prompt=True
            )
            inputs = self.processor(
                text=[text], images=[pil], return_tensors="pt"
            ).to(self.device)
        except Exception as e:
            return VLMResult(
                classification="",
                confidence=0.0,
                meta=RunMeta(
                    model_name=self.name,
                    params={"prompt": prompt, "model_path": self.model_path},
                    error=f"processor_failed: {e}",
                ),
            )

        t0 = time.perf_counter()
        with torch.no_grad():
            generated = self.model.generate(**inputs, max_new_tokens=64)
        elapsed = time.perf_counter() - t0

        prompt_len = inputs["input_ids"].shape[1]
        new_tokens = generated[:, prompt_len:]
        text_out = self.processor.batch_decode(new_tokens, skip_special_tokens=True)[0]

        return VLMResult(
            classification=text_out.strip(),
            confidence=1.0,  # VLM doesn't return calibrated confidence
            logits=None,
            meta=RunMeta(
                model_name=self.name,
                params={"prompt": prompt, "model_path": self.model_path},
                inference_time_s=elapsed,
                device=self.device,
            ),
        )


class PaliGemmaModel(BaseVLM):
    name = "paligemma2"
    install_hint = "PaliGemma2 wrapper not implemented yet — placeholder."

    def is_available(self) -> bool:
        return False

    def load(self, model_path: str, device: str = "cuda", **kwargs: Any) -> None:
        raise NotInstalledError(self.install_hint)

    def classify(self, crop_image: Any, prompt: str, **kwargs: Any) -> VLMResult:
        raise NotInstalledError(self.install_hint)


VLM_REGISTRY: dict[str, type[BaseVLM]] = {
    "qwen2.5_vl_7b": Qwen25VLModel,
    "qwen2.5_vl_3b": Qwen25VLModel,
    "qwen2.5_vl": Qwen25VLModel,
    "paligemma2": PaliGemmaModel,
}


def get_vlm(name: str) -> BaseVLM:
    if name not in VLM_REGISTRY:
        raise KeyError(
            f"Unknown VLM: {name}. Available: {sorted(VLM_REGISTRY.keys())}"
        )
    return VLM_REGISTRY[name]()


def list_vlms() -> list[dict]:
    out = []
    for name, cls in VLM_REGISTRY.items():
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
