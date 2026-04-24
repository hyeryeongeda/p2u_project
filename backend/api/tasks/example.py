"""Simple example task for Celery roundtrip verification."""
from celery_app import celery_app


@celery_app.task(name="tasks.example.add")
def add(a: int, b: int) -> int:
    """두 숫자를 더해서 반환. 왕복 검증용."""
    return a + b
