using System;
using System.ComponentModel;
using System.Windows.Input;
using frontend.Core;
using frontend.Services.Api;
using frontend.Services.Navigation;
using frontend.State;
using frontend.ViewModels.Auth;
using frontend.ViewModels.Workflow;

namespace frontend.ViewModels.Shell;

/// <summary>
/// 상단 헤더에 노출되는 사용자 메뉴(아바타 + 이름 + 드롭다운) 의 공유 로직.
/// 페이지 ViewModel(Home, Upload, ...) 가 각자 인스턴스를 보유하고 헤더 UserControl 의 DataContext 로 전달한다.
///
/// 권한 분기는 role 문자열이 아니라 <see cref="AuthState.Permissions"/> 의 capability 플래그를 본다.
/// UI 정책(예: "관리자에게는 마이페이지를 숨긴다") 은 본 클래스의 ShowXxx helper 가 capability 위에서 합성한다.
/// </summary>
public class UserMenuContext : ObservableObject, IDisposable
{
    private readonly AppSession _session;
    private readonly INavigationService _navigationService;
    private readonly IAuthTokenProvider _authTokenProvider;

    private bool _isOpen;
    private bool _disposed;

    public UserMenuContext(
        AppSession session,
        INavigationService navigationService,
        IAuthTokenProvider authTokenProvider)
    {
        _session = session ?? throw new ArgumentNullException(nameof(session));
        _navigationService = navigationService ?? throw new ArgumentNullException(nameof(navigationService));
        _authTokenProvider = authTokenProvider ?? throw new ArgumentNullException(nameof(authTokenProvider));

        _session.PropertyChanged += OnSessionPropertyChanged;

        ToggleCommand = new RelayCommand(() => IsOpen = !IsOpen);
        EditProfileCommand = new RelayCommand(EditProfile);
        LogoutCommand = new RelayCommand(Logout);
        GoHomeCommand = new RelayCommand(GoHome);

        // 도면 권한 섹션은 매니저/엔지니어용 진입 경로. 관리자는 드롭다운에서 노출하지 않는다(대시보드 사용).
        GoToDepartmentDrawingsCommand = new RelayCommand(
            GoToDepartmentDrawings,
            () => Permissions.CanViewAccessibleDrawings);
        GoToShareManagementCommand = new RelayCommand(
            GoToShareManagement,
            () => Permissions.CanReviewDrawingShareRequests);
    }

    /// <summary>
    /// 현재 사용자의 권한 매트릭스. XAML 은 <c>Permissions.CanXxx</c> 에 직접 바인딩한다.
    /// AuthState.CurrentUserRole 이 바뀌면 새 인스턴스로 갱신되며, 본 프록시도 알림된다.
    /// </summary>
    public UserPermissions Permissions => _session.Auth.Permissions;

    /// <summary>
    /// 상단 우측 표시용 사용자명. 회원가입 시 저장된 이름이 우선, 없으면 이메일 로컬파트.
    /// 끝에 항상 "님" 을 붙인다.
    /// </summary>
    public string UserDisplayName
    {
        get
        {
            string? name = _session.Auth.CurrentUserName;
            if (!string.IsNullOrWhiteSpace(name))
            {
                return $"{name.Trim()}님";
            }

            string? identifier = _session.Auth.CurrentUserIdentifier;
            if (string.IsNullOrWhiteSpace(identifier))
            {
                return "사용자";
            }

            int at = identifier.IndexOf('@');
            string local = at > 0 ? identifier[..at] : identifier;
            return $"{local}님";
        }
    }

    /// <summary>드롭다운 헤더에 표시할 사용자명(존칭/접미사 없이 원본).</summary>
    public string UserName
    {
        get
        {
            string? name = _session.Auth.CurrentUserName;
            if (!string.IsNullOrWhiteSpace(name))
            {
                return name.Trim();
            }

            string? identifier = _session.Auth.CurrentUserIdentifier;
            if (string.IsNullOrWhiteSpace(identifier))
            {
                return "사용자";
            }

            int at = identifier.IndexOf('@');
            return at > 0 ? identifier[..at] : identifier;
        }
    }

    /// <summary>드롭다운 헤더에 표시할 이메일(login_id).</summary>
    public string UserEmail
    {
        get
        {
            string? identifier = _session.Auth.CurrentUserIdentifier;
            return string.IsNullOrWhiteSpace(identifier) ? string.Empty : identifier;
        }
    }

    // ===== UI 정책 helper =====
    //   capability(Permissions.*) 만으로는 표현하기 어려운 "메뉴 노출 정책" 을 합성한다.
    //   "관리자는 별도 관리자 대시보드를 사용하므로 드롭다운은 관리자 정보 + 로그아웃만 노출" 이라는 정책을
    //   capability 가 아니라 본 helper 들에 묶어 둔다(권한 자체가 아니라 UI 표현 규칙).

    /// <summary>드롭다운에서 "마이페이지" 항목을 노출할지 여부.</summary>
    public bool ShowMyPageMenuItem => !Permissions.CanAccessAdminDashboard;

    /// <summary>드롭다운에서 "도면 권한" 섹션(접근 가능한 도면 / 공유 관리) 을 노출할지 여부.</summary>
    public bool ShowDrawingAccessSection =>
        (Permissions.CanViewAccessibleDrawings || Permissions.CanReviewDrawingShareRequests)
        && !Permissions.CanAccessAdminDashboard;

    /// <summary>
    /// 로그아웃 버튼 바로 앞 구분선의 노출 여부.
    /// 헤더 뒤 구분선과 로그아웃 앞 구분선 사이에 표시될 메뉴 항목이 하나라도 있을 때만 보여 두 줄이 겹쳐 보이지 않게 한다.
    /// </summary>
    public bool ShowLogoutSeparator => ShowMyPageMenuItem || ShowDrawingAccessSection;

    // ===== 역할(role) 배지 표시용 =====
    //   "어떤 role 라벨을 보여줄지" 는 권한이 아니라 표시 정책이라 role 문자열을 직접 본다.

    /// <summary>헤더/드롭다운에 role 배지를 보여줄지 여부(현재는 ADMIN/MANAGER 만 배지를 가진다).</summary>
    public bool HasRoleBadge =>
        UserRolePolicy.IsAdmin(_session.Auth.CurrentUserRole)
        || UserRolePolicy.IsManager(_session.Auth.CurrentUserRole);

    /// <summary>role 배지에 노출되는 라벨 텍스트.</summary>
    public string RoleBadgeText => UserRolePolicy.IsAdmin(_session.Auth.CurrentUserRole)
        ? UserRolePolicy.Admin
        : UserRolePolicy.IsManager(_session.Auth.CurrentUserRole)
            ? UserRolePolicy.Manager
            : string.Empty;

    /// <summary>아바타 원에 표시할 한 글자.</summary>
    public string UserAvatarInitial
    {
        get
        {
            string? name = _session.Auth.CurrentUserName;
            if (!string.IsNullOrWhiteSpace(name))
            {
                return name.Trim()[..1];
            }

            string? identifier = _session.Auth.CurrentUserIdentifier;
            if (string.IsNullOrWhiteSpace(identifier))
            {
                return "?";
            }

            int at = identifier.IndexOf('@');
            string local = at > 0 ? identifier[..at] : identifier;
            return local.Length > 0 ? local[..1].ToUpperInvariant() : "?";
        }
    }

    /// <summary>드롭다운 펼침 상태.</summary>
    public bool IsOpen
    {
        get => _isOpen;
        set => SetProperty(ref _isOpen, value);
    }

    public ICommand ToggleCommand { get; }
    public ICommand EditProfileCommand { get; }
    public ICommand LogoutCommand { get; }

    /// <summary>상단 로고 클릭 시 대시보드로 이동.</summary>
    public ICommand GoHomeCommand { get; }

    public ICommand GoToDepartmentDrawingsCommand { get; }

    public ICommand GoToShareManagementCommand { get; }

    /// <summary>
    /// 페이지 ViewModel 가 화면 진입 시 호출하면 이름/이니셜 표시가 갱신된다(로그인 직후 비동기 채움 등에 대비).
    /// </summary>
    public void Refresh()
    {
        OnPropertyChanged(nameof(UserDisplayName));
        OnPropertyChanged(nameof(UserAvatarInitial));
        OnPropertyChanged(nameof(UserName));
        OnPropertyChanged(nameof(UserEmail));
        OnPropertyChanged(nameof(Permissions));
        OnPropertyChanged(nameof(ShowMyPageMenuItem));
        OnPropertyChanged(nameof(ShowDrawingAccessSection));
        OnPropertyChanged(nameof(ShowLogoutSeparator));
        OnPropertyChanged(nameof(HasRoleBadge));
        OnPropertyChanged(nameof(RoleBadgeText));
        (GoToDepartmentDrawingsCommand as RelayCommand)?.RaiseCanExecuteChanged();
        (GoToShareManagementCommand as RelayCommand)?.RaiseCanExecuteChanged();
    }

    public void Dispose()
    {
        if (_disposed) { return; }
        _session.PropertyChanged -= OnSessionPropertyChanged;
        _disposed = true;
    }

    private void OnSessionPropertyChanged(object? sender, PropertyChangedEventArgs e)
    {
        if (e.PropertyName is nameof(AuthState.CurrentUserIdentifier)
            or nameof(AuthState.CurrentUserName)
            or nameof(AuthState.CurrentUserRole)
            or nameof(AuthState.Permissions))
        {
            Refresh();
        }
    }

    private void EditProfile()
    {
        // 마이페이지 화면 진입. 헤더의 사용자 메뉴는 닫는다.
        IsOpen = false;
        _navigationService.NavigateTo<frontend.ViewModels.Profile.MyPageViewModel>();
    }

    private void GoToDepartmentDrawings()
    {
        IsOpen = false;
        if (!Permissions.CanViewAccessibleDrawings)
        {
            return;
        }

        _session.Notifications.SetStatus("접근 가능한 도면 목록은 대시보드의 접근 가능한 도면 탭에서 확인해 주세요.");
        _navigationService.NavigateTo<HomeViewModel>(clearHistory: true);
    }

    private void GoToShareManagement()
    {
        IsOpen = false;
        if (!Permissions.CanReviewDrawingShareRequests)
        {
            return;
        }

        _navigationService.NavigateTo<frontend.ViewModels.Admin.DrawingShareApprovalViewModel>();
    }

    private void GoHome()
    {
        // 로고 클릭 시 진입 화면을 NavigationService 의 PostLoginRouter 가 결정한다.
        // 로그인 직후/앱 부팅/로고 클릭 세 경로가 동일한 정책을 사용하므로, 새 role/진입 화면이 추가되어도 본 메서드는 변경하지 않아도 된다.
        _navigationService.NavigateToPostLoginEntry(_session.Auth.Permissions);
    }

    private void Logout()
    {
        IsOpen = false;

        // 토큰/세션 컨텍스트 정리 후 로그인 화면으로.
        // SignOut() 이 식별자/Id/Role/Name + Permissions 까지 일관되게 비운다.
        _authTokenProvider.Clear();
        _session.Auth.SignOut();
        _session.ResetResults();
        _session.SelectedDrawingFile = null;

        _navigationService.NavigateTo<LoginViewModel>(clearHistory: true);
    }
}
