namespace frontend.State;

/// <summary>
/// 현재 사용자(role) 에서 파생되는 capability 모음. UI 와 라우팅은 role 문자열이 아닌 본 객체의 플래그를 본다.
/// 새로운 role 이 추가되면 <see cref="FromRole"/> 의 매핑만 수정하고, 새로운 권한이 추가되면 본 클래스에 플래그를 추가한다.
/// 불변(immutable) 객체이며, AuthState.CurrentUserRole 가 바뀔 때마다 새 인스턴스가 만들어진다.
/// </summary>
public sealed class UserPermissions
{
    /// <summary>모든 권한이 false 인 기본 상태(미로그인/미식별 권한).</summary>
    public static UserPermissions None { get; } = new();

    /// <summary>관리자 대시보드(회원가입 승인/구성원 관리 탭) 진입 권한.</summary>
    public bool CanAccessAdminDashboard { get; init; }

    /// <summary>매니저 대시보드(도면 목록/도면권한-공유관리 탭) 진입 권한.</summary>
    public bool CanAccessManagerDashboard { get; init; }

    /// <summary>회원가입 신청 승인/거절 권한.</summary>
    public bool CanReviewSignupApprovals { get; init; }

    /// <summary>구성원/부서 관리 권한.</summary>
    public bool CanManageMembers { get; init; }

    /// <summary>접근 가능한 도면 목록 조회 권한.</summary>
    public bool CanViewAccessibleDrawings { get; init; }

    /// <summary>도면 공유 요청 검토/관리 권한.</summary>
    public bool CanReviewDrawingShareRequests { get; init; }

    /// <summary>도면 접근 권한 부여/회수 등 도면 권한 관리 권한.</summary>
    public bool CanManageDrawingAccess { get; init; }

    /// <summary>
    /// 사용자 role 문자열(예: "ADMIN"/"MANAGER"/"ENGINEER") 을 capability 집합으로 변환한다.
    /// 매핑이 한 곳에 모여 있어 새 role 추가/권한 조정 시 본 메서드만 수정하면 된다.
    /// </summary>
    public static UserPermissions FromRole(string? role)
    {
        bool admin = UserRolePolicy.IsAdmin(role);
        bool manager = UserRolePolicy.IsManager(role);
        bool engineer = UserRolePolicy.IsEngineer(role);

        if (!admin && !manager && !engineer)
        {
            return None;
        }

        return new UserPermissions
        {
            CanAccessAdminDashboard       = admin,
            CanAccessManagerDashboard     = manager,
            CanReviewSignupApprovals      = admin,
            CanManageMembers              = admin,
            CanViewAccessibleDrawings     = admin || manager || engineer,
            CanReviewDrawingShareRequests = admin || manager,
            CanManageDrawingAccess        = admin || manager,
        };
    }
}
