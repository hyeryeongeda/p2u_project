using System;
using System.Collections.ObjectModel;
using System.Text.RegularExpressions;
using System.Windows.Input;
using frontend.Core;
using frontend.Services.Navigation;
using frontend.State;
using frontend.ViewModels.Workflow;

namespace frontend.ViewModels.Auth;

/// <summary>
/// 회원가입 신청(계정 생성 신청) 화면 ViewModel.
/// 현재는 프론트 전용(목업) — 서버 API 연동은 추후 AuthApiService에 SignUpAsync 추가 시 배선.
/// </summary>
public class SignUpViewModel : ViewModelBase
{
    private static readonly Regex EmailRegex = new(
        @"^[^@\s]+@[^@\s]+\.[^@\s]+$",
        RegexOptions.Compiled);

    private readonly INavigationService _navigationService;

    private string _name = string.Empty;
    private string _email = string.Empty;
    private string? _selectedDepartment;
    private string _password = string.Empty;
    private string _passwordConfirm = string.Empty;
    private bool _agreedToTerms;
    private bool _isSubmitting;
    private string _errorMessage = string.Empty;
    private string _successMessage = string.Empty;

    public SignUpViewModel(AppSession session, INavigationService navigationService)
        : base(session)
    {
        _navigationService = navigationService ?? throw new ArgumentNullException(nameof(navigationService));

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

    public ICommand SubmitCommand { get; }

    public ICommand GoToLoginCommand { get; }

    public ICommand ContactEnterpriseCommand { get; }

    // 풋터/상태 바 표시용(데모 데이터). 나중에 Session/헬스체크 값으로 교체 가능.
    public string NominalServerLabel => "SYSTEM INTEGRITY: NOMINALSERVER: EU-WEST-04";

    private bool CanSubmit()
    {
        return !IsSubmitting;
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
            return "기업 이메일을 입력해주세요.";
        }

        if (!EmailRegex.IsMatch(Email.Trim()))
        {
            return "이메일 형식이 올바르지 않습니다.";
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

    private void GoToLogin()
    {
        // 로그인 화면이 별도로 추가되기 전까지는 홈으로 돌아갑니다.
        _navigationService.NavigateTo<HomeViewModel>(clearHistory: true);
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
