using System;
using System.Collections.Generic;
using System.ComponentModel;
using System.Globalization;
using System.Linq;
using System.Windows.Input;
using frontend.Core;
using frontend.Models;
using frontend.Services.Navigation;
using frontend.State;

namespace frontend.ViewModels.Workflow;

public class ResultReviewViewModel : ViewModelBase
{
    private readonly INavigationService _navigationService;
    private ReviewIssue? _selectedIssue;

    public ResultReviewViewModel(AppSession session, INavigationService navigationService)
        : base(session)
    {
        _navigationService = navigationService;
        NavigateToSaveCommand = new RelayCommand(OpenSaveResult, () => Session.AnalysisResult is not null);
        BackCommand = new RelayCommand(GoBack);
    }

    public string Summary => Session.AnalysisResult?.Summary ?? "검토할 분석 결과가 없습니다.";

    public IReadOnlyList<ReviewIssue> ReviewIssues => Session.AnalysisResult?.ReviewIssues ?? Array.Empty<ReviewIssue>();

    public IReadOnlyList<string> ExtractedObjects => Session.AnalysisResult?.ExtractedObjects ?? Array.Empty<string>();

    public IReadOnlyList<string> Connections => Session.AnalysisResult?.Connections ?? Array.Empty<string>();

    public IReadOnlyList<AnalysisElement> Symbols => Session.AnalysisResult?.Symbols ?? Array.Empty<AnalysisElement>();

    public IReadOnlyList<AnalysisElement> Pipes => Session.AnalysisResult?.Pipes ?? Array.Empty<AnalysisElement>();

    public IReadOnlyList<AnalysisElement> Equipment => Session.AnalysisResult?.Equipment ?? Array.Empty<AnalysisElement>();

    public string ConfidenceLabel => Session.AnalysisResult?.Confidence is double confidence
        ? confidence.ToString("P0", CultureInfo.InvariantCulture)
        : "-";

    public IReadOnlyList<string> ReflectedElements => Session.AnalysisResult?.ReflectedElements ?? Array.Empty<string>();

    public string GeneratedDrawingSummary => Session.AnalysisResult?.GeneratedDrawingSummary ?? "생성 결과가 아직 없습니다.";

    public string VisualizationHint => Session.AnalysisResult?.VisualizationHint ?? "분석이 완료되면 생성 결과 시각화 확장 영역이 준비됩니다.";

    public string StatusMessage => Session.StatusMessage;

    public ReviewIssue? SelectedIssue
    {
        get => _selectedIssue;
        set => SetProperty(ref _selectedIssue, value);
    }

    public ICommand NavigateToSaveCommand { get; }

    public ICommand BackCommand { get; }

    public override void OnNavigatedTo()
    {
        Session.CurrentStep = WorkflowStep.ResultReview;

        if (Session.AnalysisResult is null)
        {
            Session.StatusMessage = "검토할 결과가 없습니다. 분석을 먼저 완료해주세요.";
            Session.ErrorMessage = "분석 결과가 존재하지 않습니다.";
            return;
        }

        Session.StatusMessage = "분석 결과를 검수하고 저장 단계로 이동할 수 있습니다.";
        Session.ErrorMessage = string.Empty;
        SelectedIssue ??= ReviewIssues.FirstOrDefault();
    }

    protected override void OnSessionPropertyChanged(object? sender, PropertyChangedEventArgs e)
    {
        if (e.PropertyName is nameof(AppSession.AnalysisResult))
        {
            OnPropertyChanged(nameof(Summary));
            OnPropertyChanged(nameof(ReviewIssues));
            OnPropertyChanged(nameof(ExtractedObjects));
            OnPropertyChanged(nameof(Connections));
            OnPropertyChanged(nameof(Symbols));
            OnPropertyChanged(nameof(Pipes));
            OnPropertyChanged(nameof(Equipment));
            OnPropertyChanged(nameof(ConfidenceLabel));
            OnPropertyChanged(nameof(ReflectedElements));
            OnPropertyChanged(nameof(GeneratedDrawingSummary));
            OnPropertyChanged(nameof(VisualizationHint));
            SelectedIssue = ReviewIssues.FirstOrDefault();
            ((RelayCommand)NavigateToSaveCommand).RaiseCanExecuteChanged();
        }

        if (e.PropertyName is nameof(AppSession.StatusMessage))
        {
            OnPropertyChanged(nameof(StatusMessage));
        }
    }

    private void OpenSaveResult()
    {
        if (Session.AnalysisResult is null)
        {
            return;
        }

        Session.CurrentStep = WorkflowStep.SaveResult;
        _navigationService.NavigateTo<SaveResultViewModel>();
    }

    private void GoBack()
    {
        if (_navigationService.CanGoBack)
        {
            _navigationService.GoBack();
            return;
        }

        _navigationService.NavigateTo<AnalysisProgressViewModel>();
    }
}
