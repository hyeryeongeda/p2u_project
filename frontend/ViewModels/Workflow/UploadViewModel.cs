using System;
using System.Collections.Generic;
using System.Collections.ObjectModel;
using System.ComponentModel;
using System.Linq;
using System.Threading;
using System.Threading.Tasks;
using System.Windows.Input;
using frontend.Core;
using frontend.Models;
using frontend.Services.Analysis;
using frontend.Services.Api;
using frontend.Services.Dialog;
using frontend.Services.Navigation;
using frontend.State;
using frontend.ViewModels.Shell;

namespace frontend.ViewModels.Workflow;

public class UploadViewModel : ViewModelBase
{
    private const string AnalysisModelPlaceholderTextValue = "분석 모델을 선택하세요";
    private const string AnalysisModelRequiredMessage = "분석 모델을 먼저 선택해 주세요.";

    private static readonly string[] SupportedExtensions = [".pdf", ".dwg", ".dxf"];
    private static readonly string SupportedFormatsLabel = string.Join(", ", SupportedExtensions)
        .Replace(".", string.Empty, StringComparison.Ordinal)
        .ToUpperInvariant();

    private readonly INavigationService _navigationService;
    private readonly IFileDialogService _fileDialogService;
    private readonly IAnalysisRunner _analysisRunner;
    private readonly IAnalysisEngineCatalog _analysisEngineCatalog;
    private readonly RelayCommand _selectFileCommand;
    private readonly RelayCommand _replaceFileCommand;
    private readonly RelayCommand _removeFileCommand;
    private readonly RelayCommand _startAnalysisCommand;
    private CancellationTokenSource? _engineLoadCts;
    private string? _selectedAnalysisModelKey;
    private bool _isAnalysisModelLoading;
    private string _analysisModelLoadError = string.Empty;

    public UploadViewModel(
        AppSession session,
        INavigationService navigationService,
        IFileDialogService fileDialogService,
        IAuthTokenProvider authTokenProvider,
        IAnalysisRunner analysisRunner,
        IAnalysisEngineCatalog analysisEngineCatalog)
        : base(session)
    {
        _navigationService = navigationService;
        _fileDialogService = fileDialogService;
        _analysisRunner = analysisRunner ?? throw new ArgumentNullException(nameof(analysisRunner));
        _analysisEngineCatalog = analysisEngineCatalog ?? throw new ArgumentNullException(nameof(analysisEngineCatalog));

        UserMenu = new UserMenuContext(session, navigationService, authTokenProvider);

        _selectFileCommand = new RelayCommand(SelectFile);
        _replaceFileCommand = new RelayCommand(SelectFile, () => HasSelectedFile);
        _removeFileCommand = new RelayCommand(RemoveFile, () => HasSelectedFile);
        _startAnalysisCommand = new RelayCommand(StartAnalysis, () => CanStartAnalysis);

        SelectFileCommand = _selectFileCommand;
        ReplaceFileCommand = _replaceFileCommand;
        RemoveFileCommand = _removeFileCommand;
        StartAnalysisCommand = _startAnalysisCommand;
        BackCommand = new RelayCommand(GoBack);
    }

    public UserMenuContext UserMenu { get; }

    public ObservableCollection<AnalysisModelOption> AnalysisModelOptions { get; } = [];

    public string? SelectedAnalysisModelKey
    {
        get => _selectedAnalysisModelKey;
        set
        {
            string? normalized = NormalizeAnalysisModelKey(value);
            AnalysisModelOption? option = FindAnalysisModelOption(normalized);
            string? currentInputFormat = CurrentInputFormat;
            if (option is not null
                && (!option.IsSelectable || !option.SupportsInputFormat(currentInputFormat)))
            {
                SetSelectedAnalysisModelKey(null);
                Session.Notifications.SetError(BuildUnavailableEngineMessage(option, currentInputFormat));
                return;
            }

            if (SetProperty(ref _selectedAnalysisModelKey, normalized))
            {
                ClearAnalysisModelRequiredError();
                NotifyAnalysisModelSelectionChanged();
            }
        }
    }

    public AnalysisModelOption? SelectedAnalysisModelOption => FindAnalysisModelOption(SelectedAnalysisModelKey);

    public string AnalysisModelPlaceholderText => AnalysisModelPlaceholderTextValue;

    public bool IsAnalysisModelPlaceholderVisible => SelectedAnalysisModelOption is null;

    public bool IsAnalysisModelLoading
    {
        get => _isAnalysisModelLoading;
        private set
        {
            if (SetProperty(ref _isAnalysisModelLoading, value))
            {
                OnPropertyChanged(nameof(AnalysisModelHelperText));
                OnPropertyChanged(nameof(CanStartAnalysis));
                OnPropertyChanged(nameof(ValidationMessage));
                RaiseCommandState();
            }
        }
    }

    public string AnalysisModelHelperText => BuildAnalysisModelHelperText();

    public string Title => "도면을 올려주세요";

    public string Description => "파일을 선택하면 바로 분석 단계로 이동합니다. 업로드 전에 형식과 용량을 먼저 검사합니다.";

    public string SelectedFileName => Session.Workflow.SelectedDrawingFile?.FileName ?? "-";

    public string SelectedFileExtension => Session.Workflow.SelectedDrawingFile?.Extension ?? "-";

    public string SelectedFileSize => Session.Workflow.SelectedDrawingFile?.DisplaySize ?? "-";

    public string SelectedFilePath => Session.Workflow.SelectedDrawingFile?.FilePath ?? "선택된 파일이 없습니다.";

    public bool HasSelectedFile => Session.Workflow.SelectedDrawingFile is not null;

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

    public bool CanStartAnalysis => HasSelectedFile
        && IsSupportedFormat
        && IsWithinSizeLimit
        && !IsAnalysisModelLoading
        && CanUseSelectedAnalysisModelForCurrentFile;

    public ICommand SelectFileCommand { get; }

    public ICommand ReplaceFileCommand { get; }

    public ICommand RemoveFileCommand { get; }

    public ICommand StartAnalysisCommand { get; }

    public ICommand BackCommand { get; }

    public override void OnNavigatedTo()
    {
        Session.Workflow.NavigateTo(WorkflowStep.Upload);
        _ = LoadAnalysisModelOptionsAsync();

        if (Session.Workflow.SelectedDrawingFile is null && string.IsNullOrWhiteSpace(Session.Notifications.StatusMessage))
        {
            Session.Notifications.SetStatus("도면 파일을 선택해 주세요.");
        }
    }

    protected override void DisposeCore()
    {
        _engineLoadCts?.Cancel();
        _engineLoadCts?.Dispose();
        _engineLoadCts = null;
        base.DisposeCore();
    }

    public void HandleDroppedFile(string filePath)
    {
        LoadFileFromPath(filePath, startAnalysisAfterSelection: true);
    }

    protected override void OnSessionPropertyChanged(object? sender, PropertyChangedEventArgs e)
    {
        if (e.PropertyName is nameof(WorkflowState.SelectedDrawingFile) or nameof(WorkflowState.SelectedFileSummary))
        {
            ClearSelectedAnalysisModelIfUnavailableForCurrentFile(notifyUser: true);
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
        if (!EnsureAnalysisModelSelectedForUpload(inputFormat: null))
        {
            return;
        }

        string? filePath = _fileDialogService.OpenFile();

        if (string.IsNullOrWhiteSpace(filePath))
        {
            Session.Notifications.SetStatus(Session.Workflow.SelectedDrawingFile is null
                ? "파일 선택이 취소되었습니다. 다시 선택해 주세요."
                : "파일 선택이 취소되었습니다. 기존 선택 파일은 유지됩니다.");
            Session.Notifications.ClearError();
            return;
        }

        LoadFileFromPath(filePath, startAnalysisAfterSelection: true);
    }

    private void RemoveFile()
    {
        Session.ClearDrawingSelection();
    }

    private void StartAnalysis()
    {
        if (!CanStartAnalysis)
        {
            string validationError = BuildValidationErrorMessage(Session.Workflow.SelectedDrawingFile);
            Session.Notifications.SetStatus(validationError == AnalysisModelRequiredMessage
                ? AnalysisModelRequiredMessage
                : "분석을 시작할 수 없습니다. 파일 형식, 용량, 엔진 상태를 확인해 주세요.");
            Session.Notifications.SetError(validationError);
            return;
        }

        // 1) 대시보드에 즉시 "생성 중/대기 중" 행으로 노출되도록 PendingDrawings 에 새 아이템을 추가.
        DrawingListItem pendingItem = CreatePendingDrawingItem(
            Session.Workflow.SelectedDrawingFile!,
            Session.Auth.CurrentUserName,
            Session.Auth.CurrentUserId);
        string? analysisModelKey = ResolveAnalysisModelKeyForRequest(Session.Workflow.SelectedDrawingFile);
        RenderDiagnosticsLogger.LogAnalysisFlowTrace(
            "upload-new",
            pendingItem,
            "POST /api/v1/drawings/upload -> POST /api/v1/drawings/{id}/run",
            willCallUpload: true,
            willCallRun: true,
            willPollStatus: true,
            willFetchResult: true,
            navigationTarget: nameof(AnalysisProgressViewModel),
            reason: $"explicit-file-upload;analysis-engine={analysisModelKey ?? "none"}");
        Session.Analysis.PendingDrawings.Insert(0, pendingItem);

        // 2) AnalysisRunner 에 위임. 큐가 비어 있으면 즉시 시작되고, 진행 중이면 큐에 쌓여 자동으로 순서대로 처리된다.
        DrawingFile fileToAnalyze = Session.Workflow.SelectedDrawingFile!;
        bool startedImmediately = _analysisRunner.EnqueueOrStart(fileToAnalyze, pendingItem, analysisModelKey);

        Session.Notifications.ClearTransient();

        if (startedImmediately)
        {
            // 즉시 시작: 기존 동작 그대로 분석 진행 화면으로 이동.
            Session.Notifications.SetStatus($"{fileToAnalyze.FileName} 분석을 시작합니다.");
            _navigationService.NavigateTo<AnalysisProgressViewModel>();
        }
        else
        {
            // 큐잉: 현재 분석이 끝나면 자동으로 시작되므로 사용자는 대시보드로 돌아가 대기 항목을 확인.
            Session.Notifications.SetStatus($"{fileToAnalyze.FileName} 은(는) 현재 분석이 끝난 뒤 자동으로 처리됩니다.");
            _navigationService.NavigateTo<HomeViewModel>(clearHistory: true);
        }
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
        if (!EnsureAnalysisModelSelectedForUpload(inputFormat: null))
        {
            return;
        }

        if (string.IsNullOrWhiteSpace(filePath))
        {
            Session.Notifications.SetStatus("업로드할 파일 경로를 확인해 주세요.");
            return;
        }

        DrawingFile drawingFile = DrawingFile.FromPath(filePath);

        if (!IsSupportedExtension(drawingFile.Extension))
        {
            Session.ClearDrawingSelection();
            Session.Notifications.SetStatus("지원하지 않는 파일 형식입니다. 다시 선택해 주세요.");
            Session.Notifications.SetError($"{drawingFile.Extension} 형식은 지원되지 않습니다. {SupportedFormatsLabel} 파일만 업로드할 수 있습니다.");
            return;
        }

        if (drawingFile.FileSizeBytes > UploadConstraints.MaxUploadSizeBytes)
        {
            Session.ClearDrawingSelection();
            Session.Notifications.SetStatus("파일 용량이 허용 기준을 초과했습니다. 다시 선택해 주세요.");
            Session.Notifications.SetError($"{drawingFile.FileName} 파일은 {drawingFile.DisplaySize}이며 최대 {UploadConstraints.MaxUploadSizeMb}MB까지만 업로드할 수 있습니다.");
            return;
        }

        if (!EnsureAnalysisModelSelectedForUpload(NormalizeInputFormat(drawingFile.Extension)))
        {
            return;
        }

        Session.PrepareForDrawing(drawingFile);
        Session.Notifications.ClearError();
        Session.Notifications.SetStatus($"{drawingFile.FileName} 업로드 준비가 완료되었습니다. 분석을 시작합니다.");

        if (startAnalysisAfterSelection)
        {
            StartAnalysis();
        }
    }

    private string BuildValidationMessage()
    {
        if (Session.Workflow.SelectedDrawingFile is null)
        {
            string engineHint = IsAnalysisModelLoading
                ? " 분석 엔진 목록을 확인 중입니다."
                : string.Empty;
            return $"{SupportedFormatsLabel} 파일만 업로드할 수 있으며 최대 {UploadConstraints.MaxUploadSizeMb}MB까지 허용됩니다.{engineHint}";
        }

        if (!IsSupportedFormat)
        {
            return "지원하지 않는 형식입니다.";
        }

        if (!IsWithinSizeLimit)
        {
            return $"파일 용량이 허용 기준을 초과했습니다. 최대 {UploadConstraints.MaxUploadSizeMb}MB까지 업로드할 수 있습니다.";
        }

        if (IsAnalysisModelLoading)
        {
            return "분석 엔진 목록을 확인하는 중입니다. 잠시 후 다시 시도해 주세요.";
        }

        AnalysisModelOption? selectedOption = SelectedAnalysisModelOption;
        if (selectedOption is null)
        {
            return BuildAnalysisModelSelectionMessage(CurrentInputFormat);
        }

        if (!selectedOption.IsSelectable || !selectedOption.SupportsInputFormat(CurrentInputFormat))
        {
            return BuildUnavailableEngineMessage(selectedOption, CurrentInputFormat);
        }

        return "지원 형식과 용량 기준을 만족합니다. 선택 후 바로 분석 단계로 진행합니다.";
    }

    private string BuildValidationErrorMessage(DrawingFile? drawingFile)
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

        if (IsAnalysisModelLoading)
        {
            return "분석 엔진 목록을 불러오는 중입니다. 잠시 후 다시 시도해 주세요.";
        }

        AnalysisModelOption? selectedOption = SelectedAnalysisModelOption;
        if (selectedOption is null)
        {
            return BuildAnalysisModelSelectionMessage(CurrentInputFormat);
        }

        if (!selectedOption.IsSelectable || !selectedOption.SupportsInputFormat(CurrentInputFormat))
        {
            return BuildUnavailableEngineMessage(selectedOption, CurrentInputFormat);
        }

        return string.Empty;
    }

    private static bool IsSupportedExtension(string extension)
    {
        return Array.Exists(SupportedExtensions, supported =>
            string.Equals(supported, extension, StringComparison.OrdinalIgnoreCase));
    }

    private bool CanUseSelectedAnalysisModelForCurrentFile =>
        SelectedAnalysisModelOption is { IsSelectable: true } option
        && option.SupportsInputFormat(CurrentInputFormat);

    private string? CurrentInputFormat => NormalizeInputFormat(Session.Workflow.SelectedDrawingFile?.Extension);

    private async Task LoadAnalysisModelOptionsAsync()
    {
        CancellationTokenSource cts = new();
        CancellationTokenSource? previousCts = _engineLoadCts;
        _engineLoadCts = cts;
        previousCts?.Cancel();
        previousCts?.Dispose();

        IsAnalysisModelLoading = true;

        try
        {
            IReadOnlyList<AnalysisEngineDescriptor> engines =
                await _analysisEngineCatalog.GetAnalysisEnginesAsync(cts.Token);
            if (cts.IsCancellationRequested)
            {
                return;
            }

            if (engines.Count == 0)
            {
                ApplyAnalysisModelOptions(
                    BuildFallbackAnalysisEngineDescriptors(),
                    "엔진 목록이 비어 있어 임시 목록을 사용합니다. 분석 모델을 선택해 주세요.");
                return;
            }

            ApplyAnalysisModelOptions(engines, string.Empty);
        }
        catch (OperationCanceledException) when (cts.IsCancellationRequested)
        {
        }
        catch (Exception)
        {
            ApplyAnalysisModelOptions(
                BuildFallbackAnalysisEngineDescriptors(),
                "엔진 목록 조회에 실패해 임시 목록을 사용합니다. 분석 모델을 선택해 주세요.");
        }
        finally
        {
            if (ReferenceEquals(_engineLoadCts, cts))
            {
                IsAnalysisModelLoading = false;
            }
        }
    }

    private void ApplyAnalysisModelOptions(
        IReadOnlyList<AnalysisEngineDescriptor> engines,
        string loadError)
    {
        AnalysisModelOptions.Clear();
        foreach (AnalysisModelOption option in engines.Select(ToAnalysisModelOption))
        {
            AnalysisModelOptions.Add(option);
        }

        SetProperty(ref _analysisModelLoadError, loadError, nameof(AnalysisModelHelperText));
        ClearSelectedAnalysisModelIfUnavailableForCurrentFile(notifyUser: false);
        OnPropertyChanged(nameof(AnalysisModelOptions));
        NotifyAnalysisModelSelectionChanged();
    }

    private static IReadOnlyList<AnalysisEngineDescriptor> BuildFallbackAnalysisEngineDescriptors()
    {
        return
        [
            new("yh", ["PDF", "DWG", "DXF"], IsDefault: false, IsAvailable: true, UnavailableReason: null, IsFallback: true),
            new("pid", ["DWG", "DXF"], IsDefault: true, IsAvailable: false, UnavailableReason: "weight 없음", IsFallback: true),
            new("v22", ["DWG", "DXF"], IsDefault: false, IsAvailable: false, UnavailableReason: "weight 없음", IsFallback: true),
            new("v23", ["DWG", "DXF"], IsDefault: false, IsAvailable: false, UnavailableReason: "weight 없음", IsFallback: true)
        ];
    }

    private static AnalysisModelOption ToAnalysisModelOption(AnalysisEngineDescriptor engine)
    {
        string engineKey = NormalizeAnalysisModelKey(engine.EngineKey) ?? string.Empty;
        string statusText = BuildEngineStatusText(engine.IsAvailable, engine.UnavailableReason);
        return new AnalysisModelOption(
            DisplayName: $"{engineKey} ({statusText})",
            EngineKey: engineKey,
            IsAvailable: engine.IsAvailable,
            Reason: engine.UnavailableReason,
            StatusText: statusText,
            SupportedInputs: NormalizeSupportedInputs(engine.SupportedInputs),
            IsDefault: engine.IsDefault,
            IsFallback: engine.IsFallback);
    }

    private string? ResolveAnalysisModelKeyForRequest(DrawingFile? drawingFile)
    {
        string? inputFormat = NormalizeInputFormat(drawingFile?.Extension);
        AnalysisModelOption? selectedOption = SelectedAnalysisModelOption;
        return selectedOption is { IsSelectable: true }
            && selectedOption.SupportsInputFormat(inputFormat)
            ? selectedOption.EngineKey
            : null;
    }

    private void ClearSelectedAnalysisModelIfUnavailableForCurrentFile(bool notifyUser)
    {
        AnalysisModelOption? currentOption = SelectedAnalysisModelOption;
        if (currentOption is null)
        {
            if (!string.IsNullOrWhiteSpace(_selectedAnalysisModelKey))
            {
                SetSelectedAnalysisModelKey(null);
            }

            return;
        }

        string? inputFormat = CurrentInputFormat;
        if (currentOption.IsSelectable && currentOption.SupportsInputFormat(inputFormat))
        {
            return;
        }

        SetSelectedAnalysisModelKey(null);

        if (notifyUser)
        {
            Session.Notifications.SetError(BuildUnavailableEngineMessage(currentOption, inputFormat));
        }
    }

    private void SetSelectedAnalysisModelKey(string? value)
    {
        string? normalized = NormalizeAnalysisModelKey(value);
        if (!SetProperty(ref _selectedAnalysisModelKey, normalized, nameof(SelectedAnalysisModelKey)))
        {
            return;
        }

        ClearAnalysisModelRequiredError();
        NotifyAnalysisModelSelectionChanged();
    }

    private AnalysisModelOption? FindAnalysisModelOption(string? engineKey)
    {
        string? normalized = NormalizeAnalysisModelKey(engineKey);
        if (string.IsNullOrWhiteSpace(normalized))
        {
            return null;
        }

        return AnalysisModelOptions.FirstOrDefault(option =>
            string.Equals(option.EngineKey, normalized, StringComparison.OrdinalIgnoreCase));
    }

    private string BuildAnalysisModelHelperText()
    {
        if (IsAnalysisModelLoading)
        {
            return "분석 엔진 목록을 불러오는 중입니다.";
        }

        if (!string.IsNullOrWhiteSpace(_analysisModelLoadError))
        {
            return _analysisModelLoadError;
        }

        AnalysisModelOption? selectedOption = SelectedAnalysisModelOption;
        if (selectedOption is null)
        {
            return HasSelectableAnalysisModelForFormat(CurrentInputFormat)
                ? AnalysisModelPlaceholderTextValue
                : BuildNoSelectableEngineMessage(CurrentInputFormat);
        }

        if (!selectedOption.IsSelectable || !selectedOption.SupportsInputFormat(CurrentInputFormat))
        {
            return BuildUnavailableEngineMessage(selectedOption, CurrentInputFormat);
        }

        if (selectedOption.IsAvailable is null)
        {
            return $"{selectedOption.EngineKey} 엔진을 선택했습니다. ready 상태 확인이 되지 않았습니다.";
        }

        return $"{selectedOption.EngineKey} 엔진으로 분석합니다.";
    }

    private bool EnsureAnalysisModelSelectedForUpload(string? inputFormat)
    {
        if (IsAnalysisModelLoading)
        {
            const string loadingMessage = "분석 엔진 목록을 불러오는 중입니다. 잠시 후 다시 시도해 주세요.";
            Session.Notifications.SetStatus(loadingMessage);
            Session.Notifications.SetError(loadingMessage);
            return false;
        }

        AnalysisModelOption? selectedOption = SelectedAnalysisModelOption;
        if (selectedOption is { IsSelectable: true } && selectedOption.SupportsInputFormat(inputFormat))
        {
            return true;
        }

        string message = selectedOption is null
            ? BuildAnalysisModelSelectionMessage(inputFormat)
            : BuildUnavailableEngineMessage(selectedOption, inputFormat);
        Session.Notifications.SetStatus(message);
        Session.Notifications.SetError(message);
        return false;
    }

    private string BuildAnalysisModelSelectionMessage(string? inputFormat)
    {
        return HasSelectableAnalysisModelForFormat(inputFormat)
            ? AnalysisModelRequiredMessage
            : BuildNoSelectableEngineMessage(inputFormat);
    }

    private bool HasSelectableAnalysisModelForFormat(string? inputFormat)
    {
        return AnalysisModelOptions.Any(option =>
            option.IsSelectable && option.SupportsInputFormat(inputFormat));
    }

    private static string BuildEngineStatusText(bool? isAvailable, string? reason)
    {
        if (isAvailable == true)
        {
            return "사용 가능";
        }

        if (isAvailable is null)
        {
            return "상태 확인 필요";
        }

        string normalizedReason = string.IsNullOrWhiteSpace(reason)
            ? "weight 없음"
            : reason.Trim();
        return $"사용 불가: {normalizedReason}";
    }

    private string BuildNoSelectableEngineMessage(string? inputFormat)
    {
        string formatText = string.IsNullOrWhiteSpace(inputFormat)
            ? "현재 파일"
            : inputFormat;
        return $"사용 가능한 분석 엔진이 없습니다. {formatText} 지원 엔진의 weight 준비 상태를 확인해 주세요.";
    }

    private static string BuildUnavailableEngineMessage(AnalysisModelOption option, string? inputFormat)
    {
        if (!option.IsSelectable)
        {
            string reason = string.IsNullOrWhiteSpace(option.Reason)
                ? "weight 없음"
                : option.Reason;
            return $"{option.EngineKey} 엔진은 현재 사용할 수 없습니다. ({reason})";
        }

        string formatText = string.IsNullOrWhiteSpace(inputFormat)
            ? "현재 파일"
            : inputFormat;
        return $"{option.EngineKey} 엔진은 {formatText} 입력을 지원하지 않습니다.";
    }

    private static IReadOnlyList<string> NormalizeSupportedInputs(IReadOnlyList<string>? inputs)
    {
        return inputs?
            .Where(input => !string.IsNullOrWhiteSpace(input))
            .Select(input => input.Trim().TrimStart('.').ToUpperInvariant())
            .Distinct(StringComparer.OrdinalIgnoreCase)
            .ToArray()
            ?? [];
    }

    private static string? NormalizeInputFormat(string? extensionOrFormat)
    {
        if (string.IsNullOrWhiteSpace(extensionOrFormat))
        {
            return null;
        }

        return extensionOrFormat.Trim().TrimStart('.').ToUpperInvariant();
    }

    private static string? NormalizeAnalysisModelKey(string? value)
    {
        return string.IsNullOrWhiteSpace(value)
            ? null
            : value.Trim().ToLowerInvariant();
    }

    private void ClearAnalysisModelRequiredError()
    {
        if (string.Equals(Session.Notifications.ErrorMessage, AnalysisModelRequiredMessage, StringComparison.Ordinal))
        {
            Session.Notifications.ClearError();
        }
    }

    private void NotifyAnalysisModelSelectionChanged()
    {
        OnPropertyChanged(nameof(SelectedAnalysisModelOption));
        OnPropertyChanged(nameof(IsAnalysisModelPlaceholderVisible));
        OnPropertyChanged(nameof(AnalysisModelHelperText));
        OnPropertyChanged(nameof(CanStartAnalysis));
        OnPropertyChanged(nameof(ValidationMessage));
        RaiseCommandState();
    }

    private void RaiseCommandState()
    {
        _selectFileCommand.RaiseCanExecuteChanged();
        _replaceFileCommand.RaiseCanExecuteChanged();
        _removeFileCommand.RaiseCanExecuteChanged();
        _startAnalysisCommand.RaiseCanExecuteChanged();
    }
}

public sealed record AnalysisModelOption(
    string DisplayName,
    string EngineKey,
    bool? IsAvailable,
    string? Reason,
    string StatusText,
    IReadOnlyList<string> SupportedInputs,
    bool IsDefault,
    bool IsFallback)
{
    public bool IsSelectable => IsAvailable == true;

    public bool SupportsInputFormat(string? inputFormat)
    {
        if (string.IsNullOrWhiteSpace(inputFormat) || SupportedInputs.Count == 0)
        {
            return true;
        }

        return SupportedInputs.Any(input =>
            string.Equals(input, inputFormat, StringComparison.OrdinalIgnoreCase));
    }
}
