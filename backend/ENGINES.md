# 엔진별 worker container 운영 가이드

## 📐 전체 구조

```
                       ┌──── RabbitMQ ────┐
                       │  engine_precision│ ←───── worker-gpu-precision (pid)
   API → inference     │  engine_baseline │ ←───── worker-gpu-baseline  (v22)
        _service       │  engine_strict   │ ←───── worker-gpu-strict    (yh)
                       │  celery (default)│ ←───── (health/example/overlay)
                       └──────────────────┘

Docker layer 구조:
   worker-gpu-base  (10 GB) ── 공통: torch + ultralytics + opencv + ezdxf + libredwg
        │
        ├── worker-gpu-precision   (+ transformers, weights mount)
        ├── worker-gpu-baseline    (+ sahi, shapely, networkx, scikit-image)
        └── worker-gpu-strict      (+ paddleocr, easyocr, paddlepaddle-gpu)
```

> robust(v23)/omni 엔진은 이전 번들에 포함돼 있었으나 worker-gpu-all 번들에서 제외됨.
> 코드(`ml/engines/omni.py`, `v23_ood.py`)와 Dockerfile은 보존되어 있으니 부활 시
> `REGISTRY` 등록 + compose 서비스 추가 + 이미지 재빌드만 하면 됨.

## 🛠️ 빌드 (순서 중요 — base 먼저)

```bash
cd backend

# 1) base 이미지 (모든 엔진의 부모)
docker compose -f docker-compose.yml \
               -f docker-compose.gpu.yml \
               -f docker-compose.engines.yml \
               --profile build-only \
               build worker-base

# 2) 엔진별 이미지 (병렬 빌드 가능)
docker compose -f docker-compose.yml \
               -f docker-compose.gpu.yml \
               -f docker-compose.engines.yml \
               build worker-precision worker-baseline worker-strict
```

## 🚀 실행

```bash
# 옛 단일 worker 끄기 (있으면)
docker compose stop worker || true

# 3 worker + API + DB + redis + rabbitmq 한 번에 up
docker compose -f docker-compose.yml \
               -f docker-compose.gpu.yml \
               -f docker-compose.engines.yml \
               up -d

# 상태 확인
docker compose ps
docker compose logs -f worker-precision worker-baseline worker-strict
```

## 🔑 weight 배치 (한 번)

```bash
# 호스트의 ../AI/models/ 에 9~11개 .pt 배치 (mount 됨)
tar -xzf /mnt/c/Users/SSAFY/Downloads/ai-models-v2.tar.gz \
        -C /home/ssafy/    # ← AI/ 의 부모 위치
ls ~/AI/models/
```

| 필요 weight | 어떤 엔진? |
|---|---|
| symbol_detect_v9.pt + essential_v2 + valve_binary + fine_cls | precision |
| v22_overfit_v2.pt | baseline |
| v2_best.pt | strict (옵션 — 없어도 deterministic 동작) |

## 🧪 검증

```bash
# 각 worker 가 자기 큐 listen 하는지
docker compose exec rabbitmq rabbitmqctl list_queues name messages consumers

# 출력 예:
#   engine_precision   0   1
#   engine_baseline    0   1
#   engine_strict      0   1
```

## 🎯 분석 dispatch (변경 없음)

API 호출은 동일:
```bash
curl -F "file=@drawing.dxf" -F "engine=precision" \
     http://localhost:18000/api/drawings/upload
curl -X POST http://localhost:18000/api/drawings/{id}/run
```

`inference_service` 가 `engine` 값을 보고 자동으로 `engine_<name>` 큐로 dispatch.
해당 worker container 가 task 를 받아 처리.

## ⚙️ 큐 / worker 매핑 (코드 위치)

- `backend/api/celery_app.py` — `ENGINE_QUEUES` dict, `queue_for_engine()`
- `backend/api/services/inference_service.py` — `apply_async(queue=target_queue)`
- 큐 이름: `engine_precision / engine_baseline / engine_strict`

## 🔄 옛 단일 worker 와의 호환

이 구조는 **기존 단일 worker 와 공존 가능**:
- 옛 `worker` service 도 동시에 띄우려면 모든 engine 큐를 listen 하게 변경:
  ```yaml
  worker:
    command: ["celery", "-A", "celery_app", "worker",
              "-Q", "engine_precision,engine_baseline,engine_strict,celery",
              "--loglevel=info"]
  ```
- 또는 옛 `worker` 끄고 3 worker 로 완전 이동 (권장).

## 📊 자원 사용 가이드

| Worker | concurrency | GPU 메모리 (예상) | RAM (예상) |
|---|:---:|:---:|:---:|
| precision | 2 | 4~6 GB | 4 GB |
| baseline  | 2 | 2~3 GB | 3 GB |
| strict    | 2 | 2~4 GB | 4 GB (paddleocr) |
| **합계 (peak)** | — | ~13 GB | ~11 GB |

→ RTX 4090 24GB 도 여유 있음.

## 🛡️ 격리의 효과

| 시나리오 | 영향 |
|---|---|
| baseline 의 ultralytics 업그레이드 | 다른 2 엔진 영향 0 |
| strict 의 paddleocr OOM | strict 만 영향, 다른 엔진 정상 |
| precision 학습 환경 numpy 2.4 vs base 2.x | 동일 base 사용으로 ±0% drift |
| 새 엔진 v26 추가 | Dockerfile.worker.v26 만 추가, 기존 무영향 |

## 🐛 트러블슈팅

| 증상 | 원인 | 해결 |
|---|---|---|
| `unknown engine: 'precision'` | 옛 backend 코드 (engine name 미등록) | `engines/__init__.py` 의 REGISTRY 에 alias 등록 |
| 한 worker 가 task 받지 않음 | 큐 이름 불일치 | `rabbitmqctl list_queues` 로 큐명 확인 |
| `ImportError: easyocr` (strict) | base 이미지로 빌드됨 | `docker compose build worker-strict` 재빌드 |
| paddlepaddle 설치 실패 (build) | baidu mirror 차단 | `--no-cache --build-arg PIP_PADDLE_INDEX=https://pypi.org/simple` |
| weight not found | mount 누락 | `docker compose exec worker-precision ls /opt/ai/models/` 로 확인 |

## 📝 단일 worker 로 fallback (CI / dev 빠른 검증)

```yaml
# docker-compose.yml (옛 단일 worker)
worker:
  command: ["celery", "-A", "celery_app", "worker",
            "-Q", "engine_precision,engine_baseline,engine_strict,celery",
            "--loglevel=info"]
```

이러면 모든 engine 큐를 한 worker 가 받음 → 옛 동작 그대로.
