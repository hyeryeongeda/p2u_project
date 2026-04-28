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
using frontend.Services.Navigation;
using frontend.State;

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

    public AnalysisProgressViewModel(
        AppSession session,
        INavigationService navigationService,
        IAnalysisService analysisService)
        : base(session)
    {
        _navigationService = navigationService;
        _analysisService = analysisService;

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

    public string TopStatusText => HasCompletedAnalysis
        ? $"{DocumentDisplayName} 분석 완료"
        : HasError
            ? $"{DocumentDisplayName} 분석 실패"
            : $"{DocumentDisplayName} 처리 중 · {AnalysisProgress}% · {EstimatedRemainingSeconds}초 남음";

    public string HeaderTitle => HasCompletedAnalysis
        ? $"{DocumentDisplayName} 자동 처리 완료"
        : HasError
            ? $"{DocumentDisplayName} 분석 재시도 필요"
            : $"{DocumentDisplayName} 자동 처리 중";

    public string HeaderDescription => HasCompletedAnalysis
        ? "분석 결과가 준비되었습니다. 결과 화면을 열어 바로 검토할 수 있습니다."
        : HasError
            ? "분석 중 문제가 발생했습니다. 다시 시도하거나 다른 작업 화면으로 이동할 수 있습니다."
            : "완료되면 자동으로 결과가 열립니다.\n이 화면을 닫거나 다른 작업을 하셔도 됩니다.";

    public string DocumentDisplayName => Session.SelectedDrawingFile is null
        ? "CDU-02 Rev.4"
        : Path.GetFileNameWithoutExtension(Session.SelectedDrawingFile.FileName);

    public int AnalysisProgress => Session.AnalysisProgress;

    public string ProgressPercentText => $"{AnalysisProgress}%";

    public string ProgressStageText => HasCompletedAnalysis
        ? "파싱 → 심볼 인식 → 토폴로지 → UI 생성 완료"
        : "파싱 → 심볼 인식 → 토폴로지 → UI 생성";

    public string ProgressDetailsText => HasCompletedAnalysis
        ? $"{Math.Max(1, Session.AnalysisResult?.ExtractedObjects.Count ?? 20)}개 객체 분석 완료"
        : HasError
            ? "오류 내용을 확인한 뒤 다시 시도해 주세요."
            : $"20개 객체 중 {EstimatedRecognizedCount}개 인식됨";

    public string StatusMessage => Session.StatusMessage;

    public string ErrorMessage => Session.ErrorMessage;

    public bool HasError => !string.IsNullOrWhiteSpace(Session.ErrorMessage);

    public bool IsAnalyzing => Session.IsAnalyzing;

    public bool HasCompletedAnalysis => Session.AnalysisResult is not null && !Session.IsAnalyzing;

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
            Session.StatusMessage = "선택된 도면 파일이 없습니다. 업로드 화면으로 돌아가 주세요.";
            Session.ErrorMessage = "선택된 도면 파일이 없습니다.";
            return;
        }

        if (Session.AnalysisResult is null)
        {
            Session.AutoOpenResultWhenReady = true;
        }

        if (!Session.IsAnalyzing && Session.AnalysisResult is null)
        {
            _ = RunAnalysisAsync();
        }
    }

    protected override void OnSessionPropertyChanged(object? sender, PropertyChangedEventArgs e)
    {
        if (e.PropertyName is nameof(AppSession.AnalysisProgress)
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
        if (Session.SelectedDrawingFile is null)
        {
            Session.ErrorMessage = "선택된 도면 파일이 없습니다.";
            return;
        }

        bool navigateToResult = false;

        _analysisCancellationTokenSource?.Cancel();
        _analysisCancellationTokenSource?.Dispose();
        _analysisCancellationTokenSource = new CancellationTokenSource();

        bool simulateFailure = Session.SimulateNextAnalysisFailure;
        Session.SimulateNextAnalysisFailure = false;
        Session.ResetResults();
        Session.CurrentStep = WorkflowStep.AnalysisProgress;
        Session.IsAnalyzing = true;
        Session.StatusMessage = "도면 분석을 시작합니다.";
        Session.ErrorMessage = string.Empty;
        Session.ConfirmationMessage = string.Empty;

        try
        {
            AnalysisResult analysisResult = await _analysisService.AnalyzeAsync(
                Session.SelectedDrawingFile,
                UpdateProgress,
                simulateFailure,
                _analysisCancellationTokenSource.Token);

            Session.AnalysisResult = analysisResult;
            Session.AnalysisProgress = 100;
            Session.StatusMessage = "분석이 완료되었습니다.";
            Session.ConfirmationMessage = $"{analysisResult.ReviewIssues.Count}개의 검토 이슈가 생성되었습니다.";
            Session.HasUnsavedChanges = true;
            navigateToResult = Session.AutoOpenResultWhenReady && HasDisplayableResult(analysisResult);
        }
        catch (OperationCanceledException)
        {
            Session.StatusMessage = "분석이 취소되었습니다. 업로드 화면으로 돌아갑니다.";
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
        catch (Exception ex)
        {
            Session.AnalysisProgress = 0;
            Session.StatusMessage = "분석 중 문제가 발생했습니다. 다시 시도하거나 업로드 화면으로 이동해 주세요.";
            Session.ErrorMessage = ex.Message;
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

    private void UpdateProgress(int progress, string message)
    {
        Session.AnalysisProgress = progress;
        Session.StatusMessage = message;
    }

    private void CancelAnalysis()
    {
        Session.AutoOpenResultWhenReady = false;
        _analysisCancellationTokenSource?.Cancel();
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
        Session.AutoOpenResultWhenReady = false;
        Session.StatusMessage = "처리는 계속됩니다. 대시보드에서 다른 작업을 이어갈 수 있습니다.";
        _navigationService.NavigateTo<HomeViewModel>(clearHistory: true);
    }

    private void ReturnToDashboard()
    {
        if (Session.IsAnalyzing)
        {
            Session.AutoOpenResultWhenReady = false;
            Session.StatusMessage = "처리는 계속됩니다. 대시보드에서 진행 상황을 다시 확인할 수 있습니다.";
        }

        _navigationService.NavigateTo<HomeViewModel>(clearHistory: true);
    }

    private void OpenNewDrawing()
    {
        if (Session.IsAnalyzing)
        {
            Session.AutoOpenResultWhenReady = false;
            Session.StatusMessage = "현재 작업은 계속 진행됩니다. 업로드 화면에서 다음 도면을 준비할 수 있습니다.";
        }

        _navigationService.NavigateTo<UploadViewModel>();
    }

    private void RaiseViewState()
    {
        OnPropertyChanged(nameof(TopStatusText));
        OnPropertyChanged(nameof(HeaderTitle));
        OnPropertyChanged(nameof(HeaderDescription));
        OnPropertyChanged(nameof(DocumentDisplayName));
        OnPropertyChanged(nameof(AnalysisProgress));
        OnPropertyChanged(nameof(ProgressPercentText));
        OnPropertyChanged(nameof(ProgressStageText));
        OnPropertyChanged(nameof(ProgressDetailsText));
        OnPropertyChanged(nameof(StatusMessage));
        OnPropertyChanged(nameof(ErrorMessage));
        OnPropertyChanged(nameof(HasError));
        OnPropertyChanged(nameof(IsAnalyzing));
        OnPropertyChanged(nameof(HasCompletedAnalysis));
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

    private int EstimatedRemainingSeconds => Math.Max(3, (int)Math.Ceiling((100 - AnalysisProgress) * 0.3));

    private int EstimatedRecognizedCount => Math.Min(20, Math.Max(1, 11 + (AnalysisProgress / 3)));

    private static bool HasDisplayableResult(AnalysisResult? result)
    {
        if (result is null)
        {
            return false;
        }

        return HasDisplayableDiagramScene(result)
            || HasDisplayableRecognizedObjects(result)
            || HasDisplayableRecognizedConnections(result)
            || HasDisplayableReviewIssues(result);
    }

    private static bool HasDisplayableDiagramScene(AnalysisResult result)
    {
        return result.DiagramScene is { } scene
            && (scene.Nodes.Count > 0
                || scene.Edges.Count > 0
                || scene.Panels.Count > 0
                || scene.Annotations.Count > 0);
    }

    private static bool HasDisplayableRecognizedObjects(AnalysisResult result)
    {
        return result.Symbols.Count > 0
            || result.Equipment.Count > 0
            || HasNonBlankValues(result.ExtractedObjects);
    }

    private static bool HasDisplayableRecognizedConnections(AnalysisResult result)
    {
        if (result.Document is { } document
            && (document.Connections.Count > 0 || document.Edges.Count > 0))
        {
            return true;
        }

        return result.Pipes.Count > 0
            || HasNonBlankValues(result.Connections);
    }

    private static bool HasDisplayableReviewIssues(AnalysisResult result)
    {
        foreach (ReviewIssue issue in result.ReviewIssues)
        {
            if (!string.IsNullOrWhiteSpace(issue.Title)
                || !string.IsNullOrWhiteSpace(issue.Severity)
                || !string.IsNullOrWhiteSpace(issue.Description))
            {
                return true;
            }
        }

        return false;
    }

    private static bool HasNonBlankValues(IReadOnlyList<string> values)
    {
        foreach (string value in values)
        {
            if (!string.IsNullOrWhiteSpace(value))
            {
                return true;
            }
        }

        return false;
    }
}
