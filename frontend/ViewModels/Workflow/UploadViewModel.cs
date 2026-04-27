using System;
using System.ComponentModel;
using System.Windows.Input;
using frontend.Core;
using frontend.Models;
using frontend.Services.Api;
using frontend.Services.Dialog;
using frontend.Services.Navigation;
using frontend.State;
using frontend.ViewModels.Shell;

namespace frontend.ViewModels.Workflow;

public class UploadViewModel : ViewModelBase
{
    private static readonly string[] SupportedExtensions = [".pdf", ".dwg", ".dxf"];
    private readonly INavigationService _navigationService;
    private readonly IFileDialogService _fileDialogService;
    private readonly RelayCommand _selectFileCommand;
    private readonly RelayCommand _replaceFileCommand;
    private readonly RelayCommand _removeFileCommand;
    private readonly RelayCommand _startAnalysisCommand;

    public UploadViewModel(
        AppSession session,
        INavigationService navigationService,
        IFileDialogService fileDialogService,
        IAuthTokenProvider authTokenProvider)
        : base(session)
    {
        _navigationService = navigationService;
        _fileDialogService = fileDialogService;

        UserMenu = new UserMenuContext(session, navigationService, authTokenProvider);

        _selectFileCommand = new RelayCommand(SelectFile, () => !IsUploadLocked);
        _replaceFileCommand = new RelayCommand(SelectFile, () => HasSelectedFile && !IsUploadLocked);
        _removeFileCommand = new RelayCommand(RemoveFile, () => HasSelectedFile && !IsUploadLocked);
        _startAnalysisCommand = new RelayCommand(StartAnalysis, () => CanStartAnalysis);

        SelectFileCommand = _selectFileCommand;
        ReplaceFileCommand = _replaceFileCommand;
        RemoveFileCommand = _removeFileCommand;
        StartAnalysisCommand = _startAnalysisCommand;
        BackCommand = new RelayCommand(GoBack);
    }

    /// <summary>상단 공유 헤더가 바인딩하는 사용자 메뉴 컨텍스트.</summary>
    public UserMenuContext UserMenu { get; }

    public string Title => "도면을 올려주세요";

    public string Description => "파일을 놓으면 즉시 분석이 시작되고, 완료되면 UI가 바로 생성됩니다. 별도 설정/검토 없음.";

    public string SelectedFileName => Session.SelectedDrawingFile?.FileName ?? "-";

    public string SelectedFileExtension => Session.SelectedDrawingFile?.Extension ?? "-";

    public string SelectedFileSize => Session.SelectedDrawingFile?.DisplaySize ?? "-";

    public string SelectedFilePath => Session.SelectedDrawingFile?.FilePath ?? "선택된 파일이 없습니다.";

    public bool HasSelectedFile => Session.SelectedDrawingFile is not null;

    public bool IsSupportedFormat => Session.SelectedDrawingFile is not null && IsSupportedExtension(Session.SelectedDrawingFile.Extension);

    public bool IsUploadLocked => Session.IsAnalyzing;

    public string ValidationMessage => Session.SelectedDrawingFile is null
        ? IsUploadLocked
            ? "현재 다른 도면을 처리 중입니다. 완료 후 새 업로드가 가능합니다."
            : "PDF, DWG, DXF 파일을 업로드할 수 있습니다."
        : IsSupportedFormat
            ? "지원되는 형식입니다. 드롭 즉시 분석이 시작됩니다."
            : "지원하지 않는 형식입니다.";

    public string UploadLockMessage => IsUploadLocked
        ? "다른 도면을 처리 중이라 새 업로드가 잠시 비활성화되었습니다."
        : string.Empty;

    public string StatusMessage => Session.StatusMessage;

    public string ErrorMessage => Session.ErrorMessage;

    public bool SimulateNextAnalysisFailure
    {
        get => Session.SimulateNextAnalysisFailure;
        set => Session.SimulateNextAnalysisFailure = value;
    }

    public bool CanStartAnalysis => HasSelectedFile && IsSupportedFormat && !IsUploadLocked;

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
            Session.StatusMessage = "도면 파일을 선택해 주세요.";
        }
    }

    public void HandleDroppedFile(string filePath)
    {
        LoadFileFromPath(filePath, startAnalysisAfterSelection: true);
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

        if (e.PropertyName is nameof(AppSession.IsAnalyzing))
        {
            OnPropertyChanged(nameof(IsUploadLocked));
            OnPropertyChanged(nameof(ValidationMessage));
            OnPropertyChanged(nameof(UploadLockMessage));
            OnPropertyChanged(nameof(CanStartAnalysis));
            RaiseCommandState();
        }
    }

    private void SelectFile()
    {
        if (IsUploadLocked)
        {
            Session.StatusMessage = "현재 다른 도면을 처리 중입니다. 완료 후 새 파일을 선택해 주세요.";
            return;
        }

        string? filePath = _fileDialogService.OpenFile();

        if (string.IsNullOrWhiteSpace(filePath))
        {
            Session.StatusMessage = Session.SelectedDrawingFile is null
                ? "파일 선택이 취소되었습니다. 파일을 선택해 주세요."
                : "파일 선택이 취소되었습니다. 기존 선택 파일을 유지합니다.";
            Session.ErrorMessage = string.Empty;
            return;
        }

        LoadFileFromPath(filePath, startAnalysisAfterSelection: true);
    }

    private void RemoveFile()
    {
        if (IsUploadLocked)
        {
            Session.StatusMessage = "처리 중에는 파일을 제거할 수 없습니다.";
            return;
        }

        Session.ClearDrawingSelection();
    }

    private void StartAnalysis()
    {
        if (!CanStartAnalysis)
        {
            Session.StatusMessage = "분석을 시작할 수 없습니다. 지원되는 도면 파일을 먼저 선택해 주세요.";
            Session.ErrorMessage = "지원되는 도면 파일을 먼저 선택해 주세요.";
            return;
        }

        Session.ResetResults();
        Session.CurrentStep = WorkflowStep.AnalysisProgress;
        Session.AutoOpenResultWhenReady = true;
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

    private void LoadFileFromPath(string filePath, bool startAnalysisAfterSelection)
    {
        if (IsUploadLocked)
        {
            Session.StatusMessage = "다른 도면을 처리 중이라 새 업로드를 바로 시작할 수 없습니다.";
            return;
        }

        if (string.IsNullOrWhiteSpace(filePath))
        {
            Session.StatusMessage = "업로드할 파일 경로를 확인해 주세요.";
            return;
        }

        DrawingFile drawingFile = DrawingFile.FromPath(filePath);

        if (!IsSupportedExtension(drawingFile.Extension))
        {
            Session.ClearDrawingSelection();
            Session.StatusMessage = "지원하지 않는 파일 형식입니다. 파일을 다시 선택해 주세요.";
            Session.ErrorMessage = $"{drawingFile.Extension} 형식은 지원되지 않습니다. PDF, DWG, DXF 파일만 업로드할 수 있습니다.";
            return;
        }

        Session.PrepareForDrawing(drawingFile);
        Session.ErrorMessage = string.Empty;
        Session.StatusMessage = $"{drawingFile.FileName} 업로드 완료. 분석을 시작합니다.";

        if (startAnalysisAfterSelection)
        {
            StartAnalysis();
        }
    }

    private static bool IsSupportedExtension(string extension)
    {
        return Array.Exists(SupportedExtensions, supported =>
            string.Equals(supported, extension, StringComparison.OrdinalIgnoreCase));
    }

    private void RaiseCommandState()
    {
        _selectFileCommand.RaiseCanExecuteChanged();
        _replaceFileCommand.RaiseCanExecuteChanged();
        _removeFileCommand.RaiseCanExecuteChanged();
        _startAnalysisCommand.RaiseCanExecuteChanged();
    }
}
