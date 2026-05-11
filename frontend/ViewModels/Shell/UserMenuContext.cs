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

        // 관리자 전용 화면(회원가입 승인/구성원 관리) 은 AdminDashboardView 의 탭으로 이동했으며
        // 드롭다운에서 직접 진입하는 메뉴는 제거했다. 도면 권한 섹션은 엔지니어/매니저용 진입 경로로 유지.
        GoToDepartmentDrawingsCommand = new RelayCommand(GoToDepartmentDrawings, () => CanViewAccessibleDrawings);
        GoToShareManagementCommand = new RelayCommand(GoToShareManagement, () => CanReviewDrawingShareApprovals);
    }

    /// <summary>
    /// 상단 우측 표시용 사용자명. 회원가입 시 저장된 이름이 우선, 없으면 이메일 로컬파트.
    /// 끝에 항상 "님" 을 붙인다.
    /// </summary>
    public string UserDisplayName
    {
        get
        {
            string? name = _session.CurrentUserName;
            if (!string.IsNullOrWhiteSpace(name))
            {
                return $"{name.Trim()}님";
            }

            string? identifier = _session.CurrentUserIdentifier;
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
            string? name = _session.CurrentUserName;
            if (!string.IsNullOrWhiteSpace(name))
            {
                return name.Trim();
            }

            string? identifier = _session.CurrentUserIdentifier;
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
            string? identifier = _session.CurrentUserIdentifier;
            return string.IsNullOrWhiteSpace(identifier) ? string.Empty : identifier;
        }
    }

    /// <summary>현재 사용자가 관리자인지 여부. role 이 "ADMIN" 일 때만 true.</summary>
    public bool IsAdmin => UserRolePolicy.IsAdmin(_session.CurrentUserRole);

    public bool IsManager => UserRolePolicy.IsManager(_session.CurrentUserRole);

    public bool IsEngineer => UserRolePolicy.IsEngineer(_session.CurrentUserRole);

    public bool CanManageDrawingAccess => UserRolePolicy.CanManageDrawingAccess(_session.CurrentUserRole);

    public bool CanViewDepartmentDrawings => UserRolePolicy.CanViewDepartmentDrawings(_session.CurrentUserRole);

    public bool CanViewAccessibleDrawings => UserRolePolicy.CanViewAccessibleDrawings(_session.CurrentUserRole);

    public bool CanReviewDrawingShareApprovals => UserRolePolicy.CanManageDrawingAccess(_session.CurrentUserRole);

    public bool CanViewDrawingAccessSection => CanViewAccessibleDrawings || CanReviewDrawingShareApprovals;

    /// <summary>
    /// 드롭다운에서 "마이페이지" 항목을 노출할지 여부.
    /// 관리자는 별도 관리자 대시보드를 사용하며 드롭다운은 관리자 정보 + 로그아웃만 노출하도록 한다.
    /// </summary>
    public bool ShowMyPageMenuItem => !IsAdmin;

    /// <summary>
    /// 드롭다운에서 "도면 권한" 섹션(접근 가능한 도면 / 공유 관리) 을 노출할지 여부.
    /// 관리자는 드롭다운에서 노출하지 않는다(관리자 대시보드/별도 화면에서 접근).
    /// </summary>
    public bool ShowDrawingAccessSection => CanViewDrawingAccessSection && !IsAdmin;

    /// <summary>
    /// 로그아웃 버튼 바로 앞 구분선의 노출 여부.
    /// 헤더 뒤 구분선과 로그아웃 앞 구분선 사이에 표시될 메뉴 항목이 하나라도 있을 때만 보여 두 줄이 겹쳐 보이지 않게 한다.
    /// 관리자처럼 사이 항목이 모두 숨겨진 경우엔 false 가 되어 헤더 뒤 구분선 하나만 노출된다.
    /// </summary>
    public bool ShowLogoutSeparator => ShowMyPageMenuItem || ShowDrawingAccessSection;

    public bool HasRoleBadge => IsAdmin || IsManager;

    public string RoleBadgeText => IsAdmin ? UserRolePolicy.Admin : IsManager ? UserRolePolicy.Manager : string.Empty;

    /// <summary>아바타 원에 표시할 한 글자.</summary>
    public string UserAvatarInitial
    {
        get
        {
            string? name = _session.CurrentUserName;
            if (!string.IsNullOrWhiteSpace(name))
            {
                return name.Trim()[..1];
            }

            string? identifier = _session.CurrentUserIdentifier;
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
        OnPropertyChanged(nameof(IsAdmin));
        OnPropertyChanged(nameof(IsManager));
        OnPropertyChanged(nameof(IsEngineer));
        OnPropertyChanged(nameof(CanManageDrawingAccess));
        OnPropertyChanged(nameof(CanViewDepartmentDrawings));
        OnPropertyChanged(nameof(CanViewAccessibleDrawings));
        OnPropertyChanged(nameof(CanReviewDrawingShareApprovals));
        OnPropertyChanged(nameof(CanViewDrawingAccessSection));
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
        if (e.PropertyName is nameof(AppSession.CurrentUserIdentifier)
            or nameof(AppSession.CurrentUserName)
            or nameof(AppSession.CurrentUserRole))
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
        if (!CanViewAccessibleDrawings)
        {
            return;
        }

        _session.StatusMessage = "접근 가능한 도면 목록은 대시보드의 접근 가능한 도면 탭에서 확인해 주세요.";
        _navigationService.NavigateTo<HomeViewModel>(clearHistory: true);
    }

    private void GoToShareManagement()
    {
        IsOpen = false;
        if (!CanReviewDrawingShareApprovals)
        {
            return;
        }

        _navigationService.NavigateTo<frontend.ViewModels.Admin.DrawingShareApprovalViewModel>();
    }

    private void GoHome()
    {
        // 로고 클릭 시 사용자 권한에 따라 진입 화면을 분기한다.
        //  • ADMIN  → 관리자 대시보드(AdminDashboardViewModel)
        //  • 그 외  → 기본 대시보드(HomeViewModel, 도면 목록)
        // 이미 동일 화면이더라도 NavigationService 가 동일 화면 진입을 안전하게 처리한다.
        if (IsAdmin)
        {
            _navigationService.NavigateTo<frontend.ViewModels.Admin.AdminDashboardViewModel>(clearHistory: true);
        }
        else
        {
            _navigationService.NavigateTo<HomeViewModel>(clearHistory: true);
        }
    }

    private void Logout()
    {
        IsOpen = false;

        // 토큰/세션 컨텍스트 정리 후 로그인 화면으로.
        _authTokenProvider.Clear();
        _session.CurrentUserIdentifier = null;
        _session.CurrentUserId = null;
        _session.CurrentUserRole = null;
        _session.CurrentUserName = null;
        _session.ResetResults();
        _session.SelectedDrawingFile = null;

        _navigationService.NavigateTo<LoginViewModel>(clearHistory: true);
    }
}
