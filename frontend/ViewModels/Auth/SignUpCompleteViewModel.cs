using System;
using System.Windows.Input;
using frontend.Core;
using frontend.Models;
using frontend.Services.Navigation;
using frontend.State;

namespace frontend.ViewModels.Auth;

/// <summary>
/// 회원가입 신청 직후 보여주는 "계정 생성 신청 완료" 화면 ViewModel.
/// SignUpViewModel 이 AppSession.PendingSignUpInfo 에 보관해 둔 정보를 읽어 화면을 채운다.
/// 진입 직후 1회 읽고 세션 슬롯은 비워(소비) 새로고침/재진입 시 stale 데이터를 보여주지 않도록 한다.
/// </summary>
public sealed class SignUpCompleteViewModel : ViewModelBase
{
    private readonly INavigationService _navigationService;

    private string _name = string.Empty;
    private string _email = string.Empty;
    private string _departmentName = string.Empty;
    private string _submittedAtDisplay = string.Empty;

    public SignUpCompleteViewModel(
        AppSession session,
        INavigationService navigationService)
        : base(session)
    {
        _navigationService = navigationService ?? throw new ArgumentNullException(nameof(navigationService));

        GoToLoginCommand = new RelayCommand(GoToLogin);

        // 진입 직후 한 번 채운다. AppSession 에 정보가 없는 비정상 진입 시 빈 값 fallback.
        PopulateFromSession();
    }

    /// <summary>표시용 성함. 정보가 없으면 "—".</summary>
    public string Name
    {
        get => _name;
        private set => SetProperty(ref _name, value);
    }

    /// <summary>표시용 이메일. 정보가 없으면 "—".</summary>
    public string Email
    {
        get => _email;
        private set => SetProperty(ref _email, value);
    }

    /// <summary>표시용 부서명. 정보가 없으면 "—".</summary>
    public string DepartmentName
    {
        get => _departmentName;
        private set => SetProperty(ref _departmentName, value);
    }

    /// <summary>표시용 신청 일시. "yyyy-MM-dd HH:mm" 포맷.</summary>
    public string SubmittedAtDisplay
    {
        get => _submittedAtDisplay;
        private set => SetProperty(ref _submittedAtDisplay, value);
    }

    public ICommand GoToLoginCommand { get; }

    private void PopulateFromSession()
    {
        SignUpCompletionInfo? info = Session.PendingSignUpInfo;
        if (info is null)
        {
            // 비정상 진입(직접 라우팅 등) 대비 안전 fallback.
            Name = "—";
            Email = "—";
            DepartmentName = "—";
            SubmittedAtDisplay = "—";
            return;
        }

        Name = string.IsNullOrWhiteSpace(info.Name) ? "—" : info.Name;
        Email = string.IsNullOrWhiteSpace(info.Email) ? "—" : info.Email;
        DepartmentName = string.IsNullOrWhiteSpace(info.DepartmentName) ? "—" : info.DepartmentName;
        SubmittedAtDisplay = info.SubmittedAt.LocalDateTime.ToString("yyyy-MM-dd HH:mm");

        // 사용한 정보는 즉시 비워서 다른 화면이 우발적으로 재사용하지 않도록 한다.
        Session.PendingSignUpInfo = null;
    }

    private void GoToLogin()
    {
        _navigationService.NavigateTo<LoginViewModel>(clearHistory: true);
    }
}
