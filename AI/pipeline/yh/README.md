# yh pipeline

YH-Ai DXF deterministic structure extractor + (옵션) AI fallback.

## 입력 / 출력
- 입력: `.dxf` 만 (DWG 는 backend 가 변환 후)
- 출력: `{out-root}/{name}/graph.json` (YH 스키마: objects/connections/counts/validation)

## 사용 weight
- (기본) **가중치 없음** — deterministic 만으로 P/R/F1 = 1.0/1.0/1.0 (검증된 회귀선)
- (옵션) `AI/models/v2_best.pt` (84MB) — `--enable-ai-fallback` 켤 때만

## 의존 (Step 2/D 이식 시)
- 서버 `~/YH-Ai/pid-pipeline/pid_pipeline/` 패키지 통째 (m1~m11 + core)
- 서버 `~/YH-Ai/pid-pipeline/web/services/hybrid_extract.py` 가 핵심 entry function

## CLI
```bash
# deterministic 모드 (디폴트, AI off)
python run.py --dxf input.dxf --name run01 --out-root ./out

# AI fallback 활성
python run.py --dxf input.dxf --name run01 --out-root ./out --enable-ai-fallback
```

## 현재 상태
**SKELETON** — 패키지 통합 미완료.

## Step 2/D 이식 작업
1. 서버 `~/YH-Ai/pid-pipeline/pid_pipeline/` 디렉토리 통째 본 디렉토리로 복사 (m1~m11 + core)
2. 서버 `~/YH-Ai/pid-pipeline/web/services/` 의 `hybrid_extract.py` 도 가져옴 (web 의 나머지 frontend/api 는 제외 — backend FastAPI 와 충돌 회피)
3. `~/YH-Ai/pid-pipeline/INTEGRATION.md` 가이드 따라 호출 시그니처 정리
4. `~/YH-Ai/pid-pipeline/pyproject.toml` 의 의존성을 AI/requirements.txt 와 merge (대부분 동일, 추가 deps 확인 필요)
5. `run.py` 의 `NotImplementedError` 를 `from web.services.hybrid_extract import build_hybrid_structure_from_dxf` 호출로 교체
6. 출력 스키마를 graph.json 으로 통일 (또는 YH 원본 schema 보존 결정)
7. 동작 검증
