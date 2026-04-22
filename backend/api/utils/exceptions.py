"""Domain-specific exceptions. 전역 핸들러에서 표준 에러 포맷으로 변환됨."""
from __future__ import annotations


class APIException(Exception):
    """애플리케이션 공통 예외 기본 클래스.

    전역 예외 핸들러가 {error, message, status_code, details?} 포맷으로 변환한다.
    """

    status_code: int = 500
    error_code: str = "INTERNAL_ERROR"
    default_message: str = "Internal server error"

    def __init__(
        self,
        message: str | None = None,
        *,
        details: list[dict] | None = None,
    ) -> None:
        self.message = message or self.default_message
        self.details = details
        super().__init__(self.message)


# ---------- 401 ----------
class Unauthorized(APIException):
    status_code = 401
    error_code = "UNAUTHORIZED"
    default_message = "X-User-Id header is missing or user not found"


class InvalidCredentials(APIException):
    status_code = 401
    error_code = "INVALID_CREDENTIALS"
    default_message = "login_id or password is incorrect"


# ---------- 403 ----------
class Forbidden(APIException):
    status_code = 403
    error_code = "FORBIDDEN"
    default_message = "Admin role required"


class AccountPending(APIException):
    status_code = 403
    error_code = "ACCOUNT_PENDING"
    default_message = "Your signup is waiting for admin approval"


class AccountRejected(APIException):
    status_code = 403
    error_code = "ACCOUNT_REJECTED"
    default_message = "Your signup request was rejected"


class AccountDeleted(APIException):
    status_code = 403
    error_code = "ACCOUNT_DELETED"
    default_message = "This account has been deleted"


class ResourceForbidden(APIException):
    status_code = 403
    error_code = "FORBIDDEN"
    default_message = "Access denied"


# ---------- 404 ----------
class NotFound(APIException):
    status_code = 404
    error_code = "NOT_FOUND"
    default_message = "Resource not found"


# ---------- 409 ----------
class LoginIdAlreadyExists(APIException):
    status_code = 409
    error_code = "LOGIN_ID_ALREADY_EXISTS"

    def __init__(self, login_id: str) -> None:
        super().__init__(f"login_id '{login_id}' is already registered")


class EmployeeIdAlreadyExists(APIException):
    status_code = 409
    error_code = "EMPLOYEE_ID_ALREADY_EXISTS"

    def __init__(self, employee_id: str) -> None:
        super().__init__(f"employee_id '{employee_id}' is already registered")


class InvalidStatusTransition(APIException):
    status_code = 409
    error_code = "INVALID_STATUS_TRANSITION"

    def __init__(self, message: str) -> None:
        super().__init__(message)


# ---------- 413 / 422 / 503 ----------
class FileTooLarge(APIException):
    status_code = 413
    error_code = "FILE_TOO_LARGE"
    default_message = "Uploaded file is too large"


class InvalidFileType(APIException):
    status_code = 422
    error_code = "INVALID_FILE_TYPE"
    default_message = "Unsupported file type"


class UnsupportedFormat(APIException):
    status_code = 400
    error_code = "UNSUPPORTED_FORMAT"

    def __init__(self, ext: str) -> None:
        super().__init__(f"Unsupported file format: {ext}")


class ModelNotReady(APIException):
    status_code = 503
    error_code = "MODEL_NOT_READY"
    default_message = "ML model is not loaded yet"


# ---------- Drawing 도메인 ----------
class DrawingNoAlreadyExists(APIException):
    status_code = 409
    error_code = "DRAWING_NO_EXISTS"

    def __init__(self, drawing_no: str) -> None:
        super().__init__(f"drawing_no '{drawing_no}' already exists")


class AlreadyProcessing(APIException):
    status_code = 409
    error_code = "ALREADY_PROCESSING"
    default_message = "Analysis is already running for this drawing"


class AnalysisInProgressConflict(APIException):
    """분석 진행 중 삭제 시도 등."""
    status_code = 409
    error_code = "CONFLICT"
    default_message = "Cannot delete drawing while analysis is in progress"


class ResultNotReady(APIException):
    """명세상 HTTP 404로 반환 (error 코드만 RESULT_NOT_READY)."""
    status_code = 404
    error_code = "RESULT_NOT_READY"

    def __init__(self, current_status: str) -> None:
        super().__init__(f"Analysis is not completed yet. Current status: {current_status}")


class ServiceUnavailable(APIException):
    status_code = 503
    error_code = "SERVICE_UNAVAILABLE"
    default_message = "No GPU worker available. Try again later"
