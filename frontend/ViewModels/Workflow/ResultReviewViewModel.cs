using System;
using System.Collections.Generic;
using System.Collections.ObjectModel;
using System.ComponentModel;
using System.Globalization;
using System.IO;
using System.Linq;
using System.Threading;
using System.Threading.Tasks;
using System.Windows.Input;
using frontend.Core;
using frontend.Models;
using frontend.Models.Diagram;
using frontend.Services.Analysis;
using frontend.Services.Api;
using frontend.Services.Navigation;
using frontend.Services.Storage;
using frontend.State;
using frontend.ViewModels.Diagram;
using frontend.ViewModels.Shell;

namespace frontend.ViewModels.Workflow;

public class ResultReviewViewModel : ViewModelBase
{
    private const double MinZoom = 0.4;
    private const double MaxZoom = 3.0;
    private const double ZoomStep = 0.1;

    private readonly INavigationService _navigationService;
    private readonly IResultStorageService _resultStorageService;
    private readonly AsyncRelayCommand _saveCommand;
    private readonly AsyncRelayCommand _requestPidGenerationCommand;
    private DiagramRendererViewModel? _diagramRenderer;
    private bool _hasPidGenerationSucceeded;
    private string _pidGenerationStatusMessage = string.Empty;
    private string _pidGenerationErrorMessage = string.Empty;
    private bool _isEditingTitle;
    private string _editedTitle = string.Empty;
    private string _drawingTitleOverride = string.Empty;
    private string _drawingImageSaveStatusMessage = string.Empty;
    private string _drawingImageSaveErrorMessage = string.Empty;
    private double _zoomLevel = 1.0;
    private ResultObjectListItem? _selectedRecognizedObject;
    private ResultConnectionListItem? _selectedRecognizedConnection;

    public ResultReviewViewModel(
        AppSession session,
        INavigationService navigationService,
        IAuthTokenProvider authTokenProvider,
        IResultStorageService resultStorageService)
        : base(session)
    {
        _navigationService = navigationService ?? throw new ArgumentNullException(nameof(navigationService));
        _resultStorageService = resultStorageService ?? throw new ArgumentNullException(nameof(resultStorageService));

        UserMenu = new UserMenuContext(session, navigationService, authTokenProvider);
        RecognizedObjects = new ObservableCollection<ResultObjectListItem>();
        RecognizedConnections = new ObservableCollection<ResultConnectionListItem>();

        GoToDashboardCommand = new RelayCommand(() => _navigationService.NavigateTo<HomeViewModel>(clearHistory: true));
        _saveCommand = new AsyncRelayCommand(SaveAsync, () => !Session.IsSaving);
        SaveCommand = _saveCommand;
        ExportCommand = new RelayCommand(Export);
        _requestPidGenerationCommand = new AsyncRelayCommand(
            RequestPidGenerationAsync,
            () => CanRequestPidGeneration);
        RequestPidGenerationCommand = _requestPidGenerationCommand;

        StartEditTitleCommand = new RelayCommand(StartEditTitle);
        ConfirmEditTitleCommand = new RelayCommand(ConfirmEditTitle);
        CancelEditTitleCommand = new RelayCommand(CancelEditTitle);

        ZoomInCommand = new RelayCommand(() => DiagramRenderer?.ZoomIn());
        ZoomOutCommand = new RelayCommand(() => DiagramRenderer?.ZoomOut());
        ResetZoomCommand = new RelayCommand(() => DiagramRenderer?.ResetToFit());
    }

    public UserMenuContext UserMenu { get; }

    public string DrawingTitle
    {
        get
        {
            if (!string.IsNullOrWhiteSpace(_drawingTitleOverride))
            {
                return _drawingTitleOverride;
            }

            string? fromItem = Session.CurrentDrawingItem?.Title;
            if (!string.IsNullOrWhiteSpace(fromItem))
            {
                return fromItem;
            }

            string? fromFile = Session.SelectedDrawingFile?.FileName;
            return string.IsNullOrWhiteSpace(fromFile) ? "(이름 없음)" : fromFile;
        }
    }

    public bool IsEditingTitle
    {
        get => _isEditingTitle;
        private set => SetProperty(ref _isEditingTitle, value);
    }

    public string EditedTitle
    {
        get => _editedTitle;
        set => SetProperty(ref _editedTitle, value);
    }

    public string DisplayUploadDate => Session.CurrentDrawingItem?.DisplayCreatedDate ?? "-";

    public string DisplayModifiedDate => Session.CurrentDrawingItem?.DisplayModifiedDate ?? "-";

    public string DrawingStatusLabel => ResolveDrawingStatusLabel();

    public string DisplayFileName
    {
        get
        {
            string? fromFile = Session.SelectedDrawingFile?.FileName;
            if (!string.IsNullOrWhiteSpace(fromFile))
            {
                return fromFile;
            }

            string? fromScene = Session.CurrentDrawingItem?.SceneFileName;
            return string.IsNullOrWhiteSpace(fromScene) ? "-" : $"{fromScene}.json";
        }
    }

    public double ZoomLevel
    {
        get => _zoomLevel;
        private set
        {
            double clamped = Clamp(value);
            if (SetProperty(ref _zoomLevel, clamped))
            {
                OnPropertyChanged(nameof(ZoomLevelLabel));
            }
        }
    }

    public string ZoomLevelLabel => DiagramRenderer?.ZoomLabel
        ?? ((int)Math.Round(ZoomLevel * 100)).ToString(CultureInfo.InvariantCulture) + "%";

    public DiagramRendererViewModel? DiagramRenderer
    {
        get => _diagramRenderer;
        private set
        {
            if (ReferenceEquals(_diagramRenderer, value))
            {
                return;
            }

            if (_diagramRenderer is not null)
            {
                _diagramRenderer.PropertyChanged -= OnDiagramRendererPropertyChanged;
            }

            _diagramRenderer = value;

            if (_diagramRenderer is not null)
            {
                _diagramRenderer.PropertyChanged += OnDiagramRendererPropertyChanged;
            }

            OnPropertyChanged();
            OnPropertyChanged(nameof(ZoomLevelLabel));
        }
    }

    public bool HasDiagramRenderer => DiagramRenderer is not null;

    public bool HasScenePayload => Session.AnalysisResult?.DiagramScene is not null;

    public bool HasDiagramContent => HasDisplayableDiagramScene(Session.AnalysisResult?.DiagramScene);

    public bool HasOverallEmptyResult => Session.AnalysisResult is not null
        && !HasDiagramContent
        && !HasRecognizedObjects
        && !HasRecognizedConnections;

    public bool HasParseFailureNotice => HasRecoverableParseWarning(Session.AnalysisResult)
        || RecognizedConnections.Any(item => item.HasParsingIssue);

    public bool HasNoSceneNotice => Session.AnalysisResult is not null
        && !HasOverallEmptyResult
        && !HasScenePayload;

    public bool HasEndpointResolutionNotice => RecognizedConnections.Any(item => item.HasEndpointFallback);

    public bool HasPartialResultNotice => Session.AnalysisResult is not null
        && !HasOverallEmptyResult
        && (HasParseFailureNotice || HasNoSceneNotice || HasEndpointResolutionNotice);

    public string EmptyResultMessage => "분석은 완료되었지만 표시할 인식 객체나 연결 관계가 없습니다.";

    public string PartialResultMessage => "일부 분석 결과만 표시됩니다. 누락된 항목이 있을 수 있습니다.";

    public string ParseFailureMessage => "결과 데이터 일부를 해석하지 못했습니다. 원본 응답 구조 확인이 필요합니다.";

    public string NoSceneMessage => "도면 시각화 정보가 없어 목록 중심으로 결과를 표시합니다.";

    public string EndpointResolutionMessage => "일부 연결 관계의 시작점 또는 도착점을 확인하지 못했습니다.";

    public string DiagramEmptyStateTitle => HasOverallEmptyResult
        ? "표시할 분석 결과가 없습니다."
        : HasScenePayload
            ? "도면 시각화 결과가 비어 있습니다."
            : "도면 시각화 정보가 없습니다.";

    public string DiagramEmptyStateDescription => HasOverallEmptyResult
        ? "분석은 완료되었지만 표시할 인식 객체나 연결 관계가 없습니다."
        : HasScenePayload
            ? "scene 데이터가 비어 있어 목록과 상세 패널 중심으로 결과를 표시합니다."
            : "scene 정보가 없어 목록과 상세 패널 중심으로 결과를 표시합니다.";

    public string DiagramHeadline => string.IsNullOrWhiteSpace(DrawingTitle)
        ? "공정 모니터링"
        : $"{DrawingTitle} 공정 모니터링";

    public string DiagramUpdatedLabel => "업데이트 방금 전";

    public string Summary => Session.AnalysisResult?.Summary ?? "분석 결과가 없습니다.";

    public string GeneratedDrawingSummary => Session.AnalysisResult?.GeneratedDrawingSummary ?? string.Empty;

    public bool HasGeneratedDrawingSummary => !string.IsNullOrWhiteSpace(GeneratedDrawingSummary);

    public bool CanRequestPidGeneration => !HasPidGenerationSucceeded
        && Session.AnalysisResult is not null
        && HasDiagramContent
        && !HasPartialResultNotice;

    public bool IsPidGenerationRequesting => false;

    public bool HasPidGenerationSucceeded
    {
        get => _hasPidGenerationSucceeded;
        private set
        {
            if (SetProperty(ref _hasPidGenerationSucceeded, value))
            {
                RaisePidGenerationStateChanged();
            }
        }
    }

    public string PidGenerationStatusMessage
    {
        get => _pidGenerationStatusMessage;
        private set
        {
            if (SetProperty(ref _pidGenerationStatusMessage, value))
            {
                OnPropertyChanged(nameof(HasPidGenerationStatusMessage));
                OnPropertyChanged(nameof(HasPidGenerationFeedback));
            }
        }
    }

    public bool HasPidGenerationStatusMessage => !string.IsNullOrWhiteSpace(PidGenerationStatusMessage);

    public string PidGenerationErrorMessage
    {
        get => _pidGenerationErrorMessage;
        private set
        {
            if (SetProperty(ref _pidGenerationErrorMessage, value))
            {
                OnPropertyChanged(nameof(HasPidGenerationErrorMessage));
                OnPropertyChanged(nameof(HasPidGenerationFeedback));
            }
        }
    }

    public bool HasPidGenerationErrorMessage => !string.IsNullOrWhiteSpace(PidGenerationErrorMessage);

    public bool HasPidGenerationFeedback => HasPidGenerationStatusMessage || HasPidGenerationErrorMessage;

    public string PidGenerationButtonLabel => "P&ID 도면 보기";

    public string PidGenerationDisabledReason
    {
        get
        {
            if (Session.AnalysisResult is null)
            {
                return "분석 결과가 있어야 P&ID 도면을 표시할 수 있습니다.";
            }

            if (HasPidGenerationSucceeded)
            {
                return "현재 화면에 생성된 P&ID 도면이 표시되어 있습니다.";
            }

            if (HasOverallEmptyResult)
            {
                return "인식된 분석 결과가 없어 P&ID 도면을 표시할 수 없습니다.";
            }

            if (HasPartialResultNotice)
            {
                return "분석 결과가 일부만 준비되어 P&ID 도면을 확정 표시할 수 없습니다.";
            }

            if (!HasDiagramContent)
            {
                return "분석 결과에서 표시 가능한 도면 장면을 찾을 수 없습니다.";
            }

            return string.Empty;
        }
    }

    public bool HasPidGenerationDisabledReason => !CanRequestPidGeneration
        && !IsPidGenerationRequesting
        && !string.IsNullOrWhiteSpace(PidGenerationDisabledReason);

    public bool IsSaving => Session.IsSaving;

    public bool HasAutoSavedResult => Session.AnalysisResult is not null
        && !string.IsNullOrWhiteSpace(Session.AnalysisResult.DrawingId);

    public string SaveButtonLabel => Session.IsSaving
        ? "상태 확인 중..."
        : HasSuccessfulSave
            ? "저장 완료"
            : "자동 저장 대기";

    public string SaveStatusMessage
    {
        get
        {
            if (Session.AnalysisResult is null)
            {
                return "저장할 분석 결과가 없습니다.";
            }

            if (!HasAutoSavedResult)
            {
                return "서버 자동 저장 상태를 확인할 수 없습니다.";
            }

            return "분석 결과는 서버에 자동 저장되었습니다.";
        }
    }

    public bool HasSavingStatus => Session.IsSaving && !string.IsNullOrWhiteSpace(SaveStatusMessage);

    public string SaveErrorMessage => Session.ErrorMessage;

    public bool HasSaveErrorMessage => !string.IsNullOrWhiteSpace(SaveErrorMessage);

    public bool HasSuccessfulSave => HasAutoSavedResult || Session.SaveResult?.IsSuccess == true;

    public string SaveResultMessage => HasSuccessfulSave
        ? Session.SaveResult?.Message ?? "별도 저장 요청 없이 결과 목록에서 다시 확인할 수 있습니다."
        : "분석 완료 후 결과가 준비되면 자동 저장 상태가 표시됩니다.";

    public string SavedAtLabel => HasSuccessfulSave
        ? Session.SaveResult?.SavedAt?.ToString("yyyy-MM-dd HH:mm:ss") ?? "서버 기록 기준"
        : string.Empty;

    public string StorageReference => HasSuccessfulSave
        ? Session.SaveResult?.StorageReference ?? $"drawing:{Session.AnalysisResult?.DrawingId}"
        : string.Empty;

    public bool HasStorageReference => !string.IsNullOrWhiteSpace(StorageReference);

    public bool HasSaveFeedback => HasSavingStatus || HasSuccessfulSave || HasSaveErrorMessage;

    public string DrawingImageSaveStatusMessage
    {
        get => _drawingImageSaveStatusMessage;
        private set
        {
            if (SetProperty(ref _drawingImageSaveStatusMessage, value))
            {
                OnPropertyChanged(nameof(HasDrawingImageSaveStatusMessage));
                OnPropertyChanged(nameof(HasDrawingImageSaveFeedback));
            }
        }
    }

    public bool HasDrawingImageSaveStatusMessage => !string.IsNullOrWhiteSpace(DrawingImageSaveStatusMessage);

    public string DrawingImageSaveErrorMessage
    {
        get => _drawingImageSaveErrorMessage;
        private set
        {
            if (SetProperty(ref _drawingImageSaveErrorMessage, value))
            {
                OnPropertyChanged(nameof(HasDrawingImageSaveErrorMessage));
                OnPropertyChanged(nameof(HasDrawingImageSaveFeedback));
            }
        }
    }

    public bool HasDrawingImageSaveErrorMessage => !string.IsNullOrWhiteSpace(DrawingImageSaveErrorMessage);

    public bool HasDrawingImageSaveFeedback => HasDrawingImageSaveStatusMessage || HasDrawingImageSaveErrorMessage;

    public string VisualizationHint => Session.AnalysisResult?.VisualizationHint ?? string.Empty;

    public bool HasVisualizationHint => !string.IsNullOrWhiteSpace(VisualizationHint);

    public IReadOnlyList<ReviewIssue> ReviewIssues => Session.AnalysisResult?.ReviewIssues ?? Array.Empty<ReviewIssue>();

    public bool HasReviewIssues => ReviewIssues.Count > 0;

    public string ReviewIssueCountLabel => ReviewIssues.Count > 0
        ? $"{ReviewIssues.Count.ToString(CultureInfo.InvariantCulture)}개 검토 이슈"
        : "검토 이슈 없음";

    public string OverallConfidenceLabel => FormatConfidence(Session.AnalysisResult?.Confidence, "정보 없음");

    public ObservableCollection<ResultObjectListItem> RecognizedObjects { get; }

    public ObservableCollection<ResultConnectionListItem> RecognizedConnections { get; }

    public bool HasRecognizedObjects => RecognizedObjects.Count > 0;

    public bool HasRecognizedConnections => RecognizedConnections.Count > 0;

    public string RecognizedObjectCountLabel => $"{RecognizedObjects.Count.ToString(CultureInfo.InvariantCulture)}개 객체";

    public string RecognizedConnectionCountLabel => $"{RecognizedConnections.Count.ToString(CultureInfo.InvariantCulture)}개 연결";

    public ResultObjectListItem? SelectedRecognizedObject
    {
        get => _selectedRecognizedObject;
        set
        {
            if (SetProperty(ref _selectedRecognizedObject, value))
            {
                OnPropertyChanged(nameof(HasSelectedRecognizedObject));
            }
        }
    }

    public bool HasSelectedRecognizedObject => SelectedRecognizedObject is not null;

    public ResultConnectionListItem? SelectedRecognizedConnection
    {
        get => _selectedRecognizedConnection;
        set
        {
            if (SetProperty(ref _selectedRecognizedConnection, value))
            {
                OnPropertyChanged(nameof(HasSelectedRecognizedConnection));
            }
        }
    }

    public bool HasSelectedRecognizedConnection => SelectedRecognizedConnection is not null;

    public ICommand GoToDashboardCommand { get; }
    public ICommand SaveCommand { get; }
    public ICommand ExportCommand { get; }
    public ICommand RequestPidGenerationCommand { get; }
    public ICommand StartEditTitleCommand { get; }
    public ICommand ConfirmEditTitleCommand { get; }
    public ICommand CancelEditTitleCommand { get; }
    public ICommand ZoomInCommand { get; }
    public ICommand ZoomOutCommand { get; }
    public ICommand ResetZoomCommand { get; }

    public override void OnNavigatedTo()
    {
        Session.CurrentStep = WorkflowStep.ResultReview;
        UserMenu.Refresh();
        ClearDrawingImageSaveFeedback();

        if (Session.AnalysisResult is null)
        {
            Session.StatusMessage = "표시할 분석 결과가 없습니다. 화면을 먼저 분석해 주세요.";
            Session.ErrorMessage = "분석 결과가 비어 있습니다.";
            RefreshDiagramRenderer();
            RefreshResultCollections();
            RaiseSaveStateChanged();
            RaisePidGenerationStateChanged();
            return;
        }

        RefreshDiagramRenderer();
        RefreshResultCollections();
        Session.StatusMessage = "화면 상세 화면을 불러왔습니다.";
        Session.ErrorMessage = string.Empty;

        RaiseResultMetadataChanged();
        RaiseResultStateChanged();
        RaiseSaveStateChanged();
        RaisePidGenerationStateChanged();
    }

    protected override void OnSessionPropertyChanged(object? sender, PropertyChangedEventArgs e)
    {
        if (e.PropertyName == nameof(AppSession.AnalysisResult))
        {
            ClearDrawingImageSaveFeedback();
            RaiseResultMetadataChanged();
            RefreshResultCollections();
            RefreshDiagramRenderer();
            OnPropertyChanged(nameof(HasDiagramRenderer));
            RaiseSaveStateChanged();
        }

        if (e.PropertyName == nameof(AppSession.CurrentDrawingItem))
        {
            ClearDrawingImageSaveFeedback();
            _drawingTitleOverride = string.Empty;
            OnPropertyChanged(nameof(DrawingTitle));
            OnPropertyChanged(nameof(DisplayUploadDate));
            OnPropertyChanged(nameof(DisplayModifiedDate));
            OnPropertyChanged(nameof(DrawingStatusLabel));
            OnPropertyChanged(nameof(DisplayFileName));
            OnPropertyChanged(nameof(DiagramHeadline));
            RaisePidGenerationStateChanged();
        }

        if (e.PropertyName == nameof(AppSession.SelectedDrawingFile))
        {
            OnPropertyChanged(nameof(DisplayFileName));
            OnPropertyChanged(nameof(DrawingTitle));
        }

        if (e.PropertyName is nameof(AppSession.AnalysisStage)
            or nameof(AppSession.AnalysisProgress))
        {
            OnPropertyChanged(nameof(DrawingStatusLabel));
        }

        if (e.PropertyName is nameof(AppSession.StatusMessage)
            or nameof(AppSession.ErrorMessage)
            or nameof(AppSession.SaveResult)
            or nameof(AppSession.IsSaving))
        {
            RaiseSaveStateChanged();
        }
    }

    private void StartEditTitle()
    {
        EditedTitle = DrawingTitle;
        IsEditingTitle = true;
    }

    private void ConfirmEditTitle()
    {
        string trimmed = (EditedTitle ?? string.Empty).Trim();
        if (string.IsNullOrWhiteSpace(trimmed))
        {
            IsEditingTitle = false;
            return;
        }

        _drawingTitleOverride = trimmed;
        IsEditingTitle = false;
        OnPropertyChanged(nameof(DrawingTitle));
        OnPropertyChanged(nameof(DiagramHeadline));
        Session.StatusMessage = "화면 이름을 변경했습니다. (로컬 표시)";
    }

    private void CancelEditTitle()
    {
        IsEditingTitle = false;
        EditedTitle = string.Empty;
    }

    private void Export()
    {
        Session.StatusMessage = "내보내기 기능은 추후 제공될 예정입니다.";
    }

    public string GetDefaultDrawingImageFileName()
    {
        string? sourceFileName = FirstNotEmpty(
            Session.SelectedDrawingFile?.FileName,
            Session.CurrentDrawingItem?.FileName,
            Session.CurrentDrawingItem?.SourceFile);

        if (!string.IsNullOrWhiteSpace(sourceFileName))
        {
            string baseName = Path.GetFileNameWithoutExtension(sourceFileName.Trim());
            return $"{SanitizeFileName(baseName)}-result.png";
        }

        string drawingId = FirstNotEmpty(
            Session.AnalysisResult?.DrawingId,
            Session.CurrentDrawingItem?.Id) ?? "drawing";

        return $"pid-result-{SanitizeFileName(drawingId)}.png";
    }

    public void NotifyDrawingImageSaveUnavailable()
    {
        DrawingImageSaveStatusMessage = string.Empty;
        DrawingImageSaveErrorMessage = "도면 렌더링이 완료된 뒤 다시 시도해 주세요.";
    }

    public void NotifyDrawingImageSaveCanceled()
    {
        DrawingImageSaveStatusMessage = "도면 이미지 저장을 취소했습니다.";
        DrawingImageSaveErrorMessage = string.Empty;
    }

    public void NotifyDrawingImageSaveSucceeded(string filePath)
    {
        string fileName = Path.GetFileName(filePath);
        DrawingImageSaveStatusMessage = $"{fileName} 파일로 도면 이미지를 저장했습니다.";
        DrawingImageSaveErrorMessage = string.Empty;
    }

    public void NotifyDrawingImageSaveFailed()
    {
        DrawingImageSaveStatusMessage = string.Empty;
        DrawingImageSaveErrorMessage = "도면 이미지 저장에 실패했습니다. 저장 위치를 확인한 뒤 다시 시도해 주세요.";
    }

    private void ClearDrawingImageSaveFeedback()
    {
        DrawingImageSaveStatusMessage = string.Empty;
        DrawingImageSaveErrorMessage = string.Empty;
    }

    private Task RequestPidGenerationAsync()
    {
        if (Session.AnalysisResult is null)
        {
            SetPidGenerationBlocked("분석 결과가 없어 P&ID 도면을 표시할 수 없습니다.");
            return Task.CompletedTask;
        }

        if (!CanRequestPidGeneration)
        {
            SetPidGenerationBlocked(PidGenerationDisabledReason);
            return Task.CompletedTask;
        }

        PidGenerationErrorMessage = string.Empty;
        RefreshDiagramRenderer();

        if (DiagramRenderer is null)
        {
            SetPidGenerationBlocked("분석 결과에서 P&ID 도면을 표시할 수 없습니다.");
            return Task.CompletedTask;
        }

        HasPidGenerationSucceeded = true;
        PidGenerationStatusMessage = "분석 결과를 기반으로 P&ID 도면이 표시되었습니다.";
        Session.StatusMessage = "현재 화면에 생성된 P&ID 도면이 표시되어 있습니다.";
        return Task.CompletedTask;
    }

    private async Task SaveAsync()
    {
        await ResultSaveWorkflow.ExecuteAsync(Session, _resultStorageService, CancellationToken.None);
    }

    private void SetPidGenerationBlocked(string? message)
    {
        HasPidGenerationSucceeded = false;
        PidGenerationStatusMessage = string.Empty;
        PidGenerationErrorMessage = string.IsNullOrWhiteSpace(message)
            ? "현재 분석 결과로는 P&ID 도면을 표시할 수 없습니다."
            : message;
    }

    private void RaisePidGenerationStateChanged()
    {
        OnPropertyChanged(nameof(CanRequestPidGeneration));
        OnPropertyChanged(nameof(PidGenerationButtonLabel));
        OnPropertyChanged(nameof(PidGenerationDisabledReason));
        OnPropertyChanged(nameof(HasPidGenerationDisabledReason));
        OnPropertyChanged(nameof(HasPidGenerationFeedback));
        _requestPidGenerationCommand.RaiseCanExecuteChanged();
    }

    private void RaiseResultMetadataChanged()
    {
        OnPropertyChanged(nameof(DrawingTitle));
        OnPropertyChanged(nameof(DisplayUploadDate));
        OnPropertyChanged(nameof(DisplayModifiedDate));
        OnPropertyChanged(nameof(DrawingStatusLabel));
        OnPropertyChanged(nameof(DisplayFileName));
        OnPropertyChanged(nameof(DiagramHeadline));
        OnPropertyChanged(nameof(Summary));
        OnPropertyChanged(nameof(GeneratedDrawingSummary));
        OnPropertyChanged(nameof(HasGeneratedDrawingSummary));
        OnPropertyChanged(nameof(VisualizationHint));
        OnPropertyChanged(nameof(HasVisualizationHint));
        OnPropertyChanged(nameof(ReviewIssues));
        OnPropertyChanged(nameof(HasReviewIssues));
        OnPropertyChanged(nameof(ReviewIssueCountLabel));
        OnPropertyChanged(nameof(OverallConfidenceLabel));
        RaiseResultStateChanged();
    }

    private string ResolveDrawingStatusLabel()
    {
        string? status = NormalizeText(Session.CurrentDrawingItem?.Status);
        if (!string.IsNullOrWhiteSpace(status))
        {
            if (Session.AnalysisResult is not null
                && HasDiagramContent
                && IsActiveDrawingStatus(status))
            {
                return "P&ID 생성 완료";
            }

            return MapDrawingStatusLabel(status);
        }

        return Session.AnalysisStage switch
        {
            AnalysisProgressStage.Completed => "분석 완료",
            AnalysisProgressStage.Failed => "분석 실패",
            AnalysisProgressStage.Uploading
                or AnalysisProgressStage.RequestingAnalysis
                or AnalysisProgressStage.Analyzing
                or AnalysisProgressStage.LoadingResult => "분석 중",
            AnalysisProgressStage.Preparing when Session.AnalysisProgress > 0 => "분석 중",
            _ when Session.AnalysisResult is not null => "분석 완료",
            _ => "상태 정보 없음"
        };
    }

    private static string MapDrawingStatusLabel(string status)
    {
        string key = status.Trim().Replace("-", "_").Replace(" ", "_").ToUpperInvariant();
        return key switch
        {
            "COMPLETED" or "COMPLETE" or "DONE" or "SUCCESS" or "SUCCEEDED" => "분석 완료",
            "PROCESSING" or "RUNNING" or "IN_PROGRESS" or "INPROGRESS" or "ANALYZING" => "분석 중",
            "PENDING" or "WAITING" or "QUEUED" or "READY" => "대기 중",
            "FAILED" or "ERROR" or "FAILURE" or "CANCELED" or "CANCELLED" => "분석 실패",
            _ => $"상태 정보: {TrimStatusForDisplay(status)}"
        };
    }

    private static bool IsActiveDrawingStatus(string status)
    {
        string key = status.Trim().Replace("-", "_").Replace(" ", "_").ToUpperInvariant();
        return key is "PROCESSING"
            or "RUNNING"
            or "IN_PROGRESS"
            or "INPROGRESS"
            or "ANALYZING"
            or "PENDING"
            or "WAITING"
            or "QUEUED"
            or "READY";
    }

    private static string TrimStatusForDisplay(string status)
    {
        string trimmed = status.Trim();
        return trimmed.Length <= 24 ? trimmed : trimmed[..24] + "...";
    }

    private void RaiseSaveStateChanged()
    {
        OnPropertyChanged(nameof(IsSaving));
        OnPropertyChanged(nameof(HasAutoSavedResult));
        OnPropertyChanged(nameof(SaveButtonLabel));
        OnPropertyChanged(nameof(SaveStatusMessage));
        OnPropertyChanged(nameof(HasSavingStatus));
        OnPropertyChanged(nameof(SaveErrorMessage));
        OnPropertyChanged(nameof(HasSaveErrorMessage));
        OnPropertyChanged(nameof(HasSuccessfulSave));
        OnPropertyChanged(nameof(SaveResultMessage));
        OnPropertyChanged(nameof(SavedAtLabel));
        OnPropertyChanged(nameof(StorageReference));
        OnPropertyChanged(nameof(HasStorageReference));
        OnPropertyChanged(nameof(HasSaveFeedback));
        _saveCommand.RaiseCanExecuteChanged();
    }

    private void RefreshDiagramRenderer()
    {
        if (Session.AnalysisResult?.DiagramScene is { } scene
            && HasDisplayableDiagramScene(scene))
        {
            RenderDiagnosticsLogger.LogRendererBinding("ResultReviewViewModel", scene);
            DiagramRenderer = new DiagramRendererViewModel(scene);
        }
        else
        {
            DiagramRenderer = null;
        }

        OnPropertyChanged(nameof(HasDiagramRenderer));
        RaiseResultStateChanged();
    }

    private void OnDiagramRendererPropertyChanged(object? sender, PropertyChangedEventArgs e)
    {
        if (string.Equals(e.PropertyName, nameof(DiagramRendererViewModel.Zoom), StringComparison.Ordinal)
            || string.Equals(e.PropertyName, nameof(DiagramRendererViewModel.ZoomLabel), StringComparison.Ordinal))
        {
            OnPropertyChanged(nameof(ZoomLevelLabel));
        }
    }

    private void RefreshResultCollections()
    {
        RecognizedObjects.Clear();
        RecognizedConnections.Clear();

        SelectedRecognizedObject = null;
        SelectedRecognizedConnection = null;

        AnalysisResult? result = Session.AnalysisResult;
        if (result is null)
        {
            RaiseResultCollectionStateChanged();
            return;
        }

        Dictionary<string, List<ReviewIssue>> issueLookup = BuildIssueLookup(result.ReviewIssues);
        IReadOnlyList<ResultObjectListItem> objectItems = BuildRecognizedObjectItems(result, issueLookup);

        foreach (ResultObjectListItem item in objectItems)
        {
            RecognizedObjects.Add(item);
        }

        IReadOnlyDictionary<string, ResultObjectListItem> objectLookup = BuildObjectLookup(objectItems);
        IReadOnlyList<ResultConnectionListItem> connectionItems = BuildRecognizedConnectionItems(result, objectLookup);

        foreach (ResultConnectionListItem item in connectionItems)
        {
            RecognizedConnections.Add(item);
        }

        SelectedRecognizedObject = RecognizedObjects.FirstOrDefault();
        SelectedRecognizedConnection = RecognizedConnections.FirstOrDefault();

        RaiseResultCollectionStateChanged();
    }

    private void RaiseResultCollectionStateChanged()
    {
        OnPropertyChanged(nameof(HasRecognizedObjects));
        OnPropertyChanged(nameof(HasRecognizedConnections));
        OnPropertyChanged(nameof(RecognizedObjectCountLabel));
        OnPropertyChanged(nameof(RecognizedConnectionCountLabel));
        RaiseResultStateChanged();
    }

    private static IReadOnlyList<ResultObjectListItem> BuildRecognizedObjectItems(
        AnalysisResult result,
        IReadOnlyDictionary<string, List<ReviewIssue>> issueLookup)
    {
        List<ResultObjectListItem> items = [];
        HashSet<string> seenKeys = new(StringComparer.OrdinalIgnoreCase);

        foreach (AnalysisElement element in EnumerateRecognizedObjectElements(result))
        {
            string selectionKey = BuildObjectSelectionKey(element);
            if (!seenKeys.Add(selectionKey))
            {
                continue;
            }

            string normalizedId = NormalizeText(element.Id) ?? string.Empty;
            string label = FirstNotEmpty(element.Name, element.Id, "알 수 없는 객체") ?? "알 수 없는 객체";
            string type = DisplayText(element.Type, "정보 없음");
            string position = DisplayText(element.Position, "-");

            List<ReviewIssue> matchedIssues = !string.IsNullOrWhiteSpace(normalizedId)
                && issueLookup.TryGetValue(normalizedId, out List<ReviewIssue>? issues)
                ? issues
                : [];

            items.Add(new ResultObjectListItem
            {
                SelectionKey = selectionKey,
                Id = normalizedId,
                DisplayId = DisplayText(normalizedId, "-"),
                Label = label,
                Type = type,
                Confidence = element.Confidence,
                ConfidenceLabel = FormatConfidence(element.Confidence),
                Position = position,
                HasIssue = matchedIssues.Count > 0,
                IssueLabel = matchedIssues.Count > 0
                    ? $"{matchedIssues.Count.ToString(CultureInfo.InvariantCulture)}건"
                    : "-",
                MatchedIssues = matchedIssues.ToArray()
            });
        }

        if (items.Count > 0)
        {
            return items;
        }

        int fallbackIndex = 0;
        foreach (string rawObject in result.ExtractedObjects.Where(value => !string.IsNullOrWhiteSpace(value)))
        {
            (string label, string type) = ParseRawObject(rawObject);

            items.Add(new ResultObjectListItem
            {
                SelectionKey = $"raw-object-{fallbackIndex.ToString(CultureInfo.InvariantCulture)}",
                Id = string.Empty,
                DisplayId = "-",
                Label = label,
                Type = type,
                Confidence = null,
                ConfidenceLabel = "-",
                Position = "-",
                HasIssue = false,
                IssueLabel = "-",
                MatchedIssues = Array.Empty<ReviewIssue>()
            });

            fallbackIndex++;
        }

        return items;
    }

    private static IReadOnlyList<ResultConnectionListItem> BuildRecognizedConnectionItems(
        AnalysisResult result,
        IReadOnlyDictionary<string, ResultObjectListItem> objectLookup)
    {
        List<ResultConnectionListItem> items = [];

        if (result.Document is { } document)
        {
            if (document.Connections.Count > 0)
            {
                foreach (AnalysisConnection connection in document.Connections)
                {
                    items.Add(MapDocumentConnection(connection, document.Edges, objectLookup));
                }
            }
            else if (document.Edges.Count > 0)
            {
                foreach (AnalysisEdge edge in document.Edges)
                {
                    items.Add(MapDocumentEdge(edge, objectLookup));
                }
            }
        }

        if (items.Count == 0 && result.Pipes.Count > 0)
        {
            foreach (AnalysisElement pipe in result.Pipes)
            {
                items.Add(MapPipeElement(pipe, objectLookup));
            }
        }

        if (items.Count == 0)
        {
            int fallbackIndex = 0;
            foreach (string rawConnection in result.Connections.Where(value => !string.IsNullOrWhiteSpace(value)))
            {
                items.Add(MapRawConnection(rawConnection, objectLookup, fallbackIndex));
                fallbackIndex++;
            }
        }

        return items;
    }

    private static IEnumerable<AnalysisElement> EnumerateRecognizedObjectElements(AnalysisResult result)
    {
        foreach (AnalysisElement symbol in result.Symbols)
        {
            yield return symbol;
        }

        foreach (AnalysisElement equipment in result.Equipment)
        {
            yield return equipment;
        }
    }

    private static string BuildObjectSelectionKey(AnalysisElement element)
    {
        string? id = NormalizeText(element.Id);
        if (!string.IsNullOrWhiteSpace(id))
        {
            return id;
        }

        return string.Join(
            "|",
            DisplayText(element.Name, "알 수 없는 객체"),
            DisplayText(element.Type, "정보 없음"),
            DisplayText(element.Position, "-"));
    }

    private static Dictionary<string, List<ReviewIssue>> BuildIssueLookup(IReadOnlyList<ReviewIssue> reviewIssues)
    {
        Dictionary<string, List<ReviewIssue>> lookup = new(StringComparer.OrdinalIgnoreCase);

        foreach (ReviewIssue issue in reviewIssues)
        {
            string? key = NormalizeText(issue.Position);
            if (string.IsNullOrWhiteSpace(key))
            {
                continue;
            }

            if (!lookup.TryGetValue(key, out List<ReviewIssue>? items))
            {
                items = [];
                lookup[key] = items;
            }

            items.Add(issue);
        }

        return lookup;
    }

    private static IReadOnlyDictionary<string, ResultObjectListItem> BuildObjectLookup(IEnumerable<ResultObjectListItem> objects)
    {
        Dictionary<string, ResultObjectListItem> lookup = new(StringComparer.OrdinalIgnoreCase);

        foreach (ResultObjectListItem item in objects)
        {
            string? id = NormalizeText(item.Id);
            if (string.IsNullOrWhiteSpace(id) || lookup.ContainsKey(id))
            {
                continue;
            }

            lookup[id] = item;
        }

        return lookup;
    }

    private static ResultConnectionListItem MapDocumentConnection(
        AnalysisConnection connection,
        IReadOnlyList<AnalysisEdge> edges,
        IReadOnlyDictionary<string, ResultObjectListItem> objectLookup)
    {
        AnalysisEdge? matchedEdge = FindMatchingEdge(connection, edges);

        string sourceId = FirstNotEmpty(connection.FromNode, matchedEdge?.FromNode, matchedEdge?.A) ?? string.Empty;
        string targetId = FirstNotEmpty(connection.ToNode, matchedEdge?.ToNode, matchedEdge?.B) ?? string.Empty;
        string relation = FirstNotEmpty(connection.Via, matchedEdge?.LineKind, matchedEdge?.Fluid) ?? "connection";
        string direction = DisplayText(matchedEdge?.Direction, "-");
        double? confidence = FirstConfidence(connection.Confidence) ?? FirstConfidence(matchedEdge?.Confidence);

        List<string> details = [];

        if (connection.ViaComponent.HasValue)
        {
            details.Add($"component {connection.ViaComponent.Value.ToString(CultureInfo.InvariantCulture)}");
        }

        if (connection.ViaPipeCount.HasValue)
        {
            details.Add($"pipe {connection.ViaPipeCount.Value.ToString(CultureInfo.InvariantCulture)}");
        }

        if (matchedEdge?.Polyline.Count > 0)
        {
            details.Add($"{matchedEdge.Polyline.Count.ToString(CultureInfo.InvariantCulture)} point(s)");
        }

        if (!string.IsNullOrWhiteSpace(connection.Note))
        {
            details.Add(connection.Note);
        }

        return BuildConnectionItem(
            id: FirstNotEmpty(connection.Id, matchedEdge?.Id) ?? string.Empty,
            sourceId: sourceId,
            targetId: targetId,
            relation: relation,
            direction: direction,
            confidence: confidence,
            detail: details.Count > 0 ? string.Join(", ", details) : "-",
            rawLabel: $"{DisplayText(sourceId, "알 수 없는 객체")} -> {DisplayText(targetId, "알 수 없는 객체")}",
            objectLookup: objectLookup,
            hasParsingIssue: connection.HasParsingIssue);
    }

    private static ResultConnectionListItem MapDocumentEdge(
        AnalysisEdge edge,
        IReadOnlyDictionary<string, ResultObjectListItem> objectLookup)
    {
        string sourceId = FirstNotEmpty(edge.FromNode, edge.A) ?? string.Empty;
        string targetId = FirstNotEmpty(edge.ToNode, edge.B) ?? string.Empty;

        return BuildConnectionItem(
            id: edge.Id,
            sourceId: sourceId,
            targetId: targetId,
            relation: FirstNotEmpty(edge.LineKind, edge.Fluid, "edge") ?? "edge",
            direction: DisplayText(edge.Direction, "-"),
            confidence: FirstConfidence(edge.Confidence),
            detail: edge.Polyline.Count > 0
                ? $"{edge.Polyline.Count.ToString(CultureInfo.InvariantCulture)} point(s)"
                : "-",
            rawLabel: $"{DisplayText(sourceId, "알 수 없는 객체")} -> {DisplayText(targetId, "알 수 없는 객체")}",
            objectLookup: objectLookup,
            hasParsingIssue: false);
    }

    private static ResultConnectionListItem MapPipeElement(
        AnalysisElement pipe,
        IReadOnlyDictionary<string, ResultObjectListItem> objectLookup)
    {
        (string sourceId, string targetId) = ParseConnectionPair(pipe.Name);

        return BuildConnectionItem(
            id: pipe.Id,
            sourceId: sourceId,
            targetId: targetId,
            relation: FirstNotEmpty(pipe.Type, "connection") ?? "connection",
            direction: "-",
            confidence: pipe.Confidence,
            detail: DisplayText(pipe.Position, "-"),
            rawLabel: DisplayText(pipe.Name, "연결 관계"),
            objectLookup: objectLookup,
            hasParsingIssue: false);
    }

    private static ResultConnectionListItem MapRawConnection(
        string rawConnection,
        IReadOnlyDictionary<string, ResultObjectListItem> objectLookup,
        int fallbackIndex)
    {
        (string sourceId, string targetId) = ParseConnectionPair(rawConnection);

        return BuildConnectionItem(
            id: $"raw-connection-{fallbackIndex.ToString(CultureInfo.InvariantCulture)}",
            sourceId: sourceId,
            targetId: targetId,
            relation: "connection",
            direction: "-",
            confidence: null,
            detail: "-",
            rawLabel: rawConnection,
            objectLookup: objectLookup,
            hasParsingIssue: false);
    }

    private static ResultConnectionListItem BuildConnectionItem(
        string id,
        string sourceId,
        string targetId,
        string relation,
        string direction,
        double? confidence,
        string detail,
        string rawLabel,
        IReadOnlyDictionary<string, ResultObjectListItem> objectLookup,
        bool hasParsingIssue)
    {
        string normalizedSourceId = NormalizeText(sourceId) ?? string.Empty;
        string normalizedTargetId = NormalizeText(targetId) ?? string.Empty;

        bool hasSourceReference = !string.IsNullOrWhiteSpace(normalizedSourceId);
        bool hasTargetReference = !string.IsNullOrWhiteSpace(normalizedTargetId);

        (string sourceDisplayLabel, bool isSourceResolved) = ResolveObjectReference(normalizedSourceId, objectLookup);
        (string targetDisplayLabel, bool isTargetResolved) = ResolveObjectReference(normalizedTargetId, objectLookup);

        string displayPath = (!hasSourceReference && !hasTargetReference) && !string.IsNullOrWhiteSpace(rawLabel)
            ? rawLabel
            : $"{sourceDisplayLabel} -> {targetDisplayLabel}";

        string referenceStatusLabel = (!hasSourceReference && !hasTargetReference)
            ? "객체 참조 정보 없음"
            : isSourceResolved && isTargetResolved
                ? "정상 매핑"
                : "일부 객체 매핑 실패";

        return new ResultConnectionListItem
        {
            Id = NormalizeText(id) ?? string.Empty,
            DisplayId = DisplayText(id, "-"),
            SourceId = normalizedSourceId,
            SourceIdLabel = DisplayText(normalizedSourceId, "-"),
            SourceDisplayLabel = sourceDisplayLabel,
            TargetId = normalizedTargetId,
            TargetIdLabel = DisplayText(normalizedTargetId, "-"),
            TargetDisplayLabel = targetDisplayLabel,
            Relation = DisplayText(relation, "connection"),
            Direction = DisplayText(direction, "-"),
            Confidence = confidence,
            ConfidenceLabel = FormatConfidence(confidence),
            Detail = DisplayText(detail, "-"),
            DisplayPath = displayPath,
            HasEndpointFallback = !isSourceResolved || !isTargetResolved,
            ReferenceStatusLabel = referenceStatusLabel,
            HasParsingIssue = hasParsingIssue
        };
    }

    private static AnalysisEdge? FindMatchingEdge(AnalysisConnection connection, IReadOnlyList<AnalysisEdge> edges)
    {
        string? connectionId = NormalizeText(connection.Id);
        if (!string.IsNullOrWhiteSpace(connectionId))
        {
            AnalysisEdge? matchedById = edges.FirstOrDefault(edge =>
                string.Equals(NormalizeText(edge.Id), connectionId, StringComparison.OrdinalIgnoreCase));

            if (matchedById is not null)
            {
                return matchedById;
            }
        }

        string fromNode = NormalizeText(connection.FromNode) ?? string.Empty;
        string toNode = NormalizeText(connection.ToNode) ?? string.Empty;

        return edges.FirstOrDefault(edge =>
            MatchesEndpoint(fromNode, FirstNotEmpty(edge.FromNode, edge.A))
            && MatchesEndpoint(toNode, FirstNotEmpty(edge.ToNode, edge.B)));
    }

    private static bool MatchesEndpoint(string expected, string? actual)
    {
        if (string.IsNullOrWhiteSpace(expected))
        {
            return false;
        }

        return string.Equals(expected, NormalizeText(actual), StringComparison.OrdinalIgnoreCase);
    }

    private static (string SourceId, string TargetId) ParseConnectionPair(string? value)
    {
        string? normalized = NormalizeText(value);
        if (string.IsNullOrWhiteSpace(normalized))
        {
            return (string.Empty, string.Empty);
        }

        foreach (string separator in new[] { "->", "→" })
        {
            string[] parts = normalized.Split(new[] { separator }, 2, StringSplitOptions.None);
            if (parts.Length != 2)
            {
                continue;
            }

            return (parts[0].Trim(), parts[1].Trim());
        }

        return (string.Empty, string.Empty);
    }

    private static (string Label, string Type) ParseRawObject(string rawObject)
    {
        string value = rawObject.Trim();
        int suffixStart = value.LastIndexOf(" (", StringComparison.Ordinal);

        if (suffixStart > 0 && value.EndsWith(")", StringComparison.Ordinal))
        {
            string label = value[..suffixStart].Trim();
            string type = value[(suffixStart + 2)..^1].Trim();

            return (
                DisplayText(label, "알 수 없는 객체"),
                DisplayText(type, "정보 없음"));
        }

        return (DisplayText(value, "알 수 없는 객체"), "정보 없음");
    }

    private static (string Label, bool IsResolved) ResolveObjectReference(
        string objectId,
        IReadOnlyDictionary<string, ResultObjectListItem> objectLookup)
    {
        if (string.IsNullOrWhiteSpace(objectId))
        {
            return ("알 수 없는 객체", false);
        }

        if (objectLookup.TryGetValue(objectId, out ResultObjectListItem? item))
        {
            return (DisplayText(item.Label, objectId), true);
        }

        return ($"알 수 없는 객체 ({objectId})", false);
    }

    private static double? FirstConfidence(AnalysisConfidence? confidence)
    {
        if (confidence is null)
        {
            return null;
        }

        return confidence.Classification
            ?? confidence.Detect
            ?? confidence.Match
            ?? confidence.Geometry;
    }

    private static string FormatConfidence(double? confidence, string missingLabel = "-")
    {
        if (!confidence.HasValue || double.IsNaN(confidence.Value) || double.IsInfinity(confidence.Value))
        {
            return missingLabel;
        }

        double normalized = confidence.Value > 1d ? confidence.Value / 100d : confidence.Value;

        if (double.IsNaN(normalized) || double.IsInfinity(normalized))
        {
            return missingLabel;
        }

        return normalized.ToString("P0", CultureInfo.InvariantCulture);
    }

    private static string DisplayText(string? value, string fallback)
    {
        return string.IsNullOrWhiteSpace(value) ? fallback : value.Trim();
    }

    private static string? NormalizeText(string? value)
    {
        return string.IsNullOrWhiteSpace(value) ? null : value.Trim();
    }

    private static string? FirstNotEmpty(params string?[] values)
    {
        return values.FirstOrDefault(value => !string.IsNullOrWhiteSpace(value));
    }

    private static string SanitizeFileName(string value)
    {
        string trimmed = string.IsNullOrWhiteSpace(value) ? "drawing" : value.Trim();
        char[] invalidChars = Path.GetInvalidFileNameChars();
        string sanitized = new(trimmed.Select(ch => invalidChars.Contains(ch) ? '-' : ch).ToArray());
        return string.IsNullOrWhiteSpace(sanitized) ? "drawing" : sanitized;
    }

    private static double Clamp(double value)
    {
        if (value < MinZoom) { return MinZoom; }
        if (value > MaxZoom) { return MaxZoom; }
        return value;
    }

    private void RaiseResultStateChanged()
    {
        OnPropertyChanged(nameof(HasScenePayload));
        OnPropertyChanged(nameof(HasDiagramContent));
        OnPropertyChanged(nameof(HasOverallEmptyResult));
        OnPropertyChanged(nameof(HasParseFailureNotice));
        OnPropertyChanged(nameof(HasNoSceneNotice));
        OnPropertyChanged(nameof(HasEndpointResolutionNotice));
        OnPropertyChanged(nameof(HasPartialResultNotice));
        OnPropertyChanged(nameof(EmptyResultMessage));
        OnPropertyChanged(nameof(PartialResultMessage));
        OnPropertyChanged(nameof(ParseFailureMessage));
        OnPropertyChanged(nameof(NoSceneMessage));
        OnPropertyChanged(nameof(EndpointResolutionMessage));
        OnPropertyChanged(nameof(DiagramEmptyStateTitle));
        OnPropertyChanged(nameof(DiagramEmptyStateDescription));
        RaisePidGenerationStateChanged();
    }

    private static bool HasRecoverableParseWarning(AnalysisResult? result)
    {
        if (result is null)
        {
            return false;
        }

        return result.ReflectedElements.Any(value =>
            value.Contains("diagnostic:parse-warning", StringComparison.OrdinalIgnoreCase));
    }

    private static bool HasDisplayableDiagramScene(DiagramScene? scene)
    {
        return scene is not null
            && (scene.Nodes.Count > 0
                || scene.Edges.Count > 0
                || scene.Panels.Count > 0
                || scene.Annotations.Count > 0);
    }

    public sealed class ResultObjectListItem
    {
        public string SelectionKey { get; init; } = string.Empty;

        public string Id { get; init; } = string.Empty;

        public string DisplayId { get; init; } = "-";

        public string Label { get; init; } = "알 수 없는 객체";

        public string Type { get; init; } = "정보 없음";

        public double? Confidence { get; init; }

        public string ConfidenceLabel { get; init; } = "-";

        public string Position { get; init; } = "-";

        public bool HasIssue { get; init; }

        public string IssueLabel { get; init; } = "-";

        public IReadOnlyList<ReviewIssue> MatchedIssues { get; init; } = Array.Empty<ReviewIssue>();
    }

    public sealed class ResultConnectionListItem
    {
        public string Id { get; init; } = string.Empty;

        public string DisplayId { get; init; } = "-";

        public string SourceId { get; init; } = string.Empty;

        public string SourceIdLabel { get; init; } = "-";

        public string SourceDisplayLabel { get; init; } = "알 수 없는 객체";

        public string TargetId { get; init; } = string.Empty;

        public string TargetIdLabel { get; init; } = "-";

        public string TargetDisplayLabel { get; init; } = "알 수 없는 객체";

        public string Relation { get; init; } = "connection";

        public string Direction { get; init; } = "-";

        public double? Confidence { get; init; }

        public string ConfidenceLabel { get; init; } = "-";

        public string Detail { get; init; } = "-";

        public string DisplayPath { get; init; } = string.Empty;

        public bool HasEndpointFallback { get; init; }

        public bool HasParsingIssue { get; init; }

        public string ReferenceStatusLabel { get; init; } = "객체 참조 정보 없음";
    }
}
