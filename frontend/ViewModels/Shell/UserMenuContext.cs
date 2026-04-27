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

    /// <summary>
    /// 페이지 ViewModel 가 화면 진입 시 호출하면 이름/이니셜 표시가 갱신된다(로그인 직후 비동기 채움 등에 대비).
    /// </summary>
    public void Refresh()
    {
        OnPropertyChanged(nameof(UserDisplayName));
        OnPropertyChanged(nameof(UserAvatarInitial));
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
            or nameof(AppSession.CurrentUserName))
        {
            Refresh();
        }
    }

    private void EditProfile()
    {
        // 프로필 수정 화면은 추후 추가 예정. 지금은 메뉴 닫고 안내 메시지만 띄움.
        IsOpen = false;
        _session.StatusMessage = "내 정보 수정 화면은 추후 제공될 예정입니다.";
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
        _session.CurrentUserRole = null;
        _session.CurrentUserName = null;
        _session.ResetResults();
        _session.SelectedDrawingFile = null;

        _navigationService.NavigateTo<LoginViewModel>(clearHistory: true);
    }
}
