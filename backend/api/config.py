"""Application settings."""
from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # App
    APP_NAME: str = "P&ID Detection API"
    APP_VERSION: str = "1.0.0"
    DEBUG: bool = False

    # Database (PostgreSQL 가정)
    DATABASE_URL: str = "postgresql+psycopg://postgres:postgres@localhost:5432/pid_app"

    # Redis / Session
    REDIS_URL: str = "redis://redis:6379/0"
    REDIS_PASSWORD: str = ""  # utils/security.py가 선택적으로 client kwargs에 주입
    # Idle (sliding) TTL — 마지막 요청 시각에서 다시 카운트되며 활성 사용자는 무한 연장.
    SESSION_TTL_SECONDS: int = 60 * 60 * 24  # 24h
    # Absolute (hard cap) TTL — 최초 로그인 시각으로부터의 절대 만료. sliding 과
    # 무관하게 이 시점이 지나면 세션 폐기. 폐쇄망 사내툴 표준 라인(12h).
    SESSION_ABSOLUTE_TTL_SECONDS: int = 60 * 60 * 12  # 12h

    # Celery / Messaging
    RABBITMQ_URL: str = "amqp://guest:guest@rabbitmq:5672//"

    # CORS
    CORS_ORIGINS: list[str] = ["*"]

    # File uploads
    UPLOAD_DIR: Path = Path("./backups/drawings")
    RESULT_DIR: Path = Path("./backups/results")
    MAX_UPLOAD_SIZE_MB: int = 50
    # DXF/DWG 도 허용. DWG 는 worker 가 LibreDWG 로 DXF 변환 후 처리.
    ALLOWED_DRAWING_EXTS: set[str] = {
        ".pdf", ".png", ".jpg", ".jpeg", ".tif", ".tiff", ".dxf", ".dwg",
    }

    # ML — v21 (pp/pid_extract) 가 사용할 weight. 모든 엔진의 .pt 는 AI/models/ 한 곳에 통합.
    # host: AI/models/v21_best.pt → container: /opt/ai/models/v21_best.pt
    PP_WEIGHTS: Path = Path("/opt/ai/models/v21_best.pt")
    ML_DEVICE: str = "cuda:0"                  # 런타임 자동 검출 PR 에서 override 예정
    ML_CONFIDENCE_THRESHOLD: float = 0.25
    ML_IOU_THRESHOLD: float = 0.45

    # AI pipeline (pid engine) 위치. pid 엔진이 subprocess 로 호출.
    # docker-compose 에서 worker 컨테이너에 mount + env 로 override 가능.
    AI_PIPELINE_DIR: Path = Path("/opt/ai/pipeline")

    # DWG → DXF 변환 (LibreDWG / dwg2dxf)
    # 컨테이너에 `apt install libredwg-tools` 로 설치. 미설치 시 .dwg 업로드는
    # 가능하지만 분석 시 503 (DwgConverterUnavailable) 으로 실패.
    # ODA 대비 변환 결과 동등함을 SSAFY P&ID 4 도면 비교로 확인 (entity loss 0%).
    LIBREDWG_BIN: str = "dwg2dxf"
    LIBREDWG_TIMEOUT_SECONDS: int = 60
    LIBREDWG_OVERWRITE: bool = True
    # 출력 DXF 버전. None 이면 input 버전 그대로 (가장 안전).
    # 명시 시 "r12/r14/r2000/r2004/r2007/r2010/r2013" 중 하나. r2018 미지원.
    LIBREDWG_OUTPUT_VERSION: str | None = None

    # Dummy inference (진행률 시뮬레이션 — 진짜 ML 붙으면 False)
    USE_DUMMY_INFERENCE: bool = True
    DUMMY_INFERENCE_SLEEP: float = 0.2  # step 당 sleep, 70 step → 약 14s

    # Debug replay — USE_DUMMY_INFERENCE=true 일 때만 동작.
    # 결과 결정 우선순위:
    #   1) DEBUG_INFERENCE_JSON_PATH 의 JSON 파일이 있으면 그 내용
    #      (top-level "result" 키가 있으면 그 값, 없으면 파일 통째로)
    #   2) 같은 drawing 의 기존 drawing.result (재분석 케이스)
    #   3) 가장 최근 COMPLETED drawing 의 result
    #   4) 위 모두 없으면 stub 1-node 결과
    # 시뮬 시간은 DEBUG_INFERENCE_DURATION_SECONDS 동안 균등 분배.
    # DUMMY_INFERENCE_SLEEP 가 양수면 그 값을 step sleep 으로 우선 적용 (이전 호환).
    DEBUG_INFERENCE_JSON_PATH: Path | None = None
    DEBUG_INFERENCE_DURATION_SECONDS: int = 60
    # sha256(원본 파일) → 결과 JSON 매핑 파일. 형식 (둘 다 허용):
    #   { "<sha256>": "/abs/path/to/result.json",
    #     "<sha256>": { "result_json": "/abs/path/to/result.json",
    #                    "source_path": "/uploads/B.dxf", "note": "..." } }
    # 매핑 우선순위는 DEBUG_INFERENCE_JSON_PATH 보다 위 (파일별 분기 가능).
    # 워커는 첫 호출 시 source 파일의 sha256 을 INFO 로그에 찍어주므로
    # 그 값을 보고 매핑에 추가하면 된다.
    DEBUG_INFERENCE_MAP_PATH: Path | None = None

    # Demo sha256 lookup — 시연용 도면을 sha256 매핑으로 즉시 결과 적용.
    # USE_DUMMY_INFERENCE 와 독립. hit 이면 DEMO_INFERENCE_DURATION_SECONDS 동안
    # 진행률 시뮬 후 매핑된 JSON 을 결과로 commit. miss 이면 일반 ML 분기로 폴백.
    # 매핑 테이블은 tasks/inference.py 의 DEMO_SHA256_MAP (코드 내장) 사용.
    DEMO_SHA256_LOOKUP: bool = False
    DEMO_RESULT_DIR: Path = Path("/app/data/demo")
    DEMO_INFERENCE_DURATION_SECONDS: int = 15

    # admin 발급 임시 비밀번호 유효 시간 (초). 기본 24시간.
    # 발급 후 이 시간 안에 로그인 + 본인 비번 변경을 마쳐야 한다.
    TEMP_PASSWORD_TTL_SECONDS: int = 60 * 60 * 24

    # Seed admin (최초 admin 계정 - DB 비어있으면 부팅 시 생성)
    SEED_ADMIN_LOGIN_ID: str = "admin@ssafy.com"
    SEED_ADMIN_PASSWORD: str = "admin"
    SEED_ADMIN_NAME: str = "관리자"
    SEED_ADMIN_DEPARTMENT_NAME: str = "관리부"
    SEED_ADMIN_DEPARTMENT_CODE: str = "ADMIN"

    # Seed engineer (DB 비어있으면 부팅 시 생성, 데모/QA 용)
    SEED_USER_LOGIN_ID: str = "ssafy@ssafy.com"
    SEED_USER_PASSWORD: str = "!ssafy123"
    SEED_USER_NAME: str = "싸피"
    SEED_USER_DEPARTMENT_NAME: str = "공정기술팀"
    SEED_USER_DEPARTMENT_CODE: str = "ENG"

    # Seed managers (팀장). 도면 공유 승인(grant) 플로우 데모용.
    # 각 사용자는 role=MANAGER + 해당 부서의 DepartmentManager 행이 함께 생성된다.
    SEED_MANAGER_PROC_LOGIN_ID: str = "manager-proc@ssafy.com"
    SEED_MANAGER_PROC_PASSWORD: str = "!manager123"
    SEED_MANAGER_PROC_NAME: str = "공정설계팀장"
    SEED_MANAGER_PROC_DEPARTMENT_NAME: str = "공정설계팀"

    SEED_MANAGER_ENG_LOGIN_ID: str = "manager-eng@ssafy.com"
    SEED_MANAGER_ENG_PASSWORD: str = "!manager123"
    SEED_MANAGER_ENG_NAME: str = "공정기술팀장"
    SEED_MANAGER_ENG_DEPARTMENT_NAME: str = "공정기술팀"


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
