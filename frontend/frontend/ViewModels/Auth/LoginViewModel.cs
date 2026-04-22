using System;
using System.Text.RegularExpressions;
using System.Windows.Input;
using frontend.Core;
using frontend.Services.Navigation;
using frontend.State;
using frontend.ViewModels.Workflow;

namespace frontend.ViewModels.Auth;

/// <summary>
/// 로그인 화면 ViewModel.
/// 현재는 프론트 전용(목업) — 서버 API 연동은 추후 AuthApiService.LoginAsync 추가 시 배선.
/// </summary>
public class LoginViewModel : ViewModelBase
{
    private static readonly Regex EmailRegex = new(
        @"^[^@\s]+@[^@\s]+\.[^@\s]+$",
        RegexOptions.Compiled);

    private readonly INavigationService _navigationService;

    private string _email = string.Empty;
    private string _password = string.Empty;
    private bool _isSubmitting;
    private string _errorMessage = string.Empty;

    public LoginViewModel(AppSession session, INavigationService navigationService)
        : base(session)
    {
        _navigationService = navigationService ?? throw new ArgumentNullException(nameof(navigationService));

        LoginCommand = new RelayCommand(Login, CanLogin);
        GoToSignUpCommand = new RelayCommand(() => _navigationService.NavigateTo<SignUpViewModel>());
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

    private void Login()
    {
        ErrorMessage = string.Empty;

        string? validationError = Validate();
        if (validationError is not null)
        {
            ErrorMessage = validationError;
            return;
        }

        // 프론트 전용 목업. 실제 API 연동 시 여기서 AuthApiService.LoginAsync(...) 호출 후
        // 성공하면 Home 화면으로 진입.
        IsSubmitting = true;
        try
        {
            _navigationService.NavigateTo<HomeViewModel>(clearHistory: true);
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
            return "기업 이메일을 입력해주세요.";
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

    private void RaiseLoginCanExecute()
    {
        if (LoginCommand is RelayCommand command)
        {
            command.RaiseCanExecuteChanged();
        }
    }
}
