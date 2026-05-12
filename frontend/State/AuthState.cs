using frontend.Core;
using frontend.Models;

namespace frontend.State;

/// <summary>
/// 인증/사용자 도메인 슬라이스.
///
/// 보유 상태
///   • CurrentUserIdentifier / Id / Role / Name — 로그인된 사용자의 식별 정보
///   • Permissions — Role 에서 파생된 capability 매트릭스(역할 변경 시 자동 갱신)
///   • PendingSignUpInfo — 회원가입 직후 완료 화면이 1회 읽는 임시 정보
///   • IsAuthenticated — Identifier 가 비어 있지 않은가의 파생 플래그
///
/// 외부 mutation 은 본 클래스의 action 메서드(SignIn / ApplyRole / SignOut 등) 만을 통해 일어난다.
/// (1단계 호환을 위해 setter 가 public 으로 잠시 노출되어 있으며, 호출처를 모두 action 으로 옮긴 뒤 private 으로 닫는다.)
/// </summary>
public sealed class AuthState : ObservableObject
{
    private string? _currentUserIdentifier;
    private string? _currentUserId;
    private string? _currentUserRole;
    private string? _currentUserName;
    private string? _departmentId;
    private string? _departmentName;
    private UserPermissions _permissions = UserPermissions.None;
    private SignUpCompletionInfo? _pendingSignUpInfo;

    public string? CurrentUserIdentifier
    {
        get => _currentUserIdentifier;
        private set
        {
            if (SetProperty(ref _currentUserIdentifier, value))
            {
                OnPropertyChanged(nameof(IsAuthenticated));
            }
        }
    }

    public string? CurrentUserId
    {
        get => _currentUserId;
        private set => SetProperty(ref _currentUserId, value);
    }

    public string? CurrentUserRole
    {
        get => _currentUserRole;
        private set
        {
            if (SetProperty(ref _currentUserRole, value))
            {
                // role 변경 시 capability 매트릭스(UserPermissions) 가 자동으로 새 인스턴스로 갱신된다.
                Permissions = UserPermissions.FromRole(value);
            }
        }
    }

    public string? CurrentUserName
    {
        get => _currentUserName;
        private set => SetProperty(ref _currentUserName, value);
    }

    public string? DepartmentId
    {
        get => _departmentId;
        private set => SetProperty(ref _departmentId, value);
    }

    public string? DepartmentName
    {
        get => _departmentName;
        private set => SetProperty(ref _departmentName, value);
    }

    /// <summary>현재 사용자의 권한 집합. Role 변경에 따라 자동 갱신된다.</summary>
    public UserPermissions Permissions
    {
        get => _permissions;
        private set => SetProperty(ref _permissions, value);
    }

    /// <summary>회원가입 신청 직후 "계정 생성 신청 완료" 화면이 1회 읽는 임시 정보.</summary>
    public SignUpCompletionInfo? PendingSignUpInfo
    {
        get => _pendingSignUpInfo;
        private set => SetProperty(ref _pendingSignUpInfo, value);
    }

    /// <summary>사용자가 로그인된 상태인지 여부. CurrentUserIdentifier 가 비어 있지 않으면 true.</summary>
    public bool IsAuthenticated => !string.IsNullOrWhiteSpace(_currentUserIdentifier);

    // ============ Actions ============

    /// <summary>로그인 직후 사용자 컨텍스트 일괄 설정. Role 갱신과 함께 Permissions 도 자동으로 동기화된다.</summary>
    public void SignIn(string identifier, string? userId, string? role, string? userName)
    {
        CurrentUserIdentifier = identifier;
        CurrentUserId = userId;
        CurrentUserName = userName;
        ApplyRole(role);
    }

    /// <summary>Role 만 갱신. Permissions 가 자동으로 새로 계산된다.</summary>
    public void ApplyRole(string? role)
    {
        // CurrentUserRole setter 가 Permissions 까지 갱신한다.
        CurrentUserRole = role;
    }

    public void UpdateUserName(string? name) => CurrentUserName = name;
    public void UpdateUserId(string? userId) => CurrentUserId = userId;
    public void UpdateDepartment(string? departmentId, string? departmentName)
    {
        DepartmentId = string.IsNullOrWhiteSpace(departmentId) ? null : departmentId.Trim();
        DepartmentName = string.IsNullOrWhiteSpace(departmentName) ? null : departmentName.Trim();
    }

    /// <summary>로그아웃: 식별/Id/Role/Name/Permissions 를 모두 비운다.</summary>
    public void SignOut()
    {
        CurrentUserIdentifier = null;
        CurrentUserId = null;
        CurrentUserName = null;
        UpdateDepartment(null, null);
        ApplyRole(null);
    }

    public void StashPendingSignUp(SignUpCompletionInfo info) => PendingSignUpInfo = info;

    /// <summary>완료 화면이 진입할 때 1회 읽고 비운다.</summary>
    public SignUpCompletionInfo? ConsumePendingSignUp()
    {
        SignUpCompletionInfo? value = _pendingSignUpInfo;
        PendingSignUpInfo = null;
        return value;
    }
}
