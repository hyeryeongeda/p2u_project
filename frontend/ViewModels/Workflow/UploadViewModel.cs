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
    private static readonly string SupportedFormatsLabel = string.Join(", ", SupportedExtensions)
        .Replace(".", string.Empty, StringComparison.Ordinal)
        .ToUpperInvariant();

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

    public UserMenuContext UserMenu { get; }

    public string Title => "도면을 올려주세요";

    public string Description => "파일을 선택하면 바로 분석 단계로 이동합니다. 업로드 전에 형식과 용량을 먼저 검사합니다.";

    public string SelectedFileName => Session.SelectedDrawingFile?.FileName ?? "-";

    public string SelectedFileExtension => Session.SelectedDrawingFile?.Extension ?? "-";

    public string SelectedFileSize => Session.SelectedDrawingFile?.DisplaySize ?? "-";

    public string SelectedFilePath => Session.SelectedDrawingFile?.FilePath ?? "선택된 파일이 없습니다.";

    public bool HasSelectedFile => Session.SelectedDrawingFile is not null;

    public bool IsSupportedFormat => Session.SelectedDrawingFile is not null
        && IsSupportedExtension(Session.SelectedDrawingFile.Extension);

    public bool IsWithinSizeLimit => Session.SelectedDrawingFile is not null
        && Session.SelectedDrawingFile.FileSizeBytes <= UploadConstraints.MaxUploadSizeBytes;

    public bool IsUploadLocked => Session.IsAnalyzing;

    public string ValidationMessage => BuildValidationMessage();

    public string UploadLockMessage => IsUploadLocked
        ? "다른 도면이 처리 중이어서 새 업로드는 잠시 비활성화되었습니다."
        : string.Empty;

    public string StatusMessage => Session.StatusMessage;

    public string ErrorMessage => Session.ErrorMessage;

    public bool SimulateNextAnalysisFailure
    {
        get => Session.SimulateNextAnalysisFailure;
        set => Session.SimulateNextAnalysisFailure = value;
    }

    public bool CanStartAnalysis => HasSelectedFile && IsSupportedFormat && IsWithinSizeLimit && !IsUploadLocked;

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
            OnPropertyChanged(nameof(IsWithinSizeLimit));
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
            Session.StatusMessage = "현재 다른 도면이 처리 중입니다. 완료 후 다시 파일을 선택해 주세요.";
            return;
        }

        string? filePath = _fileDialogService.OpenFile();

        if (string.IsNullOrWhiteSpace(filePath))
        {
            Session.StatusMessage = Session.SelectedDrawingFile is null
                ? "파일 선택이 취소되었습니다. 다시 선택해 주세요."
                : "파일 선택이 취소되었습니다. 기존 선택 파일은 유지됩니다.";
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
            Session.StatusMessage = "분석을 시작할 수 없습니다. 파일 형식과 용량을 먼저 확인해 주세요.";
            Session.ErrorMessage = BuildValidationErrorMessage(Session.SelectedDrawingFile);
            return;
        }

        // 1) 대시보드에 즉시 "생성 중" 행으로 노출되도록 PendingDrawings 에 새 아이템을 추가.
        //    (백엔드 도면 목록 응답이 오기 전이라도 사용자에게 진행 중 항목이 보이게 한다.)
        DrawingListItem pendingItem = CreatePendingDrawingItem(
            Session.SelectedDrawingFile!,
            Session.CurrentUserName,
            Session.CurrentUserId);
        Session.PendingDrawings.Insert(0, pendingItem);
        Session.CurrentDrawingItem = pendingItem;

        Session.ResetResults();
        Session.CurrentStep = WorkflowStep.AnalysisProgress;
        Session.AutoOpenResultWhenReady = true;
        Session.StatusMessage = $"{Session.SelectedDrawingFile!.FileName} 분석을 시작합니다.";
        Session.ErrorMessage = string.Empty;
        Session.ConfirmationMessage = string.Empty;

        _navigationService.NavigateTo<AnalysisProgressViewModel>();
    }

    /// <summary>
    /// 업로드된 도면 파일로부터 대시보드 행에 사용할 DrawingListItem 을 생성한다.
    /// Status=PROCESSING, CreatedAt=Now 로 두어 최신순 정렬에서 최상단에 노출된다.
    /// </summary>
    private static DrawingListItem CreatePendingDrawingItem(DrawingFile file, string? ownerName, string? ownerId)
    {
        string title = System.IO.Path.GetFileNameWithoutExtension(file.FileName);
        if (string.IsNullOrWhiteSpace(title))
        {
            title = file.FileName;
        }

        DateTime now = DateTime.Now;
        DrawingListItem item = new()
        {
            Id = $"local-{Guid.NewGuid():N}",
            Title = title,
            FileName = file.FileName,
            SourceFile = file.FilePath,
            InputFormat = (file.Extension ?? string.Empty).TrimStart('.'),
            FileSizeBytes = file.FileSizeBytes,
            OwnerId = ownerId ?? string.Empty,
            OwnerName = ownerName ?? string.Empty,
            Scope = DrawingScope.Mine,
            CreatedAt = now,
            ModifiedAt = now,
            SceneFileName = string.Empty,
            Status = DrawingStatusMapper.ToApiValue(DrawingStatus.Processing)
        };
        // 카드 내부 표시용 초기값(이후 HomeViewModel 이 세션 진행률에 맞춰 갱신).
        item.Progress = 0;
        item.CurrentStepText = "준비 중...";
        return item;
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
            Session.StatusMessage = "다른 도면이 처리 중이어서 업로드를 바로 시작할 수 없습니다.";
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
            Session.StatusMessage = "지원하지 않는 파일 형식입니다. 다시 선택해 주세요.";
            Session.ErrorMessage = $"{drawingFile.Extension} 형식은 지원되지 않습니다. {SupportedFormatsLabel} 파일만 업로드할 수 있습니다.";
            return;
        }

        if (drawingFile.FileSizeBytes > UploadConstraints.MaxUploadSizeBytes)
        {
            Session.ClearDrawingSelection();
            Session.StatusMessage = "파일 용량이 허용 기준을 초과했습니다. 다시 선택해 주세요.";
            Session.ErrorMessage = $"{drawingFile.FileName} 파일은 {drawingFile.DisplaySize}이며 최대 {UploadConstraints.MaxUploadSizeMb}MB까지만 업로드할 수 있습니다.";
            return;
        }

        Session.PrepareForDrawing(drawingFile);
        Session.ErrorMessage = string.Empty;
        Session.StatusMessage = $"{drawingFile.FileName} 업로드 준비가 완료되었습니다. 분석을 시작합니다.";

        if (startAnalysisAfterSelection)
        {
            StartAnalysis();
        }
    }

    private string BuildValidationMessage()
    {
        if (Session.SelectedDrawingFile is null)
        {
            return IsUploadLocked
                ? "현재 다른 도면이 처리 중입니다. 완료 후 새 업로드가 가능합니다."
                : $"{SupportedFormatsLabel} 파일만 업로드할 수 있으며 최대 {UploadConstraints.MaxUploadSizeMb}MB까지 허용됩니다.";
        }

        if (!IsSupportedFormat)
        {
            return "지원하지 않는 형식입니다.";
        }

        if (!IsWithinSizeLimit)
        {
            return $"파일 용량이 허용 기준을 초과했습니다. 최대 {UploadConstraints.MaxUploadSizeMb}MB까지 업로드할 수 있습니다.";
        }

        return "지원 형식과 용량 기준을 만족합니다. 선택 후 바로 분석 단계로 진행합니다.";
    }

    private static string BuildValidationErrorMessage(DrawingFile? drawingFile)
    {
        if (drawingFile is null)
        {
            return $"지원 형식의 파일을 선택해 주세요. ({SupportedFormatsLabel}, 최대 {UploadConstraints.MaxUploadSizeMb}MB)";
        }

        if (!IsSupportedExtension(drawingFile.Extension))
        {
            return $"{drawingFile.Extension} 형식은 지원되지 않습니다. {SupportedFormatsLabel} 파일만 업로드할 수 있습니다.";
        }

        if (drawingFile.FileSizeBytes > UploadConstraints.MaxUploadSizeBytes)
        {
            return $"{drawingFile.FileName} 파일은 {drawingFile.DisplaySize}이며 최대 {UploadConstraints.MaxUploadSizeMb}MB까지만 업로드할 수 있습니다.";
        }

        return string.Empty;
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
