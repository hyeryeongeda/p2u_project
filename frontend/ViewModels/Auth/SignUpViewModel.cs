using System;
using System.Collections.ObjectModel;
using System.Text.RegularExpressions;
using System.Threading;
using System.Threading.Tasks;
using System.Windows.Input;
using frontend.Core;
using frontend.Services.Api;
using frontend.Services.Navigation;
using frontend.State;

namespace frontend.ViewModels.Auth;

/// <summary>
/// 회원가입 신청(계정 생성 신청) 화면 ViewModel.
/// 사내 이메일(login_id) 중복 확인은 GET /api/v1/auth/check/login-id 를 디바운스(500ms) 자동 호출로 연동.
/// </summary>
public class SignUpViewModel : ViewModelBase
{
    private static readonly Regex EmailRegex = new(
        @"^[^@\s]+@[^@\s]+\.[^@\s]+$",
        RegexOptions.Compiled);

    private const int EmailCheckDebounceMs = 500;

    private readonly INavigationService _navigationService;
    private readonly AuthApiService _authApiService;

    private string _name = string.Empty;
    private string _email = string.Empty;
    private string? _selectedDepartment;
    private string _password = string.Empty;
    private string _passwordConfirm = string.Empty;
    private bool _agreedToTerms;
    private bool _isSubmitting;
    private string _errorMessage = string.Empty;
    private string _successMessage = string.Empty;

    private EmailCheckStatus _emailCheckStatus = EmailCheckStatus.None;
    private string _emailStatusMessage = string.Empty;
    private CancellationTokenSource? _emailCheckCts;

    public SignUpViewModel(
        AppSession session,
        INavigationService navigationService,
        AuthApiService authApiService)
        : base(session)
    {
        _navigationService = navigationService ?? throw new ArgumentNullException(nameof(navigationService));
        _authApiService = authApiService ?? throw new ArgumentNullException(nameof(authApiService));

        // TODO: 부서 항목은 백엔드/운영팀 협의 후 확정. 지금은 플레이스홀더.
        DepartmentOptions = new ObservableCollection<string>
        {
            "개발1팀",
            "개발2팀",
            "품질팀",
            "연구개발팀"
        };

        SubmitCommand = new RelayCommand(Submit, CanSubmit);
        GoToLoginCommand = new RelayCommand(GoToLogin);
        ContactEnterpriseCommand = new RelayCommand(ContactEnterprise);
    }

    public string Name
    {
        get => _name;
        set
        {
            if (SetProperty(ref _name, value))
            {
                RaiseSubmitCanExecute();
            }
        }
    }

    public string Email
    {
        get => _email;
        set
        {
            if (SetProperty(ref _email, value))
            {
                // 이메일이 변경될 때마다 디바운스 타이머를 재시작.
                _ = OnEmailChangedAsync();
                RaiseSubmitCanExecute();
            }
        }
    }

    public ObservableCollection<string> DepartmentOptions { get; }

    public string? SelectedDepartment
    {
        get => _selectedDepartment;
        set
        {
            if (SetProperty(ref _selectedDepartment, value))
            {
                RaiseSubmitCanExecute();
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
                RaiseSubmitCanExecute();
            }
        }
    }

    public string PasswordConfirm
    {
        get => _passwordConfirm;
        set
        {
            if (SetProperty(ref _passwordConfirm, value))
            {
                RaiseSubmitCanExecute();
            }
        }
    }

    public bool AgreedToTerms
    {
        get => _agreedToTerms;
        set
        {
            if (SetProperty(ref _agreedToTerms, value))
            {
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

    public string SuccessMessage
    {
        get => _successMessage;
        private set
        {
            if (SetProperty(ref _successMessage, value))
            {
                OnPropertyChanged(nameof(HasSuccess));
            }
        }
    }

    public bool HasSuccess => !string.IsNullOrWhiteSpace(SuccessMessage);

    /// <summary>이메일 중복 확인의 현재 상태(None/Checking/Available/Duplicated/Error).</summary>
    public EmailCheckStatus EmailCheckStatus
    {
        get => _emailCheckStatus;
        private set
        {
            if (SetProperty(ref _emailCheckStatus, value))
            {
                OnPropertyChanged(nameof(HasEmailStatus));
                RaiseSubmitCanExecute();
            }
        }
    }

    /// <summary>이메일 입력칸 아래 표시할 안내 문구.</summary>
    public string EmailStatusMessage
    {
        get => _emailStatusMessage;
        private set
        {
            if (SetProperty(ref _emailStatusMessage, value))
            {
                OnPropertyChanged(nameof(HasEmailStatus));
            }
        }
    }

    public bool HasEmailStatus => !string.IsNullOrWhiteSpace(EmailStatusMessage);

    public ICommand SubmitCommand { get; }

    public ICommand GoToLoginCommand { get; }

    public ICommand ContactEnterpriseCommand { get; }

    // 풋터/상태 바 표시용(데모 데이터). 나중에 Session/헬스체크 값으로 교체 가능.
    public string NominalServerLabel => "SYSTEM INTEGRITY: NOMINALSERVER: EU-WEST-04";

    private bool CanSubmit()
    {
        if (IsSubmitting)
        {
            return false;
        }

        // 중복 확인이 진행 중이거나 중복으로 판정된 이메일이면 제출 불가.
        if (EmailCheckStatus == EmailCheckStatus.Checking
            || EmailCheckStatus == EmailCheckStatus.Duplicated)
        {
            return false;
        }

        return true;
    }

    private void Submit()
    {
        SuccessMessage = string.Empty;
        ErrorMessage = string.Empty;

        string? validationError = Validate();
        if (validationError is not null)
        {
            ErrorMessage = validationError;
            return;
        }

        // 프론트 전용 목업. 실제 API 연동 시 여기서 AuthApiService.SignUpAsync(...) 호출.
        IsSubmitting = true;
        try
        {
            SuccessMessage = "계정 생성 신청이 접수되었습니다. 관리자 승인 후 로그인이 가능합니다.";
        }
        finally
        {
            IsSubmitting = false;
        }
    }

    private string? Validate()
    {
        if (string.IsNullOrWhiteSpace(Name))
        {
            return "성함을 입력해주세요.";
        }

        if (string.IsNullOrWhiteSpace(Email))
        {
            return "사내 이메일을 입력해주세요.";
        }

        if (!EmailRegex.IsMatch(Email.Trim()))
        {
            return "이메일 형식이 올바르지 않습니다.";
        }

        // 이메일 중복 확인 결과를 검증(자동 확인의 결과를 신뢰).
        switch (EmailCheckStatus)
        {
            case EmailCheckStatus.Duplicated:
                return "이미 사용 중인 이메일입니다.";
            case EmailCheckStatus.Checking:
                return "이메일 중복 확인 중입니다. 잠시만 기다려 주세요.";
            case EmailCheckStatus.Error:
                return "이메일 중복 확인에 실패했습니다. 잠시 후 다시 시도해 주세요.";
            case EmailCheckStatus.None:
                return "이메일 중복 확인이 필요합니다.";
        }

        if (string.IsNullOrWhiteSpace(SelectedDepartment))
        {
            return "부서를 선택해주세요.";
        }

        if (string.IsNullOrEmpty(Password))
        {
            return "비밀번호를 입력해주세요.";
        }

        if (Password.Length < 8)
        {
            return "비밀번호는 8자 이상이어야 합니다.";
        }

        if (!string.Equals(Password, PasswordConfirm, StringComparison.Ordinal))
        {
            return "비밀번호가 일치하지 않습니다.";
        }

        if (!AgreedToTerms)
        {
            return "이용 약관 및 개인정보 처리방침에 동의해주세요.";
        }

        return null;
    }

    /// <summary>
    /// 이메일이 변경될 때마다 호출되어 진행 중인 확인을 취소하고 디바운스 타이머를 재시작한다.
    /// 빈 값/형식 오류면 즉시 상태를 초기화하고 API 호출은 하지 않는다.
    /// </summary>
    private async Task OnEmailChangedAsync()
    {
        // 진행 중인 확인 취소.
        CancellationTokenSource? previous = _emailCheckCts;
        _emailCheckCts = null;
        if (previous is not null)
        {
            try { previous.Cancel(); } catch (ObjectDisposedException) { }
            previous.Dispose();
        }

        string trimmed = (Email ?? string.Empty).Trim();

        if (string.IsNullOrEmpty(trimmed))
        {
            EmailCheckStatus = EmailCheckStatus.None;
            EmailStatusMessage = string.Empty;
            return;
        }

        if (!EmailRegex.IsMatch(trimmed))
        {
            EmailCheckStatus = EmailCheckStatus.None;
            EmailStatusMessage = string.Empty;
            return;
        }

        CancellationTokenSource cts = new();
        _emailCheckCts = cts;

        try
        {
            // 디바운스: 입력이 멈춘 뒤 EmailCheckDebounceMs 만큼 기다린다.
            await Task.Delay(EmailCheckDebounceMs, cts.Token);
            if (cts.IsCancellationRequested) { return; }

            EmailCheckStatus = EmailCheckStatus.Checking;
            EmailStatusMessage = "사용 가능 여부 확인 중...";

            bool available = await _authApiService.CheckLoginIdAvailableAsync(trimmed, cts.Token);
            if (cts.IsCancellationRequested) { return; }

            // 응답이 도착할 때까지 사용자가 이메일을 다시 바꿨다면 결과를 무시한다.
            if (!string.Equals(trimmed, (Email ?? string.Empty).Trim(), StringComparison.Ordinal))
            {
                return;
            }

            if (available)
            {
                EmailCheckStatus = EmailCheckStatus.Available;
                EmailStatusMessage = "사용 가능한 이메일입니다.";
            }
            else
            {
                EmailCheckStatus = EmailCheckStatus.Duplicated;
                EmailStatusMessage = "이미 사용 중인 이메일입니다.";
            }
        }
        catch (OperationCanceledException)
        {
            // 후속 입력으로 인한 취소 — 결과 무시.
        }
        catch (Exception)
        {
            if (cts.IsCancellationRequested) { return; }

            EmailCheckStatus = EmailCheckStatus.Error;
            EmailStatusMessage = "중복 확인을 일시적으로 사용할 수 없습니다. 잠시 후 다시 시도해 주세요.";
        }
        finally
        {
            // 다른 호출이 새 CTS 로 교체했다면 그쪽이 책임. 여기선 자기 것만 정리.
            if (ReferenceEquals(_emailCheckCts, cts))
            {
                _emailCheckCts = null;
            }
            cts.Dispose();
        }
    }

    private void GoToLogin()
    {
        _navigationService.NavigateTo<LoginViewModel>(clearHistory: true);
    }

    private void ContactEnterprise()
    {
        // 엔터프라이즈 문의 링크. 현재는 화면 안내만.
        SuccessMessage = string.Empty;
        ErrorMessage = "엔터프라이즈 문의는 enterprise@steelmetric.co.kr 로 연락 부탁드립니다.";
    }

    private void RaiseSubmitCanExecute()
    {
        if (SubmitCommand is RelayCommand command)
        {
            command.RaiseCanExecuteChanged();
        }
    }
}

/// <summary>
/// 사내 이메일(login_id) 중복 확인의 현재 상태.
/// </summary>
public enum EmailCheckStatus
{
    /// <summary>아직 확인하지 않았거나 입력이 비어있음/형식 오류.</summary>
    None,

    /// <summary>API 호출이 진행 중.</summary>
    Checking,

    /// <summary>사용 가능한 이메일(available=true).</summary>
    Available,

    /// <summary>이미 사용 중인 이메일(available=false).</summary>
    Duplicated,

    /// <summary>네트워크 또는 서버 오류로 확인 실패.</summary>
    Error
}
