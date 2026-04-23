using System;
using System.Collections.Generic;
using System.ComponentModel;
using System.Globalization;
using System.Linq;
using System.Windows.Input;
using frontend.Core;
using frontend.Models;
using frontend.Services.Analysis;
using frontend.Services.Navigation;
using frontend.State;
using frontend.ViewModels.Diagram;

namespace frontend.ViewModels.Workflow;

public class ResultReviewViewModel : ViewModelBase
{
    private readonly INavigationService _navigationService;
    private ReviewIssue? _selectedIssue;
    private DiagramRendererViewModel? _diagramRenderer;

    public ResultReviewViewModel(AppSession session, INavigationService navigationService)
        : base(session)
    {
        _navigationService = navigationService;
        NavigateToSaveCommand = new RelayCommand(OpenSaveResult, () => Session.AnalysisResult is not null);
        BackCommand = new RelayCommand(GoBack);
    }

    public string Summary => Session.AnalysisResult?.Summary ?? "No analysis result is available.";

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

    public string GeneratedDrawingSummary => Session.AnalysisResult?.GeneratedDrawingSummary ?? "No renderer summary is available yet.";

    public string VisualizationHint => Session.AnalysisResult?.VisualizationHint ?? "The automatic renderer is waiting for a scene graph.";

    public string StatusMessage => Session.StatusMessage;

    public DiagramRendererViewModel? DiagramRenderer
    {
        get => _diagramRenderer;
        private set => SetProperty(ref _diagramRenderer, value);
    }

    public bool HasDiagramRenderer => DiagramRenderer is not null;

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
            Session.StatusMessage = "No analysis result is available. Run analysis first.";
            Session.ErrorMessage = "Analysis result is missing.";
            RefreshDiagramRenderer();
            return;
        }

        RefreshDiagramRenderer();
        Session.StatusMessage = "The automatic result diagram is ready for review.";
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
            RefreshDiagramRenderer();
            OnPropertyChanged(nameof(HasDiagramRenderer));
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

    private void RefreshDiagramRenderer()
    {
        if (Session.AnalysisResult?.DiagramScene is { } scene)
        {
            RenderDiagnosticsLogger.LogRendererBinding("ResultReviewViewModel", scene);
            DiagramRenderer = new DiagramRendererViewModel(scene);
        }
        else
        {
            DiagramRenderer = null;
        }

        OnPropertyChanged(nameof(HasDiagramRenderer));
    }
}
