"""P4 — 룰 베이스가 못 푼 텍스트(주로 UNKNOWN)를 로컬 LLM(Qwen3.6-27B)으로 재분류.

설계:
  - 27B 모델은 한 번만 로드 (비용 ↑)
  - UNKNOWN 만 batch 50 단위로 일괄 분류
  - 응답은 JSON 배열로 강제 (시스템 프롬프트)
  - 파싱 실패 시 카테고리 그대로 (fallback to UNKNOWN)
"""
from __future__ import annotations

import json
import os
import re
import time
from typing import Any

# 사용 가능 카테고리 (룰베이스와 일치)
CATEGORIES = [
    "TAG", "SPEC", "LINE_SIZE", "PIPE_ID", "FLOW_DIR",
    "HEADER", "UNIT", "PURE_NUMBER", "NOTE", "UNKNOWN",
]


SYSTEM_PROMPT = """당신은 P&ID(Piping & Instrumentation Diagram) 도면 텍스트 분류 전문가입니다.
주어진 텍스트 각각을 정확히 다음 카테고리 중 하나로 분류하세요:

- TAG: 심볼에 매칭되는 메인 태그 (예: AV195, FT12, TIE03, CV04, FCV02)
- SPEC: 괄호로 둘러싼 보조 스펙/상태 (예: (LP), (F.C), (N.O), (N.C))
- LINE_SIZE: 배관 사이즈 (예: 3/4\", 1/2\", DN50, 25mm)
- PIPE_ID: 배관 라인 ID (예: DR11, P-1001-A, L-100-CS)
- FLOW_DIR: 흐름/방향 (예: TO TANK, FROM PUMP, UP, DN, OUTLET)
- HEADER: 도면 메타데이터 (예: REV, SHEET, P&ID, TITLE, BY, DATE)
- UNIT: 단위/규격 (예: PSIG, BAR, TYP, ASME, ANSI)
- PURE_NUMBER: 숫자만 (예: 100, 0.5)
- NOTE: 긴 주석이나 자유 문장 (NOTE 1: ...)
- UNKNOWN: 위 어디에도 분명히 속하지 않음

규칙:
- 응답은 반드시 JSON 배열만, 다른 설명 일절 금지
- 입력 순서 그대로 출력
- 각 항목 형식: {"text": "...", "category": "..."}
- 모호하면 UNKNOWN
"""


def _build_user_prompt(texts: list[str]) -> str:
    numbered = "\n".join(f"{i+1}. {t}" for i, t in enumerate(texts))
    return f"다음 텍스트들을 분류하세요:\n\n{numbered}\n\nJSON 배열로만 답하세요."


def _parse_response(raw: str, n_expected: int) -> list[str | None]:
    """응답에서 JSON 배열 추출 후 카테고리 리스트로. 파싱 실패는 None."""
    # JSON 배열 영역 찾기 (```json ...``` 같은 마크다운도 처리)
    m = re.search(r"\[[\s\S]*\]", raw)
    if not m:
        return [None] * n_expected
    try:
        arr = json.loads(m.group(0))
    except Exception:
        return [None] * n_expected
    cats: list[str | None] = []
    for item in arr:
        c = (item or {}).get("category") if isinstance(item, dict) else None
        if c in CATEGORIES:
            cats.append(c)
        else:
            cats.append(None)
    # 길이 보정
    if len(cats) < n_expected:
        cats.extend([None] * (n_expected - len(cats)))
    elif len(cats) > n_expected:
        cats = cats[:n_expected]
    return cats


class QwenClassifier:
    """Qwen3.6-27B 로컬 분류기 (텍스트-only 호출).

    Qwen3.6 는 multimodal 이지만 image 없이 텍스트만 보내도 동작한다 (transformers 4.50+).
    한 번 load() 후 classify(texts) 를 여러 번 호출.
    """

    def __init__(
        self,
        # 기본: env var → HF model id (자동 다운로드). exec_v1 에선 CFG.qwen_path 가 명시적으로 전달.
        model_path: str = os.environ.get("SEMES_QWEN_PATH", "Qwen/Qwen2.5-VL-72B-Instruct"),
        device: str = os.environ.get("SEMES_QWEN_DEVICE", "cuda:0"),
        torch_dtype: str = "bfloat16",
        max_new_tokens: int = 2000,
    ):
        self.model_path = model_path
        self.device = device
        self.torch_dtype = torch_dtype
        self.max_new_tokens = max_new_tokens
        self.model = None
        self.processor = None

    def load(self) -> None:
        import torch
        from transformers import AutoModelForImageTextToText, AutoProcessor

        dtype = {"float16": torch.float16, "bfloat16": torch.bfloat16}.get(
            self.torch_dtype, torch.bfloat16)

        print(f"[QwenClassifier] loading {self.model_path} (dtype={self.torch_dtype}, device={self.device})")
        t0 = time.time()

        self.processor = AutoProcessor.from_pretrained(self.model_path)
        device_map = {"": self.device} if self.device.startswith("cuda") else "auto"
        self.model = AutoModelForImageTextToText.from_pretrained(
            self.model_path, torch_dtype=dtype, device_map=device_map,
            attn_implementation="sdpa",
        )
        self.model.eval()
        print(f"[QwenClassifier] loaded in {time.time()-t0:.1f}s")
        try:
            idx = int(self.device.split(":")[1]) if ":" in self.device else 0
            alloc_gb = torch.cuda.memory_allocated(idx) / (1024 ** 3)
            print(f"[QwenClassifier] GPU{idx} memory: {alloc_gb:.2f} GB")
        except Exception:
            pass

    def _ask(self, system: str, user: str) -> str:
        import torch
        messages = [
            {"role": "system", "content": [{"type": "text", "text": system}]},
            {"role": "user", "content": [{"type": "text", "text": user}]},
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
        inputs = self.processor(text=[text], padding=True, return_tensors="pt").to(self.model.device)
        with torch.no_grad():
            out = self.model.generate(**inputs, max_new_tokens=self.max_new_tokens, do_sample=False)
        new_tokens = out[:, inputs["input_ids"].shape[1]:]
        return self.processor.batch_decode(new_tokens, skip_special_tokens=True)[0].strip()

    def classify(self, texts: list[str], batch_size: int = 50) -> list[str]:
        """텍스트 리스트 → 카테고리 리스트. 동일 길이.
        파싱 실패한 항목은 'UNKNOWN' 유지.
        """
        out: list[str] = []
        for i in range(0, len(texts), batch_size):
            chunk = texts[i:i + batch_size]
            user = _build_user_prompt(chunk)
            raw = self._ask(SYSTEM_PROMPT, user)
            cats = _parse_response(raw, len(chunk))
            for c in cats:
                out.append(c if c else "UNKNOWN")
            print(f"[QwenClassifier] batch {i//batch_size + 1}: {len(chunk)} texts → "
                  f"{sum(1 for c in cats if c)} parsed")
        return out
