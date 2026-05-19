using System;
using System.ComponentModel;
using System.IO;
using System.Threading;
using System.Threading.Tasks;
using System.Windows;
using System.Windows.Input;
using frontend.Core;
using frontend.Models;
using frontend.Services.Analysis;
using frontend.Services.Api;
using frontend.Services.Navigation;
using frontend.Services.Notifications;
using frontend.State;
using frontend.ViewModels.Shell;

namespace frontend.ViewModels.Workflow;

/// <summary>
/// 분석 진행 화면 ViewModel.
///
/// 책임은 "관전" 으로 좁혔다. 실제 분석 작업과 큐는 <see cref="IAnalysisRunner"/> 가 소유하며,
/// 본 ViewModel 은
///   • AppSession 의 진행 상태(IsAnalyzing/AnalysisProgress/AnalysisStage/...) 를 화면 바인딩으로 노출하고
///   • "분석 취소" 버튼만 IAnalysisRunner.CancelCurrent 로 위임한다.
/// 화면을 떠나도 분석은 백그라운드에서 계속 진행되므로 OnNavigatedFrom 에서 분석을 취소하지 않는다.
/// </summary>
public class AnalysisProgressViewModel : ViewModelBase
{
    private readonly INavigationService _navigationService;
    private readonly IAnalysisRunner _analysisRunner;
    private readonly RelayCommand _retryCommand;
    private readonly RelayCommand _cancelCommand;
    private readonly RelayCommand _viewResultCommand;
    private readonly RelayCommand _dashboardCommand;
    private readonly RelayCommand _newDrawingCommand;
    private bool _isCancelingAnalysis;

    public AnalysisProgressViewModel(
        AppSession session,
        INavigationService navigationService,
        IAnalysisRunner analysisRunner,
        IAuthTokenProvider authTokenProvider,
        INotificationService notificationService)
        : base(session)
    {
        _navigationService = navigationService ?? throw new ArgumentNullException(nameof(navigationService));
        _analysisRunner = analysisRunner ?? throw new ArgumentNullException(nameof(analysisRunner));

        UserMenu = new UserMenuContext(session, navigationService, authTokenProvider, notificationService);

        _retryCommand = new RelayCommand(RetryAnalysis, () => CanRetryAnalysis);
        _cancelCommand = new RelayCommand(() => _ = CancelAnalysisAsync(), () => Session.Analysis.IsAnalyzing && !IsCancelingAnalysis);
        _viewResultCommand = new RelayCommand(OpenResultReview, () => CanOpenResultReview);
        _dashboardCommand = new RelayCommand(ReturnToDashboard);
        _newDrawingCommand = new RelayCommand(OpenNewDrawing);

        RetryCommand = _retryCommand;
        CancelCommand = _cancelCommand;
        ViewResultCommand = _viewResultCommand;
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

    /// <summary>화면 헤더에 노출할 도면명. 현재 분석 중인 항목 → 진행 중인 파일 → fallback 순으로 해석.</summary>
    public string DocumentDisplayName
    {
        get
        {
            string? itemTitle = Session.Workflow.CurrentDrawingItem?.Title;
            if (!string.IsNullOrWhiteSpace(itemTitle))
            {
                return itemTitle;
            }

            if (Session.Workflow.SelectedDrawingFile is not null)
            {
                return Path.GetFileNameWithoutExtension(Session.Workflow.SelectedDrawingFile.FileName);
            }

            return "도면";
        }
    }

    public int AnalysisProgress => Session.Analysis.AnalysisProgress;

    public bool IsProgressIndeterminate => Session.Analysis.IsAnalysisProgressIndeterminate;

    public AnalysisProgressStage CurrentStage => Session.Analysis.AnalysisStage;

    public string? CurrentProgressStep => Session.Analysis.AnalysisProgressStep;

    public string ProgressPercentText => HasCompletedAnalysis
        ? "100%"
        : HasError
            ? "오류"
            : IsProgressIndeterminate
                ? "..."
                : $"{AnalysisProgress}%";

    public string ProgressStageText => IsExistingProcessingResume
        ? "분석 진행 상태 확인 중"
        : AnalysisProgressStepMapper.ResolveDisplayText(CurrentProgressStep, CurrentStage);

    /// <summary>
    /// "파싱 → 인식 → 연결 관계 → 결과 생성" 4단계 브레드크럼의 각 단계 상태.
    /// backend progress_detail.step 을 우선 사용하고, 없으면 AnalysisProgressStage 로 fallback 한다.
    /// </summary>
    public BreadcrumbStepState ParsingStepState => ResolveStepState(0, CurrentProgressStep, CurrentStage, HasError);
    public BreadcrumbStepState SymbolStepState => ResolveStepState(1, CurrentProgressStep, CurrentStage, HasError);
    public BreadcrumbStepState TopologyStepState => ResolveStepState(2, CurrentProgressStep, CurrentStage, HasError);
    public BreadcrumbStepState UiStepState => ResolveStepState(3, CurrentProgressStep, CurrentStage, HasError);

    public string ProgressDetailsText => HasCompletedAnalysis
        ? "결과를 불러왔습니다. 검토 화면으로 이동할 수 있습니다."
        : HasError
            ? "오류 내용을 확인한 뒤 다시 시도해 주세요."
            : StatusMessage;

    public string StatusMessage => Session.Notifications.StatusMessage;

    public string ErrorMessage => Session.Notifications.ErrorMessage;

    public bool HasError => !string.IsNullOrWhiteSpace(Session.Notifications.ErrorMessage);

    public bool IsAnalyzing => Session.Analysis.IsAnalyzing;

    public bool IsCancelingAnalysis
    {
        get => _isCancelingAnalysis;
        private set
        {
            if (SetProperty(ref _isCancelingAnalysis, value))
            {
                RaiseCommandState();
            }
        }
    }

    public bool HasCompletedAnalysis => Session.Analysis.AnalysisResult is not null && !Session.Analysis.IsAnalyzing;

    public string FailureRecoveryMessage =>
        "분석이 실패했습니다. 같은 파일을 다시 업로드하거나 다른 도면을 올려 진행해 주세요.";

    private bool CanOpenResultReview => !Session.Analysis.IsAnalyzing && HasDisplayableResult(Session.Analysis.AnalysisResult);

    private bool CanRetryAnalysis => !Session.Analysis.IsAnalyzing
        && ((TryGetExistingServerDrawingId(out _) && DrawingStatusMapper.IsFailed(Session.Workflow.CurrentDrawingItem?.Status))
            || Session.Workflow.SelectedDrawingFile is not null);

    private bool IsExistingProcessingResume => Session.Workflow.CurrentDrawingItem is { } item
        && TryGetExistingServerDrawingId(out _)
        && ShouldResumeExistingDrawing(item)
        && Session.Analysis.AnalysisResult is null;

    public ICommand RetryCommand { get; }

    public ICommand CancelCommand { get; }

    public ICommand ViewResultCommand { get; }

    public ICommand DashboardCommand { get; }

    public ICommand NewDrawingCommand { get; }

    public override void OnNavigatedTo()
    {
        Session.Workflow.NavigateTo(WorkflowStep.AnalysisProgress);

        if (Session.Workflow.SelectedDrawingFile is null && Session.Workflow.CurrentDrawingItem is null)
        {
            // 진행 화면으로 진입했는데 추적할 분석이 없는 경우(예: 사용자가 직접 URL 비슷한 경로로 들어옴).
            SetErrorState(
                AnalysisProgressStage.Unknown,
                "추적할 분석이 없습니다. 업로드 화면으로 돌아가 주세요.",
                "선택된 도면이 없습니다.");
            return;
        }

        if (!Session.Analysis.IsAnalyzing
            && Session.Analysis.AnalysisResult is null
            && !HasError
            && Session.Workflow.CurrentDrawingItem is { } item
            && TryGetExistingServerDrawingId(out _)
            && ShouldResumeExistingDrawing(item))
        {
            bool started = _analysisRunner.ResumeExisting(item, requestRun: false);
            if (!started)
            {
                Session.Notifications.SetStatus("다른 분석이 진행 중입니다. 현재 작업이 끝난 뒤 다시 확인해 주세요.");
            }
        }
    }

    /// <summary>
    /// 진행 화면을 떠나도 백그라운드 분석은 계속 진행된다(이전 동작과 달리 본 메서드에서 분석을 취소하지 않는다).
    /// 명시적 취소는 사용자가 화면 내 "분석 취소" 버튼을 눌렀을 때만 발생한다.
    /// </summary>
    public override void OnNavigatedFrom()
    {
        // 의도적으로 비어 있음. 분석은 IAnalysisRunner 가 소유하므로 화면 라이프사이클과 무관하게 진행된다.
    }

    protected override void OnSessionPropertyChanged(object? sender, PropertyChangedEventArgs e)
    {
        if (e.PropertyName is nameof(AnalysisState.AnalysisProgress)
            or nameof(AnalysisState.IsAnalysisProgressIndeterminate)
            or nameof(AnalysisState.AnalysisStage)
            or nameof(AnalysisState.AnalysisProgressStep)
            or nameof(NotificationState.StatusMessage)
            or nameof(NotificationState.ErrorMessage)
            or nameof(AnalysisState.IsAnalyzing)
            or nameof(AnalysisState.AnalysisResult)
            or nameof(WorkflowState.CurrentDrawingItem)
            or nameof(WorkflowState.SelectedDrawingFile))
        {
            RaiseViewState();
        }
    }

    private async Task CancelAnalysisAsync()
    {
        if (IsCancelingAnalysis)
        {
            return;
        }

        MessageBoxResult confirmation = MessageBox.Show(
            "진행 중인 분석을 취소하시겠습니까?",
            "분석 취소",
            MessageBoxButton.OKCancel,
            MessageBoxImage.Warning);

        if (confirmation != MessageBoxResult.OK)
        {
            return;
        }

        bool hasServerDrawingId = TryGetExistingServerDrawingId(out string drawingId);
        RenderDiagnosticsLogger.LogAnalysisCancelTrace(
            "user-cancel",
            Session.Workflow.CurrentDrawingItem,
            AnalysisCancellationReason.UserRequest.ToString(),
            willCallServerCancel: hasServerDrawingId,
            serverCancelEndpoint: hasServerDrawingId ? $"POST /api/v1/drawings/{drawingId}/cancel" : "pending-server-id",
            willDeleteRow: false,
            note: hasServerDrawingId
                ? "CancelCommand cancels polling and the runner marks the server drawing as cancelled."
                : "CancelCommand cancels polling; server cancel will run if the upload response has already produced a server drawing id.");

        IsCancelingAnalysis = true;
        try
        {
            using CancellationTokenSource cts = new(TimeSpan.FromSeconds(20));
            await _analysisRunner.CancelCurrentAsync(AnalysisCancellationReason.UserRequest, cts.Token);
            _navigationService.NavigateTo<HomeViewModel>(clearHistory: true);
        }
        catch (Exception exception)
        {
            Session.Notifications.SetError(exception.Message);
        }
        finally
        {
            IsCancelingAnalysis = false;
        }
    }

    private void RetryAnalysis()
    {
        if (Session.Analysis.IsAnalyzing)
        {
            return;
        }

        if (Session.Workflow.CurrentDrawingItem is { } item
            && TryGetExistingServerDrawingId(out _)
            && DrawingStatusMapper.IsFailed(item.Status))
        {
            // omni/robust 제거 후 raster(특히 PDF) 입력을 받는 엔진이 없다. 과거 PDF 로
            // 분석돼 실패 상태로 남은 도면이 재시도되면 백엔드가 UnsupportedInputFormat(422)
            // 로 떨어뜨리며 사용자에겐 일반 "입력값이 올바르지 않습니다" 만 보이므로,
            // 진입 시점에 미리 차단하고 원인을 명시한다.
            if (!IsRetrySupportedInputFormat(item))
            {
                Session.Notifications.SetStatus(
                    "이 형식의 도면은 더 이상 재분석할 수 없습니다. DXF 또는 DWG 로 다시 업로드해 주세요.");
                return;
            }

            bool started = _analysisRunner.ResumeExisting(item, requestRun: true);
            if (!started)
            {
                Session.Notifications.SetStatus("다른 분석이 진행 중입니다. 현재 작업이 끝난 뒤 다시 시도해 주세요.");
            }
        }
    }

    private static bool IsRetrySupportedInputFormat(DrawingListItem item)
    {
        string normalized = NormalizeInputFormat(item.InputFormat);
        if (string.IsNullOrEmpty(normalized) && !string.IsNullOrWhiteSpace(item.FileName))
        {
            normalized = NormalizeInputFormat(Path.GetExtension(item.FileName));
        }
        if (string.IsNullOrEmpty(normalized))
        {
            // 형식이 비어 있으면 정책 판단을 백엔드에 위임 — 잘못된 차단을 피한다.
            return true;
        }
        return normalized is "dwg" or "dxf";
    }

    private static string NormalizeInputFormat(string? value)
        => (value ?? string.Empty).Trim().TrimStart('.').ToLowerInvariant();

    private void OpenResultReview()
    {
        if (!CanOpenResultReview)
        {
            return;
        }

        Session.Workflow.NavigateTo(WorkflowStep.ResultReview);
        _navigationService.NavigateTo<ResultReviewViewModel>();
    }

    private void ReturnToDashboard()
    {
        if (Session.Analysis.IsAnalyzing
            && Session.Workflow.CurrentDrawingItem is { } item
            && TryGetExistingServerDrawingId(out _)
            && ShouldResumeExistingDrawing(item))
        {
            RenderDiagnosticsLogger.LogAnalysisCancelTrace(
                "dashboard-back",
                item,
                AnalysisCancellationReason.UserNavigation.ToString(),
                willCallServerCancel: false,
                serverCancelEndpoint: "none",
                willDeleteRow: false,
                note: "Dashboard navigation cancels status polling only; server processing is expected to continue.");
            RenderDiagnosticsLogger.LogAnalysisLoopTrace(
                "dashboard-back",
                item,
                "navigation",
                requestRun: false,
                willCallUpload: false,
                willCallRun: false,
                willPollStatus: false,
                cancellationReason: AnalysisCancellationReason.UserNavigation.ToString(),
                latestServerStatus: item.Status,
                latestServerProgress: item.Progress,
                displayedProgress: Session.Analysis.AnalysisProgress,
                displayedStageText: Session.Analysis.AnalysisStage.ToString(),
                nextNavigationTarget: nameof(HomeViewModel));
            _analysisRunner.CancelCurrent(AnalysisCancellationReason.UserNavigation);
        }

        // 분석은 백그라운드에서 계속 실행된다. 단순히 대시보드로 이동.
        _navigationService.NavigateTo<HomeViewModel>(clearHistory: true);
    }

    private void OpenNewDrawing()
    {
        // 분석 중에도 새 도면 업로드가 가능하며, 시작 시 자동으로 큐에 들어간다.
        _navigationService.NavigateTo<UploadViewModel>();
    }

    private void SetErrorState(
        AnalysisProgressStage stage,
        string statusMessage,
        string errorMessage,
        int progress = 0)
    {
        Session.Analysis.ApplyDisplayState(stage, progress, indeterminate: false);
        Session.Notifications.SetStatus(statusMessage);
        Session.Notifications.SetError(errorMessage);
    }

    private void RaiseViewState()
    {
        OnPropertyChanged(nameof(TopStatusText));
        OnPropertyChanged(nameof(HeaderTitle));
        OnPropertyChanged(nameof(DocumentDisplayName));
        OnPropertyChanged(nameof(AnalysisProgress));
        OnPropertyChanged(nameof(IsProgressIndeterminate));
        OnPropertyChanged(nameof(CurrentStage));
        OnPropertyChanged(nameof(CurrentProgressStep));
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
        OnPropertyChanged(nameof(FailureRecoveryMessage));
        RaiseCommandState();
    }

    private void RaiseCommandState()
    {
        _retryCommand.RaiseCanExecuteChanged();
        _cancelCommand.RaiseCanExecuteChanged();
        _viewResultCommand.RaiseCanExecuteChanged();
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

    private static bool ShouldResumeExistingDrawing(DrawingListItem item)
    {
        return DrawingStatusMapper.IsProcessing(item.Status)
            || DrawingStatusMapper.IsUploaded(item.Status);
    }

    private bool TryGetExistingServerDrawingId(out string drawingId)
    {
        drawingId = string.Empty;
        string? candidate = Session.Workflow.CurrentDrawingItem?.Id;

        if (string.IsNullOrWhiteSpace(candidate)
            || candidate.StartsWith("local-", StringComparison.OrdinalIgnoreCase)
            || !Guid.TryParse(candidate, out _))
        {
            return false;
        }

        drawingId = candidate.Trim();
        return true;
    }

    /// <summary>
    /// 와이어프레임의 4단계 브레드크럼 (파싱 / 인식 / 연결 관계 / 결과 생성) 매핑.
    /// backend step 을 우선 사용하고 없으면 AnalysisProgressStage 에서 활성 인덱스를 정한다.
    /// </summary>
    private static BreadcrumbStepState ResolveStepState(
        int stepIndex,
        string? progressStep,
        AnalysisProgressStage stage,
        bool hasError)
    {
        if (hasError || stage == AnalysisProgressStage.Failed || stage == AnalysisProgressStage.Unknown)
        {
            return BreadcrumbStepState.Pending;
        }

        int activeIndex = AnalysisProgressStepMapper.ResolveBreadcrumbIndex(progressStep, stage);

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
