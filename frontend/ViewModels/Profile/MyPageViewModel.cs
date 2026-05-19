using System;
using System.Net;
using System.Net.Http;
using System.Threading;
using System.Threading.Tasks;
using System.Windows;
using System.Windows.Input;
using frontend.Core;
using frontend.Services.Api;
using frontend.Services.Api.Dtos;
using frontend.Services.Navigation;
using frontend.Services.Notifications;
using frontend.State;
using frontend.ViewModels.Auth;
using frontend.ViewModels.Shell;
using frontend.ViewModels.Workflow;

namespace frontend.ViewModels.Profile;

/// <summary>
/// 마이페이지 화면 ViewModel.
/// 상단 프로필 카드(이름/이메일/부서, 읽기 전용) + 비밀번호 변경 카드 두 개의 섹션으로 구성된다.
///
/// 백엔드 명세상 본인 이름 변경 엔드포인트는 아직 제공되지 않으므로 이름 변경 카드는 노출하지 않는다.
/// (관리자 화면은 PATCH /api/v1/admin/users/{user_id} 로 부서/권한/상태만 변경 가능. 이름은 회원가입 시 결정.)
///
/// 비밀번호 변경은 PATCH /api/v1/users/me/password 를 호출한다.
/// </summary>
public sealed class MyPageViewModel : ViewModelBase
{
    private static readonly TimeSpan ApiTimeout = TimeSpan.FromSeconds(20);

    private readonly INavigationService _navigationService;
    private readonly AuthApiService _authApiService;
    private readonly IAuthTokenProvider _authTokenProvider;

    private string _userName = string.Empty;
    private string _userEmail = string.Empty;
    private string _departmentName = string.Empty;
    private bool _isLoadingProfile;

    // 비밀번호 변경 카드 상태.
    private bool _isEditingPassword;
    private string _currentPassword = string.Empty;
    private string _newPassword = string.Empty;
    private string _confirmNewPassword = string.Empty;
    private bool _isSubmitting;
    private string _passwordErrorMessage = string.Empty;

    // 현재 비밀번호 일치 여부 실시간 검증.
    private bool _isCurrentPasswordVerified;
    private bool _isVerifyingCurrentPassword;
    private bool _isCurrentPasswordRejected;
    private CancellationTokenSource? _verifyCts;

    // 변경 성공 토스트.
    private bool _isToastVisible;
    private string _toastMessage = string.Empty;

    public MyPageViewModel(
        AppSession session,
        INavigationService navigationService,
        AuthApiService authApiService,
        IAuthTokenProvider authTokenProvider,
        INotificationService notificationService)
        : base(session)
    {
        _navigationService = navigationService ?? throw new ArgumentNullException(nameof(navigationService));
        _authApiService = authApiService ?? throw new ArgumentNullException(nameof(authApiService));
        _authTokenProvider = authTokenProvider ?? throw new ArgumentNullException(nameof(authTokenProvider));

        UserMenu = new UserMenuContext(session, navigationService, authTokenProvider, notificationService);

        GoBackCommand = new RelayCommand(GoBack);
        StartEditPasswordCommand = new RelayCommand(StartEditPassword, () => !IsEditingPassword);
        CancelEditPasswordCommand = new RelayCommand(CancelEditPassword);
        SubmitPasswordCommand = new AsyncRelayCommand(SubmitPasswordAsync, CanSubmitPassword);
        DismissToastCommand = new RelayCommand(DismissToast);

        // 세션에 이미 들어 있는 값으로 즉시 채워두고, 비동기로 /users/me 를 호출해 최신 데이터로 갱신.
        ApplySessionFallback();
        _ = LoadProfileAsync();
    }

    // ===== 헤더 / 프로필 카드 =====
    public UserMenuContext UserMenu { get; }

    public string UserName
    {
        get => _userName;
        private set
        {
            if (SetProperty(ref _userName, value))
            {
                OnPropertyChanged(nameof(AvatarInitial));
            }
        }
    }

    public string UserEmail
    {
        get => _userEmail;
        private set => SetProperty(ref _userEmail, value);
    }

    public string DepartmentName
    {
        get => _departmentName;
        private set
        {
            if (SetProperty(ref _departmentName, value))
            {
                OnPropertyChanged(nameof(IdentityLine));
                OnPropertyChanged(nameof(HasDepartment));
            }
        }
    }

    public bool HasDepartment => !string.IsNullOrWhiteSpace(_departmentName);

    /// <summary>"jihun.kim@company.co.kr · 공정설계팀" 형태의 한 줄 표기.</summary>
    public string IdentityLine
    {
        get
        {
            string email = string.IsNullOrWhiteSpace(_userEmail) ? string.Empty : _userEmail.Trim();
            string dept = string.IsNullOrWhiteSpace(_departmentName) ? string.Empty : _departmentName.Trim();

            if (email.Length > 0 && dept.Length > 0)
            {
                return $"{email} · {dept}";
            }

            return email.Length > 0 ? email : dept;
        }
    }

    /// <summary>아바타 원에 표시할 한 글자(이름 우선, 없으면 이메일 로컬파트의 첫 글자).</summary>
    public string AvatarInitial
    {
        get
        {
            if (!string.IsNullOrWhiteSpace(_userName))
            {
                return _userName.Trim()[..1];
            }

            if (!string.IsNullOrWhiteSpace(_userEmail))
            {
                int at = _userEmail.IndexOf('@');
                string local = at > 0 ? _userEmail[..at] : _userEmail;
                if (local.Length > 0)
                {
                    return local[..1].ToUpperInvariant();
                }
            }

            return "?";
        }
    }

    public bool IsLoadingProfile
    {
        get => _isLoadingProfile;
        private set => SetProperty(ref _isLoadingProfile, value);
    }

    // ===== 비밀번호 변경 카드 =====
    public bool IsEditingPassword
    {
        get => _isEditingPassword;
        private set
        {
            if (SetProperty(ref _isEditingPassword, value))
            {
                RaiseStartEditCanExecute();
                RaiseSubmitCanExecute();
            }
        }
    }

    public string CurrentPassword
    {
        get => _currentPassword;
        set
        {
            if (SetProperty(ref _currentPassword, value))
            {
                ClearPasswordError();
                // 입력이 바뀔 때마다 이전 검증 상태는 무효화하고, 디바운스 후 재검증 스케줄.
                // 거부 상태도 함께 풀어 새 비밀번호 입력 칸의 잠금을 해제한다(재입력 = 재인증 시도).
                IsCurrentPasswordVerified = false;
                IsCurrentPasswordRejected = false;
                ScheduleVerifyCurrentPassword();
                RaiseSubmitCanExecute();
            }
        }
    }

    /// <summary>현재 비밀번호가 서버 검증을 통과했는지(우측 체크표시 노출 여부).</summary>
    public bool IsCurrentPasswordVerified
    {
        get => _isCurrentPasswordVerified;
        private set => SetProperty(ref _isCurrentPasswordVerified, value);
    }

    /// <summary>현재 비밀번호 검증 호출이 진행 중인지(스피너 등 노출 여부).</summary>
    public bool IsVerifyingCurrentPassword
    {
        get => _isVerifyingCurrentPassword;
        private set => SetProperty(ref _isVerifyingCurrentPassword, value);
    }

    /// <summary>
    /// 현재 비밀번호 검증이 명시적으로 실패(401) 한 상태인지.
    /// True 인 동안 새 비밀번호 / 새 비밀번호 확인 입력 칸과 변경 버튼은 비활성화되며,
    /// 사용자가 현재 비밀번호 칸을 다시 수정하면(=재인증 시도) 자동 해제된다.
    /// </summary>
    public bool IsCurrentPasswordRejected
    {
        get => _isCurrentPasswordRejected;
        private set
        {
            if (SetProperty(ref _isCurrentPasswordRejected, value))
            {
                OnPropertyChanged(nameof(IsNewPasswordInputEnabled));
                RaiseSubmitCanExecute();
            }
        }
    }

    /// <summary>새 비밀번호 / 확인 입력 칸의 활성화 여부. 검증 실패 상태에서만 비활성화된다.</summary>
    public bool IsNewPasswordInputEnabled => !IsCurrentPasswordRejected;

    public string NewPassword
    {
        get => _newPassword;
        set
        {
            if (SetProperty(ref _newPassword, value))
            {
                ClearPasswordError();
                RaiseSubmitCanExecute();
            }
        }
    }

    public string ConfirmNewPassword
    {
        get => _confirmNewPassword;
        set
        {
            if (SetProperty(ref _confirmNewPassword, value))
            {
                ClearPasswordError();
                RaiseSubmitCanExecute();
            }
        }
    }

    public bool IsSubmitting
    {
        get => _isSubmitting;
        private set
        {
            if (SetProperty(ref _isSubmitting, value))
            {
                RaiseSubmitCanExecute();
            }
        }
    }

    public string PasswordErrorMessage
    {
        get => _passwordErrorMessage;
        private set
        {
            if (SetProperty(ref _passwordErrorMessage, value))
            {
                OnPropertyChanged(nameof(HasPasswordError));
            }
        }
    }

    public bool HasPasswordError => !string.IsNullOrWhiteSpace(_passwordErrorMessage);

    // ===== 토스트 =====
    public bool IsToastVisible
    {
        get => _isToastVisible;
        private set => SetProperty(ref _isToastVisible, value);
    }

    public string ToastMessage
    {
        get => _toastMessage;
        private set => SetProperty(ref _toastMessage, value);
    }

    // ===== 명령 =====
    public ICommand GoBackCommand { get; }
    public ICommand StartEditPasswordCommand { get; }
    public ICommand CancelEditPasswordCommand { get; }
    public ICommand SubmitPasswordCommand { get; }
    public ICommand DismissToastCommand { get; }

    // ===== 동작 =====
    private void ApplySessionFallback()
    {
        // 세션에 이미 들어 있는 사용자명/이메일로 우선 표기.
        // 부서명은 /users/me 응답에서 채워진다.
        _userName = string.IsNullOrWhiteSpace(Session.Auth.CurrentUserName) ? string.Empty : Session.Auth.CurrentUserName!;
        _userEmail = string.IsNullOrWhiteSpace(Session.Auth.CurrentUserIdentifier) ? string.Empty : Session.Auth.CurrentUserIdentifier!;
        // 알림 없이 초기값만 채움; 변경 알림은 LoadProfileAsync 가 응답을 받은 뒤 발행한다.
        OnPropertyChanged(nameof(UserName));
        OnPropertyChanged(nameof(UserEmail));
        OnPropertyChanged(nameof(IdentityLine));
        OnPropertyChanged(nameof(AvatarInitial));
    }

    private async Task LoadProfileAsync()
    {
        IsLoadingProfile = true;
        try
        {
            using CancellationTokenSource cts = new(ApiTimeout);
            UserMeResponseDto me = await _authApiService.GetCurrentUserAsync(cts.Token);
            UserMeDataDto? data = me.Data;

            if (data is not null)
            {
                // await 이후는 ThreadPool 콘텍스트일 수 있으므로,
                // INotifyPropertyChanged + Session 변경(헤더 사용자 메뉴 갱신 트리거)은 UI 스레드에서 수행한다.
                DispatchToUi(() =>
                {
                    Session.Auth.UpdateUserId(
                        string.IsNullOrWhiteSpace(data.Id) ? null : data.Id!.Trim());

                    if (!string.IsNullOrWhiteSpace(data.Name))
                    {
                        UserName = data.Name!.Trim();
                        Session.Auth.UpdateUserName(UserName);
                    }

                    if (!string.IsNullOrWhiteSpace(data.LoginId))
                    {
                        UserEmail = data.LoginId!.Trim();
                    }

                    DepartmentName = data.Department?.Name?.Trim() ?? string.Empty;
                });
            }
        }
        catch
        {
            // 프로필 조회 실패는 조용히 무시 — 세션 fallback 이 이미 표시되어 있음.
        }
        finally
        {
            DispatchToUi(() => IsLoadingProfile = false);
        }
    }

    private void GoBack()
    {
        if (_navigationService.CanGoBack)
        {
            _navigationService.GoBack();
            return;
        }

        // 히스토리가 없으면 홈으로 폴백.
        _navigationService.NavigateTo<HomeViewModel>(clearHistory: true);
    }

    private void StartEditPassword()
    {
        // 입력 필드/오류 메시지/검증 상태 초기화 후 편집 모드로.
        ResetPasswordFields();
        IsCurrentPasswordVerified = false;
        IsCurrentPasswordRejected = false;
        IsVerifyingCurrentPassword = false;
        CancelPendingVerification();
        IsEditingPassword = true;
    }

    private void CancelEditPassword()
    {
        ResetPasswordFields();
        IsCurrentPasswordVerified = false;
        IsCurrentPasswordRejected = false;
        IsVerifyingCurrentPassword = false;
        CancelPendingVerification();
        IsEditingPassword = false;
    }

    /// <summary>
    /// 현재 비밀번호 입력값에 대한 서버 검증을 디바운스하여 스케줄.
    /// 매 키 입력마다 이전 예약을 취소하고 새 타이머를 건다 → 사용자가 타이핑을 멈춘 후에만 1 회 호출.
    /// 검증은 /api/v1/auth/login 을 우회 사용하지만 응답 토큰은 폐기하므로 현재 세션은 보존된다.
    /// </summary>
    private void ScheduleVerifyCurrentPassword()
    {
        CancelPendingVerification();

        string passwordSnapshot = _currentPassword;
        string emailSnapshot = _userEmail;

        // 비어있거나 이메일이 아직 안 채워진 경우는 호출하지 않는다.
        if (string.IsNullOrEmpty(passwordSnapshot) || string.IsNullOrWhiteSpace(emailSnapshot))
        {
            IsVerifyingCurrentPassword = false;
            return;
        }

        _verifyCts = new CancellationTokenSource();
        CancellationToken token = _verifyCts.Token;
        _ = VerifyCurrentPasswordAfterDebounceAsync(passwordSnapshot, emailSnapshot.Trim(), token);
    }

    private async Task VerifyCurrentPasswordAfterDebounceAsync(
        string passwordSnapshot,
        string email,
        CancellationToken token)
    {
        try
        {
            // 디바운스 600ms — 사용자가 타이핑을 멈출 때까지 호출 미루기.
            await Task.Delay(TimeSpan.FromMilliseconds(600), token);
        }
        catch (OperationCanceledException)
        {
            return;
        }

        // 디바운스 동안 사용자가 더 입력했으면 이 호출은 폐기.
        if (!string.Equals(passwordSnapshot, _currentPassword, StringComparison.Ordinal))
        {
            return;
        }

        DispatchToUi(() => IsVerifyingCurrentPassword = true);
        try
        {
            bool ok = await _authApiService.VerifyCurrentPasswordAsync(email, passwordSnapshot, token);

            // 응답이 돌아오기 전에 사용자가 또 입력했으면 무시.
            if (string.Equals(passwordSnapshot, _currentPassword, StringComparison.Ordinal))
            {
                DispatchToUi(() =>
                {
                    if (ok)
                    {
                        IsCurrentPasswordVerified = true;
                        IsCurrentPasswordRejected = false;
                    }
                    else
                    {
                        // 검증 실패 → 새 비밀번호 입력을 잠그고 사용자에게 재인증을 유도.
                        IsCurrentPasswordVerified = false;
                        IsCurrentPasswordRejected = true;
                        // 사용자가 이미 새 비밀번호를 입력했더라도 안전을 위해 비운다.
                        NewPassword = string.Empty;
                        ConfirmNewPassword = string.Empty;
                        PasswordErrorMessage = "현재 비밀번호가 일치하지 않습니다. 다시 입력해 주세요.";
                    }
                });
            }
        }
        catch (OperationCanceledException)
        {
            // 정상 — 새 입력으로 인해 취소됨.
        }
        catch (Exception)
        {
            // 네트워크/서버 오류 시에는 체크표시를 띄우지 않고 조용히 무시.
            // 변경 버튼 클릭 시점에 정식 메시지로 안내됨.
        }
        finally
        {
            DispatchToUi(() => IsVerifyingCurrentPassword = false);
        }
    }

    private void CancelPendingVerification()
    {
        _verifyCts?.Cancel();
        _verifyCts?.Dispose();
        _verifyCts = null;
    }

    private bool CanSubmitPassword()
    {
        if (IsSubmitting) { return false; }
        if (!IsEditingPassword) { return false; }
        // 현재 비밀번호 검증이 명시적으로 실패한 상태에서는 변경 시도 자체를 막는다.
        if (IsCurrentPasswordRejected) { return false; }
        if (string.IsNullOrEmpty(_currentPassword)) { return false; }
        if (string.IsNullOrEmpty(_newPassword)) { return false; }
        if (string.IsNullOrEmpty(_confirmNewPassword)) { return false; }
        return true;
    }

    private async Task SubmitPasswordAsync()
    {
        PasswordErrorMessage = string.Empty;

        string? validation = ValidatePasswords();
        if (validation is not null)
        {
            PasswordErrorMessage = validation;
            return;
        }

        IsSubmitting = true;
        try
        {
            using CancellationTokenSource cts = new(ApiTimeout);
            // 백엔드 PATCH /api/v1/users/me/password 는 current_password 일치 여부를 검증하고
            // 변경 성공 시 invalidate_user_sessions 로 기존 토큰을 모두 무효화한다.
            // → 응답 직후 로컬 토큰을 폐기하고 로그인 화면으로 강제 이동.
            await _authApiService.ChangePasswordAsync(_currentPassword, _newPassword, cts.Token);

            // 성공 → 비밀번호 필드를 즉시 비우고, 사용자에게 잠깐 안내 토스트를 보여준 뒤 강제 로그아웃.
            DispatchToUi(() =>
            {
                ResetPasswordFields();
                IsEditingPassword = false;
                ShowToast("비밀번호가 변경되었습니다. 보안을 위해 다시 로그인해 주세요.");
            });

            // 토스트가 잠깐 보이도록 짧은 지연(이전 로컬 토큰은 이미 서버에서 무효화된 상태이므로
            // 이 사이에 추가 인증 요청이 발생해도 401 로 떨어지며, 발생 가능한 부수 호출은 없다).
            try
            {
                await Task.Delay(TimeSpan.FromMilliseconds(1200));
            }
            catch (TaskCanceledException)
            {
                // 무시. 이 지연은 사용자 인지 목적이므로 중단되어도 그대로 로그아웃 진행.
            }

            DispatchToUi(ForceLogoutToLogin);
        }
        catch (ApiException ex)
        {
            DispatchToUi(() => PasswordErrorMessage = MapChangePasswordError(ex));
        }
        catch (OperationCanceledException)
        {
            DispatchToUi(() => PasswordErrorMessage = "요청 시간이 초과되었습니다. 잠시 후 다시 시도해 주세요.");
        }
        catch (HttpRequestException)
        {
            DispatchToUi(() => PasswordErrorMessage = "서버에 연결할 수 없습니다. 네트워크 상태를 확인해 주세요.");
        }
        catch (Exception)
        {
            DispatchToUi(() => PasswordErrorMessage = "비밀번호 변경 중 알 수 없는 오류가 발생했습니다.");
        }
        finally
        {
            DispatchToUi(() => IsSubmitting = false);
        }
    }

    /// <summary>
    /// 비밀번호 변경 성공 직후 호출. 백엔드가 기존 토큰을 무효화했으므로
    /// 로컬 토큰/세션 컨텍스트를 정리하고 로그인 화면으로 이동시킨다.
    /// (UserMenuContext.Logout 와 동일한 정리 절차를 따른다.)
    /// </summary>
    private void ForceLogoutToLogin()
    {
        _authTokenProvider.Clear();
        // SignOut() 은 식별자/Id/Role/Name + Permissions 까지 일관되게 비운다.
        // 옛 코드는 Id 를 빠뜨려 잠재 버그가 있었으나 본 action 으로 동기화된다.
        Session.Auth.SignOut();
        Session.ResetResults();
        Session.Workflow.ClearFile();

        _navigationService.NavigateTo<LoginViewModel>(clearHistory: true);
    }

    private string? ValidatePasswords()
    {
        if (string.IsNullOrEmpty(_currentPassword))
        {
            return "현재 비밀번호를 입력해주세요.";
        }

        if (string.IsNullOrEmpty(_newPassword))
        {
            return "새 비밀번호를 입력해주세요.";
        }

        if (_newPassword.Length < 8)
        {
            return "새 비밀번호는 8자 이상이어야 합니다.";
        }

        bool hasLetter = false;
        bool hasDigit = false;
        bool hasSymbol = false;
        foreach (char c in _newPassword)
        {
            if (char.IsLetter(c)) { hasLetter = true; }
            else if (char.IsDigit(c)) { hasDigit = true; }
            else { hasSymbol = true; }
        }
        if (!(hasLetter && hasDigit && hasSymbol))
        {
            return "새 비밀번호는 영문·숫자·특수문자를 모두 포함해야 합니다.";
        }

        if (string.Equals(_newPassword, _currentPassword, StringComparison.Ordinal))
        {
            return "새 비밀번호가 현재 비밀번호와 동일합니다.";
        }

        if (!string.Equals(_newPassword, _confirmNewPassword, StringComparison.Ordinal))
        {
            return "새 비밀번호 확인이 일치하지 않습니다.";
        }

        return null;
    }

    private static string MapChangePasswordError(ApiException exception)
    {
        // 백엔드 PATCH /api/v1/users/me/password 는 current_password 일치 여부를 검증한다.
        // 401: 현재 비밀번호 불일치(가장 흔한 실패).
        // 403: 권한 없음 / 토큰 무효 등.
        return exception.StatusCode switch
        {
            HttpStatusCode.Unauthorized => "현재 비밀번호가 일치하지 않습니다.",
            HttpStatusCode.Forbidden => "비밀번호를 변경할 권한이 없습니다. 다시 로그인해 주세요.",
            HttpStatusCode.BadRequest => "요청 형식이 올바르지 않습니다. 입력값을 확인해 주세요.",
            (HttpStatusCode)422 => "새 비밀번호 형식이 올바르지 않습니다. 정책을 확인해 주세요.",
            HttpStatusCode.TooManyRequests => "너무 많은 시도가 감지되었습니다. 잠시 후 다시 시도해 주세요.",
            HttpStatusCode.ServiceUnavailable => "서버가 일시적으로 응답할 수 없습니다.",
            _ when (int)exception.StatusCode >= 500 => "서버 오류가 발생했습니다. 잠시 후 다시 시도해 주세요.",
            _ => "비밀번호 변경에 실패했습니다."
        };
    }

    private void ResetPasswordFields()
    {
        // setter 가 SubmitCanExecute / Error clear 를 트리거하므로 setter 경로로 비운다.
        CurrentPassword = string.Empty;
        NewPassword = string.Empty;
        ConfirmNewPassword = string.Empty;
        PasswordErrorMessage = string.Empty;
    }

    private void ClearPasswordError()
    {
        if (HasPasswordError)
        {
            PasswordErrorMessage = string.Empty;
        }
    }

    private void ShowToast(string message)
    {
        ToastMessage = message;
        IsToastVisible = true;
    }

    private void DismissToast()
    {
        IsToastVisible = false;
    }

    private void RaiseStartEditCanExecute()
    {
        if (StartEditPasswordCommand is RelayCommand cmd)
        {
            cmd.RaiseCanExecuteChanged();
        }
    }

    private void RaiseSubmitCanExecute()
    {
        if (SubmitPasswordCommand is AsyncRelayCommand cmd)
        {
            cmd.RaiseCanExecuteChanged();
        }
    }

    /// <summary>
    /// await 이후 ThreadPool 콘텍스트에서 UI 바인딩을 안전하게 갱신하기 위한 헬퍼.
    /// 다른 화면(UserApprovalViewModel) 의 동일 패턴과 호환.
    /// </summary>
    private static void DispatchToUi(Action action)
    {
        Application? app = Application.Current;
        if (app is null) { action(); return; }
        if (app.Dispatcher.CheckAccess()) { action(); }
        else { app.Dispatcher.Invoke(action); }
    }

    protected override void DisposeCore()
    {
        CancelPendingVerification();
        UserMenu.Dispose();
    }
}
