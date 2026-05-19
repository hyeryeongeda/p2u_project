using System;
using System.Collections.Generic;
using System.ComponentModel;
using System.Windows.Input;
using frontend.Core;
using frontend.Models;
using frontend.Services.Analysis;
using frontend.Services.Api;
using frontend.Services.Dialog;
using frontend.Services.Navigation;
using frontend.Services.Notifications;
using frontend.State;
using frontend.ViewModels.Shell;

namespace frontend.ViewModels.Workflow;

public class UploadViewModel : ViewModelBase
{
    private const string DefaultAnalysisModelKey = "default";
    private const string PrecisionAnalysisModelKey = "precision";
    private const string BaselineAnalysisModelKey = "baseline";
    private const string RobustAnalysisModelKey = "robust";
    private const string StrictAnalysisModelKey = "strict";
    private const string OmniAnalysisModelKey = "omni";
    private const int MaxDrawingNameLength = 240;

    private static readonly string[] SupportedExtensions = [".pdf", ".dwg", ".dxf"];
    private static readonly string SupportedFormatsLabel = string.Join(", ", SupportedExtensions)
        .Replace(".", string.Empty, StringComparison.Ordinal)
        .ToUpperInvariant();
    private static readonly AnalysisModelOption[] SupportedAnalysisModelOptions =
    [
        new("기본 모델", DefaultAnalysisModelKey),
        new("Precision 모델 (DXF/DWG)", PrecisionAnalysisModelKey),
        new("Baseline 모델 (DXF/DWG)", BaselineAnalysisModelKey),
        new("Robust 모델", RobustAnalysisModelKey),
        new("Strict 모델 (DXF/DWG)", StrictAnalysisModelKey),
        new("Omni 모델 (다형식)", OmniAnalysisModelKey)
    ];

    private readonly INavigationService _navigationService;
    private readonly IFileDialogService _fileDialogService;
    private readonly IAnalysisRunner _analysisRunner;
    private readonly RelayCommand _selectFileCommand;
    private readonly RelayCommand _replaceFileCommand;
    private readonly RelayCommand _removeFileCommand;
    private readonly RelayCommand _startAnalysisCommand;
    private string _selectedAnalysisModelKey = DefaultAnalysisModelKey;
    private string _drawingName = string.Empty;
    private bool _isStartingAnalysis;

    public UploadViewModel(
        AppSession session,
        INavigationService navigationService,
        IFileDialogService fileDialogService,
        IAuthTokenProvider authTokenProvider,
        INotificationService notificationService,
        IAnalysisRunner analysisRunner,
        IAnalysisEngineCatalog analysisEngineCatalog)
        : base(session)
    {
        _navigationService = navigationService;
        _fileDialogService = fileDialogService;
        _analysisRunner = analysisRunner ?? throw new ArgumentNullException(nameof(analysisRunner));
        ArgumentNullException.ThrowIfNull(analysisEngineCatalog);

        UserMenu = new UserMenuContext(session, navigationService, authTokenProvider, notificationService);

        _selectFileCommand = new RelayCommand(SelectFile, () => !IsStartingAnalysis);
        _replaceFileCommand = new RelayCommand(SelectFile, () => HasSelectedFile && !IsStartingAnalysis);
        _removeFileCommand = new RelayCommand(RemoveFile, () => HasSelectedFile && !IsStartingAnalysis);
        _startAnalysisCommand = new RelayCommand(StartAnalysis, () => CanStartAnalysis);

        SelectFileCommand = _selectFileCommand;
        ReplaceFileCommand = _replaceFileCommand;
        RemoveFileCommand = _removeFileCommand;
        CancelSelectedFileCommand = _removeFileCommand;
        ReselectFileCommand = _replaceFileCommand;
        StartAnalysisCommand = _startAnalysisCommand;
        BackCommand = new RelayCommand(GoBack);
    }

    public UserMenuContext UserMenu { get; }

    public IReadOnlyList<AnalysisModelOption> AnalysisModelOptions { get; } = SupportedAnalysisModelOptions;

    public string SelectedAnalysisModelKey
    {
        get => _selectedAnalysisModelKey;
        set
        {
            if (SetProperty(ref _selectedAnalysisModelKey, NormalizeAnalysisModelKey(value)))
            {
                OnPropertyChanged(nameof(AnalysisModelHelperText));
            }
        }
    }

    public string AnalysisModelHelperText => "도면 특성에 맞는 분석 모델을 선택하세요.";

    public string Title => "도면을 올려주세요";

    public string Description => "파일을 선택하면 도면 이름과 분석 모델을 확인한 뒤 분석을 시작합니다. 업로드 전에 형식과 용량을 먼저 검사합니다.";

    public int DrawingNameMaxLength => MaxDrawingNameLength;

    public string DrawingName
    {
        get => _drawingName;
        set
        {
            if (SetProperty(ref _drawingName, value ?? string.Empty))
            {
                OnPropertyChanged(nameof(ValidationMessage));
                OnPropertyChanged(nameof(DrawingNameValidationMessage));
                OnPropertyChanged(nameof(HasDrawingNameValidationMessage));
                OnPropertyChanged(nameof(CanStartAnalysis));
                RaiseCommandState();
            }
        }
    }

    public string DrawingNameLabel => "도면명";

    public string DrawingNamePlaceholder => "도면 이름을 입력하세요";

    public string DrawingNameValidationMessage => HasSelectedFile && string.IsNullOrWhiteSpace(DrawingName)
        ? "도면명을 입력해야 분석을 시작할 수 있습니다."
        : string.Empty;

    public bool HasDrawingNameValidationMessage => !string.IsNullOrWhiteSpace(DrawingNameValidationMessage);

    public string StartAnalysisButtonText => IsStartingAnalysis ? "등록 준비 중..." : "등록하고 분석 시작";

    public string UploadFooterHint => HasSelectedFile
        ? "도면 이름과 분석 모델을 확인해 주세요."
        : "파일을 선택하면 도면 이름과 분석 모델을 확인한 뒤 분석을 시작합니다.";

    public string ReviewPanelTitle => "도면 등록 정보 확인";

    public string ReviewPanelDescription => "선택된 파일 정보를 확인하고 업로드 전에 도면 이름과 분석 모델을 확정하세요.";

    public string FileSelectionStatusText => HasSelectedFile ? "파일 선택 완료" : "파일 선택 전";

    public string DropZoneIconGlyph => HasSelectedFile ? "\uE001" : "\uE898";

    public string DropZoneHeadline => HasSelectedFile ? "파일 선택 완료" : "파일을 여기에 끌어다 놓으세요";

    public string DropZoneLeadText => HasSelectedFile ? "도면 이름과 분석 모델을 확인해 주세요. " : "또는 ";

    public string SelectFileButtonText => HasSelectedFile ? "다시 선택" : "파일 선택";

    public string DropZoneFootnoteText => HasSelectedFile
        ? $"{SelectedFileName} · {SelectedFileExtension} · {SelectedFileSize}"
        : "파일을 선택하면 도면 이름과 분석 모델을 확인한 뒤 분석을 시작합니다.";

    public string SelectedFileName => Session.Workflow.SelectedDrawingFile?.FileName ?? "-";

    public string SelectedFileExtension => Session.Workflow.SelectedDrawingFile?.Extension ?? "-";

    public string SelectedFileSize => Session.Workflow.SelectedDrawingFile?.DisplaySize ?? "-";

    public string SelectedFileSizeText => SelectedFileSize;

    public string SelectedFilePath => Session.Workflow.SelectedDrawingFile?.FilePath ?? "선택된 파일이 없습니다.";

    public bool HasSelectedFile => Session.Workflow.SelectedDrawingFile is not null;

    public bool IsFileSelected => HasSelectedFile;

    public bool IsFileReviewVisible => HasSelectedFile;

    public bool IsDropZoneVisible => !IsFileReviewVisible && !IsStartingAnalysis;

    public bool IsReviewInputEnabled => HasSelectedFile && !IsStartingAnalysis;

    public bool IsSupportedFormat => Session.Workflow.SelectedDrawingFile is not null
        && IsSupportedExtension(Session.Workflow.SelectedDrawingFile.Extension);

    public bool IsWithinSizeLimit => Session.Workflow.SelectedDrawingFile is not null
        && Session.Workflow.SelectedDrawingFile.FileSizeBytes <= UploadConstraints.MaxUploadSizeBytes;

    /// <summary>
    /// 현재 다른 분석이 백그라운드에서 진행 중인지 여부. 진행 중이라도 신규 업로드가 막히지는 않으며,
    /// "분석 시작" 시 큐의 뒤에 쌓여 자동으로 순서대로 처리된다(<see cref="IAnalysisRunner"/> 참고).
    /// </summary>
    public bool IsBackgroundAnalysisRunning => Session.Analysis.IsAnalyzing;

    public string ValidationMessage => BuildValidationMessage();

    public string UploadLockMessage => IsBackgroundAnalysisRunning
        ? "다른 도면이 분석 중입니다. 시작하면 현재 분석이 끝난 뒤 자동으로 이 도면이 처리됩니다."
        : string.Empty;

    public string StatusMessage => Session.Notifications.StatusMessage;

    public string ErrorMessage => Session.Notifications.ErrorMessage;

    public bool SimulateNextAnalysisFailure
    {
        get => Session.Analysis.SimulateNextAnalysisFailure;
        set => Session.Analysis.SimulateNextAnalysisFailure = value;
    }

    public bool IsStartingAnalysis
    {
        get => _isStartingAnalysis;
        private set
        {
            if (SetProperty(ref _isStartingAnalysis, value))
            {
                NotifyReviewStateChanged();
            }
        }
    }

    public bool CanStartAnalysis => HasSelectedFile
        && IsSupportedFormat
        && IsWithinSizeLimit
        && !string.IsNullOrWhiteSpace(DrawingName)
        && !IsStartingAnalysis;

    public ICommand SelectFileCommand { get; }

    public ICommand ReplaceFileCommand { get; }

    public ICommand RemoveFileCommand { get; }

    public ICommand CancelSelectedFileCommand { get; }

    public ICommand ReselectFileCommand { get; }

    public ICommand StartAnalysisCommand { get; }

    public ICommand BackCommand { get; }

    public override void OnNavigatedTo()
    {
        Session.Workflow.NavigateTo(WorkflowStep.Upload);

        if (Session.Workflow.SelectedDrawingFile is { } selectedFile && string.IsNullOrWhiteSpace(DrawingName))
        {
            DrawingName = BuildDefaultDrawingName(selectedFile);
        }

        if (Session.Workflow.SelectedDrawingFile is null && string.IsNullOrWhiteSpace(Session.Notifications.StatusMessage))
        {
            Session.Notifications.SetStatus("도면 파일을 선택해 주세요.");
        }
    }

    public void HandleDroppedFile(string filePath)
    {
        if (IsStartingAnalysis)
        {
            Session.Notifications.SetStatus("도면 등록 준비 중에는 파일을 다시 선택할 수 없습니다.");
            return;
        }

        LoadFileFromPath(filePath, startAnalysisAfterSelection: false);
    }

    protected override void OnSessionPropertyChanged(object? sender, PropertyChangedEventArgs e)
    {
        if (e.PropertyName is nameof(WorkflowState.SelectedDrawingFile) or nameof(WorkflowState.SelectedFileSummary))
        {
            if (Session.Workflow.SelectedDrawingFile is null && !string.IsNullOrEmpty(DrawingName))
            {
                DrawingName = string.Empty;
            }

            NotifyFileSelectionStateChanged();
        }

        if (e.PropertyName is nameof(NotificationState.StatusMessage))
        {
            OnPropertyChanged(nameof(StatusMessage));
        }

        if (e.PropertyName is nameof(NotificationState.ErrorMessage))
        {
            OnPropertyChanged(nameof(ErrorMessage));
        }

        if (e.PropertyName is nameof(AnalysisState.SimulateNextAnalysisFailure))
        {
            OnPropertyChanged(nameof(SimulateNextAnalysisFailure));
        }

        if (e.PropertyName is nameof(AnalysisState.IsAnalyzing))
        {
            OnPropertyChanged(nameof(IsBackgroundAnalysisRunning));
            OnPropertyChanged(nameof(ValidationMessage));
            OnPropertyChanged(nameof(UploadLockMessage));
            OnPropertyChanged(nameof(CanStartAnalysis));
            RaiseCommandState();
        }
    }

    private void SelectFile()
    {
        // 백그라운드 큐잉을 지원하므로 분석 진행 여부와 무관하게 파일을 선택할 수 있다.
        string? filePath = _fileDialogService.OpenFile();

        if (string.IsNullOrWhiteSpace(filePath))
        {
            Session.Notifications.SetStatus(Session.Workflow.SelectedDrawingFile is null
                ? "파일 선택이 취소되었습니다. 다시 선택해 주세요."
                : "파일 선택이 취소되었습니다. 기존 선택 파일은 유지됩니다.");
            Session.Notifications.ClearError();
            return;
        }

        LoadFileFromPath(filePath, startAnalysisAfterSelection: false);
    }

    private void RemoveFile()
    {
        DrawingName = string.Empty;
        SelectedAnalysisModelKey = DefaultAnalysisModelKey;
        IsStartingAnalysis = false;
        Session.ClearDrawingSelection();
    }

    private void StartAnalysis()
    {
        if (!CanStartAnalysis)
        {
            Session.Notifications.SetStatus("분석을 시작할 수 없습니다. 파일과 도면명을 먼저 확인해 주세요.");
            Session.Notifications.SetError(BuildValidationErrorMessage(Session.Workflow.SelectedDrawingFile, DrawingName));
            return;
        }

        string confirmedDrawingName = NormalizeDrawingName(DrawingName);
        DrawingName = confirmedDrawingName;
        IsStartingAnalysis = true;

        // 1) 대시보드에 즉시 "생성 중/대기 중" 행으로 노출되도록 PendingDrawings 에 새 아이템을 추가.
        string? analysisModelKey = ResolveAnalysisModelKeyForRequest(Session.Workflow.SelectedDrawingFile);
        DrawingListItem pendingItem = CreatePendingDrawingItem(
            Session.Workflow.SelectedDrawingFile!,
            confirmedDrawingName,
            Session.Auth.CurrentUserName,
            Session.Auth.CurrentUserId,
            analysisModelKey ?? DefaultAnalysisModelKey);
        RenderDiagnosticsLogger.LogAnalysisFlowTrace(
            "upload-new",
            pendingItem,
            "POST /api/v1/drawings/upload -> PATCH /api/v1/drawings/{id} -> POST /api/v1/drawings/{id}/run",
            willCallUpload: true,
            willCallRun: true,
            willPollStatus: true,
            willFetchResult: true,
            navigationTarget: nameof(AnalysisProgressViewModel),
            reason: $"explicit-file-upload;drawing-title-confirmed;analysis-model={analysisModelKey ?? DefaultAnalysisModelKey}");
        Session.Analysis.PendingDrawings.Insert(0, pendingItem);

        // 2) AnalysisRunner 에 위임. 큐가 비어 있으면 즉시 시작되고, 진행 중이면 큐에 쌓여 자동으로 순서대로 처리된다.
        DrawingFile fileToAnalyze = Session.Workflow.SelectedDrawingFile!;
        bool startedImmediately = _analysisRunner.EnqueueOrStart(
            fileToAnalyze,
            pendingItem,
            analysisModelKey,
            confirmedDrawingName);

        Session.Notifications.ClearTransient();

        if (startedImmediately)
        {
            // 즉시 시작: 기존 동작 그대로 분석 진행 화면으로 이동.
            Session.Notifications.SetStatus($"{confirmedDrawingName} 도면을 등록하고 분석을 시작합니다.");
            _navigationService.NavigateTo<AnalysisProgressViewModel>();
        }
        else
        {
            // 큐잉: 현재 분석이 끝나면 자동으로 시작되므로 사용자는 대시보드로 돌아가 대기 항목을 확인.
            Session.Notifications.SetStatus($"{confirmedDrawingName} 도면이 현재 분석이 끝난 뒤 자동으로 처리됩니다.");
            _navigationService.NavigateTo<HomeViewModel>(clearHistory: true);
        }
    }

    /// <summary>
    /// 업로드된 도면 파일로부터 대시보드 행에 사용할 DrawingListItem 을 생성한다.
    /// Status=PROCESSING, CreatedAt=Now 로 두어 최신순 정렬에서 최상단에 노출된다.
    /// </summary>
    private static DrawingListItem CreatePendingDrawingItem(
        DrawingFile file,
        string drawingName,
        string? ownerName,
        string? ownerId,
        string? analysisModelKey)
    {
        string title = NormalizeDrawingName(drawingName);
        if (string.IsNullOrWhiteSpace(title))
        {
            title = BuildDefaultDrawingName(file);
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
            AnalysisModelKey = analysisModelKey ?? DefaultAnalysisModelKey,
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
        if (string.IsNullOrWhiteSpace(filePath))
        {
            Session.Notifications.SetStatus("업로드할 파일 경로를 확인해 주세요.");
            return;
        }

        DrawingFile drawingFile = DrawingFile.FromPath(filePath);

        if (!IsSupportedExtension(drawingFile.Extension))
        {
            DrawingName = string.Empty;
            IsStartingAnalysis = false;
            Session.ClearDrawingSelection();
            Session.Notifications.SetStatus("지원하지 않는 파일 형식입니다. 다시 선택해 주세요.");
            Session.Notifications.SetError($"{drawingFile.Extension} 형식은 지원되지 않습니다. {SupportedFormatsLabel} 파일만 업로드할 수 있습니다.");
            return;
        }

        if (drawingFile.FileSizeBytes > UploadConstraints.MaxUploadSizeBytes)
        {
            DrawingName = string.Empty;
            IsStartingAnalysis = false;
            Session.ClearDrawingSelection();
            Session.Notifications.SetStatus("파일 용량이 허용 기준을 초과했습니다. 다시 선택해 주세요.");
            Session.Notifications.SetError($"{drawingFile.FileName} 파일은 {drawingFile.DisplaySize}이며 최대 {UploadConstraints.MaxUploadSizeMb}MB까지만 업로드할 수 있습니다.");
            return;
        }

        Session.PrepareForDrawing(drawingFile);
        SelectedAnalysisModelKey = DefaultAnalysisModelKey;
        DrawingName = BuildDefaultDrawingName(drawingFile);
        IsStartingAnalysis = false;
        Session.Notifications.ClearError();
        Session.Notifications.SetStatus($"{drawingFile.FileName} 파일 선택이 완료되었습니다. 도면 이름과 분석 모델을 확인해 주세요.");

        if (startAnalysisAfterSelection)
        {
            StartAnalysis();
        }
    }

    private string BuildValidationMessage()
    {
        if (Session.Workflow.SelectedDrawingFile is null)
        {
            return $"{SupportedFormatsLabel} 파일만 업로드할 수 있으며 최대 {UploadConstraints.MaxUploadSizeMb}MB까지 허용됩니다.";
        }

        if (!IsSupportedFormat)
        {
            return "지원하지 않는 형식입니다.";
        }

        if (!IsWithinSizeLimit)
        {
            return $"파일 용량이 허용 기준을 초과했습니다. 최대 {UploadConstraints.MaxUploadSizeMb}MB까지 업로드할 수 있습니다.";
        }

        if (string.IsNullOrWhiteSpace(DrawingName))
        {
            return "도면명을 입력한 뒤 등록 후 분석을 시작하세요.";
        }

        if (IsStartingAnalysis)
        {
            return "도면 등록과 분석 시작을 준비하고 있습니다.";
        }

        return "지원 형식과 용량 기준을 만족합니다. 도면명을 확인한 뒤 분석을 시작하세요.";
    }

    private static string BuildValidationErrorMessage(DrawingFile? drawingFile, string? drawingName)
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

        if (string.IsNullOrWhiteSpace(drawingName))
        {
            return "도면명을 입력해야 등록 후 분석을 시작할 수 있습니다.";
        }

        return string.Empty;
    }

    private static string BuildDefaultDrawingName(DrawingFile file)
    {
        string name = System.IO.Path.GetFileNameWithoutExtension(file.FileName);
        return NormalizeDrawingName(string.IsNullOrWhiteSpace(name) ? file.FileName : name);
    }

    private static string NormalizeDrawingName(string? value)
    {
        string normalized = (value ?? string.Empty).Trim();
        return normalized.Length <= MaxDrawingNameLength
            ? normalized
            : normalized[..MaxDrawingNameLength];
    }

    private static bool IsSupportedExtension(string extension)
    {
        return Array.Exists(SupportedExtensions, supported =>
            string.Equals(supported, extension, StringComparison.OrdinalIgnoreCase));
    }

    private string? ResolveAnalysisModelKeyForRequest(DrawingFile? drawingFile)
    {
        string modelKey = NormalizeAnalysisModelKey(SelectedAnalysisModelKey);
        if (modelKey == DefaultAnalysisModelKey)
        {
            return null;
        }

        return IsAnalysisModelSupportedForExtension(modelKey, drawingFile?.Extension)
            ? modelKey
            : null;
    }

    private static string NormalizeAnalysisModelKey(string? value)
    {
        if (string.IsNullOrWhiteSpace(value))
        {
            return DefaultAnalysisModelKey;
        }

        string normalized = value.Trim().ToLowerInvariant();
        return normalized switch
        {
            PrecisionAnalysisModelKey => PrecisionAnalysisModelKey,
            BaselineAnalysisModelKey => BaselineAnalysisModelKey,
            RobustAnalysisModelKey => RobustAnalysisModelKey,
            StrictAnalysisModelKey => StrictAnalysisModelKey,
            OmniAnalysisModelKey => OmniAnalysisModelKey,
            DefaultAnalysisModelKey => DefaultAnalysisModelKey,
            _ => DefaultAnalysisModelKey
        };
    }

    private static bool IsAnalysisModelSupportedForExtension(string modelKey, string? extension)
    {
        // omni / robust: 모든 지원 형식 허용
        if (modelKey is OmniAnalysisModelKey or RobustAnalysisModelKey)
        {
            return true;
        }

        // precision / baseline / strict: DXF·DWG 전용
        if (modelKey is PrecisionAnalysisModelKey or BaselineAnalysisModelKey or StrictAnalysisModelKey)
        {
            return string.Equals(extension, ".dwg", StringComparison.OrdinalIgnoreCase)
                || string.Equals(extension, ".dxf", StringComparison.OrdinalIgnoreCase);
        }

        return false;
    }

    private void RaiseCommandState()
    {
        _selectFileCommand.RaiseCanExecuteChanged();
        _replaceFileCommand.RaiseCanExecuteChanged();
        _removeFileCommand.RaiseCanExecuteChanged();
        _startAnalysisCommand.RaiseCanExecuteChanged();
    }

    private void NotifyFileSelectionStateChanged()
    {
        OnPropertyChanged(nameof(SelectedFileName));
        OnPropertyChanged(nameof(SelectedFileExtension));
        OnPropertyChanged(nameof(SelectedFileSize));
        OnPropertyChanged(nameof(SelectedFileSizeText));
        OnPropertyChanged(nameof(SelectedFilePath));
        OnPropertyChanged(nameof(HasSelectedFile));
        OnPropertyChanged(nameof(IsFileSelected));
        OnPropertyChanged(nameof(IsFileReviewVisible));
        OnPropertyChanged(nameof(IsDropZoneVisible));
        OnPropertyChanged(nameof(IsReviewInputEnabled));
        OnPropertyChanged(nameof(IsSupportedFormat));
        OnPropertyChanged(nameof(IsWithinSizeLimit));
        OnPropertyChanged(nameof(FileSelectionStatusText));
        OnPropertyChanged(nameof(DropZoneIconGlyph));
        OnPropertyChanged(nameof(DropZoneHeadline));
        OnPropertyChanged(nameof(DropZoneLeadText));
        OnPropertyChanged(nameof(SelectFileButtonText));
        OnPropertyChanged(nameof(DropZoneFootnoteText));
        OnPropertyChanged(nameof(UploadFooterHint));
        OnPropertyChanged(nameof(ValidationMessage));
        OnPropertyChanged(nameof(DrawingNameValidationMessage));
        OnPropertyChanged(nameof(HasDrawingNameValidationMessage));
        OnPropertyChanged(nameof(CanStartAnalysis));
        RaiseCommandState();
    }

    private void NotifyReviewStateChanged()
    {
        OnPropertyChanged(nameof(IsDropZoneVisible));
        OnPropertyChanged(nameof(IsReviewInputEnabled));
        OnPropertyChanged(nameof(StartAnalysisButtonText));
        OnPropertyChanged(nameof(UploadFooterHint));
        OnPropertyChanged(nameof(ValidationMessage));
        OnPropertyChanged(nameof(CanStartAnalysis));
        RaiseCommandState();
    }
}

public sealed record AnalysisModelOption(string DisplayName, string Value);
