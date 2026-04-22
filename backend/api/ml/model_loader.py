# ml/model_loader.py
"""ML 모델 로더 (더미 구현)."""
import logging

logger = logging.getLogger(__name__)


class DummyModelLoader:
    """실제 모델 없이 기동만 되도록 하는 더미."""

    def __init__(self) -> None:
        self._loaded = False
        logger.info("DummyModelLoader initialized (no real model loaded)")

    def load(self) -> None:
        self._loaded = True
        logger.info("Dummy model 'loaded'")

    def is_ready(self) -> bool:
        return self._loaded

    def predict(self, *args, **kwargs):
        """호출되면 더미 결과 반환."""
        logger.warning("predict() called on DummyModelLoader — returning stub")
        return {
            "status": "dummy",
            "result": None,
            "message": "Model loader is a stub; no inference performed.",
        }


# main.py 가 `from ml.model_loader import model_loader` 로 가져가므로
# 모듈 레벨에 인스턴스를 만들어 둠
model_loader = DummyModelLoader()
model_loader.load()