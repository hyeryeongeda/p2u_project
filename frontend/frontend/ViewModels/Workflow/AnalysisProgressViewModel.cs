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

    public string Title => "Analysis Progress";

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
            Session.StatusMessage = "No drawing file is selected. Go back to upload first.";
            Session.ErrorMessage = "Selected drawing file is missing.";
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
            Session.ErrorMessage = "Selected drawing file is missing.";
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
        Session.StatusMessage = "Analysis started.";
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
            Session.StatusMessage = "Analysis completed. Opening the automatic result view.";
            Session.ConfirmationMessage = $"{analysisResult.ReviewIssues.Count} review issues were generated.";
            Session.HasUnsavedChanges = true;
            navigateToResult = analysisResult.DiagramScene is not null;
        }
        catch (OperationCanceledException)
        {
            Session.StatusMessage = "Analysis was canceled. Returning to upload.";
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
            Session.StatusMessage = "Analysis failed. Retry the request or go back to upload.";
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
