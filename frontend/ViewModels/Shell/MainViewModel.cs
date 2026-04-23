using System.ComponentModel;
using System.IO;
using System.Windows.Input;
using frontend.Core;
using frontend.Services.Navigation;
using frontend.State;
using frontend.ViewModels.Auth;
using frontend.ViewModels.Workflow;

namespace frontend.ViewModels.Shell;

public class MainViewModel : ObservableObject
{
    private readonly INavigationService _navigationService;
    private readonly AppSession _session;
    private readonly RelayCommand _navigateAnalysisCommand;
    private readonly RelayCommand _navigateResultCommand;
    private readonly RelayCommand _goBackCommand;

    public MainViewModel(INavigationService navigationService, AppSession session)
    {
        _navigationService = navigationService;
        _session = session;

        _navigationService.PropertyChanged += OnNavigationServicePropertyChanged;
        _session.PropertyChanged += OnSessionPropertyChanged;

        NavigateHomeCommand = new RelayCommand(NavigateHome);
        NavigateUploadCommand = new RelayCommand(OpenUpload);
        _navigateAnalysisCommand = new RelayCommand(OpenAnalysis, () => CanNavigateToAnalysis);
        NavigateAnalysisCommand = _navigateAnalysisCommand;
        _navigateResultCommand = new RelayCommand(OpenResult, () => HasAnalysisResult);
        NavigateResultCommand = _navigateResultCommand;
        _goBackCommand = new RelayCommand(_navigationService.GoBack, () => _navigationService.CanGoBack);
        GoBackCommand = _goBackCommand;

        // 앱 첫 진입 라우팅 (S306-285).
        // - 세션이 이미 인증된 상태(사전 토큰 주입 등) 면 Home 으로 진입.
        // - 아니면 Login 으로. 이후 임의 경로에서 보호 화면 진입을 시도하더라도 NavigationService 의 가드가 Login 으로 돌려보낸다.
        if (_session.IsAuthenticated)
        {
            _navigationService.NavigateTo<HomeViewModel>(clearHistory: true);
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
        UploadViewModel => "P&ID AutoUI — 새 도면",
        AnalysisProgressViewModel => $"P&ID AutoUI — 처리 중{BuildFileTitleSuffix()}",
        ResultReviewViewModel => $"P&ID AutoUI — 생성된 UI{BuildFileTitleSuffix()}",
        SaveResultViewModel => $"P&ID AutoUI — 저장{BuildFileTitleSuffix()}",
        _ => "P&ID AutoUI"
    };

    public string SelectedFileSummary => _session.SelectedFileSummary;

    public string StatusMessage => _session.StatusMessage;

    public bool IsHomeSelected => CurrentViewModel is HomeViewModel;

    public bool IsUploadSelected => CurrentViewModel is UploadViewModel;

    public bool IsAnalysisSelected => CurrentViewModel is AnalysisProgressViewModel;

    public bool IsResultSelected => CurrentViewModel is ResultReviewViewModel or SaveResultViewModel;

    public bool CanNavigateToAnalysis => _session.SelectedDrawingFile is not null || _session.IsAnalyzing || _session.AnalysisResult is not null;

    public bool HasAnalysisResult => _session.AnalysisResult is not null;

    public bool HasPendingAnalysis => _session.IsAnalyzing;

    public int PendingAnalysisCount => _session.IsAnalyzing ? 1 : 0;

    public string PendingAnalysisCountText => PendingAnalysisCount.ToString();

    /// <summary>
    /// 인증(회원가입/로그인) 화면일 때 true.
    /// 셸 사이드바를 숨기고 콘텐츠를 풀블리드로 보여주는 데 사용.
    /// </summary>
    public bool IsAuthMode => CurrentViewModel is SignUpViewModel or LoginViewModel;

    /// <summary>
    /// 인증 화면이 아닐 때만 사이드바 표시.
    /// </summary>
    public bool IsShellVisible => !IsAuthMode;

    public ICommand NavigateHomeCommand { get; }

    public ICommand NavigateUploadCommand { get; }

    public ICommand NavigateAnalysisCommand { get; }

    public ICommand NavigateResultCommand { get; }

    public ICommand GoBackCommand { get; }

    private void NavigateHome()
    {
        if (_session.IsAnalyzing)
        {
            _session.AutoOpenResultWhenReady = false;
        }

        _navigationService.NavigateTo<HomeViewModel>(clearHistory: true);
    }

    private void OpenUpload()
    {
        if (_session.IsAnalyzing)
        {
            _session.AutoOpenResultWhenReady = false;
            _session.StatusMessage = "처리는 계속됩니다. 업로드 화면에서 다음 작업을 준비할 수 있습니다.";
            _navigationService.NavigateTo<UploadViewModel>();
            return;
        }

        if (_session.SelectedDrawingFile is null)
        {
            _session.BeginNewWorkflow();
        }
        else
        {
            _session.CurrentStep = WorkflowStep.Upload;
            _session.StatusMessage = "업로드 화면에서 파일을 확인하거나 교체할 수 있습니다.";
        }

        _navigationService.NavigateTo<UploadViewModel>();
    }

    private void OpenAnalysis()
    {
        if (!CanNavigateToAnalysis)
        {
            return;
        }

        _session.AutoOpenResultWhenReady = true;
        _navigationService.NavigateTo<AnalysisProgressViewModel>();
    }

    private void OpenResult()
    {
        if (_session.AnalysisResult is null)
        {
            return;
        }

        _session.CurrentStep = WorkflowStep.ResultReview;
        _navigationService.NavigateTo<ResultReviewViewModel>();
    }

    private void OnNavigationServicePropertyChanged(object? sender, PropertyChangedEventArgs e)
    {
        if (e.PropertyName is nameof(INavigationService.CurrentViewModel) or nameof(INavigationService.CanGoBack))
        {
            RaiseShellState();
        }
    }

    private void OnSessionPropertyChanged(object? sender, PropertyChangedEventArgs e)
    {
        if (e.PropertyName is nameof(AppSession.SelectedDrawingFile)
            or nameof(AppSession.SelectedFileSummary)
            or nameof(AppSession.StatusMessage)
            or nameof(AppSession.IsAnalyzing)
            or nameof(AppSession.AnalysisResult))
        {
            RaiseShellState();
        }
    }

    private void RaiseShellState()
    {
        OnPropertyChanged(nameof(CurrentViewModel));
        OnPropertyChanged(nameof(WindowTitle));
        OnPropertyChanged(nameof(SelectedFileSummary));
        OnPropertyChanged(nameof(StatusMessage));
        OnPropertyChanged(nameof(IsHomeSelected));
        OnPropertyChanged(nameof(IsUploadSelected));
        OnPropertyChanged(nameof(IsAnalysisSelected));
        OnPropertyChanged(nameof(IsResultSelected));
        OnPropertyChanged(nameof(CanNavigateToAnalysis));
        OnPropertyChanged(nameof(HasAnalysisResult));
        OnPropertyChanged(nameof(HasPendingAnalysis));
        OnPropertyChanged(nameof(PendingAnalysisCount));
        OnPropertyChanged(nameof(PendingAnalysisCountText));
        OnPropertyChanged(nameof(IsAuthMode));
        OnPropertyChanged(nameof(IsShellVisible));

        _navigateAnalysisCommand.RaiseCanExecuteChanged();
        _navigateResultCommand.RaiseCanExecuteChanged();
        _goBackCommand.RaiseCanExecuteChanged();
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
