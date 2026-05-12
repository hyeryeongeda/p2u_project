using System;
using System.Net;
using System.Net.Http;
using System.Text.RegularExpressions;
using System.Threading;
using System.Threading.Tasks;
using System.Windows.Input;
using frontend.Core;
using frontend.Models;
using frontend.Services.Api;
using frontend.Services.Api.Dtos;
using frontend.Services.Navigation;
using frontend.Services.Storage;
using frontend.State;
using frontend.ViewModels.Admin;
using frontend.ViewModels.Workflow;

namespace frontend.ViewModels.Auth;

/// <summary>
/// 로그인 화면 ViewModel.
/// 실제 서버 인증 API(AuthApiService.LoginAsync) 를 호출한다.
/// - 성공: 토큰을 AuthTokenProvider 에 저장하고 AppSession 에 사용자 컨텍스트를 기록한 뒤 홈으로 진입. (S306-283)
/// - 실패: 상태 코드를 기준으로 사용자 친화 메시지를 표시한다. (S306-284)
/// </summary>
public class LoginViewModel : ViewModelBase
{
    private static readonly Regex EmailRegex = new(
        @"^[^@\s]+@[^@\s]+\.[^@\s]+$",
        RegexOptions.Compiled);

    // 개발용 하드코딩 자격증명.
    // 서버 API 를 호출하지 않고, 아래 값과 정확히 일치하면 즉시 로그인 성공 처리한다.
    private const string DevLocalUserId = "ssafy306@ssafy.com";
    private const string DevLocalPassword = "1234";
    private const string DevLocalUserName = "싸피";

    // 관리자 분기(AdminDashboard) 동작을 서버 없이 로컬에서 확인할 수 있도록 추가한 dev 자격증명.
    // 비밀번호는 일반 dev 계정과 동일하지만 role 을 ADMIN 으로 시뮬레이션한다.
    private const string DevLocalAdminUserId = "admin@ssafy.com";
    private const string DevLocalAdminPassword = "1234";
    private const string DevLocalAdminUserName = "싸피 관리자";

    private readonly INavigationService _navigationService;
    private readonly AuthApiService _authApiService;
    private readonly IAuthTokenProvider _authTokenProvider;
    private readonly IUserPreferencesService _userPreferencesService;

    private string _email = string.Empty;
    private string _password = string.Empty;
    private bool _isSubmitting;
    private string _errorMessage = string.Empty;
    private bool _rememberEmail;

    public LoginViewModel(
        AppSession session,
        INavigationService navigationService,
        AuthApiService authApiService,
        IAuthTokenProvider authTokenProvider,
        IUserPreferencesService userPreferencesService)
        : base(session)
    {
        _navigationService = navigationService ?? throw new ArgumentNullException(nameof(navigationService));
        _authApiService = authApiService ?? throw new ArgumentNullException(nameof(authApiService));
        _authTokenProvider = authTokenProvider ?? throw new ArgumentNullException(nameof(authTokenProvider));
        _userPreferencesService = userPreferencesService ?? throw new ArgumentNullException(nameof(userPreferencesService));

        LoginCommand = new AsyncRelayCommand(LoginAsync, CanLogin);
        GoToSignUpCommand = new RelayCommand(() => _navigationService.NavigateTo<SignUpViewModel>());

        // 저장된 이메일/체크 상태 불러오기 — 같은 PC 의 같은 OS 사용자라면 다음 진입 시 자동 채움.
        UserPreferences saved = _userPreferencesService.Load();
        if (saved.RememberEmail && !string.IsNullOrWhiteSpace(saved.RememberedEmail))
        {
            _email = saved.RememberedEmail!;
            _rememberEmail = true;
        }
    }

    /// <summary>"이메일 저장" 체크 상태. 로그인 성공 시 환경설정에 반영된다.</summary>
    public bool RememberEmail
    {
        get => _rememberEmail;
        set => SetProperty(ref _rememberEmail, value);
    }

    public string Email
    {
        get => _email;
        set
        {
            if (SetProperty(ref _email, value))
            {
                RaiseLoginCanExecute();
            }
        }
    }

    public string Password
    {
        get => _password;
        set
        {
            if (SetProperty(ref _password, value))
            {
                RaiseLoginCanExecute();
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
                RaiseLoginCanExecute();
            }
        }
    }

    public string ErrorMessage
    {
        get => _errorMessage;
        private set
        {
            if (SetProperty(ref _errorMessage, value))
            {
                OnPropertyChanged(nameof(HasError));
            }
        }
    }

    public bool HasError => !string.IsNullOrWhiteSpace(ErrorMessage);

    public ICommand LoginCommand { get; }

    public ICommand GoToSignUpCommand { get; }

    private bool CanLogin()
    {
        return !IsSubmitting;
    }

    private async Task LoginAsync()
    {
        ErrorMessage = string.Empty;

        string? validationError = Validate();
        if (validationError is not null)
        {
            ErrorMessage = validationError;
            return;
        }

        IsSubmitting = true;
        try
        {
            string identifier = Email.Trim();

            // === 개발용 로컬 자격증명 체크 ===
            // 서버 연결 없이 지정된 아이디/비밀번호로 바로 로그인할 수 있도록 한다.
            if (IsMockApiMode()
                && string.Equals(identifier, DevLocalUserId, StringComparison.Ordinal)
                && string.Equals(Password, DevLocalPassword, StringComparison.Ordinal))
            {
                // 토큰 저장(빈 문자열이 아닌 더미 토큰으로 로그인 상태 표시).
                _authTokenProvider.SetAccessToken("dev-local-token");

                Session.Auth.SignIn(identifier, identifier, UserRolePolicy.Engineer, DevLocalUserName);
                Session.Auth.UpdateDepartment("mock-dept-fe", "FE팀");
                PersistRememberEmail(identifier);
                Password = string.Empty;

                NavigateToPostLoginEntry();
                return;
            }

            // === 개발용 ADMIN 로컬 자격증명 체크 ===
            // 서버 연결 없이 관리자 대시보드 분기 동작을 확인하기 위한 별도 dev 계정.
            if (IsMockApiMode()
                && string.Equals(identifier, DevLocalAdminUserId, StringComparison.Ordinal)
                && string.Equals(Password, DevLocalAdminPassword, StringComparison.Ordinal))
            {
                _authTokenProvider.SetAccessToken("dev-local-admin-token");

                Session.Auth.SignIn(identifier, identifier, UserRolePolicy.Admin, DevLocalAdminUserName);
                Session.Auth.UpdateDepartment("mock-dept-admin", "관리팀");
                PersistRememberEmail(identifier);
                Password = string.Empty;

                NavigateToPostLoginEntry();
                return;
            }

            // 백엔드 로그인 스펙(schemas/auth.py): { login_id (EmailStr), password }.
            // role 은 서버가 사용자 레코드 기반으로 판별하므로 클라이언트에서 보내지 않는다.
            using CancellationTokenSource cts = new(TimeSpan.FromSeconds(15));
            string accessToken = await _authApiService.LoginAsync(
                loginId: identifier,
                password: Password,
                cancellationToken: cts.Token);

            // 토큰은 AuthApiService.LoginAsync 내부에서 이미 AuthTokenProvider 에 저장되었지만,
            // 방어적으로 한 번 더 보장한다(테스트 더블 교체 대비).
            if (string.IsNullOrWhiteSpace(_authTokenProvider.AccessToken))
            {
                _authTokenProvider.SetAccessToken(accessToken);
            }

            // 세션 컨텍스트에 최소 식별자 기록. role 은 /users/me 호출 후 보강한다.
            Session.Auth.SignIn(identifier, userId: null, role: null, userName: null);

            // 회원가입 시 저장된 이름을 가져오기 위해 /users/me 호출.
            // 실패하더라도 로그인 자체는 성공한 상태이므로 dashboard 진입은 막지 않는다.
            try
            {
                UserMeResponseDto me = await _authApiService.GetCurrentUserAsync(cts.Token);
                // 응답은 { data: {...}, message: "OK" } 표준 래퍼. 사용자 정보는 me.Data 에 들어 있다.
                UserMeDataDto? data = me.Data;
                Session.Auth.UpdateUserId(
                    string.IsNullOrWhiteSpace(data?.Id) ? null : data!.Id.Trim());
                Session.Auth.UpdateUserName(data?.Name);
                Session.Auth.UpdateDepartment(data?.Department?.Id, data?.Department?.Name);
                if (!string.IsNullOrWhiteSpace(data?.Role))
                {
                    // ApplyRole 은 Permissions 매트릭스까지 함께 갱신한다.
                    Session.Auth.ApplyRole(data.Role);
                }
            }
            catch (Exception)
            {
                // 사용자 정보 조회 실패는 조용히 무시 — 대시보드에서 이메일 로컬파트로 fallback.
                Session.Auth.UpdateUserName(null);
            }

            PersistRememberEmail(identifier);

            // 시크릿은 메모리에서 제거.
            Password = string.Empty;

            NavigateToPostLoginEntry();
        }
        catch (ApiException ex)
        {
            ErrorMessage = MapLoginError(ex);
        }
        catch (OperationCanceledException)
        {
            ErrorMessage = "로그인 요청 시간이 초과되었습니다. 잠시 후 다시 시도해 주세요.";
        }
        catch (HttpRequestException)
        {
            ErrorMessage = "서버에 연결할 수 없습니다. 네트워크 상태를 확인해 주세요.";
        }
        catch (InvalidOperationException ex)
        {
            // LoginAsync 내부에서 accessToken 을 찾지 못했을 때 던진다.
            ErrorMessage = ex.Message;
        }
        catch (Exception)
        {
            ErrorMessage = "로그인 처리 중 알 수 없는 오류가 발생했습니다. 잠시 후 다시 시도해 주세요.";
        }
        finally
        {
            IsSubmitting = false;
        }
    }

    private string? Validate()
    {
        if (string.IsNullOrWhiteSpace(Email))
        {
            return "사내 이메일을 입력해주세요.";
        }

        if (!EmailRegex.IsMatch(Email.Trim()))
        {
            return "이메일 형식이 올바르지 않습니다.";
        }

        if (string.IsNullOrEmpty(Password))
        {
            return "비밀번호를 입력해주세요.";
        }

        return null;
    }

    private static bool IsMockApiMode()
    {
        string? rawUseRealApi = Environment.GetEnvironmentVariable("PID_USE_REAL_API");
        return string.Equals(rawUseRealApi?.Trim(), "false", StringComparison.OrdinalIgnoreCase);
    }

    /// <summary>
    /// 로그인 성공 직후 진입할 첫 화면을 NavigationService 의 PostLoginRouter 가 결정한다.
    /// 분기 정책은 라우터 한 곳에서 관리되므로, 새 role/진입 화면이 추가될 때 이 메서드는 변경하지 않아도 된다.
    /// </summary>
    private void NavigateToPostLoginEntry()
    {
        _navigationService.NavigateToPostLoginEntry(Session.Auth.Permissions);
    }

    /// <summary>
    /// "이메일 저장" 체크 상태에 따라 환경설정에 이메일을 영속화하거나 기존 저장값을 비운다.
    /// 로그인 성공 직후에만 호출(실패 케이스에서는 호출하지 않음).
    /// </summary>
    private void PersistRememberEmail(string identifier)
    {
        UserPreferences prefs = new()
        {
            RememberEmail = RememberEmail,
            RememberedEmail = RememberEmail ? identifier : null
        };
        _userPreferencesService.Save(prefs);
    }

    /// <summary>
    /// 로그인 API 실패 상태 코드를 사용자 친화적인 한국어 메시지로 매핑한다.
    /// (보안 관점에서 401/403 은 "이메일 또는 비밀번호가 일치하지 않습니다." 로 통합.)
    /// </summary>
    private static string MapLoginError(ApiException exception)
    {
        return exception.StatusCode switch
        {
            HttpStatusCode.Unauthorized => "이메일 또는 비밀번호가 일치하지 않습니다.",
            HttpStatusCode.Forbidden => "이 계정은 아직 관리자 승인이 완료되지 않았습니다.",
            HttpStatusCode.NotFound => "등록되지 않은 계정입니다. 회원가입을 먼저 진행해 주세요.",
            HttpStatusCode.BadRequest => "요청 형식이 올바르지 않습니다. 입력값을 확인해 주세요.",
            (HttpStatusCode)422 => "입력값 형식이 올바르지 않습니다. 이메일과 비밀번호를 확인해 주세요.",
            HttpStatusCode.TooManyRequests => "너무 많은 시도가 감지되었습니다. 잠시 후 다시 시도해 주세요.",
            HttpStatusCode.ServiceUnavailable => "서버가 일시적으로 응답할 수 없습니다. 잠시 후 다시 시도해 주세요.",
            _ when (int)exception.StatusCode >= 500 => "서버 오류가 발생했습니다. 잠시 후 다시 시도해 주세요.",
            _ => "로그인에 실패했습니다. 입력값을 확인한 뒤 다시 시도해 주세요."
        };
    }

    private void RaiseLoginCanExecute()
    {
        if (LoginCommand is AsyncRelayCommand command)
        {
            command.RaiseCanExecuteChanged();
        }
    }
}
