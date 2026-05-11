using System.ComponentModel;
using System.IO;
using frontend.Core;
using frontend.Services.Navigation;
using frontend.State;
using frontend.ViewModels.Admin;
using frontend.ViewModels.Auth;
using frontend.ViewModels.Workflow;

namespace frontend.ViewModels.Shell;

/// <summary>
/// 셸(메인 윈도우)의 ViewModel.
/// 사이드바 제거 후 책임은 두 가지로 축소:
///  1) 첫 진입 라우팅(인증 상태에 따라 Home 또는 Login)
///  2) 현재 화면(<see cref="CurrentViewModel"/>) 과 윈도우 제목(<see cref="WindowTitle"/>) 노출
/// 추가 사이드바/네비게이션 UI 가 필요해지면 그때 다시 확장한다.
/// </summary>
public class MainViewModel : ObservableObject
{
    private readonly INavigationService _navigationService;
    private readonly AppSession _session;

    public MainViewModel(INavigationService navigationService, AppSession session)
    {
        _navigationService = navigationService;
        _session = session;

        _navigationService.PropertyChanged += OnNavigationServicePropertyChanged;
        _session.PropertyChanged += OnSessionPropertyChanged;

        // 앱 첫 진입 라우팅 (S306-285).
        // - 세션이 이미 인증된 상태(사전 토큰 주입 등) 면 권한(role) 에 따라 분기 진입한다.
        //     • ADMIN → 관리자 대시보드(회원가입 승인/구성원 관리 탭)
        //     • 그 외 → 기본 대시보드(도면 목록, HomeViewModel)
        // - 아니면 Login 으로. 이후 임의 경로에서 보호 화면 진입을 시도하더라도
        //   NavigationService 의 가드가 Login 으로 돌려보낸다.
        if (_session.IsAuthenticated)
        {
            if (UserRolePolicy.IsAdmin(_session.CurrentUserRole))
            {
                _navigationService.NavigateTo<AdminDashboardViewModel>(clearHistory: true);
            }
            else
            {
                _navigationService.NavigateTo<HomeViewModel>(clearHistory: true);
            }
        }
        else
        {
            _navigationService.NavigateTo<LoginViewModel>(clearHistory: true);
        }
    }

    public ViewModelBase? CurrentViewModel => _navigationService.CurrentViewModel;

    public string WindowTitle => CurrentViewModel switch
    {
        HomeViewModel => "P&ID AutoUI — 대시보드",
        AdminDashboardViewModel => "P&ID AutoUI — 관리자 대시보드",
        UploadViewModel => "P&ID AutoUI — 새 도면",
        AnalysisProgressViewModel => $"P&ID AutoUI — 처리 중{BuildFileTitleSuffix()}",
        ResultReviewViewModel => $"P&ID AutoUI — 생성된 UI{BuildFileTitleSuffix()}",
        SaveResultViewModel => $"P&ID AutoUI — 저장{BuildFileTitleSuffix()}",
        _ => "P&ID AutoUI"
    };

    private void OnNavigationServicePropertyChanged(object? sender, PropertyChangedEventArgs e)
    {
        if (e.PropertyName == nameof(INavigationService.CurrentViewModel))
        {
            OnPropertyChanged(nameof(CurrentViewModel));
            OnPropertyChanged(nameof(WindowTitle));
        }
    }

    private void OnSessionPropertyChanged(object? sender, PropertyChangedEventArgs e)
    {
        // BuildFileTitleSuffix 가 선택된 도면 파일명에 의존하므로 변경 시 윈도우 제목만 다시 표시.
        if (e.PropertyName == nameof(AppSession.SelectedDrawingFile))
        {
            OnPropertyChanged(nameof(WindowTitle));
        }
    }

    private string BuildFileTitleSuffix()
    {
        if (_session.SelectedDrawingFile is null)
        {
            return string.Empty;
        }

        string drawingName = Path.GetFileNameWithoutExtension(_session.SelectedDrawingFile.FileName);
        return string.IsNullOrWhiteSpace(drawingName)
            ? string.Empty
            : $" : {drawingName}";
    }
}
