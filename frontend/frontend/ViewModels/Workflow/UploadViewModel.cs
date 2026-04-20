using System;
using System.ComponentModel;
using System.Windows.Input;
using frontend.Core;
using frontend.Models;
using frontend.Services.Dialog;
using frontend.Services.Navigation;
using frontend.State;

namespace frontend.ViewModels.Workflow;

public class UploadViewModel : ViewModelBase
{
    private static readonly string[] SupportedExtensions = [".pdf", ".dwg", ".dxf"];
    private readonly INavigationService _navigationService;
    private readonly IFileDialogService _fileDialogService;

    public UploadViewModel(
        AppSession session,
        INavigationService navigationService,
        IFileDialogService fileDialogService)
        : base(session)
    {
        _navigationService = navigationService;
        _fileDialogService = fileDialogService;

        SelectFileCommand = new RelayCommand(SelectFile);
        ReplaceFileCommand = new RelayCommand(SelectFile, () => HasSelectedFile);
        RemoveFileCommand = new RelayCommand(RemoveFile, () => HasSelectedFile);
        StartAnalysisCommand = new RelayCommand(StartAnalysis, () => CanStartAnalysis);
        BackCommand = new RelayCommand(GoBack);
    }

    public string Title => "도면 업로드";

    public string SelectedFileName => Session.SelectedDrawingFile?.FileName ?? "-";

    public string SelectedFileExtension => Session.SelectedDrawingFile?.Extension ?? "-";

    public string SelectedFileSize => Session.SelectedDrawingFile?.DisplaySize ?? "-";

    public string SelectedFilePath => Session.SelectedDrawingFile?.FilePath ?? "선택된 파일이 없습니다.";

    public bool HasSelectedFile => Session.SelectedDrawingFile is not null;

    public bool IsSupportedFormat => Session.SelectedDrawingFile is not null && IsSupportedExtension(Session.SelectedDrawingFile.Extension);

    public string ValidationMessage => Session.SelectedDrawingFile is null
        ? "PDF, DWG, DXF 파일을 업로드할 수 있습니다."
        : IsSupportedFormat
            ? "지원되는 형식입니다. 분석을 시작할 수 있습니다."
            : "지원하지 않는 형식입니다.";

    public string StatusMessage => Session.StatusMessage;

    public string ErrorMessage => Session.ErrorMessage;

    public bool SimulateNextAnalysisFailure
    {
        get => Session.SimulateNextAnalysisFailure;
        set => Session.SimulateNextAnalysisFailure = value;
    }

    public bool CanStartAnalysis => HasSelectedFile && IsSupportedFormat;

    public ICommand SelectFileCommand { get; }

    public ICommand ReplaceFileCommand { get; }

    public ICommand RemoveFileCommand { get; }

    public ICommand StartAnalysisCommand { get; }

    public ICommand BackCommand { get; }

    public override void OnNavigatedTo()
    {
        Session.CurrentStep = WorkflowStep.Upload;

        if (Session.SelectedDrawingFile is null && string.IsNullOrWhiteSpace(Session.StatusMessage))
        {
            Session.StatusMessage = "도면 파일을 선택해주세요.";
        }
    }

    protected override void OnSessionPropertyChanged(object? sender, PropertyChangedEventArgs e)
    {
        if (e.PropertyName is nameof(AppSession.SelectedDrawingFile) or nameof(AppSession.SelectedFileSummary))
        {
            OnPropertyChanged(nameof(SelectedFileName));
            OnPropertyChanged(nameof(SelectedFileExtension));
            OnPropertyChanged(nameof(SelectedFileSize));
            OnPropertyChanged(nameof(SelectedFilePath));
            OnPropertyChanged(nameof(HasSelectedFile));
            OnPropertyChanged(nameof(IsSupportedFormat));
            OnPropertyChanged(nameof(ValidationMessage));
            OnPropertyChanged(nameof(CanStartAnalysis));
            RaiseCommandState();
        }

        if (e.PropertyName is nameof(AppSession.StatusMessage))
        {
            OnPropertyChanged(nameof(StatusMessage));
        }

        if (e.PropertyName is nameof(AppSession.ErrorMessage))
        {
            OnPropertyChanged(nameof(ErrorMessage));
        }

        if (e.PropertyName is nameof(AppSession.SimulateNextAnalysisFailure))
        {
            OnPropertyChanged(nameof(SimulateNextAnalysisFailure));
        }
    }

    private void SelectFile()
    {
        string? filePath = _fileDialogService.OpenFile();

        if (string.IsNullOrWhiteSpace(filePath))
        {
            Session.StatusMessage = Session.SelectedDrawingFile is null
                ? "파일 선택이 취소되었습니다. 파일을 선택해주세요."
                : "파일 선택이 취소되었습니다. 기존 선택 파일을 유지합니다.";
            Session.ErrorMessage = string.Empty;
            return;
        }

        DrawingFile drawingFile = DrawingFile.FromPath(filePath);

        if (!IsSupportedExtension(drawingFile.Extension))
        {
            Session.ClearDrawingSelection();
            Session.StatusMessage = "지원하지 않는 파일 형식입니다. 파일을 다시 선택해주세요.";
            Session.ErrorMessage = $"{drawingFile.Extension} 형식은 지원되지 않습니다. PDF, DWG, DXF 파일만 업로드할 수 있습니다.";
            return;
        }

        Session.PrepareForDrawing(drawingFile);
        Session.StatusMessage = $"{drawingFile.FileName} 파일을 업로드했습니다. 분석을 시작할 수 있습니다.";
    }

    private void RemoveFile()
    {
        Session.ClearDrawingSelection();
    }

    private void StartAnalysis()
    {
        if (!CanStartAnalysis)
        {
            Session.StatusMessage = "분석을 시작할 수 없습니다. 지원되는 도면 파일을 먼저 선택해주세요.";
            Session.ErrorMessage = "지원되는 도면 파일을 먼저 선택해주세요.";
            return;
        }

        Session.ResetResults();
        Session.CurrentStep = WorkflowStep.AnalysisProgress;
        Session.StatusMessage = $"{Session.SelectedDrawingFile!.FileName} 분석을 시작합니다.";
        Session.ErrorMessage = string.Empty;
        Session.ConfirmationMessage = string.Empty;

        _navigationService.NavigateTo<AnalysisProgressViewModel>();
    }

    private void GoBack()
    {
        if (_navigationService.CanGoBack)
        {
            _navigationService.GoBack();
            return;
        }

        _navigationService.NavigateTo<HomeViewModel>(clearHistory: true);
    }

    private static bool IsSupportedExtension(string extension)
    {
        return Array.Exists(SupportedExtensions, supported =>
            string.Equals(supported, extension, StringComparison.OrdinalIgnoreCase));
    }

    private void RaiseCommandState()
    {
        ((RelayCommand)ReplaceFileCommand).RaiseCanExecuteChanged();
        ((RelayCommand)RemoveFileCommand).RaiseCanExecuteChanged();
        ((RelayCommand)StartAnalysisCommand).RaiseCanExecuteChanged();
    }
}
