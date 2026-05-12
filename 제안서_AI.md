# 제안서 — AI 측 (Backend 표준 계약 준수)

## 0. 배경 / 목표

현재 backend의 [pid.py](backend/api/ml/engines/pid.py) 가 AI 파이프라인 내부 구조(stage 이름, 출력 경로, graph.json schema)를 알고 있어 **AI 버전이 바뀔 때마다 backend도 같이 수정**해야 함.

→ AI 와 backend 간 **표준 계약**을 정의하고, AI 가 그 계약을 만족하는 wrapper 만 제공하면 backend 는 코드 변경 없이 새 버전을 받을 수 있도록 한다.

이 문서는 AI 팀이 해야 할 작업 명세서.

## 1. 표준 계약 (Backend가 기대하는 인터페이스)

### 1-1. CLI 시그니처

```
python <entry.py> --dxf <abs path> --out-dir <abs path>
                  [--device cuda:N | cpu]
                  [--weights <abs path>]
                  [--<extra-opts> ...]
```

- 입력: `--dxf` (필수), `--out-dir` (필수)
- 성공 시 exit code 0, 실패 시 비-0
- stdout/stderr 는 자유 (단, 진행 이벤트는 표준 형식 사용 — 1-2 참조)

### 1-2. 진행률 이벤트 (stdout JSONL)

각 stage 시작/종료 시 stdout 에 **한 줄짜리 JSON** 출력:

```json
{"stage":"a_render","status":"start","pct":5}
{"stage":"a_render","status":"done","pct":15,"elapsed_s":1.8}
{"stage":"b_detect","status":"start","pct":15}
...
{"stage":"done","status":"done","pct":100}
```

필드:
- `stage`: stage 식별자 (자유 명명 — backend 는 progress 표시에만 사용)
- `status`: `start` | `done` | `error`
- `pct`: 0~100 누적 진행률 (backend 가 DB 업데이트에 그대로 사용)
- `elapsed_s` (옵션, done 일 때)
- `error` (옵션, error 일 때)

backend 는 이 줄만 파싱. 그 외 print 는 무시.

### 1-3. 산출물 — `<out-dir>/result.json`

성공 시 정확히 이 경로에 단일 파일. 스키마는 1-4.

> 그 외 AI 자체 산출물(`01_render/`, `07_final/graph.json` 등) 자유 — backend 는 안 봄.

### 1-4. `result.json` 스키마 (backend ↔ AI 합의)

```json
{
  "schema_version": "1.0",
  "engine": "v3",
  "scene": { "width": 4800, "height": 3300 },
  "nodes": [
    {
      "id": "S_0001",
      "type": "valve",
      "fine_class": "gate_valve",
      "bbox": [x, y, w, h],
      "confidence": 0.93,
      "text": "GV-101"
    }
  ],
  "edges": [
    {
      "id": "E_0001",
      "from": "S_0001",
      "to": "S_0002",
      "polyline": [[x, y], [x, y], ...],
      "label": "100-LP-001"
    }
  ],
  "metadata": {
    "model_versions": { "detect": "v9", "classify": "v3+v5" },
    "weights": { "detect": "...", "classify": "..." },
    "use_vlm": false
  }
}
```

규칙:
- `id`: stage 단독 식별자 (예: `S_xxxx`, `E_xxxx`). 전체 graph 내 unique.
- `type`: backend 의 enum 과 매핑된 string (`valve`/`fitting`/`instrument`/`equipment`/`annotation`/`rotating`). AI 가 자기 fine_class 를 이 6 종으로 매핑해 채움.
- `fine_class`: AI 의 세부 분류 (자유). backend 는 frontend 에 그대로 전달.
- `schema_version`: 1.x — additive 호환. 신규 필드 추가는 1.1, 1.2 …. breaking change 는 2.0.

### 1-5. 환경변수 (backend 가 주입)

```
AI_OUT_DIR          --out-dir 와 동치 (둘 중 하나는 필수)
AI_GPU_DEVICE       "0", "1", "" (cpu)
AI_DETECT_WEIGHTS   detect 가중치 path (옵션 override)
AI_CLS_WEIGHTS      classify 가중치 path (옵션 override)
```

AI 의 `EXEC_V3_*` 같은 자체 env 는 그대로 두되, 위 표준 env 가 있으면 그 값을 우선 사용.

## 2. 작업 항목

### 2-1. (필수) 현재 `AI/pipeline/run.py` 에 표준 wrapper 추가

기존 코드 안 건드림. emit 함수 + result.json 변환만 추가:

```python
import json, sys

def emit(stage, status, pct, **extra):
    print(json.dumps({"stage": stage, "status": status, "pct": pct, **extra}),
          flush=True)

# main() 안 — 각 stage 호출 직전/직후
emit("m01_render", "start", 5)
prev["render"] = m01_render.run(...)
emit("m01_render", "done", 11, elapsed_s=...)
# ...

# 마지막 — result.json 작성
result = _to_backend_schema(prev)  # 신규 함수
(out_dir / "result.json").write_text(json.dumps(result, ensure_ascii=False))
emit("done", "done", 100)
```

`_to_backend_schema(prev)` 가 핵심 — **현재 backend [pid.py 의 _convert_graph](backend/api/ml/engines/pid.py) 를 AI 측으로 이관**. 카테고리 매핑 책임이 AI 로 이동.

### 2-2. (필수) `exec_v3/run.py` 에도 동일 wrapper

같은 emit + result.json 패턴. 단, exec_v3 의 fine_class 가 풍부하니 그것까지 result.json 에 채워서 출력.

### 2-3. (권장) `--device` `--weights` CLI flag 추가

표준 계약 1-1 만족. 내부적으로 env 로 변환해도 OK.

### 2-4. (권장) `CONTRACT.md` 문서화

`AI/CONTRACT.md` 신규 — 1 절 내용 그대로. backend 측 PR 에서 참조하므로 위치 고정.

### 2-5. (옵션) `run_meta.json` 유지 (디버깅용)

기존 stage 별 timing/path 가 들어가는 `run_meta.json` 은 그대로 둠. backend 가 안 보지만 디버깅 시 유용.

## 3. 단계별 진행 순서

| 단계 | 작업 | 산출 |
|---|---|---|
| S1 | `CONTRACT.md` PR | 합의 명세 |
| S2 | `AI/pipeline/run.py` 에 emit + `_to_backend_schema` + `result.json` 추가 | backend 의 [pid.py](backend/api/ml/engines/pid.py) 가 곧 deprecated 가능 |
| S3 | `exec_v3/run.py` 에 같은 wrapper 추가 | backend 가 env 두 줄로 v3 엔진 등록 가능 |
| S4 | backend 측 검증 결과 받고 schema 미세 조정 (필요 시) | 1.0 → 1.1 등 |

S2 와 S3 는 병렬 가능.

## 4. 검증 (각 작업 후 직접 확인)

```bash
# stdout 진행 이벤트 형식
python AI/pipeline/run.py --dxf foo.dxf --out-dir /tmp/test \
  | grep -E '^\{.*"stage"' | jq .

# result.json 존재 + 스키마
test -f /tmp/test/result.json && jq '.schema_version, .nodes | length, .edges | length' /tmp/test/result.json

# exit code
echo "exit=$?"
```

backend 가 받는 입장과 같은 호출 방식이라 통합 전에 단독 검증 가능.

## 5. 트레이드오프 / 결정 사항

| 항목 | 결정 | 사유 |
|---|---|---|
| schema 변환 위치 | **AI 측** | 카테고리 매핑은 도메인 지식 — AI 가 가장 잘 앎. backend 는 모름. |
| 진행 이벤트 채널 | **stdout JSONL** | 별도 파일(progress.jsonl) 보다 buffering / 추적 쉬움. line-buffered 만 보장하면 끝. |
| 산출 파일 위치 | **out-dir/result.json 고정** | discovery 로직 불필요 |
| 가중치 경로 | **env 우선, AI default 차선** | backend 가 모를 때 AI 가 자체 디폴트로 해결 — local dev 편의 |
| run_meta.json | **유지** | breaking change 회피 |

## 6. 의문 / 협의 필요

- [ ] `node.type` 6 enum 으로 충분한가 (exec_v3 의 fine_class 다양성 고려)? — fine_class 보존하면 OK.
- [ ] `edge.label` 의 텍스트 추출 책임? exec_v3 의 D match 결과를 result.json 에 넣을지.
- [ ] error 발생 시 부분 결과 (`partial.json`?) 도 약속할지. — v1 에서는 무시, exit code 만으로 판단 권장.
- [ ] VLM (Qwen) hard-case 결과를 별도 필드 (`vlm_hints`) 로 노출할지.
