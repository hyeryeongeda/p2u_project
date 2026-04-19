using System;
using System.ComponentModel;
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
        RetryCommand = _retryCommand;
        CancelCommand = new RelayCommand(CancelAnalysis, () => Session.IsAnalyzing);
        ViewResultCommand = new RelayCommand(OpenResultReview, () => Session.AnalysisResult is not null && !Session.IsAnalyzing);
    }

    public string Title => "분석 진행";

    public int AnalysisProgress => Session.AnalysisProgress;

    public string StatusMessage => Session.StatusMessage;

    public string ErrorMessage => Session.ErrorMessage;

    public bool IsAnalyzing => Session.IsAnalyzing;

    public bool HasCompletedAnalysis => Session.AnalysisResult is not null && !Session.IsAnalyzing;

    public ICommand RetryCommand { get; }

    public ICommand CancelCommand { get; }

    public ICommand ViewResultCommand { get; }

    public override void OnNavigatedTo()
    {
        Session.CurrentStep = WorkflowStep.AnalysisProgress;

        if (Session.SelectedDrawingFile is null)
        {
            Session.StatusMessage = "분석할 파일이 없습니다. 업로드 화면으로 돌아가주세요.";
            Session.ErrorMessage = "선택된 도면 파일이 없습니다.";
            return;
        }

        if (!Session.IsAnalyzing && Session.AnalysisResult is null)
        {
            _ = RunAnalysisAsync();
        }
    }

    protected override void OnSessionPropertyChanged(object? sender, PropertyChangedEventArgs e)
    {
        if (e.PropertyName is nameof(AppSession.AnalysisProgress))
        {
            OnPropertyChanged(nameof(AnalysisProgress));
        }

        if (e.PropertyName is nameof(AppSession.StatusMessage))
        {
            OnPropertyChanged(nameof(StatusMessage));
        }

        if (e.PropertyName is nameof(AppSession.ErrorMessage))
        {
            OnPropertyChanged(nameof(ErrorMessage));
        }

        if (e.PropertyName is nameof(AppSession.IsAnalyzing) or nameof(AppSession.AnalysisResult))
        {
            OnPropertyChanged(nameof(IsAnalyzing));
            OnPropertyChanged(nameof(HasCompletedAnalysis));
            RaiseCommandState();
        }
    }

    private async Task RunAnalysisAsync()
    {
        if (Session.SelectedDrawingFile is null)
        {
            Session.ErrorMessage = "분석할 도면 파일이 없습니다.";
            return;
        }

        _analysisCancellationTokenSource?.Cancel();
        _analysisCancellationTokenSource?.Dispose();
        _analysisCancellationTokenSource = new CancellationTokenSource();

        bool simulateFailure = Session.SimulateNextAnalysisFailure;
        Session.SimulateNextAnalysisFailure = false;
        Session.ResetResults();
        Session.CurrentStep = WorkflowStep.AnalysisProgress;
        Session.IsAnalyzing = true;
        Session.StatusMessage = "분석을 시작합니다.";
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
            Session.StatusMessage = "분석이 완료되었습니다. 결과를 검수해주세요.";
            Session.ConfirmationMessage = $"{analysisResult.ReviewIssues.Count}개의 검수 필요 항목이 생성되었습니다.";
            Session.HasUnsavedChanges = true;
        }
        catch (OperationCanceledException)
        {
            Session.StatusMessage = "분석이 취소되었습니다. 업로드 단계로 돌아갑니다.";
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
            Session.StatusMessage = "분석에 실패했습니다. 재시도하거나 업로드 화면으로 돌아갈 수 있습니다.";
            Session.ErrorMessage = ex.Message;
        }
        finally
        {
            Session.IsAnalyzing = false;
            _analysisCancellationTokenSource?.Dispose();
            _analysisCancellationTokenSource = null;
            RaiseCommandState();
        }
    }

    private void UpdateProgress(int progress, string message)
    {
        Session.AnalysisProgress = progress;
        Session.StatusMessage = message;
    }

    private void CancelAnalysis()
    {
        _analysisCancellationTokenSource?.Cancel();
    }

    private void OpenResultReview()
    {
        if (Session.AnalysisResult is null)
        {
            return;
        }

        Session.CurrentStep = WorkflowStep.ResultReview;
        _navigationService.NavigateTo<ResultReviewViewModel>();
    }

    private void RaiseCommandState()
    {
        _retryCommand.RaiseCanExecuteChanged();
        ((RelayCommand)CancelCommand).RaiseCanExecuteChanged();
        ((RelayCommand)ViewResultCommand).RaiseCanExecuteChanged();
    }
}
