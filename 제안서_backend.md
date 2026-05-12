# 제안서 — Backend 측 (AI 표준 계약 소비)

## 0. 배경 / 목표

[pid.py](backend/api/ml/engines/pid.py) 가 AI 내부 구조(stage 마커 regex, `07_graph/graph.json` 경로, `_convert_graph` 카테고리 매핑)에 결합돼 있음. AI 가 새 버전(`exec_v3`)을 내면 backend 도 같이 PR 필요.

→ AI 가 **표준 계약** (제안서_AI.md 1 절) 을 따르도록 협의하고, backend 는 그 계약만 의존하는 **generic runner** 한 개로 모든 AI 버전을 처리한다. 신규 버전 추가는 env 두 줄.

이 문서는 backend 팀의 작업 명세.

## 1. 핵심 변경

### 1-1. 신규: `SubprocessAIEngine` (generic runner)

[backend/api/ml/engines/](backend/api/ml/engines/) 아래 신규 파일 `subprocess_runner.py`:

```python
"""표준 계약(AI/CONTRACT.md)을 만족하는 AI 파이프라인의 generic 호출자.
어떤 AI 버전이든 contract 준수하면 코드 변경 없이 등록 가능."""
from __future__ import annotations

import json, os, subprocess
from pathlib import Path
from typing import Any
from .base import InferenceEngine, ProgressCb, UnsupportedInputFormat


class SubprocessAIEngine:
    def __init__(self, name: str, entry: Path, venv_python: Path,
                 supported_inputs: set[str]):
        self.name = name
        self.entry = entry
        self.venv_python = venv_python
        self.supported_inputs = supported_inputs

    def supports(self, fmt: str) -> bool:
        return fmt.upper() in self.supported_inputs

    def prepare_input(self, source: Path, fmt: str, work_dir: Path,
                      progress_cb: ProgressCb = None) -> Path:
        fmt = fmt.upper()
        if not self.supports(fmt):
            raise UnsupportedInputFormat(self.name, fmt, self.supported_inputs)
        if fmt == "DXF":
            return source
        if fmt == "DWG":
            from ml.converters import dwg_to_dxf
            return dwg_to_dxf.convert(source, work_dir)
        raise UnsupportedInputFormat(self.name, fmt, self.supported_inputs)

    def run(self, prepared_input: Path, out_dir: Path, *,
            device: str | None = None,
            progress_cb: ProgressCb = None,
            progress_offset: int = 5,
            progress_span: int = 90,
            weights: Path | None = None,
            **opts: Any) -> dict:
        out_dir.mkdir(parents=True, exist_ok=True)
        cmd = [str(self.venv_python), str(self.entry),
               "--dxf", str(prepared_input),
               "--out-dir", str(out_dir)]
        if device:
            cmd += ["--device", device]
        if weights:
            cmd += ["--weights", str(weights)]
        for k, v in (opts or {}).items():
            if v in (None, False): continue
            key = "--" + k.replace("_", "-")
            cmd += [key] if v is True else [key, str(v)]

        env = os.environ.copy()
        # 표준 env (AI 측이 우선 사용)
        env["AI_OUT_DIR"] = str(out_dir)
        if device == "cpu":
            env["AI_GPU_DEVICE"] = ""
        elif device and device.startswith("cuda:"):
            env["AI_GPU_DEVICE"] = device.split(":", 1)[1]

        proc = subprocess.Popen(cmd, env=env, stdout=subprocess.PIPE,
                                stderr=subprocess.STDOUT, text=True, bufsize=1)
        tail: list[str] = []
        for line in proc.stdout:
            tail.append(line.rstrip())
            ev = self._parse_event(line)
            if ev and progress_cb and ev.get("status") in {"start", "done"}:
                pct = progress_offset + int(ev["pct"] * progress_span / 100)
                progress_cb(pct, ev["stage"])

        rc = proc.wait()
        if rc != 0:
            raise RuntimeError(f"{self.name} failed (rc={rc}):\n" + "\n".join(tail[-40:]))

        result_path = out_dir / "result.json"
        if not result_path.exists():
            raise RuntimeError(f"{self.name}: result.json not produced at {result_path}")

        result = json.loads(result_path.read_text(encoding="utf-8-sig"))
        result.setdefault("_meta", {})["engine"] = self.name
        return result

    @staticmethod
    def _parse_event(line: str) -> dict | None:
        s = line.strip()
        if not s.startswith("{"):
            return None
        try:
            ev = json.loads(s)
            if isinstance(ev, dict) and "stage" in ev and "pct" in ev:
                return ev
        except json.JSONDecodeError:
            return None
        return None
```

핵심:
- AI 내부를 모름 — `--dxf`, `--out-dir` 만 알려주고 `result.json` 읽음
- 진행 이벤트는 stdout JSONL 파싱 (status=start/done 만 progress_cb 호출)
- 실패 시 마지막 40 줄 포함해 raise → Celery task 에서 그대로 노출

### 1-2. 변경: `engines/__init__.py` 환경 기반 등록

```python
"""표준 계약 기반 AI 엔진 등록. 신규 버전 추가 = env 두 줄."""
import os
from pathlib import Path
from .subprocess_runner import SubprocessAIEngine
from .v21 import V21Engine  # 레거시 in-process 유지 (옵션)

REGISTRY: dict[str, object] = {}

def _maybe_register(name: str, entry_env: str, python_env: str,
                    supported_inputs: set[str]):
    entry = os.environ.get(entry_env)
    py = os.environ.get(python_env)
    if entry and py and Path(entry).exists() and Path(py).exists():
        REGISTRY[name] = SubprocessAIEngine(
            name=name, entry=Path(entry), venv_python=Path(py),
            supported_inputs=supported_inputs)

# 새 AI 버전 추가는 여기에 한 줄 + env 두 줄로 끝.
_maybe_register("pid", "AI_PID_ENTRY", "AI_PID_PYTHON", {"DXF", "DWG"})
_maybe_register("v3",  "AI_V3_ENTRY",  "AI_V3_PYTHON",  {"DXF", "DWG"})

# v21 (in-process) 은 별도 등록 — 점진 제거 예정
REGISTRY["v21"] = V21Engine()

DEFAULT_ENGINE = os.environ.get("AI_DEFAULT_ENGINE", "v3" if "v3" in REGISTRY else "pid")
```

docker-compose env 예시:
```yaml
AI_PID_ENTRY:    /opt/ai/pipeline/run.py
AI_PID_PYTHON:   /opt/ai/.venv/bin/python
AI_V3_ENTRY:     /opt/ai_v3/run.py
AI_V3_PYTHON:    /opt/ai_v3/.venv/bin/python
AI_DEFAULT_ENGINE: v3
```

### 1-3. 삭제 대상

- [backend/api/ml/engines/pid.py](backend/api/ml/engines/pid.py) — AI 측 wrapper 가 표준 계약 준수 후 제거 가능 (단계 2 ~ 3 참조)
- [pid.py](backend/api/ml/engines/pid.py) 의 `_convert_graph` (CATEGORY_MAP) — AI 측으로 이관 (제안서_AI.md 2-1)
- [pid.py](backend/api/ml/engines/pid.py) 의 `_STAGE_START_RE` regex 와 `STAGE_WEIGHTS` — 더 이상 필요 없음 (AI 가 pct 직접 제공)

### 1-4. 정리 대상

- [tasks/__init__.py:35](backend/api/tasks/__init__.py) 의 v21 weight eager probe — v21 비활성 시 noise. 조건부화 또는 제거
- [routers/health.py:32](backend/api/routers/health.py) 의 PP_WEIGHTS 하드코딩 — `DEFAULT_ENGINE` 의 weights 로 동적 검사
- [docker-compose.yml](backend/docker-compose.yml) 의 `PP_WEIGHTS`, `AI_PIPELINE_DIR`, `AI_MODELS_DIR` — 위 1-2 의 env 로 일원화

## 2. 영향 받는 외부 인터페이스

### 2-1. FastAPI 응답 (frontend 가 받는 schema)

- 기존: `_convert_graph` 결과 + `_meta` 가 [drawings.py](backend/api/routers/drawings.py) 응답에 들어감
- 변경 후: AI 가 `result.json` 으로 같은 형태 직접 작성 → backend 는 그대로 전달
- frontend 측 변경 거의 없음 (제안서_frontend.md 1 절 참조)

### 2-2. drawings.engine 컬럼

- 기존: `"v21" | "pid" | NULL` (NULL → default)
- 변경 후: `"v21" | "pid" | "v3" | NULL`. enum 검증 없음 (REGISTRY 등록 기반)
- alembic 마이그레이션 불필요 (varchar 그대로)

### 2-3. `/api/v1/drawings/engines`

- 기존: `list_engines()` 가 `name, weights, supported_inputs, default` 반환
- 변경 후: `weights` 필드 의미 약함 (runner 는 가중치 path 안 가짐) → 빈 문자열 또는 제거. frontend 영향 확인 필요

## 3. 단계별 진행 순서

| 단계 | 작업 | AI 측 선행조건 | backend deploy |
|---|---|---|---|
| B1 | `SubprocessAIEngine` 작성 + 단위 테스트 | 없음 | dev 만 |
| B2 | `engines/__init__.py` env 기반 등록 + 기존 pid/v21 병존 | AI: pipeline 에 wrapper 추가 (제안서_AI.md S2) | dev → stage |
| B3 | docker-compose.yml env 정리, 기존 `AI_PIPELINE_DIR` 등 deprecated | AI: exec_v3 wrapper (제안서_AI.md S3) | stage → prod 검증 후 |
| B4 | `pid.py` 삭제, `_convert_graph` 제거 | AI: pid pipeline 도 표준 계약 준수 완료 | prod |
| B5 | health.py / tasks/__init__.py 정리 | — | 부수 |

B2 가 가장 중요한 분기점 — 여기서부터 새 엔진은 env 두 줄로 추가됨.

## 4. 검증

### 4-1. 단위 테스트 (B1)

`tests/ml/test_subprocess_runner.py`:
```python
def test_parse_event_valid():
    assert SubprocessAIEngine._parse_event(
        '{"stage":"a","status":"start","pct":5}'
    ) == {"stage": "a", "status": "start", "pct": 5}

def test_parse_event_garbage():
    assert SubprocessAIEngine._parse_event("hello world") is None

def test_run_with_mock_ai(tmp_path):
    # mock AI: stdout JSONL + result.json 작성하는 더미 스크립트
    ...
```

### 4-2. 통합 (B2)

- 기존 pid wrapper 가 emit + result.json 으로 표준 계약 만족 후
- `curl -X POST .../drawings/upload` → 실제 분석 → progress 갱신 → `/api/v1/drawings/{id}/result` 응답 검증
- 기존 frontend WPF 가 깨지지 않는지 (schema 호환)

### 4-3. 신규 엔진 추가 시연 (B3)

- exec_v3 wrapper 받은 뒤, env 두 줄(`AI_V3_ENTRY`, `AI_V3_PYTHON`) 추가만으로 v3 엔진 노출 확인
- `/api/v1/drawings/engines` 응답에 v3 등장
- `engine="v3"` 로 업로드 → 정상 동작

## 5. 위험 / 트레이드오프

| 항목 | 위험 | 완화 |
|---|---|---|
| AI 측이 진행 이벤트 안 보내면? | progress 0% 정지처럼 보임 | runner 가 ping pattern 으로 alive 신호 (옵션) 또는 frontend 가 "분석 중" 표시 |
| AI 의 result.json 이 schema_version 점프 | backend 가 모르는 필드 통과시키지만 type enum 변경 시 frontend 깨짐 | schema_version 호환 정책 명문화 — minor (1.1) 는 additive only |
| AI 측 schema 변환 책임 이관 | AI 팀의 도메인 매핑 실수 | 단위 테스트 (AI 측) + frontend 의 schema validator (제안서_frontend.md 3-2) |
| v21 in-process 엔진 유지 비용 | torch/paddle 무거운 deps 가 worker venv 에 계속 남음 | v21 사용처 없으면 단계 B4 와 함께 제거 |

## 6. 부수 정리 (인수인계.md 미해결 항목 포함)

- [ ] `v21_best.pt` 미보유 — v21 deprecate 결정 시 제거 가능
- [ ] [health.py](backend/api/routers/health.py) 하드코딩 v21 weight 검사 → default 엔진 기반으로
- [ ] [start-all.ps1](start-all.ps1) 의 health 폴링 `TimeoutSec 1` → 3
- [ ] [start-all.ps1](start-all.ps1) 에 `PID_USE_REAL_API=true` 자동 셋

## 7. 의문 / 협의 필요

- [ ] `node.type` 의 enum 책임 — AI 가 6 종에 매핑할지, backend 가 validator 둘지
- [ ] error 시 부분 결과 정책 — `partial.json` 받을지, 그냥 fail 처리할지
- [ ] DWG → DXF 변환은 backend 가 계속 책임 (libredwg) — AI 는 DXF 만 받음. OK?
- [ ] supported_inputs 의 source of truth — env? AI 측 stdout 의 `info` 이벤트?
