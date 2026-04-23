using System.Collections.Generic;
using System.ComponentModel;
using System.Windows.Input;
using frontend.Core;
using frontend.Models;
using frontend.Services.Analysis;
using frontend.Services.Navigation;
using frontend.State;

namespace frontend.ViewModels.Workflow;

public class HomeViewModel : ViewModelBase
{
    private readonly INavigationService _navigationService;

    public HomeViewModel(AppSession session, INavigationService navigationService)
        : base(session)
    {
        _navigationService = navigationService;
        StartNewWorkCommand = new RelayCommand(StartNewWork);
        Projects = CreateProjects();
    }

    public string Title => "Projects";

    public string Description => Session.IsAnalyzing
        ? "A drawing is still processing in the background. Open the processing card to return to the active run."
        : "Select a project card to continue from the right screen, or start a fresh drawing workflow.";

    public IReadOnlyList<DashboardProjectCardViewModel> Projects { get; }

    public ICommand StartNewWorkCommand { get; }

    public override void OnNavigatedTo()
    {
        Session.CurrentStep = WorkflowStep.Home;

        if (string.IsNullOrWhiteSpace(Session.StatusMessage))
        {
            Session.StatusMessage = "Select a project to continue, or start a new workflow.";
        }
    }

    protected override void OnSessionPropertyChanged(object? sender, PropertyChangedEventArgs e)
    {
        if (e.PropertyName is nameof(AppSession.IsAnalyzing))
        {
            OnPropertyChanged(nameof(Description));
        }
    }

    private IReadOnlyList<DashboardProjectCardViewModel> CreateProjects()
    {
        return
        [
            new DashboardProjectCardViewModel(
                projectId: "PRJ-117",
                title: "CDU-02 Rev.4",
                status: DashboardProjectStatus.Completed,
                statusLabel: "Completed",
                targetViewName: "ResultReviewView",
                thumbnailText: "Scene DTO sample",
                supportingText: "Open the result screen with the mock DiagramScene JSON sample and verify the renderer path.",
                statusBackground: "#4E63EE",
                statusForeground: "#FFFFFF",
                progressPercent: 100,
                openProject: OpenProject),
            new DashboardProjectCardViewModel(
                projectId: "PRJ-204",
                title: "Boiler Feed System",
                status: DashboardProjectStatus.Processing,
                statusLabel: "Processing",
                targetViewName: "AnalysisProgressView",
                thumbnailText: "Run in progress",
                supportingText: "Return to the processing screen and monitor the current analysis progress.",
                statusBackground: "#E8F3FF",
                statusForeground: "#1E6AC8",
                progressPercent: 64,
                openProject: OpenProject),
            new DashboardProjectCardViewModel(
                projectId: "PRJ-318",
                title: "Steam Distribution",
                status: DashboardProjectStatus.Draft,
                statusLabel: "Draft",
                targetViewName: "UploadView",
                thumbnailText: "No result yet",
                supportingText: "Open the new drawing flow and upload a source drawing for this project.",
                statusBackground: "#EEF1F6",
                statusForeground: "#44566C",
                progressPercent: 0,
                openProject: OpenProject),
            new DashboardProjectCardViewModel(
                projectId: "PRJ-412",
                title: "Utility Loop Retrofit",
                status: DashboardProjectStatus.Completed,
                statusLabel: "Completed",
                targetViewName: "ResultReviewView",
                thumbnailText: "Response DTO sample",
                supportingText: "Jump straight into the rendered result view using the mock DrawingResultResponse JSON sample.",
                statusBackground: "#4E63EE",
                statusForeground: "#FFFFFF",
                progressPercent: 100,
                openProject: OpenProject)
        ];
    }

    private void OpenProject(DashboardProjectCardViewModel project)
    {
        DrawingFile drawingFile = CreateDashboardDrawingFile(project);

        switch (project.Status)
        {
            case DashboardProjectStatus.Completed:
                OpenCompletedProject(project, drawingFile);
                break;
            case DashboardProjectStatus.Processing:
                OpenProcessingProject(project, drawingFile);
                break;
            case DashboardProjectStatus.Draft:
            default:
                OpenDraftProject(project);
                break;
        }
    }

    private void OpenCompletedProject(DashboardProjectCardViewModel project, DrawingFile drawingFile)
    {
        Session.SelectedDrawingFile = drawingFile;
        Session.ResetResults();
        Session.AnalysisProgress = 100;
        Session.AnalysisResult = MockAnalysisService.CreateMockResult(drawingFile, ResolveMockSceneName(project.ProjectId));
        Session.StatusMessage = $"{project.Title} is ready in the result renderer.";
        Session.ErrorMessage = string.Empty;
        Session.ConfirmationMessage = string.Empty;
        Session.AutoOpenResultWhenReady = false;
        Session.CurrentStep = WorkflowStep.ResultReview;

        _navigationService.NavigateTo<ResultReviewViewModel>();
    }

    private void OpenProcessingProject(DashboardProjectCardViewModel project, DrawingFile drawingFile)
    {
        Session.SelectedDrawingFile = drawingFile;
        Session.ResetResults();
        Session.AnalysisProgress = project.ProgressPercent;
        Session.IsAnalyzing = true;
        Session.StatusMessage = $"{project.Title} is still processing. Reopen the progress screen to follow the live run.";
        Session.ErrorMessage = string.Empty;
        Session.ConfirmationMessage = string.Empty;
        Session.AutoOpenResultWhenReady = false;
        Session.CurrentStep = WorkflowStep.AnalysisProgress;

        _navigationService.NavigateTo<AnalysisProgressViewModel>();
    }

    private void OpenDraftProject(DashboardProjectCardViewModel project)
    {
        Session.BeginNewWorkflow();
        Session.StatusMessage = $"{project.Title} is ready for a new drawing upload.";
        Session.CurrentStep = WorkflowStep.Upload;

        _navigationService.NavigateTo<UploadViewModel>();
    }

    private void StartNewWork()
    {
        Session.BeginNewWorkflow();
        _navigationService.NavigateTo<UploadViewModel>();
    }

    private static DrawingFile CreateDashboardDrawingFile(DashboardProjectCardViewModel project)
    {
        string fileName = project.Title.Replace("  ", " ").Trim();

        return new DrawingFile
        {
            FileName = $"{fileName}.dwg",
            FilePath = $@"C:\PIDAutoUI\Dashboard\{project.ProjectId}\{fileName}.dwg",
            Extension = ".dwg",
            FileSizeBytes = 3_145_728
        };
    }

    private static string? ResolveMockSceneName(string projectId)
    {
        return projectId switch
        {
            "PRJ-117" => "asset-fallback-scene",
            "PRJ-412" => "response-layout-showcase",
            _ => null
        };
    }
}
