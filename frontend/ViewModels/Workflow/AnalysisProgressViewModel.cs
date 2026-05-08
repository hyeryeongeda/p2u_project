using System;
using System.Collections.Generic;
using System.ComponentModel;
using System.IO;
using System.Threading;
using System.Threading.Tasks;
using System.Windows.Input;
using frontend.Core;
using frontend.Models;
using frontend.Services.Analysis;
using frontend.Services.Api;
using frontend.Services.Navigation;
using frontend.State;
using frontend.ViewModels.Shell;

namespace frontend.ViewModels.Workflow;

public class AnalysisProgressViewModel : ViewModelBase
{
    private readonly INavigationService _navigationService;
    private readonly IAnalysisService _analysisService;
    private readonly AsyncRelayCommand _retryCommand;
    private readonly RelayCommand _cancelCommand;
    private readonly RelayCommand _viewResultCommand;
    private readonly RelayCommand _backgroundRunCommand;
    private readonly RelayCommand _dashboardCommand;
    private readonly RelayCommand _newDrawingCommand;
    private CancellationTokenSource? _analysisCancellationTokenSource;
    private bool _hasAttemptedInitialStart;
    private bool _isLeavingProgressView;
    private bool _isDisposed;

    public AnalysisProgressViewModel(
        AppSession session,
        INavigationService navigationService,
        IAnalysisService analysisService,
        IAuthTokenProvider authTokenProvider)
        : base(session)
    {
        _navigationService = navigationService;
        _analysisService = analysisService;

        UserMenu = new UserMenuContext(session, navigationService, authTokenProvider);

        _retryCommand = new AsyncRelayCommand(RunAnalysisAsync, () => Session.SelectedDrawingFile is not null && !Session.IsAnalyzing);
        _cancelCommand = new RelayCommand(CancelAnalysis, () => Session.IsAnalyzing);
        _viewResultCommand = new RelayCommand(OpenResultReview, () => CanOpenResultReview);
        _backgroundRunCommand = new RelayCommand(RunInBackground, () => Session.IsAnalyzing);
        _dashboardCommand = new RelayCommand(ReturnToDashboard);
        _newDrawingCommand = new RelayCommand(OpenNewDrawing);

        RetryCommand = _retryCommand;
        CancelCommand = _cancelCommand;
        ViewResultCommand = _viewResultCommand;
        BackgroundRunCommand = _backgroundRunCommand;
        DashboardCommand = _dashboardCommand;
        NewDrawingCommand = _newDrawingCommand;
    }

    /// <summary>상단 공유 헤더(AppHeaderView) 가 바인딩할 사용자 메뉴 컨텍스트.</summary>
    public UserMenuContext UserMenu { get; }

    public string TopStatusText => $"{DocumentDisplayName} {ResolveTopStatusTitle(CurrentStage)}";

    /// <summary>페이지 타이틀: "[도면명] 처리 중" (완료/실패 상태에서는 적절히 변경).</summary>
    public string HeaderTitle => CurrentStage switch
    {
        AnalysisProgressStage.Completed => $"{DocumentDisplayName} 분석 완료",
        AnalysisProgressStage.Failed => $"{DocumentDisplayName} 분석 실패",
        AnalysisProgressStage.Unknown => HasError
            ? $"{DocumentDisplayName} 상태 확인 필요"
            : $"{DocumentDisplayName} 처리 중",
        _ => $"{DocumentDisplayName} 처리 중"
    };

    // HeaderDescription 은 화면에서 제거됨(중복 설명 정리). 호환을 위해 빈 문자열 반환.
    public string HeaderDescription => string.Empty;

    public string DocumentDisplayName => Session.SelectedDrawingFile is null
        ? "도면"
        : Path.GetFileNameWithoutExtension(Session.SelectedDrawingFile.FileName);

    public int AnalysisProgress => Session.AnalysisProgress;

    public bool IsProgressIndeterminate => Session.IsAnalysisProgressIndeterminate;

    public AnalysisProgressStage CurrentStage => Session.AnalysisStage;

    public string ProgressPercentText => HasCompletedAnalysis
        ? "100%"
        : HasError
            ? "오류"
            : IsProgressIndeterminate
                ? "..."
                : $"{AnalysisProgress}%";

    public string ProgressStageText => ResolveStageTitle(CurrentStage);

    /// <summary>
    /// "파싱 → 심볼 인식 → 토폴로지 → UI 생성" 4단계 브레드크럼의 각 단계 상태.
    /// AnalysisProgressStage 를 4개 단계의 done/active/pending 상태로 매핑.
    /// </summary>
    public BreadcrumbStepState ParsingStepState => ResolveStepState(0, CurrentStage, HasError);
    public BreadcrumbStepState SymbolStepState => ResolveStepState(1, CurrentStage, HasError);
    public BreadcrumbStepState TopologyStepState => ResolveStepState(2, CurrentStage, HasError);
    public BreadcrumbStepState UiStepState => ResolveStepState(3, CurrentStage, HasError);

    public string ProgressDetailsText => HasCompletedAnalysis
        ? "결과를 불러왔습니다. 검토 화면으로 이동할 수 있습니다."
        : HasError
            ? "오류 내용을 확인한 뒤 다시 시도해 주세요."
            : StatusMessage;

    public string StatusMessage => Session.StatusMessage;

    public string ErrorMessage => Session.ErrorMessage;

    public bool HasError => !string.IsNullOrWhiteSpace(Session.ErrorMessage);

    public bool IsAnalyzing => Session.IsAnalyzing;

    public bool HasCompletedAnalysis => Session.AnalysisResult is not null && !Session.IsAnalyzing;

    public bool CanRetryAnalysis => Session.SelectedDrawingFile is not null && !Session.IsAnalyzing;

    public string FailureRecoveryMessage => CanRetryAnalysis
        ? "같은 파일을 다시 업로드해 분석을 재요청하거나, 문제가 반복되면 새 도면을 업로드해 주세요."
        : "다시 업로드 후 분석을 진행해 주세요.";

    private bool CanOpenResultReview => !Session.IsAnalyzing && HasDisplayableResult(Session.AnalysisResult);

    public ICommand RetryCommand { get; }

    public ICommand CancelCommand { get; }

    public ICommand ViewResultCommand { get; }

    public ICommand BackgroundRunCommand { get; }

    public ICommand DashboardCommand { get; }

    public ICommand NewDrawingCommand { get; }

    public override void OnNavigatedTo()
    {
        Session.CurrentStep = WorkflowStep.AnalysisProgress;

        if (Session.SelectedDrawingFile is null)
        {
            SetErrorState(
                AnalysisProgressStage.Unknown,
                "선택된 도면 파일이 없습니다. 업로드 화면으로 돌아가 주세요.",
                "선택된 도면 파일이 없습니다.");
            return;
        }

        if (Session.AnalysisResult is null)
        {
            Session.AutoOpenResultWhenReady = true;
        }

        if (!Session.IsAnalyzing && Session.AnalysisResult is null && !HasError)
        {
            SetProgressState(
                AnalysisProgressStage.Preparing,
                "분석 진행 화면을 준비하는 중입니다...",
                0,
                true);
        }
    }

    public async Task EnsureAnalysisStartedAsync()
    {
        if (_hasAttemptedInitialStart
            || Session.SelectedDrawingFile is null
            || Session.AnalysisResult is not null
            || Session.IsAnalyzing)
        {
            return;
        }

        _hasAttemptedInitialStart = true;
        await _retryCommand.ExecuteAsync();
    }

    protected override void OnSessionPropertyChanged(object? sender, PropertyChangedEventArgs e)
    {
        if (e.PropertyName is nameof(AppSession.AnalysisProgress)
            or nameof(AppSession.IsAnalysisProgressIndeterminate)
            or nameof(AppSession.AnalysisStage)
            or nameof(AppSession.StatusMessage)
            or nameof(AppSession.ErrorMessage)
            or nameof(AppSession.IsAnalyzing)
            or nameof(AppSession.AnalysisResult)
            or nameof(AppSession.SelectedDrawingFile))
        {
            RaiseViewState();
        }
    }

    private async Task RunAnalysisAsync()
    {
        if (Session.SelectedDrawingFile is null || Session.IsAnalyzing)
        {
            return;
        }

        bool navigateToResult = false;

        _isLeavingProgressView = false;
        _analysisCancellationTokenSource?.Cancel();
        _analysisCancellationTokenSource?.Dispose();
        _analysisCancellationTokenSource = new CancellationTokenSource();

        bool simulateFailure = Session.SimulateNextAnalysisFailure;
        Session.SimulateNextAnalysisFailure = false;
        Session.ResetResults();
        Session.CurrentStep = WorkflowStep.AnalysisProgress;
        Session.IsAnalyzing = true;
        SetProgressState(
            AnalysisProgressStage.Uploading,
            "도면 파일을 업로드하는 중입니다...",
            0,
            true);
        Session.ErrorMessage = string.Empty;
        Session.ConfirmationMessage = string.Empty;

        try
        {
            AnalysisResult analysisResult = await _analysisService.AnalyzeAsync(
                Session.SelectedDrawingFile,
                UpdateProgress,
                simulateFailure,
                _analysisCancellationTokenSource.Token);

            if (_isDisposed || _isLeavingProgressView)
            {
                return;
            }

            Session.AnalysisResult = analysisResult;
            ApplyProgressUpdate(new AnalysisProgressUpdate(
                AnalysisProgressStage.Completed,
                100,
                "분석이 완료되었습니다.",
                false));
            Session.ConfirmationMessage = $"{analysisResult.ReviewIssues.Count}개의 검토 항목이 준비되었습니다.";
            Session.HasUnsavedChanges = true;
            navigateToResult = Session.AutoOpenResultWhenReady && HasDisplayableResult(analysisResult);
        }
        catch (OperationCanceledException)
        {
            if (_isDisposed || _isLeavingProgressView)
            {
                Session.ErrorMessage = string.Empty;
                return;
            }

            SetProgressState(
                AnalysisProgressStage.Preparing,
                "분석이 취소되었습니다. 업로드 화면으로 돌아갑니다.",
                Session.AnalysisProgress,
                false);
            Session.ErrorMessage = string.Empty;
            Session.CurrentStep = WorkflowStep.Upload;

            if (_navigationService.CanGoBack)
            {
                _navigationService.GoBack();
            }
            else
            {
                _navigationService.NavigateTo<UploadViewModel>();
            }
        }
        catch (Exception ex) when (IsResultAvailabilityFailure(ex))
        {
            SetErrorState(
                AnalysisProgressStage.Unknown,
                "분석 결과를 아직 확인하지 못했습니다. 잠시 후 다시 시도하거나 결과 목록에서 다시 열어 주세요.",
                BuildAnalysisFailureMessage(ex),
                Math.Max(Session.AnalysisProgress, 90));
        }
        catch (Exception ex) when (IsStatusCheckFailure(ex))
        {
            SetErrorState(
                AnalysisProgressStage.Unknown,
                "분석 상태 확인을 완료하지 못했습니다. 잠시 후 다시 시도해 주세요.",
                BuildAnalysisFailureMessage(ex),
                Session.AnalysisProgress);
        }
        catch (Exception ex)
        {
            SetErrorState(
                AnalysisProgressStage.Failed,
                "분석에 실패했습니다. 다시 시도하거나 업로드 화면으로 돌아가 주세요.",
                BuildAnalysisFailureMessage(ex));
        }
        finally
        {
            Session.IsAnalyzing = false;
            _analysisCancellationTokenSource?.Dispose();
            _analysisCancellationTokenSource = null;
            RaiseCommandState();
        }

        if (navigateToResult && Session.AnalysisResult is not null)
        {
            OpenResultReview();
        }
    }

    public override void OnNavigatedFrom()
    {
        if (Session.IsAnalyzing)
        {
            CancelAnalysisForNavigation();
        }
    }

    private void UpdateProgress(AnalysisProgressUpdate update)
    {
        if (_isDisposed || _isLeavingProgressView)
        {
            return;
        }

        ApplyProgressUpdate(update);
    }

    private void ApplyProgressUpdate(AnalysisProgressUpdate update)
    {
        Session.AnalysisProgress = update.Progress;
        Session.AnalysisStage = update.Stage;
        Session.IsAnalysisProgressIndeterminate = update.IsIndeterminate;
        Session.StatusMessage = update.Message;
    }

    private void SetProgressState(
        AnalysisProgressStage stage,
        string message,
        int progress,
        bool isIndeterminate)
    {
        ApplyProgressUpdate(new AnalysisProgressUpdate(stage, progress, message, isIndeterminate));
    }

    private void SetErrorState(
        AnalysisProgressStage stage,
        string statusMessage,
        string errorMessage,
        int progress = 0)
    {
        ApplyProgressUpdate(new AnalysisProgressUpdate(stage, progress, statusMessage, false));
        Session.ErrorMessage = errorMessage;
    }

    private void CancelAnalysis()
    {
        Session.AutoOpenResultWhenReady = false;
        CancelActiveAnalysis();
    }

    private void OpenResultReview()
    {
        if (!CanOpenResultReview)
        {
            return;
        }

        Session.CurrentStep = WorkflowStep.ResultReview;
        _navigationService.NavigateTo<ResultReviewViewModel>();
    }

    private void RunInBackground()
    {
        CancelAnalysisForNavigation();
        Session.AutoOpenResultWhenReady = false;
        Session.StatusMessage = "분석 진행 상태 확인을 중단하고 대시보드로 이동합니다.";
        _navigationService.NavigateTo<HomeViewModel>(clearHistory: true);
    }

    private void ReturnToDashboard()
    {
        if (Session.IsAnalyzing)
        {
            CancelAnalysisForNavigation();
            Session.AutoOpenResultWhenReady = false;
            Session.StatusMessage = "분석 진행 상태 확인을 중단하고 대시보드로 이동합니다.";
        }

        _navigationService.NavigateTo<HomeViewModel>(clearHistory: true);
    }

    private void OpenNewDrawing()
    {
        if (Session.IsAnalyzing)
        {
            CancelAnalysisForNavigation();
            Session.AutoOpenResultWhenReady = false;
            Session.StatusMessage = "분석 진행 상태 확인을 중단하고 새 도면 업로드로 이동합니다.";
        }

        _navigationService.NavigateTo<UploadViewModel>();
    }

    protected override void DisposeCore()
    {
        _isDisposed = true;
        CancelAnalysisForNavigation();
        base.DisposeCore();
    }

    private void CancelAnalysisForNavigation()
    {
        _isLeavingProgressView = true;
        Session.AutoOpenResultWhenReady = false;
        CancelActiveAnalysis();
    }

    private void CancelActiveAnalysis()
    {
        try
        {
            _analysisCancellationTokenSource?.Cancel();
        }
        catch (ObjectDisposedException)
        {
        }
    }

    private void RaiseViewState()
    {
        OnPropertyChanged(nameof(TopStatusText));
        OnPropertyChanged(nameof(HeaderTitle));
        OnPropertyChanged(nameof(HeaderDescription));
        OnPropertyChanged(nameof(DocumentDisplayName));
        OnPropertyChanged(nameof(AnalysisProgress));
        OnPropertyChanged(nameof(IsProgressIndeterminate));
        OnPropertyChanged(nameof(CurrentStage));
        OnPropertyChanged(nameof(ProgressPercentText));
        OnPropertyChanged(nameof(ProgressStageText));
        OnPropertyChanged(nameof(ParsingStepState));
        OnPropertyChanged(nameof(SymbolStepState));
        OnPropertyChanged(nameof(TopologyStepState));
        OnPropertyChanged(nameof(UiStepState));
        OnPropertyChanged(nameof(ProgressDetailsText));
        OnPropertyChanged(nameof(StatusMessage));
        OnPropertyChanged(nameof(ErrorMessage));
        OnPropertyChanged(nameof(HasError));
        OnPropertyChanged(nameof(IsAnalyzing));
        OnPropertyChanged(nameof(HasCompletedAnalysis));
        OnPropertyChanged(nameof(CanRetryAnalysis));
        OnPropertyChanged(nameof(FailureRecoveryMessage));
        RaiseCommandState();
    }

    private void RaiseCommandState()
    {
        _retryCommand.RaiseCanExecuteChanged();
        _cancelCommand.RaiseCanExecuteChanged();
        _viewResultCommand.RaiseCanExecuteChanged();
        _backgroundRunCommand.RaiseCanExecuteChanged();
        _dashboardCommand.RaiseCanExecuteChanged();
        _newDrawingCommand.RaiseCanExecuteChanged();
    }

    private static string ResolveTopStatusTitle(AnalysisProgressStage stage)
    {
        return stage switch
        {
            AnalysisProgressStage.Unknown => "분석 상태 확인 중",
            AnalysisProgressStage.Preparing => "준비 중",
            AnalysisProgressStage.Uploading => "업로드 중",
            AnalysisProgressStage.RequestingAnalysis => "분석 요청 중",
            AnalysisProgressStage.Analyzing => "AI 분석 중",
            AnalysisProgressStage.LoadingResult => "결과 조회 중",
            AnalysisProgressStage.Completed => "분석 완료",
            AnalysisProgressStage.Failed => "분석 실패",
            _ => "처리 중"
        };
    }

    private static string BuildAnalysisFailureMessage(Exception exception)
    {
        string message = exception.Message?.Trim() ?? string.Empty;
        if (string.IsNullOrWhiteSpace(message))
        {
            return "분석 처리 중 오류가 발생했습니다. 다시 시도해 주세요.";
        }

        if (message.Contains(" at ", StringComparison.Ordinal)
            || message.Contains("Exception:", StringComparison.OrdinalIgnoreCase)
            || message.Contains("Traceback", StringComparison.OrdinalIgnoreCase))
        {
            return "분석 처리 중 오류가 발생했습니다. 다시 시도해 주세요.";
        }

        return message;
    }

    private static bool IsResultAvailabilityFailure(Exception exception)
    {
        string message = exception.Message ?? string.Empty;

        return message.Contains("RESULT_NOT_READY", StringComparison.OrdinalIgnoreCase)
            || message.Contains("ResultNotReady", StringComparison.OrdinalIgnoreCase)
            || message.Contains("result_not_ready", StringComparison.OrdinalIgnoreCase)
            || message.Contains("not ready", StringComparison.OrdinalIgnoreCase)
            || message.Contains("not_ready", StringComparison.OrdinalIgnoreCase)
            || message.Contains("분석 결과가 아직 준비", StringComparison.OrdinalIgnoreCase)
            || message.Contains("결과가 아직 준비", StringComparison.OrdinalIgnoreCase);
    }

    private static bool IsStatusCheckFailure(Exception exception)
    {
        if (exception is TimeoutException)
        {
            return true;
        }

        string message = exception.Message ?? string.Empty;
        return message.Contains("분석 상태", StringComparison.OrdinalIgnoreCase)
            && (message.Contains("확인할 수 없습니다", StringComparison.OrdinalIgnoreCase)
                || message.Contains("초과", StringComparison.OrdinalIgnoreCase));
    }

    private static string ResolveStageTitle(AnalysisProgressStage stage)
    {
        return stage switch
        {
            AnalysisProgressStage.Unknown => "분석 상태 확인 중",
            AnalysisProgressStage.Preparing => "준비 중",
            AnalysisProgressStage.Uploading => "업로드 중",
            AnalysisProgressStage.RequestingAnalysis => "분석 요청 중",
            AnalysisProgressStage.Analyzing => "AI 분석 중",
            AnalysisProgressStage.LoadingResult => "결과 조회 중",
            AnalysisProgressStage.Completed => "분석 결과 준비 완료",
            AnalysisProgressStage.Failed => "재시도가 필요합니다.",
            _ => "처리 중"
        };
    }

    private static bool HasDisplayableResult(AnalysisResult? result)
    {
        return result is not null;
    }

    /// <summary>
    /// 와이어프레임의 4단계 브레드크럼 (파싱 / 심볼 인식 / 토폴로지 / UI 생성) 매핑.
    /// 각 단계의 활성 시점을 AnalysisProgressStage 에 대해 0~3 인덱스로 정의한다.
    /// </summary>
    private static BreadcrumbStepState ResolveStepState(int stepIndex, AnalysisProgressStage stage, bool hasError)
    {
        if (hasError || stage == AnalysisProgressStage.Failed || stage == AnalysisProgressStage.Unknown)
        {
            return BreadcrumbStepState.Pending;
        }

        // stage 별 "현재 활성 단계" 인덱스를 결정.
        int activeIndex = stage switch
        {
            AnalysisProgressStage.Preparing or AnalysisProgressStage.Uploading => 0,           // 파싱
            AnalysisProgressStage.RequestingAnalysis or AnalysisProgressStage.Analyzing => 1,  // 심볼 인식
            AnalysisProgressStage.LoadingResult => 2,                                          // 토폴로지
            AnalysisProgressStage.Completed => 4,                                              // 모두 완료
            _ => -1
        };

        if (activeIndex < 0)
        {
            return BreadcrumbStepState.Pending;
        }

        if (stepIndex < activeIndex)
        {
            return BreadcrumbStepState.Done;
        }

        if (stepIndex == activeIndex)
        {
            return BreadcrumbStepState.Active;
        }

        return BreadcrumbStepState.Pending;
    }
}

/// <summary>
/// 진행 상세 화면 브레드크럼의 단계 상태.
/// XAML 의 DataTrigger 에서 바로 비교할 수 있도록 enum 으로 노출.
/// </summary>
public enum BreadcrumbStepState
{
    Pending,
    Active,
    Done
}
