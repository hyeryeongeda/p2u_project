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
    private int _pendingApprovalCount;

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

        // 관리자 메뉴 항목들. 대상 화면이 아직 없어 현재는 안내 메시지만 표시한다.
        // 화면이 추가되면 본문에서 NavigationService.NavigateTo<...> 한 줄로 교체.
        GoToApprovalsCommand = new RelayCommand(GoToApprovals, () => IsAdmin);
        GoToMembersCommand = new RelayCommand(GoToMembers, () => IsAdmin);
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

    public bool HasRoleBadge => IsAdmin || IsManager;

    public string RoleBadgeText => IsAdmin ? UserRolePolicy.Admin : IsManager ? UserRolePolicy.Manager : string.Empty;

    /// <summary>회원가입 승인 대기 건수. 0 이면 카운트 배지를 숨길 수 있도록 HasPendingApprovals 도 같이 노출.</summary>
    public int PendingApprovalCount
    {
        get => _pendingApprovalCount;
        set
        {
            if (SetProperty(ref _pendingApprovalCount, value))
            {
                OnPropertyChanged(nameof(HasPendingApprovals));
            }
        }
    }

    public bool HasPendingApprovals => _pendingApprovalCount > 0;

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

    /// <summary>관리자 메뉴: 회원가입 승인 화면으로. (아직 화면 없음 → 자리표시)</summary>
    public ICommand GoToApprovalsCommand { get; }

    /// <summary>관리자 메뉴: 구성원 관리 화면으로. (구성원/부서를 하나의 화면에서 통합 관리)</summary>
    public ICommand GoToMembersCommand { get; }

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
        OnPropertyChanged(nameof(HasRoleBadge));
        OnPropertyChanged(nameof(RoleBadgeText));
        (GoToApprovalsCommand as RelayCommand)?.RaiseCanExecuteChanged();
        (GoToMembersCommand as RelayCommand)?.RaiseCanExecuteChanged();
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

    private void GoToApprovals()
    {
        if (!IsAdmin)
        {
            IsOpen = false;
            return;
        }

        IsOpen = false;
        _navigationService.NavigateTo<frontend.ViewModels.Admin.UserApprovalViewModel>();
    }

    private void GoToMembers()
    {
        // 구성원/부서를 하나의 화면(탭 또는 섹션)에서 함께 관리한다.
        IsOpen = false;
        if (!IsAdmin)
        {
            return;
        }

        _navigationService.NavigateTo<frontend.ViewModels.Admin.MemberManagementViewModel>();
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
        // 이미 대시보드라도 NavigationService 가 동일 화면 진입을 처리하므로 안전.
        // 추후 동일 VM 재진입을 막고 싶다면 NavigationService 측에서 가드.
        _navigationService.NavigateTo<HomeViewModel>(clearHistory: true);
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
