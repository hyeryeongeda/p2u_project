using System;
using System.Windows.Input;
using frontend.Core;

namespace frontend.ViewModels.Workflow;

public enum DashboardProjectStatus
{
    Completed,
    Processing,
    Draft
}

public sealed class DashboardProjectCardViewModel
{
    public DashboardProjectCardViewModel(
        string projectId,
        string title,
        DashboardProjectStatus status,
        string statusLabel,
        string targetViewName,
        string thumbnailText,
        string supportingText,
        string statusBackground,
        string statusForeground,
        int progressPercent,
        Action<DashboardProjectCardViewModel> openProject)
    {
        ProjectId = projectId;
        Title = title;
        Status = status;
        StatusLabel = statusLabel;
        TargetViewName = targetViewName;
        ThumbnailText = thumbnailText;
        SupportingText = supportingText;
        StatusBackground = statusBackground;
        StatusForeground = statusForeground;
        ProgressPercent = progressPercent;
        OpenCommand = new RelayCommand(() => openProject(this));
    }

    public string ProjectId { get; }

    public string Title { get; }

    public DashboardProjectStatus Status { get; }

    public string StatusLabel { get; }

    public string TargetViewName { get; }

    public string ThumbnailText { get; }

    public string SupportingText { get; }

    public string StatusBackground { get; }

    public string StatusForeground { get; }

    public int ProgressPercent { get; }

    public string ProgressLabel => ProgressPercent > 0
        ? $"{ProgressPercent}% ready"
        : "Waiting for input";

    public ICommand OpenCommand { get; }
}
