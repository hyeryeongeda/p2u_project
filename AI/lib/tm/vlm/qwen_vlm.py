"""P5 — Qwen 3.6 27B 멀티모달 호출. 박스 crop + 후보 텍스트 → 메인 태그 결정.

P4 (텍스트 분류) 와 같은 모델이지만 image 입력을 함께 보낸다.
처리 흐름:
  1. 풀 PNG 에서 어려운 심볼 주변 crop 떼기 (padding 포함)
  2. 후보 텍스트 리스트 (매칭 안 된 거 중 거리 가까운 것) 와 함께 VLM 에 질의
  3. 응답이 후보 중 하나면 매칭 추가, "none" 또는 파싱 실패면 미매칭 유지
"""
from __future__ import annotations

import json
import os
import re
import time
from typing import Any


VLM_SYSTEM = """당신은 P&ID(Piping & Instrumentation Diagram) 도면 분석 전문가입니다.
주어진 이미지에는 P&ID 의 한 부분이 보이고, 중심에 메인 심볼(장비/계기/밸브)이 있습니다.
주변에 떠다니는 텍스트 후보 목록 중에서 **이 메인 심볼의 메인 태그(라벨)** 1개를 골라주세요.

규칙:
- 후보 중 정확히 하나를 골라 답합니다 (예: "HT01")
- 어떤 것도 해당하지 않으면 "none"
- 응답은 반드시 JSON 형식: {"tag": "..."}
- 다른 설명 절대 금지
"""


def build_prompt(candidates: list[str]) -> str:
    cand_str = "\n".join(f"- {c}" for c in candidates) if candidates else "(없음)"
    return (
        f"이 이미지의 메인 심볼(중앙 가장 큰 장비/계기) 의 **메인 태그**를 후보 중에서 1개 고르세요.\n\n"
        f"후보 텍스트 목록:\n{cand_str}\n\n"
        f"JSON 으로만 답하세요: {{\"tag\": \"...\"}}"
    )


def parse_answer(raw: str, candidates: list[str]) -> str | None:
    m = re.search(r"\{[\s\S]*?\}", raw)
    if not m:
        return None
    try:
        d = json.loads(m.group(0))
    except Exception:
        return None
    tag = (d or {}).get("tag")
    if not tag or tag.lower() == "none":
        return None
    if tag in candidates:
        return tag
    # 정확 매치 실패: 약식 정규화 (공백/괄호 차이 정도)
    norm = lambda s: re.sub(r"\s+", "", s)
    for c in candidates:
        if norm(c) == norm(tag):
            return c
    return None


class QwenVLMMatcher:
    """Qwen 3.6 27B 멀티모달 호출 — 박스 crop + 후보 텍스트 질의."""

    def __init__(
        self,
        # 기본: env var → HF model id (자동 다운로드). exec_v1 에선 CFG.qwen_path 가 명시적으로 전달.
        model_path: str = os.environ.get("SEMES_QWEN_PATH", "Qwen/Qwen2.5-VL-72B-Instruct"),
        device: str = os.environ.get("SEMES_QWEN_DEVICE", "cuda:0"),
        torch_dtype: str = "bfloat16",
        max_new_tokens: int = 64,
        min_pixels: int | None = 256 * 28 * 28,
        max_pixels: int | None = 1280 * 28 * 28,
    ):
        self.model_path = model_path
        self.device = device
        self.torch_dtype = torch_dtype
        self.max_new_tokens = max_new_tokens
        self.min_pixels = min_pixels
        self.max_pixels = max_pixels
        self.model = None
        self.processor = None

    def load(self) -> None:
        import torch
        from transformers import AutoModelForImageTextToText, AutoProcessor

        dtype = {"float16": torch.float16, "bfloat16": torch.bfloat16}.get(
            self.torch_dtype, torch.bfloat16)

        print(f"[QwenVLM] loading {self.model_path} (device={self.device})")
        t0 = time.time()

        proc_kwargs = {}
        if self.min_pixels is not None:
            proc_kwargs["min_pixels"] = self.min_pixels
        if self.max_pixels is not None:
            proc_kwargs["max_pixels"] = self.max_pixels
        self.processor = AutoProcessor.from_pretrained(self.model_path, **proc_kwargs)

        device_map = {"": self.device} if self.device.startswith("cuda") else "auto"
        self.model = AutoModelForImageTextToText.from_pretrained(
            self.model_path, torch_dtype=dtype, device_map=device_map,
            attn_implementation="sdpa",
        )
        self.model.eval()
        print(f"[QwenVLM] loaded in {time.time()-t0:.1f}s")

    def ask(self, image: Any, prompt: str) -> str:
        import torch
        messages = [
            {"role": "system", "content": [{"type": "text", "text": VLM_SYSTEM}]},
            {"role": "user", "content": [
                {"type": "image", "image": image},
                {"type": "text", "text": prompt},
            ]},
        ]
        try:
            text = self.processor.apply_chat_template(
                messages, tokenize=False, add_generation_prompt=True,
                enable_thinking=False,
            )
        except TypeError:
            text = self.processor.apply_chat_template(
                messages, tokenize=False, add_generation_prompt=True,
            )

        try:
            from qwen_vl_utils import process_vision_info
            image_inputs, video_inputs = process_vision_info(messages)
        except ImportError:
            image_inputs, video_inputs = [image], None

        inputs = self.processor(
            text=[text], images=image_inputs, videos=video_inputs,
            padding=True, return_tensors="pt",
        ).to(self.model.device)

        with torch.no_grad():
            out = self.model.generate(
                **inputs, max_new_tokens=self.max_new_tokens, do_sample=False,
            )
        new_tokens = out[:, inputs["input_ids"].shape[1]:]
        return self.processor.batch_decode(new_tokens, skip_special_tokens=True)[0].strip()

    def match_symbol(self, image: Any, candidates: list[str]) -> str | None:
        """이미지 + 후보 → 매칭된 후보 1개 (또는 None)."""
        if not candidates:
            return None
        prompt = build_prompt(candidates)
        raw = self.ask(image, prompt)
        return parse_answer(raw, candidates)
