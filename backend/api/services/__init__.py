"""Service layer.

NOTE: department_service 를 가장 먼저 import 한다.
auth_service 가 모듈 최상단에서 `from services import department_service`
를 호출하므로, services 패키지가 partial state 일 때 department_service
가 이미 등록되어 있어야 ImportError 가 나지 않는다.

permission_service 와 grant 관련 서비스는 drawing_service 를 의존하므로
drawing_service 보다 뒤에 import.
"""
from services import (
    department_service,  # auth_service 가 의존하므로 반드시 먼저
    admin_service,
    auth_service,
    drawing_service,
    inference_service,
    overlay_service,
    user_service,
    permission_service,
    department_manager_service,
    department_policy_service,
    access_grant_service,
    notification_publisher,
    notification_service,
)

__all__ = [
    "auth_service",
    "user_service",
    "admin_service",
    "department_service",
    "drawing_service",
    "inference_service",
    "overlay_service",
    "permission_service",
    "department_manager_service",
    "department_policy_service",
    "access_grant_service",
    "notification_publisher",
    "notification_service",
]
