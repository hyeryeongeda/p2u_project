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
class InvalidCredentials(APIException):
    status_code = 401
    error_code = "INVALID_CREDENTIALS"
    default_message = "login_id or password is incorrect"


class InvalidCurrentPassword(APIException):
    """본인 비밀번호 변경 시 current_password 가 현재 비밀번호와 불일치."""
    status_code = 401
    error_code = "INVALID_CURRENT_PASSWORD"
    default_message = "current_password does not match"


class TempPasswordExpired(APIException):
    """admin 이 발급한 임시 비밀번호가 만료된 상태에서 로그인 시도."""
    status_code = 401
    error_code = "TEMP_PASSWORD_EXPIRED"
    default_message = (
        "Temporary password has expired. Ask an admin to issue a new one."
    )


# ---------- 403 ----------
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


class InvalidStatusTransition(APIException):
    status_code = 409
    error_code = "INVALID_STATUS_TRANSITION"

    def __init__(self, message: str) -> None:
        super().__init__(message)


# ---------- Department 도메인 ----------
class DepartmentNameAlreadyExists(APIException):
    status_code = 409
    error_code = "DEPARTMENT_NAME_EXISTS"

    def __init__(self, name: str) -> None:
        super().__init__(f"department name '{name}' already exists")


class DepartmentHasUsers(APIException):
    """부서를 참조하는 활성 사용자가 남아 있어 삭제 불가."""
    status_code = 409
    error_code = "DEPARTMENT_HAS_USERS"

    def __init__(self, count: int) -> None:
        super().__init__(
            f"Department has {count} active user(s). "
            "Reassign them before deleting."
        )


# ---------- Admin 도메인 ----------
class AdminSelfActionForbidden(APIException):
    """admin이 자기 자신에게 승인/거절/수정/삭제 등 권한 작업을 시도."""
    status_code = 409
    error_code = "ADMIN_SELF_ACTION_FORBIDDEN"
    default_message = "Admin cannot perform this action on themselves"


class AdminTargetProtected(APIException):
    """admin 사용자는 다른 admin이 삭제/강등할 수 없음."""
    status_code = 403
    error_code = "ADMIN_TARGET_PROTECTED"
    default_message = "Admin users cannot be deleted"


class AdminSelfDeleteForbidden(APIException):
    """admin 사용자는 본인 탈퇴(/users/me DELETE) 불가.

    admin 계정이 사라지면 시스템 운영이 끊기므로, 탈퇴를 원할 경우
    먼저 다른 admin 이 role 을 강등하거나 새 admin 을 추가한 뒤 진행.
    """
    status_code = 403
    error_code = "ADMIN_SELF_DELETE_FORBIDDEN"
    default_message = "Admin users cannot delete themselves"


# ---------- 413 / 422 / 503 ----------
class FileTooLarge(APIException):
    status_code = 413
    error_code = "FILE_TOO_LARGE"
    default_message = "Uploaded file is too large"


class UnsupportedFormat(APIException):
    status_code = 400
    error_code = "UNSUPPORTED_FORMAT"

    def __init__(self, ext: str) -> None:
        super().__init__(f"Unsupported file format: {ext}")


class CorruptUpload(APIException):
    """업로드된 파일이 손상됐거나 잘린 경우 (422)."""
    status_code = 422
    error_code = "CORRUPT_UPLOAD"
    default_message = "Uploaded file is corrupt or truncated"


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


class NotCancellable(APIException):
    """현재 status 가 cancel 가능 상태(UPLOADED/PROCESSING) 가 아님."""
    status_code = 409
    error_code = "NOT_CANCELLABLE"

    def __init__(self, current_status: str) -> None:
        super().__init__(
            f"Drawing cannot be canceled in current status: {current_status}"
        )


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


# ---------- DWG/DXF 변환 도메인 ----------
class DwgConverterUnavailable(APIException):
    """DWG → DXF 변환 바이너리(LibreDWG `dwg2dxf`)가 없거나 실행 불가."""
    status_code = 503
    error_code = "DWG_CONVERTER_UNAVAILABLE"
    default_message = "DWG converter is not available on this worker"


class DwgConversionFailed(APIException):
    """변환을 시도했으나 실패 (손상 파일, unsupported 버전 등)."""
    status_code = 422
    error_code = "DWG_CONVERSION_FAILED"

    def __init__(self, reason: str) -> None:
        super().__init__(f"DWG to DXF conversion failed: {reason}")


# ---------- Department 계층/매니저 도메인 ----------
class DepartmentCycleDetected(APIException):
    status_code = 409
    error_code = "DEPARTMENT_CYCLE"
    default_message = "Setting this parent would create a cycle in the department tree"


class DepartmentParentSameAsSelf(APIException):
    status_code = 400
    error_code = "DEPARTMENT_PARENT_SELF"
    default_message = "Department cannot be its own parent"


class ManagerAlreadyAssigned(APIException):
    status_code = 409
    error_code = "MANAGER_ALREADY_ASSIGNED"
    default_message = "User is already a manager of this department"


class ManagerNotAssigned(APIException):
    status_code = 404
    error_code = "MANAGER_NOT_ASSIGNED"
    default_message = "User is not a manager of this department"


class ManagerTargetInactive(APIException):
    status_code = 409
    error_code = "MANAGER_TARGET_INACTIVE"
    default_message = "Cannot assign manager: target user is not ACTIVE"


# ---------- Drawing access grant 도메인 ----------
class ActiveGrantExists(APIException):
    """이미 활성 상태(PENDING/APPROVED) grant 가 존재."""
    status_code = 409
    error_code = "ACTIVE_GRANT_EXISTS"
    default_message = "An active grant already exists for this drawing and grantee"


class SelfGrantForbidden(APIException):
    status_code = 400
    error_code = "SELF_GRANT_FORBIDDEN"
    default_message = "Cannot grant access to drawing's owner"


class GrantNotPending(APIException):
    """approve/reject 시 PENDING 이 아닌 상태."""
    status_code = 409
    error_code = "GRANT_NOT_PENDING"
    default_message = "Grant is not in a pending state"


class GrantNotApproved(APIException):
    """revoke 시 APPROVED 가 아닌 상태."""
    status_code = 409
    error_code = "GRANT_NOT_APPROVED"
    default_message = "Grant is not in approved state"


class ApproverNotEligible(APIException):
    """현재 사용자가 해당 grant 의 승인 권한이 없음."""
    status_code = 403
    error_code = "APPROVER_NOT_ELIGIBLE"
    default_message = "You are not eligible to approve this grant"


class ReRequestDisabled(APIException):
    status_code = 403
    error_code = "RE_REQUEST_DISABLED"
    default_message = "Re-requesting after rejection is disabled by department policy"


class ReRequestCooldown(APIException):
    status_code = 409
    error_code = "RE_REQUEST_COOLDOWN"

    def __init__(self, hours_remaining: float) -> None:
        super().__init__(
            f"Re-request not allowed yet. Try again in {hours_remaining:.1f}h."
        )


class GrantDurationExceeded(APIException):
    status_code = 422
    error_code = "GRANT_DURATION_EXCEEDED"

    def __init__(self, max_days: int) -> None:
        super().__init__(
            f"Grant duration exceeds department policy maximum of {max_days} days"
        )


class GrantExpiresTooSoon(APIException):
    """expires_at 이 과거이거나 너무 임박해서 의미 없는 grant.

    cutoff 는 _resolve_expires_at 의 `now + 5분`. 메시지에 동일 값 노출.
    """
    status_code = 422
    error_code = "GRANT_EXPIRES_TOO_SOON"
    default_message = (
        "expires_at must be at least 5 minutes in the future"
    )


class GrantPermanentDisallowed(APIException):
    """부서 정책이 영구 grant 를 비허용 (max 설정 + default 없음).

    풀려면: 클라이언트가 expires_at 또는 duration_days 를 명시하거나,
    부서 매니저가 default_grant_duration_days 정책을 설정.
    """
    status_code = 422
    error_code = "GRANT_PERMANENT_DISALLOWED"
    default_message = (
        "Permanent grants are disallowed by department policy. "
        "Specify expires_at or duration_days, or ask a manager to set "
        "default_grant_duration_days on the department policy."
    )
